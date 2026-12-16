import React, { useEffect, useState } from "react";
import { CheckCircle2, Database, HardDrive, Layers, Play, Search } from "lucide-react";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardContent, CardHeader, CardTitle } from "../../components/ui/Card";
import { Input, Select } from "../../components/ui/Input";
import { PageTransition, SectionHeader } from "../../components/ui/PageTransition";
import { apiRequest } from "../../lib/api";

export const DataCenterPage: React.FC = () => {
  const [overview, setOverview] = useState<any>(null);
  const [integrations, setIntegrations] = useState<any[]>([]);
  const [symbolsInput, setSymbolsInput] = useState(
    "MSFT,AAPL,NVDA,AMZN,GOOGL,META,JPM,LLY,XOM,WMT,SPY,QQQ"
  );
  const [sourceScope, setSourceScope] = useState("all");
  const [datasetName, setDatasetName] = useState("us_core12_daily");
  const [ragQuery, setRagQuery] = useState("DCF valuation cost of capital");
  const [ragResults, setRagResults] = useState<any>(null);
  const [duckSummary, setDuckSummary] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadAll = async () => {
    try {
      const [ov, intg] = await Promise.all([
        apiRequest<any>("/api/v1/data/overview"),
        apiRequest<any>("/api/v1/integrations"),
      ]);
      setOverview(ov);
      setIntegrations(intg.integrations || []);
    } catch (e: any) {
      setError(e.message);
    }
  };

  useEffect(() => {
    loadAll();
  }, []);

  const triggerIngestion = async () => {
    setBusy(true);
    setError(null);
    try {
      const syms = symbolsInput
        .split(",")
        .map((s) => s.trim().toUpperCase())
        .filter(Boolean);
      await apiRequest("/api/v1/data/ingestions", {
        method: "POST",
        body: JSON.stringify({
          source: sourceScope,
          symbols: syms,
          start_date: "2021-01-01",
          build_dataset_name: datasetName || null,
        }),
      });
      await loadAll();
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const inspectDatasetDuckDb = async (dsId: string) => {
    const res = await apiRequest<any>(`/api/v1/datasets/${dsId}/summary`);
    setDuckSummary(res);
  };

  const runRagSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!ragQuery.trim()) return;
    const res = await apiRequest<any>(
      `/api/v1/knowledge/search?q=${encodeURIComponent(ragQuery)}&top_k=4`
    );
    setRagResults(res);
  };

  return (
    <PageTransition>
      <SectionHeader
        badge="BRONZE / SILVER / GOLD PARQUET LAKEHOUSE"
        title="Data Governance, Tool Ecosystem & Knowledge RAG"
        subtitle="Versioned Parquet manifests · Automated quality gates · Real-time 10-tool probe · Obsidian + LanceDB/Okapi-BM25 retrieval"
      />

      <Card className="p-4 space-y-3.5 text-xs">
        <div className="flex items-center gap-2 text-sm font-semibold">
          <Database className="h-4 w-4 text-sky-400" /> Data Ingestion &amp; Gold Dataset Pipeline
        </div>
        <div className="grid grid-cols-1 gap-3 md:grid-cols-4">
          <label className="space-y-1">
            <span className="text-muted-foreground">Ingestion Scope</span>
            <Select
              value={sourceScope}
              onChange={(e) => setSourceScope(e.target.value)}
              className="font-mono"
            >
              <option value="all">ALL (SEC + FRED + Daily Bars + Gold Dataset)</option>
              <option value="sec_edgar">SEC EDGAR (Submissions &amp; XBRL Facts)</option>
              <option value="fred_alfred">FRED / ALFRED Macro Series</option>
              <option value="market_bars">Daily OHLCV Bars &amp; Corporate Actions</option>
            </Select>
          </label>
          <label className="space-y-1 md:col-span-2">
            <span className="text-muted-foreground">Symbols (Comma-separated)</span>
            <Input
              value={symbolsInput}
              onChange={(e) => setSymbolsInput(e.target.value)}
              className="font-mono uppercase"
            />
          </label>
          <label className="space-y-1">
            <span className="text-muted-foreground">Gold Dataset Name</span>
            <Input
              value={datasetName}
              onChange={(e) => setDatasetName(e.target.value)}
              className="font-mono"
            />
          </label>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border/60 pt-3">
          <span className="font-mono text-[11px] text-muted-foreground">
            Lakehouse: {overview?.storage_paths?.data_root} · Vault: {overview?.storage_paths?.obsidian_vault_path}
          </span>
          <Button variant="primary" size="sm" loading={busy} onClick={triggerIngestion}>
            <Play className="h-3.5 w-3.5" /> Run Ingestion Pipeline
          </Button>
        </div>
      </Card>

      {error && (
        <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-400">
          {error}
        </div>
      )}

      {/* 10+1 External Tool Live Probe Matrix */}
      <Card>
        <CardHeader>
          <CardTitle>
            <Layers className="h-4 w-4 text-emerald-400" />
            <span>Ten-Tool Ecosystem &amp; Knowledge Integration Verification</span>
          </CardTitle>
        </CardHeader>
        <CardContent>
          <div className="overflow-x-auto">
            <table className="aquila-table">
              <thead>
                <tr>
                  <th>Tool</th>
                  <th>Priority</th>
                  <th>Role in AQUILA</th>
                  <th>Verified Status</th>
                  <th>Detected Version</th>
                  <th>Endpoint / Local Path</th>
                </tr>
              </thead>
              <tbody>
                {integrations.map((it) => (
                  <tr key={it.code}>
                    <td className="font-semibold text-foreground">{it.name}</td>
                    <td>
                      <Badge variant={it.priority === "P0" ? "cyan" : "outline"}>
                        {it.priority}
                      </Badge>
                    </td>
                    <td className="text-muted-foreground">{it.role}</td>
                    <td>
                      <Badge
                        variant={
                          it.status === "AVAILABLE"
                            ? "emerald"
                            : it.status === "INSTALLED_NOT_VERIFIED"
                            ? "amber"
                            : "secondary"
                        }
                        pulse={it.status === "AVAILABLE"}
                      >
                        {it.status}
                      </Badge>
                    </td>
                    <td className="font-mono text-[11px]">{it.version || "—"}</td>
                    <td className="font-mono text-[11px] text-muted-foreground">
                      {it.endpoint_or_path}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </CardContent>
      </Card>

      {/* Gold Datasets (DuckDB) & Obsidian RAG Search */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>
              <HardDrive className="h-4 w-4 text-sky-400" />
              <span>Versioned Gold Parquet Datasets (DuckDB Analytics)</span>
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-xs">
            <div className="space-y-2">
              {(overview?.datasets || []).map((d: any) => (
                <div
                  key={d.dataset_id}
                  className="flex items-center justify-between rounded-xl border border-border/80 bg-background/50 p-3"
                >
                  <div>
                    <div className="font-mono font-bold text-sky-400">
                      {d.name} · {d.version}
                    </div>
                    <div className="mt-0.5 font-mono text-[11px] text-muted-foreground">
                      Rows: {d.row_count} · Symbols: {d.security_count} · {d.date_start} → {d.date_end}
                    </div>
                  </div>
                  <Button
                    variant="outline"
                    size="xs"
                    onClick={() => inspectDatasetDuckDb(d.dataset_id)}
                  >
                    DuckDB Scan
                  </Button>
                </div>
              ))}
            </div>

            {duckSummary && (
              <div className="rounded-xl border border-sky-500/25 bg-sky-500/[0.05] p-3">
                <div className="mb-1.5 font-mono text-[11px] font-semibold text-sky-400">
                  DuckDB Zero-Copy Scan ({duckSummary.version}):
                </div>
                <div className="max-h-44 overflow-auto">
                  <table className="aquila-table font-mono text-[11px]">
                    <thead>
                      <tr>
                        <th>Sym</th>
                        <th className="text-right">Bars</th>
                        <th className="text-right">First</th>
                        <th className="text-right">Last</th>
                      </tr>
                    </thead>
                    <tbody>
                      {(duckSummary.duckdb_symbol_summary || []).map((r: any) => (
                        <tr key={r.symbol}>
                          <td className="font-bold text-sky-400">{r.symbol}</td>
                          <td className="text-right">{r.bar_count}</td>
                          <td className="text-right">{r.first_date}</td>
                          <td className="text-right">{r.last_date}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>
              <Search className="h-4 w-4 text-purple-400" />
              <span>Obsidian + Local LanceDB / BM25 Knowledge Retrieval</span>
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-xs">
            <p className="text-[11px] text-muted-foreground">
              Strictly read-only document search over `D:\Economics-Finance`. Never substitutes for SQL numerical queries.
            </p>
            <form onSubmit={runRagSearch} className="flex gap-2">
              <Input
                value={ragQuery}
                onChange={(e) => setRagQuery(e.target.value)}
                placeholder="Search local finance notes & textbooks..."
              />
              <Button type="submit" variant="purple" size="sm">
                Search RAG
              </Button>
            </form>

            {ragResults && (
              <div className="max-h-56 overflow-auto space-y-2">
                <Badge variant="purple">Engine: {ragResults.engine}</Badge>
                {(ragResults.results || []).map((hit: any, i: number) => (
                  <div key={i} className="rounded-xl border border-border/80 bg-background/50 p-3 text-[11px]">
                    <div className="font-mono text-[10px] text-sky-400">{hit.source}</div>
                    <pre className="mt-1.5 whitespace-pre-wrap font-sans leading-relaxed text-muted-foreground">
                      {hit.snippet}
                    </pre>
                  </div>
                ))}
                {!ragResults.results?.length && (
                  <div className="text-muted-foreground">No matching document passages found.</div>
                )}
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Data Quality Audit Trail */}
      <Card>
        <CardHeader>
          <CardTitle>
            <CheckCircle2 className="h-4 w-4 text-emerald-400" />
            <span>Automated Data Quality Checks (`system.quality_checks`)</span>
          </CardTitle>
        </CardHeader>
        <CardContent>
          <div className="max-h-56 overflow-auto">
            <table className="aquila-table font-mono text-[11px]">
              <thead>
                <tr>
                  <th>Check Rule</th>
                  <th>Status</th>
                  <th className="text-right">Checked Rows</th>
                  <th className="text-right">Failed Rows</th>
                  <th className="text-right">Timestamp (UTC)</th>
                </tr>
              </thead>
              <tbody>
                {(overview?.quality_checks || []).slice(0, 25).map((c: any) => (
                  <tr key={c.check_id}>
                    <td className="font-medium text-foreground">{c.check_name}</td>
                    <td>
                      <Badge variant={c.status === "PASSED" ? "emerald" : "amber"}>
                        {c.status}
                      </Badge>
                    </td>
                    <td className="text-right">{c.checked_rows}</td>
                    <td className="text-right">{c.failed_rows}</td>
                    <td className="text-right text-muted-foreground">
                      {c.checked_at?.slice(0, 19).replace("T", " ")}Z
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </CardContent>
      </Card>
    </PageTransition>
  );
};
