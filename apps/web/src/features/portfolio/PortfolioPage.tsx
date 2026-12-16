import React, { useEffect, useState } from "react";
import { Download, ShieldAlert, Wallet } from "lucide-react";
import { API_BASE, apiRequest } from "../../lib/api";
import { fmtCurrency, fmtNumber, fmtPercent, gainColorClass } from "../../lib/format";

export const PortfolioPage: React.FC = () => {
  const [portfolios, setPortfolios] = useState<any[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [txType, setTxType] = useState("BUY");
  const [symbol, setSymbol] = useState("MSFT");
  const [tradeDate, setTradeDate] = useState(new Date().toISOString().slice(0, 10));
  const [quantity, setQuantity] = useState("25");
  const [price, setPrice] = useState("420");
  const [fees, setFees] = useState("2.50");
  const [cashAmt, setCashAmt] = useState("150");
  const [splitRatio, setSplitRatio] = useState("2.0");
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);

  const loadPortfolios = async () => {
    try {
      const res = await apiRequest<any>("/api/v1/portfolios");
      const list = res.portfolios || [];
      setPortfolios(list);
      if (list.length && !selectedId) setSelectedId(list[0].portfolio_id);
    } catch (e: any) {
      setError(e.message);
    }
  };

  useEffect(() => {
    loadPortfolios();
  }, []);

  const current = portfolios.find((p) => p.portfolio_id === selectedId) || portfolios[0];

  const submitTx = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!current) return;
    setError(null);
    try {
      await apiRequest(`/api/v1/portfolios/${current.portfolio_id}/transactions`, {
        method: "POST",
        body: JSON.stringify({
          transaction_type: txType,
          trade_date: tradeDate,
          symbol: txType === "CASH_ADJUST" ? null : symbol.toUpperCase(),
          quantity: ["BUY", "SELL"].includes(txType) ? Number(quantity) : null,
          price: ["BUY", "SELL"].includes(txType) ? Number(price) : null,
          fees: Number(fees || 0),
          cash_amount: ["DIVIDEND", "CASH_ADJUST"].includes(txType) ? Number(cashAmt) : null,
          split_ratio: txType === "SPLIT" ? Number(splitRatio) : null,
          note: note || null,
        }),
      });
      setNote("");
      await loadPortfolios();
    } catch (e: any) {
      setError(e.message);
    }
  };

  return (
    <div className="space-y-5 p-5">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 dark:border-slate-800 pb-4">
        <div>
          <h1 className="text-xl font-semibold">Simulated Portfolio Ledger (`simulation = true`)</h1>
          <p className="text-xs text-slate-400">
            Deterministic transaction-rebuilt accounting · Cash, cost basis, dividends, splits &amp; sector exposure · GnuCash double-entry CSV export
          </p>
        </div>
        {current && (
          <a
            href={`${API_BASE}/api/v1/portfolios/${current.portfolio_id}/export/gnucash`}
            className="inline-flex items-center gap-1.5 rounded border border-slate-700 px-3 py-1.5 text-xs hover:bg-slate-800"
          >
            <Download className="h-3.5 w-3.5" /> Export GnuCash CSV
          </a>
        )}
      </div>

      <div className="flex items-center gap-2 rounded border border-sky-500/30 bg-sky-500/10 px-3 py-2 text-xs text-sky-300">
        <ShieldAlert className="h-4 w-4 shrink-0" />
        <span>
          <strong>Simulation Boundary:</strong> AQUILA V1 has zero broker order-execution or fund-transfer endpoints. All transactions below are virtual paper ledger records.
        </span>
      </div>

      {error && (
        <div className="rounded border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-400">{error}</div>
      )}

      {current && (
        <>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
            {[
              ["Total Simulated Equity", fmtCurrency(current.total_equity), null],
              ["Virtual Cash Balance", fmtCurrency(current.cash_balance), null],
              ["Positions Market Value", fmtCurrency(current.positions_market_value), null],
              ["Total Return", fmtPercent(current.total_return), current.total_return],
              ["Unrealized PnL", fmtCurrency(current.unrealized_pnl), current.unrealized_pnl],
              ["Realized PnL + Divs", fmtCurrency(current.realized_pnl + current.dividend_income), current.realized_pnl + current.dividend_income],
            ].map(([lbl, val, num]: any) => (
              <div
                key={lbl}
                className="rounded border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 p-3"
              >
                <div className="text-[11px] text-slate-400">{lbl}</div>
                <div className={`mt-1 font-mono text-base font-bold ${num !== null ? gainColorClass(num) : ""}`}>
                  {val}
                </div>
              </div>
            ))}
          </div>

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
            {/* Record Virtual Transaction */}
            <form
              onSubmit={submitTx}
              className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 p-4 space-y-3 text-xs lg:col-span-4"
            >
              <h3 className="flex items-center gap-1.5 text-sm font-semibold">
                <Wallet className="h-4 w-4 text-sky-400" /> Record Virtual Transaction
              </h3>
              <div className="grid grid-cols-2 gap-2">
                <label className="space-y-1">
                  <span className="text-slate-400">Type</span>
                  <select
                    value={txType}
                    onChange={(e) => setTxType(e.target.value)}
                    className="w-full rounded border border-slate-700 bg-slate-50 dark:bg-slate-900 px-2 py-1.5 font-mono"
                  >
                    <option value="BUY">BUY</option>
                    <option value="SELL">SELL</option>
                    <option value="DIVIDEND">DIVIDEND</option>
                    <option value="SPLIT">SPLIT</option>
                    <option value="CASH_ADJUST">CASH_ADJUST</option>
                  </select>
                </label>
                <label className="space-y-1">
                  <span className="text-slate-400">Trade Date</span>
                  <input
                    type="date"
                    value={tradeDate}
                    onChange={(e) => setTradeDate(e.target.value)}
                    className="w-full rounded border border-slate-700 bg-transparent px-2 py-1.5 font-mono"
                  />
                </label>
              </div>

              {txType !== "CASH_ADJUST" && (
                <label className="block space-y-1">
                  <span className="text-slate-400">Symbol</span>
                  <input
                    type="text"
                    value={symbol}
                    onChange={(e) => setSymbol(e.target.value)}
                    className="w-full rounded border border-slate-700 bg-transparent px-2.5 py-1.5 font-mono uppercase"
                  />
                </label>
              )}

              {["BUY", "SELL"].includes(txType) && (
                <div className="grid grid-cols-3 gap-2">
                  <label className="space-y-1">
                    <span className="text-slate-400">Shares</span>
                    <input
                      type="number"
                      step="any"
                      value={quantity}
                      onChange={(e) => setQuantity(e.target.value)}
                      className="w-full rounded border border-slate-700 bg-transparent px-2 py-1.5 font-mono"
                    />
                  </label>
                  <label className="space-y-1">
                    <span className="text-slate-400">Price ($)</span>
                    <input
                      type="number"
                      step="any"
                      value={price}
                      onChange={(e) => setPrice(e.target.value)}
                      className="w-full rounded border border-slate-700 bg-transparent px-2 py-1.5 font-mono"
                    />
                  </label>
                  <label className="space-y-1">
                    <span className="text-slate-400">Fees ($)</span>
                    <input
                      type="number"
                      step="any"
                      value={fees}
                      onChange={(e) => setFees(e.target.value)}
                      className="w-full rounded border border-slate-700 bg-transparent px-2 py-1.5 font-mono"
                    />
                  </label>
                </div>
              )}

              {["DIVIDEND", "CASH_ADJUST"].includes(txType) && (
                <label className="block space-y-1">
                  <span className="text-slate-400">Cash Amount ($)</span>
                  <input
                    type="number"
                    step="any"
                    value={cashAmt}
                    onChange={(e) => setCashAmt(e.target.value)}
                    className="w-full rounded border border-slate-700 bg-transparent px-2.5 py-1.5 font-mono"
                  />
                </label>
              )}

              {txType === "SPLIT" && (
                <label className="block space-y-1">
                  <span className="text-slate-400">Split Ratio (e.g. 4.0 for 4-for-1)</span>
                  <input
                    type="number"
                    step="any"
                    value={splitRatio}
                    onChange={(e) => setSplitRatio(e.target.value)}
                    className="w-full rounded border border-slate-700 bg-transparent px-2.5 py-1.5 font-mono"
                  />
                </label>
              )}

              <input
                type="text"
                placeholder="Optional memo / research rationale..."
                value={note}
                onChange={(e) => setNote(e.target.value)}
                className="w-full rounded border border-slate-700 bg-transparent px-2.5 py-1.5"
              />

              <button
                type="submit"
                className="w-full rounded bg-sky-600 py-1.5 font-medium text-white hover:bg-sky-500"
              >
                Append Simulated Entry
              </button>
            </form>

            {/* Current Holdings & Ledger */}
            <div className="space-y-4 lg:col-span-8">
              <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 p-4">
                <h3 className="mb-2 text-xs font-semibold">Recomputed Positions &amp; Sector Weights</h3>
                {current.positions?.length === 0 ? (
                  <div className="py-6 text-xs text-slate-400">
                    Portfolio currently holds 100% virtual USD cash. Append a simulated BUY entry on the left.
                  </div>
                ) : (
                  <table className="w-full text-left font-mono text-xs">
                    <thead className="border-b border-slate-800 text-slate-400">
                      <tr>
                        <th className="py-1.5">Symbol</th>
                        <th className="py-1.5">Sector</th>
                        <th className="py-1.5 text-right">Qty</th>
                        <th className="py-1.5 text-right">Avg Cost</th>
                        <th className="py-1.5 text-right">Mkt Px</th>
                        <th className="py-1.5 text-right">Mkt Value</th>
                        <th className="py-1.5 text-right">Weight</th>
                        <th className="py-1.5 text-right">Unreal. PnL</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800/60">
                      {current.positions.map((p: any) => (
                        <tr key={p.symbol}>
                          <td className="py-1.5 font-bold text-sky-400">{p.symbol}</td>
                          <td className="py-1.5 font-sans text-slate-400">{p.sector}</td>
                          <td className="py-1.5 text-right">{fmtNumber(p.quantity, 2)}</td>
                          <td className="py-1.5 text-right">${fmtNumber(p.average_cost, 2)}</td>
                          <td className="py-1.5 text-right">${fmtNumber(p.market_price, 2)}</td>
                          <td className="py-1.5 text-right">{fmtCurrency(p.market_value)}</td>
                          <td className="py-1.5 text-right">{fmtPercent(p.weight, 1, false)}</td>
                          <td className={`py-1.5 text-right ${gainColorClass(p.unrealized_pnl)}`}>
                            {fmtCurrency(p.unrealized_pnl)} ({fmtPercent(p.unrealized_return)})
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </div>

              <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 p-4">
                <h3 className="mb-2 text-xs font-semibold">Immutable Simulated Transaction Journal</h3>
                <div className="max-h-56 overflow-auto">
                  <table className="w-full text-left font-mono text-[11px]">
                    <thead className="border-b border-slate-800 text-slate-400">
                      <tr>
                        <th className="py-1">Date</th>
                        <th className="py-1">Type</th>
                        <th className="py-1">Sym</th>
                        <th className="py-1 text-right">Qty</th>
                        <th className="py-1 text-right">Price</th>
                        <th className="py-1 text-right">Cash Impact</th>
                        <th className="py-1">Memo</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800/50">
                      {(current.transactions || []).map((t: any) => (
                        <tr key={t.transaction_id}>
                          <td className="py-1">{t.trade_date}</td>
                          <td className="py-1 font-semibold">{t.transaction_type}</td>
                          <td className="py-1 text-sky-400">{t.symbol || "USD"}</td>
                          <td className="py-1 text-right">{t.quantity !== null ? fmtNumber(t.quantity, 2) : "—"}</td>
                          <td className="py-1 text-right">{t.price !== null ? `$${fmtNumber(t.price, 2)}` : "—"}</td>
                          <td className={`py-1 text-right ${gainColorClass(t.cash_amount)}`}>
                            {fmtCurrency(t.cash_amount)}
                          </td>
                          <td className="py-1 font-sans text-slate-400">{t.note || "—"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          </div>
        </>
      )}
    </div>
  );
};
