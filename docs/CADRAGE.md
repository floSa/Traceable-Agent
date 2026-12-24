# Choix et état de l'art

Pourquoi cette brique existe, ce qu'elle ne refait pas, et quand prendre autre chose. Le **comment** est dans [ARCHITECTURE.md](ARCHITECTURE.md).

## 1. Le manque de départ

Un agent LangGraph demande six outils. Un garde-fou en refuse un, un autre n'existe pas. Nous avons regardé ce que quatre capteurs en gardent (essai du 24 décembre 2026, avec un faux modèle) :

| Capteur | Outil en erreur | Appel refusé | Outil inconnu |
|---|---|---|---|
| Instrumentation officielle OpenTelemetry 1.4b0 | visible | **aucune étape** | **aucune étape** |
| OpenInference 0.1.94 | visible | étape vide, notée réussie | étape vide, notée réussie |
| LangSmith 0.18.3, export OpenTelemetry | visible | étape réussie, sans l'outil | étape réussie, sans l'outil |
| TraceSage 1.0.0 | visible | étape vide | étape vide |

L'information n'est pas perdue : elle est enfouie dans les messages du tour suivant. Il suffit de comparer ce que le modèle a **demandé** et ce qui a **tourné**. C'est l'apport principal de la brique.

## 2. Périmètre

**Elle fait** : un fichier par exécution, un diagnostic par règles, une page HTML, un export.

**Elle ne fait pas**, volontairement : serveur, base de données, tableau de bord, gestion de prompts, comparaison entre exécutions, rejeu, journal infalsifiable.

---

## 3. Décisions

### S'appuyer sur OpenTelemetry

