import json
from uuid import uuid4

from alembic import command
from sqlalchemy import func, select, text
from test_intent_resolution import post
from test_learning_recovery import history_config
from test_scene_library import LIB, MEETING, example, get, search
from test_scene_notes import patch, target

from ownwords.models import (
    Account,
    Expression,
    NotebookJob,
    NotebookPhrase,
    SceneChunkLink,
    SenseExposure,
    now,
)
from ownwords.notebook_worker import process_notebook

phrase = dict(text="push back", meaning="推迟", quote="push back", sentence_index=0)
meeting = dict(text="meeting", meaning="会议", quote="meeting", sentence_index=0)
answer = dict(label="请求推迟会议", chunks=[phrase, meeting])


class AI:
    def __init__(self, reply=answer):
        self.reply = reply
        self.calls = []

    def complete(self, prompt, data, schema):
        self.calls.append(data)
        return self.reply


def note(ready=True):
    payload = example(saved=True)
    payload["notebook"] = dict(scene=MEETING)
    if ready:
        payload["notebook"].update(
            label=answer["label"], classification={"mode": "create"}, chunks=[phrase, meeting]
        )
    return payload


def run(app, ai):
    app.state.settings.v32_intent_assist_enabled = True
    return process_notebook(app.state.session_factory, app.state.settings, ai)


def test_notebook_add_only_chosen_and_no_exposure(app, v32):
    exp = post(v32, note())
    assert len(exp["notebook_phrases"]) == 2
    sid = exp["scenes"][0]["id"]
    path = "/scenes/" + sid
    result = get(v32, path)
    assert result["counts"]["saved"] == 0 and result["counts"]["links"] == 0
    card = result["items"][0]
    assert card["counts"]["senses"] == 2 and card["counts"]["pending"] == 0
    assert get(v32, path + "/unfiled")["items"] == []
    assert search(v32, "请求推迟会议", kind="intent")["items"][0]["id"] == card["id"]
    assert search(v32, "会议", kind="sense")["items"][0]["intent_id"] == card["id"]
    detail = path + "/intents/" + card["id"]
    assert get(v32, detail)["items"] == []
    with app.state.session_factory() as db:
        for model in (SceneChunkLink, SenseExposure):
            assert db.scalar(select(func.count()).select_from(model)) == 0
    rows = get(v32, detail + "/phrases")["items"]
    assert len(rows) == 2
    first = rows[0]
    assert first["en"][first["start_char"] :].startswith(first["quote"])
    body = dict(
        client_request_id=str(uuid4()),
        intent_id=card["id"],
        ref_version=card["classification"]["ref_version"],
        expected_revision=first["revision"],
    )
    url = LIB + "/phrases/" + first["id"] + "/enroll"
    assert v32.post(url, json={**body, "expected_revision": 100}).status_code == 409
    for _ in range(2):
        assert v32.post(url, json=body).raise_for_status().json()["created"] == 1
    assert get(v32, detail)["counts"]["pending"] == 1
    assert len(get(v32, detail + "/phrases")["items"]) == 1
    assert get(v32, detail)["counts"]["senses"] == 2


def test_queue_reuse_rejection_retry_edit_and_pin_move(app, v32):
    exp = post(v32, note(False))
    sid = exp["scenes"][0]["id"]
    path = "/scenes/" + sid
    assert run(app, AI(dict(label="请求推迟会议", chunks=[dict(phrase, quote="never here")])))
    assert not run(app, AI())
    assert get(v32, path + "/unfiled")["items"][0]["state"] == "failed"
    assert get(v32, folders=True)["organization"]["failed"] == 1
    for _ in range(2):
        v32.post(LIB + path + "/organize/" + exp["id"], json={}).raise_for_status()
    ai = AI()
    assert run(app, ai)
    assert not run(app, ai)
    assert len(ai.calls) == 1
    card = get(v32, path)["items"][0]
    ref = card["classification"]
    patch(v32, ref, action="pin", pinned=True).raise_for_status()
    dest = post(v32, example(scene="工作 / 写作", intent="修改资料"))["confirmation"]
    patch(v32, ref, **target(v32, dest)).raise_for_status()
    assert get(v32, path)["items"] == []
    assert get(v32, "/scenes/" + dest["scene_id"])["items"][0]["id"] == ref["intent_id"]
    with app.state.session_factory() as db:
        assert not db.execute(text("pragma foreign_key_check")).all()


def test_history_only_initial_site_admin_and_no_change_to_schedule(app, v32):
    original = post(v32, example())["confirmation"]
    post(v32, example(saved=True))
    post(v32, example(None, saved=True))
    settings = app.state.settings
    cfg = history_config(settings)
    command.downgrade(cfg, "0023_short_stories")
    with app.state.session_factory() as db:
        admin = Account(
            username="owner",
            owner_id="local-owner",
            is_admin=True,
            active=True,
            password_hash="x",
            created_at=1,
        )
        db.add(admin)
        link = db.scalar(select(SceneChunkLink))
        link.status, link.archived_at = "archived", now()
        db.commit()
        before = db.execute(text("select * from scene_chunk_links")).all()
    settings.auth_enabled = True
    access = settings.storage_root / "server-access"
    access.mkdir()
    (access / "access.json").write_text(
        json.dumps(dict(secret="z" * 50, hosts=["121.43.242.50"], origins=["https://121.43.242.50"]))
    )
    command.upgrade(cfg, "head")
    ai = AI()
    assert run(app, ai)
    assert not run(app, ai)
    assert len(ai.calls) == 1
    assert original["intent_id"] not in str(ai.calls)
    with app.state.session_factory() as db:
        assert db.scalar(select(NotebookJob)).state == "done"
        assert db.scalar(select(NotebookPhrase.intent_id)) == original["intent_id"]
        assert db.execute(text("select * from scene_chunk_links")).all() == before
        assert not db.execute(text("pragma foreign_key_check")).all()


