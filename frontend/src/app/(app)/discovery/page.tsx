"use client";

import { ChevronDown, ChevronUp, Columns3, Download, Play, RefreshCw, RotateCcw, Upload, X } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useCallback, useRef, useState } from "react";
import { CategoryPicker } from "@/components/category-picker";
import { CompetitionBadge, ErrorBox, FlagBadges, Help, PageHeader, RankChange, ScorePill, SourceBadge, StatusBadge, useApi } from "@/components/common";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Label, Select } from "@/components/ui/input";
import { Table, Td, Th } from "@/components/ui/table";
import { api, downloadFile, FLAG_LABELS, HELP, qs, STATUS_LABELS, type DiscoveryRun, type ProductPage, type Source } from "@/lib/api";
import { useCompare } from "@/lib/compare";
import { cn, formatDate, formatINR, formatNum } from "@/lib/utils";

type Filters = {
  q: string; category: string; subcategory: string; category_id: string; min_price: string; max_price: string;
  max_weight: string; max_offers: string; min_reviews: string; max_reviews: string; min_rating: string;
  max_side_cm: string; min_demand: string; confidence: string; status: string; min_score: string; competition: string;
  passes_only: boolean; include_simulated: boolean; flag: string; sort: string;
};
const DEFAULTS: Filters = {
  q: "", category: "", subcategory: "", category_id: "", min_price: "", max_price: "", max_weight: "", max_offers: "",
  min_reviews: "", max_reviews: "", min_rating: "", max_side_cm: "", min_demand: "", confidence: "", status: "",
  min_score: "", competition: "", passes_only: false, include_simulated: true, flag: "", sort: "-score",
};
const ADVANCED: (keyof Filters)[] = ["max_weight", "max_offers", "min_reviews", "max_reviews", "min_rating", "max_side_cm", "min_demand", "confidence", "flag", "category_id"];

type Mode = "bestsellers" | "finder" | "keyword";
const MODES: { id: Mode; label: string; help: string }[] = [
  { id: "bestsellers", label: "Best sellers", help: HELP.bestsellers },
  { id: "finder", label: "Product finder", help: HELP.finder },
  { id: "keyword", label: "Keyword search", help: HELP.keyword },
];

const num = (v: string) => (v.trim() === "" ? null : Number(v));

