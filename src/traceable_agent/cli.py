"""La commande `traceable` : tout se lit depuis les fichiers, sans serveur."""

from __future__ import annotations

import argparse
import sys

from traceable_agent.diagnose import blind_spots, diagnose, outcome
from traceable_agent.reader import Step, Trace, load


def seconds(step: Step) -> str:
    if step.seconds is None:
        return "jamais finie"
    return f"{step.seconds * 1000:.0f} ms" if step.seconds < 1 else f"{step.seconds:.1f} s"


def show(trace: Trace) -> None:
    print(f"Trace {trace.id} : {outcome(trace)}, {len(trace.steps)} étape(s)")
    depth: dict[int, int] = {}
    for step in trace.steps:
        depth[step.number] = 1 + depth[step.parent.number] if step.parent else 0
        via = f" via {', '.join(step.via)}" if step.via else ""
        error = f"  ! {step.error}" if step.failed else ""
        print(f"{step.number:>4}  {'  ' * depth[step.number]}{step.title}{via}  {seconds(step)}{error}")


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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="traceable", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    def command(name: str, help: str) -> argparse.ArgumentParser:
        return commands.add_parser(name, help=help, description=help)

    for name, help in (
        ("show", "Affiche l'arbre des étapes."),
        ("diagnose", "Liste les signaux. Code de sortie 1 s'il y en a."),
    ):
        command(name, help).add_argument("files", nargs="+", metavar="fichier")

    args = parser.parse_args(argv)
    try:
        traces = load(args.files)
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
