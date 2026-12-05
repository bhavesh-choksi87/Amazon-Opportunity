"use client";

import { Save } from "lucide-react";
import { useState } from "react";
import { ErrorBox, PageHeader, useApi } from "@/components/common";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Label } from "@/components/ui/input";
import { api, type Profile } from "@/lib/api";
import { cn, formatDate } from "@/lib/utils";

export default function SettingsPage() {
  const { data, error } = useApi(() => api<Profile>("/profile"));
  if (error) return <ErrorBox message={error} />;
  if (!data) return <div className="text-sm text-muted">Loading…</div>;
  return <ProfileForm initial={data} />;
}

function ProfileForm({ initial }: { initial: Profile }) {
  const cats = useApi(() => api<string[]>("/discovery/categories"));
  const [form, setForm] = useState<Profile>(initial);
  const [msg, setMsg] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const set = <K extends keyof Profile>(k: K, v: Profile[K]) => setForm({ ...form, [k]: v });

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true); setMsg(null);
    try {
      const saved = await api<Profile>("/profile", { method: "PUT", body: JSON.stringify(form) });
      setForm(saved);
      setMsg("Saved. Products were re-screened with the new price and weight limits.");
    } catch (err) { setMsg(`Could not save: ${(err as Error).message}`); } finally { setSaving(false); }
  }

  return (
    <>
      <PageHeader title="Investment Profile" description="Your budget and limits. Discovery screening uses the price and weight limits now; the profit calculator and the AI Assistant use the budget and target margin." />
      <form onSubmit={save} className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader><CardTitle>Budget and location</CardTitle></CardHeader>
          <CardContent className="space-y-4">
            <div><Label>Starting budget (₹)</Label><Input type="number" min={1} value={form.budget_inr} onChange={(e) => set("budget_inr", e.target.value)} /></div>
            <div><Label>Business location</Label><Input value={form.business_location} onChange={(e) => set("business_location", e.target.value)} /></div>
            <div><Label>Target contribution margin (%)</Label><Input type="number" min={0} max={100} value={form.target_margin_pct} onChange={(e) => set("target_margin_pct", e.target.value)} /></div>
          </CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle>Product limits</CardTitle><CardDescription>Products outside these are flagged and fail the beginner filters.</CardDescription></CardHeader>
          <CardContent className="space-y-4">
            <div className="grid grid-cols-2 gap-3">
              <div><Label>Min selling price (₹)</Label><Input type="number" min={1} value={form.min_price_inr} onChange={(e) => set("min_price_inr", e.target.value)} /></div>
              <div><Label>Max selling price (₹)</Label><Input type="number" min={1} value={form.max_price_inr} onChange={(e) => set("max_price_inr", e.target.value)} /></div>
            </div>
            <div><Label>Max product weight (g)</Label><Input type="number" min={1} value={form.max_weight_grams} onChange={(e) => set("max_weight_grams", Number(e.target.value))} /></div>
          </CardContent>
        </Card>
        <Card className="lg:col-span-2">
          <CardHeader><CardTitle>Preferred categories</CardTitle></CardHeader>
          <CardContent className="flex flex-wrap gap-2">
            {cats.data?.map((c) => {
              const on = form.preferred_categories.includes(c);
              return (
                <button type="button" key={c} onClick={() => set("preferred_categories", on ? form.preferred_categories.filter((x) => x !== c) : [...form.preferred_categories, c])}
                  className={cn("rounded-full border px-3 py-1 text-sm", on ? "border-primary bg-primary/10 text-primary" : "border-border hover:bg-slate-50")}>{c}</button>
              );
            })}
          </CardContent>
        </Card>
        <div className="flex items-center gap-3 lg:col-span-2">
          <Button type="submit" disabled={saving}><Save className="h-4 w-4" />{saving ? "Saving…" : "Save profile"}</Button>
          {msg && <span className={cn("text-sm", msg.startsWith("Saved") ? "text-emerald-700" : "text-red-700")}>{msg}</span>}
          {form.updated_at && <span className="ml-auto text-xs text-muted">Last saved {formatDate(form.updated_at, true)}</span>}
        </div>
      </form>
    </>
  );
}
