"""Le journal survit a tout, ne casse jamais l'agent, et ne laisse passer aucun secret."""

import asyncio
import contextvars
import json
import os
import signal
import stat
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

import traceable_agent as ta
from traceable_agent.journal import MAX_TEXT
from traceable_agent.reader import load


def test_chaque_ligne_est_un_envoi_otlp(dossier):
    with ta.agent("a"), ta.tool_call("t", {"x": 1}) as appel:
        appel.result("é")
    (fichier,) = dossier.files()  # plus de .open.jsonl
    for ligne in fichier.read_text().splitlines():
        assert list(json.loads(ligne)) == ["resourceSpans"]
    assert stat.S_IMODE(fichier.stat().st_mode) == 0o600


def test_kill_pendant_un_outil(tmp_path):
    programme = f"""
import os, signal, traceable_agent as ta
ta.start({str(tmp_path)!r}, service="tue")
with ta.agent("a"):
    with ta.model_call("faux") as m: m.output("je lance")
    with ta.tool_call("long"): os.kill(os.getpid(), signal.SIGKILL)
"""
    fini = subprocess.run([sys.executable, "-c", programme])
    assert fini.returncode == -signal.SIGKILL
    from traceable_agent.diagnose import diagnose, outcome

    (trace,) = load(tmp_path.glob("*/*.open.jsonl"))
    assert [(s.step.number, s.rule, s.step.title) for s in diagnose(trace)] == [
        (3, "never_finished", "outil long")
    ]
    assert outcome(trace) == "interrompue, ou encore en cours"


def test_resultat_tres_long(dossier):
    long = "x" * 5_000_000
    messages = [{"role": "user", "content": long}, {"role": "tool", "tool_call_id": "1", "content": "fin"}]
    with ta.agent("a"):
        with ta.tool_call("t") as appel:
            assert appel.result(long) == long  # l'agent, lui, recoit tout
        with ta.model_call("faux", messages) as appel:
            appel.output("ok")
    assert sum(f.stat().st_size for f in dossier.files()) < 4 * MAX_TEXT
    _, outil, modele = dossier.trace().steps
    assert "coupé : 5000000 caractères" in outil.attributes["gen_ai.tool.call.result"]
    assert modele.replies == {"1": "fin"}  # le JSON coupe se relit encore
    assert dossier.signals() == []


@pytest.mark.parametrize(
    "secret",
    [
        "sk-abcdefghijklmnop",
        "Bearer abcdef123456",
        "Authorization: Basic abcdefgh",
        "ghp_abcdefghijklmnopqrstuvwxyz",
        "AKIAABCDEFGHIJKLMNOP",
        "API-KEY: valeursecrete",
        "accessToken=valeursecrete",
        'api_key="valeursecrete"',
        "MOTDEPASSE_PASSWORD=valeursecrete",
        '{"password": "valeursecrete"}',
        "postgresql://flo:valeursecrete@hote/base",
    ],
)
def test_secret_masque_partout(dossier, secret):
    with ta.agent("a", task=secret):
        with ta.model_call("faux", [{"role": "user", "content": secret}]) as m:
            m.output(secret, tool_calls=[{"id": "1", "name": "t", "arguments": {"x": secret}}])
        with pytest.raises(ValueError), ta.tool_call("t", {"x": secret}):
            raise ValueError(secret)
        ta.not_run("t", secret)
        ta.check("c", True, secret)
    texte = dossier.text()
    assert texte.count("[masqué]") >= 7
    for morceau in ("abcdef", "ABCDEF", "valeursecrete"):
        assert morceau not in texte


def test_secret_masque_par_le_nom_de_l_argument(dossier):
    with ta.tool_call("connexion", {"user": "flo", "access_token": "abc", "input_tokens": 12}):
        pass
    args = dossier.trace().steps[0].value("gen_ai.tool.call.arguments")
    assert args == {"user": "flo", "access_token": "[masqué]", "input_tokens": 12}


