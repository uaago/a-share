from datetime import date, timedelta
from urllib.parse import parse_qs, urlsplit
import unittest
from unittest.mock import patch

from .providers import (_fetch_csindex_perf_history, _fetch_em_kline, _fetch_tencent_kline,
                        _pe_history, collect_index_snapshots, price_windows)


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
    def test_history_timeout_retries_disjoint_periods(self, get):
        def respond(url, **options):
            if options["retries"] == 1:
                raise TimeoutError()
            params = parse_qs(urlsplit(url).query)
            start, end = (date.fromisoformat(params[key][0]) for key in ("startDate", "endDate"))
            return {"data": [(start, end)]}
        get.side_effect = respond
        spans, _ = _fetch_csindex_perf_history("930955", 1850)
        self.assertGreater(len(spans), 1)
        self.assertEqual((spans[-1][1]-spans[0][0]).days, 1850)
        for prev, cur in zip(spans, spans[1:]):
            self.assertEqual(cur[0] - prev[1], timedelta(days=1))

    def test_pe_history_requires_coverage_and_unique_consistent_observations(self):
        rows = [{"tradeDate": d, "peg": p} for d, p, _ in self.bars]
        ordered = _pe_history(rows[::-1]+rows[:1], 250, 365)
        self.assertEqual(len(ordered), len(rows))
        self.assertEqual(ordered[0][0], rows[0]["tradeDate"])
        for incomplete in (rows[:10], rows[:80]+rows[107:], rows+[{**rows[0], "peg": 22}]):
            with self.assertRaises(ValueError):
                _pe_history(incomplete, 250, 365)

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

    @patch("monitor.providers._fetch_tencent_snapshots", return_value=({}, ""))
    @patch("monitor.providers._fetch_kline_resilient")
    def test_moving_averages_and_prior_close_use_exact_sessions(self, fetch, _):
        config = [{"secid": "1.515450", "name": "南方红利50"}]
        bars = [(d, 1 + i/1000, 0) for i, (d, _, _) in enumerate(self.bars[-260:])]
        fetch.return_value = (bars, "source")
        row = collect_index_snapshots(config)[0][0]
        self.assertEqual((row.ma180, row.ma20, row.close_5d_ago), (1.1695, 1.2495, 1.254))
        fetch.return_value = (bars[-179:], "source")
        self.assertIsNone(collect_index_snapshots(config)[0][0].ma180)
