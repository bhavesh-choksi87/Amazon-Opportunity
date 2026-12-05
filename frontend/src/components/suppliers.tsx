"use client";

import { BadgeCheck, Calculator, FlaskConical, Plus, ShieldAlert } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { ErrorBox, Help, useApi } from "@/components/common";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Label, Select } from "@/components/ui/input";
import { Table, Td, Th } from "@/components/ui/table";
import {
  api, SUPPLIER_STATUS_LABELS, type ProductPage, type QuoteComparison, type QuoteRow, type Supplier, type SupplierList, type SupplierStatus,
} from "@/lib/api";
import { cn, formatDate, formatINR, formatNum } from "@/lib/utils";

const STATUS_VARIANT: Record<SupplierStatus, "default" | "info" | "ok" | "danger"> = {
  lead: "default", contacted: "info", verified: "ok", rejected: "danger",
};

export function SupplierStatusBadge({ s }: { s: Pick<Supplier, "status" | "is_simulated"> }) {
  return (
    <>
      <Badge variant={STATUS_VARIANT[s.status]} title={s.status === "verified" ? "Every required verification check is ticked" : s.status === "rejected" ? "You ruled this supplier out" : "Not verified: a potential lead only"}>
        {s.status === "verified" ? <BadgeCheck className="h-3 w-3" /> : null}{SUPPLIER_STATUS_LABELS[s.status]}
      </Badge>
      {s.is_simulated && <Badge variant="sim" title="Simulated demo supplier, not a real business"><FlaskConical className="h-3 w-3" />Simulated</Badge>}
    </>
  );
}

/** Yes / No / Not known select for nullable booleans. */
export function TriSelect({ name, value, onChange }: { name?: string; value: boolean | null; onChange?: (v: boolean | null) => void }) {
  return (
    <Select name={name} value={value === null ? "" : value ? "yes" : "no"}
      onChange={(e) => onChange?.(e.target.value === "" ? null : e.target.value === "yes")}>
      <option value="">Not known</option><option value="yes">Yes</option><option value="no">No</option>
    </Select>
  );
}

export function yesNo(v: boolean | null) {
  return v === null ? <span className="text-muted">?</span> : v ? <span className="text-emerald-700">Yes</span> : <span className="text-red-700">No</span>;
}

function num(fd: FormData, k: string): number | null {
  const v = String(fd.get(k) ?? "").trim();
  return v === "" ? null : Number(v);
}

function tri(fd: FormData, k: string): boolean | null {
  const v = String(fd.get(k) ?? "");
  return v === "" ? null : v === "yes";
}

