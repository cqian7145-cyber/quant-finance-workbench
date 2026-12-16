import React from "react";
import { motion } from "framer-motion";
import { ArrowUpRight } from "lucide-react";
import { SpotlightCard } from "./Card";
import { cn } from "../../lib/utils";

interface StatCardProps {
  label: string;
  value: React.ReactNode;
  subtext?: React.ReactNode;
  icon?: React.ComponentType<{ className?: string }>;
  accent?: "cyan" | "emerald" | "amber" | "rose" | "purple";
  valueClassName?: string;
  onClick?: () => void;
}

const ACCENT_ICON: Record<NonNullable<StatCardProps["accent"]>, string> = {
  cyan: "bg-sky-500/12 text-sky-500 dark:text-sky-400 border-sky-500/25",
  emerald: "bg-emerald-500/12 text-emerald-500 dark:text-emerald-400 border-emerald-500/25",
  amber: "bg-amber-500/12 text-amber-500 dark:text-amber-400 border-amber-500/25",
  rose: "bg-rose-500/12 text-rose-500 dark:text-rose-400 border-rose-500/25",
  purple: "bg-purple-500/12 text-purple-500 dark:text-purple-400 border-purple-500/25",
};

export const StatCard: React.FC<StatCardProps> = ({
  label,
  value,
  subtext,
  icon: Icon,
  accent = "cyan",
  valueClassName,
  onClick,
}) => {
  return (
    <SpotlightCard
      interactive={Boolean(onClick)}
      onClick={onClick}
      className="p-3.5"
    >
      <div className="flex items-start justify-between gap-2">
        <span className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
          {label}
        </span>
        {Icon ? (
          <span
            className={cn(
              "inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border",
              ACCENT_ICON[accent]
            )}
          >
            <Icon className="h-3.5 w-3.5" />
          </span>
        ) : onClick ? (
          <ArrowUpRight className="h-3.5 w-3.5 text-muted-foreground/60 transition-transform group-hover:translate-x-0.5 group-hover:-translate-y-0.5 group-hover:text-sky-400" />
        ) : null}
      </div>

      <motion.div
        initial={{ opacity: 0.7, y: 2 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.22 }}
        className={cn("mt-2 font-mono text-lg font-bold tracking-tight", valueClassName)}
      >
        {value}
      </motion.div>

      {subtext && (
        <div className="mt-1.5 flex items-center justify-between text-[11px] text-muted-foreground">
          {subtext}
        </div>
      )}
    </SpotlightCard>
  );
};
