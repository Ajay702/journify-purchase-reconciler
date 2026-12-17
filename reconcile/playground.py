"""Playground data: two real same-customer order pairs from UCI, with fault toggles.

For every combination of the toggles below, build the event stream for that order, run the real
engine on it (with the weights and threshold learned on the full seed-1 default run) and store
what each destination would receive before and after. The web page reads the result, so the
playground shows actual engine output and works offline.

    python3 -m reconcile.playground    -> src/data/playground.json
"""

from __future__ import annotations

import datetime as dt
import hashlib
import itertools
import json
from pathlib import Path

from . import engine, plan
from .compare import compare
from .fellegi_sunter import model_from_dict
from .generate import load_invoices, sha

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "src" / "data" / "playground.json"

# Real UCI order pairs: same customer, same day, minutes apart, near-identical totals.
PRESETS = [("579690", "579711"), ("552848", "552850")]

TOGGLES = [
    ("pixel_event_id", "Pixel carries the shared event_id"),
    ("pixel_order_id", "Pixel carries the order id"),
    ("reload", "Thank-you page reloaded"),
    ("bnpl", "Paid with BNPL (4 instalments)"),
    ("crm", "CRM upload 3 days later"),
    ("sibling", "Same customer's next real order"),
]


def _t(ts: int) -> str:
    return dt.datetime.fromtimestamp(ts, dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _events(order: dict, sibling: dict, on: dict) -> list[dict]:
    cid = order["customer"]
    em = sha(f"customer{cid}@example.co.uk")
    ph = sha(f"+447700{int(cid):06d}")
    fbp = f"fb.1.{order['ts'] * 1000 - 86400000 * 40}.{int(sha(cid)[:8], 16) % 10**10:010d}"
    evs: list[dict] = []

    def add(label, **kw):
        base = {"source": "pixel", "event_name": "Purchase", "event_id": None, "order_id": None,
                "currency": "GBP", "em": None, "ph": None, "fbp": None}
        base.update(kw)
        base["channel"] = "offline" if base["source"] == "crm" else "web"
        base["label"] = label
        evs.append(base)

    def web_order(o: dict, label: str, full: bool):
        eid = "sh_" + sha("evt|" + o["invoice"])[:12]
        px = dict(source="pixel", ts=o["ts"] + 8, value=o["total"], em=em, fbp=fbp,
                  event_id=eid if (full and on["pixel_event_id"]) else None,
                  order_id=o["invoice"] if (full and on["pixel_order_id"]) else None)
        add(label, **px)
        if full and on["reload"]:
            add(label, **{**px, "ts": px["ts"] + 47})
        add(label, source="server", ts=o["ts"] + 31, value=o["total"], event_id=eid, order_id=o["invoice"],
            em=em, ph=ph)

    web_order(order, "A", True)
    if on["bnpl"]:
        add("A", source="bnpl", ts=order["ts"] + 372, value=round(order["total"] / 4, 2),
            event_id="pay_" + hashlib.sha256(order["invoice"].encode()).hexdigest()[:16], em=em, ph=ph)
    if on["crm"]:
        add("A", source="crm", ts=order["ts"] + 3 * 86400 + 8040, value=float(round(order["total"])),
            event_id="crm-" + order["invoice"][-4:] + "07", order_id="#INV-" + order["invoice"], em=em)
    if on["sibling"]:
        web_order(sibling, "B", False)
    evs.sort(key=lambda e: e["ts"])
    for i, e in enumerate(evs):
        e["uid"] = f"p{i + 1}"
    return evs


def run_combo(order, sibling, on, model, threshold) -> dict:
    evs = _events(order, sibling, on)
    public = [{k: v for k, v in e.items() if k != "label"} for e in evs]
    res = engine.reconcile(public, model=model, threshold=threshold)
    recs = res["recs"]
    labels = res["labels"]
    edges = {(s["a"], s["b"]) for s in res["edges"]}
    review = {(s["a"], s["b"]) for s in res["review"]}
    pairs = []
    for a in range(len(recs)):
        for b in range(a + 1, len(recs)):
            if recs[a]["source"] == recs[b]["source"]:
                continue
            v = compare(recs[a], recs[b])
            if (a, b) in edges:
                d = "merged"
            elif (a, b) in review:
                d = "review"
            elif labels[a] == labels[b]:
                d = "same cluster"
            else:
                d = "kept apart"
            pairs.append({"a": recs[a]["uid"], "b": recs[b]["uid"], "explain": model.explain(v),
                          "weight": round(model.weight(v), 1), "posterior": round(model.posterior(v), 4),
                          "decision": d})
    pairs.sort(key=lambda p: (p["decision"] != "merged", -p["weight"]))
    t0 = evs[0]["ts"]
    rows = [{"uid": e["uid"], "label": e["label"], "source": e["source"], "event_id": e["event_id"],
             "order_id": e["order_id"], "value": e["value"], "time": _t(e["ts"]), "dt": e["ts"] - t0,
             "email": bool(e["em"]), "phone": bool(e["ph"]), "fbp": bool(e["fbp"])} for e in evs]
    clusters = [{"members": c["members"], "confidence": c["confidence"],
                 "event_id": c["canonical"]["event_id"], "order_key": c["canonical"]["order_key"],
                 "value_gbp": c["canonical"]["value_gbp"], "plan": c["plan"],
                 "labels": sorted({evs[int(u[1:]) - 1]["label"] for u in c["members"]})} for c in res["clusters"]]
    return {"events": rows, "native": plan.native_counts(recs), "engine": plan.engine_counts(res["clusters"]),
            "truth": len({e["label"] for e in evs}), "clusters": clusters, "pairs": pairs,
            "review": len(res["review"])}


def main() -> int:
    saved = json.loads((ROOT / "results" / "model_default.json").read_text())
    model = model_from_dict(saved["model"])
    threshold = saved["threshold"]
    inv = {i["invoice"]: i for i in load_invoices()}
    out = {"toggles": [{"key": k, "label": lab} for k, lab in TOGGLES], "threshold": threshold, "presets": []}
    for a, b in PRESETS:
        order, sibling = inv[a], inv[b]
        combos = {}
        for bits in itertools.product([0, 1], repeat=len(TOGGLES)):
            on = {k: bool(x) for (k, _), x in zip(TOGGLES, bits)}
            combos["".join(map(str, bits))] = run_combo(order, sibling, on, model, threshold)
        out["presets"].append({
            "order": {k: order[k] for k in ("invoice", "total", "lines", "customer", "country")} | {"time": _t(order["ts"])},
            "sibling": {k: sibling[k] for k in ("invoice", "total", "lines")} | {"time": _t(sibling["ts"])},
            "combos": combos})
    OUT.write_text(json.dumps(out, separators=(",", ":")))
    wrong = [(p["order"]["invoice"], k) for p in out["presets"] for k, c in p["combos"].items()
             if c["engine"]["meta"] != c["truth"]]
    print(f"wrote {OUT} ({OUT.stat().st_size // 1024} KB); combos where engine count != truth: {wrong}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