/** Add a quote. Give either a supplier (pick the product) or a product (pick the supplier). */
export function QuoteForm({ supplierId, productId, onDone }: { supplierId?: number; productId?: number; onDone: () => void }) {
  const products = useApi(() => (productId ? Promise.resolve(null) : api<ProductPage>("/products?sort=-score&page_size=100")), [productId]);
  const suppliers = useApi(() => (supplierId ? Promise.resolve(null) : api<SupplierList>("/suppliers")), [supplierId]);
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const fd = new FormData(form);
    const sid = supplierId ?? Number(fd.get("supplier_id"));
    const pid = productId ?? (fd.get("product_id") ? Number(fd.get("product_id")) : null);
    const body = {
      product_id: pid, item_description: String(fd.get("item_description") || "") || null,
      unit_price: num(fd, "unit_price"), gst_pct: num(fd, "gst_pct"), moq: num(fd, "moq"), sample_price: num(fd, "sample_price"),
      freight_per_unit: num(fd, "freight_per_unit"), lead_time_days: num(fd, "lead_time_days"),
      gst_invoice: tri(fd, "gst_invoice"), custom_packaging: tri(fd, "custom_packaging"),
      packaging_notes: String(fd.get("packaging_notes") || "") || null,
      quoted_at: fd.get("quoted_at") ? new Date(String(fd.get("quoted_at"))).toISOString() : null,
      valid_until: fd.get("valid_until") ? new Date(String(fd.get("valid_until"))).toISOString() : null,
      quote_source: String(fd.get("quote_source") || "") || null, notes: String(fd.get("notes") || "") || null,
    };
    setBusy(true); setMsg(null);
    try {
      await api(`/suppliers/${sid}/quotes`, { method: "POST", body: JSON.stringify(body) });
      form.reset();
      onDone();
    } catch (err) { setMsg((err as Error).message); } finally { setBusy(false); }
  }
  const noSuppliers = !supplierId && suppliers.data && suppliers.data.items.filter((s) => s.status !== "rejected").length === 0;
  if (noSuppliers) return <div className="text-sm text-muted">Add a supplier first on the <Link className="text-primary hover:underline" href="/suppliers">Suppliers</Link> page.</div>;
  return (
    <form onSubmit={submit} className="grid grid-cols-2 gap-3 sm:grid-cols-4">
      {!supplierId && (
        <div className="col-span-2"><Label>Supplier</Label>
          <Select name="supplier_id" required defaultValue="">
            <option value="" disabled>Choose…</option>
            {suppliers.data?.items.filter((s) => s.status !== "rejected").map((s) => <option key={s.id} value={s.id}>{s.name}{s.city ? `, ${s.city}` : ""} ({SUPPLIER_STATUS_LABELS[s.status]})</option>)}
          </Select>
        </div>
      )}
      {!productId && (
        <div className="col-span-2"><Label>Product</Label>
          <Select name="product_id" defaultValue="">
            <option value="">Not linked (describe the item)</option>
            {products.data?.items.map((p) => <option key={p.id} value={p.id}>{p.title.slice(0, 80)}</option>)}
          </Select>
        </div>
      )}
      <div className="col-span-2"><Label>Item quoted (their words)</Label><Input name="item_description" placeholder="e.g. SS drawer organiser, 6 slots, 0.5 mm" /></div>
      <div><Label>Unit price ₹ (excl. GST) *</Label><Input name="unit_price" type="number" step="0.01" min="0.01" required /></div>
      <div><Label>GST %</Label><Input name="gst_pct" type="number" step="0.01" min="0" max="40" placeholder="18" /></div>
      <div><Label>MOQ (units)</Label><Input name="moq" type="number" min="1" /></div>
      <div><Label>Freight to you ₹/unit</Label><Input name="freight_per_unit" type="number" step="0.01" min="0" /></div>
      <div><Label>Sample price ₹</Label><Input name="sample_price" type="number" step="0.01" min="0" /></div>
      <div><Label>Delivery time (days)</Label><Input name="lead_time_days" type="number" min="0" max="365" /></div>
      <div><Label>GST invoice?</Label><TriSelect name="gst_invoice" value={null} /></div>
      <div><Label>Custom packaging?</Label><TriSelect name="custom_packaging" value={null} /></div>
      <div><Label>Quoted on</Label><Input name="quoted_at" type="date" /></div>
      <div><Label>Valid until</Label><Input name="valid_until" type="date" /></div>
      <div className="col-span-2"><Label>Where the quote came from</Label><Input name="quote_source" placeholder="e.g. WhatsApp from Rakesh, 3 Dec" /></div>
      <div className="col-span-2"><Label>Packaging notes</Label><Input name="packaging_notes" placeholder="e.g. poly bag only; printed box at MOQ 1,000" /></div>
      <div className="col-span-2"><Label>Notes</Label><Input name="notes" /></div>
      <div className="col-span-full flex items-center gap-3">
        <Button type="submit" disabled={busy}><Plus className="h-4 w-4" />{busy ? "Saving…" : "Add quote"}</Button>
        <span className="text-xs text-muted">Only enter prices a supplier actually quoted you.</span>
        {msg && <span className="text-sm text-red-700">{msg}</span>}
      </div>
    </form>
  );
}

function Crit({ v }: { v: number | null | undefined }) {
  if (v === null || v === undefined) return <span className="text-slate-400" title="Not known, so not scored">–</span>;
  return <span className={cn("tabular-nums", v >= 7 ? "text-emerald-700" : v >= 4 ? "text-amber-700" : "text-red-700")}>{v}</span>;
}

