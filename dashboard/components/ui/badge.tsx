import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const badgeVariants = cva(
  "inline-flex items-center rounded-md border px-2.5 py-0.5 text-xs font-semibold transition-colors focus:outline-none focus:ring-2 focus:ring-ring focus:ring-offset-2 select-none",
  {
    variants: {
      variant: {
        default:
          "border-transparent bg-primary text-primary-foreground shadow hover:bg-primary/80",
        secondary:
          "border-transparent bg-secondary text-secondary-foreground hover:bg-secondary/80",
        destructive:
          "border-transparent bg-destructive text-destructive-foreground shadow hover:bg-destructive/80",
        outline: "text-foreground",
        // Financial Trading Badges
        win: "border-emerald-500/40 bg-emerald-500/15 text-emerald-400 font-bold",
        loss: "border-rose-500/40 bg-rose-500/15 text-rose-400 font-bold",
        partial: "border-sky-500/40 bg-sky-500/15 text-sky-400 font-bold",
        be: "border-slate-500/40 bg-slate-500/15 text-slate-400 font-bold",
        open: "border-amber-500/40 bg-amber-500/15 text-amber-400 font-bold",
        buy: "border-emerald-500/40 bg-emerald-500/20 text-emerald-300 font-bold tracking-wide",
        sell: "border-rose-500/40 bg-rose-500/20 text-rose-300 font-bold tracking-wide",
        hit: "border-emerald-500/30 bg-emerald-500/10 text-emerald-400",
        notHit: "border-slate-700 bg-slate-800/40 text-slate-500",
        session: "border-indigo-500/30 bg-indigo-500/10 text-indigo-300 font-medium",
      },
    },
    defaultVariants: {
      variant: "default",
    },
  }
);

export interface BadgeProps
  extends React.HTMLAttributes<HTMLDivElement>,
    VariantProps<typeof badgeVariants> {}

function Badge({ className, variant, ...props }: BadgeProps) {
  return (
    <div className={cn(badgeVariants({ variant }), className)} {...props} />
  );
}

export { Badge, badgeVariants };
