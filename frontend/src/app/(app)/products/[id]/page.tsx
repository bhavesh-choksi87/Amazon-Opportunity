"use client";

import { ArrowLeft, Ban, Calculator, Columns3, Eye, ExternalLink, FlaskConical, Package, RefreshCw, Save, Search } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { Suspense, useMemo, useState } from "react";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { CompetitionBadge, ConfidenceBadge, ErrorBox, Help, RankChange, ScorePill, SourceBadge, StatusBadge, useApi } from "@/components/common";
import { InvestmentReportCard } from "@/components/ai-report";
import { ProductAnalysis } from "@/components/product-analysis";
import { QuoteComparisonCard } from "@/components/suppliers";
import { Button } from "@/components/ui/button";
import { Table, Td, Th } from "@/components/ui/table";
import { useCompare } from "@/lib/compare";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api, FLAG_LABELS, HELP, type DiscoveryRun, type ProductDetail, type ProductStatus } from "@/lib/api";
import { cn, formatDate, formatINR, formatNum } from "@/lib/utils";

const RANGES = [
  { label: "30 days", days: 30 },
  { label: "90 days", days: 90 },
  { label: "180 days", days: 180 },
  { label: "All", days: 0 },
];

function HistoryChart({ data, dataKey, title, description, format, reversed }: {
  data: Record<string, number | string | null>[]; dataKey: string; title: string; description: string;
  format: (v: number) => string; reversed?: boolean;
}) {
  const points = data.filter((d) => d[dataKey] !== null);
  return (
    <Card>
      <CardHeader><CardTitle>{title}</CardTitle><CardDescription>{description}</CardDescription></CardHeader>
      <CardContent>
        {points.length < 2 ? (
          <div className="flex h-56 items-center justify-center text-sm text-muted">Not enough observations to chart yet.</div>
        ) : (
          <div className="h-56">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={points} margin={{ left: 0, right: 8, top: 4 }}>
                <CartesianGrid vertical={false} stroke="var(--grid)" />
                <XAxis dataKey="t" type="number" scale="time" domain={["dataMin", "dataMax"]}
                  tickFormatter={(t) => new Date(t).toLocaleDateString("en-IN", { day: "numeric", month: "short" })}
                  tick={{ fontSize: 11, fill: "#666" }} tickLine={false} axisLine={false} minTickGap={30} />
                <YAxis reversed={reversed} tickFormatter={(v) => format(v)} tick={{ fontSize: 11, fill: "#666" }} tickLine={false} axisLine={false} width={70} domain={["auto", "auto"]} />
                <Tooltip labelFormatter={(t) => formatDate(new Date(Number(t)).toISOString(), true)} formatter={(v) => [format(Number(v)), title]} contentStyle={{ fontSize: 12, borderRadius: 8 }} />
                <Line type="monotone" dataKey={dataKey} stroke="var(--series-1)" strokeWidth={2} dot={false} activeDot={{ r: 4 }} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        )}
      </CardContent>
    </Card>
  );
}

function Fact({ label, value, help }: { label: string; value: React.ReactNode; help?: string }) {
  return <div><div className="text-xs text-muted">{label}{help && <Help text={help} />}</div><div className="mt-0.5 text-sm font-medium tabular-nums">{value}</div></div>;
}

export default function ProductPage() {
  return (
    <Suspense fallback={<div className="text-sm text-muted">Loading…</div>}>
      <ProductView />
    </Suspense>
  );
}

const ACTIONS: { status: ProductStatus; label: string; icon: React.ElementType; hint: string }[] = [
  { status: "investigating", label: "Investigate", icon: Search, hint: "You want to research this product further." },
  { status: "sample_requested", label: "Request sample", icon: Package, hint: "You have asked, or plan to ask, a supplier for a sample." },
  { status: "watchlist", label: "Add to watchlist", icon: Eye, hint: "Keep an eye on it. Alerts arrive in a later phase." },
  { status: "rejected", label: "Reject", icon: Ban, hint: "Not for you. Hidden from lists unless you choose to show rejected products." },
];