function RunPanel({ onDone }: { onDone: () => void }) {
  const sources = useApi(() => api<Source[]>("/sources"));
  const cats = useApi(() => api<string[]>("/discovery/categories"));
  const keepaReady = sources.data?.find((s) => s.name === "keepa")?.status === "configured";
  const spReady = sources.data?.find((s) => s.name === "sp_api")?.status === "configured";
  const [sourceChoice, setSource] = useState<string | null>(null);
  // Keepa first (it has history and best-seller lists), then Amazon SP-API, then simulated data
  const source = sourceChoice ?? (keepaReady ? "keepa" : spReady ? "sp_api" : "demo");
  const isSp = source === "sp_api";
  const [modeChoice, setMode] = useState<Mode>("bestsellers");
  // SP-API has no best-seller lists: search by keyword instead
  const mode: Mode = isSp && modeChoice === "bestsellers" ? "keyword" : modeChoice;
  const [spCategoryId, setSpCategoryId] = useState("");
  const [selected, setSelected] = useState<string[]>([]);
  const [picked, setPicked] = useState({ rootId: "", childId: "" });
  const [keyword, setKeyword] = useState("");
  const [finder, setFinder] = useState({ min_price: "299", max_price: "999", max_sales_rank: "", max_reviews: "", min_rating: "", max_offers: "", max_weight_grams: "1000" });
  const [max, setMax] = useState(50);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<{ ok: boolean; text: string } | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  function report(r: DiscoveryRun, what: string) {
    setResult(r.status === "failed"
      ? { ok: false, text: `Failed: ${r.error}` }
      : { ok: true, text: `${what}: ${r.products_new} new, ${r.products_updated} updated${r.tokens_left !== null ? ` · Keepa tokens left: ${r.tokens_left}` : ""}` });
    onDone();
  }

  async function run() {
    setBusy(true); setResult(null);
    const categoryIds = isSp
      ? (spCategoryId.trim() ? [spCategoryId.trim()] : [])
      : picked.childId ? [picked.childId] : picked.rootId ? [picked.rootId] : [];
    const body = {
      source, mode, max_products: max,
      categories: categoryIds.length || isSp ? [] : selected,
      category_ids: categoryIds,
      keyword: mode === "bestsellers" ? null : keyword || null,
      finder: mode === "finder" ? Object.fromEntries(Object.entries(finder).map(([k, v]) => [k, num(v)])) : {},
    };
    try {
      report(await api<DiscoveryRun>("/discovery/run", { method: "POST", body: JSON.stringify(body) }), "Done");
    } catch (e) { setResult({ ok: false, text: `Failed: ${(e as Error).message}` }); } finally { setBusy(false); }
  }

  async function refresh() {
    setBusy(true); setResult(null);
    try {
      report(await api<DiscoveryRun>("/discovery/refresh", { method: "POST", body: JSON.stringify({ source, limit: max }) }), "Refreshed");
    } catch (e) { setResult({ ok: false, text: `Failed: ${(e as Error).message}` }); } finally { setBusy(false); }
  }

  async function upload(file: File) {
    setBusy(true); setResult(null);
    const fd = new FormData();
    fd.append("file", file);
    try {
      const r = await api<{ run: DiscoveryRun; warnings: string[] }>("/discovery/import", { method: "POST", body: fd });
      setResult({ ok: true, text: `Imported ${file.name}: ${r.run.products_new} new, ${r.run.products_updated} updated${r.warnings.length ? ` · ${r.warnings.length} rows skipped` : ""}` });
      onDone();
    } catch (e) { setResult({ ok: false, text: `Import failed: ${(e as Error).message}` }); } finally {
      setBusy(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  }

  const setF = (k: keyof typeof finder, v: string) => setFinder({ ...finder, [k]: v });

  return (
    <Card className="mb-6">
      <CardHeader>
        <CardTitle>Find products</CardTitle>
        <CardDescription>Choose how to search, then run it. New products are added to the list below; products you already track get a new reading.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="flex flex-wrap items-center gap-1 rounded-lg bg-slate-100 p-1 w-fit">
          {MODES.map((m) => (
            <button key={m.id} type="button" onClick={() => setMode(m.id)} disabled={isSp && m.id === "bestsellers"}
              title={isSp && m.id === "bestsellers" ? "Amazon SP-API has no best-seller lists. Use Keepa for these." : undefined}
              className={cn("rounded-md px-3 py-1.5 text-sm disabled:cursor-not-allowed disabled:opacity-40", mode === m.id ? "bg-card font-medium shadow-sm" : "text-slate-600 hover:text-foreground")}>
              {m.label}
            </button>
          ))}
          <Help text={MODES.find((m) => m.id === mode)!.help} className="mx-1" />
        </div>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-[200px_120px]">
          <div>
            <Label>Data source</Label>
            <Select value={source} onChange={(e) => { setSource(e.target.value); setPicked({ rootId: "", childId: "" }); }}>
              <option value="keepa" disabled={!keepaReady}>Keepa API{keepaReady ? "" : " (add key first)"}</option>
              <option value="sp_api" disabled={!spReady}>Amazon SP-API{spReady ? "" : " (connect first)"}</option>
              <option value="demo">Simulated demo data</option>
            </Select>
          </div>
          <div>
            <Label>Max products</Label>
            <Input type="number" min={1} max={500} value={max} onChange={(e) => setMax(Number(e.target.value) || 50)} />
          </div>
        </div>

        {isSp ? (
          <div className="grid max-w-2xl grid-cols-1 gap-3 sm:grid-cols-[1fr_200px]">
            {mode === "keyword" && (
              <div>
                <Label>Search words</Label>
                <Input value={keyword} onChange={(e) => setKeyword(e.target.value)} placeholder="e.g. drawer organiser" />
              </div>
            )}
            <div className={mode === "keyword" ? "" : "sm:col-span-2 max-w-xs"}>
              <Label>Amazon category ID (optional)<Help text="Limits the search to one Amazon.in browse category, e.g. the number after node= in a category page link. Leave blank to search everything." /></Label>
              <Input value={spCategoryId} onChange={(e) => setSpCategoryId(e.target.value.replace(/[^0-9]/g, ""))} placeholder="e.g. 5925789031" />
            </div>
          </div>
        ) : mode === "keyword" ? (
          <div className="max-w-md">
            <Label>Search words</Label>
            <Input value={keyword} onChange={(e) => setKeyword(e.target.value)} placeholder="e.g. drawer organiser" />
          </div>
        ) : (
          <>
            <CategoryPicker source={source} value={picked} onChange={setPicked} />
            {!picked.rootId && (
              <div>
                <Label>Starting categories (none selected = all eight)</Label>
                <div className="mt-1 flex flex-wrap gap-1.5">
                  {cats.data?.map((c) => {
                    const on = selected.includes(c);
                    return (
                      <button key={c} type="button" onClick={() => setSelected(on ? selected.filter((x) => x !== c) : [...selected, c])}
                        className={cn("rounded-full border px-2.5 py-1 text-xs", on ? "border-primary bg-primary/10 text-primary" : "border-border hover:bg-slate-50")}>
                        {c}
                      </button>
                    );
                  })}
                </div>
              </div>
            )}
          </>
        )}

        {mode === "finder" && (
          <div className="grid grid-cols-2 gap-3 rounded-lg border border-dashed border-border p-3 md:grid-cols-4 xl:grid-cols-8">
            <div><Label>Min price ₹</Label><Input type="number" value={finder.min_price} onChange={(e) => setF("min_price", e.target.value)} /></div>
            <div><Label>Max price ₹</Label><Input type="number" value={finder.max_price} onChange={(e) => setF("max_price", e.target.value)} /></div>
            <div><Label>Rank better than<Help text={HELP.bsr} /></Label><Input type="number" value={finder.max_sales_rank} onChange={(e) => setF("max_sales_rank", e.target.value)} placeholder="e.g. 20000" /></div>
            <div><Label>Max reviews<Help text={HELP.reviews} /></Label><Input type="number" value={finder.max_reviews} onChange={(e) => setF("max_reviews", e.target.value)} placeholder="e.g. 300" /></div>
            <div><Label>Min rating</Label><Input type="number" step="0.1" min={0} max={5} value={finder.min_rating} onChange={(e) => setF("min_rating", e.target.value)} /></div>
            <div><Label>Max sellers<Help text={HELP.offers} /></Label><Input type="number" value={finder.max_offers} onChange={(e) => setF("max_offers", e.target.value)} /></div>
            <div><Label>Max weight g</Label><Input type="number" value={finder.max_weight_grams} onChange={(e) => setF("max_weight_grams", e.target.value)} /></div>
            <div className="col-span-2 md:col-span-1 xl:col-span-1"><Label>{isSp ? "Search words" : "Title contains"}</Label><Input value={keyword} onChange={(e) => setKeyword(e.target.value)} /></div>
          </div>
        )}

        <div className="flex flex-wrap items-center gap-2">
          <Button onClick={run} disabled={busy || ((mode === "keyword" || isSp) && !keyword.trim())}><Play className="h-4 w-4" />{busy ? "Working…" : "Run search"}</Button>
          <Button variant="outline" disabled={busy} onClick={refresh} title={HELP.refresh}><RefreshCw className="h-4 w-4" />Refresh tracked products</Button>
          <input ref={fileRef} type="file" accept=".csv,.xlsx" className="hidden" onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} />
          <Button variant="outline" disabled={busy} onClick={() => fileRef.current?.click()}><Upload className="h-4 w-4" />Import CSV / Excel</Button>
          {result && <span className={cn("text-sm", result.ok ? "text-emerald-700" : "text-red-700")}>{result.text}</span>}
        </div>
        {source === "keepa" && <p className="text-xs text-muted">Every search and refresh uses Keepa tokens.<Help text={HELP.tokens} /></p>}
        {isSp && (
          <p className="text-xs text-muted">
            Amazon SP-API is free and live, but gives today&apos;s price, rank and sellers only: no history, best-seller lists or review counts.
            Price and rank trends build up each time you refresh tracked products.{mode === "finder" && " Product finder needs search words; limits are applied to the matches."}
          </p>
        )}
      </CardContent>
    </Card>
  );
}

export default function DiscoveryPage() {
  return (
    <Suspense fallback={<div className="text-sm text-muted">Loading…</div>}>
      <DiscoveryFromUrl />
    </Suspense>
  );
}

// Links from the search bar, dashboard and category browser pass filters in the URL. Remount when they change.
function DiscoveryFromUrl() {
  const sp = useSearchParams();
  const init = { ...DEFAULTS };
  for (const k of ["q", "flag", "category", "category_id", "status"] as const) init[k] = sp.get(k) ?? "";
  return <Discovery key={sp.toString()} initial={init} />;
}

function Discovery({ initial }: { initial: Filters }) {
  const [f, setF] = useState<Filters>(initial);
  const [applied, setApplied] = useState<Filters>(initial);
  const [page, setPage] = useState(1);
  const [tick, setTick] = useState(0);
  const [showMore, setShowMore] = useState(ADVANCED.some((k) => initial[k]));
  const compare = useCompare();
  const categories = useApi(() => api<string[]>("/products/categories"), [tick]);
  const subcategories = useApi(() => api<string[]>(`/products/subcategories${qs({ category: f.category })}`), [f.category, tick]);

  const params = useCallback((x: Filters) => {
    const { status, ...rest } = x;
    return { ...rest, status: status === "all" ? null : status, include_rejected: status === "all" ? true : null };
  }, []);

  const products = useApi(() => api<ProductPage>(`/products${qs({ ...params(applied), page, page_size: 25 })}`), [applied, page, tick]);

  const set = <K extends keyof Filters>(k: K, v: Filters[K]) => setF((prev) => ({ ...prev, [k]: v }));
  const apply = (next = f) => { setApplied(next); setPage(1); };
  const data = products.data;
  const pages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1;

  return (
    <>
      <PageHeader
        title="Product Discovery"
        description="Every product found by searches and imports. Filters here are research filters, not guarantees of profit."
        actions={
          <Button variant="outline" onClick={() => downloadFile(`/products/export.csv${qs(params(applied))}`, "products.csv")}>
            <Download className="h-4 w-4" />Export CSV
          </Button>
        }
      />
      <RunPanel onDone={() => setTick((t) => t + 1)} />

      <Card>
        <CardContent className="p-4">
          <form className="grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-8" onSubmit={(e) => { e.preventDefault(); apply(); }}>
            <div className="col-span-2"><Label>Search</Label><Input value={f.q} onChange={(e) => set("q", e.target.value)} placeholder="Title, ASIN or brand" /></div>
            <div><Label>Category</Label>
              <Select value={f.category} onChange={(e) => setF({ ...f, category: e.target.value, subcategory: "" })}>
                <option value="">All</option>
                {categories.data?.map((c) => <option key={c}>{c}</option>)}
              </Select>
            </div>
            <div><Label>Subcategory</Label>
              <Select value={f.subcategory} onChange={(e) => set("subcategory", e.target.value)}>
                <option value="">All</option>
                {subcategories.data?.map((c) => <option key={c}>{c}</option>)}
              </Select>
            </div>
            <div><Label>Min price ₹</Label><Input type="number" value={f.min_price} onChange={(e) => set("min_price", e.target.value)} placeholder="299" /></div>
            <div><Label>Max price ₹</Label><Input type="number" value={f.max_price} onChange={(e) => set("max_price", e.target.value)} placeholder="999" /></div>
            <div><Label>Your decision</Label>
              <Select value={f.status} onChange={(e) => set("status", e.target.value)}>
                <option value="">All except rejected</option>
                <option value="shortlisted">Shortlisted (investigating, sample, watchlist)</option>
                {Object.entries(STATUS_LABELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                <option value="all">Everything, including rejected</option>
              </Select>
            </div>
            <div><Label>Sort by</Label>
              <Select value={f.sort} onChange={(e) => set("sort", e.target.value)}>
                <option value="-score">Highest score</option>
                <option value="rank">Best rank first</option>
                <option value="-reviews">Most reviews</option>
                <option value="reviews">Fewest reviews</option>
                <option value="price">Lowest price</option>
                <option value="-price">Highest price</option>
                <option value="-updated">Recently updated</option>
              </Select>
            </div>

            <div><Label>Min score<Help text={HELP.score} /></Label><Input type="number" min={0} max={100} value={f.min_score} onChange={(e) => set("min_score", e.target.value)} /></div>
            <div><Label>Competition<Help text={HELP.competition} /></Label>
              <Select value={f.competition} onChange={(e) => set("competition", e.target.value)}>
                <option value="">Any</option><option value="LOW">Low</option><option value="MODERATE">Moderate</option><option value="HIGH">High</option><option value="VERY HIGH">Very high</option>
              </Select>
            </div>
            {showMore && (
              <>
                <div><Label>Max weight g</Label><Input type="number" value={f.max_weight} onChange={(e) => set("max_weight", e.target.value)} /></div>
                <div><Label>Longest side ≤ cm</Label><Input type="number" value={f.max_side_cm} onChange={(e) => set("max_side_cm", e.target.value)} /></div>
                <div><Label>Max sellers<Help text={HELP.offers} /></Label><Input type="number" value={f.max_offers} onChange={(e) => set("max_offers", e.target.value)} /></div>
                <div><Label>Min reviews</Label><Input type="number" value={f.min_reviews} onChange={(e) => set("min_reviews", e.target.value)} /></div>
                <div><Label>Max reviews<Help text={HELP.reviews} /></Label><Input type="number" value={f.max_reviews} onChange={(e) => set("max_reviews", e.target.value)} /></div>
                <div><Label>Min rating<Help text={HELP.rating} /></Label><Input type="number" step="0.1" value={f.min_rating} onChange={(e) => set("min_rating", e.target.value)} /></div>
                <div><Label>Min monthly units<Help text={HELP.demand} /></Label><Input type="number" value={f.min_demand} onChange={(e) => set("min_demand", e.target.value)} /></div>
                <div><Label>Data confidence<Help text={HELP.confidence} /></Label>
                  <Select value={f.confidence} onChange={(e) => set("confidence", e.target.value)}>
                    <option value="">Any</option><option value="high">High</option><option value="medium">Medium</option><option value="low">Low</option>
                  </Select>
                </div>
                <div><Label>Flag</Label>
                  <Select value={f.flag} onChange={(e) => set("flag", e.target.value)}>
                    <option value="">Any</option>
                    {Object.entries(FLAG_LABELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                  </Select>
                </div>
                {f.category_id && (
                  <div className="col-span-2 flex items-end">
                    <span className="inline-flex items-center gap-1 rounded-full bg-primary/10 px-3 py-1.5 text-xs text-primary">
                      Category ID {f.category_id}
                      <button type="button" aria-label="Clear category" onClick={() => set("category_id", "")}><X className="h-3 w-3" /></button>
                    </span>
                  </div>
                )}
              </>
            )}

            <label className="flex items-center gap-2 self-end pb-2 text-sm"><input type="checkbox" checked={f.passes_only} onChange={(e) => set("passes_only", e.target.checked)} />Passes filters only<Help text={HELP.passes} /></label>
            <label className="flex items-center gap-2 self-end pb-2 text-sm"><input type="checkbox" checked={f.include_simulated} onChange={(e) => set("include_simulated", e.target.checked)} />Include simulated</label>
            <div className="col-span-2 flex flex-wrap items-end gap-2 xl:col-span-4">
              <Button type="submit">Apply filters</Button>
              <Button type="button" variant="ghost" onClick={() => setShowMore(!showMore)}>
                {showMore ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}{showMore ? "Fewer filters" : "More filters"}
              </Button>
              <Button type="button" variant="ghost" onClick={() => { setF(DEFAULTS); apply(DEFAULTS); }}><RotateCcw className="h-4 w-4" />Reset</Button>
            </div>
          </form>
        </CardContent>
      </Card>

      <Card className="mt-4">
        <CardContent className="px-0 py-2">
          {products.error && <div className="p-4"><ErrorBox message={products.error} /></div>}
          <Table>
            <thead>
              <tr>
                <Th className="w-8"><span className="sr-only">Compare</span></Th>
                <Th>Product</Th><Th>Score<Help text={HELP.score} /></Th><Th>Competition<Help text={HELP.competition} /></Th><Th>Price</Th><Th>BSR<Help text={HELP.bsr} /></Th><Th>Rank change<Help text={HELP.rankChange} /></Th>
                <Th>Reviews</Th><Th>Rating</Th><Th>Sellers<Help text={HELP.offers} /></Th><Th>Weight</Th><Th>Flags</Th><Th>Data</Th>
              </tr>
            </thead>
            <tbody>
              {data?.items.map((p) => (
                <tr key={p.id} className={cn("hover:bg-slate-50", compare.has(p.id) && "bg-primary/5")}>
                  <Td>
                    <input type="checkbox" aria-label={`Compare ${p.title}`} checked={compare.has(p.id)}
                      disabled={!compare.has(p.id) && compare.ids.length >= compare.max} onChange={() => compare.toggle(p.id)} />
                  </Td>
                  <Td className="min-w-64 max-w-sm">
                    <div className="flex items-center gap-1.5">
                      <Link href={`/products/${p.id}`} className="line-clamp-1 font-medium hover:underline">{p.title}</Link>
                      <StatusBadge status={p.status} />
                    </div>
                    <div className="text-xs text-muted">{p.asin} · {p.category}{p.subcategory ? ` › ${p.subcategory}` : ""}</div>
                  </Td>
                  <Td><ScorePill score={p.opportunity_score} cls={p.score_class} confidence={p.score_confidence} /></Td>
                  <Td><CompetitionBadge level={p.competition_level} /></Td>
                  <Td className="tabular-nums">{formatINR(p.current_price)}</Td>
                  <Td className="tabular-nums">{formatNum(p.sales_rank)}</Td>
                  <Td><RankChange change={p.rank_change} previous={p.previous_sales_rank} /></Td>
                  <Td className="tabular-nums">{formatNum(p.review_count)}</Td>
                  <Td className="tabular-nums">{p.rating ?? "—"}</Td>
                  <Td className="tabular-nums">{formatNum(p.offer_count)}</Td>
                  <Td className="tabular-nums whitespace-nowrap">{p.weight_grams ? `${formatNum(p.weight_grams)} g` : "—"}</Td>
                  <Td><FlagBadges flags={p.risk_flags} max={2} /></Td>
                  <Td><SourceBadge p={p} /></Td>
                </tr>
              ))}
              {data && data.items.length === 0 && <tr><Td colSpan={13} className="py-8 text-center text-muted">No products match these filters.</Td></tr>}
              {!data && !products.error && <tr><Td colSpan={13} className="py-8 text-center text-muted">Loading…</Td></tr>}
            </tbody>
          </Table>
          {data && (
            <div className="flex items-center justify-between px-4 pt-3 text-xs text-muted">
              <span>{formatNum(data.total)} products · page {page} of {pages} · tick up to {compare.max} to compare</span>
              <div className="flex gap-2">
                <Button size="sm" variant="outline" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</Button>
                <Button size="sm" variant="outline" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</Button>
              </div>
            </div>
          )}
        </CardContent>
      </Card>
      <RecentRuns tick={tick} />

      {compare.ids.length > 0 && (
        <div className="sticky bottom-4 z-20 mt-4 flex justify-center">
          <div className="flex items-center gap-3 rounded-full border border-border bg-card px-4 py-2 shadow-lg">
            <span className="text-sm">{compare.ids.length} selected</span>
            <Link href={`/compare?ids=${compare.ids.join(",")}`}><Button size="sm" disabled={compare.ids.length < 2}><Columns3 className="h-4 w-4" />Compare</Button></Link>
            <Button size="sm" variant="ghost" onClick={compare.clear}>Clear</Button>
          </div>
        </div>
      )}
    </>
  );
}

function RecentRuns({ tick }: { tick: number }) {
  const runs = useApi(() => api<DiscoveryRun[]>("/discovery/runs?limit=10"), [tick]);
  if (!runs.data?.length) return null;
  const describe = (r: DiscoveryRun) => {
    const mode = (r.params.mode as string | undefined) ?? "bestsellers";
    return { bestsellers: "Best sellers", finder: "Product finder", keyword: "Keyword search", refresh: "Refresh" }[mode] ?? mode;
  };
  return (
    <Card className="mt-4">
      <CardHeader><CardTitle>Recent runs</CardTitle></CardHeader>
      <CardContent className="px-0">
        <Table>
          <thead><tr><Th>When</Th><Th>Source</Th><Th>Type</Th><Th>Status</Th><Th>Seen</Th><Th>New</Th><Th>Updated</Th><Th>Keepa tokens left<Help text={HELP.tokens} /></Th><Th>Detail</Th></tr></thead>
          <tbody>
            {runs.data.map((r) => (
              <tr key={r.id}>
                <Td className="whitespace-nowrap">{formatDate(r.started_at, true)}</Td>
                <Td>{r.source}</Td>
                <Td>{describe(r)}</Td>
                <Td className={r.status === "failed" ? "text-red-700" : "text-emerald-700"}>{r.status}</Td>
                <Td className="tabular-nums">{r.products_seen}</Td>
                <Td className="tabular-nums">{r.products_new}</Td>
                <Td className="tabular-nums">{r.products_updated}</Td>
                <Td className="tabular-nums">{r.tokens_left ?? "—"}</Td>
                <Td className="max-w-sm text-xs text-muted">{r.error ?? ((r.params.notes as string[] | undefined)?.join(" ") || "")}</Td>
              </tr>
            ))}
          </tbody>
        </Table>
      </CardContent>
    </Card>
  );
}
