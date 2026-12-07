import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from ownwords.accounts import IOS_ORIGIN, digest, ios_session_hash, issue_invite
from ownwords.main import create_app
from ownwords.models import LoginSession
from test_accounts import PASSWORD, client, register
from test_foundation import payload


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
