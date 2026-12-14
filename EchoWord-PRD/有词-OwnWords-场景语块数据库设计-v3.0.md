# 有词 · 以场景与语块关联为核心的数据库设计

[产品需求 v3.0](有词-OwnWords-产品需求文档-v3.0.md) 配套设计稿 · 项目基线 `2bb83a3` · SQLite / SQLAlchemy / Alembic `0010_keyword_practice_counts`

**把“在这个情境下，用这个说法表达这个意思”建成有独立 ID 的学习对象。** 业务称为「用法」，数据库称为 `scene_chunk_links`。用例、练习结果和排期都追溯到同一个 `link_id`。允许个人材料暂时没有任何训练关联。

## 1. 一个例子

小林保存两句英文，分别是 “I unwind by taking a walk.” 和 “Music helps me unwind.”。他在「下班闲聊」和「周末休闲」都想练 unwind，在下班时还想练 take a walk。

| 用法 ID | 场景 | 表达意图 | 语块义项 | 单句单元 | 下次复习 |
|---|---|---|---|---|---|
| L1 | 下班闲聊 | 说说我怎样放松 | unwind · 放松 | U1、U2 | 12 月 20 日 |
| L2 | 周末休闲 | 说说我怎样放松 | unwind · 放松 | U2 | 12 月 14 日 |
| L3 | 下班闲聊 | 说说我的活动 | take a walk · 散步 | U1 | 待首练 |

这是 **2 个语块、2 个例句、3 项用法、4 条用例引用**。U2 所属材料归入两个场景，用户分别确认 L1 和 L2。练 U1 前先确定主目标 L1，回答时顺带说出 take a walk，只更新 L1。再添一句同用法的例句，也不会让 L1 多一份到期任务。

```mermaid
erDiagram
    SCENES ||--o{ SCENE_INTENTS : contains
    WORDS ||--o{ CHUNK_SENSES : has
    SCENE_INTENTS ||--o{ SCENE_CHUNK_LINKS : motivates
    CHUNK_SENSES ||--o{ SCENE_CHUNK_LINKS : targets
    SCENE_CHUNK_LINKS ||--o{ LINK_EXAMPLES : supported_by
    TRAINING_UNITS ||--o{ LINK_EXAMPLES : illustrates
    EXPRESSIONS ||--o{ TRAINING_UNITS : supplies
    SCENE_CHUNK_LINKS ||--o{ LINK_PRACTICES : practiced
    LINK_PRACTICES ||--o{ LINK_ASSESSMENTS : revised
    TRAINING_ATTEMPTS o|--o| LINK_PRACTICES : records
    REVIEW_GROUPS ||--o{ REVIEW_GROUP_ITEMS : contains
    SCENE_CHUNK_LINKS ||--o{ REVIEW_GROUP_ITEMS : scheduled
```

## 2. 现有模型的保留边界

| 现有表或字段 | 继续负责 | 新设计中的限制 |
|---|---|---|
| `owners`、`accounts` | 数据归属、登录身份 | 新表使用 `owner_id`，兼容本地单用户。由服务端取得，客户端不能指定归属 |
| `scenes` | 两级场景和重命名 | 指向实际场景 ID。仅用于汇总的路径前缀不产生训练记录 |
| `words`、`word_banks.words` | 用户语块文本和词库内容 | 自建词库按去重后每库最多 10,000 条。新增、编辑和批量导入统一做版本及总量校验，超限整批拒绝。词条没有学习状态 |
| `expressions`、`sentences` | 个人材料、双语稿和记忆锚点 | 正文唯一保存。任务文本可建议意图，不能直接当意图主键 |
| `expression_scenes`、`expression_words` | 材料归类与查找 | 只有经确认的句内引用才能成为训练用例。禁止将两张表的结果直接交叉配对 |
| `training_units` | 旧版段落和有版本的单句单元 | 新用例只接有效的 sentence。文案变更导致单元替换时保留旧引用的历史 |
| `training_attempts`、`jobs`、`audio_assets` | 录音、转写、任务和回放 | 可沿用媒体设施。一次录音最多认定一个主目标，未开口的「没想起来」不伪造录音 |
| `practice_records`、`training_progress`、`words.learned_at/mastered` | 旧版学习进度 | V3.0 不迁移、不读写这些进度。词汇、原句、场景都不单独评级或标熟，页面只汇总关联数据 |

