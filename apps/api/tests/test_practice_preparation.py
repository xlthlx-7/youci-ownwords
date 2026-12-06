from copy import deepcopy
from uuid import uuid4
from fastapi.testclient import TestClient
from ownwords.providers.transcription import ProviderError
from test_ai import material,body,ControlledProvider
from test_training import setup,transcribe,evaluate


def start(client,data,stage=1,focus='scene'):
    unit=next(u for u in data['units'] if u['kind']=='sentence')
    r=client.post('/api/v1/practice/attempts',json={'client_request_id':str(uuid4()),'unit_id':unit['id'],'stage':stage,'focus':focus,'target':'take ownership' if focus=='word' else ''})
    assert r.status_code==201,r.text
    return r.json()


class QuestionProvider:
    def __init__(self):self.calls=0
    def complete(self,prompt,context,schema):
        self.calls+=1
        assert '不修改材料' in prompt
        assert set(schema['$defs']['QuestionCue']['required'])=={'unit_id','question_en'}
        return {'units':[{'unit_id':u['unit_id'],'question_en':'How did you handle the handover?'} for u in context['units']]}


def save(client):
    data=deepcopy(material()['material']);data.pop('learning_support')
    r=client.post('/api/v1/expressions',json={**data,'source':'custom','client_request_id':str(uuid4())})
    assert r.status_code==201,r.text
    return client.get('/api/v1/expressions/'+r.json()['id']).json(),data


def prepare(client,saved,key=None):
    return client.post('/api/v1/expressions/'+saved['id']+'/practice/prepare',json={'client_request_id':key or str(uuid4()),'expected_revision':saved['revision']})


def test_generation_ignores_bad_legacy_practice_data_and_saves_without_it(app):
    value=material();value['material']['learning_support']={'invalid':'must not reject the text'}
    app.state.text_provider=ControlledProvider(value)
    with TestClient(app) as c:
        generated=c.post('/api/v1/ai/generate',json=body('word'))
        assert generated.status_code==200,generated.text
        assert 'learning_support' not in generated.json()['material']
        saved=c.post('/api/v1/expressions',json={**generated.json()['material'],'source':'word','client_request_id':str(uuid4())})
        assert saved.status_code==201 and saved.json()['learning_support'] is None
        training=c.get('/api/v1/expressions/'+saved.json()['id']+'/training').json()
        assert not next(u for u in training['units'] if u['kind']=='sentence')['cues']['question_en']
        start(c,training,stage=1)


def test_preparation_failure_keeps_text_and_chinese_practice_available(app):
    class Failure:
        def complete(self,*args):raise ProviderError('TEXT_CONNECTION_ERROR','offline')
    with TestClient(app) as c:
        saved,_=save(c);app.state.text_provider=Failure()
        assert prepare(c,saved).status_code==502
        assert c.get('/api/v1/expressions/'+saved['id']).json()==saved
        data=c.get('/api/v1/expressions/'+saved['id']+'/training').json();start(c,data,stage=1)
        paragraph=next(u for u in data['units'] if u['kind']=='sentence')
        r=c.post('/api/v1/training/attempts',json={'client_request_id':str(uuid4()),'unit_id':paragraph['id'],'stage':4})
        assert r.status_code==422 and r.json()['detail']['code']=='CUES_REQUIRED'
        provider=QuestionProvider();app.state.text_provider=provider
        assert prepare(c,saved).status_code==200
        data=c.get('/api/v1/expressions/'+saved['id']+'/training').json();start(c,data,stage=4)


def test_questions_cached_by_saved_revision_without_repeated_calls(app):
    provider=QuestionProvider();app.state.text_provider=provider
    with TestClient(app) as c:
        saved,fields=save(c);key=str(uuid4())
        first=prepare(c,saved,key);assert first.status_code==200,first.text
        assert prepare(c,saved,key).json()==first.json()
        assert prepare(c,saved).json()==first.json() and provider.calls==1
        assert c.get('/api/v1/expressions/'+saved['id']).json()==saved
        # Even metadata revisions get an explicit new cache boundary for new questions.
        revised=c.put('/api/v1/expressions/'+saved['id'],json={**fields,'title':'新标题','expected_revision':saved['revision']}).json()
        assert prepare(c,saved).status_code==409
        training=c.get('/api/v1/expressions/'+saved['id']+'/training').json()
        assert next(u for u in training['units'] if u['kind']=='sentence')['cues']['question_en'] is None
        assert prepare(c,revised).status_code==200 and provider.calls==2


def test_edit_during_preparation_cannot_attach_old_question(app):
    with TestClient(app) as c:
        saved,fields=save(c)
        class Editing(QuestionProvider):
            def complete(self,*args):
                result=super().complete(*args)
                changed=deepcopy(fields);changed['sentences'][0]['en']='I checked the handover.'
                response=c.put('/api/v1/expressions/'+saved['id'],json={**changed,'expected_revision':saved['revision']})
                assert response.status_code==200
                return result
        app.state.text_provider=Editing()
        result=prepare(c,saved);assert result.status_code==409,result.text
        data=c.get('/api/v1/expressions/'+saved['id']+'/training').json()
        assert not next(u for u in data['units'] if u['kind']=='sentence')['cues']['question_en']
        start(c,data,stage=1)


