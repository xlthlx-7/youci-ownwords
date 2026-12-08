from uuid import uuid4

from fastapi.testclient import TestClient
from pydantic import SecretStr
from test_ai import material
from test_training import Speech, transcribe

from ownwords.worker import process_next


def start_recorded_attempt(app, client, fields, spoken):
    settings = app.state.settings
    settings.stt_base_url = 'https://test.invalid/v1'
    settings.stt_model = 'test'
    settings.stt_api_key = SecretStr('test-only')
    assert not settings.text_configured and app.state.text_provider is None
    response = client.post('/api/v1/expressions', json={**fields, 'client_request_id': str(uuid4())})
    assert response.status_code == 201, response.text
    expression = response.json()
    practice_path = '/api/v1/expressions/' + expression['id'] + '/practice'
    practice = client.get(practice_path).json()
    response = client.post('/api/v1/practice/attempts', json={
        'unit_id': practice['units'][0]['id'], 'stage': 1, 'client_request_id': str(uuid4()),
    })
    assert response.status_code == 201, response.text
    attempt = response.json()
    transcript_id = transcribe(app, client, attempt, spoken)
    attempt_path = '/api/v1/practice/attempts/' + attempt['id'] + '/evaluate'
    return attempt, practice_path, attempt_path, transcript_id


def test_local_keyword_feedback_is_immediate_and_counts_only_one_attempt_after_recheck(app):
    fields = material()['material']
    fields['learning_support']['keywords_en'] = ['handover', 'unrelated']
    spoken = 'I can TAKE OWNERSHIP!'
    with TestClient(app) as client:
        attempt, practice_path, evaluate_path, transcript_id = start_recorded_attempt(app, client, fields, spoken)
        submission = {'client_request_id': str(uuid4()), 'answer': spoken,
                      'transcription_job_id': transcript_id, 'automatic': True}
        response = client.post(evaluate_path, json=submission)
        assert response.status_code == 200, response.text
        original_job = response.json()['job_id']
        assert client.get('/api/v1/jobs/' + original_job).json()['status'] == 'succeeded'
        assert not process_next(app.state.session_factory, app.state.settings, Speech())
        assert client.post(evaluate_path, json=submission).json() == response.json()
        assert client.post(evaluate_path, json={**submission, 'answer': 'This was edited.'}).status_code == 409

        attempt_path = '/api/v1/training/attempts/' + attempt['id']
        feedback = client.get(attempt_path).json()['feedback']
        assert feedback['keywords'] == [{'text': 'took ownership', 'spoken': True}, {'text': 'handover', 'spoken': False}]
        assert {'text': 'handover', 'spoken': False} in feedback['reference_words']
        assert client.get(practice_path).json()['units'][0]['practice_summary']['chinese_count'] == 1

        correction = {**submission, 'client_request_id': str(uuid4()), 'answer': 'I took ownership of the handover.',
                      'automatic': False, 'replace_job_id': original_job}
        checked = client.post(evaluate_path, json=correction)
        assert checked.status_code == 200, checked.text
        assert checked.json()['job_id'] != original_job
        assert client.get('/api/v1/jobs/' + checked.json()['job_id']).json()['status'] == 'succeeded'
        updated = client.get(attempt_path).json()
        assert updated['transcription_job_id'] == transcript_id
        assert updated['raw_transcript'] == spoken
        assert all(item['spoken'] for item in updated['feedback']['keywords'])
        assert client.get(practice_path).json()['units'][0]['practice_summary']['chinese_count'] == 1


def test_default_keyword_check_normalizes_contractions_and_only_matches_whole_words(app):
    fields = material()['material']
    del fields['learning_support']
    fields['words'] = []
    fields['sentences'] = [{'en': 'I can’t book the flight today.', 'zh': '我今天订不了这趟航班。'}]
    spoken = 'I CAN NOT bookmark the flight, today!'
    with TestClient(app) as client:
        attempt, _, evaluate_path, transcript_id = start_recorded_attempt(app, client, fields, spoken)
        submission = {'client_request_id': str(uuid4()), 'answer': spoken,
                      'transcription_job_id': transcript_id, 'automatic': True}
        response = client.post(evaluate_path, json=submission)
        assert response.status_code == 200, response.text
        feedback = client.get('/api/v1/training/attempts/' + attempt['id']).json()['feedback']
        assert feedback['keywords'] == [
            {'text': 'can’t', 'spoken': True}, {'text': 'book', 'spoken': False},
            {'text': 'flight', 'spoken': True}, {'text': 'today', 'spoken': True},
        ]
        assert {'text': 'can’t', 'spoken': True} in feedback['reference_words']
        assert {'text': 'book', 'spoken': False} in feedback['reference_words']
