"""Hype book: does buying earlier (+5% in 24h) beat waiting for +15%? (virtual money, learning only)

Same rules as the live hype book, only the entry threshold changes:
  entry: 24h change >= X%, last hour still up, coin not held and not in its 3-day cooldown,
         at most 3 coins at once, 15% of the book per coin, at most one entry per hour
  exit:  stop -12%; once the coin is +10% from entry the stop trails 15% below its high;
         sell after 7 days in any case. Fee 0.6% per side (as in the live book), also 0.1%.
Data: Coinbase hourly candles, about 35 coins (BTC, ETH, SOL excluded as in the live book).
Caveat: the list is today's Coinbase coins, so coins that died and were delisted are missing.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import run_backtests as rb  # noqa: E402

UNIVERSE = ["XRP", "DOGE", "AVAX", "LINK", "ADA", "DOT", "LTC", "BCH", "UNI", "AAVE", "NEAR", "ATOM",
            "FIL", "ICP", "ARB", "OP", "SUI", "APT", "INJ", "SEI", "TIA", "RENDER", "FET", "PEPE",
            "SHIB", "BONK", "WIF", "ALGO", "QNT", "HBAR", "XLM", "ETC", "CRV", "GRT", "SAND", "MANA",
            "IMX", "STX", "LDO", "ONDO"]
THRESHOLDS = [5, 7.5, 10, 15, 20, 30]
MIN_VOL_USD = 1_000_000  # Coinbase-only 24h volume (a fraction of world volume)


def load_all():
    data = {}
    for c in UNIVERSE:
        try:
            bars = rb.candles(c, 3600)
        except Exception as e:  # noqa: BLE001
            print("skip", c, e, file=sys.stderr)
            continue
        if len(bars) > 500:
            data[c] = bars
    return data


def simulate(data, thr, fee, start_equity=10_000.0):
    # index bars by time
    idx = {c: {b[0]: i for i, b in enumerate(bars)} for c, bars in data.items()}
    times = sorted({b[0] for bars in data.values() for b in bars})
    cash = start_equity
    pos = {}  # coin -> dict(qty, entry, stop, high, i0, t0)
    cooldown = {}
    trades = []
    for t in times:
        # exits first
        for c in list(pos):
            i = idx[c].get(t)
            if i is None:
                continue
            _, o, h, l, cl, _ = data[c][i]
            p = pos[c]
            exit_px, why = None, None
            if l <= p["stop"]:
                exit_px, why = (p["stop"] if o > p["stop"] else o), "stop"
            elif i - p["i0"] >= 168:
                exit_px, why = cl, "time"
            if exit_px is None:
                p["high"] = max(p["high"], h)
                if p["high"] >= p["entry"] * 1.10:
                    p["stop"] = max(p["stop"], p["high"] * 0.85)
                continue
            proceeds = p["qty"] * exit_px * (1 - fee)
            cash += proceeds
            trades.append({"coin": c, "t0": p["t0"], "t1": t, "pnl": proceeds - p["cost"],
                           "pct": (proceeds / p["cost"] - 1) * 100, "why": why})
            cooldown[c] = t + 3 * 86400
            del pos[c]
        # one entry per hour
        if len(pos) >= 3:
            continue
        equity = cash + sum(p["qty"] * data[c][idx[c][t]][4] if t in idx[c] else p["qty"] * p["entry"]
                            for c, p in pos.items())
        best = None
        for c, bars in data.items():
            if c in pos or cooldown.get(c, 0) > t:
                continue
            i = idx[c].get(t)
            if i is None or i < 25:
                continue
            cl = bars[i][4]
            ch24 = (cl / bars[i - 24][4] - 1) * 100
            ch1 = (cl / bars[i - 1][4] - 1) * 100
            vol = sum(bars[j][5] * bars[j][4] for j in range(i - 23, i + 1))
            if ch24 >= thr and ch1 > 0 and vol >= MIN_VOL_USD:
                if best is None or ch24 > best[1]:
                    best = (c, ch24, i)
        if best:
            c, _, i = best
            cost = min(equity * 0.15, cash)
            if cost >= 100:
                px = data[c][i][4]
                qty = cost * (1 - fee) / px
                cash -= cost
                pos[c] = {"qty": qty, "entry": px, "stop": px * 0.88, "high": px, "i0": i, "t0": t, "cost": cost}
    final = cash + sum(p["qty"] * data[c][-1][4] for c, p in pos.items())
    return final, trades


def summary(final, trades, start=10_000.0):
    by_year = {}
    for tr in trades:
        y = dt.datetime.fromtimestamp(tr["t1"], dt.timezone.utc).year
        by_year[y] = round(by_year.get(y, 0) + tr["pnl"], 0)
    wins = [t for t in trades if t["pnl"] > 0]
    return {"final": round(final, 0), "returnPct": round((final / start - 1) * 100, 1), "trades": len(trades),
            "winRate": round(100 * len(wins) / max(1, len(trades)), 1),
            "avgTradePct": round(sum(t["pct"] for t in trades) / max(1, len(trades)), 2),
            "best": round(max((t["pct"] for t in trades), default=0), 1),
            "worst": round(min((t["pct"] for t in trades), default=0), 1),
            "exits": {w: sum(1 for t in trades if t["why"] == w) for w in ("stop", "time")},
            "pnlByYear": by_year}


def main():
    data = load_all()
    res = {"coins": sorted(data), "years": round(max(len(b) for b in data.values()) / 8760, 2), "runs": {}}
    for fee in (0.006, 0.001):
        for thr in THRESHOLDS:
            final, trades = simulate(data, thr, fee)
            res["runs"][f"fee{fee*100:g}%_entry{thr:g}%"] = summary(final, trades)
    # buy and hold all coins equally, for comparison
    start_t = max(b[0][0] for b in data.values())
    hold = 0.0
    for c, bars in data.items():
        first = next(b for b in bars if b[0] >= start_t)
        hold += (10_000 / len(data)) * bars[-1][4] / first[4]
    res["buyHoldAllEqual_fromCommonStart"] = round(hold, 0)
    print(json.dumps(res, indent=1, ensure_ascii=False))
    with open(os.path.join(rb.HERE, "results-hype-thresholds.json"), "w") as f:
        json.dump(res, f, indent=1, ensure_ascii=False)


if __name__ == "__main__":
    main()
