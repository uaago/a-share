"""Public index-level valuation summaries. Raw provider histories stay in memory."""

import json
import logging
import math
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from itertools import combinations

from .http_client import http_get_text, safe_float
from .providers import (
    _fetch_csindex_indicator_xls, _fetch_danjuan_pe_history,
    _fetch_treasury_yields_3y, _fmt_date_ymd,
)


CODES = {"core": "000510", "star": "000688", "tech": "HSTECH", "low": "930955", "sp": "SPCLLHCP"}
SOURCE = "https://www.xushilu.com/valuation/"
MARKETS = {"core": "SSE", "star": "SSE", "low": "CSI"}
LAUNCH = {"core": date(2024, 9, 23)}


def number(value, maximum=1000):
    if isinstance(value, (float, int)) and not isinstance(value, bool) and 0 < value < maximum:
        return value
    return None


def percent(value):
    return isinstance(value, (float, int)) and not isinstance(value, bool) and 0 <= value <= 100


def weekly_stats(series):
    """Last common observation per ISO week, after intersecting the input dates."""
    if not series:
        return None
    last = max(series)
    weeks = {}
    for day in sorted(series):
        if day.weekday() < 5 and (last - day).days <= 1095 and math.isfinite(series[day]):
            weeks[day.isocalendar()[:2]] = (day, series[day])
    values = list(weeks.values())
    if len(values) < 90 or (last - values[0][0]).days < 660 or values[-1][0] != last:
        return None
    if any((end[0] - start[0]).days > 35 for start, end in zip(values, values[1:])):
        return None
    latest = series[last]
    below = sum(value < latest for _, value in values)
    same = sum(value == latest for _, value in values)
    return {"n": len(values), "start": values[0][0].isoformat(), "end": last.isoformat(),
            "value": round(latest, 5), "rank": round(100 * (below + same / 2) / len(values), 2)}


def vendor_rank(detail, metric, window):
    for item in detail["percentiles"]:
        if item.get("metric") != metric or item.get("window_key") != window:
            continue
        count = item.get("sample_size")
        if isinstance(count, int) and count >= (950 if window == "5y" else 390) and percent(item.get("pct")):
            return round(item["pct"], 2)
    return None


def parse_index(text, key, today):
    code = CODES[key]
    raw = text.replace('\\"', '"')
    marker = re.search(r'"detail":\s*(\{"index_code":"' + code + r'")', raw)
    if not marker:
        raise ValueError("指数代码不匹配")
    detail, offset = json.JSONDecoder().raw_decode(raw, marker.start(1))
    start = re.match(r',\s*"history":\s*\{\s*"series":\s*', raw[offset:])
    if not start:
        raise ValueError("找不到历史市盈率")
    history, _ = json.JSONDecoder().raw_decode(raw, offset + start.end())
    day = date.fromisoformat(detail["trade_date"])
    current = number(detail.get("pe_ttm"))
    if not current or not 0 <= (today - day).days <= 5 or day.weekday() >= 5:
        raise ValueError("日期或市盈率无效")
    prices = {}
    for item in history:
        observed = date.fromisoformat(item["trade_date"])
        value = number(item.get("value"))
        if value is None or observed.weekday() >= 5 or observed < LAUNCH.get(key, date.min):
            continue
        if 0 <= (day - observed).days <= 1095:
            if observed in prices and prices[observed] != value:
                raise ValueError("同日市盈率冲突")
            prices[observed] = value
    if day not in prices or abs(prices[day] - current) > 0.005:
        raise ValueError("最新估值与历史序列不一致")
    stats = weekly_stats(prices)
    if not stats:
        raise ValueError("历史有效周数不足")
    result = {"valuation_date": day.isoformat(), "source": SOURCE + code, "pe": current,
              "rank": stats["rank"], "samples": stats["n"], "start": stats["start"],
              "index_code": code, "five": {}, "relative": {}}
    metrics = {"pe": "pe_ttm", "pb": "pb", "dy": "dividend_yield_ttm"}
    for field, metric in metrics.items():
        value = number(detail.get(metric), 1000 if field == "pe" else 100)
        result[field] = value
        result[field + "_rank"] = vendor_rank(detail, metric, "3y") if value else None
        result["five"][field] = vendor_rank(detail, metric, "5y") if value else None
    return result, prices


