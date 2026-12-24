from pathlib import Path

import pytest

import traceable_agent as ta
from traceable_agent.diagnose import diagnose
from traceable_agent.reader import Trace, load


class Dossier:
    """Le dossier de traces d'un test."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def files(self) -> list[Path]:
        return sorted(self.path.glob("*/*.jsonl"))

    def text(self) -> str:
        return "".join(f.read_text() for f in self.files())

    def trace(self) -> Trace:
        (trace,) = load(self.files())
        return trace

    def signals(self) -> list[tuple[int, str]]:
        return [(s.step.number, s.rule) for s in diagnose(self.trace())]


@pytest.fixture
def dossier(tmp_path):
    d = Dossier(tmp_path / "traces")
    journal = ta.start(d.path, service="essai")
    journal.errors = 0
    yield d
    ta.start(d.path, service="essai")  # remet les reglages par defaut
