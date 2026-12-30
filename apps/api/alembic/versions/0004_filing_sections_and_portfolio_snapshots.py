"""0004_filing_sections_and_portfolio_snapshots

Revision ID: 0004_filing_sections_and_portfolio_snapshots
Revises: 0003_ai_system_and_mart_views
Create Date: 2026-12-17
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from app.db.session import Base
from app.models.entities import FilingSection, PortfolioSnapshot

revision = "0004_filing_sections_and_portfolio_snapshots"
down_revision = "0003_ai_system_and_mart_views"
branch_labels = None
depends_on = None

PHASE_TABLES = [
    FilingSection.__table__,
    PortfolioSnapshot.__table__,
]


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(sa.text("CREATE SCHEMA IF NOT EXISTS market"))
        op.execute(sa.text("CREATE SCHEMA IF NOT EXISTS research"))
    Base.metadata.create_all(bind=bind, tables=PHASE_TABLES)


def downgrade() -> None:
    bind = op.get_bind()
    Base.metadata.drop_all(bind=bind, tables=list(reversed(PHASE_TABLES)))
