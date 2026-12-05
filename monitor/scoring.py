"""《低β时代中国权益投资交易框架 V2.1》双面量化评分引擎、动态仓位映射与港股极值开关。"""

from __future__ import annotations

from datetime import datetime

from .models import (
    DimensionScore,
    EtfFlowItem,
    FrameworkReport,
    HkSniperStatus,
    IndexSnapshot,
    IndustryShareItem,
    MetricPoint,
    ParadigmCheckItem,
    PositionBlueprint,
    ScorecardResult,
)


def _val(metrics: dict[str, MetricPoint], mid: str) -> float | None:
    pt = metrics.get(mid)
    if pt is None or not pt.available:
        return None
    return pt.value


def _round_half(x: float, lo: float = 0.0, hi: float = 2.0) -> float:
    clamped = max(lo, min(hi, x))
    return round(clamped * 2.0) / 2.0


def _fmt_metric_inline(metrics: dict[str, MetricPoint], mid: str) -> str:
    pt = metrics.get(mid)
    if pt is None or not pt.available:
        return "N/A"
    return pt.formatted_value


def score_bottom_card(metrics: dict[str, MetricPoint]) -> ScorecardResult:
    """抄底综合评分卡（满分 12 分，6 个维度 × 2 分，严格对齐手册第 4.1 节）。"""
    dims: list[DimensionScore] = []

    # ── B1: ① 校准估值锚（2分） ──────────────────────────────────────────
    pe_all = _val(metrics, "csi_all_pe")
    dy_300 = _val(metrics, "hs300_dy")
    erp_300 = _val(metrics, "hs300_erp")
    erp_z = _val(metrics, "hs300_erp_3y_zscore")
    b1_ids = ["csi_all_pe", "hs300_pe", "hs300_dy", "cn10y_yield", "hs300_erp", "hs300_erp_3y_zscore", "hs300_cash_spread"]
    b1_missing = [m for m in ("csi_all_pe", "hs300_dy", "hs300_erp") if _val(metrics, m) is None]

    if pe_all is None and dy_300 is None and erp_300 is None:
        b1_score, b1_light = 0.0, "neutral"
        b1_summary = "估值核心指标暂缺，保守记 0 分"
    else:
        strong_pe = pe_all is not None and pe_all <= 16.0
        strong_dy = dy_300 is not None and dy_300 >= 3.3
        strong_erp = (erp_300 is not None and erp_300 >= 6.5) or (erp_z is not None and erp_z >= 1.2)
        strong_hits = sum((strong_pe, strong_dy, strong_erp))

        if strong_hits == 3:
            b1_score, b1_light = 2.0, "green"
        elif strong_hits == 2 or (
            pe_all is not None and pe_all <= 17.0 and dy_300 is not None and dy_300 >= 3.15 and (erp_z or 0.0) >= 0.8
        ):
            b1_score, b1_light = 1.5, "green"
        elif (pe_all is not None and pe_all > 19.5) and (dy_300 is None or dy_300 < 2.8):
            b1_score, b1_light = 0.0, "red"
        elif (pe_all is not None and pe_all > 20.2) or (dy_300 is not None and dy_300 < 2.6):
            b1_score, b1_light = 0.0, "red"
        elif (pe_all is None or pe_all <= 19.5) and (
            (dy_300 is not None and dy_300 >= 2.95) or (erp_300 is not None and erp_300 >= 5.5)
        ):
            b1_score, b1_light = 1.0, "yellow"
        else:
            b1_score, b1_light = 0.5, "yellow"

        b1_summary = (
            f"中证全指PE {_fmt_metric_inline(metrics, 'csi_all_pe')} | "
            f"300股息 {_fmt_metric_inline(metrics, 'hs300_dy')} | "
            f"300 ERP {_fmt_metric_inline(metrics, 'hs300_erp')} "
            f"(3Y Z={_fmt_metric_inline(metrics, 'hs300_erp_3y_zscore')}) | "
            f"10Y国债 {_fmt_metric_inline(metrics, 'cn10y_yield')}"
        )

    dims.append(
        DimensionScore(
            code="B1",
            name="① 校准估值锚",
            score=b1_score,
            max_score=2.0,
            light=b1_light,
            summary=b1_summary,
            rule_basis="2分: 全指PE≤16.0x 且 300股息≥3.3% 且 300 ERP≥6.5%(或Z≥+1.2SD)；1分: 全指PE 16–19.5x / 300股息3.0–3.2%；0分: 全指PE>19.5x或股息<2.8%",
            metric_ids=b1_ids,
            missing_metrics=b1_missing,
        )
    )

    # ── B2: ② 筹码出清度（2分） ──────────────────────────────────────────
    top1_5d = _val(metrics, "sw1_top1_5d_share")
    tmt_5d = _val(metrics, "sw1_tmt_5d_share")
    hot_bias = _val(metrics, "hot_mainline_ma250_bias")
    b2_ids = [
        "sw1_top1_5d_share",
        "sw1_top1_1d_share",
        "sw1_tmt_5d_share",
        "hot_mainline_ma250_bias",
        "margin_balance_yi",
        "margin_float_ratio",
        "margin_top50_share",
    ]
    b2_missing = [m for m in ("sw1_top1_5d_share", "sw1_tmt_5d_share") if _val(metrics, m) is None]

    if top1_5d is None and tmt_5d is None:
        b2_score, b2_light = 0.0, "neutral"
        b2_summary = "行业成交拥挤代理暂缺，保守记 0 分"
    else:
        t1 = top1_5d if top1_5d is not None else 15.0
        tm = tmt_5d if tmt_5d is not None else 30.0
        hb = hot_bias if hot_bias is not None else 15.0
        if t1 < 10.0 and tm < 25.0 and hb < 10.0:
            b2_score, b2_light = 2.0, "green"
        elif t1 < 13.0 and tm < 30.0 and hb < 20.0:
            b2_score, b2_light = 1.5, "green"
        elif t1 < 16.0 and tm < 36.0 and hb < 30.0:
            b2_score, b2_light = 1.0, "yellow"
        elif (t1 >= 18.0 and (tm >= 40.0 or hb >= 40.0)) or t1 >= 22.0:
            b2_score, b2_light = 0.0, "red"
        else:
            b2_score, b2_light = 0.5, "red"
        b2_summary = (
            f"单行业5日占比 {_fmt_metric_inline(metrics, 'sw1_top1_5d_share')} | "
            f"泛科技TMT 5日 {_fmt_metric_inline(metrics, 'sw1_tmt_5d_share')} | "
            f"主线MA250乖离 {_fmt_metric_inline(metrics, 'hot_mainline_ma250_bias')} | "
            f"两融占流通 {_fmt_metric_inline(metrics, 'margin_float_ratio')}"
        )

    dims.append(
        DimensionScore(
            code="B2",
            name="② 筹码出清度 (高频代理)",
            score=b2_score,
            max_score=2.0,
            light=b2_light,
            summary=b2_summary,
            rule_basis="2分: 单行业5日成交<10%且TMT<25%且主线乖离<10%；0.5分: 拥挤偏高未出清；0分: 单行业≥18%且TMT≥40%或高位抱团硬扛",
            metric_ids=b2_ids,
            missing_metrics=b2_missing,
        )
    )

    # ── B3: ③ 国家队托底（2分） ──────────────────────────────────────────
    flow_4w = _val(metrics, "nt_flow_4w_yi")
    flow_2w = _val(metrics, "nt_flow_2w_yi")
    b3_ids = ["nt_flow_2w_yi", "nt_flow_4w_yi", "nt_flow_6w_yi", "nt_vol_spike_ratio"]
    b3_missing = [m for m in ("nt_flow_4w_yi",) if _val(metrics, m) is None]

    if flow_4w is None:
        b3_score, b3_light = 0.0, "neutral"
        b3_summary = "核心宽基ETF份额变动暂缺，保守记 0 分"
    else:
        if flow_4w >= 500.0 or (flow_2w is not None and flow_2w >= 300.0 and flow_4w >= 300.0):
            b3_score, b3_light = 2.0, "green"
        elif flow_4w >= 200.0 and (flow_2w is None or flow_2w > 0):
            b3_score, b3_light = 1.5, "green"
        elif flow_4w >= -100.0:
            b3_score, b3_light = 1.0, "yellow"
        elif flow_4w >= -500.0:
            b3_score, b3_light = 0.5, "red"
        else:
            b3_score, b3_light = 0.0, "red"
        b3_summary = (
            f"核心宽基ETF 近2周 {_fmt_metric_inline(metrics, 'nt_flow_2w_yi')} | "
            f"近4周 {_fmt_metric_inline(metrics, 'nt_flow_4w_yi')} | "
            f"近6周 {_fmt_metric_inline(metrics, 'nt_flow_6w_yi')} | "
            f"5日/20日量比 {_fmt_metric_inline(metrics, 'nt_vol_spike_ratio')}"
        )

    dims.append(
        DimensionScore(
            code="B3",
            name="③ 国家队托底 (6大ETF高频追踪)",
            score=b3_score,
            max_score=2.0,
            light=b3_light,
            summary=b3_summary,
            rule_basis="2分: 核心宽基ETF近2-4周大额净申购(≥+500亿)；1分: 份额基本持平；0分: 持续净赎回(<-500亿)",
            metric_ids=b3_ids,
            missing_metrics=b3_missing,
        )
    )

    # ── B4: ④ 情绪冰点（2分） ────────────────────────────────────────────
    sent_idx = _val(metrics, "sentiment_index")
    turn_pct = _val(metrics, "ashare_turnover_250d_pct")
    vol_ratio = _val(metrics, "ashare_turnover_vs_60d")
    b4_ids = [
        "sentiment_index",
        "ashare_turnover_5d_yi",
        "ashare_turnover_250d_pct",
        "ashare_turnover_vs_60d",
        "market_up_ratio",
        "margin_5d_chg_yi",
        "small_vs_div_20d_spread",
    ]
    b4_missing = [m for m in ("sentiment_index",) if _val(metrics, m) is None]

    if sent_idx is None:
        b4_score, b4_light = 0.0, "neutral"
        b4_summary = "情绪温度计数据暂缺，保守记 0 分"
    else:
        if sent_idx <= -0.8 and (turn_pct is None or turn_pct <= 25.0):
            b4_score, b4_light = 2.0, "green"
        elif sent_idx <= -0.5 or (sent_idx <= -0.35 and vol_ratio is not None and vol_ratio <= 0.85):
            b4_score, b4_light = 1.5, "green"
        elif sent_idx <= -0.15:
            b4_score, b4_light = 1.0, "yellow"
        elif sent_idx <= 0.30:
            b4_score, b4_light = 0.5, "yellow"
        else:
            b4_score, b4_light = 0.0, "red"
        b4_summary = (
            f"高频情绪温度计 {_fmt_metric_inline(metrics, 'sentiment_index')} | "
            f"5日均成交 {_fmt_metric_inline(metrics, 'ashare_turnover_5d_yi')} "
            f"(250日分位 {_fmt_metric_inline(metrics, 'ashare_turnover_250d_pct')}) | "
            f"上涨占比 {_fmt_metric_inline(metrics, 'market_up_ratio')} | "
            f"小盘-红利20日 {_fmt_metric_inline(metrics, 'small_vs_div_20d_spread')}"
        )

    dims.append(
        DimensionScore(
            code="B4",
            name="④ 情绪冰点",
            score=b4_score,
            max_score=2.0,
            light=b4_light,
            summary=b4_summary,
            rule_basis="2分: 情绪温度计≤-0.8且成交地量(≤25%分位)；1.5分: 情绪偏冷(≤-0.5)；0分: 成交活跃/情绪亢奋(>+0.3)",
            metric_ids=b4_ids,
            missing_metrics=b4_missing,
        )
    )

    # ── B5: ⑤ 内外流动性（2分） ──────────────────────────────────────────
    us10y = _val(metrics, "us10y_yield")
    brent = _val(metrics, "brent_oil")
    scissors = _val(metrics, "m1_m2_scissors")
    dxy = _val(metrics, "dxy_index")
    sb20 = _val(metrics, "southbound_20d_yi")
    b5_ids = [
        "us10y_yield",
        "brent_oil",
        "dxy_index",
        "usdcnh",
        "shibor_on",
        "hibor_1m",
        "m1_m2_scissors",
        "offshore_etf_20d_chg",
    ]
    b5_missing = [m for m in ("us10y_yield", "brent_oil", "m1_m2_scissors") if _val(metrics, m) is None]

    sub5 = 0.0
    if us10y is not None:
        if us10y <= 4.0:
            sub5 += 0.70
        elif us10y <= 4.5:
            sub5 += 0.35
    if brent is not None:
        if brent <= 78.0:
            sub5 += 0.50
        elif brent <= 88.0:
            sub5 += 0.25
    if scissors is not None:
        if scissors >= -1.0:
            sub5 += 0.50
        elif scissors >= -3.5:
            sub5 += 0.25
    if dxy is not None or sb20 is not None:
        if (dxy is None or dxy < 103.0) and (sb20 is None or sb20 > 200.0):
            sub5 += 0.30
        elif (dxy is not None and dxy <= 106.0) or (sb20 is not None and sb20 > 0):
            sub5 += 0.15

    b5_score = _round_half(sub5, 0.0, 2.0)
    b5_light = "green" if b5_score >= 1.5 else ("yellow" if b5_score >= 1.0 else "red")
    b5_summary = (
        f"美债10Y {_fmt_metric_inline(metrics, 'us10y_yield')} | "
        f"布伦特原油 {_fmt_metric_inline(metrics, 'brent_oil')} | "
        f"M1-M2 {_fmt_metric_inline(metrics, 'm1_m2_scissors')} | "
        f"DXY {_fmt_metric_inline(metrics, 'dxy_index')} | "
        f"SHIBOR隔夜 {_fmt_metric_inline(metrics, 'shibor_on')}"
    )
    dims.append(
        DimensionScore(
            code="B5",
            name="⑤ 内外流动性",
            score=b5_score,
            max_score=2.0,
            light=b5_light,
            summary=b5_summary,
            rule_basis="2分: 美债≤4.0%+油价≤$78+M1-M2剪刀差改善；1分: 内松外紧/局部改善；0-0.5分: 高美债(>4.75%)+高油价(>$90)+离岸紧缩逆风",
            metric_ids=b5_ids,
            missing_metrics=b5_missing,
        )
    )

    # ── B6: ⑥ 盈利修正与景气（2分） ──────────────────────────────────────
    pmi = _val(metrics, "pmi_mfg")
    retail = _val(metrics, "retail_yoy")
    pred_rate = _val(metrics, "earnings_positive_rate")
    ppi = _val(metrics, "ppi_yoy")
    cpi = _val(metrics, "cpi_yoy")
    b6_ids = ["pmi_mfg", "pmi_non_mfg", "ppi_yoy", "cpi_yoy", "retail_yoy", "earnings_positive_rate"]
    b6_missing = [m for m in ("pmi_mfg", "retail_yoy", "earnings_positive_rate") if _val(metrics, m) is None]

    sub6 = 0.0
    if pmi is not None:
        if pmi >= 50.5:
            sub6 += 0.60
        elif pmi >= 49.8:
            sub6 += 0.30
    if retail is not None:
        if retail >= 5.0:
            sub6 += 0.50
        elif retail >= 2.5:
            sub6 += 0.25
    pred_pt = metrics.get("earnings_positive_rate")
    pred_small_sample = bool(pred_pt and pred_pt.note == "voluntary_small_sample")
    if pred_rate is not None:
        if pred_small_sample:
            # 非强制披露季（如三季报）样本偏小且存在报喜不报忧偏差，保守封顶 0.30 分
            sub6 += 0.30 if pred_rate >= 55.0 else 0.15
        elif pred_rate >= 60.0:
            sub6 += 0.60
        elif pred_rate >= 45.0:
            sub6 += 0.30
    if ppi is not None and cpi is not None:
        if cpi >= 1.0 and 0.0 <= ppi <= 4.0:
            sub6 += 0.30
        elif not (ppi >= 5.0 and cpi < 1.0) and not (ppi < -2.0 and cpi <= 0.2):
            sub6 += 0.15

    b6_score = _round_half(sub6, 0.0, 2.0)
    b6_light = "green" if b6_score >= 1.5 else ("yellow" if b6_score >= 1.0 else "red")
    b6_summary = (
        f"制造业PMI {_fmt_metric_inline(metrics, 'pmi_mfg')} | "
        f"社零同比 {_fmt_metric_inline(metrics, 'retail_yoy')} | "
        f"PPI {_fmt_metric_inline(metrics, 'ppi_yoy')} / CPI {_fmt_metric_inline(metrics, 'cpi_yoy')} | "
        f"业绩预喜率 {_fmt_metric_inline(metrics, 'earnings_positive_rate')}"
    )
    dims.append(
        DimensionScore(
            code="B6",
            name="⑥ 盈利修正与基本面景气",
            score=b6_score,
            max_score=2.0,
            light=b6_light,
            summary=b6_summary,
            rule_basis="2分: PMI≥50.5+社零≥5%+预喜率≥60%+温和再通胀；0.5-1分: 筑底未转强；0分: 收缩+内需弱+盈利下修",
            metric_ids=b6_ids,
            missing_metrics=b6_missing,
        )
    )

    total = round(sum(d.score for d in dims), 1)
    if total >= 9.5:
        label, color = "极度恐慌区（满格重击买点）", "#15803d"
    elif total >= 8.5:
        label, color = "左侧重击建仓区（分3-4批加满）", "#16a34a"
    elif total >= 6.5:
        label, color = "小批定投试探区（守纪律不梭哈）", "#d97706"
    else:
        label, color = "守子弹磨底期（严守底仓与35%+短债）", "#475569"

    return ScorecardResult(
        card_type="bottom",
        title="抄底综合评分卡（满分 12 分）",
        total_score=total,
        max_score=12.0,
        signal_label=label,
        signal_color=color,
        dimensions=dims,
    )


