"""Write the data the web page reads: src/data/results.json and src/data/examples.json.

Examples are real orders from the seed-1 default run, picked by rule (not by hand), with every
event they produced, the pair decisions the engine made, and its output per destination.
"""

from __future__ import annotations

import datetime as dt
import json
from collections import defaultdict
from pathlib import Path

from .compare import compare
from .plan import native_counts

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "src" / "data"


def _t(ts: int) -> str:
    return dt.datetime.fromtimestamp(ts, dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _event_row(e: dict) -> dict:
    return {"uid": e["uid"], "source": e["source"], "event_name": e["event_name"], "event_id": e["event_id"],
            "order_id": e["order_id"], "value": e["value"], "currency": e["currency"], "time": _t(e["ts"]),
            "ts": e["ts"], "email": bool(e["em"]), "phone": bool(e["ph"]), "fbp": bool(e["fbp"]),
            "truth": e["truth"], "faults": e["faults"]}


def _case(events, res, idx: list[int], kind: str, title: str, note: str) -> dict:
    recs, model, labels = res["recs"], res["model"], res["labels"]
    thr = res["threshold"]["threshold"]
    idx = sorted(set(idx), key=lambda i: (events[i]["ts"], i))
    edge_keys = {(s["a"], s["b"]) for s in res["edges"]}
    o2o = {(s["a"], s["b"]) for s in res["edges"] if s.get("one_to_one")}
    review = {(s["a"], s["b"]): s for s in res["review"]}
    pairs = []
    for x in range(len(idx)):
        for y in range(x + 1, len(idx)):
            a, b = sorted((idx[x], idx[y]))
            ea, eb = recs[a], recs[b]
            if ea["source"] == eb["source"]:
                continue
            v = compare(ea, eb)
            p = model.posterior(v)
            if (a, b) in edge_keys:
                decision = "merged (one-to-one)" if (a, b) in o2o else "merged"
            elif (a, b) in review:
                decision = "review"
            elif labels[a] == labels[b]:
                decision = "same cluster via another pair"
            else:
                decision = "kept apart"
            pairs.append({"a": ea["uid"], "b": eb["uid"], "sources": [ea["source"], eb["source"]],
                          "explain": model.explain(v), "weight": round(model.weight(v), 2),
                          "posterior": round(p, 4), "decision": decision})
    # Most informative pairs first: merged ones, then the strongest kept apart.
    pairs.sort(key=lambda p: (p["decision"].startswith("merged") is False, -p["weight"]))
    cl_ids = sorted({labels[i] for i in idx})
    clusters = []
    for c in cl_ids:
        cl = res["clusters"][c]
        clusters.append({"id": c, "members": cl["members"], "confidence": cl["confidence"],
                         "canonical": {k: cl["canonical"][k] for k in ("event_name", "order_key", "value_gbp",
                                                                       "value_from", "event_id", "sources")}
                         | {"time": _t(cl["canonical"]["ts"])},
                         "plan": cl["plan"]})
    sub = [recs[i] for i in idx]
    truths = sorted({events[i]["truth"] for i in idx})
    return {"kind": kind, "title": title, "note": note, "events": [_event_row(events[i]) for i in idx],
            "pairs": pairs[:6], "clusters": clusters, "threshold": round(thr, 4),
            "true_orders": len([t for t in truths if not t.startswith("C")]),
            "native": native_counts(sub),
            "engine": {d: sum(1 for c in clusters if d in c["plan"] and c["canonical"]["event_name"] == "Purchase")
                       for d in ("meta", "tiktok", "google")}}


def pick_examples(events, res) -> list[dict]:
    labels = res["labels"]
    by_truth: dict[str, list[int]] = defaultdict(list)
    for i, e in enumerate(events):
        by_truth[e["truth"]].append(i)

    def faults(t):
        return {f for i in by_truth[t] for f in events[i]["faults"]}

    def sources(t):
        return {events[i]["source"] for i in by_truth[t]}

    def correct(t):  # all of the order's events, and nothing else, in one cluster
        labs = {labels[i] for i in by_truth[t]}
        if len(labs) != 1:
            return False
        lab = labs.pop()
        return sum(1 for i in by_truth[t]) == sum(1 for c in res["clusters"][lab]["members"])

    orders = [t for t in by_truth if not t.startswith("C")]
    cases = []

    hero = next(t for t in orders if sources(t) == {"pixel", "server", "bnpl", "crm"}
                and {"no_event_id", "reload", "reformatted_id", "upload_time"} <= faults(t) and correct(t))
    crm_days = max(events[i]["ts"] for i in by_truth[hero]) - min(events[i]["ts"] for i in by_truth[hero])
    cases.append(_case(events, res, by_truth[hero], "hero", "One order, five events",
                       "A browser pixel without event_id, its reload, the store webhook, a BNPL callback for the "
                       f"first instalment and a CRM row {round(crm_days / 86400)} days later."))

    t = next(t for t in orders if sources(t) == {"pixel", "server"} and "no_event_id" in faults(t)
             and "no_order_id" in faults(t) and correct(t)
             and not any(events[i]["em"] for i in by_truth[t] if events[i]["source"] == "pixel"))
    cases.append(_case(events, res, by_truth[t], "pixel", "Pixel fired without an event_id",
                       "No event_id, no order id and no email on the browser event. The exact amount and a gap of "
                       "seconds are enough evidence, so the two are one purchase."))

    t = next(t for t in orders if "bnpl" in sources(t) and "instalment_1_of_4" in faults(t)
             and "no_order_id" in faults(t) and correct(t))
    cases.append(_case(events, res, by_truth[t], "bnpl", "BNPL callback reports a quarter of the order",
                       "The payment provider sends the first of four instalments with its own payment id and no "
                       "order reference. Exact-amount rules can never match it."))

    t = next(t for t in orders if "crm" in sources(t) and "upload_time" in faults(t)
             and any(events[i]["order_id"] and events[i]["order_id"].startswith("#INV-") for i in by_truth[t])
             and correct(t))
    cases.append(_case(events, res, by_truth[t], "crm", "CRM upload days later, id reformatted",
                       "'#INV-…' is the same order after canonicalisation. Meta never merges an offline event "
                       "with a web one, so the engine suppresses the offline copy for Meta."))

    # Hard negative: same customer, two real orders minutes apart, engine kept them apart.
    best = None
    for t in orders:
        i0 = by_truth[t][0]
        for u in orders:
            if u <= t:
                continue
            j0 = by_truth[u][0]
            if events[i0]["truth_customer"] != events[j0]["truth_customer"]:
                continue
            gap = abs(events[i0]["ts"] - events[j0]["ts"])
            if gap <= 900 and correct(t) and correct(u) and "pixel" in sources(t) and "pixel" in sources(u):
                best = (t, u)
                break
        if best:
            break
    t, u = best
    cases.append(_case(events, res, by_truth[t] + by_truth[u], "repeat", "Same customer, two real orders",
                       "Same email, same browser, minutes apart. These are two purchases. Merging them would "
                       "delete a real conversion, so the engine keeps them apart."))

    rv = sorted(res["review"], key=lambda s: -s["posterior"])
    if rv:
        s = rv[len(rv) // 2]
        idx = by_truth[events[s["a"]]["truth"]] + by_truth[events[s["b"]]["truth"]]
        cases.append(_case(events, res, idx, "review", "Not sure: sent to review",
                           "The evidence is mixed. The engine does not merge it and does not drop it: both stay as "
                           "purchases and the pair goes to a review queue."))
    return cases


def write_ui_data(full: dict, default_run, stress_run) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    events, res, _ = default_run
    examples = pick_examples(events, res)
    (OUT / "examples.json").write_text(json.dumps(examples, indent=1))
    summary = {k: v for k, v in full.items() if k != "profiles"}
    summary["hard_negative_orders"] = full["profiles"]["default"]["runs"][0]["methods"]["engine"]["hard_negative"]["orders"]
    summary["profiles"] = {}
    for name, p in full["profiles"].items():
        summary["profiles"][name] = {
            "aggregate": p["aggregate"], "coverage": p["coverage"], "model": p["model"],
            "misses": p["misses"], "profile": p["profile"],
            "seed1": {k: p["runs"][0][k] for k in ("events", "destinations", "review_queue", "review_true_share",
                                                   "engine_stats", "threshold")},
        }
    (OUT / "results.json").write_text(json.dumps(summary, indent=1, default=float))
