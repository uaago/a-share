"""单元测试：页面 JSON 序列化、站点文件写入、git 提交与推送（使用本地裸仓库，不联网）。"""

from datetime import datetime
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

from monitor.app import NightlyUpdateError, main, run_framework_report
from monitor.mailer import MailConfig, build_framework_email
from monitor.models import LOCAL_TZ, IndexSnapshot, MetricPoint, SourceEvidence
from monitor.pages import main as pages_main, publish_snapshot, seed_history, validate, weekly_snapshot, write_offline
from monitor.publisher import (
    PublishError, build_site_payload, publish_report, resolve_publish_dirs, write_site_files,
)
from monitor.scoring import evaluate_framework_report
from monitor.storage import MonitorStorage

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_DIR = ROOT / "site"


def _report():
    ev = SourceEvidence("测试源", "https://example.com/v", "https://api.example.com/x", "2026-11-26", "2026-11-26 20:30:00", "公式", "raw")
    metrics = {
        "csi_all_pe": MetricPoint("csi_all_pe", "valuation", "全指PE", 18.5, formatted_value="18.50x", evidence=ev),
        "bad": MetricPoint("bad", "crowding", "含NaN指标", float("nan"), formatted_value="nan", evidence=ev),
    }
    idx = IndexSnapshot("1.000300", "000300", "沪深300", "A股核心宽基", 4500.0, 0.5, 20.0, below_ma20=False)
    return evaluate_framework_report(
        generated_at=datetime(2026, 11, 26, 20, 30, tzinfo=LOCAL_TZ), trigger_label="测试", indices=[idx],
        etf_flows=[], top_industries=[], metrics=metrics, policy_news=[], institution_news=[], warnings=["w"],
    )


def _git(*args, cwd):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


