import subprocess
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from test_accounts import PASSWORD, client, register
from test_ios_accounts import ios_client
from test_local_speech import fake_pipeline
from test_preview import wav_bytes

from ownwords.models import AudioAsset, Job, TrainingAttempt


def enable(settings, tmp_path):
    model = tmp_path / 'ggml-small-q5_1.bin'
    model.write_bytes(b'model')
    settings.whisper_draft_model_path = str(model)
    settings.whisper_cli = settings.ffmpeg_path = '/usr/bin/true'


def test_web_draft_auto_detects_without_record_or_attempt(app, tmp_path, monkeypatch):
    settings = app.state.settings
    web = TestClient(app)
    files = {'audio': ('story.wav', wav_bytes(), 'audio/wav')}
    assert web.post('/api/v1/dictation', files=files).status_code == 503
    enable(settings, tmp_path)
    speech = web.get('/api/v1/system').json()['transcription']
    assert speech['draft_dictation'] and not speech['configured']
    commands = []

    def run(command, **kwargs):
        commands.append(command)
        return fake_pipeline(command, **kwargs)

    monkeypatch.setattr(subprocess, 'run', run)
    assert web.post('/api/v1/dictation', files=files).raise_for_status().json()['text'] == 'I took ownership.'
    convert, whisper = commands
    assert whisper[whisper.index('-l') + 1] == 'auto'
    assert whisper[whisper.index('-m') + 1] == settings.whisper_draft_model_path
    assert not Path(convert[convert.index('-i') + 1]).exists()
    with app.state.session_factory() as db:
        for model in (AudioAsset, Job, TrainingAttempt):
            assert db.scalar(select(model)) is None
    assert web.post('/api/v1/dictation', files={'audio': b'nothing'}).status_code == 422


def test_ios_draft_never_accepts_server_recognition(ios_server, tmp_path):
    enable(ios_server.state.settings, tmp_path)
    register(ios_server, client(ios_server), 'admin', True)
    token = ios_client(ios_server).post('/api/v1/auth/login', json={
        'username': 'admin', 'password': PASSWORD,
    }).json()['session_token']
    phone = ios_client(ios_server, token)
    assert not phone.get('/api/v1/system').json()['transcription']['draft_dictation']
    res = phone.post('/api/v1/dictation', files={'audio': ('note.wav', wav_bytes(), 'audio/wav')})
    assert res.status_code == 403 and res.json()['detail']['code'] == 'DEVICE_ONLY'
