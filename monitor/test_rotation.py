import json
import unittest
from unittest.mock import patch

from .rotation import CDB_ID, cdb_observations, paired, parse_cdb_curve, parse_nav, summarize_returns


class RotationTests(unittest.TestCase):
    def test_curve_rejects_wrong_tenor_date_and_curve(self):
        day = "2025-05-08"
        text = (f"中债国开债收益率曲线(到期) ycDefIds={CDB_ID}&&workTime={day} 收益率(%)"
                "<tr><td>7.0y</td>\n<td>1.7</td></tr><tr><td>10.0y</td><td>1.821</td></tr>")
        self.assertEqual(parse_cdb_curve(text, day), {"y7": 1.7, "y10": 1.821})
        for original, replacement in [(day, "2025-05-07"), ("国开债", "国债"), (CDB_ID, "wrong"),
                                      ("7.0y", "17.0y"), ("1.821", "—"), ("1.7", "0")]:
            with self.subTest(original=original), self.assertRaises(ValueError):
                parse_cdb_curve(text.replace(original, replacement), day)
        with self.assertRaises(ValueError):
            parse_cdb_curve(text + "<td>10.0y</td><td>2.1</td>", day)

    @patch("monitor.rotation.urlopen", side_effect=TimeoutError)
    def test_unavailable_curves_use_only_three_requested_nav_dates(self, fetch):
        dates = [f"2025-05-{i:02d}" for i in range(1, 23)]
        with self.assertLogs(level="WARNING"):
            observations = cdb_observations(dates)
        self.assertEqual(observations["curves"], {})
        requested = [call.args[0].full_url.split("workTime=")[1][:10] for call in fetch.call_args_list]
        self.assertEqual(requested, ["2025-05-22", "2025-05-17", "2025-05-02"])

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
        self.assertEqual(result["gain_5"], 4.5)
        self.assertEqual(result["dates"][-1], result["nav_date"])
        self.assertEqual(len(result["dates"]), len(result["levels"]))
        self.assertEqual(result["levels"][-1], 104.5)
        self.assertEqual(len(result["line"]), 41)
        self.assertNotIn("drawdown", summarize_returns({("a", "b"): 1.3}))

    def test_compare_identical_intervals_only(self):
        one = {(n, n + 1): n for n in range(60)}
        other = {key: -value for key, value in one.items()}
        self.assertEqual(paired(one, other)["value"], -1)
        self.assertIsNone(paired(one, dict.fromkeys(one, 0)))
        other[(57, 60)] = other.pop((59, 60))
        self.assertIsNone(paired(one, other))
