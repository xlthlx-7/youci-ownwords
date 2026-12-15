"""Synthetic inference only. No external model, personal data or real usage claims."""

import json
from uuid import uuid4

import pytest
from test_ai import ControlledProvider
from test_intent_resolution import post
from test_scene_library import MEETING, example
from test_scene_links import count

from ownwords.ai_schemas import AiInput
from ownwords.intent_candidates import conflict, retrieve
from ownwords.models import Expression, Scene, SceneIntent

URL = "/api/v1/ai/generate"
REUSE = {"action": "reuse", "ref": "c1", "why": "same_request"}
CREATE = {"action": "create", "scene": MEETING, "label": "通知会议延期", "why": "already_decided"}


def request(idea="能把例会推迟半小时吗？", scene="工作", scope="category"):
    return {
        "client_request_id": str(uuid4()),
        "source": "word",
        "target": "push back",
        "scene": scene,
        "task": idea,
        "original_text": idea,
        "length": "sentence",
        "intent_context": {"scope": scope},
        "focus": [{"text": "push back", "meaning": "推迟"}],
        "messages": [{"role": "assistant", "content": "想说什么？"}, {"role": "user", "content": idea}],
    }


def reply(extra):
    return {
        "status": "ready",
        "warnings": [],
        "missing_information": [],
        "classification": extra,
        "material": {
            "title": "今天的例会",
            "task": "调整例会时间",
            "scenes": [MEETING],
            "words": ["push back"],
            "sentences": [{"en": "Could we push back today's meeting?", "zh": "我们能把今天的会推迟吗？"}],
        },
    }


@pytest.fixture
def assist(app, v32):
    app.state.settings.v32_intent_assist_enabled = True
    app.state.settings.text_model = "fake-local-model"
    app.state.text_provider = ControlledProvider(reply(REUSE))
    app.state.intent_token_counter = lambda model, messages: (
        len(json.dumps(messages, ensure_ascii=False)) // 2
    )
    return app.state.text_provider


@pytest.mark.parametrize(
    "other", ["请求提前会议", "通知会议延期", "拒绝会议延期", "请求推迟旅行", "取消会议"]
)
def test_semantic_conflicts(other):
    assert conflict("能把例会推迟半小时吗？", other)


def test_capability_and_shape(app, v32):
    assert v32.post(URL, json=request()).status_code == 403
    assert v32.post("/api/v1/ai/chat", json=request()).status_code == 422
    assert v32.post(URL, json=request(scene=MEETING, scope="category")).status_code == 422
    assert v32.post(URL, json=dict(request(), focus=[])).status_code == 422


def test_single_request_safe_projection_and_replay(app, v32, assist):
    receipt = post(v32, example(idea="不能外传的私人原话"))["confirmation"]
    post(v32, example(intent="请求提前会议"))
    post(v32, example(intent="请求推迟会议张三"))
    post(v32, example(intent="请求改晚会议", scene="工作 / 机密项目"))
    post(v32, example(intent="请求推迟会议", scene="社交 / 会议沟通"))
    post(v32, dict(example(intent="请求推迟周会"), classification=None))
    payload = request()
    answer = v32.post(URL, json=payload).raise_for_status().json()
    assert answer["suggestion"]["classification"]["intent_id"] == receipt["intent_id"]
    assert answer["intent_metrics"]["sent"] == 1
    assert answer["intent_metrics"]["total_tokens"] is None
    assert answer["intent_metrics"]["estimated_extra"] <= 1000
    assert assist.contexts[0]["candidates"] == [["c1", MEETING, "请求推迟会议"]]
    sent = json.dumps(assist.contexts, ensure_ascii=False)
    for private in [
        "不能外传",
        "张三",
        "机密项目",
        "社交",
        receipt["scene_id"],
        receipt["intent_id"],
        "intent_context",
    ]:
        assert private not in sent
    assert v32.post(URL, json=payload).json() == answer and assist.calls == 1
    with app.state.session_factory.begin() as db:
        row = db.get(Scene, receipt["scene_id"])
        row.name = row.normalized_name = "工作 / 新例会"
        assert count(db, Expression) == 6
    replay = v32.post(URL, json=payload).json()
    assert "suggestion" not in replay and replay["material"] == answer["material"] and assist.calls == 1


@pytest.mark.parametrize(
    "raw",
    [
        dict(REUSE, ref="c2"),
        dict(REUSE, ref="foreign"),
        dict(REUSE, owner_id="stranger"),
        dict(CREATE, label="请求提前会议"),
        dict(CREATE, scene="智能匹配"),
        None,
        "broken",
    ],
)
def test_invalid_addendum_does_not_discard_english(app, v32, assist, raw):
    post(v32, example())
    assist.result = reply(raw)
    result = v32.post(URL, json=request()).raise_for_status().json()
    assert result["material"]["title"] == "今天的例会" and "suggestion" not in result
    assert assist.calls == 1


