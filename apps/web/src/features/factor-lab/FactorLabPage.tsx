import React, { useEffect, useState } from "react";
import { FlaskConical, Play, ShieldCheck } from "lucide-react";
import { EChartBox } from "../../components/EChartBox";
import { apiRequest } from "../../lib/api";
import { fmtNumber, fmtPercent, gainColorClass } from "../../lib/format";

export const FactorLabPage: React.FC<{ dark: boolean }> = ({ dark }) => {
  const [factors, setFactors] = useState<any[]>([]);
  const [datasets, setDatasets] = useState<any[]>([]);
  const [selectedFactor, setSelectedFactor] = useState("momentum_20d");
  const [selectedDataset, setSelectedDataset] = useState("");
  const [horizon, setHorizon] = useState(5);
  const [activeEval, setActiveEval] = useState<any>(null);
  const [recentEvals, setRecentEvals] = useState<any[]>([]);
  const [corrData, setCorrData] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadCatalog = async () => {
    try {
      const [fRes, dRes] = await Promise.all([
        apiRequest<any>("/api/v1/factors"),
        apiRequest<any>("/api/v1/datasets"),
      ]);
      setFactors(fRes.factors || []);
      setRecentEvals(fRes.recent_evaluations || []);
      if (fRes.recent_evaluations?.length && !activeEval) {
        setActiveEval(fRes.recent_evaluations[0]);
      }
      const dsList = dRes.datasets || [];
      setDatasets(dsList);
      if (dsList.length && !selectedDataset) {
        setSelectedDataset(dsList[0].dataset_id);
      }
    } catch (e: any) {
      setError(e.message);
    }
  };

  useEffect(() => {
    loadCatalog();
  }, []);

  useEffect(() => {
    if (!selectedDataset) return;
    apiRequest<any>(`/api/v1/factors/correlation?dataset_id=${encodeURIComponent(selectedDataset)}`)
      .then(setCorrData)
      .catch(() => {});
  }, [selectedDataset]);

  const runEval = async () => {
    if (!selectedDataset || !selectedFactor) return;
    setBusy(true);
    setError(null);
    try {
      const res = await apiRequest<any>(`/api/v1/factors/${encodeURIComponent(selectedFactor)}/evaluate`, {
        method: "POST",
        body: JSON.stringify({
          dataset_id: selectedDataset,
          horizon_days: horizon,
          quantiles: 5,
        }),
      });
      setActiveEval(res);
      await loadCatalog();
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const icOption = {
    tooltip: { trigger: "axis" as const },
    legend: { data: ["Rank IC", "Pearson IC"], top: 0 },
    grid: { left: 45, right: 20, top: 32, bottom: 28 },
    xAxis: { type: "category" as const, data: (activeEval?.ic_series || []).map((x: any) => x.date) },
    yAxis: { type: "value" as const },
    series: [
      {
        name: "Rank IC",
        type: "bar" as const,
        data: (activeEval?.ic_series || []).map((x: any) => x.rank_ic),
        itemStyle: { color: "#38bdf8" },
      },
      {
        name: "Pearson IC",
        type: "line" as const,
        showSymbol: false,
        data: (activeEval?.ic_series || []).map((x: any) => x.ic),
        lineStyle: { color: "#f59e0b", width: 1.5 },
      },
    ],
  };

  const quantileOption = {
    tooltip: { trigger: "axis" as const },
    grid: { left: 50, right: 20, top: 24, bottom: 28 },
    xAxis: { type: "category" as const, data: (activeEval?.quantile_returns || []).map((q: any) => q.quantile) },
    yAxis: { type: "value" as const, name: "Ann. Ret" },
    series: [
      {
        type: "bar" as const,
        data: (activeEval?.quantile_returns || []).map((q: any) => Number((q.annualized_return * 100).toFixed(2))),
        itemStyle: {
          color: (params: any) => (Number(params.value) >= 0 ? "#10b981" : "#f43f5e"),
        },
      },
    ],
  };

  const currentFactorDef = factors.find((f) => f.factor_name === selectedFactor || f.factor_id === selectedFactor);

  return (
    <div className="space-y-5 p-5">
      <div className="border-b border-slate-200 dark:border-slate-800 pb-4">
        <h1 className="text-xl font-semibold">Factor Lab — Cross-Sectional Alpha &amp; PIT Diagnostics</h1>
        <p className="text-xs text-slate-400">
          Execution-aligned forward returns (Open_&#123;t+1+H&#125; / Open_&#123;t+1&#125; - 1) · Point-in-Time SEC XBRL enforcement · Split stability &amp; collinearity audit
        </p>
      </div>

      {/* Factor Evaluation Runner */}
      <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 p-4 space-y-3">
        <div className="grid grid-cols-1 gap-3 md:grid-cols-4 text-xs">
          <label className="space-y-1">
            <span className="text-slate-400">Factor Definition</span>
            <select
              value={selectedFactor}
              onChange={(e) => setSelectedFactor(e.target.value)}
              className="w-full rounded border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 px-2.5 py-1.5 font-mono"
            >
              {factors.map((f) => (
                <option key={f.factor_id} value={f.factor_name}>
                  {f.display_name} ({f.category})
                </option>
              ))}
            </select>
          </label>

          <label className="space-y-1">
            <span className="text-slate-400">Versioned Gold Dataset</span>
            <select
              value={selectedDataset}
              onChange={(e) => setSelectedDataset(e.target.value)}
              className="w-full rounded border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 px-2.5 py-1.5 font-mono"
            >
              {datasets.map((d) => (
                <option key={d.dataset_id} value={d.dataset_id}>
                  {d.name} ({d.version}) [{d.security_count} syms]
                </option>
              ))}
            </select>
          </label>

          <label className="space-y-1">
            <span className="text-slate-400">Forward Horizon (Trading Days)</span>
            <input
              type="number"
              min={1}
              max={60}
              value={horizon}
              onChange={(e) => setHorizon(Number(e.target.value))}
              className="w-full rounded border border-slate-300 dark:border-slate-700 bg-transparent px-2.5 py-1.5 font-mono"
            />
          </label>

          <div className="flex items-end">
            <button
              onClick={runEval}
              disabled={busy || !selectedDataset}
              className="inline-flex w-full items-center justify-center gap-1.5 rounded bg-sky-600 px-4 py-1.5 font-medium text-white hover:bg-sky-500 disabled:opacity-50"
            >
              <Play className="h-3.5 w-3.5" /> {busy ? "Evaluating..." : "Evaluate Factor"}
            </button>
          </div>
        </div>

        {currentFactorDef && (
          <div className="rounded bg-slate-100 dark:bg-slate-800/60 p-2.5 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span>
                <strong>{currentFactorDef.display_name}</strong>: {currentFactorDef.description}
              </span>
              <span className="font-mono text-[11px] text-sky-400">
                v{currentFactorDef.code_version} · PIT Required: {String(currentFactorDef.pit_required)}
              </span>
            </div>
            <div className="mt-1 font-mono text-[11px] text-slate-400">
              Formula: <code>{currentFactorDef.formula}</code>
            </div>
          </div>
        )}
      </div>

      {error && (
        <div className="rounded border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-400">{error}</div>
      )}

      {activeEval && (
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-7">
            {[
              ["IC Mean", fmtNumber(activeEval.ic_mean, 4)],
              ["Rank IC Mean", fmtNumber(activeEval.rank_ic_mean, 4)],
              ["Rank IC t-Stat", fmtNumber(activeEval.rank_ic_tstat, 2)],
              ["Rank IC > 0", fmtPercent(activeEval.rank_ic_positive_ratio, 1, false)],
              ["L-S Ann. Spread", fmtPercent(activeEval.long_short_spread_annualized)],
              ["Top-Q Turnover", fmtPercent(activeEval.turnover_mean, 1, false)],
              ["Missing Rate", fmtPercent(activeEval.missing_rate, 1, false)],
            ].map(([label, val]) => (
              <div
                key={label}
                className="rounded border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 p-3"
              >
                <div className="text-[11px] text-slate-400">{label}</div>
                <div className="mt-1 font-mono text-sm font-bold">{val}</div>
              </div>
            ))}
          </div>

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
            <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 p-4 lg:col-span-7">
              <div className="mb-1 text-xs font-semibold">
                Daily Cross-Sectional IC &amp; Rank IC ({activeEval.start_date} → {activeEval.end_date}, N={activeEval.sample_count})
              </div>
              <EChartBox option={icOption} height={270} dark={dark} />
            </div>

            <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 p-4 lg:col-span-5">
              <div className="mb-1 text-xs font-semibold">Quantile Portfolio Annualized Return (%)</div>
              <EChartBox option={quantileOption} height={270} dark={dark} />
            </div>
          </div>

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 p-4 text-xs space-y-2">
              <h3 className="flex items-center gap-1.5 font-semibold text-emerald-400">
                <ShieldCheck className="h-4 w-4" /> Point-in-Time &amp; Sub-Period Stability Audit
              </h3>
              <div className="font-mono text-[11px] space-y-1 text-slate-300">
                <div>PIT Rule: {activeEval.leakage_audit?.pit_rule_applied}</div>
                <div>Label Alignment: {activeEval.leakage_audit?.forward_return_alignment}</div>
                <div>
                  1st Half Rank IC: {fmtNumber(activeEval.split_stability?.first_half_rank_ic, 4)} · 2nd Half Rank IC:{" "}
                  {fmtNumber(activeEval.split_stability?.second_half_rank_ic, 4)} · Sign Consistent:{" "}
                  {String(activeEval.split_stability?.sign_consistent)}
                </div>
              </div>
              <p className="text-[11px] text-amber-400">{activeEval.split_stability?.multiple_testing_note}</p>
            </div>

            {corrData?.factors?.length >= 2 && (
              <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 p-4 text-xs">
                <h3 className="mb-2 flex items-center gap-1.5 font-semibold">
                  <FlaskConical className="h-4 w-4 text-sky-400" /> Cross-Factor Spearman Correlation Matrix
                </h3>
                <div className="overflow-x-auto">
                  <table className="w-full font-mono text-[10px]">
                    <thead>
                      <tr>
                        <th className="p-1 text-left">Factor</th>
                        {corrData.factors.map((f: string) => (
                          <th key={f} className="p-1 text-right">
                            {f.slice(0, 7)}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {corrData.factors.map((fRow: string, i: number) => (
                        <tr key={fRow} className="border-t border-slate-800/50">
                          <td className="p-1 font-semibold">{fRow}</td>
                          {corrData.matrix[i].map((val: number, j: number) => (
                            <td
                              key={j}
                              className={`p-1 text-right ${
                                i !== j && Math.abs(val) >= 0.7 ? "font-bold text-amber-400" : ""
                              }`}
                            >
                              {val.toFixed(2)}
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {/* Historical Evaluations Ledger */}
      <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 p-4">
        <h3 className="mb-2 text-xs font-semibold">Saved Factor Evaluations (Click to Inspect)</h3>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-800 text-slate-400">
              <tr>
                <th className="py-1.5">Factor</th>
                <th className="py-1.5">Horizon</th>
                <th className="py-1.5">Sample N</th>
                <th className="py-1.5 text-right">IC Mean</th>
                <th className="py-1.5 text-right">Rank IC</th>
                <th className="py-1.5 text-right">t-Stat</th>
                <th className="py-1.5 text-right">L-S Ann.</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60 font-mono">
              {recentEvals.map((ev) => (
                <tr
                  key={ev.evaluation_id}
                  onClick={() => setActiveEval(ev)}
                  className="cursor-pointer hover:bg-slate-800/40"
                >
                  <td className="py-1.5 font-bold text-sky-400">{ev.display_name}</td>
                  <td className="py-1.5">{ev.horizon_days}D</td>
                  <td className="py-1.5">{ev.sample_count}</td>
                  <td className={`py-1.5 text-right ${gainColorClass(ev.ic_mean)}`}>{fmtNumber(ev.ic_mean, 4)}</td>
                  <td className={`py-1.5 text-right ${gainColorClass(ev.rank_ic_mean)}`}>{fmtNumber(ev.rank_ic_mean, 4)}</td>
                  <td className="py-1.5 text-right">{fmtNumber(ev.rank_ic_tstat, 2)}</td>
                  <td className={`py-1.5 text-right ${gainColorClass(ev.long_short_spread_annualized)}`}>
                    {fmtPercent(ev.long_short_spread_annualized)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
