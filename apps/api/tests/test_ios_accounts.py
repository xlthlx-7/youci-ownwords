import json
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from ownwords.accounts import IOS_ORIGIN, digest, ios_session_hash, issue_invite
from ownwords.main import create_app
from ownwords.models import LoginSession, PracticeRecord
from ownwords.providers.transcription import ProviderError
from ownwords.worker import process_next
from test_accounts import PASSWORD, client, register
from test_ai import material
from test_foundation import payload
from test_training import Judge, Speech, evaluate, start


@pytest.fixture
def ios_server(app):
    settings = app.state.settings.model_copy(update={
        'auth_enabled': True,
        'ios_app_enabled': True,
        'app_allowed_origins': 'https://testserver',
        'stt_base_url': 'https://test.invalid',
        'stt_model': 'test',
        'stt_api_key': SecretStr('test'),
    })
    server = create_app(settings)
    yield server
    server.state.engine.dispose()


def ios_client(app, token=None):
    headers = {'Origin': IOS_ORIGIN}
    if token:
        headers['Authorization'] = f'Bearer {token}'
    return TestClient(app, base_url='https://testserver', headers=headers)


def test_app_login_reads_web_material_streams_and_loads_protected_audio(ios_server):
    web = client(ios_server)
    account = register(ios_server, web, 'admin', True)
    saved = web.post('/api/v1/expressions', json=payload()).json()
    app = ios_client(ios_server)
    login = app.post('/api/v1/auth/login', json={'username': 'admin', 'password': PASSWORD})
    assert login.status_code == 200
    assert login.json()['user'] == account
    assert login.headers['access-control-allow-origin'] == IOS_ORIGIN
    assert 'set-cookie' not in login.headers
    assert login.headers['cache-control'] == 'no-store'
    token = login.json()['session_token']
    with ios_server.state.session_factory() as db:
        assert db.get(LoginSession, ios_session_hash(token))
        assert db.get(LoginSession, digest(token)) is None

    app.headers['Authorization'] = f'Bearer {token}'
    assert app.get('/api/v1/expressions/' + saved['id']).json()['id'] == saved['id']
    bank = app.get('/api/v1/wordbanks').json()['items'][0]['id']
    word = app.get('/api/v1/wordbanks/' + bank).json()['words'][0]['text']

    class TestTextProvider:
        def stream_question(self, prompt, context):
            yield '你在什么时候用过这个词？'

    ios_server.state.text_provider = TestTextProvider()
    events = app.post('/api/v1/questions/stream', json={
        'bank_id': bank, 'target': word, 'client_request_id': 'ios-test-question',
    })
    assert events.headers['content-type'].startswith('text/event-stream')
    assert events.headers['access-control-allow-origin'] == IOS_ORIGIN
    assert '"type": "done"' in events.text

    audio = b'RIFF' + b'\x00' * 4 + b'WAVE' + b'\x00' * 40
    uploaded = app.post('/api/v1/transcriptions', files={'audio': ('practice.wav', audio, 'audio/wav')})
    assert uploaded.status_code == 202, uploaded.text
    audio_path = '/api/v1/audio/' + uploaded.json()['audio_id']
    playback = app.get(audio_path)
    assert playback.content == audio
    assert playback.headers['access-control-allow-origin'] == IOS_ORIGIN
    assert ios_client(ios_server).get(audio_path).status_code == 401


