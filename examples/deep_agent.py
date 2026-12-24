"""Un Deep Agent qui delegue a un sous-agent. Une seule ligne ajoutee : `ta.start`."""

import commun
from deepagents import create_deep_agent

import traceable_agent as ta

QUESTION = "Délègue à un sous-agent la lecture de budget.txt, puis donne-moi le total des dépenses."

# Le chef et son sous-agent partagent le meme faux modele : les tours s'enchainent.
REPLIQUES = [
    [commun.appel("task", description="Lis budget.txt", subagent_type="lecteur")],
    [commun.appel("lire", chemin="budget.txt")],  # le sous-agent
    [commun.appel("lire", chemin="budget.txt")],  # il se repete
    "loyer 700, courses 300",  # il rend son rapport
    [commun.appel("additionner", a=700, b=300)],  # le chef reprend
    "Le total des dépenses est de 1000.",
]


def agent(question: str) -> str:
    graphe = create_deep_agent(
        model=commun.modele_langchain(REPLIQUES),
        tools=[commun.additionner],
        subagents=[
            {
                "name": "lecteur",
                "description": "Lit les documents.",
                "system_prompt": "Lis le document demandé et rends son contenu.",
                "tools": [commun.lire],
            }
        ],
        name="chef",
    )
    etat = graphe.invoke({"messages": [("user", question)]}, {"recursion_limit": 60})
    return etat["messages"][-1].text


if __name__ == "__main__":
    journal = ta.start("traces", service="deep-agent", instrument=["langgraph"])
    print(agent(QUESTION))
    commun.bilan(journal)
