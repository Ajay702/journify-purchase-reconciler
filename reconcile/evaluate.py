"""Evaluation: engine vs baselines on UCI-derived event streams.

  python3 -m reconcile.evaluate --quick     one seed, default profile, asserts the targets (check_cmd)
  python3 -m reconcile.evaluate             full run: 3 seeds x 2 profiles, bootstrap CIs, coverage
                                            sweep 0-100%, misses; writes results/eval.json

The engine never sees truth labels. Labels are only joined back here, by event uid.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

from . import baselines, engine, generate, metrics, profile

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"
PROFILES = {"default": ROOT / "profiles" / "default.yaml", "stress": ROOT / "profiles" / "stress.yaml"}
METHODS = ["engine", "exact_event_id", "exact_order_id", "customer_amount_24h"]
LABELS = {"engine": "This engine (Fellegi-Sunter + EM)", **{k: v[0] for k, v in baselines.BASELINES.items()}}


def run_once(invoices, prof, seed, boot=0, keep=False):
    events = generate.generate(invoices, prof, seed)
    order_ts = {i["invoice"]: i["ts"] for i in invoices}
    public = [generate.public_view(e) for e in events]
    out = {"seed": seed, "events": len(events), "methods": {}}
    res = engine.reconcile(public)
    out["engine_stats"] = res["stats"]
    out["threshold"] = res["threshold"]
    out["review_queue"] = len(res["review"])
    out["review_true_share"] = (sum(1 for s in res["review"] if events[s["a"]]["truth"] == events[s["b"]]["truth"])
                                / len(res["review"])) if res["review"] else None
    out["destinations"] = {"engine": res["counts"]["engine"], "native": res["counts"]["native"],
                           "truth": truth_per_destination(events)}
    labels = {"engine": res["labels"]}
    for key, (_, fn) in baselines.BASELINES.items():
        labels[key] = fn(public)
    for m in METHODS:
        out["methods"][m] = metrics.evaluate(events, labels[m], order_ts, boot=boot if m == "engine" or boot else 0,
                                             seed=seed)
    if keep:
        out["_events"], out["_res"], out["_labels"] = events, res, labels
    return out


def truth_per_destination(events):
    from .plan import DEST_SOURCES
    out = {}
    for dest, srcs in DEST_SOURCES.items():
        out[dest] = len({e["truth"] for e in events if e["event_name"] == "Purchase" and e["source"] in srcs})
    return out


def mean_sd(xs):
    return {"mean": statistics.fmean(xs), "sd": statistics.stdev(xs) if len(xs) > 1 else 0.0}


def aggregate(runs):
    agg = {}
    for m in METHODS:
        agg[m] = {k: mean_sd([r["methods"][m][k] for r in runs]) for k in ("count_error", "f1", "precision", "recall")}
        agg[m]["bcubed_f1"] = mean_sd([r["methods"][m]["bcubed"]["f1"] for r in runs])
        agg[m]["hard_negative_f1"] = mean_sd([r["methods"][m]["hard_negative"]["f1"] for r in runs])
        agg[m]["hard_negative_mixed"] = mean_sd([r["methods"][m]["hard_negative"]["clusters_mixing_orders"] for r in runs])
        if "ci" in runs[0]["methods"][m]:
            agg[m]["ci_seed%d" % runs[0]["seed"]] = runs[0]["methods"][m]["ci"]
    return agg


def misses(events, res, limit=12):
    """Explain the engine's mistakes: false merges and missed merges, with the deciding pair."""
    labels = res["labels"]
    recs = res["recs"]
    from collections import defaultdict
    by_truth = defaultdict(list)
    by_cluster = defaultdict(list)
    for i, e in enumerate(events):
        by_truth[e["truth"]].append(i)
        by_cluster[labels[i]].append(i)
    model = res["model"]
    from .compare import compare
    compared = {(s["a"], s["b"]) for s in res["scored"]}
    review = {(s["a"], s["b"]): s["why"] for s in res["review"]}

    def status(a, b):
        a, b = min(a, b), max(a, b)
        if recs[a]["source"] == recs[b]["source"]:
            return "same source"
        if (a, b) not in compared:
            return "never compared"
        return review.get((a, b), "compared, below the review floor")
    out = {"false_merges": [], "missed_merges": []}
    for lab, idx in by_cluster.items():
        truths = {events[i]["truth"] for i in idx}
        if len(truths) > 1:
            a, b = max(((x, y) for x in idx for y in idx if events[x]["truth"] != events[y]["truth"] and x < y),
                       key=lambda p: model.weight(compare(recs[p[0]], recs[p[1]])))
            v = compare(recs[a], recs[b])
            out["false_merges"].append({"events": [_ev(events[i]) for i in idx], "pair_weight": round(model.weight(v), 2),
                                        "posterior": round(model.posterior(v), 4), "explain": model.explain(v),
                                        "status": "merged"})
    for t, idx in by_truth.items():
        labs = {labels[i] for i in idx}
        if len(labs) > 1:
            # The strongest pair that still ended up split: the closest call.
            a, b = max(((x, y) for x in idx for y in idx if labels[x] != labels[y] and x < y),
                       key=lambda p: model.weight(compare(recs[p[0]], recs[p[1]])))
            v = compare(recs[a], recs[b])
            out["missed_merges"].append({"events": [_ev(events[i]) for i in idx], "pair_weight": round(model.weight(v), 2),
                                         "posterior": round(model.posterior(v), 4), "explain": model.explain(v),
                                         "status": status(a, b)})
    out["n_false_merges"] = len(out["false_merges"])
    out["n_missed_merges"] = len(out["missed_merges"])
    out["false_merges"] = out["false_merges"][:limit]
    out["missed_merges"] = out["missed_merges"][:limit]
    return out