def score_top_card(
    metrics: dict[str, MetricPoint],
    indices: list[IndexSnapshot],
) -> ScorecardResult:
    """逃顶综合评分卡（满分 12 分，5 维度 3+3+2+2+2 + 20日线共振铁律，严格对齐手册第 4.2 节）。"""
    dims: list[DimensionScore] = []
    idx_by_code = {x.code: x for x in indices}
    hs300 = idx_by_code.get("000300")
    csi_all = idx_by_code.get("000985")

    # ── T1: ① 高频筹码极度拥挤（3分·核心） ────────────────────────────────
    top1_5d = _val(metrics, "sw1_top1_5d_share")
    tmt_5d = _val(metrics, "sw1_tmt_5d_share")
    hot_bias = _val(metrics, "hot_mainline_ma250_bias")
    t1_ids = ["sw1_top1_5d_share", "sw1_tmt_5d_share", "hot_mainline_ma250_bias", "margin_top50_share"]
    t1_missing = [m for m in ("sw1_top1_5d_share", "sw1_tmt_5d_share") if _val(metrics, m) is None]

    if top1_5d is None and tmt_5d is None and hot_bias is None:
        t1_score, t1_light = 0.0, "neutral"
        t1_summary = "拥挤度代理暂缺"
    else:
        red = (
            (top1_5d is not None and top1_5d > 18.0)
            or (tmt_5d is not None and tmt_5d > 40.0)
            or (hot_bias is not None and hot_bias > 40.0)
        )
        yellow = (
            (top1_5d is not None and top1_5d >= 14.0)
            or (tmt_5d is not None and tmt_5d >= 32.0)
            or (hot_bias is not None and hot_bias >= 30.0)
        )
        if red:
            t1_score, t1_light = 3.0, "red"
        elif yellow:
            t1_score, t1_light = 1.5, "yellow"
        else:
            t1_score, t1_light = 0.0, "green"
        t1_summary = (
            f"单行业5日占比 {_fmt_metric_inline(metrics, 'sw1_top1_5d_share')} (红线>18%) | "
            f"TMT 5日 {_fmt_metric_inline(metrics, 'sw1_tmt_5d_share')} (红线>40%) | "
            f"主线MA250乖离 {_fmt_metric_inline(metrics, 'hot_mainline_ma250_bias')} (红线>+40%)"
        )

    dims.append(
        DimensionScore(
            code="T1",
            name="① 高频筹码极度拥挤 (核心)",
            score=t1_score,
            max_score=3.0,
            light=t1_light,
            summary=t1_summary,
            rule_basis="红灯3分: 单行业5日成交>18% 或 TMT>40% 或 主线乖离MA250>+40%；黄灯1.5分: 14%-18% / TMT 32%-40% / 乖离>30%",
            metric_ids=t1_ids,
            missing_metrics=t1_missing,
        )
    )

    # ── T2: ② 国家队与大资金撤退（3分·核心） ──────────────────────────────
    flow_4w = _val(metrics, "nt_flow_4w_yi")
    flow_6w = _val(metrics, "nt_flow_6w_yi")
    t2_ids = ["nt_flow_4w_yi", "nt_flow_6w_yi", "nt_flow_2w_yi"]
    t2_missing = [m for m in ("nt_flow_4w_yi",) if _val(metrics, m) is None]

    if flow_4w is None and flow_6w is None:
        t2_score, t2_light = 0.0, "neutral"
        t2_summary = "核心宽基ETF净申赎暂缺"
    else:
        worst_flow = min(v for v in (flow_4w, flow_6w) if v is not None)
        if worst_flow <= -800.0:
            t2_score, t2_light = 3.0, "red"
        elif (flow_4w is not None and flow_4w <= -150.0) or (flow_6w is not None and flow_6w <= -300.0):
            t2_score, t2_light = 1.5, "yellow"
        else:
            t2_score, t2_light = 0.0, "green"
        t2_summary = (
            f"近4周净申赎 {_fmt_metric_inline(metrics, 'nt_flow_4w_yi')} | "
            f"近6周净申赎 {_fmt_metric_inline(metrics, 'nt_flow_6w_yi')} (撤退红线: 4-6周累计净赎回>800亿)"
        )

    dims.append(
        DimensionScore(
            code="T2",
            name="② 国家队与大资金撤退 (核心)",
            score=t2_score,
            max_score=3.0,
            light=t2_light,
            summary=t2_summary,
            rule_basis="红灯3分: 核心宽基ETF连续4-6周大额净赎回(>800亿)；黄灯1.5分: 停止申购并出现零星净赎回(>150-300亿)",
            metric_ids=t2_ids,
            missing_metrics=t2_missing,
        )
    )

    # ── T3: ③ 估值赔率恶化（2分） ────────────────────────────────────────
    pe_all = _val(metrics, "csi_all_pe")
    erp_pct = _val(metrics, "hs300_erp_3y_pct")
    gain60 = csi_all.gain_60d_pct if csi_all else None
    hs300_px = hs300.price if hs300 else None
    t3_ids = ["csi_all_pe", "hs300_erp_3y_pct", "hs300_erp_3y_zscore"]
    t3_missing = [m for m in ("csi_all_pe",) if _val(metrics, m) is None]

    if pe_all is None and erp_pct is None:
        t3_score, t3_light = 0.0, "neutral"
        t3_summary = "估值赔率数据暂缺"
    else:
        red3 = (
            ((pe_all is not None and pe_all >= 20.2) or (gain60 is not None and gain60 >= 25.0))
            and (erp_pct is None or erp_pct < 20.0)
        ) or (pe_all is not None and pe_all >= 21.5)
        yellow3 = (
            (pe_all is not None and pe_all >= 19.0)
            or (hs300_px is not None and hs300_px >= 4500.0)
            or (erp_pct is not None and erp_pct < 35.0)
        )
        if red3:
            t3_score, t3_light = 2.0, "red"
        elif yellow3:
            t3_score, t3_light = 1.0, "yellow"
        else:
            t3_score, t3_light = 0.0, "green"
        t3_summary = (
            f"中证全指PE {_fmt_metric_inline(metrics, 'csi_all_pe')} (红线≥20.2x) | "
            f"3Y ERP分位 {_fmt_metric_inline(metrics, 'hs300_erp_3y_pct')} (红线<20%) | "
            f"沪深300点位 {f'{hs300_px:.1f}' if hs300_px is not None else 'N/A'} (目标带4500-4550)"
        )

    dims.append(
        DimensionScore(
            code="T3",
            name="③ 估值赔率恶化",
            score=t3_score,
            max_score=2.0,
            light=t3_light,
            summary=t3_summary,
            rule_basis="红灯2分: 全指PE≥20.2x(或60日急拉>25%)且3Y ERP分位<20%；黄灯1分: 全指PE 19.0-20.1x或沪深300逼近4500",
            metric_ids=t3_ids,
            missing_metrics=t3_missing,
        )
    )

    # ── T4: ④ 流动性/政策转鹰（2分） ─────────────────────────────────────
    us10y = _val(metrics, "us10y_yield")
    brent = _val(metrics, "brent_oil")
    shibor = _val(metrics, "shibor_on")
    dxy = _val(metrics, "dxy_index")
    t4_ids = ["us10y_yield", "brent_oil", "dxy_index", "shibor_on"]
    t4_missing = [m for m in ("us10y_yield", "brent_oil") if _val(metrics, m) is None]

    if us10y is None and brent is None:
        t4_score, t4_light = 0.0, "neutral"
        t4_summary = "海外利率与油价暂缺"
    else:
        if ((us10y is not None and us10y >= 5.0) or (brent is not None and brent >= 95.0)) and (
            (us10y is not None and us10y >= 4.7) or (brent is not None and brent >= 90.0) or (shibor is not None and shibor >= 2.2)
        ):
            t4_score, t4_light = 2.0, "red"
        elif (us10y is not None and us10y >= 4.75) and (brent is not None and brent >= 90.0):
            t4_score, t4_light = 1.5, "yellow"
        elif (
            (us10y is not None and us10y >= 4.5)
            or (brent is not None and brent >= 85.0)
            or (dxy is not None and dxy >= 105.0)
            or (shibor is not None and shibor >= 2.1)
        ):
            t4_score, t4_light = 1.0, "yellow"
        else:
            t4_score, t4_light = 0.0, "green"
        t4_summary = (
            f"美债10Y {_fmt_metric_inline(metrics, 'us10y_yield')} (警戒>5.0%) | "
            f"布伦特原油 {_fmt_metric_inline(metrics, 'brent_oil')} (警戒>$95) | "
            f"DXY {_fmt_metric_inline(metrics, 'dxy_index')} | SHIBOR {_fmt_metric_inline(metrics, 'shibor_on')}"
        )

    dims.append(
        DimensionScore(
            code="T4",
            name="④ 流动性/政策转鹰",
            score=t4_score,
            max_score=2.0,
            light=t4_light,
            summary=t4_summary,
            rule_basis="红灯2分: 美债≥5.0%或油价≥$95与收紧共振；1.5分: 美债≥4.75%且油价≥$90；黄灯1分: 美债≥4.5%或油价≥$85",
            metric_ids=t4_ids,
            missing_metrics=t4_missing,
        )
    )

    # ── T5: ⑤ 体感失真与博傻（2分） ──────────────────────────────────────
    turn_pct = _val(metrics, "ashare_turnover_250d_pct")
    spread_20 = _val(metrics, "small_vs_div_20d_spread")
    sent_idx = _val(metrics, "sentiment_index")
    t5_ids = ["ashare_turnover_250d_pct", "small_vs_div_20d_spread", "sentiment_index"]
    t5_missing = [m for m in ("ashare_turnover_250d_pct", "sentiment_index") if _val(metrics, m) is None]

    if turn_pct is None and spread_20 is None and sent_idx is None:
        t5_score, t5_light = 0.0, "neutral"
        t5_summary = "博傻情绪指标暂缺"
    else:
        if (
            (turn_pct is not None and turn_pct >= 90.0)
            and (spread_20 is not None and spread_20 >= 10.0)
            and (sent_idx is not None and sent_idx >= 0.8)
        ):
            t5_score, t5_light = 2.0, "red"
        elif (
            (turn_pct is not None and turn_pct >= 75.0)
            or (spread_20 is not None and spread_20 >= 6.0)
            or (sent_idx is not None and sent_idx >= 0.45)
        ):
            t5_score, t5_light = 1.0, "yellow"
        else:
            t5_score, t5_light = 0.0, "green"
        t5_summary = (
            f"成交250日分位 {_fmt_metric_inline(metrics, 'ashare_turnover_250d_pct')} | "
            f"中证1000-红利20日 {_fmt_metric_inline(metrics, 'small_vs_div_20d_spread')} | "
            f"情绪温度计 {_fmt_metric_inline(metrics, 'sentiment_index')}"
        )

    dims.append(
        DimensionScore(
            code="T5",
            name="⑤ 体感失真与博傻",
            score=t5_score,
            max_score=2.0,
            light=t5_light,
            summary=t5_summary,
            rule_basis="红灯2分: 成交≥90%分位且小微盘20日跑赢红利≥10pct且情绪≥+0.8；黄灯1分: 成交≥75%分位或小盘超额≥6pct",
            metric_ids=t5_ids,
            missing_metrics=t5_missing,
        )
    )

    total = round(sum(d.score for d in dims), 1)
    broken_ma20 = bool((hs300 and hs300.below_ma20) or (csi_all and csi_all.below_ma20))
    resonance = (t1_score >= 3.0) and (t2_score >= 3.0) and broken_ma20
    resonance_detail = ""
    if resonance:
        resonance_detail = "已触发三重红灯共振：①高频拥挤满灯(3/3) + ②国家队大额撤退满灯(3/3) + 宽基跌破20日均线！"
    elif t1_score >= 3.0:
        resonance_detail = (
            f"单核警示：①高频筹码拥挤已满灯(3/3)，但②国家队撤退({t2_score:.1f}/3)未满灯；"
            f"当前宽基{'已跌破' if broken_ma20 else '守住'}MA20，严防结构性抱团踩踏！"
        )

    if total >= 8.5 or resonance:
        label, color = "红灯清仓区（波段仓 100% 清零！）", "#b91c1c"
    elif total >= 6.5:
        label, color = "黄灯过热警戒区（停止买进，波段仓机械减半！）", "#d97706"
    else:
        label, color = "逃顶未触发（保持结构风控，防范局部拥挤）", "#334155"

    return ScorecardResult(
        card_type="top",
        title="逃顶综合评分卡（满分 12 分）",
        total_score=total,
        max_score=12.0,
        signal_label=label,
        signal_color=color,
        dimensions=dims,
        resonance_triggered=resonance,
        resonance_detail=resonance_detail,
    )


