import React, { useEffect, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { Bookmark, ExternalLink, FileText, RefreshCw, Sparkles } from "lucide-react";
import { CandlestickChart } from "../../components/CandlestickChart";
import { EChartBox } from "../../components/EChartBox";
import { AnimatedTabs } from "../../components/ui/AnimatedTabs";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardContent, CardHeader, CardTitle } from "../../components/ui/Card";
import { Input, Textarea } from "../../components/ui/Input";
import { PageTransition, Skeleton } from "../../components/ui/PageTransition";
import { StatCard } from "../../components/ui/StatCard";
import { apiRequest } from "../../lib/api";
import { fmtCurrency, fmtNumber, fmtPercent, gainColorClass } from "../../lib/format";
import { readUrlState, writeUrlState } from "../../lib/router";
import type {
  CompanyFinancialsResponse,
  CompanyOverviewResponse,
  FilingSectionItem,
} from "../../lib/types";

interface Props {
  symbol: string;
  dark: boolean;
  onSelectSymbol: (sym: string) => void;
  onOpenReport: (reportId: string) => void;
}

const SUBTABS = [
  { id: "overview", label: "Overview" },
  { id: "financials", label: "Financials (XBRL)" },
  { id: "valuation", label: "Valuation & DCF" },
  { id: "quality", label: "Growth & Quality" },
  { id: "filings", label: "SEC Filings & 10-K Text" },
  { id: "technical", label: "Technical" },
  { id: "ai", label: "AI Research" },
  { id: "notes", label: "Notes" },
] as const;

type SubTabId = (typeof SUBTABS)[number]["id"];
const VALID_SUBTABS = new Set<string>(SUBTABS.map((t) => t.id));

