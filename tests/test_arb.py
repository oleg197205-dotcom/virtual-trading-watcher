import datetime as dt
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "watcher"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import arb_log  # noqa: E402
import arb_report  # noqa: E402

KR = {"error": [], "result": {
    "XXBTZUSD": {"b": ["100.0"], "a": ["100.2"]}, "XETHZUSD": {"b": ["10"], "a": ["10.01"]},
    "SOLUSD": {"b": ["1"], "a": ["1.001"]}, "XXRPZUSD": {"b": ["2"], "a": ["2.001"]},
    "XDGUSD": {"b": ["0.1"], "a": ["0.1001"]}, "LINKUSD": {"b": ["5"], "a": ["5.01"]},
    "AVAXUSD": {"b": ["7"], "a": ["7.01"]}}}


def fake_get(url):
    if "kraken" in url:
        return KR, 120
    sym = url.split("/products/")[1].split("-")[0]
    if sym == "BTC":
        return {"bid": "101.5", "ask": "101.6"}, 90  # 1.3% above Kraken ask
    return {"bid": "1", "ask": "1.001"}, 90


class ArbTest(unittest.TestCase):
    def test_collect_and_report(self):
        now = dt.datetime(2026, 12, 3, 10, 0, tzinfo=dt.timezone.utc)
        with mock.patch.object(arb_log, "_get", side_effect=fake_get):
            rows, errors = arb_log.collect(now)
        self.assertEqual(errors, [])
        self.assertEqual(len(rows), 7)
        with tempfile.TemporaryDirectory() as d:
            arb_log.append(rows, d, now)
            arb_log.append(rows, d, now)
            res = arb_report.report(arb_report.load(d))
        btc = res["coins"]["BTC"]
        self.assertEqual(btc["n"], 2)
        self.assertAlmostEqual(btc["maxGapPct"], (101.5 / 100.2 - 1) * 100, places=3)
        self.assertEqual(btc["maxDirection"], "Kraken→Coinbase")
        self.assertEqual(btc["over0.8%"], 2)

    def test_exchange_failure_keeps_going(self):
        def bad(url):
            if "coinbase" in url:
                raise RuntimeError("down")
            return KR, 100
        with mock.patch.object(arb_log, "_get", side_effect=bad):
            rows, errors = arb_log.collect()
        self.assertEqual(rows, [])
        self.assertTrue(errors)


if __name__ == "__main__":
    unittest.main()