def map_position_blueprint(
    bottom: ScorecardResult,
    top: ScorecardResult,
    metrics: dict[str, MetricPoint],
) -> PositionBlueprint:
    """严格按手册第 2.1 / 2.2 节映射四层哑铃+赔率动态仓位。"""
    pe_all = _val(metrics, "csi_all_pe")
    dy_300 = _val(metrics, "hs300_dy")
    cn10y = _val(metrics, "cn10y_yield")
    t1_full = any(d.code == "T1" and d.score >= 3.0 for d in top.dimensions)
    t2_full = any(d.code == "T2" and d.score >= 3.0 for d in top.dimensions)

    common_rules: list[str] = []
    if cn10y is not None and cn10y < 1.85:
        common_rules.append(
            f"短债红线：当前 10Y 国债收益率仅 {cn10y:.2f}%，长久期国债 ETF 严控 ≤ 债仓 20%，防范利率反弹及潜在利息税冲击。"
        )
    if t1_full and not t2_full:
        common_rules.append(
            "结构去拥挤提醒：申万单行业/泛科技 TMT 成交拥挤已触红线，绝不追高拥挤科技单票，波段仓坚守沪深300/中证A500宽基。"
        )
    common_rules.append("第四层全球卫星（10%–20%）：严守场内溢价 ≤ 2%，黄金 ETF ≤ 5%，优先场外低费率定投。")

    # 1. 泡沫清仓区（最高优先级风控）
    if top.total_score >= 8.5 or top.resonance_triggered:
        reason = top.resonance_detail if top.resonance_triggered else f"逃顶评分 {top.total_score:.1f}/12 ≥ 8.5"
        return PositionBlueprint(
            regime_name="泡沫清仓区（红灯退场）",
            regime_badge="RED ALERT · 清仓退场",
            regime_color="#b91c1c",
            trigger_reason=reason,
            layer1_safe_bond="50% – 55%（含全球15%合计防守65%-70%）",
            layer2_dividend="15%",
            layer3_valuation_swing="0%（清零！）",
            layer4_global_satellite="15%",
            total_china_equity="15%",
            action_discipline=[
                "严禁以“政策慢牛/这次不一样”为由推迟止盈，波段仓机械清零回中短债/货基！",
                *common_rules,
            ],
        )

    # 2. 过热警戒区
    if top.total_score >= 6.5 or (pe_all is not None and pe_all >= 20.2) or t2_full:
        reasons = []
        if top.total_score >= 6.5:
            reasons.append(f"逃顶评分 {top.total_score:.1f}/12 处于 6.5–8.0 黄灯区")
        if pe_all is not None and pe_all >= 20.2:
            reasons.append(f"中证全指 PE {pe_all:.2f}x ≥ 20.2x")
        if t2_full:
            reasons.append("国家队宽基 ETF 大额撤退单触发")
        return PositionBlueprint(
            regime_name="过热警戒区（黄灯减半）",
            regime_badge="AMBER · 黄灯减半",
            regime_color="#d97706",
            trigger_reason="；".join(reasons),
            layer1_safe_bond="50% – 55%",
            layer2_dividend="20%",
            layer3_valuation_swing="5% – 10%（波段仓机械减半）",
            layer4_global_satellite="15%",
            total_china_equity="25% – 30%",
            action_discipline=[
                "立即停止加仓，将第三层波段仓机械减半回中短债，把最后 10%-15% 铜板留给博傻资金。",
                *common_rules,
            ],
        )

    # 3. 极度恐慌区
    if bottom.total_score >= 9.5 or (pe_all is not None and pe_all <= 14.5):
        reason = (
            f"底部评分 {bottom.total_score:.1f}/12 ≥ 9.5"
            if bottom.total_score >= 9.5
            else f"中证全指 PE {pe_all:.2f}x ≤ 14.5x 极值锚触发"
        )
        return PositionBlueprint(
            regime_name="极度恐慌区（满格重击）",
            regime_badge="DEEP VALUE · 满格重击",
            regime_color="#15803d",
            trigger_reason=reason,
            layer1_safe_bond="15% – 20%",
            layer2_dividend="25%",
            layer3_valuation_swing="40% – 45%",
            layer4_global_satellite="15%",
            total_china_equity="65% – 70%",
            action_discipline=[
                "启动左侧满格重击：分 3–4 批买满沪深300 / 中证A500 ETF，仍保留最后 15% 救命现金且绝不加融资杠杆。",
                *common_rules,
            ],
        )

    # 4. 机会建仓区
    if bottom.total_score >= 8.0 or (pe_all is not None and pe_all <= 16.0) or (dy_300 is not None and dy_300 >= 3.3):
        reasons = []
        if bottom.total_score >= 8.0:
            reasons.append(f"底部评分 {bottom.total_score:.1f}/12 进入 8.0–9.0 建仓区")
        if pe_all is not None and pe_all <= 16.0:
            reasons.append(f"中证全指 PE {pe_all:.2f}x ≤ 16.0x")
        if dy_300 is not None and dy_300 >= 3.3:
            reasons.append(f"沪深300 股息率 {dy_300:.2f}% ≥ 3.3%")
        return PositionBlueprint(
            regime_name="机会建仓区（左侧分批）",
            regime_badge="OPPORTUNITY · 左侧分批",
            regime_color="#16a34a",
            trigger_reason="；".join(reasons),
            layer1_safe_bond="25% – 30%",
            layer2_dividend="25%",
            layer3_valuation_swing="30% – 35%",
            layer4_global_satellite="15%",
            total_china_equity="55% – 60%",
            action_discipline=[
                "按批次左侧建仓沪深300 / 中证A500 宽基，严禁一把梭哈，避开中证1000/2000 负盈利微盘。",
                *common_rules,
            ],
        )

    # 5. 中性震荡区（含 6.5–7.5 小批定投试探备注）
    is_probe = bottom.total_score >= 6.5
    regime_name = "中性偏低区（小批定投试探）" if is_probe else "中性震荡区（守子弹磨底期）"
    badge = "NEUTRAL+ · 小批试探" if is_probe else "NEUTRAL · 守子弹磨底"
    reason = f"底部评分 {bottom.total_score:.1f}/12 (<8.0) 且 逃顶评分 {top.total_score:.1f}/12 (<6.5)"
    if t1_full:
        reason += "（注意：高频行业拥挤单项已红灯，严控追高）"
    return PositionBlueprint(
        regime_name=regime_name,
        regime_badge=badge,
        regime_color="#2563eb" if is_probe else "#475569",
        trigger_reason=reason,
        layer1_safe_bond="35% – 45%",
        layer2_dividend="20% – 25%",
        layer3_valuation_swing="15% – 20%",
        layer4_global_satellite="15%",
        total_china_equity="35% – 45%",
        action_discipline=[
            (
                "底部评分进入 6.5–7.5 区间，仅可小批定投试探，不轻易动用主子弹。"
                if is_probe
                else "严守红利底仓与 35%+ 中短债子弹，耐心等待底部评分 ≥ 8.5 或中证全指 PE ≤ 16.0x 再重击。"
            ),
            *common_rules,
        ],
    )


