"""Le journal local : un fichier par execution et par processus.

Chaque ligne de `<trace>_<service>-<pid>.jsonl` est un envoi OTLP JSON valide.
Le fichier `.open.jsonl` note les etapes au moment ou elles commencent ; il
disparait quand toutes sont finies. S'il reste, l'execution a ete interrompue.

Rien ici ne doit casser l'agent : toute erreur est avalee, comptee, et signalee
une seule fois dans les logs.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import threading
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from opentelemetry.exporter.otlp.json.common.trace_encoder import encode_spans
from opentelemetry.sdk.trace import ReadableSpan, SpanProcessor

from traceable_agent import conventions as c

log = logging.getLogger(__name__)

MAX_TEXT = 64 * 1024
MASKED = "[masqué]"

# Poignees de main MCP : hors d'un appel d'outil, elles creeraient un fichier chacune.
MCP_NOISE = {"initialize", "ping", "server/discover", "tools/list", "notifications/initialized"}

SECRETS = re.compile(
    r"\b(?:Bearer|Basic)\s+(?=[\w.~+/=-]*\d)[\w.~+/=-]{6,}"
    r"|\bsk-[\w-]{8,}"
    r"|\bgh[pousr]_\w{20,}"
    r"|\bAKIA[0-9A-Z]{16}\b"
    r"|(?<=://)[^\s:/@]*:[^\s/@]+(?=@)",  # adresse avec mot de passe
    re.IGNORECASE,
)
# Pas de `\w*` devant le nom : sur un long texte, la recherche deviendrait quadratique.
SECRET_KEY = re.compile(
    r"api[_-]?key|password|passwd|secret|authorization|access[_-]?token", re.IGNORECASE
)
# cle=valeur, "cle": "valeur", et la meme chose echappee dans un JSON imbrique
SECRET_PAIR = re.compile(
    rf"""((?:{SECRET_KEY.pattern})[\\"']*\s*[:=]\s*[\\"']*(?:(?:Bearer|Basic)\s+)?)([^\s\\"',}}&]+)""",
    re.IGNORECASE,
)


# Chercher un mot coute dix fois moins qu'une expression : elles ne servent que
# si l'un de leurs debuts possibles est dans le texte.
TOKEN_HINTS = ("bearer", "basic", "sk-", "ghp_", "gho_", "ghu_", "ghs_", "ghr_", "akia", "://")
PAIR_HINTS = (
    "apikey", "api_key", "api-key", "password", "passwd", "secret", "authorization",
    "accesstoken", "access_token", "access-token",
)  # fmt: skip


def mask_secrets(text: str) -> str:
    lower = text.lower()
    if any(hint in lower for hint in TOKEN_HINTS):
        text = SECRETS.sub(MASKED, text)
    if any(hint in lower for hint in PAIR_HINTS):
        # Dans un JSON, la valeur part en entier, quelle que soit sa forme.
        parsed = _parse(text)
        if parsed is not None:
            return json.dumps(_mask_keys(parsed), ensure_ascii=False)
        text = SECRET_PAIR.sub(rf"\1{MASKED}", text)
    return text


def _mask_keys(value: Any) -> Any:
    if isinstance(value, str):
        return mask_secrets(value)
    if isinstance(value, list):
        return [_mask_keys(v) for v in value]
    if isinstance(value, dict):
        return {k: MASKED if SECRET_KEY.search(k) else _mask_keys(v) for k, v in value.items()}
    return value


def _parse(text: str) -> Any:
    """Un objet ou une liste JSON, sinon None."""
    try:
        return json.loads(text) if text[:1] in ("[", "{") else None
    except ValueError:
        return None


def to_json(value: Any) -> str:
    """N'importe quelle valeur en texte, sans jamais lever."""
    if isinstance(value, str):
        return value
    try:
        return json.dumps(value, ensure_ascii=False, default=str)
    except Exception:
        try:
            return repr(value)
        except Exception:
            return f"<{type(value).__name__} illisible>"


def without_content(span: dict[str, Any]) -> None:
    """Retire d'une etape OTLP tout ce qui n'est pas explicitement permis."""
    span["attributes"] = [
        a
        for a in span.get("attributes", [])
        if a["key"] in c.WITHOUT_CONTENT
        or a.get("value", {}).keys() & {"intValue", "doubleValue", "boolValue"}
    ]
    span.pop("events", None)
    span.pop("links", None)
    span.get("status", {}).pop("message", None)


