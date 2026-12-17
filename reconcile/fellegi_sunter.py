"""Fellegi-Sunter match model with m/u probabilities learned by EM, without labels.

Each candidate pair is a comparison vector: one categorical level per field (for example
amount = "instalment", email = "agree", order_id = "missing"). Under the usual conditional
independence assumption

    P(vector | match)     = prod_f m_f(level_f)
    P(vector | non-match) = prod_f u_f(level_f)

and EM alternates between the posterior P(match | vector) for every pair and re-estimating
lambda (the match share among candidates), m and u from those posteriors. Levels named
"missing" carry no evidence (weight 0), so a pixel without an email is not penalised for it.

The match weight of a level is log2(m/u); a pair's total weight is the sum over fields.
"""

from __future__ import annotations

import math
from collections import Counter

MISSING = "missing"

# Initial guesses: which levels look like agreement. EM moves far from these.
AGREEING = {"equal", "agree", "exact", "same", "instalment", "close", "web:<=2m", "web:<=30m",
            "offline:same_date", "offline:0-2d", "offline:2-8d"}


class FSModel:
    def __init__(self, fields: list[str]):
        self.fields = fields
        self.lam = 0.3
        self.m: dict[str, dict[str, float]] = {}
        self.u: dict[str, dict[str, float]] = {}
        self.iterations = 0
        self.history: list[float] = []

    # -- fitting -----------------------------------------------------------------------------
    def fit(self, vectors: list[tuple[str, ...]], max_iter: int = 200, tol: float = 1e-7,
            smoothing: float = 0.5) -> "FSModel":
        patterns = Counter(vectors)
        pats = list(patterns.items())
        levels = [sorted({p[f] for p, _ in pats} - {MISSING}) for f in range(len(self.fields))]
        for f, name in enumerate(self.fields):
            agree = [lv for lv in levels[f] if lv in AGREEING]
            other = [lv for lv in levels[f] if lv not in AGREEING]
            self.m[name] = _normalise({lv: (0.9 / max(len(agree), 1)) for lv in agree} |
                                      {lv: (0.1 / max(len(other), 1)) for lv in other})
            self.u[name] = _normalise({lv: (0.1 / max(len(agree), 1)) for lv in agree} |
                                      {lv: (0.9 / max(len(other), 1)) for lv in other})
        prev = None
        for it in range(max_iter):
            post = [self._posterior(p) for p, _ in pats]
            total = sum(c for _, c in pats)
            exp_m = sum(g * c for g, (_, c) in zip(post, pats))
            self.lam = min(max(exp_m / total, 1e-6), 1 - 1e-6)
            for f, name in enumerate(self.fields):
                mc = {lv: smoothing for lv in levels[f]}
                uc = {lv: smoothing for lv in levels[f]}
                for g, (p, c) in zip(post, pats):
                    lv = p[f]
                    if lv == MISSING:
                        continue
                    mc[lv] += g * c
                    uc[lv] += (1 - g) * c
                self.m[name] = _normalise(mc)
                self.u[name] = _normalise(uc)
            ll = self._loglik(pats)
            self.history.append(ll)
            self.iterations = it + 1
            if prev is not None and abs(ll - prev) < tol * abs(prev):
                break
            prev = ll
        return self

    def _loglik(self, pats) -> float:
        ll = 0.0
        for p, c in pats:
            lm, lu = self._log_terms(p)
            ll += c * _logaddexp(math.log(self.lam) + lm, math.log(1 - self.lam) + lu)
        return ll

    # -- scoring -----------------------------------------------------------------------------
    def _log_terms(self, vec: tuple[str, ...]) -> tuple[float, float]:
        lm = lu = 0.0
        for f, name in enumerate(self.fields):
            lv = vec[f]
            if lv == MISSING:
                continue
            lm += math.log(self.m[name].get(lv, 1e-9))
            lu += math.log(self.u[name].get(lv, 1e-9))
        return lm, lu

    def _posterior(self, vec: tuple[str, ...]) -> float:
        lm, lu = self._log_terms(vec)
        a = math.log(self.lam) + lm
        b = math.log(1 - self.lam) + lu
        return 1.0 / (1.0 + math.exp(min(b - a, 700)))

    def posterior(self, vec: tuple[str, ...]) -> float:
        return self._posterior(vec)

    def level_weight(self, field: str, level: str) -> float:
        if level == MISSING:
            return 0.0
        return math.log2(self.m[field].get(level, 1e-9) / self.u[field].get(level, 1e-9))

    def weight(self, vec: tuple[str, ...]) -> float:
        return sum(self.level_weight(name, vec[f]) for f, name in enumerate(self.fields))

    def explain(self, vec: tuple[str, ...]) -> list[dict]:
        return [{"field": name, "level": vec[f], "weight": round(self.level_weight(name, vec[f]), 2)}
                for f, name in enumerate(self.fields)]

    def to_dict(self) -> dict:
        return {"lambda": self.lam, "iterations": self.iterations,
                "fields": {name: {lv: {"m": self.m[name][lv], "u": self.u[name][lv],
                                       "weight": round(self.level_weight(name, lv), 2)}
                                  for lv in self.m[name]} for name in self.fields}}


def model_from_dict(d: dict) -> FSModel:
    model = FSModel(list(d["fields"]))
    model.lam = d["lambda"]
    model.iterations = d.get("iterations", 0)
    for name, levels in d["fields"].items():
        model.m[name] = {lv: x["m"] for lv, x in levels.items()}
        model.u[name] = {lv: x["u"] for lv, x in levels.items()}
    return model


def _normalise(d: dict[str, float]) -> dict[str, float]:
    s = sum(d.values()) or 1.0
    return {k: v / s for k, v in d.items()}


def _logaddexp(a: float, b: float) -> float:
    hi, lo = (a, b) if a > b else (b, a)
    return hi + math.log1p(math.exp(lo - hi))


def choose_threshold(posteriors: list[float], target_precision: float = 0.995,
                     beta: float = 0.5) -> dict:
    """Pick the acceptance threshold from the EM posteriors alone (no labels).

    Expected TP above a threshold t is the sum of posteriors above t, expected FP the sum of
    (1 - posterior). We take the t that maximises expected F-beta (beta < 1 weights precision,
    because an over-merge deletes a real purchase), subject to expected precision >= target
    and t >= 0.5.
    """
    ps = sorted(posteriors, reverse=True)
    total_pos = sum(ps)
    best = {"threshold": 1.0, "exp_precision": 1.0, "exp_recall": 0.0, "exp_fbeta": 0.0}
    tp = fp = 0.0
    b2 = beta * beta
    for i, p in enumerate(ps):
        tp += p
        fp += 1 - p
        if i + 1 < len(ps) and ps[i + 1] == p:
            continue
        if p < 0.5:
            break
        prec = tp / (tp + fp)
        rec = tp / total_pos if total_pos else 0.0
        if prec < target_precision:
            continue
        fb = (1 + b2) * prec * rec / (b2 * prec + rec) if prec + rec else 0.0
        if fb > best["exp_fbeta"]:
            best = {"threshold": p, "exp_precision": prec, "exp_recall": rec, "exp_fbeta": fb}
    return best
