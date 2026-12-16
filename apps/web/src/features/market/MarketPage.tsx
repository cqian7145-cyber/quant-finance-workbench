import React, { useEffect, useState } from "react";
import { ArrowUpRight, Globe, Landmark } from "lucide-react";
import { CandlestickChart } from "../../components/CandlestickChart";
import { EChartBox } from "../../components/EChartBox";
import { AnimatedTabs } from "../../components/ui/AnimatedTabs";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardContent, CardHeader, CardTitle, SpotlightCard } from "../../components/ui/Card";
import { Input } from "../../components/ui/Input";
import { PageTransition, SectionHeader } from "../../components/ui/PageTransition";
import { apiRequest } from "../../lib/api";
import { fmtCurrency, fmtNumber, fmtPercent, gainColorClass } from "../../lib/format";

interface Props {
  dark: boolean;
  onSelectCompany: (symbol: string) => void;
}

const QUICK_TICKERS = ["SPY", "QQQ", "MSFT", "AAPL", "NVDA", "AMZN", "GOOGL", "META"] as const;

export const MarketPage: React.FC<Props> = ({ dark, onSelectCompany }) => {
  const [overview, setOverview] = useState<any>(null);
  const [chartSymbol, setChartSymbol] = useState<string>("SPY");
  const [barsPayload, setBarsPayload] = useState<any>(null);
  const [macroId, setMacroId] = useState("DGS10");
  const [vintageCutoff, setVintageCutoff] = useState("");
  const [macroSeries, setMacroSeries] = useState<any>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    apiRequest<any>("/api/v1/market/overview")
      .then(setOverview)
      .catch((e) => setError(e.message));
  }, []);

  useEffect(() => {
    apiRequest<any>(`/api/v1/market/bars/${encodeURIComponent(chartSymbol)}?limit=500`)
      .then(setBarsPayload)
      .catch((e) => setError(e.message));
  }, [chartSymbol]);

  useEffect(() => {
    const q = vintageCutoff ? `&as_of_date=${encodeURIComponent(vintageCutoff)}` : "";
    apiRequest<any>(`/api/v1/market/macro?series_id=${encodeURIComponent(macroId)}&limit=300${q}`)
      .then(setMacroSeries)
      .catch((e) => setError(e.message));
  }, [macroId, vintageCutoff]);

  const macroOption = {
    tooltip: { trigger: "axis" as const },
    grid: { left: 48, right: 20, top: 24, bottom: 30 },
    xAxis: {
      type: "category" as const,
      data: (macroSeries?.observations || []).map((o: any) => o.date),
      axisLine: { lineStyle: { color: "rgba(148,163,184,0.2)" } },
    },
    yAxis: {
      type: "value" as const,
      scale: true,
      splitLine: { lineStyle: { color: "rgba(148,163,184,0.08)", type: "dashed" as const } },
    },
    series: [
      {
        name: macroSeries?.series_id || macroId,
        type: "line" as const,
        showSymbol: false,
        smooth: true,
        lineStyle: { width: 2.2, color: "#38bdf8" },
        areaStyle: {
          color: {
            type: "linear" as const,
            x: 0,
            y: 0,
            x2: 0,
            y2: 1,
            colorStops: [
              { offset: 0, color: "rgba(56,189,248,0.28)" },
              { offset: 1, color: "rgba(56,189,248,0.0)" },
            ],
          },
        },
        data: (macroSeries?.observations || []).map((o: any) => o.value),
      },
    ],
  };

  return (
    <PageTransition>
      <SectionHeader
        badge="US BENCHMARKS & MACRO REGIME"
        title="Market Intelligence & Macro Curve"
        subtitle="UTC persisted · America/New_York session alignment · Explicit provider, adjustment & ALFRED vintage attribution"
        actions={error ? <Badge variant="rose">{error}</Badge> : undefined}
      />

      {/* Benchmark ETFs */}
      <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2 lg:grid-cols-4">
        {(overview?.benchmarks || []).map((b: any) => {
          const selected = chartSymbol === b.symbol;
          return (
            <SpotlightCard
              key={b.symbol}
              interactive
              onClick={() => setChartSymbol(b.symbol)}
              className={`p-4 ${
                selected ? "border-sky-400/60 ring-1 ring-sky-400/30 shadow-glow-cyan" : ""
              }`}
            >
              <div className="flex items-center justify-between">
                <span className="font-mono text-sm font-bold text-sky-400">{b.symbol}</span>
                <Badge variant={b.close !== null ? "secondary" : "outline"}>{b.delay_status}</Badge>
              </div>
              <div className="mt-0.5 truncate text-xs text-muted-foreground">{b.name}</div>
              <div className="mt-3 flex items-baseline justify-between">
                <span className="font-mono text-xl font-bold tracking-tight">
                  {b.close !== null ? fmtCurrency(b.close, b.currency) : "N/A"}
                </span>
                {b.change_1d !== null ? (
                  <Badge variant={b.change_1d >= 0 ? "emerald" : "rose"}>
                    1D {fmtPercent(b.change_1d)}
                  </Badge>
                ) : (
                  <span className="font-mono text-xs text-muted-foreground">N/A</span>
                )}
              </div>
              <div className="mt-2 flex justify-between border-t border-border/50 pt-1.5 font-mono text-[10.5px] text-muted-foreground">
                <span className={gainColorClass(b.change_20d)}>20D: {fmtPercent(b.change_20d)}</span>
                <span>{b.trade_date || "Not ingested"}</span>
              </div>
            </SpotlightCard>
          );
        })}
      </div>

      {/* Interactive Lightweight Chart Canvas */}
      <Card>
        <CardHeader className="flex-row flex-wrap items-center justify-between gap-3 space-y-0">
          <div className="space-y-1">
            <CardTitle>
              <Globe className="h-4 w-4 text-sky-400" />
              <span className="font-mono text-base font-bold text-sky-400">
                {barsPayload?.symbol || chartSymbol}
              </span>
              <span className="text-xs font-normal text-muted-foreground">
                {barsPayload?.company_name}
              </span>
            </CardTitle>
            <div className="flex flex-wrap gap-2 font-mono text-[10.5px] text-muted-foreground">
              <Badge variant="outline">Source: {barsPayload?.source_name || "N/A"}</Badge>
              <Badge variant="outline">Adj: {barsPayload?.adjustment_method || "N/A"}</Badge>
              <Badge variant="outline">Session: {barsPayload?.session_type || "REGULAR"}</Badge>
              <Badge variant="cyan">As-of: {barsPayload?.last_trade_date || "N/A"}</Badge>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <AnimatedTabs
              layoutId="market-quick-symbol-tabs"
              size="xs"
              activeTab={chartSymbol}
              onChange={setChartSymbol}
              tabs={QUICK_TICKERS.map((sym) => ({ id: sym, label: sym }))}
            />
            <Button variant="outline" size="xs" onClick={() => onSelectCompany(chartSymbol)}>
              Deep Dive <ArrowUpRight className="h-3 w-3" />
            </Button>
          </div>
        </CardHeader>
        <CardContent>
          <CandlestickChart bars={barsPayload?.bars || []} dark={dark} height={370} />
        </CardContent>
      </Card>

      {/* FRED / ALFRED Macro Dashboard */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <div className="space-y-2.5 lg:col-span-5">
          <div className="flex items-center gap-2 px-1 text-sm font-semibold">
            <Landmark className="h-4 w-4 text-amber-400" /> FRED / ALFRED Macro Series
          </div>
          <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
            {(overview?.macro_indicators || []).map((m: any) => {
              const active = macroId === m.series_id;
              return (
                <SpotlightCard
                  key={m.series_id}
                  interactive
                  glowColor="rgba(251, 191, 36, 0.14)"
                  onClick={() => setMacroId(m.series_id)}
                  className={`p-3 ${
                    active ? "border-amber-400/60 bg-amber-500/[0.06]" : ""
                  }`}
                >
                  <div className="flex items-center justify-between font-mono text-xs font-bold">
                    <span className={active ? "text-amber-400" : "text-foreground"}>{m.series_id}</span>
                    <span className="text-[10px] font-normal text-muted-foreground">
                      {m.frequency || "N/A"}
                    </span>
                  </div>
                  <div className="mt-0.5 line-clamp-1 text-[11px] text-muted-foreground">{m.title}</div>
                  <div className="mt-2 font-mono text-base font-bold">
                    {m.latest_value !== null ? fmtNumber(m.latest_value, 2) : "N/A"}{" "}
                    <span className="text-[10px] font-normal text-muted-foreground">{m.unit}</span>
                  </div>
                  <div className="mt-1 font-mono text-[10px] text-muted-foreground">
                    Obs: {m.observation_date || "N/A"} · Vint: {m.vintage_date || "N/A"}
                  </div>
                </SpotlightCard>
              );
            })}
          </div>
        </div>

        <Card className="lg:col-span-7">
          <CardHeader className="flex-row flex-wrap items-center justify-between gap-2 space-y-0">
            <div>
              <CardTitle>
                <span>{macroSeries?.title || macroId}</span>
                <Badge variant="amber">{macroId}</Badge>
              </CardTitle>
              <p className="mt-1 text-[11px] text-muted-foreground">
                Unit: {macroSeries?.unit || "N/A"} · Point-in-Time Vintage Filter blocks revised macro look-ahead
              </p>
            </div>
            <div className="flex items-center gap-2 text-xs">
              <span className="text-muted-foreground whitespace-nowrap">PIT Cutoff:</span>
              <Input
                type="date"
                value={vintageCutoff}
                onChange={(e) => setVintageCutoff(e.target.value)}
                className="w-36 font-mono"
              />
            </div>
          </CardHeader>
          <CardContent>
            <EChartBox option={macroOption} height={320} dark={dark} />
          </CardContent>
        </Card>
      </div>
    </PageTransition>
  );
};
