import React, { useEffect, useState } from "react";
import { AlertCircle, LineChart, Play } from "lucide-react";
import { EChartBox } from "../../components/EChartBox";
import { AnimatedTabs } from "../../components/ui/AnimatedTabs";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardContent, CardHeader, CardTitle } from "../../components/ui/Card";
import { Input, Select } from "../../components/ui/Input";
import { PageTransition, SectionHeader } from "../../components/ui/PageTransition";
import { StatCard } from "../../components/ui/StatCard";
import { apiRequest } from "../../lib/api";
import { fmtCurrency, fmtNumber, fmtPercent, gainColorClass } from "../../lib/format";

export const BacktestPage: React.FC<{ dark: boolean }> = ({ dark }) => {
  const [datasets, setDatasets] = useState<any[]>([]);
  const [experiments, setExperiments] = useState<any[]>([]);
  const [factors, setFactors] = useState<any[]>([]);
  const [backtests, setBacktests] = useState<any[]>([]);
  const [detail, setDetail] = useState<any>(null);

  const [name, setName] = useState("Top-3 Weekly Next-Open Strategy");
  const [datasetId, setDatasetId] = useState("");
  const [signalSource, setSignalSource] = useState<"experiment" | "factor">("experiment");
  const [experimentId, setExperimentId] = useState("");
  const [factorId, setFactorId] = useState("momentum_20d");
  const [topK, setTopK] = useState(3);
  const [rebalance, setRebalance] = useState("WEEKLY");
  const [commBps, setCommBps] = useState(5.0);
  const [slipBps, setSlipBps] = useState(5.0);
  const [initialCash, setInitialCash] = useState(100000);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadAll = async () => {
    try {
      const [dRes, eRes, fRes, bRes] = await Promise.all([
        apiRequest<any>("/api/v1/datasets"),
        apiRequest<any>("/api/v1/experiments"),
        apiRequest<any>("/api/v1/factors"),
        apiRequest<any>("/api/v1/backtests"),
      ]);
      const ds = dRes.datasets || [];
      setDatasets(ds);
      if (ds.length && !datasetId) setDatasetId(ds[0].dataset_id);
      const exps = (eRes.experiments || []).filter((x: any) => x.status === "SUCCEEDED");
      setExperiments(exps);
      if (exps.length && !experimentId) setExperimentId(exps[0].experiment_id);
      setFactors(fRes.factors || []);
      const bts = bRes.backtests || [];
      setBacktests(bts);
      if (bts.length && !detail) {
        const det = await apiRequest<any>(`/api/v1/backtests/${bts[0].backtest_id}`);
        setDetail(det);
      }
    } catch (e: any) {
      setError(e.message);
    }
  };

  useEffect(() => {
    loadAll();
  }, []);

  const executeBacktest = async () => {
    if (!datasetId) return;
    setBusy(true);
    setError(null);
    try {
      const res = await apiRequest<any>("/api/v1/backtests", {
        method: "POST",
        body: JSON.stringify({
          name,
          dataset_id: datasetId,
          experiment_id: signalSource === "experiment" ? experimentId || null : null,
          factor_id: signalSource === "factor" ? factorId : null,
          benchmark_symbol: "SPY",
          initial_cash: initialCash,
          top_k: topK,
          commission_bps: commBps,
          slippage_bps: slipBps,
          rebalance_frequency: rebalance,
          execution_rule: "next_open",
        }),
      });
      if (res.backtest) setDetail(res.backtest);
      await loadAll();
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const selectBacktest = async (id: string) => {
    const det = await apiRequest<any>(`/api/v1/backtests/${id}`);
    setDetail(det);
  };

  const daily = detail?.daily_series || [];
  const equityOption = {
    tooltip: { trigger: "axis" as const },
    legend: { data: ["Strategy Net NAV", `${detail?.benchmark_symbol || "SPY"} Benchmark`], top: 0 },
    grid: { left: 60, right: 20, top: 32, bottom: 28 },
    xAxis: { type: "category" as const, data: daily.map((d: any) => d.date) },
    yAxis: {
      type: "value" as const,
      scale: true,
      splitLine: { lineStyle: { color: "rgba(148,163,184,0.08)", type: "dashed" as const } },
    },
    series: [
      {
        name: "Strategy Net NAV",
        type: "line" as const,
        showSymbol: false,
        data: daily.map((d: any) => d.equity_value),
        lineStyle: { color: "#10b981", width: 2.2 },
        areaStyle: { color: "rgba(16,185,129,0.09)" },
      },
      {
        name: `${detail?.benchmark_symbol || "SPY"} Benchmark`,
        type: "line" as const,
        showSymbol: false,
        data: daily.map((d: any) => d.benchmark_value),
        lineStyle: { color: "#94a3b8", width: 1.6, type: "dashed" as const },
      },
    ],
  };

  const ddOption = {
    tooltip: { trigger: "axis" as const },
    grid: { left: 60, right: 20, top: 16, bottom: 26 },
    xAxis: { type: "category" as const, data: daily.map((d: any) => d.date) },
    yAxis: {
      type: "value" as const,
      splitLine: { lineStyle: { color: "rgba(148,163,184,0.08)", type: "dashed" as const } },
    },
    series: [
      {
        name: "Drawdown (%)",
        type: "line" as const,
        showSymbol: false,
        areaStyle: { color: "rgba(244,63,94,0.22)" },
        lineStyle: { color: "#f43f5e", width: 1.6 },
        data: daily.map((d: any) => Number(((d.drawdown || 0) * 100).toFixed(2))),
      },
    ],
  };

  const m = detail?.metrics || {};

  return (
    <PageTransition>
      <SectionHeader
        badge="COST-AWARE HISTORICAL EXECUTION ENGINE"
        title="Strategy Backtest Lab — Next-Open Simulation"
        subtitle="Signals generated at close t execute strictly at t+1 open (`next_open`) with commission & adverse slippage · Historical backtest ≠ future performance"
      />

      <Card className="p-4 space-y-4 text-xs">
        <div className="grid grid-cols-1 gap-3 md:grid-cols-4">
          <label className="space-y-1">
            <span className="text-muted-foreground">Backtest Name</span>
            <Input value={name} onChange={(e) => setName(e.target.value)} />
          </label>

          <label className="space-y-1">
            <span className="text-muted-foreground">Dataset</span>
            <Select
              value={datasetId}
              onChange={(e) => setDatasetId(e.target.value)}
              className="font-mono"
            >
              {datasets.map((d) => (
                <option key={d.dataset_id} value={d.dataset_id}>
                  {d.name} ({d.version})
                </option>
              ))}
            </Select>
          </label>

          <div className="space-y-1">
            <span className="text-muted-foreground block">Signal Source</span>
            <AnimatedTabs
              layoutId="backtest-signal-source"
              size="xs"
              className="w-full grid grid-cols-2"
              activeTab={signalSource}
              onChange={setSignalSource}
              tabs={[
                { id: "experiment", label: "Qlib / ML OOS" },
                { id: "factor", label: "Single Factor" },
              ]}
            />
          </div>

          {signalSource === "experiment" ? (
            <label className="space-y-1">
              <span className="text-muted-foreground">Experiment</span>
              <Select
                value={experimentId}
                onChange={(e) => setExperimentId(e.target.value)}
                className="font-mono"
              >
                {experiments.map((e) => (
                  <option key={e.experiment_id} value={e.experiment_id}>
                    {e.name} ({e.engine})
                  </option>
                ))}
              </Select>
            </label>
          ) : (
            <label className="space-y-1">
              <span className="text-muted-foreground">Factor</span>
              <Select
                value={factorId}
                onChange={(e) => setFactorId(e.target.value)}
                className="font-mono"
              >
                {factors.map((f) => (
                  <option key={f.factor_id} value={f.factor_name}>
                    {f.display_name}
                  </option>
                ))}
              </Select>
            </label>
          )}
        </div>

        <div className="grid grid-cols-2 gap-3 md:grid-cols-6">
          <label className="space-y-1">
            <span className="text-muted-foreground">Top-K Holdings</span>
            <Input
              type="number"
              min={1}
              max={30}
              value={topK}
              onChange={(e) => setTopK(Number(e.target.value))}
              className="font-mono"
            />
          </label>
          <label className="space-y-1">
            <span className="text-muted-foreground">Rebalance</span>
            <Select
              value={rebalance}
              onChange={(e) => setRebalance(e.target.value)}
              className="font-mono"
            >
              <option value="DAILY">DAILY</option>
              <option value="WEEKLY">WEEKLY</option>
              <option value="MONTHLY">MONTHLY</option>
            </Select>
          </label>
          <label className="space-y-1">
            <span className="text-muted-foreground">Commission (bps)</span>
            <Input
              type="number"
              step="0.5"
              value={commBps}
              onChange={(e) => setCommBps(Number(e.target.value))}
              className="font-mono"
            />
          </label>
          <label className="space-y-1">
            <span className="text-muted-foreground">Slippage (bps)</span>
            <Input
              type="number"
              step="0.5"
              value={slipBps}
              onChange={(e) => setSlipBps(Number(e.target.value))}
              className="font-mono"
            />
          </label>
          <label className="space-y-1">
            <span className="text-muted-foreground">Virtual Cash ($)</span>
            <Input
              type="number"
              value={initialCash}
              onChange={(e) => setInitialCash(Number(e.target.value))}
              className="font-mono"
            />
          </label>
          <div className="flex items-end">
            <Button
              variant="emerald"
              size="sm"
              loading={busy}
              disabled={!datasetId}
              onClick={executeBacktest}
              className="w-full"
            >
              <Play className="h-3.5 w-3.5" /> Run Backtest
            </Button>
          </div>
        </div>
      </Card>

      {error && (
        <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-400">
          {error}
        </div>
      )}

      {detail && (
        <div className="space-y-4">
          {detail.survivorship_bias_note && (
            <div className="flex items-center gap-2.5 rounded-xl border border-amber-500/35 bg-amber-500/10 px-4 py-2.5 text-xs text-amber-300">
              <AlertCircle className="h-4 w-4 shrink-0" />
              <span>{detail.survivorship_bias_note}</span>
            </div>
          )}

          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-6">
            <StatCard
              label="Net Cum. Return"
              value={fmtPercent(m.cumulative_return)}
              valueClassName={gainColorClass(m.cumulative_return)}
            />
            <StatCard
              label="Benchmark (SPY)"
              value={fmtPercent(m.benchmark_cumulative_return)}
              valueClassName={gainColorClass(m.benchmark_cumulative_return)}
            />
            <StatCard
              label="Ann. Return"
              value={fmtPercent(m.annualized_return)}
              valueClassName={gainColorClass(m.annualized_return)}
            />
            <StatCard
              label="Ann. Volatility"
              value={fmtPercent(m.annualized_volatility, 2, false)}
            />
            <StatCard
              label="Sharpe / Sortino"
              value={`${fmtNumber(m.sharpe_ratio, 2)} / ${fmtNumber(m.sortino_ratio, 2)}`}
              accent="emerald"
            />
            <StatCard
              label="Max Drawdown"
              value={`${fmtPercent(m.max_drawdown)} (${fmtNumber(m.max_drawdown_duration_days, 0)}d)`}
              valueClassName="text-rose-400"
              accent="rose"
            />
            <StatCard
              label="Alpha (Ann.)"
              value={fmtPercent(m.alpha_annualized)}
              valueClassName={gainColorClass(m.alpha_annualized)}
            />
            <StatCard label="Beta vs SPY" value={fmtNumber(m.beta, 2)} />
            <StatCard label="Avg Daily Turnover" value={fmtPercent(m.average_turnover, 2, false)} />
            <StatCard label="Total Costs ($)" value={fmtCurrency(m.total_transaction_cost_usd)} accent="amber" />
            <StatCard label="Simulated Fills" value={fmtNumber(m.simulated_fill_count, 0)} />
            <StatCard label="Execution Policy" value={detail.execution_rule} />
          </div>

          <Card>
            <CardHeader className="flex-row flex-wrap items-center justify-between gap-2 space-y-0">
              <CardTitle>
                <LineChart className="h-4 w-4 text-emerald-400" />
                <span>
                  {detail.name} ({detail.start_date} → {detail.end_date})
                </span>
              </CardTitle>
              <div className="flex items-center gap-2">
                <Badge variant="outline">Policy: {detail.corporate_action_policy}</Badge>
                <Badge variant="secondary">Commit: {detail.code_commit}</Badge>
              </div>
            </CardHeader>
            <CardContent className="space-y-4">
              <EChartBox option={equityOption} height={280} dark={dark} />
              <div>
                <div className="mb-1 text-xs font-semibold text-rose-400">
                  Underwater Drawdown Curve (%)
                </div>
                <EChartBox option={ddOption} height={155} dark={dark} />
              </div>
            </CardContent>
          </Card>

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <Card>
              <CardHeader>
                <CardTitle>
                  Simulated Fills Audit (`simulation=true`, `next_open`)
                </CardTitle>
              </CardHeader>
              <CardContent>
                <div className="max-h-64 overflow-auto">
                  <table className="aquila-table font-mono text-[11px]">
                    <thead>
                      <tr>
                        <th>Signal Date</th>
                        <th>Fill Date</th>
                        <th>Sym</th>
                        <th>Side</th>
                        <th className="text-right">Qty</th>
                        <th className="text-right">Fill Px</th>
                        <th className="text-right">Costs</th>
                      </tr>
                    </thead>
                    <tbody>
                      {(detail.simulated_fills || []).slice(0, 40).map((f: any) => (
                        <tr key={f.fill_id}>
                          <td className="text-muted-foreground">{f.signal_date}</td>
                          <td>{f.trade_date}</td>
                          <td className="font-bold text-sky-400">{f.symbol}</td>
                          <td>
                            <Badge variant={f.side === "BUY" ? "emerald" : "rose"}>
                              {f.side}
                            </Badge>
                          </td>
                          <td className="text-right">{fmtNumber(f.quantity, 2)}</td>
                          <td className="text-right">${fmtNumber(f.fill_price, 2)}</td>
                          <td className="text-right text-muted-foreground">
                            ${fmtNumber(f.commission + f.slippage, 2)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle>Backtest Run History</CardTitle>
              </CardHeader>
              <CardContent className="space-y-2 text-xs">
                {backtests.map((b) => {
                  const selected = detail.backtest_id === b.backtest_id;
                  return (
                    <button
                      key={b.backtest_id}
                      onClick={() => selectBacktest(b.backtest_id)}
                      className={`flex w-full items-center justify-between rounded-xl border p-3 text-left transition ${
                        selected
                          ? "border-emerald-500/60 bg-emerald-500/10"
                          : "border-border/75 bg-background/50 hover:border-sky-500/40"
                      }`}
                    >
                      <div>
                        <div className="font-medium text-foreground">{b.name}</div>
                        <div className="mt-0.5 font-mono text-[11px] text-muted-foreground">
                          {b.start_date} → {b.end_date} · {b.rebalance_frequency} · Top-{b.top_k}
                        </div>
                      </div>
                      <div className="text-right font-mono">
                        <div className={`font-bold ${gainColorClass(b.metrics?.cumulative_return)}`}>
                          {fmtPercent(b.metrics?.cumulative_return)}
                        </div>
                        <div className="text-[11px] text-muted-foreground">
                          Sharpe {fmtNumber(b.metrics?.sharpe_ratio, 2)}
                        </div>
                      </div>
                    </button>
                  );
                })}
              </CardContent>
            </Card>
          </div>
        </div>
      )}
    </PageTransition>
  );
};
