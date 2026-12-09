"""Shared pytest fixtures."""

from __future__ import annotations

from pathlib import Path

import pytest

FIXTURES_DIR = Path(__file__).parent / "fixtures"


@pytest.fixture
def sqlite_url(tmp_path: Path) -> str:
    """A throwaway SQLite database URL backed by a temp file."""
    return f"sqlite:///{tmp_path / 'test.db'}"


@pytest.fixture
def fixtures_dir() -> Path:
    return FIXTURES_DIR


class FakeClock:
    """Deterministic monotonic clock for retry/rate-limit tests."""

    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t

    def sleep(self, seconds: float) -> None:
        self.t += seconds


@pytest.fixture
def fake_clock() -> FakeClock:
    return FakeClock()
