"use client";

import { AlertTriangle, CheckCircle2, Database, FlaskConical, Play, Radar } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { CompetitionBadge, ConfidenceBadge, ErrorBox, Help, PageHeader, ScorePill, RankChange, SourceBadge, useApi } from "@/components/common";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, Td, Th } from "@/components/ui/table";
import { api, FLAG_LABELS, HELP, STATUS_LABELS, type Dashboard } from "@/lib/api";
import { formatDate, formatINR, formatNum } from "@/lib/utils";

function Stat({ label, value, sub, icon: Icon, help }: { label: string; value: string; sub?: string; icon: React.ElementType; help?: string }) {
  return (
    <Card>
      <CardContent className="flex items-start justify-between p-5">
        <div>
          <div className="text-xs text-muted">{label}{help && <Help text={help} />}</div>
          <div className="mt-1 text-2xl font-semibold tabular-nums">{value}</div>
          {sub && <div className="mt-1 text-xs text-muted">{sub}</div>}
        </div>
        <Icon className="h-5 w-5 text-slate-400" />
      </CardContent>
    </Card>
  );
}

export default function DashboardPage() {
  const { data, error, loading, reload } = useApi(() => api<Dashboard>("/dashboard"));
  const [running, setRunning] = useState(false);

  async function runDemo() {
    setRunning(true);
    try {
      await api("/discovery/run", { method: "POST", body: JSON.stringify({ source: data?.keepa_configured ? "keepa" : "demo", max_products: 100 }) });
      reload();
    } finally {
      setRunning(false);
    }
  }

  if (error) return <ErrorBox message={error} />;
  if (loading && !data) return <div className="text-sm text-muted">Loading dashboard…</div>;
  if (!data) return null;

  const onlySimulated = data.total_products > 0 && data.live_products === 0;
  const flags = Object.entries(data.flag_counts);
  const maxFlag = Math.max(1, ...flags.map(([, n]) => n));

  return (
    <>
      <PageHeader
        title="Dashboard"
        description="Products discovered so far, how many pass your beginner filters, and what is moving."
        actions={
          <>
            <Link href="/hot"><Button variant="outline">Hot products</Button></Link>
            <Button onClick={runDemo} disabled={running}>
              <Play className="h-4 w-4" />{running ? "Running…" : data.keepa_configured ? "Run Keepa scan" : "Refresh demo data"}
            </Button>
          </>
        }
      />

      {onlySimulated && (
        <div className="mb-6 flex gap-3 rounded-lg border border-amber-300 bg-amber-50 p-4 text-sm text-amber-900">
          <FlaskConical className="mt-0.5 h-4 w-4 shrink-0" />
          <div>
            <b>You are looking at simulated demo data.</b> None of these products, prices or ranks are real Amazon listings.
            Add a Keepa API key (see <Link className="underline" href="/sources">Data Sources</Link>) or import a file to research real products.
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Stat label="Products tracked (not rejected)" value={formatNum(data.total_products)} sub={`${data.live_products} live · ${data.simulated_products} simulated`} icon={Database} />
        <Stat label="Pass beginner filters" help={HELP.passes} value={formatNum(data.passing_filters)}
          sub={data.total_products ? `${Math.round((data.passing_filters / data.total_products) * 100)}% of tracked` : undefined} icon={CheckCircle2} />
        <Stat label="Fail a hard filter" value={formatNum(data.total_products - data.passing_filters)} sub="Fragile, electronic, price, weight…" icon={AlertTriangle} />
        <Stat label="Last discovery run" value={data.last_run ? data.last_run.source : "—"}
          sub={data.last_run ? `${data.last_run.status} · ${formatDate(data.last_run.started_at, true)}` : "No runs yet"} icon={Radar} />
      </div>

      <div className="mt-4 grid grid-cols-2 gap-3 md:grid-cols-5">
        {(["investigating", "sample_requested", "watchlist", "rejected"] as const).map((st) => (
          <Link key={st} href={`/discovery?status=${st}`} className="rounded-lg border border-border bg-card px-4 py-3 hover:bg-slate-50">
            <div className="text-xs text-muted">{STATUS_LABELS[st]}</div>
            <div className="text-lg font-semibold tabular-nums">{formatNum(data.status_counts[st] ?? 0)}</div>
          </Link>
        ))}
        <Link href="/categories" className="flex items-center justify-center rounded-lg border border-dashed border-border px-4 py-3 text-sm text-primary hover:bg-slate-50">
          Explore categories →
        </Link>
      </div>

      <div className="mt-6 grid grid-cols-1 gap-4 xl:grid-cols-3">
        <Card className="xl:col-span-2">
          <CardHeader>
            <CardTitle>Products by category</CardTitle>
            <CardDescription>Tracked products and how many pass your price, weight and risk filters.</CardDescription>
          </CardHeader>
          <CardContent>
            <div className="h-72">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={data.categories} margin={{ left: -10, right: 8 }} barGap={2}>
                  <CartesianGrid vertical={false} stroke="var(--grid)" />
                  <XAxis dataKey="category" tick={{ fontSize: 11, fill: "#666" }} interval={0} angle={-20} textAnchor="end" height={60} tickLine={false} axisLine={false} />
                  <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: "#666" }} tickLine={false} axisLine={false} />
                  <Tooltip cursor={{ fill: "rgba(0,0,0,0.04)" }} contentStyle={{ fontSize: 12, borderRadius: 8 }} />
                  <Legend wrapperStyle={{ fontSize: 12 }} formatter={(v) => <span style={{ color: "var(--foreground)" }}>{v}</span>} />
                  <Bar dataKey="total" name="Tracked" fill="var(--series-1)" radius={[4, 4, 0, 0]} maxBarSize={22} />
                  <Bar dataKey="passing" name="Pass filters" fill="var(--series-2)" radius={[4, 4, 0, 0]} maxBarSize={22} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Risk flags</CardTitle>
            <CardDescription>How often each research flag appears across tracked products.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-2.5">
            {flags.length === 0 && <div className="text-sm text-muted">No flags.</div>}
            {flags.map(([flag, n]) => (
              <Link key={flag} href={`/discovery?flag=${flag}`} className="block group">
                <div className="flex justify-between text-xs"><span className="group-hover:underline">{FLAG_LABELS[flag] ?? flag}</span><span className="tabular-nums text-muted">{n}</span></div>
                <div className="mt-1 h-1.5 rounded-full bg-slate-100"><div className="h-1.5 rounded-full bg-[var(--series-1)]" style={{ width: `${(n / maxFlag) * 100}%` }} /></div>
              </Link>
            ))}
          </CardContent>
        </Card>
      </div>

      <div className="mt-6 grid grid-cols-1 gap-4 xl:grid-cols-3">
        <Card className="xl:col-span-2">
          <CardHeader>
            <CardTitle>Top opportunities passing your filters<Help text={HELP.score} /></CardTitle>
            <CardDescription>
              Highest opportunity scores first, with confidence shown separately. Profit and supplier parts of the
              score are provisional until you enter your own costs and verify suppliers (Phase 6), so treat these as products to research, not to buy.
            </CardDescription>
          </CardHeader>
          <CardContent className="px-0">
            <Table>
              <thead><tr><Th>Product</Th><Th>Score</Th><Th>Competition</Th><Th>Price</Th><Th>BSR<Help text={HELP.bsr} /></Th><Th>Data</Th></tr></thead>
              <tbody>
                {data.top_candidates.map((p) => (
                  <tr key={p.id} className="hover:bg-slate-50">
                    <Td className="max-w-xs"><Link href={`/products/${p.id}`} className="line-clamp-1 font-medium hover:underline">{p.title}</Link><div className="text-xs text-muted">{p.category}</div></Td>
                    <Td><ScorePill score={p.opportunity_score} cls={p.score_class} confidence={p.score_confidence} /></Td>
                    <Td><CompetitionBadge level={p.competition_level} /></Td>
                    <Td className="tabular-nums">{formatINR(p.current_price)}</Td>
                    <Td className="tabular-nums">{formatNum(p.sales_rank)}</Td>
                    <Td><SourceBadge p={p} /></Td>
                  </tr>
                ))}
                {data.top_candidates.length === 0 && <tr><Td colSpan={6} className="text-muted">No products pass the filters yet.</Td></tr>}
              </tbody>
            </Table>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Biggest rank improvements</CardTitle>
            <CardDescription>Change since the previous observation. One movement is not proof of sales growth.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            {data.top_rank_improvers.map((p) => (
              <Link key={p.id} href={`/products/${p.id}`} className="block rounded-md p-2 -mx-2 hover:bg-slate-50">
                <div className="line-clamp-1 text-sm font-medium">{p.title}</div>
                <div className="mt-1 flex items-center gap-2 text-xs text-muted">
                  #{formatNum(p.previous_sales_rank)} → #{formatNum(p.sales_rank)} <RankChange change={p.rank_change} previous={p.previous_sales_rank} />
                </div>
                <div className="mt-1 flex gap-1"><ConfidenceBadge level={p.data_confidence} />{p.is_simulated && <Badge variant="sim">Simulated</Badge>}</div>
              </Link>
            ))}
            {data.top_rank_improvers.length === 0 && <div className="text-sm text-muted">No rank improvements observed yet.</div>}
          </CardContent>
        </Card>
      </div>
    </>
  );
}