def evaluate_hk_sniper_switch(metrics: dict[str, MetricPoint]) -> HkSniperStatus:
    """港股极值反手狙击开关（手册第 2.2 节）。"""
    ah = _val(metrics, "hsahp_index")
    hsi_pe = _val(metrics, "hsi_pe")
    hstech_pe = _val(metrics, "hstech_pe")
    sb20 = _val(metrics, "southbound_20d_yi")
    hibor = _val(metrics, "hibor_1m")

    hit_ah = ah is not None and ah >= 150.0
    hit_pe = hsi_pe is not None and hsi_pe <= 8.0
    triggered = hit_ah or hit_pe

    if triggered:
        status = "极值触发（可切入 10%–15% 波段仓至港股宽基）"
        summary = (
            f"已触发港股极值开关（AH溢价={ah if ah is not None else 'N/A'} [阈值≥150], "
            f"恒指PE={hsi_pe if hsi_pe is not None else 'N/A'}x [阈值≤8.0x]）；结合美联储加息见顶信号分批切入。"
        )
    elif (ah is not None and ah >= 143.0) or (hsi_pe is not None and hsi_pe <= 8.8):
        status = "接近极值警戒（暂不切入，密切跟踪）"
        summary = (
            f"AH溢价={ah:.1f} / 恒指PE={hsi_pe:.2f}x 正在逼近极值区，但尚未触发硬门槛，波段仓暂维持 100% 在 A 股。"
            if ah is not None and hsi_pe is not None
            else "港股指标逼近极值阈值，暂维持波段仓在 A 股。"
        )
    else:
        status = "未触发（波段仓 100% 留 A 股）"
        summary = (
            f"AH溢价 {_fmt_metric_inline(metrics, 'hsahp_index')} (<150) 且 恒指PE {_fmt_metric_inline(metrics, 'hsi_pe')} (>8.0x)，"
            f"近20日南向 {_fmt_metric_inline(metrics, 'southbound_20d_yi')}，按手册纪律波段仓 100% 放在 A 股沪深300/A500。"
        )

    return HkSniperStatus(
        triggered=triggered,
        status_label=status,
        summary=summary,
        ah_premium=ah,
        hsi_pe=hsi_pe,
        hstech_pe=hstech_pe,
        southbound_20d_yi=sb20,
        hibor_1m=hibor,
        metric_ids=["hsahp_index", "hsi_pe", "hstech_pe", "southbound_5d_yi", "southbound_20d_yi", "hibor_1m"],
    )


