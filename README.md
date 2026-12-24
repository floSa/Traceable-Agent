# Traceable-Agent

Rendre un agent traçable : chaque exécution écrit un fichier, et une commande dit où regarder quand quelque chose s'est mal passé. Sans serveur, sans compte, sans modèle.

```
$ uv run traceable diagnose traces/2026-12-24/453a…_react-langgraph-2546050.jsonl
Trace 453a… : terminée, 4 signal(aux)
  étape 5    appel répété : lire, mêmes arguments et même résultat qu'à l'étape 3  <- premier signal
  étape 6    demandé, pas exécuté : lire({"chemin": "acces.txt"}) → REFUSÉ : document interdit
  étape 8    outil en erreur : lire : FileNotFoundError (vacances.txt)
  étape 9    demandé, pas exécuté : chercher_sur_le_web({"requete": "vacances"}) → Error: …
```

Un signal dit où regarder, pas pourquoi. **Aucun signal ne veut pas dire que la réponse est juste** : une réponse fausse mais bien formée ne se voit pas ici.

## Installer

```bash
uv add "agent-tracable @ /chemin/vers/Traceable-Agent"
uv add "agent-tracable[langgraph] @ /chemin/vers/Traceable-Agent"   # avec LangChain, LangGraph, Deep Agents
```

Le paquet s'appelle `agent-tracable`, car `traceable-agent` est pris sur PyPI par un autre produit. L'import reste `traceable_agent`. Python 3.12 ou plus.

## Brancher

| Votre agent | À ajouter | Exemple |
|---|---|---|
| LangGraph, LangChain, Deep Agents | `ta.start(instrument=["langgraph"])` | [react_langgraph.py](examples/react_langgraph.py), [deep_agent.py](examples/deep_agent.py) |
| Pydantic AI | `ta.start(instrument=["pydantic-ai"])` | |
| Boucle écrite à la main | `ta.agent`, `ta.model_call`, `ta.tool_call`, `ta.not_run` | [boucle_maison.py](examples/boucle_maison.py) |
| Serveur MCP (FastMCP 3.4 ou plus) | `ta.start()` des deux côtés, `ta.tool_call` côté client | [mcp_client.py](examples/mcp_client.py), [mcp_serveur.py](examples/mcp_serveur.py) |

```python
import traceable_agent as ta

ta.start("traces", service="mon-agent")

with ta.agent("mon-agent", task=question) as execution:
    with ta.model_call("chat", messages) as appel:
        reponse = ...
        appel.output(reponse.texte, tool_calls=reponse.outils)
    with ta.tool_call("lire", args, id) as outil:
        texte = outil.result(lire(**args))          # ou outil.error("...") s'il échoue sans lever
    ta.not_run("lire", "hors périmètre", args=args, id=id)   # refusé par votre code
    ta.check("taux plausible", False, "340 %")               # contrôle de votre code
    execution.output(reponse_finale)                         # ce que l'utilisateur a reçu
```

Trois habitudes qui changent tout, apprises en branchant de vrais projets :

- **une erreur rendue comme un texte** (« ERREUR SQL : … ») a l'air d'un succès : la déclarer avec `outil.error(...)` ou `ta.check(...)` ;
- **un résultat vide rendu comme un texte** (« aucune correspondance ») aussi : `ta.check("trouve quelque chose", False)` ;
- **garder la réponse finale** : votre code a pu remplacer celle du modèle.

`@ta.step` suit une fonction quelconque. Il en faut un sur les nœuds LangGraph dessinés à la main : l'instrumentation ne voit que les modèles et les outils.

Un fil d'exécution (`ThreadPoolExecutor`) ne reçoit pas le contexte tout seul : `fils.submit(contextvars.copy_context().run, travail)`.

## Lire

```bash
uv run traceable show <fichier>        # l'arbre des étapes
uv run traceable diagnose <fichier>    # les signaux ; code de sortie 1 s'il y en a
uv run traceable html <fichier>        # une page à ouvrir dans le navigateur
uv run traceable purge traces --older-than 30d
```

Un fichier `.open.jsonl` qui reste signale une exécution interrompue, ou encore en cours.

## Ce qui est enregistré

Les messages, arguments et résultats sont gardés **en clair**, dans des fichiers lisibles par vous seul. Les clés et mots de passe de forme courante sont masqués avant l'écriture ; ce filtre n'est pas une garantie, et il ne connaît pas les données personnelles. Pour les ajouter : `ta.start(mask=ma_fonction)`. Pour ne garder aucun contenu : `ta.start(content="none")`, mais le diagnostic ne voit alors plus les appels refusés ou répétés, sauf ceux que votre code déclare.

`traces/` doit être dans le `.gitignore` de votre projet. Pour que ses tests n'écrivent pas de traces : `OTEL_SDK_DISABLED=true`.

## Envoyer vers Langfuse ou un collecteur

Sans contenu par défaut ; `--with-content` pour tout envoyer. Essayé sur Langfuse 4.83 : arbre, tokens et erreurs s'affichent, les refus et contrôles échoués portent l'étiquette « Warning ». Une répétition ou un appel oublié n'y apparaît pas : ces signaux viennent de `traceable diagnose`.

```bash
uv run traceable export <fichier> --to http://localhost:4318
export OTEL_EXPORTER_OTLP_HEADERS="Authorization=Basic $(printf '%s' "$LANGFUSE_PUBLIC_KEY:$LANGFUSE_SECRET_KEY" | base64 -w0)"
uv run traceable export <fichier> --to http://localhost:3000/api/public/otel
```

## Essayer les exemples

Un faux modèle rejoue des réponses écrites d'avance, pannes comprises : ni clé, ni réseau.

```bash
uv sync
uv run python examples/react_langgraph.py
LLM_BASE_URL=http://127.0.0.1:8080/v1 LLM_MODEL=chat uv run python examples/react_langgraph.py   # vrai modèle
uv run pytest
```

[`examples/enquete/`](examples/enquete/README.md) est un cas réel : le moteur d'enquête qui occupait la racine de ce dépôt.

## Passer sur cette branche avec un dossier déjà utilisé

`git` ne déplace pas les fichiers qu'il ignore. Après le changement de branche, à la racine du dépôt :

```bash
mv .env examples/enquete/.env
mv investigations/*/ examples/enquete/investigations/
mv data/maxizoo.duckdb data/maxizoo_dictionnaire.md examples/enquete/data/
```

Les commandes `inv` se lancent ensuite depuis `examples/enquete/`.
