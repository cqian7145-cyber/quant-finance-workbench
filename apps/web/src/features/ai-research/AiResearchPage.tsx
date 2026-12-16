import React, { useEffect, useState } from "react";
import { BookCheck, CheckCircle2, ExternalLink, FileSpreadsheet, Settings2, Shield, Sparkles } from "lucide-react";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardContent, CardHeader, CardTitle, SpotlightCard } from "../../components/ui/Card";
import { Input, Select, Textarea } from "../../components/ui/Input";
import { PageTransition, SectionHeader } from "../../components/ui/PageTransition";
import { apiRequest } from "../../lib/api";

interface Props {
  focusedReportId?: string | null;
  aiEngine?: any;
  onOpenAiSettings?: () => void;
}

export const AiResearchPage: React.FC<Props> = ({
  focusedReportId,
  aiEngine,
  onOpenAiSettings,
}) => {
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
      const res = await apiRequest<any>(
        `/api/v1/reports/${activeReport.report_id}/export-obsidian`,
        {
          method: "POST",
          body: JSON.stringify({ overwrite: false }),
        }
      );
      setExportMsg(`Exported to Obsidian Vault: ${res.obsidian_path}`);
      await loadList();
    } catch (e: any) {
      setError(e.message);
    }
  };

  const sp = activeReport?.structured_payload || {};

  return (
    <PageTransition>
      <SectionHeader
        badge="EVIDENCE-BACKED MULTI-AGENT ORCHESTRATOR"
        title="AI Research Director & Gemini Synthesis"
        subtitle="Read-only tool sandbox · Separates Facts, Calculations, Hypotheses, Bull/Bear Cases & Unknowns · SHA-256 Evidence Ledger & Obsidian export"
        actions={
          onOpenAiSettings && (
            <Button
              variant={aiEngine?.configured ? "secondary" : "outline"}
              size="sm"
              onClick={onOpenAiSettings}
            >
              <Settings2 className="h-3.5 w-3.5 text-sky-400" />
              {aiEngine?.configured
                ? `Engine: ${aiEngine.provider.toUpperCase()} (${aiEngine.model})`
                : "Configure Gemini API Key"}
            </Button>
          )
        }
      />

      <Card className="p-4 space-y-3.5 text-xs">
        <div className="grid grid-cols-1 gap-3 md:grid-cols-4">
          <label className="space-y-1">
            <span className="text-muted-foreground">Subject Symbol</span>
            <Input
              value={symbol}
              onChange={(e) => setSymbol(e.target.value.toUpperCase())}
              className="font-mono uppercase"
            />
          </label>
          <label className="space-y-1">
            <span className="text-muted-foreground">PIT As-of Cutoff (Optional)</span>
            <Input
              type="date"
              value={asOfDate}
              onChange={(e) => setAsOfDate(e.target.value)}
              className="font-mono"
            />
          </label>
          <label className="space-y-1">
            <span className="text-muted-foreground">Orchestrator Engine</span>
            <Select
              value={engine}
              onChange={(e) => setEngine(e.target.value)}
              className="font-mono"
            >
              <option value="research_director">AQUILA Research Director (Read-Only Evidence Tools)</option>
              <option value="tradingagents">Research Director + TradingAgents CLI Adapter</option>
            </Select>
          </label>
          <div className="flex items-end">
            <Button variant="primary" size="sm" loading={busy} onClick={runResearch} className="w-full">
              <Sparkles className="h-3.5 w-3.5" /> Launch AI Research
            </Button>
          </div>
        </div>

        <Textarea
          rows={2}
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
        />

        <div className="flex flex-wrap items-center gap-1.5 pt-1 text-[11px] text-muted-foreground">
          <Shield className="h-3.5 w-3.5 text-emerald-400" />
          <span>Whitelisted Read-Only Tools ({tools.length}):</span>
          {tools.map((t) => (
            <Badge key={t.name} variant="outline" className="text-[10px]">
              {t.name}
            </Badge>
          ))}
        </div>
      </Card>

      {error && (
        <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-400">
          {error}
        </div>
      )}
      {exportMsg && (
        <div className="rounded-xl border border-emerald-500/40 bg-emerald-500/10 p-3 text-xs text-emerald-400">
          {exportMsg}
        </div>
      )}

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        {/* Report Sidebar List */}
        <div className="space-y-2.5 lg:col-span-3">
          <div className="px-1 font-mono text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
            Research Dossiers ({reports.length})
          </div>
          {reports.map((r) => {
            const selected = activeReport?.report_id === r.report_id;
            return (
              <SpotlightCard
                key={r.report_id}
                interactive
                onClick={async () => {
                  const det = await apiRequest<any>(`/api/v1/reports/${r.report_id}`);
                  setActiveReport(det);
                }}
                className={`p-3 text-xs ${
                  selected ? "border-sky-400/60 bg-sky-500/[0.08]" : ""
                }`}
              >
                <div className="flex items-center justify-between">
                  <span className="font-mono font-bold text-sky-400">{r.subject_symbol}</span>
                  <Badge variant={r.status === "APPROVED" ? "emerald" : "amber"}>
                    {r.status}
                  </Badge>
                </div>
                <div className="mt-1.5 line-clamp-2 font-medium text-foreground">{r.title}</div>
                <div className="mt-1 font-mono text-[10px] text-muted-foreground">
                  As-of: {r.as_of_date}
                </div>
              </SpotlightCard>
            );
          })}
        </div>

        {/* Structured Dossier & Evidence Table */}
        {activeReport && (
          <div className="space-y-4 lg:col-span-9">
            <Card className="p-5 space-y-4 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border/70 pb-3.5">
                <div className="space-y-1">
                  <h2 className="text-base font-semibold text-foreground">{activeReport.title}</h2>
                  <div className="flex flex-wrap items-center gap-2 font-mono text-[11px] text-muted-foreground">
                    <span>ID: {activeReport.report_id.slice(0, 12)}</span>
                    <Badge variant={activeReport.status === "APPROVED" ? "emerald" : "amber"}>
                      {activeReport.status}
                    </Badge>
                    <Badge variant="cyan">
                      Evidence Citations: {activeReport.evidence?.length || 0}
                    </Badge>
                    {sp.ai_engine && (
                      <Badge variant="purple">Synthesizer: {sp.ai_engine}</Badge>
                    )}
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  {activeReport.status !== "APPROVED" && (
                    <Button variant="emerald" size="sm" onClick={approveReport}>
                      <CheckCircle2 className="h-3.5 w-3.5" /> Approve Draft
                    </Button>
                  )}
                  <Button variant="outline" size="sm" onClick={exportToObsidian}>
                    <BookCheck className="h-3.5 w-3.5" /> Export to Obsidian
                  </Button>
                </div>
              </div>

              {sp.llm_warning && (
                <div className="rounded-xl border border-amber-500/35 bg-amber-500/10 p-3 text-[11.5px] text-amber-300">
                  {sp.llm_warning}
                </div>
              )}

              <div className="rounded-xl border border-sky-500/25 bg-sky-500/[0.06] p-3.5 leading-relaxed text-foreground/95">
                <strong className="text-sky-400">Executive Synthesis:</strong> {sp.summary}
              </div>

              <div className="grid grid-cols-1 gap-3.5 md:grid-cols-2">
                <div className="rounded-xl border border-border/80 bg-background/50 p-3.5 space-y-2">
                  <div className="font-semibold text-emerald-400">
                    Verified Regulatory &amp; Macro Facts
                  </div>
                  {(sp.facts || []).map((f: any) => (
                    <div key={f.claim_id} className="text-[11.5px] leading-relaxed text-muted-foreground">
                      <code className="font-semibold text-sky-400">[{f.claim_id}]</code> {f.text}{" "}
                      {f.source_url && (
                        <a
                          href={f.source_url}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex items-center gap-0.5 text-sky-400 underline"
                        >
                          URL <ExternalLink className="h-3 w-3" />
                        </a>
                      )}
                    </div>
                  ))}
                </div>

                <div className="rounded-xl border border-border/80 bg-background/50 p-3.5 space-y-2">
                  <div className="font-semibold text-sky-400">
                    Reproducible AQUILA Calculations
                  </div>
                  {(sp.calculations || []).map((c: any) => (
                    <div key={c.claim_id} className="text-[11.5px] leading-relaxed text-muted-foreground">
                      <code className="font-semibold text-amber-400">[{c.claim_id}]</code> {c.text}
                    </div>
                  ))}
                </div>

                <div className="rounded-xl border border-border/80 bg-background/50 p-3.5 space-y-1.5">
                  <div className="font-semibold text-indigo-400">Hypotheses &amp; Bull Case</div>
                  {[...(sp.hypotheses || []), ...(sp.bull_case || [])].map((h: string, i: number) => (
                    <div key={i} className="text-[11.5px] leading-relaxed text-muted-foreground">
                      • {h}
                    </div>
                  ))}
                </div>

                <div className="rounded-xl border border-border/80 bg-background/50 p-3.5 space-y-1.5">
                  <div className="font-semibold text-rose-400">
                    Counter-Evidence, Risks &amp; Unknowns
                  </div>
                  {[...(sp.bear_case || []), ...(sp.unknowns || [])].map((r: string, i: number) => (
                    <div key={i} className="text-[11.5px] leading-relaxed text-muted-foreground">
                      • {r}
                    </div>
                  ))}
                </div>
              </div>

              {/* Auditable Evidence Table */}
              <div className="pt-1">
                <h3 className="mb-2 flex items-center gap-1.5 font-semibold">
                  <FileSpreadsheet className="h-3.5 w-3.5 text-amber-400" />
                  <span>Evidence Ledger (`ai.research_evidence`) &amp; Tool Audit (`ai.tool_calls`)</span>
                </h3>
                <div className="max-h-52 overflow-auto">
                  <table className="aquila-table font-mono text-[11px]">
                    <thead>
                      <tr>
                        <th>Claim ID</th>
                        <th>Category</th>
                        <th>Source Type</th>
                        <th>Doc / Accession</th>
                        <th>SHA-256 Prefix</th>
                      </tr>
                    </thead>
                    <tbody>
                      {(activeReport.evidence || []).map((ev: any) => (
                        <tr key={ev.evidence_id}>
                          <td className="font-semibold text-sky-400">{ev.claim_id}</td>
                          <td>
                            <Badge variant={ev.claim_category === "FACT" ? "emerald" : "amber"}>
                              {ev.claim_category}
                            </Badge>
                          </td>
                          <td>{ev.source_type}</td>
                          <td className="text-muted-foreground">{ev.source_document_id || "—"}</td>
                          <td className="text-muted-foreground">{ev.content_hash?.slice(0, 12)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                <div className="mt-3 flex flex-wrap gap-1.5">
                  {(activeReport.tool_calls || []).map((tc: any, idx: number) => (
                    <Badge key={idx} variant="secondary">
                      {tc.tool_name} ({tc.duration_ms}ms · {tc.status})
                    </Badge>
                  ))}
                </div>
              </div>
            </Card>
          </div>
        )}
      </div>
    </PageTransition>
  );
};
