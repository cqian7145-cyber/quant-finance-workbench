import React, { useEffect, useState } from "react";
import { FlaskConical, Play, ShieldCheck } from "lucide-react";
import { EChartBox } from "../../components/EChartBox";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardContent, CardHeader, CardTitle } from "../../components/ui/Card";
import { Input, Select } from "../../components/ui/Input";
import { PageTransition, SectionHeader } from "../../components/ui/PageTransition";
import { StatCard } from "../../components/ui/StatCard";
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
      const res = await apiRequest<any>(
        `/api/v1/factors/${encodeURIComponent(selectedFactor)}/evaluate`,
        {
          method: "POST",
          body: JSON.stringify({
            dataset_id: selectedDataset,
            horizon_days: horizon,
            quantiles: 5,
          }),
        }
      );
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
    yAxis: {
      type: "value" as const,
      splitLine: { lineStyle: { color: "rgba(148,163,184,0.08)", type: "dashed" as const } },
    },
    series: [
      {
        name: "Rank IC",
        type: "bar" as const,
        data: (activeEval?.ic_series || []).map((x: any) => x.rank_ic),
        itemStyle: { color: "#38bdf8", borderRadius: [2, 2, 0, 0] },
      },
      {
        name: "Pearson IC",
        type: "line" as const,
        showSymbol: false,
        data: (activeEval?.ic_series || []).map((x: any) => x.ic),
        lineStyle: { color: "#f59e0b", width: 1.8 },
      },
    ],
  };

  const quantileOption = {
    tooltip: { trigger: "axis" as const },
    grid: { left: 50, right: 20, top: 24, bottom: 28 },
    xAxis: {
      type: "category" as const,
      data: (activeEval?.quantile_returns || []).map((q: any) => q.quantile),
    },
    yAxis: {
      type: "value" as const,
      name: "Ann. Ret (%)",
      splitLine: { lineStyle: { color: "rgba(148,163,184,0.08)", type: "dashed" as const } },
    },
    series: [
      {
        type: "bar" as const,
        barMaxWidth: 42,
        data: (activeEval?.quantile_returns || []).map((q: any) =>
          Number((q.annualized_return * 100).toFixed(2))
        ),
        itemStyle: {
          borderRadius: [4, 4, 0, 0],
          color: (params: any) => (Number(params.value) >= 0 ? "#10b981" : "#f43f5e"),
        },
      },
    ],
  };

  const currentFactorDef = factors.find(
    (f) => f.factor_name === selectedFactor || f.factor_id === selectedFactor
  );

  return (
    <PageTransition>
      <SectionHeader
        badge="CROSS-SECTIONAL ALPHA & NEWEY-WEST HAC DIAGNOSTICS"
        title="Factor Lab — IC, HAC t-Stats, Quantile Spreads & PIT Audit"
        subtitle="Total-Return forward returns (OpenTR_{t+1+H} / OpenTR_{t+1} - 1) · DuckDB ASOF PIT XBRL alignment · Newey-West HAC t-stat & daily CS Spearman collinearity"
      />

      <Card className="p-4 space-y-3.5">
        <div className="grid grid-cols-1 gap-3 md:grid-cols-4 text-xs">
          <label className="space-y-1">
            <span className="text-muted-foreground">Factor Definition</span>
            <Select
              value={selectedFactor}
              onChange={(e) => setSelectedFactor(e.target.value)}
              className="font-mono"
            >
              {factors.map((f) => (
                <option key={f.factor_id} value={f.factor_name}>
                  {f.display_name} ({f.category})
                </option>
              ))}
            </Select>
          </label>

          <label className="space-y-1">
            <span className="text-muted-foreground">Versioned Gold Dataset</span>
            <Select
              value={selectedDataset}
              onChange={(e) => setSelectedDataset(e.target.value)}
              className="font-mono"
            >
              {datasets.map((d) => (
                <option key={d.dataset_id} value={d.dataset_id}>
                  {d.name} ({d.version}) [{d.security_count} syms]
                </option>
              ))}
            </Select>
          </label>

          <label className="space-y-1">
            <span className="text-muted-foreground">Forward Horizon (Trading Days)</span>
            <Input
              type="number"
              min={1}
              max={60}
              value={horizon}
              onChange={(e) => setHorizon(Number(e.target.value))}
              className="font-mono"
            />
          </label>

          <div className="flex items-end">
            <Button
              variant="primary"
              size="sm"
              onClick={runEval}
              loading={busy}
              disabled={!selectedDataset}
              className="w-full"
            >
              <Play className="h-3.5 w-3.5" /> Evaluate Factor
            </Button>
          </div>
        </div>

        {currentFactorDef && (
          <div className="rounded-xl border border-sky-500/20 bg-sky-500/[0.05] p-3 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span>
                <strong className="text-sky-400">{currentFactorDef.display_name}</strong>:{" "}
                {currentFactorDef.description}
              </span>
              <div className="flex items-center gap-1.5">
                <Badge variant="outline">v{currentFactorDef.code_version}</Badge>
                <Badge variant={currentFactorDef.pit_required ? "emerald" : "secondary"}>
                  PIT: {currentFactorDef.pit_required ? "ENFORCED" : "PRICE_ONLY"}
                </Badge>
              </div>
            </div>
            <div className="mt-1.5 font-mono text-[11px] text-muted-foreground">
              Formula: <code className="text-foreground">{currentFactorDef.formula}</code>
            </div>
          </div>
        )}
      </Card>

      {error && (
        <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-400">
          {error}
        </div>
      )}

      {activeEval && (
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-7">
            <StatCard label="IC Mean" value={fmtNumber(activeEval.ic_mean, 4)} />
            <StatCard label="Rank IC Mean" value={fmtNumber(activeEval.rank_ic_mean, 4)} />
            <StatCard label="HAC Rank IC t" value={fmtNumber(activeEval.rank_ic_tstat, 2)} accent="purple" />
            <StatCard label="Rank IC > 0" value={fmtPercent(activeEval.rank_ic_positive_ratio, 1, false)} accent="emerald" />
            <StatCard label="L-S Ann. Spread" value={fmtPercent(activeEval.long_short_spread_annualized)} accent="emerald" />
            <StatCard label="Top-Q Turnover" value={fmtPercent(activeEval.turnover_mean, 1, false)} accent="amber" />
            <StatCard label="Missing Rate" value={fmtPercent(activeEval.missing_rate, 1, false)} />
          </div>

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
            <Card className="lg:col-span-7">
              <CardHeader>
                <CardTitle>
                  Daily Cross-Sectional IC &amp; Rank IC
                  <Badge variant="outline">
                    {activeEval.start_date} → {activeEval.end_date} · N={activeEval.sample_count}
                  </Badge>
                </CardTitle>
              </CardHeader>
              <CardContent>
                <EChartBox option={icOption} height={270} dark={dark} />
              </CardContent>
            </Card>

            <Card className="lg:col-span-5">
              <CardHeader>
                <CardTitle>Quantile Portfolio Annualized Return (%)</CardTitle>
              </CardHeader>
              <CardContent>
                <EChartBox option={quantileOption} height={270} dark={dark} />
              </CardContent>
            </Card>
          </div>

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <Card>
              <CardHeader>
                <CardTitle className="text-emerald-400">
                  <ShieldCheck className="h-4 w-4" /> Point-in-Time &amp; Sub-Period Stability Audit
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-2.5 text-xs">
                <div className="rounded-xl border border-border/60 bg-muted/40 p-3 font-mono text-[11px] space-y-1.5">
                  <div>PIT Rule: <span className="text-emerald-400">{activeEval.leakage_audit?.pit_rule_applied}</span></div>
                  <div>Label Window: <span className="text-sky-400">{activeEval.leakage_audit?.forward_return_alignment}</span></div>
                  <div>
                    1st Half Rank IC: <strong>{fmtNumber(activeEval.split_stability?.first_half_rank_ic, 4)}</strong> · 2nd Half:{" "}
                    <strong>{fmtNumber(activeEval.split_stability?.second_half_rank_ic, 4)}</strong> · Sign Consistent:{" "}
                    <Badge variant={activeEval.split_stability?.sign_consistent ? "emerald" : "amber"}>
                      {String(activeEval.split_stability?.sign_consistent)}
                    </Badge>
                  </div>
                </div>
                <p className="text-[11px] text-amber-400">
                  {activeEval.split_stability?.multiple_testing_note}
                </p>
              </CardContent>
            </Card>

            {corrData?.factors?.length >= 2 && (
              <Card>
                <CardHeader>
                  <CardTitle>
                    <FlaskConical className="h-4 w-4 text-sky-400" /> Cross-Factor Spearman Correlation
                  </CardTitle>
                </CardHeader>
                <CardContent>
                  <div className="overflow-x-auto">
                    <table className="w-full font-mono text-[10.5px]">
                      <thead>
                        <tr className="border-b border-border/70 text-muted-foreground">
                          <th className="p-1.5 text-left">Factor</th>
                          {corrData.factors.map((f: string) => (
                            <th key={f} className="p-1.5 text-right">
                              {f.slice(0, 7)}
                            </th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {corrData.factors.map((fRow: string, i: number) => (
                          <tr key={fRow} className="border-b border-border/30">
                            <td className="p-1.5 font-semibold text-foreground">{fRow}</td>
                            {corrData.matrix[i].map((val: number, j: number) => {
                              const high = i !== j && Math.abs(val) >= 0.7;
                              return (
                                <td
                                  key={j}
                                  className={`p-1.5 text-right rounded ${
                                    high
                                      ? "bg-amber-500/15 font-bold text-amber-400"
                                      : i === j
                                      ? "text-muted-foreground/60"
                                      : ""
                                  }`}
                                >
                                  {val.toFixed(2)}
                                </td>
                              );
                            })}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </CardContent>
              </Card>
            )}
          </div>
        </div>
      )}

      <Card>
        <CardHeader>
          <CardTitle>Saved Factor Evaluations (Click Row to Inspect)</CardTitle>
        </CardHeader>
        <CardContent>
          <div className="overflow-x-auto">
            <table className="aquila-table font-mono">
              <thead>
                <tr>
                  <th>Factor</th>
                  <th>Horizon</th>
                  <th>Sample N</th>
                  <th className="text-right">IC Mean</th>
                  <th className="text-right">Rank IC</th>
                  <th className="text-right">t-Stat</th>
                  <th className="text-right">L-S Ann.</th>
                </tr>
              </thead>
              <tbody>
                {recentEvals.map((ev) => (
                  <tr
                    key={ev.evaluation_id}
                    onClick={() => setActiveEval(ev)}
                    className="cursor-pointer"
                  >
                    <td className="font-bold text-sky-400">{ev.display_name}</td>
                    <td>{ev.horizon_days}D</td>
                    <td>{ev.sample_count}</td>
                    <td className={`text-right ${gainColorClass(ev.ic_mean)}`}>
                      {fmtNumber(ev.ic_mean, 4)}
                    </td>
                    <td className={`text-right ${gainColorClass(ev.rank_ic_mean)}`}>
                      {fmtNumber(ev.rank_ic_mean, 4)}
                    </td>
                    <td className="text-right">{fmtNumber(ev.rank_ic_tstat, 2)}</td>
                    <td className={`text-right ${gainColorClass(ev.long_short_spread_annualized)}`}>
                      {fmtPercent(ev.long_short_spread_annualized)}
                    </td>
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
