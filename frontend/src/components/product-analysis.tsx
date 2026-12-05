"use client";

import { AlertTriangle, ChevronDown, ChevronUp, Download, Lightbulb, Link2 } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { CompetitionBadge, Help, ScorePill, SourceBadge, TrendArrow, useApi } from "@/components/common";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Table, Td, Th } from "@/components/ui/table";
import { api, HELP, type Analysis, type DiscoveryRun, type ProductDetail } from "@/lib/api";
import { cn, formatDate, formatINR, formatNum } from "@/lib/utils";

const pct = (v: number | null | undefined, signed = true) =>
  v === null || v === undefined ? "—" : `${signed && v > 0 ? "+" : ""}${Math.round(v * 100)}%`;

function ScoreCard({ a }: { a: Analysis }) {
  const s = a.score;
  const [showWhy, setShowWhy] = useState(false);
  if (!s) return null;
  return (
    <Card>
      <CardHeader>
        <CardTitle>Opportunity score<Help text={HELP.score} /></CardTitle>
        <CardDescription>Calculated {formatDate(s.calculated_at, true)} · formula {s.version} · data {s.completeness}% complete</CardDescription>
      </CardHeader>
      <CardContent className="space-y-5">
        <div className="flex flex-wrap items-end gap-6">
          <div>
            <div className="text-4xl font-semibold tabular-nums">{s.total}<span className="text-lg text-muted">/100</span></div>
            <div className="mt-1"><ScorePill score={s.total} cls={s.classification} /> <span className="ml-1 text-sm font-medium">{s.classification}</span></div>
          </div>
          <div className="min-w-48 flex-1">
            <div className="flex justify-between text-xs"><span className="text-muted">Confidence<Help text={HELP.scoreConfidence} /></span><span className="tabular-nums font-medium">{s.confidence}/100</span></div>
            <div className="mt-1 h-2 rounded-full bg-slate-100">
              <div className={cn("h-2 rounded-full", s.confidence < 40 ? "bg-amber-500" : s.confidence < 70 ? "bg-blue-500" : "bg-emerald-600")} style={{ width: `${s.confidence}%` }} />
            </div>
            <button className="mt-1 inline-flex items-center gap-1 text-xs text-primary" onClick={() => setShowWhy(!showWhy)}>
              {showWhy ? <ChevronUp className="h-3 w-3" /> : <ChevronDown className="h-3 w-3" />}Why this confidence?
            </button>
            {showWhy && (
              <ul className="mt-1 space-y-0.5 text-xs text-muted">
                {s.confidence_notes.map((n) => <li key={n}>{n}</li>)}
                {s.missing.length > 0 && <li>Missing: {s.missing.join(", ")}</li>}
              </ul>
            )}
          </div>
        </div>
        <ul className="space-y-3">
          {s.components.map((c) => (
            <li key={c.key}>
              <div className="flex items-center justify-between gap-2 text-sm">
                <span className="font-medium">
                  {c.label}
                  {c.provisional && <Badge variant="warn" className="ml-2" title={HELP.provisional}>provisional</Badge>}
                  {c.missing && <Badge variant="danger" className="ml-2">data missing</Badge>}
                </span>
                <span className="tabular-nums text-muted">{Number(c.points.toFixed(1))} / {c.max_points}</span>
              </div>
              <div className="mt-1 h-1.5 rounded-full bg-slate-100">
                <div className="h-1.5 rounded-full bg-[var(--series-1)]" style={{ width: `${(c.points / c.max_points) * 100}%` }} />
              </div>
              <p className="mt-1 text-xs text-muted">{c.explanation}</p>
            </li>
          ))}
        </ul>
        <div>
          <div className="mb-1 text-xs font-medium text-muted">Risk flags</div>
          <div className="flex flex-wrap gap-1">
            {s.risk_flags.map((r) => <Badge key={r} variant={r.startsWith("Unverified") || r.startsWith("Incomplete") ? "default" : "warn"}><AlertTriangle className="h-3 w-3" />{r}</Badge>)}
          </div>
        </div>
        {a.score_history.length > 1 && (
          <div className="text-xs text-muted">
            Score history: {a.score_history.slice(-6).map((h) => `${h.total} (${formatDate(h.calculated_at)})`).join(" → ")}
          </div>
        )}
      </CardContent>
    </Card>
  );
}

