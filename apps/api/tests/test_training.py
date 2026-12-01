from copy import deepcopy
from uuid import uuid4
from pydantic import SecretStr
from fastapi.testclient import TestClient
from ownwords.worker import process_next
from ownwords.providers.transcription import TranscriptionResult
from test_ai import material


class Speech:
    def __init__(self,text='I took ownership of the handover.'): self.text=text
    def transcribe(self,path,mime): return TranscriptionResult(self.text)


class Judge:
    def __init__(self,content='complete',target='used'): self.content,self.target=content,target
    def complete(self,system,context,schema):
        assert '不评价发音' in system
        status=self.target if context['target'] else 'not_applicable'
        weak=self.content=='incomplete' or status=='missing'
        return {'content':self.content,'summary_zh':'内容已表达' if self.content=='complete' else '请核对内容',
            'points':[{'point_zh':'本人承担交接','status':'covered' if self.content=='complete' else 'uncertain' if self.content=='uncertain' else 'missing','evidence':context['answer'] if self.content=='complete' else ''}],
            'target':{'status':status,'quote':'took ownership' if status=='used' else '','explanation_zh':'目标词与内容分别检查'},
            'recognition_note_zh':'基于核对文字，不评价发音',
            'weak_spots':[{'sentence_index':0,'quote':'took ownership','reason_zh':'练习目标词'}] if weak else []}


def setup(app,client):
    app.state.settings.stt_base_url='https://test.invalid/v1'
    app.state.settings.stt_model='test'
    app.state.settings.stt_api_key=SecretStr('test-only')
    app.state.text_provider=Judge()
    saved=client.post('/api/v1/expressions',json={**material()['material'],'source':'word','original_text':'本人主动承担交接。','client_request_id':str(uuid4())})
    assert saved.status_code==201,saved.text
    expression=saved.json()
    training=client.get('/api/v1/expressions/'+expression['id']+'/training').json()
    return expression,training


def start(client,data,stage=1,focus='scene'):
    unit=next(u for u in data['units'] if u['kind']==('sentence' if stage==1 else 'paragraph'))
    response=client.post('/api/v1/training/attempts',json={'client_request_id':str(uuid4()),'unit_id':unit['id'],'stage':stage,'focus':focus,'target':'take ownership' if focus=='word' else ''})
    assert response.status_code==201,response.text
    return response.json()


def transcribe(app,client,attempt,text='I took ownership of the handover.'):
    upload_key=str(uuid4())
    files={'audio':('a.webm',b'\x1aE\xdf\xa3'+b'\0'*100)}
    form={'attempt_id':attempt['id'],'upload_key':upload_key}
    response=client.post('/api/v1/transcriptions',data=form,files=files)
    assert response.status_code==202,response.text
    assert client.post('/api/v1/transcriptions',data=form,files=files).json()['job_id']==response.json()['job_id']
    assert process_next(app.state.session_factory,app.state.settings,Speech(text))
    return response.json()['job_id']


def evaluate(app,client,attempt,transcription,answer='I took ownership of the handover.',judge=None):
    payload={'client_request_id':str(uuid4()),'answer':answer,'transcription_job_id':transcription}
    response=client.post('/api/v1/training/attempts/'+attempt['id']+'/evaluate',json=payload)
    assert response.status_code==202,response.text
    assert client.post('/api/v1/training/attempts/'+attempt['id']+'/evaluate',json=payload).json()['job_id']==response.json()['job_id']
    assert client.post('/api/v1/training/attempts/'+attempt['id']+'/hint').status_code==409
    assert process_next(app.state.session_factory,app.state.settings,Speech(),judge or Judge())
    return client.get('/api/v1/training/attempts/'+attempt['id']).json()


def test_independent_assisted_new_round_and_stage_scope(app):
    with TestClient(app) as client:
        expression,data=setup(app,client)
        assisted=start(client,data)
        assert client.post('/api/v1/training/attempts/'+assisted['id']+'/hint').json()['hints_used']==1
        result=evaluate(app,client,assisted,transcribe(app,client,assisted))
        assert result['mastery']=='assisted'
        independent=start(client,data)
        result=evaluate(app,client,independent,transcribe(app,client,independent))
        assert result['mastery']=='independent'
        state=client.get('/api/v1/expressions/'+expression['id']+'/training').json()
        assert len(state['progress'])==1 and state['progress'][0]['stage']==1
        assert all(p['mastery']!='delayed' for p in state['progress'])
        summary=client.get('/api/v1/expressions/'+expression['id']).json()['training_summary']
        assert summary[0]['independent']==1
        assert independent['id'] in [a['id'] for a in state['attempts']]


