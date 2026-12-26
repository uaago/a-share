import argparse
import json
import math
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from .app import main as run_monitor
from .publisher import PublishError, _atomic_write, _dump, _git, write_site_files
from .rotation import collect_rotation
from .storage import MonitorStorage


ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = "site/data/latest.json"


def validate(payload):
    if payload.get("demo") or payload.get("schema") != 1:
        raise ValueError("看板格式不匹配或为演示数据")
    core = {item["code"] for item in payload["indices"] if item.get("as_of") and (item.get("price") or 0) > 0}
    if not {"000300", "000985"}.issubset(core):
        raise ValueError("沪深300或中证全指缺失，保留上次发布")
    if not any(item["status"] == "live" and item["value"] is not None and math.isfinite(item["value"])
               for item in payload["metrics"]):
        raise ValueError("没有有效实时指标，保留上次发布")
    if not any(asset.get("valuation_date") for asset in payload.get("rotation", {}).get("assets", {}).values()):
        raise ValueError("五个指数估值均不可用，保留上次发布")
    # A data-only snapshot needs no legacy cards. If included for the archive,
    # keep checking both card sets so an incomplete legacy feed is not published.
    if payload.get("strategy_version") in ("3.0", "3.1") and (
        "offensive_cards" in payload or "dividend_cards" in payload
    ):
        for key, codes in (("dividend_cards", {"930955", "515450"}),
                           ("offensive_cards", {"000510", "000300", "000905", "399006", "000688", "HSI", "HSTECH"})):
            cards = payload.get(key, [])
            if len(cards) != len(codes) or {card["code"] for card in cards} != codes:
                raise ValueError(f"V3 评分卡不完整：{key}")


def seed_history(storage, snapshot):
    for point in snapshot.get("history", []):
        if not storage.has_daily_snapshot(point["date"]):
            storage.save_daily_snapshot(point["date"], point["bottom"], point["top"], point["regime"], {})
    for etf in snapshot.get("etf_flows", []):
        if etf["latest_date"] and etf["latest_shares_wan"] and etf["price"]:
            storage.save_etf_share(etf["latest_date"], etf["code"], etf["latest_shares_wan"], etf["price"])


def weekly_snapshot(payload):
    """Only keep dashboard observations in the portable copy, never scorecards."""
    keys = ("schema", "demo", "generated_at", "metrics", "indices", "etf_flows", "rotation")
    data = {key: payload[key] for key in keys if key in payload}
    data["fundamentals"] = {"source_name": (payload.get("fundamentals") or {}).get("source_name")}
    return data


def write_offline(template, payload, target):
    """本机单文件版。只嵌入公开行情，避免 JSON 文本提前结束 script 标签。"""
    html = (template / "index.html").read_text(encoding="utf-8")
    scripts = []
    for name in ("dashboard.css", "rotation.css"):
        css = (template / name).read_text(encoding="utf-8")
        html = html.replace(f'<link rel="stylesheet" href="{name}">', f"<style>{css}</style>")
    for name in ("rotation.js", "desk.js", "dashboard.js"):
        html = html.replace(f'<script defer src="{name}"></script>', "")
        scripts.append("<script>" + (template / name).read_text(encoding="utf-8") + "</script>")
    data = _dump(payload).replace("<", r"\u003c")
    embed = f'<script type="application/json" id="snapshot">{data}</script>'
    _atomic_write(target, html.replace("</body>", embed + "\n".join(scripts) + "</body>"))


def publish_snapshot(payload):
    """仅提交本轮生成的公开快照。保留其他文件和本地提交，不自动合并。"""
    validate(payload)
    if _git(ROOT, "branch", "--show-current").stdout.strip() != "main":
        raise PublishError("请在 main 分支发布")
    if _git(ROOT, "status", "--porcelain", "--untracked-files=no").stdout:
        raise PublishError("已有未提交改动，请先检查 git status")
    head = _git(ROOT, "rev-parse", "HEAD").stdout.strip()
    remote = _git(ROOT, "ls-remote", "origin", "refs/heads/main").stdout.split()
    if not remote or remote[0] != head:
        raise PublishError("本地与远端 main 不一致，请先核对提交")
    _atomic_write(ROOT / SNAPSHOT, _dump(payload))
    if _git(ROOT, "diff", "--quiet", "--", SNAPSHOT, check=False).returncode == 0:
        print("公开快照未变化")
        return
    _git(ROOT, "-c", "user.name=monitor-bot", "-c", "user.email=monitor-bot@users.noreply.github.com",
         "commit", "--only", "-m", f"Update V3 dashboard {payload['generated_at']}", "--", SNAPSHOT)
    _git(ROOT, "push", "origin", "HEAD:main")
    print("已推送公开快照", _git(ROOT, "rev-parse", "--short", "HEAD").stdout.strip())


def main(argv=None):
    parser = argparse.ArgumentParser(description="本地生成低β框架看板，默认不发信、不推送")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--snapshot", action="store_true", help="用仓库公开快照生成本地站点，不联网")
    mode.add_argument("--prepare", action="store_true", help="采集并更新仓库公开快照，不提交")
    mode.add_argument("--publish", action="store_true", help="采集并仅提交公开快照，推送到 origin/main")
    args = parser.parse_args(argv)
    template = ROOT / "site"
    output = ROOT / "nightly_site"
    snapshot = json.loads((ROOT / SNAPSHOT).read_text(encoding="utf-8"))
    validate(snapshot)
    # 推送触发的 Actions 构建也要把新快照中的历史写入缓存。
    if not args.snapshot or os.environ.get("GITHUB_ACTIONS") == "true":
        storage = MonitorStorage(ROOT / "data/state.db")
        try:
            seed_history(storage, snapshot)
        finally:
            storage.close()
    if args.snapshot:
        payload = snapshot
    else:
        label = "GitHub 每周更新" if os.environ.get("GITHUB_EVENT_NAME") == "schedule" else (
            "GitHub 按需更新" if os.environ.get("GITHUB_ACTIONS") == "true" else "本地更新"
        )
        # 先在临时目录构建，避免估值采集失败时覆盖可用看板。
        with TemporaryDirectory() as tmp:
            result = run_monitor(["--nightly-update", tmp, "--no-publish", "--label", label])
            if result:
                return result
            payload = json.loads((Path(tmp) / "data/latest.json").read_text(encoding="utf-8"))
        payload["rotation"] = collect_rotation()
        validate(payload)
    write_site_files(output, payload, template_dir=template)
    if os.environ.get("GITHUB_ACTIONS") != "true":
        write_offline(template, weekly_snapshot(payload), ROOT / "preview_site/配置复盘簿-V3.html")
    if args.prepare:
        _atomic_write(ROOT / SNAPSHOT, _dump(payload))
    if args.publish:
        publish_snapshot(payload)
    print("Dashboard:", payload["generated_at"], "metrics:", len(payload["metrics"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
