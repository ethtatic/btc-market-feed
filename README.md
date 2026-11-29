# BTC/USD market feed

This repository publishes timestamped public Kraken XBT/USD (BTC/USD) spot data for an evidence-first daily tactical briefing. It does not access a Kraken account, place trades, or require exchange credentials.

## Files produced by the scheduled collector

- `data/briefing.md`: readable summary and data provenance.
- `data/latest.json`: latest quote, computed daily and 4H indicators and data-quality flags.
- `data/4h.json`: 60 actual completed four-hour OHLCV candles.
- `data/daily.json`: 450 actual completed daily OHLCV candles.

The collector uses Kraken's public REST OHLC, Ticker and optional Trades endpoints. Calculations include Wilder RSI(14) and SMA50/SMA200; no market levels or candles are invented. The current forming candle is excluded, intervals are validated for gaps, and outdated results must be rejected.

### Running

Open **Actions → Update BTC/USD market feed → Run workflow**. On success, inspect `data/briefing.md` and the `fetched_at_utc` field in `data/latest.json`. The workflow is also scheduled hourly. GitHub may delay scheduled runs.

The published feed must be checked for freshness (**prefer less than 2 hours**) before a ChatGPT briefing uses it. Browser caching can make accessible URLs stale. The GitHub connection must be tested separately to confirm that scheduled ChatGPT tasks can access fresh versions.

**No API keys are needed.** This repository contains only public market data. ETF flows and the macro calendar are deliberately not included: the daily briefing must independently verify those from primary sources.

Sources: [Kraken OHLC](https://docs.kraken.com/api/docs/rest-api/get-ohlc-data), [Kraken Ticker](https://docs.kraken.com/api/docs/rest-api/get-ticker-information), [Kraken Recent Trades](https://docs.kraken.com/api/docs/rest-api/get-recent-trades).
