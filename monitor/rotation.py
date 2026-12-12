"""Daily public fund proxies. No portfolio files are read by this module."""

import json
import logging
import math
import re
import statistics
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from itertools import combinations

from .http_client import http_get_text
from .models import LOCAL_TZ
from .providers import _fetch_csindex_indicator_xls, _fetch_danjuan_pe_history


FUNDS = {
    "core": "022455", "star": "011608", "tech": "012348",
    "low": "008114", "sp": "008163", "bond": "003376",
}


def parse_nav(text, code):
    if not re.search(r"""var\s+fS_code\s*=\s*["']""" + code + r"""["']""", text):
        raise ValueError("基金代码不匹配")
    match = re.search(r"\bData_netWorthTrend\s*=\s*", text)
    if not match:
        raise ValueError("缺少基金日收益")
    series, _ = json.JSONDecoder().raw_decode(text[match.end():])
    result = {}
    previous = None
    for item in series[-121:]:
        day = datetime.fromtimestamp(int(item["x"]) / 1000, LOCAL_TZ).date()
        if previous is not None:
            change = float(item["equityReturn"])
            if not -100 < change < 100 or not 0 < (day - previous).days <= 16:
                raise ValueError("净值序列异常")
            result[(previous.isoformat(), day.isoformat())] = change
        previous = day
    return result


def summarize_returns(returns):
    if not returns:
        return {}
    levels = [100.0]
    for interval in sorted(returns):
        levels.append(levels[-1] * (1 + returns[interval] / 100))
    result = {"nav_date": max(returns)[1], "count": len(returns)}
    if len(returns) >= 20:
        result["gain"] = round((levels[-1] / levels[-21] - 1) * 100, 3)
    if len(returns) == 120:
        result["drawdown"] = round((levels[-1] / max(levels) - 1) * 100, 3)
        result["line"] = [round(level, 3) for level in levels[::3]]
    return result


def paired(left, right):
    intervals = sorted(left.keys() & right.keys())
    if len(intervals) < 60:
        return None
    try:
        value = statistics.correlation([left[key] for key in intervals], [right[key] for key in intervals])
    except statistics.StatisticsError:
        return None
    return {"value": round(value, 3), "count": len(intervals), "end": intervals[-1][1]}


def pe_position(history):
    valid = {date.fromisoformat(day): value for day, value in history
             if value > 0 and math.isfinite(value)}
    if len(valid) < 100 or (max(valid) - min(valid)).days < 900:
        raise ValueError("市盈率历史不足")
    latest = valid[max(valid)]
    return {
        "valuation_date": max(valid).isoformat(), "pe": latest, "samples": len(valid),
        "rank": round(100 * sum(value <= latest for value in valid.values()) / len(valid), 3),
    }


def valuation(key):
    if key in ("star", "tech"):
        history, url = _fetch_danjuan_pe_history({"star": "SH000688", "tech": "HKHSTECH"}[key])
        return {**pe_position(history), "source": url}
    if key in ("low", "core"):
        code = {"low": "930955", "core": "000510"}[key]
        data, url = _fetch_csindex_indicator_xls(code)
        if data["code"].zfill(6) != code or not 0 < (data["pe2"] or 0) < 1000:
            raise ValueError("中证指数估值异常")
        dividend = data["dp2"]
        return {"valuation_date": date.fromisoformat(data["date"]).isoformat(),
                "pe": data["pe2"], "dy": dividend if 0 < (dividend or 0) < 50 else None,
                "source": url}
    return {}


def collect_rotation():
    def fetch(key):
        code = FUNDS[key]
        facts = {"code": code, "nav_source": f"https://fund.eastmoney.com/{code}.html"}
        returns = {}
        try:
            text = http_get_text(f"https://fund.eastmoney.com/pingzhongdata/{code}.js", retries=2)
            returns = parse_nav(text, code)
            facts.update(summarize_returns(returns))
        except Exception as error:
            logging.warning("%s 净值不可用 (%s)", key, type(error).__name__)
        try:
            facts.update(valuation(key))
        except Exception as error:
            logging.warning("%s 估值不可用 (%s)", key, type(error).__name__)
        return facts, returns

    with ThreadPoolExecutor(max_workers=3) as executor:
        batches = dict(zip(FUNDS, executor.map(fetch, FUNDS)))
    pairs = []
    for left, right in combinations(FUNDS, 2):
        result = paired(batches[left][1], batches[right][1])
        if result:
            pairs.append({"left": left, "right": right, **result})
    return {"assets": {key: batch[0] for key, batch in batches.items()}, "pairs": pairs}
