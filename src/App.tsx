import { ArrowUpRight } from "lucide-react";
import { Section } from "@/components/section";
import { EventTable } from "@/components/events";
import { Cases, caseRows } from "@/components/cases";
import { Playground } from "@/components/playground";
import { ResultsBlock } from "@/components/results";
import { fmtInt, FIELD_LABEL, gap, LEVEL_LABEL, money, signedPct, SOURCE_LABEL, FAULT_LABEL } from "@/lib/utils";
import type { Case, Miss, Results } from "@/types";
import resultsJson from "@/data/results.json";
import examplesJson from "@/data/examples.json";

const results = resultsJson as unknown as Results;
const cases = examplesJson as unknown as Case[];

function Ext({ href, children }: { href: string; children: React.ReactNode }) {
  return (
    <a href={href} target="_blank" rel="noreferrer" className="text-accent underline decoration-accent/30 underline-offset-2 hover:decoration-accent">
      {children}
    </a>
  );
}

function Stat({ value, label, tone }: { value: string; label: string; tone?: "warn" | "accent" }) {
  const color = tone === "warn" ? "text-warn" : tone === "accent" ? "text-accent" : "text-ink";
  return (
    <div className="rounded-lg border border-line bg-white px-5 py-4">
      <div className={`tabular text-[30px] font-semibold leading-none tracking-[-0.01em] ${color}`}>{value}</div>
      <div className="mt-2 text-[13.5px] text-ink-soft">{label}</div>
    </div>
  );
}

function Hero() {
  const d = results.profiles.default.seed1.destinations;
  const over = d.native.meta / d.truth.meta - 1;
  const after = d.engine.meta / d.truth.meta - 1;
  return (
    <header className="mx-auto max-w-[1100px] px-8 pb-14 pt-10">
      <div className="flex items-center justify-between text-[13px] text-ink-faint">
        <span className="font-medium text-ink">Purchase reconciler</span>
        <span>Unofficial demo for Journify, built from public information</span>
      </div>
      <h1 className="mt-14 max-w-[860px] text-[40px] font-semibold leading-[1.12] tracking-[-0.02em]">
        Count each purchase once, even when the event_id is missing
      </h1>
      <p className="mt-5 max-w-[760px] text-[17px] leading-relaxed text-ink-soft">
        A reconciliation step for the Validate stage. It finds every copy of one order across the browser pixel, the store
        webhook, BNPL callbacks and CRM uploads, stamps one shared event_id on all of them, and tells each ad platform which
        copy to keep.
      </p>
      <div className="mt-10 grid grid-cols-3 gap-4">
        <Stat value={fmtInt(d.truth.meta)} label="real purchases (UCI Online Retail orders)" />
        <Stat value={fmtInt(d.native.meta)} label={`counted by Meta with exact event_id dedup (${signedPct(over, 0)})`} tone="warn" />
        <Stat value={fmtInt(d.engine.meta)} label={`counted after reconciliation (${signedPct(after, 2)})`} tone="accent" />
      </div>
      <p className="mt-3 text-[12.5px] text-ink-faint">
        Default fault profile: 65% of pixel fires carry the shared event_id. Seed 1 of 3. Data and method below.
      </p>
    </header>
  );
}

