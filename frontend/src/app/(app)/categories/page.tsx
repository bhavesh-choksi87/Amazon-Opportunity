"use client";

import { ChevronRight, FolderTree, Play, RefreshCw, Search } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { ErrorBox, Help, PageHeader, useApi } from "@/components/common";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Label, Select } from "@/components/ui/input";
import { api, HELP, qs, type Category, type DiscoveryRun, type Source } from "@/lib/api";
import { cn, formatNum } from "@/lib/utils";

function Level({ source, parent, onLoaded, onPick, picked }: {
  source: string; parent: Category | null; onLoaded: () => void; onPick: (c: Category) => void; picked: string | null;
}) {
  const cats = useApi(() => api<Category[]>(`/categories${qs({ source, parent_id: parent?.external_id })}`), [source, parent?.external_id]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  async function load() {
    setBusy(true); setErr(null);
    try {
      await api("/categories/load", { method: "POST", body: JSON.stringify({ source, parent_id: parent?.external_id ?? null }) });
      cats.reload(); onLoaded();
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  }

  return (
    <Card className="min-w-0">
      <CardHeader className="flex-row items-center justify-between">
        <CardTitle className="truncate">{parent ? parent.name : "Main categories"}</CardTitle>
        <Button size="sm" variant="ghost" onClick={load} disabled={busy} title="Fetch this level again from the data source">
          <RefreshCw className={cn("h-3.5 w-3.5", busy && "animate-spin")} />
        </Button>
      </CardHeader>
      <CardContent className="px-2">
        {err && <p className="px-3 pb-2 text-xs text-red-700">{err}</p>}
        {cats.data?.length === 0 && (
          <div className="px-3 pb-3 text-sm text-muted">
            Not loaded yet. <button className="text-primary underline" onClick={load} disabled={busy}>{busy ? "Loading…" : "Load from source"}</button>
          </div>
        )}
        <ul className="max-h-[480px] overflow-y-auto">
          {cats.data?.map((c) => (
            <li key={c.external_id}>
              <button onClick={() => onPick(c)}
                className={cn("flex w-full items-center gap-2 rounded-md px-3 py-2 text-left text-sm hover:bg-slate-50", picked === c.external_id && "bg-primary/10 text-primary")}>
                <span className="flex-1 truncate">{c.name}</span>
                {c.tracked_products > 0 && <Badge variant="info" title="Products you already track here">{c.tracked_products}</Badge>}
                {c.has_children && <ChevronRight className="h-4 w-4 text-slate-400" />}
              </button>
            </li>
          ))}
        </ul>
      </CardContent>
    </Card>
  );
}

export default function CategoriesPage() {
  const sources = useApi(() => api<Source[]>("/sources"));
  const keepaReady = sources.data?.find((s) => s.name === "keepa")?.status === "configured";
  const [sourceChoice, setSource] = useState<string | null>(null);
  const source = sourceChoice ?? (keepaReady ? "keepa" : "demo");
  const [path, setPath] = useState<Category[]>([]);
  const [tick, setTick] = useState(0);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const selected = path[path.length - 1] ?? null;

  function pick(depth: number, c: Category) {
    setPath([...path.slice(0, depth), c]);
    setMsg(null);
  }

  async function findBestSellers() {
    if (!selected) return;
    setBusy(true); setMsg(null);
    try {
      const r = await api<DiscoveryRun>("/discovery/run", { method: "POST", body: JSON.stringify({ source, mode: "bestsellers", category_ids: [selected.external_id], max_products: 50 }) });
      setMsg(r.status === "failed" ? { ok: false, text: `Failed: ${r.error}` } : { ok: true, text: `${r.products_new} new, ${r.products_updated} updated` });
      setTick((t) => t + 1);
    } catch (e) { setMsg({ ok: false, text: (e as Error).message }); } finally { setBusy(false); }
  }

  if (sources.error) return <ErrorBox message={sources.error} />;

  // Show at most three columns: the parent of the selection, the selection's level and its children
  const levels: (Category | null)[] = [null, ...path.filter((c) => c.has_children)];
  const visible = levels.slice(-3);
  const offset = levels.length - visible.length;

  return (
    <>
      <PageHeader title="Category Explorer" description="Browse Amazon.in categories and subcategories, then pull the best sellers of any one of them. Narrow subcategories are where beginners usually find room to compete." />
      <Card className="mb-4">
        <CardContent className="flex flex-wrap items-end gap-4 p-4">
          <div className="w-56">
            <Label>Data source</Label>
            <Select value={source} onChange={(e) => { setSource(e.target.value); setPath([]); }}>
              <option value="keepa" disabled={!keepaReady}>Keepa API{keepaReady ? "" : " (add key first)"}</option>
              <option value="demo">Simulated demo data</option>
            </Select>
          </div>
          <div className="flex min-w-0 flex-1 flex-wrap items-center gap-1 text-sm">
            <FolderTree className="h-4 w-4 text-slate-400" />
            <button className="hover:underline" onClick={() => setPath([])}>All</button>
            {path.map((c, i) => (
              <span key={c.external_id} className="flex items-center gap-1">
                <ChevronRight className="h-3.5 w-3.5 text-slate-400" />
                <button className={cn("hover:underline", i === path.length - 1 && "font-medium")} onClick={() => setPath(path.slice(0, i + 1))}>{c.name}</button>
              </span>
            ))}
          </div>
        </CardContent>
      </Card>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        {visible.map((parent, i) => (
          <Level key={`${source}-${parent?.external_id ?? "root"}`} source={source} parent={parent}
            onLoaded={() => setTick((t) => t + 1)} picked={path[offset + i]?.external_id ?? null}
            onPick={(c) => pick(offset + i, c)} />
        ))}
      </div>

      {selected && (
        <Card className="mt-4">
          <CardHeader>
            <CardTitle>{selected.path ?? selected.name}</CardTitle>
            <CardDescription>
              {selected.product_count
                ? selected.is_simulated
                  ? `${formatNum(selected.product_count)} simulated product${selected.product_count === 1 ? "" : "s"} · `
                  : `${formatNum(selected.product_count)} products listed on Amazon.in · `
                : ""}
              {selected.tracked_products} tracked here · category ID {selected.external_id}
            </CardDescription>
          </CardHeader>
          <CardContent className="flex flex-wrap items-center gap-2">
            <Button onClick={findBestSellers} disabled={busy}><Play className="h-4 w-4" />{busy ? "Working…" : "Get best sellers here"}</Button>
            <Help text={HELP.bestsellers} />
            <Link href={`/discovery?category_id=${encodeURIComponent(selected.external_id)}&t=${tick}`}>
              <Button variant="outline"><Search className="h-4 w-4" />View tracked products</Button>
            </Link>
            {msg && <span className={cn("text-sm", msg.ok ? "text-emerald-700" : "text-red-700")}>{msg.text}</span>}
          </CardContent>
        </Card>
      )}
    </>
  );
}
