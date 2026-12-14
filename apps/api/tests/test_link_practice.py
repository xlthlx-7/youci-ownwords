from datetime import datetime, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from ownwords.models import (
    LinkAssessment,
    LinkDailyResult,
    LinkEvent,
    LinkPractice,
    LinkQuestion,
    PracticeRecord,
    SceneChunkLink,
    SenseExposure,
    TrainingAttempt,
    TrainingProgress,
    ChunkSense,
)
from ownwords.review_routes import study_day
from test_scene_links import sample, count, URL
from test_training import transcribe
from test_accounts import client, register, PASSWORD
from test_ios_accounts import ios_client

P = '/api/v1/link-practices'
X = '/api/v1/sense-exposures'
L = '/api/v1/links/'


def request(**kwargs):
    return dict(client_request_id=str(uuid4()), **kwargs)


@pytest.fixture
def web(app):
    settings = app.state.settings
    settings.v3_links_enabled = True
    settings.stt_base_url = 'https://test.invalid/v1'
    settings.stt_api_key = SecretStr('testing')
    settings.stt_model = 'test'
    return TestClient(app)


def save(c):
    data = c.post(URL, json=sample()).raise_for_status().json()
    return data, data['confirmed_links'][0]


def start(c, link, mode='auto'):
    data = request(link_id=link['link_id'], example_id=link['example_id'], mode=mode)
    r = c.post(P, json=data)
    assert r.status_code == 201, r.text
    assert c.post(P, json=data).json() == r.json()
    assert c.post(P, json=dict(data, mode='guided' if mode != 'guided' else 'free')).status_code == 409
    return r.json()


def action(c, p, verb, **kw):
    url = P + '/' + p['practice_id'] + '/events'
    body = request(action=verb, **kw)
    r = c.post(url, json=body)
    if r.status_code in (200,202):
        retry=c.post(url,json=body)
        assert retry.status_code==r.status_code and retry.json()==r.json()
    return r


def test_web_media_scope_and_provisional_assessment(app, web):
    material, link = save(web)
    p = start(web, link)
    assert set(p) == {'mode', 'scene', 'intent', 'practice_id'} and p['mode'] == 'recall'
    with app.state.session_factory() as db:
        assert count(db, TrainingAttempt) == 0
    aid = action(web, p, 'record').json()['attempt_id']
    assert action(web, p, 'record').json()['attempt_id'] == aid
    job = transcribe(app, web, {'id': aid}, 'Unwind.')
    assert web.get('/api/v1/jobs/' + job).json()['text'] == 'Unwind.'
    legacy = '/api/v1/training/attempts/' + aid
    assert web.get(legacy).status_code == 404
    for prefix in ('training', 'practice'):
        assert (
            web.post(
                '/api/v1/' + prefix + '/attempts/' + aid + '/evaluate',
                json=request(answer='Unwind.', transcription_job_id=job),
            ).status_code
            == 404
        )
    assert web.get(URL + '/' + material['id'] + '/practice').json()['attempts'] == []
    assert action(web, p, 'submit', transcription_job_id='other').status_code == 422
    result = action(web, p, 'submit', transcription_job_id=job).raise_for_status().json()
    assert result['outcome'] == 'recall_only' and not result['settled']
    assert action(web, p, 'forgot').status_code == 409
    history = web.get(P + '/' + p['practice_id']).json()
    assert history['assessment']['version'] == 1 and history['daily_result'] is None
    with app.state.session_factory() as db:
        assert count(db, LinkPractice) == count(db, TrainingAttempt) == count(db, LinkAssessment) == 1
        assert count(db, TrainingProgress) == count(db, PracticeRecord) == count(db, LinkDailyResult) == 0
        assert db.get(SceneChunkLink, link['link_id']).status == 'pending'
        assert db.get(TrainingAttempt, aid).practice_scope == 'link'
        assert not db.execute(text('PRAGMA foreign_key_check')).all()


