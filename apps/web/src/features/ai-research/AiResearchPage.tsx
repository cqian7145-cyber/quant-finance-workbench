import React, { useEffect, useState } from "react";
import { BookCheck, CheckCircle2, ExternalLink, FileSpreadsheet, Shield, Sparkles } from "lucide-react";
import { apiRequest } from "../../lib/api";

interface Props {
  focusedReportId?: string | null;
}

export const AiResearchPage: React.FC<Props> = ({ focusedReportId }) => {
  const [reports, setReports] = useState<any[]>([]);
  const [activeReport, setActiveReport] = useState<any>(null);
  const [tools, setTools] = useState<any[]>([]);
  const [symbol, setSymbol] = useState("MSFT");
  const [asOfDate, setAsOfDate] = useState("");
  const [engine, setEngine] = useState("research_director");
  const [question, setQuestion] = useState(
    "Analyze SEC revenue & operating cash flow trends, balance-sheet resilience, macro rate sensitivity, and key bear-case risks."
  );
  const [busy, setBusy] = useState(false);
  const [exportMsg, setExportMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadList = async () => {
    try {
      const [repRes, toolRes] = await Promise.all([
        apiRequest<any>("/api/v1/reports"),
        apiRequest<any>("/api/v1/research/tools"),
      ]);
      const list = repRes.reports || [];
      setReports(list);
      setTools(toolRes.tools || []);
      const targetId = focusedReportId || (list[0] && list[0].report_id);
      if (targetId) {
        const det = await apiRequest<any>(`/api/v1/reports/${targetId}`);
        setActiveReport(det);
      }
    } catch (e: any) {
      setError(e.message);
    }
  };

  useEffect(() => {
    loadList();
  }, [focusedReportId]);

  const runResearch = async () => {
    setBusy(true);
    setError(null);
    setExportMsg(null);
    try {
      const res = await apiRequest<any>("/api/v1/research/runs", {
        method: "POST",
        body: JSON.stringify({
          symbol: symbol.toUpperCase(),
          question,
          as_of_date: asOfDate || null,
          workflow_engine: engine,
        }),
      });
      if (res.report) setActiveReport(res.report);
      await loadList();
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const approveReport = async () => {
    if (!activeReport) return;
    const det = await apiRequest<any>(`/api/v1/reports/${activeReport.report_id}/review`, {
      method: "POST",
      body: JSON.stringify({ status: "APPROVED" }),
    });
    setActiveReport(det);
    await loadList();
  };

  const exportToObsidian = async () => {
    if (!activeReport) return;
    setError(null);
    setExportMsg(null);
    try {
      const res = await apiRequest<any>(`/api/v1/reports/${activeReport.report_id}/export-obsidian`, {
        method: "POST",
        body: JSON.stringify({ overwrite: false }),
      });
      setExportMsg(`Exported to Obsidian Vault: ${res.obsidian_path}`);
      await loadList();
    } catch (e: any) {
      setError(e.message);
    }
  };

  const sp = activeReport?.structured_payload || {};

  return (
    <div className="space-y-5 p-5">
      <div className="border-b border-slate-200 dark:border-slate-800 pb-4">
        <h1 className="text-xl font-semibold">AI Research Director &amp; TradingAgents Workflow</h1>
        <p className="text-xs text-slate-400">
          Read-only tool sandbox · Separates Facts, Calculations, Hypotheses, Bull/Bear Cases &amp; Unknowns · Auditable Evidence IDs &amp; human approval before Obsidian archival
        </p>
      </div>

      {/* Prompt Runner */}
      <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 p-4 space-y-3 text-xs">
        <div className="grid grid-cols-1 gap-3 md:grid-cols-4">
          <label className="space-y-1">
            <span className="text-slate-400">Subject Symbol</span>
            <input
              type="text"
              value={symbol}
              onChange={(e) => setSymbol(e.target.value.toUpperCase())}
              className="w-full rounded border border-slate-700 bg-transparent px-2.5 py-1.5 font-mono uppercase"
            />
          </label>
          <label className="space-y-1">
            <span className="text-slate-400">PIT As-of Cutoff (Optional)</span>
            <input
              type="date"
              value={asOfDate}
              onChange={(e) => setAsOfDate(e.target.value)}
              className="w-full rounded border border-slate-700 bg-transparent px-2.5 py-1.5 font-mono"
            />
          </label>
          <label className="space-y-1">
            <span className="text-slate-400">Orchestrator Engine</span>
            <select
              value={engine}
              onChange={(e) => setEngine(e.target.value)}
              className="w-full rounded border border-slate-700 bg-slate-50 dark:bg-slate-900 px-2.5 py-1.5 font-mono"
            >
              <option value="research_director">AQUILA Research Director (Read-Only Evidence Tools)</option>
              <option value="tradingagents">Research Director + TradingAgents CLI Adapter</option>
            </select>
          </label>
          <div className="flex items-end">
            <button
              onClick={runResearch}
              disabled={busy}
              className="inline-flex w-full items-center justify-center gap-1.5 rounded bg-sky-600 px-4 py-1.5 font-medium text-white hover:bg-sky-500 disabled:opacity-50"
            >
              <Sparkles className="h-3.5 w-3.5" /> {busy ? "Executing Read-Only Tools..." : "Launch AI Research"}
            </button>
          </div>
        </div>

        <textarea
          rows={2}
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          className="w-full rounded border border-slate-700 bg-transparent px-3 py-1.5"
        />

        <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-slate-400">
          <Shield className="h-3.5 w-3.5 text-emerald-400" />
          <span>Whitelisted Read-Only Tools ({tools.length}):</span>
          {tools.map((t) => (
            <code key={t.name} className="rounded bg-slate-100 dark:bg-slate-800 px-1.5 py-0.5 font-mono">
              {t.name}
            </code>
          ))}
        </div>
      </div>

      {error && (
        <div className="rounded border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-400">{error}</div>
      )}
      {exportMsg && (
        <div className="rounded border border-emerald-500/40 bg-emerald-500/10 p-3 text-xs text-emerald-400">
          {exportMsg}
        </div>
      )}

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        {/* Report List */}
        <div className="space-y-2 lg:col-span-3">
          <h3 className="text-xs font-semibold text-slate-400">Research Reports ({reports.length})</h3>
          {reports.map((r) => (
            <button
              key={r.report_id}
              onClick={async () => {
                const det = await apiRequest<any>(`/api/v1/reports/${r.report_id}`);
                setActiveReport(det);
              }}
              className={`w-full rounded border p-2.5 text-left text-xs ${
                activeReport?.report_id === r.report_id
                  ? "border-sky-500 bg-sky-500/10"
                  : "border-slate-800 bg-white dark:bg-slate-900/60"
              }`}
            >
              <div className="flex items-center justify-between font-mono text-[11px]">
                <span className="font-bold text-sky-400">{r.subject_symbol}</span>
                <span
                  className={
                    r.status === "APPROVED" ? "text-emerald-400" : "text-amber-400"
                  }
                >
                  {r.status}
                </span>
              </div>
              <div className="mt-1 line-clamp-2 font-medium">{r.title}</div>
              <div className="mt-1 font-mono text-[10px] text-slate-400">As-of: {r.as_of_date}</div>
            </button>
          ))}
        </div>

        {/* Structured Report & Evidence */}
        {activeReport && (
          <div className="space-y-4 lg:col-span-9">
            <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 p-4 space-y-4 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-3">
                <div>
                  <h2 className="text-base font-semibold">{activeReport.title}</h2>
                  <div className="font-mono text-[11px] text-slate-400">
                    Report ID: {activeReport.report_id.slice(0, 12)} · Status:{" "}
                    <strong className={activeReport.status === "APPROVED" ? "text-emerald-400" : "text-amber-400"}>
                      {activeReport.status}
                    </strong>{" "}
                    · Evidence Citations: {activeReport.evidence?.length || 0}
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  {activeReport.status !== "APPROVED" && (
                    <button
                      onClick={approveReport}
                      className="inline-flex items-center gap-1 rounded bg-emerald-600 px-3 py-1.5 text-white hover:bg-emerald-500"
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" /> Approve Draft
                    </button>
                  )}
                  <button
                    onClick={exportToObsidian}
                    className="inline-flex items-center gap-1 rounded border border-sky-500/50 px-3 py-1.5 text-sky-400 hover:bg-sky-500/10"
                  >
                    <BookCheck className="h-3.5 w-3.5" /> Export to Obsidian
                  </button>
                </div>
              </div>

              <div className="rounded bg-slate-100 dark:bg-slate-800/60 p-3 text-slate-200">
                <strong>Summary:</strong> {sp.summary}
              </div>

              <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                <div className="rounded border border-slate-800 p-3 space-y-1.5">
                  <div className="font-semibold text-emerald-400">Verified Regulatory &amp; Macro Facts</div>
                  {(sp.facts || []).map((f: any) => (
                    <div key={f.claim_id} className="text-[11px]">
                      <code className="text-sky-400">[{f.claim_id}]</code> {f.text}{" "}
                      {f.source_url && (
                        <a href={f.source_url} target="_blank" rel="noreferrer" className="inline-flex text-sky-400 underline">
                          URL <ExternalLink className="h-3 w-3" />
                        </a>
                      )}
                    </div>
                  ))}
                </div>

                <div className="rounded border border-slate-800 p-3 space-y-1.5">
                  <div className="font-semibold text-sky-400">Reproducible AQUILA Calculations</div>
                  {(sp.calculations || []).map((c: any) => (
                    <div key={c.claim_id} className="text-[11px]">
                      <code className="text-amber-400">[{c.claim_id}]</code> {c.text}
                    </div>
                  ))}
                </div>

                <div className="rounded border border-slate-800 p-3 space-y-1.5">
                  <div className="font-semibold text-indigo-400">Hypotheses &amp; Bull Case</div>
                  {[...(sp.hypotheses || []), ...(sp.bull_case || [])].map((h: string, i: number) => (
                    <div key={i} className="text-[11px]">• {h}</div>
                  ))}
                </div>

                <div className="rounded border border-slate-800 p-3 space-y-1.5">
                  <div className="font-semibold text-rose-400">Counter-Evidence, Risks &amp; Unknowns</div>
                  {[...(sp.bear_case || []), ...(sp.unknowns || [])].map((r: string, i: number) => (
                    <div key={i} className="text-[11px]">• {r}</div>
                  ))}
                </div>
              </div>

              {/* Auditable Evidence Table */}
              <div>
                <h3 className="mb-1.5 flex items-center gap-1.5 font-semibold">
                  <FileSpreadsheet className="h-3.5 w-3.5 text-amber-400" /> Evidence Ledger (`ai.research_evidence`) &amp; Tool Audit (`ai.tool_calls`)
                </h3>
                <div className="max-h-48 overflow-auto">
                  <table className="w-full text-left font-mono text-[11px]">
                    <thead className="border-b border-slate-800 text-slate-400">
                      <tr>
                        <th className="py-1">Claim ID</th>
                        <th className="py-1">Category</th>
                        <th className="py-1">Source Type</th>
                        <th className="py-1">Doc / Accession</th>
                        <th className="py-1">SHA-256 Prefix</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800/50">
                      {(activeReport.evidence || []).map((ev: any) => (
                        <tr key={ev.evidence_id}>
                          <td className="py-1 text-sky-400">{ev.claim_id}</td>
                          <td className="py-1">{ev.claim_category}</td>
                          <td className="py-1">{ev.source_type}</td>
                          <td className="py-1 text-slate-400">{ev.source_document_id || "—"}</td>
                          <td className="py-1 text-slate-500">{ev.content_hash?.slice(0, 12)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                <div className="mt-2 flex flex-wrap gap-1.5">
                  {(activeReport.tool_calls || []).map((tc: any, idx: number) => (
                    <span
                      key={idx}
                      className="rounded bg-slate-100 dark:bg-slate-800 px-2 py-0.5 font-mono text-[10px] text-slate-400"
                    >
                      {tc.tool_name} ({tc.duration_ms}ms · {tc.status})
                    </span>
                  ))}
                </div>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
