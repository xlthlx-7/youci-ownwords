from uuid import uuid4

from pydantic import SecretStr
from test_accounts import client, register
from test_ai import ControlledProvider
from test_intent_assist import URL, reply, request
from test_intent_resolution import post
from test_learning_catalog import create_book, req
from test_learning_groups import TARGETS, confirm, new_group, path
from test_scene_library import example
from test_training import transcribe

from ownwords.worker import process_next

P = "/api/v1/paragraph-preferences"
S = "/api/v1/stories"
EXTRA = {"text": "come over", "meaning": "来访", "sentence_index": 0, "quote": "coming over"}
LINE = {"en": "A client is coming over.", "zh": "有客户来访。"}


def test_setting_replay_and_generation(v32, app):
    assert v32.get(P).json() == {"max_sentences": 3, "difficulty": 2, "revision": 0}
    pref = req(max_sentences=1, difficulty=3, expected_revision=0)
    for other in ({"max_sentences": 6}, {"difficulty": 0}, {"max_sentences": True}):
        assert v32.post(P, json={**pref, **other}).status_code == 422
    body = request()
    del body["intent_context"]
    body.update(short_story=True, length="paragraph")
    result = reply({})
    del result["classification"]
    result["material"]["sentences"].insert(0, LINE)
    result["recommendations"] = [EXTRA, EXTRA, {"text": "junk"}, {**EXTRA, "text": "visit"}]
    provider = app.state.text_provider = ControlledProvider(result)
    output = v32.post(URL, json=body).raise_for_status().json()
    assert output["recommendations"] == [EXTRA]
    assert output["focus_quotes"][0]["sentence_index"] == 1
    assert v32.post(P, json=pref).json()["revision"] == 1
    assert v32.post(P, json=pref).json()["revision"] == 1
    assert v32.post(P, json={**pref, "client_request_id": str(uuid4())}).status_code == 409
    assert v32.post(URL, json=body).json() == output
    assert v32.post(URL, json={**body, "client_request_id": str(uuid4())}).status_code == 502
    assert provider.contexts[-1]["difficulty"] == 3 and provider.contexts[-1]["max_sentences"] == 1


def test_scene_without_focus_uses_task_when_counter_unavailable(v32, app):
    app.state.settings.v32_intent_assist_enabled = True
    app.state.intent_token_counter = None
    payload = dict(request(), source="scene", focus=[], target="", short_story=True, length="paragraph")
    result = reply({})
    del result["classification"]
    result["recommendations"] = [
        {"text": "push back", "meaning": "推迟", "sentence_index": 0, "quote": "push back"}
    ]
    provider = app.state.text_provider = ControlledProvider(result)
    out = v32.post(URL, json=payload).raise_for_status().json()
    assert out["intent_metrics"]["source"] == "no_tokenizer"
    assert out["suggestion"]["label"] == result["material"]["task"]
    assert out["suggestion"]["classification"]["mode"] == "create"
    assert out["recommendations"] == result["recommendations"] and not out["focus_quotes"]
    assert "candidates" not in provider.contexts[0]


def test_book_handoff_targets_actual_sense_not_first_sentence(v32):
    book = create_book(v32, "多句", TARGETS)
    group = new_group(v32, bank_id=book["id"], scene="工作", order="ordered")
    payload = confirm(group, practice=True)
    data = payload["expression"]
    data["classification"] = {"mode": "create"}
    data["sentences"].insert(0, LINE)
    data["words"].append("come over")
    main = data["confirmed_links"][0]
    main["sentence_index"] = 1
    extra = {
        **main,
        "word": "come over",
        "quote": "coming over",
        "gloss_zh": "来访",
        "start_char": 12,
        "end_char": 23,
        "sentence_index": 0,
    }
    data["confirmed_links"].insert(0, extra)
    url = path(group) + "/confirm"
    extra["end_char"] = 22
    assert v32.post(url, json=payload).status_code == 422
    extra["end_char"] = 23
    result = v32.post(url, json=payload).raise_for_status().json()
    assert result["confirmed"] == 1 and result["total"] == group["total"]
    assert len(result["confirmation"]["items"]) == 2
    assert result["current"]["link_id"] == result["confirmation"]["items"][0]["link_id"]
    assert v32.post(url, json=payload).json() == result


