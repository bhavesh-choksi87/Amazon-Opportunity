"use client";

import { Lightbulb } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { CompetitionBadge, ErrorBox, Help, PageHeader, ScorePill, StatusBadge, useApi } from "@/components/common";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent } from "@/components/ui/card";
import { Table, Td, Th } from "@/components/ui/table";
import { api, HELP, type Competition, type Product } from "@/lib/api";
import { cn, formatINR, formatNum } from "@/lib/utils";

type Row = { product: Product; competition: Competition | null };

export default function CompetitorsPage() {
  const [scope, setScope] = useState<"shortlisted" | "all">("shortlisted");
  const { data, error } = useApi(() => api<Row[]>(`/competitors?scope=${scope}`), [scope]);
  return (
    <>
      <PageHeader title="Competitor Intelligence" description="How crowded each product's market is, measured against the other listings tracked in its category. Open a product for the full breakdown and to fetch more competitors." />
      <div className="mb-4 flex rounded-md border border-border bg-card p-0.5 w-fit">
        {(["shortlisted", "all"] as const).map((s) => (
          <button key={s} onClick={() => setScope(s)} className={cn("rounded px-3 py-1.5 text-xs", scope === s ? "bg-primary text-white" : "hover:bg-slate-100")}>
            {s === "shortlisted" ? "Shortlisted products" : "All products"}
          </button>
        ))}
      </div>
      {error && <ErrorBox message={error} />}
      {data && data.length === 0 && (
        <Card><CardContent className="p-6 text-sm text-muted">
          No shortlisted products yet. Mark products as Investigate, Request sample or Watchlist on their page, or switch to All products.
        </CardContent></Card>
      )}
      {data && data.length > 0 && (
        <Card>
          <CardContent className="px-0 py-2">
            <Table>
              <thead>
                <tr>
                  <Th>Product</Th><Th>Competition<Help text={HELP.competition} /></Th><Th>Competitors</Th><Th>Established</Th>
                  <Th>Median price</Th><Th>Avg rating</Th><Th>Avg reviews</Th><Th>Top 3 share</Th><Th>Score</Th><Th>Main opening</Th>
                </tr>
              </thead>
              <tbody>
                {data.map(({ product: p, competition: c }) => (
                  <tr key={p.id} className="hover:bg-slate-50 align-top">
                    <Td className="min-w-56 max-w-xs">
                      <Link href={`/products/${p.id}`} className="line-clamp-1 font-medium hover:underline">{p.title}</Link>
                      <div className="text-xs text-muted">{p.category}{p.subcategory ? ` › ${p.subcategory}` : ""}</div>
                      <div className="mt-1 flex flex-wrap gap-1"><StatusBadge status={p.status} />{p.is_simulated && <Badge variant="sim">Simulated</Badge>}</div>
                    </Td>
                    <Td><CompetitionBadge level={c?.difficulty ?? null} />{c?.provisional && <div className="text-[11px] text-amber-700">provisional</div>}</Td>
                    <Td className="tabular-nums">{formatNum(c?.metrics.competitor_count)}</Td>
                    <Td className="tabular-nums">{formatNum(c?.metrics.established_count)}</Td>
                    <Td className="tabular-nums">{formatINR(c?.metrics.median_price ?? null)}</Td>
                    <Td className="tabular-nums">{c?.metrics.avg_rating?.toFixed(2) ?? "—"}</Td>
                    <Td className="tabular-nums">{formatNum(c?.metrics.avg_reviews)}</Td>
                    <Td className="tabular-nums">{c?.metrics.top3_review_share != null ? `${Math.round(c.metrics.top3_review_share * 100)}%` : "—"}</Td>
                    <Td><ScorePill score={p.opportunity_score} cls={p.score_class} confidence={p.score_confidence} /></Td>
                    <Td className="min-w-60 max-w-xs text-xs">{c?.opportunities[0] ? <span className="flex gap-1"><Lightbulb className="h-3.5 w-3.5 shrink-0 text-amber-600" />{c.opportunities[0]}</span> : <span className="text-muted">—</span>}</Td>
                  </tr>
                ))}
              </tbody>
            </Table>
          </CardContent>
        </Card>
      )}
    </>
  );
}