def test_app_cors_and_credential_channels_are_separate(ios_server):
    web = client(ios_server)
    register(ios_server, web, 'admin', True)
    app = ios_client(ios_server)
    preflight = {'Access-Control-Request-Method': 'POST', 'Access-Control-Request-Headers': 'authorization,content-type'}
    ok = app.options('/api/v1/transcriptions', headers=preflight)
    assert ok.status_code == 200 and ok.headers['access-control-allow-origin'] == IOS_ORIGIN
    assert 'access-control-allow-credentials' not in ok.headers
    rejected = app.options('/api/v1/transcriptions', headers={**preflight, 'Origin': 'https://other.test'})
    assert rejected.status_code == 400 and 'access-control-allow-origin' not in rejected.headers

    credentials = {'username': 'admin', 'password': PASSWORD}
    assert 'session_token' not in web.post('/api/v1/auth/login', json=credentials).json()
    cookie_name = '__Host-ownwords_account'
    app.cookies.set(cookie_name, web.cookies.get(cookie_name))
    assert app.get('/api/v1/expressions').status_code == 401
    assert app.get('/api/v1/expressions', headers={'Authorization': 'Bearer ' + web.cookies.get(cookie_name)}).status_code == 401
    assert app.post('/api/v1/auth/login', json=credentials, headers={'Origin': 'https://other.test'}).status_code == 403
    token = app.post('/api/v1/auth/login', json=credentials).json()['session_token']
    browser = TestClient(ios_server, base_url='https://testserver')
    browser.cookies.set(cookie_name, token)
    assert browser.get('/api/v1/expressions', headers={'Authorization': f'Bearer {token}'}).status_code == 401
    http = TestClient(ios_server, base_url='http://localhost', headers={'Origin': IOS_ORIGIN})
    assert http.post('/api/v1/auth/login', json=credentials).json()['detail']['code'] == 'HTTPS_REQUIRED'


def test_app_invite_password_rotation_logout_and_expiry(ios_server):
    admin = client(ios_server)
    register(ios_server, admin, 'admin', True)
    with ios_server.state.session_factory() as db:
        invite = issue_invite(db)['token']
    app = ios_client(ios_server)
    credentials = {'username': 'member', 'password': PASSWORD}
    result = app.post('/api/v1/auth/register', json={**credentials, 'invite': invite})
    old_token = result.json()['session_token']
    app.headers['Authorization'] = f'Bearer {old_token}'
    web = client(ios_server)
    assert web.post('/api/v1/auth/login', json=credentials).status_code == 200
    changed = app.post('/api/v1/auth/password', json={'old_password': PASSWORD, 'new_password': 'rotated-password'})
    assert changed.status_code == 200
    assert web.get('/api/v1/expressions').status_code == 401
    assert app.get('/api/v1/expressions').status_code == 401
    token = changed.json()['session_token']
    app.headers['Authorization'] = f'Bearer {token}'
    assert app.get('/api/v1/auth/me').json()['user']['username'] == 'member'

    logout = app.post('/api/v1/auth/logout')
    assert logout.json() == {'ok': True} and 'set-cookie' not in logout.headers
    assert app.get('/api/v1/auth/me').json()['user'] is None
    login = app.post('/api/v1/auth/login', json={**credentials, 'password': 'rotated-password'})
    token = login.json()['session_token']
    app.headers['Authorization'] = f'Bearer {token}'
    with ios_server.state.session_factory() as db:
        session = db.get(LoginSession, ios_session_hash(token))
        session.expires_at = 0
        db.commit()
    assert app.get('/api/v1/expressions').status_code == 401


def test_ios_disabled_by_default_keeps_existing_browser_auth(app):
    app.state.settings.auth_enabled = True
    app.state.settings.app_allowed_origins = 'https://testserver'
    register(app, client(app), 'admin', True)
    response = ios_client(app).post('/api/v1/auth/login', json={'username': 'admin', 'password': PASSWORD})
    assert response.status_code == 403 and 'access-control-allow-origin' not in response.headers


