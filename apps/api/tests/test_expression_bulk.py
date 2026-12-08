from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import func, select

from ownwords.models import AudioAsset, Expression, Job, PracticeRecord, TrainingUnit
from test_accounts import client, register
from test_foundation import payload
from test_word_learning import detail, seed_records


EXPRESSIONS = '/api/v1/expressions'
BULK = EXPRESSIONS + '/bulk'


def save(web, **changes):
    response = web.post(EXPRESSIONS, json={**payload(), **changes})
    assert response.status_code == 201, response.text
    return response.json()


def read(web, expression):
    response = web.get(EXPRESSIONS + '/' + expression['id'])
    assert response.status_code == 200, response.text
    return response.json()


def bulk(web, expressions, operation, **options):
    picked = [{'id': item['id'], 'revision': item['revision']} for item in expressions]
    return web.post(BULK, json={'items': picked, 'operation': operation, **options})


def names(expression, relation):
    return {value['name'] for value in expression[relation]}


def test_adjust_only_selected_associations_and_preserve_practice_identity(app):
    with TestClient(app) as web:
        one = save(web, scenes=['工作 / 交接'], tags=['Urgent'])
        two = save(web, scenes=['工作 / 会议'], tags=['主动担责'])
        with app.state.session_factory.begin() as db:
            units = db.scalars(select(TrainingUnit).where(TrainingUnit.expression_id == one['id'])).all()
            for unit in units:
                version = one['revision'] if unit.kind == 'sentence' else one['revision'] - 1
                unit.cues = {**unit.cues, 'question_en': 'How did you hand it over?', 'question_revision': version}
            unit_ids = {unit.id for unit in units}
        seed_records(app, one, 0, [(1, 0)])
        before = read(web, one)

        response = bulk(web, [one, two], 'scenes', mode='add', names=[' 工作／复盘 ', '工作 / 复盘'])
        assert response.status_code == 200 and response.json() == {'count': 2}, response.text
        adjusted, other = read(web, one), read(web, two)
        assert names(adjusted, 'scenes') == {'工作 / 交接', '工作 / 复盘'}
        assert names(other, 'scenes') == {'工作 / 会议', '工作 / 复盘'}
        assert adjusted['revision'] > before['revision'] and adjusted['sentences'] == before['sentences']
        assert adjusted['words'] == before['words'] and adjusted['original_text'] == before['original_text']
        assert adjusted['title'] == before['title'] and adjusted['task'] == before['task']
        assert adjusted['tags'] == before['tags'] and adjusted['practice_summary'] == before['practice_summary']
        with app.state.session_factory() as db:
            units = db.scalars(select(TrainingUnit).where(TrainingUnit.expression_id == one['id'])).all()
            assert {unit.id for unit in units} == unit_ids
            assert {unit.kind: unit.cues['question_revision'] for unit in units} == {
                'sentence': adjusted['revision'], 'paragraph': before['revision'] - 1,
            }
        shown = next(item for item in web.get(EXPRESSIONS).json()['items'] if item['id'] == one['id'])
        assert shown['sentences'][0]['question_en'] == 'How did you hand it over?'

        no_change = bulk(web, [adjusted], 'tags', mode='add', names=['URGENT', 'urgent'])
        assert no_change.status_code == 200 and no_change.json() == {'count': 0}
        assert read(web, one)['revision'] == adjusted['revision']
        removed = bulk(web, [adjusted, other], 'scenes', mode='remove', names=['工作／复盘', 'Never created'])
        assert removed.status_code == 200 and removed.json() == {'count': 2}
        assert names(read(web, one), 'scenes') == {'工作 / 交接'}
        assert not any(item['name'] == 'Never created' for item in web.get('/api/v1/scenes').json()['items'])

        cleared = bulk(web, [read(web, one), read(web, two)], 'tags', mode='replace', names=[])
        assert cleared.status_code == 200 and cleared.json() == {'count': 2}
        adjusted = read(web, one)
        assert not adjusted['tags'] and names(adjusted, 'scenes') == {'工作 / 交接'}
        moved = bulk(web, [adjusted, read(web, two)], 'scenes', mode='replace', names=[])
        assert moved.status_code == 200 and web.get(EXPRESSIONS, params={'unclassified': True}).json()['total'] == 2


