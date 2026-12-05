"use client";

import { BookmarkPlus, Building2, ExternalLink, Plus, Search, Upload } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { ErrorBox, PageHeader, useApi } from "@/components/common";
import { QuoteForm, SupplierStatusBadge, TriSelect } from "@/components/suppliers";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Label, Select } from "@/components/ui/input";
import { Table, Td, Th } from "@/components/ui/table";
import { api, qs, SUPPLIER_STATUS_LABELS, type Supplier, type SupplierList, type SupplierMeta, type SupplierSearch, type SupplierStatus } from "@/lib/api";
import { cn, formatDate } from "@/lib/utils";

const TABS = [
  { key: "directory", label: "Your suppliers" },
  { key: "find", label: "Find suppliers" },
  { key: "add", label: "Add supplier or quote" },
  { key: "import", label: "Import file" },
] as const;

export default function SuppliersPage() {
  return <Suspense fallback={<div className="text-sm text-muted">Loading…</div>}><Suppliers /></Suspense>;
}

function Suppliers() {
  const sp = useSearchParams();
  const router = useRouter();
  const tab = sp.get("tab") ?? "directory";
  const meta = useApi(() => api<SupplierMeta>("/suppliers/meta"));
  const go = (t: string) => router.push(`/suppliers?tab=${t}`);
  return (
    <>
      <PageHeader title="Supplier Research"
        description="Indian suppliers you are researching, their quotes and how far you have verified them. Every supplier starts as an unverified lead; it only shows as verified when you have ticked every required check. Nothing here is invented or scraped." />
      <div className="mb-4 flex flex-wrap gap-1 rounded-md border border-border bg-card p-1 text-sm">
        {TABS.map((t) => (
          <button key={t.key} onClick={() => go(t.key)} className={cn("rounded px-3 py-1.5", tab === t.key ? "bg-primary text-white" : "hover:bg-slate-100")}>{t.label}</button>
        ))}
      </div>
      {meta.error && <ErrorBox message={meta.error} />}
      {tab === "directory" && <Directory hubs={meta.data?.hubs ?? []} />}
      {tab === "find" && meta.data && <Find meta={meta.data} />}
      {tab === "add" && meta.data && <Add hubs={meta.data.hubs} />}
      {tab === "import" && <Import />}
    </>
  );
}

function Directory({ hubs }: { hubs: string[] }) {
  const [status, setStatus] = useState("");
  const [city, setCity] = useState("");
  const [q, setQ] = useState("");
  const list = useApi(() => api<SupplierList>(`/suppliers${qs({ status, city, q })}`), [status, city, q]);
  const counts = list.data?.counts ?? {};
  return (
    <Card>
      <CardHeader>
        <div className="flex flex-wrap gap-2 text-xs">
          {(Object.keys(SUPPLIER_STATUS_LABELS) as SupplierStatus[]).map((s) => (
            <Badge key={s} variant={s === "verified" ? "ok" : s === "rejected" ? "danger" : s === "contacted" ? "info" : "default"}>{SUPPLIER_STATUS_LABELS[s]}: {counts[s] ?? 0}</Badge>
          ))}
        </div>
        <div className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-3">
          <Input placeholder="Search name or notes" value={q} onChange={(e) => setQ(e.target.value)} />
          <Select value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">All statuses</option>
            {(Object.keys(SUPPLIER_STATUS_LABELS) as SupplierStatus[]).map((s) => <option key={s} value={s}>{SUPPLIER_STATUS_LABELS[s]}</option>)}
          </Select>
          <Select value={city} onChange={(e) => setCity(e.target.value)}>
            <option value="">All cities</option>
            {hubs.map((h) => <option key={h} value={h}>{h}</option>)}
          </Select>
        </div>
      </CardHeader>
      <CardContent className="px-0">
        {list.error && <ErrorBox message={list.error} />}
        {list.data?.items.length === 0 && (
          <div className="px-5 py-6 text-sm text-muted">
            No suppliers yet. Use <b>Find suppliers</b> to search IndiaMART, TradeIndia and manufacturer sites, then save the promising ones as leads, or <b>Import file</b> if you already keep a sheet.
          </div>
        )}
        {list.data && list.data.items.length > 0 && (
          <Table>
            <thead><tr><Th>Supplier</Th><Th>City</Th><Th>Categories</Th><Th>Status</Th><Th>Verification</Th><Th>Quotes</Th><Th>Last contacted</Th></tr></thead>
            <tbody>
              {list.data.items.map((s) => <Row key={s.id} s={s} />)}
            </tbody>
          </Table>
        )}
      </CardContent>
    </Card>
  );
}