class Provider:
    def __init__(self, q='How do you relax after work?', callback=None):
        self.q = q
        self.calls = 0
        self.callback = callback

    def complete(self, system, context, schema):
        self.calls += 1
        if self.callback:
            self.callback()
        return dict(applicable=True, question=self.q)


def test_free_whitelist_order_exposure_and_no_media(app, web):
    _, link = save(web)
    lid = link['link_id']
    prepare = L + lid + '/prepare'
    assert web.post(prepare, json=request()).status_code == 503
    assert web.post(P, json=request(link_id=lid, mode='free')).status_code == 409
    provider = app.state.text_provider = Provider()
    for _ in range(2):
        assert web.post(prepare, json=request()).json()['ready']
    assert provider.calls == 1
    p = start(web, link, 'free')
    assert set(p) == {'practice_id', 'mode', 'scene', 'question'}
    assert 'unwind' not in str(p).lower()
    assert action(web, p, 'hint', hint='target').status_code == 409
    for k in ('intent', 'anchor', 'target', 'sentence'):
        hint = action(web, p, 'hint').json()
        assert hint['hint'] == k and hint['shows_target'] == (k in ('target', 'sentence'))
    with app.state.session_factory() as db:
        assert count(db, SenseExposure) == 0
    shown = request(link_ids=[lid, lid], source='target')
    for _ in range(2):
        assert web.post(X, json=shown).json() == {'recorded': 1}
    assert web.post(X, json=dict(shown, source='sentence')).status_code == 409
    assert action(web, p, 'forgot').json()['outcome'] == 'forgot'
    p = start(web, link)
    assert p['mode'] == 'guided' and p['target'] == 'unwind'
    assert action(web, p, 'skip').json()['outcome'] == 'skipped'
    with app.state.session_factory() as db:
        assert count(db, SenseExposure) == 1 and count(db, TrainingAttempt) == 0
        assert count(db, LinkEvent) == 8
        assert count(db, LinkAssessment) == 2 and count(db, LinkDailyResult) == 0


@pytest.mark.parametrize(
    'q', ['How do you UnWiNd?', 'What makes unwinding easier?', 'How did you chill out?']
)
def test_rejects_answer_leak_including_variants(app, web, q):
    _, link = save(web)
    with app.state.session_factory.begin() as db:
        db.scalar(select(ChunkSense)).accepted_forms = ['chill out']
    provider = app.state.text_provider = Provider(q)
    payload = request()
    for _ in range(2):
        assert web.post(L + link['link_id'] + '/prepare', json=payload).status_code == 422
    assert provider.calls == 1
    with app.state.session_factory() as db:
        assert count(db, LinkQuestion) == 0


def test_late_generation_and_stale_submission(app, web):
    material, link = save(web)
    p = start(web, link)
    app.state.text_provider = Provider(
        callback=lambda: web.delete(URL + '/' + material['id']).raise_for_status()
    )
    assert web.post(L + link['link_id'] + '/prepare', json=request()).status_code == 409
    assert action(web, p, 'record').status_code == 409
    with app.state.session_factory() as db:
        assert count(db, LinkQuestion) == 0


def test_cross_owner_attempt_and_exposures(app, web):
    app.state.settings.auth_enabled = True
    app.state.settings.app_allowed_origins = 'https://testserver'
    a, b = client(app), client(app)
    register(app, a, 'admin', True)
    register(app, b, 'learner')
    _, link = save(a)
    p = start(a, link)
    assert action(b, p, 'hint').status_code == 404
    assert b.get(P + '/' + p['practice_id']).status_code == 404
    assert b.post(P, json=request(link_id=link['link_id'])).status_code == 404
    assert b.post(X, json=request(source='detail', link_ids=[link['link_id']])).status_code == 404
    assert b.post(L + link['link_id'] + '/prepare', json=request()).status_code == 404


