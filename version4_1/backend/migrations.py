"""
migrations.py — Non-destructive SQLite schema migration helper.

Preserves all existing rows in ``surveillance_incidents.db`` while adding
new columns to ``incidents`` and creating new Human-in-the-Loop tables.
"""

from __future__ import annotations

import logging
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

logger = logging.getLogger("surveillance.migrations")


async def _get_sqlite_columns(conn: AsyncConnection, table_name: str) -> set[str]:
    result = await conn.execute(text(f"PRAGMA table_info({table_name})"))
    return {row[1] for row in result.fetchall()}


async def run_migrations(conn: AsyncConnection) -> None:
    """Apply idempotent, non-destructive schema migrations."""
    dialect_name = conn.dialect.name
    if dialect_name != "sqlite":
        return

    # Ensure incidents table exists before inspecting columns
    tbl_check = await conn.execute(
        text("SELECT name FROM sqlite_master WHERE type='table' AND name='incidents'")
    )
    if tbl_check.fetchone() is None:
        return

    existing_cols = await _get_sqlite_columns(conn, "incidents")

    if "raw_confidence_score" not in existing_cols:
        logger.info("Migrating incidents table: adding raw_confidence_score column")
        await conn.execute(text("ALTER TABLE incidents ADD COLUMN raw_confidence_score FLOAT"))

    if "calibrated_threshold" not in existing_cols:
        logger.info("Migrating incidents table: adding calibrated_threshold column")
        await conn.execute(text("ALTER TABLE incidents ADD COLUMN calibrated_threshold FLOAT"))
