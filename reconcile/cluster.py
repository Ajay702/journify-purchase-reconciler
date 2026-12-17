"""Constrained clustering of matched events.

1. Same-source repeats (page reloads, webhook retries) are collapsed first with a strict rule
   (compare.is_repeat). After that, a cluster may hold at most one event group per source.
2. Accepted cross-source pairs are merged greedily in descending match weight. A merge that
   would put two groups from the same source into one cluster is refused and the pair goes to
   the review queue: two server webhooks are two orders, however alike they look.
   Merges are also vetoed when any pair of members across the two clusters has strongly
   negative evidence (complete-link check), so a weak link such as a CRM row with only a date
   and a rounded amount cannot chain a pixel fire into the wrong order.
3. One-to-one pass. Because an order has at most one event per source, matching pixel fires to
   webhooks is an assignment problem. A pair below the threshold is still merged when each
   event is the other's clear best candidate from that source (posterior >= 0.5, runner-up at
   least 8x less likely in odds) and the source rule holds. Such merges carry their lower
   posterior as the cluster confidence.
"""

from __future__ import annotations

import math


class UnionFind:
    def __init__(self, n: int):
        self.parent = list(range(n))

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int) -> int:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra
        return ra


def collapse_repeats(recs: list[dict], same_pairs: list[tuple[int, int]], is_repeat) -> UnionFind:
    uf = UnionFind(len(recs))
    for a, b in same_pairs:
        if is_repeat(recs[a], recs[b]):
            uf.union(a, b)
    return uf


VETO_BITS = -10.0


def _vetoed(members: dict[int, list[int]], ra: int, rb: int, pair_weight) -> bool:
    return any(pair_weight(x, y) < VETO_BITS for x in members[ra] for y in members[rb])


def constrained_merge(recs: list[dict], repeat_uf: UnionFind, scored: list[dict], threshold: float,
                      pair_weight=None):
    """scored: dicts with a, b, weight, posterior. Returns (uf, edges, refused)."""
    n = len(recs)
    uf = UnionFind(n)
    sources: dict[int, set[str]] = {}
    for i in range(n):
        r = repeat_uf.find(i)
        if r != i:
            uf.union(r, i)
    members: dict[int, list[int]] = {}
    for i in range(n):
        root = uf.find(i)
        sources.setdefault(root, set()).add(recs[i]["source"])
        members.setdefault(root, []).append(i)
    edges: list[dict] = []
    refused: list[dict] = []
    for s in sorted((s for s in scored if s["posterior"] >= threshold),
                    key=lambda s: (-s["weight"], s["a"], s["b"])):
        ra, rb = uf.find(s["a"]), uf.find(s["b"])
        if ra == rb:
            continue
        if sources[ra] & sources[rb]:
            refused.append({**s, "why": "refused: same source already in cluster"})
            continue
        if pair_weight and _vetoed(members, ra, rb, pair_weight):
            refused.append({**s, "why": "refused: another member contradicts it"})
            continue
        merged_sources = sources.pop(ra) | sources.pop(rb)
        merged_members = members.pop(ra) + members.pop(rb)
        root = uf.union(ra, rb)
        sources[root] = merged_sources
        members[root] = merged_members
        edges.append(s)
    return uf, edges, refused


def _log_odds(p: float) -> float:
    p = min(max(p, 1e-12), 1 - 1e-12)
    return math.log2(p / (1 - p))


def one_to_one(recs: list[dict], uf: UnionFind, scored: list[dict], threshold: float,
               floor: float = 0.5, margin_bits: float = 3.0, pair_weight=None) -> list[dict]:
    """Merge mutual, unambiguous best candidates left below the threshold (in place on uf)."""
    sources: dict[int, set[str]] = {}
    members: dict[int, list[int]] = {}
    for i in range(len(recs)):
        sources.setdefault(uf.find(i), set()).add(recs[i]["source"])
        members.setdefault(uf.find(i), []).append(i)
    # For every event and every other source: the candidates and their log-odds.
    cand: dict[tuple[int, str], list[tuple[float, int]]] = {}
    for s in scored:
        if s["posterior"] < 0.05:
            continue
        a, b = s["a"], s["b"]
        lo = _log_odds(s["posterior"])
        cand.setdefault((a, recs[b]["source"]), []).append((lo, b))
        cand.setdefault((b, recs[a]["source"]), []).append((lo, a))

    def clear_best(i: int, src: str) -> int | None:
        cs = sorted(cand.get((i, src), []), reverse=True)
        # Candidates already in i's own cluster do not compete.
        cs = [c for c in cs if uf.find(c[1]) != uf.find(i)]
        if not cs:
            return None
        if len(cs) > 1 and cs[0][0] - cs[1][0] < margin_bits:
            return None
        return cs[0][1]

    merged = []
    for s in sorted((s for s in scored if floor <= s["posterior"] < threshold),
                    key=lambda s: (-s["weight"], s["a"], s["b"])):
        a, b = s["a"], s["b"]
        ra, rb = uf.find(a), uf.find(b)
        if ra == rb or sources[ra] & sources[rb]:
            continue
        if clear_best(a, recs[b]["source"]) != b or clear_best(b, recs[a]["source"]) != a:
            continue
        if pair_weight and _vetoed(members, ra, rb, pair_weight):
            continue
        merged_sources = sources.pop(ra) | sources.pop(rb)
        merged_members = members.pop(ra) + members.pop(rb)
        root = uf.union(ra, rb)
        sources[root] = merged_sources
        members[root] = merged_members
        merged.append({**s, "one_to_one": True})
    return merged
