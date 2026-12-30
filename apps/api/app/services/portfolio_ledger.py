from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any
from sqlalchemy import delete, desc, select
from sqlalchemy.orm import Session

from app.core.errors import AquilaError
from app.models.entities import DailyBar, Portfolio, PortfolioSnapshot, PortfolioTransaction, Security
from app.services.data_pipeline import resolve_security


def _load_symbol_price_lookup(db: Session, symbols: set[str]) -> dict[str, list[tuple[date, Decimal, str]]]:
    """Batch-loads historical daily closes for all portfolio symbols in 1 SQL query (eliminating N+1 queries)."""
    if not symbols:
        return {}
    bars = db.scalars(
        select(DailyBar)
        .where(DailyBar.symbol.in_(sorted(symbols)))
        .order_by(DailyBar.symbol.asc(), DailyBar.trade_date.asc())
    ).all()
    out: dict[str, list[tuple[date, Decimal, str]]] = {}
    for b in bars:
        if b.close_raw and b.close_raw > 0:
            out.setdefault(b.symbol, []).append((b.trade_date, Decimal(str(b.close_raw)), b.source_name))
    return out


def _price_as_of(
    price_series: list[tuple[date, Decimal, str]],
    target_date: date | None,
    fallback_avg_cost: Decimal,
) -> tuple[Decimal, str | None, str]:
    if not price_series:
        return fallback_avg_cost, None, "cost_basis_fallback"
    if target_date is None:
        last_dt, last_px, last_src = price_series[-1]
        return last_px, last_dt.isoformat(), last_src
    chosen: tuple[date, Decimal, str] | None = None
    for dt_val, px_val, src_val in price_series:
        if dt_val <= target_date:
            chosen = (dt_val, px_val, src_val)
        else:
            break
    if chosen is not None:
        return chosen[1], chosen[0].isoformat(), chosen[2]
    return fallback_avg_cost, None, "cost_basis_fallback"