def test_secret_masque_en_entier_sans_casser_le_json(dossier):
    args = {"password": "phrase avec \"espaces\"", "secrets": ["un", "deux"], "f": "a"}
    with ta.tool_call("t", args):
        pass
    with ta.model_call("faux") as appel:  # arguments en JSON dans du JSON, comme OpenAI
        appel.output("", tool_calls=[{"id": "1", "name": "t", "arguments": json.dumps(args)}])
    attendu = {"password": "[masqué]", "secrets": "[masqué]", "f": "a"}
    traces = load(dossier.files())
    outil, modele = (s for t in sorted(traces, key=lambda t: t.steps[0].start) for s in t.steps)
    assert outil.value("gen_ai.tool.call.arguments") == attendu
    assert modele.requests[0].args == attendu


def test_texte_ordinaire_intact(dossier):
    texte = "Basic understanding of bearer authentication; input_tokens: 12; mot-clé = valeur"
    with ta.agent("a", task=texte):
        pass
    assert "[masqué]" not in dossier.text()


def test_masque_fourni(dossier):
    ta.start(dossier.path, mask=lambda t: t.replace("Dupont", "X"))
    with ta.agent("a", task="Bonjour M. Dupont"):
        pass
    assert "Dupont" not in dossier.text()


def test_masque_en_panne_n_ecrit_rien_en_clair(dossier):
    journal = ta.start(dossier.path, mask=lambda t: 1 / 0)
    with ta.agent("a", task="confidentiel"):
        pass
    assert journal.errors and "confidentiel" not in dossier.text()


def test_sans_contenu(dossier):
    ta.start(dossier.path, content="none")
    with ta.agent("a", task="confidentiel"):
        with ta.model_call("faux", [{"role": "user", "content": "confidentiel"}]) as m:
            m.output("confidentiel", input_tokens=12)
        with pytest.raises(ValueError), ta.tool_call("t", "confidentiel") as t:
            t.result("confidentiel")
            raise ValueError("confidentiel")
        ta.not_run("t", "confidentiel")
        ta.check("c", False, "confidentiel")
    assert "confidentiel" not in dossier.text()
    assert dossier.trace().steps[1].attributes["gen_ai.usage.input_tokens"] == 12
    assert [r for _, r in dossier.signals()] == ["tool_error", "refused", "check_failed"]


class Hostile:
    def __str__(self):
        raise RuntimeError("non")

    __repr__ = __str__


@pytest.mark.parametrize("valeur", [Hostile(), {1, 2}, b"\xff", {(1, 2): 3}, "\ud800", float("nan")])
def test_valeur_non_serialisable(dossier, valeur):
    with ta.agent("a"), ta.tool_call("t", {"x": valeur}) as appel:
        assert appel.result(valeur) is valeur
    assert len(dossier.trace().steps) == 2


def test_reference_circulaire(dossier):
    boucle = []
    boucle.append(boucle)
    with ta.tool_call("t", boucle):
        pass
    assert dossier.signals() == []


def test_erreur_illisible_relancee_telle_quelle(dossier):
    class Muette(Exception):
        __str__ = Hostile.__str__

    with pytest.raises(Muette), ta.tool_call("t"):
        raise Muette
    assert dossier.signals() == [(1, "tool_error")]


def test_dossier_interdit(dossier, tmp_path, caplog):
    barrage = tmp_path / "fichier"
    barrage.write_text("")
    journal = ta.start(barrage / "traces")
    with ta.agent("a"), ta.tool_call("t") as appel:
        assert appel.result(3) == 3
    assert journal.errors == 4
    assert len(caplog.records) == 1  # prevenu une fois, pas a chaque etape


