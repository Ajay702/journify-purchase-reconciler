import random
import unittest

from reconcile import baselines, canon, cluster, compare, engine, generate, metrics, plan, profile
from reconcile.fellegi_sunter import FSModel, choose_threshold


def ev(uid, source, ts, value, **kw):
    base = {"uid": uid, "source": source, "channel": "offline" if source == "crm" else "web",
            "event_name": "Purchase", "event_id": None, "order_id": None, "value": value, "currency": "GBP",
            "ts": ts, "em": None, "ph": None, "fbp": None}
    base.update(kw)
    return base


class CanonTest(unittest.TestCase):
    def test_order_id_variants(self):
        for raw in ["536365", "#INV-536365", "INV536365", "536365.0", "0536365", "#536365", "inv-536365",
                    "Order 536365", " 536365 "]:
            self.assertEqual(canon.canon_order_id(raw), "536365", raw)

    def test_credit_note_prefix_kept(self):
        self.assertEqual(canon.canon_order_id("C536379"), "C536379")
        self.assertNotEqual(canon.canon_order_id("C536379"), canon.canon_order_id("536379"))

    def test_empty(self):
        self.assertIsNone(canon.canon_order_id(None))
        self.assertIsNone(canon.canon_order_id("#"))

    def test_amount_levels(self):
        self.assertEqual(canon.amount_level(139.12, 139.12), "exact")
        self.assertEqual(canon.amount_level(139.12, 139.0), "close")       # whole-pound rounding
        eur = round(139.40 * canon.GBP_RATE["EUR"])                        # 160 EUR displayed
        self.assertEqual(canon.amount_level(139.40, canon.to_gbp(eur, "EUR")), "close")
        self.assertEqual(canon.amount_level(139.12, 34.78), "instalment")  # 1 of 4
        self.assertEqual(canon.amount_level(100.0, 33.33), "instalment")   # 1 of 3
        self.assertEqual(canon.amount_level(139.12, 22.20), "different")
        self.assertEqual(canon.amount_level(None, 1.0), "missing")

    def test_near_ids(self):
        self.assertTrue(canon.near_ids("536365", "536366"))   # consecutive invoices
        self.assertTrue(canon.near_ids("536365", "536356"))   # transposition
        self.assertFalse(canon.near_ids("536365", "536365"))
        self.assertFalse(canon.near_ids("536365", "537465"))

    def test_event_id_namespaces(self):
        self.assertEqual(canon.event_id_level("sh_a", "sh_a"), "agree")
        self.assertEqual(canon.event_id_level("sh_a", "sh_b"), "disagree")
        self.assertEqual(canon.event_id_level("sh_a", "crm-1"), "missing")  # different schemes

    def test_time_levels(self):
        day = 86400
        t = 1291191960
        self.assertEqual(canon.time_level(t, "web", t + 60, "web"), "web:<=2m")
        self.assertEqual(canon.time_level(t, "web", t - t % day, "offline"), "offline:same_date")
        self.assertEqual(canon.time_level(t, "web", t + 4 * day, "offline"), "offline:2-8d")
        self.assertEqual(canon.time_level(t + 20 * day, "offline", t, "web"), "offline:outside")


class ProfileTest(unittest.TestCase):
    def test_yaml_subset(self):
        p = profile.parse_yaml("a:\n  x: 0.5   # note\n  r: [1, 2]\nb:\n  s: hi\n")
        self.assertEqual(p, {"a": {"x": 0.5, "r": [1, 2]}, "b": {"s": "hi"}})

    def test_override(self):
        p = profile.load(pixel__event_id_coverage=0.1)
        self.assertEqual(p["pixel"]["event_id_coverage"], 0.1)


class EMTest(unittest.TestCase):
    def test_recovers_m_and_u_on_toy_data(self):
        rng = random.Random(0)
        fields = ["a", "b", "c"]
        m_true = {"a": 0.95, "b": 0.9, "c": 0.8}
        u_true = {"a": 0.05, "b": 0.2, "c": 0.3}
        vecs, truth = [], []
        for _ in range(20000):
            is_m = rng.random() < 0.3
            src = m_true if is_m else u_true
            vecs.append(tuple("agree" if rng.random() < src[f] else "disagree" for f in fields))
            truth.append(is_m)
        model = FSModel(fields).fit(vecs)
        self.assertAlmostEqual(model.lam, 0.3, delta=0.03)
        for f in fields:
            self.assertAlmostEqual(model.m[f]["agree"], m_true[f], delta=0.04)
            self.assertAlmostEqual(model.u[f]["agree"], u_true[f], delta=0.04)
        # Log-likelihood never decreases.
        self.assertTrue(all(b >= a - 1e-6 for a, b in zip(model.history, model.history[1:])))

    def test_missing_is_neutral(self):
        model = FSModel(["a", "b"]).fit([("agree", "agree"), ("disagree", "disagree")] * 50)
        self.assertEqual(model.level_weight("a", "missing"), 0.0)

    def test_threshold_respects_precision(self):
        ps = [0.999] * 100 + [0.7] * 50 + [0.1] * 100
        thr = choose_threshold(ps, target_precision=0.99)
        self.assertGreaterEqual(thr["threshold"], 0.7)
        self.assertGreaterEqual(thr["exp_precision"], 0.99)


