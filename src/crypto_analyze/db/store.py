"""Storage layer: engine, sessions, idempotent upsert, watermarks, audit."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import create_engine, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from crypto_analyze.config import get_settings
from crypto_analyze.db.models import Base, IngestionRun, IngestionWatermark
from crypto_analyze.observability.logging import get_logger

log = get_logger("db.store")


def make_engine(database_url: str | None = None) -> Engine:
    url = database_url or get_settings().database_url
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    return create_engine(url, future=True, connect_args=connect_args)


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False, future=True)


def init_db(engine: Engine) -> None:
    """Create all tables. Idempotent."""
    Base.metadata.create_all(engine)


def _pk_columns(model: type) -> list[str]:
    return [c.name for c in model.__table__.primary_key.columns]


def upsert(
    session: Session,
    model: type,
    rows: Iterable[dict[str, Any]],
    *,
    conflict_cols: list[str] | None = None,
) -> int:
    """Dialect-aware idempotent upsert.

    Conflict target defaults to the model's primary key. For tables whose dedup
    key is a UNIQUE constraint rather than the (autoincrement id) PK — e.g.
    onchain_flows, news_items, sentiment_metrics — pass `conflict_cols` so re-fetched
    data updates in place instead of inserting duplicates. Returns row count.
    """
    rows = [r for r in rows]
    if not rows:
        return 0

    dialect = session.bind.dialect.name
    target = conflict_cols or _pk_columns(model)

    if dialect == "postgresql":
        stmt = pg_insert(model).values(rows)
        update_cols = {c: stmt.excluded[c] for c in rows[0] if c not in target}
        if update_cols:
            stmt = stmt.on_conflict_do_update(index_elements=target, set_=update_cols)
        else:
            stmt = stmt.on_conflict_do_nothing(index_elements=target)
        session.execute(stmt)
    elif dialect == "sqlite":
        stmt = sqlite_insert(model).values(rows)
        update_cols = {c: getattr(stmt.excluded, c) for c in rows[0] if c not in target}
        if update_cols:
            stmt = stmt.on_conflict_do_update(index_elements=target, set_=update_cols)
        else:
            stmt = stmt.on_conflict_do_nothing(index_elements=target)
        session.execute(stmt)
    else:  # generic fallback: merge row by row
        for r in rows:
            session.merge(model(**r))

    session.commit()
    return len(rows)


def get_watermark(
    session: Session, token_id: int, data_type: str, source: str, scope: str = ""
) -> str | None:
    row = session.execute(
        select(IngestionWatermark.last_cursor).where(
            IngestionWatermark.token_id == token_id,
            IngestionWatermark.data_type == data_type,
            IngestionWatermark.source == source,
            IngestionWatermark.scope == scope,
        )
    ).scalar_one_or_none()
    return row


def set_watermark(
    session: Session,
    token_id: int,
    data_type: str,
    source: str,
    cursor: str,
    scope: str = "",
) -> None:
    upsert(
        session,
        IngestionWatermark,
        [
            {
                "token_id": token_id,
                "data_type": data_type,
                "source": source,
                "scope": scope,
                "last_cursor": cursor,
                "updated_at": datetime.now(UTC),
            }
        ],
    )


def record_ingestion_run(
    session: Session,
    *,
    data_type: str,
    source: str,
    started_at: datetime,
    finished_at: datetime | None,
    status: str,
    rows_written: int = 0,
    token_id: int | None = None,
    error: str | None = None,
    meta: dict | None = None,
) -> int:
    run = IngestionRun(
        data_type=data_type,
        source=source,
        token_id=token_id,
        started_at=started_at,
        finished_at=finished_at,
        status=status,
        rows_written=rows_written,
        error=error,
        meta=meta,
    )
    session.add(run)
    session.commit()
    return run.id