## 3. 首批只增加四张业务表

| 表 | 一行代表 | 关键决策 |
|---|---|---|
| `chunk_senses` | 一个用户语块的一个义项 | 同一文本按义项分开。可保存核准的词形变体。释义可以改写 |
| `scene_intents` | 某场景中想表达的一件事 | 多个语块可共用同一意图。同义改写优先提示复用，真正换意图时新建 |
| `scene_chunk_links` | 一项已确认用法 | 一项一条排期。唯一性覆盖归档记录，新增例句不能重新启用已归档用法 |
| `link_examples` | 某项用法在一个句子版本中的一处实际出现 | 关联和单句多对多。存原文片段和位置，便于核对词形和重复出现的位置 |

用法唯一键为 `(owner_id, scene_id, intent_id, sense_id)`。意图已归属场景，冗余保留场景 ID 方便按场景查找，用复合外键防止意图串场。语块 ID 由义项取得。意图与义项使用稳定 ID，在同一父级下用规范化文本防止重复创建。保留原意的改名不更换 ID，换义不覆盖旧记录。

**唯一的学习状态。** 确认后进入 pending，首次可判定训练后进入 active。主动暂停或失去所有有效例句转 paused。恢复暂停项时校验用例，有原排期则沿用，否则待首练。只对 active 且到期的用法做常规复习。词条、场景和单句只承载内容与统计。

**主动归档。** 使用本次结算前的 interval_days 和 due_on 判断。原间隔为 30 天、实际交卷日不早于到期日且当日首次有效结果是无提示独立使用，才提供归档。刚排入 30 天档不具备资格。默认继续排 30 天。用户确认时服务端复核最近结算、归属及 revision，同一事务将 status 改为 archived、写 archived_at 并置空 due_on，移除所有未做组项。保留已完成的历史和用例，不影响同义项的其他用法。任何补练、加例句或重算都不得自动恢复归档项。

### SQLite 核心结构草案

下面的 SQL 用于在已有 0010 结构的隔离库评审。它不在 Alembic 迁移目录内。生产接入时再写对应模型、迁移与业务事务。时间戳约定使用 UTC，学习日使用北京时间 ISO 日期。ID 由应用生成。

