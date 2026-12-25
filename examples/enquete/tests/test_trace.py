"""Ce que la trace montre d'une enquete, et que plan.md ne garde pas."""

import httpx
import pytest
import traceable_agent as ta
from traceable_agent.diagnose import diagnose
from traceable_agent.reader import load

from engine.config import Config, FilesPackConfig, LLMConfig, ProtectionsConfig, ToolpackConfig
from engine.loop import run
from engine.providers import FakeProvider, OpenAICompatibleProvider, ProviderError
from engine.schemas import AgentStep


def appel(tool, **args):
    return {"action": "call_tool", "tool": tool, "args": args}


FIN = {"action": "final_answer", "summary": "vu", "insight": "vu", "influence": "aucune"}


def test_refus_repetition_et_reponse_rejetee(store, corpus, tmp_path):
    cfg = Config(toolpack=ToolpackConfig(files=FilesPackConfig(root=str(corpus))),
                 protections=ProtectionsConfig(sources=False))
    cfg.root = tmp_path
    lire = appel("read", path="notes/a.md")
    ta.start(tmp_path / "traces")
    with ta.agent("enquete"):
        run(
            store,
            cfg,
            FakeProvider(script=["pas du JSON", lire, lire, appel("invente"), FIN]),
            single_step=True,
        )
    (trace,) = load((tmp_path / "traces").glob("*/*.jsonl"))
    assert [(s.rule, s.step.title) for s in diagnose(trace)] == [
        ("check_failed", "contrôle reponse conforme a AgentStep"),
        ("repeated", "outil read, non exécuté"),
        ("refused", "outil invente, non exécuté"),
    ]
    assert [s.tool for s in trace.steps if s.kind == "tool"] == ["read"]


def test_recherche_sans_resultat(store, corpus, tmp_path):
    """Vu en vrai : cinq recherches vides, puis « aucune trace », alors que le corpus en parlait."""
    cfg = Config(toolpack=ToolpackConfig(files=FilesPackConfig(root=str(corpus))),
                 protections=ProtectionsConfig(sources=False))
    cfg.root = tmp_path
    ta.start(tmp_path / "traces")
    with ta.agent("enquete"):
        rien = appel("grep", pattern="introuvable", glob="**/*.md")
        run(store, cfg, FakeProvider(script=[rien, FIN]), single_step=True)
    (trace,) = load((tmp_path / "traces").glob("*/*.jsonl"))
    (signal,) = diagnose(trace)
    assert signal.step.title == "contrôle grep trouve quelque chose"


def test_reponse_coupee_par_la_limite(tmp_path):
    def couper(requete):
        choix = {"message": {"content": '{"action": "final_ans'}, "finish_reason": "length"}
        return httpx.Response(200, json={"choices": [choix], "usage": {}})

    client = httpx.Client(transport=httpx.MockTransport(couper), base_url="http://faux.invalid")
    provider = OpenAICompatibleProvider(LLMConfig(max_validation_retries=1), client)
    ta.start(tmp_path / "traces")
    with pytest.raises(ProviderError), ta.agent("tache"):
        provider.complete("s", "u", AgentStep)
    (trace,) = load((tmp_path / "traces").glob("*/*.jsonl"))
    regles = [s.rule for s in diagnose(trace)]
    assert regles == ["run_error", "truncated_answer", "check_failed"]
