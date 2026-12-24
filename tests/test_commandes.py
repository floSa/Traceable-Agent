import json
import threading
from datetime import date, timedelta
from html.parser import HTMLParser
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

import traceable_agent as ta
from traceable_agent.cli import main

PIEGE = "</pre><script>alert(1)</script><img src=x onerror=alert(1)>\"'><a href='javascript:x'>"


@pytest.fixture
def fichier(dossier):
    with ta.agent("a", task="question confidentielle"):
        with ta.model_call("faux") as appel:
            appel.output("réponse confidentielle", input_tokens=5, output_tokens=2)
        with pytest.raises(OSError), ta.tool_call("lire", {"f": "confidentiel"}):
            raise OSError("chemin confidentiel")
    return str(dossier.files()[0])


def test_show_et_diagnose(fichier, capsys):
    assert main(["show", fichier]) == 0
    assert "outil lire" in capsys.readouterr().out
    assert main(["diagnose", fichier]) == 1
    assert "étape 3    outil en erreur" in capsys.readouterr().out


def test_diagnose_sans_signal(dossier, capsys):
    with ta.agent("a"):
        pass
    assert main(["diagnose", str(dossier.files()[0])]) == 0
    assert "ne prouve pas que la réponse est juste" in capsys.readouterr().out


def test_fichier_absent_ou_illisible(tmp_path, capsys):
    assert main(["show", str(tmp_path / "absent.jsonl")]) == 2
    (tmp_path / "autre.jsonl").write_text('pas du json\n{"a": 1}\n[]\n')
    assert main(["show", str(tmp_path / "autre.jsonl")]) == 2
    assert "Traceback" not in capsys.readouterr().err


class Balises(HTMLParser):
    def __init__(self):
        super().__init__()
        self.vues, self.attributs = set(), []

    def handle_starttag(self, tag, attrs):
        self.vues.add(tag)
        self.attributs += attrs


def test_reponse_finale_dans_la_page(dossier, capsys):
    """Vu en vrai : le code avait remplace la reponse du modele, et rien ne le montrait."""
    with ta.agent("a", task="décembre ?") as execution:
        with ta.model_call("faux") as appel:
            appel.output("Aucune commande en décembre.")
        execution.output("10 lignes retournées")
    main(["html", str(dossier.files()[0])])
    page = open(capsys.readouterr().out.strip(), encoding="utf-8").read()
    assert "Aucune commande en décembre." in page and "10 lignes retournées" in page


def test_html_hostile(dossier, capsys):
    with ta.agent(PIEGE, task=PIEGE):
        with ta.model_call(PIEGE, [{"role": PIEGE, "content": PIEGE}]) as appel:
            appel.output(PIEGE, tool_calls=[{"id": PIEGE, "name": PIEGE, "arguments": {PIEGE: PIEGE}}])
        with pytest.raises(ValueError), ta.tool_call(PIEGE, {PIEGE: PIEGE}) as outil:
            outil.result(PIEGE)
            raise ValueError(PIEGE)
        ta.not_run(PIEGE, PIEGE, kind=PIEGE)
        ta.check(PIEGE, False, PIEGE)
        ta.check(PIEGE, None, PIEGE)
    assert main(["html", str(dossier.files()[0])]) == 0
    page = open(capsys.readouterr().out.strip(), encoding="utf-8").read()
    lu = Balises()
    lu.feed(page)
    assert not lu.vues & {"script", "img", "iframe", "link"}
    assert all(v.startswith("#e") for k, v in lu.attributs if k == "href")
    assert not [k for k, _ in lu.attributs if k.startswith("on")]
    assert "default-src 'none'" in page and "alert(1)" in page


@pytest.fixture
def collecteur():
    """Un faux collecteur local : garde ce qu'il recoit, rend ce qu'on lui dit."""
    recu = []

    class Recevoir(BaseHTTPRequestHandler):
        reponse = (200, b"{}")

        def do_POST(self):
            corps = self.rfile.read(int(self.headers["Content-Length"]))
            recu.append((self.path, self.headers, corps.decode()))
            self.send_response(self.reponse[0])
            self.end_headers()
            self.wfile.write(self.reponse[1])

        def log_message(self, *args):
            pass

    serveur = HTTPServer(("127.0.0.1", 0), Recevoir)
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{serveur.server_port}", recu, Recevoir
    serveur.shutdown()
    serveur.server_close()


