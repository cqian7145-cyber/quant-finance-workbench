import React, { useEffect, useState } from "react";
import { Download, ShieldAlert, Wallet } from "lucide-react";
import { AnimatedTabs } from "../../components/ui/AnimatedTabs";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardContent, CardHeader, CardTitle } from "../../components/ui/Card";
import { Input } from "../../components/ui/Input";
import { PageTransition, SectionHeader } from "../../components/ui/PageTransition";
import { StatCard } from "../../components/ui/StatCard";
import { API_BASE, apiRequest } from "../../lib/api";
import { fmtCurrency, fmtNumber, fmtPercent, gainColorClass } from "../../lib/format";
import type { PortfolioLedger } from "../../lib/types";

const TX_TYPES = ["BUY", "SELL", "DIVIDEND", "SPLIT", "CASH_ADJUST"] as const;

export const PortfolioPage: React.FC = () => {
  const [portfolios, setPortfolios] = useState<PortfolioLedger[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [txType, setTxType] = useState<string>("BUY");
  const [symbol, setSymbol] = useState("MSFT");
  const [tradeDate, setTradeDate] = useState(new Date().toISOString().slice(0, 10));
  const [quantity, setQuantity] = useState("25");
  const [price, setPrice] = useState("420");
  const [fees, setFees] = useState("2.50");
  const [cashAmt, setCashAmt] = useState("150");
  const [splitRatio, setSplitRatio] = useState("2.0");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadPortfolios = async () => {
    try {
      const res = await apiRequest<{ portfolios?: PortfolioLedger[] }>("/api/v1/portfolios");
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
    setBusy(true);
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
    } finally {
      setBusy(false);
    }
  };

  return (
    <PageTransition>
      <SectionHeader
        badge="GIPS UNITIZED NAV PAPER ACCOUNTING LEDGER"
        title="Simulated Portfolio (`simulation = true`)"
        subtitle="GIPS Time-Weighted Return (external cash deposits/withdrawals mint/redeem units without distorting TWR) · Chronological replay guard · GnuCash CSV export"
        actions={
          current && (
            <a
              href={`${API_BASE}/api/v1/portfolios/${current.portfolio_id}/export/gnucash`}
              className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-border bg-background/60 px-3 text-xs font-medium transition hover:border-sky-500/45 hover:bg-accent"
            >
              <Download className="h-3.5 w-3.5" /> Export GnuCash CSV
            </a>
          )
        }
      />

      <div className="flex items-center gap-2.5 rounded-xl border border-sky-500/30 bg-sky-500/10 px-4 py-2.5 text-xs text-sky-300">
        <ShieldAlert className="h-4 w-4 shrink-0 text-sky-400" />
        <span>
          <strong>Simulation &amp; GIPS Accounting Boundary:</strong> Live broker execution is permanently disabled. External <code>CASH_ADJUST</code> entries adjust shares outstanding at pre-flow Unit NAV (<code>${fmtNumber(current?.unit_nav ?? 1, 4)}</code>) so TWR reflects pure investment performance.
        </span>
      </div>

      {error && (
        <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-400">
          {error}
        </div>
      )}

      {current && (
        <>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
            <StatCard label="Simulated Equity" value={fmtCurrency(current.total_equity)} />
            <StatCard
              label="Net Invested Cap."
              value={fmtCurrency(current.net_invested_capital ?? current.initial_cash)}
            />
            <StatCard label="Virtual Cash" value={fmtCurrency(current.cash_balance)} />
            <StatCard
              label="GIPS TWR (Unit NAV)"
              value={`${fmtPercent(current.total_return)} ($${fmtNumber(current.unit_nav ?? 1, 4)})`}
              valueClassName={gainColorClass(current.total_return)}
            />
            <StatCard
              label="Unrealized PnL"
              value={fmtCurrency(current.unrealized_pnl)}
              valueClassName={gainColorClass(current.unrealized_pnl)}
            />
            <StatCard
              label="Realized + Divs"
              value={fmtCurrency(current.realized_pnl + current.dividend_income)}
              valueClassName={gainColorClass(current.realized_pnl + current.dividend_income)}
            />
          </div>

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
            {/* Virtual Entry Form */}
            <Card className="lg:col-span-4">
              <CardHeader>
                <CardTitle>
                  <Wallet className="h-4 w-4 text-sky-400" />
                  <span>Append Virtual Entry</span>
                </CardTitle>
              </CardHeader>
              <CardContent>
                <form onSubmit={submitTx} className="space-y-3.5 text-xs">
                  <AnimatedTabs
                    layoutId="portfolio-tx-type-tabs"
                    size="xs"
                    className="w-full justify-between"
                    activeTab={txType}
                    onChange={setTxType}
                    tabs={TX_TYPES.map((t) => ({ id: t, label: t === "CASH_ADJUST" ? "CASH" : t }))}
                  />

                  <div className="grid grid-cols-2 gap-2.5">
                    <label className="space-y-1">
                      <span className="text-muted-foreground">Trade Date</span>
                      <Input
                        type="date"
                        value={tradeDate}
                        onChange={(e) => setTradeDate(e.target.value)}
                        className="font-mono"
                      />
                    </label>
                    {txType !== "CASH_ADJUST" && (
                      <label className="space-y-1">
                        <span className="text-muted-foreground">Symbol</span>
                        <Input
                          type="text"
                          value={symbol}
                          onChange={(e) => setSymbol(e.target.value)}
                          className="font-mono uppercase"
                        />
                      </label>
                    )}
                  </div>

                  {["BUY", "SELL"].includes(txType) && (
                    <div className="grid grid-cols-3 gap-2">
                      <label className="space-y-1">
                        <span className="text-muted-foreground">Shares</span>
                        <Input
                          type="number"
                          step="any"
                          value={quantity}
                          onChange={(e) => setQuantity(e.target.value)}
                          className="font-mono"
                        />
                      </label>
                      <label className="space-y-1">
                        <span className="text-muted-foreground">Price ($)</span>
                        <Input
                          type="number"
                          step="any"
                          value={price}
                          onChange={(e) => setPrice(e.target.value)}
                          className="font-mono"
                        />
                      </label>
                      <label className="space-y-1">
                        <span className="text-muted-foreground">Fees ($)</span>
                        <Input
                          type="number"
                          step="any"
                          value={fees}
                          onChange={(e) => setFees(e.target.value)}
                          className="font-mono"
                        />
                      </label>
                    </div>
                  )}

                  {["DIVIDEND", "CASH_ADJUST"].includes(txType) && (
                    <label className="block space-y-1">
                      <span className="text-muted-foreground">Cash Amount ($)</span>
                      <Input
                        type="number"
                        step="any"
                        value={cashAmt}
                        onChange={(e) => setCashAmt(e.target.value)}
                        className="font-mono"
                      />
                    </label>
                  )}

                  {txType === "SPLIT" && (
                    <label className="block space-y-1">
                      <span className="text-muted-foreground">Split Ratio (e.g. 4.0 for 4-for-1)</span>
                      <Input
                        type="number"
                        step="any"
                        value={splitRatio}
                        onChange={(e) => setSplitRatio(e.target.value)}
                        className="font-mono"
                      />
                    </label>
                  )}

                  <Input
                    type="text"
                    placeholder="Optional memo / research rationale..."
                    value={note}
                    onChange={(e) => setNote(e.target.value)}
                  />

                  <Button type="submit" variant="primary" size="sm" loading={busy} className="w-full">
                    Append Simulated Entry
                  </Button>
                </form>
              </CardContent>
            </Card>

            {/* Rebuilt Positions & Journal */}
            <div className="space-y-4 lg:col-span-8">
              <Card>
                <CardHeader>
                  <CardTitle>Recomputed Positions &amp; Sector Weights</CardTitle>
                </CardHeader>
                <CardContent>
                  {current.positions?.length === 0 ? (
                    <div className="py-6 text-xs text-muted-foreground">
                      Portfolio currently holds 100% virtual USD cash. Append a simulated BUY entry on the left.
                    </div>
                  ) : (
                    <div className="overflow-x-auto">
                      <table className="aquila-table font-mono">
                        <thead>
                          <tr>
                            <th>Symbol</th>
                            <th>Sector</th>
                            <th className="text-right">Qty</th>
                            <th className="text-right">Avg Cost</th>
                            <th className="text-right">Mkt Px</th>
                            <th className="text-right">Mkt Value</th>
                            <th className="text-right">Weight</th>
                            <th className="text-right">Unreal. PnL</th>
                          </tr>
                        </thead>
                        <tbody>
                          {current.positions.map((p) => (
                            <tr key={p.symbol}>
                              <td className="font-bold text-sky-400">{p.symbol}</td>
                              <td className="font-sans text-muted-foreground">{p.sector}</td>
                              <td className="text-right">{fmtNumber(p.quantity, 2)}</td>
                              <td className="text-right">${fmtNumber(p.average_cost, 2)}</td>
                              <td className="text-right">${fmtNumber(p.market_price, 2)}</td>
                              <td className="text-right font-semibold">{fmtCurrency(p.market_value)}</td>
                              <td className="text-right">{fmtPercent(p.weight, 1, false)}</td>
                              <td className={`text-right ${gainColorClass(p.unrealized_pnl)}`}>
                                {fmtCurrency(p.unrealized_pnl)} ({fmtPercent(p.unrealized_return)})
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </CardContent>
              </Card>

              <Card>
                <CardHeader>
                  <CardTitle>Immutable Simulated Transaction Journal</CardTitle>
                </CardHeader>
                <CardContent>
                  <div className="max-h-60 overflow-auto">
                    <table className="aquila-table font-mono text-[11px]">
                      <thead>
                        <tr>
                          <th>Date</th>
                          <th>Type</th>
                          <th>Sym</th>
                          <th className="text-right">Qty</th>
                          <th className="text-right">Price</th>
                          <th className="text-right">Cash Impact</th>
                          <th>Memo</th>
                        </tr>
                      </thead>
                      <tbody>
                        {(current.transactions || []).map((t) => (
                          <tr key={t.transaction_id}>
                            <td>{t.trade_date}</td>
                            <td>
                              <Badge
                                variant={
                                  t.transaction_type === "BUY"
                                    ? "cyan"
                                    : t.transaction_type === "SELL"
                                    ? "amber"
                                    : "emerald"
                                }
                              >
                                {t.transaction_type}
                              </Badge>
                            </td>
                            <td className="font-bold text-sky-400">{t.symbol || "USD"}</td>
                            <td className="text-right">
                              {t.quantity !== null ? fmtNumber(t.quantity, 2) : "—"}
                            </td>
                            <td className="text-right">
                              {t.price !== null ? `$${fmtNumber(t.price, 2)}` : "—"}
                            </td>
                            <td className={`text-right ${gainColorClass(t.cash_amount)}`}>
                              {fmtCurrency(t.cash_amount)}
                            </td>
                            <td className="font-sans text-muted-foreground">{t.note || "—"}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </CardContent>
              </Card>
            </div>
          </div>
        </>
      )}
    </PageTransition>
  );
};
