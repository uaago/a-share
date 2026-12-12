"""QQ 邮箱 SMTP 发送模块与《低β时代中国权益投资框架 V2.1》可审计打分报告邮件模板。"""

from __future__ import annotations

from dataclasses import dataclass
from email.header import Header
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import formataddr
import html
import os
from pathlib import Path
import smtplib

from .models import (
    DimensionScore,
    EtfFlowItem,
    FrameworkReport,
    IndexSnapshot,
    IndustryShareItem,
    MetricPoint,
    ParadigmCheckItem,
    ScorecardResult,
)
from .news import NewsItem

CATEGORY_LABELS = {
    "valuation": "① 校准估值锚与3Y滚动ERP",
    "crowding": "② 筹码出清度与高频拥挤代理",
    "national_team": "③ 样本宽基ETF份额追踪",
    "sentiment": "④ 市场情绪冰点与博傻代理",
    "liquidity": "⑤ 内外流动性与分母变量",
    "hk_switch": "⑥ 港股极值反手狙击开关",
    "earnings": "⑦ 盈利修正与宏观基本面景气",
}


@dataclass
class MailConfig:
    smtp_host: str
    smtp_port: int
    smtp_user: str
    smtp_auth_code: str
    mail_to: str
    from_name: str = "低β中国权益框架打分助手"


def load_env_file(env_path: Path) -> None:
    """加载 .env 文件到环境变量（不覆盖已显式设置的环境变量）。"""
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def load_mail_config(env_path: Path) -> MailConfig:
    load_env_file(env_path)
    return MailConfig(
        smtp_host=os.environ.get("SMTP_HOST", "smtp.qq.com"),
        smtp_port=int(os.environ.get("SMTP_PORT", "465")),
        smtp_user=os.environ.get("SMTP_USER", ""),
        smtp_auth_code=os.environ.get("SMTP_AUTH_CODE", ""),
        mail_to=os.environ.get("MAIL_TO", os.environ.get("SMTP_USER", "")),
        from_name=os.environ.get("MAIL_FROM_NAME", "低β中国权益框架打分助手"),
    )


def send_email(cfg: MailConfig, subject: str, html_body: str, text_body: str) -> None:
    if not cfg.smtp_auth_code or "请在这里填入" in cfg.smtp_auth_code:
        raise ValueError("缺少 QQ 邮箱授权码：请在 .env 中配置 SMTP_AUTH_CODE")

    msg = MIMEMultipart("alternative")
    msg["From"] = formataddr((str(Header(cfg.from_name, "utf-8")), cfg.smtp_user))
    msg["To"] = cfg.mail_to
    msg["Subject"] = str(Header(subject, "utf-8"))

    msg.attach(MIMEText(text_body, "plain", "utf-8"))
    msg.attach(MIMEText(html_body, "html", "utf-8"))

    with smtplib.SMTP_SSL(cfg.smtp_host, cfg.smtp_port, timeout=25) as server:
        server.login(cfg.smtp_user, cfg.smtp_auth_code)
        server.sendmail(cfg.smtp_user, [cfg.mail_to], msg.as_string())


def _light_badge(light: str) -> str:
    styles = {
        "green": ("#dcfce7", "#166534", "绿灯"),
        "yellow": ("#fef3c7", "#92400e", "黄灯"),
        "red": ("#fee2e2", "#991b1b", "红灯"),
        "neutral": ("#f1f5f9", "#475569", "缺测"),
    }
    bg, fg, txt = styles.get(light, styles["neutral"])
    return (
        f"<span style='display:inline-block;background:{bg};color:{fg};"
        f"padding:2px 7px;border-radius:10px;font-size:11px;font-weight:bold;'>{txt}</span>"
    )


def _pct_color(val: float) -> str:
    if val > 0:
        return "#c62828"
    if val < 0:
        return "#15803d"
    return "#475569"


def _render_dim_sources(dim: DimensionScore, metrics: dict[str, MetricPoint]) -> str:
    seen: set[str] = set()
    links: list[str] = []
    for mid in dim.metric_ids:
        pt = metrics.get(mid)
        if not pt or not pt.evidence.source_url:
            continue
        key = (pt.evidence.source_name, pt.evidence.source_url)
        sig = f"{key[0]}|{key[1]}"
        if sig in seen:
            continue
        seen.add(sig)
        short_name = pt.evidence.source_name.split(" (")[0].split(" / ")[0]
        as_of = f"({pt.evidence.as_of})" if pt.evidence.as_of else ""
        links.append(
            f"<a href='{html.escape(pt.evidence.source_url)}' "
            f"style='color:#2563eb;text-decoration:none;'>{html.escape(short_name)}{html.escape(as_of)}</a>"
        )
    return " · ".join(links[:3]) if links else "<span style='color:#94a3b8;'>详见底部审计表</span>"


