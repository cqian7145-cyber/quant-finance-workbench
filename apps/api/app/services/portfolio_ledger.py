from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.core.errors import AquilaError
from app.models.entities import DailyBar, Portfolio, PortfolioTransaction, Security
from app.services.data_pipeline import resolve_security


def record_simulated_transaction(
    db: Session,
    portfolio_id: str,
    transaction_type: str,
    trade_date: date,
    symbol: str | None = None,
    quantity: float | None = None,
    price: float | None = None,
    fees: float = 0.0,
    cash_amount: float | None = None,
    split_ratio: float | None = None,
    note: str | None = None,
) -> PortfolioTransaction:
    portfolio = db.get(Portfolio, portfolio_id)
    if portfolio is None:
        raise AquilaError("PORTFOLIO_NOT_FOUND", f"Portfolio '{portfolio_id}' not found.", status_code=404)

    tx_type = transaction_type.strip().upper()
    if tx_type not in {"BUY", "SELL", "DIVIDEND", "SPLIT", "CASH_ADJUST"}:
        raise AquilaError("INVALID_TX_TYPE", f"Unsupported transaction type '{tx_type}'.", status_code=400)

    sec: Security | None = None
    if symbol:
        sec = resolve_security(db, symbol)

    current_state = rebuild_portfolio_ledger(db, portfolio_id)
    fee_dec = Decimal(f"{max(0.0, fees):.8f}")

    if tx_type == "BUY":
        if sec is None or not quantity or quantity <= 0 or not price or price <= 0:
            raise AquilaError("INVALID_BUY_ARGS", "BUY requires symbol, positive quantity, and positive price.", status_code=400)
        qty_dec = Decimal(f"{quantity:.8f}")
        px_dec = Decimal(f"{price:.8f}")
        cash_delta = -(qty_dec * px_dec + fee_dec)
        if Decimal(str(current_state["cash_balance"])) + cash_delta < Decimal("-0.01"):
            raise AquilaError(
                code="INSUFFICIENT_SIMULATED_CASH",
                message="Simulated cash balance is insufficient for this virtual BUY transaction.",
                status_code=400,
            )
        split_dec = None
    elif tx_type == "SELL":
        if sec is None or not quantity or quantity <= 0 or not price or price <= 0:
            raise AquilaError("INVALID_SELL_ARGS", "SELL requires symbol, positive quantity, and positive price.", status_code=400)
        held_map = {p["symbol"]: Decimal(str(p["quantity"])) for p in current_state["positions"]}
        held_qty = held_map.get(sec.canonical_symbol, Decimal("0"))
        qty_dec = Decimal(f"{quantity:.8f}")
        if qty_dec > held_qty + Decimal("1e-7"):
            raise AquilaError(
                code="INSUFFICIENT_SIMULATED_SHARES",
                message=f"V1 cash simulation prohibits short selling: held={held_qty}, requested sell={qty_dec}.",
                status_code=400,
            )
        px_dec = Decimal(f"{price:.8f}")
        cash_delta = (qty_dec * px_dec) - fee_dec
        split_dec = None
    elif tx_type == "DIVIDEND":
        if sec is None or cash_amount is None or cash_amount <= 0:
            raise AquilaError("INVALID_DIVIDEND_ARGS", "DIVIDEND requires symbol and positive cash_amount.", status_code=400)
        qty_dec = None
        px_dec = None
        split_dec = None
        cash_delta = Decimal(f"{cash_amount:.8f}") - fee_dec
    elif tx_type == "SPLIT":
        if sec is None or not split_ratio or split_ratio <= 0:
            raise AquilaError("INVALID_SPLIT_ARGS", "SPLIT requires symbol and positive split_ratio.", status_code=400)
        qty_dec = None
        px_dec = None
        split_dec = Decimal(f"{split_ratio:.8f}")
        cash_delta = Decimal("0")
    else:
        if cash_amount is None:
            raise AquilaError("INVALID_CASH_ADJUST", "CASH_ADJUST requires cash_amount.", status_code=400)
        qty_dec = None
        px_dec = None
        split_dec = None
        cash_delta = Decimal(f"{cash_amount:.8f}")

    tx = PortfolioTransaction(
        portfolio_id=portfolio.portfolio_id,
        security_id=sec.security_id if sec else None,
        symbol=sec.canonical_symbol if sec else None,
        transaction_type=tx_type,
        trade_date=trade_date,
        quantity=qty_dec,
        price=px_dec,
        split_ratio=split_dec,
        fees=fee_dec,
        cash_amount=cash_delta,
        currency=portfolio.base_currency,
        note=note,
        source="MANUAL_SIMULATION",
        simulation=True,
    )
    db.add(tx)
    db.commit()
    db.refresh(tx)
    return tx