function Actions({ p, onChange }: { p: ProductDetail; onChange: () => void }) {
  const compare = useCompare();
  const [notes, setNotes] = useState(p.notes ?? "");
  const [saving, setSaving] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);

  async function patch(body: Record<string, unknown>, what: string) {
    setSaving(what); setMsg(null);
    try {
      await api(`/products/${p.id}`, { method: "PATCH", body: JSON.stringify(body) });
      onChange();
      setMsg(what === "notes" ? "Notes saved" : null);
    } catch (e) { setMsg((e as Error).message); } finally { setSaving(null); }
  }

  async function refresh() {
    setSaving("refresh"); setMsg(null);
    try {
      const r = await api<DiscoveryRun>("/discovery/refresh", { method: "POST", body: JSON.stringify({ source: p.is_simulated ? "demo" : p.data_source, product_ids: [p.id] }) });
      setMsg(r.status === "failed" ? `Refresh failed: ${r.error}` : "New observation added");
      onChange();
    } catch (e) { setMsg((e as Error).message); } finally { setSaving(null); }
  }

  return (
    <Card className="mb-6">
      <CardHeader>
        <CardTitle>Your decision</CardTitle>
        <CardDescription>These only label the product in this app. Nothing is ever bought or listed on Amazon for you.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        <div className="flex flex-wrap gap-2">
          {ACTIONS.map((a) => {
            const on = p.status === a.status;
            return (
              <Button key={a.status} variant={on ? "default" : "outline"} size="sm" title={a.hint} disabled={saving !== null}
                className={cn(on && a.status === "rejected" && "bg-red-600 hover:bg-red-700")}
                onClick={() => patch({ status: on ? "new" : a.status }, "status")}>
                <a.icon className="h-4 w-4" />{on ? `${a.label} ✓` : a.label}
              </Button>
            );
          })}
          <Button variant={compare.has(p.id) ? "default" : "outline"} size="sm" onClick={() => compare.toggle(p.id)}
            disabled={!compare.has(p.id) && compare.ids.length >= compare.max} title="Add to the side-by-side comparison (up to 4)">
            <Columns3 className="h-4 w-4" />{compare.has(p.id) ? "In comparison ✓" : "Compare"}
          </Button>
          <Link href={`/profitability?product=${p.id}`} className="inline-flex h-8 items-center gap-2 rounded-md border border-border bg-card px-3 text-xs font-medium hover:bg-slate-50">
            <Calculator className="h-4 w-4" />Profit calculator
          </Link>
          {compare.ids.length >= 2 && <Link href={`/compare?ids=${compare.ids.join(",")}`} className="self-center text-xs text-primary hover:underline">Open comparison ({compare.ids.length})</Link>}
          {(p.data_source === "keepa" || p.is_simulated) && (
            <Button size="sm" variant="ghost" onClick={refresh} disabled={saving !== null} title={HELP.refresh}>
              <RefreshCw className={cn("h-4 w-4", saving === "refresh" && "animate-spin")} />Take new reading
            </Button>
          )}
        </div>
        <div>
          <textarea value={notes} onChange={(e) => setNotes(e.target.value)} rows={3} maxLength={5000}
            placeholder="Notes: supplier ideas, quality complaints to fix, MOQ, questions…"
            className="w-full rounded-md border border-border bg-card p-3 text-sm outline-none focus:ring-2 focus:ring-primary/30" />
          <div className="mt-1 flex items-center gap-3">
            <Button size="sm" variant="outline" disabled={saving !== null || notes === (p.notes ?? "")} onClick={() => patch({ notes }, "notes")}>
              <Save className="h-4 w-4" />Save notes
            </Button>
            {msg && <span className="text-xs text-muted">{msg}</span>}
            {p.status_updated_at && <span className="ml-auto text-xs text-muted">Decision updated {formatDate(p.status_updated_at, true)}</span>}
          </div>
        </div>
      </CardContent>
    </Card>
  );
}

