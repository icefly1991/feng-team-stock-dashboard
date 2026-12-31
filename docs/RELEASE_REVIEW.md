# 自动发布复盘与恢复手册

> 本文记录改造前的行为。P0/P1 实施后的补跑、分级和验收规则见 [OPS-012](UPDATE_MONITORING.md)。

统计范围为 2026-06-28 至 2026-12-31 06:06 UTC 的 272 条 GitHub Actions 运行记录。按运行 ID 去重，以最后一次尝试为准。日期按 UTC 创建日记录，业务交易日按北京时间判断。延迟、重复触发和假期会使两者不同。

**132 次定时发布成功 114 次，失败 18 次，成功率 86.4%。** 其中 11 月失败 8/21，12 月失败 9/21。另有推送发布成功 28 次、失败 2 次，手动发布成功 9 次、取消 1 次。一次验收失败不代表站点一定没更新，运行成功率也不能直接当作交易日可用率。

## 三轮连续故障占定时失败的 13/18

| 时间 | 证据与判断 | 已有措施与复发处理 |
| --- | --- | --- |
| 11 月 2–6 日 | 5 次均在导入时缺 six | 已锁依赖。干净环境按两个依赖文件安装，执行 pip check 和导入验证。升级先在分支测试，失败时恢复上次通过的依赖组合。 |
| 12 月 21–25 日 | 每次自选报两条错误。25 日产物重放和 OPS-010 记录确认 688121 退市后历史窗口不足，前四天按相同症状归组 | 已上线生命周期处理。核对当日上市快照，已证实终止的保留空行，停牌保留实际成交日。状态未知或有效股异常仍阻止发布。 |
| 12 月 28–30 日 | 三次均延迟至北京时间次日凌晨，自选把未完成交易日写入榜单 | OPS-011 已在本地固定目标日。上线后必须全量采集，核对目标、三个榜单、图表和线上清单。错误日期的旧产物不能直接复用。 |

