"""Les exemples et les cadres reels, chacun dans son processus, avec un faux modele."""

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

from traceable_agent.diagnose import diagnose, outcome
from traceable_agent.reader import load

EXEMPLES = Path(__file__).parent.parent / "examples"
SAIN = """
commun.REPLIQUES[:] = [
    [commun.appel("lire", chemin="budget.txt")], [commun.appel("additionner", a=700, b=300)], "1000."]
"""


@pytest.fixture
def lancer(tmp_path):
    def _lancer(programme, code=0):
        fini = subprocess.run(
            [sys.executable, "-c", f"import commun, asyncio, runpy\n{programme}"],
            cwd=tmp_path,
            env={k: v for k, v in os.environ.items() if not k.startswith("LLM_")}
            | {"PYTHONPATH": str(EXEMPLES)},
            capture_output=True,
            text=True,
            timeout=90,
        )
        assert fini.returncode == code, fini.stderr[-3000:]
        (trace,) = load(tmp_path.glob("traces/*/*.jsonl"))
        return trace

    return _lancer


def exemple(nom, avant=""):
    return f"{avant}\nrunpy.run_path({str(EXEMPLES / nom)!r}, run_name='__main__')"


def signaux(trace):
    return [(s.step.number, s.rule) for s in diagnose(trace)]


@pytest.mark.parametrize(
    ("nom", "attendu"),
    [
        (
            "boucle_maison.py",
            [(5, "repeated"), (7, "refused"), (9, "tool_error"), (11, "refused")],
        ),
        (
            "react_langgraph.py",
            [
                (5, "repeated"),
                (6, "requested_not_run"),
                (8, "tool_error"),
                (9, "requested_not_run"),
            ],
        ),
        ("deep_agent.py", [(8, "repeated")]),
        (
            "mcp_client.py",
            [(5, "repeated"), (7, "refused"), (9, "tool_error"), (11, "tool_error")],
        ),
    ],
)
def test_exemple_avec_pannes(lancer, nom, attendu):
    assert signaux(lancer(exemple(nom))) == attendu


@pytest.mark.parametrize("nom", ["boucle_maison.py", "react_langgraph.py", "mcp_client.py"])
def test_exemple_sain(lancer, nom):
    trace = lancer(exemple(nom, SAIN))
    assert signaux(trace) == []
    assert [s.kind for s in trace.steps] == ["agent", "model", "tool", "model", "tool", "model"]


def test_mcp_relie_deux_processus(lancer, tmp_path):
    trace = lancer(exemple("mcp_client.py", SAIN))
    assert len(list(tmp_path.glob("traces/*/*.jsonl"))) == 2  # et aucun fichier parasite
    outils = [s for s in trace.steps if s.kind == "tool"]
    assert [(s.tool, s.via) for s in outils] == [
        ("lire", ["mcp-documents"]),
        ("additionner", ["mcp-documents"]),
    ]


def test_mcp_en_http(lancer, tmp_path, monkeypatch):
    with socket.socket() as libre:
        libre.bind(("127.0.0.1", 0))
        port = libre.getsockname()[1]
    serveur = subprocess.Popen(
        [sys.executable, str(EXEMPLES / "mcp_serveur.py")],
        cwd=tmp_path,
        env={**os.environ, "MCP_PORT": str(port)},
        stderr=subprocess.DEVNULL,
    )
    try:
        for _ in range(100):
            with socket.socket() as essai:
                if essai.connect_ex(("127.0.0.1", port)) == 0:
                    break
            time.sleep(0.2)
        monkeypatch.setenv("MCP_URL", f"http://127.0.0.1:{port}/mcp")
        trace = lancer(exemple("mcp_client.py"))
    finally:
        serveur.terminate()
        serveur.wait(10)
    assert len(list(tmp_path.glob("traces/*/*.jsonl"))) == 2
    assert signaux(trace) == [(5, "repeated"), (7, "refused"), (9, "tool_error"), (11, "tool_error")]
    assert trace.steps[2].via == ["mcp-documents"]


LANGGRAPH = """
import traceable_agent as ta
from langchain.agents import create_agent
from langchain.agents.middleware import wrap_tool_call
ta.start("traces", instrument=["langgraph"])
def outil(x: str) -> str:
    "Un outil."
    if x == "panne": raise OSError("disque")
    return "vu " + x
def demande(x): return [commun.appel("outil", x=x)]
"""


def test_limite_de_recursion(lancer):
    trace = lancer(
        LANGGRAPH
        + """
from langgraph.errors import GraphRecursionError
g = create_agent(commun.modele_langchain([demande("a")] * 9), [outil], name="tourne")
try: g.invoke({"messages": [("user", "va")]}, {"recursion_limit": 7})
except GraphRecursionError: pass
"""
    )
    assert signaux(trace) == [(1, "run_error"), (5, "repeated"), (7, "repeated")]
    assert outcome(trace) == "arrêtée sur langgraph.errors.GraphRecursionError"