function Row({ s }: { s: Supplier }) {
  const required = 5;
  const done = required - s.verification_missing.length;
  return (
    <tr className="hover:bg-slate-50">
      <Td><Link href={`/suppliers/${s.id}`} className="font-medium text-primary hover:underline">{s.name}</Link>{s.company_name && <div className="text-xs text-muted">{s.company_name}</div>}</Td>
      <Td>{s.city ?? "—"}</Td>
      <Td className="max-w-56 text-xs text-muted">{s.categories.join(", ") || "—"}</Td>
      <Td><div className="flex flex-wrap gap-1"><SupplierStatusBadge s={s} /></div></Td>
      <Td className="text-xs">{done}/{required} required checks</Td>
      <Td>{s.quote_count}</Td>
      <Td className="text-xs">{formatDate(s.last_contacted_at)}</Td>
    </tr>
  );
}

function Find({ meta }: { meta: SupplierMeta }) {
  const [q, setQ] = useState("");
  const [city, setCity] = useState("Mumbai");
  const [directory, setDirectory] = useState("any");
  const [res, setRes] = useState<SupplierSearch | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  async function search(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true); setErr(null);
    try { setRes(await api<SupplierSearch>(`/suppliers/search${qs({ q, city, directory })}`)); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  }
  async function save(r: SupplierSearch["results"][number]) {
    try {
      const s = await api<Supplier>("/suppliers", { method: "POST", body: JSON.stringify({ name: r.title.slice(0, 200), website: r.url, source: "web_search", source_url: r.url, city: city || null, notes: r.description || null }) });
      setRes((cur) => cur && { ...cur, results: cur.results.map((x) => (x.url === r.url ? { ...x, saved_supplier_id: s.id } : x)) });
    } catch (e) { setErr((e as Error).message); }
  }
  return (
    <div className="space-y-4">
      <Card>
        <CardHeader>
          <CardTitle>Search for suppliers</CardTitle>
          <CardDescription>
            Directory links open the directory&apos;s own search in a new tab. {meta.web_search.configured
              ? `Web results come from the ${meta.web_search.provider}.`
              : `Web results inside the app are off. ${meta.web_search.setup}`}
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={search} className="grid grid-cols-1 gap-3 sm:grid-cols-[1fr_200px_200px_auto] sm:items-end">
            <div><Label>Product</Label><Input value={q} onChange={(e) => setQ(e.target.value)} required minLength={2} placeholder="e.g. stainless steel drawer organiser" /></div>
            <div><Label>City or hub</Label>
              <Select value={city} onChange={(e) => setCity(e.target.value)}>
                <option value="">Anywhere in India</option>
                {meta.hubs.map((h) => <option key={h} value={h}>{h}</option>)}
              </Select>
            </div>
            <div><Label>Web search on</Label>
              <Select value={directory} onChange={(e) => setDirectory(e.target.value)} disabled={!meta.web_search.configured}>
                <option value="any">Any site</option><option value="indiamart">IndiaMART</option><option value="tradeindia">TradeIndia</option><option value="udaan">Udaan</option>
              </Select>
            </div>
            <Button type="submit" disabled={busy}><Search className="h-4 w-4" />{busy ? "Searching…" : "Search"}</Button>
          </form>
          {err && <div className="mt-2 text-sm text-red-700">{err}</div>}
        </CardContent>
      </Card>
      {res && (
        <>
          <Card>
            <CardHeader><CardTitle>Search the directories</CardTitle><CardDescription>Opens in a new tab. When you find a promising supplier, add it under &quot;Add supplier or quote&quot;.</CardDescription></CardHeader>
            <CardContent className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">
              {res.links.map((l) => (
                <a key={l.name} href={l.url} target="_blank" rel="noreferrer" className="rounded-md border border-border p-3 text-sm hover:bg-slate-50">
                  <div className="flex items-center gap-1 font-medium text-primary">{l.name}<ExternalLink className="h-3 w-3" /></div>
                  <div className="text-xs text-muted">{l.note}</div>
                </a>
              ))}
            </CardContent>
          </Card>
          {res.configured && (
            <Card>
              <CardHeader><CardTitle>Web results</CardTitle><CardDescription>{res.note}</CardDescription></CardHeader>
              <CardContent className="space-y-3">
                {res.error && <ErrorBox message={res.error} />}
                {!res.error && res.results.length === 0 && <div className="text-sm text-muted">No results. Try fewer words or another city.</div>}
                {res.results.map((r) => (
                  <div key={r.url} className="flex items-start justify-between gap-3 border-b border-border pb-3 last:border-0">
                    <div className="min-w-0">
                      <a href={r.url} target="_blank" rel="noreferrer" className="font-medium text-primary hover:underline">{r.title}</a>
                      <div className="text-xs text-emerald-800">{r.site}</div>
                      <div className="text-sm text-muted">{r.description}</div>
                    </div>
                    {r.saved_supplier_id
                      ? <Link href={`/suppliers/${r.saved_supplier_id}`}><Button variant="outline" size="sm">Saved · open</Button></Link>
                      : <Button variant="outline" size="sm" onClick={() => save(r)} title="Save as an unverified lead"><BookmarkPlus className="h-3.5 w-3.5" />Save as lead</Button>}
                  </div>
                ))}
              </CardContent>
            </Card>
          )}
        </>
      )}
    </div>
  );
}