```sql
CREATE UNIQUE INDEX ux_words_owner_ref ON words(owner_id, id);
CREATE UNIQUE INDEX ux_scenes_owner_ref ON scenes(owner_id, id);
CREATE UNIQUE INDEX ux_units_owner_ref ON training_units(owner_id, id);

CREATE TABLE chunk_senses (
    id TEXT PRIMARY KEY NOT NULL,
    owner_id TEXT NOT NULL REFERENCES owners(id),
    word_id TEXT NOT NULL,
    gloss_zh TEXT NOT NULL CHECK (length(trim(gloss_zh)) > 0),
    normalized_gloss TEXT NOT NULL CHECK (length(normalized_gloss) > 0),
    accepted_forms JSON NOT NULL DEFAULT '[]',
    UNIQUE (owner_id, id),
    UNIQUE (owner_id, word_id, normalized_gloss),
    FOREIGN KEY (owner_id, word_id) REFERENCES words(owner_id, id)
);

CREATE TABLE scene_intents (
    id TEXT PRIMARY KEY NOT NULL,
    owner_id TEXT NOT NULL REFERENCES owners(id),
    scene_id TEXT NOT NULL,
    label_zh TEXT NOT NULL CHECK (length(trim(label_zh)) > 0),
    normalized_label TEXT NOT NULL CHECK (length(normalized_label) > 0),
    UNIQUE (owner_id, scene_id, id),
    UNIQUE (owner_id, scene_id, normalized_label),
    FOREIGN KEY (owner_id, scene_id) REFERENCES scenes(owner_id, id)
);

CREATE TABLE scene_chunk_links (
    id TEXT PRIMARY KEY NOT NULL,
    owner_id TEXT NOT NULL REFERENCES owners(id),
    scene_id TEXT NOT NULL,
    intent_id TEXT NOT NULL,
    sense_id TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending','active','paused','archived')),
    confirmed_at DATETIME NOT NULL,
    last_settled_at DATETIME,
    last_outcome TEXT,
    independent_streak INTEGER NOT NULL DEFAULT 0 CHECK (independent_streak >= 0),
    due_on DATE,
    interval_days INTEGER CHECK (interval_days IS NULL OR interval_days > 0),
    archived_at DATETIME,
    policy_version INTEGER NOT NULL DEFAULT 1,
    revision INTEGER NOT NULL DEFAULT 1,
    UNIQUE (owner_id, id),
    UNIQUE (owner_id, scene_id, intent_id, sense_id),
    FOREIGN KEY (owner_id, scene_id, intent_id)
        REFERENCES scene_intents(owner_id, scene_id, id),
    FOREIGN KEY (owner_id, sense_id) REFERENCES chunk_senses(owner_id, id),
    CHECK (status <> 'active' OR due_on IS NOT NULL),
    CHECK (status <> 'pending' OR due_on IS NULL),
    CHECK ((status = 'archived' AND due_on IS NULL AND archived_at IS NOT NULL)
        OR (status <> 'archived' AND archived_at IS NULL))
);
CREATE INDEX ix_links_due ON scene_chunk_links(owner_id, status, due_on);
CREATE INDEX ix_links_sense ON scene_chunk_links(owner_id, sense_id, scene_id);

CREATE TABLE link_examples (
    id TEXT PRIMARY KEY NOT NULL,
    owner_id TEXT NOT NULL REFERENCES owners(id),
    link_id TEXT NOT NULL,
    unit_id TEXT NOT NULL,
    verified_revision INTEGER NOT NULL CHECK (verified_revision > 0),
    quote TEXT NOT NULL CHECK (length(trim(quote)) > 0),
    start_char INTEGER NOT NULL CHECK (start_char >= 0),
    end_char INTEGER NOT NULL CHECK (end_char > start_char),
    active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0,1)),
    UNIQUE (owner_id, link_id, unit_id, start_char, end_char),
    FOREIGN KEY (owner_id, link_id) REFERENCES scene_chunk_links(owner_id, id),
    FOREIGN KEY (owner_id, unit_id) REFERENCES training_units(owner_id, id)
);
CREATE INDEX ix_examples_unit ON link_examples(owner_id, unit_id, active);
```

**必须由写入事务检查的规则。** 建立关联时先验证同一用户、有效单句、未删除的材料、材料已关联所选场景与语块、义项和引用匹配。位置按原始英文的 Unicode 码点、从零开始、左闭右开计算，服务端重新验证切片等于 quote。前端不能直接使用 UTF-16 下标作为码点位置。词形可不同于词典形，例如 took ownership 对应 take ownership。验证失败整笔回滚，允许用户另选「仅保存表达」。

三个旧表上的唯一索引用于让 SQLite 能引用含 owner_id 的复合键。数据库阻止跨用户和跨场景引用。有效单句、实际含义、用户确认、至少一条有效用例等跨表条件仍需服务层保证。

## 4. 查询和计分路径

### 到期任务先查用法

候选查询以用法为主表，用 EXISTS 确认有可用例句。因此同一用法关联十个例句也只返回一行。这里只返回到期候选，不包含待首练或最终组题。