def test_on_device_recording_bypasses_server_recognition_and_requires_confirmation(ios_server):
    web = client(ios_server)
    register(ios_server, web, 'admin', True)
    app = ios_client(ios_server)
    login = app.post('/api/v1/auth/login', json={'username': 'admin', 'password': PASSWORD})
    app.headers['Authorization'] = 'Bearer ' + login.json()['session_token']
    account_id = login.json()['user']['id']
    ios_server.state.settings.stt_base_url = ''
    ios_server.state.text_provider = Judge()

    system = app.get('/api/v1/system').json()['transcription']
    assert system['device_transcript_available'] and not system['configured']
    assert not web.get('/api/v1/system').json()['transcription']['device_transcript_available']
    saved = web.post('/api/v1/expressions', json={**material()['material'], 'source': 'word', 'client_request_id': str(uuid4())}).json()
    training = app.get('/api/v1/expressions/' + saved['id'] + '/training').json()
    attempt = start(app, training)
    transcript = 'I took ownership of the handover.'
    audio = b'RIFF' + b'\x00' * 4 + b'WAVE' + b'\x00' * 40
    recording = {'audio': ('take.wav', audio, 'audio/wav')}
    form = {'attempt_id': attempt['id'], 'upload_key': str(uuid4()), 'device_transcript': transcript,
            'device_transcript_source': 'ios_on_device'}
    assert web.post('/api/v1/transcriptions', data=form, files=recording).status_code == 403
    assert app.post('/api/v1/transcriptions', data={**form, 'attempt_id': ''}, files=recording).status_code == 422
    legacy_attempt = start(app, training, stage=4)
    legacy = app.post('/api/v1/transcriptions', data={**form, 'attempt_id': legacy_attempt['id']}, files=recording)
    assert legacy.status_code == 422 and legacy.json()['detail']['code'] == 'SENTENCE_REQUIRED'
    uploaded = app.post('/api/v1/transcriptions', data=form, files=recording)
    assert uploaded.status_code == 202, uploaded.text
    result = uploaded.json()
    assert result['status'] == 'succeeded'
    assert app.post('/api/v1/transcriptions', data=form, files=recording).json() == result
    assert app.post('/api/v1/transcriptions', data={**form, 'device_transcript': 'Changed.'}, files=recording).status_code == 409
    assert not process_next(ios_server.state.session_factory, ios_server.state.settings, Speech())
    audio_path = '/api/v1/audio/' + result['audio_id']
    assert web.get(audio_path).content == audio
    assert app.get('/api/v1/auth/me').json()['user']['id'] == account_id
    job = app.get('/api/v1/jobs/' + result['job_id']).json()
    assert job['text'] == transcript
    assert job['metadata'] == {'provider': 'ios_on_device', 'confirmation_required': True}
    attempt_path = '/api/v1/training/attempts/' + attempt['id']
    current = app.get(attempt_path).json()
    assert current['status'] == 'awaiting_review' and current['raw_transcript'] == transcript
    auto = app.post(attempt_path + '/evaluate', json={'client_request_id': str(uuid4()), 'answer': transcript,
                                                    'transcription_job_id': result['job_id'], 'automatic': True})
    assert auto.status_code == 422 and auto.json()['detail']['code'] == 'TRANSCRIPT_CONFIRMATION_REQUIRED'
    assert app.get(attempt_path).json()['status'] == 'awaiting_review'
    reviewed = evaluate(ios_server, app, attempt, result['job_id'], transcript)
    assert reviewed['mastery'] == 'independent'


def test_ios_audio_only_fallback_uses_existing_server_worker(ios_server):
    web = client(ios_server)
    register(ios_server, web, 'admin', True)
    app = ios_client(ios_server)
    token = app.post('/api/v1/auth/login', json={'username': 'admin', 'password': PASSWORD}).json()['session_token']
    app.headers['Authorization'] = 'Bearer ' + token
    saved = web.post('/api/v1/expressions', json=payload()).json()
    training = app.get('/api/v1/expressions/' + saved['id'] + '/training').json()
    attempt = start(app, training)
    audio = b'RIFF' + b'\x00' * 4 + b'WAVE' + b'\x00' * 40
    result = app.post('/api/v1/transcriptions', data={'attempt_id': attempt['id'], 'upload_key': str(uuid4())},
                      files={'audio': ('take.wav', audio, 'audio/wav')}).json()
    assert result['status'] == 'queued'
    assert process_next(ios_server.state.session_factory, ios_server.state.settings, Speech())
    job = app.get('/api/v1/jobs/' + result['job_id']).json()
    assert job['status'] == 'succeeded' and job['text']
    assert job['metadata'] is None


