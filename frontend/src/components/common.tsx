"use client";

import { ArrowDownRight, ArrowUpRight, FlaskConical, Info, Minus } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Badge } from "@/components/ui/badge";
import { FLAG_LABELS, STATUS_LABELS, type Product, type ProductStatus } from "@/lib/api";
import { formatNum } from "@/lib/utils";

/** Load data on mount and whenever `deps` change; `reload()` fetches again. */
export function useApi<T>(loader: () => Promise<T>, deps: unknown[] = []) {
  const key = JSON.stringify(deps);
  const [version, setVersion] = useState(0);
  const [state, setState] = useState<{ data: T | null; error: string | null; loadedFor: string | null }>({
    data: null, error: null, loadedFor: null,
  });
  const requestKey = `${key}#${version}`;
  useEffect(() => {
    let cancelled = false;
    loader().then(
      (data) => { if (!cancelled) setState({ data, error: null, loadedFor: requestKey }); },
      (e: Error) => { if (!cancelled) setState((s) => ({ ...s, error: e.message, loadedFor: requestKey })); },
    );
    return () => { cancelled = true; };
    // The loader is re-created every render; `deps` (via requestKey) decides when to refetch.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [requestKey]);
  const reload = useCallback(() => setVersion((v) => v + 1), []);
  return { data: state.data, error: state.error, loading: state.loadedFor !== requestKey, reload };
}

export function SourceBadge({ p }: { p: Pick<Product, "is_simulated" | "data_source"> }) {
  if (p.is_simulated)
    return <Badge variant="sim" title="Simulated demo data, not a real Amazon listing"><FlaskConical className="h-3 w-3" />Simulated</Badge>;
  return <Badge variant="live" title="Observed from a data provider">{p.data_source === "csv_import" ? "Imported" : "Live"} · {p.data_source}</Badge>;
}

export function ConfidenceBadge({ level }: { level: string }) {
  const v = level === "high" ? "ok" : level === "medium" ? "info" : "warn";
  return <Badge variant={v}>{level} confidence</Badge>;
}

const SEVERE = new Set(["fragile", "electronic", "restricted", "counterfeit_prone", "price_out_of_range", "heavy"]);

export function FlagBadges({ flags, max = 3 }: { flags: string[]; max?: number }) {
  if (!flags.length) return <span className="text-xs text-emerald-700">No flags</span>;
  const shown = flags.slice(0, max);
  return (
    <div className="flex flex-wrap gap-1">
      {shown.map((f) => (
        <Badge key={f} variant={SEVERE.has(f) ? "danger" : "warn"}>{FLAG_LABELS[f] ?? f}</Badge>
      ))}
      {flags.length > max && <Badge>+{flags.length - max}</Badge>}
    </div>
  );
}

/** Positive change = rank number went down = improved. */
export function RankChange({ change, previous }: { change: number | null; previous: number | null }) {
  if (change === null || previous === null) return <span className="text-xs text-muted">—</span>;
  const pct = previous ? Math.round((Math.abs(change) / previous) * 100) : 0;
  if (change > 0)
    return <span className="inline-flex items-center gap-0.5 text-xs font-medium text-emerald-700"><ArrowUpRight className="h-3.5 w-3.5" />{formatNum(change)} ({pct}%)</span>;
  if (change < 0)
    return <span className="inline-flex items-center gap-0.5 text-xs font-medium text-red-700"><ArrowDownRight className="h-3.5 w-3.5" />{formatNum(-change)} ({pct}%)</span>;
  return <span className="inline-flex items-center text-xs text-muted"><Minus className="h-3.5 w-3.5" />0</span>;
}

export function ErrorBox({ message }: { message: string }) {
  return (
    <div className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-800">
      Could not load data: {message}. Check that the backend is running.
    </div>
  );
}

export function PageHeader({ title, description, actions }: { title: string; description?: string; actions?: React.ReactNode }) {
  return (
    <div className="mb-6 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
      <div>
        <h1 className="text-xl font-semibold tracking-tight">{title}</h1>
        {description && <p className="mt-1 text-sm text-muted">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </div>
  );
}

/** A small (i) icon that shows a plain-English explanation on hover or keyboard focus. */
export function Help({ text, className }: { text: string; className?: string }) {
  return (
    <span className={`group relative inline-flex align-middle ${className ?? ""}`}>
      <button type="button" aria-label={text} className="ml-1 inline-flex h-4 w-4 items-center justify-center rounded-full text-slate-400 hover:text-slate-600 focus:text-slate-600 focus:outline-none">
        <Info className="h-3.5 w-3.5" />
      </button>
      <span role="tooltip" className="pointer-events-none absolute left-1/2 top-full z-40 mt-1 hidden w-64 -translate-x-1/2 rounded-md bg-slate-900 px-3 py-2 text-left text-xs font-normal normal-case leading-snug tracking-normal text-white shadow-lg group-focus-within:block group-hover:block">
        {text}
      </span>
    </span>
  );
}

const STATUS_VARIANT: Record<ProductStatus, "default" | "info" | "warn" | "ok" | "danger"> = {
  new: "default", investigating: "info", sample_requested: "warn", watchlist: "ok", rejected: "danger",
};

export function StatusBadge({ status }: { status: ProductStatus }) {
  if (status === "new") return null;
  return <Badge variant={STATUS_VARIANT[status]}>{STATUS_LABELS[status]}</Badge>;
}

const CLASS_STYLE: Record<string, string> = {
  "EXCELLENT OPPORTUNITY": "bg-emerald-600 text-white",
  "STRONG OPPORTUNITY": "bg-emerald-100 text-emerald-800",
  "MODERATE OPPORTUNITY": "bg-blue-100 text-blue-800",
  "WEAK OPPORTUNITY": "bg-amber-100 text-amber-800",
  "AVOID FOR NOW": "bg-red-100 text-red-700",
};

export function shortClass(c: string | null) {
  return c ? c.replace(" OPPORTUNITY", "").toLowerCase().replace(/^\w/, (x) => x.toUpperCase()) : "";
}

/** Score with its class; confidence shown separately so a weak-data score never looks certain. */
export function ScorePill({ score, cls, confidence }: { score: number | null; cls: string | null; confidence?: number | null }) {
  if (score === null) return <span className="text-xs text-muted">—</span>;
  return (
    <span className="inline-flex items-center gap-1.5 whitespace-nowrap">
      <span className={`inline-flex h-6 min-w-8 items-center justify-center rounded-md px-1.5 text-xs font-semibold tabular-nums ${CLASS_STYLE[cls ?? ""] ?? "bg-slate-100"}`} title={cls ?? ""}>
        {score}
      </span>
      {confidence !== undefined && confidence !== null && (
        <span className={`text-[11px] tabular-nums ${confidence < 40 ? "text-amber-700" : "text-muted"}`} title="Confidence in this score (0-100)">{confidence}% conf.</span>
      )}
    </span>
  );
}

const COMP_VARIANT: Record<string, "ok" | "info" | "warn" | "danger"> = { LOW: "ok", MODERATE: "info", HIGH: "warn", "VERY HIGH": "danger" };

export function CompetitionBadge({ level }: { level: string | null }) {
  if (!level) return <span className="text-xs text-muted">—</span>;
  return <Badge variant={COMP_VARIANT[level] ?? "default"}>{level.toLowerCase()}</Badge>;
}

export function TrendArrow({ direction }: { direction: string }) {
  const map: Record<string, [string, string]> = {
    improving: ["↗ improving", "text-emerald-700"], stable: ["→ stable", "text-slate-600"],
    worsening: ["↘ worsening", "text-red-700"], insufficient: ["not enough data", "text-muted"],
  };
  const [label, cls] = map[direction] ?? [direction, ""];
  return <span className={`whitespace-nowrap text-xs font-medium ${cls}`}>{label}</span>;
}
