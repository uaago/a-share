import json
import unittest
from datetime import date, timedelta

from .rotation import paired, parse_nav, pe_position, summarize_returns


class RotationTests(unittest.TestCase):
    def test_series_is_code_checked_and_includes_distributions(self):
        points = [{"x": index * 86400000, "equityReturn": 0, "y": 1.0} for index in range(121)]
        points[-2].update(equityReturn=10)
        points[-1].update(equityReturn=-5, y=0.7)
        raw = 'var fS_code="000001"; var Data_netWorthTrend = ' + json.dumps(points) + ';'
        with self.assertRaises(ValueError):
            parse_nav(raw, "000002")
        result = summarize_returns(parse_nav(raw, "000001"))
        self.assertEqual(result["drawdown"], -5)
        self.assertEqual(result["gain"], 4.5)
        self.assertEqual(len(result["line"]), 41)
        self.assertNotIn("drawdown", summarize_returns({("a", "b"): 1.3}))

    def test_compare_identical_intervals_only(self):
        one = {(n, n + 1): n for n in range(60)}
        other = {key: -value for key, value in one.items()}
        self.assertEqual(paired(one, other)["value"], -1)
        self.assertIsNone(paired(one, dict.fromkeys(one, 0)))
        other[(57, 60)] = other.pop((59, 60))
        self.assertIsNone(paired(one, other))

    def test_percentile_sorts_by_day_and_requires_long_history(self):
        series = [((date(2021, 1, 1) + timedelta(days=n * 7)).isoformat(), 151 - n)
                  for n in range(150)]
        self.assertEqual(pe_position(series[::-1])["rank"], 0.667)
        with self.assertRaises(ValueError):
            pe_position(series[:105])
