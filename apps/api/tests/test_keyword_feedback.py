from uuid import uuid4

from fastapi.testclient import TestClient
from pydantic import SecretStr
from test_ai import material
from test_practice_preparation import QuestionProvider, prepare
from test_training import Speech, transcribe

from ownwords.worker import process_next


def save_practice_material(app, client, fields, *, prepare_questions=False):
    settings = app.state.settings
    settings.stt_base_url = 'https://test.invalid/v1'
    settings.stt_model = 'test'
    settings.stt_api_key = SecretStr('test-only')
    assert not settings.text_configured and app.state.text_provider is None
    response = client.post('/api/v1/expressions', json={**fields, 'client_request_id': str(uuid4())})
    assert response.status_code == 201, response.text
    expression = response.json()
    if prepare_questions:
        app.state.text_provider = QuestionProvider()
        try:
            assert prepare(client, expression).status_code == 200
        finally:
            app.state.text_provider = None
    return '/api/v1/expressions/' + expression['id'] + '/practice'


def record_sentence(app, client, practice_path, spoken, *, stage=1):
    practice = client.get(practice_path).json()
    response = client.post('/api/v1/practice/attempts', json={
        'unit_id': practice['units'][0]['id'], 'stage': stage, 'client_request_id': str(uuid4()),
    })
    assert response.status_code == 201, response.text
    attempt = response.json()
    transcript_id = transcribe(app, client, attempt, spoken)
    attempt_path = '/api/v1/practice/attempts/' + attempt['id'] + '/evaluate'
    return attempt, attempt_path, transcript_id


def start_recorded_attempt(app, client, fields, spoken):
    practice_path = save_practice_material(app, client, fields)
    attempt, attempt_path, transcript_id = record_sentence(app, client, practice_path, spoken)
    return attempt, practice_path, attempt_path, transcript_id


def test_local_keyword_feedback_is_immediate_but_typing_missing_keywords_does_not_count(app):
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
        assert feedback['counts_toward_practice'] is False
        assert client.get(practice_path).json()['units'][0]['practice_summary']['chinese_count'] == 0

        correction = {**submission, 'client_request_id': str(uuid4()), 'answer': 'I took ownership of the handover.',
                      'automatic': False, 'replace_job_id': original_job}
        checked = client.post(evaluate_path, json=correction)
        assert checked.status_code == 200, checked.text
        assert checked.json()['job_id'] != original_job
        assert client.get('/api/v1/jobs/' + checked.json()['job_id']).json()['status'] == 'succeeded'
        updated = client.get(attempt_path).json()
        assert updated['transcription_job_id'] == transcript_id
        assert updated['raw_transcript'] == spoken
        assert all(item['spoken'] for item in updated['feedback']['reference_words'])
        assert updated['feedback']['counts_toward_practice'] is False
        assert client.get(practice_path).json()['units'][0]['practice_summary']['chinese_count'] == 0

        spoken_with_alias = 'I can take ownership of the handover.'
        _, evaluate_path, transcript_id = record_sentence(app, client, practice_path, spoken_with_alias)
        response = client.post(evaluate_path, json={
            'client_request_id': str(uuid4()), 'answer': spoken_with_alias, 'transcription_job_id': transcript_id,
        })
        assert response.status_code == 200, response.text
        assert client.get(practice_path).json()['units'][0]['practice_summary']['chinese_count'] == 1


