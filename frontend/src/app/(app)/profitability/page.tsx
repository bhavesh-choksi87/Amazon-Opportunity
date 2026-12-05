"use client";

import { AlertTriangle, CheckCircle2, Save, Trash2 } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Fragment, Suspense, useEffect, useState } from "react";
import { ErrorBox, Help, PageHeader, useApi } from "@/components/common";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Label, Select } from "@/components/ui/input";
import { Table, Td, Th } from "@/components/ui/table";
import {
  api, HELP, type AmazonFeeEstimate, type Channel, type ProductPage, type ProductProfit, type ProfitAnalysis, type ProfitInputs, type ProfitResult, type SavedCalc,
} from "@/lib/api";
import { cn, formatDate, formatINR, formatNum } from "@/lib/utils";

const SHORT: Record<Channel, string> = { fba: "FBA", easy_ship: "Easy Ship", self_ship: "Self Ship" };

const CHANNELS: { key: Channel; label: string }[] = [
  { key: "easy_ship", label: "Easy Ship (Amazon delivers, you pack)" },
  { key: "fba", label: "FBA (Amazon stores, packs and delivers)" },
  { key: "self_ship", label: "Self Ship (you use your own courier)" },
];

export default function ProfitabilityPage() {
  return (
    <Suspense fallback={<div className="text-sm text-muted">Loading…</div>}>
      <Profitability />
    </Suspense>
  );
}

type Loaded = { inputs: ProfitInputs; saved: SavedCalc[]; usesSaved: boolean; title: string | null; simulated: boolean };

function Profitability() {
  const sp = useSearchParams();
  const router = useRouter();
  const productId = sp.get("product");
  const products = useApi(() => api<ProductPage>("/products?sort=-score&page_size=100"));
  const loaded = useApi<Loaded>(async () => {
    if (productId) {
      const [pp, prod] = await Promise.all([
        api<ProductProfit>(`/products/${productId}/profit`),
        api<{ title: string; is_simulated: boolean }>(`/products/${productId}`),
      ]);
      return { inputs: pp.analysis.inputs, saved: pp.saved, usesSaved: pp.uses_saved_inputs, title: prod.title, simulated: prod.is_simulated };
    }
    const d = await api<{ inputs: ProfitInputs }>("/profit/defaults");
    return { inputs: d.inputs, saved: [], usesSaved: false, title: null, simulated: false };
  }, [productId]);

  return (
    <>
      <PageHeader title="Profitability"
        description="Work out what each sale really leaves you after Amazon fees, GST, shipping, ads and returns. Compare FBA, Easy Ship and Self Ship, and see a cautious and a hopeful case next to your own." />
      <Card className="mb-4">
        <CardContent className="flex flex-wrap items-end gap-3 pt-4">
          <div className="min-w-0 flex-1">
            <Label>Product</Label>
            <Select value={productId ?? ""} onChange={(e) => router.push(e.target.value ? `/profitability?product=${e.target.value}` : "/profitability")}>
              <option value="">No product: a blank calculation</option>
              {products.data?.items.map((p) => (
                <option key={p.id} value={p.id}>{p.title.slice(0, 90)} · {formatINR(p.current_price)}</option>
              ))}
            </Select>
          </div>
          {productId && <Link href={`/products/${productId}`} className="pb-2 text-sm text-primary hover:underline">Open product page</Link>}
        </CardContent>
      </Card>
      {loaded.error && <ErrorBox message={loaded.error} />}
      {!loaded.data ? <div className="text-sm text-muted">Loading…</div> : (
        <Calculator key={`${productId}`} productId={productId ? Number(productId) : null} initial={loaded.data} onSaved={loaded.reload} />
      )}
    </>
  );
}

function Num({ label, value, onChange, nullable, step, help, suffix }: {
  label: string; value: number | null; onChange: (v: number | null) => void; nullable?: boolean; step?: number; help?: string; suffix?: string;
}) {
  return (
    <div>
      <Label className="flex items-center gap-1">{label}{help && <Help text={help} />}</Label>
      <div className="flex items-center gap-1">
        <Input type="number" step={step ?? "any"} min={0} value={value ?? ""} placeholder={nullable ? "auto" : undefined}
          onChange={(e) => onChange(e.target.value === "" ? (nullable ? null : 0) : Number(e.target.value))} />
        {suffix && <span className="text-xs text-muted">{suffix}</span>}
      </div>
    </div>
  );
}

