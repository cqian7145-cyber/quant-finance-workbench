import React, { useEffect, useMemo, useRef, useState } from "react";
import { ColorType, CrosshairMode, createChart, IChartApi } from "lightweight-charts";
import { Activity } from "lucide-react";

export interface OhlcBarPoint {
  time: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume?: number;
  sma_20?: number | null;
  sma_60?: number | null;
}

interface Props {
  bars: OhlcBarPoint[];
  dark: boolean;
  height?: number;
  showSma?: boolean;
}

type RangeKey = "3M" | "6M" | "1Y" | "ALL";
const RANGE_BARS: Record<RangeKey, number> = {
  "3M": 65,
  "6M": 130,
  "1Y": 252,
  ALL: 99999,
};

export const CandlestickChart: React.FC<Props> = ({
  bars,
  dark,
  height = 380,
  showSma: initialShowSma = true,
}) => {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const [range, setRange] = useState<RangeKey>("1Y");
  const [smaEnabled, setSmaEnabled] = useState(initialShowSma);
  const [hoveredBar, setHoveredBar] = useState<OhlcBarPoint | null>(null);

  const visibleBars = useMemo(() => {
    const count = RANGE_BARS[range];
    return bars.length > count ? bars.slice(bars.length - count) : bars;
  }, [bars, range]);

  const activeHud = hoveredBar || (visibleBars.length > 0 ? visibleBars[visibleBars.length - 1] : null);

  useEffect(() => {
    const el = containerRef.current;
    if (!el || visibleBars.length === 0) return;

    const barLookup = new Map<string, OhlcBarPoint>();
    visibleBars.forEach((b) => barLookup.set(b.time, b));

    const chart = createChart(el, {
      width: el.clientWidth || 720,
      height,
      crosshair: {
        mode: CrosshairMode.Normal,
        vertLine: {
          color: dark ? "rgba(56, 189, 248, 0.35)" : "rgba(14, 165, 233, 0.4)",
          labelBackgroundColor: dark ? "#0284c7" : "#0369a1",
        },
        horzLine: {
          color: dark ? "rgba(56, 189, 248, 0.35)" : "rgba(14, 165, 233, 0.4)",
          labelBackgroundColor: dark ? "#0284c7" : "#0369a1",
        },
      },
      layout: {
        background: { type: ColorType.Solid, color: dark ? "#070b13" : "#ffffff" },
        textColor: dark ? "#94a3b8" : "#475569",
        fontFamily: "'JetBrains Mono', monospace",
        fontSize: 11,
      },
      grid: {
        vertLines: { color: dark ? "rgba(148,163,184,0.055)" : "rgba(15,23,42,0.05)" },
        horzLines: { color: dark ? "rgba(148,163,184,0.055)" : "rgba(15,23,42,0.05)" },
      },
      rightPriceScale: {
        borderColor: dark ? "rgba(148,163,184,0.14)" : "#e2e8f0",
      },
      timeScale: {
        borderColor: dark ? "rgba(148,163,184,0.14)" : "#e2e8f0",
        timeVisible: false,
      },
    });
    chartRef.current = chart;

    const candleSeries = chart.addCandlestickSeries({
      upColor: "#10b981",
      downColor: "#f43f5e",
      borderUpColor: "#34d399",
      borderDownColor: "#fb7185",
      wickUpColor: "#10b981",
      wickDownColor: "#f43f5e",
    });
    candleSeries.setData(
      visibleBars.map((b) => ({
        time: b.time,
        open: b.open,
        high: b.high,
        low: b.low,
        close: b.close,
      }))
    );

    if (smaEnabled) {
      const sma20 = visibleBars
        .filter((b) => b.sma_20 !== null && b.sma_20 !== undefined)
        .map((b) => ({ time: b.time, value: Number(b.sma_20) }));
      if (sma20.length > 0) {
        const s20 = chart.addLineSeries({
          color: "#38bdf8",
          lineWidth: 2,
          priceLineVisible: false,
          lastValueVisible: false,
        });
        s20.setData(sma20);
      }

      const sma60 = visibleBars
        .filter((b) => b.sma_60 !== null && b.sma_60 !== undefined)
        .map((b) => ({ time: b.time, value: Number(b.sma_60) }));
      if (sma60.length > 0) {
        const s60 = chart.addLineSeries({
          color: "#f59e0b",
          lineWidth: 2,
          priceLineVisible: false,
          lastValueVisible: false,
        });
        s60.setData(sma60);
      }
    }

    const volSeries = chart.addHistogramSeries({
      priceFormat: { type: "volume" },
      priceScaleId: "",
    });
    volSeries.priceScale().applyOptions({
      scaleMargins: { top: 0.83, bottom: 0 },
    });
    volSeries.setData(
      visibleBars.map((b) => ({
        time: b.time,
        value: b.volume || 0,
        color: b.close >= b.open ? "rgba(16,185,129,0.25)" : "rgba(244,63,94,0.25)",
      }))
    );

    chart.subscribeCrosshairMove((param) => {
      if (!param.time) {
        setHoveredBar(null);
        return;
      }
      const key = String(param.time);
      const found = barLookup.get(key);
      if (found) setHoveredBar(found);
    });

    chart.timeScale().fitContent();

    const handleResize = () => {
      if (containerRef.current) {
        chart.applyOptions({ width: containerRef.current.clientWidth });
      }
    };
    window.addEventListener("resize", handleResize);
    return () => {
      window.removeEventListener("resize", handleResize);
      chart.remove();
      chartRef.current = null;
    };
  }, [visibleBars, dark, height, smaEnabled]);

  if (bars.length === 0) {
    return (
      <div className="flex h-64 flex-col items-center justify-center gap-2 rounded-xl border border-dashed border-border bg-muted/20 text-xs text-muted-foreground">
        <Activity className="h-5 w-5 text-sky-400/60" />
        <span>No daily OHLCV bars ingested for this symbol yet. Trigger Market Bars ingestion in Data &amp; Knowledge.</span>
      </div>
    );
  }

  const isUp = activeHud ? activeHud.close >= activeHud.open : true;

  return (
    <div className="space-y-2">
      {/* Top HUD & Timeframe Controls */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border/70 bg-muted/40 px-3 py-1.5">
        {activeHud ? (
          <div className="flex flex-wrap items-center gap-3 font-mono text-[11px]">
            <span className="text-muted-foreground">{activeHud.time}</span>
            <span>
              <span className="text-muted-foreground">O </span>
              <strong>{activeHud.open.toFixed(2)}</strong>
            </span>
            <span>
              <span className="text-muted-foreground">H </span>
              <strong>{activeHud.high.toFixed(2)}</strong>
            </span>
            <span>
              <span className="text-muted-foreground">L </span>
              <strong>{activeHud.low.toFixed(2)}</strong>
            </span>
            <span>
              <span className="text-muted-foreground">C </span>
              <strong className={isUp ? "text-emerald-400" : "text-rose-400"}>
                {activeHud.close.toFixed(2)}
              </strong>
            </span>
            {activeHud.volume !== undefined && (
              <span className="text-muted-foreground">
                Vol {(activeHud.volume / 1e6).toFixed(2)}M
              </span>
            )}
            {smaEnabled && activeHud.sma_20 && (
              <span className="text-sky-400">SMA20 {Number(activeHud.sma_20).toFixed(2)}</span>
            )}
            {smaEnabled && activeHud.sma_60 && (
              <span className="text-amber-400">SMA60 {Number(activeHud.sma_60).toFixed(2)}</span>
            )}
          </div>
        ) : (
          <span />
        )}

        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => setSmaEnabled(!smaEnabled)}
            className={`rounded-md border px-2 py-0.5 font-mono text-[10.5px] transition ${
              smaEnabled
                ? "border-sky-500/40 bg-sky-500/15 text-sky-400"
                : "border-border text-muted-foreground"
            }`}
          >
            SMA 20/60
          </button>
          <div className="inline-flex rounded-md border border-border bg-background/70 p-0.5 font-mono text-[10.5px]">
            {(["3M", "6M", "1Y", "ALL"] as RangeKey[]).map((rk) => (
              <button
                key={rk}
                type="button"
                onClick={() => setRange(rk)}
                className={`rounded px-2 py-0.5 transition ${
                  range === rk
                    ? "bg-sky-500/20 font-semibold text-sky-400"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                {rk}
              </button>
            ))}
          </div>
        </div>
      </div>

      <div
        ref={containerRef}
        className="w-full overflow-hidden rounded-xl border border-border/80 shadow-inner"
      />

      <div className="flex items-center justify-between px-1 text-[11px] text-muted-foreground">
        <span>Crosshair HUD · Daily OHLCV + Volume Histogram</span>
        <a
          href="https://www.tradingview.com/"
          target="_blank"
          rel="noreferrer"
          className="underline decoration-border hover:text-sky-400"
        >
          Charting library by TradingView Lightweight Charts
        </a>
      </div>
    </div>
  );
};