function CompetitionCard({ a, p, onFetched }: { a: Analysis; p: ProductDetail; onFetched: () => void }) {
  const c = a.competition;
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  if (!c) return null;
  const m = c.metrics;
  const canFetch = (p.is_simulated || p.data_source === "keepa") && !!p.category_external_id;

  async function fetchMore() {
    setBusy(true); setMsg(null);
    try {
      const r = await api<DiscoveryRun>(`/products/${p.id}/competitors/fetch`, { method: "POST" });
      setMsg(r.status === "failed" ? `Failed: ${r.error}` : `${r.products_new} new competitors, ${r.products_updated} updated`);
      onFetched();
    } catch (e) { setMsg((e as Error).message); } finally { setBusy(false); }
  }

  const facts: [string, string, string?][] = [
    ["Competitors tracked", formatNum(m.competitor_count)],
    ["Established (500+ reviews, 4+ stars)", formatNum(m.established_count)],
    ["Average price", formatINR(m.avg_price)],
    ["Median price", formatINR(m.median_price)],
    ["Average rating", m.avg_rating?.toFixed(2) ?? "—", HELP.rating],
    ["Average reviews", formatNum(m.avg_reviews), HELP.reviews],
    ["Top 3 share of reviews", pct(m.top3_review_share, false)],
    ["Biggest brand", m.top_brand_share !== null ? `${m.top_brand} (${pct(m.top_brand_share, false)})` : "Not enough brand data"],
    ["New listings, last 6 months", m.listing_dates_known ? formatNum(m.new_entrants_180d) : "Unknown"],
    ["Best competitor rank", m.best_competitor_rank ? `#${formatNum(m.best_competitor_rank)}` : "—", HELP.bsr],
    ["Sellers per listing", m.avg_offers?.toFixed(1) ?? "—", HELP.offers],
    ["Rated under 3.8 stars", formatNum(m.poor_rating_count)],
  ];

  return (
    <Card>
      <CardHeader>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <CardTitle className="flex items-center gap-2">Competition<Help text={HELP.competition} /><CompetitionBadge level={c.difficulty} />
            {c.provisional && <Badge variant="warn">provisional</Badge>}</CardTitle>
          {canFetch && (
            <Button size="sm" variant="outline" disabled={busy} onClick={fetchMore} title="Pull the best sellers of this product's category">
              <Download className="h-4 w-4" />{busy ? "Fetching…" : "Fetch competitors"}
            </Button>
          )}
        </div>
        <CardDescription>Against {c.group_label}. {msg}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-5">
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          <div>
            <div className="mb-1 text-xs font-medium text-muted">Why {c.difficulty.toLowerCase()}</div>
            <ul className="space-y-1 text-sm">{c.reasons.map((r) => <li key={r}>{r}</li>)}</ul>
          </div>
          <div>
            <div className="mb-1 text-xs font-medium text-muted">Openings</div>
            {c.opportunities.length === 0 ? <p className="text-sm text-muted">No clear openings in the data yet.</p> : (
              <ul className="space-y-1 text-sm">{c.opportunities.map((o) => <li key={o} className="flex gap-1.5"><Lightbulb className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-600" />{o}</li>)}</ul>
            )}
            <p className="mt-2 text-xs text-muted">Complaint themes from review text: upload reviews in <a className="text-primary hover:underline" href="/reviews">Review Intelligence</a>.</p>
          </div>
        </div>
        <div className="grid grid-cols-2 gap-x-6 gap-y-3 sm:grid-cols-3 lg:grid-cols-4">
          {facts.map(([label, value, help]) => (
            <div key={label}><div className="text-xs text-muted">{label}{help && <Help text={help} />}</div><div className="text-sm font-medium tabular-nums">{value}</div></div>
          ))}
        </div>
        {m.price_distribution.length > 1 && (
          <div>
            <div className="mb-1 text-xs font-medium text-muted">Competitor prices (number of listings per price band)</div>
            <div className="h-40">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={m.price_distribution.map((b) => ({ ...b, label: `₹${b.from}` }))} margin={{ left: -20, right: 8 }}>
                  <CartesianGrid vertical={false} stroke="var(--grid)" />
                  <XAxis dataKey="label" tick={{ fontSize: 11, fill: "#666" }} tickLine={false} axisLine={false} />
                  <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: "#666" }} tickLine={false} axisLine={false} />
                  <Tooltip formatter={(v) => [v, "Listings"]} labelFormatter={(_, pl) => { const b = pl?.[0]?.payload; return b ? `₹${b.from}–₹${b.to}` : ""; }} contentStyle={{ fontSize: 12, borderRadius: 8 }} />
                  <Bar dataKey="count" fill="var(--series-1)" radius={[4, 4, 0, 0]} maxBarSize={36} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>
        )}
        {c.competitors.length > 0 && (
          <div className="-mx-5">
            <Table>
              <thead><tr><Th>Competitor</Th><Th>Brand</Th><Th>Price</Th><Th>BSR</Th><Th>Reviews</Th><Th>Rating</Th><Th>Sellers</Th><Th>Data</Th></tr></thead>
              <tbody>
                {c.competitors.slice(0, 15).map((x) => (
                  <tr key={x.id} className="hover:bg-slate-50">
                    <Td className="max-w-xs"><Link href={`/products/${x.id}`} className="line-clamp-1 hover:underline">{x.title}</Link></Td>
                    <Td className="text-xs">{x.brand ?? "—"}</Td>
                    <Td className="tabular-nums">{formatINR(x.current_price)}</Td>
                    <Td className="tabular-nums">{formatNum(x.sales_rank)}</Td>
                    <Td className="tabular-nums">{formatNum(x.review_count)}</Td>
                    <Td className={cn("tabular-nums", x.rating && Number(x.rating) < 3.8 && "text-red-700")}>{x.rating ?? "—"}</Td>
                    <Td className="tabular-nums">{formatNum(x.offer_count)}</Td>
                    <Td><SourceBadge p={x} /></Td>
                  </tr>
                ))}
              </tbody>
            </Table>
          </div>
        )}
      </CardContent>
    </Card>
  );
}

