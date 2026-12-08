from concurrent.futures import ThreadPoolExecutor
from threading import Event
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select

from ownwords import budget
from ownwords.models import TextUsage
from ownwords.providers.text import CloudTextProvider
from test_accounts import client, register
from test_foundation import payload


ENRICH = '/api/v1/ai/batch-enrich'


def material(*sentences):
    return {'client_request_id': str(uuid4()), 'title': '工作交接', 'task': '说明如何推进项目',
            'original_text': '这些是私人笔记', 'sentences': list(sentences)}


class FixedProposal:
    def __init__(self, result):
        self.result = result
        self.contexts = []

    def complete(self, system, context, schema):
        self.contexts.append(context)
        assert 'index' in system and 'translations' in schema['properties']
        return self.result


def test_enrich_preserves_each_nonblank_side_and_filters_unfounded_metadata(app):
    initial = material({'en': '  I took ownership of the handover.  ', 'zh': ''},
                       {'en': ' ', 'zh': ' 我们需要尽早跟进。 '},
                       {'en': 'The report is ready.', 'zh': '报告已完成。'})
    provider = FixedProposal({
        'translations': [{'index': 1, 'en': 'We should follow up early.', 'zh': '改写中文'},
                         {'index': 0, 'en': 'Do not replace me', 'zh': ' 我负责交接。 '},
                         {'index': 2, 'en': 'Wrong English', 'zh': '改写已有译文'}],
        'scenes': ['工作', '项目讨论', '工作／项目讨论', '新造场景', '超过 / 两层 / 场景'],
        'tags': ['主动担责', '主动担责', '项目讨论', '跟进进度'],
        'words': ['take ownership', 'follow up', 'report', 'retail', 'fictional phrase', 'owners'],
        'learning_support': {
            'outline_zh': ['负责交接', '跟进报告'], 'keywords_en': ['follow up', 'fictional phrase'],
            'question_en': 'How did you help with the handover?', 'paragraphs': [[0, 1, 2]],
            'chunks': [{'sentence_index': 0, 'text': 'took ownership', 'meaning_zh': '承担责任'},
                       {'sentence_index': 1, 'text': 'never said', 'meaning_zh': '无依据'}],
            'target_usages': [{'word': 'take ownership', 'sentence_index': 0, 'quote': 'took ownership'},
                              {'word': 'fictional phrase', 'sentence_index': 0, 'quote': 'took ownership'},
                              {'word': 'follow up', 'sentence_index': 1, 'quote': 'follow up'}],
        },
    })
    app.state.text_provider = provider
    with TestClient(app) as web:
        row = web.post('/api/v1/expressions', json={**payload(),
            'scenes': ['工作', '工作 / 项目讨论'], 'tags': ['主动担责']})
        assert row.status_code == 201, row.text
        response = web.post(ENRICH, json=initial)
        assert response.status_code == 200, response.text
        result = response.json()
        assert result['sentences'] == [{'en': initial['sentences'][0]['en'], 'zh': '我负责交接。'},
            {'en': 'We should follow up early.', 'zh': initial['sentences'][1]['zh']}, initial['sentences'][2]]
        assert provider.contexts[0]['existing_scenes'] == ['工作 / 项目讨论']
        assert provider.contexts[0]['existing_tags'] == ['主动担责']
        assert result['scenes'] == ['工作 / 项目讨论']
        assert result['tags'] == ['主动担责', '跟进进度']
        assert result['words'] == ['take ownership', 'follow up', 'report']
        assert result['learning_support']['keywords_en'] == ['follow up']
        assert result['learning_support']['target_usages'] == [
            {'word': 'take ownership', 'sentence_index': 0, 'quote': 'took ownership'},
            {'word': 'follow up', 'sentence_index': 1, 'quote': 'follow up'},
        ]
        assert len(result['learning_support']['chunks']) == 1
        assert web.post(ENRICH, json=initial).json() == result
        assert len(provider.contexts) == 1
        assert web.post(ENRICH, json={**initial, 'title': 'Changed'}).status_code == 409
        assert web.post('/api/v1/ai/complete', json={'source': 'custom', 'original_text': '测试',
            'client_request_id': initial['client_request_id']}).status_code == 409
        assert web.get('/api/v1/expressions').json()['total'] == 1
        material_fields = {key: result[key] for key in ('scenes', 'tags', 'words', 'sentences', 'learning_support')}
        saved = web.post('/api/v1/expressions/batch', json={'client_request_id': str(uuid4()),
            'items': [{**material_fields, 'source': 'custom', 'title': initial['title']}]})
        assert saved.status_code == 201, saved.text
        item = saved.json()['items'][0]
        assert item['sentences'][0]['highlights'] == ['took ownership']
        assert item['sentences'][1]['highlights'] == ['follow up']