def _render_scorecard(card: ScorecardResult, metrics: dict[str, MetricPoint]) -> str:
    rows = []
    for dim in card.dimensions:
        src_html = _render_dim_sources(dim, metrics)
        miss_html = (
            f"<div style='color:#b91c1c;font-size:11px;margin-top:2px;'>缺失项: {', '.join(dim.missing_metrics)}</div>"
            if dim.missing_metrics
            else ""
        )
        rows.append(
            "<tr>"
            f"<td style='padding:8px;border-bottom:1px solid #e2e8f0;font-weight:bold;white-space:nowrap;'>{html.escape(dim.name)}</td>"
            f"<td style='padding:8px;border-bottom:1px solid #e2e8f0;text-align:center;white-space:nowrap;'>"
            f"<b>{dim.score:.1f} / {dim.max_score:.0f}</b><br/>{_light_badge(dim.light)}</td>"
            f"<td style='padding:8px;border-bottom:1px solid #e2e8f0;line-height:1.45;'>"
            f"<div style='color:#0f172a;'>{html.escape(dim.summary)}</div>"
            f"<div style='color:#64748b;font-size:11.5px;margin-top:3px;'>判定门槛：{html.escape(dim.rule_basis)}</div>"
            f"<div style='font-size:11.5px;margin-top:3px;'>核验源头：{src_html}</div>"
            f"{miss_html}</td>"
            "</tr>"
        )

    res_banner = ""
    if card.resonance_detail:
        bg = "#fef2f2" if card.resonance_triggered else "#fffbeb"
        border = "#dc2626" if card.resonance_triggered else "#d97706"
        fg = "#991b1b" if card.resonance_triggered else "#92400e"
        res_banner = (
            f"<div style='margin:8px 0;padding:8px 12px;background:{bg};"
            f"border-left:4px solid {border};color:{fg};font-size:12.5px;font-weight:bold;'>"
            f"⚡ {html.escape(card.resonance_detail)}</div>"
        )

    return (
        f"<div style='margin-top:18px;'>"
        f"<div style='display:flex;justify-content:space-between;align-items:center;"
        f"background:#f8fafc;border:1px solid #e2e8f0;border-bottom:none;padding:10px 12px;'>"
        f"<span style='font-size:15px;font-weight:bold;color:#0f172a;'>{html.escape(card.title)}</span>"
        f"<span style='font-size:14px;font-weight:bold;color:{card.signal_color};'>"
        f"{card.total_score:.1f} / {card.max_score:.0f} · {html.escape(card.signal_label)}</span>"
        f"</div>"
        f"{res_banner}"
        f"<table style='border-collapse:collapse;width:100%;font-size:12.5px;border:1px solid #e2e8f0;'>"
        f"<thead><tr style='background:#f1f5f9;text-align:left;'>"
        f"<th style='padding:7px 8px;width:22%;'>维度</th>"
        f"<th style='padding:7px 8px;width:14%;text-align:center;'>得分/灯号</th>"
        f"<th style='padding:7px 8px;'>实时高频代理读数 · 门槛 · 核验源头</th>"
        f"</tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table></div>"
    )


def _render_etf_table(etfs: list[EtfFlowItem]) -> str:
    if not etfs:
        return "<p style='color:#64748b;font-size:12.5px;'>暂未获取到核心宽基 ETF 份额数据。</p>"
    rows = []
    for e in etfs:
        def _fmt_flow(v: float | None) -> str:
            if v is None:
                return "<span style='color:#94a3b8;'>累计中</span>"
            c = "#15803d" if v > 0 else ("#b91c1c" if v < 0 else "#475569")
            return f"<span style='color:{c};font-weight:bold;'>{v:+.1f}亿</span>"

        spike_str = f"{e.vol_spike_ratio:.2f}x" if e.vol_spike_ratio is not None else "-"
        rows.append(
            "<tr>"
            f"<td style='padding:6px 8px;border-bottom:1px solid #eee;'><b>{html.escape(e.code)}</b> {html.escape(e.name)}</td>"
            f"<td style='padding:6px 8px;border-bottom:1px solid #eee;'>{e.latest_shares_wan/10000:.2f}亿份<br/><span style='color:#64748b;font-size:11px;'>{html.escape(e.latest_date)}</span></td>"
            f"<td style='padding:6px 8px;border-bottom:1px solid #eee;text-align:right;'>{_fmt_flow(e.flow_2w_yi)}</td>"
            f"<td style='padding:6px 8px;border-bottom:1px solid #eee;text-align:right;'>{_fmt_flow(e.flow_4w_yi)}</td>"
            f"<td style='padding:6px 8px;border-bottom:1px solid #eee;text-align:right;'>{_fmt_flow(e.flow_6w_yi)}</td>"
            f"<td style='padding:6px 8px;border-bottom:1px solid #eee;text-align:center;'>{spike_str}</td>"
            f"<td style='padding:6px 8px;border-bottom:1px solid #eee;font-size:11.5px;'>"
            f"<a href='{html.escape(e.source_url)}' style='color:#2563eb;text-decoration:none;'>[{html.escape(e.exchange)}官网核验]</a> "
            f"<span style='color:#64748b;'>{html.escape(e.basis_note)}</span></td>"
            "</tr>"
        )
    return (
        "<table style='border-collapse:collapse;width:100%;font-size:12px;border:1px solid #e2e8f0;'>"
        "<thead><tr style='background:#f1f5f9;text-align:left;'>"
        "<th style='padding:6px 8px;'>核心旗舰 ETF</th>"
        "<th style='padding:6px 8px;'>最新份额</th>"
        "<th style='padding:6px 8px;text-align:right;'>近2周净申赎</th>"
        "<th style='padding:6px 8px;text-align:right;'>近4周净申赎</th>"
        "<th style='padding:6px 8px;text-align:right;'>近6周净申赎</th>"
        "<th style='padding:6px 8px;text-align:center;'>5日/20日量比</th>"
        "<th style='padding:6px 8px;'>数据源与口径</th>"
        "</tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table>"
    )