const WINDOW_LABEL: Record<string, string> = { "1": "24 hours", "7": "7 days", "30": "30 days", "90": "90 days", "180": "180 days" };

function TrendCard({ a }: { a: Analysis }) {
  const t = a.trends;
  return (
    <Card>
      <CardHeader>
        <CardTitle>Demand trend</CardTitle>
        <CardDescription>
          {t.observations} readings over {Math.round(t.history_days)} days. Each period compares the median of its first and last readings and needs at least 3.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4 px-0">
        <Table>
          <thead><tr><Th>Period</Th><Th>Trend</Th><Th>Rank<Help text={HELP.bsr} /></Th><Th>Rank change</Th><Th>Price change</Th><Th>New reviews</Th><Th>Readings</Th></tr></thead>
          <tbody>
            {Object.entries(t.windows).map(([d, w]) => (
              <tr key={d}>
                <Td>{WINDOW_LABEL[d]}</Td>
                <Td><TrendArrow direction={w.direction} /></Td>
                <Td className="tabular-nums whitespace-nowrap">{w.start_rank ? `#${formatNum(w.start_rank)} → #${formatNum(w.end_rank)}` : "—"}</Td>
                <Td className={cn("tabular-nums", (w.rank_change_pct ?? 0) > 0 ? "text-emerald-700" : (w.rank_change_pct ?? 0) < 0 ? "text-red-700" : "")}>
                  {w.rank_change_pct !== null ? `${pct(w.rank_change_pct)} ${w.rank_change_pct > 0 ? "better" : w.rank_change_pct < 0 ? "worse" : ""}` : "—"}
                </Td>
                <Td className="tabular-nums">{pct(w.price_change_pct)}</Td>
                <Td className="tabular-nums">{w.review_growth !== null ? `+${formatNum(w.review_growth)}` : "—"}</Td>
                <Td className="tabular-nums">{w.observations}</Td>
              </tr>
            ))}
          </tbody>
        </Table>
        <div className="grid grid-cols-1 gap-4 px-5 sm:grid-cols-3">
          <div><div className="text-xs text-muted">Rank steadiness (90 days)</div><div className="text-sm font-medium">
            {t.consistency_cv === null ? "Not enough readings" : `${t.consistency_cv < 0.25 ? "Steady" : t.consistency_cv < 0.5 ? "Moderate" : "Jumpy"} (varies ${Math.round(t.consistency_cv * 100)}%)`}</div></div>
          <div><div className="text-xs text-muted">New reviews per month</div><div className="text-sm font-medium tabular-nums">{t.review_velocity_30d !== null ? formatNum(Math.round(t.review_velocity_30d)) : "—"}</div></div>
          <div><div className="text-xs text-muted">Seasonality</div><div className="text-sm font-medium">{t.seasonality.status === "unknown" ? "Unknown" : t.seasonality.status}</div><div className="text-xs text-muted">{t.seasonality.reason}</div></div>
        </div>
      </CardContent>
    </Card>
  );
}