function Calculator({ productId, initial, onSaved }: { productId: number | null; initial: Loaded; onSaved: () => void }) {
  const [inp, setInp] = useState<ProfitInputs>(initial.inputs);
  const [res, setRes] = useState<{ data: ProfitAnalysis | null; error: string | null }>({ data: null, error: null });
  const [name, setName] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const set = <K extends keyof ProfitInputs>(k: K, v: ProfitInputs[K]) => setInp((s) => ({ ...s, [k]: v }));
  const setO = (k: keyof ProfitInputs["fee_overrides"], v: number | null) => setInp((s) => ({ ...s, fee_overrides: { ...s.fee_overrides, [k]: v } }));
  const [amzFees, setAmzFees] = useState<{ busy: boolean; est: AmazonFeeEstimate | null; error: string | null }>({ busy: false, est: null, error: null });

  async function fetchAmazonFees() {
    if (!productId) return;
    setAmzFees({ busy: true, est: null, error: null });
    try {
      const est = await api<AmazonFeeEstimate>("/profit/amazon-fees", {
        method: "POST", body: JSON.stringify({ product_id: productId, selling_price: inp.selling_price, channel: inp.channel }),
      });
      if (est.available && est.overrides) {
        const o = est.overrides;
        setInp((s) => ({ ...s, fee_overrides: { ...s.fee_overrides, ...o } }));
      }
      setAmzFees({ busy: false, est, error: null });
    } catch (e) { setAmzFees({ busy: false, est: null, error: (e as Error).message }); }
  }

  useEffect(() => {
    let cancelled = false;
    const t = setTimeout(() => {
      api<ProfitAnalysis>("/profit/calculate", { method: "POST", body: JSON.stringify(inp) }).then(
        (data) => { if (!cancelled) setRes({ data, error: null }); },
        (e: Error) => { if (!cancelled) setRes((r) => ({ ...r, error: e.message })); },
      );
    }, 350);
    return () => { cancelled = true; clearTimeout(t); };
  }, [inp]);

  async function save() {
    if (!productId) return;
    setMsg(null);
    try {
      const r = await api<{ opportunity_score: number }>(`/products/${productId}/profit`, { method: "POST", body: JSON.stringify({ ...inp, name: name || null }) });
      setMsg(`Saved. The opportunity score now uses these costs (score ${r.opportunity_score}).`);
      onSaved();
    } catch (e) { setMsg(`Could not save: ${(e as Error).message}`); }
  }

  async function remove(id: number) {
    await api(`/profit/${id}`, { method: "DELETE" });
    onSaved();
  }

  const a = res.data;
  const r = a?.result;
  return (
    <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-[minmax(0,420px)_minmax(0,1fr)]">
      <div className="space-y-4">
        {initial.title && (
          <div className="rounded-md border border-border bg-white p-3 text-sm">
            <div className="font-medium">{initial.title}</div>
            <div className="mt-1 text-xs text-muted">
              {initial.usesSaved ? "Loaded your last saved costs." : "Purchase cost starts at 30% of the price as a placeholder. Replace it with your supplier's quote."}
              {initial.simulated && " Simulated demo product."}
            </div>
          </div>
        )}
        <Card>
          <CardHeader><CardTitle>Price and GST</CardTitle></CardHeader>
          <CardContent className="grid grid-cols-2 gap-3">
            <Num label="Selling price incl. GST (₹)" value={inp.selling_price} onChange={(v) => set("selling_price", v ?? 0)} />
            <Num label="Product GST %" value={inp.product_gst_pct} onChange={(v) => set("product_gst_pct", v ?? 0)} help="The GST rate for your product's HSN code. Most household goods are 5% or 18% since September 2025. Check with your CA." />
            <label className="col-span-2 flex items-center gap-2 text-sm">
              <input type="checkbox" checked={inp.itc_claimable} onChange={(e) => set("itc_claimable", e.target.checked)} />
              I can claim input tax credit (GST-registered) <Help text={HELP.itc} />
            </label>
          </CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle>Your costs per unit</CardTitle><CardDescription>Excluding GST.</CardDescription></CardHeader>
          <CardContent className="grid grid-cols-2 gap-3">
            <Num label="Purchase cost (₹)" value={inp.purchase_cost} onChange={(v) => set("purchase_cost", v ?? 0)} />
            <Num label="Supplier GST %" value={inp.purchase_gst_pct} onChange={(v) => set("purchase_gst_pct", v ?? 0)} />
            <Num label="Inbound transport (₹)" value={inp.inbound_transport} onChange={(v) => set("inbound_transport", v ?? 0)} />
            <Num label="Packaging (₹)" value={inp.packaging} onChange={(v) => set("packaging", v ?? 0)} />
            <Num label="Labelling (₹)" value={inp.labelling} onChange={(v) => set("labelling", v ?? 0)} />
            <Num label="Other costs (₹)" value={inp.other_costs} onChange={(v) => set("other_costs", v ?? 0)} />
          </CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle>Amazon and delivery</CardTitle></CardHeader>
          <CardContent className="grid grid-cols-2 gap-3">
            <div className="col-span-2"><Label>Fulfilment channel</Label>
              <Select value={inp.channel} onChange={(e) => set("channel", e.target.value as Channel)}>
                {CHANNELS.map((c) => <option key={c.key} value={c.key}>{c.label}</option>)}
              </Select>
            </div>
            <div><Label className="flex items-center gap-1">Typical delivery zone<Help text="Local = same city, regional = same region, national = across India. Amazon charges more for longer distances." /></Label>
              <Select value={inp.zone} onChange={(e) => set("zone", e.target.value as ProfitInputs["zone"])}>
                <option value="local">Local</option><option value="regional">Regional</option><option value="national">National</option>
              </Select>
            </div>
            <Num label="Packed weight (g)" value={inp.weight_grams} nullable onChange={(v) => set("weight_grams", v)} />
            <Num label="Length (cm)" value={inp.length_cm} nullable onChange={(v) => set("length_cm", v)} />
            <Num label="Width (cm)" value={inp.width_cm} nullable onChange={(v) => set("width_cm", v)} />
            <Num label="Height (cm)" value={inp.height_cm} nullable onChange={(v) => set("height_cm", v)} />
            {inp.channel === "fba" && <Num label="Months in FBA storage" value={inp.storage_months} onChange={(v) => set("storage_months", v ?? 0)} />}
            {inp.channel === "self_ship" && <Num label="Your courier cost (₹/order)" value={inp.self_ship_courier_cost} nullable onChange={(v) => set("self_ship_courier_cost", v)} />}
            {productId && !initial.simulated && (
              <div className="col-span-2 space-y-1 rounded-md border border-dashed border-border p-2 text-sm">
                <div className="flex flex-wrap items-center gap-2">
                  <Button type="button" variant="outline" disabled={amzFees.busy} onClick={fetchAmazonFees}>
                    {amzFees.busy ? "Asking Amazon…" : "Use Amazon's fee estimate"}
                  </Button>
                  <Help text="Asks Amazon (Selling Partner API) for its own fees on this ASIN at this price and channel, and puts them in the fee boxes below. Needs SP-API connected. Click again after changing the price or channel." />
                </div>
                {amzFees.error && <div className="text-xs text-red-700">{amzFees.error}</div>}
                {amzFees.est && !amzFees.est.available && <div className="text-xs text-muted">{amzFees.est.reason}</div>}
                {amzFees.est?.available && (
                  <div className="text-xs text-muted">
                    {amzFees.est.note} At ₹{formatNum(amzFees.est.selling_price ?? 0)}:{" "}
                    {amzFees.est.lines?.map((l) => `${l.fee_type.replace(/Fee$/, "")} ₹${l.amount.toFixed(2)}`).join(", ")}.
                  </div>
                )}
              </div>
            )}
            <details className="col-span-2 text-sm" open={!!amzFees.est?.available || undefined}>
              <summary className="cursor-pointer text-primary">Replace a fee with your own figure</summary>
              <div className="mt-2 grid grid-cols-2 gap-3">
                <Num label="Referral %" value={inp.fee_overrides.referral_pct} nullable onChange={(v) => setO("referral_pct", v)} />
                <Num label="Closing fee (₹)" value={inp.fee_overrides.closing} nullable onChange={(v) => setO("closing", v)} />
                <Num label="Weight handling (₹)" value={inp.fee_overrides.weight_handling} nullable onChange={(v) => setO("weight_handling", v)} />
                <Num label="Pick & pack (₹)" value={inp.fee_overrides.pick_pack} nullable onChange={(v) => setO("pick_pack", v)} />
                <Num label="Storage per unit (₹)" value={inp.fee_overrides.storage} nullable onChange={(v) => setO("storage", v)} />
              </div>
            </details>
          </CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle>Ads and risk</CardTitle></CardHeader>
          <CardContent className="grid grid-cols-2 gap-3">
            <Num label="Ad spend per order (₹)" value={inp.ads_per_order} nullable onChange={(v) => set("ads_per_order", v)} help="Leave blank to use 10% of the price, a typical figure while a new listing builds reviews." />
            <Num label="Returns (% of orders)" value={inp.return_rate_pct} onChange={(v) => set("return_rate_pct", v ?? 0)} />
            <Num label="Cost per return (₹)" value={inp.return_cost_each} nullable onChange={(v) => set("return_cost_each", v)} help="Leave blank to count the shipping and closing fee again." />
            <Num label="Damaged / unsellable (%)" value={inp.damage_rate_pct} onChange={(v) => set("damage_rate_pct", v ?? 0)} />
          </CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle>Volume and cash</CardTitle><CardDescription>Monthly sales are your own assumption. We never invent sales figures.</CardDescription></CardHeader>
          <CardContent className="grid grid-cols-2 gap-3">
            <Num label="Units sold per month" value={inp.monthly_units} onChange={(v) => set("monthly_units", v ?? 0)} />
            <Num label="First order quantity" value={inp.order_quantity} step={1} onChange={(v) => set("order_quantity", Math.round(v ?? 0))} />
            <Num label="Launch costs (₹)" value={inp.launch_costs} onChange={(v) => set("launch_costs", v ?? 0)} help="One-off costs: samples, photos, listing setup, brand registration." />
            <Num label="Fixed monthly costs (₹)" value={inp.fixed_monthly_costs} onChange={(v) => set("fixed_monthly_costs", v ?? 0)} />
            <Num label="Budget (₹)" value={inp.budget} nullable onChange={(v) => set("budget", v)} />
            <Num label="Target margin %" value={inp.target_margin_pct} onChange={(v) => set("target_margin_pct", v ?? 0)} />
          </CardContent>
        </Card>
      </div>

      <div className="min-w-0 space-y-4">
        {res.error && <ErrorBox message={res.error} />}
        {!a || !r ? <div className="text-sm text-muted">Calculating…</div> : (
          <>
            <FeeBanner a={a} />
            <div className="grid grid-cols-2 gap-3 md:grid-cols-3">
              <Stat label="Contribution per unit" value={formatINR(r.contribution)} tone={r.contribution > 0 ? "good" : "bad"} help={HELP.contribution} />
              <Stat label="Contribution margin" value={`${r.margin_pct}%`} tone={r.meets_target ? "good" : "bad"}
                sub={r.meets_target ? `meets your ${inp.target_margin_pct}% target` : `below your ${inp.target_margin_pct}% target`} help={HELP.margin} />
              <Stat label="Monthly contribution" value={formatINR(r.monthly_contribution)} sub={`${formatNum(r.monthly_units)} units · ${formatINR(r.monthly_revenue)} sales`} />
              <Stat label="Break-even price" value={formatINR(r.break_even_price)} help={HELP.breakEvenPrice} />
              <Stat label="Break-even ACoS" value={r.break_even_acos_pct === null ? "—" : `${r.break_even_acos_pct}%`} help={HELP.breakEvenAcos} />
              <Stat label="Cash needed to start" value={formatINR(r.working_capital)} tone={r.fits_budget === false ? "bad" : undefined}
                sub={r.fits_budget === null ? undefined : r.fits_budget ? "fits your budget" : "more than your budget"} help={HELP.workingCapital} />
            </div>
            <Card>
              <CardHeader><CardTitle>Where each sale&apos;s money goes</CardTitle><CardDescription>{r.channel_label}, per unit.</CardDescription></CardHeader>
              <CardContent>
                <Table>
                  <tbody>
                    <Line label="Customer pays (incl. GST)" v={r.selling_price} bold />
                    <Line label="Product GST to government" v={-r.output_gst} />
                    <Line label="Your revenue excl. GST" v={r.price_ex_gst} bold />
                    <Line label={`Landed cost (purchase ${formatINR(r.purchase_cost)} + transport, packing, labels${inp.itc_claimable ? "" : " + supplier GST"})`} v={-r.landed_cost} />
                    <Line label={`Referral fee (${r.fees.referral_pct}%)`} v={-r.fees.referral} sub />
                    <Line label="Closing fee" v={-r.fees.closing} sub />
                    {r.channel !== "self_ship" && <Line label="Weight handling (delivery)" v={-r.fees.weight_handling} sub />}
                    {r.channel === "fba" && <Line label="FBA pick & pack" v={-r.fees.pick_pack} sub />}
                    {r.channel === "fba" && <Line label="FBA storage" v={-r.fees.storage} sub />}
                    <Line label={`Amazon fees${inp.itc_claimable ? " (GST of " + formatINR(r.fees.gst_on_fees) + " on fees is reclaimable)" : " incl. GST on fees"}`} v={-r.amazon_fees} />
                    {r.shipping_cost > 0 && <Line label="Your courier" v={-r.shipping_cost} />}
                    <Line label="Advertising" v={-r.ads_per_order} />
                    <Line label="Returns allowance" v={-r.return_allowance} />
                    <Line label="Damage allowance" v={-r.damage_allowance} />
                    {r.other_costs > 0 && <Line label="Other costs" v={-r.other_costs} />}
                    <Line label="Contribution" v={r.contribution} bold />
                  </tbody>
                </Table>
                <div className="mt-3 grid gap-1 text-xs text-muted">
                  <div>Return on inventory: {r.return_on_inventory_pct ?? "—"}% per unit sold; {r.monthly_return_on_inventory_pct ?? "—"}% of your stock value per month. Stock lasts about {r.months_of_stock ?? "—"} months.</div>
                  <div>Units to pay back launch costs: {formatNum(r.break_even_units)}{r.monthly_break_even_units ? `; units per month to cover fixed costs: ${formatNum(r.monthly_break_even_units)}` : ""}.</div>
                  <div>Amazon also holds about {formatINR(r.cash_held_per_unit)} per sale as GST TCS and income-tax TDS. You recover it later; it is not a cost.</div>
                </div>
              </CardContent>
            </Card>
            <Compare title="FBA vs Easy Ship vs Self Ship" desc="Same product and costs, each channel. Fees are per unit." rows={a.channels.map((c) => ({ key: c.channel, label: SHORT[c.channel], r: c, best: c.channel === a.best_channel }))} />
            <Compare title="Conservative, expected and optimistic" desc="How much the result moves if things go worse or better than your figures."
              rows={a.scenarios.map((s) => ({ key: s.key, label: s.label, r: s.result, note: s.description }))} />
            {(r.warnings.length > 0 || r.assumptions.length > 0) && (
              <Card>
                <CardHeader><CardTitle>Check these</CardTitle></CardHeader>
                <CardContent className="space-y-1 text-sm">
                  {r.warnings.map((w) => <div key={w} className="flex gap-2 text-orange-800"><AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />{w}</div>)}
                  {r.assumptions.map((w) => <div key={w} className="text-muted">Assumed: {w}</div>)}
                  <div className="pt-2 text-xs text-muted">{a.disclaimer}</div>
                </CardContent>
              </Card>
            )}
            {productId && (
              <Card>
                <CardHeader><CardTitle>Save for this product</CardTitle><CardDescription>Saving replaces the assumed costs in the product&apos;s opportunity score with yours.</CardDescription></CardHeader>
                <CardContent className="space-y-3">
                  <div className="flex flex-wrap gap-2">
                    <Input className="max-w-xs" placeholder="Name, e.g. Supplier A quote" value={name} onChange={(e) => setName(e.target.value)} />
                    <Button onClick={save}><Save className="h-4 w-4" />Save calculation</Button>
                  </div>
                  {msg && <div className={cn("text-sm", msg.startsWith("Saved") ? "text-emerald-700" : "text-red-700")}>{msg}</div>}
                  {initial.saved.length > 0 && (
                    <Table>
                      <thead><tr><Th>Saved</Th><Th>Name</Th><Th>Channel</Th><Th className="text-right">Contribution</Th><Th className="text-right">Margin</Th><Th>Fees</Th><Th /></tr></thead>
                      <tbody>
                        {initial.saved.map((s) => (
                          <tr key={s.id}>
                            <Td>{formatDate(s.created_at, true)}</Td><Td>{s.name ?? "—"}</Td><Td>{s.channel.replace("_", " ")}</Td>
                            <Td className="text-right">{formatINR(s.contribution)}</Td><Td className="text-right">{s.margin_pct}%</Td>
                            <Td><Badge variant={s.fees_status === "verified" ? "ok" : "warn"}>{s.fees_status}</Badge></Td>
                            <Td><button onClick={() => remove(s.id)} className="text-muted hover:text-red-700" title="Delete"><Trash2 className="h-4 w-4" /></button></Td>
                          </tr>
                        ))}
                      </tbody>
                    </Table>
                  )}
                </CardContent>
              </Card>
            )}
          </>
        )}
      </div>
    </div>
  );
}

