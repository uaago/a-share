# 低β框架 V3.1 · 监控程序

从仓库根目录运行。日常看板使用 [本机运行与 GitHub 发布流程](../README.md#本地运行与上传-github)，由 `monitor.pages` 一次生成 V3 评分、季度轮动与公开页面。默认不会发邮件。

## 本地采集和测试

```bash
python -m monitor.main --dry-run
python -m monitor.main --collect-only
python -m unittest discover -s monitor -t .
node --test tests/rotation.test.js
```

前两条命令会访问公开行情源。干跑只输出评分预览，单次采集将报告写到 `data/latest_report.json` 并更新 `data/state.db`。数据库记录 ETF 份额、行业占比、股息率和当日分数。单次采集不生成季度风格估值，完整看板请用 `python -m monitor.pages`。

## 可选的本地邮件

需要单独启用时，将仓库根目录的 `.env.example` 复制为 `.env`，在本机填写 SMTP 用户、授权码及收件人。请勿将授权码写入代码、配置或 Git。监控参数在 [config.json](config.json)。

- `python -m monitor.main --send-report --no-publish` 会立即发送一次报告。
- `python -m monitor.main --no-publish` 会持续运行，默认在北京时间周一、周四、周日 20:30 检查发信，工作日 19:45 后检查当天是否已归档。关闭进程即停止检查。
- 页面发布与本地邮件彼此独立。不要在旧版独立站点配置 `publish.repo_dir` 中填写本仓库根目录。发布本仓库看板请用 `python -m monitor.pages --publish`。
