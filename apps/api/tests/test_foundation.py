import sqlite3
from uuid import uuid4
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from ownwords.config import ROOT
from ownwords.main import create_app
from ownwords.backup import backup
from ownwords.worker import process_next
from ownwords.providers.transcription import TranscriptionResult




def payload(**updates):
    return dict(title='项目交接', source='custom', task='介绍主动承担责任的经历', original_text='交接不清楚，我主动整理问题。',
                scenes=['求职面试', '工作会议'], words=['take ownership', 'TAKE OWNERSHIP'],
                sentences=[{'en': 'I took ownership of the handover.', 'zh': '我主动承担了交接工作。'}],
                client_request_id=str(uuid4()), **updates)


def test_shared_material_persistence_and_backup(app):
    with TestClient(app) as client:
        data = payload()
        response = client.post('/api/v1/expressions', json=data)
        assert response.status_code == 201, response.text
        item = response.json()
        assert client.post('/api/v1/expressions', json=data).json()['id'] == item['id']
        assert client.post('/api/v1/expressions', json={**data, 'title': 'changed'}).status_code == 409
        assert client.get('/api/v1/library/stats').json() == {'expressions': 1, 'scenes': 2, 'words': 1}
        scenes = client.get('/api/v1/scenes').json()['items']
        assert len(scenes) == 2
        for scene in scenes:
            assert client.get('/api/v1/expressions', params={'scene_id': scene['id']}).json()['items'][0]['id'] == item['id']
        assert len(client.get('/api/v1/words').json()['items']) == 1
        assert client.get('/api/v1/expressions', params={'q': 'ownership'}).json()['total'] == 1
        assert client.get('/api/v1/expressions', params={'q': '%'}).json()['total'] == 0
        assert client.get('/api/v1/expressions/missing').status_code == 404
        with TestClient(create_app(app.state.settings)) as reopened:
            assert reopened.get('/api/v1/expressions/' + item['id']).json()['title'] == '项目交接'
        location = backup(app.state.settings)
        with sqlite3.connect(location / 'ownwords.sqlite3') as db:
            assert db.execute('SELECT count(*) FROM expressions').fetchone()[0] == 1
            assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'


def test_revision_guard_and_input_validation(app):
    with TestClient(app) as client:
        data = payload()
        item = client.post('/api/v1/expressions', json=data).json()
        update = {k: v for k, v in data.items() if k != 'client_request_id'}
        update.update(expected_revision=item['revision'], scenes=['留学交流'])
        response = client.put('/api/v1/expressions/' + item['id'], json=update)
        assert response.status_code == 200, response.text
        assert response.json()['revision'] > item['revision']
        assert client.put('/api/v1/expressions/' + item['id'], json=update).status_code == 409
        assert client.get('/api/v1/library/stats').json()['scenes'] == 1
        assert client.post('/api/v1/expressions', json=payload(), headers={'origin': 'https://untrusted.example'}).status_code == 403
        invalid = {**payload(), 'original_text': '😀' * 5001}
        response = client.post('/api/v1/expressions', json=invalid)
        assert response.status_code == 422
        assert '😀' not in response.text


def test_no_api_is_explicit(app):
    with TestClient(app) as client:
        assert client.get('/api/v1/system').json()['transcription']['configured'] is False
        response = client.post('/api/v1/transcriptions', files={'audio': ('a.webm', b'not audio')})
        assert response.status_code == 503
        assert response.json()['detail']['code'] == 'STT_NOT_CONFIGURED'


def test_upload_worker_and_audio_backup_without_network(app):
    class Provider:
        def transcribe(self, path, mime):
            assert path.is_file() and mime == 'audio/webm'
            return TranscriptionResult(text='Controlled test result')
    settings = app.state.settings
    settings.stt_base_url = 'https://example.invalid/v1'
    settings.stt_model = 'test'
    from pydantic import SecretStr
    settings.stt_api_key = SecretStr('test-only')
    with TestClient(app) as client:
        response = client.post('/api/v1/transcriptions', files={'audio': ('bad.webm', b'not audio' * 10)})
        assert response.status_code == 415
        response = client.post('/api/v1/transcriptions', files={'audio': ('a.webm', b'\x1aE\xdf\xa3' + b'\0' * 100)})
        assert response.status_code == 202, response.text
        job = response.json()
        assert process_next(app.state.session_factory, settings, Provider())
        result = client.get('/api/v1/jobs/' + job['job_id']).json()
        assert result['status'] == 'succeeded' and result['text'] == 'Controlled test result'
        assert not process_next(app.state.session_factory, settings, Provider())
        assert client.get('/api/v1/audio/' + job['audio_id']).status_code == 200
        location = backup(settings)
        assert len(list((location / 'audio').glob('*.webm'))) == 1


def test_schema_matches_migration(app):
    config = Config(str(ROOT / 'apps/api/alembic.ini'))
    config.attributes['settings'] = app.state.settings
    command.check(config)


def test_worker_failure_is_safe_and_upload_limit(app):
    from pydantic import SecretStr
    settings = app.state.settings
    settings.stt_base_url, settings.stt_model = 'https://example.invalid/v1', 'test'
    settings.stt_api_key = SecretStr('test-only')
    settings.max_audio_mb = 1
    class BrokenProvider:
        def transcribe(self, path, mime):
            raise RuntimeError('secret-that-must-not-leak')
    with TestClient(app) as client:
        response = client.post('/api/v1/transcriptions', files={'audio': ('a.webm', b'\x1aE\xdf\xa3' + b'\0' * (1024 * 1024))})
        assert response.status_code == 413
        assert not list((settings.storage_root / 'audio').iterdir())
        job = client.post('/api/v1/transcriptions', files={'audio': ('a.webm', b'\x1aE\xdf\xa3' + b'\0' * 100)}).json()
        assert process_next(app.state.session_factory, settings, BrokenProvider())
        response = client.get('/api/v1/jobs/' + job['job_id'])
        assert response.json()['status'] == 'failed'
        assert 'secret-that-must-not-leak' not in response.text
        assert not process_next(app.state.session_factory, settings, BrokenProvider())
