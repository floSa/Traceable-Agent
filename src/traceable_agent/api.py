"""Les fonctions qu'un projet appelle."""

from __future__ import annotations

import functools
import inspect
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Literal

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.trace import Span, Status, StatusCode

from traceable_agent import conventions as c
from traceable_agent.instruments import instrument as _instrument
from traceable_agent.journal import Journal, to_json

_journal: Journal | None = None


def start(
    folder: str | Path = "traces",
    service: str = "agent",
    instrument: Sequence[str] = (),
    content: Literal["full", "none"] = "full",
    mask: Callable[[str], str] | None = None,
) -> Journal:
    """Ouvre le journal. A appeler une fois, avant de construire l'agent.

    Un second appel change les reglages sans ouvrir un second journal. Si le
    projet a deja son export OpenTelemetry, le journal s'y ajoute ; cet
    export-la n'est PAS masque par la brique.
    """
    global _journal
    if _journal is None:
        journal = Journal()
        journal.configure(folder, service, content, mask)
        provider = trace.get_tracer_provider()
        if not hasattr(provider, "add_span_processor"):
            provider = TracerProvider(resource=Resource.create({"service.name": service}))
            trace.set_tracer_provider(provider)
        provider.add_span_processor(journal)
        _journal = journal
    else:
        _journal.configure(folder, service, content, mask)
    _instrument(instrument, content)
    return _journal


@contextmanager
def _span(name: str, attributes: Mapping[str, Any]) -> Iterator[Span]:
    tracer = trace.get_tracer("traceable_agent")
    known = {k: v for k, v in attributes.items() if v is not None}
    with tracer.start_as_current_span(
        name, attributes=known, record_exception=False, set_status_on_exception=False
    ) as span:
        try:
            yield span
        except BaseException as error:
            # LangGraph signale par exception une pause ou un renvoi : ce n'est pas une panne.
            if not any(k.__name__ == "GraphBubbleUp" for k in type(error).__mro__):
                span.set_attribute(c.ERROR, type(error).__qualname__)
                span.set_status(Status(StatusCode.ERROR, _message(error)))
            raise


def _message(error: BaseException) -> str:
    try:
        return str(error)
    except Exception:
        return ""


class ModelCall:
    """Un appel de modele, ou une execution entiere : les deux finissent par une reponse."""

    def __init__(self, span: Span) -> None:
        self._span = span

    def output(
        self,
        text: str | None = "",
        tool_calls: Iterable[Any] | None = (),
        input_tokens: int | None = None,
        output_tokens: int | None = None,
        finish_reason: str | None = None,
    ) -> None:
        """La reponse du modele. `tool_calls` : dicts id, name, arguments, ou objets `openai`."""
        message: dict[str, Any] = {"role": "assistant", "content": text, "tool_calls": tool_calls}
        found = {
            c.OUTPUT: to_json([_standard(message)]),
            c.TOKENS_IN: input_tokens,
            c.TOKENS_OUT: output_tokens,
            c.FINISH: [finish_reason] if finish_reason else None,
        }
        self._span.set_attributes({k: v for k, v in found.items() if v is not None})


class ToolCall:
    def __init__(self, span: Span) -> None:
        self._span = span

    def result(self, value: Any) -> Any:
        """Garde le resultat et le rend tel quel."""
        self._span.set_attribute(c.RESULT, to_json(value))
        return value

    def error(self, detail: str, kind: str = "ToolError") -> None:
        """L'outil a echoue sans lever d'exception."""
        self._span.set_attribute(c.ERROR, kind)
        self._span.set_status(Status(StatusCode.ERROR, detail))


@contextmanager
def agent(name: str, task: Any = None, conversation: str | None = None) -> Iterator[ModelCall]:
    """Une execution de l'agent, du debut a la fin. `.output(texte)` : ce qu'il a repondu."""
    attributes = {
        c.OPERATION: "invoke_agent",
        c.AGENT: name,
        c.CONVERSATION: conversation,
        c.INPUT: None if task is None else to_json([_standard({"role": "user", "content": task})]),
    }
    with _span(f"invoke_agent {name}", attributes) as span:
        yield ModelCall(span)


