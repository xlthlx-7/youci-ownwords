"""Isolated UI contract fixture. Never loaded by the production app.
Run with OW_UI_DATA=<temporary directory> on port 18100. No cloud requests.
"""
import os
from pathlib import Path
from alembic import command
from alembic.config import Config
from ownwords.config import ROOT, Settings
from ownwords.main import create_app

settings = Settings(_env_file=None, storage_root=Path(os.environ['OW_UI_DATA']), database_url='',
    app_allowed_origins='http://127.0.0.1:18100', text_base_url='https://test.invalid/v1',
    text_model='controlled-ui-fixture', text_api_key='test-only', stt_base_url='', stt_model='', stt_api_key='')
config = Config(str(ROOT / 'apps/api/alembic.ini'))
config.attributes['settings'] = settings
command.upgrade(config, 'head')
app = create_app(settings)


class Fixture:
    def complete(self, system, context, schema):
        properties = schema['properties']
        if 'question' in properties:
            return {'question': '在项目讨论中，你有没有调整安排来兼顾不同同事需求的经历？'}
        if 'tasks' in properties:
            return {'tasks': ['介绍一次主动承担责任的经历', '说明如何推进项目交接', '介绍一次跨团队合作']}
        if 'words' in properties:
            return {'words': [{'text': word, 'meaning_zh': meaning, 'reason_zh': '适合描述项目中的具体行动'} for word, meaning in [('take ownership', '主动承担责任'), ('follow up', '跟进'), ('work with', '与……合作')]]}
        if 'reply' in properties:
            if context['messages']:
                return {'reply': '已经有具体行动了。你可以直接生成，也可以补充当时遇到的问题。', 'ready_to_generate': True, 'missing_information': []}
            return {'reply': '请说说一次你主动承担工作的经历，你具体做了什么？（受控测试问题）', 'ready_to_generate': False, 'missing_information': ['你本人做了什么']}
        if context['source'] == 'custom' and len(context['original_text']) < 8:
            return {'status': 'needs_input', 'material': None, 'warnings': [], 'missing_information': ['请补充你具体做了什么。（受控测试）']}
        from test_ai import material
        result = material()
        result['material']['memory_anchor'] = '测试记忆：我主动整理了项目交接。'
        result['material']['tags'] = ['主动担责', '推进协作']
        result['material']['title'] = '受控测试 · 项目交接'
        result['warnings'] = ['此结果来自 UI 测试夹具，用于验证交互，不代表真实 AI 生成效果。']
        return result

app.state.text_provider = Fixture()
