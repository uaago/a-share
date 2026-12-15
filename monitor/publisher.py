"""静态网页发布：把一次完整打分序列化为 JSON，写入 GitHub Pages 仓库目录并 git push。

只依赖 Python 标准库与系统自带的 git 命令。页面本身（site/index.html）是纯静态文件，
打开时读取同目录 data/latest.json 渲染，因此每次发布只需要更新 JSON（和页面模板）。
"""

from __future__ import annotations

import base64
from dataclasses import asdict
from datetime import datetime, timedelta
import json
import logging
import math
import os
from pathlib import Path
import subprocess
import tempfile

from .mailer import CATEGORY_LABELS
from .models import LOCAL_TZ, DimensionScore, FrameworkReport, MetricPoint, ScorecardResult

LOGGER = logging.getLogger(__name__)

SCHEMA_VERSION = 1

# 评分卡阈值（与邮件抬头保持一致），页面标尺据此画出刻度线
CARD_THRESHOLDS = {
    "bottom": [{"value": 8.0, "label": "机会复核"}],
    "top": [{"value": 5.5, "label": "初热"}, {"value": 6.5, "label": "减半"}, {"value": 8.0, "label": "清仓"}],
}


class PublishError(RuntimeError):
    """发布失败（不影响主流程，由调用方记录日志）。"""


