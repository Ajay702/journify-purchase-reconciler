# Purchase reconciler

Counts each purchase once when the same order arrives from the browser pixel, the store webhook, a BNPL callback and a CRM upload, even when the event_id is missing or inconsistent. Unofficial demo for [Journify](https://journify.io), built only from public information. Not affiliated with Journify.

## The problem

Ad platforms merge two copies of a purchase only when they carry an identical `event_id` and event name ([Meta](https://developers.facebook.com/docs/marketing-api/conversions-api/deduplicate-pixel-and-server-events)), and Meta says offline events ["can be deduplicated against other offline events only"](https://developers.facebook.com/documentation/ads-commerce/conversions-api/offline-events). Journify's own guide says that if the browser and server generate ids independently, ["they will never match"](https://www.journify.io/resources/event-deduplication). Merchants see the result: ["Meta has 2-3x times purchases"](https://community.shopify.com/t/meta-has-2-3x-times-purchases-shopify-data-in-meta-is-wrong-and-i-need-help-to-fix-it/404737). Exact-id dedup can't fix pixel fires without an id, BNPL callbacks that report one instalment, or CRM rows with reformatted order ids.

## What the demo shows

`npm install && npm run dev`, then open the printed URL. One page: a real order that reaches Meta five times, a playground on two real same-customer repeat orders (toggle the faults, see before and after per platform, field-by-field match weights), decisions from the evaluation run, the measured result and the misses. Everything is precomputed by the Python engine and committed, so it runs offline with no keys.

## Measured result

18,532 real orders from UCI Online Retail turned into 52,688 events per seed (3 seeds). 95% intervals: bootstrap over 4,371 customers.

| | Count error | Pairwise F1 | F1 on same-day repeat orders |
|---|---|---|---|
| This engine, default profile | **+0.03%** (+0.01 to +0.06) | **0.9999** | 0.9999 |
| Exact event_id + name (platform rule) | +104% | 0.418 | 0.424 |
| Exact raw order id | +89% | 0.493 | 0.498 |
| Same customer + amount + 24 h | +82% | 0.578 | 0.554 |
| This engine, stress profile | +1.65% (+1.53 to +1.93) | 0.9953 | 0.9937 |
| Exact event_id + name, stress | +137% | 0.347 | 0.357 |

Target was under 2% error and F1 above 0.97 at 65% event_id coverage. The engine's error is flat from 0% to 100% coverage; the exact-id rule still over-counts by 71% at 100%, because BNPL and CRM copies never carry the web id. Misses (default, seed 1): 0 false merges, 6 orders left split. Stress: 11 and 319, mostly orders whose webhook never arrived, leaving an anonymous pixel fire and an identifier-less CRM row. `results/eval.json` has everything, including the misses.

## How it works (`reconcile/`, Python 3 stdlib only)

1. `canon.py` normalises order ids (`#INV-536365`, `536365.0`, `Order 536365` -> `536365`), converts display currencies, and compares amounts as exact / within rounding / a 1/3 or 1/4 BNPL instalment / different.
2. `blocking.py` makes candidate pairs only inside a shared key (event_id, hashed email or phone, `_fbp`, canonical order id within 9-30 days, or log-amount band within 30 min): 99k pairs instead of 1.4 billion.
3. `fellegi_sunter.py` learns m/u probabilities per field level by EM with no labels, scores pairs in bits, and picks the threshold from the posteriors alone (max expected F0.5, expected precision >= 99.5%).
4. `cluster.py` collapses page reloads and webhook retries, then merges greedily by weight with two hard rules: at most one event per source per order, and no member may strongly contradict another. A one-to-one pass then accepts clear mutual best matches.
5. `plan.py` emits a canonical purchase, a deterministic shared event_id, and per platform which copy to send and which to suppress (offline copies are held back from Meta when a web copy exists). Unsure pairs go to a review queue instead of being merged or dropped.

`generate.py` turns invoices into a seeded multi-source stream from `profiles/default.yaml` (hidden truth labels the engine never sees); `evaluate.py` runs baselines, metrics, the bootstrap and the coverage sweep; `playground.py` precomputes every toggle combination for the page.

## Run and check

```bash
npm install && npm run dev                          # the page
python3 -m unittest discover -s tests -t .          # 18 unit tests
npm run check                                       # tests + quick eval (asserts targets, ~3 s) + UI build
npm run eval                                        # full eval: 3 seeds x 2 profiles + sweep, ~6 min
python3 -m reconcile run events.jsonl               # reconcile your own JSONL stream
```

## How it would plug into Journify

It sits in Validate, before Activate. Each incoming conversion is scored against the last 9 days of events from the same shop; the shared event_id is stamped on every copy, and Activate sends one per destination. Weights refit daily per shop, the review queue and per-source event_id coverage go to the monitoring dashboard.

## Limits

- Faults are synthetic, generated from a documented profile on real orders. Real traffic will have faults this profile lacks; the stress profile includes one the engine was never told about (CRM values net of VAT).
- Runs as a batch over a year of data, not as a stream. Assumes the pixel is routed through the pipeline; a natively fired pixel without an id can be matched but not held back.
- Destination rules are modelled from public docs; which sources go to TikTok and Google is an assumption (see `plan.py`).

## Data

[Online Retail](https://archive.ics.uci.edu/dataset/352/online+retail), Daqing Chen, UCI Machine Learning Repository, 2015, CC BY 4.0. Derived invoices in `data/invoices.csv`; changes listed in `data/ATTRIBUTION.md`. No names, emails or phones: customer numbers are anonymised in the source, and the hashed identifiers are derived placeholders. MIT licence for the code.
