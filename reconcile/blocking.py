"""Candidate generation (blocking).

Comparing every pair of events is O(n^2). Instead, two events become a candidate pair only if
they share a blocking key and fall inside that key's time window:

  event_id, hashed email/phone, _fbp ->  within 9 days  (covers the CRM upload delay)
  canonical order id                 ->  within 30 days
  log-amount band (incl. 3x / 4x)    ->  within 30 minutes (rescues anonymous pixel fires)

Pairs from the same source are kept apart: they are only candidates for the reload / retry
collapse step, never for cross-source matching.
"""

from __future__ import annotations

from collections import defaultdict

from .canon import amount_band

DAY = 86400
ID_WINDOW = 9 * DAY
ORDER_WINDOW = 30 * DAY
AMOUNT_WINDOW = 1800
SAME_SOURCE_WINDOW = 600


def _bucket_pairs(members: list[int], ts: list[int], window: int, out: set[tuple[int, int]]) -> None:
    members.sort(key=lambda i: ts[i])
    start = 0
    for j in range(len(members)):
        tj = ts[members[j]]
        while ts[members[start]] < tj - window:
            start += 1
        for k in range(start, j):
            a, b = members[k], members[j]
            out.add((a, b) if a < b else (b, a))


def candidate_pairs(recs: list[dict]) -> tuple[list[tuple[int, int]], list[tuple[int, int]], dict]:
    """Return (cross_source_pairs, same_source_pairs, stats)."""
    ts = [r["ts"] for r in recs]
    raw: set[tuple[int, int]] = set()
    by_key: dict[tuple[str, str], list[int]] = defaultdict(list)
    for i, r in enumerate(recs):
        for f in ("em", "ph", "fbp", "event_id"):
            if r[f]:
                by_key[(f, r[f])].append(i)
        if r["ok"]:
            by_key[("ok", r["ok"])].append(i)
    for (f, _), members in by_key.items():
        if len(members) > 1:
            _bucket_pairs(members, ts, ORDER_WINDOW if f == "ok" else ID_WINDOW, raw)
    n_identity = len(raw)

    # Amount sweep: events in time order, look back AMOUNT_WINDOW seconds.
    order = sorted(range(len(recs)), key=lambda i: ts[i])
    bands = {i: amount_band(recs[i]["gbp"]) for i in order if recs[i]["gbp"]}
    window: list[int] = []
    for i in order:
        if i not in bands:
            continue
        window = [k for k in window if ts[k] >= ts[i] - AMOUNT_WINDOW]
        bi = bands[i]
        for k in window:
            bk = bands[k]
            if abs(bk - bi) <= 1 or any(abs(bk + d - bi) <= 1 or abs(bi + d - bk) <= 1 for d in (56, 70)):
                raw.add((k, i) if k < i else (i, k))
        window.append(i)
    # 56 and 70 bands of 2% are log(3)/log(1.02) and log(4)/log(1.02): instalment ratios.

    cross, same = [], []
    for a, b in raw:
        if recs[a]["source"] == recs[b]["source"]:
            if abs(ts[a] - ts[b]) <= SAME_SOURCE_WINDOW:
                same.append((a, b))
        else:
            cross.append((a, b))
    cross.sort()
    same.sort()
    stats = {"events": len(recs), "pairs_identity_blocks": n_identity, "candidate_pairs": len(cross),
             "same_source_pairs": len(same), "all_pairs": len(recs) * (len(recs) - 1) // 2}
    return cross, same, stats