class PublisherTests(unittest.TestCase):
    def test_offline_escapes_embedded_news_and_needs_no_external_assets(self):
        payload = build_site_payload(_report())
        payload["warnings"] = ["</script><script>unexpected()</script>"]
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "offline.html"
            write_offline(TEMPLATE_DIR, payload, target)
            text = target.read_text("utf-8")
            self.assertNotIn("<script>unexpected()", text)
            self.assertNotIn("<script defer src=", text)
            self.assertNotIn('rel="stylesheet"', text)
            embedded = text.split('id="snapshot">', 1)[1].split("</script>", 1)[0]
            self.assertEqual(json.loads(embedded), payload)

    def test_publish_only_public_v3_snapshot(self):
        payload = json.loads((TEMPLATE_DIR / "data/latest.json").read_text(encoding="utf-8"))
        payload["trigger_label"] = "本地发布测试"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            remote, work = root / "origin.git", root / "work"
            _git("init", "--bare", "-b", "main", str(remote), cwd=root)
            _git("clone", str(remote), str(work), cwd=root)
            path = work / "site/data/latest.json"
            path.parent.mkdir(parents=True)
            path.write_text("{}")
            _git("add", "site/data/latest.json", cwd=work)
            _git("-c", "user.name=test", "-c", "user.email=test@example.com", "commit", "-m", "init", cwd=work)
            _git("push", "origin", "main", cwd=work)
            (work / ".env").write_text("private")
            (work / "portfolio-private.json").write_text("{}")
            with mock.patch("monitor.pages.ROOT", work):
                publish_snapshot(payload)
                tree = _git("--git-dir", str(remote), "ls-tree", "-r", "--name-only", "main", cwd=root)
                self.assertEqual(tree, "site/data/latest.json")
                self.assertEqual(json.loads(path.read_text("utf-8")), payload)
                path.write_text("local edit")
                with self.assertRaises(PublishError):
                    publish_snapshot(payload)
                self.assertEqual(path.read_text(), "local edit")

    def test_failed_rotation_preserves_public_and_local_snapshots(self):
        def collect(argv):
            self.assertIn("--no-publish", argv)
            path = Path(argv[1]) / "data/latest.json"
            path.parent.mkdir()
            path.write_bytes((TEMPLATE_DIR / "data/latest.json").read_bytes())
            return 0

        with tempfile.TemporaryDirectory() as tmp, mock.patch("monitor.pages.ROOT", Path(tmp)), \
             mock.patch("monitor.pages.run_monitor", side_effect=collect), \
             mock.patch("monitor.pages.collect_rotation", return_value={"assets": {}}):
            tracked = Path(tmp) / "site/data/latest.json"
            local = Path(tmp) / "nightly_site/data/latest.json"
            for path in (tracked, local):
                path.parent.mkdir(parents=True)
            before = (TEMPLATE_DIR / "data/latest.json").read_bytes()
            tracked.write_bytes(before)
            local.write_bytes(b"last dashboard")
            with self.assertRaisesRegex(ValueError, "估值"):
                pages_main(["--prepare"])
            self.assertEqual(tracked.read_bytes(), before)
            self.assertEqual(local.read_bytes(), b"last dashboard")

    def test_pages_rejects_incomplete_snapshot(self):
        payload = json.loads((TEMPLATE_DIR / "data/latest.json").read_text(encoding="utf-8"))
        validate(payload)
        payload["metrics"] = []
        with self.assertRaises(ValueError):
            validate(payload)
        payload["metrics"] = [{"value": 1, "status": "live"}]
        payload["indices"] = [item for item in payload["indices"] if item["code"] != "000985"]
        with self.assertRaises(ValueError):
            validate(payload)

    def test_daily_reference_requires_dated_histories_for_dividends_and_broad_indices(self):
        for code, field in (("515450", "ma180"), ("515100", "close_5d_ago"),
                            ("000300", "range_52w"), ("000905", "ma250"), ("000510", "ma60")):
            payload = json.loads((TEMPLATE_DIR / "data/latest.json").read_text(encoding="utf-8"))
            row = next(item for item in payload["indices"] if item["code"] == code)
            row[field] = None
            with self.subTest(code=code), self.assertRaisesRegex(ValueError, code):
                validate(payload)
        payload = json.loads((TEMPLATE_DIR / "data/latest.json").read_text(encoding="utf-8"))
        next(item for item in payload["indices"] if item["code"] == "515450")["as_of"] = "2000-01-01"
        with self.assertRaisesRegex(ValueError, "同日"):
            validate(payload)

    def test_daily_reference_survives_optional_valuation_outage(self):
        payload = json.loads((TEMPLATE_DIR / "data/latest.json").read_text(encoding="utf-8"))
        close = next(item["as_of"] for item in payload["indices"] if item["code"] == "000510")
        payload["rotation"] = {"assets": {"core": {"code": "022455"}}}
        metric = {"id": "csi_a500_pe_hist_pct", "value": 0, "as_of": close, "status": "live"}
        payload["metrics"] = [metric]
        validate(payload)
        for bad in ({"as_of": "2020-01-01"}, {"status": "cache"}, {"value": 101},
                    {"id": "nt_flow_2w_yi"}, {"as_of": "2099-01-01"}, {"id": "div100_dy"}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validate({**payload, "metrics": [{**metric, **bad}]})
        payload["indices"] = [item for item in payload["indices"] if item["code"] != "000510"]
        with self.assertRaisesRegex(ValueError, "A500"):
            validate(payload)

    def test_portable_dashboard_needs_no_scorecards_or_personal_data(self):
        payload = json.loads((TEMPLATE_DIR / "data/latest.json").read_text(encoding="utf-8"))
        data = weekly_snapshot({**payload, "positions": [{"name": "private"}]})
        validate(data)
        self.assertEqual(data["rotation"], payload["rotation"])
        for key in ("cards", "offensive_cards", "dividend_cards", "history", "positions"):
            self.assertNotIn(key, data)
        self.assertNotIn("weights", data["fundamentals"])

    def test_pages_checks_both_versions_of_asset_cards(self):
        payload = json.loads((TEMPLATE_DIR / "data/latest.json").read_text(encoding="utf-8"))
        payload["offensive_cards"].pop()
        for version in ("3.0", "3.1"):
            payload["strategy_version"] = version
            with self.assertRaisesRegex(ValueError, "offensive_cards"):
                validate(payload)

    def test_public_score_parts_reproduce_displayed_scores(self):
        payload = json.loads((TEMPLATE_DIR / "data/latest.json").read_text(encoding="utf-8"))
        limits = payload["fundamentals"]["weights"]
        self.assertEqual(limits, {"earnings": 4, "valuation": 2.5, "liquidity": 2, "crowding": 1.5})
        fields = {"earnings": "earnings_score", "valuation": "valuation_score",
                  "liquidity": "macro_liquidity_score", "crowding": "crowding_safety_score"}
        for card in payload["offensive_cards"]:
            for group, field in fields.items():
                with self.subTest(code=card["code"], group=group):
                    points = sum(row["points"] for row in card["score_parts"][group])
                    self.assertAlmostEqual(max(0, min(limits[group], points)), card[field], delta=.005001)
            total = sum(card[field] for field in fields.values())
            self.assertAlmostEqual(total, card["total_buy_score"], delta=.050001)
        for card in payload["dividend_cards"]:
            if card["dividend_yield"] is not None:
                self.assertAlmostEqual(sum(card["score_parts"].values()), card["score"], delta=.050001)

    def test_pages_restores_history_without_overwriting_existing_scores(self):
        snapshot = {"history": [{"date": "2026-11-26", "bottom": 4, "top": 5, "regime": "观察"}],
                    "etf_flows": [{"latest_date": "2026-11-26", "code": "159915",
                                   "latest_shares_wan": 1000, "price": 2}]}
        with tempfile.TemporaryDirectory() as tmp:
            storage = MonitorStorage(Path(tmp) / "state.db")
            try:
                seed_history(storage, snapshot)
                snapshot["history"][0]["bottom"] = 7
                seed_history(storage, snapshot)
                self.assertEqual(storage.recent_score_history(), [("2026-11-26", 4, 5, "观察")])
                self.assertEqual(storage.get_etf_share_near("159915", "2026-12-10", 14), ("2026-11-26", 1000))
            finally:
                storage.close()

    def test_payload_is_strict_json_and_complete(self):
        payload = build_site_payload(_report(), score_history=[("2026-11-25", 5.0, 2.0, "中性震荡区")])
        text = json.dumps(payload, allow_nan=False)  # NaN 必须已被清洗
        data = json.loads(text)
        self.assertEqual(data["schema"], 1)
        self.assertEqual(data["strategy_version"], "3.1")
        self.assertEqual([c["etf_code"] for c in data["dividend_cards"]], ["515100", "515450"])
        self.assertEqual(len(data["offensive_cards"]), 7)
        # 没有财报时，应标明宏观代理计算方式，不能显示为成分股读数。
        proxy = data["offensive_cards"][0]["score_parts"]["earnings"]
        self.assertEqual([item["source"] for item in proxy], ["市场机会", "宏观", "指数"])
        self.assertEqual([item["max"] for item in proxy], [2.5, .45, 1.05])
        self.assertEqual([t["value"] for t in data["cards"]["top"]["thresholds"]], [5.5, 6.5, 8.0])
        self.assertIn("exit_ladder_stage", data)
        self.assertEqual(len(data["cards"]["bottom"]["dimensions"]), 6)
        self.assertEqual(len(data["cards"]["top"]["dimensions"]), 5)
        self.assertEqual([p["date"] for p in data["history"]], ["2026-11-25", "2026-11-26"])
        self.assertIsNone(next(m for m in data["metrics"] if m["id"] == "bad")["value"])
        self.assertTrue(data["cards"]["top"]["thresholds"])
        self.assertEqual(data["regime"]["checks"]["eligible"], ["csi_all_pe"])
        self.assertIn("估值", data["regime"]["checks"]["missing"])

    def test_write_site_files_and_archive_pruning(self):
        payload = build_site_payload(_report())
        payload["generated_at"] = datetime.now(LOCAL_TZ).isoformat()
        with tempfile.TemporaryDirectory() as tmp:
            site = Path(tmp) / "site"
            old = site / "data" / "archive" / "2000-01-01.json"
            old.parent.mkdir(parents=True)
            old.write_text("{}")
            files = write_site_files(site, payload, template_dir=TEMPLATE_DIR, archive=True, keep_archive_days=30)
            self.assertIn("data/latest.json", files)
            html = (site / "index.html").read_text("utf-8")
            for asset in ("dashboard.css", "rotation.css", "rotation.js", "desk.js", "dashboard.js"):
                self.assertIn(asset, files)
                self.assertEqual((site / asset).read_text("utf-8"), (TEMPLATE_DIR / asset).read_text("utf-8"))
                digest = hashlib.sha256((site / asset).read_text("utf-8").encode("utf-8")).hexdigest()[:12]
                self.assertIn(f'"{asset}?v={digest}"', html)
            self.assertTrue((site / "index.html").exists() and (site / ".nojekyll").exists())
            current = old.parent / (payload["generated_at"][:10] + ".json")
            self.assertTrue(current.exists())
            self.assertFalse(old.exists())
            self.assertNotIn("history", json.loads(current.read_text("utf-8")))

    def test_publish_commits_and_pushes_to_bare_remote(self):
        payload = build_site_payload(_report())
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            remote, work = tmp / "remote.git", tmp / "work"
            _git("init", "--bare", "-b", "main", str(remote), cwd=tmp)
            _git("clone", str(remote), str(work), cwd=tmp)
            cfg = {"repo_dir": str(work), "branch": "main", "push": True}
            r1 = publish_report(payload, cfg, template_dir=TEMPLATE_DIR, label="t")
            self.assertTrue(r1["changed"] and r1["pushed"])
            self.assertIn("data/latest.json", _git("--git-dir", str(remote), "ls-tree", "-r", "--name-only", "main", cwd=tmp))
            r2 = publish_report(payload, cfg, template_dir=TEMPLATE_DIR, label="t")  # 内容相同 → 不产生新提交
            self.assertFalse(r2["changed"])

    def test_publish_errors_are_explicit(self):
        with self.assertRaises(PublishError):
            resolve_publish_dirs({})
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(PublishError):
            resolve_publish_dirs({"repo_dir": tmp})

    def test_publish_failure_does_not_break_report_or_email(self):
        config = json.loads((ROOT / "monitor" / "config.json").read_text(encoding="utf-8"))
        config["publish"].update(enabled=True, repo_dir="/nonexistent/repo")
        mail_cfg = MailConfig("smtp.qq.com", 465, "u@qq.com", "code", "to@qq.com")
        fake = {"csi_all_pe": MetricPoint("csi_all_pe", "valuation", "全指PE", 18.3, formatted_value="18.3x",
                                          evidence=SourceEvidence("s", "https://e.com"))}
        with tempfile.TemporaryDirectory() as tmp, \
             mock.patch("monitor.app.collect_all_framework_data", return_value=([], [], [], fake, [])), \
             mock.patch("monitor.app.collect_news", return_value=[]), \
             mock.patch("monitor.app.send_email") as send:
            storage = MonitorStorage(Path(tmp) / "s.db")
            try:
                res = run_framework_report(config, mail_cfg, storage, send_mail=True, publish=True)
            finally:
                storage.close()
        self.assertEqual(res["emails_sent"], 1)
        self.assertFalse(res["published"])
        self.assertTrue(res["publish_failed"])
        send.assert_called_once()

    def test_nightly_update_preserves_last_dashboard_on_total_collection_failure(self):
        report = _report()
        today = report.generated_at.date().isoformat()
        yesterday = "2026-11-25"
        config = {"publish": {"keep_archive_days": 0}}
        with tempfile.TemporaryDirectory() as tmp, \
             mock.patch("monitor.app.datetime", wraps=datetime) as clock, \
             mock.patch("monitor.app.build_live_report", return_value=(report, [])) as collect, \
             mock.patch("monitor.app.send_email") as send:
            clock.now.return_value = report.generated_at
            root = Path(tmp)
            site = root / "nightly_site"
            storage = MonitorStorage(root / "state.db")
            try:
                storage.save_daily_snapshot(yesterday, 3.0, 1.5, "中性震荡区", {})

                def update():
                    return run_framework_report(
                        config, None, storage, send_mail=False, site_out_dir=site,
                        latest_json_path=root / "latest_report.json",
                    )

                stats = update()
                self.assertEqual(stats["emails_sent"], 0)
                self.assertFalse(stats["publish_failed"])
                latest = site / "data" / "latest.json"
                before = latest.read_bytes()
                payload = json.loads(before)
                self.assertNotIn("demo", payload)
                self.assertEqual([point["date"] for point in payload["history"]], [yesterday, today])
                self.assertTrue((site / "data" / "archive" / f"{today}.json").is_file())

                report.metrics["csi_all_pe"].status = "cached"
                with self.assertRaises(NightlyUpdateError):
                    update()
                self.assertEqual(latest.read_bytes(), before)
                collect.assert_called()
                send.assert_not_called()
            finally:
                storage.close()

    def test_nightly_cli_propagates_publish_failure_without_loading_smtp(self):
        with tempfile.TemporaryDirectory() as tmp, \
             mock.patch("monitor.app.setup_logging"), \
             mock.patch("monitor.app.load_mail_config") as load_mail, \
             mock.patch("monitor.app.load_config", return_value={"publish": {"enabled": True}}), \
             mock.patch("monitor.app.run_framework_report", return_value={"publish_failed": True}) as run:
            root = Path(tmp)
            result = main(["--nightly-update", str(root / "site"), "--db", str(root / "state.db")])
            self.assertEqual(result, 1)
            self.assertTrue(run.call_args.kwargs["publish"])
            self.assertFalse(run.call_args.kwargs["send_mail"])
            load_mail.assert_not_called()

    def test_email_links_to_site_when_configured(self):
        subject, html_body, text_body = build_framework_email(_report(), site_url="https://u.github.io/r/")
        self.assertIn("https://u.github.io/r/", html_body)
        self.assertIn("https://u.github.io/r/", text_body)
        _, html2, _ = build_framework_email(_report())
        self.assertNotIn("在线可视化版", html2)


if __name__ == "__main__":
    unittest.main()
