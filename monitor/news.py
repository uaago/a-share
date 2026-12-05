"""国内宏观政策与海外投行（高盛/大摩/瑞银等）观点辅助雷达（每条保留可点击原文源头）。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from email.utils import parsedate_to_datetime
import hashlib
import html
import json
import logging
import re
import time
import urllib.parse
import uuid
import xml.etree.ElementTree as ET

from .http_client import http_get_text
from .models import LOCAL_TZ

LOGGER = logging.getLogger(__name__)


@dataclass
class NewsItem:
    category: str  # "policy" 或 "institution"
    source: str
    title: str
    summary: str
    published_at: datetime
    link: str = ""
    matched_tags: list[str] | None = None
    fingerprint: str = ""
    source_score: int = 1

    def __post_init__(self) -> None:
        if self.matched_tags is None:
            self.matched_tags = []
        if not self.fingerprint:
            self.fingerprint = compute_fingerprint(self.category, self.title or self.summary)


def strip_html(raw: str) -> str:
    text = html.unescape(raw or "")
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def normalize_headline(text: str) -> str:
    """去除媒体来源后缀与标点空格，用于跨源去重。"""
    cleaned = strip_html(text)
    cleaned = re.sub(r"\s+-\s+[^-]+$", "", cleaned)
    cleaned = re.sub(r"[【】\[\]()（）《》“”\"'‘’：:，,。.!！?？\s\-—/|]+", "", cleaned)
    return cleaned.lower()


def compute_fingerprint(category: str, text: str) -> str:
    norm = normalize_headline(text)[:64]
    return hashlib.sha256(f"{category}:{norm}".encode("utf-8")).hexdigest()[:24]


def _parse_local_dt(raw: str) -> datetime:
    raw = (raw or "").strip()
    if not raw:
        return datetime.now(LOCAL_TZ)
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return datetime.strptime(raw, fmt).replace(tzinfo=LOCAL_TZ)
        except ValueError:
            pass
    try:
        dt = parsedate_to_datetime(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(LOCAL_TZ)
    except (TypeError, ValueError):
        return datetime.now(LOCAL_TZ)


def _extract_bracket_title(text: str) -> tuple[str, str]:
    clean = strip_html(text)
    m = re.match(r"^【([^】]{4,80})】\s*(.*)$", clean)
    if m:
        return m.group(1).strip(), m.group(2).strip()
    first = clean[:60] + ("..." if len(clean) > 60 else "")
    return first, clean


def fetch_eastmoney_7x24(limit: int = 30) -> list[dict]:
    url = (
        "https://np-listapi.eastmoney.com/comm/web/getFastNewsList?"
        + urllib.parse.urlencode(
            {
                "client": "web",
                "biz": "web_724",
                "fastColumn": "102",
                "sortEnd": "",
                "pageSize": str(limit),
                "req_trace": uuid.uuid4().hex,
            }
        )
    )
    data = json.loads(http_get_text(url, timeout=10, retries=2))
    items = (data.get("data") or {}).get("fastNewsList") or []
    out = []
    for it in items:
        raw_title = strip_html(it.get("title") or "")
        raw_sum = strip_html(it.get("summary") or "")
        if not raw_title and raw_sum:
            raw_title, raw_sum = _extract_bracket_title(raw_sum)
        out.append(
            {
                "source": "东方财富7x24",
                "title": raw_title,
                "summary": raw_sum or raw_title,
                "published_at": _parse_local_dt(it.get("showTime") or ""),
                "link": f"https://kuaixun.eastmoney.com/ssgs/news/{it.get('code', '')}.html"
                if it.get("code")
                else "https://kuaixun.eastmoney.com/",
                "score": 1,
            }
        )
    return out


def fetch_sina_7x24(limit: int = 30) -> list[dict]:
    url = (
        "https://zhibo.sina.com.cn/api/zhibo/feed?"
        + urllib.parse.urlencode(
            {
                "page": "1",
                "page_size": str(limit),
                "zhibo_id": "152",
                "tag_id": "0",
                "dire": "f",
                "dpc": "1",
                "pagesize": str(limit),
            }
        )
    )
    data = json.loads(http_get_text(url, timeout=10, retries=2))
    feed_list = (((data.get("result") or {}).get("data") or {}).get("feed") or {}).get("list") or []
    out = []
    for it in feed_list:
        text = strip_html(it.get("rich_text") or "")
        if not text:
            continue
        title, summary = _extract_bracket_title(text)
        docurl = "https://finance.sina.com.cn/7x24/"
        ext_raw = it.get("ext")
        if isinstance(ext_raw, str) and ext_raw:
            try:
                docurl = json.loads(ext_raw).get("docurl") or docurl
            except json.JSONDecodeError:
                pass
        out.append(
            {
                "source": "新浪财经7x24",
                "title": title,
                "summary": summary or text,
                "published_at": _parse_local_dt(it.get("create_time") or ""),
                "link": docurl,
                "score": 2 if it.get("is_focus") else 1,
            }
        )
    return out


def fetch_wscn_lives(channel: str = "a-stock-channel", limit: int = 25) -> list[dict]:
    url = (
        "https://api-one-wscn.awtmt.com/apiv1/content/lives?"
        + urllib.parse.urlencode({"channel": channel, "client": "pc", "limit": str(limit)})
    )
    data = json.loads(http_get_text(url, timeout=10, retries=2))
    items = (data.get("data") or {}).get("items") or []
    out = []
    for it in items:
        title = strip_html(it.get("title") or "")
        summary = strip_html(it.get("content_text") or it.get("content") or "")
        if not title and summary:
            title, summary = _extract_bracket_title(summary)
        ts = it.get("display_time")
        pub_dt = (
            datetime.fromtimestamp(int(ts), tz=timezone.utc).astimezone(LOCAL_TZ)
            if ts
            else datetime.now(LOCAL_TZ)
        )
        out.append(
            {
                "source": "华尔街见闻",
                "title": title,
                "summary": summary or title,
                "published_at": pub_dt,
                "link": it.get("uri") or "https://wallstreetcn.com/live/a-stock",
                "score": int(it.get("score") or 1),
            }
        )
    return out


def fetch_google_news_rss(name: str, query: str, hl: str, gl: str, ceid: str) -> list[dict]:
    url = (
        "https://news.google.com/rss/search?"
        + urllib.parse.urlencode({"q": query, "hl": hl, "gl": gl, "ceid": ceid})
    )
    xml_text = http_get_text(url, timeout=12, retries=2)
    root = ET.fromstring(xml_text)
    out = []
    for item in root.findall("./channel/item"):
        title = strip_html(item.findtext("title") or "")
        link = (item.findtext("link") or "").strip()
        pub_raw = item.findtext("pubDate") or ""
        desc = strip_html(item.findtext("description") or "")
        if not title:
            continue
        out.append(
            {
                "source": name,
                "title": title,
                "summary": desc if desc and desc != title else title,
                "published_at": _parse_local_dt(pub_raw),
                "link": link,
                "score": 1,
            }
        )
    return out


def match_keywords(text: str, keywords: list[str] | tuple[str, ...]) -> list[str]:
    low = text.lower()
    return [kw for kw in keywords if kw.lower() in low]


def classify_and_filter(raw_items: list[dict], config: dict) -> list[NewsItem]:
    """按海外投行预测、国内政策关键词筛选并去重。"""
    policy_kws = config.get("policy_keywords") or []
    exclude_kws = config.get("policy_exclude_keywords") or []
    inst_kws = config.get("institution_keywords") or []
    inst_mkt_kws = config.get("institution_market_keywords") or []
    max_age_hours = int(config.get("max_news_age_hours", 96))
    cutoff = datetime.now(LOCAL_TZ) - timedelta(hours=max_age_hours)

    accepted: list[NewsItem] = []
    seen_fps: set[str] = set()
    seen_norms: list[str] = []

    for raw in raw_items:
        pub_dt = raw["published_at"]
        if pub_dt < cutoff:
            continue
        combined = f"{raw['title']} {raw['summary']}"
        if match_keywords(combined, exclude_kws):
            continue

        inst_hits = match_keywords(combined, inst_kws)
        mkt_hits = match_keywords(combined, inst_mkt_kws)
        policy_hits = match_keywords(combined, policy_kws)

        category = ""
        tags: list[str] = []
        if inst_hits and mkt_hits:
            category = "institution"
            tags = list(dict.fromkeys(inst_hits + mkt_hits))[:5]
        elif policy_hits:
            category = "policy"
            tags = list(dict.fromkeys(policy_hits))[:5]
        else:
            continue

        title = raw["title"] or raw["summary"][:60]
        fp = compute_fingerprint(category, title)
        if fp in seen_fps:
            continue

        norm = normalize_headline(title)
        if any(SequenceMatcher(None, norm[:60], prev[:60]).ratio() >= 0.72 for prev in seen_norms):
            continue

        seen_fps.add(fp)
        seen_norms.append(norm)
        accepted.append(
            NewsItem(
                category=category,
                source=raw["source"],
                title=title,
                summary=raw["summary"][:360],
                published_at=pub_dt,
                link=raw.get("link") or "",
                matched_tags=tags,
                fingerprint=fp,
                source_score=raw.get("score") or 1,
            )
        )

    accepted.sort(key=lambda x: x.published_at, reverse=True)
    return accepted


def collect_news(config: dict, include_rss: bool = True) -> list[NewsItem]:
    """容错抓取政策快讯与海外投行观点（作为量化打分的定性佐证，不阻断主流程）。"""
    raw_items: list[dict] = []
    fetchers = [
        ("东方财富7x24", lambda: fetch_eastmoney_7x24(30)),
        ("新浪财经7x24", lambda: fetch_sina_7x24(30)),
        ("华尔街见闻-A股", lambda: fetch_wscn_lives("a-stock-channel", 25)),
        ("华尔街见闻-全球", lambda: fetch_wscn_lives("global-channel", 20)),
    ]
    for label, fn in fetchers:
        try:
            raw_items.extend(fn())
        except Exception as exc:
            LOGGER.warning("News source [%s] failed: %s", label, exc)

    if include_rss:
        for idx, q_cfg in enumerate(config.get("rss_queries") or []):
            if idx > 0:
                time.sleep(0.8)
            try:
                raw_items.extend(
                    fetch_google_news_rss(
                        q_cfg["name"], q_cfg["query"], q_cfg["hl"], q_cfg["gl"], q_cfg["ceid"]
                    )
                )
            except Exception as exc:
                LOGGER.warning("News source [%s] failed: %s", q_cfg["name"], exc)

    return classify_and_filter(raw_items, config)
