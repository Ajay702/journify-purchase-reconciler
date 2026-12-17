import { cn, FAULT_LABEL, FIELD_LABEL, gap, LEVEL_LABEL, money, pct, SOURCE_LABEL } from "@/lib/utils";
import type { Explain, PlanAction } from "@/types";

export interface Row {
  uid: string;
  source: string;
  event_id: string | null;
  order_id: string | null;
  value: number;
  currency?: string;
  dt: number;
  email: boolean;
  phone: boolean;
  fbp: boolean;
  faults?: string[];
  tag?: string;
}

function Ids({ r }: { r: Row }) {
  const item = (on: boolean, label: string) => (
    <span className={on ? "text-ink-soft" : "text-line-strong line-through decoration-line-strong"}>{label}</span>
  );
  return (
    <span className="inline-flex gap-2 font-mono text-[12px]">
      {item(r.email, "email")}
      {item(r.phone, "phone")}
      {item(r.fbp, "_fbp")}
    </span>
  );
}

export function EventTable({ rows, actions, showTag }: {
  rows: Row[];
  actions?: Record<string, PlanAction>;
  showTag?: boolean;
}) {
  return (
    <div className="overflow-hidden rounded-lg border border-line bg-white">
      <table className="w-full text-left text-[13.5px]">
        <thead>
          <tr className="border-b border-line bg-paper text-[11px] uppercase tracking-wide text-ink-faint">
            {showTag && <th className="py-2 pl-4 font-medium">Order</th>}
            <th className={cn("py-2 font-medium", showTag ? "pl-3" : "pl-4")}>Source</th>
            <th className="py-2 pl-3 font-medium">event_id</th>
            <th className="py-2 pl-3 font-medium">Order id</th>
            <th className="py-2 pl-3 text-right font-medium">Value</th>
            <th className="py-2 pl-4 font-medium">Time</th>
            <th className="py-2 pl-3 font-medium">Identifiers</th>
            <th className="py-2 pl-3 pr-4 font-medium">{actions ? "Sent to Meta" : "What went wrong"}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => {
            const act = actions?.[r.uid];
            const suppressed = act?.action === "suppress";
            return (
              <tr key={r.uid} className="border-b border-line last:border-0">
                {showTag && <td className="py-2 pl-4 font-mono text-[12.5px] text-ink-soft">{r.tag}</td>}
                <td className={cn("py-2 whitespace-nowrap", showTag ? "pl-3" : "pl-4")}>{SOURCE_LABEL[r.source]}</td>
                <td className="py-2 pl-3 font-mono text-[12.5px]">
                  {r.event_id ?? <span className="text-ink-faint">none</span>}
                </td>
                <td className="py-2 pl-3 font-mono text-[12.5px]">
                  {r.order_id ?? <span className="text-ink-faint">none</span>}
                </td>
                <td className="tabular py-2 pl-3 text-right whitespace-nowrap">{money(r.value, r.currency)}</td>
                <td className="tabular py-2 pl-4 whitespace-nowrap text-ink-soft">{r.dt === 0 ? "first" : `+${gap(r.dt)}`}</td>
                <td className="py-2 pl-3">
                  <Ids r={r} />
                </td>
                <td className="py-2 pl-3 pr-4 text-[13px]">
                  {act ? (
                    <span className={suppressed ? "text-ink-faint" : "font-medium text-accent"} title={act.reason}>
                      {suppressed ? `Suppress: ${act.reason}` : "Send, shared event_id"}
                    </span>
                  ) : r.faults && r.faults.length ? (
                    <span className="text-ink-soft">{r.faults.map((f) => FAULT_LABEL[f] ?? f).join(", ")}</span>
                  ) : (
                    <span className="text-ink-faint">nothing</span>
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export function PairWeights({ explain, weight, posterior, decision, title }: {
  explain: Explain[];
  weight: number;
  posterior: number;
  decision: string;
  title?: string;
}) {
  const max = 16;
  return (
    <div className="rounded-lg border border-line bg-white p-4">
      {title && <p className="mb-3 text-[13.5px] font-medium">{title}</p>}
      <div className="space-y-1.5">
        {explain.map((e) => {
          const w = Math.max(-max, Math.min(max, e.weight));
          const width = `${(Math.abs(w) / max) * 50}%`;
          const missing = e.level === "missing";
          return (
            <div key={e.field} className="grid grid-cols-[118px_1fr_150px_52px] items-center gap-3 text-[13px]">
              <span className="text-ink-soft">{FIELD_LABEL[e.field] ?? e.field}</span>
              <div className="relative h-3">
                <div className="absolute inset-y-0 left-1/2 w-px bg-line-strong" />
                {!missing && (
                  <div
                    className={cn("absolute inset-y-0.5 rounded-sm", w >= 0 ? "left-1/2 bg-accent" : "right-1/2 bg-warn/70")}
                    style={{ width }}
                  />
                )}
              </div>
              <span className={cn("truncate", missing ? "text-ink-faint" : "text-ink")}>{LEVEL_LABEL[e.level] ?? e.level}</span>
              <span className={cn("tabular text-right font-mono text-[12.5px]", missing ? "text-ink-faint" : "")}>
                {missing ? "0" : `${e.weight > 0 ? "+" : ""}${e.weight.toFixed(1)}`}
              </span>
            </div>
          );
        })}
      </div>
      <div className="mt-3 flex items-center justify-between border-t border-line pt-3 text-[13px]">
        <span className="text-ink-soft">
          Total <span className="font-mono text-ink">{weight > 0 ? "+" : ""}{weight.toFixed(1)}</span> bits · P(same order){" "}
          <span className="font-mono text-ink">{pct(posterior, posterior > 0.999 || posterior < 0.001 ? 1 : 1)}</span>
        </span>
        <span className={cn("font-medium", decision.startsWith("merged") || decision === "same cluster" ? "text-accent" : decision === "review" ? "text-warn" : "text-ink")}>
          {decisionLabel(decision)}
        </span>
      </div>
    </div>
  );
}

export function decisionLabel(d: string) {
  if (d === "merged") return "Merged";
  if (d === "merged (one-to-one)") return "Merged (one-to-one)";
  if (d.startsWith("same cluster")) return "Same order (via another pair)";
  if (d === "review") return "Kept apart, sent to review";
  return "Kept apart";
}
