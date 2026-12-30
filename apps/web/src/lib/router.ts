import type { ModuleId } from "./types";

const VALID_MODULES: Set<string> = new Set([
  "dashboard",
  "market",
  "company",
  "screener",
  "factor-lab",
  "model-lab",
  "backtest",
  "portfolio",
  "ai-research",
  "data-center",
]);

export interface WorkstationUrlState {
  module: ModuleId;
  symbol: string;
  reportId: string | null;
  tab: string | null;
  pit: string | null;
}

export function readUrlState(): WorkstationUrlState {
  if (typeof window === "undefined") {
    return { module: "dashboard", symbol: "MSFT", reportId: null, tab: null, pit: null };
  }
  const params = new URLSearchParams(window.location.search);
  const rawMod = params.get("module") || "dashboard";
  const module = (VALID_MODULES.has(rawMod) ? rawMod : "dashboard") as ModuleId;
  const symbol = (params.get("symbol") || "MSFT").trim().toUpperCase() || "MSFT";
  const reportId = params.get("report") || null;
  const tab = params.get("tab") || null;
  const pit = params.get("pit") || null;
  return { module, symbol, reportId, tab, pit };
}

export function writeUrlState(
  patch: Partial<WorkstationUrlState>,
  replace: boolean = false
): void {
  if (typeof window === "undefined" || !window.history?.pushState) return;
  const current = readUrlState();
  const next: WorkstationUrlState = { ...current, ...patch };
  const params = new URLSearchParams(window.location.search);

  params.set("module", next.module);
  params.set("symbol", next.symbol);
  if (next.reportId) params.set("report", next.reportId);
  else params.delete("report");

  if (next.tab) params.set("tab", next.tab);
  else params.delete("tab");

  if (next.pit) params.set("pit", next.pit);
  else params.delete("pit");

  const nextUrl = `${window.location.pathname}?${params.toString()}`;
  if (nextUrl === `${window.location.pathname}${window.location.search}`) return;
  if (replace) {
    window.history.replaceState(null, "", nextUrl);
  } else {
    window.history.pushState(null, "", nextUrl);
  }
}
