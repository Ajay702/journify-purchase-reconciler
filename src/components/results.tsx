import { useState } from "react";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { cn, fmtInt, signedPct } from "@/lib/utils";
import type { MeanSd, Results as R } from "@/types";

const METHODS = ["engine", "exact_event_id", "exact_order_id", "customer_amount_24h"] as const;
const SHORT: Record<string, string> = {
  engine: "This engine",
  exact_event_id: "Exact event_id + name",
  exact_order_id: "Exact raw order id",
  customer_amount_24h: "Customer + amount + 24 h",
};
const NOTE: Record<string, string> = {
  engine: "Fellegi-Sunter, EM, constrained clustering",
  exact_event_id: "the platform rule; exact-ID dedup",
  exact_order_id: "how Google dedups transaction_id",
  customer_amount_24h: "a common hand-written rule",
};

const f1 = (x: number) => x.toFixed(4);

export function ResultsTable({ data, profile }: { data: R; profile: "default" | "stress" }) {
  const p = data.profiles[profile];
  const truth = p.seed1.destinations.truth.meta;
  return (
    <div className="overflow-hidden rounded-lg border border-line bg-white">
      <table className="w-full text-left text-[14px]">
        <thead>
          <tr className="border-b border-line bg-paper text-[11px] uppercase tracking-wide text-ink-faint">
            <th className="py-2.5 pl-4 font-medium">Method</th>
            <th className="py-2.5 pl-3 text-right font-medium">Purchases counted</th>
            <th className="py-2.5 pl-3 text-right font-medium">Count error</th>
            <th className="py-2.5 pl-3 text-right font-medium">Pairwise F1</th>
            <th className="py-2.5 pl-3 text-right font-medium">B-cubed F1</th>
            <th className="py-2.5 pl-3 pr-4 text-right font-medium">F1, repeat orders</th>
          </tr>
        </thead>
        <tbody>
          {METHODS.map((m) => {
            const a = p.aggregate[m];
            const ci = a.ci_seed1;
            const counted = truth * (1 + a.count_error.mean);
            return (
              <tr key={m} className={cn("border-b border-line last:border-0", m === "engine" && "bg-accent-soft/50")}>
                <td className="py-3 pl-4">
                  <div className={cn(m === "engine" && "font-medium")}>{SHORT[m]}</div>
                  <div className="text-[12.5px] text-ink-faint">{NOTE[m]}</div>
                </td>
                <td className="tabular py-3 pl-3 text-right">{fmtInt(counted)}</td>
                <td className="tabular py-3 pl-3 text-right">
                  <div className={cn(m === "engine" ? "text-accent font-medium" : "text-warn")}>{signedPct(a.count_error.mean, m === "engine" ? 2 : 0)}</div>
                  {ci && (
                    <div className="text-[12px] text-ink-faint">
                      {signedPct(ci.count_error[0], m === "engine" ? 2 : 0)} to {signedPct(ci.count_error[1], m === "engine" ? 2 : 0)}
                    </div>
                  )}
                </td>
                <td className="tabular py-3 pl-3 text-right">
                  <div>{f1(a.f1.mean)}</div>
                  {ci && <div className="text-[12px] text-ink-faint">{f1(ci.f1[0])} to {f1(ci.f1[1])}</div>}
                </td>
                <td className="tabular py-3 pl-3 text-right">{f1(a.bcubed_f1.mean)}</td>
                <td className="tabular py-3 pl-3 pr-4 text-right">{f1(a.hard_negative_f1.mean)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export function SweepChart({ data, profile }: { data: R; profile: "default" | "stress" }) {
  const pts = data.sweep[profile];
  const W = 714, H = 290, L = 56, Rm = 226, T = 16, B = 44;
  const get = (m: string, i: number) => (pts[i][m] as { count_error: MeanSd }).count_error.mean;
  const ymax = Math.max(...METHODS.flatMap((m) => pts.map((_, i) => get(m, i)))) * 1.08;
  const x = (c: number) => L + c * (W - L - Rm);
  const y = (v: number) => T + (1 - v / ymax) * (H - T - B);
  const ticks = [0, 0.5, 1, 1.5, 2].filter((t) => t <= ymax);
  const style: Record<string, { stroke: string; dash?: string; width: number }> = {
    engine: { stroke: "var(--color-accent)", width: 2.5 },
    exact_event_id: { stroke: "var(--color-ink)", width: 1.6 },
    exact_order_id: { stroke: "var(--color-ink-faint)", width: 1.6, dash: "6 4" },
    customer_amount_24h: { stroke: "var(--color-ink-faint)", width: 1.6, dash: "2 3" },
  };
  const labelY: Record<string, number> = {};
  const last = pts.length - 1;
  const order = [...METHODS].sort((a, b) => get(b, last) - get(a, last));
  let prev = -Infinity;
  for (const m of order) {
    const yy = Math.max(y(get(m, last)), prev + 18);
    labelY[m] = yy;
    prev = yy;
  }
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label="Over-count against event_id coverage">
      {ticks.map((t) => (
        <g key={t}>
          <line x1={L} x2={W - Rm} y1={y(t)} y2={y(t)} stroke="var(--color-line)" />
          <text x={L - 8} y={y(t) + 4} textAnchor="end" fontSize="12.5" fill="var(--color-ink-faint)">
            {t === 0 ? "0%" : `+${t * 100}%`}
          </text>
        </g>
      ))}
      {pts.map((p) => (
        p.coverage * 10 % 2 < 0.01 ? (
          <text key={p.coverage} x={x(p.coverage)} y={H - 22} textAnchor="middle" fontSize="12.5" fill="var(--color-ink-faint)">
            {Math.round(p.coverage * 100)}%
          </text>
        ) : null
      ))}
      <text x={(L + W - Rm) / 2} y={H - 3} textAnchor="middle" fontSize="12.5" fill="var(--color-ink-soft)">
        Share of pixel fires that carry the shared event_id
      </text>
      <line x1={x(0.65)} x2={x(0.65)} y1={T} y2={H - B} stroke="var(--color-line-strong)" strokeDasharray="3 3" />
      <text x={x(0.65) + 6} y={T + 10} fontSize="12" fill="var(--color-ink-faint)">65%</text>
      {METHODS.map((m) => {
        const s = style[m];
        const d = pts.map((_, i) => `${i ? "L" : "M"}${x(pts[i].coverage).toFixed(1)},${y(get(m, i)).toFixed(1)}`).join(" ");
        return (
          <g key={m}>
            <path d={d} fill="none" stroke={s.stroke} strokeWidth={s.width} strokeDasharray={s.dash} strokeLinejoin="round" />
            <text x={W - Rm + 10} y={labelY[m] + 4} fontSize="13" fill={m === "engine" ? "var(--color-accent)" : "var(--color-ink-soft)"} fontWeight={m === "engine" ? 600 : 400}>
              {SHORT[m]} {signedPct(get(m, last), m === "engine" ? 2 : 0)}
            </text>
          </g>
        );
      })}
    </svg>
  );
}

export function ResultsBlock({ data }: { data: R }) {
  const [profile, setProfile] = useState<"default" | "stress">("default");
  const p = data.profiles[profile];
  const d = p.seed1.destinations;
  return (
    <div>
      <div className="flex flex-wrap items-center justify-between gap-4">
        <Tabs value={profile} onValueChange={(v) => setProfile(v as "default" | "stress")}>
          <TabsList>
            <TabsTrigger value="default">Default fault profile</TabsTrigger>
            <TabsTrigger value="stress">Stress profile</TabsTrigger>
          </TabsList>
        </Tabs>
        <p className="max-w-[560px] text-right text-[13px] text-ink-faint">
          {profile === "default"
            ? "65% event_id coverage, 5% reloads, 12% BNPL, 60% of orders uploaded from the CRM."
            : "Sparse pixel identifiers, 50% cookie churn, 25% BNPL, CRM rows net of VAT (a fault the engine was never told about)."}
        </p>
      </div>
      <div className="mt-5">
        <ResultsTable data={data} profile={profile} />
      </div>
      <p className="mt-2 text-[12.5px] text-ink-faint">
        Mean of 3 seeds, {fmtInt(p.seed1.events)} events per seed. Ranges under a value are 95% intervals from a bootstrap over
        the {fmtInt(data.customers)} customers (seed 1). "Repeat orders": events of orders that share a customer and a day with
        another order, where merging deletes a real purchase.
      </p>
      <div className="mt-8 grid grid-cols-[1fr_290px] gap-8">
        <div>
          <p className="text-[15px] font-medium">Over-count as event_id coverage changes</p>
          <p className="mt-0.5 text-[13px] text-ink-faint">
            Purchases counted minus real purchases, mean of 3 seeds per point. Even at 100% the exact-ID rule over-counts: BNPL and
            CRM copies never carry the web event_id.
          </p>
          <div className="mt-3">
            <SweepChart data={data} profile={profile} />
          </div>
        </div>
        <div className="self-start rounded-lg border border-line bg-white p-4 text-[13.5px]">
          <p className="font-medium">Per platform, seed 1</p>
          <table className="mt-2 w-full">
            <thead>
              <tr className="text-[11px] uppercase tracking-wide text-ink-faint">
                <th className="py-1 text-left font-medium"></th>
                <th className="py-1 text-right font-medium">Real</th>
                <th className="py-1 text-right font-medium">Today</th>
                <th className="py-1 text-right font-medium">After</th>
              </tr>
            </thead>
            <tbody className="tabular">
              {(["meta", "tiktok", "google"] as const).map((k) => (
                <tr key={k} className="border-t border-line">
                  <td className="py-1.5">{{ meta: "Meta", tiktok: "TikTok", google: "Google" }[k]}</td>
                  <td className="py-1.5 text-right">{fmtInt(d.truth[k])}</td>
                  <td className="py-1.5 text-right text-warn">{fmtInt(d.native[k])}</td>
                  <td className="py-1.5 text-right text-accent">{fmtInt(d.engine[k])}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="mt-3 text-[12.5px] text-ink-faint">
            Today: every event forwarded, each platform applying its own dedup rule. TikTok gets pixel and server only; Google gets
            pixel, server and CRM.
          </p>
        </div>
      </div>
    </div>
  );
}
