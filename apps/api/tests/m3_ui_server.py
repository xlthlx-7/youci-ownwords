"""Temporary UI verification app, real local STT and text AI; no user learning data."""
import os
from pathlib import Path
from alembic import command
from alembic.config import Config
from ownwords.config import ROOT, Settings
from ownwords.main import create_app
from ownwords.schemas import ExpressionCreate
from ownwords.services import apply_fields
from ownwords.models import Expression
from ownwords.db import OWNER_ID
from test_ai import material

settings=Settings().model_copy(update={'storage_root':Path(os.environ['STORAGE_ROOT']),'database_url':'','app_allowed_origins':'http://127.0.0.1:18100'})
config=Config(str(ROOT/'apps/api/alembic.ini'));config.attributes['settings']=settings;command.upgrade(config,'head')
app=create_app(settings)
with app.state.session_factory() as db:
    expression=Expression(owner_id=OWNER_ID,client_request_id='ui-verification-material',request_hash='ui')
    db.add(expression)
    payload=ExpressionCreate(**{**material()['material'],'title':'语音验证样例 · 项目交接','source':'word','original_text':'工程验证用合成素材，不是用户经历。','client_request_id':'ui-verification-material'})
    apply_fields(db,expression,payload)
    db.commit()
