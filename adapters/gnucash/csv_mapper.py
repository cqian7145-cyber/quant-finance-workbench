from __future__ import annotations

import csv
import io
from pathlib import Path
from typing import Any


def probe_gnucash() -> dict[str, Any]:
    install_dir = Path("C:/Program Files (x86)/gnucash")
    return {
        "status": "AVAILABLE" if install_dir.exists() else "NOT_INSTALLED",
        "install_dir": str(install_dir),
        "installed": install_dir.exists(),
        "exchange_protocol": "Double-Entry Multi-Split CSV",
        "notes": "Exports simulated portfolio transactions to GnuCash-compatible CSV; never modifies live .gnucash files.",
    }


def export_portfolio_to_gnucash_csv(ledger_state: dict[str, Any]) -> str:
    """
    Converts AQUILA simulated portfolio transactions into GnuCash multi-account CSV rows.
    """
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Date", "Transaction ID", "Description", "Account", "Deposit", "Withdrawal", "Memo"])

    pname = ledger_state.get("name", "SimulatedPortfolio")
    cash_acct = f"Assets:SimInvestments:{pname}:Cash"

    for tx in reversed(ledger_state.get("transactions", [])):
        dt = tx["trade_date"]
        tx_id = tx["transaction_id"][:12]
        ttype = tx["transaction_type"]
        sym = tx.get("symbol") or "CASH"
        cash_amt = float(tx.get("cash_amount") or 0.0)
        fees = float(tx.get("fees") or 0.0)
        desc = f"[SIMULATION] {ttype} {sym}"

        if ttype == "BUY":
            gross = abs(cash_amt) - fees
            writer.writerow([dt, tx_id, desc, f"Assets:SimInvestments:{pname}:{sym}", f"{gross:.2f}", "", "Simulated Buy"])
            if fees > 0:
                writer.writerow([dt, tx_id, desc, "Expenses:SimCommissions", f"{fees:.2f}", "", "Simulated Fee"])
            writer.writerow([dt, tx_id, desc, cash_acct, "", f"{abs(cash_amt):.2f}", "Cash Outflow"])
        elif ttype == "SELL":
            gross = cash_amt + fees
            writer.writerow([dt, tx_id, desc, cash_acct, f"{cash_amt:.2f}", "", "Cash Proceeds"])
            if fees > 0:
                writer.writerow([dt, tx_id, desc, "Expenses:SimCommissions", f"{fees:.2f}", "", "Simulated Fee"])
            writer.writerow([dt, tx_id, desc, f"Assets:SimInvestments:{pname}:{sym}", "", f"{gross:.2f}", "Position Reduction"])
        elif ttype == "DIVIDEND":
            writer.writerow([dt, tx_id, desc, cash_acct, f"{cash_amt:.2f}", "", "Simulated Dividend"])
            writer.writerow([dt, tx_id, desc, f"Income:SimDividends:{sym}", "", f"{cash_amt:.2f}", "Dividend Credit"])
        elif ttype == "CASH_ADJUST" and cash_amt != 0:
            if cash_amt > 0:
                writer.writerow([dt, tx_id, desc, cash_acct, f"{cash_amt:.2f}", "", "Virtual Capital"])
                writer.writerow([dt, tx_id, desc, "Equity:SimOpeningBalances", "", f"{cash_amt:.2f}", "Virtual Capital"])
            else:
                writer.writerow([dt, tx_id, desc, "Equity:SimOpeningBalances", f"{abs(cash_amt):.2f}", "", "Virtual Withdrawal"])
                writer.writerow([dt, tx_id, desc, cash_acct, "", f"{abs(cash_amt):.2f}", "Virtual Withdrawal"])

    return buf.getvalue()
