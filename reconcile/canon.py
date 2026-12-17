"""Canonicalisation: order ids, amounts and the comparison levels built on them."""

from __future__ import annotations

import math
import re

# Display currency per shopper country, and units of that currency per 1 GBP. Fixed rates
# (roughly the 2011 averages) so a converted value can be mapped back to GBP the same way the
# storefront converted it. Rounding in the conversion is what the "close" amount level absorbs.
DISPLAY_CURRENCY = {
    "Germany": "EUR", "France": "EUR", "EIRE": "EUR", "Belgium": "EUR", "Netherlands": "EUR",
    "Spain": "EUR", "Portugal": "EUR", "Italy": "EUR", "Finland": "EUR", "Austria": "EUR",
    "Cyprus": "EUR", "Greece": "EUR", "Malta": "EUR", "USA": "USD", "Australia": "AUD",
}
GBP_RATE = {"GBP": 1.0, "EUR": 1.15, "USD": 1.60, "AUD": 1.55}

_PREFIXES = ("ORDER", "ORD", "INV", "NO")
_NON_ALNUM = re.compile(r"[^0-9A-Z]")


def canon_order_id(raw: str | None) -> str | None:
    """'#INV-536365', 'inv-536365', '536365.0', '0536365', 'Order 536365' -> '536365'.

    Prefixes that only decorate the id are stripped; a 'C' (credit note) prefix is kept, so a
    refund never collapses onto the order it refers to.
    """
    if raw is None:
        return None
    s = str(raw).strip().upper()
    if re.fullmatch(r"\d+\.0+", s):
        s = s.split(".")[0]
    s = _NON_ALNUM.sub("", s)
    changed = True
    while changed:
        changed = False
        for p in _PREFIXES:
            if s.startswith(p) and len(s) > len(p) and s[len(p)].isdigit():
                s = s[len(p):]
                changed = True
    s = s.lstrip("0")
    return s or None


def to_gbp(value: float | None, currency: str | None) -> float | None:
    if value is None:
        return None
    return value / GBP_RATE.get(currency or "GBP", 1.0)


def amount_level(a: float | None, b: float | None) -> str:
    """Compare two GBP amounts.

    exact       same to the penny
    close       differ by display rounding or currency conversion
    instalment  one is the first of 3 or 4 BNPL instalments of the other
    different   anything else
    """
    if a is None or b is None:
        return "missing"
    lo, hi = sorted((a, b))
    diff = hi - lo
    if diff <= 0.011:
        return "exact"
    # Whole-unit rounding in a display currency moves the GBP value by up to ~0.5 / rate.
    if diff <= 0.51 or diff / hi <= 0.006:
        return "close"
    for k in (3, 4):
        if abs(lo * k - hi) <= 0.02 * k + 0.011:
            return "instalment"
    return "different"


def near_ids(a: str, b: str) -> bool:
    """One substitution or one adjacent transposition apart (e.g. consecutive invoice numbers)."""
    if len(a) != len(b) or a == b:
        return False
    diff = [i for i, (x, y) in enumerate(zip(a, b)) if x != y]
    if len(diff) == 1:
        return True
    if len(diff) == 2 and diff[1] == diff[0] + 1:
        i, j = diff
        return a[i] == b[j] and a[j] == b[i]
    return False


def order_level(a: str | None, b: str | None) -> str:
    if a is None or b is None:
        return "missing"
    if a == b:
        return "equal"
    return "near" if near_ids(a, b) else "different"


_SCHEME = re.compile(r"[A-Za-z]*")


def id_scheme(event_id: str) -> str:
    """'sh_c16f52d81a59' -> 'sh', 'crm-100006' -> 'crm', 'pay_...' -> 'pay'."""
    return _SCHEME.match(event_id).group().lower()


def event_id_level(a: str | None, b: str | None) -> str:
    """Equal ids agree. Different ids only disagree when they come from the same id scheme:
    a store webhook id and a CRM row id are different namespaces, so they say nothing."""
    if not a or not b:
        return "missing"
    if a == b:
        return "agree"
    return "disagree" if id_scheme(a) == id_scheme(b) else "missing"


def ident_level(a: str | None, b: str | None) -> str:
    if a is None or b is None:
        return "missing"
    return "agree" if a == b else "disagree"


DAY = 86400


def time_level(ta: int, ca: str, tb: int, cb: str) -> str:
    """Time gap, judged differently for web-web pairs and pairs with an offline (CRM) event.

    CRM rows carry either the order date at midnight or the upload time 1-6 days later, so a
    two-day gap means something very different there than between a pixel and a webhook.
    """
    if ca == "offline" and cb == "offline":
        return "offline:both"
    if ca == "offline" or cb == "offline":
        t_off, t_on = (ta, tb) if ca == "offline" else (tb, ta)
        if t_off % DAY == 0 and 0 <= t_on - t_off < DAY:
            return "offline:same_date"
        d = t_off - t_on
        if 0 <= d <= 2 * DAY:
            return "offline:0-2d"
        if 2 * DAY < d <= 8 * DAY:
            return "offline:2-8d"
        return "offline:outside"
    g = abs(ta - tb)
    if g <= 120:
        return "web:<=2m"
    if g <= 1800:
        return "web:<=30m"
    if g <= 6 * 3600:
        return "web:<=6h"
    if g <= 48 * 3600:
        return "web:<=48h"
    return "web:>48h"


def amount_band(v: float) -> int:
    """Log-amount band of ~2% width, used for blocking."""
    return int(math.floor(math.log(max(v, 0.01)) / math.log(1.02)))
