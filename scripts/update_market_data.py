#!/usr/bin/env python3
"""Fetch real, completed Kraken XBT/USD candles with strict freshness validation."""
import json
import math
import os
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

BASE = "https://api.kraken.com/0/public/"
OUT = Path(__file__).resolve().parents[1] / "data"


def iso(ts):
    return datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def fetch(endpoint, **params):
    url = BASE + endpoint + "?" + urlencode(params)
    last_error = None
    for attempt in range(3):
        try:
            req = Request(url, headers={"User-Agent": "BTCMarketFeed/1.0", "Accept": "application/json"})
            with urlopen(req, timeout=20) as response:
                obj = json.load(response)
            if not isinstance(obj, dict) or obj.get("error") or not isinstance(obj.get("result"), dict):
                raise ValueError(f"Invalid Kraken {endpoint} response: {obj.get('error') if isinstance(obj, dict) else obj}")
            return obj["result"]
        except Exception as exc:
            last_error = exc
            if attempt < 2:
                time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"Kraken {endpoint} unavailable: {last_error}")


def pair(result):
    data = [v for k, v in result.items() if k != "last"]
    if len(data) != 1:
        raise ValueError("Expected exactly one Kraken market")
    return data[0]


def candles(result, interval, now):
    seconds = interval * 60
    output = []
    for row in pair(result):
        if not isinstance(row, list) or len(row) < 8:
            raise ValueError("Invalid OHLCV row")
        start = int(row[0])
        if start + seconds > now - 5:
            continue  # Never include the forming candle.
        o, h, l, c, v = (float(row[k]) for k in (1, 2, 3, 4, 6))
        if not (all(map(math.isfinite, (o, h, l, c, v))) and 0 < l <= min(o, c) <= max(o, c) <= h and v >= 0):
            raise ValueError(f"Invalid prices at {start}")
        output.append({"start_utc": iso(start), "end_utc": iso(start + seconds),
                       "open": o, "high": h, "low": l, "close": c,
                       "volume_btc": v, "trades": int(row[7])})
    output.sort(key=lambda x: x["start_utc"])
    if len({x["start_utc"] for x in output}) != len(output):
        raise ValueError("Duplicate candles")
    return output


def validate(rows, interval, required, now):
    if len(rows) < required:
        raise ValueError(f"Insufficient {interval}-minute history: {len(rows)} vs {required}")
    starts = [int(datetime.fromisoformat(x["start_utc"].replace("Z", "+00:00")).timestamp())
              for x in rows[-required:]]
    seconds = interval * 60
    if any(y - x != seconds for x, y in zip(starts, starts[1:])):
        raise ValueError("Missing candles or nonconsecutive intervals")
    end = starts[-1] + seconds
    if end > now or now - end > seconds + 120:
        raise ValueError("Latest completed candle is stale or in the future")


def sma(close, count):
    return round(sum(close[-count:]) / count, 2) if len(close) >= count else None


def rsi(close, period=14):
    if len(close) <= period:
        return None
    changes = [y - x for x, y in zip(close, close[1:])]
    gain = sum(max(d, 0) for d in changes[:period]) / period
    loss = sum(max(-d, 0) for d in changes[:period]) / period
    for change in changes[period:]:
        gain = (gain * (period - 1) + max(change, 0)) / period
        loss = (loss * (period - 1) + max(-change, 0)) / period
    return round(100 - 100 / (1 + gain / loss), 2) if loss else (100.0 if gain else 50.0)


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = value if isinstance(value, str) else json.dumps(value, indent=2, allow_nan=False) + "\n"
    fd, temp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(payload)
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def build(now, ticker, h4, day, trade=None):
    last = float(ticker["c"][0])
    if not math.isfinite(last) or last <= 0:
        raise ValueError("Invalid ticker last price")
    quote_time, basis = iso(now), "retrieval_time_not_exchange_trade_time"
    if trade:
        trade_price, trade_time = trade
        if 0 <= now - trade_time <= 900 and abs(trade_price / last - 1) < .02:
            last, quote_time, basis = trade_price, iso(trade_time), "kraken_trade_execution_time"
    dclose = [x["close"] for x in day]
    hclose = [x["close"] for x in h4]
    return {
        "schema_version": 1, "exchange": "Kraken Spot", "market": "XBT/USD (BTC/USD)",
        "fetched_at_utc": iso(now),
        "quote": {"price_usd": round(last, 2), "price_timestamp_utc": quote_time,
                  "timestamp_basis": basis, "ticker_last_price_usd": float(ticker["c"][0])},
        "daily": {
            "completed_candles": len(day), "last_completed_candle": day[-1],
            "previous_completed_candle": day[-2],
            "last_completed_close_change_pct": round((dclose[-1] / dclose[-2] - 1) * 100, 2),
            "sma50_usd": sma(dclose, 50), "sma200_usd": sma(dclose, 200),
            "rsi14_wilder": rsi(dclose),
            "last_30_completed_high_usd": max(x["high"] for x in day[-30:]),
            "last_30_completed_low_usd": min(x["low"] for x in day[-30:])},
        "four_hour": {
            "completed_candles": len(h4), "last_completed_candle": h4[-1],
            "rsi14_wilder": rsi(hclose),
            "last_42_completed_high_usd": max(x["high"] for x in h4[-42:]),
            "last_42_completed_low_usd": min(x["low"] for x in h4[-42:]),
            "last_42_completed_volume_btc": round(sum(x["volume_btc"] for x in h4[-42:]), 4)},
        "data_quality": {"valid_4h_history_at_least_7_days": True,
                         "valid_daily_history_at_least_400_completed": True,
                         "missing_candles": False, "forming_candle_excluded": True,
                         "spot_etf_flow_data_included": False},
        "source_endpoints": [
            BASE + "OHLC?pair=XBTUSD&interval=240",
            BASE + "OHLC?pair=XBTUSD&interval=1440",
            BASE + "Ticker?pair=XBTUSD"]}


