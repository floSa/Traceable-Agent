"""Une trace en une page HTML, sans JavaScript ni ressource externe.

Tout texte vient d'un modele ou d'un outil : il est echappe, sans exception, et
la page interdit elle-meme tout script et tout appel reseau.
"""

from __future__ import annotations

import json
from datetime import datetime
from html import escape
from typing import Any

from traceable_agent import conventions as c
from traceable_agent.diagnose import Signal, blind_spots, diagnose, outcome
from traceable_agent.reader import Step, Trace

CSS = """
:root{color-scheme:light dark;--fond:#fff;--texte:#1c1c1a;--doux:#66645e;--trait:#dddad2;
--bloc:#f5f4f0;--signal:#a33a12;--signal-fond:#fdf0ea}
@media(prefers-color-scheme:dark){:root{--fond:#191918;--texte:#ecebe6;--doux:#a3a199;
--trait:#3a3936;--bloc:#242422;--signal:#ff9d73;--signal-fond:#38221a}}
*{box-sizing:border-box}
body{margin:0 auto;max-width:60rem;padding:1.25rem 1rem 4rem;background:var(--fond);
color:var(--texte);font:1rem/1.5 system-ui,sans-serif}
h1{font-size:1.35rem;margin:0;overflow-wrap:anywhere}h2{font-size:1.05rem;margin:2rem 0 .5rem}
p{margin:.35rem 0}.doux{color:var(--doux);font-size:.875rem}
a{color:inherit}ol.signaux{list-style:none;padding:0;margin:0}
.signaux li,.signal{background:var(--signal-fond);border-radius:6px;padding:.5rem .75rem;
margin:.4rem 0;overflow-wrap:anywhere}
.signaux b,.signal b{color:var(--signal)}
details.etape{border-top:1px solid var(--trait);margin-left:calc(var(--p)*1.1rem)}
summary{cursor:pointer;padding:.5rem 0;display:flex;gap:.6rem;align-items:baseline}
summary::before{content:"+";color:var(--doux);width:.7rem}details[open]>summary::before{content:"\\2212"}
summary:focus-visible,a:focus-visible{outline:2px solid var(--signal);outline-offset:2px}
summary .n{color:var(--doux);min-width:1.6rem;text-align:right;font-variant-numeric:tabular-nums}
summary .t{flex:1;min-width:0;overflow-wrap:anywhere}
summary .d{color:var(--doux);font-size:.875rem;white-space:nowrap}
.marque{color:var(--signal);font-weight:600}
.corps{padding:0 0 .75rem 2.2rem}.corps h3{font-size:.875rem;color:var(--doux);margin:.6rem 0 .2rem;
font-weight:600}
pre{background:var(--bloc);border-radius:6px;padding:.6rem .75rem;margin:0;white-space:pre-wrap;
overflow-wrap:anywhere;max-height:24rem;overflow:auto;font:.8125rem/1.5 ui-monospace,monospace}
:target{scroll-margin-top:1rem}:target>summary .t{text-decoration:underline}
@media(max-width:36rem){details.etape{margin-left:calc(var(--p)*.4rem)}.corps{padding-left:.4rem}}
"""


def render(trace: Trace) -> str:
    signals = diagnose(trace)
    by_step: dict[int, list[Signal]] = {}
    for signal in signals:
        by_step.setdefault(signal.step.number, []).append(signal)
    roots = trace.roots
    title = roots[0].title if roots else "trace"
    begin = min((s.start for s in trace.steps), default=0)
    when = datetime.fromtimestamp(begin / 1e9).strftime("%d/%m/%Y à %H:%M:%S")
    tokens = [
        sum(int(s.attributes.get(key) or 0) for s in trace.steps if s.kind == "model")
        for key in (c.TOKENS_IN, c.TOKENS_OUT)
    ]
    facts = [when, outcome(trace), f"{len(trace.steps)} étapes"]
    if roots and roots[0].seconds is not None:
        facts.append(duration(roots[0]))
    if any(tokens):
        facts.append(f"{tokens[0]} tokens lus, {tokens[1]} écrits")

    if signals:
        items = "".join(
            f'<li><a href="#e{s.step.number}">étape {s.step.number}</a> '
            f"<b>{escape(s.label)}</b> : {escape(s.detail)}</li>"
            for s in signals
        )
        summary = (
            f"<h2>{'1 signal' if len(signals) == 1 else f'{len(signals)} signaux'}, dans l'ordre du temps</h2>"
            f'<ol class="signaux">{items}</ol>'
            '<p class="doux">Un signal dit où regarder. Il ne dit pas pourquoi.</p>'
        )
    else:
        summary = "<h2>Aucun signal</h2><p>Cela ne prouve pas que la réponse est juste.</p>"
    notes = "".join(f'<p class="doux">À savoir : {escape(n)}</p>' for n in blind_spots(trace))

    seen: dict[int, set[str]] = {}
    depth: dict[int, int] = {}
    steps = []
    for step in trace.steps:
        depth[step.number] = depth[step.parent.number] + 1 if step.parent else 0
        steps.append(
            _step(step, depth[step.number], by_step.get(step.number, []), seen.setdefault(id(step.agent), set()))
        )
    return (
        '<!DOCTYPE html>\n<html lang="fr"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<meta http-equiv="Content-Security-Policy" '
        "content=\"default-src 'none'; style-src 'unsafe-inline'\">"
        f"<title>{escape(title)}</title><style>{CSS}</style></head><body>"
        f'<h1>{escape(title)}</h1><p class="doux">{escape(" · ".join(facts))}</p>'
        f'<p class="doux">trace {escape(trace.id)}</p>'
        f"{summary}{notes}<h2>Étapes</h2>{''.join(steps)}</body></html>\n"
    )


