"use client";

import { AlertTriangle, CheckCircle2, ExternalLink, Plus, RotateCcw, Save, Trash2 } from "lucide-react";
import { useState } from "react";
import { ErrorBox, PageHeader, useApi } from "@/components/common";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Label } from "@/components/ui/input";
import { Table, Td, Th } from "@/components/ui/table";
import { api, HELP, type FeeSchedule, type FeeScheduleData, type Zone } from "@/lib/api";
import { cn, formatDate } from "@/lib/utils";

const CH = [["fba", "FBA"], ["easy_ship", "Easy Ship"], ["self_ship", "Self Ship"]] as const;
const ZONES: Zone[] = ["local", "regional", "national"];
const SLABS = [["first_500g", "Up to 500 g"], ["500g_to_1kg", "500 g to 1 kg"], ["each_extra_500g", "Each extra 500 g"]] as const;

export default function FeesPage() {
  const { data, error, reload } = useApi(() => api<FeeSchedule>("/fees"));
  if (error) return <ErrorBox message={error} />;
  if (!data) return <div className="text-sm text-muted">Loading…</div>;
  return <FeeForm key={data.updated_at} initial={data} reload={reload} />;
}

function N({ value, onChange, className }: { value: number | null; onChange: (v: number) => void; className?: string }) {
  return <Input type="number" step="any" min={0} className={cn("h-8 w-24", className)} value={value ?? ""} onChange={(e) => onChange(Number(e.target.value))} />;
}