export const CompanyPage: React.FC<Props> = ({ symbol, dark, onOpenReport }) => {
  const initUrl = readUrlState();
  const [tab, setTabState] = useState<SubTabId>(
    (initUrl.tab && VALID_SUBTABS.has(initUrl.tab) ? initUrl.tab : "overview") as SubTabId
  );
  const [company, setCompany] = useState<CompanyOverviewResponse | null>(null);
  const [financials, setFinancials] = useState<CompanyFinancialsResponse | null>(null);
  const [filings, setFilings] = useState<any>(null);
  const [sections, setSections] = useState<FilingSectionItem[]>([]);
  const [barsData, setBarsData] = useState<any>(null);
  const [pitCutoff, setPitCutoffState] = useState(initUrl.pit || "");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [dcfGrowth, setDcfGrowth] = useState(11);
  const [dcfWacc, setDcfWacc] = useState(9.0);
  const [dcfTerminal, setDcfTerminal] = useState(3.0);

  const [noteTitle, setNoteTitle] = useState("");
  const [noteBody, setNoteBody] = useState("");
  const [busyAction, setBusyAction] = useState<string | null>(null);

  const setTab = (nextTab: SubTabId) => {
    setTabState(nextTab);
    writeUrlState({ tab: nextTab }, true);
  };

  const setPitCutoff = (nextPit: string) => {
    setPitCutoffState(nextPit);
    writeUrlState({ pit: nextPit || null }, true);
  };

  const loadAll = async () => {
    setLoading(true);
    setError(null);
    try {
      const pitParam = pitCutoff ? `?as_of_date=${encodeURIComponent(pitCutoff)}` : "";
      const [comp, fin, fil, secText, brs] = await Promise.all([
        apiRequest<CompanyOverviewResponse>(`/api/v1/companies/${encodeURIComponent(symbol)}`),
        apiRequest<CompanyFinancialsResponse>(`/api/v1/companies/${encodeURIComponent(symbol)}/financials${pitParam}`),
        apiRequest<any>(`/api/v1/companies/${encodeURIComponent(symbol)}/filings`),
        apiRequest<{ sections?: FilingSectionItem[] }>(
          `/api/v1/companies/${encodeURIComponent(symbol)}/sections${pitParam}`
        ).catch(() => ({ sections: [] })),
        apiRequest<any>(`/api/v1/market/bars/${encodeURIComponent(symbol)}?limit=400`),
      ]);
      setCompany(comp);
      setFinancials(fin);
      setFilings(fil);
      setSections(secText.sections || []);
      setBarsData(brs);
    } catch (e: any) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadAll();
  }, [symbol, pitCutoff]);

  const handleIngestCompany = async () => {
    setBusyAction("Ingesting SEC EDGAR, 10-K Text & Daily Bars...");
    try {
      await apiRequest("/api/v1/data/ingestions", {
        method: "POST",
        body: JSON.stringify({
          source: "all",
          symbols: [symbol],
          macro_series: ["DFF", "DGS10"],
          build_dataset_name: null,
        }),
      });
      await loadAll();
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusyAction(null);
    }
  };

  const toggleWatchlist = async () => {
    if (!company) return;
    if (company.in_watchlist) {
      await apiRequest(`/api/v1/watchlist/${encodeURIComponent(company.canonical_symbol)}`, {
        method: "DELETE",
      });
    } else {
      await apiRequest("/api/v1/watchlist", {
        method: "POST",
        body: JSON.stringify({ symbol: company.canonical_symbol, thesis_tag: company.sector }),
      });
    }
    await loadAll();
  };

  const runCompanyAiBrief = async () => {
    setBusyAction("Orchestrating Read-Only AI Evidence Brief...");
    try {
      const res = await apiRequest<any>("/api/v1/research/runs", {
        method: "POST",
        body: JSON.stringify({
          symbol,
          question: `Evaluate ${symbol}'s SEC TTM financial trajectory, cash flow quality, 10-K risk factors, valuation, and key downside risks.`,
          as_of_date: pitCutoff || null,
          workflow_engine: "research_director",
        }),
      });
      await loadAll();
      if (res?.report?.report_id) {
        onOpenReport(res.report.report_id);
      }
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusyAction(null);
    }
  };

  const submitNote = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!noteTitle.trim() || !noteBody.trim()) return;
    await apiRequest(`/api/v1/companies/${encodeURIComponent(symbol)}/notes`, {
      method: "POST",
      body: JSON.stringify({ title: noteTitle, markdown_body: noteBody, tags: ["company-note"] }),
    });
    setNoteTitle("");
    setNoteBody("");
    await loadAll();
  };

  const snap = company?.snapshot_metrics;
  const stmts = financials?.statements || {};
  const ttmSummary = financials?.ttm_summary;

  // Strictly use PIT TTM Free Cash Flow (4Q TTM or 12M FY, NEVER a raw 3-month single quarter!)
  const baseFcf = ttmSummary?.ttm_free_cash_flow ?? snap?.ttm_free_cash_flow ?? null;
  const fcfBasis = ttmSummary?.ttm_basis ?? snap?.ttm_flow_basis ?? "TTM";
  const cashEq = snap?.cash_and_equivalents ?? 0;
  const totalDebt = snap?.total_debt ?? 0;
  const dilutedShares = snap?.shares_diluted_aligned ?? null;
  const latestPx = snap?.latest_close ?? null;

  let impliedEv: number | null = null;
  let impliedEquityVal: number | null = null;
  let impliedPerShare: number | null = null;
  let marginOfSafety: number | null = null;

  if (baseFcf !== null && baseFcf > 0 && dcfWacc > dcfTerminal + 0.5) {
    const g = dcfGrowth / 100;
    const w = dcfWacc / 100;
    const tg = dcfTerminal / 100;
    let pv = 0;
    let f = baseFcf;
    for (let yr = 1; yr <= 5; yr++) {
      f *= 1 + g;
      pv += f / Math.pow(1 + w, yr);
    }
    const termVal = (f * (1 + tg)) / (w - tg);
    impliedEv = pv + termVal / Math.pow(1 + w, 5);
    impliedEquityVal = impliedEv + cashEq - totalDebt;
    if (dilutedShares && dilutedShares > 0 && impliedEquityVal > 0) {
      impliedPerShare = impliedEquityVal / dilutedShares;
      if (latestPx && latestPx > 0) {
        marginOfSafety = impliedPerShare / latestPx - 1.0;
      }
    }
  }

  const rsiOption = {
    tooltip: { trigger: "axis" as const },
    grid: { left: 45, right: 20, top: 20, bottom: 26 },
    xAxis: { type: "category" as const, data: (barsData?.bars || []).map((b: any) => b.time) },
    yAxis: {
      type: "value" as const,
      min: 0,
      max: 100,
      splitLine: { lineStyle: { color: "rgba(148,163,184,0.08)", type: "dashed" as const } },
    },
    series: [
      {
        name: "RSI (14)",
        type: "line" as const,
        showSymbol: false,
        data: (barsData?.bars || []).map((b: any) => b.rsi_14),
        lineStyle: { color: "#a855f7", width: 2 },
        areaStyle: { color: "rgba(168,85,247,0.1)" },
      },
    ],
  };

  return (
    <PageTransition>
      {/* Elevated Company Hero Card */}
      <Card className="p-5">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="space-y-1.5">
            <div className="flex flex-wrap items-center gap-2.5">
              <span className="rounded-lg border border-sky-400/35 bg-sky-500/15 px-3 py-1 font-mono text-xl font-bold text-sky-400 shadow-glow-cyan">
                {company?.canonical_symbol || symbol}
              </span>
              <h1 className="text-xl font-semibold tracking-tight">{company?.company_name}</h1>
              <Badge variant="secondary">{company?.exchange_code}</Badge>
              <Badge variant="outline">CIK {company?.cik || "N/A"}</Badge>
            </div>
            <div className="flex flex-wrap items-center gap-3 text-xs text-muted-foreground">
              <span>
                Security UUID: <code className="font-mono text-foreground/80">{company?.security_id?.slice(0, 13)}…</code>
              </span>
              <span>·</span>
              <span>Sector: <strong className="text-foreground/90">{company?.sector || "N/A"}</strong></span>
              <span>·</span>
              <span>Industry: <strong className="text-foreground/90">{company?.industry || "N/A"}</strong></span>
              <span>·</span>
              <span>
                Latest Close:{" "}
                <strong className="font-mono text-sm text-sky-400">{fmtCurrency(snap?.latest_close)}</strong>{" "}
                <span className="font-mono text-[11px]">({snap?.latest_date || "Not ingested"})</span>
              </span>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant={company?.in_watchlist ? "secondary" : "outline"}
              size="sm"
              onClick={toggleWatchlist}
              className={company?.in_watchlist ? "border-amber-500/50 text-amber-400" : ""}
            >
              <Bookmark className="h-3.5 w-3.5" />
              {company?.in_watchlist ? "Watchlisted" : "Watchlist"}
            </Button>
            <Button
              variant="emerald"
              size="sm"
              onClick={handleIngestCompany}
              loading={busyAction?.startsWith("Ingesting")}
              disabled={!!busyAction}
            >
              <RefreshCw className="h-3.5 w-3.5" /> Sync SEC &amp; Bars
            </Button>
            <Button
              variant="primary"
              size="sm"
              onClick={runCompanyAiBrief}
              loading={busyAction?.startsWith("Orchestrating")}
              disabled={!!busyAction}
            >
              <Sparkles className="h-3.5 w-3.5" /> Generate AI Brief
            </Button>
          </div>
        </div>

        {/* Animated 8-Tab Switcher */}
        <div className="mt-4 pt-3 border-t border-border/60 overflow-x-auto">
          <AnimatedTabs
            layoutId="company-dossier-subtabs"
            activeTab={tab}
            onChange={(t) => setTab(t as SubTabId)}
            tabs={SUBTABS}
          />
        </div>
      </Card>

      {error && (
        <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-400">
          {error}
        </div>
      )}

      {loading && !company ? (
        <div className="space-y-3">
          <Skeleton className="h-24 w-full" />
          <Skeleton className="h-80 w-full" />
        </div>
      ) : (
        <AnimatePresence mode="wait">
          <motion.div
            key={tab}
            initial={{ opacity: 0, y: 6 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -4 }}
            transition={{ duration: 0.18 }}
            className="space-y-4"
          >
            {tab === "overview" && (
              <>
                <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
                  <StatCard label="Market Cap (Aligned)" value={fmtCurrency(snap?.market_cap)} />
                  <StatCard label="PE (PIT TTM)" value={fmtNumber(snap?.pe_ratio, 2, "x")} />
                  <StatCard label="PB (PIT)" value={fmtNumber(snap?.pb_ratio, 2, "x")} />
                  <StatCard label="ROE (PIT TTM)" value={fmtPercent(snap?.roe, 2, false)} accent="emerald" />
                  <StatCard label="Rev Growth YoY" value={fmtPercent(snap?.revenue_growth_yoy)} accent="purple" />
                  <StatCard label="20D Volatility" value={fmtPercent(snap?.volatility_20d, 2, false)} accent="amber" />
                </div>

                {company?.symbol_history && company.symbol_history.length > 1 && (
                  <div className="rounded-xl border border-amber-500/35 bg-amber-500/10 px-4 py-2.5 text-xs text-amber-300">
                    <strong>Historical Ticker Lineage (Point-in-Time Identity):</strong>{" "}
                    {company.symbol_history
                      .map((h) => `${h.symbol} (${h.valid_from} → ${h.valid_to || "present"})`)
                      .join(" · ")}
                  </div>
                )}

                <Card className="p-4">
                  <CandlestickChart bars={barsData?.bars || []} dark={dark} height={350} />
                </Card>
              </>
            )}

            {tab === "financials" && (
              <div className="space-y-4">
                <Card className="flex flex-wrap items-center justify-between gap-3 p-4 text-xs">
                  <div>
                    <strong>SEC EDGAR XBRL Point-in-Time &amp; Duration-Separated Ledger</strong> — Strictly separates{" "}
                    <Badge variant="cyan">Q_SINGLE / YTD / FY_12M</Badge> and{" "}
                    <Badge variant="amber">period_end</Badge> from public market disclosure{" "}
                    <Badge variant="emerald">available_at</Badge>.
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="text-muted-foreground whitespace-nowrap">PIT As-of Cutoff:</span>
                    <Input
                      type="date"
                      value={pitCutoff}
                      onChange={(e) => setPitCutoff(e.target.value)}
                      className="w-38 font-mono"
                    />
                  </div>
                </Card>

                {(["INCOME_STATEMENT", "BALANCE_SHEET", "CASH_FLOW"] as const).map((stype) => (
                  <Card key={stype}>
                    <CardHeader>
                      <CardTitle className="font-mono text-xs uppercase tracking-widest text-sky-400">
                        {stype.replace("_", " ")}
                      </CardTitle>
                    </CardHeader>
                    <CardContent>
                      {(stmts[stype] || []).length === 0 ? (
                        <div className="py-4 text-xs text-muted-foreground">
                          No ingested XBRL facts for this statement. Click &quot;Sync SEC &amp; Bars&quot; above to pull from SEC EDGAR.
                        </div>
                      ) : (
                        <div className="max-h-72 overflow-auto">
                          <table className="aquila-table font-mono">
                            <thead>
                              <tr>
                                <th>Metric / XBRL Concept</th>
                                <th>Duration</th>
                                <th>Form</th>
                                <th>Period End</th>
                                <th>Available At (PIT)</th>
                                <th className="text-right">Value</th>
                                <th className="text-right">Filing</th>
                              </tr>
                            </thead>
                            <tbody>
                              {(stmts[stype] || []).slice(0, 28).map((f) => (
                                <tr key={f.fact_id}>
                                  <td>
                                    <span className="font-semibold text-foreground">{f.canonical_metric}</span>{" "}
                                    <span className="text-[10px] text-muted-foreground">({f.concept})</span>
                                  </td>
                                  <td>
                                    <Badge variant="cyan">{f.period_kind || "INSTANT"}</Badge>
                                  </td>
                                  <td>
                                    <Badge variant="outline">{f.form || "—"}</Badge>
                                  </td>
                                  <td className="text-amber-400">{f.period_end}</td>
                                  <td className="text-emerald-400">{f.available_at?.slice(0, 10)}</td>
                                  <td className="text-right font-semibold">
                                    {f.unit === "USD" ? fmtCurrency(f.value) : fmtNumber(f.value, 2)}
                                  </td>
                                  <td className="text-right">
                                    <a
                                      href={f.source_url}
                                      target="_blank"
                                      rel="noreferrer"
                                      className="inline-flex items-center gap-0.5 text-sky-400 hover:underline"
                                    >
                                      XBRL <ExternalLink className="h-3 w-3" />
                                    </a>
                                  </td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      )}
                    </CardContent>
                  </Card>
                ))}
              </div>
            )}

            {tab === "valuation" && (
              <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
                <Card>
                  <CardHeader>
                    <CardTitle>Split-Aligned Multiples &amp; Balance Sheet Bridge</CardTitle>
                  </CardHeader>
                  <CardContent className="space-y-3 text-xs">
                    <div className="space-y-2">
                      {[
                        ["Market Capitalization (Split-Aligned)", fmtCurrency(snap?.market_cap)],
                        ["PIT TTM Free Cash Flow (" + (fcfBasis || "TTM") + ")", fmtCurrency(baseFcf)],
                        ["Cash & Cash Equivalents", fmtCurrency(snap?.cash_and_equivalents)],
                        ["Total Long-Term Debt", fmtCurrency(snap?.total_debt)],
                        ["Split-Aligned Diluted Shares", fmtNumber(dilutedShares, 0)],
                        ["Price / Earnings (PIT TTM)", fmtNumber(snap?.pe_ratio, 2, "x")],
                        ["Price / Book (PIT Stockholders' Equity)", fmtNumber(snap?.pb_ratio, 2, "x")],
                      ].map(([k, v]) => (
                        <div key={k} className="flex justify-between border-b border-border/50 pb-2">
                          <span className="text-muted-foreground">{k}</span>
                          <span className="font-mono font-bold">{v}</span>
                        </div>
                      ))}
                    </div>
                    <div className="rounded-xl border border-border/60 bg-muted/40 p-3 text-[11px] text-muted-foreground space-y-1.5">
                      {Object.entries(company?.metric_definitions || {}).map(([k, v]) => (
                        <div key={k}>
                          <code className="font-mono text-sky-400">{k}</code>: {v}
                        </div>
                      ))}
                    </div>
                  </CardContent>
                </Card>

                <Card>
                  <CardHeader>
                    <CardTitle>
                      <span>5-Year TTM DCF &amp; Per-Share Intrinsic Value Bridge</span>
                      <Badge variant="purple">HYPOTHESIS</Badge>
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="space-y-4 text-xs">
                    <p className="text-muted-foreground">
                      Strictly anchored on annualized <strong>PIT TTM Free Cash Flow</strong> (
                      <Badge variant="cyan">{fcfBasis}</Badge>:{" "}
                      <strong className="font-mono text-foreground">{fmtCurrency(baseFcf)}</strong>), never single-quarter 10-Q cash flow, bridged via{" "}
                      <code className="font-mono">Equity = EV + Cash - Debt</code>.
                    </p>
                    <div className="grid grid-cols-3 gap-3">
                      <label className="space-y-1">
                        <span className="text-muted-foreground">5Y FCF Growth (%)</span>
                        <Input
                          type="number"
                          step="0.5"
                          value={dcfGrowth}
                          onChange={(e) => setDcfGrowth(Number(e.target.value))}
                          className="font-mono"
                        />
                      </label>
                      <label className="space-y-1">
                        <span className="text-muted-foreground">WACC (%)</span>
                        <Input
                          type="number"
                          step="0.25"
                          value={dcfWacc}
                          onChange={(e) => setDcfWacc(Number(e.target.value))}
                          className="font-mono"
                        />
                      </label>
                      <label className="space-y-1">
                        <span className="text-muted-foreground">Terminal Growth (%)</span>
                        <Input
                          type="number"
                          step="0.25"
                          value={dcfTerminal}
                          onChange={(e) => setDcfTerminal(Number(e.target.value))}
                          className="font-mono"
                        />
                      </label>
                    </div>
                    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 font-mono">
                      <div className="rounded-xl border border-sky-500/35 bg-sky-500/10 p-3.5">
                        <div className="text-[10.5px] uppercase tracking-wider text-muted-foreground">
                          Implied Enterprise / Equity Value
                        </div>
                        <div className="mt-1 text-lg font-bold text-sky-400">
                          EV: {fmtCurrency(impliedEv)}
                        </div>
                        <div className="mt-0.5 text-xs text-foreground/90">
                          Equity: {fmtCurrency(impliedEquityVal)}
                        </div>
                      </div>
                      <div className="rounded-xl border border-emerald-500/35 bg-emerald-500/10 p-3.5">
                        <div className="text-[10.5px] uppercase tracking-wider text-muted-foreground">
                          Intrinsic Value / Share vs Spot
                        </div>
                        <div className="mt-1 text-lg font-bold text-emerald-400">
                          {impliedPerShare !== null ? `$${fmtNumber(impliedPerShare, 2)}` : "N/A"}
                        </div>
                        <div className={`mt-0.5 text-xs ${gainColorClass(marginOfSafety)}`}>
                          Upside / MoS: {fmtPercent(marginOfSafety)}
                        </div>
                      </div>
                    </div>
                  </CardContent>
                </Card>
              </div>
            )}

            {tab === "quality" && (
              <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2 lg:grid-cols-4">
                {(
                  [
                    ["Revenue Growth YoY (PIT)", fmtPercent(snap?.revenue_growth_yoy), company?.metric_definitions?.revenue_growth_yoy],
                    ["Gross Margin (PIT TTM)", fmtPercent(snap?.gross_margin, 2, false), company?.metric_definitions?.gross_margin],
                    ["Net Profit Margin (PIT TTM)", fmtPercent(snap?.net_margin, 2, false), company?.metric_definitions?.net_margin],
                    ["Return on Equity (PIT TTM)", fmtPercent(snap?.roe, 2, false), company?.metric_definitions?.roe],
                  ] as const
                ).map(([title, val, desc]) => (
                  <StatCard
                    key={title}
                    label={title}
                    value={val}
                    subtext={<span className="leading-relaxed">{desc}</span>}
                  />
                ))}
              </div>
            )}

            {tab === "filings" && (
              <div className="space-y-4">
                <Card>
                  <CardHeader>
                    <CardTitle>
                      Official SEC EDGAR Submissions <Badge variant="cyan">{filings?.count || 0}</Badge>
                    </CardTitle>
                  </CardHeader>
                  <CardContent>
                    {(filings?.filings || []).length === 0 ? (
                      <div className="py-6 text-xs text-muted-foreground">
                        No SEC filings ingested yet. Click &quot;Sync SEC &amp; Bars&quot; above to download from data.sec.gov.
                      </div>
                    ) : (
                      <div className="overflow-x-auto max-h-72">
                        <table className="aquila-table font-mono">
                          <thead>
                            <tr>
                              <th>Form</th>
                              <th>Filing Date</th>
                              <th>Report Period</th>
                              <th>Accepted Timestamp (UTC)</th>
                              <th>Accession Number</th>
                              <th className="text-right">SEC Archive</th>
                            </tr>
                          </thead>
                          <tbody>
                            {(filings?.filings || []).map((f: any) => (
                              <tr key={f.filing_id}>
                                <td>
                                  <Badge variant="cyan">{f.form_type}</Badge>
                                </td>
                                <td>{f.filing_date}</td>
                                <td className="text-muted-foreground">{f.report_date || "—"}</td>
                                <td className="text-emerald-400">
                                  {f.accepted_at?.slice(0, 19).replace("T", " ")}Z
                                </td>
                                <td className="text-muted-foreground">{f.accession_no}</td>
                                <td className="text-right">
                                  <a
                                    href={f.filing_url}
                                    target="_blank"
                                    rel="noreferrer"
                                    className="inline-flex items-center gap-1 text-sky-400 hover:underline"
                                  >
                                    EDGAR <ExternalLink className="h-3 w-3" />
                                  </a>
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )}
                  </CardContent>
                </Card>

                {sections.length > 0 && (
                  <Card>
                    <CardHeader>
                      <CardTitle>
                        Extracted 10-K / 10-Q Item 1A (Risk Factors) &amp; MD&amp;A Chunks{" "}
                        <Badge variant="emerald">PIT RAG Indexed ({sections.length})</Badge>
                      </CardTitle>
                    </CardHeader>
                    <CardContent className="space-y-3 text-xs">
                      {sections.slice(0, 4).map((secItem) => (
                        <div
                          key={secItem.section_id}
                          className="rounded-xl border border-border/80 bg-background/50 p-3.5 space-y-1.5"
                        >
                          <div className="flex items-center justify-between font-mono text-[11px]">
                            <span className="font-semibold text-sky-400">
                              {secItem.form_type} · {secItem.section_title} (Chunk #{secItem.chunk_index + 1})
                            </span>
                            <span className="text-emerald-400">
                              Disclosed: {secItem.available_at.slice(0, 10)}
                            </span>
                          </div>
                          <p className="text-muted-foreground leading-relaxed line-clamp-4">
                            {secItem.text_content}
                          </p>
                        </div>
                      ))}
                    </CardContent>
                  </Card>
                )}
              </div>
            )}

            {tab === "technical" && (
              <div className="space-y-4">
                <Card className="p-4">
                  <CandlestickChart bars={barsData?.bars || []} dark={dark} height={360} />
                </Card>
                <Card>
                  <CardHeader>
                    <CardTitle>Relative Strength Index (RSI 14)</CardTitle>
                  </CardHeader>
                  <CardContent>
                    <EChartBox option={rsiOption} height={190} dark={dark} />
                  </CardContent>
                </Card>
              </div>
            )}

            {tab === "ai" && (
              <Card>
                <CardHeader className="flex-row items-center justify-between space-y-0">
                  <CardTitle>
                    Evidence-Backed AI Research Briefs for {company?.canonical_symbol}
                  </CardTitle>
                  <Button
                    variant="primary"
                    size="sm"
                    onClick={runCompanyAiBrief}
                    loading={!!busyAction}
                  >
                    <Sparkles className="h-3.5 w-3.5" /> Run New Evidence Brief
                  </Button>
                </CardHeader>
                <CardContent className="space-y-2.5 text-xs">
                  {(company?.recent_reports || []).map((r) => (
                    <div
                      key={r.report_id}
                      className="flex items-center justify-between rounded-xl border border-border/80 bg-background/50 p-3.5 transition hover:border-sky-500/40"
                    >
                      <div>
                        <div className="font-medium text-foreground">{r.title}</div>
                        <div className="mt-1 flex items-center gap-2 font-mono text-[11px] text-muted-foreground">
                          <span>As-of: {r.as_of_date}</span>
                          <Badge variant={r.status === "APPROVED" ? "emerald" : "amber"}>
                            {r.status}
                          </Badge>
                        </div>
                      </div>
                      <Button variant="outline" size="xs" onClick={() => onOpenReport(r.report_id)}>
                        <FileText className="h-3.5 w-3.5" /> Inspect Evidence
                      </Button>
                    </div>
                  ))}
                  {!company?.recent_reports?.length && (
                    <div className="py-6 text-muted-foreground">
                      No AI briefs generated for {company?.canonical_symbol} yet.
                    </div>
                  )}
                </CardContent>
              </Card>
            )}

            {tab === "notes" && (
              <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
                <Card>
                  <CardHeader>
                    <CardTitle>Append Researcher Note</CardTitle>
                  </CardHeader>
                  <CardContent>
                    <form onSubmit={submitNote} className="space-y-3">
                      <Input
                        type="text"
                        placeholder="Thesis or earnings call note title..."
                        value={noteTitle}
                        onChange={(e) => setNoteTitle(e.target.value)}
                      />
                      <Textarea
                        rows={5}
                        placeholder="Markdown research notes, key assumptions, or falsification triggers..."
                        value={noteBody}
                        onChange={(e) => setNoteBody(e.target.value)}
                        className="font-mono"
                      />
                      <Button type="submit" variant="primary" size="sm">
                        Save Note
                      </Button>
                    </form>
                  </CardContent>
                </Card>

                <div className="space-y-3">
                  {(company?.notes || []).map((n) => (
                    <Card key={n.note_id} className="p-4 text-xs">
                      <div className="flex justify-between font-semibold">
                        <span>{n.title}</span>
                        <span className="font-mono text-[10px] text-muted-foreground">
                          {n.updated_at?.slice(0, 16)}
                        </span>
                      </div>
                      <pre className="mt-2 whitespace-pre-wrap font-sans text-muted-foreground leading-relaxed">
                        {n.markdown_body}
                      </pre>
                    </Card>
                  ))}
                  {!company?.notes?.length && (
                    <div className="rounded-xl border border-dashed border-border p-8 text-center text-xs text-muted-foreground">
                      No manual researcher notes saved for {company?.canonical_symbol} yet.
                    </div>
                  )}
                </div>
              </div>
            )}
          </motion.div>
        </AnimatePresence>
      )}
    </PageTransition>
  );
};