class ClusterTest(unittest.TestCase):
    def test_never_two_events_from_one_source(self):
        recs = compare.prepare([ev("a", "server", 0, 50.0, order_id="1"), ev("b", "server", 30, 50.0, order_id="2"),
                                ev("c", "pixel", 10, 50.0)])
        scored = [{"a": 0, "b": 2, "weight": 10.0, "posterior": 0.99},
                  {"a": 1, "b": 2, "weight": 9.0, "posterior": 0.99}]
        uf, edges, refused = cluster.constrained_merge(recs, cluster.UnionFind(3), scored, 0.9)
        self.assertEqual(uf.find(0), uf.find(2))
        self.assertNotEqual(uf.find(1), uf.find(2))
        self.assertEqual(len(refused), 1)

    def test_reload_collapses_but_different_orders_do_not(self):
        a = ev("a", "pixel", 0, 20.0, fbp="fb.1")
        b = ev("b", "pixel", 40, 20.0, fbp="fb.1")
        c = ev("c", "pixel", 60, 20.0, fbp="fb.1", order_id="9")
        d = ev("d", "pixel", 80, 20.0, fbp="fb.1", order_id="10")
        r = compare.prepare([a, b, c, d])
        self.assertTrue(compare.is_repeat(r[0], r[1]))
        self.assertFalse(compare.is_repeat(r[2], r[3]))  # conflicting order ids

    def test_end_to_end_small_stream(self):
        invoices = generate.load_invoices(limit=1500)
        events = generate.generate(invoices, profile.load(), seed=3)
        res = engine.reconcile([generate.public_view(e) for e in events])
        order_ts = {i["invoice"]: i["ts"] for i in invoices}
        m = metrics.evaluate(events, res["labels"], order_ts)
        self.assertGreater(m["f1"], 0.97)
        self.assertLess(abs(m["count_error"]), 0.02)
        for c in res["clusters"]:
            srcs = [e["source"] for e in res["recs"] if e["uid"] in set(c["members"])]
            # one event group per source; a group may only repeat itself (reload/retry)
            for s in set(srcs):
                if srcs.count(s) > 1:
                    self.assertIn(s, ("pixel", "bnpl"))
        base = metrics.evaluate(events, baselines.exact_event_id([generate.public_view(e) for e in events]), order_ts)
        self.assertGreater(base["count_error"], 0.3)


class PlanTest(unittest.TestCase):
    def test_meta_offline_suppressed_when_web_exists(self):
        ms = compare.prepare([ev("p", "pixel", 0, 50.0, order_id="7"), ev("s", "server", 5, 50.0, order_id="7"),
                              ev("c", "crm", 86400 * 3, 50.0, order_id="#INV-7")])
        can = plan.canonical(ms)
        self.assertEqual(can["order_key"], "7")
        self.assertTrue(can["event_id"].startswith("jr_"))
        meta = {a["uid"]: a for a in plan.destination_plan(ms, can)["meta"]}
        self.assertEqual(meta["s"]["action"], "send")
        self.assertEqual(meta["p"]["action"], "suppress")
        self.assertIn("offline", meta["c"]["reason"])

    def test_shared_event_id_is_deterministic(self):
        first = {"source": "pixel", "event_id": None, "ts": 1, "fbp": "x", "em": None}
        self.assertEqual(plan.shared_event_id("Purchase", "7", first), plan.shared_event_id("Purchase", "7", first))
        self.assertNotEqual(plan.shared_event_id("Purchase", "7", first), plan.shared_event_id("Purchase", "8", first))

    def test_native_counts(self):
        recs = [ev("p", "pixel", 0, 1.0, event_id="sh_1", order_id="1"),
                ev("s", "server", 1, 1.0, event_id="sh_1", order_id="1"),
                ev("c", "crm", 2, 1.0, event_id="crm-1", order_id="#1")]
        n = plan.native_counts(recs)
        self.assertEqual(n["meta"], 2)    # pixel+server merged, offline separate
        self.assertEqual(n["tiktok"], 1)
        self.assertEqual(n["google"], 2)  # '#1' is a different transaction_id string


if __name__ == "__main__":
    unittest.main()