def duration(step: Step) -> str:
    if step.seconds is None:
        return "jamais finie"
    return f"{step.seconds * 1000:.0f} ms" if step.seconds < 1 else f"{step.seconds:.1f} s"


def _step(step: Step, depth: int, signals: list[Signal], seen: set[str]) -> str:
    body = "".join(
        f'<p class="signal"><b>{escape(s.label)}</b> : {escape(s.detail)}</p>' for s in signals
    )
    body += "".join(_block(title, value) for title, value in _content(step, seen))
    mark = ' <span class="marque">signal</span>' if signals else ""
    via = f" via {', '.join(step.via)}" if step.via else ""
    return (
        f'<details class="etape" id="e{step.number}" style="--p:{min(depth, 8)}"'
        f"{' open' if signals else ''}><summary>"
        f'<span class="n">{step.number}</span>'
        f'<span class="t">{escape(step.title + via)}{mark}</span>'
        f'<span class="d">{duration(step)}</span></summary>'
        f'<div class="corps">{body or "<p class=doux>Rien de plus.</p>"}</div></details>'
    )


def _content(step: Step, seen: set[str]) -> list[tuple[str, Any]]:
    a = step.attributes
    blocks: list[tuple[str, Any]] = []
    if step.kind in ("model", "agent"):
        # l'historique revient entier a chaque tour : ne montrer que le nouveau
        known = 0
        for message in step.messages(c.INPUT):
            key = _key(message)
            if step.kind == "model" and key in seen:
                known += 1
                continue
            seen.add(key)
            blocks += _message(message)
        if known:
            blocks.insert(0, (f"Messages déjà montrés plus haut : {known}", None))
        for message in step.messages(c.OUTPUT):
            seen.add(_key(message))
            if step.kind == "model":
                blocks += _message(message)
    if step.kind in ("tool", "decision"):
        for title, key in (("Arguments", c.ARGS), ("Résultat", c.RESULT), ("Motif", c.REASON)):
            if key in a:
                blocks.append((title, step.value(key)))
    if step.kind == "check":
        issue = {"pass": "réussi", "fail": "échoué"}.get(a.get(c.CHECK_LABEL), "non vérifiable")
        blocks.append((f"Issue : {issue}", a.get(c.CHECK_DETAIL)))
    if step.failed:
        blocks.append(("Erreur", f"{step.error} {step.message}".strip()))
    if any(k in a for k in (c.TOKENS_IN, c.TOKENS_OUT)):
        lus, ecrits = a.get(c.TOKENS_IN, "?"), a.get(c.TOKENS_OUT, "?")
        blocks.append((f"Tokens : {lus} lus, {ecrits} écrits", None))
    return blocks


ROLES = {"user": "Utilisateur", "assistant": "Réponse du modèle", "system": "Consigne"}


def _message(message: dict[str, Any]) -> list[tuple[str, Any]]:
    role = str(message.get("role", ""))
    blocks: list[tuple[str, Any]] = []
    for part in message.get("parts") or ():
        if not isinstance(part, dict):
            blocks.append((role, part))
        elif part.get("type") == "tool_call":
            blocks.append((f"Demande l'outil {part.get('name')}", part.get("arguments")))
        elif part.get("type") == "tool_call_response":
            blocks.append(("Résultat rendu au modèle", part.get("response", part.get("result"))))
        else:
            blocks.append((ROLES.get(role, role or "Message"), part.get("content", part)))
    return blocks


def _key(message: dict[str, Any]) -> str:
    """Un meme message, qu'il soit reponse d'un tour ou historique du suivant."""
    return json.dumps([message.get("role"), message.get("parts")], sort_keys=True, default=str)


def _block(title: str, value: Any) -> str:
    if value in (None, ""):
        return f"<h3>{escape(title)}</h3>"
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=2)
    return f"<h3>{escape(title)}</h3><pre>{escape(text)}</pre>"
