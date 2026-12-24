"""Relit les fichiers de trace, d'ou qu'ils viennent, et en fait un arbre."""

from __future__ import annotations

import json
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path
from typing import Any

from traceable_agent import conventions as c


@dataclass
class Request:
    """Un outil demande par le modele."""

    name: str
    args: Any
    id: str | None


@dataclass
class Step:
    span_id: str
    parent_id: str
    name: str
    start: int
    end: int | None  # None : commencee, jamais finie
    attributes: dict[str, Any]
    failed: bool = False
    message: str = ""
    service: str = ""
    via: list[str] = field(default_factory=list)  # services MCP traverses
    parent: Step | None = None
    children: list[Step] = field(default_factory=list)
    number: int = 0

    @property
    def kind(self) -> str:
        if c.DECISION in self.attributes:
            return "decision"
        if c.CHECK in self.attributes:
            return "check"
        operation = self.attributes.get(c.OPERATION)
        return {
            "invoke_agent": "agent",
            "invoke_workflow": "agent",
            "chat": "model",
            "execute_tool": "tool",
        }.get(operation, "step")

    @property
    def error(self) -> str:
        """Le nom de l'erreur, vide si l'etape a reussi."""
        return (self.attributes.get(c.ERROR) or "erreur") if self.failed else ""

    @property
    def seconds(self) -> float | None:
        return None if self.end is None else (self.end - self.start) / 1e9

    @property
    def title(self) -> str:
        """Ce que fait l'etape, en clair."""
        a = self.attributes
        return {
            "agent": f"agent {a.get(c.AGENT, self.name)}",
            "model": f"modèle {a.get(c.MODEL, '')}".strip(),
            "tool": f"outil {self.tool}",
            "decision": f"outil {self.tool}, non exécuté",
            "check": f"contrôle {a.get(c.CHECK)}",
        }.get(self.kind, f"étape {self.name}")

    @property
    def tool(self) -> str:
        return str(self.attributes.get(c.TOOL, ""))

    @property
    def agent(self) -> Step | None:
        """L'agent le plus proche au-dessus de cette etape."""
        above = self.parent
        while above and above.kind != "agent":
            above = above.parent
        return above

    def value(self, key: str) -> Any:
        """Un attribut, decode s'il a ete range en JSON."""
        return parsed(self.attributes.get(key))

    def messages(self, key: str) -> list[dict[str, Any]]:
        found = self.value(key)
        return [m for m in found if isinstance(m, dict)] if isinstance(found, list) else []

    def _parts(self, key: str, type_: str) -> Iterator[dict[str, Any]]:
        for message in self.messages(key):
            for part in message.get("parts") or ():
                if isinstance(part, dict) and part.get("type") == type_:
                    yield part

    @cached_property
    def requests(self) -> list[Request]:
        return [
            Request(str(p.get("name")), parsed(p.get("arguments")), p.get("id"))
            for p in self._parts(c.OUTPUT, "tool_call")
        ]

    @cached_property
    def replies(self) -> dict[Any, Any]:
        """Les resultats d'outil que le modele a sous les yeux, par identifiant."""
        return {
            p.get("id"): p.get("response", p.get("result"))
            for p in self._parts(c.INPUT, "tool_call_response")
        }


@dataclass
class Trace:
    id: str
    steps: list[Step]  # dans l'ordre de l'arbre, numerotees a partir de 1
    bad_lines: int = 0

    @property
    def roots(self) -> list[Step]:
        return [s for s in self.steps if s.parent is None]


def parsed(value: Any) -> Any:
    if isinstance(value, str) and value[:1] in tuple('[{"0123456789-tfn'):
        try:
            return json.loads(value)
        except ValueError:
            pass
    return value


def _decode(value: dict[str, Any] | None) -> Any:
    if not value:
        return None
    kind, inner = next(iter(value.items()))
    if kind == "intValue":
        return int(inner)
    if kind == "arrayValue":
        return [_decode(v) for v in inner.get("values", [])]
    if kind == "kvlistValue":
        return _pairs(inner.get("values", []))
    return inner


def _pairs(attributes: Iterable[dict[str, Any]]) -> dict[str, Any]:
    return {a["key"]: _decode(a.get("value")) for a in attributes}


