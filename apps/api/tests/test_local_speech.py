from pathlib import Path
import subprocess
import wave
import pytest
from ownwords.config import Settings
from ownwords.providers.transcription import LocalTranscriptionProvider, ProviderError


def settings(tmp_path):
    model=tmp_path/'model.bin';model.write_bytes(b'test-only')
    return Settings(_env_file=None,storage_root=tmp_path,stt_provider='local',whisper_model_path=str(model),whisper_cli='/usr/bin/true',ffmpeg_path='/usr/bin/true')


def fake_pipeline(command,**kwargs):
    if '-c:a' in command:
        with wave.open(command[-1],'wb') as output:
            output.setnchannels(1);output.setsampwidth(2);output.setframerate(16000);output.writeframes(b'\x10\0'*1600)
    else:
        target=Path(command[command.index('-of')+1]).with_suffix('.wav.txt');target.write_text('I took ownership.')
    return subprocess.CompletedProcess(command,0)


def test_local_pipeline_uses_arguments_not_shell_and_keeps_confidence_unknown(tmp_path,monkeypatch):
    calls=[]
    def run(command,**kwargs):
        assert isinstance(command,list) and 'shell' not in kwargs
        calls.append(command)
        return fake_pipeline(command,**kwargs)
    monkeypatch.setattr(subprocess,'run',run)
    result=LocalTranscriptionProvider(settings(tmp_path)).transcribe(tmp_path/'audio.wav','audio/wav')
    assert result.text=='I took ownership.'
    assert result.metadata['confidence'] is None
    assert '-ar' in calls[0] and '16000' in calls[0]
    assert calls[1][calls[1].index('-l')+1]=='en'


def test_silent_audio_is_rejected_before_recognition(tmp_path,monkeypatch):
    def run(command,**kwargs):
        with wave.open(command[-1],'wb') as output:
            output.setnchannels(1);output.setsampwidth(2);output.setframerate(16000);output.writeframes(b'\0\0'*1600)
    monkeypatch.setattr(subprocess,'run',run)
    with pytest.raises(ProviderError) as error:
        LocalTranscriptionProvider(settings(tmp_path)).transcribe(tmp_path/'silent.wav','audio/wav')
    assert error.value.code=='SILENT_AUDIO'


def test_local_timeout_never_falls_back_to_cloud(tmp_path,monkeypatch):
    def run(command,**kwargs): raise subprocess.TimeoutExpired(command,1)
    monkeypatch.setattr(subprocess,'run',run)
    with pytest.raises(ProviderError) as error:
        LocalTranscriptionProvider(settings(tmp_path)).transcribe(tmp_path/'audio.wav','audio/wav')
    assert error.value.code=='LOCAL_STT_TIMEOUT'


def test_preview_uses_base_without_changing_final_model(tmp_path,monkeypatch):
    configured=settings(tmp_path)
    base=tmp_path/'base.bin';base.write_bytes(b'test')
    configured.whisper_preview_model_path=str(base)
    models=[]
    def run(command,**kwargs):
        if '-m' in command: models.append(command[command.index('-m')+1])
        return fake_pipeline(command,**kwargs)
    monkeypatch.setattr(subprocess,'run',run)
    LocalTranscriptionProvider(configured,preview=True).transcribe(tmp_path/'a.wav','audio/wav')
    LocalTranscriptionProvider(configured).transcribe(tmp_path/'a.wav','audio/wav')
    assert models==[str(base),configured.whisper_model_path]


def test_busy_recognizer_skips_preview(tmp_path,monkeypatch):
    import fcntl
    configured=settings(tmp_path)
    configured.whisper_preview_model_path=configured.whisper_model_path
    with (tmp_path/'.speech.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        with pytest.raises(ProviderError) as error:
            LocalTranscriptionProvider(configured,preview=True).transcribe(tmp_path/'a.wav','audio/wav')
        assert error.value.code=='SPEECH_BUSY'