def _render_industries_table(inds: list[IndustryShareItem]) -> str:
    if not inds:
        return "<p style='color:#64748b;font-size:12.5px;'>暂未获取到申万一级行业成交数据。</p>"
    rows = []
    for ind in inds[:8]:
        tag = "<span style='background:#ede9fe;color:#5b21b6;padding:1px 5px;border-radius:4px;font-size:10.5px;'>TMT</span>" if ind.is_tmt else ""
        s5 = f"{ind.share_5d_pct:.2f}%" if ind.share_5d_pct is not None else "-"
        b250 = f"{ind.bias_ma250_pct:+.1f}%" if ind.bias_ma250_pct is not None else "-"
        highlight = "background:#fef2f2;" if (ind.share_5d_pct or ind.share_1d_pct) > 18.0 else ""
        rows.append(
            f"<tr style='{highlight}'>"
            f"<td style='padding:6px 8px;border-bottom:1px solid #eee;'><b>{html.escape(ind.name)}</b> {tag}</td>"
            f"<td style='padding:6px 8px;border-bottom:1px solid #eee;text-align:right;'>{ind.turnover_1d_yi:,.1f}亿</td>"
            f"<td style='padding:6px 8px;border-bottom:1px solid #eee;text-align:right;'>{ind.share_1d_pct:.2f}%</td>"
            f"<td style='padding:6px 8px;border-bottom:1px solid #eee;text-align:right;font-weight:bold;'>{s5}</td>"
            f"<td style='padding:6px 8px;border-bottom:1px solid #eee;text-align:right;'>{b250}</td>"
            f"<td style='padding:6px 8px;border-bottom:1px solid #eee;text-align:right;color:{_pct_color(ind.change_pct)};'>{ind.change_pct:+.2f}%</td>"
            f"<td style='padding:6px 8px;border-bottom:1px solid #eee;'><a href='{html.escape(ind.source_url)}' style='color:#2563eb;text-decoration:none;'>[东财板块]</a></td>"
            "</tr>"
        )
    return (
        "<table style='border-collapse:collapse;width:100%;font-size:12px;border:1px solid #e2e8f0;'>"
        "<thead><tr style='background:#f1f5f9;text-align:left;'>"
        "<th style='padding:6px 8px;'>申万一级行业 (Top 8)</th>"
        "<th style='padding:6px 8px;text-align:right;'>当日成交额</th>"
        "<th style='padding:6px 8px;text-align:right;'>当日占比</th>"
        "<th style='padding:6px 8px;text-align:right;'>近5日占比</th>"
        "<th style='padding:6px 8px;text-align:right;'>MA250乖离</th>"
        "<th style='padding:6px 8px;text-align:right;'>涨跌幅</th>"
        "<th style='padding:6px 8px;'>核验</th>"
        "</tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table>"
    )


