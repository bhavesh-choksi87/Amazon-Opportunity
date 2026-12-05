"use client";

import { FileText, Sparkles } from "lucide-react";
import { useState } from "react";
import { AILabel, useAIStatus } from "@/components/ai";
import { ErrorBox, useApi } from "@/components/common";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api, type InvestmentReport } from "@/lib/api";

export const VERDICTS: Record<string, { label: string; variant: "ok" | "info" | "warn" | "danger" }> = {
  request_sample: { label: "Request a sample", variant: "ok" },
  investigate: { label: "Investigate further", variant: "info" },
  watchlist: { label: "Watchlist", variant: "warn" },
  reject: { label: "Reject", variant: "danger" },
};

export function InvestmentReportCard({ productId, simulated }: { productId: number; simulated: boolean }) {
  const status = useAIStatus();
  const reports = useApi(() => api<InvestmentReport[]>(`/products/${productId}/ai-reports`), [productId]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const on = !!status.data?.enabled;
  async function generate() {
    setBusy(true); setErr(null);
    try {
      const r = await api<InvestmentReport>(`/products/${productId}/ai-report`, { method: "POST" });
      if (r.status === "failed") setErr(r.error);
      reports.reload();
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  }
  const latest = reports.data?.find((r) => r.status === "succeeded");
  return (
    <Card>
      <CardHeader>
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div>
            <CardTitle className="flex items-center gap-2"><FileText className="h-4 w-4" />AI investment report</CardTitle>
            <CardDescription>Claude reads this product&apos;s data, profit figures and any analysed reviews, then gives a verdict and what to check next.</CardDescription>
          </div>
          <Button onClick={generate} disabled={!on || busy} title={on ? "Ask Claude" : "Add an Anthropic API key to turn this on"}>
            <Sparkles className="h-4 w-4" />{busy ? "Writing… (can take a minute)" : latest ? "Write a new report" : "Write report"}
          </Button>
        </div>
      </CardHeader>
      <CardContent className="space-y-3">
        {status.data && !on && <div className="text-sm text-muted">AI is switched off until an Anthropic API key is added. No report is shown without it.</div>}
        {err && <ErrorBox message={err} />}
        {latest && <ReportBody r={latest} simulated={simulated} />}
        {on && !latest && !err && <div className="text-sm text-muted">No report yet.</div>}
      </CardContent>
    </Card>
  );
}

export function ReportBody({ r, simulated }: { r: InvestmentReport; simulated: boolean }) {
  const o = r.output;
  const v = VERDICTS[o.verdict];
  return (
    <div className="space-y-3 text-sm">
      <AILabel model={r.model} at={r.created_at} simulated={simulated || r.used_simulated_data} />
      <div className="flex items-center gap-2"><span className="text-muted">Verdict:</span><Badge variant={v?.variant}>{v?.label ?? o.verdict}</Badge><span>{o.verdict_reason}</span></div>
      <p>{o.summary}</p>
      <div className="grid gap-3 md:grid-cols-2">
        <List title="Strengths" items={o.strengths} />
        <div>
          <div className="mb-1 text-xs font-medium uppercase text-muted">Risks</div>
          <ul className="space-y-1">
            {o.risks.map((x) => (
              <li key={x.risk}><Badge variant={x.severity === "high" ? "danger" : x.severity === "medium" ? "warn" : "default"} className="mr-1">{x.severity}</Badge>{x.risk}<div className="text-xs text-muted">Reduce it: {x.mitigation}</div></li>
            ))}
          </ul>
        </div>
        <List title="How to make a better version" items={o.differentiation_ideas} />
        <List title="Check before spending money" items={o.what_to_verify} />
        <List title="Questions for suppliers" items={o.supplier_questions} />
        <div><div className="mb-1 text-xs font-medium uppercase text-muted">Cautious first step</div><p>{o.sample_plan}</p></div>
      </div>
      <details className="text-xs text-muted">
        <summary className="cursor-pointer">Facts Claude was given</summary>
        <pre className="mt-2 max-h-80 overflow-auto rounded bg-slate-50 p-2 whitespace-pre-wrap">{JSON.stringify(r.facts, null, 2)}</pre>
      </details>
    </div>
  );
}

function List({ title, items }: { title: string; items: string[] }) {
  return (
    <div>
      <div className="mb-1 text-xs font-medium uppercase text-muted">{title}</div>
      <ul className="list-disc space-y-0.5 pl-4">{items.map((x) => <li key={x}>{x}</li>)}</ul>
    </div>
  );
}
