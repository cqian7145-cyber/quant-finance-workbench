"""0002_research_and_backtest

Revision ID: 0002_research_and_backtest
Revises: 0001_reference_and_market
Create Date: 2026-12-17
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from app.db.session import Base
from app.models.entities import (
    BacktestMetric,
    BacktestRun,
    DailyReturn,
    Dataset,
    Experiment,
    FactorDefinition,
    FactorEvaluation,
    FactorValue,
    Portfolio,
    PortfolioTransaction,
    SimulatedFill,
    Strategy,
)

revision = "0002_research_and_backtest"
down_revision = "0001_reference_and_market"
branch_labels = None
depends_on = None

PHASE_TABLES = [
    Dataset.__table__,
    FactorDefinition.__table__,
    FactorValue.__table__,
    FactorEvaluation.__table__,
    Experiment.__table__,
    Strategy.__table__,
    BacktestRun.__table__,
    BacktestMetric.__table__,
    DailyReturn.__table__,
    SimulatedFill.__table__,
    Portfolio.__table__,
    PortfolioTransaction.__table__,
]


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(sa.text("CREATE SCHEMA IF NOT EXISTS research"))
    Base.metadata.create_all(bind=bind, tables=PHASE_TABLES)


def downgrade() -> None:
    bind = op.get_bind()
    Base.metadata.drop_all(bind=bind, tables=list(reversed(PHASE_TABLES)))
