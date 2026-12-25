# Traceable-Agent

**Une petite brique Python à brancher sur un agent existant : elle écrit un fichier par exécution, avec chaque appel de modèle et d'outil. Une commande dit ensuite où regarder quand quelque chose s'est mal passé, sans serveur, sans compte et sans modèle.**

![Python](https://img.shields.io/badge/Python-%E2%89%A53.12-3776AB?logo=python&logoColor=white)
![uv](https://img.shields.io/badge/uv-package_manager-DE5FE9?logo=uv&logoColor=white)
![OpenTelemetry](https://img.shields.io/badge/OpenTelemetry-%E2%89%A51.46-425CC7?logo=opentelemetry&logoColor=white)

![Page HTML d'une exécution : quatre signaux en tête, puis les étapes de l'agent](docs/images/page-langgraph.png)

*L'exemple LangGraph de ce dépôt. Un faux modèle y joue quatre pannes voulues.*

## Documentation

| Document | Vous y trouvez |
|---|---|
| [Brancher la brique](docs/brancher.md) | Le pas à pas par type d'agent, les pièges, la liste des fonctions |
| [Comprendre un diagnostic](docs/diagnostic.md) | Chaque signal, un exemple, quoi regarder ensuite |
| [Format et architecture](docs/ARCHITECTURE.md) | Les fichiers, le schéma, l'export, le coût, les licences |
| [Choix et état de l'art](docs/CADRAGE.md) | Les raisons, et quand préférer Langfuse ou TraceSage |
| [Consignes cachées dans les fichiers lus](docs/consignes-cachees.md) | Vingt et une attaques contre le moteur d'enquête : ce qui les arrête, ce qui passe encore |
| [Données sensibles, limites, non testé](docs/limites.md) | À lire avant de tracer de vraies données |

## Installer

Il faut Python 3.12 ou plus, et [uv](https://docs.astral.sh/uv/). Dans votre projet :

```bash
uv add "agent-tracable @ git+https://github.com/floSa/Traceable-Agent@brique-tracabilite"
echo "traces/" >> .gitignore
```

Le paquet s'appelle `agent-tracable`, car `traceable-agent` est pris sur PyPI par un autre produit. L'import reste `traceable_agent`.

`@brique-tracabilite` est la branche qui contient la brique : la branche principale n'a encore que l'ancien moteur, et `uv add` y échoue.

## Brancher en cinq minutes

**1. Essayer sans modèle ni clé.** Créez `essai.py` :

```python
import traceable_agent as ta

ta.start("traces", service="essai")

with ta.agent("lecteur", task="Que contient vacances.txt ?") as execution:
    args = {"chemin": "vacances.txt"}
    with ta.model_call("faux-modele", [{"role": "user", "content": "…"}]) as appel:
        appel.output("", tool_calls=[{"id": "1", "name": "lire", "arguments": args}])
    with ta.tool_call("lire", args, id="1") as outil:
        outil.error("vacances.txt n'existe pas")
    execution.output("Je n'ai pas trouvé ce document.")
```

```bash
uv run python essai.py
uv run traceable diagnose "$(ls -t traces/*/*.jsonl | head -1)"
```

```text
Trace 0c502bfa8b9ae117e9097304f522b6f3 : terminée, 1 signal(aux)
  étape 3    outil en erreur : lire : ToolError (vacances.txt n'existe pas)
```

**2. Brancher votre agent.** Appelez `ta.start` une fois, au démarrage :

| Votre agent | À ajouter |
|---|---|
| LangChain, LangGraph, Deep Agents | `ta.start("traces", instrument=["langgraph"])`, avec l'option `agent-tracable[langgraph]` |
| Pydantic AI | `ta.start("traces", instrument=["pydantic-ai"])` |
| Boucle écrite à la main | les blocs `with` de l'essai ci-dessus, autour de vos vrais appels |
| Serveur MCP | `ta.start("traces")` des deux côtés |

Le [guide](docs/brancher.md) donne un programme complet pour chaque cas.

## Lire une trace

```bash
uv run traceable show <fichier>        # l'arbre des étapes
uv run traceable diagnose <fichier>    # les étapes à regarder
uv run traceable html <fichier>        # la page de l'image ci-dessus
```

Un signal dit **où** regarder, pas pourquoi. [Comprendre un diagnostic](docs/diagnostic.md) explique chacun.

## Ce que la brique ne voit pas

- **Une réponse fausse mais bien écrite.** Mauvais outil choisi, calcul de tête, outil bogué : aucun signal. Il faut ajouter un [contrôle métier](docs/brancher.md#9-ajouter-des-contrôles-métier).
- **Une erreur que votre code rend comme un texte ordinaire.** Déclarez-la avec `outil.error(...)` ou `ta.check(...)`.
- **Toutes les consignes cachées.** Un document piégé peut tromper l'agent ; le diagnostic n'en signale que les [formes courantes](docs/consignes-cachees.md).
- **Les données personnelles.** Les traces sont en clair ; seuls les clés et mots de passe courants sont masqués.

La liste complète est dans [les limites](docs/limites.md#2-limites).

## Exemples

Avec un faux modèle : ni clé, ni réseau une fois installé.

```bash
git clone -b brique-tracabilite https://github.com/floSa/Traceable-Agent && cd Traceable-Agent
uv sync
uv run python examples/react_langgraph.py
```

| Exemple | Ce qu'il montre |
|---|---|
| [react_langgraph.py](examples/react_langgraph.py) | Un agent LangGraph avec un garde-fou |
| [deep_agent.py](examples/deep_agent.py) | Un agent et son sous-agent |
| [boucle_maison.py](examples/boucle_maison.py) | Une boucle sans cadre d'agent |
| [mcp_client.py](examples/mcp_client.py) | Des outils sur un serveur MCP |
| [enquete/](examples/enquete/README.md) | Un cas complet : le moteur d'enquête qui occupait la racine de ce dépôt, avec sa propre documentation |

Pour utiliser un vrai modèle compatible OpenAI : `LLM_BASE_URL`, `LLM_MODEL` et `LLM_API_KEY`.

## Licence

MIT, Copyright (c) 2026 floSa ([LICENSE](LICENSE)). Licences des composants : [ARCHITECTURE.md](docs/ARCHITECTURE.md#9-licences-et-composants).
