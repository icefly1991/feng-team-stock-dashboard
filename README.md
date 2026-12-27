# Feng Team Stock Dashboard

## 主页面指标总览

自选股在一张表格中同时显示距年线、今年涨跌幅、距52周高点/低点和52周内位置。默认按52周内位置从低到高排列，点击指标、收盘价或今日涨跌幅列头切换升降序；缺失数据始终置后。手机逐股显示全部字段，并通过“排序指标”和方向按钮操作。复权切换和板块筛选保留当前排序。

## 板块筛选与业务摘要

三个页面都有行业/概念列，可选择分类下拉或点击标签筛选，更多概念可展开。分类统一来自新浪财经公开公司分类页（申万行业/新浪概念），独立标注采集时间、来源链接和分类缺失。生成：`python scripts/generate_stock_sectors.py`，输出共享`public/data/stock-sectors.json`，已加入每日工作流。

概念默认优先显示最新交易日涨幅前20%且上涨的主题（最多两个）；通用属性及其他概念折叠，未覆盖行情的概念不猜热度。页面“板块排序与更新说明”提供方法、行情参考日和来源。工作流每个工作日北京时间16:13自动更新，发布后无需手动采集，假期保留最新真实行情日期。主营业务列另展示与业务词组匹配的已有板块。

小市值双榜默认展示沪深非亏损100只；可切换全市场250名，独立隐藏北交所或亏损股。已有主营业务列改为核心词组，点击“业务原文”核对完整介绍；人工摘要存于`config/business-keywords.json`并绑定原文哈希，原文变更后旧词组失效。

## 小市值双榜

