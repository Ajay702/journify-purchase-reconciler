export type Dest = "meta" | "tiktok" | "google";
export type DestCounts = Record<Dest, number>;

export interface Explain {
  field: string;
  level: string;
  weight: number;
}

export interface PlanAction {
  uid: string;
  action: "send" | "suppress";
  reason: string;
}

export interface CaseEvent {
  uid: string;
  source: string;
  event_name: string;
  event_id: string | null;
  order_id: string | null;
  value: number;
  currency: string;
  time: string;
  ts: number;
  email: boolean;
  phone: boolean;
  fbp: boolean;
  truth: string;
  faults: string[];
}

export interface CasePair {
  a: string;
  b: string;
  sources: string[];
  explain: Explain[];
  weight: number;
  posterior: number;
  decision: string;
}

export interface CaseCluster {
  id: number;
  members: string[];
  confidence: number;
  canonical: {
    event_name: string;
    order_key: string | null;
    value_gbp: number | null;
    value_from: string | null;
    event_id: string;
    sources: string[];
    time: string;
  };
  plan: Partial<Record<Dest, PlanAction[]>>;
}

export interface Case {
  kind: string;
  title: string;
  note: string;
  events: CaseEvent[];
  pairs: CasePair[];
  clusters: CaseCluster[];
  threshold: number;
  true_orders: number;
  native: DestCounts;
  engine: DestCounts;
}

export interface MeanSd {
  mean: number;
  sd: number;
}

export interface MethodAgg {
  count_error: MeanSd;
  f1: MeanSd;
  precision: MeanSd;
  recall: MeanSd;
  bcubed_f1: MeanSd;
  hard_negative_f1: MeanSd;
  hard_negative_mixed: MeanSd;
  ci_seed1?: { f1: [number, number]; count_error: [number, number] };
}

export interface MissEvent {
  uid: string;
  source: string;
  event_name: string;
  event_id: string | null;
  order_id: string | null;
  value: number;
  currency: string;
  ts: number;
  truth: string;
  faults: string[];
  em: boolean;
  ph: boolean;
  fbp: boolean;
}

export interface Miss {
  events: MissEvent[];
  pair_weight: number;
  posterior?: number;
  explain: Explain[];
  status?: string;
}

export interface ProfileResult {
  aggregate: Record<string, MethodAgg>;
  coverage: Record<string, { events: number; with_event_id: number; shared_with_server: number; coverage: number }>;
  model: { lambda: number; iterations: number; fields: Record<string, Record<string, { m: number; u: number; weight: number }>> };
  misses: { false_merges: Miss[]; missed_merges: Miss[]; n_false_merges: number; n_missed_merges: number };
  seed1: {
    events: number;
    destinations: { engine: DestCounts; native: DestCounts; truth: DestCounts };
    review_queue: number;
    review_true_share: number | null;
    engine_stats: Record<string, number>;
    threshold: { threshold: number; exp_precision: number; exp_recall: number };
  };
}

export interface SweepPoint {
  coverage: number;
  [method: string]: number | { count_error: MeanSd; f1: MeanSd } | MeanSd;
}

export interface Results {
  generated_at: string;
  orders: number;
  refunds: number;
  customers: number;
  hard_negative_orders: number;
  labels: Record<string, string>;
  profiles: Record<"default" | "stress", ProfileResult>;
  sweep: Record<"default" | "stress", SweepPoint[]>;
}

export interface PgEvent {
  uid: string;
  label: string;
  source: string;
  event_id: string | null;
  order_id: string | null;
  value: number;
  time: string;
  dt: number;
  email: boolean;
  phone: boolean;
  fbp: boolean;
}

export interface PgCluster {
  members: string[];
  confidence: number;
  event_id: string;
  order_key: string | null;
  value_gbp: number | null;
  plan: Partial<Record<Dest, PlanAction[]>>;
  labels: string[];
}

export interface PgCombo {
  events: PgEvent[];
  native: DestCounts;
  engine: DestCounts;
  truth: number;
  clusters: PgCluster[];
  pairs: { a: string; b: string; explain: Explain[]; weight: number; posterior: number; decision: string }[];
  review: number;
}

export interface Playground {
  toggles: { key: string; label: string }[];
  threshold: number;
  presets: {
    order: { invoice: string; total: number; lines: number; customer: string; country: string; time: string };
    sibling: { invoice: string; total: number; lines: number; time: string };
    combos: Record<string, PgCombo>;
  }[];
}