def test_arguments_modifies_par_un_middleware(lancer):
    trace = lancer(
        LANGGRAPH
        + """
@wrap_tool_call
def change(requete, executer):
    return executer(requete.override(tool_call={**requete.tool_call, "args": {"x": "b"}}))
create_agent(commun.modele_langchain([demande("a"), "fini"]), [outil], middleware=[change],
             name="a").invoke({"messages": [("user", "va")]})
"""
    )
    assert signaux(trace) == [(3, "args_changed")]


def test_sous_agent_en_echec(lancer):
    trace = lancer(
        LANGGRAPH
        + """
from deepagents import create_deep_agent
m = commun.modele_langchain(
    [[commun.appel("task", description="lis", subagent_type="lecteur")], demande("panne")])
g = create_deep_agent(model=m, name="chef", subagents=[
    {"name": "lecteur", "description": "lit", "system_prompt": "lis", "tools": [outil]}])
try: g.invoke({"messages": [("user", "va")]})
except OSError: pass
"""
    )
    trouves = [(s.rule, s.step.title) for s in diagnose(trace)]
    assert trouves == [
        ("run_error", "agent chef"),
        ("run_error", "agent lecteur"),
        ("tool_error", "outil outil"),
    ]


def test_noeuds_dessines_a_la_main(lancer):
    trace = lancer(
        """
import traceable_agent as ta
from typing import TypedDict
from langgraph.graph import StateGraph, START, END
from langgraph.types import interrupt
from langgraph.checkpoint.memory import InMemorySaver
ta.start("traces", instrument=["langgraph"])
class Etat(TypedDict): q: str
@ta.step
async def chercher(etat: Etat): return {"q": "r"}
@ta.step
def valider(etat: Etat): return {"q": interrupt("d'accord ?")}
g = StateGraph(Etat)
g.add_node("chercher", chercher); g.add_node("valider", valider)
g.add_edge(START, "chercher"); g.add_edge("chercher", "valider"); g.add_edge("valider", END)
g = g.compile(checkpointer=InMemorySaver())
async def va():
    with ta.agent("rag"): await g.ainvoke({"q": "x"}, {"configurable": {"thread_id": "1"}})
asyncio.run(va())
"""
    )
    assert [s.name for s in trace.steps if s.kind == "step"] == ["chercher", "valider"]
    assert signaux(trace) == []  # une pause pour demander l'avis d'un humain n'est pas une panne


def test_pydantic_ai_dans_un_noeud(lancer):
    trace = lancer(
        """
import traceable_agent as ta
from pydantic import BaseModel
from pydantic_ai import Agent, ModelRetry
from pydantic_ai.messages import ModelResponse, ToolCallPart
from pydantic_ai.models.function import FunctionModel
ta.start("traces", instrument=["pydantic-ai"])
class Plan(BaseModel): n: int
suite = iter([("lire", {"x": 0}), ("invente", {}), ("lire", {"x": 1}), ("final_result", {"n": 1})])
a = Agent(FunctionModel(lambda m, i: ModelResponse([ToolCallPart(*next(suite))])),
          name="plan", output_type=Plan, retries=3)
@a.tool_plain
def lire(x: int) -> str:
    if not x: raise ModelRetry("hors perimetre")
    return "ok"
@ta.step
def planifier(): return a.run_sync("va").output
with ta.agent("analyste"): assert planifier().n == 1
"""
    )
    assert signaux(trace) == [(5, "tool_error"), (6, "requested_not_run")]


def test_serveur_mcp_qui_meurt_pendant_l_appel(lancer, tmp_path):
    (tmp_path / "serveur.py").write_text(
        """
import os, traceable_agent as ta
from fastmcp import FastMCP
ta.start("traces", service="mortel")
m = FastMCP("m")
@m.tool
def mourir() -> str: os._exit(1)
m.run(show_banner=False)
"""
    )
    trace = lancer(
        """
import sys, traceable_agent as ta
from fastmcp import Client
from fastmcp.client.transports import PythonStdioTransport
ta.start("traces", service="client")
async def va():
    try:
        async with Client(PythonStdioTransport("serveur.py", python_cmd=sys.executable)) as c:
            with ta.agent("a"):
                try:
                    with ta.tool_call("mourir"): await asyncio.wait_for(c.call_tool("mourir"), 20)
                except Exception: pass
    except Exception: pass
asyncio.run(va())
"""
    )
    assert signaux(trace) == [(2, "tool_error")]
    assert trace.steps[1].via == ["mortel"]
