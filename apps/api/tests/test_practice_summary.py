from datetime import timedelta
from uuid import uuid4
from fastapi.testclient import TestClient
from ownwords.models import PracticeRecord
from test_training import setup,start,transcribe,evaluate,Judge,Speech
from ownwords.worker import process_next


def test_counts_levels_and_no_downgrade_on_one_failed_or_uncertain_attempt(app):
    with TestClient(app) as c:
        expression,data=setup(app,c)
        path='/api/v1/expressions/'+expression['id']
        def summary():return c.get(path).json()['practice_summary']
        assert summary()=={'level':1,'chinese_count':0,'english_count':0}
        a=start(c,data,1,'word');evaluate(app,c,a,transcribe(app,c,a))
        assert summary()=={'level':1,'chinese_count':1,'english_count':0}
        a=start(c,data,1,'word');evaluate(app,c,a,transcribe(app,c,a))
        assert summary()['level']==2
        a=start(c,data,4,'word');evaluate(app,c,a,transcribe(app,c,a))
        with app.state.session_factory() as db:
            record=db.get(PracticeRecord,a['id']);record.completed_at-=timedelta(days=1);db.commit()
        a=start(c,data,4,'word');evaluate(app,c,a,transcribe(app,c,a))
        assert summary()=={'level':3,'chinese_count':2,'english_count':2}
        a=start(c,data,1,'word');evaluate(app,c,a,transcribe(app,c,a),judge=Judge(content='incomplete'))
        assert summary()=={'level':3,'chinese_count':3,'english_count':2}
        a=start(c,data,4,'word');evaluate(app,c,a,transcribe(app,c,a),judge=Judge(content='uncertain'))
        assert summary()=={'level':3,'chinese_count':3,'english_count':2}
        a=start(c,data,2,'word');evaluate(app,c,a,transcribe(app,c,a))
        assert summary()['chinese_count']==3 and summary()['english_count']==2


def test_auto_evaluation_truthful_context_and_same_attempt_correction_counts_once(app):
    class AutoJudge(Judge):
        def complete(self,system,context,schema):
            assert context['user_confirmed_transcript'] is False
            return super().complete(system,context,schema)
    with TestClient(app) as c:
        expression,data=setup(app,c);a=start(c,data,1,'word');speech=transcribe(app,c,a)
        path='/api/v1/training/attempts/'+a['id']+'/evaluate'
        payload={'client_request_id':str(uuid4()),'answer':'I took ownership of the handover.','transcription_job_id':speech,'automatic':True}
        first=c.post(path,json=payload);assert first.status_code==202
        assert c.post(path,json=payload).json()==first.json()
        assert process_next(app.state.session_factory,app.state.settings,Speech(),AutoJudge())
        summary=lambda:c.get('/api/v1/expressions/'+expression['id']).json()['practice_summary']
        assert summary()['chinese_count']==1
        updated={**payload,'client_request_id':str(uuid4()),'automatic':False,'replace_job_id':first.json()['job_id'],'answer':'I took ownership of the handover. I organized the issues.'}
        assert c.post(path,json=updated).status_code==202
        assert process_next(app.state.session_factory,app.state.settings,Speech(),Judge())
        assert summary()['chinese_count']==1
        with app.state.session_factory() as db:assert db.get(PracticeRecord,a['id']).eligible is False


def test_hints_and_corrected_text_cannot_promote_level(app):
    with TestClient(app) as c:
        expression,data=setup(app,c)
        for _ in range(3):
            a=start(c,data,1,'word');c.post('/api/v1/training/attempts/'+a['id']+'/hint');evaluate(app,c,a,transcribe(app,c,a))
        summary=c.get('/api/v1/expressions/'+expression['id']).json()['practice_summary']
        assert summary=={'level':1,'chinese_count':3,'english_count':0}
