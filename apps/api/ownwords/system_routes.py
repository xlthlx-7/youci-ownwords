"""Liveness, readiness and client capability endpoints."""
from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from ownwords.dependencies import db_session
from ownwords.models import Expression
from ownwords.ownership import current_owner
from ownwords.worker import worker_alive

router = APIRouter()

@router.get('/health/live')
def live():
    return {'status': 'ok'}

@router.get('/health/ready')
def ready(request:Request,db=Depends(db_session)):
    db.execute(select(Expression.id).limit(0))
    return {'status': 'ok', 'database': 'ready', 'worker_running': worker_alive(request.state.settings)}

@router.get('/api/v1/system')
def system(request:Request, db=Depends(db_session)):
    settings=request.state.settings
    if settings.links_enabled(current_owner()):
        from ownwords.link_service import ensure_initialized
        ensure_initialized(db)
    return {'app': '有词 · OwnWords', 'stage': 'M5', 'mode': 'local', 'mobile_access':getattr(request.app.state,'mobile_access_enabled',False),
            'mobile_network':settings.mobile_access_profile if getattr(request.app.state,'mobile_access_enabled',False) else None,
            'capabilities': {'learning_groups': settings.learning_enabled(current_owner()),
                             'scene_library_v32': settings.scene_library_enabled(current_owner()),
                             'intent_confirmation': settings.intent_confirmation_enabled(current_owner()),
                             'intent_assist': settings.intent_assist_enabled(current_owner()),
                             'intent_practice': settings.intent_practice_enabled(current_owner()),
                             'link_confirmation': settings.links_enabled(current_owner()),
                             'link_training': settings.links_enabled(current_owner()), 'review_groups': settings.groups_enabled(current_owner()),
                             'link_review': settings.links_enabled(current_owner()) and settings.v3_review_enabled},
            'transcription': {'configured': settings.stt_configured, 'provider':settings.stt_provider, 'preview_available':not request.state.ios_app and settings.preview_available, 'worker_running': worker_alive(settings),
                              'device_transcript_available':bool(request.state.ios_app and request.state.user),
                              'draft_dictation':not request.state.ios_app and settings.draft_dictation_available},
            'text_ai': {'implemented': True, 'configured': settings.text_configured}, 'data_persistent': True}