def test_ios_rechecks_local_recording_on_request_without_counting_a_second_attempt(ios_server):
    web = client(ios_server)
    register(ios_server, web, 'admin', True)
    app = ios_client(ios_server)
    token = app.post('/api/v1/auth/login', json={'username': 'admin', 'password': PASSWORD}).json()['session_token']
    app.headers['Authorization'] = 'Bearer ' + token
    saved = web.post('/api/v1/expressions', json=payload()).json()
    material_path = '/api/v1/expressions/' + saved['id'] + '/practice'
    attempt = start(app, app.get(material_path).json())
    attempt_path = '/api/v1/training/attempts/' + attempt['id']
    practice_path = '/api/v1/practice/attempts/' + attempt['id']
    audio = b'RIFF' + b'\x00' * 4 + b'WAVE' + b'\x00' * 40
    local_text = 'I handled the handover.'
    upload = app.post('/api/v1/transcriptions', data={
        'attempt_id': attempt['id'], 'upload_key': str(uuid4()), 'device_transcript': local_text,
        'device_transcript_source': 'ios_on_device', 'device_transcript_confidence': '0.9',
        'device_transcript_uncertain': 'false',
    }, files={'audio': ('take.wav', audio, 'audio/wav')})
    assert upload.status_code == 202, upload.text
    original = upload.json()
    assert original['status'] == 'succeeded'
    initial_check = {
        'client_request_id': str(uuid4()), 'answer': local_text, 'transcription_job_id': original['job_id'],
        'automatic': True,
    }
    local = app.post(practice_path + '/evaluate', json=initial_check)
    assert local.status_code == 200, local.text
    initial_feedback = app.get(attempt_path).json()['feedback']
    assert any(item['text'] == 'ownership' and not item['spoken'] for item in initial_feedback['reference_words'])
    assert not process_next(ios_server.state.session_factory, ios_server.state.settings, Speech())

    recheck_path = practice_path + '/server-transcription'
    recheck = {'client_request_id': str(uuid4()), 'transcription_job_id': original['job_id']}
    visitor = client(ios_server)
    register(ios_server, visitor, 'learner')
    assert visitor.post(recheck_path, json=recheck).status_code == 404
    queued = app.post(recheck_path, json=recheck)
    assert queued.status_code == 202, queued.text
    new_job_id = queued.json()['job_id']
    assert app.post(recheck_path, json=recheck).json() == queued.json()
    assert app.post(recheck_path, json={**recheck, 'transcription_job_id': new_job_id}).status_code == 409
    assert app.post(recheck_path, json={**recheck, 'client_request_id': str(uuid4())}).status_code == 409
    pending = app.get(attempt_path).json()
    assert pending['status'] == 'transcribing' and pending['evaluation_job_id'] is None
    assert pending['answer_text'] == local_text and pending['feedback'] == initial_feedback
    assert app.post(practice_path + '/evaluate', json={**initial_check, 'client_request_id': str(uuid4())}).status_code == 422

    class UnavailableSpeech:
        def transcribe(self, path, mime):
            raise ProviderError('PROVIDER_UNAVAILABLE', '转写服务暂不可用')

    class RecheckSpeech(Speech):
        def transcribe(self, path, mime):
            assert path.read_bytes() == audio and mime == 'audio/wav'
            return super().transcribe(path, mime)

    assert process_next(ios_server.state.session_factory, ios_server.state.settings, UnavailableSpeech())
    failed = app.get(attempt_path).json()
    assert failed['status'] == 'failed' and failed['feedback'] == initial_feedback
    retry = app.post(attempt_path + '/retry-transcription', json={'client_request_id': str(uuid4())})
    assert retry.status_code == 202, retry.text
    retry_id = retry.json()['job_id']
    assert process_next(ios_server.state.session_factory, ios_server.state.settings, RecheckSpeech())
    transcribed = app.get(attempt_path).json()
    assert transcribed['status'] == 'awaiting_review'
    assert transcribed['answer_text'] == '' and transcribed['feedback'] is None
    assert app.get('/api/v1/jobs/' + retry_id).json()['audio_id'] == original['audio_id']
    assert app.get('/api/v1/jobs/' + original['job_id']).json()['text'] == local_text
    assert app.get('/api/v1/jobs/' + local.json()['job_id']).json()['metadata'] == initial_feedback
    rescored = app.post(practice_path + '/evaluate', json={
        'client_request_id': str(uuid4()), 'answer': transcribed['raw_transcript'],
        'transcription_job_id': retry_id, 'automatic': True,
    })
    assert rescored.status_code == 200, rescored.text
    updated = app.get(attempt_path).json()
    assert updated['id'] == attempt['id'] and updated['mastery'] == 'independent'
    assert all(item['spoken'] for item in updated['feedback']['reference_words'])
    assert app.get(material_path).json()['units'][0]['practice_summary']['chinese_count'] == 1
    with ios_server.state.session_factory() as db:
        assert db.get(PracticeRecord, attempt['id']).eligible


