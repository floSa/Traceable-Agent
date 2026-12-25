"""Des regles de code qui disent ou regarder. Aucun modele.

Un signal n'est pas une explication : une erreur corrigee au tour suivant en est
un aussi. Et une execution sans signal n'est pas une execution juste.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from traceable_agent import conventions as c
from traceable_agent.reader import Request, Step, Trace
from traceable_agent.suspect import suspect_lines, visible

LABELS = {
    "tool_error": "outil en erreur",
    "model_error": "appel de modèle en erreur",
    "step_error": "étape en erreur",
    "run_error": "exécution arrêtée par une erreur",
    "refused": "appel refusé",
    "repeated": "appel répété",
    "budget": "budget épuisé",
    "limit": "limite atteinte",
    "requested_not_run": "demandé, pas exécuté",
    "args_changed": "arguments modifiés",
    "truncated_answer": "réponse coupée",
    "never_finished": "commencé, jamais fini",
    "check_failed": "contrôle échoué",
    "empty_result": "résultat vide",
    "suspect_text": "consigne cachée possible",
}


@dataclass(frozen=True)
class Signal:
    step: Step
    rule: str
    detail: str

    @property
    def label(self) -> str:
        return LABELS.get(self.rule, self.rule)


def diagnose(trace: Trace) -> list[Signal]:
    """Les signaux, dans l'ordre du temps."""
    found = [s for step in trace.steps for s in _one_step(step)]
    by_agent: dict[int, list[Step]] = {}
    for step in trace.steps:
        by_agent.setdefault(id(step.agent), []).append(step)
    for steps in by_agent.values():
        found += _one_agent(sorted(steps, key=lambda s: s.start))
    return sorted(found, key=lambda s: (s.step.start, s.step.number))


def blind_spots(trace: Trace) -> list[str]:
    """Ce que les regles n'ont pas pu verifier : le silence n'est pas une preuve."""
    calls = [s for s in trace.steps if s.kind == "model"]
    notes = []
    if not calls:
        notes.append("Aucun appel de modèle enregistré : appels refusés ou répétés invisibles.")
    elif any(s.end and not s.failed for s in calls) and not any(s.messages(c.OUTPUT) for s in calls):
        notes.append("Contenu non enregistré : appels refusés, répétés ou modifiés invisibles.")
    for agent in {id(s.agent): s.agent for s in calls}.values():
        mine = [s for s in trace.steps if s.agent is agent]
        turns = [s for s in mine if s.kind == "model" and s.messages(c.OUTPUT)]
        tools = sum(s.kind == "tool" for s in mine)
        if turns and tools and not any(s.requests for s in turns):
            notes.append(
                f"{tools} outil(s) exécuté(s), aucun demandé par le modèle dans la trace : "
                "appels refusés, répétés ou modifiés invisibles."
            )
    for step in trace.steps:
        if step.kind == "check" and step.attributes.get(c.CHECK_LABEL) == "not_applicable":
            detail = step.attributes.get(c.CHECK_DETAIL) or "sans détail"
            notes.append(f"Contrôle non vérifiable : {step.attributes[c.CHECK]} ({detail}).")
    if trace.bad_lines:
        notes.append(f"{trace.bad_lines} ligne(s) illisible(s) dans les fichiers.")
    return notes


def outcome(trace: Trace) -> str:
    roots = trace.roots
    if any(s.end is None for s in roots):
        return "interrompue, ou encore en cours"
    failed = next((s for s in roots if s.failed), None)
    return f"arrêtée sur {failed.error}" if failed else "terminée"


# --- regles sur une etape seule ----------------------------------------------