function FeeBanner({ a }: { a: ProfitAnalysis }) {
  if (a.fees_status === "verified") {
    return <div className="flex items-center gap-2 rounded-md border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800"><CheckCircle2 className="h-4 w-4" />Amazon fees: verified by you ({a.fee_schedule_name}).</div>;
  }
  return (
    <div className="flex items-start gap-2 rounded-md border border-orange-200 bg-orange-50 p-3 text-sm text-orange-900">
      <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
      <div><b>Amazon fees are estimates.</b> {HELP.feesEstimate} <Link href="/fees" className="underline">Check and verify the fee schedule</Link>.</div>
    </div>
  );
}

function Stat({ label, value, sub, tone, help }: { label: string; value: string; sub?: string; tone?: "good" | "bad"; help?: string }) {
  return (
    <div className="rounded-lg border border-border bg-white p-3">
      <div className="flex items-center gap-1 text-xs text-muted">{label}{help && <Help text={help} />}</div>
      <div className={cn("mt-1 text-xl font-semibold", tone === "good" && "text-emerald-700", tone === "bad" && "text-red-700")}>{value}</div>
      {sub && <div className="text-xs text-muted">{sub}</div>}
    </div>
  );
}

function Line({ label, v, bold, sub }: { label: string; v: number; bold?: boolean; sub?: boolean }) {
  return (
    <tr className={cn(bold && "font-semibold", sub && "text-xs text-muted")}>
      <Td className={cn(sub && "pl-6")}>{label}</Td>
      <Td className={cn("text-right tabular-nums", !bold && !sub && v < 0 && "text-slate-700")}>{v < 0 ? `− ${formatINR(-v)}` : v === 0 && !bold ? formatINR(0) : formatINR(v)}</Td>
    </tr>
  );
}

