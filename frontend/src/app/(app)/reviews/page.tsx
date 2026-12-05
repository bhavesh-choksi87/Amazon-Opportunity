"use client";

import { Sparkles, Trash2, Upload } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { AILabel, AIStatusBanner, useAIStatus } from "@/components/ai";
import { ErrorBox, PageHeader, useApi } from "@/components/common";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Label, Select } from "@/components/ui/input";
import { api, type ProductPage, type ReviewAnalysis, type ReviewDataset, type ReviewDatasetDetail, type ReviewGroup } from "@/lib/api";
import { cn, formatDate, formatNum } from "@/lib/utils";

export default function ReviewsPage() {
  return <Suspense fallback={<div className="text-sm text-muted">Loading…</div>}><Reviews /></Suspense>;
}

function Reviews() {
  const sp = useSearchParams();
  const router = useRouter();
  const selected = sp.get("id");
  const status = useAIStatus();
  const list = useApi(() => api<ReviewDataset[]>("/reviews/datasets"));
  return (
    <>
      <PageHeader title="Review Intelligence"
        description="Upload customer reviews you are allowed to use (for example an export from an authorised research tool). Claude groups what buyers complain about and what they praise, so you can make a better version. We never scrape or invent reviews." />
      <AIStatusBanner status={status.data} />
      <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-[minmax(0,360px)_minmax(0,1fr)]">
        <div className="space-y-4">
          <UploadCard onDone={(id) => { list.reload(); router.push(`/reviews?id=${id}`); }} />
          <Card>
            <CardHeader><CardTitle>Your review files</CardTitle></CardHeader>
            <CardContent className="space-y-2">
              {list.error && <ErrorBox message={list.error} />}
              {list.data?.length === 0 && <div className="text-sm text-muted">No review files yet.</div>}
              {list.data?.map((d) => (
                <Link key={d.id} href={`/reviews?id=${d.id}`}
                  className={cn("block rounded-md border p-2 text-sm hover:bg-slate-50", String(d.id) === selected ? "border-primary bg-primary/5" : "border-border")}>
                  <div className="font-medium">{d.name}</div>
                  <div className="text-xs text-muted">{formatNum(d.review_count)} reviews · {d.source} · {formatDate(d.source_date ?? d.uploaded_at)}</div>
                  <div className="mt-1 flex gap-1">
                    {d.latest_analysis ? <Badge variant={d.latest_analysis.status === "succeeded" ? "ok" : "danger"}>{d.latest_analysis.status === "succeeded" ? "Analysed" : "Analysis failed"}</Badge> : <Badge>Not analysed</Badge>}
                    {d.product_simulated && <Badge variant="sim">Simulated product</Badge>}
                  </div>
                </Link>
              ))}
            </CardContent>
          </Card>
        </div>
        <div className="min-w-0">
          {selected ? <DatasetView key={selected} id={selected} aiOn={!!status.data?.enabled} onChanged={list.reload} onDeleted={() => { list.reload(); router.push("/reviews"); }} />
            : <Card><CardContent className="pt-4 text-sm text-muted">Pick or upload a review file. Columns are matched loosely: a review text column is required (named &quot;review&quot;, &quot;review text&quot;, &quot;body&quot; or &quot;text&quot;); rating, title, date and verified are used when present.</CardContent></Card>}
        </div>
      </div>
    </>
  );
}

