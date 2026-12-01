"""Isolated recording UI fixture. Never used by the production application.
OW_UI_DATA must point at a fresh temporary directory. No external services.
"""
import os,json,time,threading
from pathlib import Path
from contextlib import asynccontextmanager
from alembic import command
from alembic.config import Config
from ownwords.config import ROOT,Settings
from ownwords.main import create_app
from ownwords.models import Expression
from ownwords.schemas import ExpressionCreate
from ownwords.services import apply_fields
from ownwords.db import OWNER_ID
from ownwords.worker import process_next,heartbeat_path
from ownwords.providers.transcription import TranscriptionResult
from test_ai import material
from test_training import Judge
settings=Settings(_env_file=None,storage_root=Path(os.environ['OW_UI_DATA']),database_url='',app_allowed_origins='http://127.0.0.1:18100',text_base_url='https://test.invalid/v1',text_model='test',text_api_key='test-only',stt_base_url='https://test.invalid/v1',stt_model='test',stt_api_key='test-only')
config=Config(str(ROOT/'apps/api/alembic.ini'));config.attributes['settings']=settings;command.upgrade(config,'head')
app=create_app(settings)
class SlowSpeech:
    def transcribe(self,path,mime):
        time.sleep(2)
        return TranscriptionResult('I took ownership of the handover.')
class SlowJudge(Judge):
    def complete(self,*args):
        time.sleep(2)
        result=super().complete(*args);result['summary_zh']='意思表达清楚了。';return result
app.state.text_provider=SlowJudge()
with app.state.session_factory() as db:
    e=Expression(owner_id=OWNER_ID,client_request_id='recording-ui-only',request_hash='test')
    db.add(e)
    payload=ExpressionCreate(**{**material()['material'],'source':'word','title':'录音交互验证 · 项目交接','original_text':'受控测试内容，不是用户经历。','memory_anchor':'受控测试：主动承担交接。','client_request_id':'recording-ui-only'})
    apply_fields(db,e,payload);db.commit();print('RECORDING_UI_EXPRESSION='+e.id,flush=True)
original_lifespan=app.router.lifespan_context
@asynccontextmanager
async def lifespan(application):
    async with original_lifespan(application):
        stop=threading.Event()
        def loop():
            while not stop.is_set():
                heartbeat_path(settings).write_text(json.dumps({'timestamp':time.time()}))
                if not process_next(app.state.session_factory,settings,SlowSpeech(),app.state.text_provider):stop.wait(.15)
        worker=threading.Thread(target=loop,daemon=True);worker.start()
        try:yield
        finally:
            stop.set();worker.join(10);heartbeat_path(settings).unlink(missing_ok=True)
app.router.lifespan_context=lifespan
