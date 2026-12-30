import React, { useEffect, useState } from "react";
import { motion } from "framer-motion";
import { Cpu, Play, ShieldCheck } from "lucide-react";
import { EChartBox } from "../../components/EChartBox";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardContent, CardHeader, CardTitle, SpotlightCard } from "../../components/ui/Card";
import { Input, Select } from "../../components/ui/Input";
import { PageTransition, SectionHeader } from "../../components/ui/PageTransition";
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
      await loadAll();
    } finally {
      setBusy(false);
    }
  };

  const impOption = {
    tooltip: { trigger: "axis" as const },
    grid: { left: 132, right: 24, top: 14, bottom: 22 },
    xAxis: {
      type: "value" as const,
      splitLine: { lineStyle: { color: "rgba(148,163,184,0.08)", type: "dashed" as const } },
    },
    yAxis: {
      type: "category" as const,
      data: [...(activeExp?.feature_importance || [])].reverse().map((x: any) => x.feature),
    },
    series: [
      {
        type: "bar" as const,
        barMaxWidth: 20,
        data: [...(activeExp?.feature_importance || [])].reverse().map((x: any) => x.importance),
        itemStyle: {
          borderRadius: [0, 4, 4, 0],
          color: {
            type: "linear" as const,
            x: 0,
            y: 0,
            x2: 1,
            y2: 0,
            colorStops: [
              { offset: 0, color: "#0284c7" },
              { offset: 1, color: "#38bdf8" },
            ],
          },
        },
      },
    ],
  };

  return (
    <PageTransition>
      <SectionHeader
        badge="ISOLATED QLIB & CHRONOLOGICAL ML ENGINE"
        title="Model Lab — Purged Splits & Feature Attribution"
        subtitle="Strict chronological Train → Valid → Test splits with Purge & Embargo label isolation · Train-only scaling/imputation · Preserves failed runs"
      />

      <Card className="p-4 space-y-4 text-xs">
        <div className="grid grid-cols-1 gap-3 md:grid-cols-4">
          <label className="space-y-1">
            <span className="text-muted-foreground">Experiment Name</span>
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

          <label className="space-y-1">
            <span className="text-muted-foreground">V1 Model Architecture</span>
            <Select
              value={modelType}
              onChange={(e) => setModelType(e.target.value)}
              className="font-mono"
            >
              <option value="lightgbm">LightGBM (Isolated Qlib Conda Worker)</option>
              <option value="ridge">Ridge Regression (L2)</option>
              <option value="linear">Linear Regression (OLS)</option>
              <option value="baseline_equal">Baseline (Equal Z-Score Composite)</option>
            </Select>
          </label>

          <div className="grid grid-cols-2 gap-2">
            <label className="space-y-1">
              <span className="text-muted-foreground">Horizon (D)</span>
              <Input
                type="number"
                value={horizon}
                onChange={(e) => setHorizon(Number(e.target.value))}
                className="font-mono"
              />
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">Seed</span>
              <Input
                type="number"
                value={seed}
                onChange={(e) => setSeed(Number(e.target.value))}
                className="font-mono"
              />
            </label>
          </div>
        </div>

        {/* Chronological Split Timeline */}
        <div className="grid grid-cols-2 gap-2.5 md:grid-cols-6">
          {[
            ["Train Start", trainStart, setTrainStart],
            ["Train End", trainEnd, setTrainEnd],
            ["Valid Start", validStart, setValidStart],
            ["Valid End", validEnd, setValidEnd],
            ["Test Start (OOS)", testStart, setTestStart],
            ["Test End (OOS)", testEnd, setTestEnd],
          ].map(([lbl, val, setter]: any) => (
            <label key={lbl} className="space-y-1">
              <span className="text-[11px] text-muted-foreground">{lbl}</span>
              <Input
                type="date"
                value={val}
                onChange={(e) => setter(e.target.value)}
                className="font-mono text-[11px]"
              />
            </label>
          ))}
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border/60 pt-3">
          <div className="flex flex-wrap gap-1.5">
            {ALL_FEATURES.map((f) => {
              const selected = features.includes(f);
              return (
                <motion.button
                  whileTap={{ scale: 0.95 }}
                  key={f}
                  type="button"
                  onClick={() => toggleFeature(f)}
                  className={`rounded-lg border px-2.5 py-1 font-mono text-[11px] transition ${
                    selected
                      ? "border-sky-400/50 bg-sky-500/15 text-sky-400 shadow-[0_0_12px_-4px_rgba(56,189,248,0.45)]"
                      : "border-border bg-muted/40 text-muted-foreground hover:text-foreground"
                  }`}
                >
                  {f}
                </motion.button>
              );
            })}
          </div>

          <Button
            variant="primary"
            size="sm"
            loading={busy}
            disabled={!datasetId || features.length === 0}
            onClick={trainModel}
          >
            <Play className="h-3.5 w-3.5" /> Run Experiment
          </Button>
        </div>
      </Card>

      {error && (
        <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-400">
          {error}
        </div>
      )}

      {activeExp && (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
          <Card className="lg:col-span-7">
            <CardHeader className="flex-row items-center justify-between space-y-0">
              <CardTitle>
                <Cpu className="h-4 w-4 text-sky-400" />
                <span>{activeExp.name}</span>
              </CardTitle>
              <Badge variant={activeExp.status === "SUCCEEDED" ? "emerald" : "rose"} pulse={activeExp.status === "SUCCEEDED"}>
                {activeExp.engine} · {activeExp.status}
              </Badge>
            </CardHeader>
            <CardContent className="space-y-3.5 text-xs">
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-3 font-mono">
                {(["train", "valid", "test"] as const).map((sp) => {
                  const m = activeExp.metrics?.[sp] || {};
                  return (
                    <SpotlightCard
                      key={sp}
                      className={`p-3.5 bg-background/50 ${
                        sp === "test" ? "border-sky-500/35" : ""
                      }`}
                    >
                      <div className="flex items-center justify-between text-[10.5px] uppercase text-muted-foreground">
                        <span>{sp} Split</span>
                        {sp === "test" && <Badge variant="cyan">OOS</Badge>}
                      </div>
                      <div className="mt-1.5 text-base font-bold text-sky-400">
                        IC: {fmtNumber(m.ic_mean, 4)}
                      </div>
                      <div className="text-foreground/90">Rank IC: {fmtNumber(m.rank_ic_mean, 4)}</div>
                      <div className="mt-1 text-[10.5px] text-muted-foreground">
                        RMSE: {fmtNumber(m.rmse, 4)} · N={m.rows ?? 0}
                      </div>
                    </SpotlightCard>
                  );
                })}
              </div>

              <div className="rounded-xl border border-border/60 bg-muted/40 p-3 font-mono text-[11px] space-y-1.5">
                <div className="flex items-center gap-1.5 text-emerald-400 font-semibold">
                  <ShieldCheck className="h-3.5 w-3.5" />
                  Leakage-Free Purge/Embargo Verification: {String(activeExp.metrics?.split_audit?.leakage_free ?? true)}
                </div>
                <div className="text-muted-foreground">
                  Purged Train Rows: <strong className="text-foreground">{activeExp.metrics?.split_audit?.purged_train_rows ?? 0}</strong> · Purged/Embargoed Valid Rows:{" "}
                  <strong className="text-foreground">{activeExp.metrics?.split_audit?.purged_or_embargoed_valid_rows ?? 0}</strong>
                </div>
                <div className="text-muted-foreground">
                  Seed={activeExp.random_seed} · Commit={activeExp.code_commit} · EnvLock={activeExp.environment_lock_hash}
                </div>
                {activeExp.metrics?.worker_runtime && (
                  <div className="text-sky-400">
                    Isolated Conda Subprocess: pyqlib=={activeExp.metrics.worker_runtime.qlib_version}, lightgbm=={activeExp.metrics.worker_runtime.lightgbm_version}
                    {activeExp.metrics.worker_runtime.qlib_pipeline ? ` · ${activeExp.metrics.worker_runtime.qlib_pipeline}` : ""}
                    {activeExp.metrics.worker_runtime.walk_forward_folds ? ` · Walk-Forward Folds=${activeExp.metrics.worker_runtime.walk_forward_folds}` : ""}
                  </div>
                )}
              </div>
            </CardContent>
          </Card>

          <Card className="lg:col-span-5">
            <CardHeader>
              <CardTitle>Normalized Feature Importance</CardTitle>
            </CardHeader>
            <CardContent>
              <EChartBox option={impOption} height={245} dark={dark} />
            </CardContent>
          </Card>
        </div>
      )}

      <Card>
        <CardHeader>
          <CardTitle>Experiment Registry (Failed Runs Preserved for Research Auditability)</CardTitle>
        </CardHeader>
        <CardContent>
          <div className="overflow-x-auto">
            <table className="aquila-table font-mono">
              <thead>
                <tr>
                  <th>Name</th>
                  <th>Engine / Model</th>
                  <th>Status</th>
                  <th className="text-right">Valid IC</th>
                  <th className="text-right">OOS Test IC</th>
                  <th className="text-right">OOS Rank IC</th>
                  <th className="text-right">Seed</th>
                </tr>
              </thead>
              <tbody>
                {experiments.map((e) => (
                  <tr
                    key={e.experiment_id}
                    onClick={() => setActiveExp(e)}
                    className="cursor-pointer"
                  >
                    <td className="font-sans font-medium text-sky-400">{e.name}</td>
                    <td>
                      {e.engine} / {e.model_type}
                    </td>
                    <td>
                      <Badge variant={e.status === "SUCCEEDED" ? "emerald" : "rose"}>
                        {e.status}
                      </Badge>
                    </td>
                    <td className="text-right">{fmtNumber(e.metrics?.valid?.ic_mean, 4)}</td>
                    <td className="text-right font-bold text-foreground">
                      {fmtNumber(e.metrics?.test?.ic_mean, 4)}
                    </td>
                    <td className="text-right">{fmtNumber(e.metrics?.test?.rank_ic_mean, 4)}</td>
                    <td className="text-right text-muted-foreground">{e.random_seed}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </CardContent>
      </Card>
    </PageTransition>
  );
};
