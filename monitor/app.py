"""《低β时代中国权益投资交易框架 V3.0》主调度器与 CLI 入口。

默认定时：每周一、周四、周日 20:30（北京时间 UTC+8）汇总打分并推送含全量可验证源头的邮件；
其余交易日盘后静默归档 ETF 份额与指标快照至 SQLite，支持随时手动 `--send-report` 立即打分发信。
"""

from __future__ import annotations

import argparse
from dataclasses import asdict
from datetime import datetime, timedelta
from difflib import SequenceMatcher
import json
import logging
import math
from pathlib import Path
import signal
import sys
import time

from .mailer import MailConfig, build_framework_email, load_env_file, load_mail_config, send_email
from .models import LOCAL_TZ, FrameworkReport
from .news import NewsItem, collect_news, match_keywords, normalize_headline
from .providers import collect_all_framework_data
from .publisher import PublishError, build_site_payload, publish_report, write_site_files
from .scoring import evaluate_framework_report
from .storage import MonitorStorage

LOGGER = logging.getLogger(__name__)

WEEKDAY_NAMES = {
    0: "周一",
    1: "周二",
    2: "周三",
    3: "周四",
    4: "周五",
    5: "周六",
    6: "周日",
}
DEFAULT_SCHEDULE_WEEKDAYS = (0, 3, 6)  # 周一、周四、周日
DEFAULT_SCHEDULE_TIME = "20:30"
DEFAULT_SCHEDULE_WINDOW_MINS = 90
NEWS_PER_CATEGORY = 4
SITE_TEMPLATE_DIR = Path(__file__).resolve().parents[1] / "site"
HISTORY_POINTS_ON_SITE = 240
NEWS_PRIORITY_KEYWORDS = {
    "policy": ("降准", "降息", "LPR", "特别国债", "平准基金", "印花税", "中长期资金", "政治局", "化债", "利息税", "美联储"),
    "institution": (
        "高盛", "摩根士丹利", "大摩", "目标位", "目标价", "评级", "超配", "低配", "EPS", "ERB",
        "Goldman", "Morgan Stanley", "target", "overweight", "underweight",
    ),
}


class NightlyUpdateError(RuntimeError):
    """本轮采集的数据不足以更新看板。"""


def load_config(config_path: Path) -> dict:
    config = json.loads(Path(config_path).read_text(encoding="utf-8-sig"))
    validate_schedule_config(config)
    return config


def validate_schedule_config(config: dict) -> tuple[list[int], str, int]:
    raw_days = config.get("schedule_weekdays", list(DEFAULT_SCHEDULE_WEEKDAYS))
    if not isinstance(raw_days, list) or not raw_days or any(
        not isinstance(d, int) or d < 0 or d > 6 for d in raw_days
    ):
        raise ValueError("schedule_weekdays 必须是 0(周一)-6(周日) 的非空整数列表")
    days = sorted(set(raw_days))

    raw_time = str(config.get("schedule_time", DEFAULT_SCHEDULE_TIME)).strip()
    if len(raw_time) != 5 or datetime.strptime(raw_time, "%H:%M").strftime("%H:%M") != raw_time:
        raise ValueError("schedule_time 必须为 HH:MM 格式（如 20:30）")

    window_mins = int(config.get("schedule_window_minutes", DEFAULT_SCHEDULE_WINDOW_MINS))
    if window_mins < 5 or window_mins > 240:
        raise ValueError("schedule_window_minutes 应在 5 到 240 之间")

    config["schedule_weekdays"] = days
    config["schedule_time"] = raw_time
    config["schedule_window_minutes"] = window_mins
    return days, raw_time, window_mins


def due_scheduled_report(
    now: datetime, config: dict, storage: MonitorStorage
) -> tuple[str, str] | None:
    """判断当前是否命中每周一/周四/周日发信窗口；命中则返回 (report_key, trigger_label)。"""
    days, sched_time, window_mins = validate_schedule_config(config)
    if now.weekday() not in days:
        return None
    hh, mm = map(int, sched_time.split(":"))
    sched_mins = hh * 60 + mm
    now_mins = now.hour * 60 + now.minute
    if not (0 <= now_mins - sched_mins <= window_mins):
        return None
    today_str = now.strftime("%Y-%m-%d")
    report_key = f"{today_str} {sched_time}"
    if storage.is_report_sent(report_key):
        return None
    wname = WEEKDAY_NAMES.get(now.weekday(), "定时")
    return report_key, f"{wname}例行打分 ({sched_time})"


