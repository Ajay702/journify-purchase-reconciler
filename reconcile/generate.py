"""Seeded multi-source event stream generator.

Each real UCI invoice is one true purchase. Four sources may each report it (browser pixel,
store server webhook, BNPL capture callback, CRM upload), with the faults described in the
fault profile. Cancellations become Refund events. Every event carries hidden truth labels
(`truth`, `truth_customer`, `faults`) that the engine never reads; only the evaluation does.

Customer identifiers are hashed with SHA-256 the way a real pipeline would hash an email or
phone before it leaves the brand. The UCI CustomerID is anonymised and has no email or phone,
so we derive stable placeholder ones (customer17850@example.co.uk) and hash those.
"""

from __future__ import annotations

import csv
import hashlib
import random
from pathlib import Path

from .canon import DISPLAY_CURRENCY, GBP_RATE

ROOT = Path(__file__).resolve().parent.parent
INVOICES = ROOT / "data" / "invoices.csv"

DAY = 86400

# How CRM exports rewrite an order id. "536365" becomes one of these.
CRM_FORMATS = ["#INV-{}", "INV{}", "{}.0", "0{}", "#{}", "inv-{}", "Order {}"]


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def load_invoices(path: Path = INVOICES, limit: int | None = None) -> list[dict]:
    rows = []
    with open(path, newline="") as fh:
        for r in csv.DictReader(fh):
            rows.append({
                "invoice": r["invoice"], "kind": r["kind"], "ts": int(r["ts"]),
                "total": float(r["total"]), "lines": int(r["lines"]),
                "customer": r["customer"], "country": r["country"],
            })
    if limit:
        # Keep whole days so same-day repeat orders (the hard negatives) stay together.
        orders = [r for r in rows if r["kind"] == "order"][:limit]
        cutoff = orders[-1]["ts"] if orders else 0
        rows = [r for r in rows if r["ts"] <= cutoff]
    return rows


class _Customer:
    def __init__(self, cid: str, rng: random.Random, first_ts: int):
        self.em = sha(f"customer{cid}@example.co.uk")
        self.ph = sha(f"+447700{int(cid):06d}")
        self.browsers = [
            f"fb.1.{(first_ts - rng.randint(0, 90 * DAY)) * 1000}.{rng.randint(10**9, 10**10 - 1)}"
            for _ in range(rng.choice([1, 1, 2]))
        ]


def _u(rng: random.Random, lo_hi) -> float:
    lo, hi = lo_hi
    return rng.uniform(lo, hi)


