"""Private, deterministic candidate selection for a single guided expression."""

import re
from collections import defaultdict
from dataclasses import dataclass

from sqlalchemy import select

from ownwords.intent_resolution import normalized, reference, require_intent, require_scene
from ownwords.models import ChunkSense, Scene, SceneChunkLink, SceneIntent, SceneIntentTerm, Word
from ownwords.ownership import current_owner
from ownwords.scene_catalog import CATALOG, PRESETS, display_path
from ownwords.services import problem


def vocabulary(words: str) -> frozenset[str]:
    return frozenset(words.split())


# A narrow vocabulary for outbound labels: unrecognized personal names, Latin
# answers, contact details and free-form instructions always stay on device.
PUBLIC_SEGMENTS = (
    vocabulary(
        """
会议沟通 会议安排 会议 周会 例会 项目协作 项目合作 工作汇报 进度同步 团队协作 协作
客户沟通 商务出差 邮件沟通 求职面试 面试 沟通 延期 改期 时间安排 讨论 项目管理
朋友聚会 聚会 邀请 聚餐 聊天 认识新朋友 居家生活 购物 餐饮 点餐 退换货 出行
行程调整 机场 酒店 入住 酒店入住 交通 预订 课堂 课后讨论 学习计划 课程 作业
家庭 运动 电影 音乐 徒步 摄影 问诊 就医 医院 药店 预约 挂号 银行 账单 办理业务
个人安排 日程安排 时间调整 生活服务 工作沟通 预订酒店 汇报 计划
"""
    )
    | PRESETS
    | frozenset(path for paths in CATALOG["paths"].values() for path in paths)
)
PUBLIC_WORDS = PUBLIC_SEGMENTS | vocabulary(
    """
行程 项目 内容 旅行 要求 转机 流程 进一步 核对 安慰 体验 延迟 预约 请 老师 请求 申请 提议 建议 询问 确认 通知 告知 说明 解释 拒绝 婉拒 推迟 延后 改晚 往后 调整
提前 取消 安排 变更 更改 改变 更换 改签 重新 约定 开会 时间 邀约 参加 接受 道歉
介绍 感谢 赞同 表达 不同意见 担忧 想法 需要 困难 澄清 原因 征求 意见 帮忙 帮助
推荐 反馈 分享 讨论 邀请朋友 见面 今晚 午餐 晚餐 自己 近况 有空 同事 朋友
调低 调高 音量 关闭 退货 快递 送达 价格 折扣 退款 配送 路线 出发 延误 订房
请假 任务 分工 进度 报告 风险 同步 汇报 跟进 结果 下一步 交付 其他 额外 新 计划
账单 费用 办理条件 所需材料 不适 描述 身体 检查 咨询 教师 请教 问题 课程 解释 作业
发言 开始 结束 餐点 位置 状态 爱好 看法 再次 继续 退房 预订 预定 订票
"""
)


def public_scene(path):
    return all(part in PUBLIC_SEGMENTS for part in display_path(path).split(" / "))


def public_label(value):
    if not 2 <= len(value) <= 24:
        return False
    ends = {0}
    for i in range(len(value)):
        if i in ends:
            ends.update(j for j in range(i + 1, len(value) + 1) if value[i:j] in PUBLIC_WORDS)
    return len(value) in ends


OBJECTS = {
    "meeting": r"周会|开会|会议|例会|碰头会|晨会|meeting",
    "trip": r"行程|旅行|度假|出发|旅程|trip|itinerary",
    "booking": r"酒店|订房|房间|宾馆|入住|hotel",
    "invite": r"聚餐|聚会|邀请|赴约|邀约|party|invitat",
    "volume": r"音量|声音|小声|大声|音响|volume|quieter|louder",
    "report": r"汇报|报告|report",
    "delivery": r"交付|交稿|截止|deadline",
}
DIRECTIONS = {
    "later": r"延后|推迟|延期|往后|改晚|推后|晚点|晚些|推到|postpone|push back|delay",
    "earlier": r"提前|往前|改早|早些|早点|earlier|move up",
    "cancel": r"取消|cancel",
    "down": r"调低|小声|小点|quieter",
    "up": r"调高|大声|大点|louder",
}
NEGATION = r"不要|不能|不想|不可以|不再|拒绝|婉拒|无法|不同意|不打算|没法|不会|别再|不愿|can't|cannot|decline|refuse|do not|don't"
UNCERTAIN = r"不是不|不能不|不得不|并非不|不要不|不是不能|能否不|还是|或者|不一定|未决定|尚未确定|whether"


def flags(value):
    v = normalized(value)
    objects = {k for k, pattern in OBJECTS.items() if re.search(pattern, v)}
    direction = {k for k, pattern in DIRECTIONS.items() if re.search(pattern, v)}
    if re.search(NEGATION, re.sub(r"能不能|可不可以|会不会", "", v)):
        action = "refuse"
    elif re.search(r"通知|告知|已[经确]?|决定了|请[大各]家注意|confirmed|already|has been", v):
        action = "announce"
    elif re.search(
        r"请求|请问|提议|征求|可以|能否|能不能|可不可以|会不会|[么吗嘛？?]|行不行|能把|希望|想请|could|would|can we",
        v,
    ):
        action = "request"
    else:
        action = ""
    return objects, direction, action


def ambiguous(value):
    _, direction, _ = flags(value)
    return len(direction) > 1 or bool(re.search(UNCERTAIN, normalized(value)))


