import argparse
import json
import math
from pathlib import Path

from .app import main as run_monitor
from .publisher import write_site_files
from .rotation import collect_rotation
from .storage import MonitorStorage


ROOT = Path(__file__).resolve().parents[1]


def validate(payload):
    if payload.get("demo") or payload.get("schema") != 1:
        raise ValueError("看板格式不匹配或为演示数据")
    core = {item["code"] for item in payload["indices"] if item.get("as_of") and (item.get("price") or 0) > 0}
    if not {"000300", "000985"}.issubset(core):
        raise ValueError("沪深300或中证全指缺失，保留上次发布")
    if not any(item["status"] == "live" and item["value"] is not None and math.isfinite(item["value"])
               for item in payload["metrics"]):
        raise ValueError("没有有效实时指标，保留上次发布")


def seed_history(storage, snapshot):
    for point in snapshot["history"]:
        if not storage.has_daily_snapshot(point["date"]):
            storage.save_daily_snapshot(point["date"], point["bottom"], point["top"], point["regime"], {})
    for etf in snapshot["etf_flows"]:
        if etf["latest_date"] and etf["latest_shares_wan"] and etf["price"]:
            storage.save_etf_share(etf["latest_date"], etf["code"], etf["latest_shares_wan"], etf["price"])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--snapshot", action="store_true")
    args = parser.parse_args()
    template = ROOT / "site"
    output = ROOT / "nightly_site"
    snapshot = json.loads((template / "data/latest.json").read_text(encoding="utf-8"))
    validate(snapshot)
    storage = MonitorStorage(ROOT / "data/state.db")
    try:
        seed_history(storage, snapshot)
    finally:
        storage.close()
    if args.snapshot:
        write_site_files(output, snapshot, template_dir=template)
    else:
        result = run_monitor(["--nightly-update", str(output), "--no-publish", "--label", "GitHub 每日更新"])
        if result:
            return result
    payload = json.loads((output / "data/latest.json").read_text(encoding="utf-8"))
    validate(payload)
    if not args.snapshot:
        payload["rotation"] = collect_rotation()
        if not any(asset.get("valuation_date") for asset in payload["rotation"]["assets"].values()):
            raise ValueError("五个指数估值均不可用，保留上次发布")
        write_site_files(output, payload, template_dir=template)
    print("Dashboard:", payload["generated_at"], "metrics:", len(payload["metrics"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
