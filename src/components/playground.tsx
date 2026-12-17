import { useMemo, useState } from "react";
import { AnimatePresence, motion } from "motion/react";
import { Switch } from "@/components/ui/switch";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { PairWeights } from "@/components/events";
import { cn, gap, money, pct, SOURCE_LABEL } from "@/lib/utils";
import type { PgCombo, PgEvent, Playground as PG } from "@/types";
import data from "@/data/playground.json";

const pg = data as unknown as PG;

const DEFAULT_ON: Record<string, boolean> = {
  pixel_event_id: false,
  pixel_order_id: false,
  reload: true,
  bnpl: true,
  crm: true,
  sibling: true,
};

function Count({ label, value, truth, strong }: { label: string; value: number; truth: number; strong?: boolean }) {
  const over = value - truth;
  return (
    <div className="flex items-baseline justify-between">
      <span className={cn("text-[13.5px]", strong ? "text-ink" : "text-ink-soft")}>{label}</span>
      <span className="tabular text-[13.5px]">
        <span className={cn("font-mono", strong && "text-[20px] font-medium")}>{value}</span>
        <span className={cn("ml-2 inline-block w-[78px] text-right text-[12.5px]", over > 0 ? "text-warn" : "text-ink-faint")}>
          {over > 0 ? `${over} too many` : "correct"}
        </span>
      </span>
    </div>
  );
}

function EventLine({ e, dim, note, wrong }: { e: PgEvent; dim?: boolean; note?: string; wrong?: boolean }) {
  return (
    <motion.li
      layout
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0 }}
      transition={{ duration: 0.18 }}
      className={cn("grid grid-cols-[22px_112px_1fr_74px_62px] items-center gap-2 py-1.5 text-[13px]", dim && "text-ink-faint")}
    >
      <span className={cn("font-mono text-[12px]", wrong ? "font-medium text-warn" : "text-ink-faint")} title={wrong ? "This event belongs to the other order" : undefined}>
        {e.label}
      </span>
      <span className={cn("whitespace-nowrap", dim && "line-through decoration-line-strong")}>{SOURCE_LABEL[e.source]}</span>
      <span className={cn("truncate text-[12.5px]", note ? (note === "sent to Meta" ? "font-medium text-accent" : "") : "font-mono")} title={note}>
        {note ?? (e.event_id ? e.event_id : <span className="text-ink-faint">no event_id</span>)}
      </span>
      <span className="tabular text-right">{money(e.value)}</span>
      <span className="tabular text-right text-ink-faint">{e.dt === 0 ? "0 s" : `+${gap(e.dt)}`}</span>
    </motion.li>
  );
}

function shortReason(r: string) {
  if (r.startsWith("same-source")) return "reload, held back";
  if (r.startsWith("Meta never merges")) return "offline copy, held back";
  return "duplicate, held back";
}

