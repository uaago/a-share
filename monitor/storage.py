"""基于 SQLite 的打分报告日志、ETF每日份额留痕、指标历史归档与新闻去重存储。"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
import time
from typing import Iterator

from .models import LOCAL_TZ
from .news import NewsItem


class MonitorStorage:
    """兼容旧库结构，同时支持低β框架打分记录、ETF历史份额与每日指标归档。"""

    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        if str(db_path) != ":memory:":
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.db_path, timeout=15)
        self.conn.execute("PRAGMA journal_mode=WAL;")
        self._init_schema()

    def _init_schema(self) -> None:
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS seen_news (
                fingerprint TEXT PRIMARY KEY,
                category TEXT NOT NULL,
                source TEXT NOT NULL,
                title TEXT NOT NULL,
                seen_at INTEGER NOT NULL,
                sent INTEGER NOT NULL DEFAULT 0
            );
            CREATE INDEX IF NOT EXISTS idx_seen_news_seen_at ON seen_news(seen_at);

            CREATE TABLE IF NOT EXISTS report_log (
                report_key TEXT PRIMARY KEY,
                trigger_label TEXT NOT NULL,
                bottom_score REAL NOT NULL,
                top_score REAL NOT NULL,
                regime TEXT NOT NULL,
                sent_at INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS etf_share_history (
                trade_date TEXT NOT NULL,
                code TEXT NOT NULL,
                shares_wan REAL NOT NULL,
                price REAL NOT NULL,
                updated_at INTEGER NOT NULL,
                PRIMARY KEY (trade_date, code)
            );
            CREATE INDEX IF NOT EXISTS idx_etf_share_code_date ON etf_share_history(code, trade_date);

            CREATE TABLE IF NOT EXISTS daily_snapshots (
                snapshot_date TEXT PRIMARY KEY,
                bottom_score REAL NOT NULL,
                top_score REAL NOT NULL,
                regime TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                updated_at INTEGER NOT NULL
            );
            """
        )
        with self.write_transaction():
            columns = {row[1] for row in self.conn.execute("PRAGMA table_info(seen_news)")}
            for name, definition in (
                ("published_at", "REAL"),
                ("details", "TEXT NOT NULL DEFAULT '{}'"),
                ("source_score", "INTEGER NOT NULL DEFAULT 1"),
            ):
                if name not in columns:
                    self.conn.execute(f"ALTER TABLE seen_news ADD COLUMN {name} {definition}")

    @contextmanager
    def write_transaction(self) -> Iterator[None]:
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            yield

    def close(self) -> None:
        self.conn.close()

    # ── 定时报告日志（周一/周四/周日防重） ───────────────────────────────
    def is_report_sent(self, report_key: str) -> bool:
        row = self.conn.execute(
            "SELECT 1 FROM report_log WHERE report_key = ?", (report_key,)
        ).fetchone()
        return row is not None

    def mark_report_sent(
        self,
        report_key: str,
        trigger_label: str,
        bottom_score: float,
        top_score: float,
        regime: str,
        news_items: list[NewsItem],
    ) -> None:
        self.conn.execute(
            """
            INSERT OR REPLACE INTO report_log
                (report_key, trigger_label, bottom_score, top_score, regime, sent_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (report_key, trigger_label, bottom_score, top_score, regime, int(time.time())),
        )
        if news_items:
            self.conn.executemany(
                "UPDATE seen_news SET sent = 1 WHERE fingerprint = ?",
                ((it.fingerprint,) for it in news_items),
            )

    # ── ETF 每日份额追踪 ─────────────────────────────────────────────────
    def save_etf_share(self, trade_date: str, code: str, shares_wan: float, price: float) -> None:
        self.conn.execute(
            """
            INSERT INTO etf_share_history (trade_date, code, shares_wan, price, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(trade_date, code) DO UPDATE SET
                shares_wan = excluded.shares_wan,
                price = excluded.price,
                updated_at = excluded.updated_at
            """,
            (trade_date, code, shares_wan, price, int(time.time())),
        )
        self.conn.commit()

    def get_etf_share_near(
        self, code: str, latest_date: str, days_back: int, tolerance_days: int = 5
    ) -> tuple[str, float] | None:
        """查找距离 latest_date 约 days_back 天前的最近一条本地 ETF 份额记录。"""
        try:
            base_dt = datetime.strptime(latest_date[:10], "%Y-%m-%d")
        except ValueError:
            return None
        target_dt = base_dt - timedelta(days=days_back)
        lo = (target_dt - timedelta(days=tolerance_days)).strftime("%Y-%m-%d")
        hi = (target_dt + timedelta(days=tolerance_days)).strftime("%Y-%m-%d")
        rows = self.conn.execute(
            """
            SELECT trade_date, shares_wan FROM etf_share_history
            WHERE code = ? AND trade_date BETWEEN ? AND ? AND trade_date < ?
            ORDER BY trade_date ASC
            """,
            (code, lo, hi, latest_date),
        ).fetchall()
        if not rows:
            return None
        target_str = target_dt.strftime("%Y-%m-%d")
        best = min(
            rows,
            key=lambda r: abs(
                (datetime.strptime(r[0], "%Y-%m-%d") - datetime.strptime(target_str, "%Y-%m-%d")).days
            ),
        )
        return str(best[0]), float(best[1])

    # ── 每日指标与打分快照归档 ───────────────────────────────────────────
    def save_daily_snapshot(
        self,
        snapshot_date: str,
        bottom_score: float,
        top_score: float,
        regime: str,
        summary_payload: dict,
    ) -> None:
        self.conn.execute(
            """
            INSERT INTO daily_snapshots
                (snapshot_date, bottom_score, top_score, regime, payload_json, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(snapshot_date) DO UPDATE SET
                bottom_score = excluded.bottom_score,
                top_score = excluded.top_score,
                regime = excluded.regime,
                payload_json = excluded.payload_json,
                updated_at = excluded.updated_at
            """,
            (
                snapshot_date,
                bottom_score,
                top_score,
                regime,
                json.dumps(summary_payload, ensure_ascii=False),
                int(time.time()),
            ),
        )
        self.conn.commit()

    def has_daily_snapshot(self, snapshot_date: str) -> bool:
        row = self.conn.execute(
            "SELECT 1 FROM daily_snapshots WHERE snapshot_date = ?", (snapshot_date,)
        ).fetchone()
        return row is not None

    def recent_score_history(self, limit: int = 8) -> list[tuple[str, float, float, str]]:
        rows = self.conn.execute(
            """
            SELECT snapshot_date, bottom_score, top_score, regime
            FROM daily_snapshots
            ORDER BY snapshot_date DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [(str(r[0]), float(r[1]), float(r[2]), str(r[3])) for r in rows]

    # ── 新闻缓存与去重 ───────────────────────────────────────────────────
    def save_news(self, items: list[NewsItem]) -> None:
        if not items:
            return
        now_ts = int(time.time())
        with self.conn:
            self.conn.executemany(
                """
                INSERT INTO seen_news
                    (fingerprint, category, source, title, seen_at, published_at, details, source_score)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(fingerprint) DO UPDATE SET
                    source = excluded.source,
                    title = excluded.title,
                    published_at = excluded.published_at,
                    details = excluded.details,
                    source_score = excluded.source_score
                WHERE seen_news.published_at IS NULL
                """,
                [
                    (
                        it.fingerprint,
                        it.category,
                        it.source,
                        it.title,
                        now_ts,
                        it.published_at.timestamp(),
                        json.dumps(
                            {"summary": it.summary, "link": it.link, "tags": it.matched_tags},
                            ensure_ascii=False,
                        ),
                        it.source_score,
                    )
                    for it in items
                ],
            )

    def recent_news(self, since: datetime, *, sent: bool = False) -> list[NewsItem]:
        cutoff = since.timestamp()
        rows = self.conn.execute(
            """
            SELECT fingerprint, category, source, title,
                   COALESCE(published_at, seen_at), details, source_score
            FROM seen_news
            WHERE seen_at >= ? AND COALESCE(published_at, seen_at) >= ? AND sent = ?
            """,
            (int(cutoff), cutoff, int(sent)),
        )
        items: list[NewsItem] = []
        for fingerprint, category, source, title, published_at, details_json, score in rows:
            details = json.loads(details_json)
            items.append(
                NewsItem(
                    category=category,
                    source=source,
                    title=title,
                    summary=details.get("summary", title),
                    published_at=datetime.fromtimestamp(published_at, tz=LOCAL_TZ),
                    link=details.get("link", ""),
                    matched_tags=details.get("tags", []),
                    fingerprint=fingerprint,
                    source_score=score,
                )
            )
        return items

    def prune_old(self, retain_days: int = 120) -> None:
        cutoff_news = int((datetime.now(timezone.utc) - timedelta(days=30)).timestamp())
        cutoff_hist = (datetime.now(LOCAL_TZ) - timedelta(days=max(retain_days, 365))).strftime("%Y-%m-%d")
        self.conn.execute("DELETE FROM seen_news WHERE seen_at < ?", (cutoff_news,))
        self.conn.execute("DELETE FROM etf_share_history WHERE trade_date < ?", (cutoff_hist,))
        self.conn.commit()