# ── 序列化 ──────────────────────────────────────────────────────────────
def _clean(obj):
    """递归清洗：NaN/Inf → None，datetime → ISO 字符串，保证输出是合法 JSON。"""
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, dict):
        return {str(k): _clean(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_clean(v) for v in obj]
    if isinstance(obj, datetime):
        return obj.isoformat()
    return obj


def _dimension(d: DimensionScore) -> dict:
    return {
        "code": d.code,
        "name": d.name,
        "score": d.score,
        "max": d.max_score,
        "light": d.light,
        "summary": d.summary,
        "rule_basis": d.rule_basis,
        "metric_ids": list(d.metric_ids),
        "missing_metrics": list(d.missing_metrics),
    }


def _card(card: ScorecardResult) -> dict:
    return {
        "type": card.card_type,
        "title": card.title,
        "total": card.total_score,
        "max": card.max_score,
        "signal_label": card.signal_label,
        "signal_color": card.signal_color,
        "resonance_triggered": card.resonance_triggered,
        "resonance_detail": card.resonance_detail,
        "thresholds": CARD_THRESHOLDS.get(card.card_type, []),
        "dimensions": [_dimension(d) for d in card.dimensions],
    }


def _metric(pt: MetricPoint) -> dict:
    ev = pt.evidence
    return {
        "id": pt.metric_id,
        "category": pt.category,
        "name": pt.name,
        "value": pt.value,
        "unit": pt.unit,
        "formatted": pt.formatted_value,
        "status": pt.status,
        "note": pt.note,
        "as_of": ev.as_of,
        "fetched_at": ev.fetched_at,
        "source_name": ev.source_name,
        "source_url": ev.source_url,
        "api_url": ev.api_url,
        "formula": ev.formula,
        "raw_excerpt": ev.raw_excerpt,
    }


def _news(items: list) -> list[dict]:
    return [
        {
            "category": it.category,
            "source": it.source,
            "title": it.title,
            "summary": it.summary,
            "published_at": it.published_at.isoformat(),
            "link": it.link,
            "tags": list(it.matched_tags or []),
        }
        for it in items
    ]


def build_site_payload(
    report: FrameworkReport,
    score_history: list[tuple[str, float, float, str]] | None = None,
) -> dict:
    """把 FrameworkReport 转成页面使用的完整 JSON（含全部指标溯源与评分轨迹）。

    score_history 为 storage.recent_score_history 的返回（日期倒序）；
    若其中还没有今天的数据点（如 --preview-site），会把本次打分补进去。
    """
    p = report.position_plan
    today = report.generated_at.strftime("%Y-%m-%d")
    points = {
        d: {"date": d, "bottom": b, "top": t, "regime": r} for d, b, t, r in (score_history or [])
    }
    points.setdefault(
        today,
        {
            "date": today,
            "bottom": report.bottom_card.total_score,
            "top": report.top_card.total_score,
            "regime": p.regime_name,
        },
    )

    payload = {
        "schema": SCHEMA_VERSION,
        "strategy_version": "3.0",
        "exit_ladder_stage": p.exit_ladder_stage,
        "dividend_cards": [asdict(card) for card in report.dividend_cards],
        "offensive_cards": [asdict(card) for card in report.offensive_cards],
        "generated_at": report.generated_at,
        "trigger_label": report.trigger_label,
        "regime": {
            "name": p.regime_name,
            "badge": p.regime_badge,
            "color": p.regime_color,
            "reason": p.trigger_reason,
            "discipline": list(p.action_discipline),
            "checks": p.checks,
        },
        "position": {
            "china_equity": p.total_china_equity,
            "layers": [
                {"key": "safe_bond", "name": "安全垫与待命子弹", "weight": p.layer1_safe_bond,
                 "tools": "中短久期利率债/政金债ETF、同业存单、货基（长债≤债仓20%）"},
                {"key": "dividend", "name": "高FCF红利压舱石", "weight": p.layer2_dividend,
                 "tools": "红利低波100 / 南方标普红利50"},
                {"key": "swing", "name": "中资股估值赔率波段仓", "weight": p.layer3_valuation_swing,
                 "tools": "以中证A500为核心，另列六项进攻资产"},
                {"key": "global", "name": "全球分散与抗通胀卫星", "weight": p.layer4_global_satellite,
                 "tools": "低溢价(≤2%)标普500/发达市场场外定投 + 黄金ETF(≤5%)"},
            ],
        },
        "cards": {"bottom": _card(report.bottom_card), "top": _card(report.top_card)},
        "hk_sniper": asdict(report.hk_sniper),
        "indices": [asdict(i) for i in report.indices],
        "etf_flows": [asdict(e) for e in report.etf_flows],
        "industries": [asdict(i) for i in report.top_industries],
        "paradigm": [asdict(c) for c in report.paradigm_checks],
        "news": {
            "institution": _news(report.institution_news),
            "policy": _news(report.policy_news),
        },
        "category_labels": CATEGORY_LABELS,
        "metrics": [_metric(pt) for pt in report.metrics.values()],
        "warnings": list(report.warnings),
        "history": [points[d] for d in sorted(points)],
    }
    return _clean(payload)


# ── 写入站点文件 ────────────────────────────────────────────────────────
def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def _dump(obj: dict) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def write_site_files(
    site_dir: Path,
    payload: dict,
    *,
    template_dir: Path,
    archive: bool = True,
    keep_archive_days: int = 120,
) -> list[str]:
    """把页面模板与数据写入 site_dir；返回写入/更新的相对路径列表。"""
    site_dir = Path(site_dir)
    template_dir = Path(template_dir)
    written: list[str] = []

    for filename in ("index.html", "dashboard.css", "rotation.css", "rotation.js", "desk.js", "dashboard.js"):
        source = template_dir / filename
        if not source.is_file():
            raise PublishError(f"找不到页面模板: {source}")
        content = source.read_text(encoding="utf-8")
        destination = site_dir / filename
        if not destination.exists() or destination.read_text(encoding="utf-8") != content:
            _atomic_write(destination, content)
            written.append(filename)

    nojekyll = site_dir / ".nojekyll"  # 跳过 Jekyll 构建，部署更快
    if not nojekyll.exists():
        _atomic_write(nojekyll, "")
        written.append(".nojekyll")

    latest_json = _dump(payload)
    if archive:
        day = str(payload.get("generated_at", ""))[:10] or datetime.now(LOCAL_TZ).strftime("%Y-%m-%d")
        snapshot = {k: v for k, v in payload.items() if k != "history"}
        rel = f"data/archive/{day}.json"
        _atomic_write(site_dir / rel, _dump(snapshot))
        written.append(rel)
        _prune_archive(site_dir / "data" / "archive", keep_archive_days)

    _atomic_write(site_dir / "data" / "latest.json", latest_json)
    written.append("data/latest.json")
    return written


def _prune_archive(archive_dir: Path, keep_days: int) -> None:
    if not archive_dir.is_dir() or keep_days <= 0:
        return
    cutoff = (datetime.now(LOCAL_TZ) - timedelta(days=keep_days)).strftime("%Y-%m-%d")
    for f in archive_dir.glob("????-??-??.json"):
        if f.stem < cutoff:
            f.unlink(missing_ok=True)


# ── git 提交与推送 ──────────────────────────────────────────────────────
def _git(repo: Path, *args: str, token: str | None = None, timeout: int = 90, check: bool = True):
    cmd = ["git", "-C", str(repo)]
    b64 = ""
    if token:
        # 仅对本次命令临时附加认证头，不把 token 写进 remote URL 或 .git/config
        b64 = base64.b64encode(f"x-access-token:{token}".encode()).decode()
        cmd += ["-c", f"http.extraheader=AUTHORIZATION: basic {b64}"]
    cmd += list(args)
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", LC_ALL="C")
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env)
    except FileNotFoundError as exc:
        raise PublishError("系统未安装 git（sudo apt install -y git）") from exc
    except subprocess.TimeoutExpired as exc:
        raise PublishError(f"git {args[0]} 超时 ({timeout}s)") from exc
    if check and proc.returncode != 0:
        msg = (proc.stderr.strip() or proc.stdout.strip() or f"exit {proc.returncode}")
        for secret in filter(None, (token, b64)):
            msg = msg.replace(secret, "***")
        raise PublishError(f"git {args[0]} 失败: {msg}")
    return proc


