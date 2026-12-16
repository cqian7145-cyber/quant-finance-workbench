import React, { useEffect, useState } from "react";
import { AlertCircle, LineChart, Play } from "lucide-react";
import { EChartBox } from "../../components/EChartBox";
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
    grid: { left: 56, right: 20, top: 30, bottom: 28 },
    xAxis: { type: "category" as const, data: daily.map((d: any) => d.date) },
    yAxis: { type: "value" as const, scale: true },
    series: [
      {
        name: "Strategy Net NAV",
        type: "line" as const,
        showSymbol: false,
        data: daily.map((d: any) => d.equity_value),
        lineStyle: { color: "#10b981", width: 2 },
      },
      {
        name: `${detail?.benchmark_symbol || "SPY"} Benchmark`,
        type: "line" as const,
        showSymbol: false,
        data: daily.map((d: any) => d.benchmark_value),
        lineStyle: { color: "#94a3b8", width: 1.5, type: "dashed" as const },
      },
    ],
  };

  const ddOption = {
    tooltip: { trigger: "axis" as const },
    grid: { left: 56, right: 20, top: 18, bottom: 26 },
    xAxis: { type: "category" as const, data: daily.map((d: any) => d.date) },
    yAxis: { type: "value" as const },
    series: [
      {
        name: "Drawdown (%)",
        type: "line" as const,
        showSymbol: false,
        areaStyle: { color: "rgba(244,63,94,0.22)" },
        lineStyle: { color: "#f43f5e", width: 1.5 },
        data: daily.map((d: any) => Number(((d.drawdown || 0) * 100).toFixed(2))),
      },
    ],
  };

  const m = detail?.metrics || {};

  return (
    <div className="space-y-5 p-5">
      <div className="border-b border-slate-200 dark:border-slate-800 pb-4">
        <h1 className="text-xl font-semibold">Historical Backtest Lab — Cost-Aware Next-Open Simulation</h1>
        <p className="text-xs text-slate-400">
          Signal computed at close t → Fills strictly at t+1 market open (`next_open`) with commission &amp; adverse slippage · Historical backtest ≠ future return
        </p>
      </div>

      {/* Config */}
      <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 p-4 space-y-3 text-xs">
        <div className="grid grid-cols-1 gap-3 md:grid-cols-4">
          <label className="space-y-1">
            <span className="text-slate-400">Backtest Name</span>
            <input
              type="text"
              value={name}
              onChange={(e) => setName(e.target.value)}
              className="w-full rounded border border-slate-700 bg-transparent px-2.5 py-1.5"
            />
          </label>
          <label className="space-y-1">
            <span className="text-slate-400">Dataset</span>
            <select
              value={datasetId}
              onChange={(e) => setDatasetId(e.target.value)}
              className="w-full rounded border border-slate-700 bg-slate-50 dark:bg-slate-900 px-2.5 py-1.5 font-mono"
            >
              {datasets.map((d) => (
                <option key={d.dataset_id} value={d.dataset_id}>
                  {d.name} ({d.version})
                </option>
              ))}
            </select>
          </label>

          <label className="space-y-1">
            <span className="text-slate-400">Signal Source</span>
            <select
              value={signalSource}
              onChange={(e) => setSignalSource(e.target.value as any)}
              className="w-full rounded border border-slate-700 bg-slate-50 dark:bg-slate-900 px-2.5 py-1.5"
            >
              <option value="experiment">ML / Qlib Experiment OOS Predictions</option>
              <option value="factor">Single Factor Ranking</option>
            </select>
          </label>

          {signalSource === "experiment" ? (
            <label className="space-y-1">
              <span className="text-slate-400">Experiment</span>
              <select
                value={experimentId}
                onChange={(e) => setExperimentId(e.target.value)}
                className="w-full rounded border border-slate-700 bg-slate-50 dark:bg-slate-900 px-2.5 py-1.5 font-mono"
              >
                {experiments.map((e) => (
                  <option key={e.experiment_id} value={e.experiment_id}>
                    {e.name} ({e.engine})
                  </option>
                ))}
              </select>
            </label>
          ) : (
            <label className="space-y-1">
              <span className="text-slate-400">Factor</span>
              <select
                value={factorId}
                onChange={(e) => setFactorId(e.target.value)}
                className="w-full rounded border border-slate-700 bg-slate-50 dark:bg-slate-900 px-2.5 py-1.5 font-mono"
              >
                {factors.map((f) => (
                  <option key={f.factor_id} value={f.factor_name}>
                    {f.display_name}
                  </option>
                ))}
              </select>
            </label>
          )}
        </div>

        <div className="grid grid-cols-2 gap-3 md:grid-cols-6">
          <label className="space-y-1">
            <span className="text-slate-400">Top-K Holdings</span>
            <input
              type="number"
              min={1}
              max={30}
              value={topK}
              onChange={(e) => setTopK(Number(e.target.value))}
              className="w-full rounded border border-slate-700 bg-transparent px-2 py-1.5 font-mono"
            />
          </label>
          <label className="space-y-1">
            <span className="text-slate-400">Rebalance</span>
            <select
              value={rebalance}
              onChange={(e) => setRebalance(e.target.value)}
              className="w-full rounded border border-slate-700 bg-slate-50 dark:bg-slate-900 px-2 py-1.5 font-mono"
            >
              <option value="DAILY">DAILY</option>
              <option value="WEEKLY">WEEKLY</option>
              <option value="MONTHLY">MONTHLY</option>
            </select>
          </label>
          <label className="space-y-1">
            <span className="text-slate-400">Commission (bps)</span>
            <input
              type="number"
              step="0.5"
              value={commBps}
              onChange={(e) => setCommBps(Number(e.target.value))}
              className="w-full rounded border border-slate-700 bg-transparent px-2 py-1.5 font-mono"
            />
          </label>
          <label className="space-y-1">
            <span className="text-slate-400">Slippage (bps)</span>
            <input
              type="number"
              step="0.5"
              value={slipBps}
              onChange={(e) => setSlipBps(Number(e.target.value))}
              className="w-full rounded border border-slate-700 bg-transparent px-2 py-1.5 font-mono"
            />
          </label>
          <label className="space-y-1">
            <span className="text-slate-400">Virtual Cash ($)</span>
            <input
              type="number"
              value={initialCash}
              onChange={(e) => setInitialCash(Number(e.target.value))}
              className="w-full rounded border border-slate-700 bg-transparent px-2 py-1.5 font-mono"
            />
          </label>
          <div className="flex items-end">
            <button
              onClick={executeBacktest}
              disabled={busy || !datasetId}
              className="inline-flex w-full items-center justify-center gap-1.5 rounded bg-emerald-600 px-3 py-1.5 font-medium text-white hover:bg-emerald-500 disabled:opacity-50"
            >
              <Play className="h-3.5 w-3.5" /> {busy ? "Simulating..." : "Run Backtest"}
            </button>
          </div>
        </div>
      </div>

      {error && (
        <div className="rounded border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-400">{error}</div>
      )}

      {detail && (
        <div className="space-y-4">
          {detail.survivorship_bias_note && (
            <div className="flex items-center gap-2 rounded border border-amber-500/40 bg-amber-500/10 px-3 py-2 text-xs text-amber-300">
              <AlertCircle className="h-4 w-4 shrink-0" />
              <span>{detail.survivorship_bias_note}</span>
            </div>
          )}

          <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4 lg:grid-cols-6">
            {[
              ["Net Cum. Return", fmtPercent(m.cumulative_return), m.cumulative_return],
              ["Benchmark (SPY)", fmtPercent(m.benchmark_cumulative_return), m.benchmark_cumulative_return],
              ["Ann. Return", fmtPercent(m.annualized_return), m.annualized_return],
              ["Ann. Volatility", fmtPercent(m.annualized_volatility, 2, false), null],
              ["Sharpe / Sortino", `${fmtNumber(m.sharpe_ratio, 2)} / ${fmtNumber(m.sortino_ratio, 2)}`, m.sharpe_ratio],
              ["Max Drawdown", `${fmtPercent(m.max_drawdown)} (${fmtNumber(m.max_drawdown_duration_days, 0)}d)`, m.max_drawdown],
              ["Alpha (Ann.)", fmtPercent(m.alpha_annualized), m.alpha_annualized],
              ["Beta vs SPY", fmtNumber(m.beta, 2), null],
              ["Avg Daily Turnover", fmtPercent(m.average_turnover, 2, false), null],
              ["Total Costs ($)", fmtCurrency(m.total_transaction_cost_usd), null],
              ["Simulated Fills", fmtNumber(m.simulated_fill_count, 0), null],
              ["Execution Rule", detail.execution_rule, null],
            ].map(([lbl, val, num]: any) => (
              <div
                key={lbl}
                className="rounded border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 p-3"
              >
                <div className="text-[11px] text-slate-400">{lbl}</div>
                <div className={`mt-1 font-mono text-sm font-bold ${num !== null ? gainColorClass(num) : ""}`}>
                  {val}
                </div>
              </div>
            ))}
          </div>

          <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 p-4 space-y-3">
            <div className="flex items-center justify-between text-xs">
              <span className="flex items-center gap-1.5 font-semibold">
                <LineChart className="h-4 w-4 text-emerald-400" /> {detail.name} ({detail.start_date} → {detail.end_date})
              </span>
              <span className="font-mono text-[11px] text-slate-400">
                Policy: {detail.corporate_action_policy} · Commit: {detail.code_commit}
              </span>
            </div>
            <EChartBox option={equityOption} height={270} dark={dark} />
            <div className="text-xs font-semibold text-rose-400">Underwater Drawdown Curve (%)</div>
            <EChartBox option={ddOption} height={150} dark={dark} />
          </div>

          {/* Simulated Fills Audit Log */}
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 p-4">
              <h3 className="mb-2 text-xs font-semibold">Recent Simulated Fills (`simulation=true`, `next_open`)</h3>
              <div className="max-h-60 overflow-auto">
                <table className="w-full text-left font-mono text-[11px]">
                  <thead className="border-b border-slate-800 text-slate-400">
                    <tr>
                      <th className="py-1">Signal Date</th>
                      <th className="py-1">Fill Date</th>
                      <th className="py-1">Sym</th>
                      <th className="py-1">Side</th>
                      <th className="py-1 text-right">Qty</th>
                      <th className="py-1 text-right">Fill Px</th>
                      <th className="py-1 text-right">Costs</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/50">
                    {(detail.simulated_fills || []).slice(0, 40).map((f: any) => (
                      <tr key={f.fill_id}>
                        <td className="py-1 text-slate-400">{f.signal_date}</td>
                        <td className="py-1">{f.trade_date}</td>
                        <td className="py-1 font-bold text-sky-400">{f.symbol}</td>
                        <td className={f.side === "BUY" ? "text-emerald-400" : "text-rose-400"}>{f.side}</td>
                        <td className="py-1 text-right">{fmtNumber(f.quantity, 2)}</td>
                        <td className="py-1 text-right">${fmtNumber(f.fill_price, 2)}</td>
                        <td className="py-1 text-right text-slate-400">
                          ${fmtNumber(f.commission + f.slippage, 2)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 p-4">
              <h3 className="mb-2 text-xs font-semibold">Backtest History</h3>
              <div className="space-y-1.5 text-xs">
                {backtests.map((b) => (
                  <button
                    key={b.backtest_id}
                    onClick={() => selectBacktest(b.backtest_id)}
                    className={`flex w-full items-center justify-between rounded border p-2.5 text-left ${
                      detail.backtest_id === b.backtest_id
                        ? "border-emerald-500 bg-emerald-500/5"
                        : "border-slate-800 hover:bg-slate-800/40"
                    }`}
                  >
                    <div>
                      <div className="font-medium">{b.name}</div>
                      <div className="font-mono text-[11px] text-slate-400">
                        {b.start_date} → {b.end_date} · {b.rebalance_frequency} · Top-{b.top_k}
                      </div>
                    </div>
                    <div className="text-right font-mono">
                      <div className={gainColorClass(b.metrics?.cumulative_return)}>
                        {fmtPercent(b.metrics?.cumulative_return)}
                      </div>
                      <div className="text-[11px] text-slate-400">
                        Sharpe {fmtNumber(b.metrics?.sharpe_ratio, 2)}
                      </div>
                    </div>
                  </button>
                ))}
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
