"use client";

import Link from "next/link";
import { useState } from "react";
import { CompetitionBadge, ErrorBox, Help, PageHeader, ScorePill, TrendArrow, useApi } from "@/components/common";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, Td, Th } from "@/components/ui/table";
import { api, HELP, type HotData } from "@/lib/api";
import { cn, formatINR, formatNum } from "@/lib/utils";

const PERIODS = [
  { days: 1, label: "24 hours" }, { days: 7, label: "7 days" }, { days: 30, label: "30 days" },
  { days: 90, label: "90 days" }, { days: 180, label: "180 days" },
];

const pct = (v: number | null) => (v === null ? "—" : `${v > 0 ? "+" : ""}${Math.round(v * 100)}%`);

export default function HotPage() {
  const [days, setDays] = useState(30);
  const [liveOnly, setLiveOnly] = useState(false);
  const [tab, setTab] = useState("trending");
  const { data, error } = useApi(() => api<HotData>(`/hot?days=${days}&limit=15&include_simulated=${!liveOnly}`), [days, liveOnly]);
  const list = data?.lists.find((l) => l.key === tab);

  return (
    <>
      <PageHeader title="Hot Products" description="What is moving on Amazon.in among the products you track. Every list needs at least 3 readings in the period, so one lucky reading never counts as growth." />
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <div className="flex rounded-md border border-border bg-card p-0.5">
          {PERIODS.map((p) => (
            <button key={p.days} onClick={() => setDays(p.days)} className={cn("rounded px-3 py-1.5 text-xs", days === p.days ? "bg-primary text-white" : "hover:bg-slate-100")}>Last {p.label}</button>
          ))}
        </div>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={liveOnly} onChange={(e) => setLiveOnly(e.target.checked)} />Live data only</label>
        {data && <span className="text-xs text-muted">{data.products_with_enough_data} of {data.products_considered} products have enough readings for this period</span>}
      </div>
      {error && <ErrorBox message={error} />}
      {data && (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-[220px_1fr]">
          <nav className="flex gap-1 overflow-x-auto lg:flex-col">
            {data.lists.map((l) => (
              <button key={l.key} onClick={() => setTab(l.key)}
                className={cn("flex items-center justify-between gap-3 whitespace-nowrap rounded-md px-3 py-2 text-left text-sm", tab === l.key ? "bg-primary/10 font-medium text-primary" : "hover:bg-slate-100")}>
                {l.title}<span className="text-xs tabular-nums text-muted">{l.items.length}</span>
              </button>
            ))}
          </nav>
          {list && (
            <Card className="min-w-0">
              <CardHeader><CardTitle>{list.title}</CardTitle><CardDescription>{list.description}</CardDescription></CardHeader>
              <CardContent className="px-0">
                {list.items.length === 0 ? (
                  <p className="px-5 pb-4 text-sm text-muted">
                    Nothing here for this period. {days === 1 ? "24-hour trends need several readings a day: refresh tracked products more often." : "Try a longer period or refresh tracked products to collect more readings."}
                  </p>
                ) : (
                  <Table>
                    <thead>
                      <tr>
                        <Th>Product</Th><Th>Trend</Th><Th>Previous rank<Help text={HELP.bsr} /></Th><Th>Current rank</Th><Th>Movement<Help text={HELP.rankChange} /></Th>
                        <Th>Price then → now</Th><Th>Review growth</Th><Th>Score<Help text={HELP.score} /></Th><Th>Competition</Th>
                      </tr>
                    </thead>
                    <tbody>
                      {list.items.map(({ product: p, trend: t }) => (
                        <tr key={p.id} className="hover:bg-slate-50">
                          <Td className="min-w-56 max-w-xs">
                            <Link href={`/products/${p.id}`} className="line-clamp-1 font-medium hover:underline">{p.title}</Link>
                            <div className="flex items-center gap-1 text-xs text-muted">{p.category}{p.is_simulated && <Badge variant="sim">Simulated</Badge>}</div>
                          </Td>
                          <Td><TrendArrow direction={t.direction} /></Td>
                          <Td className="tabular-nums">{t.start_rank ? `#${formatNum(t.start_rank)}` : "—"}</Td>
                          <Td className="tabular-nums">{t.end_rank ? `#${formatNum(t.end_rank)}` : "—"}</Td>
                          <Td className={cn("tabular-nums whitespace-nowrap", (t.rank_change ?? 0) > 0 ? "text-emerald-700" : (t.rank_change ?? 0) < 0 ? "text-red-700" : "")}>
                            {t.rank_change !== null ? `${t.rank_change > 0 ? "↑" : t.rank_change < 0 ? "↓" : ""} ${formatNum(Math.abs(t.rank_change))} (${pct(t.rank_change_pct)})` : "—"}
                          </Td>
                          <Td className="tabular-nums whitespace-nowrap">{formatINR(t.start_price)} → {formatINR(t.end_price)} <span className="text-xs text-muted">{pct(t.price_change_pct)}</span></Td>
                          <Td className="tabular-nums">{t.review_growth !== null ? `+${formatNum(t.review_growth)} (${pct(t.review_growth_pct)})` : "—"}</Td>
                          <Td><ScorePill score={p.opportunity_score} cls={p.score_class} /></Td>
                          <Td><CompetitionBadge level={p.competition_level} /></Td>
                        </tr>
                      ))}
                    </tbody>
                  </Table>
                )}
              </CardContent>
            </Card>
          )}
        </div>
      )}
    </>
  );
}
