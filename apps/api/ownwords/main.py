import json
from hashlib import sha256

from ownwords.ownership import current_owner, account_operation
from contextlib import asynccontextmanager
from typing import Literal
from uuid import uuid4
from fastapi import FastAPI, Depends, Request, UploadFile, File, Query, Form
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, FileResponse, Response
from sqlalchemy import select, func, or_, text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import defer, lazyload
from sqlalchemy.orm.exc import StaleDataError
from ownwords.config import Settings, get_settings, ROOT
from ownwords.db import make_engine, sessions
from ownwords.models import Expression, Scene, Word, Tag, Sentence, ExpressionScene, ExpressionWord, AudioAsset, Job, TrainingAttempt, TrainingUnit, now
from ownwords.schemas import ExpressionBatchCreate, ExpressionBulkChange, ExpressionCreate, ExpressionUpdate
from ownwords.expression_changes import adjust_expression_associations, soft_delete_expressions
from ownwords.services import problem, serialize, find_expression, payload_hash, apply_fields, iso
from ownwords.worker import worker_alive
from ownwords.ai import router as ai_router
from ownwords.batch_enrich import router as batch_enrich_router
from ownwords.training import router as training_router, get_attempt, get_unit
from ownwords.preview import router as preview_router
from ownwords.scenes import router as scenes_router
from ownwords.tags import router as tags_router
from ownwords.wordbanks import router as wordbanks_router
from ownwords.word_learning import remember_expression_learning
from ownwords.questions import router as questions_router
from ownwords.anchors import router as anchors_router
from ownwords.service_settings import router as service_settings_router, load_service_settings, ServiceConfigError


DEVICE_TRANSCRIPT_CONFIDENCE_THRESHOLD = 0.60
MAX_DEVICE_TRANSCRIPT_RANGES = 512
MAX_DEVICE_TRANSCRIPT_RANGES_JSON = 32_768


def parse_device_transcript_ranges(raw: str, transcript: str) -> list[dict[str, int]] | None:
    try:
        items = json.loads(raw)
    except (ValueError, RecursionError):
        return None
    if not isinstance(items, list) or len(items) > MAX_DEVICE_TRANSCRIPT_RANGES:
        return None

    # iOS and JavaScript index text in UTF-16 code units. Reject offsets inside a surrogate pair.
    boundaries = {0}
    offset = 0
    for char in transcript:
        offset += 2 if ord(char) > 0xFFFF else 1
        boundaries.add(offset)

    spans = []
    for item in items:
        if not isinstance(item, dict) or set(item) != {'start', 'length'}:
            return None
        start, length = item['start'], item['length']
        if type(start) is not int or type(length) is not int or length <= 0:
            return None
        end = start + length
        if start not in boundaries or end not in boundaries:
            return None
        spans.append((start, end))

    merged = []
    for start, end in sorted(spans):
        if merged and start < merged[-1][1]:
            previous_start, previous_end = merged[-1]
            merged[-1] = (previous_start, max(previous_end, end))
        else:
            merged.append((start, end))
    return [{'start': start, 'length': end - start} for start, end in merged]


def detect_audio(header: bytes):
    if header.startswith(b'\x1aE\xdf\xa3'): return 'audio/webm', '.webm'
    if header.startswith(b'RIFF') and header[8:12] == b'WAVE': return 'audio/wav', '.wav'
    if header[4:8] == b'ftyp': return 'audio/mp4', '.m4a'
    if header.startswith(b'OggS'): return 'audio/ogg', '.ogg'
    if header.startswith(b'fLaC'): return 'audio/flac', '.flac'
    if header.startswith(b'ID3') or (len(header) > 1 and header[0] == 255 and header[1] & 224 == 224): return 'audio/mpeg', '.mp3'
    problem(415, 'UNSUPPORTED_AUDIO', '不支持或无法识别的音频，请使用 WebM、MP4/M4A、WAV、OGG、FLAC 或 MP3')