def cross_check(key, today):
    if key in MARKETS:
        url = f"https://www.etf.run/index/{MARKETS[key]}/{CODES[key]}"
        raw = http_get_text(url, timeout=10, retries=2).replace('\\"', '"')
        marker = re.search(r'"code":"' + CODES[key] + r'","asOfTradeAt":\d+,"indexDailyItems":', raw)
        if not marker:
            raise ValueError("等权样本待核")
        items, _ = json.JSONDecoder().raw_decode(raw, marker.end())
        data = {}
        for name, field in (("pe", "equalWeightedPeTtm"), ("pb", "equalWeightedPbTtm")):
            series = {date.fromisoformat(item["date"]): item[field] for item in items if number(item.get(field))}
            data[name] = weekly_stats(series)
        label = "ETF.run 等权"
    elif key == "tech":
        points, url = _fetch_danjuan_pe_history("HKHSTECH", "3y")
        data = {"pe": weekly_stats({date.fromisoformat(day): value for day, value in points if number(value)})}
        label = "蛋卷基金"
    else:
        return None
    valid = {name: stats for name, stats in data.items()
             if stats and 0 <= (today - date.fromisoformat(stats["end"])).days <= 5}
    if "pe" not in valid:
        return None
    return {"label": label, "url": url, "date": valid["pe"]["end"],
            **{name: stats["rank"] for name, stats in valid.items() if stats["end"] == valid["pe"]["end"]}}


def optional(fn, *args):
    try:
        return fn(*args)
    except Exception as error:
        logging.warning("估值数据待核 %s %s (%s)", fn.__name__, args[0] if args else "", type(error).__name__)
        return None


def load_index(key, today):
    text = http_get_text(SOURCE + CODES[key], timeout=12, retries=2)
    result, series = parse_index(text, key, today)
    result["reference"] = optional(cross_check, key, today)
    if key in MARKETS:
        native = optional(_fetch_csindex_indicator_xls, CODES[key])
        if native:
            info, url = native
            if str(info["code"]).zfill(6) == CODES[key] and info["date"] == result["valuation_date"]:
                result["official"] = {"pe": number(info["pe2"]), "dy": number(info["dp2"], 100), "url": url}
    return result, series


def treasury():
    rows, _ = _fetch_treasury_yields_3y()
    series = {}
    for row in rows:
        day = _fmt_date_ymd(str(row.get("SOLAR_DATE") or ""))
        rate = safe_float(row.get("EMM00166466"))
        if day and number(rate, 30):
            series[date.fromisoformat(day)] = rate
    return series


def compare(batches, rates):
    facts = {key: record[0] for key, record in batches.items() if record}
    for key, asset in facts.items():
        prices = batches[key][1]
        erp = weekly_stats({day: 100 / prices[day] - rates[day] for day in prices.keys() & rates.keys()})
        if erp and erp["end"] == asset["valuation_date"]:
            asset["erp"] = erp
            asset["rate"] = rates[date.fromisoformat(erp["end"])]
    for left, right in combinations(facts, 2):
        first, second = batches[left][1], batches[right][1]
        common = first.keys() & second.keys()
        stats = weekly_stats({day: first[day] / second[day] for day in common})
        if stats and max((max(series) - max(common)).days for series in (first, second)) <= 3:
            facts[left]["relative"][right] = stats
            facts[right]["relative"][left] = {**stats, "rank": round(100 - stats["rank"], 2),
                                              "value": round(second[max(common)] / first[max(common)], 5)}
    return facts


def collect_valuations(today):
    with ThreadPoolExecutor(max_workers=3) as pool:
        bonds = pool.submit(optional, treasury)
        results = dict(zip(CODES, pool.map(lambda key: optional(load_index, key, today), CODES)))
    return compare(results, bonds.result() or {})
