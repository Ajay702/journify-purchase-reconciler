"""The reconciliation pipeline: events in, one decision per event out.

    prepare -> block -> compare -> EM (unsupervised) -> threshold -> collapse repeats
            -> constrained clustering -> canonical purchase + shared event_id + plan

The engine only ever sees public fields (generate.public_view); no truth labels.
"""

from __future__ import annotations

import time

from . import blocking, cluster, compare, plan
from .fellegi_sunter import FSModel, choose_threshold

REVIEW_FLOOR = 0.2


def reconcile(events: list[dict], target_precision: float = 0.995, model: FSModel | None = None,
              one_to_one: bool = True, threshold: float | None = None) -> dict:
    """Reconcile a batch of events. Pass a fitted `model` and `threshold` to score a small batch
    (for example one shop's last hour) with weights learned on a larger window."""
    t0 = time.perf_counter()
    recs = compare.prepare(events)
    cross, same, block_stats = blocking.candidate_pairs(recs)
    vectors = [compare.compare(recs[a], recs[b]) for a, b in cross]
    t_block = time.perf_counter()

    if model is None:
        model = FSModel(compare.FIELDS).fit(vectors)
    t_em = time.perf_counter()

    cache: dict[tuple, tuple[float, float]] = {}
    scored = []
    for (a, b), v in zip(cross, vectors):
        if v not in cache:
            cache[v] = (model.posterior(v), model.weight(v))
        p, w = cache[v]
        scored.append({"a": a, "b": b, "vec": v, "posterior": p, "weight": w})
    if threshold is None:
        thr = choose_threshold([s["posterior"] for s in scored], target_precision=target_precision)
        threshold = thr["threshold"]
    else:
        thr = {"threshold": threshold, "fixed": True}

    repeat_uf = cluster.collapse_repeats(recs, same, compare.is_repeat)
    wcache: dict[tuple, float] = {}

    def pair_weight(i: int, j: int) -> float:
        if recs[i]["source"] == recs[j]["source"]:
            return 0.0  # same-source pairs are governed by the source rule, not by weights
        v = compare.compare(recs[i], recs[j])
        if v not in wcache:
            wcache[v] = model.weight(v)
        return wcache[v]

    uf, edges, refused = cluster.constrained_merge(recs, repeat_uf, scored, threshold, pair_weight)
    assigned = cluster.one_to_one(recs, uf, scored, threshold, pair_weight=pair_weight) if one_to_one else []
    edges = edges + assigned

    members: dict[int, list[int]] = {}
    for i in range(len(recs)):
        members.setdefault(uf.find(i), []).append(i)

    # Review queue: plausible pairs left unmerged (below threshold, or refused by the
    # one-event-per-source rule). They stay separate purchases until someone looks.
    review = []
    refused_why = {(s["a"], s["b"]): s["why"] for s in refused}
    src_of: dict[int, set[str]] = {}
    for i in range(len(recs)):
        src_of.setdefault(uf.find(i), set()).add(recs[i]["source"])
    for s in scored:
        ra, rb = uf.find(s["a"]), uf.find(s["b"])
        if ra == rb:
            continue
        if s["posterior"] < threshold and src_of[ra] & src_of[rb]:
            continue  # both sides already hold that source: the pair is explained away
        if s["posterior"] >= REVIEW_FLOOR:
            s = {**s, "why": refused_why.get((s["a"], s["b"]), "below threshold, not a clear one-to-one match")}
            review.append(s)
    worst_review: dict[int, float] = {}
    for s in review:
        if s["posterior"] >= threshold:
            continue  # refused by a hard rule: evidence for the rule, not doubt about the cluster
        for i in (s["a"], s["b"]):
            r = uf.find(i)
            worst_review[r] = max(worst_review.get(r, 0.0), s["posterior"])
    # Each accepted link is also discounted by its best competitor: another cluster's event from
    # the same source that the model also found plausible. 1 / (1 + 2^(w_competitor - w_link)).
    by_event: dict[int, list[dict]] = {}
    for s in scored:
        if s["posterior"] >= REVIEW_FLOOR:
            by_event.setdefault(s["a"], []).append(s)
            by_event.setdefault(s["b"], []).append(s)
    min_edge: dict[int, float] = {}
    for s in edges:
        r = uf.find(s["a"])
        factor = 1.0
        for x, y in ((s["a"], s["b"]), (s["b"], s["a"])):
            rivals = [c["weight"] for c in by_event.get(x, [])
                      if (z := c["b"] if c["a"] == x else c["a"]) != y
                      and recs[z]["source"] == recs[y]["source"] and uf.find(z) != r]
            if rivals:
                factor = min(factor, 1.0 / (1.0 + 2.0 ** (max(rivals) - s["weight"])))
        s["ambiguity_factor"] = factor
        min_edge[r] = min(min_edge.get(r, 1.0), s["posterior"] * factor)

    clusters = []
    label = [0] * len(recs)
    for cid, (root, idx) in enumerate(sorted(members.items(), key=lambda kv: min(kv[1]))):
        ms = [recs[i] for i in idx]
        for i in idx:
            label[i] = cid
        canon = plan.canonical(ms)
        # Weakest accepted link, discounted by the strongest unmerged pair below the threshold.
        conf = min_edge.get(root, 1.0) * (1.0 - worst_review.get(root, 0.0))
        clusters.append({"id": cid, "members": [recs[i]["uid"] for i in idx], "canonical": canon,
                         "confidence": round(conf, 4), "plan": plan.destination_plan(ms, canon)})
    t_end = time.perf_counter()

    return {
        "recs": recs,
        "labels": label,
        "clusters": clusters,
        "model": model,
        "threshold": thr,
        "scored": scored,
        "edges": edges,
        "review": review,
        "refused": refused,
        "assigned": assigned,
        "repeat_collapses": sum(1 for i in range(len(recs)) if repeat_uf.find(i) != i),
        "stats": {**block_stats, "seconds_blocking": round(t_block - t0, 2),
                  "seconds_em": round(t_em - t_block, 2), "seconds_total": round(t_end - t0, 2),
                  "em_iterations": model.iterations},
        "counts": {"engine": plan.engine_counts(clusters), "native": plan.native_counts(recs)},
    }


def event_id_coverage(events: list[dict]) -> dict:
    """Share of events per source that carry an event_id the pixel and server both know."""
    out = {}
    ids_by_src: dict[str, list] = {}
    for e in events:
        ids_by_src.setdefault(e["source"], []).append(e["event_id"])
    server_ids = {i for i in ids_by_src.get("server", []) if i}
    for src, ids in ids_by_src.items():
        n = len(ids)
        has = sum(1 for i in ids if i)
        shared = sum(1 for i in ids if i and (i in server_ids)) if src != "server" else has
        out[src] = {"events": n, "with_event_id": has, "shared_with_server": shared,
                    "coverage": round(shared / n, 4) if n else 0.0}
    return out
