from fastapi.testclient import TestClient
from test_library import material


def test_tag_roundtrip_and_combined_filters(app):
    with TestClient(app) as c:
        one = c.post('/api/v1/expressions', json={**material(scenes=['工作 / 项目']), 'tags':[' 主动担责 ', '主动担责', '协调资源']}).json()
        two = c.post('/api/v1/expressions', json={**material(scenes=['求职 / 面试']), 'tags':['主动担责']}).json()
        c.post('/api/v1/expressions', json={**material(scenes=['工作 / 项目']), 'tags':['解释原因']})
        assert len(one['tags']) == 2
        assert one['tags'][0]['id'] == two['tags'][0]['id']
        tag_id = next(t['id'] for t in one['tags'] if t['name'] == '主动担责')
        assert c.get('/api/v1/expressions',params={'tag_id':tag_id}).json()['total'] == 2
        result = c.get('/api/v1/expressions',params={'scene_path':'工作','tag_id':tag_id}).json()
        assert result['total'] == 1 and result['items'][0]['id'] == one['id']
        assert c.get('/api/v1/expressions',params={'scene_path':'工作','tag_id':tag_id,'q':'not matched'}).json()['total'] == 0
        assert c.get('/api/v1/expressions',params={'tag_id':'missing'}).json()['total'] == 0
        tags = c.get('/api/v1/tags').json()['items']
        assert next(t['expression_count'] for t in tags if t['id']==tag_id) == 2
        updated = {**material(scenes=['工作 / 项目']), 'expected_revision':one['revision'],'tags':['协调资源']}
        updated.pop('client_request_id')
        removed = c.put('/api/v1/expressions/'+one['id'],json=updated).json()
        assert [t['name'] for t in removed['tags']] == ['协调资源']
        assert removed['sentences'] == one['sentences']
        assert c.get('/api/v1/expressions',params={'scene_path':'工作','tag_id':tag_id}).json()['total'] == 0


def test_tag_management_empty_rename_and_conflicts(app):
    with TestClient(app) as c:
        t = c.post('/api/v1/tags',json={'name':'主动担责'}).json()
        assert c.get('/api/v1/tags').json()['items'] == [{**t,'expression_count':0}]
        assert c.post('/api/v1/tags',json={'name':' 主动担责 '}).status_code == 409
        original = c.post('/api/v1/expressions',json={**material(),'tags':['主动担责']}).json()
        assert c.patch('/api/v1/tags/'+t['id'],json={'name':'承担责任','expected_name':'主动担责'}).status_code == 200
        changed = c.get('/api/v1/expressions/'+original['id']).json()
        assert changed['tags'] == [{'id':t['id'],'name':'承担责任'}]
        assert changed['revision'] > original['revision']
        assert changed['sentences'] == original['sentences']
        assert c.patch('/api/v1/tags/'+t['id'],json={'name':'已过期','expected_name':'主动担责'}).status_code == 409
        c.post('/api/v1/tags',json={'name':'协调资源'})
        assert c.patch('/api/v1/tags/'+t['id'],json={'name':'协调资源','expected_name':'承担责任'}).status_code == 409
        assert c.patch('/api/v1/tags/missing',json={'name':'a','expected_name':'b'}).status_code == 404
        assert c.post('/api/v1/tags',json={'name':' '}).status_code == 422
        assert c.post('/api/v1/expressions',json={**material(),'tags':['a'*31]}).status_code == 422
        assert c.post('/api/v1/expressions',json={**material(),'tags':[str(i) for i in range(11)]}).status_code == 422


def test_old_material_has_empty_tags(app):
    with TestClient(app) as c:
        assert c.post('/api/v1/expressions',json=material()).json()['tags'] == []


def test_ai_recommends_tags_reuses_catalog_and_preserves_request_idempotency(app):
    from test_ai import ControlledProvider, body, material as proposal
    generated = proposal()
    generated['material']['tags'] = ['主动担责','推进协作']
    provider = ControlledProvider(generated)
    app.state.text_provider = provider
    with TestClient(app) as c:
        c.post('/api/v1/tags',json={'name':'主动担责'})
        request = body('custom')
        response = c.post('/api/v1/ai/complete',json=request)
        assert response.status_code == 200
        assert response.json()['material']['tags'] == ['主动担责','推进协作']
        assert provider.contexts[0]['existing_tags'] == ['主动担责']
        c.post('/api/v1/tags',json={'name':'新的标签'})
        assert c.post('/api/v1/ai/complete',json=request).json() == response.json()
        assert provider.calls == 1


def test_upgrade_keeps_legacy_material(tmp_path):
    from alembic import command
    from alembic.config import Config
    from ownwords.config import Settings, ROOT
    from ownwords.db import make_engine
    from ownwords.main import create_app
    from sqlalchemy import text
    settings = Settings(_env_file=None, storage_root=tmp_path, database_url='', text_api_key='', stt_api_key='')
    config = Config(str(ROOT / 'apps/api/alembic.ini'))
    config.attributes['settings'] = settings
    command.upgrade(config,'0003_training')
    engine = make_engine(settings)
    with engine.begin() as db:
        db.execute(text("INSERT INTO expressions (id,owner_id,client_request_id,request_hash,title,source,task,original_text,revision,created_at,updated_at) VALUES ('legacy','local-owner','legacy-request','hash','旧材料','custom','','',1,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)"))
    engine.dispose()
    command.upgrade(config,'head')
    application = create_app(settings)
    with TestClient(application) as c:
        result = c.get('/api/v1/expressions/legacy').json()
        assert result['title'] == '旧材料' and result['tags'] == [] and result['revision'] == 1
