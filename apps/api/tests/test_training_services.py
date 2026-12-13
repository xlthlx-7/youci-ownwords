"""Practice services support HTTP-independent callers without weakening owner checks."""
from uuid import uuid4
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from ownwords.ownership import owner_context
from ownwords.training_context import PracticeContext
from ownwords.training_queries import get_attempt, get_unit, read_attempt
from ownwords.training_submissions import create_sentence_attempt, evaluate_sentence
from ownwords.training_schemas import AttemptCreate, AnswerCheck
from test_training import setup, transcribe


def test_practice_services_work_without_request_and_preserve_replay_and_counts(app):
    client=TestClient(app)
    _,data=setup(app,client)
    runtime=PracticeContext(app.state.session_factory,app.state.settings,app.state.text_provider)
    unit=next(u for u in data['units'] if u['kind']=='sentence')
    creation=AttemptCreate(client_request_id=str(uuid4()),unit_id=unit['id'],stage=1,focus='scene',target='')
    attempt=create_sentence_attempt(creation,runtime)
    assert create_sentence_attempt(creation,runtime)['id']==attempt['id']
    assert client.get('/api/v1/training/attempts/'+attempt['id']).json()==read_attempt(attempt['id'],runtime)
    job=transcribe(app,client,attempt)
    answer=AnswerCheck(client_request_id=str(uuid4()),answer='I took ownership of the handover.',transcription_job_id=job)
    result=evaluate_sentence(attempt['id'],answer,runtime)
    assert evaluate_sentence(attempt['id'],answer,runtime)==result
    saved=read_attempt(attempt['id'],runtime)
    assert saved['status']=='succeeded' and saved['feedback']['counts_toward_practice'] is True
    summary=client.get('/api/v1/expressions/'+data['expression_id']+'/practice').json()['practice_summary']
    assert summary['chinese_count']==1


def test_query_permissions_hold_for_direct_service_callers(app):
    client=TestClient(app)
    _,data=setup(app,client)
    runtime=PracticeContext(app.state.session_factory,app.state.settings,app.state.text_provider)
    unit=next(u for u in data['units'] if u['kind']=='sentence')
    attempt=create_sentence_attempt(AttemptCreate(client_request_id=str(uuid4()),unit_id=unit['id'],stage=1),runtime)
    with owner_context('other-user'),app.state.session_factory() as db:
        for query,identifier in [(get_unit,unit['id']),(get_attempt,attempt['id'])]:
            with pytest.raises(HTTPException) as error:query(db,identifier)
            assert error.value.status_code==404
