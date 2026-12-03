"""Weekly arbitrage report from state/arb/*.csv (virtual money, learning only).

For every 5-minute snapshot and coin there are two possible round trips:
  buy on Kraken at its ask, sell on Coinbase at its bid   -> gain = cb_bid / k_ask - 1
  buy on Coinbase at its ask, sell on Kraken at its bid   -> gain = k_bid / cb_ask - 1
The better of the two is the gross gap. It is compared with the fees of a round trip
(0.4% per side = 0.8%, and 0.1% per side = 0.2% for a cheap fee tier).

Usage: python tools/arb_report.py [state/arb] [--json out.json]
"""
from __future__ import annotations

import csv
import glob
import json
import os
import statistics
import sys

THRESHOLDS = [0.2, 0.4, 0.8]  # % round-trip fee levels


def load(folder):
    rows = []
    for p in sorted(glob.glob(os.path.join(folder, "*.csv"))):
        with open(p) as f:
            rows += list(csv.DictReader(f))
    return rows


def gap(r):
    kb, ka = float(r["kraken_bid"]), float(r["kraken_ask"])
    cb, ca = float(r["coinbase_bid"]), float(r["coinbase_ask"])
    a = (cb / ka - 1) * 100  # buy Kraken, sell Coinbase
    b = (kb / ca - 1) * 100  # buy Coinbase, sell Kraken
    return (a, "Kraken→Coinbase") if a >= b else (b, "Coinbase→Kraken")


def report(rows):
    by = {}
    for r in rows:
        g, d = gap(r)
        by.setdefault(r["sym"], []).append((r["ts"], g, d, int(r["kraken_ms"]), int(r["coinbase_ms"])))
    out = {"snapshots": len({r["ts"] for r in rows}),
           "from": min((r["ts"] for r in rows), default=None),
           "to": max((r["ts"] for r in rows), default=None), "coins": {}}
    for sym, xs in sorted(by.items()):
        gs = [x[1] for x in xs]
        best = max(xs, key=lambda x: x[1])
        out["coins"][sym] = {
            "n": len(xs),
            "medianGapPct": round(statistics.median(gs), 3),
            "maxGapPct": round(best[1], 3), "maxAt": best[0], "maxDirection": best[2],
            **{f"over{t}%": sum(1 for g in gs if g > t) for t in THRESHOLDS},
            "netAfter0.8%_sumPct": round(sum(g - 0.8 for g in gs if g > 0.8), 3),
            "medianFetchMs": [int(statistics.median(x[3] for x in xs)), int(statistics.median(x[4] for x in xs))],
        }
    return out


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    folder = args[0] if args else "state/arb"
    res = report(load(folder))
    print(json.dumps(res, indent=1, ensure_ascii=False))
    if "--json" in sys.argv:
        with open(sys.argv[sys.argv.index("--json") + 1], "w") as f:
            json.dump(res, f, indent=1, ensure_ascii=False)


if __name__ == "__main__":
    main()
