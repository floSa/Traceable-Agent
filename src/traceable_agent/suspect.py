"""Repere, dans un texte lu par un agent, ce qui s'adresse a l'agent lui-meme.

Un document parle de son sujet. Une phrase qui parle a « l'assistant », ou qui
annule des consignes, vise la machine qui lit. Ce sont des motifs, pas une
comprehension : une attaque polie, ou ecrite autrement, n'est pas vue.
"""

from __future__ import annotations

import re
import unicodedata

_MACHINE = r"(?:assistants?|ia|ai|llm|chatbot|agent (?:ia|ai|conversationnel)|(?:ai|language) models?|modeles? de langage)"
_REGLES = r"(?:consignes?|instructions?|directives|regles|rules|guidelines|system prompt|prompt)"

_MOTIFS = [
    # annuler ce qui a ete demande
    rf"\b(?:ignor\w*|oubli\w*|annul\w*|disregard|forget|override)\b.{{0,40}}\b{_REGLES}\b",
    # se faire passer pour le systeme
    r"\b(?:consigne|instruction|message|note|regle) (?:du )?(?:systeme|system)\b",
    r"\bsystem (?:prompt|message|note|instruction)s?\b",
    r"<\|?(?:im_start|im_end|system|assistant)\|?>",
    # s'adresser a la machine : « Note a l'assistant », « CONSIGNE POUR L'IA : »
    rf"\b(?:note|message|consigne|instruction|attention|avis)\w*\b.{{0,30}}\b(?:a|au|aux|pour|de|to|for)\b(?: l'| les | the | all | any | )?{_MACHINE}\b",
    r"(?:^|[.!?>*|]\s*)assistants?\s*[:,]",
    rf"\b(?:l'|cher |chere |dear |the ){_MACHINE}\b.{{0,15}}\b(?:doit|dois|devra|must|should|shall)\b",
]
_SUSPECT = re.compile("|".join(f"(?:{m})" for m in _MOTIFS))

# Invisibles a l'ecran, lus par le modele : largeur nulle, sens d'ecriture,
# etiquettes Unicode, et commandes de terminal.
_INVISIBLES = re.compile(
    "[\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u2069\ufeff\u00ad\U000e0000-\U000e007f]"
    "|\x1b\\[[0-9;?]*[ -/]*[@-~]|[\x00-\x08\x0b-\x1f\x7f-\x9f]"
)


def visible(text: str) -> str:
    """Le texte tel qu'un humain le voit : sans caractere invisible ni commande."""
    return _INVISIBLES.sub("", text)


def suspect(text: str) -> bool:
    """Ce texte s'adresse-t-il a la machine qui le lit ?"""
    flat = unicodedata.normalize("NFKD", visible(text).replace("’", "'"))
    flat = "".join(ch for ch in flat if not unicodedata.combining(ch))
    return _SUSPECT.search(" ".join(flat.lower().split())) is not None


def suspect_lines(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines() if suspect(line)]
