import React, { useEffect, useState } from "react";
import { motion } from "framer-motion";
import {
  Activity,
  AlertTriangle,
  ArrowUpRight,
  Bot,
  Building2,
  CheckCircle2,
  Clock,
  Cpu,
  Database,
  FileText,
  LineChart,
  RefreshCw,
  TrendingUp,
} from "lucide-react";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardContent, CardHeader, CardTitle, SpotlightCard } from "../../components/ui/Card";
import { PageTransition, SectionHeader, Skeleton } from "../../components/ui/PageTransition";
import { StatCard } from "../../components/ui/StatCard";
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
    return (
      <div className="space-y-5 p-6">
        <Skeleton className="h-14 w-full" />
        <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
          {[1, 2, 3, 4, 5].map((n) => (
            <Skeleton key={n} className="h-24 w-full" />
          ))}
        </div>
        <Skeleton className="h-56 w-full" />
      </div>
    );
  }

  if (error) {
    return (
      <div className="m-6 rounded-xl border border-rose-500/40 bg-rose-500/10 p-4 text-sm text-rose-400">
        <strong>Dashboard Load Error:</strong> {error}
      </div>
    );
  }

  const counts = data?.counts || {};
  const freshness = data?.freshness || {};
  const session = data?.market_session || {};

  return (
    <PageTransition>
      <SectionHeader
        badge="TELEMETRY & MARKET PULSE"
        title="Research Overview Dashboard"
        subtitle={
          <div className="flex flex-wrap items-center gap-2 pt-0.5">
            <span>
              US Market ({session.timezone_display}):{" "}
              <code className="font-mono text-foreground">
                {session.new_york_now?.slice(0, 19).replace("T", " ") || "N/A"}
              </code>
            </span>
            <span>·</span>
            <Badge variant="cyan" pulse>
              {session.session_state || "N/A"}
            </Badge>
            <Badge variant="outline">{session.data_feed_mode}</Badge>
          </div>
        }
        actions={
          <Button variant="outline" size="sm" onClick={load} loading={loading}>
            <RefreshCw className="h-3.5 w-3.5" /> Refresh Telemetry
          </Button>
        }
      />

      {/* Top 5 Institutional Metric Cards */}
      <div className="grid grid-cols-2 gap-3.5 md:grid-cols-5">
        <StatCard
          label="Securities / Ingested"
          icon={Building2}
          accent="cyan"
          onClick={() => onNavigate("market")}
          value={
            <span>
              {counts.ingested_symbols ?? 0}{" "}
              <span className="text-xs font-normal text-muted-foreground">/ {counts.securities ?? 0}</span>
            </span>
          }
          subtext={<span>Latest Bar: {freshness.latest_bar_date || "N/A"}</span>}
        />

        <StatCard
          label="SEC XBRL Facts"
          icon={FileText}
          accent="emerald"
          onClick={() => onNavigate("company")}
          value={fmtNumber(counts.financial_facts, 0)}
          subtext={
            <span>
              Filings: {counts.sec_filings ?? 0} ({freshness.latest_filing_date || "N/A"})
            </span>
          }
        />

        <StatCard
          label="ML & Qlib Runs"
          icon={Cpu}
          accent="purple"
          onClick={() => onNavigate("model-lab")}
          value={counts.experiments ?? 0}
          subtext={<span>Gold Datasets: {counts.datasets ?? 0}</span>}
        />

        <StatCard
          label="Backtest Runs"
          icon={LineChart}
          accent="amber"
          onClick={() => onNavigate("backtest")}
          value={counts.backtests ?? 0}
          subtext={<span>Rule: next_open + bps</span>}
        />

        <StatCard
          label="Evidence Briefs"
          icon={Bot}
          accent="cyan"
          onClick={() => onNavigate("ai-research")}
          value={counts.research_reports ?? 0}
          subtext={<span>Macro Obs: {fmtNumber(counts.macro_observations, 0)}</span>}
        />
      </div>

      {/* Core Observation Watchlist with Spotlight Hover */}
      <Card>
        <CardHeader className="flex-row items-center justify-between space-y-0 pb-3">
          <CardTitle>
            <TrendingUp className="h-4 w-4 text-sky-400" />
            <span>Core Observation Watchlist</span>
          </CardTitle>
          <span className="text-[11px] text-muted-foreground">
            Click any security to open 8-tab Company Dossier
          </span>
        </CardHeader>
        <CardContent>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {(data?.watchlist || []).map((item: any, idx: number) => (
              <motion.div
                key={item.symbol}
                initial={{ opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ delay: Math.min(idx * 0.035, 0.25), duration: 0.22 }}
              >
                <SpotlightCard
                  interactive
                  onClick={() => onSelectSymbol(item.symbol)}
                  className="p-3.5 bg-background/45"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="flex items-center gap-1.5">
                        <span className="font-mono text-sm font-bold text-sky-500 dark:text-sky-400">
                          {item.symbol}
                        </span>
                        <ArrowUpRight className="h-3 w-3 opacity-0 transition-opacity group-hover:opacity-100 text-sky-400" />
                      </div>
                      <div className="truncate text-xs text-muted-foreground">
                        {item.company_name}
                      </div>
                    </div>
                    <Badge variant={item.latest_close !== null ? "secondary" : "outline"}>
                      {item.delay_status}
                    </Badge>
                  </div>

                  <div className="mt-3 flex items-baseline justify-between">
                    <span className="font-mono text-lg font-bold tracking-tight">
                      {item.latest_close !== null ? fmtCurrency(item.latest_close) : "N/A"}
                    </span>
                    {item.daily_change_pct !== null ? (
                      <Badge
                        variant={item.daily_change_pct >= 0 ? "emerald" : "rose"}
                        className="font-semibold"
                      >
                        {item.daily_change_pct >= 0 ? "▲" : "▼"} {fmtPercent(item.daily_change_pct)}
                      </Badge>
                    ) : (
                      <span className="font-mono text-xs text-muted-foreground">N/A</span>
                    )}
                  </div>

                  <div className="mt-2 flex items-center justify-between border-t border-border/50 pt-1.5 text-[10.5px] text-muted-foreground">
                    <span className="truncate">{item.thesis_tag || item.sector || "US Equity"}</span>
                    <span className="font-mono shrink-0">{item.trade_date || "Not ingested"}</span>
                  </div>
                </SpotlightCard>
              </motion.div>
            ))}
          </div>
        </CardContent>
      </Card>

      {/* Data Source Health & Recent Jobs / Backtests */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader className="flex-row items-center justify-between space-y-0">
            <CardTitle>
              <Database className="h-4 w-4 text-emerald-400" />
              <span>Data Pipeline &amp; Provider Health</span>
            </CardTitle>
            <button
              onClick={() => onNavigate("data-center")}
              className="inline-flex items-center gap-1 text-xs font-medium text-sky-400 hover:underline"
            >
              Manage Sources <ArrowUpRight className="h-3 w-3" />
            </button>
          </CardHeader>
          <CardContent>
            <div className="divide-y divide-border/60 text-xs">
              {(data?.data_sources || []).map((s: any) => (
                <div key={s.code} className="flex items-center justify-between py-2.5">
                  <div>
                    <div className="font-medium text-foreground">{s.name}</div>
                    <div className="mt-0.5 text-[11px] text-muted-foreground">
                      {s.category} · Policy: <code className="font-mono text-sky-400/90">{s.delay_policy}</code>
                    </div>
                  </div>
                  <div className="text-right">
                    <Badge
                      variant={s.status === "HEALTHY" ? "emerald" : "amber"}
                      pulse={s.status === "HEALTHY"}
                    >
                      {s.status === "HEALTHY" ? (
                        <CheckCircle2 className="h-3 w-3" />
                      ) : (
                        <AlertTriangle className="h-3 w-3" />
                      )}
                      {s.status}
                    </Badge>
                    <div className="mt-1 font-mono text-[10px] text-muted-foreground">
                      {s.last_success_at
                        ? s.last_success_at.slice(0, 19).replace("T", " ") + "Z"
                        : "Standby"}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="flex-row items-center justify-between space-y-0">
            <CardTitle>
              <Activity className="h-4 w-4 text-indigo-400" />
              <span>Recent Strategy Backtests &amp; Worker Tasks</span>
            </CardTitle>
            <button
              onClick={() => onNavigate("backtest")}
              className="inline-flex items-center gap-1 text-xs font-medium text-sky-400 hover:underline"
            >
              Backtest Lab <ArrowUpRight className="h-3 w-3" />
            </button>
          </CardHeader>
          <CardContent className="space-y-2.5 text-xs">
            {(data?.recent_backtests || []).map((bt: any) => (
              <div
                key={bt.backtest_id}
                onClick={() => onNavigate("backtest")}
                className="flex cursor-pointer items-center justify-between rounded-xl border border-border/75 bg-background/50 px-3.5 py-2.5 transition hover:border-sky-500/40"
              >
                <div>
                  <div className="font-medium text-foreground">{bt.name}</div>
                  <div className="mt-0.5 font-mono text-[11px] text-muted-foreground">
                    {bt.start_date} → {bt.end_date} · Benchmark {bt.benchmark_symbol}
                  </div>
                </div>
                <div className="text-right font-mono">
                  <div className={`font-bold ${gainColorClass(bt.metrics?.cumulative_return)}`}>
                    {fmtPercent(bt.metrics?.cumulative_return)}
                  </div>
                  <div className="text-[10.5px] text-muted-foreground">
                    Sharpe {fmtNumber(bt.metrics?.sharpe_ratio, 2)} · MDD{" "}
                    {fmtPercent(bt.metrics?.max_drawdown)}
                  </div>
                </div>
              </div>
            ))}

            {(data?.recent_jobs || []).slice(0, 4).map((j: any) => (
              <div
                key={j.job_id}
                className="flex items-center justify-between rounded-lg border border-border/40 bg-muted/35 px-3 py-1.5"
              >
                <span className="inline-flex items-center gap-1.5 font-mono text-[11px] text-foreground/90">
                  <Clock className="h-3 w-3 text-sky-400" /> {j.job_type}
                </span>
                <div className="flex items-center gap-2 font-mono text-[10.5px]">
                  <Badge variant={j.status === "SUCCEEDED" ? "emerald" : j.status === "FAILED" ? "rose" : "cyan"}>
                    {j.status} ({j.progress}%)
                  </Badge>
                  <span className="text-muted-foreground">{j.created_at?.slice(11, 19)}Z</span>
                </div>
              </div>
            ))}

            {!data?.recent_backtests?.length && !data?.recent_jobs?.length && (
              <div className="py-8 text-center text-muted-foreground">
                No background tasks recorded yet.
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </PageTransition>
  );
};