def _ev(e):
    return {k: e[k] for k in ("uid", "source", "event_name", "event_id", "order_id", "value", "currency", "ts",
                              "truth", "faults")} | {"em": bool(e["em"]), "ph": bool(e["ph"]), "fbp": bool(e["fbp"])}


def quick(limit):
    invoices = generate.load_invoices(limit=limit)
    prof = profile.load(PROFILES["default"])
    t0 = time.perf_counter()
    r = run_once(invoices, prof, seed=1)
    secs = time.perf_counter() - t0
    e, base = r["methods"]["engine"], r["methods"]["exact_event_id"]
    print(f"{r['events']} events, {e['true_purchases']} true purchases, {secs:.1f}s")
    for m in METHODS:
        x = r["methods"][m]
        print(f"  {m:22s} count error {x['count_error']:+.2%}  pairwise F1 {x['f1']:.4f}  "
              f"B3 F1 {x['bcubed']['f1']:.4f}  hard-neg F1 {x['hard_negative']['f1']:.4f}")
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "quick.json").write_text(json.dumps(r, indent=1, default=float))
    ok = abs(e["count_error"]) < 0.02 and e["f1"] > 0.97 and abs(base["count_error"]) > 0.10
    print("targets met" if ok else "TARGETS MISSED")
    return 0 if ok else 1


def full():
    invoices = generate.load_invoices()
    out = {"generated_at": time.strftime("%Y-%m-%d"), "orders": sum(i["kind"] == "order" for i in invoices),
           "refunds": sum(i["kind"] == "refund" for i in invoices),
           "customers": len({i["customer"] for i in invoices}), "labels": LABELS, "profiles": {}}
    seeds = [1, 2, 3]
    keep = {}
    RESULTS.mkdir(exist_ok=True)
    for name, path in PROFILES.items():
        prof = profile.load(path)
        runs = []
        for s in seeds:
            print(f"[{name}] seed {s}", flush=True)
            r = run_once(invoices, prof, s, boot=500 if s == 1 else 0, keep=(s == 1))
            if s == 1:
                keep[name] = (r.pop("_events"), r.pop("_res"), r.pop("_labels"))
            runs.append(r)
        events, res, _ = keep[name]
        (RESULTS / f"model_{name}.json").write_text(json.dumps(
            {"model": res["model"].to_dict(), "threshold": res["threshold"]["threshold"]}, indent=1))
        out["profiles"][name] = {
            "profile": prof, "runs": runs, "aggregate": aggregate(runs),
            "coverage": engine.event_id_coverage(events),
            "model": res["model"].to_dict(), "misses": misses(events, res),
        }
    # Coverage sweep
    sweep = {}
    for name, path in PROFILES.items():
        sweep[name] = []
        for cov in [i / 10 for i in range(11)]:
            prof = profile.load(path, pixel__event_id_coverage=cov)
            rs = [run_once(invoices, prof, s) for s in seeds]
            point = {"coverage": cov}
            for m in METHODS:
                point[m] = {"count_error": mean_sd([r["methods"][m]["count_error"] for r in rs]),
                            "f1": mean_sd([r["methods"][m]["f1"] for r in rs])}
            point["meta_native"] = mean_sd([(r["destinations"]["native"]["meta"] - r["destinations"]["truth"]["meta"])
                                            / r["destinations"]["truth"]["meta"] for r in rs])
            sweep[name].append(point)
            print(f"[sweep {name}] coverage {cov:.1f}: engine {point['engine']['count_error']['mean']:+.3%} "
                  f"exact-id {point['exact_event_id']['count_error']['mean']:+.1%}", flush=True)
    out["sweep"] = sweep
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "eval.json").write_text(json.dumps(out, indent=1, default=float))
    from . import export
    export.write_ui_data(out, keep["default"], keep["stress"])
    from . import playground
    playground.main()
    print("wrote results/eval.json and src/data/*.json")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--limit", type=int, default=20000, help="orders for --quick")
    a = ap.parse_args(argv)
    return quick(a.limit) if a.quick else full()


if __name__ == "__main__":
    sys.exit(main())