/** Product page section: compare every quote for this product side by side. */
export function QuoteComparisonCard({ productId, onChange }: { productId: number; onChange?: () => void }) {
  const { data, error, reload } = useApi(() => api<QuoteComparison>(`/products/${productId}/supplier-quotes`), [productId]);
  const [adding, setAdding] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  async function applyQuote(r: QuoteRow) {
    setMsg(null);
    try {
      const out = await api<{ opportunity_score: number | null }>(`/supplier-quotes/${r.quote_id}/use-in-profit`, { method: "POST", body: "{}" });
      setMsg(`Saved a profit calculation with ${r.supplier_name}'s costs. Opportunity score is now ${out.opportunity_score ?? "—"}.`);
      reload(); onChange?.();
    } catch (e) { setMsg((e as Error).message); }
  }
  if (error) return <ErrorBox message={error} />;
  if (!data) return <div className="text-sm text-muted">Loading…</div>;
  return (
    <Card>
      <CardHeader>
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div>
            <CardTitle>Supplier quotes <Help text={data.method} /></CardTitle>
            <CardDescription>
              {data.quotes.length === 0 ? "No quotes for this product yet." : `${data.quotes.length} quote${data.quotes.length > 1 ? "s" : ""}, compared on the eight criteria from the brief.`}
              {data.selling_price ? ` Selling price ${formatINR(data.selling_price)}; target sourcing cost 20-35% (${formatINR(data.selling_price * 0.2)}-${formatINR(data.selling_price * 0.35)}).` : ""}
            </CardDescription>
          </div>
          <div className="flex gap-2">
            <Link href="/suppliers?tab=find"><Button variant="outline" size="sm">Find suppliers</Button></Link>
            <Button size="sm" onClick={() => setAdding((a) => !a)}><Plus className="h-4 w-4" />{adding ? "Close" : "Add quote"}</Button>
          </div>
        </div>
      </CardHeader>
      <CardContent className="space-y-4">
        {adding && <div className="rounded-lg border border-border p-3"><QuoteForm productId={productId} onDone={() => { setAdding(false); reload(); onChange?.(); }} /></div>}
        {data.recommendation && (
          <div className="flex gap-2 rounded-md border border-blue-200 bg-blue-50 p-3 text-sm text-blue-900"><BadgeCheck className="mt-0.5 h-4 w-4 shrink-0" />{data.recommendation}</div>
        )}
        {msg && <div className="text-sm text-emerald-800">{msg}</div>}
        {data.quotes.length > 0 && (
          <Table>
            <thead>
              <tr>
                <Th>Supplier</Th><Th>Landed / unit</Th><Th>MOQ · first order</Th><Th>Margin</Th>
                {data.criteria.map((c) => <Th key={c.key} className="text-center">{c.label}</Th>)}
                <Th className="text-center">Overall</Th><Th />
              </tr>
            </thead>
            <tbody>
              {data.quotes.map((r) => (
                <tr key={r.quote_id} className={cn(r.expired && "opacity-60")}>
                  <Td className="min-w-48">
                    <Link className="font-medium text-primary hover:underline" href={`/suppliers/${r.supplier_id}`}>{r.supplier_name}</Link>
                    <div className="text-xs text-muted">{r.city ?? "City not known"} · quoted {formatDate(r.quoted_at)}{r.expired ? " · expired" : ""}</div>
                    <div className="mt-1 flex flex-wrap gap-1"><SupplierStatusBadge s={{ status: r.supplier_status, is_simulated: r.is_simulated }} /></div>
                    {r.warnings.length > 0 && (
                      <ul className="mt-1 space-y-0.5 text-[11px] text-orange-800">{r.warnings.map((w) => <li key={w} className="flex gap-1"><ShieldAlert className="mt-0.5 h-3 w-3 shrink-0" />{w}</li>)}</ul>
                    )}
                  </Td>
                  <Td className="whitespace-nowrap">
                    <div className="font-medium">{formatINR(r.landed_unit)}</div>
                    <div className="text-xs text-muted">{formatINR(r.unit_price)} + {formatINR(r.freight_per_unit ?? 0)} freight</div>
                    {r.sourcing_pct !== null && <div className={cn("text-xs", r.sourcing_pct > 35 ? "text-red-700" : "text-muted")}>{r.sourcing_pct}% of price</div>}
                  </Td>
                  <Td className="whitespace-nowrap">
                    <div>{r.moq ? formatNum(r.moq) : "—"}</div>
                    {r.moq_cash !== null && <div className="text-xs text-muted">{formatINR(r.moq_cash)} incl. GST · {r.moq_budget_pct}% of budget</div>}
                  </Td>
                  <Td className="whitespace-nowrap">
                    {r.margin ? <span className={r.margin.meets_target ? "text-emerald-700" : "text-red-700"}>{r.margin.margin_pct}%</span> : "—"}
                    {r.margin && <div className="text-xs text-muted">{formatINR(r.margin.contribution)}/sale</div>}
                  </Td>
                  {data.criteria.map((c) => <Td key={c.key} className="text-center"><Crit v={r.criteria[c.key]} /></Td>)}
                  <Td className="text-center"><span className="font-semibold">{r.overall ?? "—"}</span><div className="text-[10px] text-muted">{r.criteria_known}/8 known</div></Td>
                  <Td>
                    <Button variant="outline" size="sm" onClick={() => applyQuote(r)} title="Save a profit calculation with these costs; the opportunity score will use it">
                      <Calculator className="h-3.5 w-3.5" />Use costs
                    </Button>
                  </Td>
                </tr>
              ))}
            </tbody>
          </Table>
        )}
      </CardContent>
    </Card>
  );
}
