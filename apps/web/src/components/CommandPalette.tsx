import React, { useEffect, useRef, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { ArrowRight, Building2, Command, CornerDownLeft, Search } from "lucide-react";
import { apiRequest } from "../lib/api";

export interface NavCommandItem {
  id: string;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
}

interface CommandPaletteProps {
  open: boolean;
  onClose: () => void;
  modules: NavCommandItem[];
  onSelectModule: (id: string) => void;
  onSelectSymbol: (symbol: string) => void;
}

export const CommandPalette: React.FC<CommandPaletteProps> = ({
  open,
  onClose,
  modules,
  onSelectModule,
  onSelectSymbol,
}) => {
  const [query, setQuery] = useState("");
  const [securities, setSecurities] = useState<any[]>([]);
  const [activeIndex, setActiveIndex] = useState(0);
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (open) {
      setQuery("");
      setActiveIndex(0);
      setTimeout(() => inputRef.current?.focus(), 20);
    }
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const timer = setTimeout(() => {
      apiRequest<any>(`/api/v1/securities/search?q=${encodeURIComponent(query)}&limit=8`)
        .then((res) => setSecurities(res.results || []))
        .catch(() => setSecurities([]));
    }, 110);
    return () => clearTimeout(timer);
  }, [query, open]);

  const filteredModules = modules.filter((m) =>
    !query.trim() ? true : m.label.toLowerCase().includes(query.trim().toLowerCase())
  );

  const combinedItems = [
    ...securities.map((s) => ({ kind: "security" as const, data: s })),
    ...filteredModules.map((m) => ({ kind: "module" as const, data: m })),
  ];

  useEffect(() => {
    setActiveIndex(0);
  }, [query]);

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "Escape") {
      e.preventDefault();
      onClose();
      return;
    }
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setActiveIndex((prev) => (combinedItems.length ? (prev + 1) % combinedItems.length : 0));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActiveIndex((prev) =>
        combinedItems.length ? (prev - 1 + combinedItems.length) % combinedItems.length : 0
      );
    } else if (e.key === "Enter" && combinedItems[activeIndex]) {
      e.preventDefault();
      const target = combinedItems[activeIndex];
      if (target.kind === "security") {
        onSelectSymbol(target.data.symbol);
      } else {
        onSelectModule(target.data.id);
      }
      onClose();
    }
  };

  return (
    <AnimatePresence>
      {open && (
        <div className="fixed inset-0 z-50 flex items-start justify-center pt-[13vh] px-4">
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.16 }}
            onClick={onClose}
            className="fixed inset-0 bg-slate-950/70 backdrop-blur-sm"
          />

          <motion.div
            role="dialog"
            aria-modal="true"
            aria-label="Global Workstation Command Palette"
            initial={{ opacity: 0, scale: 0.96, y: -10 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.97, y: -8 }}
            transition={{ type: "spring", bounce: 0.14, duration: 0.3 }}
            onKeyDown={handleKeyDown}
            className="relative z-10 w-full max-w-xl overflow-hidden rounded-2xl border border-sky-500/25 bg-popover/95 shadow-[0_24px_64px_-12px_rgba(0,0,0,0.8),0_0_32px_-8px_rgba(56,189,248,0.22)] backdrop-blur-xl"
          >
            {/* Input Bar */}
            <div className="flex items-center border-b border-border/80 px-4 py-3">
              <Search className="mr-3 h-4 w-4 shrink-0 text-sky-400" />
              <input
                ref={inputRef}
                type="text"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Jump to US Equity (MSFT, NVDA, FB), SEC CIK, or Workstation Module..."
                className="w-full bg-transparent text-sm text-foreground placeholder:text-muted-foreground outline-none"
              />
              <kbd className="ml-2 rounded border border-border bg-muted px-1.5 py-0.5 font-mono text-[10px] text-muted-foreground">
                ESC
              </kbd>
            </div>

            {/* Results */}
            <div className="max-h-[380px] overflow-y-auto p-2 space-y-2">
              {securities.length > 0 && (
                <div>
                  <div className="px-2.5 py-1 font-mono text-[10px] font-semibold uppercase tracking-widest text-muted-foreground">
                    US Securities &amp; Benchmarks
                  </div>
                  <div className="space-y-0.5">
                    {securities.map((sec, i) => {
                      const selected = i === activeIndex;
                      return (
                        <button
                          key={sec.security_id}
                          type="button"
                          onMouseEnter={() => setActiveIndex(i)}
                          onClick={() => {
                            onSelectSymbol(sec.symbol);
                            onClose();
                          }}
                          className={`flex w-full items-center justify-between rounded-lg px-3 py-2 text-left text-xs transition-colors ${
                            selected
                              ? "bg-sky-500/15 text-foreground border border-sky-500/30"
                              : "border border-transparent text-muted-foreground hover:text-foreground"
                          }`}
                        >
                          <div className="flex items-center gap-2.5">
                            <Building2 className="h-3.5 w-3.5 text-sky-400 shrink-0" />
                            <span className="font-mono font-bold text-sky-400">{sec.symbol}</span>
                            <span className="truncate font-medium text-foreground">{sec.company_name}</span>
                          </div>
                          <div className="flex items-center gap-2 font-mono text-[10px] text-muted-foreground">
                            <span>{sec.exchange_code}</span>
                            {sec.cik && <span>CIK {sec.cik}</span>}
                            {selected && <CornerDownLeft className="h-3 w-3 text-sky-400" />}
                          </div>
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}

              {filteredModules.length > 0 && (
                <div>
                  <div className="px-2.5 py-1 font-mono text-[10px] font-semibold uppercase tracking-widest text-muted-foreground">
                    Workstation Modules
                  </div>
                  <div className="space-y-0.5">
                    {filteredModules.map((mod, idx) => {
                      const globalIdx = securities.length + idx;
                      const selected = globalIdx === activeIndex;
                      const Icon = mod.icon;
                      return (
                        <button
                          key={mod.id}
                          type="button"
                          onMouseEnter={() => setActiveIndex(globalIdx)}
                          onClick={() => {
                            onSelectModule(mod.id);
                            onClose();
                          }}
                          className={`flex w-full items-center justify-between rounded-lg px-3 py-2 text-left text-xs transition-colors ${
                            selected
                              ? "bg-sky-500/15 text-foreground border border-sky-500/30"
                              : "border border-transparent text-muted-foreground hover:text-foreground"
                          }`}
                        >
                          <div className="flex items-center gap-2.5">
                            <Icon className="h-3.5 w-3.5 text-indigo-400" />
                            <span className="font-medium text-foreground">{mod.label}</span>
                          </div>
                          <ArrowRight className={`h-3.5 w-3.5 ${selected ? "text-sky-400" : "opacity-30"}`} />
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}

              {combinedItems.length === 0 && (
                <div className="py-8 text-center text-xs text-muted-foreground">
                  No matching securities or modules for "{query}".
                </div>
              )}
            </div>

            {/* Footer Hints */}
            <div className="flex items-center justify-between border-t border-border/80 bg-muted/40 px-4 py-2 font-mono text-[10px] text-muted-foreground">
              <span className="inline-flex items-center gap-1.5">
                <Command className="h-3 w-3 text-sky-400" /> AQUILA Quick Command
              </span>
              <span>↑↓ Navigate · ↵ Open · Ctrl+K Toggle</span>
            </div>
          </motion.div>
        </div>
      )}
    </AnimatePresence>
  );
};
