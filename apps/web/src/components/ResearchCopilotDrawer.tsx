import React, { useEffect, useState } from "react";
import { ExternalLink, PanelRightClose, ShieldCheck, Sparkles } from "lucide-react";
import { apiRequest } from "../lib/api";

interface Props {
  activeSymbol: string;
  onClose: () => void;
  onOpenFullReport: (reportId: string) => void;
}

export const ResearchCopilotDrawer: React.FC<Props> = ({ activeSymbol, onClose, onOpenFullReport }) => {
  const [question, setQuestion] = useState("Summarize latest SEC XBRL fundamentals, macro rate backdrop, and key risks.");
  const [latestReport, setLatestReport] = useState<any>(null);
  const [tab, setTab] = useState<"evidence" | "tools">("evidence");
  const [busy, setBusy] = useState(false);

  const loadLatest = async () => {
    try {
      const res = await apiRequest<any>("/api/v1/reports");
      const first = (res.reports || [])[0];
      if (first) {
        const det = await apiRequest<any>(`/api/v1/reports/${first.report_id}`);
        setLatestReport(det);
      }
    } catch {
      // Ignore on initial boot
    }
  };

  useEffect(() => {
    loadLatest();
  }, []);

  const runQuickCopilot = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      const res = await apiRequest<any>("/api/v1/research/runs", {
        method: "POST",
        body: JSON.stringify({
          symbol: activeSymbol,
          question,
          workflow_engine: "research_director",
        }),
      });
      if (res.report) setLatestReport(res.report);
    } finally {
      setBusy(false);
    }
  };

  return (
    <aside className="flex h-full w-80 shrink-0 flex-col border-l border-slate-200 dark:border-slate-800 bg-slate-50/70 dark:bg-slate-900/80 text-xs">
      <div className="flex items-center justify-between border-b border-slate-200 dark:border-slate-800 px-3.5 py-2.5">
        <div className="flex items-center gap-1.5 font-semibold">
          <Sparkles className="h-3.5 w-3.5 text-sky-400" /> Research Copilot ({activeSymbol})
        </div>
        <button onClick={onClose} className="text-slate-400 hover:text-slate-200" title="Collapse Copilot">
          <PanelRightClose className="h-4 w-4" />
        </button>
      </div>

      <form onSubmit={runQuickCopilot} className="border-b border-slate-200 dark:border-slate-800 p-3 space-y-2">
        <textarea
          rows={2}
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          className="w-full rounded border border-slate-300 dark:border-slate-700 bg-transparent p-2 text-xs"
        />
        <button
          type="submit"
          disabled={busy}
          className="w-full rounded bg-sky-600 py-1.5 font-medium text-white hover:bg-sky-500 disabled:opacity-50"
        >
          {busy ? "Querying Read-Only Tools..." : `Audit ${activeSymbol} Evidence`}
        </button>
        <div className="flex items-center gap-1 text-[10px] text-emerald-500">
          <ShieldCheck className="h-3 w-3" /> Read-only tools · Zero trading permissions
        </div>
      </form>

      <div className="flex border-b border-slate-200 dark:border-slate-800">
        <button
          onClick={() => setTab("evidence")}
          className={`flex-1 py-2 font-medium ${
            tab === "evidence" ? "border-b-2 border-sky-500 text-sky-400" : "text-slate-400"
          }`}
        >
          Evidence ({latestReport?.evidence?.length || 0})
        </button>
        <button
          onClick={() => setTab("tools")}
          className={`flex-1 py-2 font-medium ${
            tab === "tools" ? "border-b-2 border-sky-500 text-sky-400" : "text-slate-400"
          }`}
        >
          Tool Calls ({latestReport?.tool_calls?.length || 0})
        </button>
      </div>

      <div className="flex-1 overflow-y-auto p-3 space-y-2.5">
        {latestReport ? (
          <>
            <div className="rounded bg-slate-200/50 dark:bg-slate-800/70 p-2.5">
              <div className="font-semibold text-sky-400">{latestReport.subject_symbol} Brief</div>
              <p className="mt-1 text-[11px] text-slate-600 dark:text-slate-300 line-clamp-4">
                {latestReport.structured_payload?.summary}
              </p>
              <button
                onClick={() => onOpenFullReport(latestReport.report_id)}
                className="mt-1.5 text-[11px] font-medium text-sky-400 hover:underline"
              >
                Open Full Structured Brief →
              </button>
            </div>

            {tab === "evidence"
              ? (latestReport.evidence || []).map((ev: any) => (
                  <div key={ev.evidence_id} className="rounded border border-slate-200 dark:border-slate-800 p-2 text-[11px]">
                    <div className="flex items-center justify-between font-mono text-[10px]">
                      <span className="text-sky-400">{ev.claim_id}</span>
                      <span className="text-emerald-400">{ev.claim_category}</span>
                    </div>
                    <div className="mt-1 text-slate-600 dark:text-slate-300">{ev.claim_text}</div>
                    {ev.source_url && (
                      <a
                        href={ev.source_url}
                        target="_blank"
                        rel="noreferrer"
                        className="mt-1 inline-flex items-center gap-0.5 font-mono text-[10px] text-sky-400 hover:underline"
                      >
                        SEC / Official Source <ExternalLink className="h-2.5 w-2.5" />
                      </a>
                    )}
                  </div>
                ))
              : (latestReport.tool_calls || []).map((tc: any, idx: number) => (
                  <div key={idx} className="rounded border border-slate-200 dark:border-slate-800 p-2 font-mono text-[10px]">
                    <div className="flex justify-between">
                      <span className="font-bold text-sky-400">{tc.tool_name}</span>
                      <span className="text-emerald-400">{tc.duration_ms}ms</span>
                    </div>
                    <div className="mt-1 text-slate-400">Args: {JSON.stringify(tc.arguments_summary)}</div>
                  </div>
                ))}
          </>
        ) : (
          <div className="py-6 text-center text-slate-400">Run an audit above to populate verified evidence.</div>
        )}
      </div>
    </aside>
  );
};