function Add({ hubs }: { hubs: string[] }) {
  const router = useRouter();
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [quoteDone, setQuoteDone] = useState(false);
  const [invoice, setInvoice] = useState<boolean | null>(null);
  const [pack, setPack] = useState<boolean | null>(null);
  const [pl, setPl] = useState<boolean | null>(null);
  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const fd = new FormData(e.currentTarget);
    const t = (k: string) => String(fd.get(k) ?? "").trim() || null;
    const body = {
      name: t("name"), company_name: t("company_name"), website: t("website"), city: t("city"), state: t("state"), address: t("address"),
      categories: (t("categories") ?? "").split(",").map((c) => c.trim()).filter(Boolean), contact_person: t("contact_person"),
      phone: t("phone"), email: t("email"), contact_source: t("contact_source"), catalogue_url: t("catalogue_url"), gstin: t("gstin"),
      gst_invoice: invoice, custom_packaging: pack, private_label: pl, notes: t("notes"),
    };
    setBusy(true); setMsg(null);
    try {
      const s = await api<Supplier>("/suppliers", { method: "POST", body: JSON.stringify(body) });
      router.push(`/suppliers/${s.id}`);
    } catch (err) { setMsg((err as Error).message); setBusy(false); }
  }
  return (
    <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-2">
      <Card>
        <CardHeader><CardTitle>Add a supplier</CardTitle><CardDescription>Saved as an unverified lead. Only enter contact details the supplier published or gave you.</CardDescription></CardHeader>
        <CardContent>
          <form onSubmit={submit} className="grid grid-cols-2 gap-3">
            <div className="col-span-2"><Label>Supplier name *</Label><Input name="name" required maxLength={200} /></div>
            <div><Label>Company (legal name)</Label><Input name="company_name" /></div>
            <div><Label>Website or listing URL</Label><Input name="website" placeholder="indiamart.com/…" /></div>
            <div><Label>City</Label><Input name="city" list="hubs" /><datalist id="hubs">{hubs.map((h) => <option key={h} value={h} />)}</datalist></div>
            <div><Label>State</Label><Input name="state" /></div>
            <div className="col-span-2"><Label>Address</Label><Input name="address" /></div>
            <div className="col-span-2"><Label>Product categories (comma separated, as in Amazon)</Label><Input name="categories" placeholder="Home & Kitchen, Office Products" /></div>
            <div><Label>Contact person</Label><Input name="contact_person" /></div>
            <div><Label>Phone</Label><Input name="phone" /></div>
            <div><Label>Email</Label><Input name="email" type="email" /></div>
            <div><Label>Where the contact details came from</Label><Input name="contact_source" placeholder="e.g. their IndiaMART page" /></div>
            <div><Label>GSTIN</Label><Input name="gstin" maxLength={15} placeholder="27ABCDE1234F1Z5" /></div>
            <div><Label>Catalogue URL</Label><Input name="catalogue_url" /></div>
            <div><Label>GST invoice?</Label><TriSelect value={invoice} onChange={setInvoice} /></div>
            <div><Label>Custom packaging?</Label><TriSelect value={pack} onChange={setPack} /></div>
            <div><Label>Private label?</Label><TriSelect value={pl} onChange={setPl} /></div>
            <div className="col-span-2"><Label>Notes</Label><Input name="notes" /></div>
            <div className="col-span-2 flex items-center gap-3">
              <Button type="submit" disabled={busy}><Plus className="h-4 w-4" />{busy ? "Saving…" : "Save supplier"}</Button>
              {msg && <span className="text-sm text-red-700">{msg}</span>}
            </div>
          </form>
        </CardContent>
      </Card>
      <Card>
        <CardHeader><CardTitle>Add a quote</CardTitle><CardDescription>For a supplier you have already saved.</CardDescription></CardHeader>
        <CardContent>
          {quoteDone && <div className="mb-3 text-sm text-emerald-800">Quote saved. Compare quotes on the product&apos;s page.</div>}
          <QuoteForm onDone={() => setQuoteDone(true)} />
        </CardContent>
      </Card>
    </div>
  );
}