def should_run_daily_archive(now: datetime, config: dict, storage: MonitorStorage) -> bool:
    """非发信日的工作日盘后静默归档一次（积累 ETF 每日份额与打分轨迹，不发邮件）。"""
    if now.weekday() >= 5:
        return False
    archive_time = str(config.get("daily_archive_time", "19:45"))
    hh, mm = map(int, archive_time.split(":"))
    if now.hour * 60 + now.minute < hh * 60 + mm:
        return False
    return not storage.has_daily_snapshot(now.strftime("%Y-%m-%d"))


def select_digest_news(
    candidates: list[NewsItem], already_reported: list[NewsItem]
) -> dict[str, list[NewsItem]]:
    selected: dict[str, list[NewsItem]] = {"policy": [], "institution": []}
    seen_titles = [normalize_headline(it.title)[:60] for it in already_reported]
    for category, bucket in selected.items():
        keywords = NEWS_PRIORITY_KEYWORDS[category]
        ranked = sorted(
            (it for it in candidates if it.category == category),
            key=lambda it: (
                bool(match_keywords(it.title, keywords)),
                it.source_score,
                it.published_at,
            ),
            reverse=True,
        )
        for item in ranked:
            title = normalize_headline(item.title)[:60]
            if any(SequenceMatcher(None, title, seen).ratio() >= 0.72 for seen in seen_titles):
                continue
            bucket.append(item)
            seen_titles.append(title)
            if len(bucket) == NEWS_PER_CATEGORY:
                break
    return selected


def serialize_report_summary(report: FrameworkReport) -> dict:
    """将完整打分与每个指标的可验证源头序列化为可审计 JSON 字典。"""
    return {
        "generated_at": report.generated_at.isoformat(),
        "trigger_label": report.trigger_label,
        "regime": report.position_plan.regime_name,
        "exit_ladder_stage": report.position_plan.exit_ladder_stage,
        "dividend_cards": [asdict(card) for card in report.dividend_cards],
        "offensive_cards": [asdict(card) for card in report.offensive_cards],
        "bottom_score": report.bottom_card.total_score,
        "top_score": report.top_card.total_score,
        "bottom_dimensions": [
            {"code": d.code, "name": d.name, "score": d.score, "max": d.max_score, "light": d.light, "summary": d.summary}
            for d in report.bottom_card.dimensions
        ],
        "top_dimensions": [
            {"code": d.code, "name": d.name, "score": d.score, "max": d.max_score, "light": d.light, "summary": d.summary}
            for d in report.top_card.dimensions
        ],
        "hk_sniper": {
            "triggered": report.hk_sniper.triggered,
            "status": report.hk_sniper.status_label,
            "ah_premium": report.hk_sniper.ah_premium,
            "hsi_pe": report.hk_sniper.hsi_pe,
        },
        "metrics": {
            mid: {
                "name": pt.name,
                "value": pt.value,
                "formatted": pt.formatted_value,
                "status": pt.status,
                "as_of": pt.evidence.as_of,
                "source_name": pt.evidence.source_name,
                "source_url": pt.evidence.source_url,
                "api_url": pt.evidence.api_url,
                "formula": pt.evidence.formula,
                "raw_excerpt": pt.evidence.raw_excerpt,
            }
            for mid, pt in report.metrics.items()
        },
        "warnings": report.warnings,
    }


def build_live_report(
    config: dict,
    storage: MonitorStorage,
    *,
    now: datetime,
    trigger_label: str,
    dry_run: bool = False,
    include_rss: bool = True,
) -> tuple[FrameworkReport, list[NewsItem]]:
    """拉取全量指标 + 新闻并计算双面评分卡。"""
    indices, etf_flows, top_industries, metrics, warnings = collect_all_framework_data(
        config, storage=None if dry_run else storage
    )
    news_items = collect_news(config, include_rss=include_rss)
    if not dry_run:
        storage.save_news(news_items)

    since = now - timedelta(hours=int(config.get("max_news_age_hours", 96)))
    if dry_run:
        selected = select_digest_news(news_items, [])
    else:
        candidates = storage.recent_news(since, sent=False) + news_items
        already_sent = storage.recent_news(since, sent=True)
        selected = select_digest_news(candidates, already_sent)

    report = evaluate_framework_report(
        generated_at=now,
        trigger_label=trigger_label,
        indices=indices,
        etf_flows=etf_flows,
        top_industries=top_industries,
        metrics=metrics,
        policy_news=selected["policy"],
        institution_news=selected["institution"],
        warnings=warnings,
    )
    used_news = selected["policy"] + selected["institution"]
    return report, used_news


