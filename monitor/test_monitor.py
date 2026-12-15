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
from monitor.providers import (
    compute_index_constituent_fundamentals,
    compute_nonfin_fundamental_stats,
    compute_rolling_erp_stats,
    compute_weighted_constituent_stats,
    parse_eastmoney_jjcc_boxes,
)
from monitor.scoring import (
    evaluate_framework_report,
    evaluate_hk_sniper_switch,
    map_position_blueprint,
    score_bottom_card,
    score_dividend_assets,
    score_offensive_assets,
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

    def test_low_volume_concentration_does_not_trigger_rotation_alert(self):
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
        self.assertEqual(report.top_card.dimensions[0].score, 1)
        self.assertEqual(report.position_plan.checks["alerts"], [])
        metrics["ashare_turnover_250d_pct"].value = 65
        report = evaluate()
        self.assertEqual(report.top_card.dimensions[0].score, 3)
        self.assertEqual(report.position_plan.checks["alerts"], ["crowded"])
        self.assertEqual(report.position_plan.checks["trend"], "mixed")
        self.assertEqual(report.position_plan.checks["crowded_metrics"], ["sw1_top1_5d_share", "sw1_tmt_5d_share"])
        metrics["sw1_tmt_5d_share"].status = "fallback"
        self.assertEqual(evaluate().position_plan.checks["crowded_metrics"], ["sw1_top1_5d_share"])
        metrics["sw1_top1_5d_share"].value = 18
        metrics["sw1_tmt_5d_share"].status = "live"
        metrics["sw1_tmt_5d_share"].value = 40
        self.assertEqual(evaluate().position_plan.checks["alerts"], [])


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
        self.assertIn("极度恐慌区", plan.regime_name)
        self.assertEqual(plan.total_china_equity, "65% – 70%")
        self.assertTrue(any("10Y 国债收益率" in r for r in plan.action_discipline))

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
        self.assertIn("中性震荡区", plan_neu.regime_name)
        self.assertEqual(plan_neu.total_china_equity, "30% – 40%")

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
        plan = map_position_blueprint(b_peak, t_peak, peak_metrics)
        self.assertIn("泡沫清仓区", plan.regime_name)
        self.assertIn("0%", plan.layer3_valuation_swing)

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

    def test_t1_frozen_low_volume_no_false_red_alert(self):
        # 缩量地量(成交分位10%) + 科技主线在年线下方(-12%)，单行业19.6%应降格为1.0分黄灯，不误报3.0分红灯
        cold_metrics = {
            "sw1_top1_5d_share": _mp("sw1_top1_5d_share", "crowding", "单行业占比", 19.6),
            "sw1_tmt_5d_share": _mp("sw1_tmt_5d_share", "crowding", "TMT占比", 38.6),
            "hot_mainline_ma250_bias": _mp("hot_mainline_ma250_bias", "crowding", "主线乖离", -12.0),
            "ashare_turnover_250d_pct": _mp("ashare_turnover_250d_pct", "sentiment", "成交分位", 10.0),
            "sentiment_index": _mp("sentiment_index", "sentiment", "情绪", -0.5),
            "nt_flow_4w_yi": _mp("nt_flow_4w_yi", "national_team", "4周净申赎", 1400.0),
        }
        t_cold = score_top_card(cold_metrics, [])
        t1 = next(d for d in t_cold.dimensions if d.code == "T1")
        self.assertEqual(t1.score, 1.0)
        self.assertEqual(t1.light, "yellow")

        # 若处于放量/高位(+22%乖离)同样19.6%则必须亮3.0分红灯
        hot_metrics = dict(cold_metrics)
        hot_metrics["hot_mainline_ma250_bias"] = _mp("hot_mainline_ma250_bias", "crowding", "主线乖离", 22.0)
        hot_metrics["ashare_turnover_250d_pct"] = _mp("ashare_turnover_250d_pct", "sentiment", "成交分位", 72.0)
        t_hot = score_top_card(hot_metrics, [])
        t1_hot = next(d for d in t_hot.dimensions if d.code == "T1")
        self.assertEqual(t1_hot.score, 3.0)
        self.assertEqual(t1_hot.light, "red")

    def test_dividend_core_scoring_zones(self):
        # 黄金建仓区 vs 低息拥挤撤退区
        m_high = {
            "cn10y_yield": _mp("cn10y_yield", "valuation", "10Y国债", 1.50),
            "div100_dy": _mp("div100_dy", "dividend_core", "红利低波100股息", 5.80),
            "sp_div50_dy": _mp("sp_div50_dy", "dividend_core", "标普红利50股息", 3.20),
        }
        cards = score_dividend_assets(m_high, [])
        c100 = next(c for c in cards if c.code == "930955")
        c50 = next(c for c in cards if c.code == "515450")
        self.assertEqual(c100.light, "green")
        self.assertIn("高息黄金建仓区", c100.zone_label)
        self.assertGreaterEqual(c100.score, 8.0)
        self.assertEqual(c50.light, "red")
        self.assertIn("低息拥挤撤退区", c50.zone_label)

    def test_515450_constituent_parser_and_weighted_dy(self):
        sample_html = (
            "<div class='box'><label class='left'>515450 2026年2季度股票投资明细</label>"
            "<table><tr><th>序号</th><th>股票代码</th><th>股票名称</th><th>占净值比例</th></tr>"
            "<tr><td>1</td><td>000651</td><td>格力电器</td><td>60.00%</td></tr>"
            "<tr><td>2</td><td>601088</td><td>中国神华</td><td>40.00%</td></tr></table></div></div>"
        )
        boxes = parse_eastmoney_jjcc_boxes(sample_html)
        self.assertEqual(len(boxes), 1)
        self.assertEqual(len(boxes[0][1]), 2)
        quotes = {
            "000651": {"name": "格力电器", "price": 40.0, "pe_ttm": 10.0, "pb": 1.5, "dy": 7.0},
            "601088": {"name": "中国神华", "price": 48.0, "pe_ttm": 20.0, "pb": 2.0, "dy": 4.0},
        }
        stats = compute_weighted_constituent_stats(boxes[0][1], quotes)
        self.assertIsNotNone(stats)
        self.assertAlmostEqual(stats["dy"], 5.80, places=2)  # 0.6*7 + 0.4*4 = 5.8
        self.assertAlmostEqual(stats["pe"], 12.50, places=2)  # 100 / (60/10 + 40/20) = 12.5
        self.assertEqual(stats["coverage_pct"], 100.0)

    def test_offensive_matrix_a500_star50_trap_and_exit_ladder(self):
        metrics = {
            "cn10y_yield": _mp("cn10y_yield", "valuation", "10Y国债", 1.51),
            "csi_all_pe": _mp("csi_all_pe", "valuation", "全指PE", 15.8),
            "hs300_dy": _mp("hs300_dy", "valuation", "300股息", 3.4),
            "hs300_erp": _mp("hs300_erp", "valuation", "300 ERP", 6.8),
            "hs300_pe": _mp("hs300_pe", "valuation", "300 PE", 12.0),
            "hs300_pe_pct": _mp("hs300_pe_pct", "offensive_val", "300 PE%", 22.0),
            "hs300_pb": _mp("hs300_pb", "offensive_val", "300 PB", 1.2),
            "hs300_pb_pct": _mp("hs300_pb_pct", "offensive_val", "300 PB%", 18.0),
            "csi_a500_pe_ttm": _mp("csi_a500_pe_ttm", "offensive_val", "A500 PE", 12.5),
            "csi_a500_pe_hist_pct": _mp("csi_a500_pe_hist_pct", "offensive_val", "A500 PE%", 15.0),
            "csi_a500_erp": _mp("csi_a500_erp", "offensive_val", "A500 ERP", 6.5),
            # 科创50: PE分位低但PB分位近90% -> 必须触发防陷阱红灯！
            "star50_pe": _mp("star50_pe", "offensive_val", "科创50 PE", 43.9),
            "star50_pe_pct": _mp("star50_pe_pct", "offensive_val", "科创50 PE%", 25.7),
            "star50_pb": _mp("star50_pb", "offensive_val", "科创50 PB", 7.6),
            "star50_pb_pct": _mp("star50_pb_pct", "offensive_val", "科创50 PB%", 89.9),
            "nt_flow_4w_yi": _mp("nt_flow_4w_yi", "national_team", "4周净申赎", 900.0),
            "sentiment_index": _mp("sentiment_index", "sentiment", "情绪", -0.9),
            "sw1_top1_5d_share": _mp("sw1_top1_5d_share", "crowding", "单行业", 9.5),
            "sw1_tmt_5d_share": _mp("sw1_tmt_5d_share", "crowding", "TMT", 24.0),
            "hot_mainline_ma250_bias": _mp("hot_mainline_ma250_bias", "crowding", "乖离", -8.0),
            "us10y_yield": _mp("us10y_yield", "liquidity", "美债", 3.9),
            "brent_oil": _mp("brent_oil", "liquidity", "原油", 72.0),
            "m1_m2_scissors": _mp("m1_m2_scissors", "liquidity", "M1-M2", -0.5),
            "lpr_1y": _mp("lpr_1y", "liquidity", "LPR1Y", 3.0),
            "pmi_mfg": _mp("pmi_mfg", "earnings", "PMI", 50.6),
            "retail_yoy": _mp("retail_yoy", "earnings", "社零", 5.1),
            "earnings_positive_rate": _mp("earnings_positive_rate", "earnings", "预喜率", 62.0),
            "gdp_nominal_yoy": _mp("gdp_nominal_yoy", "earnings", "名义GDP", 5.8),
        }
        b = score_bottom_card(metrics)
        t = score_top_card(metrics, [])
        cards = score_offensive_assets(metrics, [], b, t)
        a500 = next(c for c in cards if c.code == "000510")
        star50 = next(c for c in cards if c.code == "000688")
        self.assertEqual(a500.light, "green")
        self.assertIn("熊市黄金布局", a500.stage_label)
        self.assertGreaterEqual(a500.total_buy_score, 7.5)
        self.assertEqual(star50.light, "red")
        self.assertIn("PE/PB严重背离", star50.rationale)

        # 初热撤退①档验证（逃顶5.5-6.4即触发无KPI提前兑现）
        mild_top = score_top_card(
            {
                "sw1_top1_5d_share": _mp("sw1_top1_5d_share", "crowding", "单行业", 16.0),
                "sw1_tmt_5d_share": _mp("sw1_tmt_5d_share", "crowding", "TMT", 35.0),
                "hot_mainline_ma250_bias": _mp("hot_mainline_ma250_bias", "crowding", "乖离", 28.0),
                "nt_flow_4w_yi": _mp("nt_flow_4w_yi", "national_team", "4周净申赎", -200.0),
                "csi_all_pe": _mp("csi_all_pe", "valuation", "全指PE", 19.6),
                "hs300_erp_3y_pct": _mp("hs300_erp_3y_pct", "valuation", "ERP分位", 30.0),
                "us10y_yield": _mp("us10y_yield", "liquidity", "美债", 4.6),
                "brent_oil": _mp("brent_oil", "liquidity", "原油", 86.0),
                "ashare_turnover_250d_pct": _mp("ashare_turnover_250d_pct", "sentiment", "成交分位", 80.0),
                "sentiment_index": _mp("sentiment_index", "sentiment", "情绪", 0.55),
            },
            [],
        )
        self.assertEqual(mild_top.total_score, 6.0)
        plan_tp = map_position_blueprint(score_bottom_card({}), mild_top, {"csi_all_pe": _mp("csi_all_pe", "valuation", "PE", 19.6)})
        self.assertIn("初热止盈区", plan_tp.regime_name)
        self.assertIn("①档", plan_tp.exit_ladder_stage)

    def test_storage_dividend_and_industry_5d_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            storage = MonitorStorage(Path(tmp) / "state.db")
            try:
                storage.save_dividend_yield("2026-12-13", "930955", 4.75, 3.24, 8.55)
                storage.save_dividend_yield("2026-12-14", "930955", 4.71, 3.20, 8.60)
                hist = storage.get_dividend_yield_history("930955")
                self.assertEqual(len(hist), 2)
                self.assertAlmostEqual(hist[-1][1], 4.71)

                for dt, sh in (("2026-12-11", 16.0), ("2026-12-12", 18.0), ("2026-12-14", 20.0)):
                    storage.save_industry_shares(dt, [("BK1201", "电子", sh, 1500.0)])
                avg_map, days = storage.get_industry_5d_avg_shares(min_days=3)
                self.assertEqual(days, 3)
                self.assertAlmostEqual(avg_map["BK1201"], 18.0, places=2)
                sessions = ["2026-12-11", "2026-12-12", "2026-12-14", "2026-12-15", "2026-12-16"]
                self.assertFalse(storage.get_industry_5d_avg_shares(sessions=sessions)[0])
                for day in sessions[-2:]:
                    storage.save_industry_shares(day, [("BK1201", "电子", 18, 100), ("BK1202", "通信", 8, 100)])
                self.assertEqual(storage.get_industry_5d_avg_shares(sessions=sessions)[0], {"BK1201": 18})
                self.assertFalse(storage.get_industry_5d_avg_shares(sessions=sessions[1:] + ["2026-12-17"])[0])
            finally:
                storage.close()

    def test_email_v3_renders_dividend_and_offensive_sections(self):
        now = datetime(2026, 12, 15, 20, 30, tzinfo=LOCAL_TZ)
        metrics = {
            "cn10y_yield": _mp("cn10y_yield", "valuation", "10Y国债", 1.51, "1.51%"),
            "div100_dy": _mp("div100_dy", "dividend_core", "红利低波100股息率", 4.71, "4.71%"),
            "sp_div50_dy": _mp("sp_div50_dy", "dividend_core", "南方标普红利50股息率", 4.62, "4.62%"),
            "csi_a500_pe_ttm": _mp("csi_a500_pe_ttm", "offensive_val", "中证A500 PE", 14.46, "14.46x"),
            "csi_a500_pe_hist_pct": _mp("csi_a500_pe_hist_pct", "offensive_val", "中证A500 PE分位", 47.5, "47.5%"),
        }
        for point in metrics.values():
            point.evidence.as_of = now.date().isoformat()
        report = evaluate_framework_report(
            generated_at=now, trigger_label="V3测试", indices=[], etf_flows=[], top_industries=[],
            metrics=metrics, policy_news=[], institution_news=[], warnings=[],
        )
        subj, html_body, text_body = build_framework_email(report)
        self.assertIn("红利均息 4.67%", subj)
        self.assertIn("红利低波100", html_body)
        self.assertIn("南方标普红利50", html_body)
        self.assertIn("中证A500", html_body)
        self.assertIn("进攻资产多维统一评估矩阵", html_body)
        self.assertIn("红利低波100", text_body)
        self.assertIn("南方标普红利50", text_body)
        self.assertIn("中证A500", text_body)

    def test_corporate_fundamentals_parsers_and_weighted_median(self):
        # 构造 5 家非金融公司 + 1 家银行（银行必须被剔除出非金融口径）
        inc_rows = [
            {"SECURITY_CODE": "601398", "INDUSTRY_NAME": "银行", "TOTAL_OPERATE_INCOME": 5e11, "OPERATE_COST": 2e11,
             "PARENT_NETPROFIT": 2e11, "TOI_RATIO": 1.0, "PARENT_NETPROFIT_RATIO": 2.0, "DPN_RATIO": 2.0},
            {"SECURITY_CODE": "000001", "INDUSTRY_NAME": "电子", "TOTAL_OPERATE_INCOME": 100e8, "OPERATE_COST": 60e8,
             "PARENT_NETPROFIT": 10e8, "TOI_RATIO": 10.0, "PARENT_NETPROFIT_RATIO": 12.0, "DPN_RATIO": 15.0},
            {"SECURITY_CODE": "000002", "INDUSTRY_NAME": "机械设备", "TOTAL_OPERATE_INCOME": 100e8, "OPERATE_COST": 70e8,
             "PARENT_NETPROFIT": 10e8, "TOI_RATIO": 5.0, "PARENT_NETPROFIT_RATIO": 4.0, "DPN_RATIO": 6.0},
            {"SECURITY_CODE": "000003", "INDUSTRY_NAME": "汽车", "TOTAL_OPERATE_INCOME": 100e8, "OPERATE_COST": 80e8,
             "PARENT_NETPROFIT": 10e8, "TOI_RATIO": 4.0, "PARENT_NETPROFIT_RATIO": 2.0, "DPN_RATIO": 3.0},
            {"SECURITY_CODE": "000004", "INDUSTRY_NAME": "建筑装饰", "TOTAL_OPERATE_INCOME": 100e8, "OPERATE_COST": 85e8,
             "PARENT_NETPROFIT": 10e8, "TOI_RATIO": 2.0, "PARENT_NETPROFIT_RATIO": -5.0, "DPN_RATIO": -8.0},
            {"SECURITY_CODE": "000005", "INDUSTRY_NAME": "电力设备", "TOTAL_OPERATE_INCOME": 100e8, "OPERATE_COST": 75e8,
             "PARENT_NETPROFIT": 10e8, "TOI_RATIO": 6.0, "PARENT_NETPROFIT_RATIO": 8.0, "DPN_RATIO": 10.0},
        ]
        bal_map = {
            f"00000{i}": {
                "ACCOUNTS_RECE": 20e8, "ACCOUNTS_RECE_RATIO": 14.0,
                "ACCOUNTS_PAYABLE": 30e8, "ACCOUNTS_PAYABLE_RATIO": 9.0,
            }
            for i in range(1, 6)
        }
        cf_map = {
            f"00000{i}": {"NETCASH_OPERATE": 12e8, "CONSTRUCT_LONG_ASSET": 7e8}
            for i in range(1, 6)
        }
        stats = compute_nonfin_fundamental_stats(inc_rows, bal_map, cf_map, period_days=273)
        self.assertIsNotNone(stats)
        self.assertEqual(stats["sample_count"], 5)
        self.assertAlmostEqual(stats["dpn_yoy_med"], 6.0, places=2)
        self.assertAlmostEqual(stats["dpn_pos_ratio"], 80.0, places=1)
        self.assertAlmostEqual(stats["ocf_np_ratio"], 1.20, places=2)
        self.assertAlmostEqual(stats["fcf_np_ratio"], 0.50, places=2)
        self.assertAlmostEqual(stats["ar_rev_gap_med"], 9.0, places=2)  # 14 - 5 = 9.0
        self.assertGreater(stats["dso_days_med"], 50.0)
        self.assertGreater(stats["dpo_days_med"], 90.0)

        # 验证指数成分股加权中位数抗单只低基数暴涨失真
        inc_map = {r["SECURITY_CODE"]: r for r in inc_rows}
        inc_map["000001"]["DPN_RATIO"] = 500.0  # 极端离群值
        constituents = [("000001", "A", 10.0), ("000002", "B", 35.0), ("000003", "C", 35.0), ("000004", "D", 20.0)]
        ist = compute_index_constituent_fundamentals(constituents, inc_map, bal_map, cf_map)
        self.assertIsNotNone(ist)
        self.assertAlmostEqual(ist["dpn_yoy"], 3.0, places=2)  # 加权中位数不受 500% 极端值拉偏
        self.assertAlmostEqual(ist["ocf_np"], 1.20, places=2)
        self.assertAlmostEqual(ist["fcf_np"], 0.50, places=2)

    def test_earnings_first_scoring_white_slip_and_anti_bubble(self):
        # 对比：A500 真业绩+真现金+低白条 vs 中证500 负FCF+高白条+偏高估值 -> 必须明显拉开差距且中证500触发防博傻
        now = datetime(2026, 12, 15, 20, 30, tzinfo=LOCAL_TZ)
        def _fmp(mid, val, cat="fundamentals", as_of="2026-09-30"):
            pt = _mp(mid, cat, mid, val)
            pt.evidence.as_of = as_of
            return pt

        metrics = {
            "cn10y_yield": _fmp("cn10y_yield", 1.55, "valuation", "2026-12-15"),
            "csi_all_pe": _fmp("csi_all_pe", 17.0, "valuation", "2026-12-15"),
            "hs300_dy": _fmp("hs300_dy", 3.1, "valuation", "2026-12-15"),
            "hs300_erp": _fmp("hs300_erp", 6.0, "valuation", "2026-12-15"),
            "csi_a500_pe_ttm": _fmp("csi_a500_pe_ttm", 13.0, "offensive_val", "2026-12-15"),
            "csi_a500_pe_hist_pct": _fmp("csi_a500_pe_hist_pct", 28.0, "offensive_val", "2026-12-15"),
            "csi_a500_dpn_yoy": _fmp("csi_a500_dpn_yoy", 14.0),
            "csi_a500_ocf_np": _fmp("csi_a500_ocf_np", 1.45),
            "csi_a500_fcf_np": _fmp("csi_a500_fcf_np", 0.58),
            "csi_a500_ar_gap": _fmp("csi_a500_ar_gap", 0.4),
            "csi500_pe": _fmp("csi500_pe", 28.0, "offensive_val", "2026-12-15"),
            "csi500_pe_pct": _fmp("csi500_pe_pct", 68.0, "offensive_val", "2026-12-15"),
            "csi500_pb": _fmp("csi500_pb", 2.1, "offensive_val", "2026-12-15"),
            "csi500_pb_pct": _fmp("csi500_pb_pct", 66.0, "offensive_val", "2026-12-15"),
            "csi500_dpn_yoy": _fmp("csi500_dpn_yoy", 4.0),
            "csi500_ocf_np": _fmp("csi500_ocf_np", 0.35),
            "csi500_fcf_np": _fmp("csi500_fcf_np", -0.45),
            "csi500_ar_gap": _fmp("csi500_ar_gap", 6.5),
            "corp_dpn_yoy_med": _fmp("corp_dpn_yoy_med", 4.1),
            "corp_dpn_pos_ratio": _fmp("corp_dpn_pos_ratio", 56.0),
            "corp_ocf_np_ratio": _fmp("corp_ocf_np_ratio", 1.50),
            "corp_fcf_np_ratio": _fmp("corp_fcf_np_ratio", 0.40),
            "corp_ar_rev_gap": _fmp("corp_ar_rev_gap", 3.8),
        }
        report = evaluate_framework_report(
            generated_at=now, trigger_label="财报测试", indices=[], etf_flows=[], top_industries=[],
            metrics=metrics, policy_news=[], institution_news=[], warnings=[],
        )
        # 2026-09-30 季报距 2026-12-15 约 76 天，必须全部通过 210 天时效检查进入 eligible
        self.assertIn("csi_a500_dpn_yoy", report.position_plan.checks["eligible"])
        self.assertIn("corp_ar_rev_gap", report.position_plan.checks["eligible"])
        self.assertFalse(any("双评分排除" in w for w in report.warnings))

        a500 = next(c for c in report.offensive_cards if c.code == "000510")
        c500 = next(c for c in report.offensive_cards if c.code == "000905")
        self.assertGreaterEqual(a500.earnings_score, 2.9)
        self.assertLessEqual(c500.earnings_score, 1.5)
        self.assertGreater(a500.total_buy_score, c500.total_buy_score + 2.0)
        self.assertTrue(c500.anti_bubble_flag)
        self.assertEqual(c500.light, "red")
        self.assertIn("防情绪博傻", c500.stage_label)
        a_parts = a500.score_parts["earnings"]
        self.assertEqual((a_parts[0]["source"], a_parts[0]["value"], a_parts[0]["points"]),
                         ("成分股", 14.0, 1.05))
        self.assertEqual(sum(row["max"] for row in a_parts), 4.0)
        self.assertIsNone(a_parts[4]["value"])
        self.assertEqual(a_parts[4]["points"], .32)
        self.assertIn("默认分", a_parts[4]["rule"])
        self.assertEqual([r["points"] for r in c500.score_parts["earnings"][2:4]], [-.20, -.65])
        self.assertEqual(c500.score_parts["exit"]["fundamentals"], 2.2)
        hsi = next(c for c in report.offensive_cards if c.code == "HSI")
        self.assertEqual(hsi.score_parts["earnings"][0]["source"], "非金融样本")
        self.assertEqual(hsi.score_parts["earnings"][0]["value"], 4.1)
        self.assertEqual(len(report.paradigm_checks), 5)


if __name__ == "__main__":
    unittest.main()
