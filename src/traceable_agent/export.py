"""Envoie une trace deja ecrite vers un collecteur OpenTelemetry (OTLP, HTTP JSON)."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import unquote

from traceable_agent.journal import without_content
from traceable_agent.reader import siblings


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Suivre une redirection perdrait le corps de l'envoi, et donnerait la cle a un autre hote."""

    def redirect_request(self, *args: object) -> None:
        return None


def export(paths: list[str], url: str, with_content: bool) -> int:
    """Envoie les etapes finies. Rend leur nombre ; leve OSError si l'envoi echoue."""
    if not url.startswith(("http://", "https://")):
        raise ValueError(f"adresse invalide : {url!r}")
    if not url.rstrip("/").endswith("/v1/traces"):
        url = url.rstrip("/") + "/v1/traces"
    headers = {"Content-Type": "application/json", **_headers()}
    opener = urllib.request.build_opener(_NoRedirect)
    sent = 0
    for path in siblings(paths):
        resources, count = _read(path, with_content)
        if not count:
            continue
        body = json.dumps({"resourceSpans": resources}, ensure_ascii=False).encode()
        request = urllib.request.Request(url, body, headers, method="POST")
        try:
            with opener.open(request, timeout=30) as response:
                answer = response.read()
        except urllib.error.HTTPError as error:
            detail = error.read(300).decode("utf-8", "replace")
            raise OSError(f"{path.name} refusé, HTTP {error.code} : {detail}") from error
        rejected = _rejected(answer)
        if rejected:
            raise OSError(f"{path.name} : {rejected} étape(s) rejetée(s) par le collecteur")
        sent += count
    return sent


def _headers() -> dict[str, str]:
    """`OTEL_EXPORTER_OTLP_HEADERS`, la variable standard : cle=valeur,cle=valeur."""
    pairs = os.environ.get("OTEL_EXPORTER_OTLP_HEADERS", "").split(",")
    return {k.strip(): unquote(v.strip()) for k, _, v in (p.partition("=") for p in pairs) if k.strip()}


def _read(path: Path, with_content: bool) -> tuple[list[dict], int]:
    resources, count = [], 0
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            found = json.loads(line)["resourceSpans"]
            spans = [s for r in found for scope in r["scopeSpans"] for s in scope["spans"]]
        except (ValueError, KeyError, TypeError):
            continue  # ligne coupee, ou etape jamais finie
        if not with_content:
            for span in spans:
                without_content(span)
        resources += found
        count += len(spans)
    return resources, count


def _rejected(answer: bytes) -> int:
    try:
        return int(json.loads(answer or b"{}").get("partialSuccess", {}).get("rejectedSpans", 0))
    except (ValueError, AttributeError):
        return 0  # reponse vide, ou en protobuf
