"""Recording uploads, transcription tasks and authorized audio access."""
from uuid import uuid4
from pathlib import Path
from tempfile import TemporaryDirectory
from fastapi import APIRouter, Depends, Request, UploadFile, File, Form
from fastapi.responses import FileResponse
from sqlalchemy import select, func
from ownwords.dependencies import db_session
from ownwords.ownership import current_owner, account_operation
from ownwords.providers.transcription import LocalTranscriptionProvider, ProviderError
from ownwords.models import Expression, AudioAsset, Job, TrainingAttempt, TrainingUnit, now
from ownwords.services import problem, iso
from ownwords.training_queries import get_attempt, get_unit
from ownwords.audio_validation import (
    DEVICE_TRANSCRIPT_CONFIDENCE_THRESHOLD, MAX_DEVICE_TRANSCRIPT_RANGES_JSON,
    parse_device_transcript_ranges, detect_audio,
)

router = APIRouter()


@router.post('/api/v1/dictation')
def dictate(request: Request, audio: UploadFile = File(...)):
    """Only a temporary Web draft. Never create a practice, job or stored audio asset."""
    settings = request.state.settings
    try:
        if request.state.ios_app:
            problem(403, 'DEVICE_ONLY', '请使用手机端听写')
        if not settings.draft_dictation_available:
            problem(503, 'DICTATION_UNAVAILABLE', '未配置本地多语言听写')
        limit = settings.max_audio_mb * 1024 * 1024
        raw = audio.file.read(limit + 1)
        if len(raw) > limit:
            problem(413, 'AUDIO_TOO_LARGE', '录音过大，请分段说')
        if len(raw) < 32:
            problem(422, 'EMPTY_AUDIO', '未录到有效声音，请重试')
        mime, suffix = detect_audio(raw[:16])
        with TemporaryDirectory(prefix='ownwords-note-') as directory:
            path = Path(directory) / ('draft' + suffix)
            path.write_bytes(raw)
            result = LocalTranscriptionProvider(settings, draft=True).transcribe(path, mime)
            return {'text': result.text}
    except ProviderError as exc:
        problem(422 if exc.code in ('SILENT_AUDIO','EMPTY_TRANSCRIPT','AUDIO_TOO_LONG') else 503, exc.code, exc.message)
    finally:
        audio.file.close()


