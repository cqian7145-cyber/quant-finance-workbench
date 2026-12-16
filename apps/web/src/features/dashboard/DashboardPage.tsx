import React, { useEffect, useState } from "react";
import { Activity, AlertTriangle, CheckCircle2, Clock, Database, RefreshCw, TrendingUp } from "lucide-react";
import { apiRequest } from "../../lib/api";
import { fmtCurrency, fmtNumber, fmtPercent, gainColorClass } from "../../lib/format";

interface DashboardProps {
  onSelectSymbol: (symbol: string) => void;
  onNavigate: (moduleId: string) => void;
}

export const DashboardPage: React.FC<DashboardProps> = ({ onSelectSymbol, onNavigate }) => {
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await apiRequest<any>("/api/v1/dashboard");
      setData(res);
    } catch (e: any) {
      setError(e.message || "Failed to load dashboard");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  if (loading && !data) {
    return <div className="p-6 text-sm text-slate-500">Loading workstation telemetry from database...</div>;
  }
  if (error) {
    return (
      <div className="m-6 rounded border border-rose-500/40 bg-rose-500/10 p-4 text-sm text-rose-400">
        <strong>Dashboard Load Error:</strong> {error}
      </div>
    );
  }

  const counts = data?.counts || {};
  const freshness = data?.freshness || {};
  const session = data?.market_session || {};

  return (
    <div className="space-y-6 p-5">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 dark:border-slate-800 pb-4">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Research Overview Dashboard</h1>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            US Market Time ({session.timezone_display}): <span className="font-mono">{session.new_york_now?.slice(0, 19).replace("T", " ") || "N/A"}</span> · Session:{" "}
            <span className="font-mono font-medium text-sky-500">{session.session_state || "N/A"}</span> · Feed:{" "}
            <span className="font-mono">{session.data_feed_mode}</span>
          </p>
        </div>
        <button
          onClick={load}
          className="inline-flex items-center gap-1.5 rounded border border-slate-300 dark:border-slate-700 px-3 py-1.5 text-xs font-medium hover:bg-slate-100 dark:hover:bg-slate-800"
        >
          <RefreshCw className="h-3.5 w-3.5" /> Refresh Telemetry
        </button>
      </div>

      {/* Key Database Counts (No Fake Placeholder Numbers) */}
      <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
        <button
          onClick={() => onNavigate("market")}
          className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/70 p-3.5 text-left hover:border-sky-500/60"
        >
          <div className="text-xs text-slate-500 dark:text-slate-400">Securities / Ingested</div>
          <div className="mt-1 font-mono text-lg font-semibold">
            {counts.ingested_symbols ?? 0} <span className="text-xs text-slate-400">/ {counts.securities ?? 0}</span>
          </div>
          <div className="mt-1 text-[11px] text-slate-400">Latest Bar: {freshness.latest_bar_date || "N/A"}</div>
        </button>

        <button
          onClick={() => onNavigate("company")}
          className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/70 p-3.5 text-left hover:border-sky-500/60"
        >
          <div className="text-xs text-slate-500 dark:text-slate-400">SEC XBRL Facts</div>
          <div className="mt-1 font-mono text-lg font-semibold">{fmtNumber(counts.financial_facts, 0)}</div>
          <div className="mt-1 text-[11px] text-slate-400">Filings: {counts.sec_filings ?? 0} ({freshness.latest_filing_date || "N/A"})</div>
        </button>

        <button
          onClick={() => onNavigate("model-lab")}
          className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/70 p-3.5 text-left hover:border-sky-500/60"
        >
          <div className="text-xs text-slate-500 dark:text-slate-400">ML &amp; Qlib Experiments</div>
          <div className="mt-1 font-mono text-lg font-semibold">{counts.experiments ?? 0}</div>
          <div className="mt-1 text-[11px] text-slate-400">Gold Datasets: {counts.datasets ?? 0}</div>
        </button>

        <button
          onClick={() => onNavigate("backtest")}
          className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/70 p-3.5 text-left hover:border-sky-500/60"
        >
          <div className="text-xs text-slate-500 dark:text-slate-400">Historical Backtests</div>
          <div className="mt-1 font-mono text-lg font-semibold">{counts.backtests ?? 0}</div>
          <div className="mt-1 text-[11px] text-slate-400">Rule: next_open + costs</div>
        </button>

        <button
          onClick={() => onNavigate("ai-research")}
          className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/70 p-3.5 text-left hover:border-sky-500/60"
        >
          <div className="text-xs text-slate-500 dark:text-slate-400">Evidence Briefs</div>
          <div className="mt-1 font-mono text-lg font-semibold">{counts.research_reports ?? 0}</div>
          <div className="mt-1 text-[11px] text-slate-400">Macro Obs: {fmtNumber(counts.macro_observations, 0)}</div>
        </button>
      </div>

      {/* Watchlist Grid */}
      <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 p-4">
        <div className="mb-3 flex items-center justify-between">
          <h2 className="flex items-center gap-2 text-sm font-semibold">
            <TrendingUp className="h-4 w-4 text-sky-500" /> Core Observation Watchlist
          </h2>
          <span className="text-[11px] text-slate-400">Click any security to open Company Research</span>
        </div>
        <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
          {(data?.watchlist || []).map((item: any) => (
            <button
              key={item.symbol}
              onClick={() => onSelectSymbol(item.symbol)}
              className="flex flex-col justify-between rounded border border-slate-200 dark:border-slate-800 p-3 text-left transition hover:border-sky-500/60 hover:bg-slate-50 dark:hover:bg-slate-800/50"
            >
              <div className="flex items-start justify-between">
                <div>
                  <span className="font-mono text-sm font-bold text-sky-600 dark:text-sky-400">{item.symbol}</span>
                  <div className="line-clamp-1 text-xs text-slate-500 dark:text-slate-400">{item.company_name}</div>
                </div>
                <span className="rounded bg-slate-100 dark:bg-slate-800 px-1.5 py-0.5 font-mono text-[10px] text-slate-500">
                  {item.delay_status}
                </span>
              </div>
              <div className="mt-2.5 flex items-baseline justify-between">
                <span className="font-mono text-base font-semibold">
                  {item.latest_close !== null ? fmtCurrency(item.latest_close) : "N/A"}
                </span>
                <span className={`font-mono text-xs font-medium ${gainColorClass(item.daily_change_pct)}`}>
                  {item.daily_change_pct !== null
                    ? `${item.daily_change_pct >= 0 ? "▲ " : "▼ "}${fmtPercent(item.daily_change_pct)}`
                    : "N/A"}
                </span>
              </div>
              <div className="mt-1 flex items-center justify-between text-[10px] text-slate-400">
                <span>{item.thesis_tag || item.sector || "US Equity"}</span>
                <span>{item.trade_date || "Not ingested"}</span>
              </div>
            </button>
          ))}
        </div>
      </div>

      {/* Data Source Health & Recent Jobs */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 p-4">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="flex items-center gap-2 text-sm font-semibold">
              <Database className="h-4 w-4 text-emerald-500" /> Data Source Health
            </h2>
            <button onClick={() => onNavigate("data-center")} className="text-xs text-sky-500 hover:underline">
              Manage Sources →
            </button>
          </div>
          <div className="divide-y divide-slate-200 dark:divide-slate-800 text-xs">
            {(data?.data_sources || []).map((s: any) => (
              <div key={s.code} className="flex items-center justify-between py-2.5">
                <div>
                  <div className="font-medium">{s.name}</div>
                  <div className="text-[11px] text-slate-400">
                    {s.category} · Delay: <span className="font-mono">{s.delay_policy}</span>
                  </div>
                </div>
                <div className="text-right">
                  <span
                    className={`inline-flex items-center gap-1 rounded px-2 py-0.5 font-mono text-[11px] ${
                      s.status === "HEALTHY"
                        ? "bg-emerald-500/15 text-emerald-500"
                        : "bg-amber-500/15 text-amber-500"
                    }`}
                  >
                    {s.status === "HEALTHY" ? <CheckCircle2 className="h-3 w-3" /> : <AlertTriangle className="h-3 w-3" />}
                    {s.status}
                  </span>
                  <div className="mt-0.5 text-[10px] text-slate-400">
                    {s.last_success_at ? s.last_success_at.slice(0, 19).replace("T", " ") + "Z" : "No run yet"}
                  </div>
                </div>
              </div>
            ))}
          </div>
        </div>

        <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 p-4">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="flex items-center gap-2 text-sm font-semibold">
              <Activity className="h-4 w-4 text-indigo-400" /> Recent Jobs &amp; Backtests
            </h2>
            <button onClick={() => onNavigate("backtest")} className="text-xs text-sky-500 hover:underline">
              Backtest Lab →
            </button>
          </div>
          <div className="space-y-2 text-xs">
            {(data?.recent_backtests || []).map((bt: any) => (
              <div
                key={bt.backtest_id}
                className="flex items-center justify-between rounded border border-slate-200 dark:border-slate-800 px-3 py-2"
              >
                <div>
                  <div className="font-medium">{bt.name}</div>
                  <div className="font-mono text-[11px] text-slate-400">
                    {bt.start_date} → {bt.end_date} · vs {bt.benchmark_symbol}
                  </div>
                </div>
                <div className="text-right font-mono">
                  <div className={gainColorClass(bt.metrics?.cumulative_return)}>
                    Cum: {fmtPercent(bt.metrics?.cumulative_return)}
                  </div>
                  <div className="text-[11px] text-slate-400">
                    Sharpe {fmtNumber(bt.metrics?.sharpe_ratio, 2)} · MDD {fmtPercent(bt.metrics?.max_drawdown)}
                  </div>
                </div>
              </div>
            ))}
            {(data?.recent_jobs || []).slice(0, 4).map((j: any) => (
              <div
                key={j.job_id}
                className="flex items-center justify-between rounded bg-slate-50 dark:bg-slate-800/40 px-3 py-1.5"
              >
                <span className="inline-flex items-center gap-1.5 font-mono text-[11px]">
                  <Clock className="h-3 w-3 text-slate-400" /> {j.job_type}
                </span>
                <span className="font-mono text-[11px] text-slate-400">
                  {j.status} ({j.progress}%) · {j.created_at?.slice(11, 19)}Z
                </span>
              </div>
            ))}
            {(!data?.recent_backtests?.length && !data?.recent_jobs?.length) && (
              <div className="py-6 text-center text-slate-400">No background tasks recorded yet.</div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
