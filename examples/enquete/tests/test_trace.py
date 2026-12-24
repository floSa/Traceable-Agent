"""Ce que la trace montre d'une enquete, et que plan.md ne garde pas."""

import traceable_agent as ta
from traceable_agent.diagnose import diagnose
from traceable_agent.reader import load

from engine.config import Config, FilesPackConfig, ToolpackConfig
from engine.loop import run
from engine.providers import FakeProvider


def appel(tool, **args):
    return {"action": "call_tool", "tool": tool, "args": args}


FIN = {"action": "final_answer", "summary": "vu", "insight": "vu", "influence": "aucune"}


def test_refus_repetition_et_reponse_rejetee(store, corpus, tmp_path):
    cfg = Config(toolpack=ToolpackConfig(files=FilesPackConfig(root=str(corpus))))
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
        ("error_ignored", "modèle FakeProvider"),
    ]
    assert [s.tool for s in trace.steps if s.kind == "tool"] == ["read"]