- **Problème** : chaque cadre d'agent a sa façon de tracer.
- **Options** : un format maison, OpenInference (la convention d'Arize), OpenTelemetry.
- **Choix** : OpenTelemetry, plutôt qu'un format maison, parce que LangChain, Pydantic AI et FastMCP savent déjà l'émettre et que Langfuse sait le lire.
- **Limite** : ses conventions pour l'IA sont en développement. Tous les noms sont donc dans un seul fichier.

### Ajouter un vocabulaire pour les refus

- **Problème** : le standard ne dit pas comment noter un outil refusé. La question y est ouverte depuis avril 2026 [2].
- **Choix** : des attributs `traceable.*`, plutôt que de noter un refus comme un outil en erreur, parce que cela fausserait le compte des outils exécutés.
- **Limite** : une plateforme ne les comprend pas seule. L'export les traduit pour Langfuse.

### Écrire des fichiers, pas dans un serveur

- **Problème** : on veut comprendre une exécution sans rien installer d'autre.
- **Choix** : un fichier par exécution, plutôt qu'une base locale, parce qu'un fichier se copie, s'envoie, se supprime et survit à un arrêt brutal.
- **Limite** : pas de recherche dans mille exécutions. C'est le travail d'une plateforme.

### Garder le contenu par défaut

- **Problème** : le standard demande de ne pas garder les messages sans accord explicite [1]. Sans eux, le diagnostic ne voit plus que les erreurs déclarées.
- **Choix** : contenu gardé dans le fichier local, secrets masqués, mais **rien à l'export** sans `--with-content`.
- **Limite** : le masquage ignore les données personnelles. Voir [limites.md](limites.md#1-données-sensibles).

### Enregistrer toute la conversation à chaque tour

- **Problème** : chaque appel de modèle réécrit tout l'historique, et le fichier grossit vite.
- **Choix** : le garder quand même. Sur le banc TraceElephant, une trace complète améliore la recherche du fautif de 76 % au mieux, par rapport à une trace sans les entrées [4].
- **Limite** : [26 Mo pour 200 tours](ARCHITECTURE.md#7-coût).

### Des règles, pas un modèle

- **Problème** : trouver l'étape fautive est difficile, même pour les meilleurs modèles. En 2025, la meilleure méthode du banc Who&When la trouvait dans **14,2 %** des cas [3].
- **Choix** : des règles de code, plutôt qu'un modèle juge, parce qu'elles sont gratuites, répétables, et ne prétendent pas connaître la cause.
- **Alternative** : AgentRx fait vérifier des contraintes par du code, puis juger par un modèle, et annonce 75 % de mieux que les travaux précédents pour trouver l'étape [5]. La brique s'arrête à la première moitié.

### Une règle retirée après essai

« Réponse finale juste après un échec » faisait partie de la conception. Sur un vrai modèle, elle accusait à tort des réponses honnêtes, comme « je n'ai pas le droit de lire ce document ». Elle a été retirée.

---

## 4. État de l'art

Relevé le 24 décembre 2026.

**Le standard.** Les conventions OpenTelemetry pour l'IA générative ont leur dépôt depuis peu : version 0.1.0 le 21 novembre 2026 [1]. Agents, modèles, outils et MCP y sont décrits. Pour MCP, le passage de l'identifiant de trace entre client et serveur est réglé [6].

**Les plateformes.** Elles gardent, affichent et évaluent les traces de toute une équipe.

| Outil | Licence | À savoir |
|---|---|---|
| [Langfuse](https://github.com/langfuse/langfuse) | MIT, sauf ses dossiers `ee/` | Traces, prompts, évaluations. Reçoit de l'OpenTelemetry [7] |
| [Phoenix](https://github.com/Arize-ai/phoenix) | Elastic 2.0 | Traces et évaluations. En HTTP, protobuf seulement |
| [MLflow](https://github.com/mlflow/mlflow) | Apache-2.0 | Traces, et une détection de problèmes par un modèle [8] |
| [Opik](https://github.com/comet-ml/opik) | Apache-2.0 | Traces et évaluations |

**Les outils locaux**, plus proches de cette brique, et jeunes.

| Outil | Étoiles GitHub | À savoir |
|---|---|---|
| [TraceSage](https://github.com/kjgpta/tracesage) | 30 | Interface locale en direct ; LangGraph, Pydantic AI, OpenAI Agents SDK, CrewAI, MCP |
| [Maida](https://github.com/maida-ai/maida) | 32 | Détecte boucles et garde-fous, bloque une régression avant fusion |
| [AgentDebugX](https://github.com/AgentDebugX/AgentDebugX) | 78 | Diagnostic par règles et par modèle |
| [AgentRx](https://github.com/microsoft/AgentRx) | 181 | Contraintes vérifiées étape par étape, puis un modèle juge |

**La recherche.** Le meilleur score cité plus haut date de 2025. En juillet 2026, AgentDebugX annonce 28,8 % pour trouver à la fois l'agent et l'étape, sur le même banc, avec un modèle de 9 milliards de paramètres [9]. Le progrès est net, mais un diagnostic automatique se trompe encore le plus souvent. D'où la phrase de la page : « un signal dit où regarder, il ne dit pas pourquoi ».

---

## 5. Quand prendre autre chose

| Votre besoin | Prenez |
|---|---|
| Suivre une application en production, à plusieurs, avec recherche et historique | **Langfuse**. La brique sait y envoyer ses fichiers |
| Gérer des prompts, noter des réponses, comparer des versions | **Langfuse** ou une autre plateforme |
| Voir vos exécutions **en direct** dans un navigateur, sans rien héberger | **TraceSage** |
| Tracer OpenAI Agents SDK ou CrewAI en une ligne | **TraceSage** |
| Savoir ce qui a été refusé, oublié ou répété, dans un fichier que l'on garde | **Cette brique** |
| Arrêter une intégration continue quand un agent déraille | **Cette brique** (`traceable diagnose` rend le code 1), ou Maida |

Les deux se combinent : la brique pour le développement et les tests, une plateforme pour la production.

---

## 6. Sources

Consultées le 24 décembre 2026. Les articles ont été lus par leur résumé.

1. Conventions OpenTelemetry pour l'IA générative : https://github.com/open-telemetry/semantic-conventions-genai
2. Refus et garde-fous, encore ouverts : https://github.com/open-telemetry/semantic-conventions-genai/issues/95 et https://github.com/open-telemetry/semantic-conventions-genai/pull/427
3. *Which Agent Causes Task Failures and When?*, 2025 : https://arxiv.org/abs/2505.00212
4. *Seeing the Whole Elephant* (TraceElephant), 2026 : https://arxiv.org/abs/2604.22708
5. *AgentRx*, 2026 : https://arxiv.org/abs/2602.02475
6. MCP, identifiant de trace : https://modelcontextprotocol.io/seps/414-request-meta
7. Langfuse et OpenTelemetry : https://langfuse.com/integrations/native/opentelemetry
8. MLflow, détection de problèmes : https://www.mlflow.org/blog/issue-detection/
9. *AgentDebugX*, 2026 : https://arxiv.org/abs/2607.18754

Les versions et licences viennent des dépôts GitHub et de PyPI. Les essais de capteurs du §1 et l'envoi vers Langfuse ont été faits par nous.
