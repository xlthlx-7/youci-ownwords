"""Liveness, readiness and client capability endpoints."""
from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from ownwords.dependencies import db_session
from ownwords.models import Expression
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
def system(request:Request):
    settings=request.state.settings
    return {'app': '有词 · OwnWords', 'stage': 'M3', 'mode': 'local', 'mobile_access':getattr(request.app.state,'mobile_access_enabled',False),
            'mobile_network':settings.mobile_access_profile if getattr(request.app.state,'mobile_access_enabled',False) else None,
            'transcription': {'configured': settings.stt_configured, 'provider':settings.stt_provider, 'preview_available':settings.preview_available, 'worker_running': worker_alive(settings),
                              'device_transcript_available':bool(request.state.ios_app and request.state.user)},
            'text_ai': {'implemented': True, 'configured': settings.text_configured}, 'data_persistent': True}

