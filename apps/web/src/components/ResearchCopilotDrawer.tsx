import React, { useEffect, useState } from "react";
import { motion } from "framer-motion";
import { ArrowUpRight, CheckCircle2, ExternalLink, PanelRightClose, ShieldCheck, Sparkles, Terminal } from "lucide-react";
import { apiRequest } from "../lib/api";
import type { AiEngineStatus, ResearchReportDetail } from "../lib/types";
import { AnimatedTabs } from "./ui/AnimatedTabs";
import { Badge } from "./ui/Badge";
import { Button } from "./ui/Button";
import { Textarea } from "./ui/Input";

interface Props {
  activeSymbol: string;
  aiEngine?: AiEngineStatus;
  onOpenAiSettings?: () => void;
  onClose: () => void;
  onOpenFullReport: (reportId: string) => void;
}

export const ResearchCopilotDrawer: React.FC<Props> = ({
  activeSymbol,
  aiEngine,
  onOpenAiSettings,
  onClose,
  onOpenFullReport,
}) => {
  const [question, setQuestion] = useState(
    "Summarize latest SEC XBRL TTM fundamentals, 10-K risk excerpts, macro rate backdrop, and key bear-case risks."
  );
  const [latestReport, setLatestReport] = useState<ResearchReportDetail | null>(null);
  const [tab, setTab] = useState<"evidence" | "tools">("evidence");
  const [busy, setBusy] = useState(false);

  const loadLatestForSymbol = async (sym: string) => {
    try {
      const res = await apiRequest<{ reports?: { report_id: string; subject_symbol?: string }[] }>(
        `/api/v1/reports?symbol=${encodeURIComponent(sym)}`
      );
      const matching = (res.reports || []).find(
        (r) => !r.subject_symbol || r.subject_symbol.toUpperCase() === sym.toUpperCase()
      );
      if (matching) {
        const det = await apiRequest<ResearchReportDetail>(`/api/v1/reports/${matching.report_id}`);
        setLatestReport(det);
      } else {
        setLatestReport(null);
      }
    } catch {
      setLatestReport(null);
    }
  };

  // Automatically synchronize Copilot evidence stream whenever `activeSymbol` changes!
  useEffect(() => {
    loadLatestForSymbol(activeSymbol);
  }, [activeSymbol]);

  const runQuickCopilot = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      const res = await apiRequest<{ report?: ResearchReportDetail }>("/api/v1/research/runs", {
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

  const citAudit = latestReport?.structured_payload?.citation_audit;

  return (
    <motion.aside
      initial={{ x: 24, opacity: 0 }}
      animate={{ x: 0, opacity: 1 }}
      exit={{ x: 24, opacity: 0 }}
      transition={{ duration: 0.22, ease: [0.22, 1, 0.36, 1] }}
      className="flex h-full w-80 xl:w-[340px] shrink-0 flex-col border-l border-border/80 bg-card/75 backdrop-blur-xl text-xs"
    >
      {/* Header */}
      <div className="flex items-center justify-between border-b border-border/75 px-4 py-3">
        <div className="flex items-center gap-2">
          <span className="inline-flex h-6 w-6 items-center justify-center rounded-md border border-sky-500/30 bg-sky-500/15 text-sky-400 shadow-glow-cyan">
            <Sparkles className="h-3.5 w-3.5" />
          </span>
          <div>
            <div className="font-semibold leading-none">Research Copilot</div>
            <div className="mt-0.5 font-mono text-[10px] text-muted-foreground">
              Active Ticker: <span className="font-bold text-sky-400">{activeSymbol}</span>
            </div>
          </div>
        </div>
        <button
          onClick={onClose}
          className="rounded-md p-1 text-muted-foreground transition hover:bg-accent hover:text-foreground"
          title="Collapse Copilot"
        >
          <PanelRightClose className="h-4 w-4" />
        </button>
      </div>

      {/* Prompt Form */}
      <form onSubmit={runQuickCopilot} className="border-b border-border/75 p-3.5 space-y-2.5">
        <Textarea
          rows={2}
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          className="resize-none text-xs"
        />
        <Button type="submit" variant="primary" size="sm" loading={busy} className="w-full">
          <Sparkles className="h-3.5 w-3.5" />
          {busy ? "Running L3 Read-Only Audit..." : `Audit ${activeSymbol} Evidence`}
        </Button>
        <div className="flex items-center justify-between text-[10.5px] text-muted-foreground">
          <span className="inline-flex items-center gap-1 text-emerald-500 dark:text-emerald-400">
            <ShieldCheck className="h-3 w-3" /> L3 Read-only tools
          </span>
          {onOpenAiSettings && (
            <button
              type="button"
              onClick={onOpenAiSettings}
              className={`font-mono underline ${
                aiEngine?.configured ? "text-sky-400" : "text-amber-400"
              }`}
            >
              {aiEngine?.configured ? `Gemini (${aiEngine.model})` : "Connect Gemini API →"}
            </button>
          )}
        </div>
      </form>

      {/* Sliding Segmented Tabs */}
      <div className="px-3.5 pt-3">
        <AnimatedTabs
          layoutId="copilot-drawer-tabs"
          size="xs"
          className="w-full grid grid-cols-2"
          activeTab={tab}
          onChange={setTab}
          tabs={[
            {
              id: "evidence",
              label: "Evidence",
              badge: latestReport?.evidence?.length || 0,
            },
            {
              id: "tools",
              label: "Tool Audit",
              badge: latestReport?.tool_calls?.length || 0,
            },
          ]}
        />
      </div>

      {/* Stream Body */}
      <div className="flex-1 overflow-y-auto p-3.5 space-y-2.5">
        {latestReport ? (
          <>
            <div className="rounded-xl border border-sky-500/25 bg-sky-500/[0.06] p-3">
              <div className="flex items-center justify-between">
                <Badge variant="cyan">{latestReport.subject_symbol} Brief</Badge>
                <div className="flex items-center gap-1.5">
                  {citAudit?.integrity_passed && (
                    <span
                      className="inline-flex items-center gap-0.5 font-mono text-[9.5px] text-emerald-400"
                      title="Deterministic Citation Verifier confirmed zero hallucinated claim IDs"
                    >
                      <CheckCircle2 className="h-3 w-3" /> Verified
                    </span>
                  )}
                  <span className="font-mono text-[10px] text-muted-foreground">
                    {latestReport.status}
                  </span>
                </div>
              </div>
              <p className="mt-2 text-[11.5px] leading-relaxed text-foreground/90 line-clamp-4">
                {latestReport.structured_payload?.summary}
              </p>
              <button
                onClick={() => onOpenFullReport(latestReport.report_id)}
                className="mt-2 inline-flex items-center gap-1 text-[11px] font-semibold text-sky-400 hover:underline"
              >
                Inspect Structured Dossier <ArrowUpRight className="h-3 w-3" />
              </button>
            </div>

            {tab === "evidence"
              ? (latestReport.evidence || []).map((ev, idx) => (
                  <motion.div
                    key={ev.evidence_id}
                    initial={{ opacity: 0, y: 6 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ delay: Math.min(idx * 0.03, 0.2) }}
                    className="rounded-xl border border-border/80 bg-background/50 p-2.5 text-[11px] transition hover:border-sky-500/35"
                  >
                    <div className="flex items-center justify-between gap-1">
                      <code className="font-mono text-[10px] font-semibold text-sky-400">
                        {ev.claim_id}
                      </code>
                      <Badge variant={ev.claim_category === "FACT" ? "emerald" : "amber"}>
                        {ev.claim_category}
                      </Badge>
                    </div>
                    <div className="mt-1.5 leading-relaxed text-muted-foreground">
                      {ev.claim_text}
                    </div>
                    {ev.source_url && (
                      <a
                        href={ev.source_url}
                        target="_blank"
                        rel="noreferrer"
                        className="mt-1.5 inline-flex items-center gap-1 font-mono text-[10px] text-sky-400 hover:underline"
                      >
                        Official Source <ExternalLink className="h-2.5 w-2.5" />
                      </a>
                    )}
                  </motion.div>
                ))
              : (latestReport.tool_calls || []).map((tc, idx) => (
                  <motion.div
                    key={idx}
                    initial={{ opacity: 0, y: 5 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ delay: Math.min(idx * 0.03, 0.2) }}
                    className="rounded-xl border border-border/80 bg-background/50 p-2.5 font-mono text-[10.5px]"
                  >
                    <div className="flex items-center justify-between">
                      <span className="inline-flex items-center gap-1.5 font-semibold text-sky-400">
                        <Terminal className="h-3 w-3" /> {tc.tool_name}
                      </span>
                      <span className="text-emerald-400">{tc.duration_ms}ms</span>
                    </div>
                    <div className="mt-1 truncate text-[10px] text-muted-foreground">
                      {JSON.stringify(tc.arguments_summary)}
                    </div>
                  </motion.div>
                ))}
          </>
        ) : (
          <div className="rounded-xl border border-dashed border-border p-6 text-center text-muted-foreground">
            No evidence dossier generated for <strong className="font-mono text-sky-400">{activeSymbol}</strong> yet.
            Click <strong>Audit {activeSymbol} Evidence</strong> above to run a read-only regulatory &amp; macro check.
          </div>
        )}
      </div>
    </motion.aside>
  );
};
