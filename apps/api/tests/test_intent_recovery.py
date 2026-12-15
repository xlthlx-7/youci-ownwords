"""Exercise a real SQLite backup of a partly finished v3.2 group. No live data."""

from shutil import copy2

from alembic import command
from fastapi.testclient import TestClient
from test_intent_groups import scope
from test_intent_resolution import post
from test_learning_recovery import history_config
from test_link_practice import action, request
from test_review_groups import G, begin, finish, get, group
from test_scene_library import LIB, example
from test_scene_library import get as library

from ownwords.backup import backup
from ownwords.main import create_app


def test_intent_group_survives_backup_switches_and_receipt_replay(app, v32, tmp_path):
    first = example("旅游 / 酒店入住")
    result = post(v32, first)
    target = scope(result["confirmation"])
    post(v32, example("旅游 / 酒店入住", term="postpone"))
    other = post(v32, example("旅行 / 酒店入住", intent="告知行程变动"))
    g = group(v32, **target)
    assert g["total"] == 2
    action(v32, begin(v32, g), "forgot").raise_for_status()
    active = get(v32, g)
    assert active["processed"] == 1
    original = library(v32)
    detail = library(v32, "/scenes/" + target["scene_id"])
    assert [c["name"] for c in original["categories"]] == ["旅行"]
    assert original["scene_count"] == 2

    folder = tmp_path / "restored"
    folder.mkdir()
    copy2(backup(app.state.settings) / "ownwords.sqlite3", folder / "ownwords.sqlite3")
    settings = app.state.settings.model_copy(update={"storage_root": folder})
    config = history_config(settings)
    command.upgrade(config, "head")
    command.check(config)
    restored = create_app(settings)
    with TestClient(restored) as web:
        assert library(web) == original
        assert library(web, "/scenes/" + target["scene_id"]) == detail
        assert get(web, active) == active
        for feature in ("intent_assist", "intent_practice", "intent_confirmation", "scene_library"):
            setattr(settings, "v32_" + feature + "_enabled", False)
            assert get(web, active) == active
            assert post(web, first)["confirmation"] == result["confirmation"]
        assert web.get(LIB + "/overview").status_code == 403
        finish(web, active)
        assert web.post(G, json=request(**scope(other["confirmation"]))).status_code == 403
        settings.v32_scene_library_enabled = True
        settings.v32_intent_confirmation_enabled = True
        settings.v32_intent_practice_enabled = True
        assert library(web)["selected"]["counts"]["expressions"] == 3
        assert group(web, **scope(other["confirmation"]))["total"] == 1
        with restored.state.engine.connect() as c:
            assert c.exec_driver_sql("PRAGMA integrity_check").scalar() == "ok"
            assert not c.exec_driver_sql("PRAGMA foreign_key_check").all()
    # The exercise must not move the group on the source database.
    assert get(v32, active) == active
    restored.state.engine.dispose()
