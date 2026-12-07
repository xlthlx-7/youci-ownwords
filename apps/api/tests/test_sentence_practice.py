from uuid import uuid4
from fastapi.testclient import TestClient
from test_practice_preparation import save,prepare,QuestionProvider,start
from test_training import setup,transcribe,evaluate,start as old_start
from ownwords.practice_summary import practice_summary
from ownwords.models import Expression,TrainingUnit


def test_both_modes_use_same_sentence_and_counts_are_isolated(app):
    with TestClient(app) as c:
        saved,fields=save(c)
        fields['sentences'].append({'en':'I checked the list.','zh':'我检查了清单。'})
        saved=c.put('/api/v1/expressions/'+saved['id'],json={**fields,'expected_revision':saved['revision']}).json()
        app.state.text_provider=QuestionProvider();assert prepare(c,saved).status_code==200
        data=c.get('/api/v1/expressions/'+saved['id']+'/practice').json()
        assert len(data['units'])==2 and all(u['kind']=='sentence' for u in data['units'])
        one=start(c,data,stage=1);two=start(c,data,stage=4)
        assert one['unit_id']==two['unit_id']
        assert all(u['practice_summary']=={'level':1,'chinese_count':0,'english_count':0} for u in data['units'])
        paragraphs=c.get('/api/v1/expressions/'+saved['id']+'/training').json()['units']
        p=next(u for u in paragraphs if u['kind']=='paragraph')
        assert c.post('/api/v1/practice/attempts',json={'client_request_id':str(uuid4()),'unit_id':p['id'],'stage':4}).status_code==422


def test_legacy_paragraph_attempt_never_counts_as_sentence_evidence(app):
    with TestClient(app) as c:
        saved,data=setup(app,c)
        paragraph=old_start(c,data,stage=4)
        evaluate(app,c,paragraph,transcribe(app,c,paragraph))
        data=c.get('/api/v1/expressions/'+saved['id']+'/practice').json()
        assert data['units'][0]['practice_summary']['english_count']==0
        assert paragraph['id'] not in [a['id'] for a in data['attempts']]
        assert c.get('/api/v1/training/attempts/'+paragraph['id']).status_code==200
        app.state.text_provider=QuestionProvider();assert prepare(c,saved).status_code==200
        single=start(c,data,stage=4)
        evaluate(app,c,single,transcribe(app,c,single))
        state=c.get('/api/v1/expressions/'+saved['id']+'/practice').json()
        assert state['units'][0]['practice_summary']['english_count']==1


def test_queue_returns_all_available_sentences_without_round_limit(app):
    with TestClient(app) as c:
        saved,fields=save(c)
        fields['sentences']*=4
        r=c.put('/api/v1/expressions/'+saved['id'],json={**fields,'expected_revision':saved['revision']});assert r.status_code==200
        q=c.get('/api/v1/practice/queue').json()['items'];assert len(q)==4
        assert len({i['unit_id'] for i in q})==4 and {i['expression_id'] for i in q}=={saved['id']}


def test_scene_queue_includes_children_deduplicates_and_shares_sentence_ids(app):
    from test_foundation import payload
    with TestClient(app) as c:
        work=c.post('/api/v1/expressions',json={**payload(),'scenes':['工作','工作 / 项目讨论']}).json()
        child=c.post('/api/v1/expressions',json={**payload(),'scenes':['工作 / 进度汇报']}).json()
        life=c.post('/api/v1/expressions',json={**payload(),'scenes':['生活 / 出行']}).json()
        root=c.get('/api/v1/practice/queue',params={'scene_path':'工作'}).json()
        assert root['scene_path']=='工作'
        assert {q['expression_id'] for q in root['items']}=={work['id'],child['id']}
        assert len(root['items'])==2
        leaf=c.get('/api/v1/practice/queue',params={'scene_path':'工作/项目讨论'}).json()
        assert leaf['scene_path']=='工作 / 项目讨论'
        assert [q['expression_id'] for q in leaf['items']]==[work['id']]
        assert leaf['items'][0]['unit_id']==next(q['unit_id'] for q in root['items'] if q['expression_id']==work['id'])
        assert c.get('/api/v1/practice/queue',params={'scene_path':'不存在'}).status_code==404
        assert c.get('/api/v1/practice/queue',params={'scene_path':'工作 / 项目讨论 / 风险'}).status_code==422


def test_empty_scene_scope_never_falls_back_to_other_scenes_or_other_accounts(app):
    from ownwords.models import Scene
    from ownwords.db import OWNER_ID
    from test_accounts import client,register
    app.state.settings.auth_enabled=True;app.state.settings.app_allowed_origins='https://testserver'
    a,b=client(app),client(app);register(app,a,'admin',True);register(app,b,'learner')
    saved,_=save(a)
    with app.state.session_factory() as db:
        db.add(Scene(owner_id=OWNER_ID,name='空场景',normalized_name='空场景'));db.commit()
    assert a.get('/api/v1/practice/queue',params={'scene_path':'空场景'}).json()['items']==[]
    assert b.get('/api/v1/practice/queue',params={'scene_path':'求职面试'}).status_code==404
    assert b.get('/api/v1/practice/queue').json()['items']==[]
