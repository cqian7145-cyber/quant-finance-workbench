import React, { useEffect, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { Download, Filter, Plus, Trash2 } from "lucide-react";
import { AnimatedTabs } from "../../components/ui/AnimatedTabs";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardContent, CardHeader, CardTitle } from "../../components/ui/Card";
import { Input, Select } from "../../components/ui/Input";
import { PageTransition, SectionHeader } from "../../components/ui/PageTransition";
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
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const runScreener = async (save = false) => {
    setBusy(true);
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
    } finally {
      setBusy(false);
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
    const lines = rows.map((r: any) => cols.map((c) => JSON.stringify(r[c] ?? "")).join(","));
    downloadTextFile(
      `aquila_screener_${new Date().toISOString().slice(0, 10)}.csv`,
      [header, ...lines].join("\n")
    );
  };

  return (
    <PageTransition>
      <SectionHeader
        badge="WHITELISTED SQL PARAMETER ENGINE"
        title="Quantitative & Fundamental Equity Screener"
        subtitle="Strict field/operator security whitelist · Zero arbitrary SQL · Explicit static vs historical PIT constituent disclosure"
        actions={
          <Button variant="outline" size="sm" onClick={exportCsv}>
            <Download className="h-3.5 w-3.5" /> Export CSV
          </Button>
        }
      />

      <Card className="p-4 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3 text-xs">
          <div className="flex items-center gap-3">
            <span className="font-medium text-muted-foreground">Logical Combinator:</span>
            <AnimatedTabs
              layoutId="screener-logic-tabs"
              size="xs"
              activeTab={logic}
              onChange={setLogic}
              tabs={[
                { id: "AND", label: "ALL (AND)" },
                { id: "OR", label: "ANY (OR)" },
              ]}
            />
          </div>

          <label className="inline-flex cursor-pointer items-center gap-2 text-xs text-muted-foreground">
            <input
              type="checkbox"
              checked={onlyWithPrices}
              onChange={(e) => setOnlyWithPrices(e.target.checked)}
              className="rounded border-border accent-sky-500"
            />
            <span>Require ingested daily bars</span>
          </label>
        </div>

        <div className="space-y-2">
          <AnimatePresence initial={false}>
            {rules.map((rule, idx) => (
              <motion.div
                key={idx}
                initial={{ opacity: 0, height: 0 }}
                animate={{ opacity: 1, height: "auto" }}
                exit={{ opacity: 0, height: 0 }}
                className="flex flex-wrap items-center gap-2.5 text-xs"
              >
                <Select
                  value={rule.field}
                  onChange={(e) => {
                    const copy = [...rules];
                    copy[idx] = { ...rule, field: e.target.value };
                    setRules(copy);
                  }}
                  className="w-48 font-mono"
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
                </Select>

                <Select
                  value={rule.operator}
                  onChange={(e) => {
                    const copy = [...rules];
                    copy[idx] = { ...rule, operator: e.target.value };
                    setRules(copy);
                  }}
                  className="w-28 font-mono"
                >
                  {["gt", "gte", "lt", "lte", "eq", "neq"].map((op) => (
                    <option key={op} value={op}>
                      {op}
                    </option>
                  ))}
                </Select>

                <Input
                  type="text"
                  value={rule.value}
                  onChange={(e) => {
                    const copy = [...rules];
                    copy[idx] = { ...rule, value: e.target.value };
                    setRules(copy);
                  }}
                  className="w-40 font-mono"
                />

                <Button
                  variant="ghost"
                  size="xs"
                  onClick={() => setRules(rules.filter((_, i) => i !== idx))}
                  className="hover:text-rose-400"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </Button>
              </motion.div>
            ))}
          </AnimatePresence>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border/60 pt-3">
          <Button
            variant="outline"
            size="sm"
            onClick={() => setRules([...rules, { field: "roe", operator: "gt", value: "0.10" }])}
          >
            <Plus className="h-3.5 w-3.5" /> Add Filter Condition
          </Button>

          <div className="flex items-center gap-2">
            <Input
              type="text"
              placeholder="Optional snapshot label..."
              value={saveName}
              onChange={(e) => setSaveName(e.target.value)}
              className="w-48"
            />
            <Button
              variant="primary"
              size="sm"
              loading={busy}
              onClick={() => runScreener(Boolean(saveName.trim()))}
            >
              <Filter className="h-3.5 w-3.5" /> Execute Screener
            </Button>
          </div>
        </div>
      </Card>

      {error && (
        <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-400">
          {error}
        </div>
      )}

      {result && (
        <Card>
          <CardHeader className="flex-row flex-wrap items-center justify-between gap-2 space-y-0">
            <CardTitle>
              <span>Matched Securities</span>
              <Badge variant="cyan">{result.match_count}</Badge>
              <Badge variant="outline">Dataset: {result.dataset_version}</Badge>
            </CardTitle>
            <span className="text-[11px] text-amber-400">{result.universe_disclosure}</span>
          </CardHeader>
          <CardContent>
            <div className="overflow-x-auto">
              <table className="aquila-table font-mono">
                <thead>
                  <tr>
                    <th>Symbol</th>
                    <th>Company</th>
                    <th>Sector</th>
                    <th className="text-right">Close</th>
                    <th className="text-right">20D Ret</th>
                    <th className="text-right">60D Ret</th>
                    <th className="text-right">20D Vol</th>
                    <th className="text-right">Market Cap</th>
                    <th className="text-right">PE (PIT)</th>
                    <th className="text-right">ROE (PIT)</th>
                    <th className="text-right">Rev YoY</th>
                  </tr>
                </thead>
                <tbody>
                  {(result.results || []).map((r: any) => (
                    <tr
                      key={r.security_id}
                      onClick={() => onSelectSymbol(r.symbol)}
                      className="cursor-pointer"
                    >
                      <td className="font-bold text-sky-400">{r.symbol}</td>
                      <td className="font-sans font-medium text-foreground">{r.company_name}</td>
                      <td className="font-sans text-muted-foreground">{r.sector}</td>
                      <td className="text-right font-semibold">{fmtCurrency(r.latest_close)}</td>
                      <td className={`text-right ${gainColorClass(r.return_20d)}`}>
                        {fmtPercent(r.return_20d)}
                      </td>
                      <td className={`text-right ${gainColorClass(r.return_60d)}`}>
                        {fmtPercent(r.return_60d)}
                      </td>
                      <td className="text-right">{fmtPercent(r.volatility_20d, 1, false)}</td>
                      <td className="text-right">{fmtCurrency(r.market_cap)}</td>
                      <td className="text-right">{fmtNumber(r.pe_ratio, 1, "x")}</td>
                      <td className="text-right">{fmtPercent(r.roe, 1, false)}</td>
                      <td className={`text-right ${gainColorClass(r.revenue_growth_yoy)}`}>
                        {fmtPercent(r.revenue_growth_yoy)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </CardContent>
        </Card>
      )}
    </PageTransition>
  );
};