function HistoryTable({ p }: { p: ProductDetail }) {
  const rows = [...p.history].reverse();
  return (
    <Card>
      <CardContent className="max-h-96 overflow-y-auto px-0 py-2">
        <Table>
          <thead><tr><Th>Observed</Th><Th>Price</Th><Th>BSR</Th><Th>Reviews</Th><Th>Rating</Th><Th>Sellers</Th><Th>Source</Th></tr></thead>
          <tbody>
            {rows.map((h, i) => (
              <tr key={`${h.observed_at}-${h.source}-${i}`}>
                <Td className="whitespace-nowrap">{formatDate(h.observed_at, true)}</Td>
                <Td className="tabular-nums">{formatINR(h.price)}</Td>
                <Td className="tabular-nums">{h.sales_rank ? `#${formatNum(h.sales_rank)}` : "—"}</Td>
                <Td className="tabular-nums">{formatNum(h.review_count)}</Td>
                <Td className="tabular-nums">{h.rating ?? "—"}</Td>
                <Td className="tabular-nums">{formatNum(h.offer_count)}</Td>
                <Td className="text-xs text-muted">{h.source}{h.is_simulated ? " (simulated)" : ""}</Td>
              </tr>
            ))}
          </tbody>
        </Table>
      </CardContent>
    </Card>
  );
}

