"""《低β时代个人“无KPI·买低卖高”中国权益框架 V3.1》核心量化评分引擎。

核心升级（V2.1 -> V3.0）：
1. 红利压舱石专属股息率引擎（红利低波100 & 南方标普红利50）：以股息率与“股息−10Y国债硬利差”为核心锚，
   叠加容量拥挤防线（防范大资金把 6% 买成 2%、把低波买成高波）。
2. 进攻资产多维统一评估矩阵（中证A500 主攻 + 沪深300/中证500/创业板/科创50/恒指/恒科）：
   统一按「历史估值分位(防PE/PB背离陷阱) × 企业盈利改善 × 宏观政策流动性 × 情绪拥挤度」四维打分，
   并独立计算牛市撤退压力，实现单资产“熊市布局 / 牛市分批撤退”。
3. 修正逃顶 T1 缩量低位误报漏洞，并引入个人投资者“无KPI不对称阶梯撤退”铁律（A股周期市绝不怕卖飞）。
"""

from __future__ import annotations

import math
import re
from datetime import date, datetime

from .models import (
    DimensionScore,
    DividendAssetScore,
    EtfFlowItem,
    FrameworkReport,
    HkSniperStatus,
    IndexSnapshot,
    IndustryShareItem,
    MetricPoint,
    OffensiveAssetScore,
    ParadigmCheckItem,
    PositionBlueprint,
    ScorecardResult,
)


def _val(metrics: dict[str, MetricPoint], mid: str) -> float | None:
    pt = metrics.get(mid)
    if pt is None or not pt.available or not math.isfinite(pt.value):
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
    """全市场抄底综合评分卡（满分 12 分，6 维度 × 2 分 —— 锚定熊市左侧重击区）。"""
    dims: list[DimensionScore] = []

    # ── B1: ① 校准估值锚（2分，纳入中证全指 + 沪深300 + 中证A500 双核校验） ──
    pe_all = _val(metrics, "csi_all_pe")
    dy_300 = _val(metrics, "hs300_dy")
    erp_300 = _val(metrics, "hs300_erp")
    erp_z = _val(metrics, "hs300_erp_3y_zscore")
    a500_pct = _val(metrics, "csi_a500_pe_hist_pct")
    b1_ids = [
        "csi_all_pe", "csi_a500_pe_ttm", "csi_a500_pe_hist_pct", "csi_a500_erp",
        "hs300_pe", "hs300_dy", "cn10y_yield", "hs300_erp", "hs300_erp_3y_zscore", "hs300_cash_spread",
    ]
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

        a500_seg = (
            f" | A500 PE {_fmt_metric_inline(metrics, 'csi_a500_pe_ttm')}(分位{a500_pct:.0f}%)"
            if a500_pct is not None
            else ""
        )
        b1_summary = (
            f"中证全指PE {_fmt_metric_inline(metrics, 'csi_all_pe')}{a500_seg} | "
            f"300股息 {_fmt_metric_inline(metrics, 'hs300_dy')} | "
            f"300 ERP {_fmt_metric_inline(metrics, 'hs300_erp')} "
            f"(3Y Z={_fmt_metric_inline(metrics, 'hs300_erp_3y_zscore')}) | "
            f"10Y国债 {_fmt_metric_inline(metrics, 'cn10y_yield')}"
        )

    dims.append(
        DimensionScore(
            code="B1",
            name="① 校准估值锚 (全指/A500/300)",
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
        elif (t1 >= 18.0 and (tm >= 40.0 or hb >= 40.0)) or (t1 >= 22.0 and hb >= 0.0):
            b2_score, b2_light = 0.0, "red"
        else:
            b2_score, b2_light = 0.5, "yellow" if hb < 0.0 else "red"
        b2_summary = (
            f"单行业占比 {_fmt_metric_inline(metrics, 'sw1_top1_5d_share')} | "
            f"泛科技TMT {_fmt_metric_inline(metrics, 'sw1_tmt_5d_share')} | "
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
            rule_basis="2分: 单行业成交<10%且TMT<25%且主线乖离<10%；0.5分: 局部集中未完全出清；0分: 高位抱团单行业≥18%且TMT≥40%或乖离≥40%",
            metric_ids=b2_ids,
            missing_metrics=b2_missing,
        )
    )

    # ── B3: ③ 国家队稳市托底（2分，直接对应2026中央经济工作会议“完善资本市场稳定机制”） ──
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
            name="③ 国家队稳市托底 (6大ETF追踪)",
            score=b3_score,
            max_score=2.0,
            light=b3_light,
            summary=b3_summary,
            rule_basis="2分: 核心宽基ETF近2-4周大额净申购(≥+500亿，政策稳市底线显现)；1分: 份额基本持平；0分: 持续净赎回(<-500亿)",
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
            name="④ 情绪冰点 (熊市缩量检验)",
            score=b4_score,
            max_score=2.0,
            light=b4_light,
            summary=b4_summary,
            rule_basis="2分: 情绪温度计≤-0.8且成交地量(≤25%分位)；1.5分: 情绪偏冷(≤-0.5)；0分: 成交活跃/情绪亢奋(>+0.3)",
            metric_ids=b4_ids,
            missing_metrics=b4_missing,
        )
    )

    # ── B5: ⑤ 宏观政策与内外流动性（2分，新增 LPR 与信贷脉冲观测） ─────────
    us10y = _val(metrics, "us10y_yield")
    brent = _val(metrics, "brent_oil")
    scissors = _val(metrics, "m1_m2_scissors")
    dxy = _val(metrics, "dxy_index")
    sb20 = _val(metrics, "southbound_20d_yi")
    lpr1 = _val(metrics, "lpr_1y")
    loan_acc = _val(metrics, "rmb_loan_acc_yoy")
    b5_ids = [
        "us10y_yield",
        "brent_oil",
        "dxy_index",
        "usdcnh",
        "lpr_1y",
        "lpr_5y",
        "shibor_on",
        "hibor_1m",
        "m1_m2_scissors",
        "rmb_loan_acc_yoy",
        "offshore_etf_20d_chg",
    ]
    b5_missing = [m for m in ("us10y_yield", "brent_oil", "m1_m2_scissors") if _val(metrics, m) is None]

    sub5 = 0.0
    if us10y is not None:
        if us10y <= 4.0:
            sub5 += 0.65
        elif us10y <= 4.5:
            sub5 += 0.35
    if brent is not None:
        if brent <= 78.0:
            sub5 += 0.45
        elif brent <= 88.0:
            sub5 += 0.20
    if scissors is not None:
        if scissors >= -1.0:
            sub5 += 0.45
        elif scissors >= -3.5:
            sub5 += 0.20
    if dxy is not None or sb20 is not None:
        if (dxy is None or dxy < 103.0) and (sb20 is None or sb20 > 200.0):
            sub5 += 0.25
        elif (dxy is not None and dxy <= 106.0) or (sb20 is not None and sb20 > 0):
            sub5 += 0.15
    # 国内利率与信贷脉冲（低LPR+信用扩张则加分；若信贷深收缩则反映实体融资需求偏弱）
    if lpr1 is not None or loan_acc is not None:
        if (lpr1 is not None and lpr1 <= 3.2) and (loan_acc is None or loan_acc >= 0.0):
            sub5 += 0.20
        elif lpr1 is not None and lpr1 <= 3.2 and (loan_acc is not None and loan_acc >= -15.0):
            sub5 += 0.10

    b5_score = _round_half(sub5, 0.0, 2.0)
    b5_light = "green" if b5_score >= 1.5 else ("yellow" if b5_score >= 1.0 else "red")
    dom_seg = (
        f" | LPR1Y {_fmt_metric_inline(metrics, 'lpr_1y')} / 贷款累计 {_fmt_metric_inline(metrics, 'rmb_loan_acc_yoy')}"
        if (lpr1 is not None or loan_acc is not None)
        else ""
    )
    b5_summary = (
        f"美债10Y {_fmt_metric_inline(metrics, 'us10y_yield')} | "
        f"原油 {_fmt_metric_inline(metrics, 'brent_oil')} | "
        f"M1-M2 {_fmt_metric_inline(metrics, 'm1_m2_scissors')}{dom_seg} | "
        f"DXY {_fmt_metric_inline(metrics, 'dxy_index')}"
    )
    dims.append(
        DimensionScore(
            code="B5",
            name="⑤ 宏观政策与内外流动性",
            score=b5_score,
            max_score=2.0,
            light=b5_light,
            summary=b5_summary,
            rule_basis="2分: 美债≤4.0%+油价≤$78+M1-M2改善+国内宽货币宽信用；1分: 宽货币未宽信用/外紧内松；0-0.5分: 美债>4.75%+信贷收缩逆风",
            metric_ids=b5_ids,
            missing_metrics=b5_missing,
        )
    )

    # ── B6: ⑥ 真实业绩与现金流质量（2分，正式财报扣非/现金流/防白条优先 + 宏观景气交叉验证） ──
    pmi = _val(metrics, "pmi_mfg")
    retail = _val(metrics, "retail_yoy")
    pred_rate = _val(metrics, "earnings_positive_rate")
    ppi = _val(metrics, "ppi_yoy")
    cpi = _val(metrics, "cpi_yoy")
    nom_gdp = _val(metrics, "gdp_nominal_yoy")
    corp_dpn = _val(metrics, "corp_dpn_yoy_med")
    corp_dpn_pos = _val(metrics, "corp_dpn_pos_ratio")
    corp_ocf_np = _val(metrics, "corp_ocf_np_ratio")
    corp_fcf_np = _val(metrics, "corp_fcf_np_ratio")
    corp_ar_gap = _val(metrics, "corp_ar_rev_gap")

    has_corp_filings = any(x is not None for x in (corp_dpn, corp_ocf_np, corp_fcf_np, corp_ar_gap))
    b6_ids = [
        "corp_dpn_yoy_med", "corp_dpn_pos_ratio", "corp_ocf_np_ratio", "corp_fcf_np_ratio",
        "corp_ar_yoy_med", "corp_ar_rev_gap", "corp_dso_days", "corp_dpo_days",
        "pmi_mfg", "pmi_non_mfg", "ppi_yoy", "cpi_yoy", "retail_yoy",
        "gdp_real_yoy", "gdp_nominal_yoy", "earnings_positive_rate",
    ]
    b6_missing = [m for m in ("pmi_mfg", "retail_yoy", "earnings_positive_rate") if _val(metrics, m) is None]

    sub6 = 0.0
    if has_corp_filings:
        # 1) 正式财报真盈利 + 真现金 + 防白条（占 1.30 / 2.0 分，杜绝仅看小样本业绩预告失真）
        if corp_dpn is not None:
            if corp_dpn >= 10.0:
                sub6 += 0.45
            elif corp_dpn >= 5.0:
                sub6 += 0.30
            elif corp_dpn >= 0.0:
                sub6 += 0.15
        if corp_dpn_pos is not None:
            if corp_dpn_pos >= 60.0:
                sub6 += 0.25
            elif corp_dpn_pos >= 50.0:
                sub6 += 0.15
        if corp_ocf_np is not None:
            if corp_ocf_np >= 1.2 and (corp_fcf_np is None or corp_fcf_np >= 0.50):
                sub6 += 0.45
            elif corp_ocf_np >= 1.0 and (corp_fcf_np is None or corp_fcf_np >= 0.30):
                sub6 += 0.30
            elif corp_ocf_np >= 0.85:
                sub6 += 0.15
        if corp_ar_gap is not None:
            if corp_ar_gap <= 0.0:
                sub6 += 0.15
            elif corp_ar_gap >= 5.0:
                sub6 -= 0.35
            elif corp_ar_gap >= 2.5:
                sub6 -= 0.20
        # 2) 宏观高频景气（占 0.70 / 2.0 分）
        if pmi is not None:
            if pmi >= 50.5:
                sub6 += 0.25
            elif pmi >= 49.8:
                sub6 += 0.15
        if retail is not None:
            if retail >= 5.0:
                sub6 += 0.20
            elif retail >= 2.5:
                sub6 += 0.10
        if ppi is not None and cpi is not None:
            if cpi >= 1.0 and 0.0 <= ppi <= 4.0:
                sub6 += 0.15
            elif not (ppi >= 5.0 and cpi < 1.0) and not (ppi < -2.0 and cpi <= 0.2):
                sub6 += 0.08
        if nom_gdp is not None:
            if nom_gdp >= 6.0:
                sub6 += 0.10
            elif nom_gdp >= 5.0:
                sub6 += 0.05
    else:
        if pmi is not None:
            if pmi >= 50.5:
                sub6 += 0.55
            elif pmi >= 49.8:
                sub6 += 0.30
        if retail is not None:
            if retail >= 5.0:
                sub6 += 0.45
            elif retail >= 2.5:
                sub6 += 0.25
        pred_pt = metrics.get("earnings_positive_rate")
        pred_small_sample = bool(pred_pt and pred_pt.note == "voluntary_small_sample")
        if pred_rate is not None:
            if pred_small_sample:
                sub6 += 0.30 if pred_rate >= 55.0 else 0.15
            elif pred_rate >= 60.0:
                sub6 += 0.55
            elif pred_rate >= 45.0:
                sub6 += 0.30
        if ppi is not None and cpi is not None:
            if cpi >= 1.0 and 0.0 <= ppi <= 4.0:
                sub6 += 0.30
            elif not (ppi >= 5.0 and cpi < 1.0) and not (ppi < -2.0 and cpi <= 0.2):
                sub6 += 0.15
        if nom_gdp is not None:
            if nom_gdp >= 6.5:
                sub6 += 0.20
            elif nom_gdp >= 5.2:
                sub6 += 0.10

    b6_score = _round_half(sub6, 0.0, 2.0)
    b6_light = "green" if b6_score >= 1.5 else ("yellow" if b6_score >= 1.0 else "red")
    gdp_seg = f" | 名义GDP {_fmt_metric_inline(metrics, 'gdp_nominal_yoy')}" if nom_gdp is not None else ""
    if has_corp_filings:
        b6_summary = (
            f"扣非净利中位 {_fmt_metric_inline(metrics, 'corp_dpn_yoy_med')} "
            f"(正增 {_fmt_metric_inline(metrics, 'corp_dpn_pos_ratio')}) | "
            f"净现比 {_fmt_metric_inline(metrics, 'corp_ocf_np_ratio')} / "
            f"FCF/净利 {_fmt_metric_inline(metrics, 'corp_fcf_np_ratio')} | "
            f"白条剪刀差 {_fmt_metric_inline(metrics, 'corp_ar_rev_gap')} | "
            f"PMI {_fmt_metric_inline(metrics, 'pmi_mfg')} | 社零 {_fmt_metric_inline(metrics, 'retail_yoy')}{gdp_seg}"
        )
    else:
        b6_summary = (
            f"制造业PMI {_fmt_metric_inline(metrics, 'pmi_mfg')} | "
            f"社零 {_fmt_metric_inline(metrics, 'retail_yoy')}{gdp_seg} | "
            f"PPI {_fmt_metric_inline(metrics, 'ppi_yoy')} / CPI {_fmt_metric_inline(metrics, 'cpi_yoy')} | "
            f"预喜率 {_fmt_metric_inline(metrics, 'earnings_positive_rate')}"
        )
    dims.append(
        DimensionScore(
            code="B6",
            name="⑥ 真实业绩与现金流质量 (防白条)",
            score=b6_score,
            max_score=2.0,
            light=b6_light,
            summary=b6_summary,
            rule_basis="2分: 扣非净利中位≥+5%+广度≥60%+净现比≥1.2x且FCF/净利≥0.5x+白条未恶化+PMI扩张；0.5-1分: 盈利微增但FCF偏薄/白条剪刀差扩大；0分: 盈利下滑且应收膨胀",
            metric_ids=b6_ids,
            missing_metrics=b6_missing,
        )
    )

    total = round(sum(d.score for d in dims), 1)
    if total >= 9.5:
        label, color = "极度恐慌熊市底（无KPI满格重击布局）", "#15803d"
    elif total >= 8.0:
        label, color = "熊市左侧布局区（分3-4批建仓进攻资产）", "#16a34a"
    elif total >= 6.5:
        label, color = "左侧试探定投区（仅小批试探，严守主子弹）", "#d97706"
    else:
        label, color = "磨底守子弹期（重红利+短债，不追高进攻仓）", "#475569"

    return ScorecardResult(
        card_type="bottom",
        title="全市场抄底综合评分卡（满分 12 分）",
        total_score=total,
        max_score=12.0,
        signal_label=label,
        signal_color=color,
        dimensions=dims,
    )


