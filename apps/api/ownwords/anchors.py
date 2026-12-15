from ownwords.ownership import current_owner
"""Validated material generation with display-only incremental previews."""
import hashlib
import json
import logging
from pydantic import ValidationError
from fastapi import APIRouter,Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from ownwords.ai import BASE_PROMPT,PROMPTS,MATERIAL_PROMPT,validate_operation,checked_result,anchor_context
from ownwords.ai_schemas import AiInput,OUTPUTS

from ownwords.models import AiRequest,Tag,Scene
from ownwords.questions import event
from ownwords.json_preview import anchor_preview
from ownwords.services import problem
from ownwords.providers.text import CloudTextProvider
from ownwords.providers.transcription import ProviderError

logger=logging.getLogger(__name__)
RETRYABLE={'TEXT_INVALID_RESULT','TEXT_INVALID_RESPONSE','TEXT_INCOMPLETE','TEXT_TIMEOUT','TEXT_CONNECTION_ERROR'}

router=APIRouter(prefix='/api/v1/anchors',tags=['anchors'])


@router.post('/stream')
def stream_anchor(payload:AiInput,request:Request):
    validate_operation('anchor',payload)
    settings=request.state.settings;provider=request.app.state.text_provider;factory=request.app.state.session_factory
    if provider is None and not settings.text_configured:problem(503,'TEXT_NOT_CONFIGURED','尚未配置文本 AI 服务')
    context=anchor_context(payload)
    digest=hashlib.sha256(json.dumps(['anchor',payload.request_data()],sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    with factory() as db:
        previous=db.scalar(select(AiRequest).where(AiRequest.owner_id==current_owner(),AiRequest.client_request_id==payload.client_request_id))
        if previous:
            if previous.operation!='anchor' or previous.request_hash!=digest:problem(409,'AI_REQUEST_CONFLICT','请求内容已变化，请重新生成')
            if previous.status=='succeeded':
                return StreamingResponse(iter([event('done',{'result':previous.result})]),media_type='text/event-stream')
            if previous.status=='failed':problem(502,previous.error_code,previous.error_message)
            problem(409,'AI_IN_PROGRESS','上次生成尚未确认，请稍后恢复；不会自动重复调用')
        context['existing_tags']=list(db.scalars(select(Tag.name).where(Tag.owner_id==current_owner()).order_by(Tag.name).limit(100)))
        context['existing_scenes']=list(db.scalars(select(Scene.name).where(Scene.owner_id==current_owner(), Scene.deleted_at.is_(None)).order_by(Scene.name).limit(100)))
        record=AiRequest(owner_id=current_owner(),client_request_id=payload.client_request_id,request_hash=digest,operation='anchor');db.add(record)
        try:db.commit()
        except IntegrityError:
            db.rollback();problem(409,'AI_IN_PROGRESS','请求已提交，请稍后恢复')
        record_id=record.id
    def generate():
        completed=False
        try:
            yield event('start',{})
            client=provider or CloudTextProvider(settings);prompt=BASE_PROMPT+PROMPTS['anchor']+MATERIAL_PROMPT
            schema=OUTPUTS['anchor'].model_json_schema()
            # One logical request, at most two provider calls. Replays never restart this loop.
            for attempt in range(2):
                chunks=None
                try:
                    if hasattr(client,'stream_material'):chunks=client.stream_material(prompt,context,schema)
                    else:chunks=[json.dumps(client.complete(prompt,context,schema),ensure_ascii=False)]
                    raw='';last=None
                    for chunk in chunks:
                        raw+=chunk
                        if len(raw)>200_000:raise ProviderError('TEXT_INVALID_RESULT','生成内容过长，未保存')
                        try:preview=anchor_preview(raw)
                        except (ValueError,TypeError):preview=None
                        if preview is not None and preview!=last:
                            last=preview;yield event('preview',{'preview':preview})
                    result=checked_result('anchor',payload,json.loads(raw))
                    break
                except (ProviderError,ValueError,TypeError) as exc:
                    code=exc.code if isinstance(exc,ProviderError) else 'TEXT_INVALID_RESULT'
                    # Log structure only: never chat text, invalid field values, or secrets.
                    details=[{'path':list(e['loc']),'type':e['type']} for e in exc.errors(include_input=False,include_context=False)] if isinstance(exc,ValidationError) else []
                    logger.warning('anchor_generation_failed request=%s attempt=%s code=%s fields=%s',record_id,attempt+1,code,details)
                    if attempt or code not in RETRYABLE:raise
                    prompt+='\n本次为同一用户回答的纠错重生成。保留用户明确表达的事实和立场，不补造。请检查完整 JSON、正文字段和中英文对应、场景最多两层；正文较长时拆为最多六句，保留目标词。不要生成练习问题、分块或引用索引。'
                finally:
                    if hasattr(chunks,'close'):chunks.close()
            with factory() as db:
                record=db.get(AiRequest,record_id);record.status='succeeded';record.result=result;db.commit()
            completed=True
            yield event('done',{'result':result})
        except GeneratorExit:raise
        except Exception as exc:
            code=exc.code if isinstance(exc,ProviderError) else 'TEXT_INVALID_RESULT'
            message=exc.message if isinstance(exc,ProviderError) else '生成内容未通过完整校验，请调整回答后重试；预览未保存'
            with factory() as db:
                record=db.get(AiRequest,record_id);record.status='failed';record.error_code=code;record.error_message=message;db.commit()
            completed=True
            yield event('error',{'code':code,'message':message})
        finally:
            if not completed:
                with factory() as db:
                    record=db.get(AiRequest,record_id)
                    if record and record.status not in ('succeeded','failed'):
                        record.status='failed';record.error_code='AI_INTERRUPTED';record.error_message='生成连接中断，预览未保存，请重新生成';db.commit()
    return StreamingResponse(generate(),media_type='text/event-stream',headers={'Cache-Control':'no-cache','X-Accel-Buffering':'no'})
