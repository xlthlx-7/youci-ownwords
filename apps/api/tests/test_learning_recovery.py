"""M6: migrate a v3.0 book and restore a partly completed v3.1 group into a new folder."""

import sqlite3
from shutil import copy2

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select
from test_learning_catalog import BOOKS, HOME, create_book
from test_learning_groups import TARGETS, accept, new_group, snapshot

from ownwords.backup import backup
from ownwords.config import ROOT, Settings
from ownwords.db import make_engine
from ownwords.main import create_app
from ownwords.models import WordBank


def history_config(settings):
    cfg = Config(str(ROOT / "apps/api/alembic.ini"))
    cfg.attributes["settings"] = settings
    return cfg


def test_v30_index_backfills_without_seeding_progress_or_losing_text(tmp_path):
    settings = Settings(_env_file=None, storage_root=tmp_path, database_url="", auth_enabled=False)
    cfg = history_config(settings)
    command.upgrade(cfg, "0016_home_groups")
    engine = make_engine(settings)
    with engine.begin() as c:
        original = c.execute(select(WordBank.id, WordBank.words)).all()
        assert original
        total = sum(len(v) for _, v in original)
    engine.dispose()
    command.upgrade(cfg, "head")
    command.check(cfg)

    def verify():
        with sqlite3.connect(tmp_path / "ownwords.sqlite3") as db:
            assert db.execute("select version_num from alembic_version").fetchone() == (
                "0018_learning_groups",
            )
            assert db.execute("select count(*) from book_targets").fetchone()[0] == total
            for table in (
                "learning_groups",
                "learning_group_items",
                "scene_chunk_links",
                "chunk_senses",
                "link_daily_results",
            ):
                assert not db.execute("select count(*) from " + table).fetchone()[0]
            assert not db.execute("pragma foreign_key_check").fetchall()
            assert db.execute("pragma integrity_check").fetchone() == ("ok",)
        e = make_engine(settings)
        with e.begin() as c:
            assert c.execute(select(WordBank.id, WordBank.words)).all() == original
        e.dispose()

    verify()
    command.downgrade(cfg, "0016_home_groups")
    command.upgrade(cfg, "head")
    verify()


def test_v31_backup_restore_group_and_coverage_in_clean_location(app, learner, tmp_path):
    b = create_book(learner, "跨日续学", TARGETS)
    group = new_group(learner, bank_id=b["id"], order="random", scene="日常")
    group = accept(learner, group)
    pending = accept(learner, group, practice=True)
    expected = learner.get(HOME).raise_for_status().json()
    archive = backup(app.state.settings)
    folder = tmp_path / "restored"
    folder.mkdir()
    copy2(archive / "ownwords.sqlite3", folder / "ownwords.sqlite3")
    settings = app.state.settings.model_copy(update=dict(storage_root=folder))
    cfg = history_config(settings)
    command.upgrade(cfg, "head")
    saved = create_app(settings)
    with TestClient(saved) as client:
        assert client.get(HOME).raise_for_status().json() == expected
        assert snapshot(client, pending) == pending
        settings.v31_learning_enabled = False
        old = client.get(HOME).raise_for_status().json()
        assert not old["learning_enabled"] and not old["learning"]
        assert client.get(BOOKS + "/" + b["id"]).raise_for_status().json()["word_count"] == 6
        settings.v31_learning_enabled = True
        assert snapshot(client, pending) == pending
        with saved.state.engine.connect() as c:
            assert c.exec_driver_sql("PRAGMA integrity_check").scalar() == "ok"
            assert not c.exec_driver_sql("PRAGMA foreign_key_check").all()