```sql
SELECT l.id, l.sense_id, l.scene_id, l.due_on
FROM scene_chunk_links AS l
WHERE l.owner_id = :owner_id AND l.status = 'active'
  AND l.due_on <= :today
  AND EXISTS (
      SELECT 1
      FROM link_examples AS x
      JOIN training_units AS u ON u.owner_id = x.owner_id AND u.id = x.unit_id
      JOIN expressions AS e ON e.owner_id = u.owner_id AND e.id = u.expression_id
      JOIN expression_scenes AS es ON es.expression_id = e.id AND es.scene_id = l.scene_id
      JOIN chunk_senses AS s ON s.owner_id = l.owner_id AND s.id = l.sense_id
      JOIN expression_words AS ew ON ew.expression_id = e.id AND ew.word_id = s.word_id
      WHERE x.owner_id = l.owner_id AND x.link_id = l.id AND x.active = 1
        AND u.kind = 'sentence' AND u.active = 1 AND e.deleted_at IS NULL
  )
ORDER BY l.due_on, CASE WHEN l.last_outcome = 'forgot' THEN 0 ELSE 1 END,
         l.last_settled_at, l.id;
```

组题时先按选定范围过滤，再轮换例句，组内同一义项和同一句各最多一次。范围使用场景 ID，一级含下级，二级仅本级。到期优先，待首练次之。仅在场景集中练习且用户同意后可补未到期项，提前练不改变原排期。排除已暂停、归档、无有效例句、当日已结算和当前组内重复的目标，未满组按实际数量显示。下一组按最新偏好沿用范围，不限组数。

**容量边界。** 词库的 10,000 条约束与单批材料导入限制分别校验。现有 JSON 结构可保留作起点。导入按大小写归一、库内去重后再检查总量，超限不部分写入。在 10,000 条下验证检索、分页、编辑及导入延迟，必要时将词库行拆成独立表。

### 训练与排期的后续表

下表为后续阶段的逻辑设计，未包含在首批 SQL 中。所有用户数据都沿用 owner_id 及复合外键策略。

| 表 | 最少需要的字段和约束 | 保证的行为 |
|---|---|---|
| `link_practices` | id、link_id、example_id、可空且唯一的 attempt_id、client_request_id、mode、prompt_snapshot、answer_at、study_day、hint_flags、practice_kind。用户内请求 ID 唯一 | 每次作答一行。区分分组复习、补练、提前练、指定练习。无录音的主动放弃也可记录。复合引用约束 example 属于该 link |
| `link_assessments` | practice_id、version、meaning_result、chunk_result、evidence_source、outcome、created_at。每次尝试版本唯一 | 分开记达意与目标使用，修改转写以新版本更正，保留原判与来源。一次尝试的最新有效版本参与重算 |
| `link_daily_results` | 主键 (owner_id, link_id, study_day)，胜出的 practice_id 和判定版本、规则版本、排期前后快照 | 同一用法同一天只有一次长期结算。支持撤销错误结果与按时间重放 |
| `sense_exposures` | owner_id、sense_id、shown_at、study_day、来源与请求 ID。按用户、义项、学习日索引 | 记录作答前在详情、提示或其他题目中见过的英文目标。展示反馈不能反过来污染刚结束的首答 |
| `review_preferences` | owner_id 主键，group_size 默认 5，整数范围 3–10 | 记录每组项数，新建组时复制偏好，续练不改变当前组 |
| `review_groups` | id、owner_id、study_day、scene_id（空代表全库）、group_size、client_request_id、previous_group_id、创建及结束时间。唯一 (owner_id, client_request_id) | 不设用户和日期的唯一约束。点击「下一组」沿用范围，锁定前组并校验是否已有后继组，防止双端重复创建 |
| `review_group_items` | group_id、link_id、example_id、position、选入原因、处理结果。唯一 (group_id, link_id) 及 (group_id, position) | 组进度只用于续练，不构成第二套学习状态。所有权及例句归属需复核。组内失效项移出分母，已完成项保留 |