def summary(x):
    q, d, h = x["quote"], x["daily"], x["four_hour"]
    return f"""# BTC/USD market-data snapshot — Kraken Spot

**Collected:** {x['fetched_at_utc']} UTC
**Last observed price:** ${q['price_usd']:,.2f}
**Price timestamp:** {q['price_timestamp_utc']} UTC
**Timestamp basis:** `{q['timestamp_basis']}` (retrieval time is not a trade timestamp).

## Completed UTC daily candles
- Last candle: {d['last_completed_candle']['start_utc']} to {d['last_completed_candle']['end_utc']}
- Last close: ${d['last_completed_candle']['close']:,.2f}
- Change versus prior completed close: {d['last_completed_close_change_pct']:+.2f}%
- SMA50 / SMA200: ${d['sma50_usd']:,.2f} / ${d['sma200_usd']:,.2f}
- Wilder RSI(14): {d['rsi14_wilder']:.2f}
- Observed last 30-day high/low: ${d['last_30_completed_high_usd']:,.2f} / ${d['last_30_completed_low_usd']:,.2f}

## Completed four-hour candles
- Last candle: {h['last_completed_candle']['start_utc']} to {h['last_completed_candle']['end_utc']}
- Last close: ${h['last_completed_candle']['close']:,.2f}
- Wilder RSI(14): {h['rsi14_wilder']:.2f}
- Observed 7-day high/low: ${h['last_42_completed_high_usd']:,.2f} / ${h['last_42_completed_low_usd']:,.2f}
- Seven-day volume: {h['last_42_completed_volume_btc']:,.4f} BTC

## Raw traceable data
[latest.json](latest.json) · [4h.json](4h.json) · [daily.json](daily.json)

Source: Kraken public REST. The values are observed market data, not verified pivot levels or trading recommendations. **Reject snapshots older than 2 hours**, and verify the newest completed candle before reporting. ETF flows and macro events must be independently sourced.
"""


def main():
    started = time.time()
    h4_raw = fetch("OHLC", pair="XBTUSD", interval=240)
    day_raw = fetch("OHLC", pair="XBTUSD", interval=1440)
    ticker = pair(fetch("Ticker", pair="XBTUSD"))
    now = time.time()
    h4, day = candles(h4_raw, 240, now), candles(day_raw, 1440, now)
    validate(h4, 240, 42, now)
    validate(day, 1440, 450, now)
    trade = None
    try:
        trades = pair(fetch("Trades", pair="XBTUSD", count=1))
        if trades:
            trade = float(trades[-1][0]), float(trades[-1][2])
    except Exception as exc:
        print(f"Optional Kraken trades timestamp unavailable: {exc}", flush=True)
    x = build(now, ticker, h4, day, trade)
    write(OUT / "4h.json", {"exchange": "Kraken Spot", "interval_minutes": 240,
                            "fetched_at_utc": iso(now), "forming_candle_excluded": True,
                            "candles": h4[-60:]})
    write(OUT / "daily.json", {"exchange": "Kraken Spot", "interval_minutes": 1440,
                               "fetched_at_utc": iso(now), "forming_candle_excluded": True,
                               "candles": day[-450:]})
    write(OUT / "latest.json", x)
    write(OUT / "briefing.md", summary(x))
    print(f"Published market feed: {iso(now)}", flush=True)


if __name__ == "__main__":
    main()