def _publish_enabled(config: dict) -> bool:
    return bool((config.get("publish") or {}).get("enabled"))


def _publish_site(
    config: dict,
    report: FrameworkReport,
    storage: MonitorStorage,
    *,
    trigger_label: str,
    archive: bool,
) -> bool | None:
    """返回是否产生新提交。发布失败返回 None，便于定时任务报告失败。"""
    cfg = config.get("publish") or {}
    try:
        history = storage.recent_score_history(limit=int(cfg.get("history_points", HISTORY_POINTS_ON_SITE)))
        payload = build_site_payload(report, score_history=history)
        result = publish_report(
            payload, cfg, template_dir=SITE_TEMPLATE_DIR, archive=archive, label=trigger_label
        )
    except (PublishError, OSError, ValueError) as exc:
        LOGGER.error("页面发布失败（不影响邮件与归档）: %s", exc)
        return None
    except Exception as exc:  # 兜底：绝不让发布问题打断守护进程
        LOGGER.exception("页面发布出现未预期异常: %s", exc)
        return None
    if not result["changed"]:
        LOGGER.info("页面内容无变化，跳过提交")
    else:
        LOGGER.info(
            "页面已提交 %s%s %s", result["commit"], "并推送" if result["pushed"] else "（未推送）", cfg.get("site_url", "")
        )
    return bool(result["changed"])


def run_site_preview(config: dict, out_dir: Path, *, trigger_label: str = "本地预览") -> dict:
    """不发邮件、不写库、不碰 git：实时采集后把页面与数据写到 out_dir，供本地浏览器预览。"""
    storage = MonitorStorage(Path(":memory:"))
    try:
        report, _ = build_live_report(
            config, storage, now=datetime.now(LOCAL_TZ), trigger_label=trigger_label, dry_run=True
        )
    finally:
        storage.close()
    payload = build_site_payload(report)
    files = write_site_files(out_dir, payload, template_dir=SITE_TEMPLATE_DIR, archive=False)
    return {"out_dir": str(out_dir), "files": files, "metrics": len(report.metrics)}


