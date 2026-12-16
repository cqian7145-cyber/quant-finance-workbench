import React, { useEffect, useState } from "react";
import { Bookmark, ExternalLink, FileText, Play, Sparkles } from "lucide-react";
import { CandlestickChart } from "../../components/CandlestickChart";
import { EChartBox } from "../../components/EChartBox";
import { apiRequest } from "../../lib/api";
import { fmtCurrency, fmtNumber, fmtPercent } from "../../lib/format";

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
  { id: "filings", label: "SEC Filings" },
  { id: "technical", label: "Technical" },
  { id: "ai", label: "AI Research" },
  { id: "notes", label: "Notes" },
] as const;

export const CompanyPage: React.FC<Props> = ({ symbol, dark, onOpenReport }) => {
  const [tab, setTab] = useState<(typeof SUBTABS)[number]["id"]>("overview");
  const [company, setCompany] = useState<any>(null);
  const [financials, setFinancials] = useState<any>(null);
  const [filings, setFilings] = useState<any>(null);
  const [barsData, setBarsData] = useState<any>(null);
  const [pitCutoff, setPitCutoff] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // DCF Scenario assumptions
  const [dcfGrowth, setDcfGrowth] = useState(11);
  const [dcfWacc, setDcfWacc] = useState(9.0);
  const [dcfTerminal, setDcfTerminal] = useState(3.0);

  // Note creation
  const [noteTitle, setNoteTitle] = useState("");
  const [noteBody, setNoteBody] = useState("");
  const [busyAction, setBusyAction] = useState<string | null>(null);

  const loadAll = async () => {
    setLoading(true);
    setError(null);
    try {
      const pitParam = pitCutoff ? `?as_of_date=${encodeURIComponent(pitCutoff)}` : "";
      const [comp, fin, fil, brs] = await Promise.all([
        apiRequest<any>(`/api/v1/companies/${encodeURIComponent(symbol)}`),
        apiRequest<any>(`/api/v1/companies/${encodeURIComponent(symbol)}/financials${pitParam}`),
        apiRequest<any>(`/api/v1/companies/${encodeURIComponent(symbol)}/filings`),
        apiRequest<any>(`/api/v1/market/bars/${encodeURIComponent(symbol)}?limit=300`),
      ]);
      setCompany(comp);
      setFinancials(fin);
      setFilings(fil);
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
    setBusyAction("Ingesting SEC & Market data...");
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
    setBusyAction("Running Research Director...");
    try {
      const res = await apiRequest<any>("/api/v1/research/runs", {
        method: "POST",
        body: JSON.stringify({
          symbol,
          question: `Evaluate ${symbol}'s SEC financial trajectory, cash flow quality, valuation, and key risks.`,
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

  const snap = company?.snapshot_metrics || {};
  const stmts = financials?.statements || {};

  // Compute simple transparent 5Y DCF sensitivity from latest PIT Operating Cash Flow - CapEx
  const cfRows: any[] = stmts.CASH_FLOW || [];
  const latestOcf = cfRows.find((r) => r.canonical_metric === "operating_cash_flow")?.value ?? null;
  const latestCapex = cfRows.find((r) => r.canonical_metric === "capex")?.value ?? 0;
  const baseFcf = latestOcf !== null ? latestOcf - Math.abs(latestCapex) : null;
  let impliedEv: number | null = null;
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
  }

  const rsiOption = {
    tooltip: { trigger: "axis" as const },
    grid: { left: 45, right: 20, top: 20, bottom: 26 },
    xAxis: { type: "category" as const, data: (barsData?.bars || []).map((b: any) => b.time) },
    yAxis: { type: "value" as const, min: 0, max: 100 },
    series: [
      {
        name: "RSI (14)",
        type: "line" as const,
        showSymbol: false,
        data: (barsData?.bars || []).map((b: any) => b.rsi_14),
        lineStyle: { color: "#a855f7", width: 1.8 },
      },
    ],
  };

  return (
    <div className="space-y-5 p-5">
      {/* Header */}
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-200 dark:border-slate-800 pb-4">
        <div>
          <div className="flex items-center gap-2.5">
            <h1 className="font-mono text-2xl font-bold text-sky-500">
              {company?.canonical_symbol || symbol}
            </h1>
            <span className="text-lg font-semibold">{company?.company_name}</span>
            <span className="rounded bg-slate-100 dark:bg-slate-800 px-2 py-0.5 font-mono text-xs text-slate-400">
              {company?.exchange_code} · CIK {company?.cik || "N/A"}
            </span>
          </div>
          <div className="mt-1 flex flex-wrap gap-3 text-xs text-slate-500 dark:text-slate-400">
            <span>Internal ID: <code className="font-mono">{company?.security_id?.slice(0, 12)}...</code></span>
            <span>Sector: {company?.sector || "N/A"}</span>
            <span>Industry: {company?.industry || "N/A"}</span>
            <span>Latest Close: <strong className="font-mono text-slate-800 dark:text-slate-100">{fmtCurrency(snap.latest_close)}</strong> ({snap.latest_date || "Not ingested"})</span>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            onClick={toggleWatchlist}
            className={`inline-flex items-center gap-1.5 rounded border px-3 py-1.5 text-xs font-medium ${
              company?.in_watchlist
                ? "border-amber-500/60 bg-amber-500/10 text-amber-400"
                : "border-slate-300 dark:border-slate-700"
            }`}
          >
            <Bookmark className="h-3.5 w-3.5" />
            {company?.in_watchlist ? "In Watchlist" : "Add Watchlist"}
          </button>
          <button
            onClick={handleIngestCompany}
            disabled={!!busyAction}
            className="inline-flex items-center gap-1.5 rounded border border-emerald-500/50 bg-emerald-500/10 px-3 py-1.5 text-xs font-medium text-emerald-400 hover:bg-emerald-500/20 disabled:opacity-50"
          >
            <Play className="h-3.5 w-3.5" /> Refresh SEC &amp; Bars
          </button>
          <button
            onClick={runCompanyAiBrief}
            disabled={!!busyAction}
            className="inline-flex items-center gap-1.5 rounded bg-sky-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-sky-500 disabled:opacity-50"
          >
            <Sparkles className="h-3.5 w-3.5" /> Generate AI Brief
          </button>
        </div>
      </div>

      {busyAction && (
        <div className="rounded border border-sky-500/40 bg-sky-500/10 px-3 py-2 text-xs text-sky-400">
          {busyAction}
        </div>
      )}
      {error && (
        <div className="rounded border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-400">
          {error}
        </div>
      )}

      {/* 8 Sub-Tabs */}
      <div className="flex flex-wrap gap-1 border-b border-slate-200 dark:border-slate-800 pb-2">
        {SUBTABS.map((t) => (
          <button
            key={t.id}
            onClick={() => setTab(t.id)}
            className={`rounded px-3 py-1.5 text-xs font-medium transition ${
              tab === t.id
                ? "bg-sky-600 text-white"
                : "text-slate-600 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800"
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {loading && !company ? (
        <div className="py-8 text-sm text-slate-400">Loading company dossier...</div>
      ) : (
        <>
          {tab === "overview" && (
            <div className="space-y-4">
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-6">
                {[
                  ["Market Cap", fmtCurrency(snap.market_cap)],
                  ["PE (PIT)", fmtNumber(snap.pe_ratio, 2, "x")],
                  ["PB (PIT)", fmtNumber(snap.pb_ratio, 2, "x")],
                  ["ROE (PIT)", fmtPercent(snap.roe, 2, false)],
                  ["Rev Growth YoY", fmtPercent(snap.revenue_growth_yoy)],
                  ["20D Volatility", fmtPercent(snap.volatility_20d, 2, false)],
                ].map(([label, val]) => (
                  <div
                    key={label}
                    className="rounded border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 p-3"
                  >
                    <div className="text-[11px] text-slate-400">{label}</div>
                    <div className="mt-1 font-mono text-base font-semibold">{val}</div>
                  </div>
                ))}
              </div>

              {company?.symbol_history?.length > 1 && (
                <div className="rounded border border-amber-500/30 bg-amber-500/5 p-3 text-xs">
                  <strong>Ticker Lineage (Point-in-Time Identity):</strong>{" "}
                  {company.symbol_history.map((h: any) => `${h.symbol} (${h.valid_from} → ${h.valid_to || "present"})`).join(" · ")}
                </div>
              )}

              <CandlestickChart bars={barsData?.bars || []} dark={dark} height={340} />
            </div>
          )}

          {tab === "financials" && (
            <div className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2 rounded border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 p-3 text-xs">
                <div>
                  <strong>SEC EDGAR XBRL Point-in-Time Facts</strong> — Every row distinguishes{" "}
                  <code className="font-mono text-amber-400">period_end</code> from market disclosure{" "}
                  <code className="font-mono text-emerald-400">available_at</code>.
                </div>
                <div className="flex items-center gap-2">
                  <span className="text-slate-400">PIT As-of Cutoff:</span>
                  <input
                    type="date"
                    value={pitCutoff}
                    onChange={(e) => setPitCutoff(e.target.value)}
                    className="rounded border border-slate-300 dark:border-slate-700 bg-transparent px-2 py-1 font-mono text-xs"
                  />
                </div>
              </div>

              {(["INCOME_STATEMENT", "BALANCE_SHEET", "CASH_FLOW"] as const).map((stype) => (
                <div
                  key={stype}
                  className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 p-4"
                >
                  <h3 className="mb-2 font-mono text-xs font-bold uppercase tracking-wider text-sky-400">
                    {stype.replace("_", " ")}
                  </h3>
                  {(stmts[stype] || []).length === 0 ? (
                    <div className="py-3 text-xs text-slate-400">
                      No ingested XBRL facts for this statement. Click "Refresh SEC &amp; Bars" above to pull from SEC EDGAR.
                    </div>
                  ) : (
                    <div className="max-h-72 overflow-auto">
                      <table className="w-full text-left text-xs">
                        <thead className="border-b border-slate-200 dark:border-slate-800 text-[11px] text-slate-400">
                          <tr>
                            <th className="py-1.5">Metric / XBRL Concept</th>
                            <th className="py-1.5">Form</th>
                            <th className="py-1.5">Period End</th>
                            <th className="py-1.5">Available At (PIT)</th>
                            <th className="py-1.5 text-right">Value</th>
                            <th className="py-1.5 text-right">Unit</th>
                            <th className="py-1.5 text-right">Source</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-200/60 dark:divide-slate-800/70 font-mono">
                          {(stmts[stype] || []).slice(0, 25).map((f: any) => (
                            <tr key={f.fact_id}>
                              <td className="py-1.5">
                                <span className="font-semibold text-slate-800 dark:text-slate-200">{f.canonical_metric}</span>{" "}
                                <span className="text-[10px] text-slate-400">({f.concept})</span>
                              </td>
                              <td className="py-1.5">{f.form || "—"}</td>
                              <td className="py-1.5 text-amber-500">{f.period_end}</td>
                              <td className="py-1.5 text-emerald-500">{f.available_at?.slice(0, 10)}</td>
                              <td className="py-1.5 text-right">
                                {f.unit === "USD" ? fmtCurrency(f.value) : fmtNumber(f.value, 2)}
                              </td>
                              <td className="py-1.5 text-right text-[11px] text-slate-400">{f.unit}</td>
                              <td className="py-1.5 text-right">
                                <a
                                  href={f.source_url}
                                  target="_blank"
                                  rel="noreferrer"
                                  className="inline-flex items-center gap-0.5 text-sky-500 hover:underline"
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
                </div>
              ))}
            </div>
          )}

          {tab === "valuation" && (
            <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
              <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 p-4 space-y-3">
                <h3 className="text-sm font-semibold">Point-in-Time Multiples &amp; Definitions</h3>
                <div className="space-y-2 text-xs">
                  <div className="flex justify-between border-b border-slate-800/40 pb-1.5">
                    <span>Market Capitalization (USD)</span>
                    <span className="font-mono font-semibold">{fmtCurrency(snap.market_cap)}</span>
                  </div>
                  <div className="flex justify-between border-b border-slate-800/40 pb-1.5">
                    <span>Price / Earnings (PIT Annualized)</span>
                    <span className="font-mono font-semibold">{fmtNumber(snap.pe_ratio, 2, "x")}</span>
                  </div>
                  <div className="flex justify-between border-b border-slate-800/40 pb-1.5">
                    <span>Price / Book (PIT Stockholders' Equity)</span>
                    <span className="font-mono font-semibold">{fmtNumber(snap.pb_ratio, 2, "x")}</span>
                  </div>
                </div>
                <div className="rounded bg-slate-100 dark:bg-slate-800/60 p-3 text-[11px] text-slate-400 space-y-1">
                  {Object.entries(company?.metric_definitions || {}).map(([k, v]: any) => (
                    <div key={k}>
                      <code className="font-mono text-sky-400">{k}</code>: {v}
                    </div>
                  ))}
                </div>
              </div>

              <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 p-4 space-y-3">
                <h3 className="text-sm font-semibold">Interactive 5-Year DCF Hypothesis Sandbox</h3>
                <p className="text-xs text-slate-400">
                  Explicitly labeled as researcher hypothesis (never mixed with reported SEC facts). Base FCF derived from latest SEC Operating Cash Flow minus CapEx:{" "}
                  <strong className="font-mono text-slate-200">{fmtCurrency(baseFcf)}</strong>
                </p>
                <div className="grid grid-cols-3 gap-3 text-xs">
                  <label className="space-y-1">
                    <span>5Y FCF Growth (%)</span>
                    <input
                      type="number"
                      step="0.5"
                      value={dcfGrowth}
                      onChange={(e) => setDcfGrowth(Number(e.target.value))}
                      className="w-full rounded border border-slate-700 bg-transparent px-2 py-1 font-mono"
                    />
                  </label>
                  <label className="space-y-1">
                    <span>WACC (%)</span>
                    <input
                      type="number"
                      step="0.25"
                      value={dcfWacc}
                      onChange={(e) => setDcfWacc(Number(e.target.value))}
                      className="w-full rounded border border-slate-700 bg-transparent px-2 py-1 font-mono"
                    />
                  </label>
                  <label className="space-y-1">
                    <span>Terminal Growth (%)</span>
                    <input
                      type="number"
                      step="0.25"
                      value={dcfTerminal}
                      onChange={(e) => setDcfTerminal(Number(e.target.value))}
                      className="w-full rounded border border-slate-700 bg-transparent px-2 py-1 font-mono"
                    />
                  </label>
                </div>
                <div className="rounded border border-sky-500/30 bg-sky-500/10 p-3 font-mono text-xs">
                  Implied Enterprise Value (5Y DCF Hypothesis):{" "}
                  <strong className="text-base text-sky-400">{fmtCurrency(impliedEv)}</strong>
                </div>
              </div>
            </div>
          )}

          {tab === "quality" && (
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
              {[
                ["Revenue Growth YoY (PIT)", fmtPercent(snap.revenue_growth_yoy), company?.metric_definitions?.revenue_growth_yoy],
                ["Gross Margin (PIT)", fmtPercent(snap.gross_margin, 2, false), company?.metric_definitions?.gross_margin],
                ["Net Profit Margin (PIT)", fmtPercent(snap.net_margin, 2, false), company?.metric_definitions?.net_margin],
                ["Return on Equity (PIT)", fmtPercent(snap.roe, 2, false), company?.metric_definitions?.roe],
              ].map(([title, val, desc]) => (
                <div
                  key={title}
                  className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 p-4"
                >
                  <div className="text-xs text-slate-400">{title}</div>
                  <div className="mt-2 font-mono text-xl font-bold">{val}</div>
                  <div className="mt-2 text-[11px] text-slate-500">{desc}</div>
                </div>
              ))}
            </div>
          )}

          {tab === "filings" && (
            <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 p-4">
              <h3 className="mb-3 text-sm font-semibold">Official SEC EDGAR Submissions ({filings?.count || 0})</h3>
              {(filings?.filings || []).length === 0 ? (
                <div className="py-6 text-xs text-slate-400">
                  No SEC filings ingested yet. Click "Refresh SEC &amp; Bars" above to download from data.sec.gov.
                </div>
              ) : (
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-slate-200 dark:border-slate-800 text-slate-400">
                    <tr>
                      <th className="py-2">Form</th>
                      <th className="py-2">Filing Date</th>
                      <th className="py-2">Report Period</th>
                      <th className="py-2">Accepted Timestamp (UTC)</th>
                      <th className="py-2">Accession Number</th>
                      <th className="py-2 text-right">SEC Archive</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-200/60 dark:divide-slate-800/70 font-mono">
                    {(filings?.filings || []).map((f: any) => (
                      <tr key={f.filing_id}>
                        <td className="py-2 font-bold text-sky-400">{f.form_type}</td>
                        <td className="py-2">{f.filing_date}</td>
                        <td className="py-2 text-slate-400">{f.report_date || "—"}</td>
                        <td className="py-2 text-emerald-400">{f.accepted_at?.slice(0, 19).replace("T", " ")}Z</td>
                        <td className="py-2 text-slate-400">{f.accession_no}</td>
                        <td className="py-2 text-right">
                          <a
                            href={f.filing_url}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex items-center gap-1 text-sky-500 hover:underline"
                          >
                            Open Filing <ExternalLink className="h-3 w-3" />
                          </a>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
          )}

          {tab === "technical" && (
            <div className="space-y-4">
              <CandlestickChart bars={barsData?.bars || []} dark={dark} height={360} />
              <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 p-4">
                <div className="mb-1 text-xs font-semibold">Relative Strength Index (RSI 14)</div>
                <EChartBox option={rsiOption} height={180} dark={dark} />
              </div>
            </div>
          )}

          {tab === "ai" && (
            <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 p-4 space-y-3">
              <div className="flex items-center justify-between">
                <h3 className="text-sm font-semibold">Evidence-Backed AI Research Briefs for {company?.canonical_symbol}</h3>
                <button
                  onClick={runCompanyAiBrief}
                  disabled={!!busyAction}
                  className="rounded bg-sky-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-sky-500"
                >
                  Run New Evidence Brief
                </button>
              </div>
              <div className="space-y-2 text-xs">
                {(company?.recent_reports || []).map((r: any) => (
                  <div
                    key={r.report_id}
                    className="flex items-center justify-between rounded border border-slate-200 dark:border-slate-800 p-3"
                  >
                    <div>
                      <div className="font-medium">{r.title}</div>
                      <div className="font-mono text-[11px] text-slate-400">
                        As-of: {r.as_of_date} · Status: {r.status}
                      </div>
                    </div>
                    <button
                      onClick={() => onOpenReport(r.report_id)}
                      className="inline-flex items-center gap-1 rounded border border-sky-500/50 px-2.5 py-1 text-sky-400 hover:bg-sky-500/10"
                    >
                      <FileText className="h-3.5 w-3.5" /> Inspect Evidence
                    </button>
                  </div>
                ))}
                {!company?.recent_reports?.length && (
                  <div className="py-6 text-slate-400">
                    No AI briefs generated for {company?.canonical_symbol} yet.
                  </div>
                )}
              </div>
            </div>
          )}

          {tab === "notes" && (
            <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
              <form
                onSubmit={submitNote}
                className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 p-4 space-y-3"
              >
                <h3 className="text-sm font-semibold">Add Researcher Note</h3>
                <input
                  type="text"
                  placeholder="Thesis or earnings call note title..."
                  value={noteTitle}
                  onChange={(e) => setNoteTitle(e.target.value)}
                  className="w-full rounded border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-1.5 text-xs"
                />
                <textarea
                  rows={5}
                  placeholder="Markdown research notes, key assumptions, or falsification triggers..."
                  value={noteBody}
                  onChange={(e) => setNoteBody(e.target.value)}
                  className="w-full rounded border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-1.5 font-mono text-xs"
                />
                <button
                  type="submit"
                  className="rounded bg-sky-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-sky-500"
                >
                  Save Note
                </button>
              </form>

              <div className="space-y-2.5">
                {(company?.notes || []).map((n: any) => (
                  <div
                    key={n.note_id}
                    className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 p-3.5 text-xs"
                  >
                    <div className="flex justify-between font-semibold">
                      <span>{n.title}</span>
                      <span className="font-mono text-[10px] text-slate-400">{n.updated_at?.slice(0, 16)}</span>
                    </div>
                    <pre className="mt-2 whitespace-pre-wrap font-sans text-slate-600 dark:text-slate-300">
                      {n.markdown_body}
                    </pre>
                  </div>
                ))}
                {!company?.notes?.length && (
                  <div className="rounded border border-dashed border-slate-700 p-6 text-xs text-slate-400">
                    No manual researcher notes saved for {company?.canonical_symbol} yet.
                  </div>
                )}
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
};