function ProductView() {
  const { id } = useParams<{ id: string }>();
  const { data: p, error, reload } = useApi(() => api<ProductDetail>(`/products/${id}`), [id]);
  const [range, setRange] = useState(90);
  const [view, setView] = useState<"charts" | "table">("charts");

  const series = useMemo(() => {
    if (!p) return [];
    const all = p.history.map((h) => ({
      t: new Date(h.observed_at).getTime(), price: h.price === null ? null : Number(h.price), rank: h.sales_rank, reviews: h.review_count, offers: h.offer_count,
    }));
    if (!range || all.length === 0) return all;
    // Window ends at the latest observation
    const cutoff = all[all.length - 1].t - range * 86400000;
    return all.filter((h) => h.t >= cutoff);
  }, [p, range]);

  if (error) return <ErrorBox message={error} />;
  if (!p) return <div className="text-sm text-muted">Loading…</div>;

  const dims = [p.length_cm, p.width_cm, p.height_cm].every((d) => d !== null) ? `${Number(p.length_cm)} × ${Number(p.width_cm)} × ${Number(p.height_cm)} cm` : "—";

  return (
    <>
      <Link href="/discovery" className="mb-4 inline-flex items-center gap-1 text-sm text-muted hover:text-foreground"><ArrowLeft className="h-4 w-4" />Back to discovery</Link>
      {p.is_simulated && (
        <div className="mb-4 flex gap-2 rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
          <FlaskConical className="mt-0.5 h-4 w-4 shrink-0" />Simulated demo product. The listing, prices, ranks and history below are not real.
        </div>
      )}
      <div className="mb-6 flex flex-col gap-4 md:flex-row">
        {p.image_url
          ? // eslint-disable-next-line @next/next/no-img-element -- external Amazon image, no optimisation needed
            <img src={p.image_url} alt="" className="h-32 w-32 rounded-lg border border-border bg-white object-contain" />
          : <div className="flex h-32 w-32 items-center justify-center rounded-lg border border-dashed border-border text-xs text-muted">No image</div>}
        <div className="flex-1">
          <h1 className="text-xl font-semibold">{p.title}</h1>
          <div className="mt-1 text-sm text-muted">{p.asin} · {p.category}{p.subcategory ? ` › ${p.subcategory}` : ""}{p.brand ? ` · ${p.brand}` : ""}</div>
          <div className="mt-2 flex flex-wrap items-center gap-1.5">
            <ScorePill score={p.opportunity_score} cls={p.score_class} confidence={p.score_confidence} />
            {p.score_class && <span className="text-xs font-medium">{p.score_class}</span>}
            {p.competition_level && <span className="text-xs text-muted">· competition</span>}<CompetitionBadge level={p.competition_level} />
            <SourceBadge p={p} /><ConfidenceBadge level={p.data_confidence} /><StatusBadge status={p.status} />
            {p.passes_filters ? <Badge variant="ok">Passes beginner filters</Badge> : <Badge variant="danger">Fails a filter</Badge>}
            {p.url && <a href={p.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-xs text-primary hover:underline">View on Amazon.in <ExternalLink className="h-3 w-3" /></a>}
          </div>
        </div>
      </div>

      <Actions key={p.id} p={p} onChange={reload} />

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader><CardTitle>Latest observation</CardTitle><CardDescription>Updated {formatDate(p.last_updated_at, true)} · first seen {formatDate(p.first_discovered_at)}</CardDescription></CardHeader>
          <CardContent className="grid grid-cols-2 gap-4 sm:grid-cols-4">
            <Fact label="Price" value={formatINR(p.current_price)} />
            <Fact label="Previous price" value={formatINR(p.previous_price)} />
            <Fact label="Best seller rank" help={HELP.bsr} value={p.sales_rank ? `#${formatNum(p.sales_rank)}` : "—"} />
            <Fact label="Rank change" help={HELP.rankChange} value={<RankChange change={p.rank_change} previous={p.previous_sales_rank} />} />
            <Fact label="Reviews" help={HELP.reviews} value={formatNum(p.review_count)} />
            <Fact label="Rating" help={HELP.rating} value={p.rating ?? "—"} />
            <Fact label="Competing sellers" help={HELP.offers} value={formatNum(p.offer_count)} />
            <Fact label="Weight" value={p.weight_grams ? `${formatNum(p.weight_grams)} g` : "—"} />
            <Fact label="Package size" value={dims} />
            <Fact label="Monthly units" help={HELP.demand} value={p.estimated_monthly_demand ? `${formatNum(p.estimated_monthly_demand)}+` : "Not available"} />
            <div className="col-span-2"><Fact label="Demand source" value={<span className="font-normal">{p.demand_source ?? "No reliable provider has supplied a demand figure. None is estimated."}</span>} /></div>
          </CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle>Research flags</CardTitle><CardDescription>Heuristics from the title, category, price, size and competition.</CardDescription></CardHeader>
          <CardContent>
            {Object.keys(p.flag_labels).length === 0
              ? <div className="text-sm text-emerald-700">No flags raised.</div>
              : <ul className="space-y-2">{Object.entries(p.flag_labels).map(([k, v]) => <li key={k} className="text-sm"><Badge variant="warn" className="mr-2">{FLAG_LABELS[k] ?? k}</Badge>{v}</li>)}</ul>}
          </CardContent>
        </Card>
      </div>

      <h2 className="mb-3 mt-8 text-sm font-semibold">Analysis</h2>
      <ProductAnalysis p={p} tick={`${p.last_updated_at}|${p.trend_keyword}|${p.opportunity_score}`} onChange={reload} />

      <h2 className="mb-3 mt-8 text-sm font-semibold">Suppliers</h2>
      <QuoteComparisonCard productId={p.id} onChange={reload} />

      <h2 className="mb-3 mt-8 text-sm font-semibold">AI opinion</h2>
      <InvestmentReportCard productId={p.id} simulated={p.is_simulated} />

      <div className="mt-8 mb-3 flex items-center justify-between">
        <h2 className="text-sm font-semibold">History</h2>
        <div className="flex gap-2">
        <div className="flex rounded-md border border-border bg-card p-0.5">
          {(["charts", "table"] as const).map((v) => (
            <button key={v} onClick={() => setView(v)} className={cn("rounded px-2.5 py-1 text-xs capitalize", view === v ? "bg-primary text-white" : "hover:bg-slate-100")}>{v}</button>
          ))}
        </div>
        <div className={cn("flex rounded-md border border-border bg-card p-0.5", view === "table" && "hidden")}>
          {RANGES.map((r) => (
            <button key={r.label} onClick={() => setRange(r.days)} className={cn("rounded px-2.5 py-1 text-xs", range === r.days ? "bg-primary text-white" : "hover:bg-slate-100")}>{r.label}</button>
          ))}
        </div>
        </div>
      </div>
      {view === "table" ? <HistoryTable p={p} /> : (
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <HistoryChart data={series} dataKey="rank" title="Best seller rank" description="Lower is better, so the axis is flipped: up means improving." format={(v) => `#${formatNum(Math.round(v))}`} reversed />
        <HistoryChart data={series} dataKey="price" title="Price" description="Observed selling price in INR." format={(v) => formatINR(v)} />
        <HistoryChart data={series} dataKey="reviews" title="Review count" description="Total reviews over time. Fast growth means active buyers." format={(v) => formatNum(Math.round(v))} />
        <HistoryChart data={series} dataKey="offers" title="Competing sellers" description="Sellers offering it new. Rising numbers mean more price competition." format={(v) => formatNum(Math.round(v))} />
      </div>
      )}
      <p className="mt-3 text-xs text-muted">{p.history.length} observations stored. A single rank movement is not proof of sales growth.</p>
    </>
  );
}