def test_legacy_questions_and_completed_records_remain_intact(app):
    with TestClient(app) as c:
        saved,data=setup(app,c);attempt=start(c,data)
        evaluate(app,c,attempt,transcribe(app,c,attempt))
        before=c.get('/api/v1/expressions/'+saved['id']+'/training').json()
        # No provider call is needed to reuse valid legacy cues.
        app.state.text_provider=object()
        after=c.get('/api/v1/expressions/'+saved['id']+'/training').json()
        assert before==after
        assert after['attempts'][0]['id']==attempt['id'] and after['practice_summary']['chinese_count']==1


def test_optional_word_references_are_prepared_separately_and_bad_ones_do_not_block_question(app):
    class References(QuestionProvider):
        def complete(self,*args):
            result=super().complete(*args)
            result['units'][0]['target_usages']=[{'word':'take ownership','sentence_index':0,'quote':'took ownership'},{'word':'take ownership','sentence_index':20,'quote':'not in reference'},{'broken':True}]
            return result
    app.state.text_provider=References()
    with TestClient(app) as c:
        saved,_=save(c)
        assert prepare(c,saved).status_code==200
        data=c.get('/api/v1/expressions/'+saved['id']+'/training').json()
        assert all(u['targets']==['take ownership'] for u in data['units'] if u['kind']=='sentence')
        start(c,data,stage=1,focus='word');start(c,data,stage=4,focus='word')


def test_preparation_requires_ownership_and_never_serves_another_accounts_cache(app):
    from test_accounts import client,register
    app.state.settings.auth_enabled=True;app.state.settings.app_allowed_origins='https://testserver'
    a,b=client(app),client(app);register(app,a,'admin',True);register(app,b,'learner')
    provider=QuestionProvider();app.state.text_provider=provider
    saved,_=save(a)
    assert prepare(a,saved).status_code==200
    assert prepare(b,saved).status_code==404
    assert provider.calls==1


def test_new_material_completes_both_methods_and_keeps_history_after_edit(app):
    from pydantic import SecretStr
    from test_training import Judge
    class References(QuestionProvider):
        def complete(self,*args):
            result=super().complete(*args)
            result['units'][0]['target_usages']=[{'word':'take ownership','sentence_index':0,'quote':'took ownership'}]
            return result
    app.state.settings.stt_base_url='https://test.invalid/v1';app.state.settings.stt_model='test';app.state.settings.stt_api_key=SecretStr('test-only')
    with TestClient(app) as c:
        app.state.text_provider=ControlledProvider(material())
        generated=c.post('/api/v1/ai/generate',json=body('word')).json()['material']
        assert 'learning_support' not in generated
        saved=c.post('/api/v1/expressions',json={**generated,'source':'word','client_request_id':str(uuid4())}).json()
        data=c.get('/api/v1/expressions/'+saved['id']+'/training').json()
        chinese=start(c,data,stage=1);evaluate(app,c,chinese,transcribe(app,c,chinese),judge=Judge())
        app.state.text_provider=References();assert prepare(c,saved).status_code==200
        data=c.get('/api/v1/expressions/'+saved['id']+'/training').json()
        english=start(c,data,stage=4,focus='word');evaluate(app,c,english,transcribe(app,c,english),judge=Judge())
        before=c.get('/api/v1/expressions/'+saved['id']+'/training').json()
        assert before['practice_summary']['chinese_count']==1 and before['practice_summary']['english_count']==1
        changed=deepcopy(generated);changed['sentences'][0]['en']='I checked the handover.'
        response=c.put('/api/v1/expressions/'+saved['id'],json={**changed,'source':'word','expected_revision':saved['revision']});assert response.status_code==200,response.text
        for attempt in (chinese,english):assert c.get('/api/v1/training/attempts/'+attempt['id']).status_code==200
        after=c.get('/api/v1/expressions/'+saved['id']+'/training').json()
        assert after['practice_summary']['chinese_count']==1 and after['practice_summary']['english_count']==1
        assert not next(u for u in after['units'] if u['kind']=='sentence')['cues']['question_en']


def test_preparation_only_fills_missing_questions_without_replacing_legacy_cached_units(app):
    from ownwords.models import TrainingUnit
    with TestClient(app) as c:
        fields=deepcopy(material()['material'])
        fields['sentences'].append({'en':'I checked the issues.','zh':'我检查了问题。'})
        fields['learning_support']['paragraphs']=[[0],[1]]
        saved=c.post('/api/v1/expressions',json={**fields,'client_request_id':str(uuid4())}).json()
        data=c.get('/api/v1/expressions/'+saved['id']+'/training').json()
        paragraphs=[u for u in data['units'] if u['kind']=='sentence']
        with app.state.session_factory() as db:
            unit=db.get(TrainingUnit,paragraphs[0]['id']);unit.cues={**unit.cues,'question_en':'Original saved question?'};db.commit()
        class OnlyMissing(QuestionProvider):
            def complete(self,prompt,context,schema):
                assert [u['unit_id'] for u in context['units']]==[paragraphs[1]['id']]
                return super().complete(prompt,context,schema)
        app.state.text_provider=OnlyMissing()
        result=prepare(c,saved);assert result.status_code==200,result.text
        assert result.json()['units'][0]['question_en']=='Original saved question?'
        assert len(result.json()['units'])==2
