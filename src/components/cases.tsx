import { useState } from "react";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { EventTable, PairWeights, type Row } from "@/components/events";
import { SOURCE_LABEL } from "@/lib/utils";
import type { Case } from "@/types";

export function caseRows(c: Case): Row[] {
  const t0 = Math.min(...c.events.map((e) => e.ts));
  const orders = [...new Set(c.events.map((e) => e.truth))];
  return c.events.map((e) => ({
    ...e,
    dt: e.ts - t0,
    tag: orders.length > 1 ? e.truth : undefined,
  }));
}

function CaseView({ c }: { c: Case }) {
  const [pi, setPi] = useState(0);
  const byUid = Object.fromEntries(c.events.map((e) => [e.uid, e]));
  const pairs = c.pairs.filter((p) => !p.decision.startsWith("same cluster")).slice(0, 4);
  const pair = pairs[Math.min(pi, pairs.length - 1)];
  const multi = new Set(c.events.map((e) => e.truth)).size > 1;
  return (
    <div>
      <p className="text-[15px] font-medium">{c.title}</p>
      <p className="mt-1 max-w-[820px] text-[14px] text-ink-soft">{c.note}</p>
      <div className="mt-4">
        <EventTable rows={caseRows(c)} showTag={multi} />
      </div>
      <div className="mt-4 grid grid-cols-[260px_1fr] gap-5">
        <div className="space-y-3 text-[13.5px]">
          <div className="rounded-lg border border-line bg-white p-4">
            <div className="flex justify-between"><span className="text-ink-soft">Real purchases</span><span className="font-mono">{c.true_orders}</span></div>
            <div className="mt-1 flex justify-between"><span className="text-ink-soft">Meta counts today</span><span className="font-mono text-warn">{c.native.meta}</span></div>
            <div className="mt-1 flex justify-between"><span className="text-ink-soft">Meta counts after</span><span className="font-mono text-accent">{c.engine.meta}</span></div>
          </div>
          <div className="space-y-1">
            {pairs.map((p, i) => (
              <button
                key={p.a + p.b}
                onClick={() => setPi(i)}
                className={
                  "flex w-full items-center justify-between rounded-md border px-3 py-1.5 text-left text-[13px] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent " +
                  (i === pi ? "border-accent bg-accent-soft" : "border-line bg-white hover:border-line-strong")
                }
              >
                <span>
                  {SOURCE_LABEL[byUid[p.a].source].split(" ")[1]}
                  {multi ? ` ${byUid[p.a].truth.slice(-2)}` : ""} · {SOURCE_LABEL[byUid[p.b].source].split(" ")[1]}
                  {multi ? ` ${byUid[p.b].truth.slice(-2)}` : ""}
                </span>
                <span className="font-mono text-[12px] text-ink-soft">{p.weight > 0 ? "+" : ""}{p.weight.toFixed(1)}</span>
              </button>
            ))}
          </div>
        </div>
        {pair && (
          <PairWeights
            explain={pair.explain}
            weight={pair.weight}
            posterior={pair.posterior}
            decision={pair.decision}
            title={`${SOURCE_LABEL[byUid[pair.a].source]} (${byUid[pair.a].truth}) vs ${SOURCE_LABEL[byUid[pair.b].source]} (${byUid[pair.b].truth})`}
          />
        )}
      </div>
    </div>
  );
}

const TAB: Record<string, string> = {
  pixel: "Pixel without event_id",
  bnpl: "BNPL instalment",
  crm: "CRM days later",
  repeat: "Two real orders",
  review: "Sent to review",
};

export function Cases({ cases }: { cases: Case[] }) {
  const list = cases.filter((c) => c.kind !== "hero");
  return (
    <Tabs defaultValue={list[0]?.kind}>
      <TabsList>
        {list.map((c) => (
          <TabsTrigger key={c.kind} value={c.kind}>{TAB[c.kind] ?? c.title}</TabsTrigger>
        ))}
      </TabsList>
      {list.map((c) => (
        <TabsContent key={c.kind} value={c.kind} className="mt-5 focus-visible:outline-none">
          <CaseView c={c} />
        </TabsContent>
      ))}
    </Tabs>
  );
}
