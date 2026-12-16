import React, { useEffect, useState } from "react";
import { Cpu, Play } from "lucide-react";
import { EChartBox } from "../../components/EChartBox";
import { apiRequest } from "../../lib/api";
import { fmtNumber } from "../../lib/format";

const ALL_FEATURES = [
  "momentum_20d",
  "momentum_60d",
  "reversal_5d",
  "volatility_20d",
  "dollar_volume_20d",
  "earnings_yield_pit",
  "book_to_market_pit",
  "roe_pit",
  "revenue_growth_pit",
];

export const ModelLabPage: React.FC<{ dark: boolean }> = ({ dark }) => {
  const [datasets, setDatasets] = useState<any[]>([]);
  const [experiments, setExperiments] = useState<any[]>([]);
  const [activeExp, setActiveExp] = useState<any>(null);

  const [datasetId, setDatasetId] = useState("");
  const [name, setName] = useState("Qlib LightGBM Multi-Factor Experiment");
  const [modelType, setModelType] = useState("lightgbm");
  const [features, setFeatures] = useState<string[]>([
    "momentum_20d",
    "momentum_60d",
    "reversal_5d",
    "volatility_20d",
    "dollar_volume_20d",
    "roe_pit",
  ]);
  const [trainStart, setTrainStart] = useState("2021-04-01");
  const [trainEnd, setTrainEnd] = useState("2023-12-29");
  const [validStart, setValidStart] = useState("2024-01-02");
  const [validEnd, setValidEnd] = useState("2024-12-31");
  const [testStart, setTestStart] = useState("2025-01-02");
  const [testEnd, setTestEnd] = useState("2026-12-16");
  const [horizon, setHorizon] = useState(5);
  const [seed, setSeed] = useState(42);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadAll = async () => {
    try {
      const [dRes, eRes] = await Promise.all([
        apiRequest<any>("/api/v1/datasets"),
        apiRequest<any>("/api/v1/experiments"),
      ]);
      const dsList = dRes.datasets || [];
      setDatasets(dsList);
      if (dsList.length && !datasetId) setDatasetId(dsList[0].dataset_id);
      const exps = eRes.experiments || [];
      setExperiments(exps);
      if (exps.length && !activeExp) setActiveExp(exps[0]);
    } catch (e: any) {
      setError(e.message);
    }
  };

  useEffect(() => {
    loadAll();
  }, []);

  const toggleFeature = (f: string) => {
    setFeatures((prev) => (prev.includes(f) ? prev.filter((x) => x !== f) : [...prev, f]));
  };

  const trainModel = async () => {
    if (!datasetId || features.length === 0) return;
    setBusy(true);
    setError(null);
    try {
      const res = await apiRequest<any>("/api/v1/experiments", {
        method: "POST",
        body: JSON.stringify({
          dataset_id: datasetId,
          name,
          model_type: modelType,
          engine: "auto",
          features,
          horizon_days: horizon,
          train_start: trainStart,
          train_end: trainEnd,
          valid_start: validStart,
          valid_end: validEnd,
          test_start: testStart,
          test_end: testEnd,
          purge_days: horizon,
          embargo_days: 2,
          random_seed: seed,
        }),
      });
      if (res.experiment) setActiveExp(res.experiment);
      await loadAll();
    } catch (e: any) {
      setError(e.message);
      await loadAll(); // Refresh to show preserved FAILED experiment if any
    } finally {
      setBusy(false);
    }
  };

  const impOption = {
    tooltip: { trigger: "axis" as const },
    grid: { left: 130, right: 24, top: 16, bottom: 24 },
    xAxis: { type: "value" as const },
    yAxis: {
      type: "category" as const,
      data: [...(activeExp?.feature_importance || [])].reverse().map((x: any) => x.feature),
    },
    series: [
      {
        type: "bar" as const,
        data: [...(activeExp?.feature_importance || [])].reverse().map((x: any) => x.importance),
        itemStyle: { color: "#38bdf8" },
      },
    ],
  };

  return (
    <div className="space-y-5 p-5">
      <div className="border-b border-slate-200 dark:border-slate-800 pb-4">
        <h1 className="text-xl font-semibold">Model Lab — Chronological ML &amp; Isolated Qlib Worker</h1>
        <p className="text-xs text-slate-400">
          Strict chronological Train → Valid → Test splits with Purge &amp; Embargo label isolation · Train-only scaling/imputation · Preserves failed experiments
        </p>
      </div>

      {/* Experiment Configuration */}
      <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 p-4 space-y-3 text-xs">
        <div className="grid grid-cols-1 gap-3 md:grid-cols-4">
          <label className="space-y-1">
            <span className="text-slate-400">Experiment Name</span>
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
            <span className="text-slate-400">V1 Model Architecture</span>
            <select
              value={modelType}
              onChange={(e) => setModelType(e.target.value)}
              className="w-full rounded border border-slate-700 bg-slate-50 dark:bg-slate-900 px-2.5 py-1.5 font-mono"
            >
              <option value="lightgbm">LightGBM (Isolated Qlib Conda Worker)</option>
              <option value="ridge">Ridge Regression (L2)</option>
              <option value="linear">Linear Regression (OLS)</option>
              <option value="baseline_equal">Baseline (Equal Z-Score Composite)</option>
            </select>
          </label>

          <div className="grid grid-cols-2 gap-2">
            <label className="space-y-1">
              <span className="text-slate-400">Horizon (D)</span>
              <input
                type="number"
                value={horizon}
                onChange={(e) => setHorizon(Number(e.target.value))}
                className="w-full rounded border border-slate-700 bg-transparent px-2 py-1.5 font-mono"
              />
            </label>
            <label className="space-y-1">
              <span className="text-slate-400">Seed</span>
              <input
                type="number"
                value={seed}
                onChange={(e) => setSeed(Number(e.target.value))}
                className="w-full rounded border border-slate-700 bg-transparent px-2 py-1.5 font-mono"
              />
            </label>
          </div>
        </div>

        {/* Chronological Split Dates */}
        <div className="grid grid-cols-2 gap-2 md:grid-cols-6">
          {[
            ["Train Start", trainStart, setTrainStart],
            ["Train End", trainEnd, setTrainEnd],
            ["Valid Start", validStart, setValidStart],
            ["Valid End", validEnd, setValidEnd],
            ["Test Start (OOS)", testStart, setTestStart],
            ["Test End (OOS)", testEnd, setTestEnd],
          ].map(([lbl, val, setter]: any) => (
            <label key={lbl} className="space-y-1">
              <span className="text-[11px] text-slate-400">{lbl}</span>
              <input
                type="date"
                value={val}
                onChange={(e) => setter(e.target.value)}
                className="w-full rounded border border-slate-700 bg-transparent px-2 py-1 font-mono text-[11px]"
              />
            </label>
          ))}
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
          <div className="flex flex-wrap gap-1.5">
            {ALL_FEATURES.map((f) => (
              <button
                key={f}
                type="button"
                onClick={() => toggleFeature(f)}
                className={`rounded px-2 py-1 font-mono text-[11px] ${
                  features.includes(f)
                    ? "bg-sky-600 text-white"
                    : "bg-slate-100 dark:bg-slate-800 text-slate-400"
                }`}
              >
                {f}
              </button>
            ))}
          </div>

          <button
            onClick={trainModel}
            disabled={busy || !datasetId}
            className="inline-flex items-center gap-1.5 rounded bg-sky-600 px-4 py-1.5 font-medium text-white hover:bg-sky-500 disabled:opacity-50"
          >
            <Play className="h-3.5 w-3.5" /> {busy ? "Training Worker..." : "Run Experiment"}
          </button>
        </div>
      </div>

      {error && (
        <div className="rounded border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-400">{error}</div>
      )}

      {/* Selected Experiment Results */}
      {activeExp && (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
          <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 p-4 space-y-3 lg:col-span-7 text-xs">
            <div className="flex items-center justify-between">
              <h3 className="flex items-center gap-1.5 text-sm font-semibold">
                <Cpu className="h-4 w-4 text-sky-400" /> {activeExp.name}
              </h3>
              <span className="rounded bg-emerald-500/15 px-2 py-0.5 font-mono text-[11px] text-emerald-400">
                Engine: {activeExp.engine} · {activeExp.status}
              </span>
            </div>

            <div className="grid grid-cols-3 gap-2 font-mono">
              {(["train", "valid", "test"] as const).map((sp) => {
                const m = activeExp.metrics?.[sp] || {};
                return (
                  <div key={sp} className="rounded border border-slate-800 p-2.5">
                    <div className="text-[11px] uppercase text-slate-400">{sp} Split</div>
                    <div className="mt-1 text-sm font-bold text-sky-400">IC: {fmtNumber(m.ic_mean, 4)}</div>
                    <div>Rank IC: {fmtNumber(m.rank_ic_mean, 4)}</div>
                    <div className="text-[11px] text-slate-400">
                      RMSE: {fmtNumber(m.rmse, 4)} · Rows: {m.rows ?? 0}
                    </div>
                  </div>
                );
              })}
            </div>

            <div className="rounded bg-slate-100 dark:bg-slate-800/60 p-2.5 font-mono text-[11px] text-slate-300 space-y-1">
              <div>
                Purge/Embargo Audit: Purged Train={activeExp.metrics?.split_audit?.purged_train_rows ?? 0} rows · Purged/Embargoed Valid={activeExp.metrics?.split_audit?.purged_or_embargoed_valid_rows ?? 0} rows · Leakage-Free={String(activeExp.metrics?.split_audit?.leakage_free ?? true)}
              </div>
              <div>
                Seed={activeExp.random_seed} · Commit={activeExp.code_commit} · EnvHash={activeExp.environment_lock_hash}
              </div>
              {activeExp.metrics?.worker_runtime && (
                <div className="text-emerald-400">
                  Isolated Qlib Worker Verified: pyqlib=={activeExp.metrics.worker_runtime.qlib_version}, lightgbm=={activeExp.metrics.worker_runtime.lightgbm_version}
                </div>
              )}
            </div>
          </div>

          <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 p-4 lg:col-span-5">
            <div className="mb-1 text-xs font-semibold">Normalized Feature Importance</div>
            <EChartBox option={impOption} height={240} dark={dark} />
          </div>
        </div>
      )}

      {/* Experiment Registry Table */}
      <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 p-4">
        <h3 className="mb-2 text-xs font-semibold">Experiment Registry (Includes Failed Runs for Auditability)</h3>
        <table className="w-full text-left text-xs">
          <thead className="border-b border-slate-800 text-slate-400">
            <tr>
              <th className="py-1.5">Name</th>
              <th className="py-1.5">Engine / Model</th>
              <th className="py-1.5">Status</th>
              <th className="py-1.5 text-right">Valid IC</th>
              <th className="py-1.5 text-right">OOS Test IC</th>
              <th className="py-1.5 text-right">OOS Rank IC</th>
              <th className="py-1.5 text-right">Seed</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800/60 font-mono">
            {experiments.map((e) => (
              <tr
                key={e.experiment_id}
                onClick={() => setActiveExp(e)}
                className="cursor-pointer hover:bg-slate-800/40"
              >
                <td className="py-1.5 font-sans font-medium text-sky-400">{e.name}</td>
                <td className="py-1.5">
                  {e.engine} / {e.model_type}
                </td>
                <td className="py-1.5">{e.status}</td>
                <td className="py-1.5 text-right">{fmtNumber(e.metrics?.valid?.ic_mean, 4)}</td>
                <td className="py-1.5 text-right font-bold">{fmtNumber(e.metrics?.test?.ic_mean, 4)}</td>
                <td className="py-1.5 text-right">{fmtNumber(e.metrics?.test?.rank_ic_mean, 4)}</td>
                <td className="py-1.5 text-right">{e.random_seed}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
};
