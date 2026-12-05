"use client";

import { ExternalLink, Upload } from "lucide-react";
import { ErrorBox, Help, PageHeader, useApi } from "@/components/common";
import { Table, Td, Th } from "@/components/ui/table";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api, HELP, type Source, type TrendKeyword, type Usage } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { useRef, useState } from "react";
import { formatDate, formatNum } from "@/lib/utils";

const STATUS: Record<string, { label: string; variant: "ok" | "warn" | "info" | "default" | "sim" }> = {
  configured: { label: "Connected", variant: "ok" },
  not_configured: { label: "Needs API key", variant: "warn" },
  available: { label: "Available", variant: "info" },
  planned: { label: "Planned", variant: "default" },
};

function UsageCard() {
  const { data } = useApi(() => api<Usage[]>("/usage?days=14"));
  const keepa = data?.find((u) => u.provider === "keepa");
  return (
    <Card className="mt-6">
      <CardHeader>
        <CardTitle>Keepa token use, last 14 days<Help text={HELP.tokens} /></CardTitle>
        <CardDescription>
          {keepa ? `Tokens left after the last call: ${keepa.tokens_left ?? "unknown"} · last call ${formatDate(keepa.last_call_at, true)}` : "No Keepa calls yet."}
        </CardDescription>
      </CardHeader>
      {keepa && keepa.days.length > 0 && (
        <CardContent className="px-0">
          <Table>
            <thead><tr><Th>Day</Th><Th>API calls</Th><Th>Tokens used</Th></tr></thead>
            <tbody>
              {[...keepa.days].reverse().map((d) => (
                <tr key={d.day}><Td>{formatDate(d.day)}</Td><Td className="tabular-nums">{formatNum(d.calls)}</Td><Td className="tabular-nums">{formatNum(d.tokens_consumed)}</Td></tr>
              ))}
            </tbody>
          </Table>
        </CardContent>
      )}
    </Card>
  );
}

function TrendsImportCard() {
  const kws = useApi(() => api<TrendKeyword[]>("/trends/keywords"));
  const ref = useRef<HTMLInputElement>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);

  async function upload(file: File) {
    setBusy(true); setMsg(null);
    const fd = new FormData();
    fd.append("file", file);
    try {
      const r = await api<{ imported: Record<string, number> }>("/trends/import", { method: "POST", body: fd });
      setMsg({ ok: true, text: `Imported ${Object.entries(r.imported).map(([k, n]) => `${k}: ${n} periods`).join(", ")}` });
      kws.reload();
    } catch (e) { setMsg({ ok: false, text: (e as Error).message }); } finally {
      setBusy(false);
      if (ref.current) ref.current.value = "";
    }
  }

  return (
    <Card className="mt-6">
      <CardHeader>
        <CardTitle>Search interest imports<Help text={HELP.searchInterest} /></CardTitle>
        <CardDescription>Import a Google Trends “Interest over time” CSV, then link a phrase to a product on the product page. Use at least 2 years of weekly data so recent and earlier periods can be compared.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          <input ref={ref} type="file" accept=".csv" className="hidden" onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} />
          <Button variant="outline" disabled={busy} onClick={() => ref.current?.click()}><Upload className="h-4 w-4" />{busy ? "Importing…" : "Import Google Trends CSV"}</Button>
          {msg && <span className={msg.ok ? "text-sm text-emerald-700" : "text-sm text-red-700"}>{msg.text}</span>}
        </div>
        {kws.data && kws.data.length > 0 && (
          <div className="-mx-5">
            <Table>
              <thead><tr><Th>Phrase</Th><Th>Region</Th><Th>Periods</Th><Th>From</Th><Th>To</Th><Th>Linked products</Th></tr></thead>
              <tbody>
                {kws.data.map((k) => (
                  <tr key={`${k.keyword}-${k.geo}`}>
                    <Td>{k.keyword}</Td><Td>{k.geo}</Td><Td className="tabular-nums">{k.points}</Td>
                    <Td>{formatDate(k.first)}</Td><Td>{formatDate(k.last)}</Td><Td className="tabular-nums">{k.linked_products}</Td>
                  </tr>
                ))}
              </tbody>
            </Table>
          </div>
        )}
      </CardContent>
    </Card>
  );
}

export default function SourcesPage() {
  const { data, error } = useApi(() => api<Source[]>("/sources"));
  if (error) return <ErrorBox message={error} />;
  return (
    <>
      <PageHeader title="Data Sources" description="Where product data comes from, whether each source is connected, and how to set it up. API keys live only in the backend's environment, never in the browser." />
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        {data?.sort((a, b) => a.priority - b.priority).map((s) => {
          const st = s.kind === "simulated" ? { label: "Simulated", variant: "sim" as const } : STATUS[s.status];
          return (
            <Card key={s.name}>
              <CardHeader>
                <div className="flex items-center justify-between gap-2">
                  <CardTitle>{s.label}</CardTitle>
                  <Badge variant={st.variant}>{st.label}</Badge>
                </div>
                <CardDescription>{s.description}</CardDescription>
              </CardHeader>
              <CardContent className="space-y-2 text-sm">
                <div><span className="font-medium">Setup: </span>{s.setup}</div>
                {s.docs_url && <a className="inline-flex items-center gap-1 text-xs text-primary hover:underline" href={s.docs_url} target="_blank" rel="noreferrer">Documentation <ExternalLink className="h-3 w-3" /></a>}
              </CardContent>
            </Card>
          );
        })}
      </div>
      <TrendsImportCard />
      <UsageCard />
      <Card className="mt-6">
        <CardHeader><CardTitle>Data rules this app follows</CardTitle></CardHeader>
        <CardContent>
          <ul className="list-disc space-y-1 pl-5 text-sm text-slate-700">
            <li>Only official APIs and files you import. No scraping, CAPTCHA solving or logging into Amazon on your behalf.</li>
            <li>Sales volumes are never invented. A demand figure is shown only when a provider supplies one, with its source.</li>
            <li>Every product is labelled as live, imported or simulated, with a confidence level.</li>
            <li>Keepa token usage is recorded on every run so you can watch your quota.</li>
          </ul>
        </CardContent>
      </Card>
    </>
  );
}