def test_media_foreign_keys_and_business_day(app, web):
    _, link = save(web)
    p = start(web, link)
    aid = action(web, p, 'record').json()['attempt_id']
    with pytest.raises(IntegrityError), app.state.session_factory.begin() as db:
        db.get(TrainingAttempt, aid).practice_scope = 'sentence'
    with pytest.raises(IntegrityError), app.state.session_factory.begin() as db:
        db.get(LinkPractice, p['practice_id']).example_id = 'wrong'
    assert str(study_day(datetime(2026, 12, 13, 16, tzinfo=timezone.utc))) == '2026-12-14'


@pytest.mark.parametrize('confidence', [0.2, 0.92])
def test_ios_link_upload_never_enqueues_recognition(ios_server, confidence):
    from ownwords.worker import process_next
    from test_training import Speech

    ios_server.state.settings.v3_links_enabled = True
    browser = client(ios_server)
    register(ios_server, browser, 'admin', True)
    c = ios_client(ios_server)
    c.headers['Authorization'] = (
        'Bearer '
        + c.post('/api/v1/auth/login', json={'username': 'admin', 'password': PASSWORD}).json()[
            'session_token'
        ]
    )
    _, link = save(c)
    p = start(c, link)
    aid = action(c, p, 'record').json()['attempt_id']
    files = {'audio': ('a.wav', b'RIFF' + bytes(4) + b'WAVE' + bytes(64))}
    form = dict(attempt_id=aid, upload_key=str(uuid4()))
    assert c.post('/api/v1/transcriptions', data=form, files=files).status_code == 403
    form.update(
        device_transcript='Unwind',
        device_transcript_confidence=confidence,
        device_transcript_source='ios_on_device',
        device_transcript_uncertain='false',
    )
    result = c.post('/api/v1/transcriptions', data=form, files=files).raise_for_status().json()
    assert result['status'] == 'succeeded'
    if confidence < 0.6:
        assert action(c, p, 'submit', transcription_job_id=result['job_id']).status_code == 422
    checked = action(c, p, 'submit', answer='Unwind', transcription_job_id=result['job_id']).json()
    assert checked['source'] == ('device' if confidence > 0.6 else 'uncertain')
    assert not process_next(ios_server.state.session_factory, ios_server.state.settings, Speech())


def test_retry_transcription_and_correction_never_settle(app, web):
    from ownwords.worker import process_next
    from test_training import Speech

    class Broken:
        def transcribe(self, *args):
            raise ValueError('fail')

    _, link = save(web)
    p = start(web, link)
    aid = action(web, p, 'record').json()['attempt_id']
    data = dict(attempt_id=aid, upload_key=str(uuid4()))
    web.post(
        '/api/v1/transcriptions',
        data=data,
        files={'audio': ('a.webm', bytes.fromhex('1a45dfa3') + bytes(90))},
    ).raise_for_status()
    assert process_next(app.state.session_factory, app.state.settings, Broken())
    assert (
        web.post('/api/v1/training/attempts/' + aid + '/retry-transcription', json=request()).status_code
        == 404
    )
    jid = action(web, p, 'retry').raise_for_status().json()['job_id']
    assert process_next(app.state.session_factory, app.state.settings, Speech('I relax.'))
    assert web.get(P + '/' + p['practice_id']).json()['transcription_job_id'] == jid
    result = action(web, p, 'submit', transcription_job_id=jid, answer='I unwind.').json()
    assert result['source'] == 'manual_correction' and result['outcome'] == 'feedback_only'


def test_exposure_time_and_hint_resume(app, web):
    _, link = save(web)
    p = start(web, link)
    hint = action(web, p, 'hint').json()
    assert web.get(P + '/' + p['practice_id']).json()['hints'] == [hint]
    aid = action(web, p, 'record').json()['attempt_id']
    assert web.post('/api/v1/training/attempts/' + aid + '/caption-viewed').json() == {'hints_used': 0}
    jid = transcribe(app, web, {'id': aid}, 'Unwind')
    assert action(web, p, 'submit', transcription_job_id=jid).json()['outcome'] == 'prompted_recall'
    assert web.post(X, json=request(link_ids=[link['link_id']], source='feedback')).status_code == 200
    with app.state.session_factory() as db:
        assert db.get(LinkAssessment, (p['practice_id'], 1)).evidence['prior_exposure'] is False
    new = start(web, link, 'recall')
    aid = action(web, new, 'record').json()['attempt_id']
    jid = transcribe(app, web, {'id': aid}, 'Unwind')
    assert action(web, new, 'submit', transcription_job_id=jid).json()['outcome'] == 'prompted_recall'