def test_both_sentence_modes_require_keywords_and_track_revisions_once(app):
    original = 'I check the list and check the file.'
    fields = material()['material']
    fields['words'] = []
    fields['sentences'] = [{'en': original, 'zh': '我检查清单，也检查文件。'}]
    fields['learning_support'] |= {
        'keywords_en': ['list', 'check the file'],
        'question_en': 'What did you check?',
        'chunks': [{'sentence_index': 0, 'text': 'check the file', 'meaning_zh': '检查文件'}],
        'target_usages': [],
    }
    with TestClient(app) as client:
        practice_path = save_practice_material(app, client, fields, prepare_questions=True)

        def counts():
            summary = client.get(practice_path).json()['units'][0]['practice_summary']
            return summary['chinese_count'], summary['english_count']

        def confirm(path, attempt, transcript_id, answer, **replacement):
            submission = {'client_request_id': str(uuid4()), 'answer': answer,
                          'transcription_job_id': transcript_id, **replacement}
            response = client.post(path, json=submission)
            assert response.status_code == 200, response.text
            assert client.post(path, json=submission).json() == response.json()
            feedback = client.get('/api/v1/training/attempts/' + attempt['id']).json()['feedback']
            return response.json()['job_id'], feedback

        for stage, spoken, missing in (
            (1, 'I check the notes and check the file.', 'list'),
            (4, 'I check the list and read the file.', 'check the file'),
        ):
            attempt, path, transcript_id = record_sentence(app, client, practice_path, spoken, stage=stage)
            _, feedback = confirm(path, attempt, transcript_id, spoken)
            assert [word['text'] for word in feedback['keywords'] if not word['spoken']] == [missing]
            assert feedback['counts_toward_practice'] is False
            assert counts() == (0, 0)

        spoken = 'I check list and check the file.'
        attempt, path, transcript_id = record_sentence(app, client, practice_path, spoken)
        job_id, feedback = confirm(path, attempt, transcript_id, spoken)
        assert [word['text'] for word in feedback['reference_words'] if not word['spoken']] == ['the']
        assert feedback['counts_toward_practice'] is True
        assert counts() == (1, 0)

        job_id, feedback = confirm(path, attempt, transcript_id, 'I check list and check the notes.', replace_job_id=job_id)
        assert feedback['counts_toward_practice'] is False
        assert counts() == (0, 0)
        _, feedback = confirm(path, attempt, transcript_id, original, replace_job_id=job_id)
        assert feedback['counts_toward_practice'] is True
        assert counts() == (1, 0)

        spoken = 'List, and CHECK the file!'
        attempt, path, transcript_id = record_sentence(app, client, practice_path, spoken, stage=4)
        _, feedback = confirm(path, attempt, transcript_id, spoken)
        assert feedback['counts_toward_practice'] is True
        assert counts() == (1, 1)


def test_default_keyword_check_normalizes_contractions_and_only_matches_whole_words(app):
    fields = material()['material']
    del fields['learning_support']
    fields['words'] = []
    fields['sentences'] = [{'en': 'I can’t book the flight today.', 'zh': '我今天订不了这趟航班。'}]
    spoken = 'I CAN NOT bookmark the flight, today!'
    with TestClient(app) as client:
        attempt, practice_path, evaluate_path, transcript_id = start_recorded_attempt(app, client, fields, spoken)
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
        assert feedback['counts_toward_practice'] is False
        assert client.get(practice_path).json()['units'][0]['practice_summary']['chinese_count'] == 0

        spoken = 'I CAN NOT book flight, today!'
        _, evaluate_path, transcript_id = record_sentence(app, client, practice_path, spoken)
        response = client.post(evaluate_path, json={
            'client_request_id': str(uuid4()), 'answer': spoken, 'transcription_job_id': transcript_id,
        })
        assert response.status_code == 200, response.text
        assert client.get(practice_path).json()['units'][0]['practice_summary']['chinese_count'] == 1


def test_imported_highlights_are_selected_over_fallback_words(app):
    fields = material()['material']
    fields['source'] = 'custom'
    fields['learning_support'] = None
    fields['words'] = ['ownership', 'feedback']
    fields['sentences'] = [
        {'en': 'I took ownership of the handover.', 'zh': '我主动承担了交接工作。'},
        {'en': 'I collected feedback from the team.', 'zh': '我收集了团队的反馈。'},
    ]
    spoken = 'I took ownership.'
    with TestClient(app) as client:
        attempt, practice_path, evaluate_path, transcript_id = start_recorded_attempt(app, client, fields, spoken)
        response = client.post(evaluate_path, json={
            'client_request_id': str(uuid4()), 'answer': spoken, 'transcription_job_id': transcript_id,
        })
        assert response.status_code == 200, response.text
        feedback = client.get('/api/v1/training/attempts/' + attempt['id']).json()['feedback']
        assert feedback['keywords'] == [{'text': 'ownership', 'spoken': True}]
        assert {'text': 'handover', 'spoken': False} in feedback['reference_words']
        assert feedback['counts_toward_practice'] is True
        assert client.get(practice_path).json()['units'][0]['practice_summary']['chinese_count'] == 1
