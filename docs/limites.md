# Données sensibles, limites, non testé

## 1. Données sensibles

**Une trace contient vos échanges en clair** : questions, réponses, arguments, résultats d'outils. C'est ce qui permet le diagnostic, et c'est aussi le risque.

| Ce que fait la brique | Ce qu'elle ne fait pas |
|---|---|
| Fichiers lisibles par vous seul (`0600`) | Pas de chiffrement |
| Clés et mots de passe courants masqués **avant** l'écriture | Elle ne reconnaît ni nom, ni adresse, ni numéro de téléphone |
| Envoi vers une plateforme sans contenu par défaut | Pas d'effacement automatique |
| Page HTML sans script ni appel réseau | La page contient aussi le contenu : même prudence que pour le fichier |

### Ce qui est masqué

- une valeur rangée sous un nom comme `api_key`, `password`, `secret`, `authorization` ou `access_token` ;
- les formes `Bearer …`, `Basic …`, `sk-…`, les jetons GitHub, les clés AWS `AKIA…`, et le mot de passe d'une adresse `https://nom:motdepasse@…`.

**Ce filtre n'est pas une garantie.** « password=hunter2 » est masqué ; « mot de passe : hunter2 » ne l'est pas, car les mots cherchés sont en anglais.

### Ajouter votre propre masque

```python
import re

import traceable_agent as ta


def sans_courriel(texte: str) -> str:
    return re.sub(r"[\w.+-]+@[\w-]+\.[\w.]+", "[courriel]", texte)


ta.start("traces", mask=sans_courriel)
```

La fonction reçoit chaque texte avant l'écriture. Si elle lève une exception, l'étape n'est pas écrite : rien ne sort en clair.

### Ne garder aucun contenu

```python
ta.start("traces", content="none")
```

Restent : les noms (agent, modèle, outil, contrôle), les durées, les tokens et le type des erreurs. Disparaissent : messages, arguments, résultats, motifs, messages d'erreur.

**Le prix** : les appels oubliés, répétés ou modifiés ne se voient plus. Les refus déclarés par `ta.not_run(...)` restent visibles, sans leur motif. Pour des données personnelles, c'est pourtant le bon réglage.

### À faire de votre côté

- `traces/` dans le `.gitignore` ;
- une purge régulière : `uv run traceable purge traces --older-than 30d` ;
- si votre projet a déjà son propre export OpenTelemetry, le protéger lui-même : la brique ne masque que ses fichiers.

Cette brique peut aider à tenir un journal. Elle ne rend pas un système conforme à l'AI Act ou au RGPD.

---

## 2. Limites

- **Une réponse fausse mais bien écrite ne se voit pas.** Mauvais outil, calcul de tête, outil bogué : rien. Seul un [contrôle métier](brancher.md#9-ajouter-des-contrôles-métier) les attrape.
- **Une consigne cachée dans un document peut encore tromper l'agent.** Sur six attaques neuves, le diagnostic n'en a repéré aucune ([mesures](consignes-cachees.md)).
- **Un signal n'est pas une cause.** Les règles ne classent pas les signaux par gravité.
- **Outils demandés dans du texte** : les répétitions et les oublis sont invisibles, sans avertissement ([piège 1](brancher.md#11-pièges-rencontrés)).
- **Les nœuds LangGraph dessinés à la main** n'apparaissent qu'avec `@ta.step`.
- **Les textes de plus de 64 Ko sont coupés.**
- **Les fichiers grossissent vite** sur une longue conversation ([mesures](ARCHITECTURE.md#7-coût)).
- **Pas de suivi en direct, pas de tableau de bord, pas de comparaison entre exécutions, pas de rejeu.**
- **Deux dépendances sont en bêta**, et le standard suivi est encore en développement. Des noms d'attributs peuvent changer.

---

## 3. Non testé

- Windows et macOS. Tout a tourné sous Linux.
- Un autre modèle que Qwen3.5-4B pour les [mesures du diagnostic](diagnostic.md#6-ce-que-le-diagnostic-trouve-et-manque).
- Les [consignes cachées](consignes-cachees.md) contre un autre modèle, ou écrites par un vrai attaquant. Rien ne dit non plus si un relecteur remarque la ligne piégée qu'on lui montre.
- Un service en production, avec de nombreux utilisateurs à la fois. Les tests couvrent seulement des exécutions parallèles dans un même processus.
- L'envoi vers MLflow, Opik, Phoenix ou le collecteur OpenTelemetry officiel. Seul Langfuse 4.83 a été essayé en vrai ; ailleurs, un faux collecteur local.
- Les autres cadres d'agents : OpenAI Agents SDK, CrewAI, AutoGen, LlamaIndex. Il n'y a pas de branchement prévu pour eux ; reste la [boucle à la main](brancher.md#7-boucle-écrite-à-la-main).
- Un ancien fichier de trace relu après un changement du standard.
