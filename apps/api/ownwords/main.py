from contextlib import asynccontextmanager
from uuid import uuid4
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError
from ownwords.config import Settings, get_settings
from ownwords.db import make_engine, sessions
from ownwords.ai import router as ai_router
from ownwords.batch_enrich import router as batch_enrich_router
from ownwords.training import router as training_router
from ownwords.review_routes import router as review_router
from ownwords.group_routes import router as group_router
from ownwords.learning_routes import router as learning_router
from ownwords.study_suggestions import router as study_suggestions_router
from ownwords.preview import router as preview_router
from ownwords.scenes import router as scenes_router
from ownwords.scene_library import router as scene_library_router
from ownwords.notebook import router as notebook_router
from ownwords.scene_notes import router as scene_notes_router
from ownwords.stories import router as story_router
from ownwords.paragraphs import router as paragraph_router
from ownwords.scene_search import router as scene_search_router
from ownwords.tags import router as tags_router
from ownwords.wordbanks import router as wordbanks_router
from ownwords.questions import router as questions_router
from ownwords.anchors import router as anchors_router
from ownwords.service_settings import router as service_settings_router, load_service_settings, ServiceConfigError
from ownwords.link_routes import router as link_router
from ownwords.expression_routes import router as expression_router
from ownwords.word_routes import router as word_router
from ownwords.recordings import router as recordings_router
from ownwords.system_routes import router as system_router
from ownwords.frontend_routes import router as frontend_router


def create_app(settings: Settings | None = None):
    settings = settings or get_settings()
    if settings.app_mode != 'local':
        raise RuntimeError('M1 尚未提供服务器登录鉴权；当前仅支持 APP_MODE=local。')
    engine = make_engine(settings)
    factory = sessions(engine, settings)

    @asynccontextmanager
    async def lifespan(app):
        yield
        engine.dispose()

    app = FastAPI(title='有词 · OwnWords', version='0.1.0', lifespan=lifespan)
    app.state.engine = engine
    app.state.session_factory = factory
    app.state.settings = settings
    app.state.text_provider = None
    from ownwords.intent_tokens import count_messages
    app.state.intent_token_counter = count_messages
    app.include_router(batch_enrich_router)
    app.include_router(ai_router)
    app.include_router(training_router)
    from ownwords.practice_preparation import router as practice_router
    app.include_router(practice_router)
    app.include_router(preview_router)
    app.include_router(scenes_router)
    app.include_router(scene_library_router)
    app.include_router(scene_search_router)
    app.include_router(scene_notes_router)
    app.include_router(notebook_router)
    app.include_router(paragraph_router)
    app.include_router(story_router)
    app.include_router(tags_router)
    app.include_router(wordbanks_router)
    app.include_router(questions_router)
    app.include_router(anchors_router)
    app.include_router(service_settings_router)
    from ownwords.accounts import router as account_router, admin_router
    app.include_router(account_router)
    app.include_router(admin_router)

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

    app.include_router(system_router)
    app.include_router(link_router)
    app.include_router(review_router)
    app.include_router(group_router)
    app.include_router(learning_router)
    app.include_router(study_suggestions_router)
    app.include_router(expression_router)
    app.include_router(word_router)
    app.include_router(recordings_router)
    app.include_router(frontend_router)

    from ownwords.accounts import install_auth
    install_auth(app,settings)
    return app

app = create_app()
