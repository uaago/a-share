"""Daily public fund proxies. No portfolio files are read by this module."""

import json
import logging
import math
import re
import statistics
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from itertools import combinations
from urllib.request import Request, urlopen

from .http_client import USER_AGENT, http_get_text
from .models import LOCAL_TZ
from .valuation import collect_valuations


FUNDS = {
    "core": "022455", "star": "011608", "tech": "012348",
    "low": "008114", "sp": "008163", "bond": "003376",
}

CDB_ID = "8a8b2ca037a7ca910137bfaa94fa5057"
CDB_SOURCE = "https://yield.chinabond.com.cn/cbweb-mn/yield_main?locale=zh_CN"


def parse_cdb_curve(text, day):
    """Reject a different curve or a previous-day response on a market holiday."""
    if ("中债国开债收益率曲线(到期)" not in text or "收益率(%)" not in text
            or re.findall(r"ycDefIds=([a-zA-Z0-9]+)", text) != [CDB_ID]
            or re.findall(r"workTime=([\d-]+)", text) != [day]):
        raise ValueError("国开债曲线或日期不匹配")
    result = {}
    for term in (7, 10):
        values = re.findall(rf"<td>\s*{term}(?:\.0+)?y\s*</td>\s*<td>\s*([\d.]+)\s*</td>", text)
        if len(values) != 1 or not 0 < float(values[0]) < 30:
            raise ValueError("国开债到期收益率异常")
        result[f"y{term}"] = float(values[0])
    return result


def cdb_observations(dates):
    """Match the yield curve to the fund's exact NAV dates, without forward fill."""
    curves = {}
    for offset in (0, 5, 20):
        if len(dates) <= offset:
            continue
        day = dates[-1-offset]
        if date.fromisoformat(day) > datetime.now(LOCAL_TZ).date():
            continue
        url = ("https://yield.chinabond.com.cn/cbweb-mn/yc/ycDetail?"
               f"ycDefIds={CDB_ID}&&zblx=txy&&workTime={day}&&dxbj=0&&qxlx=0"
               "&&yqqxN=N&&yqqxK=K&&wrjxCBFlag=0&locale=zh_CN")
        try:
            # The public standard-tenor table accepts POST with an empty body.
            req = Request(url, data=b"", headers={"User-Agent": USER_AGENT, "Referer": CDB_SOURCE})
            with urlopen(req, timeout=10) as response:
                curves[day] = parse_cdb_curve(response.read().decode("utf-8"), day)
        except (OSError, ValueError) as exc:
            logging.warning("国开债曲线 %s 暂缺 (%s)", day, type(exc).__name__)
    return {"curves": curves, "curve_source": CDB_SOURCE}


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
    intervals = sorted(returns)
    for interval in intervals:
        levels.append(levels[-1] * (1 + returns[interval] / 100))
    result = {"nav_date": max(returns)[1], "count": len(returns)}
    # Keep exact session dates for holidays and for comparisons across funds.
    result["dates"] = [intervals[0][0], *(end for _, end in intervals)]
    result["levels"] = [round(level, 6) for level in levels]
    if len(returns) >= 5:
        result["gain_5"] = round((levels[-1] / levels[-6] - 1) * 100, 3)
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


def collect_rotation():
    valuations = collect_valuations(datetime.now(LOCAL_TZ).date())

    def fetch(key):
        code = FUNDS[key]
        facts = {"code": code, "nav_source": f"https://fund.eastmoney.com/{code}.html"}
        returns = {}
        try:
            text = http_get_text(f"https://fund.eastmoney.com/pingzhongdata/{code}.js", retries=2)
            returns = parse_nav(text, code)
            facts.update(summarize_returns(returns))
            if key == "bond" and facts.get("dates"):
                facts.update(cdb_observations(facts["dates"]))
        except Exception as error:
            logging.warning("%s 净值不可用 (%s)", key, type(error).__name__)
        facts.update(valuations.get(key, {}))
        return facts, returns

    with ThreadPoolExecutor(max_workers=3) as executor:
        batches = dict(zip(FUNDS, executor.map(fetch, FUNDS)))
    pairs = []
    for left, right in combinations(FUNDS, 2):
        result = paired(batches[left][1], batches[right][1])
        if result:
            pairs.append({"left": left, "right": right, **result})
    return {"assets": {key: batch[0] for key, batch in batches.items()}, "pairs": pairs}