function Problem() {
  const hero = cases.find((c) => c.kind === "hero")!;
  return (
    <Section
      id="problem"
      title="The problem: one order reaches Meta five times"
      lead={
        <>
          Platforms merge two copies only when they share an exact event_id and event name, within 48 hours. Meta says offline
          events{" "}
          <Ext href="https://developers.facebook.com/documentation/ads-commerce/conversions-api/offline-events">
            "can be deduplicated against other offline events only"
          </Ext>
          . When the browser and the server generate ids independently,{" "}
          <Ext href="https://www.journify.io/resources/event-deduplication">"they will never match"</Ext>, and merchants end up
          asking{" "}
          <Ext href="https://community.shopify.com/t/meta-has-2-3x-times-purchases-shopify-data-in-meta-is-wrong-and-i-need-help-to-fix-it/404737">
            why Meta shows 2 to 3 times their Shopify purchases
          </Ext>
          .
        </>
      }
    >
      <p className="mb-3 text-[14px] text-ink-soft">
        Order <span className="font-mono text-ink">{hero.events[0].truth}</span> from the evaluation stream,{" "}
        {money(hero.clusters[0].canonical.value_gbp ?? 0)}. {hero.note}
      </p>
      <EventTable rows={caseRows(hero)} />
      <div className="mt-4 flex flex-wrap gap-x-10 gap-y-2 text-[14px]">
        <span>
          Real purchases <span className="ml-1 font-mono">{hero.true_orders}</span>
        </span>
        <span>
          Meta counts <span className="ml-1 font-mono text-warn">{hero.native.meta}</span>
        </span>
        <span>
          TikTok counts <span className="ml-1 font-mono text-warn">{hero.native.tiktok}</span>
        </span>
        <span>
          Google counts <span className="ml-1 font-mono text-warn">{hero.native.google}</span>
        </span>
        <span className="text-ink-faint">The bidding model learns from every one of them.</span>
      </div>
    </Section>
  );
}

