"""The declared dependency ranges leave out the major versions this code is not written for."""
from __future__ import annotations

from pathlib import Path

from packaging.requirements import Requirement

BACKEND = Path(__file__).resolve().parent.parent


def _requirement(file: str, name: str) -> Requirement:
    lines = (BACKEND / file).read_text(encoding="utf-8").splitlines()
    found = [Requirement(line) for line in lines if line.startswith(name)]
    assert len(found) == 1, f"{name} in {file}: {found}"
    return found[0]


def test_sentry_stays_on_2_while_the_notifier_uses_push_scope() -> None:
    declared = _requirement("requirements.txt", "sentry-sdk").specifier
    locked = next(iter(_requirement("requirements-lock.txt", "sentry-sdk").specifier)).version

    assert "3.0.0" not in declared and "3.1.0" not in declared
    assert locked in declared, "the lock file must satisfy requirements.txt"