def _render_indices_table(indices: list[IndexSnapshot]) -> str:
    if not indices:
        return "<p style='color:#64748b;font-size:12.5px;'>暂未获取到指数行情。</p>"
    rows = []
    for idx in indices:
        ma_str = " / ".join(f"{v:.1f}" if v is not None else "-" for v in (idx.ma5, idx.ma20, idx.ma60))
        rows.append(
            "<tr>"
            f"<td style='padding:6px 8px;border-bottom:1px solid #eee;color:#64748b;'>{html.escape(idx.group)}</td>"
            f"<td style='padding:6px 8px;border-bottom:1px solid #eee;'><b><a href='{html.escape(idx.source_url)}' style='color:#0f172a;text-decoration:none;'>{html.escape(idx.name)}</a></b> <span style='color:#94a3b8;font-size:11px;'>{html.escape(idx.code)}</span></td>"
            f"<td style='padding:6px 8px;border-bottom:1px solid #eee;text-align:right;'>{idx.price:.2f}</td>"
            f"<td style='padding:6px 8px;border-bottom:1px solid #eee;text-align:right;color:{_pct_color(idx.change_pct)};font-weight:bold;'>{idx.change_pct:+.2f}%</td>"
            f"<td style='padding:6px 8px;border-bottom:1px solid #eee;font-size:11.5px;'>{ma_str}</td>"
            f"<td style='padding:6px 8px;border-bottom:1px solid #eee;font-size:11.5px;'>{html.escape(idx.trend_note)}</td>"
            "</tr>"
        )
    return (
        "<table style='border-collapse:collapse;width:100%;font-size:12px;border:1px solid #e2e8f0;'>"
        "<thead><tr style='background:#f1f5f9;text-align:left;'>"
        "<th style='padding:6px 8px;'>层级</th>"
        "<th style='padding:6px 8px;'>基准标的</th>"
        "<th style='padding:6px 8px;text-align:right;'>最新点位</th>"
        "<th style='padding:6px 8px;text-align:right;'>涨跌幅</th>"
        "<th style='padding:6px 8px;'>MA5 / MA20 / MA60</th>"
        "<th style='padding:6px 8px;'>均线与MA250乖离状态</th>"
        "</tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table>"
    )


def _render_paradigm_table(checks: list[ParadigmCheckItem]) -> str:
    rows = []
    for c in checks:
        if c.passed is True:
            badge = "<span style='background:#dcfce7;color:#166534;padding:1px 6px;border-radius:4px;font-size:11px;'>达标</span>"
        elif c.passed is False:
            badge = "<span style='background:#fee2e2;color:#991b1b;padding:1px 6px;border-radius:4px;font-size:11px;'>未达标</span>"
        else:
            badge = "<span style='background:#f1f5f9;color:#475569;padding:1px 6px;border-radius:4px;font-size:11px;'>待复核</span>"
        rows.append(
            "<tr>"
            f"<td style='padding:6px 8px;border-bottom:1px solid #eee;font-weight:bold;'>{html.escape(c.name)}</td>"
            f"<td style='padding:6px 8px;border-bottom:1px solid #eee;'>{html.escape(c.current_reading)} <span style='color:#64748b;font-size:11px;'>({html.escape(c.as_of)})</span></td>"
            f"<td style='padding:6px 8px;border-bottom:1px solid #eee;text-align:center;'>{badge}</td>"
            f"<td style='padding:6px 8px;border-bottom:1px solid #eee;font-size:11.5px;color:#475569;'>{html.escape(c.threshold_rule)} "
            f"<a href='{html.escape(c.source_url)}' style='color:#2563eb;text-decoration:none;'>[源]</a></td>"
            "</tr>"
        )
    return (
        "<table style='border-collapse:collapse;width:100%;font-size:12px;border:1px solid #e2e8f0;'>"
        "<thead><tr style='background:#f1f5f9;text-align:left;'>"
        "<th style='padding:6px 8px;'>范式温度计</th>"
        "<th style='padding:6px 8px;'>最新读数</th>"
        "<th style='padding:6px 8px;text-align:center;'>状态</th>"
        "<th style='padding:6px 8px;'>切换铁律（需连续两季≥3/4达标）</th>"
        "</tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table>"
    )


def _render_news_list(items: list[NewsItem], empty_hint: str) -> str:
    if not items:
        return f"<p style='color:#64748b;font-size:12px;'>{html.escape(empty_hint)}</p>"
    blocks = []
    for it in items:
        ts = it.published_at.strftime("%m-%d %H:%M")
        link_html = (
            f" <a href='{html.escape(it.link)}' style='color:#2563eb;text-decoration:none;'>[原文源头]</a>"
            if it.link
            else ""
        )
        summary_html = (
            f"<div style='color:#475569;font-size:12px;margin-top:3px;line-height:1.45;'>{html.escape(it.summary)}</div>"
            if it.summary and it.summary != it.title
            else ""
        )
        blocks.append(
            "<div style='padding:7px 10px;margin-bottom:7px;border-left:3px solid #2563eb;background:#f8fafc;'>"
            f"<div style='font-size:13px;font-weight:bold;color:#0f172a;'>{html.escape(it.title)}{link_html}</div>"
            f"<div style='font-size:11px;color:#64748b;margin-top:2px;'>{ts} · 来源：{html.escape(it.source)}</div>"
            f"{summary_html}</div>"
        )
    return "".join(blocks)