def siblings(paths: Iterable[str | Path]) -> list[Path]:
    """Ajoute les autres fichiers des memes traces, ecrits par d'autres processus."""
    found: dict[Path, None] = {}
    for path in map(Path, paths):
        if not path.is_file():
            raise FileNotFoundError(f"trace introuvable : {path}")
        found[path.resolve()] = None
        trace_id, separator, _ = path.name.partition("_")
        if separator and len(trace_id) == 32:
            for other in sorted(path.resolve().parent.parent.glob(f"*/{trace_id}_*.jsonl")):
                found[other] = None
    return list(found)


def load(paths: Iterable[str | Path]) -> list[Trace]:
    traces: dict[str, dict[str, Step]] = {}
    bad: dict[Path, int] = {}
    where: dict[str, set[Path]] = {}
    for path in siblings(paths):
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            if not line.strip():
                continue
            try:
                found = list(_steps(json.loads(line)))
            except (ValueError, KeyError, TypeError, AttributeError):
                bad[path] = bad.get(path, 0) + 1
                continue
            for trace_id, step in found:
                known = traces.setdefault(trace_id, {})
                where.setdefault(trace_id, set()).add(path)
                # une etape finie remplace son annonce de depart
                if step.end is not None or step.span_id not in known:
                    known[step.span_id] = step
    if bad and not traces:
        raise ValueError(f"aucune étape lisible dans {', '.join(p.name for p in bad)}")
    return [
        Trace(trace_id, _tree(steps), sum(bad.get(p, 0) for p in where[trace_id]))
        for trace_id, steps in traces.items()
    ]


def _steps(entry: dict[str, Any]) -> Iterator[tuple[str, Step]]:
    if "resourceSpans" not in entry:  # une etape annoncee dans un .open.jsonl
        yield entry["traceId"], _step(entry, entry.get("service", ""), finished=False)
        return
    for resource in entry["resourceSpans"]:
        about = _pairs(resource.get("resource", {}).get("attributes", []))
        for scope in resource.get("scopeSpans", []):
            for span in scope.get("spans", []):
                yield span["traceId"], _step(span, str(about.get("service.name", "")), finished=True)


def _step(span: dict[str, Any], service: str, finished: bool) -> Step:
    status = span.get("status", {})
    return Step(
        span_id=span["spanId"],
        parent_id=span.get("parentSpanId", ""),
        name=span.get("name", ""),
        start=int(span["startTimeUnixNano"]),
        end=int(span["endTimeUnixNano"]) if finished else None,
        attributes=_pairs(span.get("attributes", [])),
        failed=status.get("code") in (2, "STATUS_CODE_ERROR"),
        message=status.get("message", ""),
        service=service,
    )


def _tree(steps: dict[str, Step]) -> list[Step]:
    ordered = sorted(steps.values(), key=lambda s: s.start)
    for step in ordered:
        above = steps.get(step.parent_id)
        # un fichier abime peut contenir une boucle : on la coupe
        ancestor = above
        while ancestor and ancestor is not step:
            ancestor = ancestor.parent
        if above and ancestor is None:
            step.parent = above
    for step in ordered:
        _merge_mcp(step)
    kept = [s for s in ordered if s.number == 0]
    for step in kept:
        if step.parent:
            step.parent.children.append(step)
    result: list[Step] = []
    waiting = [s for s in reversed(kept) if s.parent is None]
    while waiting:
        step = waiting.pop()
        result.append(step)
        step.number = len(result)
        waiting.extend(reversed(step.children))
    return result


def _merge_mcp(step: Step) -> None:
    """Un appel MCP donne jusqu'a trois etapes imbriquees : on n'en garde qu'une."""
    while step.parent and step.parent.number == -1:
        step.parent = step.parent.parent
    above = step.parent
    if (
        c.MCP_METHOD in step.attributes
        and above
        and above.kind == "tool"
        and step.tool in ("", above.tool)
    ):
        step.number = -1
        if step.service != above.service and step.service not in above.via:
            above.via.append(step.service)
        if step.failed and not above.failed:
            above.failed, above.message = True, step.message
            above.attributes.setdefault(c.ERROR, step.error)
