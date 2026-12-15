"""R05 synthetic retrieval exercise. No AI, provider, tokenizer or user material."""

import json
from collections import Counter

from test_intent_assist import request

from ownwords.ai_schemas import AiInput
from ownwords.db import OWNER_ID
from ownwords.intent_assist import build
from ownwords.intent_candidates import retrieve
from ownwords.models import Scene, SceneIntent, SceneIntentTerm

# Human-readable, deterministic IDs. Additional distractors deliberately repeat across scenes.
CASES = [
    (
        "工作 / 会议沟通",
        "请求推迟会议",
        ["可以把周会改晚吗", "能不能把会议推迟", "请把例会往后调", "可以推后会议吗"],
    ),
    (
        "工作 / 会议沟通",
        "通知会议延期",
        ["会议已经推迟了", "告诉大家周会已改晚", "通知例会往后调", "晨会已经延后"],
    ),
    (
        "工作 / 会议沟通",
        "拒绝推迟会议",
        ["我不能延后会议", "不能推迟例会", "不同意把周会改晚", "我拒绝推后晨会"],
    ),
    (
        "工作 / 会议沟通",
        "请求提前会议",
        ["能否把周会提前", "会议可以改早吗", "请问晨会能往前调吗", "可以早点开会吗"],
    ),
    (
        "工作 / 会议沟通",
        "请求取消会议",
        ["能否取消周会", "会议可以取消吗", "请问例会可以取消吗", "我想请大家取消晨会"],
    ),
    (
        "旅行 / 行程安排",
        "请求推迟行程",
        ["请问可否延后行程", "可以推迟出发吗", "我想请你把旅行改晚", "能不能晚点出发"],
    ),
    (
        "社交 / 朋友聚会",
        "婉拒邀请",
        ["我无法参加聚餐", "不想接受朋友的邀约", "我拒绝了他的邀请", "不打算参加聚会"],
    ),
    (
        "日常 / 居家生活",
        "请求调低音量",
        ["音量可以小点吗", "请问能调低声音吗", "可以小声点吗", "能把音量调低吗"],
    ),
    (
        "工作 / 项目协作",
        "请求推迟交付",
        ["能否推迟交稿", "请问可以延期交付吗", "可以把截止时间改晚吗", "请把交付时间往后调，好吗"],
    ),
    (
        "旅行 / 酒店入住",
        "请求取消订房",
        ["可以取消订房吗", "能否取消酒店预订", "可以取消房间吗", "我想请你取消宾馆预订"],
    ),
]
DISTRACTORS = [
    "进度同步",
    "求职面试",
    "工作汇报",
    "客户沟通",
    "团队协作",
    "商务出差",
    "项目管理",
    "讨论",
    "沟通",
    "邮件沟通",
]
LABELS = [
    "请求推迟会议",
    "请求提前会议",
    "通知会议延期",
    "请求推迟行程",
    "申请请假",
    "询问预订",
    "分享近况",
    "请求解释",
    "请求推迟会议小林私人安排",
]


def seed(db):
    paths = {}
    entries = [(p, label) for p, label, _ in CASES] + [
        ("工作 / " + s, label) for s in DISTRACTORS for label in LABELS
    ]
    assert len(entries) == 100
    for path, _ in entries:
        paths.setdefault(path, f"s{len(paths)}")
    db.add_all(
        Scene(id=sid, owner_id=OWNER_ID, name=path, normalized_name=path) for path, sid in paths.items()
    )
    db.flush()
    db.add_all(
        SceneIntent(
            id=f"i{i:02}", owner_id=OWNER_ID, scene_id=paths[path], label_zh=label, normalized_label=label
        )
        for i, (path, label) in enumerate(entries)
    )
    db.flush()
    db.add_all(
        SceneIntentTerm(
            owner_id=OWNER_ID,
            scene_id=paths[path],
            intent_id=f"i{i:02}",
            kind="title",
            raw_term=label,
            normalized_term=label,
        )
        for i, (path, label) in enumerate(entries)
    )
    db.flush()


def inputs():
    for i, (path, _, ideas) in enumerate(CASES):
        for index, idea in enumerate(ideas):
            scene = [path, path.split(" / ")[0], "", path][index]
            yield "reuse", request(idea, scene, ["scene", "category", "auto", "scene"][index]), f"i{i:02}"
    for path, idea in [
        ("旅行 / 行程安排", "能把行程提前吗"),
        ("工作 / 项目协作", "我不能推迟交稿"),
        ("日常 / 居家生活", "能调高音量吗"),
        ("工作 / 会议沟通", "周会已经提前了"),
        ("旅行 / 酒店入住", "酒店订房已经取消了"),
    ]:
        for prefix in ("今天", "明天", "下周", "月底", "春节期间"):
            yield "new", request(prefix + idea, path, "scene"), None
    for when in ("今天", "明天", "周五", "下周", "月底"):
        for text in ("会议提前还是推迟", "我还未决定要不要推迟例会", "周会或者行程往后调"):
            yield "clarify", request(when + text), None
    for i, (path, _, ideas) in enumerate(CASES):
        scope = "健康" if i % 2 else "公共事务"
        yield "cross", request(ideas[0], scope), f"i{i:02}"
    for item in ("绘本", "童谣", "玩具", "睡衣", "月亮", "星星", "牛奶", "小熊", "小猫", "故事"):
        yield "empty", request("孩子睡前喜欢" + item, "亲子 / 睡前聊天", "scene"), None


def test_synthetic_retrieval_matrix(app, v32):
    # A deliberately constrained counter stresses truncation. No cost estimates are derived.
    def simulated_counter(_, messages):
        return len(json.loads(messages[1]["content"]).get("candidates", [])) * 175

    groups = Counter()
    stats = Counter()
    misses = []
    with app.state.session_factory.begin() as db:
        seed(db)
        for group, data, target in inputs():
            groups[group] += 1
            payload = AiInput(**data)
            ranked = retrieve(db, payload)
            plan = build(
                db, payload, "", payload.request_data(), {"properties": {}}, simulated_counter, "test"
            )
            before = [r.classification["intent_id"] for r in ranked]
            after = [r.classification["intent_id"] for r in plan.candidates]
            assert len(after) <= 5
            assert not any("私人" in c.label for c in plan.candidates)
            if group == "reuse":
                stats["before"] += target in before
                stats["after"] += target in after
                stats["first"] += before[:1] == [target]
                stats["trimmed"] += len(before) > len(after)
                if target not in after:
                    misses.append((target, data["original_text"]))
            elif group == "clarify":
                assert plan.metrics["source"] == "ambiguous" and not after and not plan.local
            elif group in ("new", "empty", "cross"):
                assert not before and not after and not plan.local, (data["original_text"], before)
    assert groups == {"reuse": 40, "new": 25, "clarify": 15, "cross": 10, "empty": 10}
    print("Synthetic candidate retrieval", dict(groups), dict(stats), misses)
    assert stats["before"] == 40 and stats["after"] == 40, misses