@pytest.mark.parametrize(('quality', 'automatic_allowed'), [
    ({'device_transcript_confidence': '0.60', 'device_transcript_uncertain': 'false'}, True),
    ({'device_transcript_confidence': '0.599', 'device_transcript_uncertain': 'false'}, False),
    ({'device_transcript_confidence': '0.99', 'device_transcript_uncertain': 'true'}, False),
    ({'device_transcript_confidence': '0.99'}, False),
    ({'device_transcript_uncertain': 'false'}, False),
    ({'device_transcript_confidence': '0.60', 'device_transcript_uncertain': 'false',
      'device_transcript_uncertain_ranges': '[{"start":7,"length":9}]'}, True),
    ({'device_transcript_uncertain_ranges': '[{"start":7,"length":9}]'}, False),
])
def test_device_confidence_only_automates_reliable_raw_transcript(ios_server, quality, automatic_allowed):
    web = client(ios_server)
    register(ios_server, web, 'admin', True)
    app = ios_client(ios_server)
    token = app.post('/api/v1/auth/login', json={'username': 'admin', 'password': PASSWORD}).json()['session_token']
    app.headers['Authorization'] = 'Bearer ' + token
    ios_server.state.text_provider = Judge()
    saved = web.post('/api/v1/expressions', json=payload()).json()
    training = app.get('/api/v1/expressions/' + saved['id'] + '/training').json()
    attempt = start(app, training)
    audio = {'audio': ('take.wav', b'RIFF' + b'\x00' * 4 + b'WAVE' + b'\x00' * 40, 'audio/wav')}
    transcript = 'I took ownership of the handover.'
    form = {'attempt_id': attempt['id'], 'upload_key': str(uuid4()), 'device_transcript': transcript,
            'device_transcript_source': 'ios_on_device', **quality}
    upload = app.post('/api/v1/transcriptions', data=form, files=audio)
    assert upload.status_code == 202, upload.text
    job_id = upload.json()['job_id']
    job = app.get('/api/v1/jobs/' + job_id).json()
    assert job['metadata']['confirmation_required'] is (not automatic_allowed)
    if 'device_transcript_uncertain_ranges' in quality:
        assert job['metadata']['uncertain_ranges'] == [{'start': 7, 'length': 9}]
    assert app.post('/api/v1/transcriptions', data=form, files=audio).json() == upload.json()
    changed = app.post('/api/v1/transcriptions', data={**form, 'device_transcript_confidence': '0.1'}, files=audio)
    assert changed.status_code == 409 and changed.json()['detail']['code'] == 'UPLOAD_CONFLICT'
    response = app.post('/api/v1/transcriptions', data={**form, 'device_transcript_confidence': 'NaN'}, files=audio)
    assert response.status_code == 422

    path = '/api/v1/training/attempts/' + attempt['id'] + '/evaluate'
    answer = {'client_request_id': str(uuid4()), 'answer': transcript, 'transcription_job_id': job_id, 'automatic': True}
    if automatic_allowed:
        edited = app.post(path, json={**answer, 'answer': 'Edited answer.'})
        assert edited.status_code == 422 and edited.json()['detail']['code'] == 'TRANSCRIPT_CHANGED'
    result = app.post(path, json=answer)
    if automatic_allowed:
        assert result.status_code == 202, result.text

        class AutomaticJudge(Judge):
            def complete(self, system, context, schema):
                assert context['user_confirmed_transcript'] is False
                assert context['answer'] == transcript
                return super().complete(system, context, schema)

        assert process_next(ios_server.state.session_factory, ios_server.state.settings, Speech(), AutomaticJudge())
        assert app.get(path.rsplit('/', 1)[0]).json()['status'] == 'succeeded'
    else:
        assert result.status_code == 422 and result.json()['detail']['code'] == 'TRANSCRIPT_CONFIRMATION_REQUIRED'
        assert app.get(path.rsplit('/', 1)[0]).json()['status'] == 'awaiting_review'


