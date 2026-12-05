import { cva, type VariantProps } from "class-variance-authority";
import * as React from "react";
import { cn } from "@/lib/utils";

const badgeVariants = cva("inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-medium", {
  variants: {
    variant: {
      default: "border-transparent bg-slate-100 text-slate-700",
      sim: "border-amber-300 bg-amber-50 text-amber-800",
      live: "border-emerald-300 bg-emerald-50 text-emerald-800",
      warn: "border-orange-200 bg-orange-50 text-orange-800",
      danger: "border-red-200 bg-red-50 text-red-700",
      ok: "border-emerald-200 bg-emerald-50 text-emerald-700",
      info: "border-blue-200 bg-blue-50 text-blue-700",
    },
  },
  defaultVariants: { variant: "default" },
});

export function Badge({ className, variant, ...props }: React.HTMLAttributes<HTMLSpanElement> & VariantProps<typeof badgeVariants>) {
  return <span className={cn(badgeVariants({ variant }), className)} {...props} />;
}