def test_existing_attempt_defaults_to_sentence_after_upgrade(app, web):
    from alembic import command
    from alembic.config import Config
    from ownwords.config import ROOT
    from test_training import start as sentence_start

    material, _ = save(web)
    old = sentence_start(web, web.get(URL + '/' + material['id'] + '/practice').json())
    config = Config(str(ROOT / 'apps/api/alembic.ini'))
    config.attributes['settings'] = app.state.settings
    command.downgrade(config, '0012_library_indexes')
    command.upgrade(config, 'head')
    with app.state.session_factory() as db:
        assert db.get(TrainingAttempt, old['id']).practice_scope == 'sentence'
        assert not db.execute(text('PRAGMA foreign_key_check')).all()


def test_one_winner_per_day_and_versioned_source(app, web):
    from datetime import date

    _, link = save(web)
    p = start(web, link)
    result = action(web, p, 'forgot').json()
    with app.state.session_factory.begin() as db:
        practice = db.get(LinkPractice, p['practice_id'])
        assert count(db, LinkDailyResult) == 0
        values = dict(
            owner_id=practice.owner_id,
            link_id=practice.link_id,
            practice_id=practice.id,
            study_day=date.fromisoformat(result['study_day']),
            assessment_version=1,
            policy_version=1,
            before={},
            after={},
        )
    with pytest.raises(IntegrityError), app.state.session_factory.begin() as db:
        db.add(LinkDailyResult(**dict(values, assessment_version=2)))
    # Only seed a result in this test. The M3 submission itself never schedules.
    with app.state.session_factory.begin() as db:
        db.add(LinkDailyResult(**values))
    assert web.get(P + '/' + p['practice_id']).json()['daily_result'] == dict(
        practice_id=p['practice_id'], version=1
    )
    with pytest.raises(IntegrityError), app.state.session_factory.begin() as db:
        db.add(LinkDailyResult(**values))


def test_same_sense_exposure_crosses_scenes_but_not_meanings(app, web):
    data = sample()
    first = data['confirmed_links'][0]
    data['confirmed_links'] = [first, dict(first, scene='周末'), dict(first, gloss_zh='舒缓压力')]
    links = web.post(URL, json=data).raise_for_status().json()['confirmed_links']
    assert len(links) == 3
    shown = next(link for link in links if link['scene'] == '周末')
    assert web.post(X, json=request(source='detail', link_ids=[shown['link_id']])).status_code == 200
    for link in links:
        assert start(web, link)['mode'] == ('guided' if link['gloss_zh'] == first['gloss_zh'] else 'recall')
    with app.state.session_factory() as db:
        assert count(db, SenseExposure) == 1


def test_two_targets_on_one_sentence_have_separate_questions(app, web):
    data = sample()
    en = data['sentences'][0]['en']
    start_char = en.index('take a walk')
    second = dict(
        data['confirmed_links'][0],
        word='take a walk',
        quote='take a walk',
        gloss_zh='散步',
        intent_zh='说明我会做什么',
        start_char=start_char,
        end_char=start_char + len('take a walk'),
    )
    data['confirmed_links'].append(second)
    links = web.post(URL, json=data).raise_for_status().json()['confirmed_links']
    assert links[0]['unit_id'] == links[1]['unit_id']
    for link in links:
        q = 'How do you relax?' if link['word'] == 'unwind' else 'What do you do outdoors?'
        app.state.text_provider = Provider(q)
        assert (
            web.post(
                L + link['link_id'] + '/prepare', json=request(example_id=link['example_id'])
            ).status_code
            == 200
        )
        assert start(web, link, 'free')['question'] == q
    with app.state.session_factory() as db:
        assert count(db, LinkQuestion) == 2