def test_missing_translation_does_not_invent_an_empty_source_and_hides_invalid_support(app):
    initial = material({'en': '', 'zh': ''}, {'en': 'We never met the client.', 'zh': ''})
    app.state.text_provider = FixedProposal({
        'translations': [{'index': 0, 'en': 'Invented.', 'zh': '虚构事实'}, {'index': 1, 'zh': '我们从没见过客户。'}],
        'scenes': ['工作 / 交接', '另一个场景'], 'words': ['meet the client', 'resign'],
        'learning_support': {'target_usages': [{'word': 'meet the client', 'sentence_index': 1, 'quote': 'met the client'},
                                               {'word': 'resign', 'sentence_index': 1, 'quote': 'met the client'}]},
    })
    with TestClient(app) as web:
        response = web.post(ENRICH, json=initial)
        assert response.status_code == 200, response.text
        result = response.json()
        assert result['sentences'] == [initial['sentences'][0], {'en': 'We never met the client.', 'zh': '我们从没见过客户。'}]
        assert result['learning_support'] is None and any('1 句缺少' in warning for warning in result['warnings'])
        assert result['scenes'] == ['工作 / 交接']
        assert result['words'] == ['met the client']
        assert '虚构事实' not in response.text

        app.state.text_provider = None
        all_blank = web.post(ENRICH, json=material({'en': ' ', 'zh': ''}))
        assert all_blank.status_code == 200 and all_blank.json()['sentences'] == [{'en': ' ', 'zh': ''}]
        invalid = web.post(ENRICH, json=material({'en': '私有内容' * 1001, 'zh': ''}))
        assert invalid.status_code == 422 and '私有内容' not in invalid.text
        not_configured = web.post(ENRICH, json={**initial, 'client_request_id': str(uuid4())})
        assert not_configured.status_code == 503 and not_configured.json()['detail']['code'] == 'TEXT_NOT_CONFIGURED'


def test_simultaneous_enrichment_replays_once_after_pending(app):
    started, release = Event(), Event()

    class WaitingProposal:
        calls = 0

        def complete(self, system, context, schema):
            self.calls += 1
            started.set()
            assert release.wait(5)
            return {'translations': [{'index': 0, 'zh': '我们应当尽早跟进。'}]}

    provider = WaitingProposal()
    app.state.text_provider = provider
    body = material({'en': 'We should follow up early.', 'zh': ''})
    with ThreadPoolExecutor(1) as pool:
        first = pool.submit(lambda: TestClient(app).post(ENRICH, json=body))
        try:
            assert started.wait(5)
            pending = TestClient(app).post(ENRICH, json=body)
            assert pending.status_code == 409 and pending.json()['detail']['code'] == 'AI_IN_PROGRESS'
        finally:
            release.set()
        saved = first.result()
    assert saved.status_code == 200 and TestClient(app).post(ENRICH, json=body).json() == saved.json()
    assert provider.calls == 1


def test_enrichment_uses_existing_account_budget_and_cached_failures(app, monkeypatch):
    settings = app.state.settings
    settings.auth_enabled = True
    settings.app_allowed_origins = 'https://testserver'
    settings.text_base_url = 'https://test.invalid'
    settings.text_model = 'test'
    settings.text_api_key = SecretStr('test-key')
    http_calls = []

    def fail_upstream(request):
        http_calls.append(request.url)
        return httpx.Response(502)

    transport = httpx.MockTransport(fail_upstream)
    monkeypatch.setattr('ownwords.batch_enrich.CloudTextProvider', lambda settings: CloudTextProvider(settings, transport))
    admin, member = client(app), client(app)
    register(app, admin, 'admin', True)
    member_data = register(app, member, 'learner')
    quota = admin.put('/api/v1/admin/users/' + member_data['id'], json={'active': True, 'daily_limit': 1})
    assert quota.status_code == 200, quota.text
    body = material({'en': 'We should follow up early.', 'zh': ''})
    first = member.post(ENRICH, json=body)
    assert first.status_code == 502 and first.json()['detail']['code'] == 'TEXT_HTTP_ERROR'
    assert member.post(ENRICH, json=body).json() == first.json()
    assert len(http_calls) == 1
    out_of_quota = member.post(ENRICH, json=material({'en': 'A second request.', 'zh': ''}))
    assert out_of_quota.status_code == 429 and out_of_quota.json()['detail']['code'] == 'AI_QUOTA_EXCEEDED'
    assert admin.post(ENRICH, json=body).status_code == 502
    assert len(http_calls) == 2
    with app.state.session_factory() as db:
        ledger = db.scalars(select(TextUsage).where(TextUsage.day == budget.today())).all()
        assert len(ledger) == 2 and len({entry.owner_id for entry in ledger}) == 2