def _replay_transactions_chronologically(
    initial_cash: Decimal,
    txs: list[Any],
    price_lookup: dict[str, list[tuple[date, Decimal, str]]],
    strict_validation: bool = False,
) -> dict[str, Any]:
    """
    Replays all portfolio transactions in strict `(trade_date, created_at)` order while:
    1) Validating that cash NEVER drops below -$0.01 and share holdings NEVER go negative at ANY
       historical intermediate point (catching invalid back-dated BUY/SELL insertions!).
    2) Computing GIPS Unitized NAV (`unit_nav`, `units_outstanding`) where external `CASH_ADJUST`
       deposits/withdrawals mint or redeem units at pre-flow `unit_nav` WITHOUT distorting investment return!
    """
    cash = Decimal(str(initial_cash))
    units_outstanding = Decimal(str(initial_cash))  # Initial Unit NAV = $1.00000000
    unit_nav = Decimal("1.00000000")
    net_external_flow = Decimal("0")
    realized_pnl = Decimal("0")
    dividend_income = Decimal("0")
    total_fees = Decimal("0")

    # symbol -> {"qty": Decimal, "cost_basis": Decimal, "security_id": str | None}
    book: dict[str, dict[str, Any]] = {}
    snapshots: list[dict[str, Any]] = []

    def _book_market_value(as_of: date | None) -> Decimal:
        mv = Decimal("0")
        for s_key, ent in book.items():
            q_val = ent["qty"]
            if q_val <= Decimal("1e-9"):
                continue
            avg_c = ent["cost_basis"] / q_val
            px, _, _ = _price_as_of(price_lookup.get(s_key, []), as_of, avg_c)
            mv += q_val * px
        return mv

    for tx in txs:
        t_type = tx.transaction_type
        t_date: date = tx.trade_date
        fee = Decimal(str(tx.fees or 0))
        sym = tx.symbol or ""
        cash_amt = Decimal(str(tx.cash_amount))

        if t_type == "CASH_ADJUST":
            # Value existing portfolio BEFORE external deposit/withdrawal to maintain GIPS TWR invariance!
            pre_flow_equity = cash + _book_market_value(t_date)
            if units_outstanding > Decimal("1e-9") and pre_flow_equity > Decimal("0"):
                unit_nav = pre_flow_equity / units_outstanding
            if strict_validation and (cash + cash_amt) < Decimal("-0.01"):
                raise AquilaError(
                    code="INSUFFICIENT_SIMULATED_CASH",
                    message=f"Simulated withdrawal on {t_date} would drive historical cash balance negative.",
                    status_code=400,
                )
            delta_units = (cash_amt / unit_nav) if unit_nav > Decimal("0") else cash_amt
            if strict_validation and (units_outstanding + delta_units) < Decimal("0"):
                raise AquilaError(
                    code="INVALID_CASH_ADJUST",
                    message="Withdrawal exceeds total simulated portfolio equity.",
                    status_code=400,
                )
            cash += cash_amt
            net_external_flow += cash_amt
            units_outstanding += delta_units
            total_fees += fee
        elif t_type == "BUY" and sym and tx.quantity and tx.price:
            q = Decimal(str(tx.quantity))
            p = Decimal(str(tx.price))
            if strict_validation and (cash + cash_amt) < Decimal("-0.01"):
                raise AquilaError(
                    code="INSUFFICIENT_SIMULATED_CASH",
                    message=(
                        f"Simulated cash balance on {t_date.isoformat()} is insufficient for BUY "
                        f"({sym} qty={q} @ ${p}; available=${cash:.2f})."
                    ),
                    status_code=400,
                )
            cash += cash_amt
            total_fees += fee
            entry = book.setdefault(
                sym, {"qty": Decimal("0"), "cost_basis": Decimal("0"), "security_id": tx.security_id}
            )
            entry["qty"] += q
            entry["cost_basis"] += (q * p) + fee
        elif t_type == "SELL" and sym and tx.quantity and tx.price:
            q = Decimal(str(tx.quantity))
            p = Decimal(str(tx.price))
            entry = book.get(sym)
            held_qty = entry["qty"] if entry else Decimal("0")
            if strict_validation and q > held_qty + Decimal("1e-7"):
                raise AquilaError(
                    code="INSUFFICIENT_SIMULATED_SHARES",
                    message=f"Cash simulation prohibits short selling on {t_date.isoformat()}: held={held_qty}, requested sell={q}.",
                    status_code=400,
                )
            cash += cash_amt
            total_fees += fee
            if entry and entry["qty"] > 0:
                avg_cost = entry["cost_basis"] / entry["qty"]
                realized_pnl += (q * (p - avg_cost)) - fee
                remaining = entry["qty"] - q
                if remaining <= Decimal("1e-9"):
                    book.pop(sym, None)
                else:
                    entry["qty"] = remaining
                    entry["cost_basis"] = remaining * avg_cost
        elif t_type == "DIVIDEND":
            cash += cash_amt
            total_fees += fee
            dividend_income += cash_amt
        elif t_type == "SPLIT" and sym and tx.split_ratio:
            ratio = Decimal(str(tx.split_ratio))
            entry = book.get(sym)
            if entry and entry["qty"] > 0 and ratio > 0:
                entry["qty"] = entry["qty"] * ratio

        if strict_validation and cash < Decimal("-0.01"):
            raise AquilaError(
                code="INSUFFICIENT_SIMULATED_CASH",
                message=f"Chronological ledger validation failed: cash turned negative (${cash:.2f}) after {t_date.isoformat()}.",
                status_code=400,
            )

        post_mv = _book_market_value(t_date)
        post_eq = cash + post_mv
        if units_outstanding > Decimal("1e-9"):
            unit_nav = post_eq / units_outstanding
        snapshots.append(
            {
                "snapshot_date": t_date,
                "cash_balance": cash,
                "positions_value": post_mv,
                "total_equity": post_eq,
                "net_external_flow": net_external_flow,
                "units_outstanding": units_outstanding,
                "unit_nav": unit_nav,
                "twr_cumulative": float(unit_nav - Decimal("1")),
            }
        )

    return {
        "cash": cash,
        "units_outstanding": units_outstanding,
        "net_external_flow": net_external_flow,
        "realized_pnl": realized_pnl,
        "dividend_income": dividend_income,
        "total_fees": total_fees,
        "book": book,
        "snapshots": snapshots,
    }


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

    fee_dec = Decimal(f"{max(0.0, fees):.8f}")

    if tx_type == "BUY":
        if sec is None or not quantity or quantity <= 0 or not price or price <= 0:
            raise AquilaError("INVALID_BUY_ARGS", "BUY requires symbol, positive quantity, and positive price.", status_code=400)
        qty_dec: Decimal | None = Decimal(f"{quantity:.8f}")
        px_dec: Decimal | None = Decimal(f"{price:.8f}")
        assert qty_dec is not None and px_dec is not None
        cash_delta = -(qty_dec * px_dec + fee_dec)
        split_dec = None
    elif tx_type == "SELL":
        if sec is None or not quantity or quantity <= 0 or not price or price <= 0:
            raise AquilaError("INVALID_SELL_ARGS", "SELL requires symbol, positive quantity, and positive price.", status_code=400)
        qty_dec = Decimal(f"{quantity:.8f}")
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

    candidate_tx = PortfolioTransaction(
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

    # Validate full chronological timeline (including back-dated insertion!) BEFORE committing!
    existing_txs = list(
        db.scalars(
            select(PortfolioTransaction)
            .where(PortfolioTransaction.portfolio_id == portfolio_id)
            .order_by(PortfolioTransaction.trade_date.asc(), PortfolioTransaction.created_at.asc())
        ).all()
    )
    merged_timeline = sorted(
        [*existing_txs, candidate_tx],
        key=lambda t: (t.trade_date, t.created_at.timestamp() if getattr(t, "created_at", None) else float("inf")),
    )
    all_syms = {t.symbol for t in merged_timeline if t.symbol}
    px_lookup = _load_symbol_price_lookup(db, all_syms)
    _replay_transactions_chronologically(
        Decimal(str(portfolio.initial_cash)),
        merged_timeline,
        px_lookup,
        strict_validation=True,
    )

    db.add(candidate_tx)
    db.commit()
    db.refresh(candidate_tx)
    return candidate_tx


def rebuild_portfolio_ledger(db: Session, portfolio_id: str) -> dict[str, Any]:
    """
    Deterministically reconstructs cash, positions, cost basis, realized/unrealized PnL,
    dividend income, GIPS Time-Weighted Return (`total_return` / `unit_nav`), and persists
    `research.portfolio_snapshots` using batched SQL queries.
    """
    portfolio = db.get(Portfolio, portfolio_id)
    if portfolio is None:
        raise AquilaError("PORTFOLIO_NOT_FOUND", f"Portfolio '{portfolio_id}' not found.", status_code=404)

    txs = list(
        db.scalars(
            select(PortfolioTransaction)
            .where(PortfolioTransaction.portfolio_id == portfolio_id)
            .order_by(PortfolioTransaction.trade_date.asc(), PortfolioTransaction.created_at.asc())
        ).all()
    )

    all_syms = {t.symbol for t in txs if t.symbol}
    px_lookup = _load_symbol_price_lookup(db, all_syms)
    replayed = _replay_transactions_chronologically(
        Decimal(str(portfolio.initial_cash)),
        txs,
        px_lookup,
        strict_validation=False,
    )

    cash: Decimal = replayed["cash"]
    units_outstanding: Decimal = replayed["units_outstanding"]
    net_external_flow: Decimal = replayed["net_external_flow"]
    realized_pnl: Decimal = replayed["realized_pnl"]
    dividend_income: Decimal = replayed["dividend_income"]
    total_fees: Decimal = replayed["total_fees"]
    book: dict[str, dict[str, Any]] = replayed["book"]

    sec_ids = [ent["security_id"] for ent in book.values() if ent.get("security_id")]
    sec_map = {
        s.security_id: s
        for s in (
            db.scalars(select(Security).where(Security.security_id.in_(sec_ids))).all()
            if sec_ids
            else []
        )
    }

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
        sec = sec_map.get(entry["security_id"]) if entry.get("security_id") else None
        mkt_price, price_date, price_source = _price_as_of(px_lookup.get(sym, []), None, avg_cost)

        mkt_val = qty * mkt_price
        unreal = mkt_val - cost_basis
        unreal_pct = float(unreal / cost_basis) if cost_basis > 0 else 0.0
        total_market_val += mkt_val
        total_unrealized += unreal

        sector_name = sec.sector if sec and sec.sector else "Uncategorized"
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
    current_unit_nav = (total_equity / units_outstanding) if units_outstanding > Decimal("1e-9") else Decimal("1")
    twr_return = float(current_unit_nav - Decimal("1"))

    # Persist deduplicated daily snapshots into `research.portfolio_snapshots`
    snap_by_date: dict[date, dict[str, Any]] = {}
    for sn in replayed["snapshots"]:
        snap_by_date[sn["snapshot_date"]] = sn
    if snap_by_date:
        try:
            db.execute(delete(PortfolioSnapshot).where(PortfolioSnapshot.portfolio_id == portfolio_id))
            db.add_all(
                [
                    PortfolioSnapshot(portfolio_id=portfolio_id, **sn_val)
                    for _, sn_val in sorted(snap_by_date.items())
                ]
            )
            db.commit()
        except Exception:
            db.rollback()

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
    net_invested_capital = init_cash_f + float(net_external_flow)
    economic_profit = total_eq_f - net_invested_capital

    return {
        "portfolio_id": portfolio.portfolio_id,
        "name": portfolio.name,
        "description": portfolio.description,
        "base_currency": portfolio.base_currency,
        "simulation": True,
        "return_methodology": "GIPS_UNITIZED_TIME_WEIGHTED_RETURN",
        "initial_cash": round(init_cash_f, 2),
        "net_external_cash_flow": round(float(net_external_flow), 2),
        "net_invested_capital": round(net_invested_capital, 2),
        "units_outstanding": round(float(units_outstanding), 4),
        "unit_nav": round(float(current_unit_nav), 6),
        "cash_balance": round(float(cash), 2),
        "positions_market_value": round(float(total_market_val), 2),
        "total_equity": round(total_eq_f, 2),
        "total_return": round(twr_return, 6),
        "twr_return": round(twr_return, 6),
        "economic_profit": round(economic_profit, 2),
        "realized_pnl": round(float(realized_pnl), 2),
        "unrealized_pnl": round(float(total_unrealized), 2),
        "dividend_income": round(float(dividend_income), 2),
        "total_fees": round(float(total_fees), 2),
        "positions": positions_out,
        "sector_exposure": sector_exposure,
        "nav_history": [
            {
                "date": d_key.isoformat(),
                "total_equity": round(float(sv["total_equity"]), 2),
                "unit_nav": round(float(sv["unit_nav"]), 6),
                "twr_cumulative": round(float(sv["twr_cumulative"]), 6),
            }
            for d_key, sv in sorted(snap_by_date.items())
        ],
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