function Compare({ title, desc, rows }: { title: string; desc: string; rows: { key: string; label: string; r: ProfitResult; best?: boolean; note?: string }[] }) {
  return (
    <Card>
      <CardHeader><CardTitle>{title}</CardTitle><CardDescription>{desc}</CardDescription></CardHeader>
      <CardContent className="overflow-x-auto">
        <Table>
          <thead>
            <tr><Th /><Th className="text-right">Price</Th><Th className="text-right">Amazon fees</Th><Th className="text-right">Shipping</Th><Th className="text-right">Contribution</Th><Th className="text-right">Margin</Th><Th className="text-right">Per month</Th><Th className="text-right">Break-even</Th></tr>
          </thead>
          <tbody>
            {rows.map(({ key, label, r, best, note }) => (
              <Fragment key={key}>
                <tr className={cn(note && "[&>td]:border-b-0")}>
                  <Td className="whitespace-nowrap font-medium">{label}{best && <Badge variant="ok" className="ml-2">Best</Badge>}</Td>
                  <Td className="text-right">{formatINR(r.selling_price)}</Td>
                  <Td className="text-right">{formatINR(r.amazon_fees)}</Td>
                  <Td className="text-right">{formatINR(r.shipping_cost)}</Td>
                  <Td className={cn("text-right font-medium", r.contribution > 0 ? "text-emerald-700" : "text-red-700")}>{formatINR(r.contribution)}</Td>
                  <Td className="text-right">{r.margin_pct}%</Td>
                  <Td className="text-right">{formatINR(r.monthly_contribution)}</Td>
                  <Td className="text-right">{formatINR(r.break_even_price)}</Td>
                </tr>
                {note && <tr><Td colSpan={8} className="pt-0 text-xs text-muted">{note}</Td></tr>}
              </Fragment>
            ))}
          </tbody>
        </Table>
      </CardContent>
    </Card>
  );
}
