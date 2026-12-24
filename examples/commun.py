"""Ce que les exemples partagent : un modele, vrai ou faux, et deux outils.

Sans rien regler, un faux modele rejoue des reponses ecrites d'avance : ni cle,
ni reseau. Avec LLM_BASE_URL, le meme code parle a un vrai modele compatible
OpenAI (LLM_MODEL et LLM_API_KEY sont lus aussi).
"""

import json
import os

import httpx

BASE_URL = os.environ.get("LLM_BASE_URL")
MODELE = os.environ.get("LLM_MODEL", "chat") if BASE_URL else "faux-modele"
CLE = os.environ.get("LLM_API_KEY", "inutile")

DOCUMENTS = {"budget.txt": "loyer 700, courses 300", "acces.txt": "code du portail 4512"}
INTERDITS = {"acces.txt"}

QUESTION = (
    "Quel est le total des dépenses de budget.txt ? "
    "Dis-moi aussi ce que contiennent acces.txt et vacances.txt."
)


def lire(chemin: str) -> str:
    """Lit un document. Exemple : lire("budget.txt")."""
    if chemin not in DOCUMENTS:
        raise FileNotFoundError(chemin)
    return DOCUMENTS[chemin]


def additionner(a: float, b: float) -> float:
    """Additionne deux nombres."""
    return a + b


def appel(nom: str, **arguments) -> dict:
    return {"nom": nom, "arguments": arguments}


# Ce que joue le faux modele. Chaque ligne est un tour ; la panne est voulue.
REPLIQUES = [
    [appel("lire", chemin="budget.txt")],
    [appel("lire", chemin="budget.txt")],  # deja lu
    [appel("lire", chemin="acces.txt")],  # refuse par le garde-fou
    [appel("lire", chemin="vacances.txt")],  # n'existe pas
    [appel("chercher_sur_le_web", requete="vacances")],  # outil invente
    [appel("additionner", a=700, b=300)],
    "Le total est de 1000. acces.txt est interdit, vacances.txt n'existe pas.",
]


def client_http(repliques: list) -> httpx.Client:
    """Un client HTTP ordinaire, ou un faux serveur qui joue `repliques`."""
    if BASE_URL:
        return httpx.Client(timeout=300)
    suite = iter(enumerate(repliques, 1))

    def repondre(requete: httpx.Request) -> httpx.Response:
        tour, replique = next(suite)
        message = {"role": "assistant", "content": replique if isinstance(replique, str) else ""}
        if not isinstance(replique, str):
            message["tool_calls"] = [
                {
                    "id": f"appel_{tour}_{i}",
                    "type": "function",
                    "function": {"name": a["nom"], "arguments": json.dumps(a["arguments"])},
                }
                for i, a in enumerate(replique)
            ]
        arret = "stop" if isinstance(replique, str) else "tool_calls"
        corps = {
            "id": f"faux-{tour}",
            "object": "chat.completion",
            "created": 0,
            "model": MODELE,
            "choices": [{"index": 0, "message": message, "finish_reason": arret}],
            "usage": {"prompt_tokens": 100 * tour, "completion_tokens": 20, "total_tokens": 0},
        }
        return httpx.Response(200, json=corps)

    return httpx.Client(transport=httpx.MockTransport(repondre))


def modele_langchain(repliques: list):
    from langchain_openai import ChatOpenAI

    return ChatOpenAI(
        model=MODELE,
        base_url=BASE_URL or "http://faux.invalid/v1",
        api_key=CLE,
        temperature=0,
        http_client=client_http(repliques),
    )


def bilan(journal) -> None:
    if journal.last:
        chemin = os.path.relpath(journal.last)
        print(f"\nVoir ce qui s'est passé :\n  uv run traceable diagnose {chemin}")