def test_stale_model_result_does_not_overwrite_edited_expression(app, v32):
    exp = post(v32, note(False))

    class Delayed:
        def complete(self, *_):
            with app.state.session_factory() as db:
                db.get(Expression, exp["id"]).title = "用户在整理期间修改"
                db.commit()
            return answer

    assert run(app, Delayed())
    with app.state.session_factory() as db:
        assert db.scalar(select(NotebookJob.state)) == "skipped"
        assert not db.scalar(select(NotebookPhrase.id))


def test_history_scope_excludes_second_account_and_wrong_host(app, v32):
    from test_accounts import client, register

    settings = app.state.settings
    settings.auth_enabled = True
    settings.app_allowed_origins = "https://testserver"
    admin, member = client(app), client(app)
    register(app, admin, "owner", True)
    register(app, member, "member")
    a = post(admin, example(saved=True))
    b = post(member, example(saved=True))
    cfg = history_config(settings)
    access = settings.storage_root / "server-access"
    access.mkdir()

    def site(host):
        (access / "access.json").write_text(
            json.dumps(dict(secret="z" * 50, hosts=[host], origins=["https://" + host]))
        )

    for host in ("other.invalid", "121.43.242.50"):
        site(host)
        command.downgrade(cfg, "0023_short_stories")
        command.upgrade(cfg, "head")
        with app.state.session_factory() as db:
            ids = db.scalars(select(NotebookJob.expression_id)).all()
            assert ids == ([] if host == "other.invalid" else [a["id"]])
            assert b["id"] not in ids
    assert run(app, AI())
    assert get(member, folders=True)["organization"]["done"] == 0
    assert get(member)["items"][0]["counts"]["intents"] == 0
    assert get(admin, folders=True)["organization"]["done"] == 1
    sid = a["scenes"][0]["id"]
    assert member.get(LIB + "/scenes/" + sid + "/unfiled").status_code == 404
    assert search(member, "push back", kind="sense")["items"] == []


def test_deleted_or_edited_sentence_does_not_keep_old_citation(app, v32):
    from test_scene_library import URL

    payload = note()
    expr = post(v32, payload)
    payload.pop("notebook")
    payload.update(
        client_request_id=str(uuid4()),
        expected_revision=expr["revision"],
        sentences=[dict(en="Let's meet on time.", zh="准时见。")],
    )
    v32.put(URL + "/" + expr["id"], json=payload).raise_for_status()
    assert not search(v32, "push back", kind="sense")["items"]
    sid = expr["scenes"][0]["id"]
    assert get(v32, "/scenes/" + sid + "/unfiled")["items"][0]["id"] == expr["id"]


def test_derive_exact_quote_and_isolate_malformed_suggestions():
    from ownwords.notebook_worker import extract

    lines = ["We met again.", "We pushed back our meeting again."]
    raw = dict(
        label="说明会议延期",
        chunks=[
            dict(quote="missing", meaning="未出现"),
            dict(quote="again", meaning="再次"),
            dict(quote="meet", meaning="见面"),
            dict(quote="pushed back", meaning="推迟", sentence_index=0),
            dict(quote="meeting", meaning="会议"),
            dict(quote="our"),
        ],
    )
    label, rows = extract(raw, lines)
    assert label == raw["label"]
    assert [(r["text"], r["sentence_index"]) for r in rows] == [("pushed back", 1), ("meeting", 1)]


def test_repair_only_failed_history_once(app, v32):
    post(v32, example(saved=True))
    post(v32, example(scene="工作 / 出行", saved=True))
    settings = app.state.settings
    cfg = history_config(settings)
    command.downgrade(cfg, "0023_short_stories")
    with app.state.session_factory() as db:
        db.add(
            Account(
                username="owner",
                owner_id="local-owner",
                is_admin=True,
                active=True,
                password_hash="x",
                created_at=1,
            )
        )
        db.commit()
    settings.auth_enabled = True
    access = settings.storage_root / "server-access"
    access.mkdir()
    (access / "access.json").write_text(
        json.dumps(dict(secret="z" * 50, hosts=["121.43.242.50"], origins=["https://121.43.242.50"]))
    )
    command.upgrade(cfg, "0024_notebook")
    assert run(app, AI(dict(label="说明改期", chunks=[])))
    assert run(app, AI())
    assert not run(app, AI())
    with app.state.session_factory() as db:
        # Simulate an early import without a training index.
        db.execute(text("""DELETE FROM training_units WHERE expression_id IN
                     (SELECT expression_id FROM notebook_jobs WHERE state='failed')"""))
        db.commit()
    command.upgrade(cfg, "head")
    ai = AI(dict(label="请求推迟会议", chunks=[dict(quote="push back", meaning="推迟")]))
    assert run(app, ai)
    command.upgrade(cfg, "head")
    assert not run(app, ai) and len(ai.calls) == 1
    with app.state.session_factory() as db:
        assert db.scalars(select(NotebookJob.state)).all() == ["done", "done"]
        assert not db.scalar(select(SceneChunkLink))
