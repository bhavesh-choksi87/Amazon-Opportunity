"use client";

import { ArrowLeft, BadgeCheck, Ban, ExternalLink, FlaskConical, PhoneCall, Plus, Save, Trash2, Undo2 } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { Suspense, useState } from "react";
import { ErrorBox, useApi } from "@/components/common";
import { QuoteForm, SupplierStatusBadge, TriSelect, yesNo } from "@/components/suppliers";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Label, Select } from "@/components/ui/input";
import { Table, Td, Th } from "@/components/ui/table";
import { api, type SupplierDetail, type SupplierMeta, type VerificationStep } from "@/lib/api";
import { formatDate, formatINR, formatNum } from "@/lib/utils";

export default function SupplierPage() {
  return <Suspense fallback={<div className="text-sm text-muted">Loading…</div>}><SupplierView /></Suspense>;
}

function SupplierView() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const { data: s, error, reload } = useApi(() => api<SupplierDetail>(`/suppliers/${id}`), [id]);
  const meta = useApi(() => api<SupplierMeta>("/suppliers/meta"));
  const [msg, setMsg] = useState<string | null>(null);
  const [addingQuote, setAddingQuote] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  if (error) return <ErrorBox message={error} />;
  if (!s) return <div className="text-sm text-muted">Loading…</div>;

  async function patch(body: Record<string, unknown>) {
    setMsg(null);
    try { await api(`/suppliers/${id}`, { method: "PATCH", body: JSON.stringify(body) }); reload(); } catch (e) { setMsg((e as Error).message); }
  }
  async function remove() {
    if (!confirmDelete) { setConfirmDelete(true); return; }
    await api(`/suppliers/${id}`, { method: "DELETE" });
    router.push("/suppliers");
  }
  async function deleteQuote(qid: number) {
    await api(`/supplier-quotes/${qid}`, { method: "DELETE" });
    reload();
  }

  return (
    <>
      <Link href="/suppliers" className="mb-4 inline-flex items-center gap-1 text-sm text-muted hover:text-foreground"><ArrowLeft className="h-4 w-4" />All suppliers</Link>
      {s.is_simulated && (
        <div className="mb-4 flex gap-2 rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
          <FlaskConical className="mt-0.5 h-4 w-4 shrink-0" />Simulated demo supplier. It is not a real business and cannot be verified.
        </div>
      )}
      <div className="mb-6 flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <h1 className="text-xl font-semibold">{s.name}</h1>
          <div className="mt-1 text-sm text-muted">{[s.company_name, s.city, s.state].filter(Boolean).join(" · ") || "Location not known"}</div>
          <div className="mt-2 flex flex-wrap items-center gap-1.5">
            <SupplierStatusBadge s={s} />
            {s.verified_at && <span className="text-xs text-muted">verified {formatDate(s.verified_at)}</span>}
            <Badge>Source: {s.source.replace("_", " ")}</Badge>
            {s.website && <a href={s.website} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-xs text-primary hover:underline">Website <ExternalLink className="h-3 w-3" /></a>}
            {s.source_url && s.source_url !== s.website && <a href={s.source_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-xs text-primary hover:underline">Where found <ExternalLink className="h-3 w-3" /></a>}
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" size="sm" onClick={() => patch({ last_contacted_at: new Date().toISOString(), ...(s.status === "lead" ? { status: "contacted" } : {}) })}>
            <PhoneCall className="h-3.5 w-3.5" />Contacted today
          </Button>
          {s.status === "rejected"
            ? <Button variant="outline" size="sm" onClick={() => patch({ status: "lead" })}><Undo2 className="h-3.5 w-3.5" />Un-reject</Button>
            : <Button variant="outline" size="sm" onClick={() => patch({ status: "rejected" })}><Ban className="h-3.5 w-3.5" />Reject</Button>}
          <Button variant={confirmDelete ? "destructive" : "outline"} size="sm" onClick={remove} title="Delete this supplier and its quotes">
            <Trash2 className="h-3.5 w-3.5" />{confirmDelete ? "Click again to delete" : ""}
          </Button>
        </div>
      </div>
      {msg && <div className="mb-4"><ErrorBox message={msg} /></div>}

      <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(0,420px)]">
        <div className="space-y-4">
          <Details key={s.updated_at} s={s} onSave={patch} />
          <Card>
            <CardHeader>
              <div className="flex items-start justify-between gap-2">
                <div><CardTitle>Quotes</CardTitle><CardDescription>Prices this supplier quoted you. Compare them with other suppliers on each product&apos;s page.</CardDescription></div>
                <Button size="sm" onClick={() => setAddingQuote((a) => !a)}><Plus className="h-4 w-4" />{addingQuote ? "Close" : "Add quote"}</Button>
              </div>
            </CardHeader>
            <CardContent className="space-y-3">
              {addingQuote && <div className="rounded-lg border border-border p-3"><QuoteForm supplierId={s.id} onDone={() => { setAddingQuote(false); reload(); }} /></div>}
              {s.quotes.length === 0 ? <div className="text-sm text-muted">No quotes yet.</div> : (
                <Table>
                  <thead><tr><Th>Item</Th><Th>Unit price</Th><Th>GST</Th><Th>MOQ</Th><Th>Freight/unit</Th><Th>Days</Th><Th>Invoice</Th><Th>Quoted</Th><Th /></tr></thead>
                  <tbody>
                    {s.quotes.map((q) => (
                      <tr key={q.id}>
                        <Td className="max-w-64">
                          {q.product_id ? <Link href={`/products/${q.product_id}`} className="text-primary hover:underline">{q.product_title?.slice(0, 60)}</Link> : q.item_description}
                          {q.product_id && q.item_description && <div className="text-xs text-muted">{q.item_description}</div>}
                          {q.quote_source && <div className="text-[11px] text-muted">{q.quote_source}</div>}
                        </Td>
                        <Td>{formatINR(q.unit_price)}</Td><Td>{q.gst_pct ? `${Number(q.gst_pct)}%` : "—"}</Td><Td>{formatNum(q.moq)}</Td>
                        <Td>{formatINR(q.freight_per_unit)}</Td><Td>{q.lead_time_days ?? "—"}</Td><Td>{yesNo(q.gst_invoice)}</Td>
                        <Td className="text-xs">{formatDate(q.quoted_at)}{q.valid_until ? <div className="text-muted">valid to {formatDate(q.valid_until)}</div> : null}</Td>
                        <Td><Button variant="ghost" size="sm" onClick={() => deleteQuote(q.id)} title="Delete quote"><Trash2 className="h-3.5 w-3.5" /></Button></Td>
                      </tr>
                    ))}
                  </tbody>
                </Table>
              )}
            </CardContent>
          </Card>
        </div>
        <Verification s={s} gstPortal={meta.data?.gst_portal_url} onChanged={reload} />
      </div>
    </>
  );
}

function Rating({ label, value, onChange }: { label: string; value: number | null; onChange: (v: number | null) => void }) {
  return (
    <div><Label>{label}</Label>
      <Select value={value ?? ""} onChange={(e) => onChange(e.target.value ? Number(e.target.value) : null)}>
        <option value="">Not rated</option>
        {[1, 2, 3, 4, 5].map((n) => <option key={n} value={n}>{n} / 5</option>)}
      </Select>
    </div>
  );
}

function Details({ s, onSave }: { s: SupplierDetail; onSave: (b: Record<string, unknown>) => Promise<void> }) {
  const [f, setF] = useState({
    name: s.name, company_name: s.company_name ?? "", website: s.website ?? "", city: s.city ?? "", state: s.state ?? "",
    address: s.address ?? "", categories: s.categories.join(", "), contact_person: s.contact_person ?? "", phone: s.phone ?? "",
    email: s.email ?? "", contact_source: s.contact_source ?? "", catalogue_url: s.catalogue_url ?? "", gstin: s.gstin ?? "", notes: s.notes ?? "",
  });
  const [b, setB] = useState({ gst_invoice: s.gst_invoice, custom_packaging: s.custom_packaging, private_label: s.private_label });
  const [r, setR] = useState({ quality_rating: s.quality_rating, communication_rating: s.communication_rating, reliability_rating: s.reliability_rating });
  const [busy, setBusy] = useState(false);
  const t = (k: keyof typeof f) => ({ value: f[k], onChange: (e: React.ChangeEvent<HTMLInputElement>) => setF({ ...f, [k]: e.target.value }) });
  async function save() {
    setBusy(true);
    const body: Record<string, unknown> = { ...b, ...r };
    for (const [k, v] of Object.entries(f)) body[k] = k === "categories" ? v.split(",").map((c) => c.trim()).filter(Boolean) : v.trim() || null;
    if (!body.name) body.name = s.name;
    await onSave(body);
    setBusy(false);
  }
  return (
    <Card>
      <CardHeader><CardTitle>Details</CardTitle><CardDescription>Only keep contact details the supplier published or gave you, and note where they came from.</CardDescription></CardHeader>
      <CardContent className="grid grid-cols-2 gap-3 sm:grid-cols-3">
        <div><Label>Supplier name</Label><Input {...t("name")} /></div>
        <div><Label>Company</Label><Input {...t("company_name")} /></div>
        <div><Label>Website</Label><Input {...t("website")} /></div>
        <div><Label>City</Label><Input {...t("city")} /></div>
        <div><Label>State</Label><Input {...t("state")} /></div>
        <div><Label>Address</Label><Input {...t("address")} /></div>
        <div className="col-span-2 sm:col-span-3"><Label>Categories (comma separated)</Label><Input {...t("categories")} /></div>
        <div><Label>Contact person</Label><Input {...t("contact_person")} /></div>
        <div><Label>Phone</Label><Input {...t("phone")} /></div>
        <div><Label>Email</Label><Input {...t("email")} /></div>
        <div><Label>Contact details from</Label><Input {...t("contact_source")} /></div>
        <div><Label>Catalogue URL</Label><Input {...t("catalogue_url")} /></div>
        <div>
          <Label>GSTIN</Label><Input {...t("gstin")} maxLength={15} />
          {s.gstin_check && <div className={s.gstin_check.valid_format ? "mt-1 text-[11px] text-emerald-800" : "mt-1 text-[11px] text-red-700"}>{s.gstin_check.message}</div>}
        </div>
        <div><Label>GST invoice?</Label><TriSelect value={b.gst_invoice} onChange={(v) => setB({ ...b, gst_invoice: v })} /></div>
        <div><Label>Custom packaging?</Label><TriSelect value={b.custom_packaging} onChange={(v) => setB({ ...b, custom_packaging: v })} /></div>
        <div><Label>Private label?</Label><TriSelect value={b.private_label} onChange={(v) => setB({ ...b, private_label: v })} /></div>
        <Rating label="Quality (after sample)" value={r.quality_rating} onChange={(v) => setR({ ...r, quality_rating: v })} />
        <Rating label="Communication" value={r.communication_rating} onChange={(v) => setR({ ...r, communication_rating: v })} />
        <Rating label="Reliability" value={r.reliability_rating} onChange={(v) => setR({ ...r, reliability_rating: v })} />
        <div className="col-span-2 sm:col-span-3"><Label>Notes</Label><Input {...t("notes")} /></div>
        <div className="col-span-full flex items-center gap-3">
          <Button onClick={save} disabled={busy}><Save className="h-4 w-4" />{busy ? "Saving…" : "Save details"}</Button>
          <span className="text-xs text-muted">Last contacted: {formatDate(s.last_contacted_at)}</span>
        </div>
      </CardContent>
    </Card>
  );
}

function Verification({ s, gstPortal, onChanged }: { s: SupplierDetail; gstPortal?: string; onChanged: () => void }) {
  const [err, setErr] = useState<string | null>(null);
  const [notes, setNotes] = useState<Record<string, string>>({});
  const required = s.verification.filter((v) => v.required);
  const done = required.filter((v) => v.done).length;
  async function toggle(st: VerificationStep) {
    setErr(null);
    try {
      await api(`/suppliers/${s.id}/verification`, { method: "POST", body: JSON.stringify({ step: st.key, done: !st.done, note: notes[st.key] ?? st.note }) });
      onChanged();
    } catch (e) { setErr((e as Error).message); }
  }
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2"><BadgeCheck className="h-4 w-4" />Verification checklist</CardTitle>
        <CardDescription>
          {done}/{required.length} required checks done. The supplier shows as verified only when all required checks are ticked, and its quotes then count fully in the opportunity score.
          {gstPortal && <> Check GSTINs on the <a className="text-primary hover:underline" href={gstPortal} target="_blank" rel="noreferrer">GST portal</a>.</>}
        </CardDescription>
        <div className="mt-1 h-2 w-full overflow-hidden rounded-full bg-slate-100"><div className="h-full bg-emerald-500" style={{ width: `${(100 * done) / Math.max(required.length, 1)}%` }} /></div>
      </CardHeader>
      <CardContent className="space-y-3">
        {err && <ErrorBox message={err} />}
        {s.verification.map((st) => (
          <div key={st.key} className="rounded-md border border-border p-3">
            <label className="flex cursor-pointer items-start gap-2 text-sm">
              <input type="checkbox" className="mt-0.5" checked={st.done} onChange={() => toggle(st)} disabled={s.is_simulated} />
              <span className="font-medium">{st.label}{!st.required && <span className="ml-1 text-xs font-normal text-muted">(optional)</span>}</span>
            </label>
            <div className="ml-5 mt-1 text-xs text-muted">{st.how}</div>
            <div className="ml-5 mt-2">
              <Input className="h-8 text-xs" placeholder="Evidence or note (e.g. GST portal: Active, 3 Dec)" value={notes[st.key] ?? st.note ?? ""}
                onChange={(e) => setNotes({ ...notes, [st.key]: e.target.value })} disabled={s.is_simulated} />
              {st.at && <div className="mt-1 text-[11px] text-muted">{st.done ? "Ticked" : "Unticked"} {formatDate(st.at, true)}{st.by ? ` by ${st.by}` : ""}</div>}
            </div>
          </div>
        ))}
      </CardContent>
    </Card>
  );
}
