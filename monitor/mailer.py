"""QQ 邮箱 SMTP 发送模块与《低β时代个人“无KPI·买低卖高”中国权益框架 V3.0》可审计报告模板。"""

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
    DividendAssetScore,
    EtfFlowItem,
    FrameworkReport,
    IndexSnapshot,
    IndustryShareItem,
    MetricPoint,
    OffensiveAssetScore,
    ParadigmCheckItem,
    ScorecardResult,
)
from .news import NewsItem

CATEGORY_LABELS = {
    "fundamentals": "★ 上市公司真实财报与现金流质量 (防白条·抗博傻)",
    "dividend_core": "★ 红利压舱石核心股息率 (红利低波100 / 南方标普红利50)",
    "offensive_val": "★ 进攻资产历史估值分位 (中证A500 主攻及全进攻资产)",
    "valuation": "① 全市场校准估值锚与 3Y 滚动 ERP",
    "crowding": "② 筹码出清度与高频拥挤代理",
    "national_team": "③ 国家队稳市宽基 ETF 份额追踪",
    "sentiment": "④ 市场情绪冰点与博傻代理",
    "liquidity": "⑤ 宏观政策利率、信贷与内外流动性",
    "hk_switch": "⑥ 港股极值反手狙击开关",
    "earnings": "⑦ 企业盈利改善与名义 GDP 景气",
}


@dataclass
class MailConfig:
    smtp_host: str
    smtp_port: int
    smtp_user: str
    smtp_auth_code: str
    mail_to: str
    from_name: str = "低β中国权益框架V3打分助手"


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
        sig = f"{pt.evidence.source_name}|{pt.evidence.source_url}"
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


def _render_dividend_core_table(
    cards: list[DividendAssetScore],
    metrics: dict[str, MetricPoint],
) -> str:
    if not cards:
        return "<p style='color:#64748b;font-size:12.5px;'>暂未获取到红利双雄股息率数据。</p>"
    rows = []
    for c in cards:
        dy_str = f"{c.dividend_yield:.2f}%" if c.dividend_yield is not None else "N/A"
        sp_str = f"{c.spread_vs_cn10y:+.2f} pct" if c.spread_vs_cn10y is not None else "N/A"
        val_bits = []
        if c.pe is not None:
            val_bits.append(f"PE {c.pe:.2f}x")
        if c.pb is not None:
            val_bits.append(f"PB {c.pb:.2f}x")
        if c.pe_5y_pct is not None:
            val_bits.append(f"5Y PE分位 {c.pe_5y_pct:.0f}%")
        if c.bias_ma250_pct is not None:
            val_bits.append(f"MA250 {c.bias_ma250_pct:+.1f}%")
        val_txt = " · ".join(val_bits) if val_bits else "-"

        row_bg = "#f0fdf4" if c.light == "green" else ("#fef2f2" if c.light == "red" else "#fffbeb")
        rows.append(
            f"<tr style='background:{row_bg};'>"
            f"<td style='padding:8px;border-bottom:1px solid #e2e8f0;'><b>{html.escape(c.name)}</b><br/>"
            f"<span style='color:#64748b;font-size:11px;'>口径：{html.escape(c.dy_basis)}</span></td>"
            f"<td style='padding:8px;border-bottom:1px solid #e2e8f0;text-align:center;white-space:nowrap;'>"
            f"<span style='font-size:16px;font-weight:bold;color:#0f172a;'>{dy_str}</span><br/>"
            f"<span style='font-size:11px;color:#0f766e;'>利差 {sp_str}</span></td>"
            f"<td style='padding:8px;border-bottom:1px solid #e2e8f0;text-align:center;white-space:nowrap;'>"
            f"<b>{c.score:.1f} / 10</b><br/>{_light_badge(c.light)}</td>"
            f"<td style='padding:8px;border-bottom:1px solid #e2e8f0;line-height:1.45;'>"
            f"<div><b>{html.escape(c.zone_label)}</b></div>"
            f"<div style='color:#334155;font-size:12px;margin-top:2px;'>{html.escape(c.suggested_action)}</div>"
            + (f"<div style='color:#0f766e;font-size:11px;margin-top:2px;'>现金流核验：{html.escape(c.cash_backing_note)}</div>" if c.cash_backing_note else "")
            + f"<div style='color:#64748b;font-size:11px;margin-top:2px;'>辅助估值：{html.escape(val_txt)} | 容量提示：{html.escape(c.capacity_warning)}</div>"
            f"</td></tr>"
        )

    # 横向对照行（中证红利 / 标普红利机会 / 红利低波）
    ref_parts = []
    for mid, label in (("csi_div_dy", "中证红利000922"), ("cspsadrp_dy", "标普红利参考"), ("csih30269_dy", "红利低波参考")):
        pt = metrics.get(mid)
        if pt and pt.available:
            ref_parts.append(f"{label} {pt.formatted_value}")
    ref_bar = (
        f"<div style='padding:6px 10px;background:#f8fafc;border:1px solid #e2e8f0;border-top:none;font-size:11.5px;color:#475569;'>"
        f"<b>红利横向对照：</b>{' · '.join(ref_parts)} | <b>股息铁律：</b>≥5.5%重仓布局 · 4.5%–5.5%舒适持有 · 3.8%–4.5%停买观察 · &lt;3.5%拥挤撤退</div>"
        if ref_parts
        else ""
    )

    return (
        "<table style='border-collapse:collapse;width:100%;font-size:12.5px;border:1px solid #e2e8f0;'>"
        "<thead><tr style='background:#f1f5f9;text-align:left;'>"
        "<th style='padding:7px 8px;width:24%;'>红利压舱石标的</th>"
        "<th style='padding:7px 8px;width:15%;text-align:center;'>实时股息 / 硬利差</th>"
        "<th style='padding:7px 8px;width:12%;text-align:center;'>性价比/灯号</th>"
        "<th style='padding:7px 8px;'>股息率驱动区间 · 操作纪律 · 容量防线</th>"
        "</tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table>{ref_bar}"
    )


