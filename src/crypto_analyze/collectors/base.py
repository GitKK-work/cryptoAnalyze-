"""Base collector: watermark-driven fetch -> normalize -> upsert, with audit."""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from crypto_analyze.db.store import record_ingestion_run, upsert
from crypto_analyze.observability.logging import get_logger

log = get_logger("collectors.base")


class BaseCollector(ABC):
    """Template for collectors. Subclasses implement fetch() and normalize().

    Flow: fetch raw -> normalize to row dicts -> idempotent upsert -> record run.
    Timing uses time.monotonic; wall-clock stamps use datetime.now(UTC) at call time
    (never at import), keeping behavior deterministic-friendly via injected `now`.
    """

    data_type: str = "base"
    source: str = "unknown"
    model: type | None = None
    # Override when the dedup key is a UNIQUE constraint, not the PK (id-based tables).
    conflict_cols: list[str] | None = None

    @abstractmethod
    def fetch(self, **kwargs: Any) -> Any:
        """Retrieve raw data from the source (network or injected client)."""

    @abstractmethod
    def normalize(self, raw: Any, **kwargs: Any) -> list[dict[str, Any]]:
        """Turn raw payload into a list of row dicts matching `self.model`."""

    def run(self, session: Session, *, token_id: int | None = None, **kwargs: Any) -> int:
        """Execute the full collect cycle, returning rows written."""
        started_at = datetime.now(UTC)
        t0 = time.monotonic()
        status = "success"
        error: str | None = None
        rows_written = 0
        try:
            raw = self.fetch(**kwargs)
            rows = self.normalize(raw, **kwargs)
            if self.model is not None and rows:
                rows_written = upsert(session, self.model, rows, conflict_cols=self.conflict_cols)
        except Exception as exc:  # noqa: BLE001 - record then re-raise
            status = "failed"
            error = f"{type(exc).__name__}: {exc}"
            log.error("collector_failed", data_type=self.data_type, source=self.source, error=error)
            self._record(session, token_id, started_at, status, rows_written, error,
                         {"elapsed_s": time.monotonic() - t0})
            raise
        self._record(session, token_id, started_at, status, rows_written, error,
                     {"elapsed_s": time.monotonic() - t0})
        return rows_written

    def _record(
        self,
        session: Session,
        token_id: int | None,
        started_at: datetime,
        status: str,
        rows_written: int,
        error: str | None,
        meta: dict,
    ) -> None:
        record_ingestion_run(
            session,
            data_type=self.data_type,
            source=self.source,
            started_at=started_at,
            finished_at=datetime.now(UTC),
            status=status,
            rows_written=rows_written,
            token_id=token_id,
            error=error,
            meta=meta,
        )
