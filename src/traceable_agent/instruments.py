"""Les branchements qui activent une instrumentation existante."""

from __future__ import annotations

from collections.abc import Sequence


def _langgraph(content: bool) -> None:
    from opentelemetry.instrumentation.genai.langchain import LangChainInstrumentor
    from opentelemetry.util.genai.types import ContentCapturingMode as Mode

    LangChainInstrumentor().instrument(
        content_capturing_mode=Mode.SPAN_ONLY if content else Mode.NO_CONTENT
    )


def _pydantic_ai(content: bool) -> None:
    from pydantic_ai import Agent
    from pydantic_ai.models.instrumented import InstrumentationSettings

    Agent.instrument_all(InstrumentationSettings(include_content=content))


KNOWN = {"langgraph": _langgraph, "pydantic-ai": _pydantic_ai}
_active: set[str] = set()


def instrument(names: Sequence[str], content: str) -> None:
    for name in names:
        if name not in KNOWN:
            raise ValueError(f"instrument={name!r} : connus {sorted(KNOWN)}")
        if name not in _active:
            KNOWN[name](content == "full")
            _active.add(name)