def run_framework_report(
    config: dict,
    mail_cfg: MailConfig | None,
    storage: MonitorStorage,
    *,
    dry_run: bool = False,
    send_mail: bool = True,
    trigger_label: str = "手动即时汇总打分",
    report_key: str | None = None,
    latest_json_path: Path | None = None,
    publish: bool = False,
    publish_archive: bool = True,
    site_out_dir: Path | None = None,
) -> dict:
    """执行一次完整的汇总打分、本地归档，并按需发信 / 发布 GitHub Pages 页面。"""
    now = datetime.now(LOCAL_TZ)
    today_str = now.strftime("%Y-%m-%d")
    report, used_news = build_live_report(
        config=config,
        storage=storage,
        now=now,
        trigger_label=trigger_label,
        dry_run=dry_run,
        include_rss=True,
    )
    if site_out_dir is not None and not any(
        pt.value is not None and math.isfinite(pt.value) and pt.status in {"live", "fallback"}
        for pt in report.metrics.values()
    ):
        raise NightlyUpdateError("本轮没有采到可用的新指标，保留上次看板和评分快照")

    summary_payload = serialize_report_summary(report)
    if dry_run or send_mail:
        history = [] if dry_run else storage.recent_score_history(limit=6)
        site_url = str((config.get("publish") or {}).get("site_url") or "")
        subject, html_body, text_body = build_framework_email(
            report, score_history=history, site_url=site_url
        )

    emails_sent = 0
    published: bool | None = False
    if dry_run:
        LOGGER.info("[DRY-RUN REPORT] %s\n%s", subject, text_body)
    else:
        storage.save_daily_snapshot(
            snapshot_date=today_str,
            bottom_score=report.bottom_card.total_score,
            top_score=report.top_card.total_score,
            regime=report.position_plan.regime_name,
            summary_payload=summary_payload,
        )
        if latest_json_path is not None:
            latest_json_path.parent.mkdir(parents=True, exist_ok=True)
            latest_json_path.write_text(
                json.dumps(summary_payload, ensure_ascii=False, indent=2), encoding="utf-8"
            )

        if site_out_dir is not None:
            cfg = config.get("publish") or {}
            history = storage.recent_score_history(limit=int(cfg.get("history_points", HISTORY_POINTS_ON_SITE)))
            payload = build_site_payload(report, score_history=history)
            write_site_files(
                site_out_dir,
                payload,
                template_dir=SITE_TEMPLATE_DIR,
                keep_archive_days=int(cfg.get("keep_archive_days", 120)),
            )

        try:
            if send_mail:
                if mail_cfg is None:
                    raise ValueError("发送报告邮件需要 SMTP 配置")
                if report_key is not None:
                    with storage.write_transaction():
                        if not storage.is_report_sent(report_key):
                            send_email(mail_cfg, subject, html_body, text_body)
                            storage.mark_report_sent(
                                report_key=report_key,
                                trigger_label=trigger_label,
                                bottom_score=report.bottom_card.total_score,
                                top_score=report.top_card.total_score,
                                regime=report.position_plan.regime_name,
                                news_items=used_news,
                            )
                            emails_sent = 1
                else:
                    send_email(mail_cfg, subject, html_body, text_body)
                    if used_news:
                        with storage.write_transaction():
                            storage.mark_report_sent(
                                report_key=f"manual-{now.strftime('%Y%m%d-%H%M%S')}",
                                trigger_label=trigger_label,
                                bottom_score=report.bottom_card.total_score,
                                top_score=report.top_card.total_score,
                                regime=report.position_plan.regime_name,
                                news_items=used_news,
                            )
                    emails_sent = 1
                if emails_sent:
                    LOGGER.info("已发送低β框架打分邮件: %s", subject)
        finally:
            # 页面发布独立于邮件：邮件发送失败时页面仍然更新，发布失败也不影响邮件/守护进程
            if publish:
                published = _publish_site(
                    config, report, storage, trigger_label=trigger_label, archive=publish_archive
                )
        storage.prune_old(retain_days=365)

    return {
        "bottom_score": report.bottom_card.total_score,
        "top_score": report.top_card.total_score,
        "regime": report.position_plan.regime_name,
        "metrics_total": len(report.metrics),
        "metrics_live": sum(1 for pt in report.metrics.values() if pt.available),
        "etf_count": len(report.etf_flows),
        "warnings": len(report.warnings),
        "emails_sent": emails_sent,
        "published": bool(published),
        "publish_failed": published is None,
    }


def run_daemon_tick(
    config: dict,
    mail_cfg: MailConfig,
    storage: MonitorStorage,
    *,
    latest_json_path: Path | None = None,
    collect_news_now: bool = False,
    no_publish: bool = False,
) -> dict:
    """守护进程单轮检查：命中周一/周四/周日定时窗口则打分发信，否则按需静默入库。"""
    now = datetime.now(LOCAL_TZ)
    due = due_scheduled_report(now, config, storage)
    if due is not None:
        report_key, label = due
        return run_framework_report(
            config=config,
            mail_cfg=mail_cfg,
            storage=storage,
            dry_run=False,
            send_mail=True,
            trigger_label=label,
            report_key=report_key,
            latest_json_path=latest_json_path,
            publish=_publish_enabled(config) and not no_publish,
            publish_archive=True,
        )

    if should_run_daily_archive(now, config, storage):
        LOGGER.info("触发工作日盘后静默归档（累计 ETF 份额与指标历史，不发送邮件）...")
        return run_framework_report(
            config=config,
            mail_cfg=mail_cfg,
            storage=storage,
            dry_run=False,
            send_mail=False,
            trigger_label="工作日盘后静默归档",
            latest_json_path=latest_json_path,
            publish=_publish_enabled(config)
            and not no_publish
            and bool((config.get("publish") or {}).get("on_archive", True)),
            publish_archive=False,
        )

    if collect_news_now:
        items = collect_news(config, include_rss=True)
        storage.save_news(items)
        return {"action": "news_cache", "news_saved": len(items), "emails_sent": 0}

    return {"action": "idle", "emails_sent": 0}


