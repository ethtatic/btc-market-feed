import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from update_market_data import candles, validate, sma, rsi, build


class MarketDataTests(unittest.TestCase):
    def test_forming_candle_excluded(self):
        p = 4 * 3600
        rows = [[i * p, "100", "120", "90", "110", "105", "2", 10] for i in range(5)]
        self.assertEqual(len(candles({"XXBTZUSD": rows, "last": 1}, 240, 4 * p + 100)), 4)

    def test_missing_candle_fails(self):
        p = 4 * 3600
        rows = [[i * p, "100", "120", "90", "110", "105", "2", 10] for i in (0, 1, 3, 4)]
        result = candles({"XXBTZUSD": rows}, 240, 6 * p + 10)
        with self.assertRaisesRegex(ValueError, "Missing candles"):
            validate(result, 240, 4, 5 * p + 10)

    def test_sma(self):
        self.assertEqual(sma([1, 2, 3, 4], 2), 3.5)
        self.assertIsNone(sma([1, 2], 3))

    def test_rsi(self):
        self.assertEqual(rsi(list(range(30))), 100.0)
        self.assertEqual(rsi([10] * 30), 50.0)

    def test_quote_timestamp_basis(self):
        p = 86400
        now = p * 500
        rows = [
            {"start_utc": "2026-01-01T00:00:00Z",
             "end_utc": "2026-01-02T00:00:00Z", "open": 99., "high": 110.,
             "low": 90., "close": 100., "volume_btc": 1.}
        ] * 450
        four = rows[-60:]
        result = build(now, {"c": ["100.0"]}, four, rows)
        self.assertEqual(result["quote"]["timestamp_basis"], "retrieval_time_not_exchange_trade_time")


if __name__ == "__main__":
    unittest.main()
