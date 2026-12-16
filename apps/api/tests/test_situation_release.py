"""End-to-end contracts with the shipped tokenizer and isolated synthetic inputs."""

from uuid import uuid4

import pytest
from pydantic import SecretStr

from ownwords.intent_tokens import count_messages
from ownwords.models import SceneChunkLink
from test_ai import ControlledProvider
from test_intent_assist import REUSE, reply, request, count_intents
from test_intent_resolution import post
from test_scene_library import MEETING, example

CREATE = dict(action="create", scene=MEETING, label="请求推迟会议", why="new_intent")
CLASSIFY = "/api/v1/ai/classify"


def edit(text="我想把今天的会议推迟一会儿", scene=MEETING):
    return dict(client_request_id=str(uuid4()), source="custom", original_text=text,
                scene=scene, intent_context={"scope": "scene" if scene else "auto"})


@pytest.fixture
def flash(app, v32):
    app.state.settings.text_model = "deepseek-flash"
    app.state.settings.v32_intent_assist_enabled = True
    app.state.text_provider = ControlledProvider(reply(CREATE))
    return app.state.text_provider


def test_packaged_counter_and_model_binding():
    assert count_messages("deepseek-flash", [{"content": "让每个词，都有你的故事。"}]) == 8
    with pytest.raises(ValueError):
        count_messages("unknown", [{"content": "sample"}])


@pytest.mark.parametrize("source", ["word", "scene", "custom"])
def test_classify_create_then_reuse_after_saving_only(app, v32, flash, source):
    if source == "custom":
        data = edit("能否推迟周会？", "")
        url = "/api/v1/ai/complete"
    else:
        data = {**request(scene=MEETING, scope="scene"), "source": source}
        url = "/api/v1/ai/generate"
    result = v32.post(url, json=data).raise_for_status().json()
    assert result["suggestion"]["label"] == CREATE["label"]
    assert result["suggestion"]["classification"] == {"mode": "create"}
    assert result["intent_metrics"]["source"] == "model"
    assert 120 < result["intent_metrics"]["estimated_extra"] <= 1000
    assert count_intents(app) == 0
    receipt = post(v32, example())["confirmation"]
    flash.result = reply(REUSE)
    next_body = {**data, "client_request_id": str(uuid4())}
    second = v32.post(url, json=next_body).raise_for_status().json()
    assert second["suggestion"]["classification"]["intent_id"] == receipt["intent_id"]
    assert second["suggestion"]["classification"]["mode"] == "reuse"
    assert v32.post(url, json=next_body).json() == second
    assert count_intents(app) == 1 and flash.calls == 2
    assert "existing_scenes" not in flash.contexts[-1] and "existing_tags" not in flash.contexts[-1]


def test_edit_classifies_without_rewriting_or_charging_exact_replay(app, v32, flash):
    saved = post(v32, example())
    ref = saved["confirmed_links"][0]["classification"]
    assert ref["intent_id"] == saved["confirmation"]["intent_id"]
    data = edit("请求推迟会议")
    exact = v32.post(CLASSIFY, json=data).raise_for_status().json()
    assert exact["suggestion"]["classification"] == ref and flash.calls == 0
    flash.result = {"classification": REUSE}
    next_body = edit()
    reuse = v32.post(CLASSIFY, json=next_body).raise_for_status().json()
    assert "material" not in reuse and reuse["suggestion"]["classification"] == ref
    assert v32.post(CLASSIFY, json=next_body).json() == reuse
    assert v32.post(CLASSIFY, json={**next_body, "original_text": "改时间"}).status_code == 409
    assert flash.calls == 1
    assert set(flash.contexts[0]) == {"original_text", "scene", "candidates"}
    assert v32.get("/api/v1/expressions/" + saved["id"]).json()["revision"] == saved["revision"]


@pytest.mark.parametrize("raw", [{"action": "choose"}, {**REUSE, "ref": "c9"}, {"action": "create"},
                                 {**CREATE, "label": "请求提前会议"}, {**CREATE, "label": "张三今天开会"}])
def test_ambiguous_or_invalid_edits_do_not_create_data(app, v32, flash, raw):
    flash.result = {"classification": raw}
    result = v32.post(CLASSIFY, json=edit()).raise_for_status().json()
    assert "suggestion" not in result and count_intents(app) == 0 and flash.calls == 1


