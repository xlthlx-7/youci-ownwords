from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

from fastapi.testclient import TestClient

from test_accounts import client, register


EXPRESSIONS = '/api/v1/expressions'
BATCH = EXPRESSIONS + '/batch'


def material(title, sentence):
    return {
        'source': 'custom',
        'title': title,
        'task': '项目会议口语',
        'original_text': f'{title}\n{sentence}',
        'scenes': ['工作 / 项目会议'],
        'tags': ['项目进度'],
        'sentences': [{'en': sentence, 'zh': '我们明天继续讨论。'}],
    }


def batch(*items):
    return {'client_request_id': str(uuid4()), 'items': list(items)}


def test_batch_saves_ordered_material_and_rejects_idempotency_conflicts(app):
    first = material('讨论计划', "Let's discuss the plan tomorrow.")
    second = material('安排时间', "Let's make time to follow up tomorrow.")
    request = batch(first, second)
    with TestClient(app) as web:
        saved = web.post(BATCH, json=request)
        assert saved.status_code == 201, saved.text
        items = saved.json()['items']
        assert [item['title'] for item in items] == [first['title'], second['title']]
        assert [item['original_text'] for item in items] == [first['original_text'], second['original_text']]
        assert items[0]['sentences'][0]['en'] == first['sentences'][0]['en']
        assert items[0]['scenes'] == items[1]['scenes']
        assert items[0]['tags'] == items[1]['tags']
        assert web.post(BATCH, json=request).json() == saved.json()
        for altered in ([second, first], [first], [first, {**second, 'title': '修改标题'}]):
            response = web.post(BATCH, json={**request, 'items': altered})
            assert response.status_code == 409, response.text
            assert response.json()['detail']['code'] == 'IDEMPOTENCY_CONFLICT'

        result = web.post(EXPRESSIONS, json={**first, 'client_request_id': request['client_request_id']})
        assert result.status_code == 409, result.text
        single_id = str(uuid4())
        assert web.post(EXPRESSIONS, json={**first, 'client_request_id': single_id}).status_code == 201
        result = web.post(BATCH, json={**request, 'client_request_id': single_id})
        assert result.status_code == 409, result.text
        assert web.get(EXPRESSIONS).json()['total'] == 3


def test_batch_rolls_back_material_and_associations_when_a_later_item_fails(app):
    first = material('讨论计划', "Let's discuss the plan tomorrow.")
    second = {**material('安排时间', "Let's make time to follow up tomorrow."), 'bank_word': 'missing'}
    request = batch(first, second)
    with TestClient(app) as web:
        rejected = web.post(BATCH, json=request)
        assert rejected.status_code == 422, rejected.text
        assert rejected.json()['detail']['code'] == 'INVALID_BANK_WORD'
        assert web.get(EXPRESSIONS).json()['total'] == 0
        assert web.get('/api/v1/scenes').json()['items'] == []
        assert web.get('/api/v1/tags').json()['items'] == []

        second.pop('bank_word')
        saved = web.post(BATCH, json=request)
        assert saved.status_code == 201, saved.text
        assert web.get(EXPRESSIONS).json()['total'] == 2


def test_batch_bounds_and_source_validation_without_echoing_input(app):
    item = material('私有笔记', 'A private sentence.')
    long_item = {**item, 'original_text': '私有笔记' * 1200, 'sentences': [{'en': 'a' * 4000, 'zh': '中' * 4000}]}
    many_sentences = {**item, 'sentences': item['sentences'] * 100}
    with TestClient(app) as web:
        for items in ([], [item] * 51, [{**item, 'source': 'word'}], [many_sentences] * 3, [long_item] * 20):
            rejected = web.post(BATCH, json=batch(*items))
            assert rejected.status_code == 422, rejected.text
            assert '私有笔记' not in rejected.text and 'private sentence' not in rejected.text
        assert web.get(EXPRESSIONS).json()['total'] == 0


def test_concurrent_batch_retry_and_account_isolation(app):
    app.state.settings.auth_enabled = True
    app.state.settings.app_allowed_origins = 'https://testserver'
    first = material('讨论计划', "Let's discuss the plan tomorrow.")
    second = material('安排时间', "Let's make time to follow up tomorrow.")
    request = batch(first, second)
    admin = client(app)
    member = client(app)
    register(app, admin, 'admin', True)
    register(app, member, 'member')
    barrier = Barrier(2, timeout=5)

    def save_as_admin():
        another = client(app)
        another.cookies.update(admin.cookies)
        barrier.wait()
        return another.post(BATCH, json=request)

    with ThreadPoolExecutor(2) as pool:
        futures = [pool.submit(save_as_admin) for _ in range(2)]
        first_response, second_response = [future.result() for future in futures]
    assert first_response.status_code == second_response.status_code == 201
    assert first_response.json() == second_response.json()
    assert admin.get(EXPRESSIONS).json()['total'] == 2
    assert member.get(EXPRESSIONS).json()['total'] == 0
    response = member.post(BATCH, json=request)
    assert response.status_code == 201, response.text
    assert [item['id'] for item in response.json()['items']] != [item['id'] for item in first_response.json()['items']]
    assert member.get(EXPRESSIONS).json()['total'] == 2