def build_paradigm_checks(metrics: dict[str, MetricPoint]) -> list[ParadigmCheckItem]:
    """构建季末“四大范式切换温度计”实时跟踪表（手册 Phase 3）。"""
    checks: list[ParadigmCheckItem] = []

    pmi_pt = metrics.get("pmi_mfg")
    ppi_pt = metrics.get("ppi_yoy")
    checks.append(
        ParadigmCheckItem(
            name="1. 企业景气与盈利现金流代理 (制造业PMI / PPI)",
            current_reading=f"PMI {_fmt_metric_inline(metrics, 'pmi_mfg')} | PPI {_fmt_metric_inline(metrics, 'ppi_yoy')}",
            threshold_rule="制造业PMI连续站稳≥50.5 + 工业账期从71.6天连续两季下行",
            passed=(pmi_pt.value >= 50.5) if (pmi_pt and pmi_pt.available) else None,
            as_of=pmi_pt.evidence.as_of if pmi_pt else "-",
            source_name=pmi_pt.evidence.source_name if pmi_pt else "国家统计局",
            source_url=pmi_pt.evidence.source_url if pmi_pt else "https://data.eastmoney.com/cjsj/pmi.html",
        )
    )

    ret_pt = metrics.get("retail_yoy")
    m1m2_pt = metrics.get("m1_m2_scissors")
    checks.append(
        ParadigmCheckItem(
            name="2. 内生信用与居民内需代理 (M1-M2剪刀差 / 社零)",
            current_reading=f"M1-M2 {_fmt_metric_inline(metrics, 'm1_m2_scissors')} | 社零 {_fmt_metric_inline(metrics, 'retail_yoy')}",
            threshold_rule="住户贷结束净缩表 + 社零回升≥5% + M1-M2剪刀差转正",
            passed=(
                (ret_pt.value >= 5.0 and m1m2_pt.value >= 0.0)
                if (ret_pt and ret_pt.available and m1m2_pt and m1m2_pt.available)
                else None
            ),
            as_of=ret_pt.evidence.as_of if ret_pt else "-",
            source_name=ret_pt.evidence.source_name if ret_pt else "央行/统计局",
            source_url=ret_pt.evidence.source_url if ret_pt else "https://data.eastmoney.com/cjsj/xfzls.html",
        )
    )

    pred_pt = metrics.get("earnings_positive_rate")
    checks.append(
        ParadigmCheckItem(
            name="3. 盈利广度代理 (A股业绩预告预喜率)",
            current_reading=_fmt_metric_inline(metrics, "earnings_positive_rate"),
            threshold_rule="全A归母净利中位数站上+5%且业绩预告预喜率持续≥60%",
            passed=(pred_pt.value >= 60.0) if (pred_pt and pred_pt.available) else None,
            as_of=pred_pt.evidence.as_of if pred_pt else "-",
            source_name=pred_pt.evidence.source_name if pred_pt else "东方财富业绩预告",
            source_url=pred_pt.evidence.source_url if pred_pt else "https://data.eastmoney.com/bbsj/yjyg.html",
        )
    )

    off_pt = metrics.get("offshore_etf_20d_chg")
    sb_pt = metrics.get("southbound_20d_yi")
    checks.append(
        ParadigmCheckItem(
            name="4. 外资与离岸预期代理 (FXI/KWEB/ASHR & 南向资金)",
            current_reading=f"离岸ETF 20日 {_fmt_metric_inline(metrics, 'offshore_etf_20d_chg')} | 南向20日 {_fmt_metric_inline(metrics, 'southbound_20d_yi')}",
            threshold_rule="外资主动基金停止流出 + 离岸ETF趋势转强 + ERB持续转正",
            passed=(
                (off_pt.value >= 3.0 and (sb_pt is None or not sb_pt.available or sb_pt.value > 200.0))
                if (off_pt and off_pt.available)
                else None
            ),
            as_of=off_pt.evidence.as_of if off_pt else "-",
            source_name=off_pt.evidence.source_name if off_pt else "东方财富美股/港股通",
            source_url=off_pt.evidence.source_url if off_pt else "https://data.eastmoney.com/hsgt/index.html",
        )
    )
    return checks


def evaluate_framework_report(
    *,
    generated_at: datetime,
    trigger_label: str,
    indices: list[IndexSnapshot],
    etf_flows: list[EtfFlowItem],
    top_industries: list[IndustryShareItem],
    metrics: dict[str, MetricPoint],
    policy_news: list,
    institution_news: list,
    warnings: list[str],
) -> FrameworkReport:
    """将全量实时指标输入双面评分卡，生成完整的结构化打分报告。"""
    bottom_card = score_bottom_card(metrics)
    top_card = score_top_card(metrics, indices)
    position_plan = map_position_blueprint(bottom_card, top_card, metrics)
    hk_sniper = evaluate_hk_sniper_switch(metrics)
    paradigm_checks = build_paradigm_checks(metrics)

    return FrameworkReport(
        generated_at=generated_at,
        trigger_label=trigger_label,
        bottom_card=bottom_card,
        top_card=top_card,
        position_plan=position_plan,
        hk_sniper=hk_sniper,
        indices=indices,
        etf_flows=etf_flows,
        top_industries=top_industries,
        metrics=metrics,
        paradigm_checks=paradigm_checks,
        policy_news=policy_news,
        institution_news=institution_news,
        warnings=warnings,
    )
