import React from "react";
import { motion } from "framer-motion";
import { cn } from "../../lib/utils";

export interface TabOption<T extends string = string> {
  id: T;
  label: string;
  badge?: string | number;
  icon?: React.ComponentType<{ className?: string }>;
}

interface AnimatedTabsProps<T extends string = string> {
  tabs: readonly TabOption<T>[];
  activeTab: T;
  onChange: (id: T) => void;
  layoutId: string;
  className?: string;
  size?: "xs" | "sm";
}

export function AnimatedTabs<T extends string = string>({
  tabs,
  activeTab,
  onChange,
  layoutId,
  className,
  size = "sm",
}: AnimatedTabsProps<T>): React.ReactElement {
  return (
    <div
      className={cn(
        "inline-flex flex-wrap items-center gap-1 rounded-xl border border-border/80 bg-muted/65 p-1 backdrop-blur-md",
        className
      )}
    >
      {tabs.map((tab) => {
        const active = tab.id === activeTab;
        const Icon = tab.icon;
        return (
          <button
            key={tab.id}
            type="button"
            onClick={() => onChange(tab.id)}
            className={cn(
              "relative inline-flex items-center gap-1.5 rounded-lg font-medium transition-colors focus-visible:outline-none",
              size === "xs" ? "px-2.5 py-1 text-[11px]" : "px-3 py-1.5 text-xs",
              active ? "text-foreground" : "text-muted-foreground hover:text-foreground"
            )}
          >
            {active && (
              <motion.span
                layoutId={layoutId}
                transition={{ type: "spring", bounce: 0.16, duration: 0.38 }}
                className="absolute inset-0 rounded-lg border border-sky-400/35 bg-card shadow-[0_1px_0_0_rgba(255,255,255,0.12)_inset,0_4px_14px_-3px_rgba(14,165,233,0.28)]"
              />
            )}
            <span className="relative z-10 inline-flex items-center gap-1.5">
              {Icon && <Icon className={cn("h-3.5 w-3.5", active && "text-sky-400")} />}
              <span>{tab.label}</span>
              {tab.badge !== undefined && (
                <span
                  className={cn(
                    "rounded-full px-1.5 py-0.2 font-mono text-[10px]",
                    active
                      ? "bg-sky-500/20 text-sky-400"
                      : "bg-background/70 text-muted-foreground"
                  )}
                >
                  {tab.badge}
                </span>
              )}
            </span>
          </button>
        );
      })}
    </div>
  );
}
