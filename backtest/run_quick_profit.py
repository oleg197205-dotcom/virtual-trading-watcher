"""Quick-profit idea (Oleg, 03.12.2026), virtual money, learning only.

Buy a coin that is rising (24h change >= E%, last hour up), sell as soon as it is +T% (take profit),
or at -S% (stop), or after H hours. Fee 0.4% per side (0.8% per round trip), also 0.1%.
15% of the book per coin, up to 3 coins, one entry per hour, 3-day pause per coin after a loss only.
If take profit and stop are both touched inside the same hour, the stop is assumed (cautious).
Same 40 Coinbase coins and hourly candles as run_hype_thresholds.py.
"""
from __future__ import annotations
import datetime as dt, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import run_backtests as rb  # noqa
import run_hype_thresholds as ht  # noqa


def simulate(data, E, T, S, H, fee):
    idx = {c: {b[0]: i for i, b in enumerate(bars)} for c, bars in data.items()}
    times = sorted({b[0] for bars in data.values() for b in bars})
    cash, pos, cooldown, trades = 10_000.0, {}, {}, []
    for t in times:
        for c in list(pos):
            i = idx[c].get(t)
            if i is None:
                continue
            _, o, h, l, cl, _ = data[c][i]
            p = pos[c]
            stop, tp = p["entry"] * (1 - S / 100), p["entry"] * (1 + T / 100)
            px = why = None
            if l <= stop:
                px, why = (stop if o > stop else o), "stop"
            elif h >= tp:
                px, why = (tp if o < tp else o), "profit"
            elif i - p["i0"] >= H:
                px, why = cl, "time"
            if px is None:
                continue
            got = p["qty"] * px * (1 - fee)
            cash += got
            trades.append({"t1": t, "pnl": got - p["cost"], "why": why})
            if got < p["cost"]:
                cooldown[c] = t + 3 * 86400
            del pos[c]
        if len(pos) >= 3:
            continue
        equity = cash + sum(p["qty"] * (data[c][idx[c][t]][4] if t in idx[c] else p["entry"]) for c, p in pos.items())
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
            if ch24 >= E and ch1 > 0 and vol >= ht.MIN_VOL_USD and (best is None or ch24 > best[1]):
                best = (c, ch24, i)
        if best:
            c, _, i = best
            cost = min(equity * 0.15, cash)
            if cost >= 100:
                px = data[c][i][4]
                cash -= cost
                pos[c] = {"qty": cost * (1 - fee) / px, "entry": px, "i0": i, "cost": cost}
    final = cash + sum(p["qty"] * data[c][-1][4] for c, p in pos.items())
    return final, trades


def summ(final, trades):
    by = {}
    for tr in trades:
        y = dt.datetime.fromtimestamp(tr["t1"], dt.timezone.utc).year
        by[y] = round(by.get(y, 0) + tr["pnl"])
    return {"final": round(final), "trades": len(trades),
            "profitExits": sum(1 for x in trades if x["why"] == "profit"),
            "stopExits": sum(1 for x in trades if x["why"] == "stop"),
            "timeExits": sum(1 for x in trades if x["why"] == "time"),
            "winRate": round(100 * sum(1 for x in trades if x["pnl"] > 0) / max(1, len(trades)), 1),
            "byYear": by}


def main():
    data = ht.load_all()
    res = {}
    for fee in (0.004, 0.001):
        for E in (2, 5):
            for T in (2, 3, 4):
                for S in (2, 4, 8):
                    k = f"fee{fee*100:g}%_entry{E}%_take{T}%_stop{S}%"
                    res[k] = summ(*simulate(data, E, T, S, 48, fee))
                    print(k, res[k], flush=True)
    with open(os.path.join(rb.HERE, "results-quick-profit.json"), "w") as f:
        json.dump(res, f, indent=1)


if __name__ == "__main__":
    main()