def setup_note(v32):
    data = example()
    data["sentences"].insert(0, LINE)
    data["confirmed_links"][0]["sentence_index"] = 1
    data["optional_chunks"] = [EXTRA]
    out = post(v32, data)
    url = "/api/v1/expressions/" + out["id"]
    assert out["optional_chunks"] == [EXTRA] and len(out["confirmed_links"]) == 1
    iid = out["confirmation"]["intent_id"]
    patch = req(expected_revision=out["revision"], index=0, intent_id=iid)
    assert v32.post(url + "/extensions", json=patch).raise_for_status().json()["created"] == 1
    assert v32.post(url + "/extensions", json=patch).json()["created"] == 1
    assert v32.post(url + "/extensions", json={**patch, "client_request_id": str(uuid4())}).status_code == 409
    assert len(v32.get(url).json()["confirmed_links"]) == 2
    task = (
        v32.post(S, json=req(intent_id=iid, scene_id=out["confirmation"]["scene_id"]))
        .raise_for_status()
        .json()
    )
    assert "push back" not in str(task) and "come over" not in str(task)
    return S + "/" + task["id"]


def test_preference_and_round_are_private(app, v32):
    app.state.settings.auth_enabled = True
    app.state.settings.app_allowed_origins = "https://testserver"
    a, b = client(app), client(app)
    register(app, a, "admin", True)
    register(app, b, "member")
    a.post(P, json=req(max_sentences=5, difficulty=1, expected_revision=0)).raise_for_status()
    assert a.get(P).json() == {"max_sentences": 5, "difficulty": 1, "revision": 1}
    assert b.get(P).json() == {"max_sentences": 3, "difficulty": 2, "revision": 0}
    url = setup_note(a)
    assert b.get(url).status_code == 404
    assert b.post(url + "/answer", json=req(answer="Can we push back the meeting?")).status_code == 404
    assert a.get(url).status_code == 200


def test_story_typed_and_idempotent(v32):
    url = setup_note(v32)
    body = req(answer="Can we push back the meeting?")
    assert v32.post(url + "/answer", json={**body, "transcription_job_id": "wrong"}).status_code == 422
    assert v32.post(url + "/answer", json=body).is_success
    assert v32.post(url + "/answer", json=body).is_success
    assert v32.post(url + "/answer", json=req(answer="again")).status_code == 409
    rows = v32.get(url).json()["items"]
    assert sorted(r["outcome"] for r in rows) == ["feedback_only", "unused"]
    assert not any(r["settled"] for r in rows)


def test_one_recording_two_assessments(v32, app):
    url = setup_note(v32)
    settings = app.state.settings
    settings.stt_base_url = "https://test.invalid/v1"
    settings.stt_api_key = SecretStr("test")
    settings.stt_model = "test"
    settings.v3_semantic_enabled = True
    answer = "A client is coming over. Can we push back the meeting?"

    class Judge:
        def complete(self, system, context, schema):
            return {
                "applicable": True,
                "meaning": "covered",
                "usage": "used",
                "confident": True,
                "meaning_quote": answer,
                "target_quote": "coming over" if context["target"] == "come over" else "push back",
                "feedback": "表达自然",
            }

    app.state.text_provider = Judge()
    v32.post(
        "/api/v1/review-preferences", json=req(semantic_enabled=True, expected_revision=0)
    ).raise_for_status()
    aid = v32.post(url + "/record", json=req()).raise_for_status().json()["attempt_id"]
    job = transcribe(app, v32, {"id": aid}, answer)
    v32.post(url + "/answer", json=req(answer=answer, transcription_job_id=job)).raise_for_status()
    for _ in range(2):
        assert process_next(app.state.session_factory, settings, None, app.state.text_provider)
    rows = v32.get(url).json()["items"]
    assert len(rows) == 2 and all(r["settled"] and r["outcome"] == "assisted" for r in rows), rows
