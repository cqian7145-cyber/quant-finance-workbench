import React, { useEffect, useState } from "react";
import { Download, Filter, Plus, Trash2 } from "lucide-react";
import { apiRequest } from "../../lib/api";
import { downloadTextFile, fmtCurrency, fmtNumber, fmtPercent, gainColorClass } from "../../lib/format";

interface Rule {
  field: string;
  operator: string;
  value: string;
}

export const ScreenerPage: React.FC<{ onSelectSymbol: (sym: string) => void }> = ({ onSelectSymbol }) => {
  const [logic, setLogic] = useState<"AND" | "OR">("AND");
  const [onlyWithPrices, setOnlyWithPrices] = useState(true);
  const [saveName, setSaveName] = useState("");
  const [rules, setRules] = useState<Rule[]>([
    { field: "latest_close", operator: "gt", value: "20" },
  ]);
  const [result, setResult] = useState<any>(null);
  const [error, setError] = useState<string | null>(null);

  const runScreener = async (save = false) => {
    setError(null);
    try {
      const parsedRules = rules.map((r) => {
        const isStringField = ["symbol", "asset_type", "sector", "exchange_code"].includes(r.field);
        return {
          field: r.field,
          operator: r.operator,
          value: isStringField ? r.value : Number(r.value),
        };
      });
      const res = await apiRequest<any>("/api/v1/screeners", {
        method: "POST",
        body: JSON.stringify({
          universe_code: "US_CORE_50_STATIC",
          logic,
          only_with_prices: onlyWithPrices,
          rules: parsedRules,
          save_name: save && saveName.trim() ? saveName.trim() : null,
        }),
      });
      setResult(res);
    } catch (e: any) {
      setError(e.message);
    }
  };

  useEffect(() => {
    runScreener(false);
  }, []);

  const exportCsv = () => {
    const rows = result?.results || [];
    if (!rows.length) return;
    const cols = [
      "symbol",
      "company_name",
      "sector",
      "latest_close",
      "return_20d",
      "return_60d",
      "volatility_20d",
      "market_cap",
      "pe_ratio",
      "roe",
      "revenue_growth_yoy",
    ];
    const header = cols.join(",");
    const lines = rows.map((r: any) =>
      cols.map((c) => JSON.stringify(r[c] ?? "")).join(",")
    );
    downloadTextFile(`aquila_screener_${new Date().toISOString().slice(0, 10)}.csv`, [header, ...lines].join("\n"));
  };

  return (
    <div className="space-y-5 p-5">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 dark:border-slate-800 pb-4">
        <div>
          <h1 className="text-xl font-semibold">Parameterized Equity Screener</h1>
          <p className="text-xs text-slate-400">
            Strict backend field/operator whitelist · Zero arbitrary SQL execution · Explicit static vs PIT universe disclosure
          </p>
        </div>
        <button
          onClick={exportCsv}
          className="inline-flex items-center gap-1.5 rounded border border-slate-300 dark:border-slate-700 px-3 py-1.5 text-xs hover:bg-slate-800"
        >
          <Download className="h-3.5 w-3.5" /> Export CSV
        </button>
      </div>

      <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 p-4 space-y-3">
        <div className="flex flex-wrap items-center gap-3 text-xs">
          <span className="font-semibold">Combinator:</span>
          {(["AND", "OR"] as const).map((op) => (
            <button
              key={op}
              onClick={() => setLogic(op)}
              className={`rounded px-2.5 py-1 font-mono ${
                logic === op ? "bg-sky-600 text-white" : "bg-slate-100 dark:bg-slate-800"
              }`}
            >
              {op}
            </button>
          ))}
          <label className="inline-flex items-center gap-1.5 ml-3">
            <input
              type="checkbox"
              checked={onlyWithPrices}
              onChange={(e) => setOnlyWithPrices(e.target.checked)}
            />
            <span>Only ingested daily bars</span>
          </label>
        </div>

        <div className="space-y-2">
          {rules.map((rule, idx) => (
            <div key={idx} className="flex flex-wrap items-center gap-2 text-xs">
              <select
                value={rule.field}
                onChange={(e) => {
                  const copy = [...rules];
                  copy[idx] = { ...rule, field: e.target.value };
                  setRules(copy);
                }}
                className="rounded border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 px-2.5 py-1.5 font-mono"
              >
                {[
                  "latest_close",
                  "return_20d",
                  "return_60d",
                  "volatility_20d",
                  "dollar_volume",
                  "market_cap",
                  "pe_ratio",
                  "pb_ratio",
                  "roe",
                  "revenue_growth_yoy",
                  "gross_margin",
                  "net_margin",
                  "sector",
                ].map((f) => (
                  <option key={f} value={f}>
                    {f}
                  </option>
                ))}
              </select>

              <select
                value={rule.operator}
                onChange={(e) => {
                  const copy = [...rules];
                  copy[idx] = { ...rule, operator: e.target.value };
                  setRules(copy);
                }}
                className="rounded border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 px-2.5 py-1.5 font-mono"
              >
                {["gt", "gte", "lt", "lte", "eq", "neq"].map((op) => (
                  <option key={op} value={op}>
                    {op}
                  </option>
                ))}
              </select>

              <input
                type="text"
                value={rule.value}
                onChange={(e) => {
                  const copy = [...rules];
                  copy[idx] = { ...rule, value: e.target.value };
                  setRules(copy);
                }}
                className="w-36 rounded border border-slate-300 dark:border-slate-700 bg-transparent px-2.5 py-1.5 font-mono"
              />

              <button
                onClick={() => setRules(rules.filter((_, i) => i !== idx))}
                className="rounded p-1.5 text-slate-400 hover:text-rose-400"
              >
                <Trash2 className="h-3.5 w-3.5" />
              </button>
            </div>
          ))}
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 pt-2">
          <button
            onClick={() => setRules([...rules, { field: "roe", operator: "gt", value: "0.10" }])}
            className="inline-flex items-center gap-1 rounded border border-slate-700 px-2.5 py-1 text-xs hover:bg-slate-800"
          >
            <Plus className="h-3.5 w-3.5" /> Add Condition
          </button>

          <div className="flex items-center gap-2">
            <input
              type="text"
              placeholder="Optional snapshot name..."
              value={saveName}
              onChange={(e) => setSaveName(e.target.value)}
              className="rounded border border-slate-700 bg-transparent px-2.5 py-1 text-xs"
            />
            <button
              onClick={() => runScreener(Boolean(saveName.trim()))}
              className="inline-flex items-center gap-1.5 rounded bg-sky-600 px-3.5 py-1.5 text-xs font-medium text-white hover:bg-sky-500"
            >
              <Filter className="h-3.5 w-3.5" /> Execute Screener
            </button>
          </div>
        </div>
      </div>

      {error && (
        <div className="rounded border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-400">{error}</div>
      )}

      {result && (
        <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 p-4">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2 text-xs text-slate-400">
            <span>
              Matches: <strong className="font-mono text-slate-100">{result.match_count}</strong> · Dataset Version:{" "}
              <code className="font-mono text-sky-400">{result.dataset_version}</code>
            </span>
            <span className="text-[11px] text-amber-400">{result.universe_disclosure}</span>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-200 dark:border-slate-800 text-slate-400">
                <tr>
                  <th className="py-2">Symbol</th>
                  <th className="py-2">Company</th>
                  <th className="py-2">Sector</th>
                  <th className="py-2 text-right">Close</th>
                  <th className="py-2 text-right">20D Ret</th>
                  <th className="py-2 text-right">60D Ret</th>
                  <th className="py-2 text-right">20D Vol</th>
                  <th className="py-2 text-right">Market Cap</th>
                  <th className="py-2 text-right">PE (PIT)</th>
                  <th className="py-2 text-right">ROE (PIT)</th>
                  <th className="py-2 text-right">Rev YoY</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200/60 dark:divide-slate-800/70 font-mono">
                {(result.results || []).map((r: any) => (
                  <tr
                    key={r.security_id}
                    onClick={() => onSelectSymbol(r.symbol)}
                    className="cursor-pointer hover:bg-slate-50 dark:hover:bg-slate-800/50"
                  >
                    <td className="py-2 font-bold text-sky-400">{r.symbol}</td>
                    <td className="py-2 font-sans">{r.company_name}</td>
                    <td className="py-2 font-sans text-slate-400">{r.sector}</td>
                    <td className="py-2 text-right">{fmtCurrency(r.latest_close)}</td>
                    <td className={`py-2 text-right ${gainColorClass(r.return_20d)}`}>{fmtPercent(r.return_20d)}</td>
                    <td className={`py-2 text-right ${gainColorClass(r.return_60d)}`}>{fmtPercent(r.return_60d)}</td>
                    <td className="py-2 text-right">{fmtPercent(r.volatility_20d, 1, false)}</td>
                    <td className="py-2 text-right">{fmtCurrency(r.market_cap)}</td>
                    <td className="py-2 text-right">{fmtNumber(r.pe_ratio, 1, "x")}</td>
                    <td className="py-2 text-right">{fmtPercent(r.roe, 1, false)}</td>
                    <td className={`py-2 text-right ${gainColorClass(r.revenue_growth_yoy)}`}>
                      {fmtPercent(r.revenue_growth_yoy)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
};