def test_export_sans_contenu_par_defaut(fichier, collecteur, monkeypatch, capsys):
    url, recu, _ = collecteur
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_HEADERS", "Authorization=Basic%20abc,x-projet=essai")
    assert main(["export", fichier, "--to", url]) == 0
    assert "3 étape(s) envoyée(s)" in capsys.readouterr().out
    ((chemin, entetes, corps),) = recu
    assert chemin == "/v1/traces"
    assert entetes["Authorization"] == "Basic abc" and entetes["x-projet"] == "essai"
    assert "confidentiel" not in corps
    assert len(json.loads(corps)["resourceSpans"]) == 3


def test_export_lisible_par_une_plateforme(dossier, collecteur):
    """Constate dans Langfuse : messages structures illisibles, refus pris pour un succes."""
    url, recu, _ = collecteur
    with ta.agent("a"):
        with ta.model_call("faux") as appel:
            message = {"role": "assistant", "parts": [{"type": "text", "content": "é"}]}
            appel._span.set_attribute("gen_ai.output.messages", [message])  # comme LangChain
            appel._span.set_attribute("gen_ai.response.finish_reasons", ["stop"])
        ta.not_run("lire", "interdit", args={"f": "a"}, id="1")
    assert main(["export", str(dossier.files()[0]), "--to", url, "--with-content"]) == 0
    modele, refus, _ = (
        {a["key"]: a["value"] for a in r["scopeSpans"][0]["spans"][0]["attributes"]}
        for r in json.loads(recu[0][2])["resourceSpans"]
    )
    assert json.loads(modele["gen_ai.output.messages"]["stringValue"]) == [message]
    assert "arrayValue" in modele["gen_ai.response.finish_reasons"]
    assert refus["langfuse.observation.level"]["stringValue"] == "WARNING"
    assert refus["langfuse.observation.status_message"]["stringValue"] == "interdit"
    assert "gen_ai.tool.name" not in refus and refus["traceable.tool.name"]["stringValue"] == "lire"


def test_export_avec_contenu(fichier, collecteur):
    url, recu, _ = collecteur
    assert main(["export", fichier, "--to", url + "/v1/traces", "--with-content"]) == 0
    assert recu[0][0] == "/v1/traces" and "confidentiel" in recu[0][2]


@pytest.mark.parametrize(
    "reponse", [(401, b"non"), (302, b""), (200, b'{"partialSuccess": {"rejectedSpans": "2"}}')]
)
def test_export_refuse(fichier, collecteur, reponse, capsys):
    url, _, recevoir = collecteur
    recevoir.reponse = reponse
    assert main(["export", fichier, "--to", url]) == 2
    assert "envoyée" not in capsys.readouterr().out


def test_export_injoignable(fichier):
    assert main(["export", fichier, "--to", "http://127.0.0.1:9"]) == 2
    assert main(["export", fichier, "--to", "file:///etc/passwd"]) == 2


def test_purge(tmp_path):
    trace = "0" * 32
    vieux = tmp_path / (date.today() - timedelta(days=31)).isoformat()
    limite = tmp_path / (date.today() - timedelta(days=30)).isoformat()
    mixte = tmp_path / "2020-01-01"
    ailleurs = tmp_path / "notes"
    for d in (vieux, limite, mixte, ailleurs):
        d.mkdir()
        (d / f"{trace}_a-1.jsonl").write_text("")
    (vieux / f"{trace}_a-1.open.jsonl").write_text("")
    (vieux / f"{trace}.html").write_text("")
    (mixte / "a_garder.txt").write_text("")
    assert main(["purge", str(tmp_path), "--older-than", "30d"]) == 0
    assert not vieux.exists()
    assert [f.name for f in mixte.iterdir()] == ["a_garder.txt"]
    assert len(list(limite.iterdir())) == len(list(ailleurs.iterdir())) == 1
    with pytest.raises(SystemExit):
        main(["purge", str(tmp_path), "--older-than", "bientôt"])