function UploadCard({ onDone }: { onDone: (id: number) => void }) {
  const products = useApi(() => api<ProductPage>("/products?sort=-score&page_size=100"));
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const fd = new FormData(e.currentTarget);
    if (!fd.get("product_id")) fd.delete("product_id");
    if (!fd.get("source_date")) fd.delete("source_date");
    setBusy(true); setMsg(null);
    try {
      const d = await api<ReviewDataset>("/reviews/datasets", { method: "POST", body: fd });
      onDone(d.id);
    } catch (err) { setMsg((err as Error).message); } finally { setBusy(false); }
  }
  return (
    <Card>
      <CardHeader><CardTitle>Upload reviews</CardTitle><CardDescription>CSV or Excel, up to 4 MB (the hosting limit on Vercel).</CardDescription></CardHeader>
      <CardContent>
        <form onSubmit={submit} className="space-y-3">
          <div><Label>File</Label><Input type="file" name="file" accept=".csv,.xlsx,.xlsm,.txt" required /></div>
          <div><Label>Name</Label><Input name="name" required placeholder="e.g. Drawer organiser competitor reviews" /></div>
          <div><Label>Where the reviews came from</Label><Input name="source" required minLength={3} placeholder="e.g. Helium 10 export, my own survey" /></div>
          <div><Label>Date the data was collected</Label><Input type="date" name="source_date" /></div>
          <div><Label>Product (optional)</Label>
            <Select name="product_id" defaultValue="">
              <option value="">Not linked to a product</option>
              {products.data?.items.map((p) => <option key={p.id} value={p.id}>{p.title.slice(0, 80)}</option>)}
            </Select>
          </div>
          <Button type="submit" disabled={busy}><Upload className="h-4 w-4" />{busy ? "Uploading…" : "Upload"}</Button>
          {msg && <div className="text-sm text-red-700">{msg}</div>}
        </form>
      </CardContent>
    </Card>
  );
}

function DatasetView({ id, aiOn, onChanged, onDeleted }: { id: string; aiOn: boolean; onChanged: () => void; onDeleted: () => void }) {
  const { data: d, error, reload } = useApi(() => api<ReviewDatasetDetail>(`/reviews/datasets/${id}`), [id]);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  if (error) return <ErrorBox message={error} />;
  if (!d) return <div className="text-sm text-muted">Loading…</div>;
  async function analyse() {
    setBusy(true); setMsg(null);
    try {
      const r = await api<ReviewAnalysis>(`/reviews/datasets/${id}/analyse`, { method: "POST" });
      if (r.status === "failed") setMsg(r.error);
      reload(); onChanged();
    } catch (e) { setMsg((e as Error).message); } finally { setBusy(false); }
  }
  async function remove() {
    await api(`/reviews/datasets/${id}`, { method: "DELETE" });
    onDeleted();
  }
  const a = d.latest_analysis;
  return (
    <div className="space-y-4">
      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <CardTitle>{d.name}</CardTitle>
              <CardDescription>
                Source: {d.source}. Collected {formatDate(d.source_date)}; uploaded {formatDate(d.uploaded_at, true)}{d.filename ? ` from ${d.filename}` : ""}.
                {d.product_id && <> Product: <Link className="text-primary hover:underline" href={`/products/${d.product_id}`}>{d.product_title}</Link>.</>}
              </CardDescription>
            </div>
            <div className="flex gap-2">
              <Button onClick={analyse} disabled={!aiOn || busy} title={aiOn ? "Send these reviews to Claude" : "Add an Anthropic API key to turn this on"}>
                <Sparkles className="h-4 w-4" />{busy ? "Analysing… (can take a minute)" : a ? "Analyse again" : "Analyse with Claude"}
              </Button>
              <Button variant="outline" onClick={remove} title="Delete this file"><Trash2 className="h-4 w-4" /></Button>
            </div>
          </div>
        </CardHeader>
        <CardContent className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-5">
          <Fact label="Reviews" v={formatNum(d.review_count)} />
          <Fact label="4-5 stars" v={formatNum(d.positive_count)} />
          <Fact label="1-3 stars" v={formatNum(d.critical_count)} />
          <Fact label="No rating" v={formatNum(d.unrated_count)} />
          <Fact label="Average" v={d.avg_rating ? `${d.avg_rating} ★` : "—"} />
          <div className="col-span-full text-xs text-muted">Review dates: {formatDate(d.first_review_at)} to {formatDate(d.last_review_at)}. These counts come straight from your file.</div>
          {msg && <div className="col-span-full text-sm text-red-700">{msg}</div>}
        </CardContent>
      </Card>
      {a && a.status === "failed" && <ErrorBox message={`Last analysis failed: ${a.error}`} />}
      {a && a.status === "succeeded" && (
        <>
          <AILabel model={a.model} at={a.created_at} simulated={!!d.product_simulated} />
          <p className="text-xs text-muted">Claude grouped the reviews into themes. Review counts and percentages are counted by the app from the review IDs, not by Claude. Quotes marked &quot;exact&quot; were checked word-for-word against the review.</p>
          {a.output.notes.map((n) => <div key={n} className="text-xs text-orange-800">{n}</div>)}
          <Group title="What buyers complain about" sub="1-3 star and unrated reviews" g={a.output.groups.critical} tone="bad" />
          <Group title="What buyers like" sub="4-5 star and unrated reviews" g={a.output.groups.positive} tone="good" />
        </>
      )}
      <Card>
        <CardHeader><CardTitle>Reviews in this file</CardTitle><CardDescription>Showing {Math.min(d.reviews.length, 50)} of {formatNum(d.review_count)}.</CardDescription></CardHeader>
        <CardContent className="space-y-2">
          {d.reviews.slice(0, 50).map((r) => (
            <div key={r.id} className="border-b border-border pb-2 text-sm last:border-0">
              <div className="text-xs text-muted">#{r.id} · {r.rating ? `${r.rating} ★` : "no rating"} · {formatDate(r.review_date)}{r.verified ? " · verified purchase" : ""}</div>
              {r.title && <div className="font-medium">{r.title}</div>}
              <div>{r.body}</div>
            </div>
          ))}
        </CardContent>
      </Card>
    </div>
  );
}

