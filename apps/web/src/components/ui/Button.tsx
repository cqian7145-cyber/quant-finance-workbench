import React from "react";
import { motion, HTMLMotionProps } from "framer-motion";
import { Loader2 } from "lucide-react";
import { cn } from "../../lib/utils";

type ButtonVariant = "primary" | "emerald" | "purple" | "secondary" | "outline" | "ghost" | "danger";
type ButtonSize = "xs" | "sm" | "md";

interface ButtonProps extends Omit<HTMLMotionProps<"button">, "children"> {
  variant?: ButtonVariant;
  size?: ButtonSize;
  loading?: boolean;
  children?: React.ReactNode;
}

const VARIANTS: Record<ButtonVariant, string> = {
  primary:
    "bg-gradient-to-b from-sky-400 to-sky-600 text-slate-950 font-semibold border border-sky-300/40 shadow-[0_1px_0_0_rgba(255,255,255,0.35)_inset,0_6px_18px_-4px_rgba(14,165,233,0.45)] hover:brightness-110",
  emerald:
    "bg-gradient-to-b from-emerald-400 to-emerald-600 text-slate-950 font-semibold border border-emerald-300/40 shadow-[0_1px_0_0_rgba(255,255,255,0.35)_inset,0_6px_18px_-4px_rgba(16,185,129,0.4)] hover:brightness-110",
  purple:
    "bg-gradient-to-b from-violet-400 to-purple-600 text-white font-semibold border border-violet-300/35 shadow-[0_1px_0_0_rgba(255,255,255,0.28)_inset,0_6px_18px_-4px_rgba(147,51,234,0.4)] hover:brightness-110",
  secondary:
    "bg-secondary/90 text-secondary-foreground border border-border/80 hover:bg-accent hover:border-sky-500/30",
  outline:
    "bg-background/50 backdrop-blur-sm text-foreground border border-border hover:bg-accent/70 hover:border-sky-500/40",
  ghost:
    "bg-transparent text-muted-foreground hover:text-foreground hover:bg-accent/60 border border-transparent",
  danger:
    "bg-rose-500/15 text-rose-500 border border-rose-500/35 hover:bg-rose-500/25",
};

const SIZES: Record<ButtonSize, string> = {
  xs: "h-7 px-2.5 text-[11px] rounded-md gap-1",
  sm: "h-8 px-3 text-xs rounded-lg gap-1.5",
  md: "h-9 px-4 text-xs rounded-lg gap-1.5",
};

export const Button: React.FC<ButtonProps> = ({
  variant = "primary",
  size = "sm",
  loading = false,
  disabled,
  className,
  children,
  ...props
}) => {
  return (
    <motion.button
      whileTap={{ scale: disabled || loading ? 1 : 0.97 }}
      disabled={disabled || loading}
      className={cn(
        "inline-flex items-center justify-center whitespace-nowrap font-medium transition-all focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-500/45 disabled:pointer-events-none disabled:opacity-45",
        VARIANTS[variant],
        SIZES[size],
        className
      )}
      {...props}
    >
      {loading && <Loader2 className="h-3.5 w-3.5 animate-spin shrink-0" />}
      {children}
    </motion.button>
  );
};
