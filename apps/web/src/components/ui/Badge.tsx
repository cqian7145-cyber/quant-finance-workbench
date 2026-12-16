import React from "react";
import { cn } from "../../lib/utils";

export type BadgeVariant =
  | "default"
  | "secondary"
  | "outline"
  | "cyan"
  | "emerald"
  | "amber"
  | "rose"
  | "purple";

interface BadgeProps extends React.HTMLAttributes<HTMLSpanElement> {
  variant?: BadgeVariant;
  pulse?: boolean;
}

const VARIANT_STYLES: Record<BadgeVariant, string> = {
  default: "bg-primary/15 text-sky-600 dark:text-sky-300 border-sky-500/30",
  secondary: "bg-secondary text-secondary-foreground border-border/80",
  outline: "bg-transparent text-muted-foreground border-border",
  cyan: "bg-sky-500/12 text-sky-600 dark:text-sky-300 border-sky-500/30 shadow-[0_0_12px_-3px_rgba(56,189,248,0.28)]",
  emerald: "bg-emerald-500/12 text-emerald-600 dark:text-emerald-300 border-emerald-500/30",
  amber: "bg-amber-500/12 text-amber-600 dark:text-amber-300 border-amber-500/30",
  rose: "bg-rose-500/12 text-rose-600 dark:text-rose-300 border-rose-500/30",
  purple: "bg-purple-500/12 text-purple-600 dark:text-purple-300 border-purple-500/30",
};

const DOT_STYLES: Record<BadgeVariant, string> = {
  default: "bg-sky-400",
  secondary: "bg-slate-400",
  outline: "bg-slate-400",
  cyan: "bg-sky-400",
  emerald: "bg-emerald-400",
  amber: "bg-amber-400",
  rose: "bg-rose-400",
  purple: "bg-purple-400",
};

export const Badge: React.FC<BadgeProps> = ({
  className,
  variant = "secondary",
  pulse = false,
  children,
  ...props
}) => {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 font-mono text-[10.5px] font-medium tracking-tight transition-colors",
        VARIANT_STYLES[variant],
        className
      )}
      {...props}
    >
      {pulse && (
        <span className="relative flex h-1.5 w-1.5">
          <span
            className={cn(
              "absolute inline-flex h-full w-full animate-ping rounded-full opacity-75",
              DOT_STYLES[variant]
            )}
          />
          <span className={cn("relative inline-flex h-1.5 w-1.5 rounded-full", DOT_STYLES[variant])} />
        </span>
      )}
      {children}
    </span>
  );
};