function SearchInterestCard({ a, p, onChange }: { a: Analysis; p: ProductDetail; onChange: () => void }) {
  const [kw, setKw] = useState(p.trend_keyword ?? "");
  const [busy, setBusy] = useState(false);
  const series = a.search_interest[0];

  async function save() {
    setBusy(true);
    try { await api(`/products/${p.id}`, { method: "PATCH", body: JSON.stringify({ trend_keyword: kw }) }); onChange(); } finally { setBusy(false); }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Search interest<Help text={HELP.searchInterest} /></CardTitle>
        <CardDescription>
          Link a search phrase you have imported from Google Trends (on <Link href="/sources" className="text-primary hover:underline">Data Sources</Link>). It feeds the growth part of the score.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        <div className="flex max-w-md gap-2">
          <Input value={kw} onChange={(e) => setKw(e.target.value)} placeholder="e.g. spice rack" />
          <Button variant="outline" onClick={save} disabled={busy || kw === (p.trend_keyword ?? "")}><Link2 className="h-4 w-4" />Link</Button>
        </div>
        {p.trend_keyword && !series && <p className="text-sm text-muted">No imported data for “{p.trend_keyword}” yet.</p>}
        {series && (
          <>
            <p className="text-sm">
              “{series.keyword}” in {series.geo}: {series.points.length} periods
              {series.change_pct !== null && <>, latest 12 vs previous 12: <b className={series.change_pct >= 0.1 ? "text-emerald-700" : series.change_pct <= -0.1 ? "text-red-700" : ""}>{pct(series.change_pct)}</b></>}
            </p>
            <div className="h-48">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={series.points.map((x) => ({ t: new Date(x.period_start).getTime(), v: x.value }))} margin={{ left: -20, right: 8 }}>
                  <CartesianGrid vertical={false} stroke="var(--grid)" />
                  <XAxis dataKey="t" type="number" scale="time" domain={["dataMin", "dataMax"]} tickFormatter={(t) => new Date(t).toLocaleDateString("en-IN", { month: "short", year: "2-digit" })} tick={{ fontSize: 11, fill: "#666" }} tickLine={false} axisLine={false} minTickGap={30} />
                  <YAxis domain={[0, 100]} tick={{ fontSize: 11, fill: "#666" }} tickLine={false} axisLine={false} />
                  <Tooltip labelFormatter={(t) => formatDate(new Date(Number(t)).toISOString())} formatter={(v) => [v, "Interest"]} contentStyle={{ fontSize: 12, borderRadius: 8 }} />
                  <Line dataKey="v" stroke="var(--series-1)" strokeWidth={2} dot={false} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </>
        )}
      </CardContent>
    </Card>
  );
}

export function ProductAnalysis({ p, tick, onChange }: { p: ProductDetail; tick: string; onChange: () => void }) {
  const { data, error, reload } = useApi(() => api<Analysis>(`/products/${p.id}/analysis`), [p.id, tick]);
  if (error) return <p className="text-sm text-red-700">Could not load analysis: {error}</p>;
  if (!data) return <p className="text-sm text-muted">Loading analysis…</p>;
  const refresh = () => { reload(); onChange(); };
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-2">
        <ScoreCard a={data} />
        <SearchInterestCard key={p.trend_keyword ?? ""} a={data} p={p} onChange={refresh} />
      </div>
      <TrendCard a={data} />
      <CompetitionCard a={data} p={p} onFetched={refresh} />
    </div>
  );
}
