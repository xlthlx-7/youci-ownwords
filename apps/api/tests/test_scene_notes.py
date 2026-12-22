from sqlalchemy import select, text
from test_accounts import client, register
from test_intent_resolution import post, ref
from test_review_groups import get as read_group
from test_review_groups import group
from test_scene_library import LIB, example, get, search

from ownwords.models import ExpressionScene, SceneChunkLink, SceneIntentTerm


def path(note):
    return f"/scenes/{note['scene_id']}/intents/{note['intent_id']}"


def patch(web, note, **params):
    version = get(web, path(note))["intent"]["classification"]["ref_version"]
    return web.patch(LIB + path(note), json=dict(ref_version=version, **params))


def target(web, dst):
    scene = get(web, "/scenes/" + dst["scene_id"])["scene"]
    return {"action": "move", "scene_id": scene["id"], "scene_version": scene["scene_version"]}


def test_empty_color_and_pin(v32):
    tree = v32.get("/api/v1/scenes").json()
    v32.post(
        "/api/v1/scenes", json={"expected_version": tree["version"], "name": "家庭", "folder_color": 2}
    ).raise_for_status()
    assert not get(v32)["categories"]
    assert get(v32, folders=True)["categories"][0]["color"] == 2
    assert search(v32, "家庭", folders=True)["items"]
    note = post(v32, example())["confirmation"]
    patch(v32, note, action="pin", pinned=True).raise_for_status()
    assert get(v32, folders=True)["pins"][0]["id"] == note["intent_id"]
    card = get(v32, "/scenes/" + note["scene_id"])["items"][0]
    assert card["pinned"] and card["excerpt"] == "把周会推迟半小时"
    patch(v32, note, action="pin", pinned=False).raise_for_status()
    assert not get(v32, folders=True)["pins"]


def test_move_preserves_group_alias_and_sibling(app, v32):
    data = example()
    data["words"].append("meeting")
    data["confirmed_links"].append(
        dict(
            data["confirmed_links"][0],
            word="meeting",
            quote="meeting",
            gloss_zh="会议",
            start_char=data["sentences"][0]["en"].index("meeting"),
            end_char=data["sentences"][0]["en"].index("meeting") + 7,
            intent_zh="另外一件事",
        )
    )
    del data["classification"]
    saved = post(v32, data)
    note = post(v32, example())["confirmation"]
    post(v32, dict(example(), classification=dict(ref(app, note), remember_alias="请求改晚")))
    other = post(v32, example("日常", intent="调整行程"))["confirmation"]
    patch(v32, note, action="pin", pinned=True).raise_for_status()
    g = group(v32, scene_id=note["scene_id"], intent_id=note["intent_id"])
    lid = note["items"][0]["link_id"]
    patch(v32, note, **target(v32, other)).raise_for_status()
    dest = other["scene_id"]
    assert read_group(v32, g)["scene_id"] == dest
    assert get(v32, folders=True)["pins"][0]["path"] == "日常"
    assert search(v32, "请求改晚")["items"][0]["scene_id"] == dest
    new = dict(note, scene_id=dest)
    assert get(v32, path(new))["items"][0]["example_count"] == 3
    with app.state.session_factory() as db:
        assert db.get(SceneChunkLink, lid).scene_id == dest
        assert set(db.scalars(select(ExpressionScene.scene_id).filter_by(expression_id=saved["id"]))) == {
            dest,
            note["scene_id"],
        }
        assert db.execute(text("PRAGMA foreign_key_check")).all() == []


def test_rename_and_reject_conflicts(app, v32):
    note = post(v32, example())["confirmation"]
    other = post(v32, example("旅行"))["confirmation"]
    assert patch(v32, note, **target(v32, other)).status_code == 409
    old = ref(app, note)["ref_version"]
    patch(v32, note, action="rename", label="换个时间").raise_for_status()
    assert (
        v32.patch(
            LIB + path(note), json={"action": "rename", "label": "并发修改", "ref_version": old}
        ).status_code
        == 409
    )
    assert get(v32, path(note))["intent"]["label"] == "换个时间"
    with app.state.session_factory() as db:
        assert (
            db.scalar(select(SceneIntentTerm.raw_term).filter_by(intent_id=note["intent_id"])) == "换个时间"
        )
    patch(v32, note, **target(v32, other)).raise_for_status()
    assert not get(v32, "/scenes/" + note["scene_id"])["items"]


def test_owner_isolation(app, v32):
    app.state.settings.auth_enabled = True
    app.state.settings.app_allowed_origins = "https://testserver"
    a, b = client(app), client(app)
    register(app, a, "admin", True)
    register(app, b, "member")
    first = post(a, example())["confirmation"]
    second = post(b, example("旅行"))["confirmation"]
    assert patch(a, first, **target(b, second)).status_code == 404
    assert (
        b.patch(
            LIB + path(first), json={"action": "pin", "pinned": True, "ref_version": "a" * 64}
        ).status_code
        == 404
    )