def test_conflict_new_proposal_and_cross_category(app, v32, assist):
    post(v32, example())
    assist.result = reply(CREATE)
    result = v32.post(URL, json=request("例会已经推迟了，请大家注意。")).raise_for_status().json()
    assert result["suggestion"]["label"] == "通知会议延期"
    assert result["suggestion"]["classification"]["mode"] == "create"
    assert assist.contexts[0]["candidates"] == []
    assert count_intents(app) == 1
    assist.result = reply(dict(CREATE, scene="旅行 / 行程调整", label="请求推迟行程", why="different_scene"))
    cross = v32.post(URL, json=request("可以把家庭旅行推迟一天吗？")).raise_for_status().json()
    assert cross["suggestion"]["cross_category"]
    assert count_intents(app) == 1


def count_intents(app):
    with app.state.session_factory() as db:
        return count(db, SceneIntent)


def test_exact_local_disabled_tokenizer_or_budget_keep_material(app, v32, assist):
    post(v32, example())
    app.state.intent_token_counter = None
    local = v32.post(URL, json=request("请求推迟会议", MEETING, "scene")).raise_for_status().json()
    assert local["suggestion"]["why"] == "exact_match" and local["intent_metrics"]["estimated_extra"] == 0
    assert "candidates" not in assist.contexts[-1]
    for counter, code in [
        (None, "no_tokenizer"),
        (lambda _, messages: 2000 if "candidates" in messages[1]["content"] else 1, "budget"),
    ]:
        app.state.intent_token_counter = counter
        result = v32.post(URL, json=request()).raise_for_status().json()
        assert result["intent_metrics"]["source"] == code
        assert "candidates" not in assist.contexts[-1]
        assert result["material"] and "suggestion" not in result
    assert assist.calls == 3


def test_budget_trims_all_scenes_together(app, v32, assist):
    for name in [
        "会议沟通",
        "会议安排",
        "周会",
        "会议",
        "协作",
        "项目协作",
        "沟通",
        "客户沟通",
        "例会",
        "讨论",
        "出差",
        "时间安排",
    ]:
        post(v32, example("工作 / " + name))
    payload = request()
    with app.state.session_factory() as db:
        ranked = retrieve(db, AiInput(**payload))
        assert len(ranked) == 12

    def capped(_, messages):
        candidates = json.loads(messages[1]["content"]).get("candidates", [])
        return len(candidates) * 200

    app.state.intent_token_counter = capped
    response = v32.post(URL, json=payload).raise_for_status().json()
    assert response["intent_metrics"]["sent"] == 4
    assert [r[0] for r in assist.contexts[0]["candidates"]] == ["c1", "c2", "c3", "c4"]


def test_prefill_is_never_forwarded(app, v32, assist):
    receipt = post(v32, example())["confirmation"]
    sid = receipt["scene_id"]
    selected = v32.post("/api/v1/scene-library/choices", json={"scene_id": sid}).json()["items"][0][
        "classification"
    ]
    payload = request(scene=MEETING, scope="scene")
    payload["intent_context"]["selected"] = selected
    result = v32.post(URL, json=payload).raise_for_status().json()
    assert result["intent_metrics"]["source"] == "prefill" and "suggestion" not in result
    assert sid not in json.dumps(assist.contexts)
    payload["client_request_id"] = str(uuid4())
    selected["ref_version"] = "0" * 64
    assert v32.post(URL, json=payload).status_code == 409 and assist.calls == 1


@pytest.mark.parametrize("ask", ["能不能", "可不可以", "会不会"])
def test_question_does_not_become_a_refusal(ask):
    assert not conflict(ask + "推迟会议？", "请求推迟会议")
    assert conflict(ask + "推迟会议？", "拒绝推迟会议")
    assert conflict("不能推迟会议", "请求推迟会议")


def test_opposite_prefill_only_warns_without_sending_the_reference(v32, assist):
    receipt = post(v32, example())["confirmation"]
    sid = receipt["scene_id"]
    existing = v32.post("/api/v1/scene-library/choices", json={"scene_id": sid}).json()["items"][0]
    payload = request("通知大家周会已经延期", scene=MEETING, scope="scene")
    payload["intent_context"]["selected"] = existing["classification"]
    result = v32.post(URL, json=payload).raise_for_status().json()
    assert any("核对归类" in line for line in result["warnings"])
    assert "suggestion" not in result and result["material"]
    assert receipt["intent_id"] not in json.dumps(assist.contexts)
    assert v32.post(URL, json=payload).json() == result and assist.calls == 1