class Journal(SpanProcessor):
    def __init__(self) -> None:
        self.errors = 0
        self.last: Path | None = None  # le fichier de la derniere execution finie
        self._lock = threading.Lock()
        self._traces: dict[int, tuple[Path, set[int]]] = {}

    def configure(
        self, folder: str | Path, service: str, content: str, mask: Callable[[str], str] | None
    ) -> None:
        if content not in ("full", "none"):
            raise ValueError(f"content={content!r} : attendu 'full' ou 'none'")
        self.folder = Path(folder).absolute()
        self.service = re.sub(r"[^\w.-]+", "-", service)
        self.content = content
        self.mask = mask

    # --- appele par OpenTelemetry ------------------------------------------

    def on_start(self, span: ReadableSpan, parent_context: Any = None) -> None:
        self._safely(self._started, span)

    def on_end(self, span: ReadableSpan) -> None:
        self._safely(self._ended, span)

    def _safely(self, action: Callable[[ReadableSpan], None], span: ReadableSpan) -> None:
        try:
            action(span)
        except Exception as error:
            self.errors += 1
            if self.errors == 1:
                log.warning("trace incomplète, l'agent continue : %r", error)

    def _started(self, span: ReadableSpan) -> None:
        if _noise(span):
            return
        ctx = span.context
        with self._lock:
            path, running = self._traces.setdefault(ctx.trace_id, (self._path(ctx.trace_id), set()))
            running.add(ctx.span_id)
        entry = {
            "traceId": f"{ctx.trace_id:032x}",
            "spanId": f"{ctx.span_id:016x}",
            "parentSpanId": f"{span.parent.span_id:016x}" if span.parent else "",
            "name": self._text(span.name),
            "startTimeUnixNano": str(span.start_time),
            "service": self.service,
            "attributes": [
                {"key": k, "value": {"stringValue": v}}
                for k, v in (span.attributes or {}).items()
                if k in c.WITHOUT_CONTENT and isinstance(v, str)
            ],
        }
        self._append(path.with_suffix(".open.jsonl"), entry)

    def _ended(self, span: ReadableSpan) -> None:
        ctx = span.context
        with self._lock:
            path, running = self._traces.get(ctx.trace_id) or (self._path(ctx.trace_id), set())
        try:
            if not _noise(span):
                data = encode_spans([span]).to_dict()
                for item in data["resourceSpans"][0]["scopeSpans"][0]["spans"]:
                    self._clean(item)
                self._append(path, data)
        finally:
            with self._lock:
                running.discard(ctx.span_id)
                if not running:
                    self._traces.pop(ctx.trace_id, None)
                    path.with_suffix(".open.jsonl").unlink(missing_ok=True)
                    self.last = path

    # --- ecriture -----------------------------------------------------------

    def _path(self, trace_id: int) -> Path:
        name = f"{trace_id:032x}_{self.service}-{os.getpid()}.jsonl"
        return self.folder / datetime.now().strftime("%Y-%m-%d") / name

    def _append(self, path: Path, entry: dict[str, Any]) -> None:
        line = json.dumps(entry, ensure_ascii=False, separators=(",", ":")) + "\n"
        if self.errors:  # une ecriture a pu s'arreter au milieu d'une ligne
            line = "\n" + line
        raw = line.encode("utf-8", errors="replace")
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        try:
            if os.write(fd, raw) != len(raw):
                raise OSError(f"écriture incomplète dans {path}")
        finally:
            os.close(fd)

    # --- nettoyage, avant toute ecriture --------------------------------------

    def _clean(self, span: dict[str, Any]) -> None:
        if self.content == "none":
            without_content(span)
        span["name"] = self._text(span["name"])
        if message := span.get("status", {}).get("message"):
            span["status"]["message"] = self._text(message)
        for holder in (span, *span.get("events", []), *span.get("links", [])):
            for attribute in holder.get("attributes", []):
                self._pair(attribute)

    def _pair(self, pair: dict[str, Any]) -> None:
        value = pair.get("value", {})
        if "stringValue" in value and SECRET_KEY.search(pair["key"]):
            value["stringValue"] = MASKED
        self._value(value)

    def _value(self, value: dict[str, Any]) -> None:
        if "stringValue" in value:
            value["stringValue"] = self._text(value["stringValue"])
        for item in value.get("arrayValue", {}).get("values", []):
            self._value(item)
        for pair in value.get("kvlistValue", {}).get("values", []):
            self._pair(pair)

    def _text(self, text: str) -> str:
        text = mask_secrets(text)
        if self.mask:
            text = self.mask(text)
        if len(text) <= MAX_TEXT:
            return text
        # Un JSON long est coupe texte par texte : coupe net, il ne se relirait plus.
        parsed = _parse(text)
        return _cut(text) if parsed is None else json.dumps(_cut_leaves(parsed), ensure_ascii=False)


def _noise(span: ReadableSpan) -> bool:
    return (span.attributes or {}).get(c.MCP_METHOD) in MCP_NOISE


def _cut(text: str) -> str:
    if len(text) <= MAX_TEXT:
        return text
    digest = hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()[:16]
    return f"{text[:MAX_TEXT]}\n[coupé : {len(text)} caractères au départ, sha256 {digest}]"


def _cut_leaves(value: Any) -> Any:
    if isinstance(value, str):
        return _cut(value)
    if isinstance(value, list):
        return [_cut_leaves(v) for v in value]
    if isinstance(value, dict):
        return {k: _cut_leaves(v) for k, v in value.items()}
    return value
