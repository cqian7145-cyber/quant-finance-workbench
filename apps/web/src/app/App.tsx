import React, { useEffect, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import {
  BarChart3,
  Bot,
  Briefcase,
  Building2,
  ChevronLeft,
  ChevronRight,
  Command,
  Cpu,
  Database,
  Filter,
  FlaskConical,
  LayoutDashboard,
  LineChart,
  Moon,
  PanelRightOpen,
  Search,
  Settings2,
  ShieldCheck,
  Sparkles,
  Sun,
} from "lucide-react";
import { AiConfigModal } from "../components/AiConfigModal";
import { CommandPalette } from "../components/CommandPalette";
import { ResearchCopilotDrawer } from "../components/ResearchCopilotDrawer";
import { Badge } from "../components/ui/Badge";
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
import { readUrlState, writeUrlState } from "../lib/router";
import type { HealthResponse, ModuleId } from "../lib/types";

export type { ModuleId };

export const PRIMARY_NAV: {
  id: ModuleId;
  label: string;
  group: string;
  icon: React.ComponentType<{ className?: string }>;
}[] = [
  { id: "dashboard", label: "Dashboard", group: "TERMINAL", icon: LayoutDashboard },
  { id: "market", label: "Market", group: "TERMINAL", icon: BarChart3 },
  { id: "company", label: "Company", group: "TERMINAL", icon: Building2 },
  { id: "screener", label: "Screener", group: "TERMINAL", icon: Filter },
  { id: "factor-lab", label: "Factor Lab", group: "QUANT LAB", icon: FlaskConical },
  { id: "model-lab", label: "Model Lab", group: "QUANT LAB", icon: Cpu },
  { id: "backtest", label: "Backtest", group: "QUANT LAB", icon: LineChart },
  { id: "portfolio", label: "Portfolio", group: "SIMULATION", icon: Briefcase },
  { id: "ai-research", label: "AI Research", group: "INTELLIGENCE", icon: Bot },
  { id: "data-center", label: "Data & Knowledge", group: "INTELLIGENCE", icon: Database },
];

export const App: React.FC = () => {
  const initialUrl = readUrlState();
  const [activeModule, setActiveModuleState] = useState<ModuleId>(initialUrl.module);
  const [activeSymbol, setActiveSymbolState] = useState<string>(initialUrl.symbol);
  const [focusedReportId, setFocusedReportIdState] = useState<string | null>(initialUrl.reportId);
  const [dark, setDark] = useState(true);
  const [navCollapsed, setNavCollapsed] = useState(false);
  const [copilotOpen, setCopilotOpen] = useState(true);
  const [commandOpen, setCommandOpen] = useState(false);
  const [aiModalOpen, setAiModalOpen] = useState(false);

  const [health, setHealth] = useState<HealthResponse | null>(null);

  const setActiveModule = (mod: ModuleId) => {
    setActiveModuleState(mod);
    writeUrlState({
      module: mod,
      tab: mod === "company" ? readUrlState().tab : null,
      reportId: mod === "ai-research" ? focusedReportId : null,
    });
  };

  const refreshHealth = () => {
    apiRequest<HealthResponse>("/api/v1/health")
      .then(setHealth)
      .catch(() => setHealth({ status: "offline" }));
  };

  useEffect(() => {
    const onPopState = () => {
      const st = readUrlState();
      setActiveModuleState(st.module);
      setActiveSymbolState(st.symbol);
      setFocusedReportIdState(st.reportId);
    };
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, []);

  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
  }, [dark]);

  useEffect(() => {
    refreshHealth();
  }, [activeModule]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setCommandOpen((prev) => !prev);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const jumpToCompany = (sym: string) => {
    const cleanSym = sym.trim().toUpperCase();
    setActiveSymbolState(cleanSym);
    setActiveModuleState("company");
    writeUrlState({ module: "company", symbol: cleanSym, reportId: null });
  };

  const jumpToReport = (reportId: string) => {
    setFocusedReportIdState(reportId);
    setActiveModuleState("ai-research");
    writeUrlState({ module: "ai-research", reportId });
  };

  const activeNavObj = PRIMARY_NAV.find((n) => n.id === activeModule);

  return (
    <div className="flex h-screen flex-col overflow-hidden bg-background text-foreground">
      {/* Global Command Palette (Ctrl+K / Cmd+K) */}
      <CommandPalette
        open={commandOpen}
        onClose={() => setCommandOpen(false)}
        modules={PRIMARY_NAV}
        onSelectModule={(id) => setActiveModule(id as ModuleId)}
        onSelectSymbol={jumpToCompany}
      />

      {/* Google Gemini & AI Engine Settings Modal */}
      <AiConfigModal
        open={aiModalOpen}
        onClose={() => setAiModalOpen(false)}
        onUpdated={refreshHealth}
      />

      {/* Top Glassmorphic Workstation Header */}
      <header className="relative z-30 flex h-13 shrink-0 items-center justify-between border-b border-border/80 bg-card/80 px-4 py-2 backdrop-blur-xl">
        <div className="flex items-center gap-4">
          {/* Brand Emblem + Breadcrumb */}
          <div className="flex items-center gap-2.5">
            <div className="relative flex h-8 w-8 items-center justify-center rounded-lg border border-sky-400/40 bg-gradient-to-br from-sky-500/25 via-indigo-500/20 to-slate-900 shadow-glow-cyan">
              <svg viewBox="0 0 24 24" className="h-4 w-4 text-sky-400" fill="none" stroke="currentColor" strokeWidth="2">
                <path d="M12 3L3 19h5.5L12 12.5 15.5 19H21L12 3z" strokeLinejoin="round" />
              </svg>
            </div>
            <div className="flex flex-col">
              <div className="flex items-center gap-1.5">
                <span className="font-mono text-xs font-bold tracking-[0.18em] text-foreground">
                  AQUILA
                </span>
                <span className="rounded bg-sky-500/15 px-1.5 py-0.2 font-mono text-[9.5px] font-semibold text-sky-400">
                  v1.3
                </span>
              </div>
              <span className="hidden font-mono text-[10px] text-muted-foreground md:inline">
                WORKSTATION / <span className="text-sky-400">{activeNavObj?.label.toUpperCase()}</span>
              </span>
            </div>
          </div>

          {/* Sleek shadcn Command Bar Trigger */}
          <button
            type="button"
            onClick={() => setCommandOpen(true)}
            className="group flex h-8 w-60 items-center justify-between rounded-lg border border-border/90 bg-background/60 px-3 text-xs text-muted-foreground shadow-inner transition hover:border-sky-500/45 hover:text-foreground md:w-80"
          >
            <span className="inline-flex items-center gap-2 truncate">
              <Search className="h-3.5 w-3.5 text-sky-400 transition-transform group-hover:scale-110" />
              <span>Search Ticker (MSFT, NVDA), CIK, Module...</span>
            </span>
            <kbd className="inline-flex items-center gap-0.5 rounded border border-border bg-muted/80 px-1.5 py-0.5 font-mono text-[10px] text-muted-foreground">
              <Command className="h-2.5 w-2.5" />K
            </kbd>
          </button>
        </div>

        <div className="flex items-center gap-2.5 text-xs">
          <button
            type="button"
            onClick={() => setAiModalOpen(true)}
            title="Configure Google Gemini API Key & Model"
            className={`inline-flex h-8 items-center gap-1.5 rounded-lg border px-2.5 font-mono text-[11px] transition ${
              health?.ai_engine?.configured
                ? "border-sky-400/45 bg-sky-500/12 text-sky-400 shadow-glow-cyan hover:bg-sky-500/20"
                : "border-amber-500/40 bg-amber-500/10 text-amber-400 hover:bg-amber-500/20"
            }`}
          >
            <Sparkles className="h-3.5 w-3.5" />
            <span>
              {health?.ai_engine?.configured
                ? `Gemini: ${health.ai_engine.model}`
                : "Set Gemini API Key"}
            </span>
            <Settings2 className="h-3 w-3 opacity-70" />
          </button>

          <Badge variant="emerald" pulse className="hidden xl:inline-flex">
            <ShieldCheck className="h-3 w-3" />
            RESEARCH &amp; SIMULATION ONLY
          </Badge>

          <Badge variant="cyan" className="hidden sm:inline-flex">
            NY: {health?.market_session?.session_state || "CONNECTING"}
          </Badge>

          <motion.button
            whileTap={{ scale: 0.92 }}
            onClick={() => setDark(!dark)}
            className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-border/80 bg-background/60 transition hover:border-sky-500/40 hover:bg-accent"
            title="Toggle Dark / Light Theme"
          >
            {dark ? (
              <Sun className="h-3.5 w-3.5 text-amber-400" />
            ) : (
              <Moon className="h-3.5 w-3.5 text-slate-600" />
            )}
          </motion.button>

          {!copilotOpen && (
            <motion.button
              whileTap={{ scale: 0.95 }}
              onClick={() => setCopilotOpen(true)}
              className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-sky-500/40 bg-sky-500/10 px-2.5 text-xs font-medium text-sky-400 hover:bg-sky-500/20"
            >
              <PanelRightOpen className="h-3.5 w-3.5" /> Copilot
            </motion.button>
          )}
        </div>
      </header>

      {/* Main 3-Pane Workstation Body */}
      <div className="flex flex-1 overflow-hidden">
        {/* Left Collapsible Primary Navigation */}
        <motion.nav
          aria-label="Primary Workstation Navigation"
          animate={{ width: navCollapsed ? 60 : 204 }}
          transition={{ type: "spring", bounce: 0.12, duration: 0.32 }}
          className="flex shrink-0 flex-col justify-between border-r border-border/80 bg-card/70 backdrop-blur-xl"
        >
          <div className="flex-1 overflow-y-auto px-2.5 py-3 space-y-1">
            {PRIMARY_NAV.map((item, idx) => {
              const Icon = item.icon;
              const active = activeModule === item.id;
              const showGroupHeader =
                !navCollapsed && (idx === 0 || PRIMARY_NAV[idx - 1].group !== item.group);

              return (
                <React.Fragment key={item.id}>
                  {showGroupHeader && (
                    <div className="px-2.5 pt-2.5 pb-1 font-mono text-[9.5px] font-semibold uppercase tracking-[0.16em] text-muted-foreground/70">
                      {item.group}
                    </div>
                  )}
                  <button
                    type="button"
                    onClick={() => setActiveModule(item.id)}
                    title={navCollapsed ? item.label : undefined}
                    className={`group relative flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-xs font-medium transition-colors ${
                      active
                        ? "text-foreground"
                        : "text-muted-foreground hover:text-foreground hover:bg-accent/50"
                    }`}
                  >
                    {active && (
                      <motion.span
                        layoutId="aquila-sidebar-active-pill"
                        transition={{ type: "spring", bounce: 0.16, duration: 0.38 }}
                        className="absolute inset-0 rounded-lg border border-sky-400/30 bg-gradient-to-r from-sky-500/20 via-sky-500/10 to-transparent shadow-[0_0_20px_-6px_rgba(56,189,248,0.45)]"
                      />
                    )}
                    {active && (
                      <motion.span
                        layoutId="aquila-sidebar-laser"
                        transition={{ type: "spring", bounce: 0.16, duration: 0.38 }}
                        className="absolute left-0 top-1.5 bottom-1.5 w-[3px] rounded-r-full bg-sky-400 shadow-[0_0_10px_rgba(56,189,248,0.95)]"
                      />
                    )}
                    <Icon
                      className={`relative z-10 h-4 w-4 shrink-0 transition-colors ${
                        active ? "text-sky-400" : "group-hover:text-sky-400/80"
                      }`}
                    />
                    {!navCollapsed && (
                      <span className="relative z-10 truncate">{item.label}</span>
                    )}
                  </button>
                </React.Fragment>
              );
            })}
          </div>

          <button
            onClick={() => setNavCollapsed(!navCollapsed)}
            className="flex items-center justify-center border-t border-border/80 py-2.5 text-muted-foreground transition hover:bg-accent/50 hover:text-foreground"
            title="Toggle Sidebar"
          >
            {navCollapsed ? <ChevronRight className="h-4 w-4" /> : <ChevronLeft className="h-4 w-4" />}
          </button>
        </motion.nav>

        {/* Center Workspace */}
        <main className="aquila-grid-bg flex-1 overflow-y-auto">
          <AnimatePresence mode="wait">
            <motion.div
              key={`${activeModule}-${activeModule === "company" ? activeSymbol : ""}`}
              initial={{ opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -6 }}
              transition={{ duration: 0.2, ease: [0.22, 1, 0.36, 1] }}
            >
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
              {activeModule === "ai-research" && (
                <AiResearchPage
                  activeSymbol={activeSymbol}
                  focusedReportId={focusedReportId}
                  aiEngine={health?.ai_engine}
                  onOpenAiSettings={() => setAiModalOpen(true)}
                />
              )}
              {activeModule === "data-center" && <DataCenterPage />}
            </motion.div>
          </AnimatePresence>
        </main>

        {/* Right Collapsible Research Copilot & Evidence Drawer */}
        <AnimatePresence>
          {copilotOpen && (
            <ResearchCopilotDrawer
              activeSymbol={activeSymbol}
              aiEngine={health?.ai_engine}
              onOpenAiSettings={() => setAiModalOpen(true)}
              onClose={() => setCopilotOpen(false)}
              onOpenFullReport={jumpToReport}
            />
          )}
        </AnimatePresence>
      </div>

      {/* Precision Telemetry Status Footer */}
      <footer className="flex h-7 shrink-0 items-center justify-between border-t border-border/80 bg-card/85 px-4 font-mono text-[10.5px] text-muted-foreground backdrop-blur-md">
        <div className="flex items-center gap-4">
          <span
            className="inline-flex items-center gap-1.5"
            title="Connection between React Web UI (5173) and local Python FastAPI Quant Server (127.0.0.1:8000)"
          >
            <span
              className={`h-1.5 w-1.5 rounded-full ${
                health?.status === "ok"
                  ? "bg-emerald-400 shadow-[0_0_8px_rgba(52,211,153,0.9)]"
                  : "bg-rose-400"
              }`}
            />
            Local Backend API:{" "}
            <strong className={health?.status === "ok" ? "text-emerald-400" : "text-rose-400"}>
              {health?.status === "ok" ? "CONNECTED" : "OFFLINE"}
            </strong>
          </span>

          <button
            type="button"
            onClick={() => setAiModalOpen(true)}
            className="inline-flex items-center gap-1.5 hover:underline"
            title="Click to configure Google Gemini API Key"
          >
            <span>AI LLM:</span>
            <strong className={health?.ai_engine?.configured ? "text-sky-400" : "text-amber-400"}>
              {health?.ai_engine?.configured
                ? `${health.ai_engine.provider.toUpperCase()} (${health.ai_engine.model})`
                : "LOCAL RULE MODE (Click to Set Gemini Key)"}
            </strong>
          </button>

          <span className="hidden lg:inline">
            DB: {health?.database?.dialect || "N/A"}
            {health?.database?.wal_enabled ? " (WAL)" : ""}
          </span>
          <span className="hidden md:inline">
            Bars: <strong className="text-foreground">{health?.counts?.daily_bars ?? 0}</strong> · XBRL:{" "}
            <strong className="text-foreground">{health?.counts?.financial_facts ?? 0}</strong> · Datasets:{" "}
            <strong className="text-foreground">{health?.counts?.datasets ?? 0}</strong>
          </span>
        </div>
        <div>AQUILA v1.3.0 · Local-First · Live Broker Execution Disabled</div>
      </footer>
    </div>
  );
};
