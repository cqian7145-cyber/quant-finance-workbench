import React, { useEffect, useState } from "react";
import {
  BarChart3,
  Bot,
  Briefcase,
  Building2,
  ChevronLeft,
  ChevronRight,
  Cpu,
  Database,
  Filter,
  FlaskConical,
  LayoutDashboard,
  LineChart,
  Moon,
  PanelRightOpen,
  Search,
  ShieldCheck,
  Sun,
} from "lucide-react";
import { ResearchCopilotDrawer } from "../components/ResearchCopilotDrawer";
import { AiResearchPage } from "../features/ai-research/AiResearchPage";
import { BacktestPage } from "../features/backtest/BacktestPage";
import { CompanyPage } from "../features/company/CompanyPage";
import { DashboardPage } from "../features/dashboard/DashboardPage";
import { DataCenterPage } from "../features/data-center/DataCenterPage";
import { FactorLabPage } from "../features/factor-lab/FactorLabPage";
import { MarketPage } from "../features/market/MarketPage";
import { ModelLabPage } from "../features/model-lab/ModelLabPage";
import { PortfolioPage } from "../features/portfolio/PortfolioPage";
import { ScreenerPage } from "../features/screener/ScreenerPage";
import { apiRequest } from "../lib/api";

export type ModuleId =
  | "dashboard"
  | "market"
  | "company"
  | "screener"
  | "factor-lab"
  | "model-lab"
  | "backtest"
  | "portfolio"
  | "ai-research"
  | "data-center";

export const PRIMARY_NAV: { id: ModuleId; label: string; icon: React.ComponentType<any> }[] = [
  { id: "dashboard", label: "Dashboard", icon: LayoutDashboard },
  { id: "market", label: "Market", icon: BarChart3 },
  { id: "company", label: "Company", icon: Building2 },
  { id: "screener", label: "Screener", icon: Filter },
  { id: "factor-lab", label: "Factor Lab", icon: FlaskConical },
  { id: "model-lab", label: "Model Lab", icon: Cpu },
  { id: "backtest", label: "Backtest", icon: LineChart },
  { id: "portfolio", label: "Portfolio", icon: Briefcase },
  { id: "ai-research", label: "AI Research", icon: Bot },
  { id: "data-center", label: "Data & Knowledge", icon: Database },
];