def test_batch_stale_or_over_limit_changes_are_all_or_nothing(app):
    with TestClient(app) as web:
        one = save(web, tags=['Keep'])
        two = save(web, tags=[f'Tag {index}' for index in range(10)])
        one, two = read(web, one), read(web, two)
        overflow = bulk(web, [one, two], 'tags', mode='add', names=['New tag'])
        assert overflow.status_code == 422 and overflow.json()['detail']['code'] == 'BULK_ASSOCIATION_LIMIT'
        assert read(web, one) == one and read(web, two) == two
        assert not any(item['name'] == 'New tag' for item in web.get('/api/v1/tags').json()['items'])

        assert bulk(web, [two], 'scenes', mode='replace', names=['新场景']).status_code == 200
        stale = bulk(web, [one, two], 'delete')
        assert stale.status_code == 409 and stale.json()['detail']['code'] == 'REVISION_CONFLICT'
        assert read(web, one) == one and names(read(web, two), 'scenes') == {'新场景'}
        stale_edit = web.put(EXPRESSIONS + '/' + two['id'], json={
            **{k: value for k, value in payload().items() if k != 'client_request_id'},
            'expected_revision': two['revision'],
        })
        assert stale_edit.status_code == 409
        assert bulk(web, [one, one], 'delete').status_code == 422
        assert bulk(web, [one], 'scenes', mode='replace', names=['一级 / 二级 / 三级']).status_code == 422
        assert bulk(web, [one], 'tags', mode='remove', names=[]).status_code == 422
        assert bulk(web, [{'id': str(uuid4()), 'revision': 1} for _ in range(101)], 'delete').status_code == 422


def test_bulk_delete_is_owner_scoped_and_preserves_word_progress_and_recordings(app):
    settings = app.state.settings
    settings.auth_enabled = True
    settings.app_allowed_origins = 'https://testserver'
    settings.stt_base_url = 'https://test.invalid'
    settings.stt_model = 'test'
    settings.stt_api_key = SecretStr('test-key')
    owner, member = client(app), client(app)
    register(app, owner, 'admin', True)
    register(app, member, 'member')
    one, two = save(owner), save(owner, scenes=[])
    foreign = save(member)
    one, two, foreign = read(owner, one), read(owner, two), read(member, foreign)
    denied = bulk(owner, [one, foreign], 'delete')
    assert denied.status_code == 404 and read(owner, one) == one and read(member, foreign) == foreign
    assert bulk(owner, [one, foreign], 'tags', mode='add', names=['New tag']).status_code == 404

    seed_records(app, one, 0, [(1, 0), (4, 0), (4, 1)])
    practice = owner.get(EXPRESSIONS + '/' + one['id'] + '/practice').json()
    attempted = owner.post('/api/v1/practice/attempts', json={'unit_id': practice['units'][0]['id'],
        'stage': 1, 'client_request_id': str(uuid4())})
    assert attempted.status_code == 201, attempted.text
    uploaded = owner.post('/api/v1/transcriptions', data={'attempt_id': attempted.json()['id'], 'upload_key': str(uuid4())},
        files={'audio': ('a.webm', b'\x1aE\xdf\xa3' + b'\0' * 100)})
    assert uploaded.status_code == 202, uploaded.text
    job_id, audio_id = uploaded.json()['job_id'], uploaded.json()['audio_id']

    deleted = bulk(owner, [one, two], 'delete')
    assert deleted.status_code == 200 and deleted.json() == {'count': 2}, deleted.text
    assert bulk(owner, [one, two], 'delete').json() == {'count': 2}
    assert owner.get(EXPRESSIONS + '/' + one['id']).status_code == 404
    assert owner.get('/api/v1/jobs/' + job_id).status_code == 404
    assert owner.get('/api/v1/audio/' + audio_id).status_code == 404
    assert read(member, foreign) == foreign
    learned = detail(owner)
    assert learned['status'] == 'learned' and learned['saved_count'] == 0
    with app.state.session_factory() as db:
        assert db.get(Expression, one['id']).deleted_at is not None
        assert db.get(Job, job_id).error_code == 'MATERIAL_DELETED'
        assert settings.storage_root.joinpath(db.get(AudioAsset, audio_id).storage_key).is_file()
        assert db.scalar(select(func.count()).select_from(PracticeRecord)) == 3


def test_concurrent_bulk_writers_cannot_overwrite_other_edits(app):
    one = save(TestClient(app), scenes=[])
    rendezvous = Barrier(2, timeout=5)

    def edit(tag):
        web = TestClient(app)
        rendezvous.wait()
        return bulk(web, [one], 'tags', mode='add', names=[tag])

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(edit, ['First', 'Second']))
    assert sorted(response.status_code for response in results) == [200, 409]
    assert len(names(read(TestClient(app), one), 'tags')) == 1