CROWD_LIMITS = {"sw1_top1_5d_share": 18.0, "sw1_tmt_5d_share": 40.0, "hot_mainline_ma250_bias": 40.0}


def _crowded_metrics(metrics: dict[str, MetricPoint]) -> list[str]:
    return [key for key, limit in CROWD_LIMITS.items() if (value := _val(metrics, key)) is not None and value > limit]


def score_top_card(
    metrics: dict[str, MetricPoint],
    indices: list[IndexSnapshot],
) -> ScorecardResult:
    """全市场逃顶综合评分卡（满分 12 分，修复低位缩量误报 + 个人无KPI不怕卖飞阶梯撤退）。"""
    dims: list[DimensionScore] = []
    idx_by_code = {x.code: x for x in indices}
    hs300 = idx_by_code.get("000300")
    csi_all = idx_by_code.get("000985")
    a500 = idx_by_code.get("000510")

    # ── T1: ① 高频筹码极度拥挤（3分·核心；区分高位放量抱团 vs 低位缩量集中） ──
    top1_5d = _val(metrics, "sw1_top1_5d_share")
    tmt_5d = _val(metrics, "sw1_tmt_5d_share")
    hot_bias = _val(metrics, "hot_mainline_ma250_bias")
    turn_pct = _val(metrics, "ashare_turnover_250d_pct")
    sent_idx = _val(metrics, "sentiment_index")
    t1_ids = ["sw1_top1_5d_share", "sw1_tmt_5d_share", "hot_mainline_ma250_bias",
              "ashare_turnover_250d_pct", "sentiment_index"]
    t1_missing = [m for m in ("sw1_top1_5d_share", "sw1_tmt_5d_share") if _val(metrics, m) is None]

    if top1_5d is None and tmt_5d is None and hot_bias is None:
        t1_score, t1_light = 0.0, "neutral"
        t1_summary = "拥挤度代理暂缺"
    else:
        high_share = (top1_5d is not None and top1_5d > 18.0) or (tmt_5d is not None and tmt_5d > 40.0)
        extreme_bias = hot_bias is not None and hot_bias > 40.0
        # 校验是否处于高位/放量环境（避免全市场地量缩量 + 主线跌破年线下方时误触发3/3牛市逃顶红灯）
        heated_context = (
            (hot_bias is None or hot_bias >= 15.0)
            or (turn_pct is not None and turn_pct >= 60.0)
            or (sent_idx is not None and sent_idx >= 0.20)
        )
        frozen_low = (hot_bias is not None and hot_bias < 0.0) and (turn_pct is not None and turn_pct < 35.0)

        red = extreme_bias or (high_share and heated_context)
        yellow_heated = (
            (top1_5d is not None and top1_5d >= 14.0)
            or (tmt_5d is not None and tmt_5d >= 32.0)
            or (hot_bias is not None and hot_bias >= 30.0)
        )

        if red:
            t1_score, t1_light = 3.0, "red"
            ctx_note = "高位/放量抱团满灯！"
        elif frozen_low and (high_share or (tmt_5d is not None and tmt_5d >= 35.0)):
            t1_score, t1_light = 1.0, "yellow"
            ctx_note = "缩量低位结构偏集中(非牛市高位抱团，降格黄灯)"
        elif yellow_heated:
            t1_score, t1_light = 1.5, "yellow"
            ctx_note = "局部拥挤升温"
        else:
            t1_score, t1_light = 0.0, "green"
            ctx_note = "筹码结构温和"

        t1_summary = (
            f"单行业占比 {_fmt_metric_inline(metrics, 'sw1_top1_5d_share')} (红线>18%) | "
            f"TMT {_fmt_metric_inline(metrics, 'sw1_tmt_5d_share')} (红线>40%) | "
            f"主线MA250乖离 {_fmt_metric_inline(metrics, 'hot_mainline_ma250_bias')} (红线>+40%) · {ctx_note}"
        )

    dims.append(
        DimensionScore(
            code="T1",
            name="① 高位筹码极度拥挤 (核心)",
            score=t1_score,
            max_score=3.0,
            light=t1_light,
            summary=t1_summary,
            rule_basis="红灯3分: 主线乖离>+40% 或 (单行业>18%/TMT>40% 且 处于高位/放量环境)；缩量跌破年线仅记1.0分黄灯防误报",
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
            rule_basis="红灯3分: 核心宽基ETF连续4-6周大额净赎回(>800亿)；黄灯1.5分: 停止申购并出现净赎回(>150-300亿)",
            metric_ids=t2_ids,
            missing_metrics=t2_missing,
        )
    )

    # ── T3: ③ 估值赔率恶化（2分，联动全指PE + A500/300分位） ──────────────
    pe_all = _val(metrics, "csi_all_pe")
    erp_pct = _val(metrics, "hs300_erp_3y_pct")
    a500_pe_pct = _val(metrics, "csi_a500_pe_hist_pct")
    gain60 = csi_all.gain_60d_pct if csi_all else (a500.gain_60d_pct if a500 else None)
    hs300_px = hs300.price if hs300 else None
    t3_ids = ["csi_all_pe", "csi_a500_pe_hist_pct", "hs300_erp_3y_pct", "hs300_erp_3y_zscore"]
    t3_missing = [m for m in ("csi_all_pe",) if _val(metrics, m) is None]

    if pe_all is None and erp_pct is None:
        t3_score, t3_light = 0.0, "neutral"
        t3_summary = "估值赔率数据暂缺"
    else:
        red3 = (
            ((pe_all is not None and pe_all >= 20.2) or (gain60 is not None and gain60 >= 25.0))
            and (erp_pct is None or erp_pct < 20.0)
        ) or (pe_all is not None and pe_all >= 21.5) or (a500_pe_pct is not None and a500_pe_pct >= 88.0 and (pe_all or 0.0) >= 20.0)
        yellow3 = (
            (pe_all is not None and pe_all >= 19.0)
            or (hs300_px is not None and hs300_px >= 4500.0)
            or (erp_pct is not None and erp_pct < 35.0)
            or (a500_pe_pct is not None and a500_pe_pct >= 75.0)
        )
        if red3:
            t3_score, t3_light = 2.0, "red"
        elif yellow3:
            t3_score, t3_light = 1.0, "yellow"
        else:
            t3_score, t3_light = 0.0, "green"
        t3_summary = (
            f"中证全指PE {_fmt_metric_inline(metrics, 'csi_all_pe')} (红线≥20.2x) | "
            f"A500 PE分位 {_fmt_metric_inline(metrics, 'csi_a500_pe_hist_pct')} | "
            f"3Y ERP分位 {_fmt_metric_inline(metrics, 'hs300_erp_3y_pct')} (红线<20%)"
        )

    dims.append(
        DimensionScore(
            code="T3",
            name="③ 估值赔率恶化",
            score=t3_score,
            max_score=2.0,
            light=t3_light,
            summary=t3_summary,
            rule_basis="红灯2分: 全指PE≥20.2x(或60日急拉>25%)且3Y ERP分位<20%；黄灯1分: 全指PE≥19.0x或A500 PE分位≥75%",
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
            f"原油 {_fmt_metric_inline(metrics, 'brent_oil')} (警戒>$95) | "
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
    spread_20 = _val(metrics, "small_vs_div_20d_spread")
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
    broken_ma20 = bool(
        (hs300 and hs300.below_ma20)
        or (csi_all and csi_all.below_ma20)
        or (a500 and a500.below_ma20)
    )
    resonance = (t1_score >= 3.0) and (t2_score >= 3.0) and broken_ma20
    resonance_detail = ""
    if resonance:
        resonance_detail = "已触发三重红灯共振：①高位拥挤满灯(3/3) + ②国家队大额撤退满灯(3/3) + 宽基跌破20日均线！立即执行清仓铁律！"
    elif t1_score >= 3.0:
        resonance_detail = (
            f"单核警示：①高位筹码拥挤已满灯(3/3)，但②国家队撤退({t2_score:.1f}/3)未满灯；"
            f"当前宽基{'已跌破' if broken_ma20 else '守住'}MA20，严禁追高拥挤板块！"
        )

    # 个人投资者无 KPI 优势：宁可提前分批落袋、绝不担心卖飞（8.0即清仓，5.5起即启动一阶止盈）
    if total >= 8.0 or resonance:
        label, color = "红灯清仓③档（进攻仓 100% 清零，绝不怕卖飞！）", "#b91c1c"
    elif total >= 6.5:
        label, color = "黄灯过热②档（停买并机械减半进攻仓！）", "#d97706"
    elif total >= 5.5:
        label, color = "初热撤退①档（停买，先行兑现 20%–30% 浮盈！）", "#ea580c"
    else:
        label, color = "逃顶未触发（无全面泡沫，严守左侧买低纪律）", "#334155"

    return ScorecardResult(
        card_type="top",
        title="全市场逃顶与无KPI分批撤退评分卡（满分 12 分）",
        total_score=total,
        max_score=12.0,
        signal_label=label,
        signal_color=color,
        dimensions=dims,
        resonance_triggered=resonance,
        resonance_detail=resonance_detail,
    )


def score_dividend_assets(
    metrics: dict[str, MetricPoint],
    indices: list[IndexSnapshot],
) -> list[DividendAssetScore]:
    """红利压舱石专属股息率引擎（红利低波100 & 南方标普红利50 —— 主要看股息率 + 硬利差 + 防容量拥挤）。"""
    idx_by_code = {x.code: x for x in indices}
    cn10y = _val(metrics, "cn10y_yield")

    specs = (
        {
            "code": "930955",
            "etf_code": "515100",
            "prefix": "div100",
            "name": "红利低波100 (930955 / 515100)",
            "dy_id": "div100_dy",
            "spread_id": "div100_spread_cn10y",
            "pe_id": "div100_pe",
            "pb_id": None,
            "pe_5y_id": "div100_pe_5y_pct",
            "dy_basis": "中证指数官方每日 D/P1 (附 D/P2)",
            "metric_ids": [
                "div100_dy", "div100_spread_cn10y", "div100_pe", "div100_pe_5y_pct", "cn10y_yield",
                "div100_dpn_yoy", "div100_ocf_np", "div100_fcf_np", "div100_ar_gap",
            ],
        },
        {
            "code": "515450",
            "etf_code": "515450",
            "prefix": "sp_div50",
            "name": "南方标普红利50 (515450)",
            "dy_id": "sp_div50_dy",
            "spread_id": "sp_div50_spread_cn10y",
            "pe_id": "sp_div50_pe",
            "pb_id": "sp_div50_pb",
            "pe_5y_id": None,
            "dy_basis": "50只全持仓穿透实时加权 TTM 股息率",
            "metric_ids": [
                "sp_div50_dy", "sp_div50_spread_cn10y", "sp_div50_pe", "sp_div50_pb", "cn10y_yield",
                "sp_div50_dpn_yoy", "sp_div50_ocf_np", "sp_div50_fcf_np", "sp_div50_ar_gap",
            ],
        },
    )

    cards: list[DividendAssetScore] = []
    for sp in specs:
        dy = _val(metrics, sp["dy_id"])
        spread = _val(metrics, sp["spread_id"])
        if spread is None and dy is not None and cn10y is not None:
            spread = round(dy - cn10y, 2)
        pe = _val(metrics, sp["pe_id"])
        pb = _val(metrics, sp["pb_id"]) if sp["pb_id"] else None
        pe_5y_pct = _val(metrics, sp["pe_5y_id"]) if sp["pe_5y_id"] else None
        etf_snap = idx_by_code.get(sp["etf_code"])
        bias250 = etf_snap.bias_ma250_pct if etf_snap else None

        px = sp["prefix"]
        dpn_yoy = _val(metrics, f"{px}_dpn_yoy")
        ocf_np = _val(metrics, f"{px}_ocf_np")
        fcf_np = _val(metrics, f"{px}_fcf_np")
        ar_gap = _val(metrics, f"{px}_ar_gap")
        if ocf_np is not None:
            if ocf_np >= 1.1 and (fcf_np is None or fcf_np >= 0.45) and (ar_gap is None or ar_gap < 5.0):
                cash_note = f"非金融成分净现比 {ocf_np:.2f}x / FCF/净利 {fcf_np:.2f}x，分红由真现金扎实兜底。" if fcf_np is not None else f"非金融成分净现比 {ocf_np:.2f}x，分红现金流充沛。"
            elif ocf_np >= 1.0 and (fcf_np is None or fcf_np >= 0.35):
                tail = "（但需留意成分扣非承压或应收偏快）" if ((dpn_yoy is not None and dpn_yoy < -3.0) or (ar_gap is not None and ar_gap >= 4.0)) else ""
                cash_note = f"非金融成分净现比 {ocf_np:.2f}x / FCF/净利 {fcf_np:.2f}x，分红底座总体稳健{tail}。" if fcf_np is not None else f"非金融成分净现比 {ocf_np:.2f}x，分红底座稳健{tail}。"
            elif ocf_np < 0.85 or (fcf_np is not None and fcf_np < 0.20):
                cash_note = (
                    f"⚠ 非金融成分现金流偏薄（净现比 {ocf_np:.2f}x"
                    + (f" / FCF/净利 {fcf_np:.2f}x" if fcf_np is not None else "")
                    + (f" / 应收剪刀差 {ar_gap:+.1f}pct" if ar_gap is not None else "")
                    + "），关注周期/基建类成分分红可持续性。"
                )
            else:
                cash_note = f"非金融成分净现比 {ocf_np:.2f}x" + (f" / FCF/净利 {fcf_np:.2f}x" if fcf_np is not None else "") + "，分红质量中性。"
        else:
            cash_note = "待季报成分穿透现金流校验。"

        if dy is None:
            cards.append(
                DividendAssetScore(
                    code=sp["code"],
                    name=sp["name"],
                    etf_code=sp["etf_code"],
                    dividend_yield=None,
                    dy_basis=sp["dy_basis"],
                    spread_vs_cn10y=None,
                    pe=pe,
                    pb=pb,
                    pe_5y_pct=pe_5y_pct,
                    bias_ma250_pct=bias250,
                    score=0.0,
                    light="neutral",
                    zone_label="股息率暂缺（保守观察）",
                    suggested_action="数据源暂缺，暂维持既有底仓，不新增操作。",
                    capacity_warning="待数据恢复后核验股息率。",
                    metric_ids=sp["metric_ids"],
                    dpn_yoy=dpn_yoy,
                    ocf_np_ratio=ocf_np,
                    fcf_np_ratio=fcf_np,
                    ar_rev_gap=ar_gap,
                    cash_backing_note=cash_note,
                )
            )
            continue

        # 1) 绝对股息率得分 (0–5.0 分，权重 50%：红利压舱石第一铁锚)
        if dy >= 6.0:
            dy_sc = 5.0
        elif dy >= 5.5:
            dy_sc = 4.5
        elif dy >= 5.0:
            dy_sc = 4.0
        elif dy >= 4.5:
            dy_sc = 3.2
        elif dy >= 4.0:
            dy_sc = 2.2
        elif dy >= 3.5:
            dy_sc = 1.2
        else:
            dy_sc = 0.3

        # 2) 股息率 − 10Y国债硬利差得分 (0–3.5 分，权重 35%：低利率金融抑制下的现金流优势)
        if spread is None:
            sp_sc = 1.75
        elif spread >= 4.2:
            sp_sc = 3.5
        elif spread >= 3.5:
            sp_sc = 3.0
        elif spread >= 2.8:
            sp_sc = 2.4
        elif spread >= 2.2:
            sp_sc = 1.5
        elif spread >= 1.6:
            sp_sc = 0.7
        else:
            sp_sc = 0.0

        # 3) 价格偏离与拥挤度防线 (0–1.5 分，权重 15%：防范低波变高波)
        if bias250 is None:
            crowd_sc = 0.9
        elif bias250 <= 0.0:
            crowd_sc = 1.5
        elif bias250 <= 8.0:
            crowd_sc = 1.2
        elif bias250 <= 15.0:
            crowd_sc = 0.8
        elif bias250 <= 25.0:
            crowd_sc = 0.4
        else:
            crowd_sc = 0.0

        total_sc = round(min(10.0, dy_sc + sp_sc + crowd_sc), 1)

        # 按股息率 + 硬利差主导分档（严格契合“红利只盯股息率，防大资金把6%买成2%”）
        if dy < 3.5 or (spread is not None and spread < 2.0):
            light = "red"
            zone = "低息拥挤撤退区（防低波变高波）"
            action = "股息率已被大资金买薄至危险区！立即停止买入并分批止盈减半以上，转回中短债等待回调。"
        elif dy < 4.5 or (spread is not None and spread < 2.5):
            light = "yellow"
            zone = "偏贵停买 / 超配兑现区"
            action = "股息率低于 4.5% 舒适线，停止新增资金；若红利占比超配，可逢急拉分批兑现部分筹码回短债。"
        elif dy >= 5.5 or (dy >= 5.2 and spread is not None and spread >= 3.8):
            light = "green"
            zone = "高息黄金建仓区（个人小资金绿洲）"
            action = "高股息 + 高硬利差双击！发挥个人无体量包袱优势，分 2–3 批重仓配满红利底仓，稳吃复利现金流。"
        else:
            light = "green"
            zone = "舒适持有 / 逢跌定投区"
            action = "股息率站稳 4.5%+ 且硬利差丰厚，坚定作为核心压舱石持有并分红再投；急拉不追，回踩年线/股息冲上5%再加仓。"

        # 容量与拥挤度风险提示
        warns: list[str] = []
        if dy < 4.0:
            warns.append(f"股息率已降至 {dy:.2f}%，警惕大资金拥挤吞噬红利阿尔法")
        if bias250 is not None and bias250 >= 15.0:
            warns.append(f"相对MA250乖离 {bias250:+.1f}% 偏高，切忌追涨")
        if pe_5y_pct is not None and pe_5y_pct >= 80.0:
            warns.append(f"5年PE分位 {pe_5y_pct:.0f}% 偏高（系低利率+分红率抬升所致，仍以股息率≥4.5%为核心防线，但严防急涨透支）")
        if ocf_np is not None and (ocf_np < 0.85 or (fcf_np is not None and fcf_np < 0.20)):
            warns.append(f"非金融成分自由现金流偏弱(OCF/NP {ocf_np:.2f}x, FCF/NP {fcf_np:.2f}x)，防白条/低现分红陷阱" if fcf_np is not None else f"非金融成分净现比偏低({ocf_np:.2f}x)")
        elif ar_gap is not None and ar_gap >= 5.0:
            warns.append(f"非金融成分应收−营收剪刀差 {ar_gap:+.1f}pct 偏大，注意产业链回款节奏")
        cap_warn = "；".join(warns) if warns else "容量拥挤度温和，个人体量可从容持有/定投。"

        cards.append(
            DividendAssetScore(
                code=sp["code"],
                name=sp["name"],
                etf_code=sp["etf_code"],
                dividend_yield=dy,
                dy_basis=sp["dy_basis"],
                spread_vs_cn10y=spread,
                pe=pe,
                pb=pb,
                pe_5y_pct=pe_5y_pct,
                bias_ma250_pct=bias250,
                score=total_sc,
                score_parts={"yield": dy_sc, "spread": sp_sc, "crowding": crowd_sc},
                light=light,
                zone_label=zone,
                suggested_action=action,
                capacity_warning=cap_warn,
                metric_ids=sp["metric_ids"],
                dpn_yoy=dpn_yoy,
                ocf_np_ratio=ocf_np,
                fcf_np_ratio=fcf_np,
                ar_rev_gap=ar_gap,
                cash_backing_note=cash_note,
            )
        )
    return cards


# 页面与评分器共用各维度的分值上限，分项已经计入权重。
BUY_LIMITS = {"earnings": 4.0, "valuation": 2.5, "liquidity": 2.0, "crowding": 1.5}


def _points(rows):
    # 保留 V3.1 的逐项累加顺序，避免边界读数因浮点求和方式不同而改变。
    total = 0.0
    for row in rows:
        total += row["points"]
    return total


def _component(label, value, unit, points, maximum, rule, source=""):
    return {"label": label, "value": value, "unit": unit, "points": points,
            "max": maximum, "rule": rule, "source": source}


def _earnings_parts(dpn, ocf, fcf, gap, roe, b6, gdp, sources):
    """同一组分档既用于打分，也用于生成可核对的命中条件。"""
    rows = []

    def tier(label, value, unit, levels, otherwise, default, source, *, lower_better=False):
        points = otherwise
        sign = "≤" if lower_better else "≥"
        last = ">" if lower_better else "<"
        rule = f"{last} {levels[-1][0]:g}{unit}"
        if value is None:
            rule = "缺数，按模型默认分"
            points = default
        else:
            for i, (limit, score) in enumerate(levels):
                if (value <= limit if lower_better else value >= limit):
                    rule = f"{sign} {limit:g}{unit}"
                    if i:
                        previous = levels[i - 1][0]
                        rule = (f"{previous:g} < 读数 ≤ {limit:g}{unit}" if lower_better
                                else f"{limit:g} ≤ 读数 < {previous:g}{unit}")
                    points = score
                    break
        rows.append(_component(label, value, unit, points, levels[0][1], rule, source))

    filings = any(v is not None for v in (dpn, ocf, fcf, gap))
    if filings:
        tier("扣非净利同比", dpn, "%", [(15, 1.30), (8, 1.05), (3, .75), (0, .45), (-5, .20)],
             0, .45, sources[0])
        tier("经营现金流 / 净利", ocf, "倍", [(1.2, .65), (1, .45), (.8, .25), (.5, .10)],
             0, .25, sources[1])
        tier("自由现金流 / 净利", fcf, "倍", [(.55, .60), (.35, .42), (.15, .22), (0, .08)],
             -.20, .20, sources[2])
        tier("应收与营收增速差", gap, "个百分点", [(0, .45), (2, .25), (3.5, 0), (5, -.30)],
             -.65, 0, sources[3], lower_better=True)
        tier("净资产收益率 ROE", roe, "%", [(13, .50), (10, .38), (8, .25), (5, .12)], 0, .32, "指数")
    b6_max = .35 if filings else 2.50
    rows.append(_component("市场盈利 B6", b6, "分", b6 / 2 * b6_max, b6_max,
                           f"B6 ÷ 2 × {b6_max:g}", "市场机会"))
    if filings:
        tier("名义 GDP 同比", gdp, "%", [(6, .15), (5, .08), (4.8, 0)], -.08, 0, "宏观")
    else:
        tier("名义 GDP 同比", gdp, "%", [(6.5, .45), (5.2, .25), (4.8, 0)], -.20, 0, "宏观")
        tier("净资产收益率 ROE", roe, "%", [(13, 1.05), (10, .70), (8, .45)], .15, .55, "指数")
    return rows


def score_offensive_assets(
    metrics: dict[str, MetricPoint],
    indices: list[IndexSnapshot],
    bottom_card: ScorecardResult,
    top_card: ScorecardResult,
) -> list[OffensiveAssetScore]:
    """进攻资产多维统一打分矩阵（业绩与现金流质量优先 · 抗缺做空市场纯多头情绪失真）。

    因 A 股缺乏美股式做空机制，估值(PE/PB)容易过度反映多头情绪且定价不够充分，故权重明确向真实业绩倾斜：
    ① 真实业绩与现金流质量 (4.0, #1 核心权重：扣非增速 + 净现比/FCF + 防白条剪刀差 + ROE)
    ② 历史估值分位与安全边际 (2.5, 降权防单纯“低PE陷阱”或“纯情绪拔估值”)
    ③ 宏观政策与内外流动性 (2.0)
    ④ 情绪出清与低拥挤安全边际 (1.5)
    """
    idx_by_code = {x.code: x for x in indices}
    dim_b = {d.code: d.score for d in bottom_card.dimensions}
    b2_sc = dim_b.get("B2", 0.0)
    b3_sc = dim_b.get("B3", 0.0)
    b4_sc = dim_b.get("B4", 0.0)
    b5_sc = dim_b.get("B5", 0.0)
    b6_sc = dim_b.get("B6", 0.0)

    cn10y = _val(metrics, "cn10y_yield")
    lpr1 = _val(metrics, "lpr_1y")
    shibor = _val(metrics, "shibor_on")
    scissors = _val(metrics, "m1_m2_scissors")
    loan_acc = _val(metrics, "rmb_loan_acc_yoy")
    nom_gdp = _val(metrics, "gdp_nominal_yoy")
    tmt_5d = _val(metrics, "sw1_tmt_5d_share")
    hibor_1m = _val(metrics, "hibor_1m")
    sb20 = _val(metrics, "southbound_20d_yi")
    ah_idx = _val(metrics, "hsahp_index")

    # 全A非金融核心龙头正式财报基线（用于未直接穿透成分股的港股/缺测回退）
    mkt_dpn = _val(metrics, "corp_dpn_yoy_med")
    mkt_ocf_np = _val(metrics, "corp_ocf_np_ratio")
    mkt_fcf_np = _val(metrics, "corp_fcf_np_ratio")
    mkt_ar_gap = _val(metrics, "corp_ar_rev_gap")

    # 沪深300综合长周期估值分位（作为中证A500全发布期历史分位的长周期交叉校准锚）
    hs300_pe_pct = _val(metrics, "hs300_pe_pct")
    hs300_pb_pct = _val(metrics, "hs300_pb_pct")
    hs300_blend_pct: float | None = None
    if hs300_pe_pct is not None and hs300_pb_pct is not None:
        hs300_blend_pct = 0.60 * hs300_pe_pct + 0.40 * hs300_pb_pct
    elif hs300_pe_pct is not None:
        hs300_blend_pct = hs300_pe_pct

    asset_specs = (
        {
            "code": "000510",
            "name": "中证A500",
            "tier": "核心宽基(主攻)",
            "region": "A_CORE",
            "fund_prefix": "csi_a500",
            "pe_id": "csi_a500_pe_ttm",
            "pe_fallback_id": "csi_a500_pe",
            "pe_pct_id": "csi_a500_pe_hist_pct",
            "pb_id": None,
            "pb_pct_id": None,
            "erp_id": "csi_a500_erp",
            "roe_id": None,
            "metric_ids": [
                "csi_a500_dpn_yoy", "csi_a500_ocf_np", "csi_a500_fcf_np", "csi_a500_ar_gap",
                "csi_a500_pe_ttm", "csi_a500_pe_hist_pct", "csi_a500_erp", "csi_a500_dy", "hs300_pe_pct", "hs300_pb_pct",
            ],
        },
        {
            "code": "000300",
            "name": "沪深300",
            "tier": "核心宽基",
            "region": "A_CORE",
            "fund_prefix": "hs300",
            "pe_id": "hs300_pe",
            "pe_fallback_id": None,
            "pe_pct_id": "hs300_pe_pct",
            "pb_id": "hs300_pb",
            "pb_pct_id": "hs300_pb_pct",
            "erp_id": "hs300_erp",
            "roe_id": "hs300_roe",
            "metric_ids": [
                "hs300_dpn_yoy", "hs300_ocf_np", "hs300_fcf_np", "hs300_ar_gap",
                "hs300_pe", "hs300_pe_pct", "hs300_pb", "hs300_pb_pct", "hs300_erp", "hs300_roe",
            ],
        },
        {
            "code": "000905",
            "name": "中证500",
            "tier": "中盘弹性",
            "region": "A_MID",
            "fund_prefix": "csi500",
            "pe_id": "csi500_pe",
            "pe_fallback_id": None,
            "pe_pct_id": "csi500_pe_pct",
            "pb_id": "csi500_pb",
            "pb_pct_id": "csi500_pb_pct",
            "erp_id": None,
            "roe_id": "csi500_roe",
            "metric_ids": [
                "csi500_dpn_yoy", "csi500_ocf_np", "csi500_fcf_np", "csi500_ar_gap",
                "csi500_pe", "csi500_pe_pct", "csi500_pb", "csi500_pb_pct", "csi500_roe",
            ],
        },
        {
            "code": "399006",
            "name": "创业板指",
            "tier": "成长弹性",
            "region": "A_TECH",
            "fund_prefix": "chinext",
            "pe_id": "chinext_pe",
            "pe_fallback_id": None,
            "pe_pct_id": "chinext_pe_pct",
            "pb_id": "chinext_pb",
            "pb_pct_id": "chinext_pb_pct",
            "erp_id": None,
            "roe_id": "chinext_roe",
            "metric_ids": [
                "chinext_dpn_yoy", "chinext_ocf_np", "chinext_fcf_np", "chinext_ar_gap",
                "chinext_pe", "chinext_pe_pct", "chinext_pb", "chinext_pb_pct", "chinext_roe",
            ],
        },
        {
            "code": "000688",
            "name": "科创50",
            "tier": "硬科技弹性",
            "region": "A_TECH",
            "fund_prefix": "star50",
            "pe_id": "star50_pe",
            "pe_fallback_id": "star50_csi_pe",
            "pe_pct_id": "star50_pe_pct",
            "pb_id": "star50_pb",
            "pb_pct_id": "star50_pb_pct",
            "erp_id": None,
            "roe_id": "star50_roe",
            "metric_ids": [
                "star50_dpn_yoy", "star50_ocf_np", "star50_fcf_np", "star50_ar_gap",
                "star50_pe", "star50_csi_pe", "star50_pe_pct", "star50_pb", "star50_pb_pct", "star50_roe",
            ],
        },
        {
            "code": "HSI",
            "name": "恒生指数",
            "tier": "港股大盘弹性",
            "region": "HK",
            "fund_prefix": None,
            "pe_id": "hsi_pe",
            "pe_fallback_id": None,
            "pe_pct_id": "hsi_pe_pct",
            "pb_id": "hsi_pb",
            "pb_pct_id": "hsi_pb_pct",
            "erp_id": None,
            "roe_id": "hsi_roe",
            "metric_ids": [
                "corp_dpn_yoy_med", "corp_ocf_np_ratio", "corp_fcf_np_ratio", "corp_ar_rev_gap",
                "hsi_pe", "hsi_pe_pct", "hsi_pb", "hsi_pb_pct", "hsi_roe", "hsahp_index", "hibor_1m",
            ],
        },
        {
            "code": "HSTECH",
            "name": "恒生科技",
            "tier": "港股科技弹性",
            "region": "HK",
            "fund_prefix": None,
            "pe_id": "hstech_pe",
            "pe_fallback_id": None,
            "pe_pct_id": "hstech_pe_pct",
            "pb_id": "hstech_pb",
            "pb_pct_id": "hstech_pb_pct",
            "erp_id": None,
            "roe_id": "hstech_roe",
            "metric_ids": [
                "corp_dpn_yoy_med", "corp_ocf_np_ratio", "corp_fcf_np_ratio", "corp_ar_rev_gap",
                "hstech_pe", "hstech_pe_pct", "hstech_pb", "hstech_pb_pct", "hstech_roe", "southbound_20d_yi", "hibor_1m",
            ],
        },
    )

    cards: list[OffensiveAssetScore] = []
    for sp in asset_specs:
        snap = idx_by_code.get(sp["code"])
        pe = _val(metrics, sp["pe_id"])
        if pe is None and sp["pe_fallback_id"]:
            pe = _val(metrics, sp["pe_fallback_id"])
        pe_pct = _val(metrics, sp["pe_pct_id"])
        pb = _val(metrics, sp["pb_id"]) if sp["pb_id"] else None
        pb_pct = _val(metrics, sp["pb_pct_id"]) if sp["pb_pct_id"] else None
        erp = _val(metrics, sp["erp_id"]) if sp["erp_id"] else None
        if erp is None and pe is not None and pe > 0 and cn10y is not None:
            erp = round((100.0 / pe) - cn10y, 2)
        roe = _val(metrics, sp["roe_id"]) if sp["roe_id"] else None
        bias250 = snap.bias_ma250_pct if snap else None
        below_ma20 = snap.below_ma20 if snap else None

        # 提取真实正式财报穿透指标（优先本指数成分穿透，否则回退全A非金融核心龙头基线）
        fp = sp["fund_prefix"]
        idx_dpn = _val(metrics, f"{fp}_dpn_yoy") if fp else None
        idx_ocf = _val(metrics, f"{fp}_ocf_np") if fp else None
        idx_fcf = _val(metrics, f"{fp}_fcf_np") if fp else None
        idx_ar = _val(metrics, f"{fp}_ar_gap") if fp else None
        if any(v is not None for v in (idx_dpn, idx_ocf, idx_fcf, idx_ar)):
            dpn_yoy = idx_dpn if idx_dpn is not None else mkt_dpn
            ocf_np = idx_ocf if idx_ocf is not None else mkt_ocf_np
            fcf_np = idx_fcf if idx_fcf is not None else mkt_fcf_np
            ar_gap = idx_ar if idx_ar is not None else mkt_ar_gap
            earnings_basis = "成分股正式财报穿透"
        elif any(v is not None for v in (mkt_dpn, mkt_ocf_np, mkt_fcf_np, mkt_ar_gap)):
            dpn_yoy, ocf_np, fcf_np, ar_gap = mkt_dpn, mkt_ocf_np, mkt_fcf_np, mkt_ar_gap
            earnings_basis = "全A非金融龙头基线 + 自身ROE"
        else:
            dpn_yoy = ocf_np = fcf_np = ar_gap = None
            earnings_basis = "宏观景气 + ROE代理"

        # ── ① 真实业绩与现金流质量 (0–4.0 分，40% #1 核心权重！) ─────────
        has_real_filings = any(v is not None for v in (dpn_yoy, ocf_np, fcf_np, ar_gap))
        sources = ["成分股" if v is not None else "非金融样本" for v in (idx_dpn, idx_ocf, idx_fcf, idx_ar)]
        earnings = _earnings_parts(dpn_yoy, ocf_np, fcf_np, ar_gap, roe, b6_sc, nom_gdp, sources)
        earn_sc = round(max(0.0, min(BUY_LIMITS["earnings"], _points(earnings))), 2)

        # 生成一目了然的业绩与现金流质量标签
        severe_ar = ar_gap is not None and ar_gap >= 5.0
        weak_cash = (ocf_np is not None and ocf_np < 0.70) or (fcf_np is not None and fcf_np < 0.0)
        if has_real_filings:
            if earn_sc >= 2.8 and not severe_ar and not weak_cash:
                quality_tag = "真业绩 + 真现金"
            elif severe_ar and weak_cash:
                quality_tag = "⚠白条恶化 + 现金流烧钱"
            elif severe_ar:
                quality_tag = "⚠警惕白条膨胀(应收快于营收)"
            elif weak_cash:
                quality_tag = "⚠现金流兑现偏弱(防纸面利润)"
            elif dpn_yoy is not None and dpn_yoy < 0.0:
                quality_tag = "盈利同比承压 · 待基本面拐点"
            else:
                quality_tag = "盈利温和 · 关注FCF与回款"
        else:
            quality_tag = "宏观盈利验证" if earn_sc >= 2.4 else "盈利待财报验证"

        # ── ② 历史估值分位与安全边际 (0–2.5 分，25% — 降权防缺做空市场情绪定价失真) ──
        diverge_flag = False
        if pe_pct is not None and pb_pct is not None:
            if pb_pct - pe_pct >= 35.0:
                # 严防 PE 剔除亏损股/盈利周期底部造成“假便宜”陷阱（如科创50 PB近90%分位而PE仅26%分位）
                eff_pct = round(0.30 * pe_pct + 0.70 * pb_pct, 1)
                diverge_flag = True
            else:
                eff_pct = round(0.60 * pe_pct + 0.40 * pb_pct, 1)
        elif sp["code"] == "000510" and pe_pct is not None:
            # 中证A500 发布期2年+，用 65% 自身全历史分位 + 35% 沪深300长周期综合分位消除短周期偏差
            eff_pct = round(0.65 * pe_pct + 0.35 * hs300_blend_pct, 1) if hs300_blend_pct is not None else pe_pct
        elif pe_pct is not None:
            eff_pct = pe_pct
        elif pb_pct is not None:
            eff_pct = pb_pct
        else:
            eff_pct = None

        if pe_pct is not None and pb_pct is not None:
            pe_weight = 30 if diverge_flag else 60
            blend = f"PE {pe_pct:g} × {pe_weight}% + PB {pb_pct:g} × {100-pe_weight}%"
        elif sp["code"] == "000510" and pe_pct is not None and hs300_blend_pct is not None:
            blend = f"A500 PE {pe_pct:g} × 65% + 沪深300综合分位 {hs300_blend_pct:.2f} × 35%"
        else:
            blend = "仅 PE" if pe_pct is not None else "仅 PB" if pb_pct is not None else "缺数，按模型默认分"
        val_sc, band = .75, ""
        if eff_pct is not None:
            lower = None
            for upper, points in ((15, 1.95), (30, 1.60), (45, 1.25), (60, .80), (75, .45)):
                if eff_pct <= upper:
                    val_sc = points
                    band = f"分位 ≤ {upper}" if lower is None else f"{lower} < 分位 ≤ {upper}"
                    break
                lower = upper
            else:
                val_sc, band = .05, "分位 > 75"
        valuation = [_component("综合估值分位", eff_pct, "", val_sc, 1.95, band, blend)]
        prior = val_sc
        if erp is not None and sp["region"] in ("A_CORE", "HK"):
            if erp >= 6.5:
                val_sc += 0.35
            elif erp >= 5.5:
                val_sc += 0.20
            elif erp < 4.0:
                val_sc -= 0.20
        elif erp is not None and sp["region"] in ("A_MID", "A_TECH"):
            if erp >= 3.0:
                val_sc += 0.22
            elif erp < 1.0:
                val_sc -= 0.20

        large_cap = sp["region"] in ("A_CORE", "HK")
        valuation.append(_component("股债利差 ERP", erp, "%", round(val_sc - prior, 4),
                                    .35 if large_cap else .22,
                                    "≥ 6.5% 加 0.35，≥ 5.5% 加 0.20，< 4% 扣 0.20" if large_cap
                                    else "≥ 3% 加 0.22，< 1% 扣 0.20"))
        prior = val_sc
        if bias250 is not None:
            if bias250 <= -10.0:
                val_sc += 0.25
            elif bias250 <= 0.0:
                val_sc += 0.15
            elif bias250 >= 40.0:
                val_sc -= 0.45
            elif bias250 >= 25.0:
                val_sc -= 0.25
        valuation.append(_component("距 250 日均线", bias250, "%", round(val_sc - prior, 4), .25,
                                    "≤ −10% 加 0.25，≤ 0% 加 0.15，≥ 40% 扣 0.45，≥ 25% 扣 0.25"))
        val_sc = round(max(0.0, min(BUY_LIMITS["valuation"], val_sc)), 2)

        # ③ 每项都保留当期输入和实际贡献，境内政策部分最多计 1.2 分。
        if sp["region"] == "HK":
            liquidity = [
                _component("宏观流动性 B5", b5_sc, "分", b5_sc / 2 * .90, .90, "B5 ÷ 2 × 0.9"),
                _component("月度 HIBOR", hibor_1m, "%", 0 if hibor_1m is None else
                           .35 if hibor_1m <= 3.5 else .20 if hibor_1m <= 4.5 else 0, .35, "≤ 3.5% 加 0.35，≤ 4.5% 加 0.20"),
                _component("南向资金 20 日", sb20, "亿港元", 0 if sb20 is None else
                           .45 if sb20 >= 300 else .25 if sb20 > 0 else 0, .45, "≥ 300 亿加 0.45，其余净流入加 0.25"),
                _component("AH 溢价指数", ah_idx, "点", 0 if ah_idx is None else
                           .30 if ah_idx >= 145 else .15 if ah_idx >= 135 else 0, .30, "≥ 145 加 0.30，≥ 135 加 0.15"),
            ]
        else:
            liquidity = [
                _component("宽基 ETF 申赎 B3", b3_sc, "分", b3_sc / 2 * .65, .65, "B3 ÷ 2 × 0.65"),
                _component("一年期 LPR", lpr1, "%", .20 if lpr1 is not None and lpr1 <= 3.2 else 0, .20, "≤ 3.2%"),
                _component("隔夜 SHIBOR", shibor, "%", .15 if shibor is not None and shibor <= 1.8 else 0, .15, "≤ 1.8%"),
                _component("M1 与 M2 增速差", scissors, "个百分点", 0 if scissors is None else
                           .20 if scissors >= -1 else .08 if scissors >= -3.5 else 0, .20, "≥ −1 加 0.20，≥ −3.5 加 0.08"),
                _component("新增贷款累计同比", loan_acc, "%", 0 if loan_acc is None else
                           .12 if loan_acc >= 0 else -.08 if loan_acc <= -15 else 0, .12, "≥ 0 加分，≤ −15% 扣分"),
            ]
            dom_policy = _points(liquidity)
            capped = min(1.20, max(0.0, dom_policy))
            if capped != dom_policy:
                liquidity.append(_component("境内政策限幅", dom_policy, "分", capped - dom_policy, None, "前五项合计限定在 0 至 1.2 分"))
            liquidity.append(_component("宏观流动性 B5", b5_sc, "分", b5_sc / 2 * .80, .80, "B5 ÷ 2 × 0.8"))
        liq_sc = round(max(0.0, min(BUY_LIMITS["liquidity"], _points(liquidity))), 2)

        # ④ 情绪与拥挤
        crowding = [
            _component("交易情绪 B4", b4_sc, "分", b4_sc / 2 * .75, .75, "B4 ÷ 2 × 0.75"),
            _component("成交分散度 B2", b2_sc, "分", b2_sc / 2 * .75, .75, "B2 ÷ 2 × 0.75"),
        ]
        if sp["region"] == "A_TECH":
            crowding.append(_component("泛科技成交占比", tmt_5d, "%", -.25 if tmt_5d is not None and tmt_5d >= 36 else 0,
                                       0, "≥ 36% 扣 0.25 分"))
        crowd_sc = round(max(0.0, min(BUY_LIMITS["crowding"], _points(crowding))), 2)

        buy_total = round(val_sc + earn_sc + liq_sc + crowd_sc, 1)

        # ── 独立牛市分批撤退压力分 (0–10 分，新增“缺业绩纯多头情绪博傻”惩罚) ─
        val_exit = 0.0
        if eff_pct is not None:
            if eff_pct >= 85.0:
                val_exit = 3.8
            elif eff_pct >= 75.0:
                val_exit = 2.8
            elif eff_pct >= 65.0:
                val_exit = 1.8
            elif eff_pct >= 55.0:
                val_exit = 0.9
        if pb_pct is not None and pb_pct >= 85.0:
            val_exit = max(val_exit, 3.2)

        bias_exit = 0.0
        if bias250 is not None:
            if bias250 >= 40.0:
                bias_exit = 2.5
            elif bias250 >= 25.0:
                bias_exit = 1.8
            elif bias250 >= 15.0:
                bias_exit = 1.0

        mkt_top_exit = (top_card.total_score / 12.0) * 2.5
        trend_exit = 1.0 if ((val_exit >= 1.8 or bias_exit >= 1.5) and below_ma20 is True) else 0.0

        # 反博傻加压：A股缺做空，估值抬升却无真业绩/真现金流支撑时主动提前触发警惕
        weak_fundamentals = (
            earn_sc < 2.0
            or weak_cash
            or severe_ar
            or (dpn_yoy is not None and dpn_yoy < -5.0)
        )
        stretched_price = (
            (eff_pct is not None and eff_pct >= 62.0)
            or (pb_pct is not None and pb_pct >= 75.0)
            or (bias250 is not None and bias250 >= 15.0)
        )
        anti_bubble_flag = False
        bubble_exit = 0.0
        if has_real_filings and weak_fundamentals and stretched_price:
            bubble_exit = 2.2 if (weak_cash and severe_ar) else 1.5
            anti_bubble_flag = True
        elif has_real_filings and weak_fundamentals and (eff_pct is not None and eff_pct >= 45.0):
            bubble_exit = 0.8
            anti_bubble_flag = True

        exit_pressure = round(min(10.0, val_exit + bias_exit + mkt_top_exit + trend_exit + bubble_exit), 1)
        if top_card.resonance_triggered:
            exit_pressure = max(exit_pressure, 8.5)

        # ── 映射个人“无KPI·业绩优先·买低卖高”明确档位 ───────────────────
        earnings_confirmed = earn_sc >= 2.2 and not severe_ar and not weak_cash
        severe_bubble_warn = (
            anti_bubble_flag
            and stretched_price
            and (weak_cash or severe_ar)
        )
        if exit_pressure >= 7.5 or top_card.total_score >= 8.0 or top_card.resonance_triggered:
            light = "red"
            stage = "牛市撤退②档·坚决清仓"
            action = "机械清零该进攻资产回中短债/高息红利！A股缺做空机制、情绪退潮极快，绝不担心卖飞。"
        elif exit_pressure >= 5.0 or top_card.total_score >= 6.5 or (pb_pct is not None and pb_pct >= 85.0) or severe_bubble_warn:
            light = "red" if ((pb_pct is not None and pb_pct >= 85.0) or (weak_cash and severe_ar) or exit_pressure >= 5.5) else "yellow"
            if anti_bubble_flag and top_card.total_score < 5.5:
                stage = "缺业绩支撑·防情绪博傻/逢高兑现"
                action = "价格/估值偏贵但现金流或扣非业绩未跟上！停止追高，浮盈分批兑现 30%–50%，防范无基本面博傻回撤。"
            else:
                stage = "牛市撤退①档·分批兑现" if top_card.total_score >= 5.5 or (bias250 or 0.0) >= 15.0 else "估值偏贵·严禁追高/逢高兑现"
                action = "停止新增买入！有仓位则分批兑现 30%–50% 浮盈，若跌破 MA20 则清零剩余仓位。"
        elif (
            earnings_confirmed
            and (
                (buy_total >= 6.8 and (eff_pct is None or eff_pct <= 40.0))
                or (bottom_card.total_score >= 8.5 and (eff_pct is None or eff_pct <= 48.0))
            )
        ):
            light = "green"
            stage = "熊市黄金布局·业绩估值双击"
            action = "真业绩 + 低分位双击！发挥个人无 KPI 优势，分 3–4 批左侧重仓布局，忽略短期噪音。"
        elif buy_total >= 5.4 and (eff_pct is None or eff_pct <= 52.0):
            if not earnings_confirmed and has_real_filings:
                light = "yellow"
                stage = "仅估值便宜·待业绩现金流验证"
                action = "估值虽不高但现金流/白条质量未达标，防范低估值陷阱！严控仓位，仅极轻仓观察或等待季报改善。"
            else:
                light = "green"
                stage = "左侧试探定投区"
                action = "业绩质量过关且估值具备安全边际，可分批定投收集筹码，保留主子弹等待共振。"
        else:
            light = "yellow"
            stage = "中性观察·严守子弹"
            action = "真实业绩兑现、估值分位与流动性尚未形成高胜率共振，按兵不动，守住短债子弹与红利底仓。"

        # 组装精炼一眼看懂理由（业绩与现金流放最前面！）
        val_parts: list[str] = []
        if dpn_yoy is not None:
            val_parts.append(f"扣非{dpn_yoy:+.1f}%")
        if ocf_np is not None:
            val_parts.append(f"净现比{ocf_np:.2f}x")
        if fcf_np is not None:
            val_parts.append(f"FCF/净利{fcf_np:.2f}x")
        if ar_gap is not None:
            val_parts.append(f"白条剪刀差{ar_gap:+.1f}pct")
        if pe is not None:
            val_parts.append(f"PE {pe:.1f}x" + (f"({pe_pct:.0f}%)" if pe_pct is not None else ""))
        if pb is not None:
            val_parts.append(f"PB {pb:.2f}x" + (f"({pb_pct:.0f}%)" if pb_pct is not None else ""))
        if diverge_flag:
            val_parts.append("⚠PE/PB严重背离(按PB防陷阱)")
        if anti_bubble_flag:
            val_parts.append("⚠缺业绩支撑防情绪博傻")
        if bias250 is not None:
            val_parts.append(f"MA250乖离{bias250:+.1f}%")
        rationale = " | ".join(val_parts) if val_parts else "估值与财报数据待补齐"

        cards.append(
            OffensiveAssetScore(
                code=sp["code"],
                name=sp["name"],
                asset_tier=sp["tier"],
                pe=pe,
                pe_pct=pe_pct,
                pb=pb,
                pb_pct=pb_pct,
                erp=erp,
                roe=roe,
                bias_ma250_pct=bias250,
                below_ma20=below_ma20,
                valuation_score=val_sc,
                earnings_score=earn_sc,
                macro_liquidity_score=liq_sc,
                crowding_safety_score=crowd_sc,
                total_buy_score=buy_total,
                exit_pressure=exit_pressure,
                light=light,
                stage_label=stage,
                action_plan=action,
                rationale=rationale,
                metric_ids=sp["metric_ids"],
                dpn_yoy=dpn_yoy,
                ocf_np_ratio=ocf_np,
                fcf_np_ratio=fcf_np,
                ar_rev_gap=ar_gap,
                earnings_basis=earnings_basis,
                earnings_quality_tag=quality_tag,
                anti_bubble_flag=anti_bubble_flag,
                score_parts={
                    "earnings": earnings, "valuation": valuation, "liquidity": liquidity, "crowding": crowding,
                    "exit": {"valuation": val_exit, "bias": bias_exit, "market": mkt_top_exit,
                             "trend": trend_exit, "fundamentals": bubble_exit, "resonance": top_card.resonance_triggered},
                },
            )
        )
    return cards


def map_position_blueprint(
    bottom: ScorecardResult,
    top: ScorecardResult,
    metrics: dict[str, MetricPoint],
    dividend_cards: list[DividendAssetScore] | None = None,
    offensive_cards: list[OffensiveAssetScore] | None = None,
) -> PositionBlueprint:
    """四层“无KPI·哑铃 + 周期进攻”动态仓位映射（红利独立看股息率，进攻独立看买低卖高阶梯）。"""
    pe_all = _val(metrics, "csi_all_pe")
    dy_300 = _val(metrics, "hs300_dy")
    cn10y = _val(metrics, "cn10y_yield")
    t1_full = any(d.code == "T1" and d.score >= 3.0 for d in top.dimensions)
    t2_full = any(d.code == "T2" and d.score >= 3.0 for d in top.dimensions)

    # ── 1) 红利双雄独立股息率指引（红利低波100 + 南方标普红利50） ─────────
    div_cards = dividend_cards or []
    valid_dys = [c.dividend_yield for c in div_cards if c.dividend_yield is not None]
    avg_div_dy = round(sum(valid_dys) / len(valid_dys), 2) if valid_dys else None
    div_any_red = any(c.light == "red" for c in div_cards)
    div_any_yellow = any(c.light == "yellow" for c in div_cards)

    if avg_div_dy is not None:
        if avg_div_dy >= 5.5 and not div_any_red:
            div_weight_band = "25% – 35%（高息重配）"
            div_guidance = f"红利双雄均值股息率 {avg_div_dy:.2f}% 进入≥5.5%黄金区间，可发挥个人无体量限制优势重配红利低波100 & 南方标普红利50。"
        elif avg_div_dy >= 4.5 and not div_any_red and not div_any_yellow:
            div_weight_band = "20% – 25%（舒适底仓）"
            div_guidance = f"红利双雄均值股息率 {avg_div_dy:.2f}%（相对10Y国债利差充裕），坚定作为压舱石持有并分红再投，急拉不追、回调补仓。"
        elif avg_div_dy >= 3.8 and not div_any_red:
            div_weight_band = "15% – 20%（偏贵停买）"
            div_guidance = f"红利双雄均值股息率降至 {avg_div_dy:.2f}%，停止新增资金，警惕大资金拥挤推低股息率。"
        else:
            div_weight_band = "10% – 15%（低息止盈）"
            div_guidance = f"红利股息率已压低至 {avg_div_dy:.2f}% 警戒区！防“把6%买成2%、低波变高波”，果断分批减仓兑现回短债。"
    else:
        div_weight_band = "20% – 25%"
        div_guidance = "红利底仓锁定红利低波100(515100) + 南方标普红利50(515450)，严格盯紧股息率（≥4.5%持有，≥5.5%重击，<3.8%撤退）。"

    # ── 2) 进攻资产横向优选排序指引（以中证A500为核心锚） ────────────────
    off_cards = offensive_cards or []
    a500_card = next((c for c in off_cards if c.code == "000510"), None)
    ranked_buy = sorted(
        [c for c in off_cards if c.light == "green"],
        key=lambda c: c.total_buy_score,
        reverse=True,
    )
    risk_off = [c for c in off_cards if c.light == "red"]
    off_parts: list[str] = []
    if a500_card:
        off_parts.append(f"主攻核心中证A500: {a500_card.stage_label}(布局分{a500_card.total_buy_score:.1f}/10, 撤退压{a500_card.exit_pressure:.1f}/10)")
    if ranked_buy:
        off_parts.append("当前赔率靠前进攻标的: " + "、".join(f"{c.name}({c.total_buy_score:.1f}分)" for c in ranked_buy[:3]))
    if risk_off:
        off_parts.append("⚠高估/撤退警示: " + "、".join(f"{c.name}({c.stage_label})" for c in risk_off))
    off_guidance = "；".join(off_parts) if off_parts else "进攻仓以中证A500为核心，叠加多维打分靠前宽基/成长资产分批执行。"

    # ── 3) 公共风控纪律 ──────────────────────────────────────────────────
    common_rules: list[str] = [
        "个人无KPI核心纪律：A股是受限做空+市值加权驱动的周期市，熊市冰点敢分批买、牛市过热敢分批卖，绝不因怕“卖飞”去赌最后鱼尾。",
    ]
    if cn10y is not None and cn10y < 1.85:
        common_rules.append(
            f"低利率金融抑制防线：当前 10Y 国债收益率仅 {cn10y:.2f}%，长久期国债严控 ≤ 债仓 20%，短债作待命子弹、红利双雄赚高现金流利差。"
        )
    if t1_full and not t2_full:
        common_rules.append(
            "结构去拥挤提醒：高位行业成交拥挤已触红线，绝不追高拥挤单票与热点题材，进攻仓坚守低分位宽基。"
        )
    common_rules.append("第四层全球复利卫星（15%–20%）：美股标普500/纳指100低溢价(≤2%)场外定投对冲A股周期性，黄金 ETF ≤ 5%。")

    # ── 4) 市场总区间 & 无KPI牛市阶梯撤退映射 ────────────────────────────
    # ① 红灯泡沫清仓区（最高优先级：逃顶 ≥ 8.0 或 三重共振）
    if top.total_score >= 8.0 or top.resonance_triggered:
        reason = top.resonance_detail if top.resonance_triggered else f"逃顶评分 {top.total_score:.1f}/12 ≥ 8.0（无KPI提前清仓线）"
        return PositionBlueprint(
            regime_name="泡沫清仓区（红灯撤退③档）",
            regime_badge="RED ALERT · 进攻清零",
            regime_color="#b91c1c",
            trigger_reason=reason,
            layer1_safe_bond="55% – 65%（回笼现金等下轮熊市）",
            layer2_dividend="10% – 15%（若股息率<3.8%同步减仓）",
            layer3_valuation_swing="0%（进攻仓 100% 清零！）",
            layer4_global_satellite="15% – 20%",
            total_china_equity="10% – 15%",
            exit_ladder_stage="③档·红灯清仓（进攻仓清零至 0%，绝不担心卖飞！）",
            dividend_core_guidance=div_guidance,
            offensive_core_guidance=off_guidance,
            action_discipline=[
                "严禁以“慢牛/这次不一样”推迟止盈！将中证A500及全部进攻资产机械清零回中短债，耐心等待下一次熊市打折。",
                *common_rules,
            ],
        )

    # ② 过热黄灯减半区（逃顶 6.5–7.5 或 全指 PE ≥ 20.2 或 国家队大额撤退）
    if top.total_score >= 6.5 or (pe_all is not None and pe_all >= 20.2) or t2_full:
        reasons = []
        if top.total_score >= 6.5:
            reasons.append(f"逃顶评分 {top.total_score:.1f}/12 进入 6.5–7.5 黄灯区")
        if pe_all is not None and pe_all >= 20.2:
            reasons.append(f"中证全指 PE {pe_all:.2f}x ≥ 20.2x")
        if t2_full:
            reasons.append("国家队核心ETF大额撤退满灯")
        return PositionBlueprint(
            regime_name="过热警戒区（黄灯撤退②档）",
            regime_badge="AMBER · 进攻减半",
            regime_color="#d97706",
            trigger_reason="；".join(reasons),
            layer1_safe_bond="45% – 55%",
            layer2_dividend=div_weight_band if avg_div_dy and avg_div_dy < 4.5 else "15% – 20%",
            layer3_valuation_swing="5% – 10%（进攻仓机械减半！）",
            layer4_global_satellite="15% – 20%",
            total_china_equity="20% – 30%",
            exit_ladder_stage="②档·黄灯减半（停买并砍半进攻仓，落袋回短债！）",
            dividend_core_guidance=div_guidance,
            offensive_core_guidance=off_guidance,
            action_discipline=[
                "立即停止一切进攻资产加仓，将中证A500及其他进攻仓机械减半回中短债，把最后鱼尾留给博傻资金。",
                *common_rules,
            ],
        )

    # ③ 初热分批止盈①档（个人无KPI提前兑现档：逃顶 5.5–6.4）
    if top.total_score >= 5.5:
        return PositionBlueprint(
            regime_name="初热止盈区（分批撤退①档）",
            regime_badge="TAKE PROFIT · 兑现浮盈",
            regime_color="#ea580c",
            trigger_reason=f"逃顶评分 {top.total_score:.1f}/12 进入 5.5–6.4 初热区，启动无KPI提前分批撤退",
            layer1_safe_bond="40% – 50%",
            layer2_dividend=div_weight_band,
            layer3_valuation_swing="10% – 15%（停买，先兑现 20%–30% 浮盈）",
            layer4_global_satellite="15% – 20%",
            total_china_equity="30% – 40%",
            exit_ladder_stage="①档·初热兑现（停止买进，浮盈进攻仓先卖 20%–30% 锁定胜果！）",
            dividend_core_guidance=div_guidance,
            offensive_core_guidance=off_guidance,
            action_discipline=[
                "无需等市场沸腾才卖：先将高分位/高乖离的进攻资产分批减仓 20%–30% 回短债，做到进可攻退可守。",
                *common_rules,
            ],
        )

    # ④ 极度恐慌熊市底（满格重击布局）
    if bottom.total_score >= 9.5 or (pe_all is not None and pe_all <= 14.5):
        reason = (
            f"底部评分 {bottom.total_score:.1f}/12 ≥ 9.5"
            if bottom.total_score >= 9.5
            else f"中证全指 PE {pe_all:.2f}x ≤ 14.5x 极值锚触发"
        )
        return PositionBlueprint(
            regime_name="极度恐慌区（熊市满格布局）",
            regime_badge="DEEP VALUE · 熊市重击",
            regime_color="#15803d",
            trigger_reason=reason,
            layer1_safe_bond="15% – 20%（保留最后救命现金）",
            layer2_dividend=div_weight_band if avg_div_dy and avg_div_dy >= 4.5 else "20% – 25%",
            layer3_valuation_swing="40% – 45%（中证A500为主攻，分批打满）",
            layer4_global_satellite="15%",
            total_china_equity="65% – 70%",
            exit_ladder_stage="未触发撤退（当前为熊市黄金布局期）",
            dividend_core_guidance=div_guidance,
            offensive_core_guidance=off_guidance,
            action_discipline=[
                "启动熊市左侧满格重击：分 3–4 批买满中证A500及高分进攻资产，保留 15% 救命现金且绝不加融资杠杆。",
                *common_rules,
            ],
        )

    # ⑤ 熊市机会建仓区
    if bottom.total_score >= 8.0 or (pe_all is not None and pe_all <= 16.0) or (dy_300 is not None and dy_300 >= 3.3):
        reasons = []
        if bottom.total_score >= 8.0:
            reasons.append(f"底部评分 {bottom.total_score:.1f}/12 进入 8.0–9.0 熊市建仓区")
        if pe_all is not None and pe_all <= 16.0:
            reasons.append(f"中证全指 PE {pe_all:.2f}x ≤ 16.0x")
        if dy_300 is not None and dy_300 >= 3.3:
            reasons.append(f"沪深300 股息率 {dy_300:.2f}% ≥ 3.3%")
        return PositionBlueprint(
            regime_name="机会建仓区（熊市左侧分批）",
            regime_badge="OPPORTUNITY · 左侧分批",
            regime_color="#16a34a",
            trigger_reason="；".join(reasons),
            layer1_safe_bond="25% – 30%",
            layer2_dividend=div_weight_band,
            layer3_valuation_swing="30% – 35%（主攻中证A500 + 低分位进攻资产）",
            layer4_global_satellite="15%",
            total_china_equity="55% – 60%",
            exit_ladder_stage="未触发撤退（熊市分批收集便宜筹码）",
            dividend_core_guidance=div_guidance,
            offensive_core_guidance=off_guidance,
            action_discipline=[
                "按批次左侧布局中证A500及高赔率进攻资产，绝不一把梭哈，避开高PB/负盈利微盘陷阱。",
                *common_rules,
            ],
        )

    # ⑥ 中性震荡区（守子弹磨底，重红利+短债，严控进攻仓）
    is_probe = bottom.total_score >= 6.5
    regime_name = "中性偏低区（小批试探定投）" if is_probe else "中性震荡区（守子弹重红利）"
    badge = "NEUTRAL+ · 小批试探" if is_probe else "NEUTRAL · 守子弹等低点"
    reason = f"底部评分 {bottom.total_score:.1f}/12 (<8.0) 且 逃顶评分 {top.total_score:.1f}/12 (<5.5)"
    if t1_full:
        reason += "（注意：局部高位拥挤红灯，严禁追高）"
    return PositionBlueprint(
        regime_name=regime_name,
        regime_badge=badge,
        regime_color="#2563eb" if is_probe else "#475569",
        trigger_reason=reason,
        layer1_safe_bond="35% – 45%（备足熊市抄底子弹）",
        layer2_dividend=div_weight_band,
        layer3_valuation_swing="15% – 20%（仅小批试探低分位进攻资产）" if is_probe else "10% – 15%（严控进攻仓，等深坑或盈利改善）",
        layer4_global_satellite="15% – 20%",
        total_china_equity="35% – 45%" if is_probe else "30% – 40%",
        exit_ladder_stage="未触发撤退（中性守子弹期；单资产若高估仍按单卡独立止盈）",
        dividend_core_guidance=div_guidance,
        offensive_core_guidance=off_guidance,
        action_discipline=[
            (
                "底部评分 6.5–7.5，仅对多维打分靠前的极低分位进攻资产小批试探定投，保留主子弹等大底。"
                if is_probe
                else "严守“红利双雄压舱 + 35%+短债子弹”，不因踏空焦虑追高进攻资产，静待底部评分 ≥ 8.0 或单资产极值打折。"
            ),
            *common_rules,
        ],
    )


def evaluate_hk_sniper_switch(metrics: dict[str, MetricPoint]) -> HkSniperStatus:
    """港股极值反手狙击开关。"""
    ah = _val(metrics, "hsahp_index")
    hsi_pe = _val(metrics, "hsi_pe")
    hstech_pe = _val(metrics, "hstech_pe")
    sb20 = _val(metrics, "southbound_20d_yi")
    hibor = _val(metrics, "hibor_1m")

    hit_ah = ah is not None and ah >= 150.0
    hit_pe = hsi_pe is not None and hsi_pe <= 8.0
    triggered = hit_ah or hit_pe

    if triggered:
        status = "极值触发（可切入 10%–15% 进攻仓至港股宽基/恒科）"
        summary = (
            f"已触发港股极值开关（AH溢价={ah if ah is not None else 'N/A'} [阈值≥150], "
            f"恒指PE={hsi_pe if hsi_pe is not None else 'N/A'}x [阈值≤8.0x]）；结合海外流动性松绑分批切入。"
        )
    elif (ah is not None and ah >= 143.0) or (hsi_pe is not None and hsi_pe <= 8.8):
        status = "接近极值警戒（暂不重仓切入，密切跟踪）"
        summary = (
            f"AH溢价={ah:.1f} / 恒指PE={hsi_pe:.2f}x 正在逼近极值区，但尚未触发硬门槛，进攻主仓暂以 A 股中证A500 为主。"
            if ah is not None and hsi_pe is not None
            else "港股指标逼近极值阈值，暂维持进攻主仓在 A 股中证A500。"
        )
    else:
        status = "未触发（进攻主仓优先放在 A 股中证A500）"
        summary = (
            f"AH溢价 {_fmt_metric_inline(metrics, 'hsahp_index')} (<150) 且 恒指PE {_fmt_metric_inline(metrics, 'hsi_pe')} (>8.0x)，"
            f"近20日南向 {_fmt_metric_inline(metrics, 'southbound_20d_yi')}；若恒生科技自身估值极低，仅可按进攻单卡纪律轻仓试探。"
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
    """构建季末“四大范式切换温度计”实时跟踪表（检验是否走出低β周期市）。"""
    checks: list[ParadigmCheckItem] = []

    pmi_pt = metrics.get("pmi_mfg")
    gdp_pt = metrics.get("gdp_nominal_yoy")
    checks.append(
        ParadigmCheckItem(
            name="1. 企业景气与名义增长代理 (PMI / PPI / 名义GDP)",
            current_reading=(
                f"PMI {_fmt_metric_inline(metrics, 'pmi_mfg')} | PPI {_fmt_metric_inline(metrics, 'ppi_yoy')}"
                + (f" | 名义GDP {_fmt_metric_inline(metrics, 'gdp_nominal_yoy')}" if gdp_pt and gdp_pt.available else "")
            ),
            threshold_rule="制造业PMI连续站稳≥50.5 + 名义GDP回升至≥6.0%（摆脱4.5%-4.8%低名义增速中枢）",
            passed=(
                (pmi_pt.value >= 50.5 and (gdp_pt is None or not gdp_pt.available or gdp_pt.value >= 6.0))
                if (pmi_pt and pmi_pt.available)
                else None
            ),
            as_of=pmi_pt.evidence.as_of if pmi_pt else "-",
            source_name=pmi_pt.evidence.source_name if pmi_pt else "国家统计局",
            source_url=pmi_pt.evidence.source_url if pmi_pt else "https://data.eastmoney.com/cjsj/pmi.html",
        )
    )

    ret_pt = metrics.get("retail_yoy")
    m1m2_pt = metrics.get("m1_m2_scissors")
    loan_pt = metrics.get("rmb_loan_acc_yoy")
    checks.append(
        ParadigmCheckItem(
            name="2. 内生信用与居民消费代理 (M1-M2 / 社零 / 新增信贷)",
            current_reading=(
                f"M1-M2 {_fmt_metric_inline(metrics, 'm1_m2_scissors')} | 社零 {_fmt_metric_inline(metrics, 'retail_yoy')}"
                + (f" | 贷款累计 {_fmt_metric_inline(metrics, 'rmb_loan_acc_yoy')}" if loan_pt and loan_pt.available else "")
            ),
            threshold_rule="社零回升≥5% + M1-M2剪刀差转正 + 新增信贷结束负增长（走出债务缩表）",
            passed=(
                (
                    ret_pt.value >= 5.0
                    and m1m2_pt.value >= 0.0
                    and (loan_pt is None or not loan_pt.available or loan_pt.value >= 0.0)
                )
                if (ret_pt and ret_pt.available and m1m2_pt and m1m2_pt.available)
                else None
            ),
            as_of=ret_pt.evidence.as_of if ret_pt else "-",
            source_name=ret_pt.evidence.source_name if ret_pt else "央行/统计局",
            source_url=ret_pt.evidence.source_url if ret_pt else "https://data.eastmoney.com/cjsj/xfzls.html",
        )
    )

    pred_pt = metrics.get("earnings_positive_rate")
    dpn_pt = metrics.get("corp_dpn_yoy_med")
    ocf_pt = metrics.get("corp_ocf_np_ratio")
    fcf_pt = metrics.get("corp_fcf_np_ratio")
    ar_pt = metrics.get("corp_ar_rev_gap")
    if dpn_pt and dpn_pt.available:
        corp_passed = (
            dpn_pt.value >= 5.0
            and (ocf_pt is None or not ocf_pt.available or ocf_pt.value >= 1.0)
            and (ar_pt is None or not ar_pt.available or ar_pt.value <= 3.0)
        )
        checks.append(
            ParadigmCheckItem(
                name="3. 真实财报盈利与现金流质量 (扣非中位 / 净现比 / 白条剪刀差)",
                current_reading=(
                    f"扣非中位 {_fmt_metric_inline(metrics, 'corp_dpn_yoy_med')} "
                    f"(广度 {_fmt_metric_inline(metrics, 'corp_dpn_pos_ratio')}) | "
                    f"净现比 {_fmt_metric_inline(metrics, 'corp_ocf_np_ratio')} | "
                    f"FCF/净利 {_fmt_metric_inline(metrics, 'corp_fcf_np_ratio')} | "
                    f"白条剪刀差 {_fmt_metric_inline(metrics, 'corp_ar_rev_gap')}"
                ),
                threshold_rule="非金融龙头扣非净利中位≥+5% + 净现比≥1.0x + 应收−营收剪刀差≤+3pct（杜绝纸面利润与白条撑营收）",
                passed=corp_passed,
                as_of=dpn_pt.evidence.as_of,
                source_name=dpn_pt.evidence.source_name,
                source_url=dpn_pt.evidence.source_url,
            )
        )
    else:
        checks.append(
            ParadigmCheckItem(
                name="3. 盈利广度代理 (A股业绩预告预喜率)",
                current_reading=_fmt_metric_inline(metrics, "earnings_positive_rate"),
                threshold_rule="全A归母净利中位数站上+5%且强制披露期业绩预喜率持续≥60%",
                passed=(
                    (pred_pt.value >= 60.0 and pred_pt.note != "voluntary_small_sample")
                    if (pred_pt and pred_pt.available)
                    else None
                ),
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
            threshold_rule="外资主动基金停止流出 + 离岸ETF趋势转强 + 盈利预期上修",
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

    if ar_pt and ar_pt.available:
        checks.append(
            ParadigmCheckItem(
                name="5. 产业链“白条”与周转账期监控 (应收同比 / DSO / DPO)",
                current_reading=(
                    f"应收同比 {_fmt_metric_inline(metrics, 'corp_ar_yoy_med')} | "
                    f"应收−营收 {_fmt_metric_inline(metrics, 'corp_ar_rev_gap')} | "
                    f"DSO {_fmt_metric_inline(metrics, 'corp_dso_days')} / DPO {_fmt_metric_inline(metrics, 'corp_dpo_days')}"
                ),
                threshold_rule="应收账款增速回落至营收/名义GDP增速以内（剪刀差 ≤ +2.0pct）且 FCF/净利 ≥ 0.50x",
                passed=(
                    ar_pt.value <= 2.0
                    and (fcf_pt is None or not fcf_pt.available or fcf_pt.value >= 0.50)
                ),
                as_of=ar_pt.evidence.as_of,
                source_name=ar_pt.evidence.source_name,
                source_url=ar_pt.evidence.source_url,
            )
        )
    return checks


def _recent(period: str, today: date, days: int) -> bool:
    dates = re.findall(r"(\d{4})[-年](\d{1,2})(?:[-月](\d{1,2}))?", period or "")
    if not dates:
        return False
    year, month, day = dates[-1]
    try:
        observed = date(int(year), int(month), int(day or 1))
    except ValueError:
        return False
    return 0 <= (today - observed).days <= days


def _rotation_checks(
    bottom: ScorecardResult, top: ScorecardResult, metrics: dict[str, MetricPoint],
    indices: list[IndexSnapshot] | None = None,
) -> dict:
    """保留季度复盘所需的数据质量、市场趋势及风险检查，仓位另由 V3 计算。"""
    scores = {dim.code: dim.score for dim in bottom.dimensions + top.dimensions}
    core = {item.code: item for item in indices or [] if item.code in ("000300", "000985")}
    aligned = len(core) == 2 and bool(core["000300"].as_of) and core["000300"].as_of == core["000985"].as_of
    ready = aligned and all(
        all(value and math.isfinite(value) and value > 0 for value in (item.price, item.ma20, item.ma60))
        for item in core.values()
    )
    above = ready and all(item.price > item.ma20 for item in core.values())
    below = ready and all(item.price < item.ma20 for item in core.values())
    weak = below and all(item.price < item.ma60 for item in core.values())
    valuation = [_val(metrics, key) for key in ("csi_all_pe", "hs300_dy", "hs300_erp")]
    complete = all(value is not None for value in valuation) and valuation[0] > 0 and valuation[1] >= 0
    cheap = complete and scores["B1"] >= 1.5
    earnings = _val(metrics, "earnings_positive_rate")
    corp_dpn = _val(metrics, "corp_dpn_yoy_med")
    corp_dpn_pos = _val(metrics, "corp_dpn_pos_ratio")
    corp_ocf_np = _val(metrics, "corp_ocf_np_ratio")
    corp_ar_gap = _val(metrics, "corp_ar_rev_gap")
    formal_verified = (
        corp_dpn is not None and corp_dpn >= 5.0
        and (corp_dpn_pos is None or corp_dpn_pos >= 55.0)
        and (corp_ocf_np is None or corp_ocf_np >= 1.0)
        and (corp_ar_gap is None or corp_ar_gap <= 3.0)
        and scores["B6"] >= 1.5
    )
    forecast_verified = (
        earnings is not None and 60 <= earnings <= 100
        and metrics["earnings_positive_rate"].note != "voluntary_small_sample"
        and scores["B6"] >= 1.5 and (_val(metrics, "pmi_mfg") or 0) >= 50
    )
    verified = formal_verified or forecast_verified
    margin = _val(metrics, "margin_20d_chg_pct")
    deleveraging = margin is not None and margin <= -8
    alerts = {
        "crowded": scores["T1"] >= 3,
        "risk_score": top.total_score >= 5.5,
        "redemptions": scores["T2"] >= 3,
        "expensive": (valuation[0] or 0) >= 20.2,
        "margin": deleveraging,
        "weak": weak,
    }
    guarded = any(alerts.values())
    defensive = top.total_score >= 8.0 or top.resonance_triggered or (weak and deleveraging)
    first = cheap and bottom.total_score >= 6.5 and not below
    second = cheap and bottom.total_score >= 8.0 and above and verified
    weak_styles = []
    required = {"sw1_top1_5d_share": "行业5日成交占比", "nt_flow_4w_yi": "ETF四周申赎",
                "ashare_turnover_250d_pct": "成交分位", "margin_20d_chg_pct": "融资余额20日变化"}
    missing = [name for key, name in required.items() if _val(metrics, key) is None]
    if not complete:
        missing.append("估值")
    if not ready:
        missing.append("两个指数的同日均线")

    for item in indices or []:
        if item.code not in ("000688", "399006", "000852") or not ready or item.as_of != core["000300"].as_of:
            continue
        if item.ma20 and item.ma60 and 0 < item.price < min(item.ma20, item.ma60):
            weak_styles.append(item.name)
    return {
        "eligible": sorted(key for key in metrics if _val(metrics, key) is not None),
        "missing": missing,
        "alerts": [key for key, triggered in alerts.items() if triggered],
        "crowded_metrics": _crowded_metrics(metrics),
        "crowd_limits": CROWD_LIMITS,
        "trend": "unknown" if not ready else "above" if above else "below" if below else "mixed",
        "weak_styles": weak_styles,
        "cheap": cheap if complete else None,
        "verified": verified,
        "defensive": defensive,
        "first": first and not guarded and not missing,
        "second": second and not guarded and not missing,
    }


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
    """将全量实时指标输入双面评分卡 + 红利股息率引擎 + 进攻多维矩阵，生成完整结构化报告。"""
    today = generated_at.date()
    limits = {"earnings_positive_rate": 150, "pmi_mfg": 80, "pmi_non_mfg": 80, "retail_yoy": 80,
              "m1_yoy": 80, "m2_yoy": 80,
              "ppi_yoy": 80, "cpi_yoy": 80, "m1_m2_scissors": 80, "rmb_loan_acc_yoy": 80,
              "lpr_1y": 45, "lpr_5y": 45, "gdp_nominal_yoy": 150, "gdp_real_yoy": 150}
    usable = {key: point for key, point in metrics.items() if point.status == "live" and _val(metrics, key) is not None
              and _recent(point.evidence.as_of, today, limits.get(key, 210 if point.category == "fundamentals" else 7))}
    current = [item for item in indices if _recent(item.as_of, today, 7)]
    excluded = sorted(key for key, point in metrics.items() if point.available and key not in usable)
    if excluded:
        warnings = [*warnings, "双评分排除降级、缓存或日期不合格数据：" + "、".join(excluded)]
    bottom_card = score_bottom_card(usable)
    top_card = score_top_card(usable, current)
    dividend_cards = score_dividend_assets(usable, current)
    offensive_cards = score_offensive_assets(usable, current, bottom_card, top_card)
    position_plan = map_position_blueprint(bottom_card, top_card, usable, dividend_cards, offensive_cards)
    position_plan.checks = _rotation_checks(bottom_card, top_card, usable, current)
    if position_plan.checks["missing"]:
        position_plan.regime_name = "数据待核验"
        position_plan.regime_badge = "缺少关键指标"
        position_plan.regime_color = "#d97706"
        position_plan.trigger_reason = "缺少" + "、".join(position_plan.checks["missing"]) + "，暂停仓位试算。"
        position_plan.layer1_safe_bond = position_plan.layer2_dividend = "待核验"
        position_plan.layer3_valuation_swing = position_plan.layer4_global_satellite = "待核验"
        position_plan.total_china_equity = "待核验"
        position_plan.action_discipline = [position_plan.trigger_reason]
        position_plan.dividend_core_guidance = position_plan.offensive_core_guidance = "待核验"
    hk_sniper = evaluate_hk_sniper_switch(usable)
    paradigm_checks = build_paradigm_checks(usable)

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
        dividend_cards=dividend_cards,
        offensive_cards=offensive_cards,
        policy_news=policy_news,
        institution_news=institution_news,
        warnings=warnings,
    )
