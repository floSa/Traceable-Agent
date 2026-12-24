"""Un agent ReAct LangGraph. Une seule ligne ajoutee : `ta.start`."""

import commun
from langchain.agents import create_agent
from langchain.agents.middleware import wrap_tool_call
from langchain.messages import ToolMessage

import traceable_agent as ta


@wrap_tool_call
def garde_fou(requete, executer):
    """Refuse un document interdit ; rend une erreur d'outil au modele au lieu de tout arreter."""
    demande = requete.tool_call
    try:
        if demande["args"].get("chemin") not in commun.INTERDITS:
            return executer(requete)
        texte = "REFUSÉ : document interdit"
    except Exception as erreur:
        texte = f"ERREUR : {erreur!r}"
    return ToolMessage(texte, tool_call_id=demande["id"], name=demande["name"], status="error")


def agent(question: str) -> str:
    graphe = create_agent(
        commun.modele_langchain(commun.REPLIQUES),
        [commun.lire, commun.additionner],
        middleware=[garde_fou],
        name="lecteur",
    )
    etat = graphe.invoke({"messages": [("user", question)]}, {"recursion_limit": 40})
    return etat["messages"][-1].text


if __name__ == "__main__":
    journal = ta.start("traces", service="react-langgraph", instrument=["langgraph"])
    print(agent(commun.QUESTION))
    commun.bilan(journal)
