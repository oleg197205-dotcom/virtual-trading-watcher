"""Arbitrage check (virtual money, learning only, no trading).

Every watcher run fetches the best bid and ask for the same coins from Kraken and Coinbase at the
same moment (both requests start in parallel) and appends one line per coin to
state/arb/YYYY-MM-DD.csv. tools/arb_report.py later counts how often buying on one exchange and
selling on the other would have beaten the fees.

Columns: ts (UTC), sym, kraken_bid, kraken_ask, coinbase_bid, coinbase_ask, kraken_ms, coinbase_ms
(*_ms = how long each request took, to judge how simultaneous the two prices really are).
"""
from __future__ import annotations

import concurrent.futures as cf
import datetime as dt
import json
import os
import time
import urllib.request

COINS = ["BTC", "ETH", "SOL", "XRP", "DOGE", "LINK", "AVAX"]
KRAKEN_REQ = {"BTC": "XBTUSD", "ETH": "ETHUSD", "SOL": "SOLUSD", "XRP": "XRPUSD",
              "DOGE": "XDGUSD", "LINK": "LINKUSD", "AVAX": "AVAXUSD"}
# Kraken answers with its own names for some pairs
KRAKEN_KEYS = {"BTC": ("XXBTZUSD", "XBTUSD"), "ETH": ("XETHZUSD", "ETHUSD"), "SOL": ("SOLUSD",),
               "XRP": ("XXRPZUSD", "XRPUSD"), "DOGE": ("XDGUSD", "XXDGZUSD"), "LINK": ("LINKUSD",),
               "AVAX": ("AVAXUSD",)}
UA = {"User-Agent": "Mozilla/5.0 paper-trading-watcher/1.0"}
HEADER = "ts,sym,kraken_bid,kraken_ask,coinbase_bid,coinbase_ask,kraken_ms,coinbase_ms\n"


def _get(url: str):
    t0 = time.monotonic()
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=15) as r:
        data = json.loads(r.read().decode())
    return data, int((time.monotonic() - t0) * 1000)


def kraken_quotes():
    url = "https://api.kraken.com/0/public/Ticker?pair=" + ",".join(KRAKEN_REQ[c] for c in COINS)
    j, ms = _get(url)
    if j.get("error"):
        raise RuntimeError(f"kraken: {j['error']}")
    res = j["result"]
    out = {}
    for c in COINS:
        for k in KRAKEN_KEYS[c]:
            if k in res:
                out[c] = (float(res[k]["b"][0]), float(res[k]["a"][0]), ms)
                break
    return out


def coinbase_quote(sym: str):
    j, ms = _get(f"https://api.exchange.coinbase.com/products/{sym}-USD/ticker")
    return sym, (float(j["bid"]), float(j["ask"]), ms)


KRAKEN_EUR_REQ = {"BTC": "XBTEUR", "ETH": "ETHEUR", "SOL": "SOLEUR", "XRP": "XRPEUR", "DOGE": "XDGEUR",
                  "LINK": "LINKEUR", "AVAX": "AVAXEUR"}
KRAKEN_EUR_KEYS = {"BTC": ("XXBTZEUR", "XBTEUR"), "ETH": ("XETHZEUR", "ETHEUR"), "SOL": ("SOLEUR",),
                   "XRP": ("XXRPZEUR", "XRPEUR"), "DOGE": ("XDGEUR", "XXDGZEUR"), "LINK": ("LINKEUR",), "AVAX": ("AVAXEUR",)}
EXTRA_HEADER = "ts,exchange,sym,quote,bid,ask,ms\n"


def kraken_eur():
    j, ms = _get("https://api.kraken.com/0/public/Ticker?pair=" + ",".join(KRAKEN_EUR_REQ[c] for c in COINS))
    if j.get("error"):
        raise RuntimeError(f"kraken eur: {j['error']}")
    out = {}
    for c in COINS:
        for k in KRAKEN_EUR_KEYS[c]:
            if k in j["result"]:
                out[c] = (float(j["result"][k]["b"][0]), float(j["result"][k]["a"][0]), ms)
                break
    return "kraken", "EUR", out