def _render_full_provenance_audit_table(metrics: dict[str, MetricPoint]) -> str:
    """全量数据可验证信息源头审计总表（每个指标附权威源、网页链接、API原始源、口径与原始值）。"""
    ordered_cats = ("valuation", "crowding", "national_team", "sentiment", "liquidity", "hk_switch", "earnings")
    rows = []
    for cat in ordered_cats:
        cat_points = [pt for pt in metrics.values() if pt.category == cat]
        if not cat_points:
            continue
        rows.append(
            f"<tr style='background:#e2e8f0;'><td colspan='4' style='padding:6px 8px;font-weight:bold;color:#0f172a;'>"
            f"{html.escape(CATEGORY_LABELS.get(cat, cat))}</td></tr>"
        )
        for pt in cat_points:
            ev = pt.evidence
            status_tag = (
                "<span style='color:#15803d;font-weight:bold;'>LIVE</span>"
                if pt.status == "live"
                else (
                    "<span style='color:#d97706;font-weight:bold;'>FALLBACK</span>"
                    if pt.status == "fallback"
                    else "<span style='color:#b91c1c;font-weight:bold;'>N/A</span>"
                )
            )
            links_parts = []
            if ev.source_url:
                links_parts.append(
                    f"<a href='{html.escape(ev.source_url)}' style='color:#2563eb;text-decoration:none;'>[网页核验]</a>"
                )
            if ev.api_url:
                links_parts.append(
                    f"<a href='{html.escape(ev.api_url)}' style='color:#0f766e;text-decoration:none;'>[API原始接口]</a>"
                )
            links_html = " ".join(links_parts)
            rows.append(
                "<tr>"
                f"<td style='padding:6px 8px;border-bottom:1px solid #e2e8f0;'><b>{html.escape(pt.name)}</b><br/>"
                f"<span style='color:#64748b;font-size:10.5px;'>ID: {html.escape(pt.metric_id)}</span></td>"
                f"<td style='padding:6px 8px;border-bottom:1px solid #e2e8f0;white-space:nowrap;'>"
                f"<b>{html.escape(pt.formatted_value)}</b><br/>{status_tag} · {html.escape(ev.as_of or '-')}</td>"
                f"<td style='padding:6px 8px;border-bottom:1px solid #e2e8f0;font-size:11.5px;'>"
                f"{html.escape(ev.source_name)}<br/>{links_html}</td>"
                f"<td style='padding:6px 8px;border-bottom:1px solid #e2e8f0;font-size:11px;color:#475569;line-height:1.4;'>"
                f"<div><b>口径：</b>{html.escape(ev.formula)}</div>"
                f"<div><b>原始读数：</b>{html.escape(ev.raw_excerpt)}</div>"
                f"<div style='color:#94a3b8;'>采集时间：{html.escape(ev.fetched_at)}</div></td>"
                "</tr>"
            )
    return (
        "<table style='border-collapse:collapse;width:100%;font-size:11.5px;border:1px solid #cbd5e1;'>"
        "<thead><tr style='background:#f1f5f9;text-align:left;'>"
        "<th style='padding:7px 8px;width:21%;'>指标名称</th>"
        "<th style='padding:7px 8px;width:15%;'>当前值 / 日期</th>"
        "<th style='padding:7px 8px;width:24%;'>具体可验证信息源头</th>"
        "<th style='padding:7px 8px;width:40%;'>计算公式与原始数据摘录</th>"
        "</tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table>"
    )