export const App: React.FC = () => {
  const [activeModule, setActiveModule] = useState<ModuleId>("dashboard");
  const [activeSymbol, setActiveSymbol] = useState("MSFT");
  const [focusedReportId, setFocusedReportId] = useState<string | null>(null);
  const [dark, setDark] = useState(true);
  const [navCollapsed, setNavCollapsed] = useState(false);
  const [copilotOpen, setCopilotOpen] = useState(true);

  const [health, setHealth] = useState<any>(null);
  const [searchQuery, setSearchQuery] = useState("");
  const [searchHits, setSearchHits] = useState<any[]>([]);

  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
  }, [dark]);

  useEffect(() => {
    apiRequest<any>("/api/v1/health")
      .then(setHealth)
      .catch(() => setHealth({ status: "offline" }));
  }, [activeModule]);

  useEffect(() => {
    if (!searchQuery.trim()) {
      setSearchHits([]);
      return;
    }
    const timer = setTimeout(() => {
      apiRequest<any>(`/api/v1/securities/search?q=${encodeURIComponent(searchQuery)}&limit=8`)
        .then((res) => setSearchHits(res.results || []))
        .catch(() => setSearchHits([]));
    }, 150);
    return () => clearTimeout(timer);
  }, [searchQuery]);

  const jumpToCompany = (sym: string) => {
    setActiveSymbol(sym.toUpperCase());
    setActiveModule("company");
    setSearchQuery("");
    setSearchHits([]);
  };

  const jumpToReport = (reportId: string) => {
    setFocusedReportId(reportId);
    setActiveModule("ai-research");
  };

  return (
    <div className="flex h-screen flex-col overflow-hidden bg-slate-50 text-slate-900 dark:bg-slate-950 dark:text-slate-100">
      {/* Top Global Workstation Bar */}
      <header className="flex h-12 shrink-0 items-center justify-between border-b border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 px-4">
        <div className="flex items-center gap-4">
          <div className="flex items-center gap-2">
            <span className="rounded bg-sky-600 px-2 py-0.5 font-mono text-xs font-bold tracking-wider text-white">
              AQUILA
            </span>
            <span className="hidden text-xs font-medium text-slate-500 dark:text-slate-400 md:inline">
              US Equity Research &amp; Quant Workstation
            </span>
          </div>

          {/* Global Ticker / Company / CIK Search */}
          <div className="relative w-64 md:w-80">
            <div className="flex items-center rounded border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 px-2.5 py-1">
              <Search className="mr-2 h-3.5 w-3.5 text-slate-400" />
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Search Ticker (e.g. MSFT, FB), Name, CIK..."
                className="w-full bg-transparent text-xs outline-none"
              />
            </div>

            {searchHits.length > 0 && (
              <div className="absolute left-0 top-9 z-50 w-full rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 shadow-xl divide-y divide-slate-800/50">
                {searchHits.map((hit) => (
                  <button
                    key={hit.security_id}
                    onClick={() => jumpToCompany(hit.symbol)}
                    className="flex w-full items-center justify-between px-3 py-2 text-left text-xs hover:bg-slate-100 dark:hover:bg-slate-800"
                  >
                    <div>
                      <span className="font-mono font-bold text-sky-500">{hit.symbol}</span>{" "}
                      <span className="text-slate-600 dark:text-slate-300">{hit.company_name}</span>
                    </div>
                    <span className="font-mono text-[10px] text-slate-400">
                      {hit.exchange_code} · {hit.cik || hit.asset_type}
                    </span>
                  </button>
                ))}
              </div>
            )}
          </div>
        </div>

        <div className="flex items-center gap-3 text-xs">
          <span className="hidden items-center gap-1.5 rounded border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-1 font-mono text-[11px] text-emerald-400 lg:inline-flex">
            <ShieldCheck className="h-3.5 w-3.5" />
            RESEARCH &amp; SIMULATION ONLY
          </span>

          <span className="hidden font-mono text-[11px] text-slate-400 sm:inline">
            NY Session:{" "}
            <strong className="text-sky-400">{health?.market_session?.session_state || "CONNECTING"}</strong>
          </span>

          <button
            onClick={() => setDark(!dark)}
            className="rounded border border-slate-300 dark:border-slate-700 p-1.5 hover:bg-slate-100 dark:hover:bg-slate-800"
            title="Toggle Dark / Light Theme"
          >
            {dark ? <Sun className="h-3.5 w-3.5 text-amber-400" /> : <Moon className="h-3.5 w-3.5 text-slate-600" />}
          </button>

          {!copilotOpen && (
            <button
              onClick={() => setCopilotOpen(true)}
              className="inline-flex items-center gap-1 rounded border border-sky-500/40 px-2 py-1 text-xs text-sky-400 hover:bg-sky-500/10"
            >
              <PanelRightOpen className="h-3.5 w-3.5" /> Copilot
            </button>
          )}
        </div>
      </header>

      {/* Main 3-Pane Body */}
      <div className="flex flex-1 overflow-hidden">
        {/* Left Collapsible Primary Navigation (10 Modules) */}
        <nav
          aria-label="Primary Workstation Navigation"
          className={`flex shrink-0 flex-col justify-between border-r border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 transition-all ${
            navCollapsed ? "w-14" : "w-48"
          }`}
        >
          <div className="space-y-1 p-2">
            {PRIMARY_NAV.map((item) => {
              const Icon = item.icon;
              const active = activeModule === item.id;
              return (
                <button
                  key={item.id}
                  onClick={() => setActiveModule(item.id)}
                  className={`flex w-full items-center gap-2.5 rounded px-2.5 py-2 text-xs font-medium transition ${
                    active
                      ? "bg-sky-600 text-white"
                      : "text-slate-600 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800"
                  }`}
                >
                  <Icon className="h-4 w-4 shrink-0" />
                  {!navCollapsed && <span>{item.label}</span>}
                </button>
              );
            })}
          </div>

          <button
            onClick={() => setNavCollapsed(!navCollapsed)}
            className="flex items-center justify-center border-t border-slate-200 dark:border-slate-800 py-2.5 text-slate-400 hover:text-slate-200"
            title="Toggle Sidebar"
          >
            {navCollapsed ? <ChevronRight className="h-4 w-4" /> : <ChevronLeft className="h-4 w-4" />}
          </button>
        </nav>

        {/* Center Workspace */}
        <main className="flex-1 overflow-y-auto">
          {activeModule === "dashboard" && (
            <DashboardPage
              onSelectSymbol={jumpToCompany}
              onNavigate={(m) => setActiveModule(m as ModuleId)}
            />
          )}
          {activeModule === "market" && (
            <MarketPage dark={dark} onSelectCompany={jumpToCompany} />
          )}
          {activeModule === "company" && (
            <CompanyPage
              symbol={activeSymbol}
              dark={dark}
              onSelectSymbol={jumpToCompany}
              onOpenReport={jumpToReport}
            />
          )}
          {activeModule === "screener" && <ScreenerPage onSelectSymbol={jumpToCompany} />}
          {activeModule === "factor-lab" && <FactorLabPage dark={dark} />}
          {activeModule === "model-lab" && <ModelLabPage dark={dark} />}
          {activeModule === "backtest" && <BacktestPage dark={dark} />}
          {activeModule === "portfolio" && <PortfolioPage />}
          {activeModule === "ai-research" && <AiResearchPage focusedReportId={focusedReportId} />}
          {activeModule === "data-center" && <DataCenterPage />}
        </main>

        {/* Right Collapsible Research Copilot & Evidence Drawer */}
        {copilotOpen && (
          <ResearchCopilotDrawer
            activeSymbol={activeSymbol}
            onClose={() => setCopilotOpen(false)}
            onOpenFullReport={jumpToReport}
          />
        )}
      </div>

      {/* Bottom Status Bar */}
      <footer className="flex h-7 shrink-0 items-center justify-between border-t border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 px-4 font-mono text-[11px] text-slate-500 dark:text-slate-400">
        <div className="flex items-center gap-4">
          <span>
            API:{" "}
            <strong className={health?.status === "ok" ? "text-emerald-400" : "text-rose-400"}>
              {health?.status === "ok" ? "CONNECTED" : "OFFLINE"}
            </strong>
          </span>
          <span>DB Dialect: {health?.database?.dialect || "N/A"}</span>
          <span>
            Bars: {health?.counts?.daily_bars ?? 0} · XBRL Facts: {health?.counts?.financial_facts ?? 0} · Gold Datasets: {health?.counts?.datasets ?? 0}
          </span>
        </div>
        <div>AQUILA v1.0.0 · Local-First · Live Broker Execution Disabled</div>
      </footer>
    </div>
  );
};
