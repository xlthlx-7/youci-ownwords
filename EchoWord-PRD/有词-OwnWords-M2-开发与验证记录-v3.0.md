# 有词 · OwnWords V3.0 M2 开发与验证记录

2026-12-13 · [技术方案与分阶段开发计划](有词-OwnWords-技术方案与分阶段开发计划-v3.0.md) · P0-A 建立关联

## 开发范围

本阶段完成 T06–T08 的本地开发与隔离库验证。用法由账号、场景、表达意图和语块义项共同确定。同一项用法可以有多条例句，从场景和语块两端访问的是同一个 ID。只保存材料不会创建用法。原句练习提供本次反馈。单项用法结算、分组复习、到期调度和主动归档仍由后续阶段实现。

| 任务 | 当前行为 | 主要实现 |
|---|---|---|
| T06 三入口 | 从语块、场景、批量材料及已有表达确认用法。引用来自具体单句，可核对实际词形与位置。未配置 AI 时可手填。每份材料最多确认 3 项，一批最多 50 份、200 句。任一引用无效时整批回滚 | [确认组件](../apps/web/src/links/LinkConfirm.tsx)、[批量预览](../apps/web/src/BatchImport.tsx)、[保存事务](../apps/api/ownwords/expression_routes.py) |
| T06 双向查看 | 一级场景包含子场景，也可只看本级。语块详情按义项显示场景和意图。两端可分页查看例句、锚点和来源并暂停或恢复。无有效例句时先补充，已归档项只读 | [用法接口](../apps/api/ownwords/link_routes.py)、[两端共用列表](../apps/web/src/links/UsageList.tsx) |
| T07 万条词库 | 自建库最多 10,000 条。预设库只读，可复制。文件上限 10 MiB，预览前 20 条。服务端去首尾空白并用 casefold 去重，先到者保留。超额报告重复数与超出条数，输入保留。移除词条后仍可从「我的词汇」找回用法 | [词库接口](../apps/api/ownwords/wordbanks.py)、[导入流程](../apps/web/src/wordbanks/useWordBankOperations.ts)、[首页](../apps/web/src/Home.tsx) |
| T08 进度隔离 | 每个账号按发布版本初始化一次。旧资料和成绩保留，旧成绩不参与 V3 排序或结算。关闭标熟写入，隐藏单句等级，原句队列及草稿使用独立缓存键。即时反馈和后台任务共用同一账号开关 | [初始化](../apps/api/ownwords/link_service.py)、[查询](../apps/api/ownwords/training_queries.py)、[反馈写入](../apps/api/ownwords/training_results.py) |

### 接口与并发约定

- `GET /api/v1/links` 支持 scene_id、scene_path、direct、word_id、sense_id、status、q、offset 和 limit。默认排除归档。详情 `GET /api/v1/links/{id}` 对有效例句分页。
- `POST /api/v1/links/{id}/actions` 接收 action（pause 或 resume）、expected_revision 和 client_request_id。重试返回原回执，版本冲突返回 409。暂停保留排期，恢复时有排期回到在练，否则回到待首练。
- `GET /api/v1/wordbanks/{id}/entries` 与现有 learning 路径共享实现。V3 返回本页用法数量和分状态计数，未关联是查询条件。首页使用 `GET /api/v1/wordbanks/{id}?compact=true`，按需传 target 或 after。编辑、复制、导出才需要完整词表。
- 新库先调用 `POST /api/v1/wordbanks/import/preview`。已有库向 `POST /api/v1/wordbanks/{id}/import` 提交版本号、增量词条及请求号。先用 preview=true 获取统计，再以相同内容和请求号正式提交。提交在写锁内核对版本，冲突时保留输入，重新预览。
- 批量表达使用原有批量接口，每个条目可传 confirmed_links。相同请求重试复用原回执。未选择用法的材料不会因同批其他材料已选择而建立关联。

## 启用和复核