function Fact({ label, v }: { label: string; v: string }) {
  return <div><div className="text-xs text-muted">{label}</div><div className="text-lg font-semibold">{v}</div></div>;
}

function Group({ title, sub, g, tone }: { title: string; sub: string; g: ReviewGroup | undefined; tone: "good" | "bad" }) {
  if (!g) return null;
  return (
    <Card>
      <CardHeader><CardTitle>{title}</CardTitle><CardDescription>{sub}: {formatNum(g.analysed)} analysed of {formatNum(g.total)}. {g.summary}</CardDescription></CardHeader>
      <CardContent className="space-y-3">
        {g.themes.length === 0 && <div className="text-sm text-muted">No clear themes.</div>}
        {g.themes.map((t) => (
          <div key={t.title} className="rounded-md border border-border p-3">
            <div className="flex flex-wrap items-center gap-2">
              <div className="font-medium">{t.title}</div>
              <Badge>{t.category.replace("_", " ")}</Badge>
              <span className={cn("ml-auto text-sm font-semibold", tone === "bad" ? "text-red-700" : "text-emerald-700")}>{t.count} reviews · {t.share_pct}%</span>
            </div>
            <div className="mt-1 h-1.5 w-full rounded bg-slate-100"><div className={cn("h-1.5 rounded", tone === "bad" ? "bg-red-400" : "bg-emerald-500")} style={{ width: `${Math.min(t.share_pct, 100)}%` }} /></div>
            <p className="mt-2 text-sm">{t.description}</p>
            <ul className="mt-2 space-y-1 text-sm">
              {t.excerpts.map((e) => (
                <li key={e.review_id} className="border-l-2 border-slate-200 pl-2 text-slate-700">
                  &ldquo;{e.quote}&rdquo; <span className="text-xs text-muted">review #{e.review_id}{e.rating ? `, ${e.rating} ★` : ""} · {e.verified_quote ? "exact quote" : "opening of review (Claude's quote could not be matched)"}</span>
                </li>
              ))}
            </ul>
            <div className="mt-2 grid gap-2 text-sm sm:grid-cols-2">
              <div><span className="text-xs font-medium uppercase text-muted">Improve</span><div>{t.suggested_improvement}</div></div>
              <div><span className="text-xs font-medium uppercase text-muted">Commercial advantage</span><div>{t.commercial_advantage}</div></div>
            </div>
          </div>
        ))}
      </CardContent>
    </Card>
  );
}