def setup_logging(log_file: Path | None = None) -> None:
    handlers: list[logging.Handler] = [logging.StreamHandler(sys.stdout)]
    if log_file is not None:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.FileHandler(log_file, encoding="utf-8"))
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        handlers=handlers,
    )


def main(argv: list[str] | None = None) -> int:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(
        description="低β时代中国权益投资框架 V3.0 量化打分与每周一/四/日定时邮件服务"
    )
    parser.add_argument("--config", default=str(Path(__file__).with_name("config.json")))
    parser.add_argument("--env", default=str(root / ".env"))
    parser.add_argument("--db", default=str(root / "data" / "state.db"))
    parser.add_argument("--once", action="store_true", help="仅执行一轮打分/巡检后退出")
    parser.add_argument(
        "--send-report",
        "--send-digest",
        dest="send_report",
        action="store_true",
        help="立即汇总全量指标打分并发送含可验证源头的完整报告邮件",
    )
    parser.add_argument(
        "--collect-only",
        action="store_true",
        help="仅执行一次全量采集、打分并写入本地 SQLite/JSON 归档，不发邮件",
    )
    parser.add_argument(
        "--publish",
        action="store_true",
        help="立即采集打分并把页面推送到 GitHub Pages 仓库（不发邮件；与 --send-report 同用则邮件+页面都更新）",
    )
    parser.add_argument(
        "--no-publish",
        action="store_true",
        help="本次运行不发布页面（覆盖 config.json 的 publish.enabled，对守护进程同样有效）",
    )
    parser.add_argument(
        "--label",
        default=None,
        help="邮件标题中的触发标签（如：首次部署汇总打分）",
    )
    preview_or_test = parser.add_mutually_exclusive_group()
    preview_or_test.add_argument(
        "--dry-run",
        action="store_true",
        help="只实时抓取、打分并打印纯文本预览与源头清单，不发邮件不写库",
    )
    preview_or_test.add_argument(
        "--preview-site",
        nargs="?",
        const=str(root / "preview_site"),
        metavar="DIR",
        help="实时采集后把页面与数据写到本地目录（默认 ./preview_site），不发邮件、不写库、不碰 git",
    )
    preview_or_test.add_argument(
        "--nightly-update",
        nargs="?",
        const=str(root / "nightly_site"),
        metavar="DIR",
        help="采集、打分、归档并更新本地看板，默认写入 nightly_site，按配置同步 Pages",
    )
    preview_or_test.add_argument(
        "--test-email",
        action="store_true",
        help="发送一封测试邮件检查 QQ 邮箱授权码配置",
    )
    args = parser.parse_args(argv)
    if args.nightly_update and (args.send_report or args.collect_only or args.once or args.publish):
        parser.error("--nightly-update 是独立任务，可搭配 --no-publish 或 --label")

    setup_logging(None if args.dry_run else root / "logs" / "monitor.log")
    config = load_config(Path(args.config))
    latest_json_path = root / "data" / "latest_report.json"
    label = args.label or "手动即时汇总打分"

    if args.nightly_update:
        load_env_file(Path(args.env))
        storage = MonitorStorage(Path(args.db))
        try:
            out_dir = Path(args.nightly_update)
            stats = run_framework_report(
                config=config,
                mail_cfg=None,
                storage=storage,
                send_mail=False,
                trigger_label=args.label or "每日晚间更新",
                latest_json_path=latest_json_path,
                site_out_dir=out_dir,
                publish=_publish_enabled(config) and not args.no_publish,
            )
        except NightlyUpdateError as exc:
            LOGGER.error("每日晚间更新失败: %s", exc)
            return 1
        finally:
            storage.close()
        if stats["publish_failed"]:
            LOGGER.error("本地看板已更新，GitHub Pages 发布失败: %s", out_dir)
            return 1
        LOGGER.info("每日晚间更新完成: %s %s", out_dir, stats)
        return 0

    mail_cfg = load_mail_config(Path(args.env))

    if args.test_email:
        now_str = datetime.now(LOCAL_TZ).strftime("%Y-%m-%d %H:%M:%S")
        days_str = " / ".join(WEEKDAY_NAMES[d] for d in config["schedule_weekdays"])
        subject = f"【连接测试成功】低β中国权益框架打分服务 ({now_str})"
        html_body = (
            f"<h3>低β时代中国权益投资框架 V3.0 邮件通道测试成功 🎉</h3>"
            f"<p>发送时间：{now_str} (北京时间)</p>"
            f"<p>定时推送计划：每 <b>{days_str}</b> 的 <b>{config['schedule_time']}</b>（北京时间）自动汇总打分并附带全量可验证数据信息源头。</p>"
        )
        text_body = f"低β中国权益框架打分服务测试成功 ({now_str})，定时：每 {days_str} {config['schedule_time']}"
        send_email(mail_cfg, subject, html_body, text_body)
        LOGGER.info("测试邮件已成功发送至 %s", mail_cfg.mail_to)
        return 0

    if args.preview_site:
        info = run_site_preview(config, Path(args.preview_site), trigger_label=label)
        LOGGER.info(
            "页面预览已生成: %s（%d 个指标）。本地查看: cd %s && python3 -m http.server 8000",
            info["out_dir"], info["metrics"], info["out_dir"],
        )
        return 0

    storage = MonitorStorage(Path(":memory:") if args.dry_run else Path(args.db))
    stop_flag = {"stop": False}

    def _handle_signal(signum, _frame):
        LOGGER.info("收到退出信号 (%s)，正在安全退出...", signum)
        stop_flag["stop"] = True

    signal.signal(signal.SIGINT, _handle_signal)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _handle_signal)

    try:
        if args.dry_run:
            stats = run_framework_report(
                config=config,
                mail_cfg=mail_cfg,
                storage=storage,
                dry_run=True,
                send_mail=False,
                trigger_label=label,
            )
            LOGGER.info("干跑验证完成: %s", stats)
            return 0

        if args.send_report or args.collect_only or args.publish:
            want_publish = (
                not args.no_publish
                and (args.publish or (args.send_report and _publish_enabled(config)))
            )
            if args.publish and not _publish_enabled(config):
                LOGGER.warning("config.json 中 publish.enabled 为 false，--publish 仍将按 publish 配置尝试发布")
            stats = run_framework_report(
                config=config,
                mail_cfg=mail_cfg,
                storage=storage,
                dry_run=False,
                send_mail=bool(args.send_report),
                trigger_label=label,
                latest_json_path=latest_json_path,
                publish=want_publish,
            )
            LOGGER.info("即时汇总打分完成: %s", stats)
            return int(want_publish and stats["publish_failed"])

        if args.once:
            stats = run_daemon_tick(
                config=config,
                mail_cfg=mail_cfg,
                storage=storage,
                latest_json_path=latest_json_path,
                collect_news_now=True,
                no_publish=args.no_publish,
            )
            LOGGER.info("单轮巡检完成: %s", stats)
            return 0

        # 24 小时超轻量守护进程：每周一/四/日定时打分发信 + 工作日盘后静默归档
        poll_secs = int(config.get("poll_interval_seconds", 300))
        news_interval = int(config.get("news_interval_seconds", 3600))
        last_news_ts = 0.0
        days_str = "/".join(WEEKDAY_NAMES[d] for d in config["schedule_weekdays"])
        LOGGER.info(
            "启动低β中国权益框架守护进程 (接收邮箱: %s | 定时: 每%s %s 北京时间 | 巡检间隔: %ss)...",
            mail_cfg.mail_to,
            days_str,
            config["schedule_time"],
            poll_secs,
        )
        while not stop_flag["stop"]:
            now_mono = time.monotonic()
            need_news = (last_news_ts == 0.0) or (now_mono - last_news_ts >= news_interval)
            try:
                stats = run_daemon_tick(
                    config=config,
                    mail_cfg=mail_cfg,
                    storage=storage,
                    latest_json_path=latest_json_path,
                    collect_news_now=need_news,
                    no_publish=args.no_publish,
                )
                if need_news:
                    last_news_ts = now_mono
                if stats.get("action") != "idle":
                    LOGGER.info("本轮任务完成: %s", stats)
            except Exception as exc:
                LOGGER.exception("本轮巡检发生异常（服务将继续运行）: %s", exc)

            for _ in range(poll_secs):
                if stop_flag["stop"]:
                    break
                time.sleep(1)
    finally:
        storage.close()
    return 0
