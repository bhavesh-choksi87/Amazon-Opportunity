"use client";

import { ArrowLeft, X } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { ConfidenceBadge, ErrorBox, FlagBadges, Help, PageHeader, RankChange, SourceBadge, StatusBadge, useApi } from "@/components/common";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { api, HELP, type ProductDetail } from "@/lib/api";
import { useCompare } from "@/lib/compare";
import { cn, formatDate, formatINR, formatNum } from "@/lib/utils";

type Row = { label: string; help?: string; value: (p: ProductDetail) => React.ReactNode; best?: (ps: ProductDetail[]) => number | null; num?: (p: ProductDetail) => number | null };

const lowest = (get: (p: ProductDetail) => number | null) => (ps: ProductDetail[]) => {
  const vals = ps.map(get).filter((v): v is number => v !== null);
  return vals.length > 1 ? Math.min(...vals) : null;
};
const highest = (get: (p: ProductDetail) => number | null) => (ps: ProductDetail[]) => {
  const vals = ps.map(get).filter((v): v is number => v !== null);
  return vals.length > 1 ? Math.max(...vals) : null;
};
const n = (v: string | number | null) => (v === null ? null : Number(v));

const ROWS: Row[] = [
  { label: "Price", value: (p) => formatINR(p.current_price) },
  { label: "Best seller rank", help: HELP.bsr, value: (p) => (p.sales_rank ? `#${formatNum(p.sales_rank)}` : "—"), num: (p) => p.sales_rank, best: lowest((p) => p.sales_rank) },
  { label: "Rank change", help: HELP.rankChange, value: (p) => <RankChange change={p.rank_change} previous={p.previous_sales_rank} /> },
  { label: "Reviews", help: HELP.reviews, value: (p) => formatNum(p.review_count), num: (p) => p.review_count, best: lowest((p) => p.review_count) },
  { label: "Rating", help: HELP.rating, value: (p) => p.rating ?? "—", num: (p) => n(p.rating), best: highest((p) => n(p.rating)) },
  { label: "Sellers", help: HELP.offers, value: (p) => formatNum(p.offer_count), num: (p) => p.offer_count, best: lowest((p) => p.offer_count) },
  { label: "Weight", value: (p) => (p.weight_grams ? `${formatNum(p.weight_grams)} g` : "—"), num: (p) => p.weight_grams, best: lowest((p) => p.weight_grams) },
  { label: "Monthly units", help: HELP.demand, value: (p) => (p.estimated_monthly_demand ? `${formatNum(p.estimated_monthly_demand)}+` : "Not available") },
  { label: "Passes filters", help: HELP.passes, value: (p) => (p.passes_filters ? "Yes" : "No") },
  { label: "Flags", value: (p) => <FlagBadges flags={p.risk_flags} max={4} /> },
  { label: "Data", value: (p) => <div className="flex flex-wrap gap-1"><SourceBadge p={p} /><ConfidenceBadge level={p.data_confidence} /></div> },
  { label: "Observations", value: (p) => `${p.history.length} since ${formatDate(p.history[0]?.observed_at)}` },
];

function RankSpark({ p }: { p: ProductDetail }) {
  const data = p.history.filter((h) => h.sales_rank !== null).map((h) => ({ t: new Date(h.observed_at).getTime(), rank: h.sales_rank }));
  if (data.length < 2) return <div className="flex h-32 items-center justify-center text-xs text-muted">Not enough history</div>;
  return (
    <div className="h-32">
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={data} margin={{ left: 0, right: 4, top: 4 }}>
          <CartesianGrid vertical={false} stroke="var(--grid)" />
          <XAxis dataKey="t" type="number" scale="time" domain={["dataMin", "dataMax"]} hide />
          <YAxis reversed tick={{ fontSize: 10, fill: "#666" }} tickFormatter={(v) => `#${formatNum(v)}`} width={56} tickLine={false} axisLine={false} domain={["auto", "auto"]} />
          <Tooltip labelFormatter={(t) => formatDate(new Date(Number(t)).toISOString())} formatter={(v) => [`#${formatNum(Number(v))}`, "Rank"]} contentStyle={{ fontSize: 12, borderRadius: 8 }} />
          <Line dataKey="rank" stroke="var(--series-1)" strokeWidth={2} dot={false} />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}

function CompareView() {
  const sp = useSearchParams();
  const router = useRouter();
  const compare = useCompare();
  const ids = sp.get("ids") ?? "";
  const { data, error } = useApi(() => (ids ? api<ProductDetail[]>(`/products/compare?ids=${ids}`) : Promise.resolve([])), [ids]);

  function remove(id: number) {
    if (compare.has(id)) compare.toggle(id);
    const next = ids.split(",").filter((x) => x !== String(id));
    router.replace(next.length ? `/compare?ids=${next.join(",")}` : "/compare");
  }

  if (error) return <ErrorBox message={error} />;
  if (!data) return <div className="text-sm text-muted">Loading…</div>;
  if (data.length === 0)
    return <PageHeader title="Compare products" description="Tick up to four products on the Product Discovery page, then press Compare." />;

  return (
    <>
      <Link href="/discovery" className="mb-4 inline-flex items-center gap-1 text-sm text-muted hover:text-foreground"><ArrowLeft className="h-4 w-4" />Back to discovery</Link>
      <PageHeader title="Compare products" description="Side by side. Green marks the most favourable value in a row (lowest rank, fewest reviews and sellers, lightest, best rating)." />
      <Card>
        <CardContent className="overflow-x-auto p-0">
          <table className="w-full min-w-[720px] text-sm">
            <thead>
              <tr>
                <th className="w-44 border-b border-border p-3" />
                {data.map((p) => (
                  <th key={p.id} className="border-b border-l border-border p-3 text-left align-top font-normal">
                    <div className="flex items-start justify-between gap-2">
                      <Link href={`/products/${p.id}`} className="line-clamp-2 font-medium hover:underline">{p.title}</Link>
                      <button aria-label="Remove from comparison" onClick={() => remove(p.id)} className="text-slate-400 hover:text-foreground"><X className="h-4 w-4" /></button>
                    </div>
                    <div className="mt-1 flex items-center gap-1 text-xs text-muted">{p.category}<StatusBadge status={p.status} /></div>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {ROWS.map((row) => {
                const best = row.best?.(data) ?? null;
                return (
                  <tr key={row.label}>
                    <td className="border-b border-border p-3 text-xs font-medium text-muted">{row.label}{row.help && <Help text={row.help} />}</td>
                    {data.map((p) => (
                      <td key={p.id} className={cn("border-b border-l border-border p-3 tabular-nums", best !== null && row.num?.(p) === best && "bg-emerald-50 font-medium text-emerald-800")}>
                        {row.value(p)}
                      </td>
                    ))}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </CardContent>
      </Card>
      <h2 className="mb-3 mt-6 text-sm font-semibold">Best seller rank history <span className="font-normal text-muted">(up = improving)</span></h2>
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-4">
        {data.map((p) => (
          <Card key={p.id}>
            <CardHeader><CardTitle className="line-clamp-1 text-xs">{p.title}</CardTitle></CardHeader>
            <CardContent><RankSpark p={p} /></CardContent>
          </Card>
        ))}
      </div>
    </>
  );
}

export default function ComparePage() {
  return (
    <Suspense fallback={<div className="text-sm text-muted">Loading…</div>}>
      <CompareView />
    </Suspense>
  );
}