def resolve_publish_dirs(cfg: dict) -> tuple[Path, Path]:
    """返回 (仓库根目录, 站点目录)。site_subdir 为空表示页面放在仓库根目录。"""
    raw = str(cfg.get("repo_dir") or "").strip()
    if not raw:
        raise PublishError("config.json 的 publish.repo_dir 未配置")
    repo = Path(os.path.expanduser(raw))
    if not (repo / ".git").exists():
        raise PublishError(f"{repo} 不是 git 仓库，请先 git clone 你的 Pages 仓库到该路径")
    sub = str(cfg.get("site_subdir") or "").strip().strip("/")
    return repo, (repo / sub if sub else repo)


def publish_report(
    payload: dict,
    cfg: dict,
    *,
    template_dir: Path,
    archive: bool = True,
    label: str = "",
) -> dict:
    """写入站点文件 → git add/commit → push。返回 {changed, pushed, commit, files}。"""
    repo, site_dir = resolve_publish_dirs(cfg)
    branch = str(cfg.get("branch") or "main")
    push = bool(cfg.get("push", True))
    token = os.environ.get(str(cfg.get("token_env") or "GITHUB_TOKEN")) or None

    if push:
        try:
            _git(repo, "pull", "--rebase", "--autostash", "origin", branch, token=token)
        except PublishError as exc:
            # 空仓库首次推送、网络抖动等：先继续本地提交，推送阶段再决定成败
            LOGGER.warning("发布前同步远端失败，继续本地提交: %s", exc)

    files = write_site_files(
        site_dir,
        payload,
        template_dir=template_dir,
        archive=archive,
        keep_archive_days=int(cfg.get("keep_archive_days", 120)),
    )

    _git(repo, "add", "-A", "--", str(site_dir))
    if _git(repo, "diff", "--cached", "--quiet", check=False).returncode == 0:
        return {"changed": False, "pushed": False, "commit": "", "files": files}

    day = str(payload.get("generated_at", ""))[:16].replace("T", " ")
    message = f"更新打分页面 {day}" + (f" ({label})" if label else "")
    ident = [
        "-c", f"user.name={cfg.get('commit_name') or 'monitor-bot'}",
        "-c", f"user.email={cfg.get('commit_email') or 'monitor-bot@users.noreply.github.com'}",
    ]
    _git(repo, *ident, "commit", "-m", message)
    commit = _git(repo, "rev-parse", "--short", "HEAD").stdout.strip()

    pushed = False
    if push:
        try:
            _git(repo, "push", "origin", f"HEAD:{branch}", token=token)
        except PublishError:
            # 远端有新提交（例如你在网页上改过 README）：rebase 后重试一次
            _git(repo, "pull", "--rebase", "--autostash", "origin", branch, token=token)
            _git(repo, "push", "origin", f"HEAD:{branch}", token=token)
        pushed = True
    return {"changed": True, "pushed": pushed, "commit": commit, "files": files}
