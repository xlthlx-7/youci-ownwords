from dataclasses import dataclass
import subprocess
import fcntl
import tempfile
import wave
from array import array
from pathlib import Path
from typing import Protocol
from urllib.parse import urlsplit
import httpx
from ownwords.config import Settings

@dataclass
class TranscriptionResult:
    text: str
    metadata: dict | None = None

class TranscriptionProvider(Protocol):
    def transcribe(self, audio_path: Path, mime_type: str) -> TranscriptionResult: ...

class ProviderError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message

class CloudTranscriptionProvider:
    """Multipart-compatible cloud API. Vendor-specific protocols can implement the same interface."""
    def __init__(self, settings: Settings):
        self.settings = settings

    def transcribe(self, audio_path: Path, mime_type: str) -> TranscriptionResult:
        s = self.settings
        if not s.stt_configured:
            raise ProviderError('STT_NOT_CONFIGURED', '尚未配置语音转写服务')
        url = urlsplit(s.stt_base_url)
        if url.scheme != 'https' or not url.hostname or url.username or url.password or url.query or url.fragment:
            raise ProviderError('INVALID_PROVIDER_URL', '云端转写服务必须使用有效的 HTTPS API 根地址')
        try:
            with audio_path.open('rb') as stream, httpx.Client(timeout=s.stt_timeout_seconds) as client:
                response = client.post(
                    s.stt_base_url.rstrip('/') + '/audio/transcriptions',
                    headers={'Authorization': 'Bearer ' + s.stt_api_key.get_secret_value()},
                    data={'model': s.stt_model, 'response_format': 'json'},
                    files={'file': (audio_path.name, stream, mime_type)},
                )
                if response.status_code >= 400:
                    raise ProviderError('PROVIDER_HTTP_ERROR', f'转写服务返回 HTTP {response.status_code}，请检查配置或稍后重试')
                result = response.json()
                text = result.get('text') if isinstance(result, dict) else None
                if not isinstance(text, str) or not text.strip():
                    raise ProviderError('EMPTY_TRANSCRIPT', '服务未返回有效文字，请检查录音后重试')
                return TranscriptionResult(text=text.strip())
        except httpx.TimeoutException:
            raise ProviderError('PROVIDER_TIMEOUT', '转写请求超时，服务可能已处理；不会自动重复收费请求') from None
        except (httpx.RequestError, OSError, ValueError):
            raise ProviderError('PROVIDER_UNAVAILABLE', '无法读取录音或连接转写服务，请检查网络与配置') from None

class LocalTranscriptionProvider:
    """Small final transcript, optional base preview, with a shared cross-process CPU lock."""
    def __init__(self, settings: Settings, preview: bool = False, *, draft: bool = False):
        self.preview = preview
        self.language = 'auto' if draft else 'en'
        if draft:
            settings = settings.model_copy(update={'stt_provider':'local','whisper_model_path':settings.whisper_draft_model_path})
        self.settings = settings.model_copy(update={'whisper_model_path':settings.whisper_preview_model_path,'stt_timeout_seconds':15}) if preview else settings

    def transcribe(self, audio_path: Path, mime_type: str) -> TranscriptionResult:
        s = self.settings
        if not s.stt_configured:
            raise ProviderError('LOCAL_STT_NOT_CONFIGURED', '请配置可用的本地模型、FFmpeg 和 whisper-cli')
        s.storage_root.mkdir(parents=True,exist_ok=True)
        with (s.storage_root/'.speech.lock').open('a') as lock:
            try:
                fcntl.flock(lock,fcntl.LOCK_EX | (fcntl.LOCK_NB if self.preview else 0))
            except BlockingIOError:
                raise ProviderError('SPEECH_BUSY','本地识别器正忙，跳过本次字幕预览') from None
            return self._recognize(audio_path)

    def _recognize(self, audio_path):
        s = self.settings
        limit = 6.1 if self.preview else 180
        try:
            with tempfile.TemporaryDirectory(prefix='ownwords-stt-') as directory:
                wav=Path(directory)/'speech.wav'
                subprocess.run([s.ffmpeg_path,'-nostdin','-loglevel','error','-i',str(audio_path),'-t','6.2' if self.preview else '181','-ac','1','-ar','16000','-c:a','pcm_s16le',str(wav)],check=True,timeout=15 if self.preview else 30,capture_output=True)
                with wave.open(str(wav),'rb') as recording:
                    duration=recording.getnframes()/recording.getframerate()
                    samples=array('h',recording.readframes(recording.getnframes()))
                if duration>limit: raise ProviderError('AUDIO_TOO_LONG','录音长度超过本次处理范围，请分段练习')
                if not samples or max(abs(v) for v in samples)<2: raise ProviderError('SILENT_AUDIO','录音没有有效声音，请检查麦克风后重录')
                command = [s.whisper_cli, '-m', str(Path(s.whisper_model_path).expanduser()),
                           '-f', str(wav), '-l', self.language, '-nt', '-otxt', '-of', str(wav), '-ng']
                if self.language == 'auto':
                    # Bias script, not language. Preserve English and avoid translating either language.
                    command.extend(['--prompt', '简体中文，普通话。English.', '-bs', '1', '-bo', '1'])
                subprocess.run(command,check=True,timeout=s.stt_timeout_seconds,capture_output=True)
                text=wav.with_suffix('.wav.txt').read_text().strip()
                if not text or text.casefold() in ('[blank_audio]','[silence]','(silence)'):
                    raise ProviderError('EMPTY_TRANSCRIPT', '未识别到有效文字，请检查录音后重试')
                return TranscriptionResult(text=text, metadata={'provider':'local-preview' if self.preview else 'local','language':self.language,'confidence':None,'duration':duration})
        except subprocess.TimeoutExpired:
            raise ProviderError('LOCAL_STT_TIMEOUT','本地识别超时，请缩短录音后重试') from None
        except (OSError,subprocess.SubprocessError,UnicodeError):
            raise ProviderError('LOCAL_STT_FAILED','本地转写失败，请检查音频、模型与可执行文件') from None


def transcription_provider(settings):
    return LocalTranscriptionProvider(settings) if settings.stt_provider=='local' else CloudTranscriptionProvider(settings)
