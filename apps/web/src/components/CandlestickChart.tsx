import React, { useEffect, useRef } from "react";
import { ColorType, createChart, IChartApi } from "lightweight-charts";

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

export const CandlestickChart: React.FC<Props> = ({ bars, dark, height = 380, showSma = true }) => {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<IChartApi | null>(null);

  useEffect(() => {
    const el = containerRef.current;
    if (!el || bars.length === 0) return;

    const chart = createChart(el, {
      width: el.clientWidth || 720,
      height,
      layout: {
        background: { type: ColorType.Solid, color: dark ? "#090d16" : "#ffffff" },
        textColor: dark ? "#94a3b8" : "#334155",
      },
      grid: {
        vertLines: { color: dark ? "rgba(148,163,184,0.08)" : "rgba(15,23,42,0.06)" },
        horzLines: { color: dark ? "rgba(148,163,184,0.08)" : "rgba(15,23,42,0.06)" },
      },
      rightPriceScale: {
        borderColor: dark ? "#1e293b" : "#cbd5e1",
      },
      timeScale: {
        borderColor: dark ? "#1e293b" : "#cbd5e1",
      },
    });
    chartRef.current = chart;

    const candleSeries = chart.addCandlestickSeries({
      upColor: "#10b981",
      downColor: "#f43f5e",
      borderUpColor: "#10b981",
      borderDownColor: "#f43f5e",
      wickUpColor: "#10b981",
      wickDownColor: "#f43f5e",
    });
    candleSeries.setData(
      bars.map((b) => ({
        time: b.time,
        open: b.open,
        high: b.high,
        low: b.low,
        close: b.close,
      }))
    );

    if (showSma) {
      const sma20 = bars
        .filter((b) => b.sma_20 !== null && b.sma_20 !== undefined)
        .map((b) => ({ time: b.time, value: Number(b.sma_20) }));
      if (sma20.length > 0) {
        const s20 = chart.addLineSeries({ color: "#38bdf8", lineWidth: 2, title: "SMA 20" });
        s20.setData(sma20);
      }

      const sma60 = bars
        .filter((b) => b.sma_60 !== null && b.sma_60 !== undefined)
        .map((b) => ({ time: b.time, value: Number(b.sma_60) }));
      if (sma60.length > 0) {
        const s60 = chart.addLineSeries({ color: "#f59e0b", lineWidth: 2, title: "SMA 60" });
        s60.setData(sma60);
      }
    }

    const volSeries = chart.addHistogramSeries({
      priceFormat: { type: "volume" },
      priceScaleId: "",
    });
    volSeries.priceScale().applyOptions({
      scaleMargins: { top: 0.82, bottom: 0 },
    });
    volSeries.setData(
      bars.map((b) => ({
        time: b.time,
        value: b.volume || 0,
        color: b.close >= b.open ? "rgba(16,185,129,0.28)" : "rgba(244,63,94,0.28)",
      }))
    );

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
  }, [bars, dark, height, showSma]);

  if (bars.length === 0) {
    return (
      <div className="flex h-64 items-center justify-center rounded border border-dashed border-slate-300 dark:border-slate-800 text-sm text-slate-500">
        No daily OHLCV bars ingested for this symbol yet. Trigger Market Bars ingestion in Data &amp; Knowledge.
      </div>
    );
  }

  return (
    <div className="space-y-1.5">
      <div ref={containerRef} className="w-full overflow-hidden rounded border border-slate-200 dark:border-slate-800" />
      <div className="flex items-center justify-between text-[11px] text-slate-500 dark:text-slate-400">
        <span>Overlay: Candlestick OHLC · SMA 20 (Sky) · SMA 60 (Amber) · Volume</span>
        <a
          href="https://www.tradingview.com/"
          target="_blank"
          rel="noreferrer"
          className="underline hover:text-sky-500"
        >
          Charting library by TradingView Lightweight Charts
        </a>
      </div>
    </div>
  );
};
