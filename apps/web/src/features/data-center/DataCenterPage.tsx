import React, { useEffect, useState } from "react";
import { CheckCircle2, Database, HardDrive, Layers, Play, Search } from "lucide-react";
import { apiRequest } from "../../lib/api";

export const DataCenterPage: React.FC = () => {
  const [overview, setOverview] = useState<any>(null);
  const [integrations, setIntegrations] = useState<any[]>([]);
  const [symbolsInput, setSymbolsInput] = useState("MSFT,AAPL,NVDA,AMZN,GOOGL,META,JPM,LLY,XOM,WMT,SPY,QQQ");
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
    const res = await apiRequest<any>(`/api/v1/knowledge/search?q=${encodeURIComponent(ragQuery)}&top_k=4`);
    setRagResults(res);
  };

  return (
    <div className="space-y-5 p-5">
      <div className="border-b border-slate-200 dark:border-slate-800 pb-4">
        <h1 className="text-xl font-semibold">Data Governance, Tool Integrations &amp; Obsidian Knowledge</h1>
        <p className="text-xs text-slate-400">
          Bronze / Silver / Gold Parquet data lake · Automated quality gates · Real-time 10-tool integration probe · Obsidian + LanceDB/BM25 RAG search
        </p>
      </div>

      {/* Ingestion Job Launcher */}
      <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 p-4 space-y-3 text-xs">
        <h2 className="flex items-center gap-1.5 text-sm font-semibold">
          <Database className="h-4 w-4 text-sky-400" /> Data Ingestion &amp; Gold Dataset Builder
        </h2>
        <div className="grid grid-cols-1 gap-3 md:grid-cols-4">
          <label className="space-y-1">
            <span className="text-slate-400">Ingestion Scope</span>
            <select
              value={sourceScope}
              onChange={(e) => setSourceScope(e.target.value)}
              className="w-full rounded border border-slate-700 bg-slate-50 dark:bg-slate-900 px-2.5 py-1.5 font-mono"
            >
              <option value="all">ALL (SEC + FRED + Daily Bars + Gold Dataset)</option>
              <option value="sec_edgar">SEC EDGAR (Submissions &amp; XBRL Facts)</option>
              <option value="fred_alfred">FRED / ALFRED Macro Series</option>
              <option value="market_bars">Daily OHLCV Bars &amp; Corporate Actions</option>
            </select>
          </label>
          <label className="space-y-1 md:col-span-2">
            <span className="text-slate-400">Symbols (Comma-separated)</span>
            <input
              type="text"
              value={symbolsInput}
              onChange={(e) => setSymbolsInput(e.target.value)}
              className="w-full rounded border border-slate-700 bg-transparent px-2.5 py-1.5 font-mono uppercase"
            />
          </label>
          <label className="space-y-1">
            <span className="text-slate-400">Gold Dataset Name</span>
            <input
              type="text"
              value={datasetName}
              onChange={(e) => setDatasetName(e.target.value)}
              className="w-full rounded border border-slate-700 bg-transparent px-2.5 py-1.5 font-mono"
            />
          </label>
        </div>
        <div className="flex items-center justify-between">
          <span className="font-mono text-[11px] text-slate-400">
            Data Root: {overview?.storage_paths?.data_root} · Vault: {overview?.storage_paths?.obsidian_vault_path}
          </span>
          <button
            onClick={triggerIngestion}
            disabled={busy}
            className="inline-flex items-center gap-1.5 rounded bg-sky-600 px-4 py-1.5 font-medium text-white hover:bg-sky-500 disabled:opacity-50"
          >
            <Play className="h-3.5 w-3.5" /> {busy ? "Ingesting & Validating..." : "Run Ingestion Pipeline"}
          </button>
        </div>
      </div>

      {error && (
        <div className="rounded border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-400">{error}</div>
      )}

      {/* 10+1 External Tool Live Probe Matrix */}
      <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 p-4">
        <h2 className="mb-3 flex items-center gap-1.5 text-sm font-semibold">
          <Layers className="h-4 w-4 text-emerald-400" /> Ten-Tool Ecosystem &amp; Knowledge Integration Verification
        </h2>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-800 text-slate-400">
              <tr>
                <th className="py-1.5">Tool</th>
                <th className="py-1.5">Priority</th>
                <th className="py-1.5">Role in AQUILA</th>
                <th className="py-1.5">Verified Status</th>
                <th className="py-1.5">Detected Version</th>
                <th className="py-1.5">Endpoint / Local Path</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60">
              {integrations.map((it) => (
                <tr key={it.code}>
                  <td className="py-2 font-semibold">{it.name}</td>
                  <td className="py-2 font-mono">{it.priority}</td>
                  <td className="py-2 text-slate-400">{it.role}</td>
                  <td className="py-2 font-mono">
                    <span
                      className={`rounded px-2 py-0.5 text-[11px] ${
                        it.status === "AVAILABLE"
                          ? "bg-emerald-500/15 text-emerald-400"
                          : it.status === "INSTALLED_NOT_VERIFIED"
                          ? "bg-amber-500/15 text-amber-400"
                          : "bg-slate-700 text-slate-300"
                      }`}
                    >
                      {it.status}
                    </span>
                  </td>
                  <td className="py-2 font-mono text-[11px]">{it.version || "—"}</td>
                  <td className="py-2 font-mono text-[11px] text-slate-400">{it.endpoint_or_path}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Gold Datasets (DuckDB) & Obsidian RAG Search */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 p-4 space-y-3 text-xs">
          <h3 className="flex items-center gap-1.5 text-sm font-semibold">
            <HardDrive className="h-4 w-4 text-sky-400" /> Versioned Gold Parquet Datasets (DuckDB Analytics)
          </h3>
          <div className="space-y-2">
            {(overview?.datasets || []).map((d: any) => (
              <div
                key={d.dataset_id}
                className="flex items-center justify-between rounded border border-slate-800 p-2.5"
              >
                <div>
                  <div className="font-mono font-bold text-sky-400">
                    {d.name} · {d.version}
                  </div>
                  <div className="font-mono text-[11px] text-slate-400">
                    Rows: {d.row_count} · Symbols: {d.security_count} · {d.date_start} → {d.date_end}
                  </div>
                </div>
                <button
                  onClick={() => inspectDatasetDuckDb(d.dataset_id)}
                  className="rounded border border-sky-500/50 px-2.5 py-1 text-[11px] text-sky-400 hover:bg-sky-500/10"
                >
                  DuckDB Scan
                </button>
              </div>
            ))}
          </div>

          {duckSummary && (
            <div className="rounded bg-slate-100 dark:bg-slate-800/60 p-3">
              <div className="mb-1 font-mono text-[11px] font-semibold">
                DuckDB Zero-Copy Scan ({duckSummary.version}):
              </div>
              <div className="max-h-40 overflow-auto">
                <table className="w-full font-mono text-[11px]">
                  <thead>
                    <tr className="text-slate-400">
                      <th className="text-left">Sym</th>
                      <th className="text-right">Bars</th>
                      <th className="text-right">First</th>
                      <th className="text-right">Last</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(duckSummary.duckdb_symbol_summary || []).map((r: any) => (
                      <tr key={r.symbol}>
                        <td className="text-sky-400">{r.symbol}</td>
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
        </div>

        <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 p-4 space-y-3 text-xs">
          <h3 className="flex items-center gap-1.5 text-sm font-semibold">
            <Search className="h-4 w-4 text-purple-400" /> Obsidian + Local LanceDB / BM25 Knowledge Retrieval
          </h3>
          <p className="text-[11px] text-slate-400">
            Strictly read-only document search over `D:\Economics-Finance`. Never substitutes for SQL numerical queries.
          </p>
          <form onSubmit={runRagSearch} className="flex gap-2">
            <input
              type="text"
              value={ragQuery}
              onChange={(e) => setRagQuery(e.target.value)}
              placeholder="Search local finance notes & textbooks..."
              className="flex-1 rounded border border-slate-700 bg-transparent px-2.5 py-1.5"
            />
            <button
              type="submit"
              className="rounded bg-purple-600 px-3 py-1.5 font-medium text-white hover:bg-purple-500"
            >
              Search RAG
            </button>
          </form>

          {ragResults && (
            <div className="space-y-2 max-h-52 overflow-auto">
              <div className="font-mono text-[10px] text-slate-400">Engine: {ragResults.engine}</div>
              {(ragResults.results || []).map((hit: any, i: number) => (
                <div key={i} className="rounded border border-slate-800 p-2.5 text-[11px]">
                  <div className="font-mono text-[10px] text-sky-400">{hit.source}</div>
                  <pre className="mt-1 whitespace-pre-wrap font-sans text-slate-300">{hit.snippet}</pre>
                </div>
              ))}
              {!ragResults.results?.length && (
                <div className="text-slate-400">No matching document passages found.</div>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Data Quality Audit Trail */}
      <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 p-4">
        <h3 className="mb-2 flex items-center gap-1.5 text-xs font-semibold">
          <CheckCircle2 className="h-4 w-4 text-emerald-400" /> Automated Data Quality Checks (`system.quality_checks`)
        </h3>
        <div className="max-h-56 overflow-auto">
          <table className="w-full text-left font-mono text-[11px]">
            <thead className="border-b border-slate-800 text-slate-400">
              <tr>
                <th className="py-1">Check Rule</th>
                <th className="py-1">Status</th>
                <th className="py-1 text-right">Checked Rows</th>
                <th className="py-1 text-right">Failed Rows</th>
                <th className="py-1 text-right">Timestamp (UTC)</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/50">
              {(overview?.quality_checks || []).slice(0, 25).map((c: any) => (
                <tr key={c.check_id}>
                  <td className="py-1">{c.check_name}</td>
                  <td className={c.status === "PASSED" ? "text-emerald-400" : "text-amber-400"}>{c.status}</td>
                  <td className="py-1 text-right">{c.checked_rows}</td>
                  <td className="py-1 text-right">{c.failed_rows}</td>
                  <td className="py-1 text-right text-slate-400">{c.checked_at?.slice(0, 19).replace("T", " ")}Z</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
