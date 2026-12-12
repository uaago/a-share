import json
import unittest
from datetime import date, timedelta
from unittest.mock import patch

from .providers import _sw_five_day_shares, SHENWAN_31_INDUSTRIES
from .valuation import compare, parse_index, weekly_stats


DAY = date(2026, 2, 27)


def series():
    return {DAY - timedelta(weeks=i): 10 + i / 100 for i in range(140)}


def sample():
    detail = {
        "index_code": "930955", "trade_date": DAY.isoformat(), "pe_ttm": 10,
        "pb": 1.1, "dividend_yield_ttm": 4.5, "percentiles": [
            {"metric": "pb", "window_key": "3y", "sample_size": 700, "pct": 81.21},
            {"metric": "dividend_yield_ttm", "window_key": "3y", "sample_size": 600, "pct": 20},
            {"metric": "pb", "window_key": "5y", "sample_size": 500, "pct": 98},
        ],
    }
    return {"detail": detail, "history": {"series": [
        {"trade_date": day.isoformat(), "value": value} for day, value in series().items()
    ]}}


def parse(data, today=DAY):
    return parse_index(json.dumps(data, separators=(",", ":")), "low", today)


class ValuationTests(unittest.TestCase):
    def test_weekly_alignment_ties_and_gaps(self):
        prices = {day: 10 for day in series()}
        prices[DAY - timedelta(days=1)] = 100
        stats = weekly_stats(prices)
        self.assertEqual(stats["n"], 140)
        self.assertEqual(stats["rank"], 50)
        self.assertIsNone(weekly_stats(dict(list(prices.items())[:80])))
        self.assertIsNone(weekly_stats({day: x for day, x in prices.items() if (DAY-day).days not in range(60, 105)}))

    def test_parser_limits_samples(self):
        asset, history = parse(sample())
        self.assertEqual(len(history), 140)
        self.assertEqual(asset["pb_rank"], 81.21)
        self.assertEqual(asset["dy_rank"], 20)
        self.assertIsNone(asset["five"]["pb"])
        self.assertLess(asset["rank"], 1)

    def test_bad_code_day_inconsistent_quote_and_duplicate(self):
        for key, value in (("index_code", "000688"), ("pe_ttm", 12), ("trade_date", "2026-03-01")):
            data = sample()
            data["detail"][key] = value
            with self.assertRaises(ValueError):
                parse(data)
        data = sample()
        data["history"]["series"].append({"trade_date": DAY.isoformat(), "value": 12})
        with self.assertRaises(ValueError):
            parse(data)
        with self.assertRaises(ValueError):
            parse(sample(), DAY + timedelta(days=6))

    def test_real_yield_uses_same_day_earnings_not_dividends(self):
        low = parse(sample())
        other = {day: 20 for day in series()}
        other.pop(DAY - timedelta(weeks=1))
        rates = {day: 2 for day in series()}
        assets = compare({"low": low, "star": ({"valuation_date": DAY.isoformat(), "relative": {}}, other),
                          "tech": None}, rates)
        self.assertEqual(assets["low"]["erp"]["value"], 8)
        ratio = assets["low"]["relative"]["star"]
        self.assertEqual(ratio["n"], 139)
        self.assertEqual(ratio["value"], 0.5)
        self.assertAlmostEqual(ratio["rank"] + assets["star"]["relative"]["low"]["rank"], 100)
        rates.pop(DAY)
        self.assertNotIn("erp", compare({"low": parse(sample())}, rates)["low"])

    @patch("monitor.providers.http_get_json")
    def test_industry_dates_shares_and_completeness(self, request):
        sessions = [(DAY - timedelta(days=i)).isoformat() for i in reversed(range(5))]
        rows = [{"bargaindate": day, "swindexname": name, "bargainsumrate": 100 / 31}
                for day in sessions for _, name, _ in SHENWAN_31_INDUSTRIES]
        request.return_value = {"data": {"results": rows}}
        shares, _ = _sw_five_day_shares(sessions)
        self.assertAlmostEqual(sum(shares.values()), 100)
        rows[1]["bargainsumrate"] = 50
        with self.assertRaises(ValueError):
            _sw_five_day_shares(sessions)
        rows[1]["bargainsumrate"] = 100 / 31
        rows.pop()
        with self.assertRaises(ValueError):
            _sw_five_day_shares(sessions)