def bitvavo():
    j, ms = _get("https://api.bitvavo.com/v2/ticker/book")
    out = {}
    for t in j:
        base, _, quote = t.get("market", "").partition("-")
        if quote == "EUR" and base in COINS and t.get("bid") and t.get("ask"):
            out[base] = (float(t["bid"]), float(t["ask"]), ms)
    return "bitvavo", "EUR", out


def bitstamp_one(sym):
    j, ms = _get(f"https://www.bitstamp.net/api/v2/ticker/{sym.lower()}usd/")
    return sym, (float(j["bid"]), float(j["ask"]), ms)


def collect_extra(now: dt.datetime):
    """Bitstamp (USD), Bitvavo (EUR) and Kraken EUR prices, all fetched in parallel."""
    errors, rows = [], []
    ts = now.replace(microsecond=0).isoformat().replace("+00:00", "Z")
    with cf.ThreadPoolExecutor(max_workers=len(COINS) + 2) as ex:
        fut = [ex.submit(kraken_eur), ex.submit(bitvavo)]
        fbs = [ex.submit(bitstamp_one, c) for c in COINS]
        for f in fut:
            try:
                exch, quote, q = f.result()
                for c, (b, a, ms) in q.items():
                    rows.append(f"{ts},{exch},{c},{quote},{b},{a},{ms}\n")
            except Exception as e:  # noqa: BLE001
                errors.append(str(e)[:200])
        for f in fbs:
            try:
                c, (b, a, ms) = f.result()
                rows.append(f"{ts},bitstamp,{c},USD,{b},{a},{ms}\n")
            except Exception as e:  # noqa: BLE001
                errors.append(f"bitstamp: {str(e)[:150]}")
    return rows, errors


def collect(now: dt.datetime | None = None):
    """Fetch both exchanges in parallel. Returns (rows, errors)."""
    now = now or dt.datetime.now(dt.timezone.utc)
    errors = []
    with cf.ThreadPoolExecutor(max_workers=len(COINS) + 1) as ex:
        fk = ex.submit(kraken_quotes)
        fcb = [ex.submit(coinbase_quote, c) for c in COINS]
        try:
            kr = fk.result()
        except Exception as e:  # noqa: BLE001
            kr = {}
            errors.append(f"kraken: {e}")
        cb = {}
        for f in fcb:
            try:
                s, q = f.result()
                cb[s] = q
            except Exception as e:  # noqa: BLE001
                errors.append(f"coinbase: {e}")
    ts = now.replace(microsecond=0).isoformat().replace("+00:00", "Z")
    rows = []
    for c in COINS:
        if c in kr and c in cb:
            kb, ka, kms = kr[c]
            cbb, cba, cms = cb[c]
            rows.append(f"{ts},{c},{kb},{ka},{cbb},{cba},{kms},{cms}\n")
    return rows, errors


def append(rows: list, folder: str, now: dt.datetime):
    if not rows:
        return None
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, now.strftime("%Y-%m-%d") + ".csv")
    new = not os.path.exists(path)
    with open(path, "a") as f:
        if new:
            f.write(HEADER)
        f.writelines(rows)
    return path


def run(folder: str | None = None):
    folder = folder or os.environ.get("ARB_DIR", "state/arb")
    now = dt.datetime.now(dt.timezone.utc)
    rows, errors = collect(now)
    path = append(rows, folder, now)
    try:
        xrows, xerr = collect_extra(now)
        errors += xerr
        if xrows:
            xp = os.path.join(folder, "extra-" + now.strftime("%Y-%m-%d") + ".csv")
            new = not os.path.exists(xp)
            with open(xp, "a") as f:
                if new:
                    f.write(EXTRA_HEADER)
                f.writelines(xrows)
    except Exception as e:  # noqa: BLE001
        errors.append(f"extra: {e}")
    for e in errors:
        print("arb:", e)
    print(f"arb: {len(rows)} rows -> {path}")


if __name__ == "__main__":
    run()
