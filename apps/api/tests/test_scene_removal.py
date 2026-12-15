"""Removing a path must not delete the user's language or their practice history."""

from sqlalchemy import select, text
from test_accounts import client, register
from test_intent_resolution import post
from test_review_groups import G, finish, get, group, request
from test_scene_library import LIB, MEETING, URL, example

from ownwords.models import LinkExample, Scene, SceneChunkLink

SCENES = "/api/v1/scenes"


def preview(web, sid):
    return web.get(f"{SCENES}/{sid}/removal").raise_for_status().json()


def remove(web, sid, plan):
    return web.delete(f"{SCENES}/{sid}", params={"expected_version": plan["version"]})


def paths(web):
    return {row["name"]: row["id"] for row in web.get(SCENES).json()["items"]}


def test_remove_one_path_keeps_expressions_other_scenes_and_history(app, v32):
    saved = post(v32, example())
    confirmation = saved["confirmation"]
    sid = confirmation["scene_id"]
    lid = confirmation["items"][0]["link_id"]
    shared = example(saved=True)
    shared["scenes"].append("日常 / 聚会")
    second = post(v32, shared)
    history = finish(v32, group(v32, scene_id=sid, intent_id=confirmation["intent_id"]))
    plan = preview(v32, sid)
    assert plan["expressions"] == 2 and plan["unclassified"] == 1 and plan["name"] == MEETING
    assert remove(v32, sid, plan).json() == {"removed": sid, "expressions": 2}
    assert MEETING not in paths(v32) and "日常 / 聚会" in paths(v32)
    assert v32.get(SCENES).json()["unclassified_count"] == 1
    assert v32.get(URL + "/" + saved["id"]).json()["scenes"] == []
    other = v32.get(URL + "/" + second["id"]).json()
    assert other["revision"] > second["revision"]
    assert [s["name"] for s in other["scenes"]] == ["日常 / 聚会"]
    assert other["sentences"] == second["sentences"]
    assert get(v32, history)["processed"] == 1
    assert v32.get("/api/v1/links/" + lid).json()["scene_removed"] is True
    history_items = v32.get("/api/v1/links", params={"status": "paused"}).json()["items"]
    assert history_items[0]["scene_removed"] is True
    attempts = v32.get("/api/v1/links/" + lid + "/history").raise_for_status().json()
    assert len(attempts["items"]) == 1 and attempts["items"][0]["outcome"] == "forgot"
    assert v32.get(LIB + "/scenes/" + sid).status_code == 404
    assert v32.post(G, json=request(scene_id=sid)).status_code == 404
    assert MEETING not in [s["name"] for s in v32.get("/api/v1/review/home").json()["scenes"]]
    with app.state.session_factory() as db:
        assert db.get(Scene, sid).deleted_at
        assert db.get(SceneChunkLink, lid).status == "paused"
        assert not db.scalar(select(LinkExample.active).filter_by(link_id=lid))
        assert not db.execute(text("PRAGMA foreign_key_check")).all()
    # A fresh namesake must not inherit the deleted scene's intent IDs or history.
    replacement = post(v32, example())["confirmation"]
    assert replacement["scene_id"] != sid
    assert replacement["intent_id"] != confirmation["intent_id"]
    assert remove(v32, sid, plan).status_code == 404


def test_preview_detects_changed_membership_even_when_count_matches_and_protects_children(v32):
    saved = post(v32, example())
    sid = saved["confirmation"]["scene_id"]
    root = paths(v32)["工作"]
    assert v32.get(f"{SCENES}/{root}/removal").status_code == 409
    before = preview(v32, sid)
    assert remove(v32, root, before).status_code == 409
    v32.delete(URL + "/" + saved["id"]).raise_for_status()
    post(v32, example(saved=True))
    assert preview(v32, sid)["expressions"] == before["expressions"]
    assert remove(v32, sid, before).status_code == 409
    assert paths(v32)[MEETING] == sid
    remove(v32, sid, preview(v32, sid)).raise_for_status()
    assert preview(v32, root)["expressions"] == 0
    remove(v32, root, preview(v32, root)).raise_for_status()
    assert not paths(v32)


def test_deletion_invalidates_only_pending_items_and_allows_group_to_finish(v32):
    a = post(v32, example())["confirmation"]
    post(v32, example("学习 / 上课", term="arrange"))
    g = group(v32)
    assert g["total"] == 2
    sid = a["scene_id"]
    remove(v32, sid, preview(v32, sid)).raise_for_status()
    rest = get(v32, g)
    assert rest["total"] == 1 and rest["invalid"] == 1
    finish(v32, rest)


def test_removal_is_owner_scoped_and_feature_gated(app, v32):
    app.state.settings.auth_enabled = True
    app.state.settings.app_allowed_origins = "https://testserver"
    a, b = client(app), client(app)
    register(app, a, "admin", True)
    register(app, b, "member")
    sid = post(a, example())["confirmation"]["scene_id"]
    plan = preview(a, sid)
    assert b.get(f"{SCENES}/{sid}/removal").status_code == 404
    assert remove(b, sid, plan).status_code == 404
    app.state.settings.v32_scene_library_enabled = False
    assert a.get(f"{SCENES}/{sid}/removal").status_code == 403
    assert remove(a, sid, plan).status_code == 403
    assert paths(a)[MEETING] == sid
