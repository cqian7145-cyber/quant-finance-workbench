import React, { useState } from "react";
import { motion, HTMLMotionProps } from "framer-motion";
import { cn } from "../../lib/utils";

export const Card = React.forwardRef<HTMLDivElement, React.HTMLAttributes<HTMLDivElement>>(
  ({ className, ...props }, ref) => (
    <div
      ref={ref}
      className={cn("aquila-surface text-card-foreground", className)}
      {...props}
    />
  )
);
Card.displayName = "Card";

interface SpotlightCardProps extends HTMLMotionProps<"div"> {
  glowColor?: string;
  interactive?: boolean;
  children?: React.ReactNode;
}

export const SpotlightCard: React.FC<SpotlightCardProps> = ({
  className,
  children,
  glowColor = "rgba(56, 189, 248, 0.13)",
  interactive = false,
  ...props
}) => {
  const [pos, setPos] = useState({ x: 0, y: 0, active: false });

  const handleMouseMove = (e: React.MouseEvent<HTMLDivElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    setPos({
      x: e.clientX - rect.left,
      y: e.clientY - rect.top,
      active: true,
    });
  };

  return (
    <motion.div
      onMouseMove={handleMouseMove}
      onMouseLeave={() => setPos((prev) => ({ ...prev, active: false }))}
      whileHover={interactive ? { y: -2, transition: { duration: 0.18, ease: "easeOut" } } : undefined}
      whileTap={interactive ? { scale: 0.992 } : undefined}
      className={cn(
        "aquila-surface group overflow-hidden text-card-foreground",
        interactive &&
          "cursor-pointer hover:border-sky-500/45 dark:hover:border-sky-400/40 hover:shadow-glow-cyan",
        className
      )}
      {...props}
    >
      <div
        aria-hidden="true"
        className="pointer-events-none absolute -inset-px rounded-xl transition-opacity duration-300"
        style={{
          opacity: pos.active ? 1 : 0,
          background: `radial-gradient(360px circle at ${pos.x}px ${pos.y}px, ${glowColor}, transparent 75%)`,
        }}
      />
      <div className="relative z-10">{children}</div>
    </motion.div>
  );
};

export const CardHeader: React.FC<React.HTMLAttributes<HTMLDivElement>> = ({ className, ...props }) => (
  <div className={cn("flex flex-col space-y-1 p-4 pb-2.5", className)} {...props} />
);

export const CardTitle: React.FC<React.HTMLAttributes<HTMLHeadingElement>> = ({ className, ...props }) => (
  <h3 className={cn("text-sm font-semibold leading-none tracking-tight flex items-center gap-2", className)} {...props} />
);

export const CardDescription: React.FC<React.HTMLAttributes<HTMLParagraphElement>> = ({
  className,
  ...props
}) => <p className={cn("text-xs text-muted-foreground", className)} {...props} />;

export const CardContent: React.FC<React.HTMLAttributes<HTMLDivElement>> = ({ className, ...props }) => (
  <div className={cn("p-4 pt-2", className)} {...props} />
);
