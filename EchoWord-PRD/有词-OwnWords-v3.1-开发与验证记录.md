# 有词 v3.1 · 开发与验证记录

2026-12-14 · [产品基线](有词-OwnWords-产品基线-v3.1.md) · [分阶段开发计划](有词-OwnWords-分阶段开发计划-v3.1.md) · [隔离库恢复演练](有词-OwnWords-v3.1-隔离库恢复演练.md)

**当前在 M6 本地验收。** N1 至 N5 已实现，四条学习路径通过本机 Chrome 检查。真机、双实体设备、真实语义盲评和用户试点仍待执行。没有部署上线。

## 先试一遍

完成项目环境安装后，从仓库根目录运行 `npm run preview:learning`，打开 [样例首页](http://127.0.0.1:8017/#home)。这是仅监听本机的样例服务，使用合成材料和单独的 SQLite 库。它不读取项目的 .env，不需要外部模型密钥。可手写、录音回听、从本地词义中推荐说法，未配置自动生成和语音转写。

1. **词汇新学**　选「职场英语 → 工作 → 顺序 → 新学 6 词」。第一组自动取 5 词，直接看到 push back。输入「客户电话，周会晚半小时」，手写 “Could we push back the meeting by half an hour?”，确认「工作 / 周会」和「推迟周会」。保存后覆盖从 24/30 变为 25/30，首练可以稍后再做。
2. **续学**　在第 3 词存草稿，从首页草稿恢复并改为旅游，第 4 词仍用工作。组末选「继续学 1 词」。学完后显示「本书的词都有了用法」，保留待首练和复习入口。
3. **场景新学**　切到场景，选「新学 → 记录新表达」。填「旅游 / 行程调整」和「把旅行推迟到周六」。可复用工作中学过的 push back，确认第二个具体场景的用法。词书覆盖不重复增加。
4. **两种复习**　词汇选「工作」后复习，先凭中文意图回忆语块。结束该组，再从场景复习进入，优先用自己的话回答英文问题。跳过、拒绝录音均不算忘记。明确点「没想起来」后，同一用法在两个入口同步扣除。

样例进度保存在 `.cache/learning-preview-8017/`，重启后继续。需要重复演示时可在另一个空闲端口启动临时样例，不会重置旧库。

```sh
apps/api/.venv/bin/python scripts/preview-learning.py --port 8018 --temporary
```

## 阶段进度与实现

| 阶段 | 本轮结果 | 关键位置 |
| --- | --- | --- |
| N1 义项与统计 | 同形不同义分开，同义项跨书复用。缺义项单列，自建库去重后最多 10,000 条 | [词书投影](../apps/api/ownwords/book_targets.py) · [词书管理](../apps/web/src/WordBanks.tsx) |
| N2 自动组词 | 首页先选书、场景和顺序。默认每组 5 词，可设 3 至 10。组内顺序固定，可跨日恢复 | [首页](../apps/web/src/home/LearningCard.tsx) · [新学组](../apps/api/ownwords/learning_groups.py) |
| N3 逐词表达 | 逐词提问、单词换场景、草稿、手写或 AI、原句引用、确认、首练、暂缓和尾组 | [逐词表达](../apps/web/src/learning/ExpressionLesson.tsx) · [确认](../apps/web/src/learning/ConfirmUsage.tsx) · [组内导航](../apps/web/src/learning/LearningSession.tsx) |
| N4 场景拓展 | 从原意查找适合的已学说法，可选 1 至 3 个语块、手动补充或仅保存表达 | [本地检索](../apps/api/ownwords/study_suggestions.py) · [语块选择](../apps/web/src/learning/ChooseSenses.tsx) |
| N5 复习联调 | 复习可按词书、场景或二者交集。两入口同用一条排期，补练保留首答 | [候选范围](../apps/api/ownwords/review_groups.py) · [单项练习](../apps/web/src/review/LinkPractice.tsx) |
| M6 / T17 | 本地回归、容量、并发、权限模拟、备份和回退通过。实体设备及真实服务仍待验收 | [恢复演练](有词-OwnWords-v3.1-隔离库恢复演练.md) · [浏览器用例](../scripts/check-learning.cjs) |
| M6 / T18 | 已对合成样例验证统计公式。尚未招募、分组、预锁定真人用法或发起测评 | [只读统计和离线测算](../apps/api/ownwords/learning_metrics.py) |

### 本轮界面实测

首页已移除最近表达。词汇卡片与组末都只显示当前学习场景。点开可搜索、切换分类或输入新名称。选择具体场景只会缩小复习和待首练范围，词书覆盖和未学数保持不变。

| 410 × 708 首页 | 选择学习场景 | 选择「工作 / 周会」后 |
| --- | --- | --- |
| ![首页](../output/design/ownwords-learning-v3.1/home410.png) | ![选择面板](../output/design/ownwords-learning-v3.1/picker.png) | ![具体场景](../output/design/ownwords-learning-v3.1/selected410.png) |

以下是 Chrome 在 390 像素宽视口下的实际应用截图。原型保留在[产品基线](有词-OwnWords-产品基线-v3.1.md)。

| 首页 | 自动出词 | 确认用法 |
| --- | --- | --- |
| ![首页](../output/design/ownwords-learning-v3.1/home390.png) | ![第一个词](../output/design/ownwords-learning-v3.1/word.png) | ![原句引用](../output/design/ownwords-learning-v3.1/quote.png) |
| 场景推荐 | 词汇回忆 | 场景问答 |
| ![复用说法](../output/design/ownwords-learning-v3.1/hints.png) | ![场景回忆](../output/design/ownwords-learning-v3.1/reviewWords.png) | ![自由问答](../output/design/ownwords-learning-v3.1/reviewScene.png) |

[320 像素首页](../output/design/ownwords-learning-v3.1/home320.png) · [桌面首页](../output/design/ownwords-learning-v3.1/home1150.png) · [首次练习](../output/design/ownwords-learning-v3.1/first.png) · [第 3 词续学](../output/design/ownwords-learning-v3.1/resume.png) · [5 词组末](../output/design/ownwords-learning-v3.1/five.png) · [尾组](../output/design/ownwords-learning-v3.1/one.png) · [多语块确认](../output/design/ownwords-learning-v3.1/multi.png) · [拒权提示](../output/design/ownwords-learning-v3.1/denied.png) · [复习后首页](../output/design/ownwords-learning-v3.1/after.png)

## 数据核对与接口

词书按账号、规范化词面和释义匹配。同一书中重复项保留最早位置。词义相近时，用户可以显式复用原释义。未创建用法的词条只存在于词书目录，不批量生成空用法或个人成绩。虚拟「我的词汇」收纳没有归入实体词书的个人词义。

| 甲账号操作 | A 书已学 / 总数 | B 书已学 / 总数 | 原因 |
| --- | --- | --- | --- |
| A 收录 push back、bank 银行，B 收录 PUSH BACK、bank 河岸 | 0/2 | 0/2 | 暂无已确认的用法 |
| 确认工作场景的 push back 和银行义 | 2/2 | 1/2 | 同义项跨书复用，河岸义仍未学 |
| 再确认一条旅游场景的 push back | 2/2 | 1/2 | 新场景可以单独练习 |
| 暂停工作用法或归档其他用法 | 不变 | 不变 | 保留已确认的关联 |
| 删最后例句，随后在测试库移除最后关联 | 删例句时保留覆盖，移除最后关联后回到未学 | 同一义项同步变化 | 仅测试数据语义，未增加永久删除按钮 |

词书进度满足 `total = covered + unseen`，缺释义的 `unresolved` 单列。工作、日常、旅游仅改变新学提问方向。默认模式下可由 AI 根据每次个人表达建议具体场景。复习和待首练按所选范围过滤，一级场景包含子场景。未选择候选、生成失败、草稿和仅保存表达都不会创建用法。

| 接口，统一前缀 /api/v1 | 约定 |
| --- | --- |
| GET /review/home | 首页返回词书覆盖、待首练、到期、活动新学组和活动复习组。可传 scene_id 查询交集 |
| POST /learning/groups | 提交 bank_id、scene、order 与 client_request_id。服务端决定组大小和词序。续组用 previous_group_id |
| GET /learning/groups/{id} | 返回当前步骤与组摘要，重新核对词书和已确认状态。首练阶段返回引用和可恢复的练习 ID |
| POST /learning/groups/{id}/confirm | 校验账号、组项、版本、义项和引用。表达、用法、组项变更在同一事务内写入 |
| POST /learning/groups/{id}/step 或 /end | 暂缓、前进或结束。操作号重放返回当前进度，内容冲突报错 |
| POST /learning/suggestions | 仅检索本账号，按原意匹配和跨场景使用机会排序。额外 AI 推荐和生成由用户主动发起 |
| POST /review/groups | new 表示已确认的待首练用法，review 表示到期复习。两者都可同传 bank_id 和 scene_id |

**实现取舍**　复用原确认页的引用校验、录音组件、练习与结算服务，新增专用逐词页面。词书索引采用词面和释义的组合键，新学组另存位置和版本。每账号可保留一组新词和一组复习。未上传的草稿、当前选择和出词偏好按账号保存在本机，组大小和已确认进度按账号保存在服务端。

**开关**　常规配置默认 `V31_LEARNING_ENABLED=false`。开启新版还要求 `V3_LINKS_ENABLED`、`V3_REVIEW_ENABLED`、`V3_GROUPS_ENABLED` 全部开启，并满足 `V3_LINK_OWNERS` 范围。语义核验有独立配置和用户授权。撤回新版入口不会清空进度。详见 [配置示例](../.env.example) 和 [样例启动器](../scripts/preview-learning.py)。

## M6 本地验收结果

本轮使用基于 `2bb83a3` 的本地工作区（含未提交实现），数据库版本 `0018_learning_groups`，Node 24.14.0、Python 3.12.14。Chrome 使用独立临时样例库和全新浏览器上下文，仅连接本机。以下为本次实际运行记录。

| 项目 | 结果 |
| --- | --- |
| `npm run test:api` | 337 项通过。FastAPI 测试客户端有一条 Starlette / httpx 弃用警告 |
| `npm test` | 35 个测试文件，188 项通过 |
| `npm run check`、`npm run build` | TypeScript 检查和 Web 构建通过 |
| `npm run test:remote` | 2 项脚本测试通过，未连接远程环境 |
| `git diff --check`、增量 Python 文件 Ruff F 类检查 | 通过 |
| [浏览器回归](../scripts/check-learning.cjs) | 首页宽度 320、390、410、1150 均未横向溢出。390 像素走完四条路径，无页面脚本异常或 HTTP 错误 |
| [恢复演练](有词-OwnWords-v3.1-隔离库恢复演练.md) | 升降级往返、备份恢复至空目录、关停后重开入口通过 |

### U01 至 U08 追踪

| 编号 | 操作与预期 | 实测与证据 |
| --- | --- | --- |
| U01 | 两书同义、同词两义、草稿、移除例句与最后关联 | [词书用例](../apps/api/tests/test_learning_catalog.py) 验证 2/2 与 1/2。最后例句删除后保留覆盖，最后关联移除后未学加一 |
| U02 | 新书无用法仍可开组，容量边界和跨账号隔离 | [容量](../apps/api/tests/test_learning_catalog.py) 与 [开组](../apps/api/tests/test_learning_groups.py) 验证 10,000 成功，10,001 拒绝且原书未变。另一账号无法读取或变更当前组 |
| U03 | 乱序无放回、跳过已学、并发、跨日、组大小变化 | [组内状态](../apps/api/tests/test_learning_groups.py) 在第 3 词跨北京时间午夜，原组保持 5 词，新设置 10 从下组生效。并发请求返回同组，同一前组仅一个后继 |
| U04 | 5 加 1、存稿、单词改场景、断网与恢复 | [浏览器](../scripts/check-learning.cjs) 走完 24→30、待首练 1→7。第 3 词改旅游，第 4 词工作。首练刷新返回同一 ID。[编辑与重试](../apps/web/src/learning/ExpressionLesson.test.tsx) 和 [首练接续](../apps/web/src/learning/PracticeHandoff.test.tsx) 验证断网重发及双页进入 |
| U05 | 工作转旅行、多选、只保存、AI 失败 | [候选检索](../apps/api/tests/test_study_suggestions.py) 和浏览器验证跨场景复用。旅行词书覆盖不变，旅行场景因 push back 和 trip 增加两项。只保存表达未增加待练 |
| U06 | 父子场景交集、改名、移除、虚拟库和续组 | [交集测试](../apps/api/tests/test_learning_review.py) 验证 7 项到期中仅 6 项属工作，按 5 和 1 取完。旅游仍待复习。[范围变更](../apps/api/tests/test_review_groups.py) 验证改名与失效 |
| U07 | 不同入口并发作答、短语扩句、跨日和归档 | [结算](../apps/api/tests/test_link_review.py) 和 [跨入口](../apps/api/tests/test_learning_review.py) 验证同一学习日一条结果、12 小时保护、3/7/14/30 天间隔与归档资格。扩句保留首答 |
| U08 | 拒权、退出、语义超时、关闭入口与隐私 | **本地模拟通过**。拒权后已处理仍为 0，明确忘记后词书到期从 6 变 5。新提示事件与重放回执不存提示原文。[统计](../apps/api/tests/test_learning_metrics.py) 只输出汇总数。真实设备未测 |

原计划 A01 至 A03、A10、A12、A13 由 [确认与引用](../apps/api/tests/test_scene_links.py)、[初始化和导入](../apps/api/tests/test_link_rollout.py) 等回归覆盖。A04 至 A07、A08 至 A09、A14 至 A15 由 [单项练习](../apps/api/tests/test_link_practice.py)、[排期](../apps/api/tests/test_link_review.py) 和 [分组](../apps/api/tests/test_review_groups.py) 覆盖。A11 的跨端部分和 A16 只有 [接口模拟](../apps/api/tests/test_ios_accounts.py) 和前端回归证据，真机验收仍开放。

### 10,000 条词书基准

[基准脚本](../apps/api/tests/benchmark_learning.py) 使用临时 SQLite 和 FastAPI TestClient。每个场景执行 31 次，去掉首次预热，取后 30 次升序第 29 个样本。单位为毫秒，首页体积为原始响应字节数。数据来自本机测试，未包含公网和手机渲染耗时。

| 样例 | 列表 P95 | 待首练筛选 P95 | 首页 P95 | 首页体积 | 顺序开组 P95 | 乱序开组 P95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 个已学义项 | 10.05 | 10.04 | 6.58 | 1,228 B | 10.50 | 11.66 |
| 2,000 个已学义项、4,000 条用法 | 14.27 | 14.82 | 33.12 | 1,543 B | 15.04 | 14.24 |

两种样例的列表 P95 均低于计划建议的 250 毫秒，首页均小于 50 KiB。浏览器检查需要本机可解析的 Playwright 和可用的 Chromium，可用 CHROME_PATH 指向本机浏览器。浏览器用例自行启动并关闭 18936 端口的临时库，截图保存在 `.cache/learning-check/`。

```sh
npm run test:api
npm test
npm run check
npm run build
npm run test:remote
node scripts/check-learning.cjs
(cd apps/api && PYTHONPATH=. .venv/bin/python tests/benchmark_learning.py)
```

## 仍待验收

- **设备和网络**　按原约定保留 iPhone 真机录音、低可信、拒权及抓包。两台实体设备同时续学、弱网和跨端登出仍须复核。自动化中的两个客户端只验证接口并发。
- **真实服务**　本轮只验证离线降级、模拟模型和语音服务协议，未向外部服务发送用户表达。核验同义改写、否定、口音、噪声和误判需要真实语义盲评。
- **试点**　先做 6 至 8 人可用性观察。预定重点为能否区分未学和待首练、能否在学习中换场景、能否在组末继续，以及能否理解补练不改首答。确认退出与数据处理方式后再启动延迟测评。
- **第 7 天效果**　首次口述日每人锁定至多 3 个不同义项的用法，第 7 天先测后练。逐人计算达标数除以锁定数，再取平均。未返场按零计，另报退出、返场、缺题及技术失败。本轮只有合成数据的公式校验，没有真实效果结论。
