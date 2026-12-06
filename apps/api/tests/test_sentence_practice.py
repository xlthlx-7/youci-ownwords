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


def test_queue_returns_three_sentences_and_never_other_owners(app):
    with TestClient(app) as c:
        saved,fields=save(c)
        fields['sentences']*=4
        r=c.put('/api/v1/expressions/'+saved['id'],json={**fields,'expected_revision':saved['revision']});assert r.status_code==200
        q=c.get('/api/v1/practice/queue').json()['items'];assert len(q)==3
        assert len({i['unit_id'] for i in q})==3 and {i['expression_id'] for i in q}=={saved['id']}
