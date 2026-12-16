"""0003_ai_system_and_mart_views

Revision ID: 0003_ai_system_and_mart_views
Revises: 0002_research_and_backtest
Create Date: 2026-12-17
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from app.db.session import Base, ensure_mart_views
from app.models.entities import (
    AgentRun,
    CompanyNote,
    DataSourceRecord,
    IngestionRun,
    IntegrationRecord,
    Job,
    QualityCheck,
    ResearchEvidence,
    ResearchReport,
    SavedScreener,
    ToolCallLog,
    WatchlistItem,
)

revision = "0003_ai_system_and_mart_views"
down_revision = "0002_research_and_backtest"
branch_labels = None
depends_on = None

PHASE_TABLES = [
    AgentRun.__table__,
    ToolCallLog.__table__,
    ResearchReport.__table__,
    ResearchEvidence.__table__,
    DataSourceRecord.__table__,
    IntegrationRecord.__table__,
    Job.__table__,
    IngestionRun.__table__,
    QualityCheck.__table__,
    WatchlistItem.__table__,
    CompanyNote.__table__,
    SavedScreener.__table__,
]


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(sa.text("CREATE SCHEMA IF NOT EXISTS ai"))
        op.execute(sa.text("CREATE SCHEMA IF NOT EXISTS system"))
        op.execute(sa.text("CREATE SCHEMA IF NOT EXISTS mart"))
    Base.metadata.create_all(bind=bind, tables=PHASE_TABLES)
    ensure_mart_views(bind.engine)


def downgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"
    p_mart = "mart." if is_pg else "mart_"
    for view_name in ("v_securities_overview", "v_backtest_leaderboard", "v_latest_filings"):
        op.execute(sa.text(f"DROP VIEW IF EXISTS {p_mart}{view_name}"))
    Base.metadata.drop_all(bind=bind, tables=list(reversed(PHASE_TABLES)))
