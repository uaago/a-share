# 批次纪律台 · A 股低β框架

个人复盘工具，不是投资建议，也不预报点位。

**[打开每日看板](https://uaago.github.io/a-share/)** · [检查运行记录 / 手动刷新](https://github.com/uaago/a-share/actions/workflows/pages.yml) · [在线数据](https://uaago.github.io/a-share/data/latest.json)

## 每日看板

Pages 首页展示 Python 监控器的最新评分、风险状态、指数与指标来源。下方的批次纪律台仍是独立的界面源码，不是本次部署的页面。

- GitHub Actions 按北京时间每天 20:30（UTC 12:30）启动，包括周末。排队和采集需要时间。页首分开标注生成时间与沪深300行情日期，休市日行情可能不变。
- 立即更新：打开运行记录，点 **Run workflow**，选 `main`，确认运行。等待 `build`、`deploy` 成功后刷新看板。未采到有效指标或缺少核心宽基时，发布失败，站点保留上一版。
- `site/data/latest.json` 是本地首次发布的基准快照。云端更新只部署静态产物，不向仓库回写每日行情。历史分数和 ETF 份额通过 Actions 缓存延续，缓存被清除后从基准快照恢复，并非永久归档。
- 仓库 Settings → Pages → Source 使用 GitHub Actions。公开仓库长期无活动时检查定时工作流是否仍启用。不需要 Azure、个人令牌或 SMTP 密码。

从仓库根目录使用 Python 3.12，不需要第三方包：

```bash
python -m monitor.pages --snapshot
python -m http.server 8000 --bind 127.0.0.1 --directory nightly_site
```

在浏览器访问 http://127.0.0.1:8000/ 。重新联网采集用 `python -m monitor.pages`，不发邮件。如需发布新的本地快照，核对 `nightly_site/data/latest.json` 后只将该 JSON 同步到 `site/data/latest.json`，推送到 main 即触发部署。不要上传本地数据库、日志或 .env。

## 批次纪律台

`批次纪律台/` 是网页版的仓位时钟，用来替换对称的 12 分抄底/逃顶卡。

A 股是封闭市场，牛短熊长。估值（全指 PE、沪深300 股息、ERP）只决定这一轮波段仓的上限和每一批多大；流动性才决定这一周动不动。

- 水还在缩：估值再便宜也不加。
- 水停止变差：打第一批，不等恐慌，不等站上均线。
- 水转了：内松、风险钱回来、不热、上涨家数不少于 46%、站上 60 日线，才打下一批。单周大约 8 个点。
- 拥挤或外部双紧：已有的拿着，停止新买。美债不低于 4.7 且美元指数不低于 105.5 只封新买，不触发卖出。
- 水拐、价格还在 20 日线之上：先卖一批波段。
- 破位：又热、水退、跌破 20 日线、上涨家数不超过 40%，波段清零。红利底仓和海外卫星不跟这两步。

赔率上限：深度 36%，便宜 26%，中性 14%，偏贵 0。现金至少留 12%。波段只做沪深300 / 中证A500。

核心文件：

- `批次纪律台/src/lib/discipline.ts` 规则引擎
- `批次纪律台/src/components/desk.tsx` 页面
- `批次纪律台/src/styles.css` 纸面配色

## 原来的邮件监控

`monitor/` 是原来的 Python 日更监控（无第三方依赖，东财/新浪/Yahoo/FRED 等，systemd + 邮件）。12 分卡还在里面，网页纪律台是它的替代尺子，不是点位预测。

本地跑监控：

```bash
python3 -m monitor.main --nightly-update --no-publish
```

## 说明

网页纪律台原来跑在 Grok 的应用预览里。这里放的是规则和界面源码，方便你自己留档、改阈值。改 `discipline.ts` 里的分档和阶段判断即可。