def build_framework_email(
    report: FrameworkReport,
    score_history: list[tuple[str, float, float, str]] | None = None,
    site_url: str = "",
) -> tuple[str, str, str]:
    """构建完整的 HTML + 纯文本可审计打分邮件。"""
    ts_str = report.generated_at.strftime("%Y-%m-%d %H:%M")
    date_str = report.generated_at.strftime("%Y-%m-%d")
    b = report.bottom_card
    t = report.top_card
    p = report.position_plan
    hk = report.hk_sniper

    subject = (
        f"【低β框架打分】{p.regime_name} | 抄底 {b.total_score:.1f}/12 · 逃顶 {t.total_score:.1f}/12 "
        f"| {date_str} ({report.trigger_label})"
    )

    # 历史打分对比条（若有本地归档）
    hist_html = ""
    if score_history:
        chips = " → ".join(
            f"{d}: 抄底{bs:.1f}/逃顶{ts:.1f}" for d, bs, ts, _ in reversed(score_history[:6])
        )
        hist_html = (
            f"<div style='margin-top:8px;font-size:11.5px;color:#475569;'>"
            f"<b>近期打分轨迹：</b>{html.escape(chips)}</div>"
        )

    disc_items = "".join(f"<li style='margin:3px 0;'>{html.escape(x)}</li>" for x in p.action_discipline)
    warn_html = ""
    if report.warnings:
        w_lis = "".join(f"<li>{html.escape(w)}</li>" for w in report.warnings[:8])
        warn_html = (
            "<div style='margin-top:14px;padding:8px 12px;background:#fff7ed;border:1px solid #fed7aa;font-size:11.5px;color:#9a3412;'>"
            f"<b>数据采集降级/告警提示（已保守处理，未伪造任何数值）：</b><ul style='margin:4px 0 0 18px;padding:0;'>{w_lis}</ul></div>"
        )

    html_body = (
        "<div style='font-family:Microsoft YaHei,PingFang SC,Arial,sans-serif;max-width:880px;margin:auto;color:#0f172a;line-height:1.5;'>"
        # Header Banner
        f"<div style='background:#0f172a;color:#ffffff;padding:16px 20px;border-radius:8px 8px 0 0;'>"
        f"<div style='font-size:12px;color:#94a3b8;'>低β时代中国权益投资交易框架 V2.1 · 自动化高频量化评分与源头审计系统</div>"
        f"<h2 style='margin:6px 0 4px 0;font-size:20px;color:#ffffff;'>{html.escape(p.regime_name)} "
        f"<span style='background:{p.regime_color};color:#fff;font-size:12px;padding:3px 9px;border-radius:12px;vertical-align:middle;'>{html.escape(p.regime_badge)}</span></h2>"
        + (
            f"<div style='margin-top:6px;font-size:12px;'><a href='{html.escape(site_url)}' style='color:#7dd3fc;'>在线可视化版（含历史轨迹与全量溯源）</a></div>"
            if site_url
            else ""
        )
        + f"<div style='font-size:12px;color:#cbd5e1;'>触发任务：{html.escape(report.trigger_label)} · 生成时间：{ts_str} (北京时间) · 定时推送：每周一 / 周四 / 周日</div>"
        f"</div>"
        # Summary KPI Cards
        "<div style='border:1px solid #cbd5e1;border-top:none;padding:14px 18px;background:#f8fafc;'>"
        "<table style='width:100%;border-collapse:collapse;'><tr>"
        f"<td style='width:33%;padding:10px;background:#ffffff;border:1px solid #e2e8f0;border-top:4px solid {b.signal_color};'>"
        f"<div style='font-size:12px;color:#64748b;'>抄底综合评分 (≥8.5 机会复核)</div>"
        f"<div style='font-size:24px;font-weight:bold;color:{b.signal_color};margin:4px 0;'>{b.total_score:.1f} <span style='font-size:13px;color:#64748b;'>/ 12</span></div>"
        f"<div style='font-size:12px;color:#334155;'>{html.escape(b.signal_label)}</div></td>"
        f"<td style='width:33%;padding:10px;background:#ffffff;border:1px solid #e2e8f0;border-top:4px solid {t.signal_color};'>"
        f"<div style='font-size:12px;color:#64748b;'>逃顶综合评分 (≥6.5 预警 / ≥8.5 高风险)</div>"
        f"<div style='font-size:24px;font-weight:bold;color:{t.signal_color};margin:4px 0;'>{t.total_score:.1f} <span style='font-size:13px;color:#64748b;'>/ 12</span></div>"
        f"<div style='font-size:12px;color:#334155;'>{html.escape(t.signal_label)}</div></td>"
        f"<td style='width:34%;padding:10px;background:#ffffff;border:1px solid #e2e8f0;border-top:4px solid {p.regime_color};'>"
        f"<div style='font-size:12px;color:#64748b;'>情景中资总权益仓位 (红利+波段)</div>"
        f"<div style='font-size:22px;font-weight:bold;color:{p.regime_color};margin:4px 0;'>{html.escape(p.total_china_equity)}</div>"
        f"<div style='font-size:11.5px;color:#334155;'>红利底仓 {html.escape(p.layer2_dividend)} · 波段仓 {html.escape(p.layer3_valuation_swing)}</div></td>"
        "</tr></table>"
        f"<div style='margin-top:10px;font-size:12.5px;color:#334155;'><b>判定依据：</b>{html.escape(p.trigger_reason)}</div>"
        f"{hist_html}"
        "</div>"
        # Section 0: Four-layer position blueprint
        "<h3 style='margin:18px 0 8px 0;font-size:15px;border-left:4px solid #0f172a;padding-left:8px;'>一、四层“哑铃 + 赔率”动态仓位蓝图</h3>"
        "<table style='border-collapse:collapse;width:100%;font-size:12.5px;border:1px solid #e2e8f0;'>"
        "<thead><tr style='background:#f1f5f9;text-align:left;'>"
        "<th style='padding:7px 8px;'>资产层级</th><th style='padding:7px 8px;'>当前目标权重</th><th style='padding:7px 8px;'>首选低费率工具</th>"
        "</tr></thead><tbody>"
        f"<tr><td style='padding:7px 8px;border-bottom:1px solid #eee;'><b>第一层：安全垫与待命子弹</b></td><td style='padding:7px 8px;border-bottom:1px solid #eee;font-weight:bold;'>{html.escape(p.layer1_safe_bond)}</td><td style='padding:7px 8px;border-bottom:1px solid #eee;'>中短久期利率债/政金债ETF、同业存单、货基（长债≤债仓20%）</td></tr>"
        f"<tr><td style='padding:7px 8px;border-bottom:1px solid #eee;'><b>第二层：高FCF红利压舱石</b></td><td style='padding:7px 8px;border-bottom:1px solid #eee;font-weight:bold;'>{html.escape(p.layer2_dividend)}</td><td style='padding:7px 8px;border-bottom:1px solid #eee;'>A股/港股通红利低波、银行/保险高股息、央国企高FCF指数</td></tr>"
        f"<tr><td style='padding:7px 8px;border-bottom:1px solid #eee;'><b>第三层：中资股估值赔率波段仓</b></td><td style='padding:7px 8px;border-bottom:1px solid #eee;font-weight:bold;color:{p.regime_color};'>{html.escape(p.layer3_valuation_swing)}</td><td style='padding:7px 8px;border-bottom:1px solid #eee;'>主攻沪深300 / 中证A500 ETF；绝不追高拥挤单票与微盘</td></tr>"
        f"<tr><td style='padding:7px 8px;'><b>第四层：全球分散与抗通胀卫星</b></td><td style='padding:7px 8px;font-weight:bold;'>{html.escape(p.layer4_global_satellite)}</td><td style='padding:7px 8px;'>低溢价(≤2%)标普500/发达市场场外定投 + 黄金ETF(≤5%)</td></tr>"
        "</tbody></table>"
        f"<ul style='margin:8px 0 0 18px;padding:0;font-size:12px;color:#334155;'>{disc_items}</ul>"
        # Section 1 & 2: Dual Scorecards
        "<h3 style='margin:20px 0 6px 0;font-size:15px;border-left:4px solid #16a34a;padding-left:8px;'>二、双面量化评分卡（混合频率代理）</h3>"
        + _render_scorecard(b, report.metrics)
        + _render_scorecard(t, report.metrics)
        # Section 3: High-frequency proxy details
        + "<h3 style='margin:20px 0 8px 0;font-size:15px;border-left:4px solid #2563eb;padding-left:8px;'>三、高频代理明细（样本 ETF / 申万行业拥挤 / 港股狙击开关）</h3>"
        + "<div style='font-size:13px;font-weight:bold;margin:8px 0 5px 0;'>3.1 样本 6 只宽基 ETF 份额与净申赎监测（上交所/深交所官方源）</div>"
        + _render_etf_table(report.etf_flows)
        + "<div style='font-size:13px;font-weight:bold;margin:14px 0 5px 0;'>3.2 申万一级 31 行业成交拥挤度排名 Top 8（单行业>18% 或 TMT>40% 亮红灯）</div>"
        + _render_industries_table(report.top_industries)
        + "<div style='margin-top:14px;padding:10px 12px;background:#f8fafc;border:1px solid #cbd5e1;border-left:4px solid "
        + ("#16a34a" if hk.triggered else "#64748b")
        + ";'>"
        + f"<div style='font-size:13px;font-weight:bold;'>3.3 港股极值反手狙击开关：{html.escape(hk.status_label)}</div>"
        + f"<div style='font-size:12px;color:#334155;margin-top:4px;'>{html.escape(hk.summary)}</div>"
        + "</div>"
        # Section 4: Benchmark Indices
        + "<h3 style='margin:20px 0 8px 0;font-size:15px;border-left:4px solid #0284c7;padding-left:8px;'>四、核心宽基与四层资产均线监控（含 MA250 乖离率）</h3>"
        + _render_indices_table(report.indices)
        # Section 5: Paradigm Checks
        + "<h3 style='margin:20px 0 8px 0;font-size:15px;border-left:4px solid #7c3aed;padding-left:8px;'>五、四大范式切换温度计（季末复核辅助追踪）</h3>"
        + _render_paradigm_table(report.paradigm_checks)
        # Section 6: Policy & Institution News
        + "<h3 style='margin:20px 0 8px 0;font-size:15px;border-left:4px solid #ea580c;padding-left:8px;'>六、定性佐证：海外投行（高盛/大摩等）与国内政策源头快讯</h3>"
        + "<div style='font-size:12.5px;font-weight:bold;margin:6px 0;'>🏦 海外机构观点</div>"
        + _render_news_list(report.institution_news, "近周期暂无匹配的新增海外投行中国股市观点。")
        + "<div style='font-size:12.5px;font-weight:bold;margin:10px 0 6px 0;'>📜 国内宏观与资本市场政策</div>"
        + _render_news_list(report.policy_news, "近周期暂无匹配的新增国内核心政策要闻。")
        # Section 7: Full Verifiable Source Audit Table
        + "<h3 style='margin:22px 0 8px 0;font-size:15px;border-left:4px solid #0f766e;padding-left:8px;'>七、全量指标可验证信息源头审计总表（一键直达原始核验页与 API）</h3>"
        + "<p style='font-size:11.5px;color:#475569;margin:0 0 8px 0;'>以下列出本报告每一项量化数据的权威出处、所属交易日/报告期、浏览器核验页链接、程序请求 API 链接与计算公式，方便您逐项交叉核验。</p>"
        + _render_full_provenance_audit_table(report.metrics)
        + warn_html
        + "<div style='margin-top:18px;padding-top:10px;border-top:1px solid #e2e8f0;font-size:11px;color:#94a3b8;'>"
        "免责声明：本邮件由低β时代中国权益投资框架自动化程序基于公开官方/市场数据生成，仅作为个人纪律化复盘参考，不构成投资建议。</div>"
        + "</div>"
    )

    # ── 纯文本版本（同样保留完整打分 + 每个数据的具体源头 URL） ────────────
    lines = [
        subject,
        f"生成时间：{ts_str} (北京时间) | 触发任务：{report.trigger_label}",
    ]
    if site_url:
        lines.append(f"在线可视化版：{site_url}")
    lines += [
        "",
        "=== 综合结论与四层动态仓位 ===",
        f"当前区间：{p.regime_name} ({p.regime_badge})",
        f"判定依据：{p.trigger_reason}",
        f"抄底总分：{b.total_score:.1f} / 12 ({b.signal_label})",
        f"逃顶总分：{t.total_score:.1f} / 12 ({t.signal_label})",
        f"情景示例：中资总权益 {p.total_china_equity} [红利底仓 {p.layer2_dividend} + 波段仓 {p.layer3_valuation_swing}] | 安全垫短债 {p.layer1_safe_bond} | 全球卫星 {p.layer4_global_satellite}",
        "",
        "=== 抄底综合评分卡 (满分 12 分) ===",
    ]
    for d in b.dimensions:
        lines.append(f"- {d.name}: {d.score:.1f}/{d.max_score:.0f} [{d.light}] | {d.summary}")
    lines.append("")
    lines.append("=== 逃顶综合评分卡 (满分 12 分) ===")
    if t.resonance_detail:
        lines.append(f"! 共振提示: {t.resonance_detail}")
    for d in t.dimensions:
        lines.append(f"- {d.name}: {d.score:.1f}/{d.max_score:.0f} [{d.light}] | {d.summary}")
    lines.append("")
    lines.append("=== 港股极值反手狙击开关 ===")
    lines.append(f"{hk.status_label} | {hk.summary}")
    lines.append("")
    lines.append("=== 样本宽基 ETF 份额与净申赎 ===")
    for e in report.etf_flows:
        f2 = f"{e.flow_2w_yi:+.1f}亿" if e.flow_2w_yi is not None else "N/A"
        f4 = f"{e.flow_4w_yi:+.1f}亿" if e.flow_4w_yi is not None else "N/A"
        f6 = f"{e.flow_6w_yi:+.1f}亿" if e.flow_6w_yi is not None else "N/A"
        lines.append(f"- {e.code} {e.name}: 份额 {e.latest_shares_wan/10000:.2f}亿份 ({e.latest_date}) | 2W:{f2} 4W:{f4} 6W:{f6} | 源: {e.source_url}")
    lines.append("")
    lines.append("=== 申万一级行业成交占比 Top 5 ===")
    for ind in report.top_industries[:5]:
        s5 = f"{ind.share_5d_pct:.2f}%" if ind.share_5d_pct is not None else "-"
        lines.append(f"- {ind.name}: 当日 {ind.turnover_1d_yi:.1f}亿 ({ind.share_1d_pct:.2f}%), 5日占比 {s5} | 源: {ind.source_url}")
    lines.append("")
    lines.append("=== 全量指标可验证信息源头清单 ===")
    for pt in report.metrics.values():
        ev = pt.evidence
        lines.append(
            f"* {pt.name}: {pt.formatted_value} [{pt.status}, 日期:{ev.as_of or '-'}]\n"
            f"  来源: {ev.source_name}\n"
            f"  核验网页: {ev.source_url}\n"
            f"  API源: {ev.api_url}\n"
            f"  口径/原始值: {ev.formula} | {ev.raw_excerpt}"
        )
    if report.institution_news or report.policy_news:
        lines.append("")
        lines.append("=== 精选政策与海外机构消息源 ===")
        for it in report.institution_news + report.policy_news:
            lines.append(f"- [{it.category}] {it.published_at:%m-%d %H:%M} [{it.source}] {it.title} ({it.link})")

    return subject, html_body, "\n".join(lines)