def test_repeated_title_from_model_resolves_local_reference(app, v32, flash):
    saved = post(v32, example())
    result = v32.post(CLASSIFY, json=edit()).raise_for_status().json()
    assert result["suggestion"]["classification"] == saved["confirmed_links"][0]["classification"]
    assert count_intents(app) == 1


def test_request_can_change_words_without_merging_opposite_actions(v32, flash):
    post(v32, example(intent="通知会议延期"))
    post(v32, example(intent="请求提前会议"))
    correct = post(v32, example())
    flash.result = reply({**REUSE, "scene": "", "label": None})
    result = v32.post("/api/v1/ai/generate", json=request("等客户到了再开，行吗？")).raise_for_status().json()
    assert flash.contexts[0]["candidates"] == [["c1", MEETING, "请求推迟会议"]]
    assert result["suggestion"]["classification"]["intent_id"] == correct["confirmation"]["intent_id"]


def test_misplaced_addendum_never_invalidates_english(v32, flash):
    flash.result["material"]["classification"] = {"action": "choose"}
    response = v32.post("/api/v1/ai/generate", json=request()).raise_for_status().json()
    assert "suggestion" not in response and response["material"]["words"] == ["push back"]


def test_service_probe_never_uses_personal_candidates_or_writes_examples(app, v32, flash):
    settings = app.state.settings
    settings.text_base_url, settings.text_api_key = "https://text.invalid", SecretStr("test")
    post(v32, example(intent="提醒准备个人材料"))
    flash.result = {"classification": {**REUSE, "ref": "c2"}, "extra": "not-to-display"}
    response = v32.post("/api/v1/service-settings/test-text").raise_for_status()
    assert "已有情景" in response.json()["message"] and "not-to-display" not in response.text
    assert flash.calls == 1 and count_intents(app) == 1
    assert [row[2] for row in flash.contexts[0]["candidates"]] == ["通知会议延期", "请求推迟会议"]
    flash.result = {"classification": REUSE}
    assert "未能正确复用" in v32.post("/api/v1/service-settings/test-text").json()["message"]


def test_manual_fallback_does_not_send_unnecessary_text(app, v32, flash):
    assert v32.post(CLASSIFY, json={"source":"custom","client_request_id":str(uuid4())}).status_code == 422
    for text, reason in [("提前还是推迟周会？", "ambiguous"), ("在家读书" * 1000, "budget")]:
        answer = v32.post(CLASSIFY, json=edit(text)).raise_for_status().json()
        assert "suggestion" not in answer and answer["intent_metrics"]["source"] == reason
    app.state.settings.text_model = "unrecognized"
    assert v32.post(CLASSIFY, json=edit()).json()["intent_metrics"]["source"] == "no_tokenizer"
    app.state.settings.v32_intent_assist_enabled = False
    assert v32.post(CLASSIFY, json=edit()).status_code == 403
    assert not flash.calls


def test_reclassification_is_atomic_and_only_replaces_the_selected_example(app, v32, flash):
    original = example()
    first = post(v32, original)
    other = post(v32, example())
    old = first["confirmed_links"][0]
    url = "/api/v1/expressions/" + first["id"]
    changed = {**original, "expected_revision": first["revision"], "client_request_id": str(uuid4()),
               "replace_example_ids": [other["confirmed_links"][0]["example_id"]],
               "confirmed_links": [{**original["confirmed_links"][0], "unit_id": old["unit_id"],
                                     "intent_zh": "通知会议延期"}]}
    assert v32.put(url, json=changed).status_code == 409
    assert v32.get(url).json()["confirmed_links"] == [old]
    changed["replace_example_ids"] = [old["example_id"]]
    saved = v32.put(url, json=changed).raise_for_status().json()
    assert [link["intent_zh"] for link in saved["confirmed_links"]] == ["通知会议延期"]
    assert v32.put(url, json=changed).json() == saved
    assert v32.get("/api/v1/expressions/" + other["id"]).json()["confirmed_links"] == other["confirmed_links"]
    with app.state.session_factory() as db:
        assert db.get(SceneChunkLink, old["link_id"]).status == old["status"]
