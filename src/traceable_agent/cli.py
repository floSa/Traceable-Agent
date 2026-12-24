"""La commande `traceable` : tout se lit depuis les fichiers, sans serveur."""

from __future__ import annotations

import argparse
import os
import re
import sys
from datetime import date, timedelta
from pathlib import Path

from traceable_agent.diagnose import blind_spots, diagnose, outcome
from traceable_agent.export import export
from traceable_agent.html import duration, render
from traceable_agent.reader import Trace, load


def show(trace: Trace) -> None:
    print(f"Trace {trace.id} : {outcome(trace)}, {len(trace.steps)} étape(s)")
    depth: dict[int, int] = {}
    for step in trace.steps:
        depth[step.number] = 1 + depth[step.parent.number] if step.parent else 0
        via = f" via {', '.join(step.via)}" if step.via else ""
        error = f"  ! {step.error}" if step.failed else ""
        print(f"{step.number:>4}  {'  ' * depth[step.number]}{step.title}{via}  {duration(step)}{error}")


def report(trace: Trace) -> int:
    signals = diagnose(trace)
    print(f"Trace {trace.id} : {outcome(trace)}, {len(signals)} signal(aux)")
    for i, signal in enumerate(signals):
        first = "  <- premier signal" if i == 0 and len(signals) > 1 else ""
        print(f"  étape {signal.step.number:<4} {signal.label} : {signal.detail}{first}")
    for note in blind_spots(trace):
        print(f"  à savoir   {note}")
    if not signals:
        print("  Aucun signal. Cela ne prouve pas que la réponse est juste.")
    return len(signals)


def write_html(trace: Trace, first: Path) -> None:
    page = first.with_name(f"{trace.id}.html")
    fd = os.open(page, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with open(fd, "w", encoding="utf-8", errors="replace") as file:
        file.write(render(trace))
    print(page)


def purge(folder: Path, days: int) -> int:
    """Efface les traces des dossiers dates de plus de `days` jours, et rien d'autre."""
    if not folder.is_dir():
        raise FileNotFoundError(f"dossier introuvable : {folder}")
    limit = date.today() - timedelta(days=days)
    removed = 0
    for day in folder.iterdir():
        try:
            old = date.fromisoformat(day.name) < limit
        except ValueError:
            continue
        if not old or day.is_symlink() or not day.is_dir():
            continue
        for file in day.iterdir():
            if re.fullmatch(r"[0-9a-f]{32}(_.*\.jsonl|\.html)", file.name):
                file.unlink()
                removed += 1
        if not any(day.iterdir()):
            day.rmdir()
    return removed


def _days(text: str) -> int:
    if not re.fullmatch(r"\d+d", text):
        raise argparse.ArgumentTypeError("attendu un nombre de jours, par exemple 30d")
    return int(text[:-1])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="traceable", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    def command(name: str, help: str) -> argparse.ArgumentParser:
        return commands.add_parser(name, help=help, description=help)

    for name, help in (
        ("show", "Affiche l'arbre des étapes."),
        ("diagnose", "Liste les signaux. Code de sortie 1 s'il y en a."),
        ("html", "Écrit une page HTML par trace, à côté du fichier."),
        ("export", "Envoie les traces vers un collecteur OpenTelemetry."),
    ):
        command(name, help).add_argument("files", nargs="+", metavar="fichier")
    sending = commands.choices["export"]
    sending.add_argument("--to", required=True, metavar="URL")
    sending.add_argument(
        "--with-content", action="store_true", help="envoyer aussi messages, arguments et résultats"
    )
    cleaning = command("purge", "Efface les traces trop anciennes.")
    cleaning.add_argument("folder", nargs="?", default="traces", metavar="dossier")
    cleaning.add_argument("--older-than", type=_days, required=True, metavar="30d")

    args = parser.parse_args(argv)
    try:
        if args.command == "purge":
            print(f"{purge(Path(args.folder), args.older_than)} fichier(s) effacé(s)")
            return 0
        if args.command == "export":
            print(f"{export(args.files, args.to, args.with_content)} étape(s) envoyée(s)")
            return 0
        traces = load(args.files)
        if args.command == "html":
            for trace in traces:
                write_html(trace, Path(args.files[0]))
            return 0
        if args.command == "show":
            for trace in traces:
                show(trace)
            return 0
        return 1 if sum(report(t) for t in traces) else 0
    except (OSError, ValueError) as error:
        print(f"traceable : {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
