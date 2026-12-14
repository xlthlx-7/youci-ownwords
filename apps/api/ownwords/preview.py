"""Ephemeral local captions. Never use a preview as the final transcript or assessment."""
from io import BytesIO
from pathlib import Path
import tempfile
import wave
from fastapi import APIRouter, File, Request, UploadFile
from sqlalchemy import select, update
from ownwords.models import Job, TrainingAttempt, now
from ownwords.services import problem
from ownwords.training_queries import get_attempt, get_unit
from ownwords.providers.transcription import LocalTranscriptionProvider, ProviderError

router=APIRouter(prefix='/api/v1/training/attempts')
EDITABLE=('draft','awaiting_review','failed','uncertain')


@router.post('/{attempt_id}/preview')
def preview(attempt_id:str,request:Request,audio:UploadFile=File(...)):
    settings=request.state.settings
    try:
        if request.state.ios_app: problem(403,'DEVICE_ONLY','请使用手机端识别')
        if not settings.preview_available: problem(503,'PREVIEW_UNAVAILABLE','实时字幕需要本地 base.en 预览模型；最终转写仍可正常使用')
        with request.app.state.session_factory() as db:
            attempt=get_attempt(db,attempt_id,media=True);get_unit(db,attempt.unit_id)
            if attempt.practice_scope=='link':
                from ownwords.review_routes import validate_media
                validate_media(db,attempt)
            if attempt.status not in EDITABLE or attempt.evaluation_job_id: problem(409,'ATTEMPT_FROZEN','本轮已提交，请停止字幕预览')
            if db.scalar(select(Job.id).where(Job.kind=='transcription',Job.status.in_(['queued','running'])).limit(1)):
                return {'text':'','skipped':True}
        raw=audio.file.read(2*1024*1024+1)
        if len(raw)>2*1024*1024: problem(413,'PREVIEW_TOO_LARGE','字幕音频不能超过 2 MB')
        try:
            with wave.open(BytesIO(raw),'rb') as wav:
                if wav.getnchannels()!=1 or wav.getsampwidth()!=2 or wav.getcomptype()!='NONE' or not 8000<=wav.getframerate()<=96000:
                    raise ValueError('Unsupported PCM')
                duration=wav.getnframes()/wav.getframerate()
                frames=wav.readframes(wav.getnframes())
                if not 0.05<=duration<=6.1 or len(frames)!=wav.getnframes()*2: raise ValueError('Invalid duration')
        except (wave.Error,EOFError,ValueError):
            problem(422,'INVALID_PREVIEW','字幕预览需有效的单声道 PCM WAV，最长约 6 秒')
        try:
            with tempfile.TemporaryDirectory(prefix='ownwords-preview-') as directory:
                path=Path(directory)/'preview.wav';path.write_bytes(raw)
                result=LocalTranscriptionProvider(settings,preview=True).transcribe(path,'audio/wav')
            return {'text':result.text,'skipped':False}
        except ProviderError as exc:
            if exc.code in ('SPEECH_BUSY','SILENT_AUDIO','EMPTY_TRANSCRIPT'): return {'text':'','skipped':True}
            problem(503,'PREVIEW_FAILED','实时字幕暂不可用；停止录音后仍会生成最终转写')
    finally:
        audio.file.close()


@router.post('/{attempt_id}/caption-viewed')
def caption_viewed(attempt_id:str,request:Request):
    with request.app.state.session_factory() as db:
        attempt=get_attempt(db,attempt_id,media=True);get_unit(db,attempt.unit_id)
        if request.state.ios_app: problem(403,'DEVICE_ONLY','请使用手机端识别')
        if attempt.practice_scope=='link':
            from ownwords.review_routes import validate_media
            validate_media(db,attempt)
            return {'hints_used':0}
        if attempt.status not in EDITABLE or attempt.evaluation_job_id: problem(409,'ATTEMPT_FROZEN','本轮已提交，不能追加字幕提示')
        if not any(e['kind']=='live_caption' for e in attempt.hint_events):
            events=[*attempt.hint_events,{'kind':'live_caption','at':now().isoformat()}]
            updated=db.execute(update(TrainingAttempt).where(TrainingAttempt.id==attempt.id,TrainingAttempt.status.in_(EDITABLE),TrainingAttempt.evaluation_job_id.is_(None)).values(hint_events=events))
            if updated.rowcount!=1: db.rollback();problem(409,'ATTEMPT_FROZEN','本轮已提交，请停止字幕预览')
            db.commit()
        return {'hints_used':len(attempt.hint_events)}