@contextmanager
def model_call(model: str, messages: Iterable[Any] = ()) -> Iterator[ModelCall]:
    """Un appel de modele. `messages` au format OpenAI, ou deja au format OpenTelemetry."""
    attributes = {
        c.OPERATION: "chat",
        c.MODEL: model,
        c.INPUT: to_json([_standard(m) for m in messages]),
    }
    with _span(f"chat {model}", attributes) as span:
        yield ModelCall(span)


@contextmanager
def tool_call(name: str, args: Any = None, id: str | None = None) -> Iterator[ToolCall]:
    """Un appel d'outil reellement execute."""
    with _span(f"execute_tool {name}", _tool("execute_tool", name, args, id)) as span:
        yield ToolCall(span)


def not_run(
    name: str,
    reason: str,
    kind: Literal["refused", "repeated", "budget", "limit"] = "refused",
    args: Any = None,
    id: str | None = None,
) -> None:
    """Un appel d'outil demande, que le code a decide de ne pas executer."""
    attributes = {**_tool(None, name, args, id), c.DECISION: kind, c.REASON: reason}
    with _span(f"{kind} {name}", attributes):
        pass


def check(name: str, passed: bool | None, detail: str = "") -> None:
    """Un controle fait par le code. `None` : non verifiable, ni reussi ni echoue."""
    label = "not_applicable" if passed is None else "pass" if passed else "fail"
    with _span(f"check {name}", {c.CHECK: name, c.CHECK_LABEL: label, c.CHECK_DETAIL: detail}):
        pass


def step(function: Callable[..., Any]) -> Callable[..., Any]:
    """Decorateur : une etape libre, par exemple un noeud de graphe."""
    if inspect.isgeneratorfunction(function) or inspect.isasyncgenfunction(function):
        raise TypeError("ta.step ne suit pas un générateur : décorer la fonction qui le consomme")
    name = getattr(function, "__name__", type(function).__name__)

    if inspect.iscoroutinefunction(function):

        @functools.wraps(function)
        async def traced(*args: Any, **kwargs: Any) -> Any:
            with _span(name, {c.STEP: name}):
                return await function(*args, **kwargs)
    else:

        @functools.wraps(function)
        def traced(*args: Any, **kwargs: Any) -> Any:
            with _span(name, {c.STEP: name}):
                return function(*args, **kwargs)

    return traced


def _tool(operation: str | None, name: str, args: Any, id: str | None) -> dict[str, Any]:
    return {
        c.OPERATION: operation,
        c.TOOL: name,
        c.ARGS: to_json({} if args is None else args),
        c.CALL_ID: id,
    }


def _plain(value: Any) -> Any:
    """Les objets du kit `openai` (Pydantic) deviennent des dicts."""
    dump = getattr(value, "model_dump", None)
    return dump(exclude_none=True) if callable(dump) else value


def _standard(message: Any) -> Any:
    """Un message OpenAI vers la forme `parts` d'OpenTelemetry."""
    message = _plain(message)
    if not isinstance(message, Mapping) or "parts" in message:
        return message
    content = message.get("content")
    if message.get("role") == "tool":
        reply = {"type": "tool_call_response", "id": message.get("tool_call_id"), "response": content}
        return {"role": "tool", "parts": [reply]}
    parts: list[dict[str, Any]] = []
    if content:
        text = content if isinstance(content, str) else to_json(content)
        parts.append({"type": "text", "content": text})
    for call in message.get("tool_calls") or ():
        call = _plain(call)
        if not isinstance(call, Mapping):  # forme inconnue : la garder, sans arreter l'agent
            parts.append({"type": "text", "content": str(call)})
            continue
        inner = call.get("function") or call
        parts.append(
            {
                "type": "tool_call",
                "id": call.get("id"),
                "name": inner.get("name"),
                "arguments": inner.get("arguments"),
            }
        )
    return {"role": message.get("role"), "parts": parts}