def _render_offensive_matrix_table(cards: list[OffensiveAssetScore]) -> str:
    if not cards:
        return "<p style='color:#64748b;font-size:12.5px;'>暂未获取到进攻资产多维打分数据。</p>"
    rows = []
    for c in cards:
        is_a500 = c.code == "000510"
        name_badge = (
            "<span style='background:#dbeafe;color:#1d4ed8;padding:1px 5px;border-radius:4px;font-size:10.5px;font-weight:bold;'>核心主攻</span>"
            if is_a500
            else f"<span style='background:#f1f5f9;color:#475569;padding:1px 5px;border-radius:4px;font-size:10.5px;'>{html.escape(c.asset_tier)}</span>"
        )
        row_bg = "#fef2f2" if c.light == "red" else ("#f0fdf4" if c.light == "green" else "#ffffff")
        exit_color = "#b91c1c" if c.exit_pressure >= 7.5 else ("#d97706" if c.exit_pressure >= 5.0 else "#475569")
        roe_txt = f" · ROE {c.roe:.1f}%" if c.roe is not None else ""
        erp_txt = f" · ERP {c.erp:.2f}%" if c.erp is not None else ""
        rows.append(
            f"<tr style='background:{row_bg};'>"
            f"<td style='padding:7px 8px;border-bottom:1px solid #e2e8f0;white-space:nowrap;'>"
            f"<b>{html.escape(c.name)}</b> <span style='color:#94a3b8;font-size:11px;'>{html.escape(c.code)}</span><br/>{name_badge}</td>"
            f"<td style='padding:7px 8px;border-bottom:1px solid #e2e8f0;text-align:center;white-space:nowrap;'>"
            f"<b style='font-size:14px;'>{c.total_buy_score:.1f}</b><span style='color:#64748b;font-size:11px;'>/10</span><br/>"
            f"<span style='color:{exit_color};font-size:11px;font-weight:bold;'>撤退压 {c.exit_pressure:.1f}</span></td>"
            f"<td style='padding:7px 8px;border-bottom:1px solid #e2e8f0;font-size:11.5px;white-space:nowrap;'>"
            f"<b style='color:#0f766e;'>业绩 {c.earnings_score:.1f}/4.0</b> · 估值 {c.valuation_score:.1f}/2.5<br/>"
            f"流动 {c.macro_liquidity_score:.1f}/2.0 · 安全 {c.crowding_safety_score:.1f}/1.5</td>"
            f"<td style='padding:7px 8px;border-bottom:1px solid #e2e8f0;line-height:1.45;'>"
            f"<div>{_light_badge(c.light)} <b>{html.escape(c.stage_label)}</b>"
            + (f" <span style='color:#64748b;font-size:11px;'>[{html.escape(c.earnings_quality_tag)}]</span>" if c.earnings_quality_tag else "")
            + "</div>"
            f"<div style='color:#334155;font-size:11.5px;margin-top:2px;'>{html.escape(c.rationale)}{html.escape(erp_txt)}{html.escape(roe_txt)}</div>"
            f"<div style='color:#475569;font-size:11.5px;margin-top:2px;'>指令：{html.escape(c.action_plan)}</div>"
            f"</td></tr>"
        )
    return (
        "<table style='border-collapse:collapse;width:100%;font-size:12px;border:1px solid #e2e8f0;'>"
        "<thead><tr style='background:#f1f5f9;text-align:left;'>"
        "<th style='padding:7px 8px;width:17%;'>进攻资产</th>"
        "<th style='padding:7px 8px;width:13%;text-align:center;'>布局分 / 撤退压</th>"
        "<th style='padding:7px 8px;width:23%;'>四维拆解 (业绩4.0优先/估/流/安)</th>"
        "<th style='padding:7px 8px;'>真实业绩现金流 · 估值读数 · 无KPI买低/卖高指令</th>"
        "</tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table>"
    )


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
        f"<div style='margin-top:16px;'>"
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
        ma_str = " / ".join(f"{v:.2f}" if (v is not None and v < 20) else (f"{v:.1f}" if v is not None else "-") for v in (idx.ma5, idx.ma20, idx.ma60))
        px_str = f"{idx.price:.3f}" if idx.price < 20 else f"{idx.price:.2f}"
        rows.append(
            "<tr>"
            f"<td style='padding:6px 8px;border-bottom:1px solid #eee;color:#64748b;'>{html.escape(idx.group)}</td>"
            f"<td style='padding:6px 8px;border-bottom:1px solid #eee;'><b><a href='{html.escape(idx.source_url)}' style='color:#0f172a;text-decoration:none;'>{html.escape(idx.name)}</a></b> <span style='color:#94a3b8;font-size:11px;'>{html.escape(idx.code)}</span></td>"
            f"<td style='padding:6px 8px;border-bottom:1px solid #eee;text-align:right;'>{px_str}</td>"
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
    """全量数据可验证信息源头审计总表（含红利双雄与全进攻资产估值溯源）。"""
    ordered_cats = (
        "dividend_core",
        "offensive_val",
        "valuation",
        "crowding",
        "national_team",
        "sentiment",
        "liquidity",
        "hk_switch",
        "earnings",
    )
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
    """构建完整的 HTML + 纯文本可审计 V3.0 打分邮件。"""
    ts_str = report.generated_at.strftime("%Y-%m-%d %H:%M")
    date_str = report.generated_at.strftime("%Y-%m-%d")
    b = report.bottom_card
    t = report.top_card
    p = report.position_plan
    hk = report.hk_sniper

    valid_dys = [c.dividend_yield for c in report.dividend_cards if c.dividend_yield is not None]
    avg_dy_str = f"{sum(valid_dys)/len(valid_dys):.2f}%" if valid_dys else "N/A"
    a500_card = next((c for c in report.offensive_cards if c.code == "000510"), None)
    a500_kpi = f"{a500_card.total_buy_score:.1f}/10 · {a500_card.stage_label}" if a500_card else "详见进攻矩阵"

    subject = (
        f"【A股V3框架打分】{p.regime_name} | 抄底 {b.total_score:.1f}/12 · 逃顶 {t.total_score:.1f}/12 "
        f"| 红利均息 {avg_dy_str} | {date_str} ({report.trigger_label})"
    )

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

    site_link = (
        f"<div><a href='{html.escape(site_url)}' style='color:#7dd3fc;'>在线可视化版（含历史轨迹与全量溯源）</a></div>"
        if site_url else ""
    )
    html_body = (
        "<div style='font-family:Microsoft YaHei,PingFang SC,Arial,sans-serif;max-width:900px;margin:auto;color:#0f172a;line-height:1.5;'>"
        # Header Banner
        f"<div style='background:#0f172a;color:#ffffff;padding:16px 20px;border-radius:8px 8px 0 0;'>"
        f"<div style='font-size:12px;color:#94a3b8;'>低β时代个人“无KPI·买低卖高”中国权益框架 V3.0 · 红利股息率 + A500全进攻资产多维打分</div>"
        f"<h2 style='margin:6px 0 4px 0;font-size:20px;color:#ffffff;'>{html.escape(p.regime_name)} "
        f"<span style='background:{p.regime_color};color:#fff;font-size:12px;padding:3px 9px;border-radius:12px;vertical-align:middle;'>{html.escape(p.regime_badge)}</span></h2>"
        f"<div style='font-size:12px;color:#cbd5e1;'>触发任务：{html.escape(report.trigger_label)} · 生成时间：{ts_str} (北京时间) · 个人铁律：熊市分批布局 · 牛市分批撤退 · 绝不怕卖飞</div>"
        f"{site_link}</div>"
        # Summary KPI Cards (4-up)
        "<div style='border:1px solid #cbd5e1;border-top:none;padding:14px 18px;background:#f8fafc;'>"
        "<table style='width:100%;border-collapse:collapse;'><tr>"
        f"<td style='width:25%;padding:9px;background:#ffffff;border:1px solid #e2e8f0;border-top:4px solid {b.signal_color};'>"
        f"<div style='font-size:11.5px;color:#64748b;'>全市场抄底分 (≥8.0重击)</div>"
        f"<div style='font-size:22px;font-weight:bold;color:{b.signal_color};margin:4px 0;'>{b.total_score:.1f} <span style='font-size:12px;color:#64748b;'>/ 12</span></div>"
        f"<div style='font-size:11.5px;color:#334155;'>{html.escape(b.signal_label)}</div></td>"
        f"<td style='width:25%;padding:9px;background:#ffffff;border:1px solid #e2e8f0;border-top:4px solid {t.signal_color};'>"
        f"<div style='font-size:11.5px;color:#64748b;'>无KPI逃顶分 (≥5.5一阶/≥8清仓)</div>"
        f"<div style='font-size:22px;font-weight:bold;color:{t.signal_color};margin:4px 0;'>{t.total_score:.1f} <span style='font-size:12px;color:#64748b;'>/ 12</span></div>"
        f"<div style='font-size:11.5px;color:#334155;'>{html.escape(t.signal_label)}</div></td>"
        f"<td style='width:25%;padding:9px;background:#ffffff;border:1px solid #e2e8f0;border-top:4px solid #0f766e;'>"
        f"<div style='font-size:11.5px;color:#64748b;'>红利双雄均息 (100 & 标普50)</div>"
        f"<div style='font-size:22px;font-weight:bold;color:#0f766e;margin:4px 0;'>{html.escape(avg_dy_str)}</div>"
        f"<div style='font-size:11.5px;color:#334155;'>目标红利底仓 {html.escape(p.layer2_dividend)}</div></td>"
        f"<td style='width:25%;padding:9px;background:#ffffff;border:1px solid #e2e8f0;border-top:4px solid {p.regime_color};'>"
        f"<div style='font-size:11.5px;color:#64748b;'>进攻核心 中证A500</div>"
        f"<div style='font-size:15px;font-weight:bold;color:{p.regime_color};margin:6px 0;'>{html.escape(a500_kpi)}</div>"
        f"<div style='font-size:11.5px;color:#334155;'>进攻总仓 {html.escape(p.layer3_valuation_swing)}</div></td>"
        "</tr></table>"
        f"<div style='margin-top:10px;font-size:12.5px;color:#334155;'><b>当前区间依据：</b>{html.escape(p.trigger_reason)}</div>"
        f"<div style='margin-top:4px;font-size:12.5px;color:#b91c1c;'><b>无KPI牛市撤退阶梯：</b>{html.escape(p.exit_ladder_stage)}</div>"
        f"{hist_html}"
        "</div>"
        # Section 1: Four-layer position blueprint
        "<h3 style='margin:18px 0 8px 0;font-size:15px;border-left:4px solid #0f172a;padding-left:8px;'>一、四层“无KPI · 哑铃 + 周期进攻”动态仓位蓝图</h3>"
        "<table style='border-collapse:collapse;width:100%;font-size:12.5px;border:1px solid #e2e8f0;'>"
        "<thead><tr style='background:#f1f5f9;text-align:left;'>"
        "<th style='padding:7px 8px;'>资产层级</th><th style='padding:7px 8px;'>当前目标权重</th><th style='padding:7px 8px;'>核心工具与配置纪律</th>"
        "</tr></thead><tbody>"
        f"<tr><td style='padding:7px 8px;border-bottom:1px solid #eee;'><b>第一层：安全垫与熊市子弹</b></td><td style='padding:7px 8px;border-bottom:1px solid #eee;font-weight:bold;'>{html.escape(p.layer1_safe_bond)}</td><td style='padding:7px 8px;border-bottom:1px solid #eee;'>中短久期利率债/政金债ETF、同业存单、货基（长久期国债≤债仓20%）</td></tr>"
        f"<tr><td style='padding:7px 8px;border-bottom:1px solid #eee;'><b>第二层：红利压舱石 (独立看股息率)</b></td><td style='padding:7px 8px;border-bottom:1px solid #eee;font-weight:bold;color:#0f766e;'>{html.escape(p.layer2_dividend)}</td><td style='padding:7px 8px;border-bottom:1px solid #eee;'><b>红利低波100 (515100) + 南方标普红利50 (515450)</b>；{html.escape(p.dividend_core_guidance)}</td></tr>"
        f"<tr><td style='padding:7px 8px;border-bottom:1px solid #eee;'><b>第三层：周期进攻仓 (买低卖高)</b></td><td style='padding:7px 8px;border-bottom:1px solid #eee;font-weight:bold;color:{p.regime_color};'>{html.escape(p.layer3_valuation_swing)}</td><td style='padding:7px 8px;border-bottom:1px solid #eee;'><b>中证A500为主攻</b> + 优选高赔率进攻资产；{html.escape(p.offensive_core_guidance)}</td></tr>"
        f"<tr><td style='padding:7px 8px;'><b>第四层：全球复利与抗通胀卫星</b></td><td style='padding:7px 8px;font-weight:bold;'>{html.escape(p.layer4_global_satellite)}</td><td style='padding:7px 8px;'>标普500/纳指100低溢价(≤2%)场外定投 + 黄金ETF(≤5%)，对冲A股周期性</td></tr>"
        "</tbody></table>"
        f"<ul style='margin:8px 0 0 18px;padding:0;font-size:12px;color:#334155;'>{disc_items}</ul>"
        # Section 2: Dividend Core Monitor
        "<h3 style='margin:20px 0 8px 0;font-size:15px;border-left:4px solid #0f766e;padding-left:8px;'>二、红利压舱石专属监控：红利低波100 & 南方标普红利50（股息率核心驱动）</h3>"
        + _render_dividend_core_table(report.dividend_cards, report.metrics)
        # Section 3: Offensive Assets Multi-Factor Matrix
        + "<h3 style='margin:20px 0 8px 0;font-size:15px;border-left:4px solid #2563eb;padding-left:8px;'>三、进攻资产多维统一评估矩阵（中证A500领衔 · 估值分位 × 盈利改善 × 政策流动 × 撤退压）</h3>"
        + _render_offensive_matrix_table(report.offensive_cards)
        # Section 4: Market-wide Dual Scorecards
        + "<h3 style='margin:20px 0 6px 0;font-size:15px;border-left:4px solid #16a34a;padding-left:8px;'>四、全市场双面量化评分卡（全高频去滞后代理）</h3>"
        + _render_scorecard(b, report.metrics)
        + _render_scorecard(t, report.metrics)
        # Section 5: High-frequency proxy details
        + "<h3 style='margin:20px 0 8px 0;font-size:15px;border-left:4px solid #0284c7;padding-left:8px;'>五、高频代理明细（国家队稳市 ETF / 申万行业拥挤 / 港股狙击开关）</h3>"
        + "<div style='font-size:13px;font-weight:bold;margin:8px 0 5px 0;'>5.1 国家队核心 6 只宽基 ETF 份额与净申赎监测（上交所/深交所官方源）</div>"
        + _render_etf_table(report.etf_flows)
        + "<div style='font-size:13px;font-weight:bold;margin:14px 0 5px 0;'>5.2 申万一级 31 行业成交拥挤度排名 Top 8（高位放量下单行业>18% 或 TMT>40% 亮红灯）</div>"
        + _render_industries_table(report.top_industries)
        + "<div style='margin-top:14px;padding:10px 12px;background:#f8fafc;border:1px solid #cbd5e1;border-left:4px solid "
        + ("#16a34a" if hk.triggered else "#64748b")
        + ";'>"
        + f"<div style='font-size:13px;font-weight:bold;'>5.3 港股极值反手狙击开关：{html.escape(hk.status_label)}</div>"
        + f"<div style='font-size:12px;color:#334155;margin-top:4px;'>{html.escape(hk.summary)}</div>"
        + "</div>"
        # Section 6: Benchmark Indices & Paradigm Checks
        + "<h3 style='margin:20px 0 8px 0;font-size:15px;border-left:4px solid #7c3aed;padding-left:8px;'>六、四层资产核心标的均线监控 & 四大范式切换温度计</h3>"
        + _render_indices_table(report.indices)
        + "<div style='margin-top:14px;'>"
        + _render_paradigm_table(report.paradigm_checks)
        + "</div>"
        # Section 7: Policy & Institution News
        + "<h3 style='margin:20px 0 8px 0;font-size:15px;border-left:4px solid #ea580c;padding-left:8px;'>七、定性佐证：海外投行（高盛/大摩等）与国内政策源头快讯</h3>"
        + "<div style='font-size:12.5px;font-weight:bold;margin:6px 0;'>🏦 海外机构观点</div>"
        + _render_news_list(report.institution_news, "近周期暂无匹配的新增海外投行中国股市观点。")
        + "<div style='font-size:12.5px;font-weight:bold;margin:10px 0 6px 0;'>📜 国内宏观与资本市场稳市政策</div>"
        + _render_news_list(report.policy_news, "近周期暂无匹配的新增国内核心政策要闻。")
        # Section 8: Full Verifiable Source Audit Table
        + "<h3 style='margin:22px 0 8px 0;font-size:15px;border-left:4px solid #0f766e;padding-left:8px;'>八、全量指标可验证信息源头审计总表（一键直达原始核验页与 API）</h3>"
        + "<p style='font-size:11.5px;color:#475569;margin:0 0 8px 0;'>以下列出本报告每一项量化数据的权威出处、所属交易日/报告期、浏览器核验页链接、程序请求 API 链接与计算公式，方便逐项交叉核验。</p>"
        + _render_full_provenance_audit_table(report.metrics)
        + warn_html
        + "<div style='margin-top:18px;padding-top:10px;border-top:1px solid #e2e8f0;font-size:11px;color:#94a3b8;'>"
        "免责声明：本邮件由低β时代个人“无KPI·买低卖高”中国权益框架 V3.0 自动化程序基于公开官方/市场数据生成，仅作为个人纪律化复盘参考，不构成投资建议。</div>"
        + "</div>"
    )

    # ── 纯文本版本（同步呈现红利双雄 + 进攻资产多维打分 + 全量可验证源头） ──
    lines = [
        subject,
        *([f"在线可视化版：{site_url}"] if site_url else []),
        f"生成时间：{ts_str} (北京时间) | 触发任务：{report.trigger_label}",
        "",
        "=== 综合结论与四层动态仓位 (V3.0 无KPI买低卖高体系) ===",
        f"当前区间：{p.regime_name} ({p.regime_badge})",
        f"判定依据：{p.trigger_reason}",
        f"撤退阶梯：{p.exit_ladder_stage}",
        f"全市场抄底：{b.total_score:.1f} / 12 ({b.signal_label})",
        f"全市场逃顶：{t.total_score:.1f} / 12 ({t.signal_label})",
        f"目标仓位：中资总权益 {p.total_china_equity} [红利双雄 {p.layer2_dividend} + 周期进攻仓 {p.layer3_valuation_swing}] | 安全垫短债 {p.layer1_safe_bond} | 全球卫星 {p.layer4_global_satellite}",
        "",
        "=== 红利压舱石专属监控 (红利低波100 & 南方标普红利50 · 股息率核心驱动) ===",
    ]
    for dc in report.dividend_cards:
        dy_s = f"{dc.dividend_yield:.2f}%" if dc.dividend_yield is not None else "N/A"
        sp_s = f"{dc.spread_vs_cn10y:+.2f}pct" if dc.spread_vs_cn10y is not None else "N/A"
        lines.append(
            f"- {dc.name}: 股息率 {dy_s} (利差 {sp_s}) | 得分 {dc.score:.1f}/10 [{dc.light}] | {dc.zone_label}\n"
            f"  操作: {dc.suggested_action}\n"
            f"  容量提示: {dc.capacity_warning}"
        )
    lines.append("")
    lines.append("=== 进攻资产多维统一评估矩阵 (中证A500主攻 + 全部进攻资产) ===")
    for oc in report.offensive_cards:
        lines.append(
            f"- {oc.name}({oc.code}, {oc.asset_tier}): 布局分 {oc.total_buy_score:.1f}/10 [业{oc.earnings_score:.1f}/4+估{oc.valuation_score:.1f}/2.5+流{oc.macro_liquidity_score:.1f}/2+安{oc.crowding_safety_score:.1f}/1.5] | 撤退压 {oc.exit_pressure:.1f}/10 [{oc.light}] => {oc.stage_label}\n"
            f"  读数: {oc.rationale}\n"
            f"  指令: {oc.action_plan}"
        )
    lines.append("")
    lines.append("=== 全市场抄底综合评分卡 (满分 12 分) ===")
    for d in b.dimensions:
        lines.append(f"- {d.name}: {d.score:.1f}/{d.max_score:.0f} [{d.light}] | {d.summary}")
    lines.append("")
    lines.append("=== 全市场逃顶与分批撤退评分卡 (满分 12 分) ===")
    if t.resonance_detail:
        lines.append(f"! 共振提示: {t.resonance_detail}")
    for d in t.dimensions:
        lines.append(f"- {d.name}: {d.score:.1f}/{d.max_score:.0f} [{d.light}] | {d.summary}")
    lines.append("")
    lines.append("=== 港股极值反手狙击开关 ===")
    lines.append(f"{hk.status_label} | {hk.summary}")
    lines.append("")
    lines.append("=== 国家队核心宽基 ETF 份额与净申赎 ===")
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
