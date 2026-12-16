import React, { useEffect, useState } from "react";
import { Globe, Landmark } from "lucide-react";
import { CandlestickChart } from "../../components/CandlestickChart";
import { EChartBox } from "../../components/EChartBox";
import { apiRequest } from "../../lib/api";
import { fmtCurrency, fmtNumber, fmtPercent, gainColorClass } from "../../lib/format";

interface Props {
  dark: boolean;
  onSelectCompany: (symbol: string) => void;
}

export const MarketPage: React.FC<Props> = ({ dark, onSelectCompany }) => {
  const [overview, setOverview] = useState<any>(null);
  const [chartSymbol, setChartSymbol] = useState("SPY");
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
    apiRequest<any>(`/api/v1/market/bars/${encodeURIComponent(chartSymbol)}?limit=320`)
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
    grid: { left: 48, right: 20, top: 24, bottom: 32 },
    xAxis: {
      type: "category" as const,
      data: (macroSeries?.observations || []).map((o: any) => o.date),
    },
    yAxis: { type: "value" as const, scale: true },
    series: [
      {
        name: macroSeries?.series_id || macroId,
        type: "line" as const,
        showSymbol: false,
        smooth: true,
        lineStyle: { width: 2, color: "#38bdf8" },
        areaStyle: { color: "rgba(56,189,248,0.12)" },
        data: (macroSeries?.observations || []).map((o: any) => o.value),
      },
    ],
  };

  return (
    <div className="space-y-6 p-5">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 dark:border-slate-800 pb-4">
        <div>
          <h1 className="text-xl font-semibold">Market Intelligence &amp; Macro Regime</h1>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            UTC stored · Displayed in America/New_York · Explicit source, currency, adjustment &amp; vintage attribution
          </p>
        </div>
        {error && <span className="text-xs text-rose-400">{error}</span>}
      </div>

      {/* Benchmark ETFs */}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {(overview?.benchmarks || []).map((b: any) => (
          <button
            key={b.symbol}
            onClick={() => setChartSymbol(b.symbol)}
            className={`rounded-lg border p-3.5 text-left transition ${
              chartSymbol === b.symbol
                ? "border-sky-500 bg-sky-500/5"
                : "border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 hover:border-sky-500/50"
            }`}
          >
            <div className="flex items-center justify-between">
              <span className="font-mono text-sm font-bold">{b.symbol}</span>
              <span className="rounded bg-slate-100 dark:bg-slate-800 px-1.5 py-0.5 font-mono text-[10px] text-slate-400">
                {b.delay_status}
              </span>
            </div>
            <div className="line-clamp-1 text-xs text-slate-400">{b.name}</div>
            <div className="mt-2 flex items-baseline justify-between">
              <span className="font-mono text-lg font-semibold">
                {b.close !== null ? fmtCurrency(b.close, b.currency) : "N/A"}
              </span>
              <span className={`font-mono text-xs ${gainColorClass(b.change_1d)}`}>
                1D: {fmtPercent(b.change_1d)}
              </span>
            </div>
            <div className="mt-1 flex justify-between font-mono text-[10px] text-slate-400">
              <span>20D: {fmtPercent(b.change_20d)}</span>
              <span>{b.trade_date || "Not ingested"}</span>
            </div>
          </button>
        ))}
      </div>

      {/* Interactive Lightweight Chart */}
      <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 p-4">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Globe className="h-4 w-4 text-sky-500" />
            <span className="font-mono text-sm font-bold">{barsPayload?.symbol || chartSymbol}</span>
            <span className="text-xs text-slate-400">{barsPayload?.company_name}</span>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {["SPY", "QQQ", "MSFT", "AAPL", "NVDA", "AMZN", "GOOGL", "META"].map((sym) => (
              <button
                key={sym}
                onClick={() => setChartSymbol(sym)}
                className={`rounded px-2 py-1 font-mono text-xs ${
                  chartSymbol === sym
                    ? "bg-sky-600 text-white"
                    : "bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300"
                }`}
              >
                {sym}
              </button>
            ))}
            <button
              onClick={() => onSelectCompany(chartSymbol)}
              className="rounded border border-sky-500/50 px-2.5 py-1 text-xs text-sky-500 hover:bg-sky-500/10"
            >
              Deep Dive →
            </button>
          </div>
        </div>

        <div className="mb-2 flex flex-wrap gap-4 font-mono text-[11px] text-slate-400">
          <span>Source: {barsPayload?.source_name || "N/A"}</span>
          <span>Adjustment: {barsPayload?.adjustment_method || "N/A"}</span>
          <span>Session: {barsPayload?.session_type || "REGULAR"}</span>
          <span>Delay: {barsPayload?.delay_status || "N/A"}</span>
          <span>As-of: {barsPayload?.last_trade_date || "N/A"}</span>
        </div>

        <CandlestickChart bars={barsPayload?.bars || []} dark={dark} height={360} />
      </div>

      {/* FRED / ALFRED Macro Dashboard */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <div className="space-y-2 lg:col-span-5">
          <h2 className="flex items-center gap-2 text-sm font-semibold">
            <Landmark className="h-4 w-4 text-amber-400" /> FRED / ALFRED Macro Indicators
          </h2>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            {(overview?.macro_indicators || []).map((m: any) => (
              <button
                key={m.series_id}
                onClick={() => setMacroId(m.series_id)}
                className={`rounded border p-2.5 text-left ${
                  macroId === m.series_id
                    ? "border-amber-400 bg-amber-500/10"
                    : "border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60"
                }`}
              >
                <div className="flex items-center justify-between font-mono text-xs font-bold">
                  <span>{m.series_id}</span>
                  <span className="text-[10px] font-normal text-slate-400">{m.frequency || "N/A"}</span>
                </div>
                <div className="line-clamp-1 text-[11px] text-slate-400">{m.title}</div>
                <div className="mt-1.5 font-mono text-sm font-semibold">
                  {m.latest_value !== null ? fmtNumber(m.latest_value, 2) : "N/A"}{" "}
                  <span className="text-[10px] font-normal text-slate-400">{m.unit}</span>
                </div>
                <div className="mt-0.5 font-mono text-[10px] text-slate-500">
                  Obs: {m.observation_date || "N/A"} · Vintage: {m.vintage_date || "N/A"}
                </div>
              </button>
            ))}
          </div>
        </div>

        <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 p-4 lg:col-span-7">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
            <div>
              <div className="text-sm font-semibold">
                {macroSeries?.title || macroId} (<span className="font-mono">{macroId}</span>)
              </div>
              <div className="text-[11px] text-slate-400">
                Unit: {macroSeries?.unit || "N/A"} · Point-in-Time Vintage Filter prevents macro revision look-ahead
              </div>
            </div>
            <div className="flex items-center gap-1.5 text-xs">
              <span className="text-slate-400">PIT As-of:</span>
              <input
                type="date"
                value={vintageCutoff}
                onChange={(e) => setVintageCutoff(e.target.value)}
                className="rounded border border-slate-300 dark:border-slate-700 bg-transparent px-2 py-1 font-mono text-xs"
              />
            </div>
          </div>
          <EChartBox option={macroOption} height={310} dark={dark} />
        </div>
      </div>
    </div>
  );
};
