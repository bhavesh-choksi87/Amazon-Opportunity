"use client";

import { Ban, Columns3, Eye, Package, Search, Sparkles } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { AILabel, AIStatusBanner, useAIStatus } from "@/components/ai";
import { VERDICTS } from "@/components/ai-report";
import { CompetitionBadge, ErrorBox, PageHeader, useApi } from "@/components/common";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Label } from "@/components/ui/input";
import { Table, Td, Th } from "@/components/ui/table";
import { api, type InvestmentReport, type Pick, type ProductStatus, type Profile, type Recommendation } from "@/lib/api";
import { useCompare } from "@/lib/compare";
import { cn, formatDate, formatINR } from "@/lib/utils";

type Candidate = { id: number; title: string; category: string | null; subcategory: string | null; score: number | null; confidence: number | null; competition: string | null; is_simulated: boolean };

export default function AssistantPage() {
  const status = useAIStatus();
  const profile = useApi(() => api<Profile>("/profile"));
  const cands = useApi(() => api<Candidate[]>("/ai/candidates"));
  const history = useApi(() => api<Recommendation[]>("/ai/recommendations"));
  const reports = useApi(() => api<InvestmentReport[]>("/ai/reports"));
  const [budget, setBudget] = useState<string | null>(null);
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [shown, setShown] = useState<number | null>(null);
  const on = !!status.data?.enabled;
  const budgetValue = budget ?? profile.data?.budget_inr ?? "75000";

  async function ask() {
    setBusy(true); setErr(null);
    try {
      const r = await api<Recommendation>("/ai/recommendations", { method: "POST", body: JSON.stringify({ budget: Number(budgetValue), notes: notes || null }) });
      if (r.status === "failed") setErr(r.error);
      setShown(r.id);
      history.reload();
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  }

  const current = history.data?.find((r) => (shown ? r.id === shown : r.status === "succeeded"));
  return (
    <>
      <PageHeader title="AI Assistant" description="Ask Claude which products to investigate first. It picks at most 5 from a shortlist our system builds (beginner filters passed, best scores, no more than 3 from one niche) and sizes first orders to your budget." />
      <AIStatusBanner status={status.data} />
      <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-[minmax(0,360px)_minmax(0,1fr)]">
        <div className="space-y-4">
          <Card>
            <CardHeader><CardTitle>Ask for picks</CardTitle></CardHeader>
            <CardContent className="space-y-3">
              <div><Label>Total budget (₹)</Label><Input type="number" min={1} value={budgetValue} onChange={(e) => setBudget(e.target.value)} /></div>
              <div><Label>Anything Claude should know (optional)</Label>
                <textarea className="min-h-20 w-full rounded-md border border-border bg-white p-2 text-sm" value={notes} maxLength={1000}
                  placeholder="e.g. I prefer kitchen products; I can store about 300 units at home" onChange={(e) => setNotes(e.target.value)} />
              </div>
              <Button onClick={ask} disabled={!on || busy || !cands.data?.length}><Sparkles className="h-4 w-4" />{busy ? "Thinking… (can take a minute)" : "Recommend up to 5 products"}</Button>
              {err && <ErrorBox message={err} />}
            </CardContent>
          </Card>
          <Card>
            <CardHeader><CardTitle>Shortlist Claude will see</CardTitle><CardDescription>Built by the app, not by AI. {cands.data?.length ?? 0} products.</CardDescription></CardHeader>
            <CardContent className="space-y-1.5 text-sm">
              {cands.data?.map((c) => (
                <div key={c.id} className="flex items-center gap-2">
                  <span className="w-7 text-right font-semibold">{c.score}</span>
                  <Link href={`/products/${c.id}`} className="min-w-0 flex-1 truncate hover:underline" title={c.title}>{c.title}</Link>
                  <CompetitionBadge level={c.competition} />
                </div>
              ))}
            </CardContent>
          </Card>
          {history.data && history.data.length > 0 && (
            <Card>
              <CardHeader><CardTitle>Earlier answers</CardTitle></CardHeader>
              <CardContent className="space-y-1 text-sm">
                {history.data.map((r) => (
                  <button key={r.id} onClick={() => setShown(r.id)} className={cn("block w-full rounded px-2 py-1 text-left hover:bg-slate-50", current?.id === r.id && "bg-primary/10")}>
                    {formatDate(r.created_at, true)} · {r.status === "succeeded" ? `${r.output.picks.length} picks` : "failed"}
                  </button>
                ))}
              </CardContent>
            </Card>
          )}
        </div>
        <div className="min-w-0 space-y-4">
          {current && current.status === "failed" && <ErrorBox message={current.error ?? "Failed"} />}
          {current && current.status === "succeeded" && <RecommendationView r={current} />}
          {!current && <Card><CardContent className="pt-4 text-sm text-muted">{on ? "No recommendations yet. Set your budget and ask." : "Recommendations appear here once AI is switched on. Nothing is shown without it."}</CardContent></Card>}
          <Card>
            <CardHeader><CardTitle>Recent AI investment reports</CardTitle><CardDescription>Write one from any product page.</CardDescription></CardHeader>
            <CardContent>
              {reports.data?.length ? (
                <Table>
                  <thead><tr><Th>Product</Th><Th>Verdict</Th><Th>Written</Th></tr></thead>
                  <tbody>{reports.data.filter((r) => r.status === "succeeded").map((r) => (
                    <tr key={r.id}><Td><Link className="hover:underline" href={`/products/${r.product_id}`}>{r.product_title}</Link></Td>
                      <Td><Badge variant={VERDICTS[r.output.verdict]?.variant}>{VERDICTS[r.output.verdict]?.label}</Badge></Td><Td>{formatDate(r.created_at, true)}</Td></tr>
                  ))}</tbody>
                </Table>
              ) : <div className="text-sm text-muted">None yet.</div>}
            </CardContent>
          </Card>
        </div>
      </div>
    </>
  );
}

function RecommendationView({ r }: { r: Recommendation }) {
  const o = r.output;
  return (
    <>
      <AILabel model={r.model} at={r.created_at} simulated={r.used_simulated_data} />
      <Card>
        <CardContent className="space-y-2 pt-4 text-sm">
          <p>{o.portfolio_advice}</p>
          <p className={cn("font-medium", o.fits_budget ? "text-emerald-700" : "text-red-700")}>
            First orders plus launch costs: {formatINR(o.total_first_order_cost_inr)} of your {formatINR(o.budget_inr)} budget{o.fits_budget ? "" : " (over budget: order fewer units)"}. Calculated by the app from your costs, not by Claude.
          </p>
          <p className="text-xs text-orange-800">{o.data_warning}</p>
        </CardContent>
      </Card>
      {o.picks.map((p, i) => <PickCard key={p.product_id} p={p} rank={i + 1} />)}
      {o.avoid.length > 0 && (
        <Card>
          <CardHeader><CardTitle>Tempting, but skip for now</CardTitle></CardHeader>
          <CardContent className="space-y-1 text-sm">
            {o.avoid.map((a) => <div key={a.product_id}><Link className="font-medium hover:underline" href={`/products/${a.product_id}`}>{a.title}</Link>: {a.reason}</div>)}
          </CardContent>
        </Card>
      )}
    </>
  );
}

const ACTIONS: { status: ProductStatus; label: string; icon: React.ElementType }[] = [
  { status: "investigating", label: "Investigate", icon: Search },
  { status: "sample_requested", label: "Request sample", icon: Package },
  { status: "watchlist", label: "Watchlist", icon: Eye },
  { status: "rejected", label: "Reject", icon: Ban },
];

function PickCard({ p, rank }: { p: Pick; rank: number }) {
  const compare = useCompare();
  const [status, setStatus] = useState<ProductStatus | null>(null);
  async function act(s: ProductStatus) {
    await api(`/products/${p.product_id}`, { method: "PATCH", body: JSON.stringify({ status: s }) });
    setStatus(s);
  }
  return (
    <Card>
      <CardHeader>
        <div className="flex flex-wrap items-start gap-2">
          <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-primary text-sm font-semibold text-white">{rank}</div>
          <div className="min-w-0 flex-1">
            <CardTitle><Link className="hover:underline" href={`/products/${p.product_id}`}>{p.title}</Link></CardTitle>
            <CardDescription>{p.headline}</CardDescription>
          </div>
          <div className="flex flex-wrap items-center gap-1">
            {p.simulated && <Badge variant="sim">Simulated</Badge>}
            <Badge>Score {p.score ?? "—"}</Badge><Badge>Margin {p.margin_pct}%</Badge><CompetitionBadge level={p.competition} />
            <Badge variant={p.confidence === "high" ? "ok" : p.confidence === "medium" ? "info" : "warn"}>AI confidence: {p.confidence}</Badge>
          </div>
        </div>
      </CardHeader>
      <CardContent className="space-y-3 text-sm">
        <div className="grid gap-3 md:grid-cols-3">
          <Bullets title="Why" items={p.why} />
          <Bullets title="Risks" items={p.risks} />
          <Bullets title="Next steps" items={p.first_steps} />
        </div>
        <div className="text-muted">Suggested first order: {p.suggested_first_order_units} units, about {formatINR(p.estimated_first_order_cost_inr)} including launch costs (the app&apos;s calculation).</div>
        <div className="flex flex-wrap gap-2">
          {ACTIONS.map((a) => (
            <Button key={a.status} size="sm" variant={status === a.status ? "default" : "outline"} onClick={() => act(a.status)}><a.icon className="h-4 w-4" />{a.label}</Button>
          ))}
          <Button size="sm" variant={compare.has(p.product_id) ? "default" : "outline"} onClick={() => compare.toggle(p.product_id)}><Columns3 className="h-4 w-4" />{compare.has(p.product_id) ? "In comparison ✓" : "Compare"}</Button>
          <Link href={`/profitability?product=${p.product_id}`} className="self-center text-xs text-primary hover:underline">Check the numbers</Link>
        </div>
      </CardContent>
    </Card>
  );
}

function Bullets({ title, items }: { title: string; items: string[] }) {
  return (
    <div>
      <div className="mb-1 text-xs font-medium uppercase text-muted">{title}</div>
      <ul className="list-disc space-y-0.5 pl-4">{items.map((x) => <li key={x}>{x}</li>)}</ul>
    </div>
  );
}