def test_disque_plein_au_milieu_d_une_ligne(dossier, monkeypatch):
    vrai = os.write
    monkeypatch.setattr(os, "write", lambda fd, raw: vrai(fd, raw[:40]))
    with ta.agent("a"):
        with ta.tool_call("perdu"):
            pass
        monkeypatch.undo()
        with ta.tool_call("garde"):
            pass
    trace = dossier.trace()
    assert trace.bad_lines
    assert "garde" in [s.tool for s in trace.steps]


def test_executions_asynchrones_en_parallele(dossier):
    async def une(nom):
        with ta.agent(nom):
            await asyncio.sleep(0.01)
            with ta.tool_call(nom):
                await asyncio.sleep(0.01)

    async def toutes():
        await asyncio.gather(*(une(f"a{i}") for i in range(20)))

    asyncio.run(toutes())
    traces = load(dossier.files())
    assert len(traces) == len(dossier.files()) == 20
    for trace in traces:
        agent, outil = trace.steps
        assert outil.parent is agent and outil.tool == agent.attributes["gen_ai.agent.name"]


def test_fils_d_execution(dossier):
    def travail(i):
        with ta.tool_call(f"t{i}"):
            pass

    with ta.agent("a"), ThreadPoolExecutor(8) as fils:
        # un fil ne recoit pas le contexte tout seul : on le lui donne
        for i in range(50):
            fils.submit(contextvars.copy_context().run, travail, i)
    trace = dossier.trace()
    assert len(trace.steps) == 51 and len(trace.roots) == 1


def test_etapes_libres(dossier):
    @ta.step
    async def chercher(q):
        return q * 2

    @ta.step
    def trier(x, *, ordre=1):
        """Doc gardee."""
        return x

    with ta.agent("a"):
        assert asyncio.run(chercher(2)) == 4
        assert trier(3, ordre=2) == 3
    assert trier.__doc__ == "Doc gardee."
    assert [s.title for s in dossier.trace().steps] == ["agent a", "étape chercher", "étape trier"]
    with pytest.raises(TypeError, match="générateur"):

        @ta.step
        def flux():
            yield 1


def test_reglage_inconnu(dossier):
    with pytest.raises(ValueError, match="content"):
        ta.start(dossier.path, content="peut-etre")
    with pytest.raises(ValueError, match="instrument"):
        ta.start(dossier.path, instrument=["inconnu"])


def test_s_ajoute_a_un_export_deja_en_place(tmp_path):
    programme = f"""
import traceable_agent as ta
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
deja = InMemorySpanExporter()
fournisseur = TracerProvider(); fournisseur.add_span_processor(SimpleSpanProcessor(deja))
trace.set_tracer_provider(fournisseur)
ta.start({str(tmp_path)!r}); ta.start({str(tmp_path)!r})
with ta.agent("a"): pass
assert len(deja.get_finished_spans()) == 1
"""
    subprocess.run([sys.executable, "-c", programme], check=True)
    (fichier,) = tmp_path.glob("*/*.jsonl")
    assert len(fichier.read_text().splitlines()) == 1


def test_surcout(dossier):
    """Large : une machine chargee ne doit pas faire echouer la suite."""
    message = [{"role": "user", "content": "mot simple " * 9000}]  # 100 Ko
    debut = time.perf_counter()
    with ta.agent("a"):
        for _ in range(100):
            with ta.model_call("faux", message):
                pass
    assert time.perf_counter() - debut < 5


def test_eteindre_par_la_variable_standard(tmp_path):
    """OTEL_SDK_DISABLED : pour les tests d'un projet, qui n'ont pas a ecrire de traces."""
    programme = f"""
import traceable_agent as ta
ta.start({str(tmp_path / "traces")!r})
with ta.agent("a"), ta.tool_call("t") as o: assert o.result(3) == 3
"""
    env = {**os.environ, "OTEL_SDK_DISABLED": "true"}
    subprocess.run([sys.executable, "-c", programme], check=True, env=env)
    assert not (tmp_path / "traces").exists()
