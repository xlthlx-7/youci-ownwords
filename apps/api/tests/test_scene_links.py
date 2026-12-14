from concurrent.futures import ThreadPoolExecutor
from datetime import date
from hashlib import sha256
import json
from uuid import uuid4

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from ownwords.config import ROOT
from ownwords.db import OWNER_ID
from ownwords.initialize_links import run
from ownwords.models import (
    SceneChunkLink,
    LinkExample,
    SceneIntent,
    Scene,
    Word,
    Expression,
    TrainingUnit,
    ChunkSense,
    ProgressInitialization,
    OperationReceipt,
    now,
)
from ownwords.schemas import ExpressionCreate
from ownwords.services import payload_hash
from test_accounts import client, register

URL = '/api/v1/expressions'


CONTRACT = json.loads((ROOT / 'docs/contracts/scene-links-v3.json').read_text())


def sample():
    from copy import deepcopy

    return dict(deepcopy(CONTRACT['create']), client_request_id=str(uuid4()))


@pytest.fixture
def enabled(app):
    app.state.settings.v3_links_enabled = True
    return TestClient(app)


def count(db, model):
    return db.scalar(select(func.count()).select_from(model))


def test_disabled_and_hash_compatibility(app):
    c = TestClient(app)
    assert not c.get('/api/v1/system').json()['capabilities']['link_confirmation']
    data = sample()
    assert c.post(URL, json=data).status_code == 403
    del data['confirmed_links']
    old = ExpressionCreate(**data).model_dump(exclude={'client_request_id', 'confirmed_links'})
    assert (
        payload_hash(ExpressionCreate(**data))
        == sha256(json.dumps(old, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    )
    item = c.post(URL, json=data).json()
    assert 'confirmed_links' not in item
    app.state.settings.v3_links_enabled = True
    assert c.post(URL, json=data).json()['confirmed_links'] == []
    with app.state.session_factory() as db:
        assert count(db, SceneChunkLink) == count(db, ProgressInitialization) == 0


def test_only_explicit_combinations_and_same_day_replay(app, enabled):
    data = sample()
    with ThreadPoolExecutor(2) as pool:
        responses = list(pool.map(lambda _: enabled.post(URL, json=data), range(2)))
    assert [r.status_code for r in responses] == [201, 201]
    item = responses[0].json()
    assert item == responses[1].json()
    assert item['link_summary'] == CONTRACT['first_summary']
    (link,) = item['confirmed_links']
    assert link['unit_id'] == item['sentences'][0]['unit_id']
    assert link['status'] == 'pending' and link['due_on'] is None and link['scene'] == '下班 / 闲聊'
    assert enabled.get(URL + '/' + item['id']).json()['confirmed_links'] == [link]
    data['confirmed_links'][0]['gloss_zh'] = '休息'
    assert enabled.post(URL, json=data).status_code == 409
    data['client_request_id'] = str(uuid4())
    other = enabled.post(URL, json=data).json()['confirmed_links'][0]
    assert other['link_id'] != link['link_id']
    data = sample()
    data['confirmed_links'][0]['scene'] = '周末'
    assert enabled.post(URL, json=data).json()['link_summary']['created'] == 1
    with app.state.session_factory() as db:
        assert count(db, SceneChunkLink) == count(db, LinkExample) == 3
        assert count(db, ChunkSense) == count(db, SceneIntent) == 2
        assert count(db, ProgressInitialization) == 1


@pytest.mark.parametrize(
    'change',
    [
        dict(start_char=5),
        dict(end_char=999),
        dict(quote='Unwind'),
        dict(word='take a walk'),
        dict(scene='开会'),
        dict(word='not here'),
        dict(sentence_index=1),
        dict(unit_id='another-unit'),
    ],
)
def test_second_invalid_choice_rolls_back_everything(app, enabled, change):
    data = sample()
    data['confirmed_links'].append({**data['confirmed_links'][0], **change})
    assert enabled.post(URL, json=data).status_code == 422
    with app.state.session_factory() as db:
        for model in [
            Expression,
            Word,
            Scene,
            TrainingUnit,
            ChunkSense,
            SceneIntent,
            SceneChunkLink,
            LinkExample,
            ProgressInitialization,
            OperationReceipt,
        ]:
            assert count(db, model) == 0
    data.pop('confirmed_links')
    assert enabled.post(URL, json=data).status_code == 201


def test_edit_add_example_version_and_rollback(enabled):
    data = sample()
    item = enabled.post(URL, json=data).json()
    url = URL + '/' + item['id']
    data.update(expected_revision=item['revision'], client_request_id=str(uuid4()), title='新标题')
    data['confirmed_links'] = [
        dict(
            scene='周末',
            word='take a walk',
            gloss_zh='散步',
            intent_zh='活动',
            sentence_index=0,
            quote='take a walk',
            start_char=18,
            end_char=29,
        )
    ]
    assert enabled.put(url, json=data).status_code == 422
    assert enabled.get(url).json()['title'] == item['title']
    data['confirmed_links'][0]['unit_id'] = item['sentences'][0]['unit_id']
    result = enabled.put(url, json=data)
    assert result.status_code == 200, result.text
    assert len(result.json()['confirmed_links']) == 2
    assert enabled.put(url, json=data).json() == result.json()
    data['client_request_id'] = str(uuid4())
    assert enabled.put(url, json=data).status_code == 409


def test_reconcile_across_sources_disabled_switch_and_preserve_history(app, enabled):
    first = enabled.post(URL, json=sample()).json()
    link_id = first['confirmed_links'][0]['link_id']
    with app.state.session_factory.begin() as db:
        link = db.get(SceneChunkLink, link_id)
        link.status, link.due_on, link.independent_streak = 'active', date(2027, 1, 2), 3
    data = sample()
    data['confirmed_links'][0]['word'] = 'UNWIND'
    second = enabled.post(URL, json=data).json()
    assert second['link_summary'] == CONTRACT['new_example_summary']
    assert second['confirmed_links'][0]['due_on'] == '2027-01-02'
    data.pop('confirmed_links')
    data.pop('client_request_id')
    url = URL + '/' + second['id']
    update = enabled.put(url, json=dict(data, expected_revision=second['revision'], title='改标题')).json()
    assert update['confirmed_links'][0]['status'] == 'active'
    data['sentences'][0]['en'] = 'I like walking.'
    assert (
        enabled.put(url, json=dict(data, expected_revision=update['revision'])).json()['confirmed_links']
        == []
    )
    assert enabled.get(URL + '/' + first['id']).json()['confirmed_links'][0]['status'] == 'active'
    app.state.settings.v3_links_enabled = False
    assert enabled.delete(URL + '/' + first['id']).status_code == 204
    with app.state.session_factory() as db:
        link = db.get(SceneChunkLink, link_id)
        assert (link.status, link.independent_streak, link.due_on) == ('paused', 3, date(2027, 1, 2))
        assert not any(row.active for row in db.scalars(select(LinkExample)))
    app.state.settings.v3_links_enabled = True
    assert enabled.post(URL, json=sample()).json()['confirmed_links'][0]['status'] == 'paused'


@pytest.mark.parametrize('operation', ['scenes', 'delete', 'words', 'archived'])
def test_detach_or_delete_last_example(app, enabled, operation):
    item = enabled.post(URL, json=sample()).json()
    key = item['confirmed_links'][0]['link_id']
    if operation == 'archived':
        with app.state.session_factory.begin() as db:
            link = db.get(SceneChunkLink, key)
            link.status, link.archived_at = 'archived', now()
    if operation == 'words':
        data = sample()
        for k in ('confirmed_links', 'client_request_id'):
            del data[k]
        assert enabled.put(
            URL + '/' + item['id'], json=dict(data, expected_revision=item['revision'], words=[])
        ).is_success
    else:
        change = (
            dict(operation='scenes', mode='replace', names=['周末'])
            if operation == 'scenes'
            else dict(operation='delete')
        )
        change['items'] = [dict(id=item['id'], revision=item['revision'])]
        assert enabled.post(URL + '/bulk', json=change).is_success
    with app.state.session_factory() as db:
        assert db.get(SceneChunkLink, key).status == ('archived' if operation == 'archived' else 'paused')
        assert not db.scalar(select(LinkExample)).active


def test_owners_and_composite_foreign_keys(app, enabled):
    app.state.settings.auth_enabled = True
    app.state.settings.app_allowed_origins = 'https://testserver'
    a, b = client(app), client(app)
    register(app, a, 'admin', True)
    register(app, b, 'learner')
    data = sample()
    first = a.post(URL, json=data).json()
    app.state.settings.v3_link_owners = OWNER_ID
    assert b.post(URL, json=data).status_code == 403
    assert not b.get('/api/v1/system').json()['capabilities']['link_confirmation']
    app.state.settings.v3_link_owners = ''
    second = b.post(URL, json=data).json()
    assert b.get(URL + '/' + first['id']).status_code == 404
    assert first['confirmed_links'][0]['link_id'] != second['confirmed_links'][0]['link_id']
    with pytest.raises(IntegrityError), app.state.session_factory.begin() as db:
        db.scalar(select(LinkExample).filter_by(owner_id=OWNER_ID)).unit_id = second['sentences'][0][
            'unit_id'
        ]
    with pytest.raises(IntegrityError), app.state.session_factory.begin() as db:
        link = db.scalar(select(SceneChunkLink).filter_by(owner_id=OWNER_ID))
        link.scene_id = db.scalar(select(Scene.id).filter_by(owner_id=OWNER_ID, name='周末'))


def test_old_database_upgrade_initialize_once_and_reopen(app):
    config = Config(str(ROOT / 'apps/api/alembic.ini'))
    config.attributes['settings'] = app.state.settings
    command.downgrade(config, '0010_keyword_practice_counts')
    factory = app.state.session_factory
    with factory.begin() as db:
        db.execute(
            text(
                "INSERT INTO expressions (id,owner_id,client_request_id,request_hash,title,source,task,original_text,memory_anchor,revision,created_at,updated_at) VALUES ('old','local-owner','legacy-id','hash','旧材料','custom','','原稿','小区',1,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)"
            )
        )
    command.upgrade(config, 'head')
    assert run(factory)['pending'] == 1
    with ThreadPoolExecutor(2) as pool:
        assert sum(r['initialized'] for r in pool.map(lambda _: run(factory, True), range(2))) == 1
    with factory.begin() as db:
        assert db.get(Expression, 'old').memory_anchor == '小区'
        assert not db.execute(text('PRAGMA foreign_key_check')).all()
        assert count(db, SceneChunkLink) == 0
    app.state.settings.v3_links_enabled = True
    item = TestClient(app).post(URL, json=sample()).json()
    key = item['confirmed_links'][0]['link_id']
    with factory.begin() as db:
        db.get(SceneChunkLink, key).independent_streak = 2
    app.state.engine.dispose()
    assert run(factory, True)['skipped'] == 1
    with factory() as db:
        assert db.get(SceneChunkLink, key).independent_streak == 2


def test_release_marker_resets_preexisting_links_once(app, enabled):
    item = enabled.post(URL, json=sample()).json()
    key = item['confirmed_links'][0]['link_id']
    factory = app.state.session_factory
    with factory.begin() as db:
        # Simulate an experimental link created before the initial V3 release.
        db.delete(db.scalar(select(ProgressInitialization)))
        link = db.get(SceneChunkLink, key)
        link.status = 'active'
        link.interval_days = 14
        link.due_on = date(2027, 1, 1)
        link.last_settled_at = now()
        link.last_outcome = 'independent'
        link.independent_streak = 3
    assert run(factory) == dict(initialized=0, pending=1, skipped=0, links=1)
    assert enabled.get(URL + '/' + item['id']).json()['confirmed_links'][0]['status'] == 'active'
    assert run(factory, True, OWNER_ID)['initialized'] == 1
    with factory() as db:
        link = db.get(SceneChunkLink, key)
        assert link.status == 'pending' and link.independent_streak == 0
        assert (link.interval_days, link.due_on, link.last_settled_at, link.last_outcome) == (None,) * 4
        assert db.scalar(select(LinkExample)).active
        assert db.get(Expression, item['id']).memory_anchor == '小区'


def test_confirm_three_limit_and_quote_boundary(app, enabled):
    data = sample()
    data['confirmed_links'] *= 4
    assert enabled.post(URL, json=data).status_code == 422
    data['confirmed_links'] = data['confirmed_links'][:1]
    data['sentences'][0]['en'] = '🌇 I unwinding unwind'
    assert enabled.post(URL, json=data).status_code == 422
    data['sentences'][0]['en'] = '🌇 I unwind'
    data['confirmed_links'][0]['end_char'] = 11
    assert enabled.post(URL, json=data).status_code == 422
    with app.state.session_factory() as db:
        assert not count(db, Expression)


def test_inflection_and_isolated_other_sense(enabled):
    data = sample()
    data['confirmed_links'][0].update(
        word='take a walk',
        quote='took a walk',
        start_char=2,
        end_char=13,
        gloss_zh='散步',
        intent_zh='谈论运动',
    )
    data['sentences'][0].update(en='I took a walk.')
    assert enabled.post(URL, json=data).status_code == 201
    first = enabled.post(URL, json=sample()).json()
    other = CONTRACT['same_word_other_sense']
    data = sample()
    data['sentences'] = [dict(en=other['en'], zh=other['zh'])]
    data['confirmed_links'][0].update(
        scene=other['scene'],
        intent_zh=other['intent_zh'],
        gloss_zh=other['gloss_zh'],
        start_char=2,
        end_char=8,
    )
    second = enabled.post(URL, json=data).json()
    assert first['confirmed_links'][0]['link_id'] != second['confirmed_links'][0]['link_id']


def test_new_unit_replaces_last_example_in_same_transaction(app, enabled):
    data = sample()
    item = enabled.post(URL, json=data).json()
    key = item['confirmed_links'][0]['link_id']
    data.update(expected_revision=item['revision'], client_request_id=str(uuid4()))
    data['sentences'][0]['en'] += ' Every evening.'
    response = enabled.put(URL + '/' + item['id'], json=data)
    assert response.status_code == 200, response.text
    (current,) = response.json()['confirmed_links']
    assert current['unit_id'] != item['sentences'][0]['unit_id']
    assert current['link_id'] == key and current['status'] == 'pending'
    with app.state.session_factory() as db:
        assert count(db, LinkExample) == 2
        assert (
            db.scalar(select(LinkExample).filter_by(active=True)).verified_revision
            == response.json()['revision']
        )


def test_reordered_sentences_bind_to_the_existing_unit(enabled):
    data = sample()
    data['sentences'].append(dict(en='Time to go home.', zh='该回家了。'))
    item = enabled.post(URL, json=data).json()
    data.update(expected_revision=item['revision'], client_request_id=str(uuid4()))
    data['sentences'].reverse()
    data['confirmed_links'][0].update(sentence_index=1, unit_id=item['sentences'][0]['unit_id'])
    response = enabled.put(URL + '/' + item['id'], json=data)
    assert response.status_code == 200, response.text
    assert response.json()['link_summary'] == dict(created=0, reused=1, examples_added=0)
    assert response.json()['confirmed_links'][0]['sentence_index'] == 1
