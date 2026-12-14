# 有词 · V3.0 M0 与 M1 开发与验证记录

2026 年 12 月 13 日 · 对应[技术方案第 16–18 节](有词-OwnWords-技术方案与分阶段开发计划-v3.0.md#16-阶段计划与责任分工)的 T01–T05。

**当前可验收的流程**　从词库选一个语块，生成或手写双语表达，选中原文里的实际词形，填写使用场景、意图和义项。再次用同一说法表达同一意图时可以新增例句，共用原有进度。在表达详情查看已经确认的用法。用户也可以只存表达。

## 交付清单

| 任务 | 代码和样例 | 验收结果 |
|---|---|---|
| T01 术语与案例 | [共用 JSON 样例](../docs/contracts/scene-links-v3.json) | 前后端使用同一份下班散步样例。覆盖一个词两种意思、两场景、近义替换、否定、提示和纠正。future 区为以后阶段的预期结果 |
| T02 契约与开关 | [系统能力](../apps/api/ownwords/system_routes.py)、[输入校验](../apps/api/ownwords/schemas.py)、[客户端类型](../apps/web/src/api-types.ts) | 功能默认关闭。按账号限制写入。未配置 AI 可手填，冲突保留草稿，切账号隔离 |
| T03 数据 | [0011 迁移](../apps/api/migrations/versions/0011_scene_chunk_links.py)、[模型](../apps/api/ownwords/models.py)、[初始化](../apps/api/ownwords/initialize_links.py) | 空库与 0010 升级通过，复合外键拒绝串场及跨账号引用。版本标记与进度初始化一起提交 |
| T04 保存事务 | [用法服务](../apps/api/ownwords/link_service.py)、[保存路由](../apps/api/ownwords/expression_routes.py)、[批量变更](../apps/api/ownwords/expression_changes.py) | A02、A10 通过。显式确认、请求重放、引用失效、保留其他材料中的例句、最后一个例句失效时暂停 |
| T05 语块入口 | [WordPractice](../apps/web/src/WordPractice.tsx)、[LinkConfirm](../apps/web/src/links/LinkConfirm.tsx)、[表达详情](../apps/web/src/ExpressionDetail.tsx) | 选择最多 3 项，原文高亮，同词多次出现可选位置。保存显示新增、复用与例句数量 |

## 如何在独立环境验收

项目根目录下已安装 Node 24 和 apps/api/.venv 时，可用下面的命令启动独立的本地测试实例。使用临时目录覆盖存储路径，关闭认证并清空外部服务密钥。此示例占用 18110 端口，使用后按 Ctrl+C 停止。

```sh
npm run build
(
  cd apps/api || exit 1
  export STORAGE_ROOT="$(mktemp -d)" DATABASE_URL='' AUTH_ENABLED=false
  export APP_ALLOWED_ORIGINS=http://127.0.0.1:18110
  export TEXT_API_KEY='' STT_API_KEY='' V3_LINKS_ENABLED=true V3_LINK_OWNERS=local-owner
  .venv/bin/python -m ownwords.manage migrate &&
  .venv/bin/python -m ownwords.initialize_links &&
  .venv/bin/python -m uvicorn ownwords.main:app --host 127.0.0.1 --port 18110
)
```

1. 打开 [本地测试页](http://127.0.0.1:18110/#new/word)，从「职场常用词组」选 take ownership。点「手动填写双语表达」，填写英文 I took ownership of the project. 与中文「我主动承担了项目责任」。
2. 场景填「工作 / 交接」，选择要练的用法。意图填「讲述如何接手项目」，义项填「主动承担责任」，英文原文片段填 took ownership。保存后应新增 1 项用法。刷新详情可见待首练。
3. 新建另一份表达，英文改为 I took ownership of the handover.，沿用场景、意图与义项。应复用 1 项，新增 1 条例句。选择「仅保存表达」时不写新用法。
4. 修改其中一份的标题，已有引用保留。删除这份表达后，另一份仍保留有效用例。移除最后一个例句后，服务端暂停该用法，保留旧引用。暂停管理页面按 M2 计划接入。

## 接口和数据约定

- GET /api/v1/system 返回 capabilities。服务端读取 V3_LINKS_ENABLED，默认 false。V3_LINK_OWNERS 为以逗号分隔的 owners.id，空名单表示开启时允许所有账号。客户端遇到缺省能力沿用原流程。link_training、review_groups 在 M1 固定为 false。
- POST /api/v1/expressions 可带 confirmed_links。缺省或空数组只保存表达。每项用 scene 和 word 定位本材料的场景与语块，服务端按所属用户及规范化的 gloss_zh、intent_zh 复用义项和意图。新建用法处于 pending。确认位置用从零开始的句序和 Unicode 码点，区间左闭右开。每次最多 3 项。
- GET /api/v1/expressions/{id} 在开关开启时返回单句 unit_id 和有效引用 confirmed_links。PUT 附 expected_revision，补充用法时还须提供 client_request_id。复用已保存的单句时须传对应 unit_id。新建单句用提交的句序。省略确认字段保留仍有效的引用。
- 写响应含 link_summary。相同用户、操作和请求号的相同请求返回原摘要与当前材料。新材料即使内容一样也要用新请求号。换号后同一用法仍复用。现有单份及批量保存的旧摘要算法保留。
- 403 表示开关关闭，404 表示不可访问，409 表示请求摘要或版本冲突，422 表示输入、引用、归属或词形校验失败。出错不部分写入。手动更改引用后可重试或明确只存材料。
- 句子顺序调换仍按原单句 ID 追踪。变更中英正文会生成新单元，旧引用保留为无效记录，避免把旧证据自动绑定到改写后的句子。若同次编辑显式确认新例句，先完成新绑定再检查是否需要暂停。暂停或归档项目不会因添例而重新激活。

## 首次初始化与停用

0011 只创建表和索引。首次确认用法会在同一事务内写账号与发布版本标记。也可在目标库完成备份、迁移后从 apps/api 运行 `.venv/bin/python -m ownwords.initialize_links` 预览，附 `--apply --owner-id local-owner` 才对指定账号执行。省略账号且加 --apply 会处理所有未初始化账号。预览与执行分别报告待处理、已处理、跳过和涉及用法数。

首次初始化只清零 V3 用法进度，个人材料、场景、词库、锚点和音频不动。旧成绩没有导入 V3。关闭开关停止新增确认并隐藏确认界面，编辑和删除仍维护已有引用。重新启用不会清零新进度。停用时保留表与标记，避免降级删除数据。

## 验证和下一阶段边界

- 工作区包含同步开发的列表分页改动。最后一次全量运行通过后端 233 项、前端 144 项、远程访问 2 项。包含 [23 项新增后端用例](../apps/api/tests/test_scene_links.py) 和 [5 项新增前端用例](../apps/web/src/WordPractice.test.tsx)。npm run check、Vite 生产构建与变更文件空白检查通过。后端有既有的 Starlette 测试客户端弃用警告。
- 无头 Chrome 在 390 × 844 视口通过真实本地 API 完成两份材料的新增、复用、刷新与详情检查。使用临时数据库，未连接模型、未清空实际业务数据。此次没有做 iOS 真机验收。
- 旧词库标熟、单句队列和成绩相关回归测试在 M2 切换时替换。语音和服务器重转相关测试在 M3 调整。M1 未切换旧练习流程。场景和批量创建的确认组件、双向用法查询、万条词库及旧成绩全面隔离由 T06–T08 完成。A12 的完整切换验收仍留在 M2。
- 工作区中的 0012_library_indexes 已接在 0011 后面，后续证据表和分组表以实施时的 Alembic head 为准，顺延原方案的建议编号。合入时需确保迁移按父版本顺序发布。