function HowItWorks() {
  const m = results.profiles.default.model.fields;
  const st = results.profiles.default.seed1.engine_stats;
  const learned: [string, string][] = [
    ["order_id", "equal"],
    ["order_id", "near"],
    ["event_id", "disagree"],
    ["amount", "instalment"],
    ["amount", "close"],
    ["time", "offline:same_date"],
    ["time", "web:>48h"],
    ["email", "disagree"],
  ];
  const steps = [
    ["Canonicalise", "'#INV-536365', 'inv-536365' and '536365.0' become one order id. Amounts go to GBP; a BNPL first instalment is recognised as 1/3 or 1/4 of the order."],
    ["Block", `Pairs only within a shared key: event_id, hashed email, phone, _fbp, order id, or amount band within 30 min. ${Math.round(st.candidate_pairs / 1000)}k pairs instead of ${(st.all_pairs / 1e9).toFixed(1)} billion.`],
    ["Score", "Fellegi-Sunter comparison per field. EM learns how often each level occurs for copies vs different orders, with no labels."],
    ["Cluster", "Greedy merge by weight. A cluster holds at most one event per source, and no member may strongly contradict another."],
    ["Plan", "One canonical purchase, one deterministic event_id, and per platform: send one copy, suppress the rest."],
  ];
  return (
    <Section
      id="how"
      title="How it decides: learned field weights, one event per source"
      lead="Unsure pairs are neither merged nor dropped. They stay separate purchases and go to a review queue, because merging two real orders deletes a conversion, which hurts bidding more than a duplicate."
    >
      <ol className="grid grid-cols-5 gap-4">
        {steps.map(([t, d], i) => (
          <li key={t} className="rounded-lg border border-line bg-white p-4">
            <div className="text-[13px] text-ink-faint">Step {i + 1}</div>
            <div className="mt-0.5 font-medium">{t}</div>
            <p className="mt-2 text-[14px] leading-snug text-ink-soft">{d}</p>
          </li>
        ))}
      </ol>
      <div className="mt-8 grid grid-cols-[1fr_1fr] gap-8">
        <div>
          <p className="text-[15px] font-medium">What EM learned on the stream, without labels</p>
          <p className="mt-0.5 text-[13px] text-ink-faint">Weight = log2(m/u) in bits. Positive means "probably the same order".</p>
          <table className="mt-3 w-full text-[13.5px]">
            <tbody>
              {learned.map(([f, lv]) => {
                const x = m[f]?.[lv];
                if (!x) return null;
                return (
                  <tr key={f + lv} className="border-b border-line">
                    <td className="py-1.5 text-ink-soft">{FIELD_LABEL[f]}</td>
                    <td className="py-1.5">{LEVEL_LABEL[lv] ?? lv}</td>
                    <td className={`tabular py-1.5 text-right font-mono ${x.weight >= 0 ? "text-accent" : "text-warn"}`}>
                      {x.weight > 0 ? "+" : ""}
                      {x.weight.toFixed(1)}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <div className="text-[14px] text-ink-soft">
          <p className="text-[15px] font-medium text-ink">Why the source rule matters</p>
          <p className="mt-2">
            In the UCI data, {fmtInt(results.hard_negative_orders)} orders share a customer and a day with another order, often minutes apart with
            consecutive invoice numbers. EM learns that an order id one digit away is strong evidence of a <em>different</em>{" "}
            order ({m.order_id?.near?.weight.toFixed(1)} bits), not a typo.
          </p>
          <p className="mt-3">
            Two store webhooks are never merged, however alike. A pixel reload is collapsed only when it replays the same data
            layer: same amount within 10 minutes, the same event_id and order id presence, and a shared identifier.
          </p>
          <p className="mt-3">
            The accept threshold comes from the EM posteriors alone: the cut that maximises expected F0.5 with expected precision
            of at least 99.5% (P ≥ {results.profiles.default.seed1.threshold.threshold.toFixed(2)} here).
          </p>
        </div>
      </div>
    </Section>
  );
}

function MissCard({ m, kind }: { m: Miss; kind: "missed" | "false" }) {
  const t0 = Math.min(...m.events.map((e) => e.ts));
  const shown = m.explain.filter((e) => e.level !== "missing");
  return (
    <div className="rounded-lg border border-line bg-white p-4 text-[13.5px]">
      <p className="font-medium">{kind === "missed" ? `Order ${m.events[0].truth} left split in two` : `Orders ${[...new Set(m.events.map((e) => e.truth))].join(" and ")} merged`}</p>
      <ul className="mt-2 space-y-1">
        {m.events.map((e) => (
          <li key={e.uid} className="grid grid-cols-[110px_70px_1fr] gap-2">
            <span>{SOURCE_LABEL[e.source]}</span>
            <span className="tabular text-right">{money(e.value, e.currency)}</span>
            <span className="text-ink-faint">
              {e.ts - t0 > 0 ? `+${gap(e.ts - t0)} · ` : ""}
              {e.faults.map((f) => FAULT_LABEL[f] ?? f).join(", ") || "no fault"}
              {!e.em && !e.ph && !e.fbp ? ", no identifiers" : ""}
            </span>
          </li>
        ))}
      </ul>
      <p className="mt-2 border-t border-line pt-2 text-ink-soft">
        {kind === "false" ? "Wrong link" : "Closest pair"}: {shown.map((e) => `${FIELD_LABEL[e.field].toLowerCase()} ${LEVEL_LABEL[e.level] ?? e.level}`).join(", ")}{" "}
        ({m.pair_weight > 0 ? "+" : ""}{m.pair_weight.toFixed(1)} bits).{" "}
        {m.status === "never compared"
          ? "Never compared: no shared event_id, email, phone, cookie or order id, and more than 30 min apart."
          : m.status && m.status !== "merged"
            ? `Compared and kept apart (${m.status}).`
            : ""}
      </p>
    </div>
  );
}

function Misses() {
  const d = results.profiles.default;
  const s = results.profiles.stress;
  const rq = d.seed1.review_queue;
  const rqTrue = d.seed1.review_true_share ?? 0;
  return (
    <Section
      id="misses"
      title="Where it still gets it wrong"
      lead={
        <>
          Default profile, seed 1: {d.misses.n_false_merges} merges of two real orders and {d.misses.n_missed_merges} orders left
          split, out of {fmtInt(d.seed1.destinations.truth.meta)}. Stress profile: {s.misses.n_false_merges} and{" "}
          {fmtInt(s.misses.n_missed_merges)}. {fmtInt(rq)} pairs went to review; {(rqTrue * 100).toFixed(0)}% of them were in fact
          the same order, so keeping them apart was mostly right.
        </>
      }
    >
      <div className="grid grid-cols-3 gap-4">
        {d.misses.missed_merges.slice(0, 2).map((m, i) => <MissCard key={i} m={m} kind="missed" />)}
        {(s.misses.false_merges[0] ? [s.misses.false_merges[0]] : []).map((m, i) => <MissCard key={`f${i}`} m={m} kind="false" />)}
      </div>
      <div className="mt-8 grid grid-cols-2 gap-8 text-[14px] text-ink-soft">
        <div>
          <p className="text-[15px] font-medium text-ink">Typical failure</p>
          <p className="mt-2">
            The store webhook never arrived, so the only copies are a pixel fire with no id or email and a CRM row days later
            with no email or phone. Nothing but an amount links them, and basket values repeat (57 orders total exactly
            £15.00), so the engine does not compare them at all. They stay as two purchases and over-count slightly.
          </p>
        </div>
        <div>
          <p className="text-[15px] font-medium text-ink">Limits of this demo</p>
          <ul className="mt-2 list-disc space-y-1 pl-5">
            <li>Faults are generated from a documented profile; real traffic will have others. The stress profile adds one the engine never saw (CRM values net of VAT).</li>
            <li>Batch over the whole year. In production it would run on a rolling 9-day window, with weights refit daily.</li>
            <li>Assumes the pixel is routed through the pipeline, so a copy can be stamped or held back. A natively fired pixel without an id can only be matched, not suppressed.</li>
          </ul>
        </div>
      </div>
    </Section>
  );
}

export default function App() {
  return (
    <div className="min-h-screen">
      <Hero />
      <Problem />
      <Section
        id="playground"
        title="The fix, on two real repeat orders: toggle what goes wrong"
        lead="Real UCI orders from one customer, minutes apart, with near-identical totals. Each switch changes the event stream; the result on the right is the engine's actual output for that stream."
      >
        <Playground />
      </Section>
      <HowItWorks />
      <Section
        id="cases"
        title="Decisions from the evaluation run, field by field"
        lead="Picked by rule from the seed-1 stream, not by hand. Select a pair to see the weight each field contributed."
      >
        <Cases cases={cases} />
      </Section>
      <Section
        id="results"
        title={`The result on ${fmtInt(results.orders)} real orders: from ${signedPct(results.profiles.default.aggregate.exact_event_id.count_error.mean, 0)} to ${signedPct(results.profiles.default.aggregate.engine.count_error.mean, 2)} over-count`}
        lead="Baselines are the platform's exact event_id rule, exact raw order id, and a customer + amount + 24 h rule. Metrics compare each method's clusters with the generator's hidden labels. The target was under 2% count error and F1 above 0.97 at 65% coverage."
      >
        <ResultsBlock data={results} />
      </Section>
      <Misses />
      <footer className="border-t border-line py-10">
        <div className="mx-auto max-w-[1100px] px-8 text-[13px] text-ink-faint">
          <p>
            Data: <Ext href="https://archive.ics.uci.edu/dataset/352/online+retail">UCI Online Retail</Ext> (Daqing Chen, 2015), CC BY
            4.0. Real UK e-commerce invoices from 2010 to 2011 with anonymised customer numbers; the multi-source event streams and
            their faults are generated from them. Unofficial demo, not affiliated with Journify. No private data.{" "}
            <span className="inline-flex items-center gap-0.5">
              Meta dedup rules:{" "}
              <Ext href="https://developers.facebook.com/docs/marketing-api/conversions-api/deduplicate-pixel-and-server-events">docs</Ext>
              <ArrowUpRight className="h-3 w-3" />
            </span>
          </p>
        </div>
      </footer>
    </div>
  );
}