def generate(invoices: list[dict], profile: dict, seed: int) -> list[dict]:
    rng = random.Random(seed)
    px, sv, bn, crm, rf = (profile[k] for k in ("pixel", "server", "bnpl", "crm", "refunds"))
    customers: dict[str, _Customer] = {}
    events: list[dict] = []
    crm_row = 100000

    def ident(c: _Customer, e_rate: float, p_rate: float) -> tuple[str | None, str | None]:
        return (c.em if rng.random() < e_rate else None, c.ph if rng.random() < p_rate else None)

    for inv in invoices:
        cid = inv["customer"]
        cust = customers.get(cid)
        if cust is None:
            cust = customers[cid] = _Customer(cid, rng, inv["ts"])
        base = {"truth": inv["invoice"], "truth_customer": cid}
        server_eid = "sh_" + sha("evt|" + inv["invoice"])[:12]

        if inv["kind"] == "refund":
            if rng.random() < rf["server_rate"]:
                em, ph = ident(cust, sv["email_rate"], sv["phone_rate"])
                events.append({**base, "source": "server", "event_name": "Refund", "event_id": server_eid,
                               "order_id": inv["invoice"], "value": inv["total"], "currency": "GBP",
                               "ts": inv["ts"] + int(_u(rng, sv["latency_s"])), "em": em, "ph": ph,
                               "fbp": None, "faults": []})
            continue

        # Browser pixel
        fbp = rng.choice(cust.browsers)
        if rng.random() < px["fbp_churn"]:
            fbp = f"fb.1.{inv['ts'] * 1000}.{rng.randint(10**9, 10**10 - 1)}"
        pixel_fired = rng.random() < px["fire_rate"]
        if pixel_fired:
            faults = []
            has_eid = rng.random() < px["event_id_coverage"]
            if not has_eid:
                faults.append("no_event_id")
            cur = DISPLAY_CURRENCY.get(inv["country"], "GBP")
            value = round(inv["total"] * GBP_RATE[cur], 2)
            if cur != "GBP":
                faults.append("display_currency")
            if rng.random() < px["display_rounding"]:
                value = float(round(value))
                faults.append("rounded")
            has_oid = rng.random() < px["order_id_rate"]
            if not has_oid:
                faults.append("no_order_id")
            em, ph = ident(cust, px["email_rate"], px["phone_rate"])
            ev = {**base, "source": "pixel", "event_name": "Purchase",
                  "event_id": server_eid if has_eid else None,
                  "order_id": inv["invoice"] if has_oid else None, "value": value, "currency": cur,
                  "ts": inv["ts"] + int(_u(rng, px["jitter_s"])), "em": em, "ph": ph, "fbp": fbp,
                  "faults": faults}
            events.append(ev)
            if rng.random() < px["reload_rate"]:
                events.append({**ev, "ts": ev["ts"] + int(_u(rng, px["reload_gap_s"])),
                               "faults": faults + ["reload"]})

        # Server webhook
        if rng.random() < sv["fire_rate"]:
            em, ph = ident(cust, sv["email_rate"], sv["phone_rate"])
            events.append({**base, "source": "server", "event_name": "Purchase", "event_id": server_eid,
                           "order_id": inv["invoice"], "value": inv["total"], "currency": "GBP",
                           "ts": inv["ts"] + int(_u(rng, sv["latency_s"])), "em": em, "ph": ph,
                           "fbp": fbp if rng.random() < sv["fbp_rate"] else None, "faults": []})

        # BNPL capture callback: reports the first instalment, not the order total
        if inv["total"] >= bn["min_total"] and rng.random() < bn["share"]:
            k = 4 if rng.random() < bn["four_instalments"] else 3
            first = round(inv["total"] / k, 2)
            em, ph = ident(cust, bn["email_rate"], bn["phone_rate"])
            has_ref = rng.random() < bn["ref_rate"]
            ev = {**base, "source": "bnpl", "event_name": "Purchase",
                  "event_id": "pay_" + "%016x" % rng.getrandbits(64),
                  "order_id": f"INV{inv['invoice']}" if has_ref else None, "value": first, "currency": "GBP",
                  "ts": inv["ts"] + int(_u(rng, bn["delay_s"])), "em": em, "ph": ph, "fbp": None,
                  "faults": [f"instalment_1_of_{k}"] + ([] if has_ref else ["no_order_id"])}
            events.append(ev)
            if rng.random() < bn["retry_rate"]:
                events.append({**ev, "ts": ev["ts"] + rng.randint(30, 600), "faults": ev["faults"] + ["retry"]})

        # CRM / offline upload
        if rng.random() < crm["upload_rate"]:
            crm_row += 1
            fmt = rng.choice(CRM_FORMATS)
            faults = ["reformatted_id"]
            if rng.random() < crm["date_only"]:
                ts = inv["ts"] - inv["ts"] % DAY
                faults.append("date_only")
            else:
                ts = inv["ts"] + int(_u(rng, crm["delay_days"]) * DAY)
                faults.append("upload_time")
            value = inv["total"]
            if rng.random() < crm.get("ex_vat", 0.0):
                value = round(value / 1.2, 2)  # not modelled by the engine on purpose
                faults.append("ex_vat")
            elif rng.random() < crm["whole_pound"]:
                value = float(round(value))
                faults.append("rounded")
            em, ph = ident(cust, crm["email_rate"], crm["phone_rate"])
            events.append({**base, "source": "crm", "event_name": "Purchase", "event_id": f"crm-{crm_row}",
                           "order_id": fmt.format(inv["invoice"]), "value": value, "currency": "GBP",
                           "ts": ts, "em": em, "ph": ph, "fbp": None, "faults": faults})

    events.sort(key=lambda e: (e["ts"], e["source"], e["truth"]))
    for i, e in enumerate(events):
        e["uid"] = f"e{i:06d}"
        e["channel"] = "offline" if e["source"] == "crm" else "web"
    return events


PUBLIC_FIELDS = ("uid", "source", "channel", "event_name", "event_id", "order_id", "value", "currency",
                 "ts", "em", "ph", "fbp")


def public_view(e: dict) -> dict:
    """What the engine is allowed to see: no truth labels, no fault tags."""
    return {k: e[k] for k in PUBLIC_FIELDS}