def test_device_transcript_ranges_validate_trimmed_utf16_and_normalize_retries(ios_server):
    web = client(ios_server)
    register(ios_server, web, 'admin', True)
    app = ios_client(ios_server)
    token = app.post('/api/v1/auth/login', json={'username': 'admin', 'password': PASSWORD}).json()['session_token']
    app.headers['Authorization'] = 'Bearer ' + token
    saved = web.post('/api/v1/expressions', json=payload()).json()
    training = app.get('/api/v1/expressions/' + saved['id'] + '/training').json()
    attempt = start(app, training)
    audio = {'audio': ('take.wav', b'RIFF' + b'\x00' * 4 + b'WAVE' + b'\x00' * 40, 'audio/wav')}
    route = '/api/v1/transcriptions'
    transcript = 'I 🚀 like cats.'
    form = {'attempt_id': attempt['id'], 'upload_key': str(uuid4()), 'device_transcript': f'  {transcript}\n',
            'device_transcript_source': 'ios_on_device'}
    field = 'device_transcript_uncertain_ranges'

    invalid_ranges = (
        'private text [', 'null', '{"start":0,"length":1}', '[null]',
        '[{"start":-1,"length":1}]', '[{"start":0,"length":0}]',
        '[{"start":false,"length":1}]', '[{"start":5,"length":2.0}]',
        '[{"start":5,"length":2,"word":"private text"}]',
        '[{"start":3,"length":1}]', '[{"start":2,"length":1}]',
        '[{"start":14,"length":2}]',
        json.dumps([{'start': 0, 'length': 1}] * 513),
    )
    for ranges in invalid_ranges:
        error = app.post(route, data={**form, field: ranges}, files=audio)
        assert error.status_code == 422, error.text
        assert error.json()['detail']['code'] == 'INVALID_DEVICE_TRANSCRIPT_RANGES'
        assert 'private text' not in error.text and transcript not in error.text
    ranges_without_device = app.post(route, data={'attempt_id': attempt['id'], field: '[]'}, files=audio)
    assert ranges_without_device.status_code == 422
    assert ranges_without_device.json()['detail']['code'] == 'INVALID_DEVICE_TRANSCRIPT'

    uploaded = app.post(route, data={**form, field: json.dumps([
        {'start': 7, 'length': 2}, {'start': 2, 'length': 2}, {'start': 5, 'length': 3}, {'start': 5, 'length': 3},
    ])}, files=audio)
    assert uploaded.status_code == 202, uploaded.text
    job = app.get('/api/v1/jobs/' + uploaded.json()['job_id']).json()
    canonical = [{'start': 2, 'length': 2}, {'start': 5, 'length': 4}]
    assert job['text'] == transcript
    assert job['metadata']['uncertain_ranges'] == canonical
    repeated = app.post(route, data={**form, field: json.dumps(canonical)}, files=audio)
    assert repeated.json() == uploaded.json()
    changed = app.post(route, data={**form, field: '[]'}, files=audio)
    assert changed.status_code == 409 and changed.json()['detail']['code'] == 'UPLOAD_CONFLICT'

    without_ranges = {**form, 'upload_key': str(uuid4())}
    uploaded = app.post(route, data=without_ranges, files=audio)
    assert uploaded.status_code == 202, uploaded.text
    assert app.post(route, data={**without_ranges, field: '[]'}, files=audio).json() == uploaded.json()
