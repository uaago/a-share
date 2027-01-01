"""低β时代中国权益投资框架实时数据采集层（纯 Python 标准库，多源容错，全指标附可验证源头）。"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
import json
import logging
import math
import re
import statistics
import time
import urllib.parse

from .http_client import http_get_bytes, http_get_json, http_get_text, parse_biff8_xls, safe_float
from .storage import MonitorStorage
from .models import (
    LOCAL_TZ,
    EtfFlowItem,
    IndexSnapshot,
    IndustryShareItem,
    MetricPoint,
    SourceEvidence,
)

LOGGER = logging.getLogger(__name__)

# 申万一级 31 个行业在东方财富的精确板块代码映射
SHENWAN_31_INDUSTRIES: list[tuple[str, str, bool]] = [
    ("BK0433", "农林牧渔", False),
    ("BK1206", "基础化工", False),
    ("BK0479", "钢铁", False),
    ("BK0478", "有色金属", False),
    ("BK1201", "电子", True),
    ("BK1211", "汽车", False),
    ("BK0456", "家用电器", False),
    ("BK0438", "食品饮料", False),
    ("BK0436", "纺织服饰", False),
    ("BK1212", "轻工制造", False),
    ("BK1216", "医药生物", False),
    ("BK0427", "公用事业", False),
    ("BK1210", "交通运输", False),
    ("BK1202", "房地产", False),
    ("BK1213", "商贸零售", False),
    ("BK1214", "社会服务", False),
    ("BK1283", "银行", False),
    ("BK1203", "非银金融", False),
    ("BK1217", "综合", False),
    ("BK1208", "建筑材料", False),
    ("BK1209", "建筑装饰", False),
    ("BK1200", "电力设备", False),
    ("BK1205", "机械设备", False),
    ("BK1204", "国防军工", False),
    ("BK1207", "计算机", True),
    ("BK0486", "传媒", True),
    ("BK1215", "通信", True),
    ("BK0437", "煤炭", False),
    ("BK0464", "石油石化", False),
    ("BK0728", "环保", False),
    ("BK1035", "美容护理", False),
]

CORE_NATIONAL_TEAM_ETFS: list[dict[str, str]] = [
    {"code": "510300", "secid": "1.510300", "tx": "sh510300", "name": "沪深300ETF华泰柏瑞", "exchange": "SSE"},
    {"code": "510310", "secid": "1.510310", "tx": "sh510310", "name": "沪深300ETF易方达", "exchange": "SSE"},
    {"code": "510330", "secid": "1.510330", "tx": "sh510330", "name": "沪深300ETF华夏", "exchange": "SSE"},
    {"code": "510050", "secid": "1.510050", "tx": "sh510050", "name": "上证50ETF华夏", "exchange": "SSE"},
    {"code": "588000", "secid": "1.588000", "tx": "sh588000", "name": "科创50ETF华夏", "exchange": "SSE"},
    {"code": "159915", "secid": "0.159915", "tx": "sz159915", "name": "创业板ETF易方达", "exchange": "SZSE"},
]

HOT_MAINLINE_PROXIES: list[tuple[str, str, str, str]] = [
    ("sh512480", "1.512480", "半导体ETF(512480)", "https://quote.eastmoney.com/sh512480.html"),
    ("sh515880", "1.515880", "通信ETF(515880)", "https://quote.eastmoney.com/sh515880.html"),
    ("sh515050", "1.515050", "5G通信ETF(515050)", "https://quote.eastmoney.com/sh515050.html"),
    ("sh000688", "1.000688", "科创50指数(000688)", "https://quote.eastmoney.com/zs000688.html"),
]

EM_HEADERS = {"Referer": "https://quote.eastmoney.com/"}
CSINDEX_HEADERS = {"Referer": "https://www.csindex.com.cn/"}
DANJUAN_HEADERS = {"Referer": "https://danjuanfunds.com/"}
SSE_HEADERS = {"Referer": "https://www.sse.com.cn/market/funddata/volumn/etfvolumn/"}
SZSE_HEADERS = {"Referer": "https://www.szse.cn/market/product/list/etfList/index.html"}
SINA_HEADERS = {"Referer": "https://finance.sina.com.cn/"}


def _now_str() -> str:
    return datetime.now(LOCAL_TZ).strftime("%Y-%m-%d %H:%M:%S")


def _fmt_date_ymd(raw: str) -> str:
    s = str(raw or "").strip()
    if len(s) >= 10 and s[4] == "-":
        return s[:10]
    if len(s) == 8 and s.isdigit():
        return f"{s[:4]}-{s[4:6]}-{s[6:8]}"
    return s


def _make_unavailable(
    metric_id: str,
    category: str,
    name: str,
    source_name: str,
    source_url: str,
    api_url: str,
    err: str,
) -> MetricPoint:
    return MetricPoint(
        metric_id=metric_id,
        category=category,
        name=name,
        value=None,
        formatted_value="N/A (获取失败)",
        status="unavailable",
        evidence=SourceEvidence(
            source_name=source_name,
            source_url=source_url,
            api_url=api_url,
            fetched_at=_now_str(),
            raw_excerpt=f"抓取异常: {err[:160]}",
        ),
        note=err[:160],
    )


def _em_quote_page_url(secid: str) -> str:
    mkt, _, code = secid.partition(".")
    if mkt == "90":
        return f"https://quote.eastmoney.com/bk/90.{code}.html"
    if mkt == "1":
        return f"https://quote.eastmoney.com/sh{code}.html" if code.startswith(("5", "6")) else f"https://quote.eastmoney.com/zs{code}.html"
    if mkt == "0":
        return f"https://quote.eastmoney.com/sz{code}.html" if code.startswith(("1", "0", "30")) else f"https://quote.eastmoney.com/zs{code}.html"
    if mkt == "2":
        return f"https://quote.eastmoney.com/zs{code}.html"
    if mkt in ("100", "124"):
        return f"https://quote.eastmoney.com/gb/zs{code}.html"
    if mkt == "107":
        return f"https://quote.eastmoney.com/us/{code}.html"
    if mkt == "112":
        return f"https://quote.eastmoney.com/globalfuture/{code}.html"
    if mkt == "133":
        return f"https://quote.eastmoney.com/forex/{code}.html"
    return "https://quote.eastmoney.com/"


# ── 腾讯财经（稳健低限流主源）& Yahoo / 新浪 / 东财通用底层抓取 ──────────

def _fetch_tencent_snapshots(tx_codes: list[str]) -> tuple[dict[str, dict], str]:
    codes = [c for c in tx_codes if c]
    if not codes:
        return {}, ""
    url = f"https://qt.gtimg.cn/q={','.join(codes)}"
    raw = http_get_text(url, encoding="gbk", timeout=10, retries=2)
    out: dict[str, dict] = {}
    for line in raw.strip().splitlines():
        if "=" not in line:
            continue
        prefix, payload = line.split("=", 1)
        code = prefix.replace("v_", "").strip()
        parts = payload.strip('"; ').split("~")
        if len(parts) <= 32:
            continue
        price = safe_float(parts[3])
        prev_close = safe_float(parts[4])
        chg_val = safe_float(parts[31])
        chg_pct = safe_float(parts[32])
        if price is None or price <= 0:
            continue
        if chg_val is None and prev_close is not None:
            chg_val = round(price - prev_close, 4)
        out[code] = {
            "name": parts[1],
            "price": price,
            "change_val": chg_val if chg_val is not None else 0.0,
            "change_pct": chg_pct if chg_pct is not None else 0.0,
        }
    return out, url


def _fetch_tencent_kline(tx_code: str, limit: int = 260) -> tuple[list[tuple[str, float, float]], str]:
    """腾讯日K线（返回 [(date, close, volume_or_turnover_proxy), ...]）。"""
    url = f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={urllib.parse.quote(tx_code)},day,,,{limit},qfq"
    data = http_get_json(url, timeout=10, retries=2)
    node = ((data if isinstance(data, dict) else {}).get("data") or {}).get(tx_code) or {}
    # A cash distribution must not look like a price drop in the dividend filters.
    bars = node.get("qfqday") or ([] if tx_code in ("sh515100", "sh515450") else node.get("day")) or []
    rows: list[tuple[str, float, float]] = []
    for bar in bars:
        if isinstance(bar, list) and len(bar) >= 6:
            dt = str(bar[0])[:10]
            close = safe_float(bar[2])
            vol = safe_float(bar[5]) or 0.0
            if dt and close is not None and close > 0:
                # 估算成交额（ETF/股票成交量单位为手=100份，指数则作为量能代理）
                rows.append((dt, close, close * vol * 100.0))
    return rows, url


def _fetch_yahoo_chart(symbol: str, range_str: str = "1y") -> tuple[list[tuple[str, float, float]], float | None, float | None, str]:
    """Yahoo Finance 公开图表接口（支持美债/原油/DXY/USDCNH/美股指数/离岸中概ETF）。"""
    encoded = urllib.parse.quote(symbol, safe="")
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{encoded}?range={range_str}&interval=1d"
    data = http_get_json(url, timeout=12, retries=2)
    res_list = ((data if isinstance(data, dict) else {}).get("chart") or {}).get("result") or []
    if not res_list:
        return [], None, None, url
    res = res_list[0]
    meta = res.get("meta") or {}
    last_price = safe_float(meta.get("regularMarketPrice"))
    prev_close = safe_float(meta.get("chartPreviousClose") or meta.get("previousClose"))
    timestamps = res.get("timestamp") or []
    quote = ((res.get("indicators") or {}).get("quote") or [{}])[0]
    closes = quote.get("close") or []
    vols = quote.get("volume") or []
    rows: list[tuple[str, float, float]] = []
    for i, ts in enumerate(timestamps):
        if i < len(closes) and closes[i] is not None:
            dt = datetime.fromtimestamp(int(ts), tz=LOCAL_TZ).strftime("%Y-%m-%d")
            c = float(closes[i])
            v = float(vols[i]) if i < len(vols) and vols[i] is not None else 0.0
            rows.append((dt, c, c * v))
    if last_price is None and rows:
        last_price = rows[-1][1]
    chg_pct = None
    if len(rows) >= 2 and rows[-2][1] > 0:
        chg_pct = round(((rows[-1][1] / rows[-2][1]) - 1.0) * 100.0, 2)
    elif last_price is not None and prev_close and prev_close > 0:
        chg_pct = round(((last_price / prev_close) - 1.0) * 100.0, 2)
    return rows, last_price, chg_pct, url


def _fetch_em_kline(secid: str, limit: int = 260) -> tuple[list[tuple[str, float, float]], str]:
    url = (
        "https://push2his.eastmoney.com/api/qt/stock/kline/get?"
        + urllib.parse.urlencode(
            {
                "secid": secid,
                "fields1": "f1,f2,f3",
                "fields2": "f51,f53,f57",
                "klt": "101",
                "fqt": "1" if secid in ("1.515100", "1.515450") else "0",
                "end": "20500101",
                "lmt": str(limit),
            }
        )
    )
    data = http_get_json(url, headers=EM_HEADERS, timeout=8, retries=1)
    klines = ((data if isinstance(data, dict) else {}).get("data") or {}).get("klines") or []
    rows: list[tuple[str, float, float]] = []
    for line in klines:
        parts = str(line).split(",")
        if len(parts) >= 3:
            c = safe_float(parts[1])
            amt = safe_float(parts[2])
            if c is not None:
                rows.append((parts[0], c, amt if amt is not None else 0.0))
    return rows, url


def _fetch_eastmoney_ulist(secids: list[str], fields: str = "f2,f3,f4,f6,f12,f13,f14") -> tuple[dict[str, dict], str]:
    url = (
        "https://push2.eastmoney.com/api/qt/ulist.np/get?"
        + urllib.parse.urlencode({"fltt": "2", "fields": fields, "secids": ",".join(secids)})
    )
    data = http_get_json(url, headers=EM_HEADERS, timeout=8, retries=1)
    rows = ((data if isinstance(data, dict) else {}).get("data") or {}).get("diff") or []
    out: dict[str, dict] = {}
    for row in rows:
        mkt = row.get("f13")
        code = row.get("f12")
        if mkt is not None and code:
            out[f"{mkt}.{code}"] = row
    return out, url


def _fetch_kline_resilient(
    *,
    tx_code: str = "",
    yahoo_sym: str = "",
    secid: str = "",
    limit: int = 260,
) -> tuple[list[tuple[str, float, float]], str]:
    """多源稳健日K线抓取：优先腾讯(国内/港股)或Yahoo(海外)，东财作最终兜底。"""
    last_err: Exception | None = None
    if tx_code:
        try:
            rows, u = _fetch_tencent_kline(tx_code, limit=limit)
            if rows:
                return rows, u
        except Exception as exc:
            last_err = exc
    if yahoo_sym:
        try:
            rng = "2y" if limit > 200 else "3mo"
            rows, _, _, u = _fetch_yahoo_chart(yahoo_sym, range_str=rng)
            if rows:
                return rows[-limit:], u
        except Exception as exc:
            last_err = exc
    if secid:
        try:
            rows, u = _fetch_em_kline(secid, limit=limit)
            if rows:
                return rows, u
        except Exception as exc:
            last_err = exc
    if last_err is not None:
        raise last_err
    return [], ""


def describe_ma_trend(
    price: float,
    ma5: float | None,
    ma20: float | None,
    ma60: float | None,
    bias_ma250_pct: float | None = None,
) -> str:
    if ma20 is None:
        return "暂无均线"
    above_5 = ma5 is not None and price >= ma5
    above_20 = price >= ma20
    above_60 = ma60 is not None and price >= ma60

    if ma60 is not None:
        if above_5 and above_20 and above_60 and (ma5 is not None and ma5 >= ma20):
            base = "多头排列(站稳MA5·20·60)"
        elif not above_5 and not above_20 and not above_60:
            base = "弱势(跌破MA5·20·60)"
        elif above_20 and not above_5:
            base = "回踩MA5/守住MA20"
        elif above_60 and not above_20:
            base = "跌破MA20/考验MA60"
        elif above_20 and not above_60:
            base = "站上MA20/受MA60压制"
        else:
            base = "站上MA20" if above_20 else "位于MA20下方"
    else:
        base = "站上MA20" if above_20 else "位于MA20下方"

    if bias_ma250_pct is not None:
        return f"{base} | MA250乖离{bias_ma250_pct:+.1f}%"
    return base


# ── 中证指数 / 中债收益率 / 蛋卷估值 ──────────────────────────────────────

def _fetch_csindex_indicator_xls(index_code: str) -> tuple[dict[str, object], str]:
    url = f"https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/file/autofile/indicator/{index_code}indicator.xls"
    raw = http_get_bytes(url, headers=CSINDEX_HEADERS)
    rows = parse_biff8_xls(raw)
    if len(rows) < 2 or len(rows[1]) < 10:
        raise ValueError(f"CSIndex {index_code} indicator.xls 无有效数据")
    latest = rows[1]
    return (
        {
            "date": _fmt_date_ymd(str(latest[0])),
            "code": str(latest[1]),
            "name": str(latest[3]),
            "pe1": safe_float(latest[6]),
            "pe2": safe_float(latest[7]),
            "dp1": safe_float(latest[8]),
            "dp2": safe_float(latest[9]),
        },
        url,
    )


def _fetch_csindex_perf_history(index_code: str, days: int = 420) -> tuple[list[dict], str]:
    """从中证指数官网获取历史每日收盘价、官方 PE 与全市场成交额 (tradingValue 亿元)。"""
    end_dt = datetime.now(LOCAL_TZ).date()
    start_dt = end_dt - timedelta(days=days)
    if index_code == "000510":
        start_dt = max(start_dt, date(2024, 9, 23))

    def link(start, end):
        return "https://www.csindex.com.cn/csindex-home/perf/index-perf?" + urllib.parse.urlencode({
            "indexCode": index_code, "startDate": start.strftime("%Y%m%d"), "endDate": end.strftime("%Y%m%d")})

    def fetch(url, attempts):
        data = http_get_json(url, headers=CSINDEX_HEADERS, timeout=22, retries=attempts)
        items = data.get("data") if isinstance(data, dict) else None
        if not isinstance(items, list) or not items:
            raise ValueError("中证历史数据为空")
        return items

    url = link(start_dt, end_dt)
    if days < 900:
        return fetch(url, 3), url
    try:
        return fetch(url, 1), url
    except (OSError, ValueError):
        # Retry smaller, non-overlapping windows. Never publish a partial join.
        items = []
        start = start_dt
        while start <= end_dt:
            end = min(end_dt, start + timedelta(days=599))
            if (end_dt - end).days < 30:
                end = end_dt
            items.extend(fetch(link(start, end), 2))
            start = end + timedelta(days=1)
        return items, url


def _pe_history(rows, minimum, span):
    """Reject truncated samples, conflicting dates and gaps before ranking PE."""
    series = {}
    for row in rows:
        pe = safe_float(row.get("peg"))
        if pe is None or not math.isfinite(pe) or pe <= 0:
            continue
        day = date.fromisoformat(_fmt_date_ymd(str(row.get("tradeDate") or "")))
        if day in series and series[day] != pe:
            raise ValueError("同日 PE 冲突")
        series[day] = pe
    dates = sorted(series)
    if (len(dates) < minimum or (dates[-1] - dates[0]).days < span
            or any((b - a).days > 35 for a, b in zip(dates, dates[1:]))):
        raise ValueError("PE 日度序列覆盖不足")
    return [(day.isoformat(), series[day]) for day in dates]


def _fetch_treasury_yields_3y() -> tuple[list[dict], str]:
    """分页拉取近 3+ 年中债与美债收益率（东财单页上限500条，拉2页=1000条覆盖完整3年）。"""
    all_rows: list[dict] = []
    first_url = ""
    for page in (1, 2):
        url = (
            "https://datacenter-web.eastmoney.com/api/data/v1/get?"
            + urllib.parse.urlencode(
                {
                    "reportName": "RPTA_WEB_TREASURYYIELD",
                    "columns": "SOLAR_DATE,EMM00588704,EMM00166466,EMM00166469,EMG00001306,EMG00001310,EMG00001312",
                    "pageNumber": str(page),
                    "pageSize": "500",
                    "sortColumns": "SOLAR_DATE",
                    "sortTypes": "-1",
                }
            )
        )
        if page == 1:
            first_url = url
        data = http_get_json(url)
        rows = ((data if isinstance(data, dict) else {}).get("result") or {}).get("data") or []
        all_rows.extend(rows)
        if len(rows) < 500:
            break
    return all_rows, first_url


def _fetch_danjuan_valuations() -> tuple[dict[str, dict], str]:
    url = "https://danjuanfunds.com/djapi/index_eva/dj"
    data = http_get_json(url, headers=DANJUAN_HEADERS)
    items = ((data if isinstance(data, dict) else {}).get("data") or {}).get("items") or []
    return {str(it.get("index_code") or ""): it for it in items if it.get("index_code")}, url


def _fetch_danjuan_pe_history(symbol: str = "SH000300", period: str = "3y") -> tuple[list[tuple[str, float]], str]:
    url = f"https://danjuanfunds.com/djapi/index_eva/pe_history/{symbol}?day={period}"
    data = http_get_json(url, headers=DANJUAN_HEADERS)
    pts = ((data if isinstance(data, dict) else {}).get("data") or {}).get("index_eva_pe_growths") or []
    out: list[tuple[str, float]] = []
    for p in pts:
        ts_ms = p.get("ts")
        pe = safe_float(p.get("pe"))
        if ts_ms and pe and pe > 0:
            dt = datetime.fromtimestamp(int(ts_ms) / 1000.0, tz=LOCAL_TZ).strftime("%Y-%m-%d")
            out.append((dt, pe))
    return out, url


def _lookup_prior_date_value(sorted_dates: list[str], date_map: dict[str, float], target: str) -> float | None:
    if target in date_map:
        return date_map[target]
    lo, hi = 0, len(sorted_dates) - 1
    ans = -1
    while lo <= hi:
        mid = (lo + hi) // 2
        if sorted_dates[mid] <= target:
            ans = mid
            lo = mid + 1
        else:
            hi = mid - 1
    return date_map[sorted_dates[ans]] if ans >= 0 else None


def compute_rolling_erp_stats(
    pe_series: list[tuple[str, float]],
    bond_yield_by_date: dict[str, float],
) -> tuple[float, float, float, float, float, int] | None:
    """对齐 PE 序列与 10Y 国债收益率序列，计算最新 ERP、3年均值、标准差、Z-Score 与百分位。"""
    if not pe_series or not bond_yield_by_date:
        return None
    sorted_bond_dates = sorted(bond_yield_by_date.keys())
    erps: list[float] = []
    for dt, pe in pe_series:
        if pe <= 0:
            continue
        yld = _lookup_prior_date_value(sorted_bond_dates, bond_yield_by_date, dt)
        if yld is None:
            continue
        erps.append((100.0 / pe) - yld)
    if len(erps) < 20:
        return None
    latest = erps[-1]
    mean_v = statistics.mean(erps)
    std_v = statistics.stdev(erps)
    zscore = (latest - mean_v) / std_v if std_v > 1e-9 else 0.0
    pct_rank = (sum(1 for x in erps if x <= latest) / len(erps)) * 100.0
    return latest, mean_v, std_v, zscore, pct_rank, len(erps)


def parse_eastmoney_jjcc_boxes(html_text: str) -> list[tuple[str, list[tuple[str, str, float]]]]:
    """解析天天基金网 ETF 股票投资明细（返回 [(报告期名称, [(代码, 名称, 占净值权重%), ...]), ...]）。"""
    boxes = re.findall(r"<div class='box'>(.*?)</div></div>", html_text or "", re.S)
    parsed_boxes: list[tuple[str, list[tuple[str, str, float]]]] = []
    for box in boxes:
        m_title = re.search(r"<label class='left'>(.*?)</label>", box, re.S)
        period = re.sub(r"<[^>]+>", "", m_title.group(1)).replace("&nbsp;", " ").strip() if m_title else ""
        trs = re.findall(r"<tr>(.*?)</tr>", box, re.S)
        if not trs:
            continue
        headers = [re.sub(r"<[^>]+>", "", h).strip() for h in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", trs[0], re.S)]
        pct_idx = next((i for i, h in enumerate(headers) if "占净值" in h or "比例" in h), -1)
        if pct_idx < 0:
            continue
        rows: list[tuple[str, str, float]] = []
        for tr in trs[1:]:
            tds = [re.sub(r"<[^>]+>", "", td).strip() for td in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
            if len(tds) > pct_idx and re.fullmatch(r"\d{6}", tds[1]):
                w = safe_float(tds[pct_idx])
                if w is not None and w > 0:
                    rows.append((tds[1], tds[2], w))
        if rows:
            parsed_boxes.append((period, rows))
    return parsed_boxes


def _fetch_tencent_stock_fundamentals(codes: list[str]) -> tuple[dict[str, dict], str]:
    """批量调用腾讯财经实时行情，提取个股最新股价、PE-TTM(f39)、PB(f46)与股息率(f64)。"""
    tx_codes = [("sh" + c if c.startswith(("6", "9")) else "sz" + c) for c in dict.fromkeys(codes) if c]
    out: dict[str, dict] = {}
    first_url = ""
    for i in range(0, len(tx_codes), 40):
        batch = tx_codes[i : i + 40]
        url = f"https://qt.gtimg.cn/q={','.join(batch)}"
        if not first_url:
            first_url = url
        raw = http_get_text(url, encoding="gbk", timeout=10, retries=2)
        for line in raw.strip().splitlines():
            if "=" not in line:
                continue
            parts = line.split("=", 1)[1].strip('"; ').split("~")
            if len(parts) > 65:
                c = parts[2].strip()
                out[c] = {
                    "name": parts[1].strip(),
                    "price": safe_float(parts[3]),
                    "pe_ttm": safe_float(parts[39]),
                    "pb": safe_float(parts[46]),
                    "dy": safe_float(parts[64]),
                }
    return out, first_url


def compute_weighted_constituent_stats(
    holdings: list[tuple[str, str, float]],
    quotes: dict[str, dict],
) -> dict[str, object] | None:
    """按持仓净值权重穿透计算 ETF 组合实时加权股息率、调和加权 PE-TTM 与调和加权 PB。"""
    if not holdings or not quotes:
        return None
    dy_w = dy_sum = 0.0
    pe_w = pe_inv_sum = 0.0
    pb_w = pb_inv_sum = 0.0
    matched = 0
    top_details: list[str] = []
    for code, name, w in holdings:
        q = quotes.get(code)
        if not q:
            continue
        if q.get("dy") is not None:
            matched += 1
            dy_w += w
            dy_sum += w * float(q["dy"])
            if len(top_details) < 5:
                top_details.append(f"{name}({w:.1f}%,息{float(q['dy']):.2f}%)")
        if q.get("pe_ttm") and float(q["pe_ttm"]) > 0:
            pe_w += w
            pe_inv_sum += w / float(q["pe_ttm"])
        if q.get("pb") and float(q["pb"]) > 0:
            pb_w += w
            pb_inv_sum += w / float(q["pb"])
    if dy_w <= 0:
        return None
    return {
        "dy": round(dy_sum / dy_w, 2),
        "pe": round(pe_w / pe_inv_sum, 2) if pe_inv_sum > 0 else None,
        "pb": round(pb_w / pb_inv_sum, 2) if pb_inv_sum > 0 else None,
        "coverage_pct": round(dy_w, 1),
        "matched": matched,
        "total": len(holdings),
        "top_summary": ", ".join(top_details),
    }


# ── 各业务维度采集函数 ────────────────────────────────────────────────────

def price_windows(bars: list[tuple[str, float, float]]) -> tuple[float | None, float | None, dict | None]:
    """Use dated closes only. A 52-week range and 250 sessions have different cutoffs."""
    if len(bars) < 250:
        return None, None, None
    try:
        days = [date.fromisoformat(row[0]) for row in bars]
    except (TypeError, ValueError):
        return None, None, None
    if any(not 0 < (b-a).days <= 16 for a, b in zip(days, days[1:])):
        return None, None, None
    closes = [row[1] for row in bars]
    if any(not math.isfinite(p) or p <= 0 for p in closes):
        return None, None, None
    mean = statistics.fmean(closes[-250:])
    bias = round((closes[-1] / mean - 1) * 100, 2)
    cutoff = days[-1] - timedelta(weeks=52)
    window = [p for d, p in zip(days, closes) if d > cutoff]
    result = None
    if days[0] <= cutoff and len(window) >= 200 and max(window) > min(window):
        low, high = min(window), max(window)
        result = {"start": days[-len(window)].isoformat(), "count": len(window),
                  "low": low, "high": high, "close": closes[-1],
                  "position_pct": round((closes[-1] - low) * 100 / (high - low), 2)}
    return round(mean, 6), bias, result


def collect_index_snapshots(
    indices_cfg: list[dict],
) -> tuple[list[IndexSnapshot], dict[str, list[tuple[str, float, float]]], list[str]]:
    """抓取核心宽基、红利与全球指数快照及 MA5/MA20/MA60/MA250 均线（优先腾讯+Yahoo，极速零限流）。"""
    warnings: list[str] = []
    tx_codes = [item["tx"] for item in indices_cfg if item.get("tx")]
    tx_snaps: dict[str, dict] = {}
    tx_url = ""
    try:
        tx_snaps, tx_url = _fetch_tencent_snapshots(tx_codes)
    except Exception as exc:
        warnings.append(f"腾讯行情批量快照失败: {exc}")

    snapshots: list[IndexSnapshot] = []
    klines_cache: dict[str, list[tuple[str, float, float]]] = {}

    for item in indices_cfg:
        secid = item["secid"]
        tx_code = item.get("tx", "")
        yahoo_sym = item.get("yahoo", "")
        kl: list[tuple[str, float, float]] = []
        kline_url = tx_url
        try:
            kl, kline_url = _fetch_kline_resilient(
                tx_code=tx_code, yahoo_sym=yahoo_sym, secid=secid, limit=260
            )
            klines_cache[secid] = kl
        except Exception as exc:
            warnings.append(f"指数 {item['name']}({secid}) K线抓取失败: {exc}")

        snap = tx_snaps.get(tx_code)
        price: float | None = snap["price"] if snap else (kl[-1][1] if kl else None)
        if price is None:
            continue

        if snap:
            chg_pct = snap["change_pct"]
            chg_val = snap["change_val"]
        elif len(kl) >= 2 and kl[-2][1] > 0:
            chg_val = round(kl[-1][1] - kl[-2][1], 2)
            chg_pct = round(((kl[-1][1] / kl[-2][1]) - 1.0) * 100.0, 2)
        else:
            chg_pct = chg_val = 0.0

        ma5 = ma20 = ma60 = ma250 = bias250 = gain20 = gain60 = None
        below_ma20 = None
        # The time of retrieval can fall on a weekend or exchange holiday.
        as_of = kl[-1][0] if kl else ""
        closes = [row[1] for row in kl]
        if len(closes) >= 5:
            ma5 = round(sum(closes[-5:]) / 5.0, 2)
        if len(closes) >= 20:
            ma20 = round(statistics.fmean(closes[-20:]), 6)
            below_ma20 = price < ma20
            if closes[-20] > 0:
                gain20 = round(((price / closes[-20]) - 1.0) * 100.0, 2)
        if len(closes) >= 60:
            ma60 = round(statistics.fmean(closes[-60:]), 6)
            if closes[-60] > 0:
                gain60 = round(((price / closes[-60]) - 1.0) * 100.0, 2)
        ma250, bias250, range_52w = price_windows(kl)

        snapshots.append(
            IndexSnapshot(
                secid=secid,
                code=secid.split(".", 1)[-1],
                name=item.get("name") or secid,
                group=item.get("group") or "宽基指数",
                price=round(price, 3 if price < 20 else 2),
                change_pct=round(chg_pct, 2),
                change_val=round(chg_val, 2),
                ma5=ma5,
                ma20=ma20,
                ma60=ma60,
                ma180=round(statistics.fmean(closes[-180:]), 6) if len(closes) >= 180 else None,
                close_5d_ago=closes[-6] if len(closes) >= 6 else None,
                ma250=ma250,
                bias_ma250_pct=bias250,
                gain_60d_pct=gain60,
                gain_20d_pct=gain20,
                below_ma20=below_ma20,
                trend_note=describe_ma_trend(price, ma5, ma20, ma60, bias250),
                source_url=item.get("verify_url") or _em_quote_page_url(secid),
                api_url=kline_url,
                as_of=as_of,
                range_52w=range_52w,
            )
        )
    return snapshots, klines_cache, warnings


def collect_valuation_metrics(
    metrics: dict[str, MetricPoint],
    warnings: list[str],
) -> tuple[dict[str, float], dict[str, dict], list[dict]]:
    """维度①：CSIndex 官方 PE/股息率 + 中债 10Y 3年序列 + 蛋卷 3Y PE-TTM + 滚动 3 年 ERP Z-Score。"""
    fetched = _now_str()
    cn10y_by_date: dict[str, float] = {}
    treasury_rows: list[dict] = []
    treasury_url = ""
    cn10y_latest: float | None = None
    cn10y_date = ""

    # 1) 中债 & 美债收益率（3年完整日度序列）
    try:
        treasury_rows, treasury_url = _fetch_treasury_yields_3y()
        for r in treasury_rows:
            dt = _fmt_date_ymd(str(r.get("SOLAR_DATE") or ""))
            cn10 = safe_float(r.get("EMM00166466"))
            if dt and cn10 is not None:
                cn10y_by_date[dt] = cn10
                if cn10y_latest is None:
                    cn10y_latest = cn10
                    cn10y_date = dt
        if cn10y_latest is not None:
            metrics["cn10y_yield"] = MetricPoint(
                metric_id="cn10y_yield",
                category="valuation",
                name="中国 10 年期国债收益率",
                value=round(cn10y_latest, 4),
                unit="%",
                formatted_value=f"{cn10y_latest:.2f}%",
                status="live",
                evidence=SourceEvidence(
                    source_name="中国债券信息网 / 东方财富中债国债收益率曲线",
                    source_url="https://data.eastmoney.com/cjsj/zgzs.html",
                    api_url=treasury_url,
                    as_of=cn10y_date,
                    fetched_at=fetched,
                    formula="中债 10 年期国债到期收益率 (EMM00166466)",
                    raw_excerpt=f"SOLAR_DATE={cn10y_date}, 10Y={cn10y_latest:.4f}% (近3年样本 {len(cn10y_by_date)} 日)",
                ),
            )
    except Exception as exc:
        warnings.append(f"中债国债收益率抓取失败: {exc}")
        metrics["cn10y_yield"] = _make_unavailable(
            "cn10y_yield", "valuation", "中国 10 年期国债收益率",
            "东方财富中债国债收益率曲线", "https://data.eastmoney.com/cjsj/zgzs.html", treasury_url, str(exc),
        )

    # 2) 中证指数公司官方每日 indicator.xls（覆盖全指/300/A500/红利低波100/中证红利/中证500/科创50）
    csi_data: dict[str, tuple[dict[str, object], str]] = {}
    for code, label in (
        ("000985", "中证全指"),
        ("000300", "沪深300"),
        ("000510", "中证A500"),
        ("930955", "红利低波100"),
        ("000922", "中证红利"),
        ("000905", "中证500"),
        ("000688", "科创50"),
    ):
        try:
            csi_data[code] = _fetch_csindex_indicator_xls(code)
        except Exception as exc:
            warnings.append(f"中证指数官方 {label}({code}) indicator.xls 获取失败: {exc}")

    if "000985" in csi_data:
        row985, url985 = csi_data["000985"]
        pe2, pe1 = row985["pe2"], row985["pe1"]
        if pe2 is not None:
            metrics["csi_all_pe"] = MetricPoint(
                metric_id="csi_all_pe",
                category="valuation",
                name="中证全指 PE-TTM (计算用股本 P/E2)",
                value=round(float(pe2), 2),
                unit="x",
                formatted_value=f"{float(pe2):.2f}x",
                status="live",
                evidence=SourceEvidence(
                    source_name="中证指数有限公司官方每日指标表 (CSIndex)",
                    source_url="https://www.csindex.com.cn/#/indices/family/detail?indexCode=000985",
                    api_url=url985,
                    as_of=str(row985["date"]),
                    fetched_at=fetched,
                    formula="000985indicator.xls 字段 P/E2（计算用股本口径，贴近全A流通PE-TTM）",
                    raw_excerpt=f"Date={row985['date']}, P/E1={pe1}, P/E2={pe2}, D/P1={row985['dp1']}%",
                ),
            )
        if pe1 is not None:
            metrics["csi_all_pe1"] = MetricPoint(
                metric_id="csi_all_pe1",
                category="valuation",
                name="中证全指 P/E1 (总股本口径)",
                value=round(float(pe1), 2),
                unit="x",
                formatted_value=f"{float(pe1):.2f}x",
                status="live",
                evidence=SourceEvidence(
                    source_name="中证指数有限公司官方每日指标表 (CSIndex)",
                    source_url="https://www.csindex.com.cn/#/indices/family/detail?indexCode=000985",
                    api_url=url985,
                    as_of=str(row985["date"]),
                    fetched_at=fetched,
                    formula="000985indicator.xls 字段 P/E1（总股本口径）",
                    raw_excerpt=f"Date={row985['date']}, P/E1={pe1}",
                ),
            )
    else:
        metrics["csi_all_pe"] = _make_unavailable(
            "csi_all_pe", "valuation", "中证全指 PE-TTM",
            "中证指数有限公司 (CSIndex)", "https://www.csindex.com.cn/#/indices/family/detail?indexCode=000985",
            "https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/file/autofile/indicator/000985indicator.xls",
            "CSIndex indicator.xls 获取失败",
        )

    if "000510" in csi_data:
        r510, u510 = csi_data["000510"]
        if r510["pe2"] is not None:
            metrics["csi_a500_pe"] = MetricPoint(
                metric_id="csi_a500_pe", category="offensive_val", name="中证A500 PE (计算股本 P/E2)",
                value=round(float(r510["pe2"]), 2), unit="x", formatted_value=f"{float(r510['pe2']):.2f}x", status="live",
                evidence=SourceEvidence(
                    source_name="中证指数有限公司 (CSIndex)",
                    source_url="https://www.csindex.com.cn/#/indices/family/detail?indexCode=000510",
                    api_url=u510, as_of=str(r510["date"]), fetched_at=fetched,
                    formula="000510indicator.xls 字段 P/E2",
                    raw_excerpt=f"Date={r510['date']}, P/E1={r510['pe1']}, P/E2={r510['pe2']}, D/P1={r510['dp1']}%, D/P2={r510['dp2']}%",
                ),
            )
        if r510["pe1"] is not None:
            metrics["csi_a500_pe1"] = MetricPoint(
                metric_id="csi_a500_pe1", category="offensive_val", name="中证A500 PE (总股本 P/E1)",
                value=round(float(r510["pe1"]), 2), unit="x", formatted_value=f"{float(r510['pe1']):.2f}x", status="live",
                evidence=SourceEvidence(
                    source_name="中证指数有限公司 (CSIndex)",
                    source_url="https://www.csindex.com.cn/#/indices/family/detail?indexCode=000510",
                    api_url=u510, as_of=str(r510["date"]), fetched_at=fetched,
                    formula="000510indicator.xls 字段 P/E1",
                    raw_excerpt=f"Date={r510['date']}, P/E1={r510['pe1']}",
                ),
            )
        if r510["dp1"] is not None:
            metrics["csi_a500_dy"] = MetricPoint(
                metric_id="csi_a500_dy", category="offensive_val", name="中证A500 股息率 (D/P1)",
                value=round(float(r510["dp1"]), 2), unit="%", formatted_value=f"{float(r510['dp1']):.2f}%", status="live",
                evidence=SourceEvidence(
                    source_name="中证指数有限公司 (CSIndex)",
                    source_url="https://www.csindex.com.cn/#/indices/family/detail?indexCode=000510",
                    api_url=u510, as_of=str(r510["date"]), fetched_at=fetched,
                    formula="000510indicator.xls 字段 D/P1（总股本股息率）",
                    raw_excerpt=f"Date={r510['date']}, D/P1={r510['dp1']}%, D/P2={r510['dp2']}%",
                ),
            )

    # 2b) 红利低波100 (930955) 官方股息率与估值指标（红利压舱石核心①）
    if "930955" in csi_data:
        r955, u955 = csi_data["930955"]
        dp1_955 = safe_float(r955["dp1"])
        dp2_955 = safe_float(r955["dp2"])
        pe1_955 = safe_float(r955["pe1"])
        pe2_955 = safe_float(r955["pe2"])
        if dp1_955 is not None:
            metrics["div100_dy"] = MetricPoint(
                metric_id="div100_dy", category="dividend_core", name="红利低波100 (930955) 官方股息率 (D/P1)",
                value=round(dp1_955, 2), unit="%",
                formatted_value=f"{dp1_955:.2f}%" + (f" (D/P2 {dp2_955:.2f}%)" if dp2_955 is not None else ""),
                status="live",
                evidence=SourceEvidence(
                    source_name="中证指数有限公司官方每日指标表 (CSIndex 930955)",
                    source_url="https://www.csindex.com.cn/#/indices/family/detail?indexCode=930955",
                    api_url=u955, as_of=str(r955["date"]), fetched_at=fetched,
                    formula="930955indicator.xls 字段 D/P1（总股本股息率，保守主口径；附计算股本 D/P2）",
                    raw_excerpt=f"Date={r955['date']}, D/P1={dp1_955:.2f}%, D/P2={dp2_955}%, P/E1={pe1_955}, P/E2={pe2_955}",
                ),
            )
            if cn10y_latest is not None:
                sp955 = round(dp1_955 - cn10y_latest, 2)
                metrics["div100_spread_cn10y"] = MetricPoint(
                    metric_id="div100_spread_cn10y", category="dividend_core",
                    name="红利低波100 股息−10Y国债硬利差",
                    value=sp955, unit="pct", formatted_value=f"{sp955:+.2f} pct", status="live",
                    evidence=SourceEvidence(
                        source_name="CSIndex 930955 股息率 + 中债 10Y 国债收益率合成",
                        source_url="https://www.csindex.com.cn/#/indices/family/detail?indexCode=930955",
                        api_url=u955, as_of=str(r955["date"]), fetched_at=fetched,
                        formula="红利低波100官方股息率 D/P1 - 中国10年期国债收益率（≥+3.8pct 高息重击，<+2.0pct 拥挤撤退）",
                        raw_excerpt=f"{dp1_955:.2f}% - {cn10y_latest:.2f}% = {sp955:+.2f}pct",
                    ),
                )
        if pe1_955 is not None:
            metrics["div100_pe"] = MetricPoint(
                metric_id="div100_pe", category="dividend_core", name="红利低波100 (930955) 官方 PE (P/E1)",
                value=round(pe1_955, 2), unit="x", formatted_value=f"{pe1_955:.2f}x", status="live",
                evidence=SourceEvidence(
                    source_name="中证指数有限公司 (CSIndex 930955)",
                    source_url="https://www.csindex.com.cn/#/indices/family/detail?indexCode=930955",
                    api_url=u955, as_of=str(r955["date"]), fetched_at=fetched,
                    formula="930955indicator.xls 字段 P/E1（附 P/E2 参考）",
                    raw_excerpt=f"P/E1={pe1_955}, P/E2={pe2_955}",
                ),
            )
    else:
        metrics["div100_dy"] = _make_unavailable(
            "div100_dy", "dividend_core", "红利低波100 (930955) 官方股息率",
            "中证指数有限公司 (CSIndex 930955)",
            "https://www.csindex.com.cn/#/indices/family/detail?indexCode=930955",
            "https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/file/autofile/indicator/930955indicator.xls",
            "CSIndex 930955 indicator.xls 获取失败",
        )

    if "000688" in csi_data and csi_data["000688"][0]["pe2"] is not None:
        r688, u688 = csi_data["000688"]
        metrics["star50_csi_pe"] = MetricPoint(
            metric_id="star50_csi_pe", category="offensive_val", name="科创50 官方全口径 PE (CSIndex P/E2)",
            value=round(float(r688["pe2"]), 2), unit="x", formatted_value=f"{float(r688['pe2']):.2f}x", status="live",
            evidence=SourceEvidence(
                source_name="中证指数有限公司 (CSIndex 000688)",
                source_url="https://www.csindex.com.cn/#/indices/family/detail?indexCode=000688",
                api_url=u688, as_of=str(r688["date"]), fetched_at=fetched,
                formula="000688indicator.xls 字段 P/E2（含亏损股真实整体估值，用于防范第三方PE剔除亏损股失真）",
                raw_excerpt=f"Date={r688['date']}, P/E1={r688['pe1']}, P/E2={r688['pe2']}, D/P1={r688['dp1']}%",
            ),
        )

    if "000922" in csi_data and csi_data["000922"][0]["dp1"] is not None:
        r922, u922 = csi_data["000922"]
        metrics["csi_div_dy"] = MetricPoint(
            metric_id="csi_div_dy", category="valuation", name="中证红利股息率 (D/P1)",
            value=round(float(r922["dp1"]), 2), unit="%", formatted_value=f"{float(r922['dp1']):.2f}%", status="live",
            evidence=SourceEvidence(
                source_name="中证指数有限公司 (CSIndex)",
                source_url="https://www.csindex.com.cn/#/indices/family/detail?indexCode=000922",
                api_url=u922, as_of=str(r922["date"]), fetched_at=fetched,
                formula="000922indicator.xls 字段 D/P1（总股本股息率）",
                raw_excerpt=f"Date={r922['date']}, P/E1={r922['pe1']}, D/P1={r922['dp1']}%",
            ),
        )

    # 3) 蛋卷估值中心
    danjuan_map: dict[str, dict] = {}
    danjuan_url = "https://danjuanfunds.com/djapi/index_eva/dj"
    try:
        danjuan_map, danjuan_url = _fetch_danjuan_valuations()
    except Exception as exc:
        warnings.append(f"蛋卷指数估值接口抓取失败: {exc}")

    hs300_dy: float | None = None
    hs300_dy_ev: SourceEvidence | None = None
    if "000300" in csi_data and csi_data["000300"][0]["dp1"] is not None:
        r300, u300 = csi_data["000300"]
        hs300_dy = float(r300["dp1"])
        hs300_dy_ev = SourceEvidence(
            source_name="中证指数有限公司官方每日指标表 (CSIndex)",
            source_url="https://www.csindex.com.cn/#/indices/family/detail?indexCode=000300",
            api_url=u300, as_of=str(r300["date"]), fetched_at=fetched,
            formula="000300indicator.xls 字段 D/P1（沪深300总股本股息率）",
            raw_excerpt=f"Date={r300['date']}, P/E1={r300['pe1']}, P/E2={r300['pe2']}, D/P1={r300['dp1']}%, D/P2={r300['dp2']}%",
        )
    elif "SH000300" in danjuan_map and safe_float(danjuan_map["SH000300"].get("yeild")) is not None:
        dj300 = danjuan_map["SH000300"]
        hs300_dy = float(dj300["yeild"]) * 100.0
        dt300 = datetime.fromtimestamp(int(dj300["ts"]) / 1000.0, tz=LOCAL_TZ).strftime("%Y-%m-%d") if dj300.get("ts") else ""
        hs300_dy_ev = SourceEvidence(
            source_name="蛋卷基金指数估值中心 (备用源)",
            source_url="https://danjuanfunds.com/djmodule/value-center",
            api_url=danjuan_url, as_of=dt300, fetched_at=fetched,
            formula="SH000300 股息率 yeild × 100%",
            raw_excerpt=f"yeild={dj300.get('yeild')}",
        )

    if hs300_dy is not None and hs300_dy_ev is not None:
        metrics["hs300_dy"] = MetricPoint(
            metric_id="hs300_dy", category="valuation", name="沪深300 股息率 (D/P)",
            value=round(hs300_dy, 2), unit="%", formatted_value=f"{hs300_dy:.2f}%", status="live",
            evidence=hs300_dy_ev,
        )
        if cn10y_latest is not None:
            spread = hs300_dy - cn10y_latest
            metrics["hs300_cash_spread"] = MetricPoint(
                metric_id="hs300_cash_spread", category="valuation", name="沪深300 硬现金利差 (股息率 − 10Y国债)",
                value=round(spread, 2), unit="pct", formatted_value=f"{spread:+.2f} pct", status="live",
                evidence=SourceEvidence(
                    source_name="CSIndex 股息率 + 中债 10Y 国债收益率合成",
                    source_url="https://www.csindex.com.cn/#/indices/family/detail?indexCode=000300",
                    api_url=hs300_dy_ev.api_url, as_of=hs300_dy_ev.as_of or cn10y_date, fetched_at=fetched,
                    formula="硬现金利差 = 沪深300股息率 - 中国10年期国债收益率",
                    raw_excerpt=f"{hs300_dy:.2f}% - {cn10y_latest:.2f}% = {spread:+.2f}pct",
                ),
            )

    # 4) 沪深300 PE-TTM 与 滚动 3 年 ERP / Z-Score
    erp_stats = None
    hs300_pe_latest: float | None = None
    erp_source_name = erp_source_url = erp_api_url = erp_as_of = erp_formula = ""
    try:
        dj_hist, dj_hist_url = _fetch_danjuan_pe_history("SH000300", "3y")
        if dj_hist and cn10y_by_date:
            erp_stats = compute_rolling_erp_stats(dj_hist, cn10y_by_date)
            hs300_pe_latest = dj_hist[-1][1]
            erp_as_of = dj_hist[-1][0]
            erp_source_name = "蛋卷估值中心 (SH000300 3Y PE-TTM) + 中债 10Y 国债"
            erp_source_url = "https://danjuanfunds.com/djmodule/value-center"
            erp_api_url = dj_hist_url
            erp_formula = "ERP = (100 / 沪深300 PE-TTM) - 中国10Y国债收益率；按近3年周频对齐序列计算均值、标准差与Z-Score"
    except Exception as exc:
        warnings.append(f"蛋卷 3Y 沪深300 PE-TTM 历史拉取失败，尝试回退 CSIndex: {exc}")

    if erp_stats is None and cn10y_by_date:
        try:
            csi_rows, csi_url = _fetch_csindex_perf_history("000300", days=1130)
            pe_series = [
                (_fmt_date_ymd(str(r.get("tradeDate") or "")), float(r["peg"]))
                for r in csi_rows
                if safe_float(r.get("peg")) and float(r["peg"]) > 0
            ]
            erp_stats = compute_rolling_erp_stats(pe_series, cn10y_by_date)
            if pe_series:
                hs300_pe_latest = pe_series[-1][1]
                erp_as_of = pe_series[-1][0]
            erp_source_name = "中证指数官方 (000300 3Y 日度PE) + 中债 10Y 国债"
            erp_source_url = "https://www.csindex.com.cn/#/indices/family/detail?indexCode=000300"
            erp_api_url = csi_url
            erp_formula = "ERP = (100 / 沪深300 PE) - 中国10Y国债收益率；按近3年日频对齐序列计算均值、标准差与Z-Score"
        except Exception as exc:
            warnings.append(f"CSIndex 3Y 沪深300 PE 历史回退失败: {exc}")

    if hs300_pe_latest is not None:
        metrics["hs300_pe"] = MetricPoint(
            metric_id="hs300_pe", category="valuation", name="沪深300 PE-TTM",
            value=round(hs300_pe_latest, 2), unit="x", formatted_value=f"{hs300_pe_latest:.2f}x", status="live",
            evidence=SourceEvidence(
                source_name=erp_source_name.split(" + ")[0],
                source_url=erp_source_url, api_url=erp_api_url, as_of=erp_as_of, fetched_at=fetched,
                formula="沪深300 滚动市盈率 PE-TTM（交叉校验 CSIndex P/E1 与 P/E2）",
                raw_excerpt=(
                    f"PE-TTM={hs300_pe_latest:.2f}x"
                    + (f" | CSIndex P/E1={csi_data['000300'][0]['pe1']}, P/E2={csi_data['000300'][0]['pe2']}" if "000300" in csi_data else "")
                ),
            ),
        )

    if erp_stats is not None:
        erp_now, erp_mean, erp_std, erp_z, erp_pct, n_obs = erp_stats
        metrics["hs300_erp"] = MetricPoint(
            metric_id="hs300_erp", category="valuation", name="沪深300 实时股权风险溢价 (ERP)",
            value=round(erp_now, 2), unit="%", formatted_value=f"{erp_now:.2f}%", status="live",
            evidence=SourceEvidence(
                source_name=erp_source_name, source_url=erp_source_url, api_url=erp_api_url,
                as_of=erp_as_of, fetched_at=fetched, formula=erp_formula,
                raw_excerpt=f"ERP={erp_now:.2f}% (3Y均值={erp_mean:.2f}%, 3Y标准差={erp_std:.2f}%, n={n_obs})",
            ),
        )
        metrics["hs300_erp_3y_zscore"] = MetricPoint(
            metric_id="hs300_erp_3y_zscore", category="valuation", name="沪深300 滚动 3 年 ERP Z-Score",
            value=round(erp_z, 2), unit="SD", formatted_value=f"{erp_z:+.2f} SD", status="live",
            evidence=SourceEvidence(
                source_name=erp_source_name, source_url=erp_source_url, api_url=erp_api_url,
                as_of=erp_as_of, fetched_at=fetched,
                formula="Z-Score = (ERP_当前 - 滚动3年ERP均值) / 滚动3年ERP标准差（消除低利率制度漂移）",
                raw_excerpt=f"({erp_now:.2f}% - {erp_mean:.2f}%) / {erp_std:.2f}% = {erp_z:+.2f} SD (样本={n_obs})",
            ),
        )
        metrics["hs300_erp_3y_pct"] = MetricPoint(
            metric_id="hs300_erp_3y_pct", category="valuation", name="沪深300 滚动 3 年 ERP 分位",
            value=round(erp_pct, 1), unit="%", formatted_value=f"{erp_pct:.1f}%", status="live",
            evidence=SourceEvidence(
                source_name=erp_source_name, source_url=erp_source_url, api_url=erp_api_url,
                as_of=erp_as_of, fetched_at=fetched,
                formula="当前 ERP 在近 3 年滚动样本中的历史百分位（越低越贵，越高越便宜）",
                raw_excerpt=f"分位={erp_pct:.1f}% (n={n_obs})",
            ),
        )

    return cn10y_by_date, danjuan_map, treasury_rows


def collect_dividend_and_offensive_metrics(
    metrics: dict[str, MetricPoint],
    cn10y_by_date: dict[str, float],
    danjuan_map: dict[str, dict],
    storage,
    warnings: list[str],
) -> list[tuple[str, str, float]]:
    """采集红利双雄(红利低波100/南方标普红利50)股息率与全进攻资产(中证A500及宽基/成长/港股)历史估值分位。"""
    fetched = _now_str()
    today_s = datetime.now(LOCAL_TZ).strftime("%Y-%m-%d")
    cn10y_pt = metrics.get("cn10y_yield")
    cn10y_latest = cn10y_pt.value if (cn10y_pt and cn10y_pt.available) else None
    sp_div50_holdings: list[tuple[str, str, float]] = []

    # 1) 红利低波100 (930955) 近5年官方 PE 历史分位 + 本地 SQLite 股息率归档
    try:
        rows955, url955 = _fetch_csindex_perf_history("930955", days=1850)
        pes955 = _pe_history(rows955, minimum=1100, span=1800)
        if len(pes955) >= 20:
            vals = [x[1] for x in pes955]
            latest_dt, latest_pe = pes955[-1]
            pct955 = round((sum(1 for x in vals if x <= latest_pe) / len(vals)) * 100.0, 1)
            metrics["div100_pe_5y_pct"] = MetricPoint(
                metric_id="div100_pe_5y_pct", category="dividend_core",
                name="红利低波100 (930955) 近5年PE历史分位",
                value=pct955, unit="%", formatted_value=f"{pct955:.1f}%", status="live",
                evidence=SourceEvidence(
                    source_name="中证指数有限公司官方 930955 近5年日度序列",
                    source_url="https://www.csindex.com.cn/#/indices/family/detail?indexCode=930955",
                    api_url=url955, as_of=latest_dt, fetched_at=fetched,
                    formula="当前官方 PE(peg) 在近5年日度样本中的百分位（辅助观察低利率环境下的估值水位）",
                    raw_excerpt=f"PE={latest_pe:.2f}x | 5Y区间[{min(vals):.2f}x ~ {max(vals):.2f}x], 中位={statistics.median(vals):.2f}x, n={len(vals)}",
                ),
            )
    except Exception as exc:
        warnings.append(f"红利低波100 (930955) 5年历史PE拉取失败: {exc}")

    div100_dy_pt = metrics.get("div100_dy")
    if storage is not None and div100_dy_pt and div100_dy_pt.available:
        div100_sp = metrics.get("div100_spread_cn10y")
        div100_pe = metrics.get("div100_pe")
        storage.save_dividend_yield(
            div100_dy_pt.evidence.as_of or today_s,
            "930955",
            float(div100_dy_pt.value),
            div100_sp.value if (div100_sp and div100_sp.available) else None,
            div100_pe.value if (div100_pe and div100_pe.available) else None,
        )

    # 2) 南方标普中国A股大盘红利低波50ETF (515450) —— 全持仓50股穿透实时加权股息率/PE/PB
    jjcc_url = "https://fundf10.eastmoney.com/FundArchivesDatas.aspx?type=jjcc&code=515450&topline=60&year=&month="
    try:
        jjcc_html = http_get_text(jjcc_url, headers={"Referer": "https://fundf10.eastmoney.com/"}, timeout=12, retries=2)
        boxes = parse_eastmoney_jjcc_boxes(jjcc_html)
        if not boxes:
            raise ValueError("未解析到公开持仓明细")
        # 优先选取最新一期全仓覆盖（权重合计≥75%，如半年报/年报全部50股），同时保留最新季报重仓作交叉核验
        full_box = next((b for b in boxes if sum(x[2] for x in b[1]) >= 75.0), None)
        if full_box is None:
            raise ValueError("缺少覆盖至少 75% 净值的持仓明细")
        sp_div50_holdings = list(full_box[1])
        latest_q_box = boxes[0] if boxes[0][0] != full_box[0] else None
        all_codes = [c for c, _, _ in full_box[1]]
        if latest_q_box:
            all_codes.extend(c for c, _, _ in latest_q_box[1])
        stock_quotes, qt_api_url = _fetch_tencent_stock_fundamentals(all_codes)
        full_stats = compute_weighted_constituent_stats(full_box[1], stock_quotes)
        q_stats = compute_weighted_constituent_stats(latest_q_box[1], stock_quotes) if latest_q_box else None
        if full_stats is None or full_stats["coverage_pct"] < 75.0:
            raise ValueError("可核对股息率的持仓覆盖不足 75%")
        sp_dy = float(full_stats["dy"])
        sp_pe = full_stats["pe"]
        sp_pb = full_stats["pb"]
        cross_note = (
            f" | 最新季报重仓({latest_q_box[0].split()[-1]},{q_stats['matched']}股,{q_stats['coverage_pct']:.0f}%权重)交叉核验={q_stats['dy']:.2f}%"
            if (latest_q_box and q_stats)
            else ""
        )
        metrics["sp_div50_dy"] = MetricPoint(
            metric_id="sp_div50_dy", category="dividend_core",
            name="南方标普红利50 (515450) 组合穿透实时股息率",
            value=sp_dy, unit="%", formatted_value=f"{sp_dy:.2f}%", status="live",
            evidence=SourceEvidence(
                source_name="天天基金515450全持仓明细 + 腾讯财经个股实时TTM股息率",
                source_url="https://fundf10.eastmoney.com/ccmx_515450.html",
                api_url=qt_api_url or jjcc_url,
                as_of=today_s, fetched_at=fetched,
                formula="Σ(成分股占净值权重 × 个股实时TTM股息率) / 覆盖权重合计（以最近一期全仓50股为主口径，并附最新季报重仓交叉核验）",
                raw_excerpt=(
                    f"主口径({full_box[0].split()[-1]}): {full_stats['matched']}/{full_stats['total']}股, "
                    f"权重覆盖{full_stats['coverage_pct']:.1f}%, 加权股息率={sp_dy:.2f}%{cross_note} | "
                    f"前5持仓: {full_stats['top_summary']}"
                ),
            ),
        )
        if cn10y_latest is not None:
            sp50_spread = round(sp_dy - cn10y_latest, 2)
            metrics["sp_div50_spread_cn10y"] = MetricPoint(
                metric_id="sp_div50_spread_cn10y", category="dividend_core",
                name="南方标普红利50 股息−10Y国债硬利差",
                value=sp50_spread, unit="pct", formatted_value=f"{sp50_spread:+.2f} pct", status="live",
                evidence=SourceEvidence(
                    source_name="515450穿透实时股息率 + 中债10Y国债收益率合成",
                    source_url="https://fundf10.eastmoney.com/ccmx_515450.html",
                    api_url=qt_api_url or jjcc_url,
                    as_of=today_s, fetched_at=fetched,
                    formula="南方标普红利50穿透股息率 - 中国10年期国债收益率",
                    raw_excerpt=f"{sp_dy:.2f}% - {cn10y_latest:.2f}% = {sp50_spread:+.2f}pct",
                ),
            )
        if sp_pe is not None:
            metrics["sp_div50_pe"] = MetricPoint(
                metric_id="sp_div50_pe", category="dividend_core",
                name="南方标普红利50 (515450) 组合穿透 PE-TTM",
                value=float(sp_pe), unit="x", formatted_value=f"{float(sp_pe):.2f}x", status="live",
                evidence=SourceEvidence(
                    source_name="天天基金515450全持仓 + 腾讯财经实时PE-TTM",
                    source_url="https://fundf10.eastmoney.com/ccmx_515450.html",
                    api_url=qt_api_url or jjcc_url,
                    as_of=today_s, fetched_at=fetched,
                    formula="成分股权重调和平均 PE-TTM = Σw / Σ(w / PE_i)",
                    raw_excerpt=f"PE-TTM={float(sp_pe):.2f}x" + (f", PB={float(sp_pb):.2f}x" if sp_pb else ""),
                ),
            )
        if sp_pb is not None:
            metrics["sp_div50_pb"] = MetricPoint(
                metric_id="sp_div50_pb", category="dividend_core",
                name="南方标普红利50 (515450) 组合穿透 PB",
                value=float(sp_pb), unit="x", formatted_value=f"{float(sp_pb):.2f}x", status="live",
                evidence=SourceEvidence(
                    source_name="天天基金515450全持仓 + 腾讯财经实时PB",
                    source_url="https://fundf10.eastmoney.com/ccmx_515450.html",
                    api_url=qt_api_url or jjcc_url,
                    as_of=today_s, fetched_at=fetched,
                    formula="成分股权重调和平均 PB = Σw / Σ(w / PB_i)",
                    raw_excerpt=f"PB={float(sp_pb):.2f}x",
                ),
            )
        if storage is not None:
            storage.save_dividend_yield(
                today_s,
                "515450",
                sp_dy,
                round(sp_dy - cn10y_latest, 2) if cn10y_latest is not None else None,
                float(sp_pe) if sp_pe is not None else None,
            )
    except Exception as exc:
        warnings.append(f"南方标普红利50 (515450) 穿透持仓股息率计算失败: {exc}")
        metrics["sp_div50_dy"] = _make_unavailable(
            "sp_div50_dy", "dividend_core", "南方标普红利50 (515450) 穿透股息率",
            "天天基金 + 腾讯财经", "https://fundf10.eastmoney.com/ccmx_515450.html", jjcc_url, str(exc),
        )

    # 3) 中证A500 (000510) 官方全历史 PE 分位 & 实时 ERP / Z-Score（核心进攻宽基！）
    try:
        rows510, url510 = _fetch_csindex_perf_history("000510", days=1850)
        pe_series_510 = _pe_history(rows510, minimum=400, span=600)
        if len(pe_series_510) >= 20:
            vals510 = [x[1] for x in pe_series_510]
            dt510, pe510_now = pe_series_510[-1]
            pct510 = round((sum(1 for x in vals510 if x <= pe510_now) / len(vals510)) * 100.0, 1)
            metrics["csi_a500_pe_ttm"] = MetricPoint(
                metric_id="csi_a500_pe_ttm", category="offensive_val",
                name="中证A500 官方滚动 PE (CSIndex peg)",
                value=round(pe510_now, 2), unit="x", formatted_value=f"{pe510_now:.2f}x", status="live",
                evidence=SourceEvidence(
                    source_name="中证指数有限公司官方 000510 全历史日度序列",
                    source_url="https://www.csindex.com.cn/#/indices/family/detail?indexCode=000510",
                    api_url=url510, as_of=dt510, fetched_at=fetched,
                    formula="中证A500官方日度市盈率 peg（自2024年发布以来完整日频样本）",
                    raw_excerpt=f"Date={dt510}, PE={pe510_now:.2f}x (历史区间 {min(vals510):.2f}x~{max(vals510):.2f}x, 中位 {statistics.median(vals510):.2f}x, n={len(vals510)})",
                ),
            )
            metrics["csi_a500_pe_hist_pct"] = MetricPoint(
                metric_id="csi_a500_pe_hist_pct", category="offensive_val",
                name="中证A500 全发布期 PE 历史分位",
                value=pct510, unit="%", formatted_value=f"{pct510:.1f}%", status="live",
                evidence=SourceEvidence(
                    source_name="中证指数有限公司官方 000510 历史序列",
                    source_url="https://www.csindex.com.cn/#/indices/family/detail?indexCode=000510",
                    api_url=url510, as_of=dt510, fetched_at=fetched,
                    formula=f"当前 PE 在中证A500全发布期({len(vals510)}交易日)中的历史百分位（注：发布于2024年9月，评估时同步联动沪深300长周期分位交叉校验）",
                    raw_excerpt=f"分位={pct510:.1f}% (当前{pe510_now:.2f}x vs 中位{statistics.median(vals510):.2f}x, n={len(vals510)})",
                ),
            )
            erp510 = compute_rolling_erp_stats(pe_series_510, cn10y_by_date) if cn10y_by_date else None
            if erp510 is not None:
                e_now, e_mean, e_std, e_z, e_pct, e_n = erp510
                metrics["csi_a500_erp"] = MetricPoint(
                    metric_id="csi_a500_erp", category="offensive_val",
                    name="中证A500 实时股权风险溢价 (ERP)",
                    value=round(e_now, 2), unit="%", formatted_value=f"{e_now:.2f}%", status="live",
                    evidence=SourceEvidence(
                        source_name="CSIndex 000510 日度PE + 中债10Y国债收益率",
                        source_url="https://www.csindex.com.cn/#/indices/family/detail?indexCode=000510",
                        api_url=url510, as_of=dt510, fetched_at=fetched,
                        formula="ERP = (100 / 中证A500 PE) - 中国10Y国债收益率",
                        raw_excerpt=f"ERP={e_now:.2f}% (均值={e_mean:.2f}%, SD={e_std:.2f}%, Z={e_z:+.2f}, 分位={e_pct:.1f}%, n={e_n})",
                    ),
                )
                metrics["csi_a500_erp_pct"] = MetricPoint(
                    metric_id="csi_a500_erp_pct", category="offensive_val",
                    name="中证A500 ERP 历史分位",
                    value=round(e_pct, 1), unit="%", formatted_value=f"{e_pct:.1f}%", status="live",
                    evidence=SourceEvidence(
                        source_name="CSIndex 000510 + 中债10Y",
                        source_url="https://www.csindex.com.cn/#/indices/family/detail?indexCode=000510",
                        api_url=url510, as_of=dt510, fetched_at=fetched,
                        formula="中证A500 ERP 全历史百分位（越高越便宜，越低越贵）",
                        raw_excerpt=f"ERP分位={e_pct:.1f}% (Z={e_z:+.2f} SD, n={e_n})",
                    ),
                )
    except Exception as exc:
        warnings.append(f"中证A500 (000510) 历史估值分位拉取失败: {exc}")

    # 4) 从已拉取的蛋卷全市场估值中心提取全进攻资产历史 PE%/PB%/ROE/DY（零额外网络请求！）
    dj_url = "https://danjuanfunds.com/djapi/index_eva/dj"
    dj_page = "https://danjuanfunds.com/djmodule/value-center"
    offensive_dj_map = (
        ("SH000300", "hs300", "沪深300", False),
        ("SH000905", "csi500", "中证500", True),
        ("SZ399006", "chinext", "创业板指", True),
        ("SH000688", "star50", "科创50", True),
        ("HKHSI", "hsi", "恒生指数", False),
        ("HKHSTECH", "hstech", "恒生科技", False),
    )
    for dj_sym, prefix, label, emit_pe in offensive_dj_map:
        item = danjuan_map.get(dj_sym)
        if not item:
            continue
        dt = datetime.fromtimestamp(int(item["ts"]) / 1000.0, tz=LOCAL_TZ).strftime("%Y-%m-%d") if item.get("ts") else today_s
        pe_v = safe_float(item.get("pe"))
        pe_p = safe_float(item.get("pe_percentile"))
        pb_v = safe_float(item.get("pb"))
        pb_p = safe_float(item.get("pb_percentile"))
        dy_v = safe_float(item.get("yeild"))
        roe_v = safe_float(item.get("roe"))
        raw_base = (
            f"{dj_sym}: PE={pe_v:.2f}x(分位{pe_p*100:.1f}%)" if (pe_v is not None and pe_p is not None) else f"{dj_sym}"
        ) + (f", PB={pb_v:.2f}x(分位{pb_p*100:.1f}%)" if (pb_v is not None and pb_p is not None) else "") + (
            f", ROE={roe_v*100:.1f}%" if roe_v is not None else ""
        )

        if emit_pe and pe_v is not None:
            metrics[f"{prefix}_pe"] = MetricPoint(
                metric_id=f"{prefix}_pe", category="offensive_val", name=f"{label} PE-TTM",
                value=round(pe_v, 2), unit="x", formatted_value=f"{pe_v:.2f}x", status="live",
                evidence=SourceEvidence(
                    source_name="蛋卷基金指数估值中心 (雪球)", source_url=dj_page, api_url=dj_url,
                    as_of=dt, fetched_at=fetched, formula=f"{dj_sym} 滚动市盈率 PE-TTM", raw_excerpt=raw_base,
                ),
            )
        if pe_p is not None:
            pct_val = round(pe_p * 100.0, 1)
            metrics[f"{prefix}_pe_pct"] = MetricPoint(
                metric_id=f"{prefix}_pe_pct", category="offensive_val", name=f"{label} PE 历史分位",
                value=pct_val, unit="%", formatted_value=f"{pct_val:.1f}%", status="live",
                evidence=SourceEvidence(
                    source_name="蛋卷基金指数估值中心 (雪球)", source_url=dj_page, api_url=dj_url,
                    as_of=dt, fetched_at=fetched, formula=f"{dj_sym} PE-TTM 长期历史分位（越低越具左侧赔率）", raw_excerpt=raw_base,
                ),
            )
        if pb_v is not None:
            metrics[f"{prefix}_pb"] = MetricPoint(
                metric_id=f"{prefix}_pb", category="offensive_val", name=f"{label} 市净率 PB",
                value=round(pb_v, 2), unit="x", formatted_value=f"{pb_v:.2f}x", status="live",
                evidence=SourceEvidence(
                    source_name="蛋卷基金指数估值中心 (雪球)", source_url=dj_page, api_url=dj_url,
                    as_of=dt, fetched_at=fetched, formula=f"{dj_sym} 市净率 PB", raw_excerpt=raw_base,
                ),
            )
        if pb_p is not None:
            pb_pct_val = round(pb_p * 100.0, 1)
            metrics[f"{prefix}_pb_pct"] = MetricPoint(
                metric_id=f"{prefix}_pb_pct", category="offensive_val", name=f"{label} PB 历史分位",
                value=pb_pct_val, unit="%", formatted_value=f"{pb_pct_val:.1f}%", status="live",
                evidence=SourceEvidence(
                    source_name="蛋卷基金指数估值中心 (雪球)", source_url=dj_page, api_url=dj_url,
                    as_of=dt, fetched_at=fetched, formula=f"{dj_sym} PB 长期历史分位（用于防范成长/周期股PE失真陷阱）", raw_excerpt=raw_base,
                ),
            )
        if roe_v is not None:
            roe_pct = round(roe_v * 100.0, 1)
            metrics[f"{prefix}_roe"] = MetricPoint(
                metric_id=f"{prefix}_roe", category="offensive_val", name=f"{label} 净资产收益率 ROE",
                value=roe_pct, unit="%", formatted_value=f"{roe_pct:.1f}%", status="live",
                evidence=SourceEvidence(
                    source_name="蛋卷基金指数估值中心 (雪球)", source_url=dj_page, api_url=dj_url,
                    as_of=dt, fetched_at=fetched, formula=f"{dj_sym} 成分股加权 ROE（衡量盈利质量）", raw_excerpt=raw_base,
                ),
            )
        if dy_v is not None and prefix in ("csi500", "chinext", "hsi"):
            dy_pct = round(dy_v * 100.0, 2)
            metrics[f"{prefix}_dy"] = MetricPoint(
                metric_id=f"{prefix}_dy", category="offensive_val", name=f"{label} 股息率",
                value=dy_pct, unit="%", formatted_value=f"{dy_pct:.2f}%", status="live",
                evidence=SourceEvidence(
                    source_name="蛋卷基金指数估值中心 (雪球)", source_url=dj_page, api_url=dj_url,
                    as_of=dt, fetched_at=fetched, formula=f"{dj_sym} 股息率 yeild × 100%", raw_excerpt=raw_base,
                ),
            )

    # 蛋卷红利基准横向参照（标普红利 CSPSADRP / 红利低波 CSIH30269）
    for dj_sym, mid, label in (("CSPSADRP", "cspsadrp_dy", "标普红利机会(参考) 股息率"), ("CSIH30269", "csih30269_dy", "中证红利低波(参考) 股息率")):
        item = danjuan_map.get(dj_sym)
        if item and safe_float(item.get("yeild")) is not None:
            dy_pct = round(float(item["yeild"]) * 100.0, 2)
            dt = datetime.fromtimestamp(int(item["ts"]) / 1000.0, tz=LOCAL_TZ).strftime("%Y-%m-%d") if item.get("ts") else today_s
            metrics[mid] = MetricPoint(
                metric_id=mid, category="dividend_core", name=label,
                value=dy_pct, unit="%", formatted_value=f"{dy_pct:.2f}%", status="live",
                evidence=SourceEvidence(
                    source_name="蛋卷基金指数估值中心 (红利横向参照)", source_url=dj_page, api_url=dj_url,
                    as_of=dt, fetched_at=fetched, formula=f"{dj_sym} 股息率参考（与红利低波100/南方标普红利50交叉对照）",
                    raw_excerpt=f"{dj_sym}: DY={dy_pct:.2f}%, PE={item.get('pe')}, PB={item.get('pb')}",
                ),
            )

    return sp_div50_holdings


def _fetch_sina_industry_fallback() -> tuple[list[IndustryShareItem], str]:
    """新浪财经行业板块实时成交额（当东财 push2 限流时的稳健零限流备用源）。"""
    url = "https://vip.stock.finance.sina.com.cn/q/view/newSinaHy.php"
    raw = http_get_text(url, headers=SINA_HEADERS, encoding="gbk", timeout=10, retries=2)
    m = re.search(r"=\s*(\{.*\})", raw, re.S)
    if not m:
        raise ValueError("无法解析新浪行业板块返回数据")
    obj = json.loads(m.group(1))
    tmt_kws = ("电子", "通信", "传媒", "软件", "计算机", "互联网", "半导体", "仪器仪表")
    items: list[IndustryShareItem] = []
    total_amt = 0.0
    for code, val in obj.items():
        parts = str(val).split(",")
        if len(parts) < 8:
            continue
        name = parts[1].strip()
        chg = safe_float(parts[5]) or 0.0
        amt = safe_float(parts[7]) or 0.0
        total_amt += amt
        items.append(
            IndustryShareItem(
                bk_code=code,
                name=name,
                is_tmt=any(k in name for k in tmt_kws),
                turnover_1d_yi=round(amt / 1e8, 2),
                share_1d_pct=0.0,
                change_pct=round(chg, 2),
                source_url=f"https://vip.stock.finance.sina.com.cn/mkt/#{code}",
            )
        )
    if total_amt > 0:
        for it in items:
            it.share_1d_pct = round((it.turnover_1d_yi * 1e8 / total_amt) * 100.0, 2)
    items.sort(key=lambda x: x.turnover_1d_yi, reverse=True)
    return items, url


def _sw_five_day_shares(sessions):
    """Average the 31 industry shares separately for each matching session."""
    if not sessions or len(sessions) != 5 or sorted(set(sessions)) != sessions:
        raise ValueError("缺少五个连续市场交易日")
    url = "https://www.swsresearch.com/institute-sw/api/index_analysis/index_analysis_report/?" + urllib.parse.urlencode({
        "page": 1, "page_size": 200, "index_type": "一级行业", "start_date": sessions[0],
        "end_date": sessions[-1], "type": "DAY", "swindexcode": "all",
    })
    rows = http_get_json(url, timeout=10, retries=2)["data"]["results"]
    names = {name for _, name, _ in SHENWAN_31_INDUSTRIES}
    days = {day: {} for day in sessions}
    for row in rows:
        day, name = row["bargaindate"][:10], row["swindexname"]
        share = safe_float(row["bargainsumrate"])
        if day not in days or name in days[day] or share is None or not 0 < share < 100:
            raise ValueError("申万行业日期、占比或重复记录异常")
        days[day][name] = share
    if any(set(items) != names or abs(sum(items.values()) - 100) > 0.2 for items in days.values()):
        raise ValueError("申万行业数据不完整")
    return {name: statistics.mean(day[name] for day in days.values()) for name in sorted(names)}, url


def collect_crowding_and_margin_metrics(
    metrics: dict[str, MetricPoint],
    total_ashare_5d_turnover_yi: float | None,
    warnings: list[str],
    sessions: list[str] | None = None,
    storage: MonitorStorage | None = None,
) -> tuple[list[IndustryShareItem], dict[str, float]]:
    """维度②：行业成交占比（优先申万31行业，自动回退新浪行业板块）+ 热门主线MA250乖离 + 两融集中度。"""
    fetched = _now_str()
    top_industries: list[IndustryShareItem] = []
    margin_summary: dict[str, float] = {}

    # 1) 行业成交额占比：优先东方财富申万31一级行业，若 push2 限流则无缝降级至新浪行业板块
    raw_inds: list[IndustryShareItem] = []
    rows_map = {}
    ind_source_name = ""
    ind_api_url = ""
    ind_status = "live"
    latest_ind_date = sessions[-1] if sessions else datetime.now(LOCAL_TZ).strftime("%Y-%m-%d")
    try:
        sw_shares, sw_url = _sw_five_day_shares(sessions)
    except Exception as exc:
        LOGGER.info("申万五日占比不可用，尝试同五日东财成交额 (%s)", type(exc).__name__)
        sw_shares = {}

    try:
        secids = [f"90.{bk}" for bk, _, _ in SHENWAN_31_INDUSTRIES]
        rows_map, ulist_url = _fetch_eastmoney_ulist(secids, fields="f2,f3,f6,f12,f13,f14,f124")
        total_1d_rmb = 0.0
        for bk, name, is_tmt in SHENWAN_31_INDUSTRIES:
            r = rows_map.get(f"90.{bk}")
            if not r:
                continue
            amt = safe_float(r.get("f6")) or 0.0
            chg = safe_float(r.get("f3")) or 0.0
            total_1d_rmb += amt
            raw_inds.append(
                IndustryShareItem(
                    bk_code=bk, name=name, is_tmt=is_tmt,
                    turnover_1d_yi=round(amt / 1e8, 2), share_1d_pct=0.0,
                    change_pct=chg, source_url=f"https://quote.eastmoney.com/bk/90.{bk}.html",
                )
            )
        if total_1d_rmb > 0:
            for ind in raw_inds:
                ind.share_1d_pct = round((ind.turnover_1d_yi * 1e8 / total_1d_rmb) * 100.0, 2)
        raw_inds.sort(key=lambda x: x.turnover_1d_yi, reverse=True)
        ind_source_name = "东方财富申万一级31行业板块"
        ind_api_url = ulist_url

        # 仅在东财可用时补抓前4大+4个TMT行业5日K线
        denom_5d_rmb = (total_ashare_5d_turnover_yi or 0) * 1e8
        seen_bks: set[str] = set()
        candidates = [] if sw_shares else raw_inds[:4] + [x for x in raw_inds if x.is_tmt]
        for ind in candidates:
            if ind.bk_code in seen_bks:
                continue
            seen_bks.add(ind.bk_code)
            try:
                try:
                    kl, _ = _fetch_em_kline(f"90.{ind.bk_code}", limit=255)
                except (OSError, TimeoutError, ValueError, RuntimeError):
                    time.sleep(0.4)
                    kl, _ = _fetch_em_kline(f"90.{ind.bk_code}", limit=8)
                if (len(kl) >= 5 and [row[0] for row in kl[-5:]] == sessions
                        and all(row[2] > 0 for row in kl[-5:])):
                    latest_ind_date = kl[-1][0]
                    t5 = sum(x[2] for x in kl[-5:])
                    ind.turnover_5d_yi = round(t5 / 1e8, 2)
                    if denom_5d_rmb > 0:
                        ind.share_5d_pct = round((t5 / denom_5d_rmb) * 100.0, 2)
                    closes = [x[1] for x in kl]
                    if len(closes) >= 200:
                        ma250 = sum(closes[-min(250, len(closes)):]) / min(250, len(closes))
                        if ma250 > 0:
                            ind.bias_ma250_pct = round(((closes[-1] / ma250) - 1.0) * 100.0, 2)
                time.sleep(0.15)
            except Exception:
                continue
    except Exception as exc:
        LOGGER.warning("Eastmoney SW31 industry fetch failed, falling back to Sina: %s", exc)
        try:
            raw_inds, ind_api_url = _fetch_sina_industry_fallback()
            ind_source_name = "新浪财经行业板块实时成交额 (备用源)"
            ind_status = "fallback"
        except Exception as exc2:
            warnings.append(f"行业成交额(东财+新浪)均抓取失败: {exc} / {exc2}")

    # 仅归档有明确行情日期的完整样本。五日回补必须与全市场交易日完全相同。
    local_shares = {}
    if storage is not None and sessions and ind_status == "live" and len(raw_inds) == len(SHENWAN_31_INDUSTRIES):
        timestamps = [safe_float(rows_map[f"90.{item.bk_code}"].get("f124")) for item in raw_inds]
        if all(ts and 0 < ts < 1e10 and datetime.fromtimestamp(ts, LOCAL_TZ).date().isoformat() == sessions[-1]
               for ts in timestamps) and all(item.turnover_1d_yi > 0 for item in raw_inds):
            storage.save_industry_shares(sessions[-1], [
                (x.bk_code, x.name, x.share_1d_pct, x.turnover_1d_yi) for x in raw_inds
            ])
        if not sw_shares and not any(item.share_5d_pct is not None for item in raw_inds):
            local_shares, _ = storage.get_industry_5d_avg_shares(min_days=5, sessions=sessions)
            if all(item.bk_code in local_shares for item in raw_inds):
                for ind in raw_inds:
                    ind.share_5d_pct = local_shares[ind.bk_code]
            else:
                local_shares = {}

    if raw_inds:
        top_industries = raw_inds[:10]
        top1_1d = raw_inds[0]
        with_5d = [x for x in raw_inds if x.share_5d_pct is not None]
        top1_5d = max(with_5d, key=lambda x: x.share_5d_pct or 0.0) if with_5d else top1_1d
        tmt_items = [x for x in raw_inds if x.is_tmt]
        tmt_1d_share = round(sum(x.share_1d_pct for x in tmt_items), 2)
        tmt_5d_vals = [x.share_5d_pct for x in tmt_items if x.share_5d_pct is not None]
        has_exact_5d = len(tmt_5d_vals) == sum(is_tmt for _, _, is_tmt in SHENWAN_31_INDUSTRIES)
        top1_5d_val = top1_5d.share_5d_pct if top1_5d.share_5d_pct is not None else top1_1d.share_1d_pct
        tmt_5d_val = round(sum(tmt_5d_vals), 2) if has_exact_5d else tmt_1d_share

        metrics["sw1_top1_1d_share"] = MetricPoint(
            metric_id="sw1_top1_1d_share", category="crowding",
            name=f"最大单行业当日成交占比 ({top1_1d.name})",
            value=top1_1d.share_1d_pct, unit="%", formatted_value=f"{top1_1d.name} {top1_1d.share_1d_pct:.2f}%",
            status=ind_status,
            evidence=SourceEvidence(
                source_name=ind_source_name, source_url=top1_1d.source_url, api_url=ind_api_url,
                as_of=latest_ind_date, fetched_at=fetched,
                formula="最大单一行业当日成交额 / 全行业总成交额",
                raw_excerpt=f"{top1_1d.name}={top1_1d.turnover_1d_yi:.1f}亿 ({top1_1d.share_1d_pct:.2f}%)",
            ),
        )
        metrics["sw1_top1_5d_share"] = MetricPoint(
            metric_id="sw1_top1_5d_share", category="crowding",
            name=f"已核行业最高成交占比 ({top1_5d.name}" + ("·5日" if top1_5d.share_5d_pct is not None else "·当日代理") + ")",
            value=round(top1_5d_val, 2), unit="%", formatted_value=f"{top1_5d.name} {top1_5d_val:.2f}%",
            status="live" if top1_5d.share_5d_pct is not None else "fallback",
            evidence=SourceEvidence(
                source_name=ind_source_name, source_url=top1_5d.source_url, api_url=ind_api_url,
                as_of=latest_ind_date, fetched_at=fetched,
                formula="当日成交前四与泛科技行业中，取同五日成交额占中证全指五日总成交额比例最高者。单日代理不参与评分。",
                raw_excerpt=f"{top1_5d.name}={top1_5d_val:.2f}% | Top3: " + ", ".join(f"{x.name}({x.share_1d_pct:.1f}%)" for x in raw_inds[:3]),
            ),
        )
        metrics["sw1_tmt_5d_share"] = MetricPoint(
            metric_id="sw1_tmt_5d_share", category="crowding",
            name="泛科技 TMT 成交占比" + (" (5日)" if has_exact_5d else " (当日代理)"),
            value=tmt_5d_val, unit="%", formatted_value=f"{tmt_5d_val:.2f}%",
            status="live" if has_exact_5d else "fallback",
            evidence=SourceEvidence(
                source_name=ind_source_name,
                source_url="https://quote.eastmoney.com/center/boardlist.html#industry_board" if ind_status == "live" else "https://vip.stock.finance.sina.com.cn/mkt/#new_dzxx",
                api_url=ind_api_url, as_of=latest_ind_date, fetched_at=fetched,
                formula="电子、计算机、通信、传媒五日成交额合计 / 中证全指同五日成交额。缺项仅展示当日代理。",
                raw_excerpt=", ".join(f"{x.name} {(x.share_5d_pct if has_exact_5d else x.share_1d_pct):.2f}%" for x in tmt_items),
            ),
        )

    if local_shares:
        for key in ("sw1_top1_5d_share", "sw1_tmt_5d_share"):
            ev = metrics[key].evidence
            ev.source_name += " · 本地五日归档"
            ev.formula = f"{sessions[0]} 至 {sessions[-1]} 逐日计算31个行业的成交额占比，再取五日均值。" + (
                "取最高行业。" if key == "sw1_top1_5d_share" else "合计电子、计算机、通信、传媒。"
            )

    if sw_shares:
        # Keep daily turnover from the quote provider separate from the five-day series.
        for item in top_industries:
            if ind_status == "live" and item.name in sw_shares:
                item.share_5d_pct = round(sw_shares[item.name], 2)
        leading = max(sw_shares, key=sw_shares.get)
        technology = [name for _, name, flag in SHENWAN_31_INDUSTRIES if flag]
        for key, title, names in (
            ("sw1_top1_5d_share", f"单行业最高成交占比（{leading}）", [leading]),
            ("sw1_tmt_5d_share", "泛科技成交占比", technology),
        ):
            value = round(sum(sw_shares[name] for name in names), 2)
            metrics[key] = MetricPoint(
                metric_id=key, category="crowding", name=title + " · 五日均值", value=value, unit="%",
                formatted_value=(leading + " " if len(names) == 1 else "") + f"{value:.2f}%", status="live",
                evidence=SourceEvidence(
                    source_name="申万宏源研究 · 一级行业指数分析",
                    source_url="https://www.swsresearch.com/institute_sw/allIndex/analysisIndex",
                    api_url=sw_url, as_of=sessions[-1], fetched_at=fetched,
                    formula="申万31行业每日成交占比，核对每天合计100%后，对最近五个交易日等权平均。"
                            + ("取最高行业。" if len(names) == 1 else "合计电子、计算机、通信、传媒。"),
                    raw_excerpt=f"{sessions[0]} 至 {sessions[-1]} · " + "、".join(
                        f"{name} {sw_shares[name]:.2f}%" for name in names),
                ),
            )

    # 2) 热门主线相对 MA250 最大乖离率（优先腾讯日K线，零限流！）
    bias_list: list[tuple[str, float, str, str, str]] = []
    for tx_code, secid, label, page_url in HOT_MAINLINE_PROXIES:
        try:
            kl, kurl = _fetch_kline_resilient(tx_code=tx_code, secid=secid, limit=255)
            closes = [x[1] for x in kl]
            if len(closes) >= 200:
                win = min(250, len(closes))
                ma250 = sum(closes[-win:]) / win
                if ma250 > 0:
                    bias = round(((closes[-1] / ma250) - 1.0) * 100.0, 2)
                    bias_list.append((label, bias, kl[-1][0], page_url, kurl))
        except Exception as exc:
            warnings.append(f"主线代理 {label} MA250 计算失败: {exc}")

    if bias_list:
        hottest = max(bias_list, key=lambda x: x[1])
        metrics["hot_mainline_ma250_bias"] = MetricPoint(
            metric_id="hot_mainline_ma250_bias", category="crowding",
            name=f"热门主线相对 MA250 最大乖离率 ({hottest[0]})",
            value=hottest[1], unit="%", formatted_value=f"{hottest[0]} {hottest[1]:+.2f}%", status="live",
            evidence=SourceEvidence(
                source_name="腾讯财经日K线 (热门主线监测池: 半导体ETF/通信ETF/5G/科创50)",
                source_url=hottest[3], api_url=hottest[4], as_of=hottest[2], fetched_at=fetched,
                formula="乖离率 = (最新收盘价 / 近250日均价 - 1) × 100%，取监测池最大值（>+40% 红灯）",
                raw_excerpt=" | ".join(f"{x[0]} {x[1]:+.1f}%" for x in bias_list),
            ),
        )

    # 3) 沪深全市场两融余额、占流通市值比 & 头部前50个股集中度
    rzrq_url = (
        "https://datacenter-web.eastmoney.com/api/data/v1/get?"
        + urllib.parse.urlencode(
            {
                "reportName": "RPTA_RZRQ_LSHJ",
                "columns": "DIM_DATE,RZYE,RZYEZB,RZMRE,RZRQYE",
                "pageNumber": "1",
                "pageSize": "25",
                "sortColumns": "DIM_DATE",
                "sortTypes": "-1",
            }
        )
    )
    try:
        rz_data = http_get_json(rzrq_url)
        rz_rows = ((rz_data if isinstance(rz_data, dict) else {}).get("result") or {}).get("data") or []
        if rz_rows:
            latest_rz = rz_rows[0]
            dt_rz = _fmt_date_ymd(str(latest_rz.get("DIM_DATE") or ""))
            rzye_rmb = safe_float(latest_rz.get("RZYE"))
            rzyezb = safe_float(latest_rz.get("RZYEZB"))
            if rzye_rmb is not None:
                rzye_yi = round(rzye_rmb / 1e8, 2)
                margin_summary["latest_yi"] = rzye_yi
                metrics["margin_balance_yi"] = MetricPoint(
                    metric_id="margin_balance_yi", category="crowding", name="全市场融资余额",
                    value=rzye_yi, unit="亿元", formatted_value=f"{rzye_yi:,.1f} 亿元", status="live",
                    evidence=SourceEvidence(
                        source_name="沪深交易所两融汇总 (东方财富数据中心)",
                        source_url="https://data.eastmoney.com/rzrq/total.html", api_url=rzrq_url,
                        as_of=dt_rz, fetched_at=fetched,
                        formula="沪深两市融资余额合计 (RPTA_RZRQ_LSHJ.RZYE / 1e8)",
                        raw_excerpt=f"DATE={dt_rz}, RZYE={rzye_yi:.2f}亿, 占流通市值={rzyezb}%",
                    ),
                )
                if len(rz_rows) >= 6:
                    prev5 = safe_float(rz_rows[5].get("RZYE"))
                    if prev5 is not None:
                        chg5_yi = round((rzye_rmb - prev5) / 1e8, 2)
                        margin_summary["chg5_yi"] = chg5_yi
                        metrics["margin_5d_chg_yi"] = MetricPoint(
                            metric_id="margin_5d_chg_yi", category="sentiment", name="融资余额近 5 交易日净变动",
                            value=chg5_yi, unit="亿元", formatted_value=f"{chg5_yi:+.1f} 亿元", status="live",
                            evidence=SourceEvidence(
                                source_name="沪深交易所两融汇总 (东方财富数据中心)",
                                source_url="https://data.eastmoney.com/rzrq/total.html", api_url=rzrq_url,
                                as_of=dt_rz, fetched_at=fetched,
                                formula="最新融资余额 - 5个交易日前融资余额",
                                raw_excerpt=f"{dt_rz} ({rzye_yi:.1f}亿) vs {_fmt_date_ymd(str(rz_rows[5].get('DIM_DATE') or ''))} ({prev5/1e8:.1f}亿)",
                            ),
                        )
                if len(rz_rows) >= 11:
                    prev10 = safe_float(rz_rows[10].get("RZYE"))
                    if prev5 and prev10 and prev5 > 0 and prev10 > 0:
                        prior = round((prev5 - prev10) / 1e8, 2)
                        metrics["margin_prior5_yi"] = MetricPoint(
                            metric_id="margin_prior5_yi", category="crowding", name="前一个5交易日融资余额变化",
                            value=prior, unit="亿元", formatted_value=f"{prior:+.1f} 亿元", status="live",
                            evidence=SourceEvidence(
                                source_name="沪深交易所两融汇总 (东方财富数据中心)",
                                source_url="https://data.eastmoney.com/rzrq/total.html", api_url=rzrq_url,
                                as_of=dt_rz, fetched_at=fetched,
                                formula="5个交易日前融资余额 − 10个交易日前融资余额，与最近5日不重叠",
                                raw_excerpt=f"{rz_rows[10]['DIM_DATE']} → {rz_rows[5]['DIM_DATE']}",
                            ),
                        )
                if len(rz_rows) >= 21:
                    prev20 = safe_float(rz_rows[20].get("RZYE"))
                    if prev20 and prev20 > 0:
                        chg20_pct = round(((rzye_rmb / prev20) - 1.0) * 100.0, 2)
                        margin_summary["chg20_pct"] = chg20_pct
                        metrics["margin_20d_chg_pct"] = MetricPoint(
                            metric_id="margin_20d_chg_pct", category="sentiment", name="两融余额近 20 交易日增速",
                            value=chg20_pct, unit="%", formatted_value=f"{chg20_pct:+.2f}%", status="live",
                            evidence=SourceEvidence(
                                source_name="沪深交易所两融汇总 (东方财富数据中心)",
                                source_url="https://data.eastmoney.com/rzrq/total.html", api_url=rzrq_url,
                                as_of=dt_rz, fetched_at=fetched,
                                formula="(最新融资余额 / 20交易日前融资余额 - 1) × 100%",
                                raw_excerpt=f"{rzye_yi:.1f}亿 vs {prev20/1e8:.1f}亿 ({chg20_pct:+.2f}%)",
                            ),
                        )
            if rzyezb is not None:
                metrics["margin_float_ratio"] = MetricPoint(
                    metric_id="margin_float_ratio", category="crowding", name="融资余额占 A 股流通市值比",
                    value=round(rzyezb, 2), unit="%", formatted_value=f"{rzyezb:.2f}%", status="live",
                    evidence=SourceEvidence(
                        source_name="沪深交易所两融汇总 (东方财富数据中心)",
                        source_url="https://data.eastmoney.com/rzrq/total.html", api_url=rzrq_url,
                        as_of=dt_rz, fetched_at=fetched,
                        formula="融资余额 / A股流通总市值 (RPTA_RZRQ_LSHJ.RZYEZB)",
                        raw_excerpt=f"RZYEZB={rzyezb:.3f}%",
                    ),
                )
            if rzye_rmb and rzye_rmb > 0:
                gg_url = (
                    "https://datacenter-web.eastmoney.com/api/data/v1/get?"
                    + urllib.parse.urlencode(
                        {
                            "reportName": "RPTA_WEB_RZRQ_GGMX",
                            "columns": "DATE,SCODE,SECNAME,RZYE",
                            "pageNumber": "1",
                            "pageSize": "50",
                            "sortColumns": "DATE,RZYE",
                            "sortTypes": "-1,-1",
                        }
                    )
                )
                try:
                    gg_data = http_get_json(gg_url)
                    gg_rows = ((gg_data if isinstance(gg_data, dict) else {}).get("result") or {}).get("data") or []
                    if gg_rows:
                        top_dt = _fmt_date_ymd(str(gg_rows[0].get("DATE") or ""))
                        same_day = [r for r in gg_rows if _fmt_date_ymd(str(r.get("DATE") or "")) == top_dt]
                        top50_sum = sum(safe_float(r.get("RZYE")) or 0.0 for r in same_day)
                        share50 = round((top50_sum / rzye_rmb) * 100.0, 2)
                        top3 = ", ".join(
                            f"{r.get('SECNAME')}({(safe_float(r.get('RZYE')) or 0)/1e8:.0f}亿)" for r in same_day[:3]
                        )
                        metrics["margin_top50_share"] = MetricPoint(
                            metric_id="margin_top50_share", category="crowding",
                            name="两融前 50 大个股占全市场融资余额比",
                            value=share50, unit="%", formatted_value=f"{share50:.2f}%", status="live",
                            evidence=SourceEvidence(
                                source_name="沪深交易所两融个股明细 (东方财富数据中心)",
                                source_url="https://data.eastmoney.com/rzrq/detail/all.html", api_url=gg_url,
                                as_of=top_dt, fetched_at=fetched,
                                formula="融资余额前50大个股合计 / 全市场融资余额",
                                raw_excerpt=f"Top50合计={top50_sum/1e8:.1f}亿 ({share50:.2f}%) | Top3: {top3}",
                            ),
                        )
                except Exception as exc:
                    warnings.append(f"两融个股前50集中度获取失败: {exc}")
    except Exception as exc:
        warnings.append(f"两融汇总数据抓取失败: {exc}")

    return top_industries, margin_summary


def _fetch_sse_etf_shares_on_date(stat_date: str, codes: set[str]) -> tuple[dict[str, float], str]:
    url = (
        "https://query.sse.com.cn/commonQuery.do?"
        + urllib.parse.urlencode(
            {
                "sqlId": "COMMON_SSE_ZQPZ_ETFZL_XXPL_ETFGM_SEARCH_L",
                "STAT_DATE": stat_date,
                "pageHelp.pageSize": "1200",
                "pageHelp.pageNo": "1",
            }
        )
    )
    data = http_get_json(url, headers=SSE_HEADERS, timeout=15)
    rows = (data if isinstance(data, dict) else {}).get("result") or []
    found: dict[str, float] = {}
    for row in rows:
        code = str(row.get("SEC_CODE") or "").strip()
        if code in codes:
            vol = safe_float(row.get("TOT_VOL"))
            if vol is not None:
                found[code] = vol
    return found, url


def _fetch_szse_etf_share_latest(code: str) -> tuple[float | None, str, str]:
    url = (
        "https://www.szse.cn/api/report/ShowReport/data?"
        + urllib.parse.urlencode(
            {
                "SHOWTYPE": "JSON",
                "CATALOGID": "1945",
                "TABKEY": "tab1",
                "txtQueryKeyAndJC": code,
            }
        )
    )
    try:
        data = http_get_json(url, headers=SZSE_HEADERS, timeout=12)
        if isinstance(data, list) and data:
            sub_dt = str((data[0].get("metadata") or {}).get("subname") or "").strip()
            for row in data[0].get("data") or []:
                if code in str(row.get("sys_key") or ""):
                    dqgm = safe_float(row.get("dqgm"))
                    if dqgm is not None:
                        return dqgm, sub_dt or datetime.now(LOCAL_TZ).strftime("%Y-%m-%d"), url
    except Exception as exc:
        LOGGER.warning("SZSE official share fetch failed for %s: %s", code, exc)
    return None, "", url


def collect_national_team_etf_metrics(
    metrics: dict[str, MetricPoint],
    trading_dates: list[str],
    storage,
    warnings: list[str],
) -> list[EtfFlowItem]:
    """维度③ / 逃顶②：核心 6 只样本宽基 ETF 官方份额净申赎（腾讯日K线定价 + 上交所/深交所官方份额）。"""
    fetched = _now_str()
    sse_codes = {e["code"] for e in CORE_NATIONAL_TEAM_ETFS if e["exchange"] == "SSE"}
    etf_items: list[EtfFlowItem] = []

    # 1) 优先通过腾讯日K线获取 6 只 ETF 近 40 日价格与成交额（零限流！）
    etf_klines: dict[str, list[tuple[str, float, float]]] = {}
    for cfg in CORE_NATIONAL_TEAM_ETFS:
        try:
            kl, _ = _fetch_kline_resilient(tx_code=cfg["tx"], secid=cfg["secid"], limit=40)
            etf_klines[cfg["code"]] = kl
        except Exception as exc:
            warnings.append(f"ETF {cfg['code']} K线获取失败: {exc}")

    # 额外用腾讯快照兜底最新价，确保价格绝不为 0
    tx_etf_snaps: dict[str, dict] = {}
    try:
        tx_etf_snaps, _ = _fetch_tencent_snapshots([c["tx"] for c in CORE_NATIONAL_TEAM_ETFS])
    except Exception:
        pass

    ref_dates = [r[0] for r in etf_klines.get("510300", [])] or trading_dates
    if not ref_dates:
        today = datetime.now(LOCAL_TZ)
        ref_dates = [(today - timedelta(days=d)).strftime("%Y-%m-%d") for d in range(45, -1, -1)]

    sse_latest_date = ""
    sse_latest_map: dict[str, float] = {}
    sse_latest_url = ""
    latest_idx = len(ref_dates) - 1
    for back in range(0, min(5, len(ref_dates))):
        cand_idx = len(ref_dates) - 1 - back
        cand_dt = ref_dates[cand_idx]
        try:
            found, u = _fetch_sse_etf_shares_on_date(cand_dt, sse_codes)
            if len(found) >= 4:
                sse_latest_date = cand_dt
                sse_latest_map = found
                sse_latest_url = u
                latest_idx = cand_idx
                break
        except Exception as exc:
            warnings.append(f"上交所 ETF 份额接口 ({cand_dt}) 查询异常: {exc}")

    sse_hist_maps: dict[str, tuple[str, dict[str, float]]] = {}
    for label, offset in (("2w", 10), ("4w", 20), ("6w", 30)):
        if not sse_latest_date:
            continue
        target_idx = max(0, latest_idx - offset)
        for shift in (0, -1, 1, -2):
            idx = target_idx + shift
            if 0 <= idx < latest_idx:
                dt = ref_dates[idx]
                try:
                    found, _ = _fetch_sse_etf_shares_on_date(dt, sse_codes)
                    if len(found) >= 4:
                        sse_hist_maps[label] = (dt, found)
                        break
                except Exception:
                    continue

    def _avg_price_between(code: str, tx_code: str, start_dt: str, end_dt: str) -> float | None:
        kl = etf_klines.get(code) or []
        sub = [r[1] for r in kl if start_dt <= r[0] <= end_dt and r[1] > 0]
        if sub:
            return sum(sub) / len(sub)
        if kl and kl[-1][1] > 0:
            return kl[-1][1]
        snap = tx_etf_snaps.get(tx_code)
        return snap["price"] if snap and snap["price"] > 0 else None

    def _vol_spike(code: str) -> float | None:
        kl = etf_klines.get(code) or []
        if len(kl) < 20:
            return None
        avg5 = sum(r[2] for r in kl[-5:]) / 5.0
        avg20 = sum(r[2] for r in kl[-20:]) / 20.0
        return round(avg5 / avg20, 2) if avg20 > 0 else None

    total_2w_yi = total_4w_yi = total_6w_yi = 0.0
    has_2w = has_4w = has_6w = False
    spike_vals: list[float] = []

    for cfg in CORE_NATIONAL_TEAM_ETFS:
        code = cfg["code"]
        tx_code = cfg["tx"]
        kl = etf_klines.get(code) or []
        snap = tx_etf_snaps.get(tx_code)
        latest_price = kl[-1][1] if kl else (snap["price"] if snap else 0.0)
        spike = _vol_spike(code)
        if spike is not None:
            spike_vals.append(spike)

        if cfg["exchange"] == "SSE":
            sh_now = sse_latest_map.get(code)
            if sh_now is None:
                continue
            if storage is not None and sse_latest_date and latest_price > 0:
                storage.save_etf_share(sse_latest_date, code, sh_now, latest_price)

            d2 = f2 = d4 = f4 = d6 = f6 = None
            if "2w" in sse_hist_maps and code in sse_hist_maps["2w"][1]:
                dt2, m2 = sse_hist_maps["2w"]
                px = _avg_price_between(code, tx_code, dt2, sse_latest_date)
                if px and px > 0:
                    d2 = round(sh_now - m2[code], 2)
                    f2 = round(d2 * px / 10000.0, 2)
                    total_2w_yi += f2
                    has_2w = True
            if "4w" in sse_hist_maps and code in sse_hist_maps["4w"][1]:
                dt4, m4 = sse_hist_maps["4w"]
                px = _avg_price_between(code, tx_code, dt4, sse_latest_date)
                if px and px > 0:
                    d4 = round(sh_now - m4[code], 2)
                    f4 = round(d4 * px / 10000.0, 2)
                    total_4w_yi += f4
                    has_4w = True
            if "6w" in sse_hist_maps and code in sse_hist_maps["6w"][1]:
                dt6, m6 = sse_hist_maps["6w"]
                px = _avg_price_between(code, tx_code, dt6, sse_latest_date)
                if px and px > 0:
                    d6 = round(sh_now - m6[code], 2)
                    f6 = round(d6 * px / 10000.0, 2)
                    total_6w_yi += f6
                    has_6w = True

            etf_items.append(
                EtfFlowItem(
                    code=code, name=cfg["name"], exchange="SSE", price=round(latest_price, 3),
                    latest_date=sse_latest_date, latest_shares_wan=round(sh_now, 2),
                    delta_2w_wan=d2, flow_2w_yi=f2, delta_4w_wan=d4, flow_4w_yi=f4, delta_6w_wan=d6, flow_6w_yi=f6,
                    vol_spike_ratio=spike, basis_note="上交所官方日度ETF份额历史直算",
                    source_url="https://www.sse.com.cn/market/funddata/volumn/etfvolumn/", api_url=sse_latest_url,
                )
            )
        else:
            sh_now, sz_date, sz_url = _fetch_szse_etf_share_latest(code)
            if sh_now is None:
                continue
            if storage is not None and sz_date and latest_price > 0:
                storage.save_etf_share(sz_date, code, sh_now, latest_price)

            d2 = f2 = d4 = f4 = d6 = f6 = None
            basis = "深交所官方最新规模(本地SQLite累计追踪中)"
            if storage is not None and sz_date:
                for label, days_back in (("2w", 14), ("4w", 28), ("6w", 42)):
                    hist = storage.get_etf_share_near(code, sz_date, days_back)
                    if hist is not None:
                        hist_dt, hist_sh = hist
                        px = _avg_price_between(code, tx_code, hist_dt, sz_date)
                        if px and px > 0:
                            delta = round(sh_now - hist_sh, 2)
                            flow = round(delta * px / 10000.0, 2)
                            if label == "2w":
                                d2, f2 = delta, flow
                                total_2w_yi += flow
                                has_2w = True
                            elif label == "4w":
                                d4, f4 = delta, flow
                                total_4w_yi += flow
                                has_4w = True
                            elif label == "6w":
                                d6, f6 = delta, flow
                                total_6w_yi += flow
                                has_6w = True
                            basis = "深交所官方规模 + 本地SQLite历史留痕计算"

            etf_items.append(
                EtfFlowItem(
                    code=code, name=cfg["name"], exchange="SZSE", price=round(latest_price, 3),
                    latest_date=sz_date, latest_shares_wan=round(sh_now, 2),
                    delta_2w_wan=d2, flow_2w_yi=f2, delta_4w_wan=d4, flow_4w_yi=f4, delta_6w_wan=d6, flow_6w_yi=f6,
                    vol_spike_ratio=spike, basis_note=basis,
                    source_url="https://www.szse.cn/market/product/list/etfList/index.html", api_url=sz_url,
                )
            )

    dt2_str = sse_hist_maps["2w"][0] if "2w" in sse_hist_maps else "-"
    dt4_str = sse_hist_maps["4w"][0] if "4w" in sse_hist_maps else "-"
    dt6_str = sse_hist_maps["6w"][0] if "6w" in sse_hist_maps else "-"

    for mid, mname, ok, val, win_desc in (
        ("nt_flow_2w_yi", "样本宽基ETF 近2周估算净申赎", has_2w, round(total_2w_yi, 1), f"{dt2_str} → {sse_latest_date}"),
        ("nt_flow_4w_yi", "样本宽基ETF 近4周估算净申赎", has_4w, round(total_4w_yi, 1), f"{dt4_str} → {sse_latest_date}"),
        ("nt_flow_6w_yi", "样本宽基ETF 近6周估算净申赎", has_6w, round(total_6w_yi, 1), f"{dt6_str} → {sse_latest_date}"),
    ):
        if ok:
            metrics[mid] = MetricPoint(
                metric_id=mid, category="national_team", name=mname,
                value=val, unit="亿元", formatted_value=f"{val:+.1f} 亿元", status="live",
                evidence=SourceEvidence(
                    source_name="上交所官方 ETF 每日规模公告 (5大沪市核心ETF + 159915追踪)",
                    source_url="https://www.sse.com.cn/market/funddata/volumn/etfvolumn/",
                    api_url=sse_latest_url, as_of=sse_latest_date, fetched_at=fetched,
                    formula="Σ (各ETF期末份额 - 期初份额) × 区间日均价 / 10000（覆盖 510300/510310/510330/510050/588000 及有历史记录的 159915）",
                    raw_excerpt=f"区间 {win_desc} | 估算合计 {val:+.1f}亿元",
                ),
            )
        else:
            metrics[mid] = _make_unavailable(
                mid, "national_team", mname, "上交所/深交所 ETF 规模公告",
                "https://www.sse.com.cn/market/funddata/volumn/etfvolumn/", sse_latest_url,
                "未能获取交易所历史ETF份额或价格",
            )

    if spike_vals:
        avg_spike = round(sum(spike_vals) / len(spike_vals), 2)
        metrics["nt_vol_spike_ratio"] = MetricPoint(
            metric_id="nt_vol_spike_ratio", category="national_team",
            name="核心6只宽基ETF 近5日/20日成交额放大倍数",
            value=avg_spike, unit="x", formatted_value=f"{avg_spike:.2f}x", status="live",
            evidence=SourceEvidence(
                source_name="腾讯财经 6只核心ETF日K线量能",
                source_url="https://quote.eastmoney.com/sh510300.html",
                api_url="https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=sh510300,day,,,40,qfq",
                as_of=sse_latest_date or datetime.now(LOCAL_TZ).strftime("%Y-%m-%d"), fetched_at=fetched,
                formula="6只核心ETF各自(近5日日均成交额 / 近20日日均成交额)的算术均值",
                raw_excerpt=", ".join(f"{e.code}={e.vol_spike_ratio:.2f}x" for e in etf_items if e.vol_spike_ratio is not None),
            ),
        )

    return etf_items


def collect_turnover(metrics, warnings):
    fetched = _now_str()
    total_5d_turnover_yi: float | None = None
    pct_250: float | None = None
    ratio_60: float | None = None
    latest_dt = datetime.now(LOCAL_TZ).strftime("%Y-%m-%d")
    turn_api_url = ""

    dates = []
    # 1) 全A（中证全指 000985）近 250 交易日官方成交额序列（CSIndex 单次请求，100%官方零限流！）
    try:
        rows_985, turn_api_url = _fetch_csindex_perf_history("000985", days=420)
        turnovers_yi = [
            (_fmt_date_ymd(str(r.get("tradeDate") or "")), float(r["tradingValue"]))
            for r in rows_985
            if safe_float(r.get("tradingValue")) and float(r["tradingValue"]) > 0
        ]
        if len(turnovers_yi) >= 20:
            latest_dt = turnovers_yi[-1][0]
            vals = [x[1] for x in turnovers_yi]
            t_1d_yi = round(vals[-1], 1)
            dates = [entry[0] for entry in turnovers_yi[-5:]]
            last5 = vals[-5:]
            total_5d_turnover_yi = sum(last5)
            t_5d_yi = round(total_5d_turnover_yi / len(last5), 1)
            win250 = vals[-min(250, len(vals)):]
            pct_250 = round((sum(1 for x in win250 if x <= t_5d_yi) / len(win250)) * 100.0, 1)
            win60 = vals[-min(60, len(vals)):]
            avg60 = sum(win60) / len(win60)
            ratio_60 = round(t_5d_yi / avg60, 2) if avg60 > 0 else 1.0

            metrics["ashare_turnover_1d_yi"] = MetricPoint(
                metric_id="ashare_turnover_1d_yi", category="sentiment", name="全A (中证全指 000985) 最新成交额",
                value=t_1d_yi, unit="亿元", formatted_value=f"{t_1d_yi:,.1f} 亿元", status="live",
                evidence=SourceEvidence(
                    source_name="中证指数有限公司官方行情 (000985 中证全指)",
                    source_url="https://www.csindex.com.cn/#/indices/family/detail?indexCode=000985",
                    api_url=turn_api_url, as_of=latest_dt, fetched_at=fetched,
                    formula="中证全指成分股(覆盖全A)每日总成交金额 tradingValue（亿元）",
                    raw_excerpt=f"Date={latest_dt}, tradingValue={t_1d_yi:,.1f}亿",
                ),
            )
            metrics["ashare_turnover_5d_yi"] = MetricPoint(
                metric_id="ashare_turnover_5d_yi", category="sentiment", name="全A 近 5 日日均成交额",
                value=t_5d_yi, unit="亿元", formatted_value=f"{t_5d_yi:,.1f} 亿元", status="live",
                evidence=SourceEvidence(
                    source_name="中证指数有限公司官方行情 (000985 近5交易日)",
                    source_url="https://www.csindex.com.cn/#/indices/family/detail?indexCode=000985",
                    api_url=turn_api_url, as_of=latest_dt, fetched_at=fetched,
                    formula="中证全指最近5个交易日成交额算术均值",
                    raw_excerpt=f"5日日均={t_5d_yi:,.1f}亿 | 60日均量={avg60:,.1f}亿",
                ),
            )
            metrics["ashare_turnover_250d_pct"] = MetricPoint(
                metric_id="ashare_turnover_250d_pct", category="sentiment", name="全A 5日均量近 250 日历史分位",
                value=pct_250, unit="%", formatted_value=f"{pct_250:.1f}%", status="live",
                evidence=SourceEvidence(
                    source_name="中证指数有限公司官方 000985 近250日序列",
                    source_url="https://www.csindex.com.cn/#/indices/family/detail?indexCode=000985",
                    api_url=turn_api_url, as_of=latest_dt, fetched_at=fetched,
                    formula="全A近5日日均成交额在近250个交易日中的百分位（≤25% 为阶段地量）",
                    raw_excerpt=f"250日分位={pct_250:.1f}% (n={len(win250)})",
                ),
            )
            metrics["ashare_turnover_vs_60d"] = MetricPoint(
                metric_id="ashare_turnover_vs_60d", category="sentiment", name="全A 5日均量 / 60日均量比",
                value=ratio_60, unit="x", formatted_value=f"{ratio_60:.2f}x", status="live",
                evidence=SourceEvidence(
                    source_name="中证指数有限公司官方 000985 近60日序列",
                    source_url="https://www.csindex.com.cn/#/indices/family/detail?indexCode=000985",
                    api_url=turn_api_url, as_of=latest_dt, fetched_at=fetched,
                    formula="近5日日均成交额 / 近60日日均成交额（<0.80 缩量冷却，>1.30 放量亢奋）",
                    raw_excerpt=f"{t_5d_yi:,.1f}亿 / {avg60:,.1f}亿 = {ratio_60:.2f}x",
                ),
            )
    except Exception as exc:
        warnings.append(f"全A 250日成交额序列 (CSIndex 000985) 获取失败: {exc}")

    return total_5d_turnover_yi, dates, pct_250, ratio_60, latest_dt, turn_api_url


def collect_sentiment_metrics(
    metrics: dict[str, MetricPoint],
    klines_cache: dict[str, list[tuple[str, float, float]]],
    margin_summary: dict[str, float],
    warnings: list[str],
    turnover=None,
) -> float | None:
    """维度④ / 逃顶⑤：基于中证全指官方 250 日成交额序列 + 小盘vs红利超额收益 + 两融增速构建透明情绪温度计。"""
    fetched = _now_str()
    total_5d_turnover_yi, _, pct_250, ratio_60, latest_dt, turn_api_url = turnover or collect_turnover(metrics, warnings)

    # 2) 全A 涨跌家数广度（东财可用时顺带抓，失败不阻断情绪计算）
    try:
        br_map, br_url = _fetch_eastmoney_ulist(["1.000001", "0.399001", "0.899050"], fields="f12,f13,f14,f104,f105,f106")
        ups = sum(int(safe_float(r.get("f104")) or 0) for r in br_map.values())
        downs = sum(int(safe_float(r.get("f105")) or 0) for r in br_map.values())
        flats = sum(int(safe_float(r.get("f106")) or 0) for r in br_map.values())
        if ups + downs + flats > 0:
            up_ratio = round((ups / (ups + downs + flats)) * 100.0, 1)
            metrics["market_up_ratio"] = MetricPoint(
                metric_id="market_up_ratio", category="sentiment", name="全A 当日上涨家数占比",
                value=up_ratio, unit="%", formatted_value=f"{up_ratio:.1f}% ({ups}涨/{downs}跌)", status="live",
                evidence=SourceEvidence(
                    source_name="东方财富沪深北市场涨跌家数实时统计",
                    source_url="https://quote.eastmoney.com/center/", api_url=br_url,
                    as_of=datetime.now(LOCAL_TZ).strftime("%Y-%m-%d"), fetched_at=fetched,
                    formula="沪+深+北 上涨家数 / (上涨 + 下跌 + 平盘)",
                    raw_excerpt=f"上涨={ups}, 下跌={downs}, 平盘={flats}",
                ),
            )
    except Exception:
        pass

    # 3) 中证1000 vs 红利低波/中证红利 20日超额收益（来自腾讯日K线缓存）
    spread_20d: float | None = None
    kl_1000 = klines_cache.get("1.000852")
    kl_div = klines_cache.get("1.512890") or klines_cache.get("1.000922")
    if kl_1000 and kl_div and len(kl_1000) >= 21 and len(kl_div) >= 21:
        r_1000 = ((kl_1000[-1][1] / kl_1000[-21][1]) - 1.0) * 100.0
        r_div = ((kl_div[-1][1] / kl_div[-21][1]) - 1.0) * 100.0
        spread_20d = round(r_1000 - r_div, 2)
        metrics["small_vs_div_20d_spread"] = MetricPoint(
            metric_id="small_vs_div_20d_spread", category="sentiment",
            name="中证1000 − 红利低波 近20日超额收益",
            value=spread_20d, unit="pct", formatted_value=f"{spread_20d:+.2f} pct", status="live",
            evidence=SourceEvidence(
                source_name="腾讯财经日K线 (000852 中证1000 vs 红利低波)",
                source_url="https://quote.eastmoney.com/zs000852.html",
                api_url="https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=sh000852,day,,,260,qfq",
                as_of=kl_1000[-1][0], fetched_at=fetched,
                formula="中证1000近20日涨跌幅 - 红利低波近20日涨跌幅（正值极大代表小微盘题材狂热拷打红利）",
                raw_excerpt=f"中证1000 20日={r_1000:+.2f}%, 红利 20日={r_div:+.2f}%",
            ),
        )

    # 4) 综合情绪温度计 [-1.5, +1.5]
    components: list[tuple[str, float, float]] = []
    if pct_250 is not None:
        components.append(("成交250日分位", max(-1.5, min(1.5, ((pct_250 - 50.0) / 50.0) * 1.5)), 0.35))
    if ratio_60 is not None:
        components.append(("5日/60日量比", max(-1.5, min(1.5, (ratio_60 - 1.0) * 3.0)), 0.25))
    if "chg20_pct" in margin_summary:
        components.append(("两融20日增速", max(-1.5, min(1.5, margin_summary["chg20_pct"] / 4.0)), 0.20))
    if spread_20d is not None:
        components.append(("小盘vs红利20日差", max(-1.5, min(1.5, spread_20d / 8.0)), 0.20))

    if components:
        w_sum = sum(w for _, _, w in components)
        sent_val = round(sum(v * w for _, v, w in components) / w_sum, 2)
        metrics["sentiment_index"] = MetricPoint(
            metric_id="sentiment_index", category="sentiment",
            name="A股高频情绪温度计 (代理区间 -1.5 ~ +1.5)",
            value=sent_val, unit="", formatted_value=f"{sent_val:+.2f}", status="live",
            evidence=SourceEvidence(
                source_name="多维量价情绪合成代理 (CSIndex全A成交+两融+小盘/红利差)",
                source_url="https://www.csindex.com.cn/#/indices/family/detail?indexCode=000985",
                api_url=turn_api_url, as_of=latest_dt, fetched_at=fetched,
                formula="0.35×成交250日分位 + 0.25×(5日/60日量比) + 0.20×两融20日增速 + 0.20×(中证1000-红利20日差)；≤-0.8 冰点，≥+0.8 过热",
                raw_excerpt=" | ".join(f"{n}={v:+.2f}(权{int(w*100)}%)" for n, v, w in components),
            ),
        )

    return total_5d_turnover_yi


def collect_liquidity_and_hk_metrics(
    metrics: dict[str, MetricPoint],
    treasury_rows: list[dict],
    danjuan_map: dict[str, dict],
    warnings: list[str],
) -> None:
    """维度⑤ / 逃顶④ / 港股狙击开关：美债10Y、原油、DXY、USDCNH、AH溢价、南向资金、HIBOR、SHIBOR、M1-M2。"""
    fetched = _now_str()
    today_s = datetime.now(LOCAL_TZ).strftime("%Y-%m-%d")

    # 1) 美国 10 年期国债收益率
    us10y: float | None = None
    us10y_date = ""
    for r in treasury_rows:
        val = safe_float(r.get("EMG00001310"))
        if val is not None:
            us10y = val
            us10y_date = _fmt_date_ymd(str(r.get("SOLAR_DATE") or ""))
            break
    if us10y is not None:
        metrics["us10y_yield"] = MetricPoint(
            metric_id="us10y_yield", category="liquidity", name="美国 10 年期国债收益率",
            value=round(us10y, 2), unit="%", formatted_value=f"{us10y:.2f}%", status="live",
            evidence=SourceEvidence(
                source_name="美国财政部 / 东方财富中美收益率表 (RPTA_WEB_TREASURYYIELD)",
                source_url="https://data.eastmoney.com/cjsj/zgzs.html",
                api_url="https://datacenter-web.eastmoney.com/api/data/v1/get?reportName=RPTA_WEB_TREASURYYIELD&pageSize=5&sortColumns=SOLAR_DATE&sortTypes=-1",
                as_of=us10y_date, fetched_at=fetched,
                formula="美国 10 年期国债收益率 (EMG00001310)",
                raw_excerpt=f"Date={us10y_date}, US10Y={us10y:.2f}%",
            ),
        )
    else:
        try:
            rows, yp, _, yurl = _fetch_yahoo_chart("^TNX", range_str="1mo")
            if yp is not None:
                metrics["us10y_yield"] = MetricPoint(
                    metric_id="us10y_yield", category="liquidity", name="美国 10 年期国债收益率",
                    value=round(yp, 2), unit="%", formatted_value=f"{yp:.2f}%", status="fallback",
                    evidence=SourceEvidence(
                        source_name="Yahoo Finance (^TNX 备用源)",
                        source_url="https://finance.yahoo.com/quote/%5ETNX/", api_url=yurl,
                        as_of=rows[-1][0] if rows else today_s, fetched_at=fetched,
                        formula="CBOE 10Y Treasury Yield Index (^TNX)", raw_excerpt=f"^TNX={yp:.3f}%",
                    ),
                )
        except Exception as exc:
            warnings.append(f"美债10Y收益率获取失败: {exc}")

    # 2) Yahoo Finance 全球关键宏微观变量（布伦特原油 / 美元指数 DXY / 离岸人民币 USDCNH）
    for ysym, mid, mname, unit, fmt_fn, page_url, formula in (
        ("BZ=F", "brent_oil", "布伦特原油期货价格", "美元/桶", lambda v: f"${v:.2f}/桶",
         "https://finance.yahoo.com/quote/BZ%3DF/", "ICE Brent 原油期货价格（>95美元通胀逆风，<80美元分母松绑）"),
        ("DX-Y.NYB", "dxy_index", "美元指数 (DXY)", "", lambda v: f"{v:.2f}",
         "https://finance.yahoo.com/quote/DX-Y.NYB/", "ICE 美元指数 DXY（衡量离岸美元松紧）"),
        ("CNH=X", "usdcnh", "美元兑离岸人民币 (USDCNH)", "", lambda v: f"{v:.4f}",
         "https://finance.yahoo.com/quote/CNH%3DX/", "美元兑离岸人民币即期汇率"),
    ):
        try:
            rows, lp, chg, yurl = _fetch_yahoo_chart(ysym, range_str="1mo")
            if lp is not None:
                dt = rows[-1][0] if rows else today_s
                metrics[mid] = MetricPoint(
                    metric_id=mid, category="liquidity", name=mname,
                    value=round(lp, 4 if mid == "usdcnh" else 2), unit=unit, formatted_value=fmt_fn(lp),
                    status="live",
                    evidence=SourceEvidence(
                        source_name=f"Yahoo Finance ({ysym})", source_url=page_url, api_url=yurl,
                        as_of=dt, fetched_at=fetched, formula=formula,
                        raw_excerpt=f"{ysym}={fmt_fn(lp)}" + (f" (日涨跌 {chg:+.2f}%)" if chg is not None else ""),
                    ),
                )
        except Exception as exc:
            warnings.append(f"Yahoo {mname}({ysym}) 获取失败: {exc}")

    # 3) 离岸美股中概 ETF (FXI / KWEB / ASHR) 近 20 日均涨幅
    off_chgs: list[tuple[str, float]] = []
    off_dt = today_s
    off_api = ""
    for sym in ("FXI", "KWEB", "ASHR"):
        try:
            rows, _, _, yurl = _fetch_yahoo_chart(sym, range_str="3mo")
            if not off_api:
                off_api = yurl
            if len(rows) >= 21 and rows[-21][1] > 0:
                c20 = round(((rows[-1][1] / rows[-21][1]) - 1.0) * 100.0, 2)
                off_chgs.append((sym, c20))
                off_dt = rows[-1][0]
        except Exception as exc:
            warnings.append(f"离岸中概ETF {sym} 获取失败: {exc}")
    if off_chgs:
        avg_off = round(sum(x[1] for x in off_chgs) / len(off_chgs), 2)
        metrics["offshore_etf_20d_chg"] = MetricPoint(
            metric_id="offshore_etf_20d_chg", category="liquidity",
            name="离岸美股中概ETF (FXI/KWEB/ASHR) 近20日均涨跌",
            value=avg_off, unit="%", formatted_value=f"{avg_off:+.2f}%", status="live",
            evidence=SourceEvidence(
                source_name="Yahoo Finance 离岸中概ETF (FXI / KWEB / ASHR)",
                source_url="https://finance.yahoo.com/quote/FXI/", api_url=off_api,
                as_of=off_dt, fetched_at=fetched,
                formula="FXI、KWEB、ASHR 三只离岸旗舰ETF近20交易日涨跌幅均值（外资风险偏好高频代理）",
                raw_excerpt=" | ".join(f"{k} {v:+.2f}%" for k, v in off_chgs),
            ),
        )

    # 4) 恒生 AH 股溢价指数（新浪财经 rt_hkHSAHP 主源，零限流！）
    sina_ah_url = "https://hq.sinajs.cn/list=rt_hkHSAHP"
    try:
        raw_ah = http_get_text(sina_ah_url, headers=SINA_HEADERS, encoding="gbk", timeout=8, retries=2)
        m = re.search(r'"([^"]+)"', raw_ah)
        if m:
            parts = m.group(1).split(",")
            ah_val = safe_float(parts[6]) if len(parts) > 6 else None
            ah_dt = parts[17].replace("/", "-") if len(parts) > 17 and parts[17] else today_s
            ah_pct = safe_float(parts[8]) if len(parts) > 8 else None
            if ah_val is not None and ah_val > 50:
                metrics["hsahp_index"] = MetricPoint(
                    metric_id="hsahp_index", category="hk_switch", name="恒生沪深港通 AH 股溢价指数",
                    value=round(ah_val, 2), unit="点", formatted_value=f"{ah_val:.2f}", status="live",
                    evidence=SourceEvidence(
                        source_name="新浪财经港股实时行情 (rt_hkHSAHP)",
                        source_url="https://stock.finance.sina.com.cn/hkstock/quotes/HSAHP.html",
                        api_url=sina_ah_url, as_of=ah_dt, fetched_at=fetched,
                        formula="恒生沪深港通AH股溢价指数（突破 150 触发港股极值狙击开关）",
                        raw_excerpt=f"HSAHP={ah_val:.2f}" + (f" (日涨跌 {ah_pct:+.2f}%)" if ah_pct is not None else ""),
                    ),
                )
    except Exception as exc:
        warnings.append(f"恒生 AH 溢价指数获取失败: {exc}")

    # 5) SHIBOR 隔夜利率
    shibor_url = (
        "https://datacenter-web.eastmoney.com/api/data/v1/get?"
        + urllib.parse.urlencode(
            {
                "reportName": "RPT_IMP_INTRESTRATEN",
                "columns": "REPORT_DATE,MARKET,REPORT_PERIOD,IR_RATE",
                "filter": '(MARKET_CODE="001")(INDICATOR_ID="001")',
                "pageNumber": "1",
                "pageSize": "3",
                "sortColumns": "REPORT_DATE",
                "sortTypes": "-1",
            }
        )
    )
    try:
        sh_data = http_get_json(shibor_url)
        sh_rows = ((sh_data if isinstance(sh_data, dict) else {}).get("result") or {}).get("data") or []
        if sh_rows and safe_float(sh_rows[0].get("IR_RATE")) is not None:
            rate = float(sh_rows[0]["IR_RATE"])
            dt = _fmt_date_ymd(str(sh_rows[0].get("REPORT_DATE") or ""))
            metrics["shibor_on"] = MetricPoint(
                metric_id="shibor_on", category="liquidity", name="SHIBOR 隔夜利率 (O/N)",
                value=round(rate, 3), unit="%", formatted_value=f"{rate:.3f}%", status="live",
                evidence=SourceEvidence(
                    source_name="全国银行间同业拆借中心 / 东方财富 SHIBOR",
                    source_url="https://www.shibor.org/", api_url=shibor_url,
                    as_of=dt, fetched_at=fetched,
                    formula="上海银行间同业拆放隔夜利率 (国内银行间资金松紧温度计)",
                    raw_excerpt=f"Date={dt}, SHIBOR O/N={rate:.3f}%",
                ),
            )
    except Exception as exc:
        warnings.append(f"SHIBOR 隔夜利率获取失败: {exc}")

    # 6) 香港金管局 (HKMA) 官方 1M HIBOR
    hkma_url = "https://api.hkma.gov.hk/public/market-data-and-statistics/monthly-statistical-bulletin/er-ir/hk-interbank-ir-daily?pagesize=5"
    try:
        hk_data = http_get_json(hkma_url, timeout=12)
        recs = ((hk_data if isinstance(hk_data, dict) else {}).get("result") or {}).get("records") or []
        for rec in recs:
            h1m = safe_float(rec.get("ir_1m"))
            if h1m is not None:
                dt = str(rec.get("end_of_day") or "")
                metrics["hibor_1m"] = MetricPoint(
                    metric_id="hibor_1m", category="hk_switch", name="香港 1 个月期 HIBOR",
                    value=round(h1m, 3), unit="%", formatted_value=f"{h1m:.3f}%", status="live",
                    evidence=SourceEvidence(
                        source_name="香港金融管理局官方开放数据 API (HKMA)",
                        source_url="https://www.hkma.gov.hk/eng/data-publications-and-research/data-and-statistics/monthly-statistical-bulletin/",
                        api_url=hkma_url, as_of=dt, fetched_at=fetched,
                        formula="HKMA 每日银行同业拆息 1M HIBOR (离岸港元/美元流动性温度计)",
                        raw_excerpt=f"end_of_day={dt}, ir_1m={h1m:.4f}%",
                    ),
                )
                break
    except Exception as exc:
        warnings.append(f"HKMA 1M HIBOR 获取失败: {exc}")

    # 7) 中国月度 M1 / M2 同比及剪刀差
    m_url = (
        "https://datacenter-web.eastmoney.com/api/data/v1/get?"
        + urllib.parse.urlencode(
            {
                "reportName": "RPT_ECONOMY_CURRENCY_SUPPLY",
                "columns": "REPORT_DATE,TIME,BASIC_CURRENCY_SAME,CURRENCY_SAME",
                "pageNumber": "1",
                "pageSize": "3",
                "sortColumns": "REPORT_DATE",
                "sortTypes": "-1",
            }
        )
    )
    try:
        m_data = http_get_json(m_url)
        m_rows = ((m_data if isinstance(m_data, dict) else {}).get("result") or {}).get("data") or []
        if m_rows:
            r0 = m_rows[0]
            period = str(r0.get("TIME") or _fmt_date_ymd(str(r0.get("REPORT_DATE") or "")))
            m2 = safe_float(r0.get("BASIC_CURRENCY_SAME"))
            m1 = safe_float(r0.get("CURRENCY_SAME"))
            if m1 is not None and m2 is not None:
                scissors = round(m1 - m2, 2)
                for mid, mname, val, unit, fmt, formula in (
                    ("m1_yoy", "中国 M1 同比增速", round(m1, 2), "%", f"{m1:+.1f}%", "狭义货币 M1 同比增长率"),
                    ("m2_yoy", "中国 M2 同比增速", round(m2, 2), "%", f"{m2:+.1f}%", "广义货币 M2 同比增长率"),
                    ("m1_m2_scissors", "中国 M1 − M2 剪刀差", scissors, "pct", f"{scissors:+.2f} pct", "M1 同比 - M2 同比（衡量实体资金活化度）"),
                ):
                    metrics[mid] = MetricPoint(
                        metric_id=mid, category="liquidity", name=mname, value=val, unit=unit, formatted_value=fmt,
                        status="live",
                        evidence=SourceEvidence(
                            source_name="中国人民银行 / 东方财富货币供应量",
                            source_url="https://data.eastmoney.com/cjsj/hbgyl.html", api_url=m_url,
                            as_of=period, fetched_at=fetched, formula=formula,
                            raw_excerpt=f"{period}: M1={m1:.1f}%, M2={m2:.1f}%, 剪刀差={scissors:+.2f}pct",
                        ),
                    )
    except Exception as exc:
        warnings.append(f"M1/M2 货币供应量抓取失败: {exc}")

    # 8) 恒生指数 & 恒生科技 PE-TTM
    for sym, mid, mname in (("HKHSI", "hsi_pe", "恒生指数 PE-TTM (港股极值代理)"), ("HKHSTECH", "hstech_pe", "恒生科技 PE-TTM")):
        item = danjuan_map.get(sym)
        if item and safe_float(item.get("pe")) is not None:
            pe_val = float(item["pe"])
            dt = datetime.fromtimestamp(int(item["ts"]) / 1000.0, tz=LOCAL_TZ).strftime("%Y-%m-%d") if item.get("ts") else ""
            metrics[mid] = MetricPoint(
                metric_id=mid, category="hk_switch", name=mname,
                value=round(pe_val, 2), unit="x", formatted_value=f"{pe_val:.2f}x", status="live",
                evidence=SourceEvidence(
                    source_name="蛋卷基金指数估值中心 (雪球)",
                    source_url="https://danjuanfunds.com/djmodule/value-center",
                    api_url="https://danjuanfunds.com/djapi/index_eva/dj",
                    as_of=dt, fetched_at=fetched,
                    formula=f"{sym} 滚动市盈率 PE-TTM（用于监测港股极值反手狙击区间）",
                    raw_excerpt=f"{sym}: PE={pe_val:.2f}x, PB={item.get('pb')}, 股息率={(safe_float(item.get('yeild')) or 0)*100:.2f}%",
                ),
            )

    # 9) 港股通南向资金近 5 日 / 20 日净买入
    sb_by_date: dict[str, float] = {}
    sb_api_ref = ""
    for mtype in ("002", "004"):
        sb_url = (
            "https://datacenter-web.eastmoney.com/api/data/v1/get?"
            + urllib.parse.urlencode(
                {
                    "reportName": "RPT_MUTUAL_DEAL_HISTORY",
                    "columns": "MUTUAL_TYPE,TRADE_DATE,NET_DEAL_AMT",
                    "filter": f'(MUTUAL_TYPE="{mtype}")',
                    "pageNumber": "1",
                    "pageSize": "25",
                    "sortColumns": "TRADE_DATE",
                    "sortTypes": "-1",
                }
            )
        )
        if mtype == "002":
            sb_api_ref = sb_url
        try:
            d = http_get_json(sb_url)
            rows = ((d if isinstance(d, dict) else {}).get("result") or {}).get("data") or []
            for r in rows:
                dt = _fmt_date_ymd(str(r.get("TRADE_DATE") or ""))
                amt_m = safe_float(r.get("NET_DEAL_AMT"))
                if dt and amt_m is not None:
                    sb_by_date[dt] = sb_by_date.get(dt, 0.0) + (amt_m / 100.0)
        except Exception as exc:
            warnings.append(f"港股通南向资金 ({mtype}) 获取失败: {exc}")

    if sb_by_date:
        dts = sorted(sb_by_date.keys())
        latest_sb_dt = dts[-1]
        sum5 = round(sum(sb_by_date[d] for d in dts[-5:]), 1)
        sum20 = round(sum(sb_by_date[d] for d in dts[-min(20, len(dts)):]), 1)
        for mid, mname, val, desc in (
            ("southbound_5d_yi", "港股通南向资金近 5 日净买入", sum5, f"近5日={sum5:+.1f}亿港元"),
            ("southbound_20d_yi", "港股通南向资金近 20 日净买入", sum20, f"近20日={sum20:+.1f}亿港元 (日均={sum20/min(20,len(dts)):+.1f}亿)"),
        ):
            metrics[mid] = MetricPoint(
                metric_id=mid, category="hk_switch", name=mname,
                value=val, unit="亿港元", formatted_value=f"{val:+.1f} 亿港元", status="live",
                evidence=SourceEvidence(
                    source_name="港交所 / 东方财富沪深港通南向历史成交",
                    source_url="https://data.eastmoney.com/hsgt/index.html", api_url=sb_api_ref,
                    as_of=latest_sb_dt, fetched_at=fetched,
                    formula="沪港通(002) + 深港通(004) 南向净买入成交额合计",
                    raw_excerpt=f"截至{latest_sb_dt}: {desc}",
                ),
            )

    # 10) 中国 LPR 1年期 / 5年期（国内宽货币政策利率锚）
    lpr_url = (
        "https://datacenter-web.eastmoney.com/api/data/v1/get?"
        + urllib.parse.urlencode(
            {
                "reportName": "RPTA_WEB_RATE",
                "columns": "TRADE_DATE,LPR1Y,LPR5Y",
                "pageNumber": "1",
                "pageSize": "3",
                "sortColumns": "TRADE_DATE",
                "sortTypes": "-1",
            }
        )
    )
    try:
        lpr_data = http_get_json(lpr_url)
        lpr_rows = ((lpr_data if isinstance(lpr_data, dict) else {}).get("result") or {}).get("data") or []
        if lpr_rows:
            r0 = lpr_rows[0]
            lpr_dt = _fmt_date_ymd(str(r0.get("TRADE_DATE") or ""))
            lpr1 = safe_float(r0.get("LPR1Y"))
            lpr5 = safe_float(r0.get("LPR5Y"))
            prev1 = safe_float(lpr_rows[1].get("LPR1Y")) if len(lpr_rows) > 1 else None
            if lpr1 is not None:
                chg_note = f" (前值 {prev1:.2f}%)" if prev1 is not None else ""
                metrics["lpr_1y"] = MetricPoint(
                    metric_id="lpr_1y", category="liquidity", name="中国 1 年期 LPR 贷款市场报价利率",
                    value=round(lpr1, 2), unit="%", formatted_value=f"{lpr1:.2f}%{chg_note}", status="live",
                    evidence=SourceEvidence(
                        source_name="中国人民银行 / 东方财富 LPR 数据中心",
                        source_url="https://data.eastmoney.com/cjsj/globalRateLpr.html", api_url=lpr_url,
                        as_of=lpr_dt, fetched_at=fetched,
                        formula="1年期贷款市场报价利率 LPR（衡量国内货币政策宽松位置）",
                        raw_excerpt=f"Date={lpr_dt}, LPR1Y={lpr1:.2f}%, LPR5Y={lpr5}%",
                    ),
                )
            if lpr5 is not None:
                metrics["lpr_5y"] = MetricPoint(
                    metric_id="lpr_5y", category="liquidity", name="中国 5 年期以上 LPR",
                    value=round(lpr5, 2), unit="%", formatted_value=f"{lpr5:.2f}%", status="live",
                    evidence=SourceEvidence(
                        source_name="中国人民银行 / 东方财富 LPR 数据中心",
                        source_url="https://data.eastmoney.com/cjsj/globalRateLpr.html", api_url=lpr_url,
                        as_of=lpr_dt, fetched_at=fetched,
                        formula="5年期以上 LPR（地产与中长期企业融资定价锚）",
                        raw_excerpt=f"Date={lpr_dt}, LPR5Y={lpr5:.2f}%",
                    ),
                )
    except Exception as exc:
        warnings.append(f"LPR 政策利率抓取失败: {exc}")

    # 11) 中国新增人民币贷款当月及累计同比（信用脉冲与私人部门借贷意愿代理）
    loan_url = (
        "https://datacenter-web.eastmoney.com/api/data/v1/get?"
        + urllib.parse.urlencode(
            {
                "reportName": "RPT_ECONOMY_RMB_LOAN",
                "columns": "REPORT_DATE,TIME,RMB_LOAN,RMB_LOAN_SAME,RMB_LOAN_ACCUMULATE,LOAN_ACCUMULATE_SAME",
                "pageNumber": "1",
                "pageSize": "3",
                "sortColumns": "REPORT_DATE",
                "sortTypes": "-1",
            }
        )
    )
    try:
        ld = http_get_json(loan_url)
        lrows = ((ld if isinstance(ld, dict) else {}).get("result") or {}).get("data") or []
        if lrows:
            r0 = lrows[0]
            period = str(r0.get("TIME") or _fmt_date_ymd(str(r0.get("REPORT_DATE") or "")))
            loan_amt = safe_float(r0.get("RMB_LOAN"))
            loan_yoy = safe_float(r0.get("RMB_LOAN_SAME"))
            acc_yoy = safe_float(r0.get("LOAN_ACCUMULATE_SAME"))
            if acc_yoy is not None:
                metrics["rmb_loan_acc_yoy"] = MetricPoint(
                    metric_id="rmb_loan_acc_yoy", category="liquidity", name="新增人民币贷款累计同比",
                    value=round(acc_yoy, 1), unit="%", formatted_value=f"{acc_yoy:+.1f}%", status="live",
                    evidence=SourceEvidence(
                        source_name="中国人民银行 / 东方财富新增信贷数据",
                        source_url="https://data.eastmoney.com/cjsj/xzxd.html", api_url=loan_url,
                        as_of=period, fetched_at=fetched,
                        formula="年内新增人民币贷款累计同比增速（校验实体信贷脉冲是否摆脱缩表/债务去化拖累）",
                        raw_excerpt=f"{period}: 当月新增={loan_amt}亿(同比{loan_yoy:+.1f}%), 累计同比={acc_yoy:+.1f}%" if loan_yoy is not None else f"{period}: 累计同比={acc_yoy:+.1f}%",
                    ),
                )
    except Exception as exc:
        warnings.append(f"新增人民币贷款数据抓取失败: {exc}")


def collect_earnings_and_macro_metrics(
    metrics: dict[str, MetricPoint],
    warnings: list[str],
) -> None:
    """维度⑥ & 范式温度计：官方制造业PMI、PPI、CPI、社零同比与A股业绩预告预喜率。"""
    fetched = _now_str()

    # 1) 制造业 PMI & 非制造业 PMI
    pmi_url = (
        "https://datacenter-web.eastmoney.com/api/data/v1/get?"
        + urllib.parse.urlencode(
            {
                "reportName": "RPT_ECONOMY_PMI",
                "columns": "REPORT_DATE,TIME,MAKE_INDEX,NMAKE_INDEX",
                "pageNumber": "1",
                "pageSize": "3",
                "sortColumns": "REPORT_DATE",
                "sortTypes": "-1",
            }
        )
    )
    try:
        d = http_get_json(pmi_url)
        rows = ((d if isinstance(d, dict) else {}).get("result") or {}).get("data") or []
        if rows:
            r0 = rows[0]
            period = str(r0.get("TIME") or "")
            mfg = safe_float(r0.get("MAKE_INDEX"))
            nmfg = safe_float(r0.get("NMAKE_INDEX"))
            prev_mfg = safe_float(rows[1].get("MAKE_INDEX")) if len(rows) > 1 else None
            if mfg is not None:
                metrics["pmi_mfg"] = MetricPoint(
                    metric_id="pmi_mfg", category="earnings", name="官方制造业 PMI",
                    value=round(mfg, 1), unit="",
                    formatted_value=f"{mfg:.1f}" + (f" (前值 {prev_mfg:.1f})" if prev_mfg is not None else ""),
                    status="live",
                    evidence=SourceEvidence(
                        source_name="国家统计局 / 东方财富宏观 PMI",
                        source_url="https://data.eastmoney.com/cjsj/pmi.html", api_url=pmi_url,
                        as_of=period, fetched_at=fetched,
                        formula="中国官方制造业采购经理人指数（50为荣枯线）",
                        raw_excerpt=f"{period}: 制造业PMI={mfg:.1f}, 非制造业PMI={nmfg}",
                    ),
                )
            if nmfg is not None:
                metrics["pmi_non_mfg"] = MetricPoint(
                    metric_id="pmi_non_mfg", category="earnings", name="官方非制造业 PMI",
                    value=round(nmfg, 1), unit="", formatted_value=f"{nmfg:.1f}", status="live",
                    evidence=SourceEvidence(
                        source_name="国家统计局 / 东方财富宏观 PMI",
                        source_url="https://data.eastmoney.com/cjsj/pmi.html", api_url=pmi_url,
                        as_of=period, fetched_at=fetched,
                        formula="中国官方非制造业商务活动指数", raw_excerpt=f"{period}: 非制造业PMI={nmfg:.1f}",
                    ),
                )
    except Exception as exc:
        warnings.append(f"制造业 PMI 抓取失败: {exc}")

    # 2) PPI / CPI / 社零同比
    for rn, col, mid, mname, page, formula in (
        ("RPT_ECONOMY_PPI", "BASE_SAME", "ppi_yoy", "中国 PPI 同比增速", "https://data.eastmoney.com/cjsj/ppi.html", "工业生产者出厂价格指数同比增长率"),
        ("RPT_ECONOMY_CPI", "NATIONAL_SAME", "cpi_yoy", "中国 CPI 同比增速", "https://data.eastmoney.com/cjsj/cpi.html", "全国居民消费价格指数同比增长率"),
        ("RPT_ECONOMY_TOTAL_RETAIL", "RETAIL_TOTAL_SAME", "retail_yoy", "社会消费品零售总额当月同比", "https://data.eastmoney.com/cjsj/xfzls.html", "社会消费品零售总额当月同比增长率（衡量居民终端内需）"),
    ):
        url = (
            "https://datacenter-web.eastmoney.com/api/data/v1/get?"
            + urllib.parse.urlencode(
                {
                    "reportName": rn,
                    "columns": f"REPORT_DATE,TIME,{col}",
                    "pageNumber": "1",
                    "pageSize": "3",
                    "sortColumns": "REPORT_DATE",
                    "sortTypes": "-1",
                }
            )
        )
        try:
            d = http_get_json(url)
            rows = ((d if isinstance(d, dict) else {}).get("result") or {}).get("data") or []
            if rows and safe_float(rows[0].get(col)) is not None:
                val = float(rows[0][col])
                period = str(rows[0].get("TIME") or "")
                metrics[mid] = MetricPoint(
                    metric_id=mid, category="earnings", name=mname,
                    value=round(val, 2), unit="%", formatted_value=f"{val:+.1f}%", status="live",
                    evidence=SourceEvidence(
                        source_name=f"国家统计局 / 东方财富 ({mname})",
                        source_url=page, api_url=url, as_of=period, fetched_at=fetched,
                        formula=formula, raw_excerpt=f"{period}: {mname}={val:+.1f}%",
                    ),
                )
        except Exception as exc:
            warnings.append(f"{mname} 抓取失败: {exc}")

    # 3) A股上市公司最新报告期业绩预告预喜率
    pred_url = (
        "https://datacenter-web.eastmoney.com/api/data/v1/get?"
        + urllib.parse.urlencode(
            {
                "reportName": "RPT_PUBLIC_OP_NEWPREDICT",
                "columns": "SECURITY_CODE,PREDICT_TYPE,REPORT_DATE,NOTICE_DATE",
                "pageNumber": "1",
                "pageSize": "500",
                "sortColumns": "NOTICE_DATE",
                "sortTypes": "-1",
            }
        )
    )
    try:
        d = http_get_json(pred_url)
        rows = ((d if isinstance(d, dict) else {}).get("result") or {}).get("data") or []
        by_period: dict[str, dict[str, str]] = {}
        for r in rows:
            rep = _fmt_date_ymd(str(r.get("REPORT_DATE") or ""))
            code = str(r.get("SECURITY_CODE") or "")
            ptype = str(r.get("PREDICT_TYPE") or "")
            if rep and code and ptype:
                by_period.setdefault(rep, {})
                if code not in by_period[rep]:
                    by_period[rep][code] = ptype

        chosen_period = next((rep for rep in sorted(by_period.keys(), reverse=True) if len(by_period[rep]) >= 20), "")
        if not chosen_period and by_period:
            chosen_period = sorted(by_period.keys(), reverse=True)[0]

        if chosen_period:
            sample_map = by_period[chosen_period]
            positive_types = {"预增", "略增", "扭亏", "续盈"}
            pos_cnt = sum(1 for v in sample_map.values() if v in positive_types)
            tot_cnt = len(sample_map)
            rate = round((pos_cnt / tot_cnt) * 100.0, 1)
            voluntary_note = "（非强制披露季样本偏小，仅作辅助）" if tot_cnt < 400 else ""
            metrics["earnings_positive_rate"] = MetricPoint(
                metric_id="earnings_positive_rate", category="earnings",
                name=f"A股业绩预告预喜率 ({chosen_period}期)",
                value=rate, unit="%", formatted_value=f"{rate:.1f}% ({pos_cnt}/{tot_cnt}家){voluntary_note}",
                status="live",
                evidence=SourceEvidence(
                    source_name="上市公司公告 / 东方财富业绩预告数据中心",
                    source_url="https://data.eastmoney.com/bbsj/yjyg.html", api_url=pred_url,
                    as_of=chosen_period, fetched_at=fetched,
                    formula="近500条最新预告中该报告期去重公司里(预增+略增+扭亏+续盈)占比" + voluntary_note,
                    raw_excerpt=f"报告期={chosen_period}: 预喜={pos_cnt}家 / 总样本={tot_cnt}家 ({rate:.1f}%)",
                ),
                note="voluntary_small_sample" if tot_cnt < 400 else "",
            )
    except Exception as exc:
        warnings.append(f"业绩预告预喜率抓取失败: {exc}")

    # 4) 中国 GDP 实际累计同比 & 估算名义 GDP 累计同比（盈利名义增长总盘子锚）
    gdp_url = (
        "https://datacenter-web.eastmoney.com/api/data/v1/get?"
        + urllib.parse.urlencode(
            {
                "reportName": "RPT_ECONOMY_GDP",
                "columns": "REPORT_DATE,TIME,DOMESTICL_PRODUCT_BASE,SUM_SAME",
                "pageNumber": "1",
                "pageSize": "8",
                "sortColumns": "REPORT_DATE",
                "sortTypes": "-1",
            }
        )
    )
    try:
        gd = http_get_json(gdp_url)
        grows = ((gd if isinstance(gd, dict) else {}).get("result") or {}).get("data") or []
        if grows:
            g0 = grows[0]
            g_period = str(g0.get("TIME") or "")
            g_real = safe_float(g0.get("SUM_SAME"))
            g_base = safe_float(g0.get("DOMESTICL_PRODUCT_BASE"))
            g_dt0 = _fmt_date_ymd(str(g0.get("REPORT_DATE") or ""))
            if g_real is not None:
                metrics["gdp_real_yoy"] = MetricPoint(
                    metric_id="gdp_real_yoy", category="earnings", name="中国实际 GDP 累计同比",
                    value=round(g_real, 2), unit="%", formatted_value=f"{g_real:+.1f}%", status="live",
                    evidence=SourceEvidence(
                        source_name="国家统计局 / 东方财富国民经济核算",
                        source_url="https://data.eastmoney.com/cjsj/gdp.html", api_url=gdp_url,
                        as_of=g_dt0 or g_period, fetched_at=fetched,
                        formula="国内生产总值不变价累计同比增长率（对照组：低β周期下官方目标下台阶至~4.5%）",
                        raw_excerpt=f"{g_period}: 实际GDP同比={g_real:+.1f}%, 现价累计={g_base}亿元",
                    ),
                )
            # 按去年同报告月份对齐估算现价名义 GDP 同比（直接决定上市公司营收/盈利总盘子斜率）
            if g_base and g_base > 0 and len(g_dt0) >= 10:
                prev_year_dt = f"{int(g_dt0[:4]) - 1}{g_dt0[4:]}"
                match_prev = next(
                    (r for r in grows[1:] if _fmt_date_ymd(str(r.get("REPORT_DATE") or "")) == prev_year_dt),
                    None,
                )
                prev_base = safe_float(match_prev.get("DOMESTICL_PRODUCT_BASE")) if match_prev else None
                if prev_base and prev_base > 0:
                    nom_yoy = round(((g_base / prev_base) - 1.0) * 100.0, 2)
                    metrics["gdp_nominal_yoy"] = MetricPoint(
                        metric_id="gdp_nominal_yoy", category="earnings", name="中国名义 GDP 估算累计同比",
                        value=nom_yoy, unit="%", formatted_value=f"{nom_yoy:+.2f}%", status="live",
                        evidence=SourceEvidence(
                            source_name="国家统计局现价GDP / 东方财富",
                            source_url="https://data.eastmoney.com/cjsj/gdp.html", api_url=gdp_url,
                            as_of=g_dt0 or g_period, fetched_at=fetched,
                            formula="(当期现价累计GDP / 去年同期现价累计GDP - 1) × 100%（企业盈利名义增速核心锚，<5%制约盈利长牛）",
                            raw_excerpt=f"{g_period}({g_base:,.1f}亿) vs {match_prev.get('TIME')}({prev_base:,.1f}亿) = {nom_yoy:+.2f}%",
                        ),
                    )
    except Exception as exc:
        warnings.append(f"GDP 实际/名义增速抓取失败: {exc}")


_FINANCIAL_INDUSTRY_KEYWORDS = ("银行", "保险", "证券", "多元金融", "信托", "非银金融", "金融")


def _is_financial_industry(industry_name: str) -> bool:
    s = str(industry_name or "")
    return any(k in s for k in _FINANCIAL_INDUSTRY_KEYWORDS)


def _report_period_days(report_date: str) -> int:
    if report_date.endswith("-03-31"):
        return 90
    if report_date.endswith("-06-30"):
        return 181
    if report_date.endswith("-09-30"):
        return 273
    return 365


def _report_period_label(report_date: str) -> str:
    if len(report_date) < 10:
        return report_date
    yr = report_date[:4]
    md = report_date[5:10]
    mapping = {"03-31": "一季报", "06-30": "中报", "09-30": "三季报", "12-31": "年报"}
    return f"{yr}年{mapping.get(md, md)}"


def _detect_latest_financial_report_date(now: datetime | None = None) -> tuple[str, int, str]:
    """自动探测东方财富全A正式财报最新已披露完整的报告期（公司数 ≥ 1500）。"""
    cur = now or datetime.now(LOCAL_TZ)
    candidates: list[str] = []
    for yr in (cur.year, cur.year - 1, cur.year - 2):
        for md in ("12-31", "09-30", "06-30", "03-31"):
            dt_str = f"{yr}-{md}"
            if dt_str <= cur.strftime("%Y-%m-%d"):
                candidates.append(dt_str)

    last_url = ""
    for rep_dt in candidates[:8]:
        url = (
            "https://datacenter-web.eastmoney.com/api/data/v1/get?"
            + urllib.parse.urlencode(
                {
                    "reportName": "RPT_DMSK_FN_INCOME",
                    "columns": "SECURITY_CODE,REPORT_DATE",
                    "filter": f"(REPORT_DATE='{rep_dt}')",
                    "pageNumber": "1",
                    "pageSize": "1",
                }
            )
        )
        last_url = url
        try:
            data = http_get_json(url, timeout=12, retries=2)
            res = (data if isinstance(data, dict) else {}).get("result") or {}
            cnt = int(res.get("count") or 0)
            if cnt >= 1500:
                return rep_dt, cnt, url
        except Exception:
            continue
    raise ValueError(f"未探测到已完整披露的A股正式财报期 ({last_url})")


def _fetch_em_financial_rows_by_codes(
    report_name: str,
    columns: str,
    report_date: str,
    codes: list[str],
    batch_size: int = 55,
) -> tuple[dict[str, dict], str]:
    """按股票代码分批拉取东方财富正式财报表（利润表/资产负债表/现金流量表）。"""
    uniq = sorted({c.strip() for c in codes if c and c.strip()})
    out: dict[str, dict] = {}
    first_url = ""
    for i in range(0, len(uniq), batch_size):
        chunk = uniq[i : i + batch_size]
        in_expr = ",".join(f'"{c}"' for c in chunk)
        url = (
            "https://datacenter-web.eastmoney.com/api/data/v1/get?"
            + urllib.parse.urlencode(
                {
                    "reportName": report_name,
                    "columns": columns,
                    "filter": f"(REPORT_DATE='{report_date}')(SECURITY_CODE in ({in_expr}))",
                    "pageNumber": "1",
                    "pageSize": str(max(len(chunk) + 10, 60)),
                }
            )
        )
        if not first_url:
            first_url = url
        data = http_get_json(url, timeout=15, retries=2)
        rows = ((data if isinstance(data, dict) else {}).get("result") or {}).get("data") or []
        for r in rows:
            sc = str(r.get("SECURITY_CODE") or "").strip()
            if sc:
                out[sc] = r
        if i + batch_size < len(uniq):
            time.sleep(0.08)
    return out, first_url


def _fetch_csindex_close_weights(index_code: str, top_n: int = 35) -> tuple[str, list[tuple[str, str, float]], str]:
    """拉取中证指数官网官方成分股权重文件 closeweight.xls，返回 (日期, [(代码, 名称, 权重%)], url)。"""
    url = (
        "https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/file/autofile/"
        f"closeweight/{index_code}closeweight.xls"
    )
    raw = http_get_bytes(url, headers=CSINDEX_HEADERS, timeout=20, retries=2)
    rows = parse_biff8_xls(raw)
    if len(rows) < 2:
        raise ValueError(f"CSIndex {index_code} closeweight.xls 无数据")

    header = [str(x).strip() for x in rows[0]]
    code_idx = next((i for i, h in enumerate(header) if "成分券代码" in h or "Constituent Code" in h), 4)
    name_idx = next((i for i, h in enumerate(header) if "成分券名称" in h or "Constituent Name" in h), 5)
    wt_idx = next((i for i, h in enumerate(header) if "权重" in h or "Weight" in h), len(header) - 1)

    parsed: list[tuple[str, str, float]] = []
    as_of = ""
    for row in rows[1:]:
        if len(row) <= max(code_idx, name_idx, wt_idx):
            continue
        if not as_of and row[0]:
            as_of = _fmt_date_ymd(str(row[0]))
        code = str(row[code_idx]).strip().zfill(6) if str(row[code_idx]).strip().isdigit() else str(row[code_idx]).strip()
        name = str(row[name_idx]).strip()
        wt = safe_float(row[wt_idx])
        if len(code) == 6 and code.isdigit() and wt is not None and wt > 0:
            parsed.append((code, name, float(wt)))
    parsed.sort(key=lambda x: x[2], reverse=True)
    return as_of, parsed[:top_n], url


def compute_nonfin_fundamental_stats(
    income_rows: list[dict],
    balance_map: dict[str, dict],
    cashflow_map: dict[str, dict],
    period_days: int = 273,
) -> dict | None:
    """计算全A非金融核心龙头正式财报基本面与现金流/白条质量统计（纯函数，便于单测）。"""
    nonfin = [
        r for r in income_rows
        if str(r.get("SECURITY_CODE") or "").strip()
        and not _is_financial_industry(str(r.get("INDUSTRY_NAME") or ""))
    ]
    if not nonfin:
        return None

    rev_yoy: list[float] = []
    np_yoy: list[float] = []
    dpn_yoy: list[float] = []
    ocf_np_list: list[float] = []
    ar_yoy: list[float] = []
    ap_yoy: list[float] = []
    ar_rev_gaps: list[float] = []
    dso_list: list[float] = []
    dpo_list: list[float] = []

    sum_np = 0.0
    sum_ocf = 0.0
    sum_fcf = 0.0
    fcf_pos = 0
    fcf_total_cnt = 0
    total_ar = 0.0
    total_ap = 0.0

    for r in nonfin:
        code = str(r.get("SECURITY_CODE") or "").strip()
        rev = safe_float(r.get("TOTAL_OPERATE_INCOME"))
        cost = safe_float(r.get("OPERATE_COST"))
        np_v = safe_float(r.get("PARENT_NETPROFIT"))
        r_yoy = safe_float(r.get("TOI_RATIO"))
        n_yoy = safe_float(r.get("PARENT_NETPROFIT_RATIO"))
        d_yoy = safe_float(r.get("DPN_RATIO"))

        if r_yoy is not None and -95.0 <= r_yoy <= 500.0:
            rev_yoy.append(r_yoy)
        if n_yoy is not None and -500.0 <= n_yoy <= 1000.0:
            np_yoy.append(n_yoy)
        if d_yoy is not None and -500.0 <= d_yoy <= 1000.0:
            dpn_yoy.append(d_yoy)

        bal = balance_map.get(code)
        if bal:
            ar = safe_float(bal.get("ACCOUNTS_RECE"))
            ap = safe_float(bal.get("ACCOUNTS_PAYABLE"))
            a_yoy = safe_float(bal.get("ACCOUNTS_RECE_RATIO"))
            p_yoy = safe_float(bal.get("ACCOUNTS_PAYABLE_RATIO"))
            if ar is not None and ar >= 0:
                total_ar += ar
                if rev is not None and rev > 0:
                    dso = (ar / rev) * period_days
                    if 0.0 <= dso <= 730.0:
                        dso_list.append(dso)
            if ap is not None and ap >= 0:
                total_ap += ap
                if cost is not None and cost > 0:
                    dpo = (ap / cost) * period_days
                    if 0.0 <= dpo <= 730.0:
                        dpo_list.append(dpo)
            if a_yoy is not None and -95.0 <= a_yoy <= 500.0:
                ar_yoy.append(a_yoy)
                if r_yoy is not None and -95.0 <= r_yoy <= 500.0:
                    ar_rev_gaps.append(a_yoy - r_yoy)
            if p_yoy is not None and -95.0 <= p_yoy <= 500.0:
                ap_yoy.append(p_yoy)

        cf = cashflow_map.get(code)
        if cf:
            ocf = safe_float(cf.get("NETCASH_OPERATE"))
            capex = safe_float(cf.get("CONSTRUCT_LONG_ASSET")) or 0.0
            if ocf is not None:
                fcf = ocf - max(0.0, capex)
                fcf_total_cnt += 1
                if fcf > 0:
                    fcf_pos += 1
                if np_v is not None:
                    sum_np += np_v
                    sum_ocf += ocf
                    sum_fcf += fcf
                    if np_v > 0:
                        ratio = ocf / np_v
                        if -20.0 <= ratio <= 20.0:
                            ocf_np_list.append(ratio)

    if not rev_yoy and not dpn_yoy:
        return None

    return {
        "sample_count": len(nonfin),
        "rev_yoy_med": round(statistics.median(rev_yoy), 2) if rev_yoy else None,
        "rev_pos_ratio": round(sum(1 for x in rev_yoy if x > 0) / len(rev_yoy) * 100.0, 1) if rev_yoy else None,
        "np_yoy_med": round(statistics.median(np_yoy), 2) if np_yoy else None,
        "np_pos_ratio": round(sum(1 for x in np_yoy if x > 0) / len(np_yoy) * 100.0, 1) if np_yoy else None,
        "dpn_yoy_med": round(statistics.median(dpn_yoy), 2) if dpn_yoy else None,
        "dpn_pos_ratio": round(sum(1 for x in dpn_yoy if x > 0) / len(dpn_yoy) * 100.0, 1) if dpn_yoy else None,
        "ocf_np_ratio": round(sum_ocf / sum_np, 2) if sum_np > 0 and fcf_total_cnt >= 5 else None,
        "ocf_np_med": round(statistics.median(ocf_np_list), 2) if ocf_np_list else None,
        "fcf_np_ratio": round(sum_fcf / sum_np, 2) if sum_np > 0 and fcf_total_cnt >= 5 else None,
        "fcf_total_yi": round(sum_fcf / 1e8, 1) if fcf_total_cnt >= 5 else None,
        "fcf_pos_ratio": round(fcf_pos / fcf_total_cnt * 100.0, 1) if fcf_total_cnt >= 5 else None,
        "ar_yoy_med": round(statistics.median(ar_yoy), 2) if ar_yoy else None,
        "ar_rev_gap_med": round(statistics.median(ar_rev_gaps), 2) if ar_rev_gaps else None,
        "ar_worse_ratio": round(sum(1 for x in ar_rev_gaps if x > 3.0) / len(ar_rev_gaps) * 100.0, 1) if ar_rev_gaps else None,
        "ap_yoy_med": round(statistics.median(ap_yoy), 2) if ap_yoy else None,
        "dso_days_med": round(statistics.median(dso_list), 1) if dso_list else None,
        "dpo_days_med": round(statistics.median(dpo_list), 1) if dpo_list else None,
        "total_ar_trillion": round(total_ar / 1e12, 2) if total_ar > 0 else None,
        "total_ap_trillion": round(total_ap / 1e12, 2) if total_ap > 0 else None,
        "matched_cf_count": fcf_total_cnt,
        "matched_ar_count": len(ar_rev_gaps),
    }


def _weighted_median(pairs: list[tuple[float, float]]) -> float | None:
    """按权重计算加权中位数（抗个别低基数暴涨/暴跌成分股扭曲）。"""
    valid = [(float(w), float(v)) for w, v in pairs if w > 0]
    if not valid:
        return None
    valid.sort(key=lambda x: x[1])
    half = sum(w for w, _ in valid) * 0.5
    acc = 0.0
    for w, v in valid:
        acc += w
        if acc >= half:
            return v
    return valid[-1][1]


def compute_index_constituent_fundamentals(
    constituents: list[tuple[str, str, float]],
    income_map: dict[str, dict],
    balance_map: dict[str, dict],
    cashflow_map: dict[str, dict],
) -> dict | None:
    """计算指数成分股穿透后的真实扣非净利增速（加权中位数）、非金融净现比/FCF/净利与应收剪刀差（纯函数）。"""
    if not constituents:
        return None

    dpn_pairs: list[tuple[float, float]] = []  # (weight, dpn_yoy)
    rev_pairs: list[tuple[float, float]] = []
    dpn_pos_w = 0.0
    dpn_tot_w = 0.0
    ar_gaps: list[float] = []
    sum_np_nf = 0.0
    sum_ocf_nf = 0.0
    sum_fcf_nf = 0.0
    nonfin_cf_cnt = 0
    matched_cnt = 0
    matched_w = 0.0
    total_w = sum(max(0.0, float(w)) for _, _, w in constituents)

    for code, _, wt in constituents:
        w = max(0.01, float(wt))
        inc = income_map.get(code)
        if not inc:
            continue
        matched_cnt += 1
        matched_w += float(wt)
        is_fin = _is_financial_industry(str(inc.get("INDUSTRY_NAME") or ""))

        r_yoy = safe_float(inc.get("TOI_RATIO"))
        if r_yoy is not None and -95.0 <= r_yoy <= 500.0:
            rev_pairs.append((w, r_yoy))

        d_yoy = safe_float(inc.get("DPN_RATIO"))
        if d_yoy is None:
            d_yoy = safe_float(inc.get("PARENT_NETPROFIT_RATIO"))
        if d_yoy is not None and -500.0 <= d_yoy <= 1000.0:
            dpn_pairs.append((w, d_yoy))
            dpn_tot_w += w
            if d_yoy > 0:
                dpn_pos_w += w

        if is_fin:
            continue

        np_v = safe_float(inc.get("PARENT_NETPROFIT"))
        bal = balance_map.get(code)
        if bal:
            a_yoy = safe_float(bal.get("ACCOUNTS_RECE_RATIO"))
            if a_yoy is not None and r_yoy is not None and -95.0 <= a_yoy <= 500.0 and -95.0 <= r_yoy <= 500.0:
                ar_gaps.append(max(-80.0, min(120.0, a_yoy - r_yoy)))

        cf = cashflow_map.get(code)
        if cf and np_v is not None:
            ocf = safe_float(cf.get("NETCASH_OPERATE"))
            capex = safe_float(cf.get("CONSTRUCT_LONG_ASSET")) or 0.0
            if ocf is not None:
                fcf = ocf - max(0.0, capex)
                nonfin_cf_cnt += 1
                sum_np_nf += np_v
                sum_ocf_nf += ocf
                sum_fcf_nf += fcf

    if matched_cnt < 3:
        return None

    dpn_med = _weighted_median(dpn_pairs)
    rev_med = _weighted_median(rev_pairs)
    dpn_pos_ratio = round(dpn_pos_w / dpn_tot_w * 100.0, 1) if dpn_tot_w > 0 else None
    ocf_np = round(sum_ocf_nf / sum_np_nf, 2) if (nonfin_cf_cnt >= 3 and sum_np_nf > 0) else None
    fcf_np = round(sum_fcf_nf / sum_np_nf, 2) if (nonfin_cf_cnt >= 3 and sum_np_nf > 0) else None
    ar_gap = round(statistics.median(ar_gaps), 2) if len(ar_gaps) >= 3 else None

    return {
        "matched_count": matched_cnt,
        "total_count": len(constituents),
        "weight_coverage_pct": round(matched_w, 1) if total_w > 0 else 0.0,
        "rev_yoy": round(rev_med, 2) if rev_med is not None else None,
        "dpn_yoy": round(dpn_med, 2) if dpn_med is not None else None,
        "dpn_pos_ratio": dpn_pos_ratio,
        "ocf_np": ocf_np,
        "fcf_np": fcf_np,
        "ar_gap": ar_gap,
        "nonfin_cf_count": nonfin_cf_cnt,
        "nonfin_ar_count": len(ar_gaps),
    }


def collect_corporate_fundamentals_metrics(
    metrics: dict[str, MetricPoint],
    sp_div50_holdings: list[tuple[str, str, float]],
    warnings: list[str],
) -> None:
    """采集上市公司正式财报（扣非盈利、真现金流 OCF/FCF、应收白条剪刀差、DSO/DPO）与核心指数成分股穿透基本面。"""
    fetched = _now_str()
    verify_page = "https://data.eastmoney.com/bbsj/yjbb.html"

    try:
        rep_date, total_reported, _ = _detect_latest_financial_report_date()
    except Exception as exc:
        warnings.append(f"上市公司正式财报期探测失败: {exc}")
        return

    period_days = _report_period_days(rep_date)
    period_label = _report_period_label(rep_date)

    # 1) 全A按营业总收入排名前 320 家（剔除金融后保留前 250 家核心非金融实体龙头）
    top_inc_url = (
        "https://datacenter-web.eastmoney.com/api/data/v1/get?"
        + urllib.parse.urlencode(
            {
                "reportName": "RPT_DMSK_FN_INCOME",
                "columns": "SECURITY_CODE,SECURITY_NAME_ABBR,INDUSTRY_NAME,TOTAL_OPERATE_INCOME,TOI_RATIO,OPERATE_COST,PARENT_NETPROFIT,PARENT_NETPROFIT_RATIO,DEDUCT_PARENT_NETPROFIT,DPN_RATIO",
                "filter": f"(REPORT_DATE='{rep_date}')",
                "pageNumber": "1",
                "pageSize": "320",
                "sortColumns": "TOTAL_OPERATE_INCOME",
                "sortTypes": "-1",
            }
        )
    )
    try:
        inc_data = http_get_json(top_inc_url, timeout=18, retries=2)
        raw_inc_rows = ((inc_data if isinstance(inc_data, dict) else {}).get("result") or {}).get("data") or []
    except Exception as exc:
        warnings.append(f"上市公司利润表(RPT_DMSK_FN_INCOME)抓取失败: {exc}")
        return

    nonfin_rows = [
        r for r in raw_inc_rows
        if str(r.get("SECURITY_CODE") or "").strip()
        and not _is_financial_industry(str(r.get("INDUSTRY_NAME") or ""))
    ][:250]
    income_map: dict[str, dict] = {
        str(r.get("SECURITY_CODE") or "").strip(): r
        for r in raw_inc_rows
        if str(r.get("SECURITY_CODE") or "").strip()
    }

    # 2) 并行拉取中证指数官方权重 + 创业板ETF(159915)持仓，实现核心指数基本面穿透
    index_weights: dict[str, tuple[str, str, list[tuple[str, str, float]], str]] = {}
    if sp_div50_holdings:
        index_weights["sp_div50"] = (
            "南方标普红利50",
            "https://fundf10.eastmoney.com/ccmx_515450.html",
            sp_div50_holdings,
            "https://fundf10.eastmoney.com/FundArchivesDatas.aspx?type=jjcc&code=515450&topline=60&year=&month=",
        )

    cs_specs = (
        ("csi_a500", "中证A500", "000510", 35),
        ("hs300", "沪深300", "000300", 35),
        ("csi500", "中证500", "000905", 35),
        ("star50", "科创50", "000688", 50),
        ("div100", "红利低波100", "930955", 50),
    )

    def _load_etf_jjcc(prefix: str, label: str, etf_code: str, top_n: int = 40):
        url = f"https://fundf10.eastmoney.com/FundArchivesDatas.aspx?type=jjcc&code={etf_code}&topline={max(top_n, 50)}&year=&month="
        html_txt = http_get_text(url, headers={"Referer": "https://fundf10.eastmoney.com/"}, timeout=12, retries=2)
        boxes = parse_eastmoney_jjcc_boxes(html_txt)
        box = next((b for b in boxes if len(b[1]) >= 10), None)
        if not box:
            raise ValueError(f"{etf_code} 持仓解析为空")
        return prefix, label, f"https://fundf10.eastmoney.com/ccmx_{etf_code}.html", box[1][:top_n], url

    _CS_ETF_FALLBACK = {
        "000510": ("csi_a500", "中证A500(512050穿透)", "512050", 35),
        "000300": ("hs300", "沪深300(510300穿透)", "510300", 35),
        "000905": ("csi500", "中证500(510500穿透)", "510500", 35),
        "000688": ("star50", "科创50(588000穿透)", "588000", 50),
        "930955": ("div100", "红利低波100(515100穿透)", "515100", 50),
    }

    def _load_cs_weight(spec: tuple[str, str, str, int]):
        prefix, label, code, top_n = spec
        try:
            _, items, url = _fetch_csindex_close_weights(code, top_n=top_n)
            page = f"https://www.csindex.com.cn/#/indices/family/detail?indexCode={code}"
            return prefix, label, page, items, url
        except Exception:
            fb = _CS_ETF_FALLBACK.get(code)
            if fb is not None:
                return _load_etf_jjcc(*fb)
            raise

    with ThreadPoolExecutor(max_workers=3) as pool:
        futs = [pool.submit(_load_cs_weight, sp) for sp in cs_specs]
        futs.append(pool.submit(_load_etf_jjcc, "chinext", "创业板指(159915穿透)", "159915", 35))
        for fut in futs:
            try:
                prefix, label, page, items, url = fut.result()
                if items:
                    index_weights[prefix] = (label, page, items, url)
            except Exception as exc:
                LOGGER.info("指数成分股权重穿透跳过一项: %s", exc)

    # 3) 汇总全部需要拉取资产负债表/现金流量表/补全利润表的代码，一次性分批拉取
    nonfin_codes = [str(r.get("SECURITY_CODE") or "").strip() for r in nonfin_rows]
    extra_codes: set[str] = set()
    for _, _, items, _ in index_weights.values():
        for c, _, _ in items:
            extra_codes.add(c)
    all_codes = sorted(set(nonfin_codes) | extra_codes)
    missing_inc_codes = [c for c in all_codes if c not in income_map]

    balance_map: dict[str, dict] = {}
    cashflow_map: dict[str, dict] = {}
    bal_api_url = ""
    cf_api_url = ""

    try:
        with ThreadPoolExecutor(max_workers=3) as pool:
            f_inc = (
                pool.submit(
                    _fetch_em_financial_rows_by_codes,
                    "RPT_DMSK_FN_INCOME",
                    "SECURITY_CODE,SECURITY_NAME_ABBR,INDUSTRY_NAME,TOTAL_OPERATE_INCOME,TOI_RATIO,OPERATE_COST,PARENT_NETPROFIT,PARENT_NETPROFIT_RATIO,DEDUCT_PARENT_NETPROFIT,DPN_RATIO",
                    rep_date,
                    missing_inc_codes,
                    80,
                )
                if missing_inc_codes
                else None
            )
            f_bal = pool.submit(
                _fetch_em_financial_rows_by_codes,
                "RPT_DMSK_FN_BALANCE",
                "SECURITY_CODE,ACCOUNTS_RECE,ACCOUNTS_RECE_RATIO,ACCOUNTS_PAYABLE,ACCOUNTS_PAYABLE_RATIO",
                rep_date,
                all_codes,
                80,
            )
            f_cf = pool.submit(
                _fetch_em_financial_rows_by_codes,
                "RPT_DMSK_FN_CASHFLOW",
                "SECURITY_CODE,NETCASH_OPERATE,CONSTRUCT_LONG_ASSET",
                rep_date,
                all_codes,
                80,
            )
            if f_inc is not None:
                extra_inc, _ = f_inc.result()
                income_map.update(extra_inc)
            balance_map, bal_api_url = f_bal.result()
            cashflow_map, cf_api_url = f_cf.result()
    except Exception as exc:
        warnings.append(f"上市公司资产负债表/现金流量表补采失败: {exc}")

    # 4) 输出全A核心非金融龙头基本面与“防白条/真现金”指标组
    stats = compute_nonfin_fundamental_stats(nonfin_rows, balance_map, cashflow_map, period_days=period_days)
    if stats:
        n_samp = stats["sample_count"]
        base_src = f"上市公司正式财报 ({period_label} · 前{n_samp}家非金融龙头 / 全A {total_reported}家)"
        ar_tril = stats["total_ar_trillion"]
        ap_tril = stats["total_ap_trillion"]
        fcf_yi = stats["fcf_total_yi"]

        def _add_fund(mid: str, name: str, val: float, unit: str, fmt: str, api_u: str, formula: str, excerpt: str) -> None:
            metrics[mid] = MetricPoint(
                metric_id=mid,
                category="fundamentals",
                name=name,
                value=val,
                unit=unit,
                formatted_value=fmt,
                status="live",
                evidence=SourceEvidence(
                    source_name=base_src,
                    source_url=verify_page,
                    api_url=api_u or top_inc_url,
                    as_of=rep_date,
                    fetched_at=fetched,
                    formula=formula,
                    raw_excerpt=excerpt,
                ),
            )

        if stats["rev_yoy_med"] is not None:
            _add_fund(
                "corp_rev_yoy_med",
                f"非金融龙头营收同比中位数 ({period_label})",
                stats["rev_yoy_med"], "%", f"{stats['rev_yoy_med']:+.2f}%", top_inc_url,
                f"剔除银行/保险/证券后的前{n_samp}大营收A股公司营业总收入同比增速(TOI_RATIO)中位数",
                f"{period_label}: 营收中位={stats['rev_yoy_med']:+.2f}%, 正增长占比={stats['rev_pos_ratio']}%",
            )
        if stats["np_yoy_med"] is not None:
            _add_fund(
                "corp_np_yoy_med",
                f"非金融龙头归母净利同比中位数 ({period_label})",
                stats["np_yoy_med"], "%", f"{stats['np_yoy_med']:+.2f}%", top_inc_url,
                f"前{n_samp}家非金融龙头归母净利润同比增速(PARENT_NETPROFIT_RATIO)中位数",
                f"{period_label}: 归母净利中位={stats['np_yoy_med']:+.2f}%, 正增长占比={stats['np_pos_ratio']}%",
            )
        if stats["dpn_yoy_med"] is not None:
            _add_fund(
                "corp_dpn_yoy_med",
                f"非金融龙头扣非净利同比中位数 ({period_label})",
                stats["dpn_yoy_med"], "%", f"{stats['dpn_yoy_med']:+.2f}%", top_inc_url,
                f"剔除非经常性损益后的扣非归母净利同比(DPN_RATIO)中位数（校验真实主业盈利，防补贴/投资收益粉饰）",
                f"{period_label}: 扣非中位={stats['dpn_yoy_med']:+.2f}%, 正增长占比={stats['dpn_pos_ratio']}%",
            )
        if stats["dpn_pos_ratio"] is not None:
            _add_fund(
                "corp_dpn_pos_ratio",
                f"扣非净利正增长公司占比 ({period_label})",
                stats["dpn_pos_ratio"], "%", f"{stats['dpn_pos_ratio']:.1f}%", top_inc_url,
                f"前{n_samp}家非金融龙头中扣非归母净利同比 > 0% 的公司占比（真实盈利修复广度）",
                f"{period_label}: 扣非正增长占比={stats['dpn_pos_ratio']:.1f}% (n={n_samp})",
            )
        if stats["ocf_np_ratio"] is not None:
            _add_fund(
                "corp_ocf_np_ratio",
                f"非金融龙头整体净现比 OCF/NP ({period_label})",
                stats["ocf_np_ratio"], "x", f"{stats['ocf_np_ratio']:.2f}x", cf_api_url,
                "Σ经营活动现金流净额 / Σ归母净利润（≥1.0x 表示账面利润收回真现金；并附个股中位数校验）",
                f"{period_label}: 整体净现比={stats['ocf_np_ratio']:.2f}x, 个股中位={stats['ocf_np_med']}x (匹配{stats['matched_cf_count']}家)",
            )
        if stats["fcf_np_ratio"] is not None:
            _add_fund(
                "corp_fcf_np_ratio",
                f"非金融龙头自由现金流/净利 FCF/NP ({period_label})",
                stats["fcf_np_ratio"], "x", f"{stats['fcf_np_ratio']:.2f}x", cf_api_url,
                "Σ(经营现金流净额 − 购建长期资产支出CapEx) / Σ归母净利润（检验扣除内卷扩产后是否给股东留真钱）",
                f"{period_label}: FCF/净利={stats['fcf_np_ratio']:.2f}x, 合计FCF={fcf_yi:,.1f}亿, 正FCF占比={stats['fcf_pos_ratio']}%",
            )
        if stats["fcf_pos_ratio"] is not None:
            _add_fund(
                "corp_fcf_pos_ratio",
                f"正自由现金流公司占比 ({period_label})",
                stats["fcf_pos_ratio"], "%", f"{stats['fcf_pos_ratio']:.1f}%", cf_api_url,
                "经营现金流减去资本开支后自由现金流 FCF > 0 的非金融龙头占比",
                f"{period_label}: 正FCF公司占比={stats['fcf_pos_ratio']:.1f}% (匹配{stats['matched_cf_count']}家)",
            )
        if stats["ar_yoy_med"] is not None:
            _add_fund(
                "corp_ar_yoy_med",
                f"非金融龙头应收账款同比中位数 ({period_label})",
                stats["ar_yoy_med"], "%", f"{stats['ar_yoy_med']:+.2f}%", bal_api_url,
                "资产负债表应收账款同比增速(ACCOUNTS_RECE_RATIO)中位数（追踪产业链“白条”扩张速度）",
                f"{period_label}: 应收同比中位={stats['ar_yoy_med']:+.2f}%, 应付同比中位={stats['ap_yoy_med']}%, 样本应收合计={ar_tril}万亿 / 应付合计={ap_tril}万亿",
            )
        if stats["ar_rev_gap_med"] is not None:
            _add_fund(
                "corp_ar_rev_gap",
                f"应收−营收增速剪刀差中位数 · 白条温度计 ({period_label})",
                stats["ar_rev_gap_med"], "pct", f"{stats['ar_rev_gap_med']:+.2f} pct", bal_api_url,
                "个股(应收账款同比 − 营收同比)中位数（正值越大说明越靠打白条/赊账撑营收，利润含金量越低）",
                f"{period_label}: 应收−营收剪刀差={stats['ar_rev_gap_med']:+.2f}pct, 应收快于营收>3pct公司占{stats['ar_worse_ratio']}% (n={stats['matched_ar_count']})",
            )
        if stats["dso_days_med"] is not None:
            _add_fund(
                "corp_dso_days",
                f"非金融龙头应收账款周转天数 DSO ({period_label})",
                stats["dso_days_med"], "天", f"{stats['dso_days_med']:.1f} 天", bal_api_url,
                f"(期末应收账款 / 当期营业总收入) × {period_days}天 中位数（衡量下游回款速度）",
                f"{period_label}({period_days}天口径): DSO中位={stats['dso_days_med']:.1f}天, 合计应收={ar_tril}万亿元",
            )
        if stats["dpo_days_med"] is not None:
            _add_fund(
                "corp_dpo_days",
                f"非金融龙头应付账款周转天数 DPO ({period_label})",
                stats["dpo_days_med"], "天", f"{stats['dpo_days_med']:.1f} 天", bal_api_url,
                f"(期末应付账款 / 当期营业成本) × {period_days}天 中位数（衡量产业链向上游压款/账期拖长程度）",
                f"{period_label}({period_days}天口径): DPO中位={stats['dpo_days_med']:.1f}天, 合计应付={ap_tril}万亿元",
            )

    # 5) 输出各核心进攻 & 红利指数的成分股穿透真实财报指标
    for prefix, (label, page_url, constituents, wt_api_url) in index_weights.items():
        ist = compute_index_constituent_fundamentals(constituents, income_map, balance_map, cashflow_map)
        if not ist:
            continue
        src_desc = f"{label}前{ist['total_count']}重仓成分股穿透 · {period_label}正式财报"
        cov_txt = f"匹配{ist['matched_count']}/{ist['total_count']}股(权重覆盖{ist['weight_coverage_pct']:.1f}%)"

        if ist["dpn_yoy"] is not None:
            metrics[f"{prefix}_dpn_yoy"] = MetricPoint(
                metric_id=f"{prefix}_dpn_yoy",
                category="fundamentals",
                name=f"{label} 成分股扣非净利同比 ({period_label})",
                value=ist["dpn_yoy"],
                unit="%",
                formatted_value=f"{ist['dpn_yoy']:+.2f}%",
                status="live",
                evidence=SourceEvidence(
                    source_name=src_desc,
                    source_url=page_url,
                    api_url=wt_api_url,
                    as_of=rep_date,
                    fetched_at=fetched,
                    formula="成分股权重加权中位数扣非净利同比（抗单个低基数成分股极端扭曲）",
                    raw_excerpt=f"{cov_txt} | 加权中位扣非同比={ist['dpn_yoy']:+.2f}%, 营收中位={ist['rev_yoy']}%, 正增长权重占{ist['dpn_pos_ratio']}%",
                ),
            )
        if ist["ocf_np"] is not None:
            metrics[f"{prefix}_ocf_np"] = MetricPoint(
                metric_id=f"{prefix}_ocf_np",
                category="fundamentals",
                name=f"{label} 非金融成分净现比 OCF/NP ({period_label})",
                value=ist["ocf_np"],
                unit="x",
                formatted_value=f"{ist['ocf_np']:.2f}x",
                status="live",
                evidence=SourceEvidence(
                    source_name=src_desc,
                    source_url=page_url,
                    api_url=cf_api_url or wt_api_url,
                    as_of=rep_date,
                    fetched_at=fetched,
                    formula="指数非金融成分股 Σ经营现金流净额 / Σ归母净利润",
                    raw_excerpt=f"{cov_txt} | 非金融样本{ist['nonfin_cf_count']}家, OCF/NP={ist['ocf_np']:.2f}x",
                ),
            )
        if ist["fcf_np"] is not None:
            metrics[f"{prefix}_fcf_np"] = MetricPoint(
                metric_id=f"{prefix}_fcf_np",
                category="fundamentals",
                name=f"{label} 非金融成分自由现金流/净利 FCF/NP ({period_label})",
                value=ist["fcf_np"],
                unit="x",
                formatted_value=f"{ist['fcf_np']:.2f}x",
                status="live",
                evidence=SourceEvidence(
                    source_name=src_desc,
                    source_url=page_url,
                    api_url=cf_api_url or wt_api_url,
                    as_of=rep_date,
                    fetched_at=fetched,
                    formula="指数非金融成分股 Σ(经营现金流−CapEx) / Σ归母净利润",
                    raw_excerpt=f"{cov_txt} | 非金融样本{ist['nonfin_cf_count']}家, FCF/NP={ist['fcf_np']:.2f}x",
                ),
            )
        if ist["ar_gap"] is not None:
            metrics[f"{prefix}_ar_gap"] = MetricPoint(
                metric_id=f"{prefix}_ar_gap",
                category="fundamentals",
                name=f"{label} 非金融成分应收−营收剪刀差 ({period_label})",
                value=ist["ar_gap"],
                unit="pct",
                formatted_value=f"{ist['ar_gap']:+.2f} pct",
                status="live",
                evidence=SourceEvidence(
                    source_name=src_desc,
                    source_url=page_url,
                    api_url=bal_api_url or wt_api_url,
                    as_of=rep_date,
                    fetched_at=fetched,
                    formula="指数非金融成分股(应收账款同比 − 营收同比)中位数（正值偏大提示白条风险）",
                    raw_excerpt=f"{cov_txt} | 非金融应收样本{ist['nonfin_ar_count']}家, 剪刀差={ist['ar_gap']:+.2f}pct",
                ),
            )


def collect_all_framework_data(
    config: dict,
    storage=None,
) -> tuple[
    list[IndexSnapshot],
    list[EtfFlowItem],
    list[IndustryShareItem],
    dict[str, MetricPoint],
    list[str],
]:
    """统一执行全框架六大维度 + 红利双雄 + 全进攻资产估值 + 正式财报基本面穿透 + 港股狙击开关的实时数据采集。"""
    metrics: dict[str, MetricPoint] = {}
    warnings: list[str] = []

    # 1) 核心基准指数与红利/进攻标的快照 + 260日K线（腾讯+Yahoo，极速稳定）
    indices, klines_cache, idx_warns = collect_index_snapshots(config.get("indices") or [])
    warnings.extend(idx_warns)

    # 2) 估值锚与 3Y 滚动 ERP（CSIndex + 中债收益率 + 蛋卷）
    cn10y_by_date, danjuan_map, treasury_rows = collect_valuation_metrics(metrics, warnings)

    # 2b) 红利双雄(红利低波100/南方标普红利50)股息率 + 全进攻资产(A500/300/500/创业/科创/港股)历史估值分位
    sp_div50_holdings = collect_dividend_and_offensive_metrics(metrics, cn10y_by_date, danjuan_map, storage, warnings)

    # Market and industry totals must cover the same five sessions.
    turnover = collect_turnover(metrics, warnings)
    top_industries, margin_summary = collect_crowding_and_margin_metrics(metrics, turnover[0], warnings, turnover[1], storage)
    collect_sentiment_metrics(metrics, klines_cache, margin_summary, warnings, turnover)

    # 4) 国家队 6 大核心宽基 ETF 份额与净申赎
    ref_dates = [r[0] for r in (klines_cache.get("1.000300") or [])]
    etf_flows = collect_national_team_etf_metrics(metrics, ref_dates, storage, warnings)

    # 5) 内外流动性（含 LPR / 新增信贷）& 港股极值狙击开关
    collect_liquidity_and_hk_metrics(metrics, treasury_rows, danjuan_map, warnings)

    # 6) 宏观基本面、盈利修正与名义/实际 GDP 增速
    collect_earnings_and_macro_metrics(metrics, warnings)

    # 7) 上市公司正式财报基本面与现金流/白条质量（全A非金融龙头 + 核心指数成分股穿透）
    collect_corporate_fundamentals_metrics(metrics, sp_div50_holdings, warnings)

    return indices, etf_flows, top_industries, metrics, warnings