重试后成功的两次推送还暴露了 [10 月 7 日 Pages 500](https://github.com/icefly1991/feng-team-stock-dashboard/actions/runs/37637670031/attempts/1) 和 [11 月 11 日跨过北京时间 16 点后成长榜选日变化](https://github.com/icefly1991/feng-team-stock-dashboard/actions/runs/42981139386/attempts/1)。这两次首次失败不计入上面的失败数。

## 先判断线上是否受影响

100 次监控中 11 次成功、3 次跳过、86 次失败。逐条查看失败日志，71 次在日期、七个文件哈希和核心榜单通过后报告局部缺失，13 次发现日期落后，2 次在 11 月 8 日返回 HTTP 404。重复检查同一版本可能多次报错。[局部缺失样例](https://github.com/icefly1991/feng-team-stock-dashboard/actions/runs/52175920716)和[过期样例](https://github.com/icefly1991/feng-team-stock-dashboard/actions/runs/52913248208)需要不同处置。

1. 查看线上 update-health.json 的 run_id、trade_date 和 warnings，对照交易日历、最新构建目标和正在执行的任务。局部缺失查对应代码、历史行情、复权因子与实际末日，保留排名和空值。监控摘要分类，原失败状态与页面提示保留。
2. 若日期落后，先看有无同目标任务在运行。没有任务时检查定时工作流是否启用、队列与 Actions 可用性。无可用产物时在 main 全量运行 Deploy Dashboard，留空 reuse_data_run_id。重跑旧提交不会带上新修复。
3. 若采集失败，按股票、复权方式、目标日定位。11 月 11 日有超时证据，不能确认每条错误的底层原因。10 月 12 日与 12 月 11 日只记录 ValueError，无法追溯究竟为空、价格不一致还是无效行情。新逻辑对空 K 线补取一次，仍异常则拒绝。检查权限、配额和源端就绪情况，避免无条件重复采集。
4. 若 Pages 超时或发布标识不符，先核对线上版本及是否已有更新版本。已正确上线的仅重验，禁止用旧版本覆盖新版本。仅部署失败、提交仍适用、目标仍最新且 Pages 产物有效时重跑失败的部署作业。否则选择完整的同交易日产物，经 recheck 和 seal 复核，或全量重建。
5. 恢复验收需确认目标交易日、两个复权池、成长榜、小市值 250/100、图表价格和日期、线上发布标识和七个文件哈希。记录局部缺失的增减。下一次定时运行单独验收，手动成功不能代表定时已恢复。

## 下一步建议与验收条件

| 优先级 | 可能的风险 | 建议措施与验证 |
| --- | --- | --- |
| P0 | 当前线上仍运行旧逻辑 | 发布 OPS-011 后全量重建。模拟午夜、年度转换和 16 点边界，再观察连续 5 个交易日。 |
| P0 | 任务未触发、排队过久、源端尚未就绪 | 在北京时间 20 点和次日早间检查目标日。已更新或正在运行就退出。仅对缺跑及明确暂时性错误按目标日限补一次。重试前复核日历和最新提交，记录补跑次数，避免循环。演练两次同时触发只产生一次有效补跑。 |
| P1 | 接口限流、凭据失效、全市场快照只有部分返回、缓存污染 | 采集前抽查目标日 daily 和 daily_basic 的覆盖及日期。空响应和 429/5xx 限次退避，权限错误直接失败。异常缓存跳过并重新取数。注入残缺快照时不得生成有效排名。 |
| P1 | 上线传播慢、重复部署、辅助任务中断 | 按发布标识和构建目标复验，缓存保存失败可继续。将验证与重新部署分开，先查线上再决定是否需要部署。模拟旧版本返回、文件损坏以及 Pages 500。 |
| P1 | 同一平台的发布和监控一起停摆 | 用独立于 Actions 的只读检查定期验证线上日期与清单，记录到状态页。沿用通知关闭设置，不产生邮件或 Issue。 |
| P2 | 旧日志过期、重复告警掩盖真实故障 | 保留脱敏的交易日、提交、耗时、失败阶段、缺失变化和恢复时间。分别统计按时发布率、补跑恢复率、连续过期日数。建议目标为连续 30 个交易日无跨日积压，任何错误数据均不得通过验收。 |

以上补跑、外部检查和长期指标为建议，尚未启用。监控依赖同一 Actions 平台，单靠增加 cron 无法覆盖平台整体故障。

## 最终失败运行索引

| 日期与日志 | 触发方式 | 观察结果 |
| --- | --- | --- |
| [2026-07-09](https://github.com/icefly1991/feng-team-stock-dashboard/actions/runs/29014353641) | schedule | 构建取消，日志已过期 |
| [2026-10-12](https://github.com/icefly1991/feng-team-stock-dashboard/actions/runs/38199690568) | push | 300590 前复权 K 线校验异常 |
| [2026-11-02](https://github.com/icefly1991/feng-team-stock-dashboard/actions/runs/41498993803) | schedule | 缺少 six |
| [2026-11-03](https://github.com/icefly1991/feng-team-stock-dashboard/actions/runs/41671579703) | schedule | 缺少 six |
| [2026-11-04](https://github.com/icefly1991/feng-team-stock-dashboard/actions/runs/41865275301) | schedule | 缺少 six |
| [2026-11-05](https://github.com/icefly1991/feng-team-stock-dashboard/actions/runs/42064352370) | schedule | 缺少 six |
| [2026-11-06](https://github.com/icefly1991/feng-team-stock-dashboard/actions/runs/42247226685) | schedule | 缺少 six |
| [2026-11-08](https://github.com/icefly1991/feng-team-stock-dashboard/actions/runs/42464945903) | push | 小市值 2 条错误被拦截 |
| [2026-11-09](https://github.com/icefly1991/feng-team-stock-dashboard/actions/runs/42676501238) | schedule | Pages 部署超时 |
| [2026-11-11](https://github.com/icefly1991/feng-team-stock-dashboard/actions/runs/43055102538) | schedule | 自选 1 条错误，同阶段有接口读取超时 |
| [2026-11-19](https://github.com/icefly1991/feng-team-stock-dashboard/actions/runs/44576089813) | schedule | 线上发布标识与本次运行不符 |
| [2026-12-11](https://github.com/icefly1991/feng-team-stock-dashboard/actions/runs/48690552677) | schedule | 301113 前复权 K 线校验异常 |
| [2026-12-21](https://github.com/icefly1991/feng-team-stock-dashboard/actions/runs/50862614105) | schedule | 自选 2 条错误，退市处理故障期 |
| [2026-12-22](https://github.com/icefly1991/feng-team-stock-dashboard/actions/runs/51100958228) | schedule | 自选 2 条错误，退市处理故障期 |
| [2026-12-23](https://github.com/icefly1991/feng-team-stock-dashboard/actions/runs/51372642418) | schedule | 自选 2 条错误，退市处理故障期 |
| [2026-12-24](https://github.com/icefly1991/feng-team-stock-dashboard/actions/runs/51616805911) | schedule | 自选 2 条错误，退市处理故障期 |
| [2026-12-25](https://github.com/icefly1991/feng-team-stock-dashboard/actions/runs/51808667604) | schedule | 自选 2 条错误，退市处理故障期 |
| [2026-12-28](https://github.com/icefly1991/feng-team-stock-dashboard/actions/runs/52363266679) | schedule | 自选交易日比预期晚一天 |
| [2026-12-29](https://github.com/icefly1991/feng-team-stock-dashboard/actions/runs/52564108108) | schedule | 自选交易日比预期晚一天 |
| [2026-12-30](https://github.com/icefly1991/feng-team-stock-dashboard/actions/runs/52786769940) | schedule | 自选交易日比预期晚一天 |
