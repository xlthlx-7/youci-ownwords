"""Exercise the shipped defaults on the previous server's database and sessions."""

from alembic import command
from sqlalchemy import text
from test_accounts import PASSWORD, client, register
from test_ios_accounts import ios_client
from test_learning_catalog import HOME
from test_learning_groups import new_group
from test_learning_recovery import history_config

from ownwords.config import Settings
from ownwords.main import create_app


def test_upgrade_to_study_home_keeps_existing_web_and_ios_sessions(tmp_path):
    settings = Settings(
        _env_file=None, storage_root=tmp_path, database_url="", auth_enabled=True,
        ios_app_enabled=True, app_allowed_origins="https://testserver",
    )
    cfg = history_config(settings)
    command.upgrade(cfg, "0010_keyword_practice_counts")
    old = create_app(settings)
    try:
        web = client(old)
        register(old, web, "study", bootstrap=True)
        mobile = ios_client(old)
        token = mobile.post("/api/v1/auth/login", json={
            "username": "study", "password": PASSWORD,
        }).raise_for_status().json()["session_token"]
        with old.state.engine.begin() as db:
            books = db.execute(text("SELECT id, words FROM word_banks ORDER BY id")).all()
            assert books
            db.execute(text(
                "INSERT INTO expressions (id,owner_id,client_request_id,request_hash,title,source,task,"
                "original_text,memory_anchor,revision,created_at,updated_at) VALUES "
                "('saved','local-owner','saved-id','hash','已有材料','custom','','原稿','小区',1,"
                "CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)"
            ))
    finally:
        old.state.engine.dispose()

    command.upgrade(cfg, "head")
    server = create_app(settings)
    try:
        browser = client(server)
        browser.cookies.update(web.cookies)
        iphone = ios_client(server, token)
        assert client(server).get(HOME).status_code == 401
        for session in (browser, iphone):
            caps = session.get("/api/v1/system").raise_for_status().json()["capabilities"]
            assert caps["learning_groups"] and caps["review_groups"] and caps["link_review"]
            assert caps["scene_library_v32"] and caps["intent_practice"] and caps["intent_confirmation"]
            assert not caps["intent_assist"]
            data = session.get(HOME).raise_for_status().json()
            assert data["learning_enabled"] and data["group_size"] == 5
            assert data["active"] is None and data["learning"] is None
            book = next(b for b in data["banks"] if b["unseen"] >= 5)
        group = new_group(iphone, bank_id=book["id"], scene="工作")
        assert group["total"] == 5
        assert browser.get(HOME).raise_for_status().json()["learning"]["id"] == group["id"]
        with server.state.engine.connect() as db:
            assert db.execute(text("SELECT id, words FROM word_banks ORDER BY id")).all() == books
            assert db.scalar(text("SELECT original_text FROM expressions WHERE id='saved'")) == "原稿"
            assert db.scalar(text("PRAGMA integrity_check")) == "ok"
            assert not db.execute(text("PRAGMA foreign_key_check")).all()
    finally:
        server.state.engine.dispose()