function FeeForm({ initial, reload }: { initial: FeeSchedule; reload: () => void }) {
  const [d, setD] = useState<FeeScheduleData>(initial.data);
  const [note, setNote] = useState(initial.data.verified_note ?? "");
  const [newCat, setNewCat] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const up = (f: (x: FeeScheduleData) => void) => setD((s) => { const c = structuredClone(s); f(c); return c; });

  async function save(status: "estimate" | "verified") {
    setMsg(null);
    try {
      await api("/fees", { method: "PUT", body: JSON.stringify({ data: d, status, verified_note: status === "verified" ? note : null }) });
      setMsg(status === "verified" ? "Saved and marked verified. Scores were recalculated." : "Saved as estimates. Scores were recalculated.");
      reload();
    } catch (e) { setMsg(`Could not save: ${(e as Error).message}`); }
  }
  async function reset() {
    await api("/fees/reset", { method: "POST" });
    reload();
  }

  const verified = initial.status === "verified";
  return (
    <>
      <PageHeader title="Amazon Fees" description="The fee figures the profit calculator uses. Amazon changes them often, so they are yours to check and edit."
        actions={<Button variant="outline" onClick={reset}><RotateCcw className="h-4 w-4" />Reset to starter estimates</Button>} />
      <div className={cn("mb-4 flex items-start gap-2 rounded-md border p-3 text-sm", verified ? "border-emerald-200 bg-emerald-50 text-emerald-800" : "border-orange-200 bg-orange-50 text-orange-900")}>
        {verified ? <CheckCircle2 className="mt-0.5 h-4 w-4" /> : <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />}
        <div>
          {verified
            ? <>Verified by you on {formatDate(initial.data.verified_at, true)}{initial.data.verified_note ? `: “${initial.data.verified_note}”` : ""}.</>
            : <><b>These are estimates.</b> {HELP.feesEstimate} {d.effective_note}</>}
        </div>
      </div>

      <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-2">
        <Card>
          <CardHeader><CardTitle>Referral fee</CardTitle><CardDescription>{d.referral.note}</CardDescription></CardHeader>
          <CardContent className="space-y-3">
            <div className="flex flex-wrap gap-4">
              <div><Label>No referral fee below (₹)</Label><N value={d.referral.zero_below_price} onChange={(v) => up((x) => { x.referral.zero_below_price = v || null; })} /></div>
              <div><Label>Default rate %</Label><N value={d.referral.default_pct} onChange={(v) => up((x) => { x.referral.default_pct = v; })} /></div>
            </div>
            <Table>
              <thead><tr><Th>Category</Th><Th>Rate %</Th><Th>Not in zero-fee programme</Th><Th /></tr></thead>
              <tbody>
                {Object.entries(d.referral.category_pct).map(([cat, pct]) => (
                  <tr key={cat}>
                    <Td>{cat}</Td>
                    <Td><N value={pct} onChange={(v) => up((x) => { x.referral.category_pct[cat] = v; })} /></Td>
                    <Td><input type="checkbox" checked={d.referral.zero_excluded_categories.includes(cat)}
                      onChange={(e) => up((x) => { x.referral.zero_excluded_categories = e.target.checked ? [...x.referral.zero_excluded_categories, cat] : x.referral.zero_excluded_categories.filter((c) => c !== cat); })} /></Td>
                    <Td><button className="text-muted hover:text-red-700" title="Remove" onClick={() => up((x) => { delete x.referral.category_pct[cat]; })}><Trash2 className="h-4 w-4" /></button></Td>
                  </tr>
                ))}
              </tbody>
            </Table>
            <div className="flex gap-2">
              <Input className="h-8 max-w-xs" placeholder="Category name as shown on products" value={newCat} onChange={(e) => setNewCat(e.target.value)} />
              <Button size="sm" variant="outline" disabled={!newCat.trim()} onClick={() => { up((x) => { x.referral.category_pct[newCat.trim()] = x.referral.default_pct; }); setNewCat(""); }}><Plus className="h-4 w-4" />Add</Button>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader><CardTitle>Closing fee per item</CardTitle><CardDescription>{d.closing.note}</CardDescription></CardHeader>
          <CardContent className="overflow-x-auto">
            <Table>
              <thead><tr><Th>Price up to (₹)</Th>{CH.map(([k, l]) => <Th key={k}>{l} (₹)</Th>)}</tr></thead>
              <tbody>
                {d.closing.fba.map((band, i) => (
                  <tr key={i}>
                    <Td>{band[0] === null ? "Above" : `₹${band[0]}`}</Td>
                    {CH.map(([k]) => (
                      <Td key={k}>
                        <div className="flex items-center gap-1">
                          {d.closing[k][i]?.[0] !== band[0] && d.closing[k][i]?.[0] !== null && <span className="text-[10px] text-muted">≤{d.closing[k][i]?.[0]}</span>}
                          <N value={d.closing[k][i]?.[1] ?? null} onChange={(v) => up((x) => { x.closing[k][i][1] = v; })} className="w-20" />
                        </div>
                      </Td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </Table>
          </CardContent>
        </Card>

        <Card>
          <CardHeader><CardTitle>Weight handling (Amazon delivery)</CardTitle><CardDescription>{d.weight_handling.note}</CardDescription></CardHeader>
          <CardContent className="space-y-4 overflow-x-auto">
            {(["easy_ship", "fba"] as const).map((ch) => (
              <div key={ch}>
                <div className="mb-1 text-sm font-medium">{ch === "fba" ? "FBA" : "Easy Ship"}</div>
                <Table>
                  <thead><tr><Th>Weight</Th>{ZONES.map((z) => <Th key={z} className="capitalize">{z} (₹)</Th>)}</tr></thead>
                  <tbody>
                    {SLABS.map(([s, l]) => (
                      <tr key={s}>
                        <Td>{l}</Td>
                        {ZONES.map((z) => <Td key={z}><N value={d.weight_handling[ch][s][z]} onChange={(v) => up((x) => { x.weight_handling[ch][s][z] = v; })} className="w-20" /></Td>)}
                      </tr>
                    ))}
                  </tbody>
                </Table>
              </div>
            ))}
          </CardContent>
        </Card>

        <Card>
          <CardHeader><CardTitle>FBA, Self Ship and tax</CardTitle><CardDescription>{d.fba.note} {d.self_ship.note}</CardDescription></CardHeader>
          <CardContent className="grid grid-cols-2 gap-3 sm:grid-cols-3">
            <div><Label>Pick & pack (₹/unit)</Label><N value={d.fba.pick_pack} onChange={(v) => up((x) => { x.fba.pick_pack = v; })} /></div>
            <div><Label>Storage (₹/cu ft/month)</Label><N value={d.fba.storage_per_cuft_month} onChange={(v) => up((x) => { x.fba.storage_per_cuft_month = v; })} /></div>
            <div><Label>Peak storage Oct-Dec</Label><N value={d.fba.storage_peak_per_cuft_month} onChange={(v) => up((x) => { x.fba.storage_peak_per_cuft_month = v; })} /></div>
            <div><Label>Self Ship courier (₹/order)</Label><N value={d.self_ship.default_courier_cost} onChange={(v) => up((x) => { x.self_ship.default_courier_cost = v; })} /></div>
            <div><Label>GST on fees %</Label><N value={d.gst_on_fees_pct} onChange={(v) => up((x) => { x.gst_on_fees_pct = v; })} /></div>
            <div><Label>GST TCS %</Label><N value={d.tcs_pct} onChange={(v) => up((x) => { x.tcs_pct = v; })} /></div>
            <div><Label>Income-tax TDS %</Label><N value={d.tds_pct} onChange={(v) => up((x) => { x.tds_pct = v; })} /></div>
            <p className="col-span-full text-xs text-muted">{d.tax_note}</p>
          </CardContent>
        </Card>

        <Card className="xl:col-span-2">
          <CardHeader><CardTitle>Sources and verification</CardTitle><CardDescription>Starter figures come from these pages. Check every number against Amazon&apos;s own fee pages in Seller Central before you rely on it.</CardDescription></CardHeader>
          <CardContent className="space-y-3">
            <ul className="space-y-1 text-sm">
              {d.sources.map((s) => (
                <li key={s.url}><a href={s.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-primary hover:underline">{s.title}<ExternalLink className="h-3 w-3" /></a>
                  <span className="text-xs text-muted"> {s.checked ? `read ${s.checked}` : "not read by the app; open it yourself"}</span></li>
              ))}
            </ul>
            <div className="flex flex-wrap items-end gap-2">
              <div className="min-w-64 flex-1"><Label>Verification note</Label><Input value={note} placeholder="e.g. Checked Home & Kitchen in Seller Central on 3 Dec" onChange={(e) => setNote(e.target.value)} /></div>
              <Button variant="outline" onClick={() => save("estimate")}><Save className="h-4 w-4" />Save as estimates</Button>
              <Button onClick={() => save("verified")} disabled={!note.trim()}><CheckCircle2 className="h-4 w-4" />I checked these in Seller Central: mark verified</Button>
            </div>
            {msg && <div className={cn("text-sm", msg.startsWith("Saved") ? "text-emerald-700" : "text-red-700")}>{msg}</div>}
          </CardContent>
        </Card>
      </div>
    </>
  );
}
