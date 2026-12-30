from __future__ import annotations

from decimal import Decimal
from typing import Any
from fastapi import APIRouter, Depends
from fastapi.responses import PlainTextResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from adapters.gnucash.csv_mapper import export_portfolio_to_gnucash_csv
from app.api.v1.schemas import PortfolioCreateRequest, PortfolioTransactionRequest
from app.db.session import get_db
from app.models.entities import Portfolio
from app.services.portfolio_ledger import rebuild_portfolio_ledger, record_simulated_transaction

router = APIRouter()


@router.get("/portfolios")
def list_portfolios(db: Session = Depends(get_db)) -> dict[str, Any]:
    rows = db.scalars(select(Portfolio).order_by(Portfolio.created_at.asc())).all()
    return {
        "simulation_only": True,
        "return_methodology": "GIPS_UNITIZED_TIME_WEIGHTED_RETURN",
        "portfolios": [rebuild_portfolio_ledger(db, p.portfolio_id) for p in rows],
    }


@router.post("/portfolios")
def create_portfolio(req: PortfolioCreateRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    p = Portfolio(
        name=req.name,
        description=req.description,
        initial_cash=Decimal(f"{req.initial_cash:.2f}"),
        base_currency=req.base_currency.upper()[:3],
        status="ACTIVE",
    )
    db.add(p)
    db.commit()
    db.refresh(p)
    return rebuild_portfolio_ledger(db, p.portfolio_id)


@router.get("/portfolios/{portfolio_id}")
def get_portfolio(portfolio_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    return rebuild_portfolio_ledger(db, portfolio_id)


@router.post("/portfolios/{portfolio_id}/transactions")
def add_portfolio_transaction(
    portfolio_id: str,
    req: PortfolioTransactionRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    record_simulated_transaction(
        db=db,
        portfolio_id=portfolio_id,
        transaction_type=req.transaction_type,
        trade_date=req.trade_date,
        symbol=req.symbol,
        quantity=req.quantity,
        price=req.price,
        fees=req.fees,
        cash_amount=req.cash_amount,
        split_ratio=req.split_ratio,
        note=req.note,
    )
    return rebuild_portfolio_ledger(db, portfolio_id)


@router.get("/portfolios/{portfolio_id}/export/gnucash", response_class=PlainTextResponse)
def export_portfolio_gnucash_csv(portfolio_id: str, db: Session = Depends(get_db)) -> PlainTextResponse:
    state = rebuild_portfolio_ledger(db, portfolio_id)
    csv_data = export_portfolio_to_gnucash_csv(state)
    return PlainTextResponse(
        content=csv_data,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="aquila_sim_{portfolio_id[:8]}_gnucash.csv"'},
    )
