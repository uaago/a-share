"""单元测试：3Y滚动ERP、双面评分卡、共振清仓铁律、仓位映射、港股狙击开关、周一/四/日调度、邮件溯源与旧库兼容。"""

from datetime import datetime, timedelta
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest import mock

from monitor.app import (
    due_scheduled_report,
    run_daemon_tick,
    run_framework_report,
    select_digest_news,
    should_run_daily_archive,
    validate_schedule_config,
)
from monitor.mailer import MailConfig, build_framework_email
from monitor.models import (
    LOCAL_TZ,
    EtfFlowItem,
    IndexSnapshot,
    IndustryShareItem,
    MetricPoint,
    SourceEvidence,
)
from monitor.news import NewsItem, classify_and_filter, normalize_headline
from monitor.providers import compute_rolling_erp_stats
from monitor.scoring import (
    evaluate_framework_report,
    evaluate_hk_sniper_switch,
    map_position_blueprint,
    score_bottom_card,
    score_top_card,
)
from monitor.storage import MonitorStorage

ROOT = Path(__file__).resolve().parent


def _mp(
    mid: str,
    cat: str,
    name: str,
    value: float,
    fmt: str | None = None,
    src_url: str = "https://example.com/verify",
    api_url: str = "https://api.example.com/v1",
) -> MetricPoint:
    return MetricPoint(
        metric_id=mid,
        category=cat,
        name=name,
        value=value,
        formatted_value=fmt or str(value),
        status="live",
        evidence=SourceEvidence(
            source_name=f"测试数据源-{mid}",
            source_url=src_url,
            api_url=api_url,
            as_of="2026-11-26",
            fetched_at="2026-11-26 20:30:00",
            formula=f"公式({mid})",
            raw_excerpt=f"raw={value}",
        ),
    )


