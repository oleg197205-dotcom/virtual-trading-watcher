"""Cash-and-carry on funding rates, from Kraken Futures history (virtual money, learning only).

Position: buy the coin (spot) and sell the same amount of its perpetual future. Price moves cancel;
the position earns the funding rate when it is positive (longs pay shorts) and pays it when negative.
Capital: half buys the coin, half is the margin for the short, so the return on capital is half
the funding earned on the position size.
Costs per round trip (open + close): spot 0.4% x 2 + futures 0.05% x 2 = 0.9% of the position.
Variants: always on; and "only when it pays": open when the funding of the last 7 days annualised
is above a threshold, close when it falls below zero.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import statistics
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
SYMBOLS = {"PF_XBTUSD": "BTC", "PF_ETHUSD": "ETH", "PF_SOLUSD": "SOL", "PF_XRPUSD": "XRP",
           "PF_DOGEUSD": "DOGE", "PF_LINKUSD": "LINK", "PF_AVAXUSD": "AVAX"}
ROUND_TRIP = 0.009


def history(sym):
    url = f"https://futures.kraken.com/derivatives/api/v4/historicalfundingrates?symbol={sym}"
    for i in range(4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 paper-trading-backtest/1.0"})
            with urllib.request.urlopen(req, timeout=60) as r:
                rates = json.loads(r.read().decode())["rates"]
            return [(dt.datetime.fromisoformat(x["timestamp"].replace("Z", "+00:00")), float(x["relativeFundingRate"])) for x in rates]
        except Exception as e:  # noqa: BLE001
            print("retry", sym, e)
            time.sleep(3 + 3 * i)
    return []


def simulate(rows, on_thr=None):
    """Returns total return on capital (fraction) and number of round trips."""
    if len(rows) < 200:
        return None
    per_day = len(rows) / max(1e-9, (rows[-1][0] - rows[0][0]).total_seconds() / 86400)
    win = max(1, int(per_day * 7))
    held, earned, trips, hours_on = on_thr is None, 0.0, 0, 0
    if held:
        earned -= ROUND_TRIP / 2  # entry
        trips = 1
    for i, (_, r) in enumerate(rows):
        if on_thr is not None and i >= win:
            avg = statistics.fmean(x[1] for x in rows[i - win:i]) * per_day * 365
            if not held and avg > on_thr:
                held, earned, trips = True, earned - ROUND_TRIP / 2, trips + 1
            elif held and avg < 0:
                held, earned = False, earned - ROUND_TRIP / 2
        if held:
            earned += r
            hours_on += 1
    if held:
        earned -= ROUND_TRIP / 2
    years = (rows[-1][0] - rows[0][0]).total_seconds() / (365 * 86400)
    return {"onCapitalPct": round(earned / 2 * 100, 2), "perYearOnCapitalPct": round(earned / 2 / years * 100, 2),
            "trips": trips, "timeInPct": round(100 * hours_on / len(rows), 1)}


def main():
    res = {}
    for sym, coin in SYMBOLS.items():
        rows = sorted(history(sym))
        if not rows:
            res[coin] = {"error": "no data"}
            continue
        years = (rows[-1][0] - rows[0][0]).total_seconds() / (365 * 86400)
        per_day = len(rows) / max(1e-9, years * 365)
        by_year = {}
        for t, r in rows:
            by_year.setdefault(t.year, []).append(r)
        res[coin] = {
            "from": rows[0][0].date().isoformat(), "to": rows[-1][0].date().isoformat(), "points": len(rows),
            "paymentsPerDay": round(per_day, 1),
            "fundingPerYearPctOfPosition": {y: round(sum(v) * 100 * (365 * per_day / len(v)), 2) for y, v in sorted(by_year.items())},
            "negativeSharePct": round(100 * sum(1 for _, r in rows if r < 0) / len(rows), 1),
            "alwaysOn": simulate(rows),
            "onlyWhenAbove10pctYear": simulate(rows, 0.10),
            "onlyWhenAbove20pctYear": simulate(rows, 0.20),
        }
        print(coin, json.dumps(res[coin]), flush=True)
    with open(os.path.join(HERE, "results-funding.json"), "w") as f:
        json.dump(res, f, indent=1)


if __name__ == "__main__":
    main()
