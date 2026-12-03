"""Funding-rate observation (virtual money, learning only, no trading).

Once an hour the watcher records the funding rate of Kraken's perpetual futures for the main coins
into state/funding/YYYY-MM.csv. Funding is what holders of a long futures position pay to holders
of a short one (or the other way round when negative). The idea being tested ("cash and carry"):
buy the coin and at the same time sell the same amount as a futures contract, so the price moves
cancel out, and collect the funding payments.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import urllib.request

SYMBOLS = {"PF_XBTUSD": "BTC", "PF_ETHUSD": "ETH", "PF_SOLUSD": "SOL", "PF_XRPUSD": "XRP",
           "PF_DOGEUSD": "DOGE", "PF_LINKUSD": "LINK", "PF_AVAXUSD": "AVAX"}
HEADER = "ts,sym,funding_abs,funding_rel,predicted_abs,mark_price\n"


def fetch():
    req = urllib.request.Request("https://futures.kraken.com/derivatives/api/v3/tickers",
                                 headers={"User-Agent": "Mozilla/5.0 paper-trading-watcher/1.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode())["tickers"]


def run(folder: str = "state/funding", now: dt.datetime | None = None):
    now = now or dt.datetime.now(dt.timezone.utc)
    if now.minute >= 5:  # the watcher runs every 5 minutes; keep one row per coin per hour
        return
    rows = []
    ts = now.replace(second=0, microsecond=0).isoformat().replace("+00:00", "Z")
    for t in fetch():
        sym = SYMBOLS.get(t.get("symbol"))
        if not sym or t.get("markPrice") in (None, 0):
            continue
        fr = float(t.get("fundingRate") or 0)
        rows.append(f"{ts},{sym},{fr},{fr / float(t['markPrice'])},{t.get('fundingRatePrediction')},{t['markPrice']}\n")
    if not rows:
        return
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, now.strftime("%Y-%m") + ".csv")
    new = not os.path.exists(path)
    with open(path, "a") as f:
        if new:
            f.write(HEADER)
        f.writelines(rows)
    print(f"funding: {len(rows)} rows -> {path}")


if __name__ == "__main__":
    run()