`#small-cap-market`（旧`#active-market`兼容）默认先排除北交所、ST/*ST、最近三年完整年报或最新累计财报亏损及财报不完整公司，再按总市值取全沪深市场最低100只；零利润允许，不限25亿元或全市场前250名。默认排名为筛选后1—100名，规则见CR-018 / DATA-029 / UI-032。

可切换全A股最低市值250名，包含北交所和亏损，进入该模式初始显示全部250只，另可独立隐藏两类；该模式保留全市场排名。模式切换重置搜索、板块、排序和横滚位置。两榜保留60日真实波幅、大幅涨跌天数、成交额、业务词组、财报依据、K线及股东信息。

生成：`python scripts/generate_small_cap_dashboard.py`（使用已有`TUSHARE_TOKEN`），输出schema_version=2的`public/data/small-cap-dashboard.json`，`rows`为全榜250只，`screened.rows`为默认100只，附财报核查audit；独立`small-cap-history/`、板块及股东数据覆盖两榜并集。数据不足100个完整非亏损公司时保留旧文件并报错。同日缓存在忽略的`.cache-small-cap.local`，不含密钥。当前需求见CR-017 / DATA-028 / UI-031 / OPS-007。

## 项目简介

`feng-team-stock-dashboard` 是一个个人股票数据看板项目，面向 A 股自选股的趋势位置观察与指标对比。

项目当前采用静态站点方案：

1. Python 脚本拉取并计算数据
2. 生成前端可直接读取的 JSON
3. React 页面负责展示
4. GitHub Actions 构建并部署到 GitHub Pages

项目当前确认的核心目标：

- 快速查看股票相对年线的位置
- 快速查看股票年初至今涨跌幅
- 快速查看股票距离 52 周高点的位置
- 快速查看股票距离 52 周低点的位置
- 快速查看股票在 52 周高低区间内的位置
- 独立查看创业板和科创板中总市值低于 25 亿元、连续三个完整年度盈利且最新财报累计归母净利润不亏损的股票；默认按 52 周位置升序，支持总市值、52 周位置和距年线升降序，并提供最新财报报告期、披露日期、归母净利润与 52 周位置
- 支持前复权与不复权两种数据口径切换
- 兼顾桌面端与移动端可读性

本项目不是高频交易系统、自动交易系统、券商终端、实时行情系统，也不直接生成投资建议。

## 核心功能

- 从 `Tushare` 获取股票日线数据
- 在 Python 数据层统一计算核心指标
- 生成 `public/data/dashboard.json`
- 前端支持按指标查看和排序
- 前端支持 `qfq` 与 `none` 两种复权口径切换
- 页面展示汇总统计
- GitHub Actions 自动构建并部署 GitHub Pages

当前已确认的顶部汇总统计项：

- 自选股总数
- 当日上涨家数
- 当日下跌家数

## 技术栈

- React 19
- TypeScript
- Vite
- Tailwind CSS
- Framer Motion
- Python 3.11
- Tushare
- GitHub Actions
- GitHub Pages

## 数据流程

```text
Tushare
-> Python 获取日线数据
-> Python 计算指标并导出 JSON
-> React 读取 public/data/dashboard.json
-> Vite 构建静态站点
-> GitHub Actions 部署到 GitHub Pages
```

补充说明：

- 核心指标当前由 [`scripts/data_pipeline/indicators.py`](./scripts/data_pipeline/indicators.py) 统一计算
- JSON 输出由 [`scripts/generate_dashboard.py`](./scripts/generate_dashboard.py) 触发
- 当前输出文件为 [`public/data/dashboard.json`](./public/data/dashboard.json)

## 本地运行

前端开发：

```bash
npm ci
npm run dev
```

前端检查与构建：

```bash
npm run lint
npm run build
```

Python 数据生成：

```bash
python -m pip install -r requirements.txt -r requirements.lock
python scripts/generate_dashboard.py
python scripts/generate_growth_history.py --source watchlist
python scripts/generate_growth_market_dashboard.py
python scripts/generate_growth_history.py
```

必需环境变量：

- `TUSHARE_TOKEN`

股票池数据测试（使用模拟接口，无需 Token）：

```bash
python -m unittest discover -s tests -v
```

当前仓库说明：

- 存在 `npm run lint`
- 存在 `npm run build`
- 当前没有单独定义 `npm run typecheck`
- `npm test` 运行Node展示逻辑测试

## 数据更新

- 数据生成入口：[`scripts/generate_dashboard.py`](./scripts/generate_dashboard.py)
- 当前输出文件：[`public/data/dashboard.json`](./public/data/dashboard.json)
- 总市值股票池生成入口：[`scripts/generate_growth_market_dashboard.py`](./scripts/generate_growth_market_dashboard.py)，输出 [`public/data/growth-market-dashboard.json`](./public/data/growth-market-dashboard.json)
- 股票池历史 K 线：`scripts/generate_growth_history.py`，读取当前榜单后生成 `public/data/growth-history/<code>.json`；鼠标悬停代码预览五年周 K，点击图表按钮固定打开，支持近一年日 K。历史数据按需加载，日期需与榜单一致。
- 主页历史 K 线：同一脚本加 `--source watchlist`，生成 `public/data/watchlist-history/<qfq|none>/<code>.json`。先生成主页榜单，再生成历史；图表随主页复权口径切换。两页均使用同一套预览组件，历史日期、口径及最新收盘必须与对应榜单一致。

当前确认存在的顶层 JSON 字段：

- `updated_at`
- `adjustments`
- `errors`，仅在有错误时出现

当前工作流会在以下场景触发：

- 推送到 `main`
- 手动触发 `workflow_dispatch`
- 工作日定时触发一次

当前仓库中的定时配置为工作日 `08:13 UTC`，约等于北京时间 `16:13`。

注意：

- GitHub Actions `schedule` 不保证严格准点执行
- 文档和需求不应把该时间表述为精确到分钟的承诺

## 构建和部署

- 前端构建命令：`npm run build`
- Pages 工作流文件：[`deploy.yml`](./.github/workflows/deploy.yml)
- Vite `base` 当前配置为 `/feng-team-stock-dashboard/`
- 对应配置文件：[`vite.config.ts`](./vite.config.ts)

说明：

- 可以确认项目面向 GitHub Pages 子路径部署
- 仓库中未直接写明完整公开站点 URL
- README 不对完整站点地址做猜测，请以仓库 Pages 配置为准

## 项目文档

- [项目长期规则](./PROJECT_RULES.md)
- [当前需求](./docs/REQUIREMENTS.md)
- [技术与产品决策](./docs/DECISIONS.md)
- [需求变更记录](./docs/CHANGE_REQUESTS.md)
- [版本变化记录](./docs/CHANGELOG.md)
- [指标口径补充说明](./docs/metric-definitions.md)

## 开发规则

开发或让 AI 修改本项目之前，先阅读：

1. `PROJECT_RULES.md`
2. `docs/REQUIREMENTS.md`
3. `docs/DECISIONS.md`
4. `docs/CHANGE_REQUESTS.md`

执行规则：

1. 所有功能性改动都应关联需求编号
2. 如果已确认需求需要修改，应先建立 Change Request
3. 聊天记录、临时想法和 AI 对话不能直接覆盖正式需求
4. 未经过正式记录的“优化”“美化”“顺手重构”不能直接改变指标口径、数据结构、部署流程或页面核心结构

可直接复用给 AI 的任务模板：

```text
请先阅读：

1. PROJECT_RULES.md
2. docs/REQUIREMENTS.md
3. docs/DECISIONS.md
4. docs/CHANGE_REQUESTS.md

本次任务只处理需求：<需求编号>

任务目标：
<具体目标>

允许修改：
<文件或目录>

禁止修改：
<文件、数据口径或功能>

验收标准：
1. ...
2. ...
3. ...

如果本次指令与已有需求冲突，请先指出冲突，不要直接覆盖原需求。

完成后请输出：
1. 修改文件列表
2. 每个文件的修改原因
3. 对应需求编号
4. 验收结果
5. 测试结果
6. 数据口径是否变化
7. 尚未解决的问题
```

## 免责说明

- 本项目用于个人研究、观察和记录，不构成投资建议
- 数据依赖第三方数据源和自动化任务，可能存在延迟、缺失或失败情况
- 页面展示的时间和数值应结合数据口径与生成时间一起理解，不能默认视为实时行情

## 自动更新监控与报警

依赖固定、发布后验证、每日北京时间08:07独立过期检查及GitHub Issue告警说明见[更新监控与处置](docs/UPDATE_MONITORING.md)。按 OPS-009 已停用自动 Issue 告警及提醒；诊断请查看 Actions 日志。