def test_word_missing_is_separate_from_semantics_and_drills_do_not_pass(app):
    with TestClient(app) as client:
        _,data=setup(app,client)
        attempt=start(client,data,focus='word')
        answer='I handled the handover.'
        result=evaluate(app,client,attempt,transcribe(app,client,attempt,answer),answer,Judge(target='missing'))
        assert result['feedback']['content']=='complete' and result['mastery']=='needs_practice'
        response=client.post('/api/v1/training/attempts/'+attempt['id']+'/drills/0',json={'answer':'took ownership'})
        assert response.json()['recalled'] is True
        assert client.get('/api/v1/training/attempts/'+attempt['id']).json()['mastery']=='needs_practice'
        scenario=start(client,data,stage=4)
        result=evaluate(app,client,scenario,transcribe(app,client,scenario,answer),answer)
        assert result['mastery']=='independent'


def test_uncertain_does_not_change_progress_and_can_recheck_same_audio(app):
    with TestClient(app) as client:
        expression,data=setup(app,client)
        attempt=start(client,data)
        speech=transcribe(app,client,attempt)
        result=evaluate(app,client,attempt,speech,judge=Judge(content='uncertain'))
        assert result['mastery'] is None and result['status']=='uncertain'
        assert client.get('/api/v1/expressions/'+expression['id']+'/training').json()['progress']==[]
        result=evaluate(app,client,attempt,speech)
        assert result['mastery']=='independent'


def test_requires_own_successful_transcription_and_nonempty_answer(app):
    with TestClient(app) as client:
        _,data=setup(app,client)
        first,second=start(client,data),start(client,data)
        speech=transcribe(app,client,first)
        payload={'client_request_id':str(uuid4()),'answer':'I spoke.','transcription_job_id':speech}
        assert client.post('/api/v1/training/attempts/'+second['id']+'/evaluate',json=payload).status_code==422
        payload['answer']=' '
        assert client.post('/api/v1/training/attempts/'+first['id']+'/evaluate',json=payload).status_code==422
        wrong=deepcopy(payload);wrong.update(answer='anything',transcription_job_id='missing')
        assert client.post('/api/v1/training/attempts/'+first['id']+'/evaluate',json=wrong).status_code==422


def test_tag_edits_keep_progress_but_body_edits_keep_only_unchanged_sentence_ids(app):
    with TestClient(app) as client:
        expression,data=setup(app,client)
        attempt=start(client,data)
        evaluate(app,client,attempt,transcribe(app,client,attempt))
        fields={**material()['material'],'source':'word','original_text':'原文','expected_revision':expression['revision']}
        fields['scenes']=['工作会议']
        updated=client.put('/api/v1/expressions/'+expression['id'],json=fields).json()
        state=client.get('/api/v1/expressions/'+expression['id']+'/training').json()
        assert state['progress'][0]['mastery']=='independent'
        fields.update(expected_revision=updated['revision'],learning_support=None,sentences=[*fields['sentences'],{'en':'I organized the issues.','zh':'我整理了问题。'}])
        updated=client.put('/api/v1/expressions/'+expression['id'],json=fields).json()
        assert updated['sentences'][0]['id']==expression['sentences'][0]['id']
        state=client.get('/api/v1/expressions/'+expression['id']+'/training').json()
        assert state['progress'][0]['mastery']=='independent'
        fields.update(expected_revision=updated['revision'],sentences=[{'en':'I checked the handover.','zh':'我检查了交接。'},fields['sentences'][1]])
        assert client.put('/api/v1/expressions/'+expression['id'],json=fields).status_code==200
        state=client.get('/api/v1/expressions/'+expression['id']+'/training').json()
        assert state['progress']==[]
        assert client.post('/api/v1/training/attempts/'+attempt['id']+'/hint').status_code==409
        assert client.get('/api/v1/training/attempts/'+attempt['id']).status_code==200


def test_invalid_evaluation_evidence_is_failed_without_progress(app):
    class Invalid(Judge):
        def complete(self,*args):
            result=super().complete(*args)
            result['points'][0]['evidence']='this was never said'
            return result
    with TestClient(app) as client:
        expression,data=setup(app,client)
        attempt=start(client,data)
        result=evaluate(app,client,attempt,transcribe(app,client,attempt),judge=Invalid())
        assert result['status']=='failed' and result['mastery'] is None
        assert client.get('/api/v1/expressions/'+expression['id']+'/training').json()['progress']==[]


def test_cues_preparation_for_manual_material_is_persistent(app):
    class Cues:
        def complete(self,system,context,schema):
            return {'units':[{'unit_id':u['unit_id'],'outline_zh':['主动承担交接'],'keywords_en':['handover'],'question_en':'What did you do?'} for u in context['units']]}
    with TestClient(app) as client:
        app.state.text_provider=Cues()
        saved=client.post('/api/v1/expressions',json={**material()['material'],'learning_support':None,'source':'custom','client_request_id':str(uuid4())}).json()
        data=client.get('/api/v1/expressions/'+saved['id']+'/training').json()
        unit=next(u for u in data['units'] if u['kind']=='paragraph')
        assert unit['cues_ready'] is False
        payload={'client_request_id':str(uuid4())}
        path='/api/v1/expressions/'+saved['id']+'/training/prepare'
        assert client.post(path,json=payload).status_code==200
        assert client.post(path,json=payload).status_code==200
        data=client.get('/api/v1/expressions/'+saved['id']+'/training').json()
        assert next(u for u in data['units'] if u['kind']=='paragraph')['cues_ready'] is True


