from uuid import uuid4
from datetime import datetime, timezone
from fastapi.testclient import TestClient
from sqlalchemy import select
from ownwords.models import Expression


def material(words=None, scenes=None):
    return {'title': '分类测试', 'source': 'custom', 'client_request_id': str(uuid4()),
            'words': words or [], 'scenes': scenes or [],
            'sentences': [{'en': 'We discussed the project.', 'zh': '我们讨论了项目。'}]}


def test_word_sort_and_pagination(app):
    with TestClient(app) as c:
        first = c.post('/api/v1/expressions', json=material(words=['Zebra', 'apple'])).json()
        c.post('/api/v1/expressions', json=material(words=['banana', 'apple']))
        with app.state.session_factory() as db:
            item = db.scalar(select(Expression).where(Expression.id == first['id']))
            item.created_at = datetime(2020, 1, 1, tzinfo=timezone.utc)
            db.commit()
        def words(**params):
            return c.get('/api/v1/words', params=params).json()
        assert [w['text'] for w in words(sort='az')['items']] == ['apple', 'banana', 'Zebra']
        assert [w['text'] for w in words(sort='za')['items']] == ['Zebra', 'banana', 'apple']
        assert words(sort='newest')['items'][0]['text'] == 'banana'
        assert words(sort='oldest')['items'][0]['text'] == 'apple'
        page = words(sort='az', limit=2, offset=2)
        assert page['total'] == 3 and [w['text'] for w in page['items']] == ['Zebra']
        assert words(offset=20)['items'] == []
        assert c.get('/api/v1/words?sort=invalid').status_code == 422
        assert c.get('/api/v1/words?offset=-1').status_code == 422


def test_two_level_scene_paths_and_distinct_parent_materials(app):
    with TestClient(app) as c:
        response=c.post('/api/v1/expressions',json=material(scenes=['工作/讨论项目','工作']))
        assert response.status_code==201
        assert response.json()['scenes'][0]['name']=='工作 / 讨论项目'
        c.post('/api/v1/expressions',json=material(scenes=['工作会议']))
        c.post('/api/v1/expressions',json=material(scenes=['工作 / 周会']))
        assert c.get('/api/v1/expressions',params={'scene_path':'工作'}).json()['total']==2
        assert c.get('/api/v1/expressions',params={'scene_path':'工作 / 讨论项目'}).json()['total']==1
        for path in ['工作 // 项目','工作/项目/问题']:
            assert c.post('/api/v1/expressions',json=material(scenes=[path])).status_code==422


def test_manage_empty_scenes_and_preserve_links(app):
    with TestClient(app) as c:
        def tree(): return c.get('/api/v1/scenes').json()
        def create(name,parent=''):
            return c.post('/api/v1/scenes',json={'name':name,'parent_path':parent,'expected_version':tree()['version']})
        def move(source,name,parent='',version=None):
            return c.patch('/api/v1/scenes',json={'source_path':source,'name':name,'parent_path':parent,'expected_version':version or tree()['version']})
        assert create('工作').status_code==201
        assert create('讨论项目','工作').status_code==201
        assert create('项目问题','工作 / 讨论项目').status_code==422
        old=c.post('/api/v1/expressions',json=material(scenes=['工作 / 讨论项目'])).json()
        assert create('学习').status_code==201
        version=tree()['version']
        assert move('工作 / 讨论项目','项目协作','学习').status_code==200
        new=c.get('/api/v1/expressions/'+old['id']).json()
        assert new['scenes']==[{'id':old['scenes'][0]['id'],'name':'学习 / 项目协作'}]
        assert new['sentences']==old['sentences'] and new['revision']>old['revision']
        assert move('学习 / 项目协作','过期',version=version).status_code==409
        assert move('学习','学习','学习 / 项目协作').status_code==422
        assert move('学习','学习','工作').status_code==422  # Descendant would become third level.
        assert move('学习 / 项目协作','项目协作').status_code==200
        assert '学习' in [s['name'] for s in tree()['items']]
        stale={**material(),'expected_revision':old['revision']};stale.pop('client_request_id')
        assert c.put('/api/v1/expressions/'+old['id'],json=stale).status_code==409


def test_scene_management_conflicts_and_virtual_parents(app):
    with TestClient(app) as c:
        old=c.post('/api/v1/expressions',json=material(scenes=['work / meeting','workshop'])).json()
        def move(source,name,parent=''):
            return c.patch('/api/v1/scenes',json={'source_path':source,'name':name,'parent_path':parent,'expected_version':c.get('/api/v1/scenes').json()['version']})
        assert move('work','Work').status_code==200
        new=c.get('/api/v1/expressions/'+old['id']).json()
        assert 'Work / meeting' in [s['name'] for s in new['scenes']]
        assert 'workshop' in [s['name'] for s in new['scenes']]
        assert move('不存在','无').status_code==404
        assert move('Work','错误/名称').status_code==422
        assert move('Work','Work','不存在').status_code==409
        c.post('/api/v1/expressions',json=material(scenes=['other / meeting']))
        assert move('Work / meeting','meeting','other').status_code==409


def test_collected_words_bank_filters_search_and_detail(app):
    with TestClient(app) as c:
        # Membership follows saved expression provenance, not every word in a preset.
        a=c.post('/api/v1/expressions',json={**material(words=['take ownership','clarify']), 'source':'word','word_bank_id':'builtin-work','bank_word':'take ownership','tags':['主动担责']})
        assert a.status_code==201,a.text
        b=c.post('/api/v1/expressions',json={**material(words=['clarify','coffee']), 'tags':['解释原因']})
        assert b.status_code==201
        custom=c.post('/api/v1/wordbanks',json={'name':'协作','words':[{'text':'clarify','meaning':'澄清'}],'client_request_id':str(uuid4())}).json()
        c.post('/api/v1/expressions',json={**material(words=['clarify']), 'source':'word','word_bank_id':custom['id'],'bank_word':'clarify'})
        all=c.get('/api/v1/words').json()
        assert all['total']==3
        clarify=next(w for w in all['items'] if w['text']=='clarify')
        assert clarify['meaning']=='澄清' and clarify['expression_count']==3
        assert {b['id'] for b in clarify['banks']}=={'builtin-work',custom['id']}
        assert {w['text'] for w in c.get('/api/v1/words',params={'bank_id':'builtin-work'}).json()['items']}=={'take ownership','clarify'}
        assert [w['text'] for w in c.get('/api/v1/words',params={'bank_id':'unassigned'}).json()['items']]==['coffee']
        found=c.get('/api/v1/words',params={'bank_id':custom['id'],'q':'澄清'}).json()
        assert found['total']==1 and found['items'][0]['id']==clarify['id']
        detail=c.get('/api/v1/words/'+clarify['id']).json()
        assert {t['name'] for t in detail['tags']}=={'主动担责','解释原因'}
        assert c.get('/api/v1/words/missing').status_code==404
        assert c.get('/api/v1/words',params={'bank_id':'missing'}).json()['total']==0
        # A bank edit/removal cannot remove a collected word or its old provenance.
        bank=c.get('/api/v1/wordbanks/'+custom['id']).json()
        assert c.put('/api/v1/wordbanks/'+custom['id'],json={'name':bank['name'],'version':bank['version'],'words':[],'client_request_id':str(uuid4())}).status_code==200
        assert c.get('/api/v1/words/'+clarify['id']).json()['expression_count']==3
