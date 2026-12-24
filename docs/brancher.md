# Brancher la brique sur votre projet

Ce guide part de zéro. Vous n'avez pas besoin de connaître OpenTelemetry.

**Cinq mots à connaître :**

- **étape** : une action de l'agent. Un appel de modèle, un appel d'outil, un contrôle.
- **trace** : toutes les étapes d'une exécution, rangées en arbre.
- **journal** : ce qui écrit la trace dans un fichier.
- **signal** : une étape que le diagnostic vous conseille de regarder.
- **instrumentation** : du code déjà écrit qui crée les étapes à votre place, pour LangChain ou Pydantic AI. Sans elle, vous entourez vos appels à la main.

## Sommaire

1. [Installer et préparer le projet](#1-installer-et-préparer-le-projet)
2. [Choisir son cas](#2-choisir-son-cas)
3. [Agent LangChain ou LangGraph](#3-agent-langchain-ou-langgraph)
4. [Graphe LangGraph dessiné à la main](#4-graphe-langgraph-dessiné-à-la-main)
5. [Deep Agents](#5-deep-agents)
6. [Pydantic AI](#6-pydantic-ai)
7. [Boucle écrite à la main](#7-boucle-écrite-à-la-main)
8. [Serveur MCP](#8-serveur-mcp)
9. [Ajouter des contrôles métier](#9-ajouter-des-contrôles-métier)
10. [Vérifier le branchement](#10-vérifier-le-branchement)
11. [Pièges rencontrés](#11-pièges-rencontrés)
12. [Les fonctions et leurs réglages](#12-les-fonctions-et-leurs-réglages)

---

## 1. Installer et préparer le projet

Il faut Python 3.12 ou plus, et [uv](https://docs.astral.sh/uv/). Dans le dossier de votre projet (celui du `pyproject.toml` ; sinon, `uv init` le crée) :

```bash
uv add "agent-tracable @ git+https://github.com/floSa/Traceable-Agent@brique-tracabilite"
echo "traces/" >> .gitignore
```

Le paquet s'appelle `agent-tracable`, l'import `traceable_agent`. Sans `pyproject.toml`, avec un environnement déjà créé : `uv pip install` et la même adresse, puis `traceable` au lieu de `uv run traceable`.

`@brique-tracabilite` est la branche qui contient la brique.

La deuxième ligne compte : les traces contiennent vos échanges **en clair**. Elles ne doivent pas partir dans git.

Ensuite, une règle : **appeler `ta.start(...)` une fois, au démarrage du programme.** Sans lui, rien n'est écrit, et aucune erreur ne vous prévient.

Le dossier `"traces"` se crée là d'où vous lancez le programme. Donnez un chemin absolu si vous le lancez de plusieurs endroits.

---

## 2. Choisir son cas

| Votre agent | Ce que vous ajoutez | Section |
|---|---|---|
| `create_agent` de LangChain, `create_react_agent` | une ligne | [3](#3-agent-langchain-ou-langgraph) |
| Un graphe LangGraph avec vos propres nœuds | une ligne, plus `@ta.step` sur les nœuds | [4](#4-graphe-langgraph-dessiné-à-la-main) |
| `create_deep_agent` | une ligne | [5](#5-deep-agents) |
| Pydantic AI | une ligne | [6](#6-pydantic-ai) |
| Votre propre boucle autour d'un modèle | quatre blocs `with` | [7](#7-boucle-écrite-à-la-main) |
| Des outils sur un serveur MCP | une ligne de chaque côté, plus `ta.tool_call` chez le client | [8](#8-serveur-mcp) |
| Un mélange, par exemple un graphe LangGraph dont les nœuds appellent Pydantic AI | les deux : `@ta.step` sur les nœuds, `instrument=["pydantic-ai"]` | [4](#4-graphe-langgraph-dessiné-à-la-main) et [6](#6-pydantic-ai) |

Dans les exemples, le modèle est lu dans trois variables : `OPENAI_API_KEY`, `OPENAI_BASE_URL` (seulement si le modèle n'est pas chez OpenAI) et `MODELE`, son nom. Créez aussi le document que l'agent va lire :

```bash
echo "loyer 700, courses 300" > budget.txt
```

---

## 3. Agent LangChain ou LangGraph

Il faut l'option `langgraph`, qui installe l'instrumentation officielle d'OpenTelemetry pour LangChain :

```bash
uv add "agent-tracable[langgraph] @ git+https://github.com/floSa/Traceable-Agent@brique-tracabilite" langchain langchain-openai
```

```python
# agent_langgraph.py
import os

import traceable_agent as ta
from langchain.agents import create_agent
from langchain_openai import ChatOpenAI

ta.start("traces", service="assistant", instrument=["langgraph"])


def lire(chemin: str) -> str:
    """Lit un document."""
    with open(chemin, encoding="utf-8") as fichier:
        return fichier.read()


agent = create_agent(ChatOpenAI(model=os.environ["MODELE"]), [lire], name="lecteur")
question = "Que contient budget.txt ?"
etat = agent.invoke({"messages": [("user", question)]}, {"configurable": {"thread_id": "fil-1"}})
print(etat["messages"][-1].text)
```

C'est tout. `name=` donne son nom à l'agent dans la trace. `thread_id`, si vous en avez un, y est gardé comme numéro de conversation.

**Un outil refusé par un middleware apparaît quand même.** L'instrumentation ne crée pas d'étape pour lui, mais la brique compare ce que le modèle a demandé et ce qui a tourné. Elle signale « demandé, pas exécuté », avec le texte rendu au modèle. Pour un signal plus clair, « appel refusé » avec votre motif, déclarez le refus dans le middleware :

```python
from langchain.agents.middleware import wrap_tool_call
from langchain.messages import ToolMessage


@wrap_tool_call
def garde_fou(requete, executer):
    demande = requete.tool_call
    if ".." not in demande["args"].get("chemin", ""):
        return executer(requete)
    ta.not_run(demande["name"], "chemin interdit", args=demande["args"], id=demande["id"])
    return ToolMessage("REFUSÉ : chemin interdit", tool_call_id=demande["id"], name=demande["name"])


agent = create_agent(ChatOpenAI(model=os.environ["MODELE"]), [lire], middleware=[garde_fou], name="lecteur")
```

**Votre faux modèle de test peut être invisible.** L'instrumentation ignore un modèle sans nom. C'est le cas de `GenericFakeChatModel` : la trace dit alors « Aucun appel de modèle enregistré ». Les [exemples](../examples/commun.py) gardent `ChatOpenAI` et remplacent seulement le client HTTP.

---

## 4. Graphe LangGraph dessiné à la main

L'instrumentation voit les modèles et les outils, **pas vos nœuds**. Deux ajouts :

- `@ta.step` sur chaque nœud ;
- `ta.agent(...)` autour de l'appel du graphe, pour garder la question et la réponse finale.

```python
# graphe.py
import os
from typing import TypedDict

import traceable_agent as ta
from langchain_openai import ChatOpenAI
from langgraph.graph import END, START, StateGraph

ta.start("traces", service="questions-documents", instrument=["langgraph"])
modele = ChatOpenAI(model=os.environ["MODELE"])


class Etat(TypedDict):
    question: str
    passages: list[str]
    reponse: str


@ta.step
def chercher(etat: Etat) -> dict:
    with open("budget.txt", encoding="utf-8") as fichier:
        passages = [ligne for ligne in fichier if "loyer" in ligne]
    ta.check("la recherche trouve un passage", bool(passages))
    return {"passages": passages}


@ta.step
def rediger(etat: Etat) -> dict:
    consigne = f"Documents : {etat['passages']}\nQuestion : {etat['question']}"
    return {"reponse": modele.invoke(consigne).text}


graphe = StateGraph(Etat)
graphe.add_node("chercher", chercher)
graphe.add_node("rediger", rediger)
graphe.add_edge(START, "chercher")
graphe.add_edge("chercher", "rediger")
graphe.add_edge("rediger", END)
graphe = graphe.compile()

question = "Combien coûte le loyer ?"
with ta.agent("questions-documents", task=question) as execution:
    etat = graphe.invoke({"question": question})
    execution.output(etat["reponse"])
print(etat["reponse"])
```

**Pourquoi garder la réponse finale ?** Votre code a pu remplacer celle du modèle : message de secours, mise en forme, refus. Sans `execution.output(...)`, la trace montre ce que le modèle a dit, pas ce que l'utilisateur a lu.

Si un nœud lance un agent Pydantic AI, passez `instrument=["langgraph", "pydantic-ai"]`. L'agent se range sous son nœud. Un modèle LangChain appelé dans un nœud, lui, s'affiche **à côté** du nœud, pas dessous : c'est l'instrumentation officielle qui choisit sa place. L'ordre reste juste.

`@ta.step` accepte une fonction ordinaire ou `async`, mais refuse un générateur : décorez la fonction qui le consomme.

---

## 5. Deep Agents

Comme pour LangGraph. Le sous-agent se range sous l'outil `task` qui l'a appelé.

```bash
uv add "agent-tracable[langgraph] @ git+https://github.com/floSa/Traceable-Agent@brique-tracabilite" deepagents langchain-openai
```

```python
# agent_profond.py
import os

import traceable_agent as ta
from deepagents import create_deep_agent
from langchain_openai import ChatOpenAI

ta.start("traces", service="recherche", instrument=["langgraph"])


def lire(chemin: str) -> str:
    """Lit un document."""
    with open(chemin, encoding="utf-8") as fichier:
        return fichier.read()


agent = create_deep_agent(
    model=ChatOpenAI(model=os.environ["MODELE"]),
    subagents=[
        {
            "name": "lecteur",
            "description": "Lit les documents.",
            "system_prompt": "Lis le document demandé et rends son contenu.",
            "tools": [lire],
        }
    ],
    name="chef",
)
etat = agent.invoke({"messages": [("user", "Fais lire budget.txt par ton lecteur.")]})
print(etat["messages"][-1].text)
```

---

## 6. Pydantic AI

Rien à installer de plus : l'instrumentation est dans Pydantic AI.

```bash
uv add "pydantic-ai-slim[openai]"
```

```python
# agent_pydantic.py
import os

import traceable_agent as ta
from pydantic_ai import Agent, ModelRetry

ta.start("traces", service="assistant", instrument=["pydantic-ai"])

agent = Agent(f"openai-chat:{os.environ['MODELE']}", name="lecteur")


@agent.tool_plain
def lire(chemin: str) -> str:
    """Lit un document."""
    try:
        with open(chemin, encoding="utf-8") as fichier:
            return fichier.read()
    except FileNotFoundError:
        raise ModelRetry(f"{chemin} n'existe pas") from None


print(agent.run_sync("Que contient budget.txt ?").output)
```

- **Donnez un nom à chaque agent** (`name=`). Avec plusieurs agents, la trace est sinon difficile à lire.
- **Préférez `ModelRetry` à un texte d'erreur.** Le modèle reçoit le même message, et la trace marque l'outil en erreur. Si vous devez rendre un texte, ajoutez `ta.check(...)` : voir le [piège 2](#11-pièges-rencontrés).

---

## 7. Boucle écrite à la main

Quatre blocs suffisent :

| Bloc | Autour de quoi |
|---|---|
| `ta.agent(nom, task=question)` | toute l'exécution |
| `ta.model_call(modele, messages)` | chaque appel de modèle |
| `ta.tool_call(nom, args, id)` | chaque outil qui tourne vraiment |
| `ta.not_run(nom, motif)` | chaque outil que votre code refuse |

Exemple complet, avec le client `openai` :

```bash
uv add openai
```

```python
# boucle.py
import json
import os

import traceable_agent as ta
from openai import OpenAI

ta.start("traces", service="ma-boucle")
client, modele = OpenAI(), os.environ["MODELE"]


def lire(chemin: str) -> str:
    with open(chemin, encoding="utf-8") as fichier:
        return fichier.read()


OUTILS = {"lire": lire}
SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "lire",
            "description": "Lit un document.",
            "parameters": {
                "type": "object",
                "properties": {"chemin": {"type": "string"}},
                "required": ["chemin"],
            },
        },
    }
]


def demander(messages: list) -> dict:
    with ta.model_call(modele, messages) as appel:
        reponse = client.chat.completions.create(model=modele, messages=messages, tools=SCHEMAS)
        choix = reponse.choices[0]
        message = choix.message.model_dump(exclude_none=True)  # un dict, pas un objet
        appel.output(
            message.get("content"),
            tool_calls=message.get("tool_calls", ()),
            input_tokens=reponse.usage.prompt_tokens,
            output_tokens=reponse.usage.completion_tokens,
            finish_reason=choix.finish_reason,
        )
        return message


def executer(id: str, nom: str, args: dict) -> str:
    if nom not in OUTILS or ".." in args.get("chemin", ""):
        ta.not_run(nom, "outil inconnu ou chemin interdit", args=args, id=id)
        return "REFUSÉ"
    try:
        with ta.tool_call(nom, args, id) as outil:
            return outil.result(OUTILS[nom](**args))
    except Exception as erreur:  # déjà notée dans la trace
        return f"ERREUR : {erreur}"


def repondre(question: str) -> str:
    messages = [{"role": "user", "content": question}]
    with ta.agent("lecteur", task=question) as execution:
        for _ in range(10):
            message = demander(messages)
            messages.append(message)
            if not message.get("tool_calls"):
                execution.output(message["content"])
                return message["content"]
            for demande in message["tool_calls"]:
                fonction = demande["function"]
                sortie = executer(demande["id"], fonction["name"], json.loads(fonction["arguments"]))
                messages.append({"role": "tool", "tool_call_id": demande["id"], "content": sortie})
        raise RuntimeError("pas de réponse en 10 tours")


print(repondre("Que contient budget.txt ?"))
```

Trois points à ne pas manquer :

- **`tool_calls` attend des dictionnaires.** Avec les objets du kit `openai`, `appel.output` lève `AttributeError` et arrête votre agent. D'où le `model_dump(exclude_none=True)`.
- **Passez l'`id` de la demande**, au modèle comme à l'outil. C'est lui qui relie les deux quand plusieurs outils partent en même temps.
- **Une exception dans un bloc `with` est notée, puis relancée telle quelle.** Votre gestion d'erreurs ne change pas. Placez donc le `try` autour du bloc, pas dedans.

**Avec `async`**, rien ne change : les mêmes `with` entourent vos `await`, et `asyncio.gather` garde le bon parent. Seuls les fils d'exécution demandent une précaution ([piège 5](#11-pièges-rencontrés)).

Un modèle appelé en flux (*streaming*) : gardez le bloc ouvert jusqu'au dernier morceau, puis appelez `appel.output(...)` avec le texte assemblé.

La même boucle en HTTP direct, sans kit : [boucle_maison.py](../examples/boucle_maison.py).

---

## 8. Serveur MCP

Une ligne de chaque côté. Client et serveur écrivent chacun leur fichier ; l'identifiant de trace voyage dans le protocole, et la lecture réunit les deux.

Il faut FastMCP 3.4 ou plus : la version 2.14 n'émet aucune étape.

```bash
uv add "fastmcp>=4"
```

```python
# serveur.py
import traceable_agent as ta
from fastmcp import FastMCP

ta.start("traces", service="mcp-maths")
mcp = FastMCP("maths")


@mcp.tool
def doubler(x: int) -> int:
    """Double un nombre."""
    return 2 * x


if __name__ == "__main__":
    mcp.run(show_banner=False)
```

```python
# client.py
import asyncio
import sys

import traceable_agent as ta
from fastmcp import Client
from fastmcp.client.transports import PythonStdioTransport

ta.start("traces", service="client")


async def calculer() -> int:
    async with Client(PythonStdioTransport("serveur.py", python_cmd=sys.executable)) as serveur:
        with ta.agent("calcul", task="double 21") as execution:
            args = {"x": 21}
            with ta.tool_call("doubler", args) as outil:
                resultat = outil.result((await serveur.call_tool("doubler", args)).data)
            execution.output(str(resultat))
            return resultat


print(asyncio.run(calculer()))
```

- **`ta.tool_call` reste nécessaire chez le client** : FastMCP n'enregistre ni arguments ni résultat.
- **Même dossier de traces pour les deux**, sinon la lecture ne trouve pas le second fichier. Avec deux dossiers, donnez les deux fichiers à la commande.

Avec un modèle et plusieurs outils, en stdio ou en HTTP : [mcp_client.py](../examples/mcp_client.py) et [mcp_serveur.py](../examples/mcp_serveur.py).

---

## 9. Ajouter des contrôles métier

Le diagnostic voit les fautes de **déroulement**. Il ne voit pas une réponse fausse mais bien écrite. Sur un vrai modèle, il a manqué un mauvais choix d'outil, un calcul fait de tête et un outil bogué ([mesures](diagnostic.md#6-ce-que-le-diagnostic-trouve-et-manque)).

Seul votre code sait ce qui est plausible. `ta.check` note le résultat d'un contrôle :

```python
ta.check("taux plausible", 0 <= taux <= 100, f"{taux} %")   # vrai : réussi ; faux : signal
ta.check("ordre de grandeur", None, "colonne introuvable")  # None : non vérifiable, pas un échec
```

`ta.check` ne bloque rien. À vous de relancer le modèle ou d'arrêter.

Exemple réutilisable : tout nombre de la réponse doit venir de la question ou d'un outil. Il attrape un calcul fait de tête.

```python
# controle.py
import re

import traceable_agent as ta


def nombres(texte: str) -> set[str]:
    return set(re.findall(r"\d+(?:[.,]\d+)?", texte))


def controler_nombres(question: str, sorties_outils: list[str], reponse: str) -> None:
    connus = nombres(question).union(*map(nombres, sorties_outils))
    inconnus = nombres(reponse) - connus
    ta.check("nombres vus dans un outil", not inconnus, f"sans source : {sorted(inconnus)}")


if __name__ == "__main__":
    ta.start("traces", service="controle")
    question = "Combien fait 748391 fois 92847 ?"
    with ta.agent("calcul", task=question) as execution:
        reponse = "69485459177"  # écrit par le modèle, sans outil
        controler_nombres(question, [], reponse)
        execution.output(reponse)
```

Son défaut : il signale aussi un nombre juste mais reformulé, « 1 000 » au lieu de « 1000 » par exemple. Un contrôle qui se trompe souvent finit ignoré. Réglez-le sur vos données.

**Placez le contrôle dans l'exécution.** Avec LangGraph ou Pydantic AI, la trace se ferme quand `invoke` ou `run_sync` rend la main. Un contrôle fait après part dans un autre fichier. Entourez le tout :

```python
with ta.agent("assistant", task=question) as execution:
    etat = agent.invoke({"messages": [("user", question)]})
    reponse = etat["messages"][-1].text
    sorties = [m.text for m in etat["messages"] if m.type == "tool"]
    controler_nombres(question, sorties, reponse)
    execution.output(reponse)
```

---

## 10. Vérifier le branchement

Lancez votre agent une fois (`uv run python boucle.py`), puis demandez l'arbre de la dernière trace :

```bash
uv run traceable show "$(ls -t traces/*/*.jsonl | head -1)"
```

Pour `boucle.py`, avec un faux modèle nommé « faux » :

```text
Trace f035e70e1d77742f632914a025e815a5 : terminée, 4 étape(s)
   1  agent lecteur  36 ms
   2    modèle faux  32 ms
   3    outil lire  0 ms
   4    modèle faux  1 ms
```

| À vérifier | Sinon |
|---|---|
| **Un seul fichier** par exécution (deux avec un serveur MCP) | il manque `ta.agent(...)` autour ([piège 4](#11-pièges-rencontrés)) ou le contexte d'un fil ([piège 5](#11-pièges-rencontrés)) |
| Des lignes `modèle` **et** des lignes `outil` | instrumentation absente, ou modèle sans nom ([section 3](#3-agent-langchain-ou-langgraph)) |
| Les outils sont **sous** l'agent, pas à côté | même cause que les fichiers en trop |
| `traceable diagnose` n'affiche pas de ligne « à savoir » | elle dit ce que la trace ne contient pas |
| `git status` ne montre pas `traces/` | l'ajouter au `.gitignore` |

Provoquez ensuite **une panne** : un fichier qui n'existe pas, un outil interdit. Elle doit donner un signal. Sinon, votre code la rend sans doute comme un texte ordinaire.

---

## 11. Pièges rencontrés

Les pièges 1, 2, 7 et 8 viennent de deux branchements réels : un projet LangGraph et Pydantic AI, et une boucle maison. Le 3 vient du [moteur d'enquête](../examples/enquete/README.md). Les autres ont été reproduits en écrivant ce guide.

| N° | Problème | Cause | Solution |
|---|---|---|---|
| 1 | Aucun appel répété ou oublié n'est signalé, alors qu'il y en a | Le modèle demande l'outil **dans du texte** (du JSON ou du code dans sa réponse). La trace n'y voit qu'une phrase | Votre code sait lire ce texte : redonnez la demande à la trace, avec `appel.output(texte, tool_calls=[{"id": None, "name": "lire", "arguments": args}])` |
| 2 | Un outil échoue, et la trace dit qu'il a réussi | L'erreur est rendue **comme un texte** (« ERREUR SQL : … ») pour que le modèle la lise | `outil.error("…")` dans une boucle maison ; `ta.check("requête SQL", False, "…")` dans un outil LangGraph ou Pydantic AI |
| 3 | Une recherche ne trouve rien, sans signal | « aucune correspondance » est un texte, pas une liste vide | `ta.check("la recherche trouve", False)` |
| 4 | Un fichier par appel au lieu d'un par exécution | Rien n'entoure les appels | `with ta.agent(...)` autour de l'exécution |
| 5 | Des étapes manquent, dans un fichier à part | Un `ThreadPoolExecutor` ne transmet pas le contexte à ses fils | `fils.submit(contextvars.copy_context().run, travail)`, avec **une copie par tâche**. `fils.map` ne convient pas : la même copie servirait à plusieurs fils, d'où `RuntimeError: cannot enter context` |
| 6 | `Overriding of current TracerProvider is not allowed` | Le projet règle son propre OpenTelemetry **après** `ta.start` : son réglage est ignoré | Régler le vôtre d'abord. La brique s'y ajoute. Attention, cet export-là n'est pas masqué par elle |
| 7 | Les tests du projet écrivent des traces | `ta.start` est dans le code qu'ils appellent | En tête de `conftest.py` : `os.environ.setdefault("OTEL_SDK_DISABLED", "true")`. Cela éteint tout OpenTelemetry pendant les tests |
| 8 | La trace montre une bonne réponse, l'utilisateur en a lu une autre | Votre code a remplacé celle du modèle, ou lui a imposé une action | `execution.output(reponse_finale)`, et `ta.check(...)` là où le code prend la main |
| 9 | `ModuleNotFoundError: No module named 'opentelemetry.instrumentation'` | Option `langgraph` non installée | [Section 3](#3-agent-langchain-ou-langgraph) |

---

## 12. Les fonctions et leurs réglages

| Fonction | Rôle |
|---|---|
| `ta.start(folder="traces", service="agent", instrument=(), content="full", mask=None)` | Ouvre le journal. Un second appel change les réglages. Rend le journal ; `journal.last` est le dernier fichier fini |
| `ta.agent(name, task=None, conversation=None)` | Une exécution entière. `.output(texte)` : la réponse finale |
| `ta.model_call(model, messages=())` | Un appel de modèle. `.output(texte, tool_calls=(), input_tokens=None, output_tokens=None, finish_reason=None)` |
| `ta.tool_call(name, args=None, id=None)` | Un outil exécuté. `.result(valeur)` garde la valeur et la rend ; `.error("…")` note un échec sans exception |
| `ta.not_run(name, reason, kind="refused", args=None, id=None)` | Un outil demandé que votre code n'exécute pas. `kind` : `refused`, `repeated`, `budget` ou `limit` |
| `ta.check(name, passed, detail="")` | Un contrôle : `True`, `False`, ou `None` (non vérifiable) |
| `@ta.step` | Une étape libre : nœud de graphe, recherche, reclassement |

| Réglage de `start` | Défaut | Effet |
|---|---|---|
| `folder` | `"traces"` | Dossier des fichiers |
| `service` | `"agent"` | Nom de votre programme, repris dans le nom du fichier |
| `instrument` | aucun | `"langgraph"`, `"pydantic-ai"`, ou les deux |
| `content` | `"full"` | `"none"` : ne garder ni messages, ni arguments, ni résultats |
| `mask` | aucun | Une fonction `texte -> texte`, appliquée avant l'écriture |

`content` et `mask` sont détaillés dans [limites.md](limites.md#1-données-sensibles). Pour tout éteindre sans toucher au code : `OTEL_SDK_DISABLED=true`.
