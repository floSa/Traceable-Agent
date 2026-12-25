# Format et architecture

Comment la brique est faite, et ce qu'il y a dans ses fichiers. Le **pourquoi** des choix est dans [CADRAGE.md](CADRAGE.md). Pour brancher un projet, voir [brancher.md](brancher.md).

## 1. Vue d'ensemble

```mermaid
flowchart LR
  A["Votre agent<br/>LangGraph, Pydantic AI,<br/>MCP ou boucle maison"] --> B["OpenTelemetry<br/>crée les étapes"]
  B --> C["Journal<br/>masque puis écrit"]
  C --> D[("traces/<br/>un fichier par exécution")]
  D --> E["Lecture<br/>refait l'arbre"]
  E --> F["Diagnostic<br/>règles sans modèle"]
  F --> G["Terminal<br/>ou page HTML"]
  D --> H["Export<br/>Langfuse, collecteur"]
```

[OpenTelemetry](https://opentelemetry.io/docs/concepts/signals/traces/) est le standard ouvert pour suivre ce que fait un programme. Il appelle une étape un *span*. La brique s'y ajoute comme un simple observateur : elle reçoit chaque étape à son début et à sa fin.

Deux conséquences :

- **Elle n'est jamais entre l'agent et son modèle.** Elle ne voit passer que des copies.
- **Une erreur d'écriture n'arrête pas l'agent.** Disque plein ou dossier interdit : l'erreur est comptée dans `journal.errors`, et écrite une seule fois dans les logs ([journal.py](../src/traceable_agent/journal.py#L147)). La trace est alors incomplète.

---

## 2. Les modules

| Fichier | Rôle |
|---|---|
| [api.py](../src/traceable_agent/api.py) | Les sept fonctions qu'un projet appelle |
| [instruments.py](../src/traceable_agent/instruments.py) | Active l'instrumentation existante de LangChain ou de Pydantic AI |
| [conventions.py](../src/traceable_agent/conventions.py) | Tous les noms d'attributs, à un seul endroit |
| [journal.py](../src/traceable_agent/journal.py) | Masque, coupe et écrit |
| [reader.py](../src/traceable_agent/reader.py) | Relit les fichiers et refait l'arbre |
| [diagnose.py](../src/traceable_agent/diagnose.py) | Les règles |
| [suspect.py](../src/traceable_agent/suspect.py) | Reconnaît un texte qui s'adresse à la machine |
| [html.py](../src/traceable_agent/html.py) | La page : sans JavaScript, sans ressource externe, tout texte échappé |
| [export.py](../src/traceable_agent/export.py) | L'envoi vers une plateforme |
| [cli.py](../src/traceable_agent/cli.py) | La commande `traceable` |

Pour ajouter une règle : `diagnose.py`. Pour ajouter un cadre d'agent : `instruments.py`. Si le standard change un nom : `conventions.py`.

---

## 3. Les fichiers

```text
traces/
└── 2026-12-24/
    ├── 159d0624…_essai-3215212.jsonl         les étapes finies
    └── 159d0624…_essai-3215212.open.jsonl    les étapes commencées
```

Le nom contient l'identifiant de la trace, le `service` et le numéro du processus.

- **Un fichier par exécution et par processus.** Un client et un serveur MCP écrivent chacun le leur. La lecture les réunit par l'identifiant ([reader.py](../src/traceable_agent/reader.py#L154)).
- **`.open.jsonl` disparaît quand tout est fini.** S'il reste, l'exécution a été interrompue, ou elle tourne encore. C'est ainsi qu'on retrouve l'outil en cours après un `kill -9`.
- **Droits réservés au propriétaire** : `0600` pour les fichiers, `0700` pour le dossier du jour.
- **Un texte de plus de 64 Ko est coupé**, avec sa taille d'origine et son empreinte SHA-256 ([journal.py](../src/traceable_agent/journal.py#L31)). Un JSON long est coupé texte par texte, pour rester lisible.

---

## 4. Le format d'une ligne

Chaque ligne d'un `.jsonl` est un envoi **OTLP JSON** complet, le format d'échange d'OpenTelemetry. Un outil qui connaît ce format peut la lire sans la brique. En voici une, allégée :

```json
{"resourceSpans": [{
  "resource": {"attributes": [{"key": "service.name", "value": {"stringValue": "essai"}}]},
  "scopeSpans": [{"spans": [{
    "traceId": "d8d1a85fc6d00e3ccb77c3dc08486690",
    "spanId": "3a40ee80d4315a4c",
    "name": "invoke_agent a",
    "startTimeUnixNano": "1798134151822746072",
    "endTimeUnixNano": "1798134151824641921",
    "attributes": [{"key": "gen_ai.operation.name", "value": {"stringValue": "invoke_agent"}}],
    "status": {}
  }]}]
}]}
```

`parentSpanId` s'y ajoute quand l'étape a un parent. C'est lui qui fait l'arbre.

Les lignes d'un `.open.jsonl` sont plus simples et propres à la brique : identifiants, nom, heure de début, et aucun contenu.

| Étape | Attributs principaux |
|---|---|
| Agent | `gen_ai.agent.name`, `gen_ai.conversation.id`, `gen_ai.input.messages`, `gen_ai.output.messages` |
| Appel de modèle | `gen_ai.request.model`, `gen_ai.input.messages`, `gen_ai.output.messages`, `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`, `gen_ai.response.finish_reasons` |
| Appel d'outil | `gen_ai.tool.name`, `gen_ai.tool.call.id`, `gen_ai.tool.call.arguments`, `gen_ai.tool.call.result` |
| Outil non exécuté | `traceable.decision`, `traceable.reason`, et le nom et les arguments de l'outil |
| Contrôle | `gen_ai.evaluation.name`, `gen_ai.evaluation.score.label` (`pass`, `fail`, `not_applicable`), `gen_ai.evaluation.explanation` |
| Étape libre | `traceable.step` |
| Toute erreur | `error.type`, et le message dans `status` |

`gen_ai.*` suit les conventions OpenTelemetry pour l'IA générative, version 0.1.0, **encore en développement**. `traceable.*` couvre ce qu'elles n'ont pas.

---

## 5. Comment la lecture trouve un appel oublié

Aucune instrumentation ne dit « cet outil a été demandé, mais n'a pas tourné ». La brique le déduit :

1. dans la réponse du modèle, prendre chaque outil demandé, avec son identifiant ;
2. chercher une étape d'outil, ou une décision `ta.not_run`, avec le même identifiant (ou le même nom s'il n'y en a pas), avant le tour suivant ;
3. rien trouvé : signaler `demandé, pas exécuté`, avec ce que le modèle a reçu au tour suivant.

**S'il n'y a pas de tour suivant, rien n'est signalé.** C'est peut-être une pause pour demander l'avis d'un humain, ou une réponse structurée, que Pydantic AI rend comme un faux appel d'outil.

Ce rapprochement se fait **agent par agent** : deux sous-agents ne se mélangent pas. Pour des branches parallèles, le tour suivant est celui qui reçoit les résultats demandés, pas le prochain dans le temps ([diagnose.py](../src/traceable_agent/diagnose.py#L159)).

Un appel MCP donne jusqu'à trois étapes imbriquées, une de votre code, une du client et une du serveur. La lecture n'en garde qu'une, avec `via <serveur>` ([reader.py](../src/traceable_agent/reader.py#L247)).

---

## 6. Envoyer vers Langfuse ou un collecteur

L'export relit un fichier déjà écrit, donc déjà masqué. **Sans contenu par défaut** : ajoutez `--with-content` pour envoyer aussi messages, arguments et résultats.

```bash
uv run traceable export <fichier> --to http://localhost:4318
```

Pour Langfuse, avec vos deux clés de projet dans l'environnement :

```bash
export OTEL_EXPORTER_OTLP_HEADERS="Authorization=Basic $(printf '%s' "$LANGFUSE_PUBLIC_KEY:$LANGFUSE_SECRET_KEY" | base64 -w0)"
uv run traceable export <fichier> --to http://localhost:3000/api/public/otel
```

(`base64 -w0` est la forme Linux ; sur macOS, `base64` seul.)

- `/v1/traces` est ajouté à l'adresse s'il manque.
- L'envoi est en OTLP **JSON** sur HTTP. Une plateforme qui n'accepte que le protobuf, comme Phoenix, demande un collecteur entre les deux.
- Les étapes jamais finies ne partent pas.
- Essayé sur Langfuse 4.83 : l'arbre, les tokens et les erreurs s'affichent. Un refus ou un contrôle échoué y porte l'étiquette « Warning ». Une répétition ou un appel oublié n'y apparaît pas : ces signaux viennent de `traceable diagnose`.

Deux retouches sont faites à l'envoi, jamais dans vos fichiers ([export.py](../src/traceable_agent/export.py#L76)) : les messages passent en texte JSON, que Langfuse affiche mieux, et un appel refusé change de préfixe, pour ne pas passer pour un outil exécuté.

---

## 7. Coût

Mesuré le 24 décembre 2026, sur une machine déjà chargée.

| Mesure | Valeur |
|---|---|
| Temps ajouté par appel de modèle, 4 Ko de messages | **0,32 ms** (médiane) |
| Temps ajouté par appel de modèle, 100 Ko de messages | **1,8 ms** (médiane) |
| Taille, 200 tours ajoutant 1 Ko chacun | **26 Mo** |
| Taille, 200 tours ajoutant 4 Ko chacun | **88 Mo** |

La taille grandit vite parce que chaque appel de modèle réenregistre toute la conversation. C'est voulu : voir [CADRAGE.md](CADRAGE.md#enregistrer-toute-la-conversation-à-chaque-tour). Rien n'est compressé, et rien ne s'efface tout seul : `traceable purge` le fait à la demande.

---

## 8. Tests

```bash
git clone -b brique-tracabilite https://github.com/floSa/Traceable-Agent && cd Traceable-Agent
uv sync
uv run pytest
```

**112 tests, sans modèle ni réseau extérieur.** Chaque panne provoquée doit donner le bon signal à la bonne étape, et rien d'autre. Une réponse fausse mais bien formée a son test aussi : il vérifie qu'aucun signal ne sort, pour que la limite reste écrite.

Le [moteur d'enquête](../examples/enquete/README.md) a sa propre suite, à lancer depuis son dossier.

---

## 9. Licences et composants

| Composant | Rôle | Licence |
|---|---|---|
| opentelemetry-sdk 1.46 | Crée les étapes | Apache-2.0 |
| opentelemetry-exporter-otlp-json-common 0.67b2 | Écrit une étape en OTLP JSON | Apache-2.0 |
| opentelemetry-instrumentation-genai-langchain 1.4b0 | Option `langgraph` | Apache-2.0 |
| LangChain, LangGraph, Deep Agents, Pydantic AI | Exemples et tests | MIT |
| FastMCP 4.2 | Exemples et tests | Apache-2.0 |
| httpx 0.29 | Exemples et tests | BSD-3-Clause |
| pytest 9.2 | Tests | MIT |
| **Ce projet** | La brique | MIT, Copyright (c) 2026 floSa ([LICENSE](../LICENSE)) |

L'encodeur JSON et l'instrumentation de LangChain sont encore en **bêta**. Leurs versions sont bornées dans [pyproject.toml](../pyproject.toml).