export function Playground() {
  const [preset, setPreset] = useState(0);
  const [on, setOn] = useState<Record<string, boolean>>(DEFAULT_ON);
  const [pairIdx, setPairIdx] = useState(0);
  const p = pg.presets[preset];
  const key = pg.toggles.map((t) => (on[t.key] ? "1" : "0")).join("");
  const combo: PgCombo | undefined = p.combos[key];

  const byUid = useMemo(() => Object.fromEntries((combo?.events ?? []).map((e) => [e.uid, e])), [combo]);
  if (!combo) {
    return <p className="text-ink-soft">This combination was not precomputed. Run python3 -m reconcile.playground.</p>;
  }
  const pairs = combo.pairs.filter((x) => x.decision !== "same cluster").slice(0, 5);
  const wrongCount = combo.clusters.reduce((n, c) => {
    const owner = c.order_key === p.sibling.invoice ? "B" : "A";
    return n + c.members.filter((u) => byUid[u]?.label !== owner).length;
  }, 0);
  const pair = pairs[Math.min(pairIdx, pairs.length - 1)];

  return (
    <div>
      <div className="flex flex-wrap items-center justify-between gap-4">
        <Tabs value={String(preset)} onValueChange={(v) => { setPreset(Number(v)); setPairIdx(0); }}>
          <TabsList>
            {pg.presets.map((x, i) => (
              <TabsTrigger key={x.order.invoice} value={String(i)}>
                Orders {x.order.invoice} and {x.sibling.invoice}
              </TabsTrigger>
            ))}
          </TabsList>
        </Tabs>
        <p className="text-[13px] text-ink-faint">
          Customer {p.order.customer}, {p.order.time.slice(0, 10)}: {money(p.order.total)} then {money(p.sibling.total)}{" "}
          {gap(Date.parse(p.sibling.time) / 1000 - Date.parse(p.order.time) / 1000)} later
        </p>
      </div>

      {wrongCount > 0 && (
        <p className="mt-3 text-[13.5px] text-warn">
          {wrongCount === 1 ? "One copy is" : `${wrongCount} copies are`} attached to the wrong order (letter in red). With identical
          totals minutes apart and no id on the copy, nothing tells the two orders apart. The count is still right.
        </p>
      )}

      <div className="mt-5 grid grid-cols-3 gap-x-8 gap-y-3 rounded-lg border border-line bg-white px-5 py-4">
        {pg.toggles.map((t) => (
          <label key={t.key} className="flex cursor-pointer items-center gap-3 text-[13.5px]">
            <Switch checked={on[t.key]} onCheckedChange={(v) => { setOn({ ...on, [t.key]: v }); setPairIdx(0); }} />
            <span>{t.key === "sibling" ? `Same customer's next order (${p.sibling.invoice})` : t.label}</span>
          </label>
        ))}
      </div>

      <div className="mt-5 grid grid-cols-2 gap-5">
        <div className="rounded-lg border border-line bg-white p-5">
          <h3 className="text-[15px] font-medium">Before: forwarded as they arrive</h3>
          <p className="mt-0.5 text-[13px] text-ink-faint">Each platform merges only identical event_ids (Google: identical order ids).</p>
          <ul className="mt-3 divide-y divide-line border-y border-line">
            <AnimatePresence initial={false}>
              {combo.events.map((e) => <EventLine key={e.uid + key} e={e} />)}
            </AnimatePresence>
          </ul>
          <div className="mt-4 space-y-1.5">
            <Count label="Meta counts" value={combo.native.meta} truth={combo.truth} strong />
            <Count label="TikTok counts" value={combo.native.tiktok} truth={combo.truth} />
            <Count label="Google counts" value={combo.native.google} truth={combo.truth} />
          </div>
        </div>

        <div className="rounded-lg border border-accent/40 bg-white p-5">
          <h3 className="text-[15px] font-medium">After: reconciled in the Validate stage</h3>
          <p className="mt-0.5 text-[13px] text-ink-faint">One event per order per platform, stamped with one shared event_id.</p>
          <div className="mt-3 space-y-3">
            <AnimatePresence initial={false} mode="popLayout">
              {combo.clusters.map((c) => {
                const meta = Object.fromEntries((c.plan.meta ?? []).map((a) => [a.uid, a]));
                const owner = c.order_key === p.sibling.invoice ? "B" : "A";
                return (
                  <motion.div
                    key={c.members.join("-") + key}
                    layout
                    initial={{ opacity: 0 }}
                    animate={{ opacity: 1 }}
                    exit={{ opacity: 0 }}
                    transition={{ duration: 0.18 }}
                    className="rounded-md border border-line"
                  >
                    <div className="flex items-baseline justify-between border-b border-line bg-paper px-3 py-1.5 text-[12.5px]">
                      <span className="font-mono text-ink">{c.event_id}</span>
                      <span className="text-ink-soft">
                        order {c.order_key ?? "unknown"} · {c.value_gbp != null ? money(c.value_gbp) : ""} · confidence {pct(c.confidence, 0)}
                      </span>
                    </div>
                    <ul className="divide-y divide-line px-3">
                      {c.members.map((u) => {
                        const e = byUid[u];
                        const a = meta[u];
                        return (
                          <EventLine
                            key={u}
                            e={e}
                            dim={a?.action === "suppress"}
                            note={!a ? "not sent to Meta" : a.action === "send" ? "sent to Meta" : shortReason(a.reason)}
                            wrong={e.label !== owner}
                          />
                        );
                      })}
                    </ul>
                  </motion.div>
                );
              })}
            </AnimatePresence>
          </div>
          <div className="mt-4 space-y-1.5">
            <Count label="Meta counts" value={combo.engine.meta} truth={combo.truth} strong />
            <Count label="TikTok counts" value={combo.engine.tiktok} truth={combo.truth} />
            <Count label="Google counts" value={combo.engine.google} truth={combo.truth} />
          </div>
        </div>
      </div>

      {pair && (
        <div className="mt-5 grid grid-cols-[260px_1fr] gap-5">
          <div>
            <p className="text-[13.5px] font-medium">Why, pair by pair</p>
            <p className="mt-1 text-[13px] text-ink-faint">Field weights are log2(m/u), learned by EM on the full stream without labels.</p>
            <div className="mt-3 space-y-1">
              {pairs.map((x, i) => (
                <button
                  key={x.a + x.b}
                  onClick={() => setPairIdx(i)}
                  className={cn(
                    "flex w-full items-center justify-between rounded-md border px-3 py-1.5 text-left text-[13px] transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent",
                    i === pairIdx ? "border-accent bg-accent-soft" : "border-line bg-white hover:border-line-strong",
                  )}
                >
                  <span>
                    {byUid[x.a].label} {SOURCE_LABEL[byUid[x.a].source].split(" ")[1]} · {byUid[x.b].label} {SOURCE_LABEL[byUid[x.b].source].split(" ")[1]}
                  </span>
                  <span className="font-mono text-[12px] text-ink-soft">{x.weight > 0 ? "+" : ""}{x.weight.toFixed(1)}</span>
                </button>
              ))}
            </div>
          </div>
          <PairWeights
            explain={pair.explain}
            weight={pair.weight}
            posterior={pair.posterior}
            decision={pair.decision}
            title={`${byUid[pair.a].label} ${SOURCE_LABEL[byUid[pair.a].source]} vs ${byUid[pair.b].label} ${SOURCE_LABEL[byUid[pair.b].source]}`}
          />
        </div>
      )}
    </div>
  );
}
