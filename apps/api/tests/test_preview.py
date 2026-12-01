from io import BytesIO
from uuid import uuid4
import wave
from fastapi.testclient import TestClient
from ownwords.providers.transcription import TranscriptionResult, ProviderError
from test_training import setup, start, transcribe, evaluate


def wav_bytes(seconds=1):
    buffer=BytesIO()
    with wave.open(buffer,'wb') as output:
        output.setnchannels(1);output.setsampwidth(2);output.setframerate(16000);output.writeframes(b'\x10\0'*int(seconds*16000))
    return buffer.getvalue()


def enable_preview(app,tmp_path,monkeypatch):
    settings=app.state.settings
    settings.stt_provider='local';settings.whisper_cli='/usr/bin/true';settings.ffmpeg_path='/usr/bin/true'
    final=tmp_path/'small.bin';preview=tmp_path/'base.bin';final.write_bytes(b'test');preview.write_bytes(b'test')
    settings.whisper_model_path=str(final);settings.whisper_preview_model_path=str(preview)
    calls=[]
    def recognize(self,path,mime):
        calls.append(self.settings.whisper_model_path)
        assert self.preview and path.is_file()
        return TranscriptionResult('I took ownership.')
    monkeypatch.setattr('ownwords.preview.LocalTranscriptionProvider.transcribe',recognize)
    return calls


def test_preview_is_ephemeral_and_caption_ack_does_not_change_proficiency(app,tmp_path,monkeypatch):
    with TestClient(app) as client:
        _,data=setup(app,client)
        calls=enable_preview(app,tmp_path,monkeypatch)
        attempt=start(client,data)
        response=client.post('/api/v1/training/attempts/'+attempt['id']+'/preview',files={'audio':('preview.wav',wav_bytes(),'audio/wav')})
        assert response.status_code==200 and response.json()['text']=='I took ownership.'
        assert calls==[app.state.settings.whisper_preview_model_path]
        state=client.get('/api/v1/training/attempts/'+attempt['id']).json()
        assert state['hints_used']==0 and state['transcription_job_id'] is None and state['mastery'] is None
        for _ in range(2):
            assert client.post('/api/v1/training/attempts/'+attempt['id']+'/caption-viewed').json()['hints_used']==1
        result=evaluate(app,client,attempt,transcribe(app,client,attempt))
        assert result['mastery']=='independent'


def test_preview_prioritizes_final_jobs_and_never_queues_its_own_job(app,tmp_path,monkeypatch):
    with TestClient(app) as client:
        _,data=setup(app,client)
        calls=enable_preview(app,tmp_path,monkeypatch)
        attempt=start(client,data)
        uploaded=client.post('/api/v1/transcriptions',data={'attempt_id':attempt['id'],'upload_key':str(uuid4())},files={'audio':('full.wav',wav_bytes(),'audio/wav')})
        assert uploaded.status_code==202
        # Another editable attempt may ask for preview while a final transcript is queued.
        other=start(client,data)
        response=client.post('/api/v1/training/attempts/'+other['id']+'/preview',files={'audio':('preview.wav',wav_bytes(),'audio/wav')})
        assert response.json()['skipped'] is True and calls==[]
        assert client.get('/api/v1/training/attempts/'+other['id']).json()['hints_used']==0


def test_preview_rejects_long_or_invalid_audio_and_cloud_mode(app,tmp_path,monkeypatch):
    with TestClient(app) as client:
        _,data=setup(app,client)
        attempt=start(client,data)
        endpoint='/api/v1/training/attempts/'+attempt['id']+'/preview'
        assert client.post(endpoint,files={'audio':('a.wav',wav_bytes(),'audio/wav')}).status_code==503
        calls=enable_preview(app,tmp_path,monkeypatch)
        for raw in [b'not a wav',wav_bytes(7)]:
            assert client.post(endpoint,files={'audio':('a.wav',raw,'audio/wav')}).status_code==422
        assert calls==[]


def test_silence_does_not_mark_assistance_and_late_caption_cannot_change_submitted_attempt(app,tmp_path,monkeypatch):
    with TestClient(app) as client:
        _,data=setup(app,client)
        enable_preview(app,tmp_path,monkeypatch)
        def silent(*args): raise ProviderError('SILENT_AUDIO','silent')
        monkeypatch.setattr('ownwords.preview.LocalTranscriptionProvider.transcribe',silent)
        attempt=start(client,data)
        endpoint='/api/v1/training/attempts/'+attempt['id']
        assert client.post(endpoint+'/preview',files={'audio':('a.wav',wav_bytes(),'audio/wav')}).json()['skipped']
        assert client.get(endpoint).json()['hints_used']==0
        # Existing test helper creates a completed transcript without invoking a real recognizer.
        transcript=transcribe(app,client,attempt)
        response=client.post(endpoint+'/evaluate',json={'client_request_id':str(uuid4()),'transcription_job_id':transcript,'answer':'I took ownership of the handover.'})
        assert response.status_code==202
        assert client.post(endpoint+'/caption-viewed').status_code==409
        assert client.post(endpoint+'/preview',files={'audio':('a.wav',wav_bytes(),'audio/wav')}).status_code==409