function Import() {
  const [msg, setMsg] = useState<{ ok: boolean; text: string; warnings?: string[] } | null>(null);
  const [busy, setBusy] = useState(false);
  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setBusy(true); setMsg(null);
    try {
      const r = await api<{ created: number; updated: number; quotes: number; warnings: string[] }>("/suppliers/import", { method: "POST", body: new FormData(e.currentTarget) });
      setMsg({ ok: true, text: `Added ${r.created} suppliers, filled in ${r.updated} existing ones and saved ${r.quotes} quotes.`, warnings: r.warnings });
    } catch (err) { setMsg({ ok: false, text: (err as Error).message }); } finally { setBusy(false); }
  }
  return (
    <Card className="max-w-3xl">
      <CardHeader>
        <CardTitle className="flex items-center gap-2"><Building2 className="h-4 w-4" />Import a supplier sheet</CardTitle>
        <CardDescription>CSV or Excel, up to 4 MB. Everyone is imported as an unverified lead, even if your sheet says verified.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-3 text-sm">
        <div className="text-muted">
          Needs a <b>supplier name</b> (or company) column. Also read when present: company, website, city, state, address, category, contact person, phone, email, GSTIN, catalogue, GST invoice, custom packaging, private label (yes/no), notes.
          Add <b>unit price</b> (plus optional MOQ, GST %, sample price, lead time, freight, and the product&apos;s <b>ASIN</b>) to save a quote from the same row.
        </div>
        <form onSubmit={submit} className="flex flex-wrap items-end gap-3">
          <div><Label>File</Label><Input type="file" name="file" accept=".csv,.xlsx,.xlsm" required /></div>
          <Button type="submit" disabled={busy}><Upload className="h-4 w-4" />{busy ? "Importing…" : "Import"}</Button>
        </form>
        {msg && <div className={msg.ok ? "text-emerald-800" : "text-red-700"}>{msg.text}</div>}
        {msg?.warnings && msg.warnings.length > 0 && <ul className="list-disc pl-5 text-xs text-orange-800">{msg.warnings.map((w) => <li key={w}>{w}</li>)}</ul>}
        {msg?.ok && <Link href="/suppliers" className="text-primary hover:underline">See your suppliers</Link>}
      </CardContent>
    </Card>
  );
}
