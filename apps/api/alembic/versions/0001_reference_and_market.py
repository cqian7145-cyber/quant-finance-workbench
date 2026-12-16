"""0001_reference_and_market

Revision ID: 0001_reference_and_market
Revises: None
Create Date: 2026-12-17
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from app.db.session import Base
from app.models.entities import (
    CorporateAction,
    DailyBar,
    Filing,
    FinancialFact,
    MacroObservation,
    Security,
    SymbolHistory,
    TradingCalendar,
    UniverseMembership,
)

revision = "0001_reference_and_market"
down_revision = None
branch_labels = None
depends_on = None

PHASE_TABLES = [
    Security.__table__,
    SymbolHistory.__table__,
    TradingCalendar.__table__,
    UniverseMembership.__table__,
    DailyBar.__table__,
    CorporateAction.__table__,
    Filing.__table__,
    FinancialFact.__table__,
    MacroObservation.__table__,
]


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(sa.text("CREATE SCHEMA IF NOT EXISTS reference"))
        op.execute(sa.text("CREATE SCHEMA IF NOT EXISTS market"))
    Base.metadata.create_all(bind=bind, tables=PHASE_TABLES)


def downgrade() -> None:
    bind = op.get_bind()
    Base.metadata.drop_all(bind=bind, tables=list(reversed(PHASE_TABLES)))