@router.post('/api/v1/transcriptions', status_code=202)
async def transcribe(request:Request, audio: UploadFile = File(...), attempt_id: str = Form(''), upload_key: str = Form(''),
                     device_transcript: str = Form('', max_length=10000), device_transcript_source: str = Form('', max_length=32),
                     device_transcript_confidence: float | None = Form(None, ge=0, le=1, allow_inf_nan=False),
                     device_transcript_uncertain: bool | None = Form(None),
                     device_transcript_uncertain_ranges: str | None = Form(None, max_length=MAX_DEVICE_TRANSCRIPT_RANGES_JSON),
                     db=Depends(db_session)):
    uses_device_transcript = bool(device_transcript or device_transcript_source)
    has_device_quality = any(value is not None for value in (
        device_transcript_confidence, device_transcript_uncertain, device_transcript_uncertain_ranges,
    ))
    device_metadata = None
    uncertain_ranges = []
    if has_device_quality and not uses_device_transcript:
        await audio.close()
        problem(422, 'INVALID_DEVICE_TRANSCRIPT', '设备转写质量信息必须随设备转写文字提交')
    if request.state.ios_app and not uses_device_transcript:
        await audio.close()
        problem(403,'DEVICE_ONLY','请在手机端重新识别后同步录音')
    if uses_device_transcript:
        if not request.state.ios_app or not request.state.user:
            await audio.close()
            problem(403, 'DEVICE_TRANSCRIPT_FORBIDDEN', '此接口仅接受已登录的 iOS App 设备转写')
        device_transcript = device_transcript.strip()
        if not attempt_id or device_transcript_source != 'ios_on_device' or not device_transcript:
            await audio.close()
            problem(422, 'INVALID_DEVICE_TRANSCRIPT', '设备转写必须包含练习编号、来源和有效文字')
        if device_transcript_uncertain_ranges is not None:
            uncertain_ranges = parse_device_transcript_ranges(device_transcript_uncertain_ranges, device_transcript)
            if uncertain_ranges is None:
                await audio.close()
                problem(422, 'INVALID_DEVICE_TRANSCRIPT_RANGES', '设备转写标记位置无效')
        reliable = (
            device_transcript_confidence is not None
            and device_transcript_confidence >= DEVICE_TRANSCRIPT_CONFIDENCE_THRESHOLD
            and device_transcript_uncertain is False
        )
        device_metadata = {'provider': 'ios_on_device', 'confirmation_required': not reliable}
        if device_transcript_confidence is not None:
            device_metadata['confidence'] = device_transcript_confidence
        if device_transcript_uncertain is not None:
            device_metadata['uncertain'] = device_transcript_uncertain
        if uncertain_ranges:
            device_metadata['uncertain_ranges'] = uncertain_ranges
    with account_operation(request.state.settings,current_owner()):
        settings=request.state.settings
        attempt=None
        if upload_key:
            if len(upload_key)>80:
                await audio.close();problem(422,'INVALID_REQUEST','录音请求编号过长')
            previous=db.scalar(select(Job).where(Job.owner_id==current_owner(),Job.client_request_id==upload_key))
            if previous:
                await audio.close()
                if previous.kind!='transcription' or previous.attempt_id!=(attempt_id or None): problem(409,'UPLOAD_CONFLICT','录音请求对应了其他练习')
                if previous.attempt_id:
                    get_attempt(db, previous.attempt_id,media=True)
                previous_result = (previous.result_json or {}).get('result') or {}
                previously_used_device = previous_result.get('provider') == 'ios_on_device'
                if previously_used_device != uses_device_transcript:
                    problem(409, 'UPLOAD_CONFLICT', '这次录音请求的转写方式已变化')
                if uses_device_transcript and (
                    previous.result_text != device_transcript
                    or previous_result.get('confidence') != device_transcript_confidence
                    or previous_result.get('uncertain') != device_transcript_uncertain
                    or previous_result.get('uncertain_ranges', []) != uncertain_ranges
                ):
                    problem(409, 'UPLOAD_CONFLICT', '这次设备转写的文字或质量信息已变化')
                return {'job_id':previous.id,'audio_id':previous.audio_id,'status':previous.status}
        if attempt_id:
            attempt=get_attempt(db,attempt_id,media=True)
            unit=get_unit(db,attempt.unit_id)
            if uses_device_transcript and (unit.kind != 'sentence' or attempt.stage not in (1, 4)):
                await audio.close()
                problem(422, 'SENTENCE_REQUIRED', '设备转写仅用于单句练习')
            if attempt.evaluation_job_id:
                await audio.close();problem(409,'ANSWER_FROZEN','本轮已提交评价，请开始新录音练习')
        if settings.auth_enabled:
            pending=db.scalar(select(func.count()).select_from(Job).where(Job.owner_id==current_owner(),Job.status.in_(['queued','running'])))
            if pending>=settings.auth_max_pending_jobs:problem(429,'TASK_LIMIT','已有录音正在处理，请稍后再试')
            used=db.scalar(select(func.coalesce(func.sum(AudioAsset.size_bytes),0)).where(AudioAsset.owner_id==current_owner()))
            if used+settings.max_audio_mb*1024*1024>settings.auth_audio_storage_mb*1024*1024:problem(413,'STORAGE_LIMIT','录音存储空间暂时不足，请联系管理员')
        if not uses_device_transcript and not settings.stt_configured:
            await audio.close()
            problem(503, 'STT_NOT_CONFIGURED', '尚未配置转写 API；录音和回放可使用，真实转写待配置')
        settings.storage_root.joinpath('audio').mkdir(parents=True, exist_ok=True)
        key = f'audio/{uuid4()}.upload'
        path = settings.storage_root / key
        size = 0
        try:
            with path.open('wb') as target:
                while chunk := await audio.read(1024 * 1024):
                    size += len(chunk)
                    if size > settings.max_audio_mb * 1024 * 1024:
                        problem(413, 'AUDIO_TOO_LARGE', f'音频不能超过 {settings.max_audio_mb} MB')
                    target.write(chunk)
            with path.open('rb') as source:
                mime, suffix = detect_audio(source.read(16))
            if size < 32: problem(422, 'EMPTY_AUDIO', '录音无有效内容，请重新录制')
            final = path.with_suffix(suffix)
            path.rename(final)
            path = final
            asset = AudioAsset(owner_id=current_owner(), filename='recording' + suffix,
                               storage_key=final.relative_to(settings.storage_root).as_posix(), mime_type=mime, size_bytes=size)
            db.add(asset)
            db.flush()
            if attempt and attempt.practice_scope=='link':
                from ownwords.review_routes import validate_media
                db.refresh(attempt)
                validate_media(db,attempt)
            job = Job(owner_id=current_owner(), audio_id=asset.id,attempt_id=attempt_id or None,client_request_id=upload_key or None)
            if uses_device_transcript:
                job.status = 'succeeded'
                job.result_text = device_transcript
                job.result_json = {'result': device_metadata}
                job.completed_at = now()
            db.add(job)
            db.flush()
            if attempt:
                attempt.transcription_job_id=job.id
                attempt.raw_transcript=device_transcript if uses_device_transcript else ''
                attempt.status='awaiting_review' if uses_device_transcript else 'transcribing'
            db.commit()
            return {'job_id': job.id, 'audio_id': asset.id, 'status': job.status}
        except BaseException:
            db.rollback()
            path.unlink(missing_ok=True)
            raise
        finally:
            await audio.close()

