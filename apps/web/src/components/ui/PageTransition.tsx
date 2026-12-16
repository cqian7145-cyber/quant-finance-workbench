import React from "react";
import { motion } from "framer-motion";
import { cn } from "../../lib/utils";

export const PageTransition: React.FC<{
  children: React.ReactNode;
  className?: string;
}> = ({ children, className }) => (
  <motion.div
    initial={{ opacity: 0, y: 8 }}
    animate={{ opacity: 1, y: 0 }}
    exit={{ opacity: 0, y: -6 }}
    transition={{ duration: 0.22, ease: [0.22, 1, 0.36, 1] }}
    className={cn("space-y-5 p-5 lg:p-6 max-w-[1640px] mx-auto", className)}
  >
    {children}
  </motion.div>
);

export const SectionHeader: React.FC<{
  badge?: string;
  title: string;
  subtitle?: React.ReactNode;
  actions?: React.ReactNode;
}> = ({ badge, title, subtitle, actions }) => (
  <div className="flex flex-wrap items-end justify-between gap-3 border-b border-border/75 pb-4">
    <div className="space-y-1">
      {badge && (
        <div className="inline-flex items-center gap-1.5 font-mono text-[10px] font-semibold uppercase tracking-[0.18em] text-sky-500 dark:text-sky-400">
          <span className="h-1.5 w-1.5 rounded-full bg-sky-400 shadow-[0_0_8px_rgba(56,189,248,0.8)]" />
          {badge}
        </div>
      )}
      <h1 className="text-xl font-semibold tracking-tight text-foreground">{title}</h1>
      {subtitle && <div className="text-xs text-muted-foreground">{subtitle}</div>}
    </div>
    {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
  </div>
);

export const Skeleton: React.FC<{ className?: string }> = ({ className }) => (
  <div
    className={cn(
      "relative overflow-hidden rounded-lg bg-muted/70 before:absolute before:inset-0 before:-translate-x-full before:animate-shimmer before:bg-gradient-to-r before:from-transparent before:via-white/10 before:to-transparent",
      className
    )}
  />
);