def test_drill_hints_are_recorded_and_cannot_award_independence(app):
    with TestClient(app) as client:
        _,data=setup(app,client)
        attempt=start(client,data,focus='word')
        answer='I handled the handover.'
        evaluate(app,client,attempt,transcribe(app,client,attempt,answer),answer,Judge(target='missing'))
        path='/api/v1/training/attempts/'+attempt['id']+'/drills/0'
        assert client.post(path+'/hint').json()['hints']==1
        assert client.post(path,json={'answer':'took ownership'}).json()['recalled']
        stored=client.get('/api/v1/training/attempts/'+attempt['id']).json()
        assert stored['drills']['0']['hints']==1 and stored['mastery']=='needs_practice'


def test_failed_transcription_can_retry_without_reupload_and_is_idempotent(app):
    class BrokenSpeech:
        def transcribe(self,*args): raise RuntimeError('private service detail')
    with TestClient(app) as client:
        _,data=setup(app,client)
        attempt=start(client,data)
        uploaded=client.post('/api/v1/transcriptions',data={'attempt_id':attempt['id'],'upload_key':str(uuid4())},files={'audio':('test.webm',b'\x1aE\xdf\xa3'+b'\0'*100)}).json()
        process_next(app.state.session_factory,app.state.settings,BrokenSpeech())
        assert client.get('/api/v1/jobs/'+uploaded['job_id']).json()['status']=='failed'
        payload={'client_request_id':str(uuid4())}
        retry=client.post('/api/v1/training/attempts/'+attempt['id']+'/retry-transcription',json=payload)
        assert retry.status_code==202
        assert client.post('/api/v1/training/attempts/'+attempt['id']+'/retry-transcription',json=payload).json()==retry.json()
        assert process_next(app.state.session_factory,app.state.settings,Speech())
        assert client.get('/api/v1/training/attempts/'+attempt['id']).json()['status']=='awaiting_review'


def test_all_paragraph_stages_are_recorded_separately(app):
    with TestClient(app) as client:
        expression,data=setup(app,client)
        for stage in [2,3,4]:
            attempt=start(client,data,stage=stage)
            assert evaluate(app,client,attempt,transcribe(app,client,attempt))['mastery']=='independent'
        state=client.get('/api/v1/expressions/'+expression['id']+'/training').json()
        assert {p['stage'] for p in state['progress']}=={2,3,4}


def test_word_progress_denominator_only_counts_applicable_units(app):
    with TestClient(app) as client:
        _,data=setup(app,client)
        attempt=start(client,data,focus='word')
        evaluate(app,client,attempt,transcribe(app,client,attempt))
        unit=next(u for u in data['units'] if u['kind']=='sentence')
        expression=client.get('/api/v1/expressions/'+data['expression_id']).json()
        fields={**material()['material'],'source':'word','expected_revision':expression['revision'],'sentences':[{'en':'The project was changing.','zh':'项目在变化。'},*material()['material']['sentences']]}
        fields['learning_support']['paragraphs']=[[0,1]]
        for item in fields['learning_support']['chunks']+fields['learning_support']['target_usages']: item['sentence_index']=1
        assert client.put('/api/v1/expressions/'+data['expression_id'],json=fields).status_code==200
        updated=client.get('/api/v1/expressions/'+data['expression_id']).json()
        summary=updated['training_summary'][0]
        assert summary['independent']==1 and summary['total']==1
        assert client.get('/api/v1/expressions/'+data['expression_id']+'/training').json()['units'][1]['id']==unit['id']


def test_manual_material_can_extract_validated_word_variants_for_training(app):
    class Cues:
        def complete(self,system,context,schema):
            return {'units':[{'unit_id':u['unit_id'],'outline_zh':['主动承担交接'],'keywords_en':['handover'],'question_en':'What did you do?','target_usages':[{'word':'take ownership','sentence_index':0,'quote':'took ownership'}]} for u in context['units']]}
    with TestClient(app) as client:
        app.state.text_provider=Cues()
        saved=client.post('/api/v1/expressions',json={**material()['material'],'learning_support':None,'source':'custom','client_request_id':str(uuid4())}).json()
        assert client.post('/api/v1/expressions/'+saved['id']+'/training/prepare',json={'client_request_id':str(uuid4())}).status_code==200
        data=client.get('/api/v1/expressions/'+saved['id']+'/training').json()
        assert next(u for u in data['units'] if u['kind']=='sentence')['targets']==['take ownership']
        assert start(client,data,focus='word')['target']=='take ownership'