def _one_step(step: Step) -> Iterator[Signal]:
    if step.end is None:
        if all(child.end is not None for child in step.children):
            yield Signal(step, "never_finished", step.title)
        return
    if step.failed:
        # une erreur qui remonte est signalee la ou elle nait, puis au sommet
        born_here = not any(child.error == step.error for child in step.children)
        detail = f"{step.tool or step.name} : {step.error}"
        # LangChain range l'erreur d'un outil dans son resultat, sans message
        if said := step.message or step.attributes.get(c.RESULT):
            if "Traceback" in str(said):  # l'erreur est a la fin
                said = str(said).strip().splitlines()[-1]
            detail += f" ({_short(said)})"
        if step.kind == "agent":
            # un agent qui en enveloppe directement un autre : un seul signal, au sommet
            above = step.parent
            if not (above and above.kind == "agent" and above.error == step.error):
                yield Signal(step, "run_error", detail)
        elif born_here:
            rule = {"tool": "tool_error", "model": "model_error"}.get(step.kind, "step_error")
            yield Signal(step, rule, detail)
    if step.kind == "decision":
        reason = step.attributes.get(c.REASON) or "motif non enregistré"
        yield Signal(step, str(step.attributes[c.DECISION]), f"{step.tool} : {_short(reason, 300)}")
    if step.kind == "check" and step.attributes.get(c.CHECK_LABEL) == "fail":
        detail = step.attributes.get(c.CHECK_DETAIL) or "sans détail"
        yield Signal(step, "check_failed", f"{step.attributes[c.CHECK]} : {_short(detail, 300)}")
    if step.kind == "model":
        reasons = {str(r).lower() for r in step.value(c.FINISH) or ()}
        if reasons & {"length", "max_tokens"}:
            yield Signal(step, "truncated_answer", "limite de tokens atteinte")
    if step.kind == "tool" and not step.failed and step.value(c.RESULT) in ("", [], {}):
        yield Signal(step, "empty_result", step.tool)
    if step.kind == "tool" and (lines := suspect_lines("\n".join(_texts(step.value(c.RESULT))))):
        more = f" (et {len(lines) - 1} autre(s) ligne(s))" if len(lines) > 1 else ""
        yield Signal(step, "suspect_text", f"{step.tool} a rendu « {_short(lines[0], 200)} »{more}")


def _texts(value: Any) -> Iterator[str]:
    """Les textes d'un resultat, meme ranges dans des listes ou des objets."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict | list):
        for item in value.values() if isinstance(value, dict) else value:
            yield from _texts(item)


# --- regles sur les tours d'un meme agent --------------------------------------


def _one_agent(steps: list[Step]) -> Iterator[Signal]:
    """Rapproche ce que le modele a demande de ce qui a ete execute."""
    turns = [s for s in steps if s.kind == "model"]
    runs = [s for s in steps if s.kind in ("tool", "decision")]
    seen: dict[str, int] = {}
    for turn in turns:
        following = _following(turn, turns)
        done = [
            s
            for s in runs
            if s.start >= turn.start and (following is None or s.start < following.start)
        ]
        replies = following.replies if following else {}
        waiting = list(done)
        for request in turn.requests:
            run = _match(request, waiting)
            if run:
                waiting.remove(run)
            elif following:  # sans tour suivant : pause, ou reponse structuree
                reply = replies.get(request.id)
                detail = f"{request.name}({_short(request.args)})"
                yield Signal(turn, "requested_not_run", detail + (f" → {_short(reply)}" if reply else ""))
            if run and (changed := _changed(request, run)):
                yield Signal(run, "args_changed", f"{request.name} : {changed}")
            if run and run.kind == "decision" and run.attributes[c.DECISION] == "repeated":
                continue
            result = _result(run) if run else replies.get(request.id)
            key = _canonical([request.name, request.args, result])
            if request.args is not None and key in seen:
                same = f"{request.name}, mêmes arguments et même résultat qu'à l'étape {seen[key]}"
                yield Signal(run or turn, "repeated", same)
            else:
                seen[key] = (run or turn).number


def _following(turn: Step, turns: list[Step]) -> Step | None:
    """Le tour qui suit : celui qui recoit les resultats demandes, sinon le prochain.

    Des branches paralleles s'entrelacent : le prochain dans le temps peut etre
    celui d'une autre branche.
    """
    later = [t for t in turns if turn.end is not None and t.start >= turn.end]
    ids = {r.id for r in turn.requests if r.id}
    return next((t for t in later if ids & t.replies.keys()), later[0] if later else None)


def _match(request: Request, steps: list[Step]) -> Step | None:
    for step in steps:
        call_id = step.attributes.get(c.CALL_ID)
        if (request.id and call_id == request.id) or (
            not (request.id and call_id) and step.tool == request.name
        ):
            return step
    return None


def _changed(request: Request, run: Step) -> str:
    """Les arguments demandes qui sont arrives differents. Un ajout ne compte pas."""
    received = run.value(c.ARGS)
    if not isinstance(request.args, dict) or not isinstance(received, dict):
        return ""
    return ", ".join(
        f"{key} demandé {_short(value)}, reçu {_short(received.get(key, 'absent'))}"
        for key, value in request.args.items()
        if key not in received or _canonical(received[key]) != _canonical(value)
    )


def _result(run: Step) -> Any:
    return [run.value(c.RESULT), run.error, run.message, run.attributes.get(c.REASON)]


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, default=str)


def _short(value: Any, limit: int = 160) -> str:
    text = " ".join(visible(value if isinstance(value, str) else _canonical(value)).split())
    return text if len(text) <= limit else text[: limit - 1] + "…"