def conflict(value, label):
    obj, direction, act = flags(value)
    targets, dirs, action = flags(label)
    return bool(
        (obj and targets and not obj & targets)
        or (direction and dirs and not direction & dirs)
        or (act and action and act != action)
        or (act == "refuse" and action != "refuse")
        or (action == "refuse" and act != "refuse")
        or (not direction and dirs and re.search(r"调整|改时间|改一下|改期|变更", value))
    )


def grams(s):
    v = re.sub(r"\s+", "", normalized(s))
    return {v[i : i + 2] for i in range(len(v) - 1)}


@dataclass(frozen=True)
class Candidate:
    scene: str
    label: str
    classification: dict
    score: tuple
    exact: bool
    safe: bool

    def suggestion(self, why):
        return {
            "scene": self.scene,
            "label": self.label,
            "classification": self.classification,
            "cross_category": False,
            "why": why,
        }


def idea(payload):
    return payload.original_text.strip() or " ".join(m.content for m in payload.messages if m.role == "user")


def path_allowed(payload, name):
    selected = display_path(payload.scene).casefold()
    path = display_path(name).casefold()
    if payload.intent_context.scope == "auto":
        return True
    if payload.intent_context.scope == "category":
        return path.partition(" / ")[0] == selected
    return name.casefold() == payload.scene.casefold()


def validate_context(db, payload):
    context = payload.intent_context
    selected = context.selected
    sid = context.scene_id or (selected.scene_id if selected else None)
    if not sid:
        return
    scene = require_scene(db, sid)
    if scene.name != payload.scene or (selected and selected.scene_id != scene.id):
        problem(409, "SCENE_CHANGED", "场景已变化，请重新选择")
    if selected:
        intent = require_intent(db, scene, selected.intent_id)
        current = reference(scene, intent, selected.matched_alias)
        if (
            current["ref_version"] != selected.ref_version
            or selected.scene_version != current["scene_version"]
        ):
            problem(409, "INTENT_STALE", "请核对最新意图")
        if selected.matched_alias:
            term = db.get(SceneIntentTerm, (current_owner(), scene.id, normalized(selected.matched_alias)))
            if not term or term.kind != "alias" or term.intent_id != intent.id:
                problem(409, "INTENT_STALE", "请核对最新别名")
        return intent


def retrieve(db, payload):
    owner = current_owner()
    value = idea(payload)
    key = normalized(value)
    words = grams(value)
    objs, directions, action = flags(value)
    terms = defaultdict(list)
    for t in db.scalars(
        select(SceneIntentTerm).filter_by(owner_id=owner).order_by(SceneIntentTerm.normalized_term)
    ):
        terms[t.intent_id].append(t)
    matching_senses = set()
    focus = {(normalized(f.text), normalized(f.meaning)) for f in payload.focus}
    if focus:
        stmt = (
            select(SceneChunkLink.intent_id, Word.text, ChunkSense.gloss_zh)
            .join(ChunkSense, ChunkSense.id == SceneChunkLink.sense_id)
            .join(Word, Word.id == ChunkSense.word_id)
            .where(SceneChunkLink.owner_id == owner, Word.normalized_text.in_([w for w, _ in focus]))
        )
        matching_senses = {iid for iid, w, g in db.execute(stmt) if (normalized(w), normalized(g)) in focus}
    ranked = []
    query = (
        select(Scene, SceneIntent)
        .join(SceneIntent, SceneIntent.scene_id == Scene.id)
        .where(Scene.owner_id == owner, Scene.deleted_at.is_(None), SceneIntent.owner_id == owner)
    )
    if payload.intent_context.scope == "scene":
        query = query.where(Scene.normalized_name == payload.scene.casefold())
    for scene, intent in db.execute(query):
        if not path_allowed(payload, scene.name) or conflict(value, intent.label_zh):
            continue
        names = terms[intent.id]
        title = any(t.kind == "title" and t.normalized_term == intent.normalized_label for t in names)
        alias = next((t.raw_term for t in names if t.kind == "alias" and t.normalized_term == key), None)
        exact = bool(alias or (title and key == intent.normalized_label))
        targets, dirs, act = flags(intent.label_zh)
        signals = (int(bool(objs & targets)), int(bool(act and act == action)), int(bool(directions & dirs)))
        overlap = max(
            [len(words & grams(name)) for name in [intent.label_zh, *(t.raw_term for t in names)]], default=0
        )
        scene_hits = len(words & grams(scene.name))
        if not (
            exact
            or overlap
            or (signals[0] and (signals[1] or signals[2]))
            or (scene_hits and intent.id in matching_senses)
        ):
            continue
        score = (int(exact), sum(signals), overlap, scene_hits, int(intent.id in matching_senses))
        ranked.append(
            Candidate(
                scene.name,
                intent.label_zh,
                reference(scene, intent, alias),
                score,
                exact,
                title and public_scene(scene.name) and public_label(intent.label_zh),
            )
        )
    ranked.sort(key=lambda c: (tuple(-n for n in c.score), c.classification["intent_id"]))
    return ranked


def local_match(payload, ranked):
    """Only a unique confirmed spelling in a specific scene can bypass model selection."""
    if payload.intent_context.scope != "scene" or ambiguous(idea(payload)):
        return None
    matches = [c for c in ranked if c.exact]
    return matches[0].suggestion("exact_match") if len(matches) == 1 else None