沿用 [M0 与 M1 隔离环境命令](有词-OwnWords-M0-M1-开发与验证记录-v3.0.md#如何在独立环境验收)。工作区当前迁移头为 `0012_library_indexes`，依赖 `0011_scene_chunk_links`。M2 复用现有用法表和词库 JSON。后续练习迁移编号应接在当前 head 后。

- 默认 `V3_LINKS_ENABLED=false`。测试开启时，API 和 worker 使用相同配置。可用 `V3_LINK_OWNERS=local-owner` 限定本地账号，多个 owners.id 用英文逗号分隔。开启且名单为空时覆盖所有账号。刷新后核对系统能力 link_confirmation=true、link_training=false、review_groups=false。
- 首次进入 V3 时，系统能力请求会检查发布标记。首次初始化在 SQLite 写锁内重新检查账号与版本，清空该账号已有试验用法的排期、连胜和结果，写入待首练及标记。已有 v3.0 标记的 M1 账号跳过。关闭开关保留 V3 数据，重新打开不再重置。
- 本次只操作临时库。面向已有环境启用前，先备份并对账，等待旧任务结束，升级迁移并同步 API 与 worker。初始化工具 `python -m ownwords.initialize_links` 默认为预览。不要对已初始化账号删除标记或重复手动清零。

### 可复现的浏览器验收

1. 从场景「生活 / 散步」手填 “I unwind after work.”，选 unwind，填写义项「放松」和意图「说明我怎么放松」。
2. 批量导入 “I unwind by taking a walk.” 及中文对照，选相同场景、语块、义项和意图。在场景展开该用法，应看到两条例句。
3. 在场景暂停，点「查看语块」进入语块详情并恢复。此时仍为同一 ID，未结算过的用法恢复为待首练。
4. 新建词库，导入 unwind、Unwind 和 test，检查新增 2 条、重复 1 条。筛选待首练只显示 unwind。从该词手填 “I unwind outside.” 并确认相同用法。最终只有 1 项用法、3 条有效例句。

以上步骤已在 390 × 844 的无头 Chrome、临时数据库和关闭外部模型的环境中通过。未做真实 iOS 设备、云端模型或正式环境验收。

## 验收结果

| 编号 | 已验证结果 |
|---|---|
| A01 | 三入口同一 ID，双向反查一致。跨账号不可操作，重复请求不重复建例句 |
| A02、A10 | 显式选择组合，换场景或义项另建。改标题保留进度，改句重验，最后一条例句失效后暂停 |
| A03 | 200 句未选择用法时只保存材料。批量错误回滚。流式失败恢复、保留输入与半成品不可保存沿用模拟测试 |
| A12 | 初始化前后逐行比较词库、场景、语块、表达、句子、关联、训练单元与音频引用。并发首次访问只写一个标记，重开库后跳过重置。原句即时与后台反馈均未新增旧成绩 |
| A13 | 新建、复制、增量导入至 10,000 条成功。10,001 条整批拒绝。两次导入争用最后一个名额，一次成功、一次 409，原库及顺序不变 |

[后端验收用例](../apps/api/tests/test_link_rollout.py) 与 [M1 事务回归](../apps/api/tests/test_scene_links.py) 均通过。全量后端 242 项、前端 147 项、远程访问脚本 2 项通过，另通过 TypeScript 检查、Vite 生产构建、相关 Python 文件 Ruff F 检查和 git diff --check。后端保留一条 Starlette TestClient 弃用警告。

## 万条库基准

在 apps/api 运行 `PYTHONPATH=. .venv/bin/python -B tests/benchmark_v3_library.py`。脚本在临时库迁移至 head，创建 10,000 条自建词汇。密集样本有 2,000 句，每句关联两个场景，共 4,000 项用法。每种请求预热一次后测 30 次，P95 取升序第 29 个值，包含进程内 HTTP 处理和序列化。

| 材料 | 请求 | SQL 数 | 中位数 | P95 | 未压缩响应 |
|---|---|---:|---:|---:|---:|
| 空 | 首字母排序前 20 条 | 5 | 20.4 ms | 21.1 ms | 2,572 B |
| 空 | 待首练筛选 | 4 | 11.7 ms | 12.1 ms | 289 B |
| 空 | 首页词库摘要 | 4 | 6.9 ms | 7.1 ms | 385 B |
| 2,000 句 | 首字母排序前 20 条 | 7 | 26.0 ms | 26.9 ms | 2,822 B |
| 2,000 句 | 待首练筛选 | 7 | 26.8 ms | 27.2 ms | 2,701 B |
| 2,000 句 | 首页词库摘要 | 4 | 7.2 ms | 7.3 ms | 385 B |

查询计划按主键定位库，通过 json_each 展开，按账号和规范词索引连接词条，再用临时 B 树排序。状态筛选额外查询义项及关联。两阶段累计进程峰值 RSS 分别为 132.2 和 133.7 MiB，包含测试客户端和造数。另一次并发导入中两个 BEGIN IMMEDIATE 耗时分别为 0.01 和 10.03 ms。

本机普通列表达到不超过 8 条 SQL、P95 低于 250 ms 的目标，首页词库摘要小于 50 KiB，暂保留 JSON 存储。数据不含网络、设备渲染或长期并发负载，预发布机型仍需复测。组题性能随分组功能落地后再测。