@router.get('/api/v1/jobs/{job_id}')
def job_status(job_id: str, db=Depends(db_session)):
    job = db.scalar(select(Job).where(Job.id == job_id, Job.owner_id == current_owner()))
    if not job: problem(404, 'NOT_FOUND', '任务不存在')
    if job.attempt_id:
        get_attempt(db, job.attempt_id,media=True)
    return {'id': job.id, 'status': job.status, 'text': job.result_text, 'elapsed_ms': job.elapsed_ms,
            'audio_id':job.audio_id,'metadata':(job.result_json or {}).get('result'),'error_code': job.error_code, 'error_message': job.error_message, 'created_at': iso(job.created_at)}

@router.get('/api/v1/audio/{audio_id}')
def get_audio(audio_id: str, request: Request, db=Depends(db_session)):
    settings = request.app.state.settings
    audio = db.scalar(select(AudioAsset).where(AudioAsset.id == audio_id, AudioAsset.owner_id == current_owner()))
    if not audio: problem(404, 'NOT_FOUND', '音频不存在')
    linked = db.scalars(select(Expression.deleted_at).join(TrainingUnit, TrainingUnit.expression_id == Expression.id)
        .join(TrainingAttempt, TrainingAttempt.unit_id == TrainingUnit.id).join(Job, Job.attempt_id == TrainingAttempt.id)
        .where(Job.audio_id == audio_id, Job.owner_id == current_owner(), Expression.owner_id == current_owner())).all()
    if linked and all(deleted_at is not None for deleted_at in linked):
        problem(404, 'NOT_FOUND', '音频不存在')
    path = (settings.storage_root / audio.storage_key).resolve()
    if not path.is_relative_to(settings.storage_root.resolve() / 'audio') or not path.is_file():
        problem(404, 'NOT_FOUND', '音频文件不可用')
    return FileResponse(path, media_type=audio.mime_type, filename=audio.filename)