class FrameworkMonitorTests(unittest.TestCase):
    def test_signal_quality_and_policy_independence(self):
        flow = _mp("nt_flow_4w_yi", "national_team", "ETF", 900)
        crowd = _mp("sw1_top1_5d_share", "crowding", "成交占比", 28)
        crowd.status = "fallback"
        pmi = _mp("pmi_mfg", "earnings", "PMI", 51)
        pmi.evidence.as_of = "2026年10月份"
        report = evaluate_framework_report(
            generated_at=datetime(2026, 12, 12, tzinfo=LOCAL_TZ), trigger_label="test",
            indices=[], etf_flows=[], top_industries=[], metrics={point.metric_id: point for point in (flow, crowd, pmi)},
            policy_news=["稳市"], institution_news=["看多"], warnings=[],
        )
        self.assertEqual(report.bottom_card.dimensions[2].score, 0)
        self.assertEqual(report.top_card.dimensions[0].score, 0)
        self.assertTrue(report.paradigm_checks[0].passed)
        self.assertEqual(report.position_plan.total_china_equity, "待核验")
        self.assertNotIn("nt_flow_4w_yi", report.position_plan.checks["eligible"])
        self.assertNotIn("sw1_top1_5d_share", report.position_plan.checks["eligible"])
        self.assertTrue(report.position_plan.checks["missing"])
        self.assertFalse(report.position_plan.checks["first"])

    def test_single_concentration_warning_explains_low_risk_total(self):
        readings = {
            "sw1_top1_5d_share": 23.61, "sw1_tmt_5d_share": 41.98, "hot_mainline_ma250_bias": -11.94,
            "nt_flow_4w_yi": 1492.3, "margin_20d_chg_pct": -2.98, "ashare_turnover_250d_pct": 10,
            "csi_all_pe": 19.42, "hs300_dy": 3.02, "hs300_erp": 5.96, "us10y_yield": 4.88,
        }
        metrics = {key: _mp(key, "test", key, value) for key, value in readings.items()}
        indices = [IndexSnapshot("1." + code, code, code, "宽基", price, 0, 0, ma20=100, ma60=115,
                                 as_of="2026-11-26") for code, price in (("000300", 95), ("000985", 110))]

        def evaluate():
            return evaluate_framework_report(
                generated_at=datetime(2026, 11, 26, tzinfo=LOCAL_TZ), trigger_label="test",
                indices=indices, etf_flows=[], top_industries=[], metrics=metrics,
                policy_news=[], institution_news=[], warnings=[],
            )

        report = evaluate()
        self.assertEqual(report.top_card.total_score, 5)
        self.assertEqual(report.position_plan.regime_name, "风险警戒")
        self.assertEqual(report.position_plan.checks["alerts"], ["crowded"])
        self.assertEqual(report.position_plan.checks["trend"], "mixed")
        self.assertEqual(report.position_plan.checks["crowded_metrics"], ["sw1_top1_5d_share", "sw1_tmt_5d_share"])
        metrics["sw1_tmt_5d_share"].status = "fallback"
        self.assertEqual(evaluate().position_plan.checks["crowded_metrics"], ["sw1_top1_5d_share"])
        metrics["sw1_top1_5d_share"].value = 18
        metrics["sw1_tmt_5d_share"].status = "live"
        metrics["sw1_tmt_5d_share"].value = 40
        self.assertEqual(evaluate().position_plan.checks["alerts"], [])
        self.assertEqual(evaluate().position_plan.regime_name, "观察")

    def test_rolling_erp_zscore_calculation(self):
        # 构造 30 个历史点，最后一点 PE 显著下降 -> ERP 明显升高 -> Z-Score > 1.5
        pe_series = [(f"2026-01-{i:02d}", 13.0 + (i % 3) * 0.2) for i in range(1, 30)]
        pe_series.append(("2026-01-30", 10.0))
        bond_map = {f"2026-01-{i:02d}": 1.60 for i in range(1, 31)}
        stats = compute_rolling_erp_stats(pe_series, bond_map)
        self.assertIsNotNone(stats)
        latest, mean_v, std_v, zscore, pct_rank, n_obs = stats
        self.assertEqual(n_obs, 30)
        self.assertAlmostEqual(latest, 8.40, places=2)
        self.assertGreater(zscore, 2.0)
        self.assertEqual(pct_rank, 100.0)
        self.assertGreater(std_v, 0.0)
        self.assertLess(mean_v, latest)

    def test_bottom_scorecard_panic_vs_neutral(self):
        # 1) 极度恐慌满格底部
        panic_metrics = {
            "csi_all_pe": _mp("csi_all_pe", "valuation", "中证全指PE", 14.2, "14.20x"),
            "hs300_dy": _mp("hs300_dy", "valuation", "300股息", 3.6, "3.60%"),
            "hs300_erp": _mp("hs300_erp", "valuation", "300 ERP", 7.1, "7.10%"),
            "hs300_erp_3y_zscore": _mp("hs300_erp_3y_zscore", "valuation", "ERP Z", 1.8, "+1.80 SD"),
            "cn10y_yield": _mp("cn10y_yield", "valuation", "10Y国债", 1.59, "1.59%"),
            "sw1_top1_5d_share": _mp("sw1_top1_5d_share", "crowding", "单行业5日占比", 8.5, "8.5%"),
            "sw1_tmt_5d_share": _mp("sw1_tmt_5d_share", "crowding", "TMT 5日占比", 21.0, "21.0%"),
            "hot_mainline_ma250_bias": _mp("hot_mainline_ma250_bias", "crowding", "乖离", -5.0, "-5.0%"),
            "nt_flow_4w_yi": _mp("nt_flow_4w_yi", "national_team", "4周净申赎", 850.0, "+850.0亿"),
            "nt_flow_2w_yi": _mp("nt_flow_2w_yi", "national_team", "2周净申赎", 420.0, "+420.0亿"),
            "sentiment_index": _mp("sentiment_index", "sentiment", "情绪", -1.1, "-1.10"),
            "ashare_turnover_250d_pct": _mp("ashare_turnover_250d_pct", "sentiment", "成交分位", 12.0, "12.0%"),
            "us10y_yield": _mp("us10y_yield", "liquidity", "美债10Y", 3.8, "3.80%"),
            "brent_oil": _mp("brent_oil", "liquidity", "布伦特原油", 72.0, "$72.0"),
            "m1_m2_scissors": _mp("m1_m2_scissors", "liquidity", "M1-M2", -0.5, "-0.5pct"),
            "dxy_index": _mp("dxy_index", "liquidity", "DXY", 100.5, "100.5"),
            "southbound_20d_yi": _mp("southbound_20d_yi", "hk_switch", "南向20日", 350.0, "+350亿"),
            "pmi_mfg": _mp("pmi_mfg", "earnings", "PMI", 50.8, "50.8"),
            "retail_yoy": _mp("retail_yoy", "earnings", "社零", 5.2, "+5.2%"),
            "earnings_positive_rate": _mp("earnings_positive_rate", "earnings", "预喜率", 63.0, "63.0%"),
            "ppi_yoy": _mp("ppi_yoy", "earnings", "PPI", 1.5, "+1.5%"),
            "cpi_yoy": _mp("cpi_yoy", "earnings", "CPI", 1.4, "+1.4%"),
        }
        b_panic = score_bottom_card(panic_metrics)
        t_calm = score_top_card(panic_metrics, [])
        self.assertGreaterEqual(b_panic.total_score, 11.0)
        plan = map_position_blueprint(b_panic, t_calm, panic_metrics)
        self.assertEqual(plan.total_china_equity, "待核验")
        panic_metrics["margin_20d_chg_pct"] = _mp("margin_20d_chg_pct", "crowding", "两融", -2)
        indices = [IndexSnapshot("1." + code, code, code, "宽基", 110, 0, 0, ma20=100, ma60=105,
                                 as_of="2026-11-26") for code in ("000300", "000985")]
        def scenario():
            return map_position_blueprint(score_bottom_card(panic_metrics), score_top_card(panic_metrics, indices),
                                          panic_metrics, indices)

        self.assertEqual(scenario().regime_name, "修复确认")
        self.assertTrue(scenario().checks["second"])
        panic_metrics["earnings_positive_rate"].note = "voluntary_small_sample"
        self.assertEqual(scenario().regime_name, "低估试探")
        self.assertTrue(scenario().checks["first"])
        self.assertFalse(scenario().checks["second"])
        for item in indices:
            item.price = 90
        self.assertEqual(scenario().regime_name, "风险警戒")
        panic_metrics["margin_20d_chg_pct"].value = -10
        self.assertEqual(scenario().regime_name, "风险收缩")
        self.assertTrue(scenario().checks["defensive"])
        self.assertFalse(scenario().checks["first"])
        indices[0].as_of = "2026-11-25"
        self.assertEqual(scenario().total_china_equity, "待核验")

        # 2) 中性震荡区（模拟手册 2026-11-26 基准状态）
        neutral_metrics = {
            "csi_all_pe": _mp("csi_all_pe", "valuation", "中证全指PE", 18.54),
            "hs300_dy": _mp("hs300_dy", "valuation", "300股息", 3.13),
            "hs300_erp": _mp("hs300_erp", "valuation", "300 ERP", 5.9),
            "cn10y_yield": _mp("cn10y_yield", "valuation", "10Y国债", 1.59),
            "sw1_top1_5d_share": _mp("sw1_top1_5d_share", "crowding", "单行业5日", 17.5),
            "sw1_tmt_5d_share": _mp("sw1_tmt_5d_share", "crowding", "TMT 5日", 37.0),
            "hot_mainline_ma250_bias": _mp("hot_mainline_ma250_bias", "crowding", "乖离", 28.0),
            "nt_flow_4w_yi": _mp("nt_flow_4w_yi", "national_team", "4周净申赎", 1800.0),
            "sentiment_index": _mp("sentiment_index", "sentiment", "情绪", -0.6),
            "ashare_turnover_250d_pct": _mp("ashare_turnover_250d_pct", "sentiment", "成交分位", 38.0),
            "us10y_yield": _mp("us10y_yield", "liquidity", "美债10Y", 4.85),
            "brent_oil": _mp("brent_oil", "liquidity", "布伦特原油", 91.2),
            "m1_m2_scissors": _mp("m1_m2_scissors", "liquidity", "M1-M2", -2.7),
            "dxy_index": _mp("dxy_index", "liquidity", "DXY", 103.8),
            "pmi_mfg": _mp("pmi_mfg", "earnings", "PMI", 49.3),
            "retail_yoy": _mp("retail_yoy", "earnings", "社零", 0.4),
            "earnings_positive_rate": _mp("earnings_positive_rate", "earnings", "预喜率", 52.0),
            "ppi_yoy": _mp("ppi_yoy", "earnings", "PPI", 5.7),
            "cpi_yoy": _mp("cpi_yoy", "earnings", "CPI", 0.7),
        }
        b_neu = score_bottom_card(neutral_metrics)
        t_neu = score_top_card(neutral_metrics, [])
        self.assertEqual(b_neu.total_score, 6.0)
        plan_neu = map_position_blueprint(b_neu, t_neu, neutral_metrics)
        self.assertEqual(plan_neu.total_china_equity, "待核验")

    def test_top_scorecard_2026_07_peak_and_ma20_resonance(self):
        # 复现手册 2026-07 大顶回测：T1=3 + T2=3 + T3=2 + T4=1.5 + T5=0 = 9.5/12 + 跌破MA20共振
        peak_metrics = {
            "sw1_top1_5d_share": _mp("sw1_top1_5d_share", "crowding", "单行业5日", 21.5),
            "sw1_tmt_5d_share": _mp("sw1_tmt_5d_share", "crowding", "TMT 5日", 43.0),
            "hot_mainline_ma250_bias": _mp("hot_mainline_ma250_bias", "crowding", "乖离", 46.0),
            "nt_flow_4w_yi": _mp("nt_flow_4w_yi", "national_team", "4周净申赎", -950.0),
            "nt_flow_6w_yi": _mp("nt_flow_6w_yi", "national_team", "6周净申赎", -1400.0),
            "csi_all_pe": _mp("csi_all_pe", "valuation", "全指PE", 22.1),
            "hs300_erp_3y_pct": _mp("hs300_erp_3y_pct", "valuation", "3Y ERP分位", 12.0),
            "us10y_yield": _mp("us10y_yield", "liquidity", "美债10Y", 4.80),
            "brent_oil": _mp("brent_oil", "liquidity", "原油", 92.0),
            "ashare_turnover_250d_pct": _mp("ashare_turnover_250d_pct", "sentiment", "成交分位", 65.0),
            "small_vs_div_20d_spread": _mp("small_vs_div_20d_spread", "sentiment", "小盘-红利", 2.0),
            "sentiment_index": _mp("sentiment_index", "sentiment", "情绪", 0.2),
        }
        broken_300 = IndexSnapshot(
            secid="1.000300", code="000300", name="沪深300", group="A股核心宽基",
            price=4480.0, change_pct=-1.8, change_val=-80.0, ma20=4520.0, below_ma20=True,
        )
        t_peak = score_top_card(peak_metrics, [broken_300])
        b_peak = score_bottom_card(peak_metrics)
        self.assertEqual(t_peak.total_score, 9.5)
        self.assertTrue(t_peak.resonance_triggered)
        self.assertEqual(map_position_blueprint(b_peak, t_peak, peak_metrics).total_china_equity, "待核验")
        for key, value in (("hs300_dy", 2), ("hs300_erp", 4), ("margin_20d_chg_pct", 5)):
            peak_metrics[key] = _mp(key, "valuation", key, value)
        broken_300.ma60 = 4400
        broken_300.as_of = "2026-07-01"
        broad = IndexSnapshot("1.000985", "000985", "全指", "宽基", 110, 0, 0, ma20=100, ma60=95,
                              as_of=broken_300.as_of)
        plan = map_position_blueprint(b_peak, t_peak, peak_metrics, [broken_300, broad])
        self.assertEqual(plan.regime_name, "风险警戒")
        broad.price = 99
        plan = map_position_blueprint(b_peak, t_peak, peak_metrics, [broken_300, broad])
        self.assertEqual(plan.regime_name, "风险收缩")
        self.assertEqual(plan.layer3_valuation_swing, "0%")

    def test_hk_sniper_switch(self):
        m_off = {
            "hsahp_index": _mp("hsahp_index", "hk_switch", "AH溢价", 138.0),
            "hsi_pe": _mp("hsi_pe", "hk_switch", "恒指PE", 9.94),
        }
        self.assertFalse(evaluate_hk_sniper_switch(m_off).triggered)

        m_on = {
            "hsahp_index": _mp("hsahp_index", "hk_switch", "AH溢价", 152.3),
            "hsi_pe": _mp("hsi_pe", "hk_switch", "恒指PE", 8.6),
        }
        self.assertTrue(evaluate_hk_sniper_switch(m_on).triggered)

    def test_mon_thu_sun_schedule_and_weekday_archive(self):
        cfg = {
            "schedule_weekdays": [0, 3, 6],
            "schedule_time": "20:30",
            "schedule_window_minutes": 90,
            "daily_archive_time": "19:45",
        }
        days, tm, win = validate_schedule_config(cfg)
        self.assertEqual((days, tm, win), ([0, 3, 6], "20:30", 90))

        with tempfile.TemporaryDirectory() as tmp:
            storage = MonitorStorage(Path(tmp) / "state.db")
            try:
                # 2026-11-23 周一, 24 周二, 25 周三, 26 周四, 27 周五, 28 周六, 29 周日
                mon = datetime(2026, 11, 23, 20, 35, tzinfo=LOCAL_TZ)
                tue = datetime(2026, 11, 24, 20, 35, tzinfo=LOCAL_TZ)
                wed = datetime(2026, 11, 25, 20, 35, tzinfo=LOCAL_TZ)
                thu = datetime(2026, 11, 26, 20, 45, tzinfo=LOCAL_TZ)
                fri = datetime(2026, 11, 27, 20, 35, tzinfo=LOCAL_TZ)
                sat = datetime(2026, 11, 28, 20, 35, tzinfo=LOCAL_TZ)
                sun = datetime(2026, 11, 29, 21, 10, tzinfo=LOCAL_TZ)

                # 周一/周四/周日命中发信，其余四天一律返回 None
                due_mon = due_scheduled_report(mon, cfg, storage)
                self.assertIsNotNone(due_mon)
                self.assertIn("周一", due_mon[1])
                self.assertIsNone(due_scheduled_report(tue, cfg, storage))
                self.assertIsNone(due_scheduled_report(wed, cfg, storage))
                self.assertIsNotNone(due_scheduled_report(thu, cfg, storage))
                self.assertIsNone(due_scheduled_report(fri, cfg, storage))
                self.assertIsNone(due_scheduled_report(sat, cfg, storage))
                self.assertIsNotNone(due_scheduled_report(sun, cfg, storage))

                # 标记周一已发后防重
                with storage.write_transaction():
                    storage.mark_report_sent(due_mon[0], due_mon[1], 6.0, 4.0, "中性", [])
                self.assertIsNone(due_scheduled_report(mon, cfg, storage))

                # 窗口外（20:20 太早 / 22:05 过期）不触发
                self.assertIsNone(due_scheduled_report(thu.replace(hour=20, minute=20), cfg, storage))
                self.assertIsNone(due_scheduled_report(thu.replace(hour=22, minute=5), cfg, storage))

                # 非发信工作日盘后静默归档
                self.assertTrue(should_run_daily_archive(tue, cfg, storage))
                self.assertFalse(should_run_daily_archive(sat, cfg, storage))
                storage.save_daily_snapshot("2026-11-24", 6.0, 4.0, "中性", {})
                self.assertFalse(should_run_daily_archive(tue, cfg, storage))
            finally:
                storage.close()

    def test_etf_share_history_and_legacy_db_migration(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "state.db"
            # 先建一张旧版 seen_news 表模拟虚拟机存量数据库
            conn = sqlite3.connect(db_path)
            try:
                conn.executescript(
                    """
                    CREATE TABLE seen_news (
                        fingerprint TEXT PRIMARY KEY, category TEXT NOT NULL,
                        source TEXT NOT NULL, title TEXT NOT NULL, seen_at INTEGER NOT NULL,
                        sent INTEGER NOT NULL DEFAULT 0
                    );
                    """
                )
                with conn:
                    conn.execute(
                        "INSERT INTO seen_news VALUES ('legacy1', 'policy', '旧源', '央行降准', ?, 1)",
                        (int(datetime.now(LOCAL_TZ).timestamp()),),
                    )
            finally:
                conn.close()

            storage = MonitorStorage(db_path)
            try:
                storage.save_etf_share("2026-10-28", "159915", 1800000.0, 2.20)
                storage.save_etf_share("2026-11-25", "159915", 2100000.0, 2.25)
                found = storage.get_etf_share_near("159915", "2026-11-25", days_back=28)
                self.assertEqual(found, ("2026-10-28", 1800000.0))
                self.assertEqual(len(storage.recent_news(datetime.now(LOCAL_TZ) - timedelta(hours=1), sent=True)), 1)
            finally:
                storage.close()

    def test_email_contains_verifiable_sources_for_all_metrics(self):
        now = datetime(2026, 11, 26, 20, 30, tzinfo=LOCAL_TZ)
        metrics = {
            "csi_all_pe": _mp(
                "csi_all_pe", "valuation", "中证全指 PE-TTM", 18.32, "18.32x",
                src_url="https://www.csindex.com.cn/#/indices/family/detail?indexCode=000985",
                api_url="https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/file/autofile/indicator/000985indicator.xls",
            ),
            "cn10y_yield": _mp(
                "cn10y_yield", "valuation", "中国 10Y 国债收益率", 1.59, "1.59%",
                src_url="https://data.eastmoney.com/cjsj/zgzs.html",
                api_url="https://datacenter-web.eastmoney.com/api/data/v1/get?reportName=RPTA_WEB_TREASURYYIELD",
            ),
        }
        etf = EtfFlowItem(
            code="510300", name="沪深300ETF华泰柏瑞", exchange="SSE", price=3.96,
            latest_date="2026-11-25", latest_shares_wan=5592468.77,
            flow_2w_yi=380.0, flow_4w_yi=780.0, flow_6w_yi=920.0, vol_spike_ratio=1.35,
            basis_note="上交所官方日度ETF份额历史直算",
            source_url="https://www.sse.com.cn/market/funddata/volumn/etfvolumn/",
        )
        ind = IndustryShareItem(
            bk_code="BK1201", name="电子", is_tmt=True, turnover_1d_yi=2600.0,
            share_1d_pct=24.1, share_5d_pct=21.8, bias_ma250_pct=35.2,
            source_url="https://quote.eastmoney.com/bk/90.BK1201.html",
        )
        report = evaluate_framework_report(
            generated_at=now,
            trigger_label="首次部署汇总打分",
            indices=[],
            etf_flows=[etf],
            top_industries=[ind],
            metrics=metrics,
            policy_news=[],
            institution_news=[],
            warnings=[],
        )
        subj, html_body, text_body = build_framework_email(report)
        self.assertIn("首次部署汇总打分", subj)
        self.assertIn("全量指标可验证信息源头审计总表", html_body)
        self.assertIn("https://www.csindex.com.cn/#/indices/family/detail?indexCode=000985", html_body)
        self.assertIn("000985indicator.xls", html_body)
        self.assertIn("https://www.sse.com.cn/market/funddata/volumn/etfvolumn/", html_body)
        self.assertIn("https://data.eastmoney.com/cjsj/zgzs.html", text_body)
        self.assertIn("000985indicator.xls", text_body)

    def test_news_classification_and_dedup(self):
        config = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
        now = datetime.now(LOCAL_TZ)
        raw_items = [
            {
                "source": "Google新闻",
                "title": "高盛发声看多中国股市！沪深300看4500点 - 金融界",
                "summary": "高盛最新策略报告维持对A股超配评级。",
                "published_at": now - timedelta(minutes=10),
                "link": "https://example.com/1",
            },
            {
                "source": "华尔街见闻",
                "title": "高盛发声看多中国股市！沪深300看4500点",
                "summary": "高盛重申对A股和沪深300的乐观预期。",
                "published_at": now - timedelta(minutes=5),
                "link": "https://example.com/2",
            },
            {
                "source": "东方财富7x24",
                "title": "央行宣布降准0.5个百分点，释放长期流动性",
                "summary": "央行表示支持实体经济发展。",
                "published_at": now - timedelta(minutes=2),
                "link": "https://example.com/policy",
            },
        ]
        filtered = classify_and_filter(raw_items, config)
        self.assertEqual(len(filtered), 2)
        self.assertEqual(
            normalize_headline("高盛发声看多中国股市！沪深300看4500点 - 金融界"),
            normalize_headline("高盛发声看多中国股市！沪深300看4500点"),
        )
        selected = select_digest_news(filtered, [])
        self.assertEqual(len(selected["institution"]), 1)
        self.assertEqual(len(selected["policy"]), 1)

    def test_daemon_tick_sends_once_on_scheduled_day_and_saves_json(self):
        config = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
        config["publish"]["enabled"] = False  # 测试绝不触碰真实的 Pages 仓库
        mail_cfg = MailConfig("smtp.qq.com", 465, "u@qq.com", "code", "to@qq.com")
        thu_slot = datetime(2026, 11, 26, 20, 35, tzinfo=LOCAL_TZ)
        fake_metrics = {"csi_all_pe": _mp("csi_all_pe", "valuation", "全指PE", 18.3)}

        with tempfile.TemporaryDirectory() as tmp, \
             mock.patch("monitor.app.datetime", wraps=datetime) as clock, \
             mock.patch("monitor.app.collect_all_framework_data", return_value=([], [], [], fake_metrics, [])), \
             mock.patch("monitor.app.collect_news", return_value=[]), \
             mock.patch("monitor.app.send_email") as send:
            clock.now.return_value = thu_slot
            db_path = Path(tmp) / "state.db"
            json_path = Path(tmp) / "latest.json"
            storage = MonitorStorage(db_path)
            try:
                res1 = run_daemon_tick(config, mail_cfg, storage, latest_json_path=json_path)
                self.assertEqual(res1["emails_sent"], 1)
                self.assertEqual(send.call_count, 1)
                self.assertTrue(json_path.exists())
                saved = json.loads(json_path.read_text(encoding="utf-8"))
                self.assertIn("csi_all_pe", saved["metrics"])

                # 同一周四窗口再次巡检不重复发信
                res2 = run_daemon_tick(config, mail_cfg, storage, latest_json_path=json_path)
                self.assertEqual(res2["emails_sent"], 0)
                self.assertEqual(send.call_count, 1)

                # 手动 --send-report 总是可以补发
                res3 = run_framework_report(
                    config, mail_cfg, storage, send_mail=True, trigger_label="首次部署汇总打分"
                )
                self.assertEqual(res3["emails_sent"], 1)
                self.assertEqual(send.call_count, 2)
            finally:
                storage.close()


if __name__ == "__main__":
    unittest.main()