def create_app(settings: Settings | None = None):
    settings = settings or get_settings()
    if settings.app_mode != 'local':
        raise RuntimeError('M1 尚未提供服务器登录鉴权；当前仅支持 APP_MODE=local。')
    engine = make_engine(settings)
    factory = sessions(engine)

    @asynccontextmanager
    async def lifespan(app):
        yield
        engine.dispose()

    app = FastAPI(title='有词 · OwnWords', version='0.1.0', lifespan=lifespan)
    app.state.engine = engine
    app.state.session_factory = factory
    app.state.settings = settings
    app.state.text_provider = None
    app.include_router(batch_enrich_router)
    app.include_router(ai_router)
    app.include_router(training_router)
    from ownwords.practice_preparation import router as practice_router
    app.include_router(practice_router)
    app.include_router(preview_router)
    app.include_router(scenes_router)
    app.include_router(tags_router)
    app.include_router(wordbanks_router)
    app.include_router(questions_router)
    app.include_router(anchors_router)
    app.include_router(service_settings_router)
    from ownwords.accounts import router as account_router, admin_router
    app.include_router(account_router)
    app.include_router(admin_router)

    def db_session():
        with factory() as db:
            yield db

    @app.middleware('http')
    async def request_context(request: Request, call_next):
        request_id = str(uuid4())
        origin = request.headers.get('origin')
        allowed = [x.strip() for x in settings.app_allowed_origins.split(',')]
        if request.method not in ('GET', 'HEAD', 'OPTIONS') and origin and origin not in allowed and not getattr(request.state,'ios_app',False):
            return JSONResponse({'detail': {'code': 'ORIGIN_REJECTED', 'message': '此页面来源未获准写入本地应用'}}, status_code=403)
        try:
            request.state.settings=load_service_settings(app.state.settings) if request.url.path.startswith('/api/') and not request.url.path.startswith(('/api/v1/auth/','/api/v1/admin/')) else app.state.settings
        except ServiceConfigError as exc:
            return JSONResponse({'detail':{'code':'SERVICE_SETTINGS_UNAVAILABLE','message':str(exc)}},status_code=503)
        try:
            response = await call_next(request)
        except OperationalError:
            response = JSONResponse({'detail': {'code': 'DATABASE_UNAVAILABLE', 'message': '数据库未准备好，请先执行迁移或稍后重试'}}, status_code=503)
        response.headers['X-Request-ID'] = request_id
        response.headers['X-Content-Type-Options'] = 'nosniff'
        if request.url.path.startswith('/api/v1/service-settings'):
            response.headers['Cache-Control']='no-store'
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid_input(request, exc):
        # Validation errors normally include the submitted value, including possibly private text.
        return JSONResponse({'detail': {'code': 'INVALID_INPUT', 'message': '请检查必填项、长度和句子中英对照', 'fields': ['.'.join(str(x) for x in e['loc']) for e in exc.errors()]}}, status_code=422)

    @app.get('/health/live')
    def live():
        return {'status': 'ok'}

    @app.get('/health/ready')
    def ready(request:Request,db=Depends(db_session)):
        db.execute(select(Expression.id).limit(0))
        return {'status': 'ok', 'database': 'ready', 'worker_running': worker_alive(request.state.settings)}

    @app.get('/api/v1/system')
    def system(request:Request):
        settings=request.state.settings
        return {'app': '有词 · OwnWords', 'stage': 'M3', 'mode': 'local', 'mobile_access':getattr(app.state,'mobile_access_enabled',False),
                'mobile_network':settings.mobile_access_profile if getattr(app.state,'mobile_access_enabled',False) else None,
                'transcription': {'configured': settings.stt_configured, 'provider':settings.stt_provider, 'preview_available':settings.preview_available, 'worker_running': worker_alive(settings),
                                  'device_transcript_available':bool(request.state.ios_app and request.state.user)},
                'text_ai': {'implemented': True, 'configured': settings.text_configured}, 'data_persistent': True}

    @app.get('/api/v1/expressions')
    def list_expressions(q: str = Query('', max_length=100), scene_id: str = '', word_id: str = '', tag_id: str = '', scene_path: str = Query('', max_length=40), unclassified: bool = False,
                         limit: int = Query(100, ge=1, le=100), offset: int = Query(0, ge=0), db=Depends(db_session)):
        statement = select(Expression).where(Expression.owner_id == current_owner(), Expression.deleted_at.is_(None))
        if unclassified:
            statement = statement.where(~Expression.scenes.any())
        if q.strip():
            text = q.strip()
            questions = select(TrainingUnit.expression_id).where(
                TrainingUnit.owner_id == current_owner(), TrainingUnit.kind == 'sentence', TrainingUnit.active.is_(True),
                TrainingUnit.cues['question_en'].as_string().icontains(text, autoescape=True),
            )
            statement = statement.where(or_(Expression.title.icontains(text, autoescape=True),
                Expression.task.icontains(text, autoescape=True),
                Expression.memory_anchor.icontains(text, autoescape=True),
                Expression.learning_support['question_en'].as_string().icontains(text, autoescape=True),
                Expression.id.in_(questions),
                Expression.sentences.any(or_(Sentence.en.icontains(text, autoescape=True), Sentence.zh.icontains(text, autoescape=True))),
                Expression.scenes.any(Scene.name.icontains(text, autoescape=True)),
                Expression.words.any(Word.text.icontains(text, autoescape=True)),
                Expression.tags.any(Tag.name.icontains(text, autoescape=True))))
        if scene_id: statement = statement.where(Expression.scenes.any(Scene.id == scene_id))
        if scene_path:
            statement = statement.where(Expression.scenes.any(or_(Scene.name == scene_path, Scene.name.startswith(scene_path + ' / ', autoescape=True))))
        if tag_id: statement = statement.where(Expression.tags.any(Tag.id == tag_id))
        if word_id: statement = statement.where(Expression.words.any(Word.id == word_id))
        total = db.scalar(select(func.count()).select_from(statement.subquery()))
        rows = db.scalars(statement.order_by(Expression.updated_at.desc()).limit(limit).offset(offset)).all()
        return {'items': [serialize(e, include_questions=True) for e in rows], 'total': total, 'limit': limit, 'offset': offset}

    @app.get('/api/v1/expressions/{expression_id}')
    def read_expression(expression_id: str, db=Depends(db_session)):
        return serialize(find_expression(db, expression_id))

    @app.post('/api/v1/expressions/batch', status_code=201)
    def create_expression_batch(payload: ExpressionBatchCreate, db=Depends(db_session)):
        owner = current_owner()
        request_key = sha256(payload.client_request_id.encode()).hexdigest()
        # The first row reserves the original ID in the same namespace as single saves.
        item_keys = [payload.client_request_id] + [f'batch:{request_key}:{i}' for i in range(1, len(payload.items))]
        item_digests = ':'.join(payload_hash(item) for item in payload.items)
        digest = sha256(f'ownwords.expressions.batch.v1:{item_digests}'.encode()).hexdigest()
        try:
            with db.begin():
                # Wait for concurrent SQLite writes before checking the idempotency keys.
                db.execute(text('BEGIN IMMEDIATE'))
                existing = {item.client_request_id: item for item in db.scalars(select(Expression).where(
                    Expression.owner_id == owner, Expression.client_request_id.in_(item_keys),
                ))}
                if existing:
                    if len(existing) != len(item_keys) or any(item.request_hash != digest for item in existing.values()):
                        problem(409, 'IDEMPOTENCY_CONFLICT', '同一保存请求的内容已变化，请重新发起保存')
                    if any(item.deleted_at is not None for item in existing.values()):
                        problem(409, 'MATERIAL_DELETED', '这批表达中已有材料被删除，请重新发起保存')
                    expressions = [existing[key] for key in item_keys]
                else:
                    expressions = []
                    for key, item in zip(item_keys, payload.items):
                        expression = Expression(owner_id=owner, client_request_id=key, request_hash=digest)
                        db.add(expression)
                        with db.no_autoflush:
                            apply_fields(db, expression, item)
                        expressions.append(expression)
        except IntegrityError:
            problem(409, 'SAVE_CONFLICT', '关联内容刚刚发生变化，请重试保存')
        return {'items': [serialize(expression) for expression in expressions]}

    @app.post('/api/v1/expressions/bulk')
    def change_expression_batch(payload: ExpressionBulkChange, db=Depends(db_session)):
        revisions = {item.id: item.revision for item in payload.items}
        statement = select(Expression).where(Expression.owner_id == current_owner(), Expression.id.in_(revisions)).options(
            defer(Expression.learning_support),
        )
        if payload.operation == 'delete':
            statement = statement.options(lazyload(Expression.scenes), lazyload(Expression.tags))
        else:
            other_relation = Expression.tags if payload.operation == 'scenes' else Expression.scenes
            statement = statement.options(lazyload(other_relation), lazyload(Expression.words), lazyload(Expression.sentences))
        try:
            with db.begin():
                db.execute(text('BEGIN IMMEDIATE'))
                expressions = db.scalars(statement).all()
                if len(expressions) != len(revisions) or (payload.operation != 'delete' and any(
                    expression.deleted_at is not None for expression in expressions
                )):
                    problem(404, 'NOT_FOUND', '部分表达不可用，请刷新后重新选择')
                if any(expression.deleted_at is None and expression.revision != revisions[expression.id]
                       for expression in expressions):
                    problem(409, 'REVISION_CONFLICT', '部分表达已更新，请刷新后重新选择')
                if payload.operation == 'delete':
                    soft_delete_expressions(db, expressions)
                    count = len(expressions)
                else:
                    count = adjust_expression_associations(db, expressions, payload.operation, payload.mode, payload.names)
        except StaleDataError:
            problem(409, 'REVISION_CONFLICT', '部分表达已更新，请刷新后重新选择')
        except IntegrityError:
            problem(409, 'SAVE_CONFLICT', '关联内容发生变化，请重试')
        return {'count': count}

    @app.post('/api/v1/expressions', status_code=201)
    def create_expression(payload: ExpressionCreate, db=Depends(db_session)):
        digest = payload_hash(payload)
        def existing_request():
            item = db.scalar(select(Expression).where(Expression.owner_id == current_owner(), Expression.client_request_id == payload.client_request_id))
            if item and item.request_hash != digest:
                problem(409, 'IDEMPOTENCY_CONFLICT', '同一保存请求的内容已变化，请重新发起保存')
            if item and item.deleted_at is not None:
                problem(409, 'MATERIAL_DELETED', '这份表达已被删除，请重新发起保存')
            return item
        existing = existing_request()
        if existing: return serialize(existing)
        expression = Expression(owner_id=current_owner(), client_request_id=payload.client_request_id, request_hash=digest)
        db.add(expression)
        with db.no_autoflush:
            apply_fields(db, expression, payload)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            existing = existing_request()
            if existing: return serialize(existing)
            problem(409, 'SAVE_CONFLICT', '关联内容刚刚发生变化，请重试保存')
        return serialize(expression)

    @app.put('/api/v1/expressions/{expression_id}')
    def update_expression(expression_id: str, payload: ExpressionUpdate, db=Depends(db_session)):
        db.execute(text('BEGIN IMMEDIATE'))
        expression = find_expression(db, expression_id)
        if expression.revision != payload.expected_revision:
            problem(409, 'REVISION_CONFLICT', '这份材料已被更新，请重新载入后再编辑；当前输入仍保留')
        remember_expression_learning(db, expression)
        apply_fields(db, expression, payload)
        expression.updated_at = now()
        try:
            db.commit()
        except StaleDataError:
            db.rollback()
            problem(409, 'REVISION_CONFLICT', '材料同时发生了更新，请重新载入')
        except IntegrityError:
            db.rollback()
            problem(409, 'SAVE_CONFLICT', '关联内容发生变化，请重试')
        return serialize(expression)

    @app.delete('/api/v1/expressions/{expression_id}', status_code=204)
    def delete_expression(expression_id: str, db=Depends(db_session)):
        with db.begin():
            db.execute(text('BEGIN IMMEDIATE'))
            expression = db.scalar(select(Expression).where(
                Expression.id == expression_id, Expression.owner_id == current_owner(),
            ))
            if not expression:
                problem(404, 'NOT_FOUND', '找不到这份表达')
            soft_delete_expressions(db, [expression])
        return Response(status_code=204)

    @app.get('/api/v1/words')
    def words(sort: Literal['newest', 'oldest', 'az', 'za'] = 'newest',
              limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0), bank_id:str=Query('',max_length=80),q:str=Query('',max_length=100),db=Depends(db_session)):
        from ownwords.word_library import list_words
        return list_words(db,sort,limit,offset,bank_id,q)

    @app.get('/api/v1/words/{word_id}')
    def word_detail(word_id:str,db=Depends(db_session)):
        from ownwords.word_library import word_detail
        return word_detail(db,word_id)

    @app.get('/api/v1/library/stats')
    def stats(db=Depends(db_session)):
        active = (Expression.owner_id == current_owner(), Expression.deleted_at.is_(None))
        count = db.scalar(select(func.count()).select_from(Expression).where(*active))
        scene_count = db.scalar(select(func.count(func.distinct(ExpressionScene.scene_id))).join(Expression, Expression.id == ExpressionScene.expression_id).where(*active))
        word_count = db.scalar(select(func.count(func.distinct(ExpressionWord.word_id))).join(Expression, Expression.id == ExpressionWord.expression_id).where(*active))
        return {'expressions': count, 'scenes': scene_count, 'words': word_count}

    @app.post('/api/v1/transcriptions', status_code=202)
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
                        get_attempt(db, previous.attempt_id)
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
                attempt=get_attempt(db,attempt_id)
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

    @app.get('/api/v1/jobs/{job_id}')
    def job_status(job_id: str, db=Depends(db_session)):
        job = db.scalar(select(Job).where(Job.id == job_id, Job.owner_id == current_owner()))
        if not job: problem(404, 'NOT_FOUND', '任务不存在')
        if job.attempt_id:
            get_attempt(db, job.attempt_id)
        return {'id': job.id, 'status': job.status, 'text': job.result_text, 'elapsed_ms': job.elapsed_ms,
                'audio_id':job.audio_id,'metadata':(job.result_json or {}).get('result'),'error_code': job.error_code, 'error_message': job.error_message, 'created_at': iso(job.created_at)}

    @app.get('/api/v1/audio/{audio_id}')
    def get_audio(audio_id: str, db=Depends(db_session)):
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

    @app.get('/{path:path}', include_in_schema=False)
    def frontend(path: str):
        if path.startswith(('api/', 'health/')):
            problem(404, 'NOT_FOUND', '接口不存在')
        dist = ROOT / 'apps/web/dist'
        target = (dist / path).resolve()
        if target.is_relative_to(dist.resolve()) and target.is_file():
            return FileResponse(target)
        if (dist / 'index.html').exists(): return FileResponse(dist / 'index.html')
        return JSONResponse({'detail': {'code': 'FRONTEND_NOT_BUILT', 'message': '请运行 npm run dev，或先 npm run build'}}, status_code=404)

    from ownwords.accounts import install_auth
    install_auth(app,settings)
    return app

app = create_app()