def rebuild_portfolio_ledger(db: Session, portfolio_id: str) -> dict[str, Any]:
    """
    Deterministically reconstructs cash, positions, cost basis, realized/unrealized PnL,
    dividend income, and sector exposures solely from `initial_cash` + `portfolio_transactions`.
    """
    portfolio = db.get(Portfolio, portfolio_id)
    if portfolio is None:
        raise AquilaError("PORTFOLIO_NOT_FOUND", f"Portfolio '{portfolio_id}' not found.", status_code=404)

    txs = db.scalars(
        select(PortfolioTransaction)
        .where(PortfolioTransaction.portfolio_id == portfolio_id)
        .order_by(PortfolioTransaction.trade_date.asc(), PortfolioTransaction.created_at.asc())
    ).all()

    cash = Decimal(str(portfolio.initial_cash))
    realized_pnl = Decimal("0")
    dividend_income = Decimal("0")
    total_fees = Decimal("0")

    # symbol -> {"qty": Decimal, "cost_basis": Decimal, "security_id": str}
    book: dict[str, dict[str, Any]] = {}

    for tx in txs:
        cash += Decimal(str(tx.cash_amount))
        fee = Decimal(str(tx.fees or 0))
        total_fees += fee
        sym = tx.symbol or ""

        if tx.transaction_type == "BUY" and sym and tx.quantity and tx.price:
            q = Decimal(str(tx.quantity))
            p = Decimal(str(tx.price))
            entry = book.setdefault(
                sym, {"qty": Decimal("0"), "cost_basis": Decimal("0"), "security_id": tx.security_id}
            )
            entry["qty"] += q
            entry["cost_basis"] += (q * p) + fee
        elif tx.transaction_type == "SELL" and sym and tx.quantity and tx.price:
            q = Decimal(str(tx.quantity))
            p = Decimal(str(tx.price))
            entry = book.get(sym)
            if entry and entry["qty"] > 0:
                avg_cost = entry["cost_basis"] / entry["qty"]
                realized_pnl += (q * (p - avg_cost)) - fee
                remaining = entry["qty"] - q
                if remaining <= Decimal("1e-9"):
                    book.pop(sym, None)
                else:
                    entry["qty"] = remaining
                    entry["cost_basis"] = remaining * avg_cost
        elif tx.transaction_type == "DIVIDEND":
            dividend_income += Decimal(str(tx.cash_amount))
        elif tx.transaction_type == "SPLIT" and sym and tx.split_ratio:
            ratio = Decimal(str(tx.split_ratio))
            entry = book.get(sym)
            if entry and entry["qty"] > 0 and ratio > 0:
                entry["qty"] = entry["qty"] * ratio
                # Total cost basis stays unchanged across a stock split!

    positions_out: list[dict[str, Any]] = []
    total_market_val = Decimal("0")
    total_unrealized = Decimal("0")
    sector_totals: dict[str, float] = {}

    for sym, entry in sorted(book.items()):
        qty = entry["qty"]
        if qty <= Decimal("1e-9"):
            continue
        cost_basis = entry["cost_basis"]
        avg_cost = cost_basis / qty

        sec = db.get(Security, entry["security_id"]) if entry["security_id"] else None
        latest_bar = db.scalar(
            select(DailyBar)
            .where(DailyBar.symbol == sym)
            .order_by(desc(DailyBar.trade_date))
            .limit(1)
        )
        if latest_bar and latest_bar.close_raw:
            mkt_price = Decimal(str(latest_bar.close_raw))
            price_date = latest_bar.trade_date.isoformat()
            price_source = latest_bar.source_name
        else:
            mkt_price = avg_cost
            price_date = None
            price_source = "cost_basis_fallback"

        mkt_val = qty * mkt_price
        unreal = mkt_val - cost_basis
        unreal_pct = float(unreal / cost_basis) if cost_basis > 0 else 0.0
        total_market_val += mkt_val
        total_unrealized += unreal

        sector_name = (sec.sector if sec and sec.sector else "Uncategorized")
        sector_totals[sector_name] = sector_totals.get(sector_name, 0.0) + float(mkt_val)

        positions_out.append(
            {
                "symbol": sym,
                "security_id": entry["security_id"],
                "company_name": sec.company_name if sec else sym,
                "sector": sector_name,
                "quantity": round(float(qty), 6),
                "average_cost": round(float(avg_cost), 4),
                "market_price": round(float(mkt_price), 4),
                "price_as_of": price_date,
                "price_source": price_source,
                "market_value": round(float(mkt_val), 2),
                "cost_basis": round(float(cost_basis), 2),
                "unrealized_pnl": round(float(unreal), 2),
                "unrealized_return": round(unreal_pct, 6),
            }
        )

    total_equity = cash + total_market_val
    for pos in positions_out:
        pos["weight"] = round(pos["market_value"] / float(total_equity), 6) if total_equity > 0 else 0.0

    sector_exposure = [
        {
            "sector": sec_name,
            "market_value": round(val, 2),
            "weight": round(val / float(total_equity), 6) if total_equity > 0 else 0.0,
        }
        for sec_name, val in sorted(sector_totals.items(), key=lambda x: x[1], reverse=True)
    ]

    init_cash_f = float(portfolio.initial_cash)
    total_eq_f = float(total_equity)
    total_ret = ((total_eq_f / init_cash_f) - 1.0) if init_cash_f > 0 else 0.0

    return {
        "portfolio_id": portfolio.portfolio_id,
        "name": portfolio.name,
        "description": portfolio.description,
        "base_currency": portfolio.base_currency,
        "simulation": True,
        "initial_cash": round(init_cash_f, 2),
        "cash_balance": round(float(cash), 2),
        "positions_market_value": round(float(total_market_val), 2),
        "total_equity": round(total_eq_f, 2),
        "total_return": round(total_ret, 6),
        "realized_pnl": round(float(realized_pnl), 2),
        "unrealized_pnl": round(float(total_unrealized), 2),
        "dividend_income": round(float(dividend_income), 2),
        "total_fees": round(float(total_fees), 2),
        "positions": positions_out,
        "sector_exposure": sector_exposure,
        "transactions": [
            {
                "transaction_id": t.transaction_id,
                "trade_date": t.trade_date.isoformat(),
                "transaction_type": t.transaction_type,
                "symbol": t.symbol,
                "quantity": float(t.quantity) if t.quantity is not None else None,
                "price": float(t.price) if t.price is not None else None,
                "split_ratio": float(t.split_ratio) if t.split_ratio is not None else None,
                "fees": float(t.fees or 0),
                "cash_amount": round(float(t.cash_amount), 2),
                "note": t.note,
                "simulation": True,
            }
            for t in reversed(txs)
        ],
    }
