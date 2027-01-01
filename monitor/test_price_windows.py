from datetime import date, timedelta
import unittest
from unittest.mock import patch

from .providers import _fetch_em_kline, _fetch_tencent_kline, price_windows


class PriceWindowTests(unittest.TestCase):
    def setUp(self):
        end = date(2026, 12, 31)
        dates = [end - timedelta(days=n) for n in range(390)]
        dates = [d for d in reversed(dates) if d.weekday() < 5]
        self.bars = [(d.isoformat(), 1.25, 1) for d in dates]

    def test_calendar_window_excludes_boundary_and_uses_full_precision_mean(self):
        self.bars[-261] = ("2026-01-01", 9.0, 1)
        self.bars[-260] = ("2026-01-02", 1.0, 1)
        self.bars[-2] = ("2026-12-30", 1.5, 1)
        mean, bias, r = price_windows(self.bars)
        self.assertEqual(mean, 1.251)
        self.assertEqual(bias, -0.08)
        self.assertEqual((r["count"], r["start"], r["low"], r["high"], r["position_pct"]),
                         (260, "2026-01-02", 1, 1.5, 50))

    def test_partial_flat_duplicate_and_gapped_histories(self):
        self.assertEqual(price_windows(self.bars[-249:]), (None, None, None))
        self.assertEqual(price_windows(self.bars), (1.25, 0, None))
        self.assertEqual(price_windows(self.bars + self.bars[-1:]), (None, None, None))
        self.assertEqual(price_windows(self.bars[:-20]+self.bars[-1:]), (None, None, None))
        self.bars[-1] = ("2026-12-31", 1.35, 1)
        self.assertIsNone(price_windows(self.bars[-250:])[2])

    @patch("monitor.providers.http_get_json")
    def test_dividend_etfs_never_mix_unadjusted_bars_into_ranges(self, get):
        for code in ("515100", "515450"):
            ticker = "sh" + code
            get.return_value = {"data": {ticker: {"day": [["2026-01-02", 1, 2, 3, 4, 5]]}}}
            self.assertEqual(_fetch_tencent_kline(ticker)[0], [])
            get.return_value = {"data": {"klines": ["2026-01-02,1.5,10000"]}}
            rows, url = _fetch_em_kline("1."+code)
            self.assertIn("fqt=1", url)
            self.assertEqual(rows[0][1], 1.5)
