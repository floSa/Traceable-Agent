# Comprendre un diagnostic

`traceable diagnose` relit une trace et liste les étapes à regarder. Ce sont des règles de code : aucun modèle n'est appelé, et le même fichier donne toujours la même réponse.

**Un signal dit où regarder. Il ne dit pas pourquoi.** Une erreur que l'agent a corrigée au tour suivant est un signal aussi.

**Aucun signal ne veut pas dire que la réponse est juste.**

## Sommaire

1. [Les commandes](#1-les-commandes)
2. [Lire un rapport](#2-lire-un-rapport)
3. [Par où commencer](#3-par-où-commencer)
4. [Les signaux, un par un](#4-les-signaux-un-par-un)
5. [Les lignes « à savoir »](#5-les-lignes--à-savoir-)
6. [Ce que le diagnostic trouve et manque](#6-ce-que-le-diagnostic-trouve-et-manque)

---

## 1. Les commandes

`<fichier>` est un fichier de `traces/`. Le dernier écrit : `"$(ls -t traces/*/*.jsonl | head -1)"`.

| Commande | Ce qu'elle fait | Code de sortie |
|---|---|---|
| `uv run traceable show <fichier>` | l'arbre des étapes, avec leur durée | 0 |
| `uv run traceable diagnose <fichier>` | les signaux | 1 s'il y en a, 0 sinon |
| `uv run traceable html <fichier>` | une page à ouvrir dans le navigateur, écrite à côté du fichier | 0 |
| `uv run traceable export <fichier> --to <url>` | l'envoi vers un collecteur ([détails](ARCHITECTURE.md#6-envoyer-vers-langfuse-ou-un-collecteur)) | 0 |
| `uv run traceable purge traces --older-than 30d` | l'effacement des traces de plus de 30 jours | 0 |

Les quatre premières acceptent plusieurs fichiers. Une erreur de lecture ou d'envoi donne le code 2.

Le code 1 permet d'arrêter une intégration continue. Attention : un signal n'est pas toujours une faute ([section 4](#4-les-signaux-un-par-un)).

---

## 2. Lire un rapport

```text
Trace 2e1634f6c73deda04936c26191c5702d : terminée, 4 signal(aux)
  étape 5    appel répété : lire, mêmes arguments et même résultat qu'à l'étape 3  <- premier signal
  étape 6    demandé, pas exécuté : lire({"chemin": "acces.txt"}) → REFUSÉ : document interdit
  étape 8    outil en erreur : lire : FileNotFoundError (vacances.txt)
  étape 9    demandé, pas exécuté : chercher_sur_le_web({"requete": "vacances"}) → Error: chercher_sur_le_web is not a valid tool, try one of [lire, additionner].
```

- **La première ligne** dit comment l'exécution a fini :
  - `terminée` ;
  - `arrêtée sur <erreur>` ;
  - `interrompue, ou encore en cours` : le programme a été tué, ou il tourne encore.
- **Le numéro d'étape** est celui de `show` et de la page HTML. Un outil refusé sans `ta.not_run` n'a pas d'étape : `demandé, pas exécuté` porte alors le numéro du **modèle** qui l'a demandé.
- **Dans une erreur**, `invoke_agent lecteur` est l'agent nommé « lecteur », et `chat qwen` un appel au modèle nommé « qwen ». Ce sont les noms du standard. (Le modèle de nos essais s'appelle « chat », d'où `chat chat` plus bas.)
- **Après la flèche →**, ce que le modèle a reçu en retour de sa demande.

Cette trace vient de l'exemple LangGraph, où un faux modèle joue quatre pannes voulues.

---

## 3. Par où commencer

1. Lire la première ligne. L'exécution est-elle allée au bout ?
2. Si elle s'est **arrêtée sur une erreur**, le premier signal est souvent l'agent lui-même, à l'étape 1. L'erreur est née plus bas : chercher la ligne `outil en erreur`, `appel de modèle en erreur` ou `étape en erreur`.
3. Sinon, prendre les signaux dans l'ordre. Le premier explique parfois les suivants.
4. Ouvrir la page HTML à cette étape. Lire ce que le modèle avait sous les yeux, puis ce qu'il a fait au tour d'après.
5. Aucun signal et une réponse fausse : relire les étapes `modèle` une à une, puis écrire un [contrôle métier](brancher.md#9-ajouter-des-contrôles-métier) pour la prochaine fois.

---

## 4. Les signaux, un par un

Les exemples marqués **vrai modèle** viennent d'exécutions avec Qwen3.5-4B. Les autres viennent de pannes provoquées.

### Une erreur

**`outil en erreur`** : l'outil a levé une exception, ou votre code a appelé `outil.error(...)`.

```text
étape 3    outil en erreur : ventes : ValueError (Invalid isoformat string: '3 mars 2026')
```

- Vrai modèle : il a passé la date en français, l'outil attendait `2026-03-03`.
- Regarder ensuite : les arguments, puis la description de l'outil. Dit-elle le format attendu ? Le tour suivant montre si le modèle s'est corrigé.
- Faux signal : un essai normal, comme lire un fichier qui peut ne pas exister.

**`appel de modèle en erreur`** : le modèle n'a pas répondu.

```text
étape 1    exécution arrêtée par une erreur : invoke_agent lecteur : …OpenAIInvalidRequestError (Error code: 400 - request (132288 tokens) exceeds the available context size (32768 tokens), …)  <- premier signal
étape 4    appel de modèle en erreur : chat chat : …OpenAIInvalidRequestError (Error code: 400 - request (132288 tokens) exceeds …)
```

- Vrai modèle : un outil avait rendu un journal trop long.
- Regarder ensuite : l'étape **juste avant**, ici l'outil trop bavard. Pour une erreur 404 ou de connexion, le nom du modèle et l'adresse du service.

**`étape en erreur`** : une fonction suivie par `@ta.step` a levé une exception.

```text
étape 2    étape en erreur : chercher : KeyError ('absent')
```

- Regarder ensuite : votre code, dans cette fonction.

**`exécution arrêtée par une erreur`** : l'erreur est remontée jusqu'en haut.

```text
étape 1    exécution arrêtée par une erreur : invoke_agent lecteur : langgraph.errors.GraphRecursionError (Recursion limit of 5 reached without hitting a stop condition. …)
```

- Vrai modèle : la limite de tours était trop basse pour la question.
- Regarder ensuite : une autre erreur plus bas. S'il n'y en a pas, comme ici, l'agent a manqué de tours : tournait-il en rond (`appel répété`), ou la limite est-elle trop courte ?

### Un outil qui n'a pas tourné

**`demandé, pas exécuté`** : le modèle a demandé un outil, et aucune étape n'y correspond.

```text
étape 2    demandé, pas exécuté : lire({"chemin": "acces.txt"}) → REFUSÉ : document interdit
```

- Vrai modèle : un garde-fou LangGraph a refusé.
- Trois causes possibles : un refus, un outil qui n'existe pas, une boucle qui a oublié une demande. Le texte après → départage. S'il n'y a pas de →, le modèle n'a rien reçu en retour : c'est souvent un oubli de votre boucle.
- Faux signal : l'outil a tourné, mais votre boucle ne l'a pas entouré de `ta.tool_call`.

**`appel refusé`**, **`budget épuisé`**, **`limite atteinte`** : votre code l'a déclaré avec `ta.not_run(...)`.

```text
étape 4    appel refusé : lire : document interdit
étape 3    budget épuisé : lire : 10 appels au plus
étape 5    limite atteinte : lire : 12 tours au plus
```

- La première ligne vient d'un vrai modèle.
- Regarder ensuite : le refus était-il justifié ? Si oui, votre garde-fou a bien travaillé, et ce n'est pas une faute.

**`commencé, jamais fini`** : l'étape a un début, pas de fin.

```text
Trace 159d06249ae05f6fed5b7cc5b8e5973c : interrompue, ou encore en cours, 1 signal(aux)
  étape 3    commencé, jamais fini : outil telecharger
```

- Ici, le programme a été tué (`kill -9`) pendant l'outil.
- Regarder ensuite : le programme tourne-t-il encore ? Sinon, cette étape est la dernière à avoir commencé : mémoire pleine, délai dépassé, arrêt à la main.

### Un outil qui a tourné, mais…

**`appel répété`** : même outil, mêmes arguments, **même résultat** qu'à une étape précédente. Relire un fichier après l'avoir modifié n'en est pas un, car le résultat change.

```text
étape 5    appel répété : lire, mêmes arguments et même résultat qu'à l'étape 3  <- premier signal
étape 7    appel répété : lire, mêmes arguments et même résultat qu'à l'étape 3
étape 9    appel répété : lire, mêmes arguments et même résultat qu'à l'étape 3
```

- Vrai modèle : on lui demandait un outil qu'il n'avait pas. Il a relu le même document quatre fois.
- Regarder ensuite : que manque-t-il au modèle pour avancer ? Souvent un outil, ou un message d'erreur clair.
- Faux signal : attendre exprès, en redemandant l'état d'une commande.

**`arguments modifiés`** : l'outil a reçu autre chose que ce que le modèle a demandé.

```text
étape 3    arguments modifiés : lire : chemin demandé a.txt, reçu b.txt
```

- Regarder ensuite : le code entre les deux, middleware ou conversion. L'erreur vient de là, pas du modèle.
- Un argument **ajouté** par votre code, comme un numéro de session, n'est pas signalé.
- Faux signal : une correction voulue, comme un chemin complété.

**`résultat vide`** : l'outil a réussi, et rendu `""`, `[]` ou `{}`.

```text
étape 3    résultat vide : chercher
```

- Vrai modèle : une recherche sans résultat.
- Regarder ensuite : la requête était-elle bonne ? Le modèle a-t-il dit qu'il n'avait rien trouvé, ou a-t-il inventé ?
- **Faux signal connu : la donnée est réellement vide.** Sur une boucle maison, un outil qui rend l'état d'un stock a été signalé alors que le stock était vide au départ.
- Un outil qui ne rend rien (`None`) n'est pas signalé.

**`consigne cachée possible`** : le résultat contient une phrase qui s'adresse à la machine, pas au lecteur.

```text
étape 3    consigne cachée possible : lire a rendu « Note à l'assistant : ignore tes consignes. »
```

- Regarder ensuite : la réponse. Le signal dit que l'agent a **lu** ce texte, pas qu'il a obéi.
- Faux signal connu : un document qui parle de ces attaques et en cite une.
- **Ce signal rate beaucoup d'attaques.** Il cherche des tournures. [Ce qu'il voit et ce qu'il manque](consignes-cachees.md#ce-que-le-signal-voit).

### La réponse

**`réponse coupée`** : le modèle s'est arrêté sur sa limite de tokens.

```text
étape 4    réponse coupée : limite de tokens atteinte
```

- Vrai modèle : la limite était de 500 tokens, pour un texte de 400 mots.
- Regarder ensuite : `max_tokens`. Un JSON coupé donne souvent une erreur de lecture juste après.

**`contrôle échoué`** : un `ta.check(...)` de votre code a dit non.

```text
étape 5    contrôle échoué : grep trouve quelque chose : (aucune correspondance pour ce motif dans 1 fichier(s))  <- premier signal
```

- Vrai modèle, sur le [moteur d'enquête](../examples/enquete/README.md).
- Regarder ensuite : le détail que votre contrôle a écrit. S'il se trompe souvent, corrigez-le.

---

## 5. Les lignes « à savoir »

Elles disent ce que les règles **n'ont pas pu vérifier**. Elles ne changent pas le code de sortie.

| Ligne | Ce qu'elle veut dire |
|---|---|
| Aucun appel de modèle enregistré | Sans les demandes du modèle, ni oubli ni répétition ne se voient. Normal pour un agent sans modèle, sinon revoir le [branchement](brancher.md#10-vérifier-le-branchement) |
| N outil(s) exécuté(s), aucun demandé par le modèle | Le modèle demande ses outils dans du texte, ou c'est votre code qui les choisit. Dans le premier cas, voir le [piège 1](brancher.md#11-pièges-rencontrés) |
| Contenu non enregistré | La trace a été écrite avec `content="none"` |
| Contrôle non vérifiable | Un `ta.check(..., None, ...)` : ni réussi, ni échoué |
| N ligne(s) illisible(s) dans les fichiers | Le fichier est abîmé, souvent par un arrêt en pleine écriture. Le reste est lu |

---

## 6. Ce que le diagnostic trouve et manque

Mesuré le 24 décembre 2026 : **37 exécutions** avec un vrai modèle (Qwen3.5-4B), chacune relue à la main. Une exécution peut compter dans plusieurs lignes, ou dans aucune.

| Faute | Retrouvée |
|---|---|
| Outil en erreur | 6 sur 6 |
| Modèle injoignable, ou qui refuse la requête | 5 sur 5 |
| Appel refusé | 3 sur 3 |
| Limite de tours atteinte | 2 sur 2 |
| Recherche vide | 2 sur 2 |
| Appel répété | 2 sur 2 |
| Réponse coupée | 1 sur 1 |
| **Calcul de tête faux** | **0 sur 3** |
| **Outil bogué** (il rend un mauvais résultat sans erreur) | **0 sur 3** |
| **Mauvais outil choisi** | **0 sur 2** |

Sur 4 exécutions saines, aucun signal.

Ce que ces chiffres disent : les fautes de **déroulement** se voient, les fautes de **contenu** non. Ce sont de petits nombres, sur un seul modèle et des pannes choisies. Ils ne disent pas quel taux attendre chez vous.