`training_attempts` 已有单元、提示、转写、反馈与后台任务引用。复用时增加 `practice_scope` 区分 sentence 与 link，原句练习只提供本次反馈，关联练习才更新学习状态。训练另设 recall、guided、free 模式。当前 stage 2/3 用于段落，不能直接借用。iOS 取消服务器重转入口，保留端侧识别、重录和文字核对。Web 后台转写与录音同步不受影响。

### 结算与纠正

1. 开始时由服务端固定 link、例句、问题版本、练法和已给提示。请求重放须核对所有目标字段。媒体识别和模型请求在写事务外完成。
2. 按实际交卷时间确定学习日。把识别失败、问题不适用、提前练习和补练排除在长期结算之外。只想起词、看提示表达、明确忘记、无提示独立使用分别记录。合法近义表达未用目标词时先确认原因。
3. 在短写事务中保存尝试及判定，以每日唯一键选首个有效作答，更新 link 当前排期和组内条目。用 revision 做条件更新，冲突时重读。录音上传重试、同日重练、跨端同时提交都不能重复升级。
4. 异步结果乱序或转写纠正时，按交卷时间和稳定 ID 重选首答，不能按回调到达时间选。重放时用原规则版本、当时的提示证据及人工排期记录，保留后续暂停或归档状态。已看答案的重练不因首答被撤销而变成独立成功。

## 5. 首次启用与代码影响

**阶段 A · 一次性重置。** 产品未正式上线。V3.0 首次启用时按发布版本执行一次初始化，不迁移旧进度或旧练习记录。保留词库、场景、表达、记忆锚点等内容。已确认用法全部待首练，到期日和最近结算置空，连续次数归零。未确认材料不自动配对。使用持久化版本标记，重启、重新登录和换设备均不得重置新进度。旧记录不参与排序、聚合、排期或回放重算。

**阶段 B · 训练证据。** 训练状态只写用法。标题、标签或场景显示名变更只刷新必要的版本与题目。编辑正文后重新验证引用。软删除材料或批量移除场景时同步检查，失去最后一个有效例子的未归档用法暂停，有其他例子的照常排期。已归档的用法继续归档。

**阶段 C · 按组复习。** 增加新建组、续练、下一组、指定场景及主动归档操作。旧 `/practice/queue` 只做原句自由练，去掉按单句掌握程度排序的依赖。发生异常时可关闭组题入口，保留 V3.0 已产生的事件和进度。

**验收重点**　一次性进度重置、仅用法状态、10,000 条上限、组大小与末组、同日多组、场景不串题、跨组首答唯一、30 天到期后手动归档、两端并发、纠错与账号隔离。分别覆盖本地单用户与账号模式。

### 隔离验证范围

在空白临时 SQLite 库执行项目 Alembic 迁移至 0010，再装入合成材料，执行上面的四表 SQL 和候选查询。验证通过的情况包括重复关联、意图串场、跨账号引用及缺少到期日的 active 记录均被拒绝。示例中 12 月 14 日只返回 L2，20 日返回 L2 和 L1 各一次。软删除 U2 所属材料后只剩 L1，再停用 U1 后无候选。外键检查通过。另验证归档后不再返回该项，且数据库拒绝仍带到期日的归档记录。未修改业务库。分组、归档资格和首次启用规则仍为设计。

### 代码定位

- [现有 SQLAlchemy 模型](../apps/api/ownwords/models.py) · [SQLite 外键与 WAL](../apps/api/ownwords/db.py) · [最近一次迁移](../apps/api/migrations/versions/0010_keyword_practice_counts.py)
- [材料保存与句子复用](../apps/api/ownwords/services.py#L36) · [单句单元生成](../apps/api/ownwords/training_units.py#L8) · [场景重命名](../apps/api/ownwords/scenes.py#L116) · [词条匹配](../apps/api/ownwords/word_learning.py#L42)
- [练习创建与校验](../apps/api/ownwords/training_submissions.py#L15) · [旧版成绩写入](../apps/api/ownwords/training_results.py#L8) · [当前队列](../apps/api/ownwords/training_queries.py#L59)
