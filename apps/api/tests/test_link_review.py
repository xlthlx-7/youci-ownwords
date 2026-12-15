from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import select
from ownwords import review_routes
from ownwords.models import LinkAssessment, LinkDailyResult, LinkEvent, Job, SceneChunkLink
from ownwords.review_policy import Schedule, settle, study_day
from ownwords.worker import process_next, _process_next, recover_interrupted
from ownwords.providers.transcription import ProviderError
from test_link_practice import request, save, start, action, Provider, L, P, X
from test_scene_links import count, CONTRACT
from test_training import transcribe

pytest_plugins = ['test_link_practice']
PREF = '/api/v1/review-preferences'
BASE = datetime(2026, 12, 1, 1, tzinfo=timezone.utc)
GOOD = 'A walk helps me unwind.'


def test_ladder_protection_and_eligibility():
    state = Schedule()
    at = BASE - timedelta(days=24)
    for days in (3, 7, 14, 30, 30):
        state = settle(state, at, 'independent')
        assert state.interval_days == days and state.due_on == study_day(at) + timedelta(days=days)
        assert state.can_archive == (state.independent_streak >= 5)
        assert Schedule.restore(state.snapshot()) == state
        assert not settle(state, at + timedelta(days=days - 1), 'independent')
        at += timedelta(days=days)
    assert state.due_on.isoformat() == '2027-01-30'
    assert settle(state, at + timedelta(days=4), 'independent').can_archive
    late = BASE.replace(hour=15, minute=59)
    state = Schedule(
        due_on=study_day(late) + timedelta(days=1),
        last_settled_at=late,
        independent_streak=4,
        interval_days=30,
    )
    short = settle(state, late + timedelta(minutes=2), 'independent')
    assert (
        short.reason == 'under_12h'
        and short.independent_streak == 4
        and short.interval_days == 1
        and not short.can_archive
    )
    assert settle(state, late + timedelta(hours=12), 'independent').can_archive
    for outcome in (
        'skipped',
        'verifying',
        'check_intent',
        'unsuitable',
        'withdrawn',
        'self_check',
        'feedback_only',
    ):
        assert settle(state, at, outcome) is None
    for outcome in ('assisted', 'self_success', 'needs_practice', 'forgot', 'alternative', 'recall_only'):
        assert settle(state, at, outcome).independent_streak == 0
    assert settle(state, at, 'independent', 'sentence') is None


def consent(c, value):
    rev = c.get(PREF).raise_for_status().json()['revision']
    data = request(semantic_enabled=value, expected_revision=rev)
    for _ in range(2):
        assert c.post(PREF, json=data).raise_for_status().json()['semantic_enabled'] is value


@pytest.fixture
def use(app, web, monkeypatch):
    app.state.settings.v3_review_enabled = True
    app.state.settings.v3_semantic_enabled = True
    app.state.text_provider = Provider()
    clock = [BASE]
    monkeypatch.setattr(review_routes, 'now', lambda: clock[0])
    assert web.get('/api/v1/system').json()['capabilities']['link_review']
    assert not web.get(PREF).json()['semantic_enabled']
    consent(web, True)
    _, link = save(web)
    web.post(L + link['link_id'] + '/prepare', json=request()).raise_for_status()
    return link, clock


class Judge:
    def __init__(self, **options):
        self.options = options
        self.calls = 0

    def complete(self, system, context, schema):
        self.calls += 1
        assert set(context) == {'question', 'intent', 'target', 'answer', 'sense'}
        return {
            **dict(
                applicable=True,
                confident=True,
                meaning='covered',
                usage='used',
                meaning_quote=context['answer'],
                target_quote='unwind',
                feedback='说清了放松方式。',
            ),
            **self.options,
        }


def submit(app, web, p, said=GOOD, **kw):
    aid = action(web, p, 'record').raise_for_status().json()['attempt_id']
    job = transcribe(app, web, {'id': aid}, said)
    return action(web, p, 'submit', transcription_job_id=job, **kw).raise_for_status().json()


def read(web, p):
    return web.get(P + '/' + p['practice_id']).raise_for_status().json()['assessment']


def verify(app, web, p, judge=None):
    assert process_next(app.state.session_factory, app.state.settings, None, judge or Judge())
    return read(web, p)


@pytest.mark.parametrize('mode', ['recall', 'free', 'guided'])
def test_chunk_only(app, web, use, mode):
    link, clock = use
    p = start(web, link, mode)
    r = submit(app, web, p, 'Unwind.')
    assert r['settled'] and r['independent_streak'] == 0 and r['due_on'] == '2026-12-02'
    assert r['outcome'] == ('prompted_recall' if mode == 'guided' else 'recall_only')
    assert not process_next(app.state.session_factory, app.state.settings, None)
    clock[0] += timedelta(days=1)
    assert start(web, link)['mode'] == 'free'


@pytest.mark.parametrize('case', CONTRACT['future']['assessment_cases'])
def test_contract_cases(app, web, use, case):
    link, _ = use
    p = start(web, link, 'free')
    if case['hints']:
        for _ in range(3):
            action(web, p, 'hint').raise_for_status()
    said = case['answer']
    if case.get('source'):
        r = submit(app, web, p, GOOD, answer=said)
    else:
        r = submit(app, web, p, said)
    if r['outcome'] == 'verifying':
        assert 'target' not in r and not r['settled']
        judge = Judge(usage='absent', target_quote='') if 'relax' in said else Judge()
        r = verify(app, web, p, judge)
        assert judge.calls == 1
    assert r['outcome'] == case['expected']
    if r['outcome'] == 'ask_alternative_reason':
        assert r['meaning_result'] == 'covered' and r['chunk_result'] == 'absent'
        assert 'target' not in r and 'reference' not in r and 'comment' not in r
        assert not r['settled']
        r = action(web, p, 'respond', expected_version=2, choice='alternative').raise_for_status().json()
        assert r['settled'] and r['target'] == 'unwind' and r['due_on'] == '2026-12-02'
        assert action(web, p, 'respond', expected_version=2, choice='forgot').status_code == 409
    elif r['outcome'] == 'independent':
        assert r['independent_streak'] == 1 and r['due_on'] == '2026-12-04' and not r['can_archive']
    elif r['outcome'] in ('check_intent', 'feedback_only'):
        assert not r['settled'] and r['due_on'] is None
    else:
        assert r['independent_streak'] == 0 and r['interval_days'] == 1


@pytest.mark.parametrize(
    'options',
    [{'confident': False}, {'meaning_quote': 'not spoken'}, {'target_quote': 'wind'}, {'usage': 'absent'}],
)
def test_unreliable_or_ungrounded(app, web, use, options):
    p = start(web, use[0], 'free')
    submit(app, web, p)
    r = verify(app, web, p, Judge(**options))
    assert not r['settled'] and r['outcome'] == 'self_check'
    assert action(web, p, 'respond', choice='unsuitable', expected_version=2).json()['due_on'] is None


def test_variants_exposure_and_correction(app, web, use):
    link, clock = use
    p = start(web, link, 'free')
    submit(app, web, p, 'I unwound by walking.')
    first = verify(app, web, p, Judge(target_quote='unwound'))
    assert first['outcome'] == 'independent'
    web.post(X, json=request(source='feedback', link_ids=[link['link_id']])).raise_for_status()
    clock[0] += timedelta(minutes=1)
    second = start(web, link, 'free')
    submit(app, web, second)
    r = verify(app, web, second)
    assert r['outcome'] == 'assisted' and not r['settled'] and r['reason'] == 'same_day'
    r = action(web, p, 'correct', expected_version=first['version']).raise_for_status().json()
    assert r['previous_due_on'] == '2026-12-04' and r['due_on'] == '2026-12-02'
    assert read(web, second)['settled'] and r['independent_streak'] == 0
    with app.state.session_factory() as db:
        assert count(db, LinkDailyResult) == 1 and count(db, LinkAssessment) == 5


def test_forgot_first_early_cross_day_replay(app, web, use):
    link, clock = use
    p = start(web, link)
    first = action(web, p, 'forgot').json()
    assert first['settled']
    clock[0] += timedelta(seconds=1)
    q = start(web, link, 'free')
    submit(app, web, q)
    r = verify(app, web, q)
    assert r['reason'] == 'same_day' and r['due_on'] == '2026-12-02'
    assert r['revision'] == first['revision']
    clock[0] += timedelta(days=1)
    later = start(web, link, 'free')
    submit(app, web, later)
    assert verify(app, web, later)['due_on'] == '2026-12-05'
    fixed = action(web, p, 'correct', expected_version=1).raise_for_status().json()
    assert fixed['due_on'] == '2026-12-04'
    assert read(web, later)['reason'] == 'early'
    with app.state.session_factory() as db:
        assert count(db, LinkDailyResult) == 1


def test_disabled_manual_override_replay(app, web, use):
    link, clock = use
    consent(web, False)
    for day in range(2):
        p = start(web, link, 'free')
        r = submit(app, web, p)
        assert not r['settled'] and r['outcome'] == 'self_check'
        r = action(web, p, 'respond', choice='self_success', expected_version=1).raise_for_status().json()
        assert r['settled'] and r['can_defer'] == bool(day) and r['independent_streak'] == 0
        if not day:
            earlier = p
            clock[0] += timedelta(days=1)
    assert not process_next(app.state.session_factory, app.state.settings, None)
    r = (
        action(web, p, 'manual_review', expected_version=2, expected_revision=r['revision'])
        .raise_for_status()
        .json()
    )
    assert r['due_on'] == '2026-12-05' and not r['can_defer']
    assert action(web, earlier, 'correct', expected_version=2).json()['due_on'] == r['due_on']
    with app.state.session_factory() as db:
        assert len(db.scalars(select(LinkEvent).filter_by(kind='manual_review')).all()) == 1


def test_late_and_cancelled(app, web, use):
    link, clock = use
    first = start(web, link, 'free')
    job = submit(app, web, first)['evaluation_job_id']
    clock[0] += timedelta(seconds=1)
    second = start(web, link)
    waiting = action(web, second, 'forgot').json()
    assert waiting['pending_earlier'] and not waiting['can_archive']
    assert _process_next(app.state.session_factory, app.state.settings, None, Judge(), job)
    assert read(web, first)['settled'] and not read(web, second)['settled']
    clock[0] += timedelta(days=3)
    p = start(web, link, 'free')
    submit(app, web, p)
    action(web, p, 'correct', expected_version=1).raise_for_status()
    assert not process_next(app.state.session_factory, app.state.settings, None)
    assert read(web, p)['outcome'] == 'withdrawn'


@pytest.mark.parametrize('reason', ['off', 'interrupted', 'quota', 'during'])
def test_worker_failure_does_not_settle_or_retry(app, web, use, reason):
    p = start(web, use[0], 'free')
    job = submit(app, web, p)['evaluation_job_id']

    class ErrorJudge(Judge):
        def complete(self, *args):
            if reason == 'quota':
                raise ProviderError('AI_QUOTA_EXCEEDED', '额度不足')
            if reason == 'during':
                action(web, p, 'correct', expected_version=1).raise_for_status()
            return super().complete(*args)

    judge = ErrorJudge()
    if reason == 'off':
        consent(web, False)
    if reason == 'interrupted':
        with app.state.session_factory.begin() as db:
            j = db.get(Job, job)
            j.status = 'running'
            j.started_at = datetime(2000, 1, 1)
        recover_interrupted(app.state.session_factory, app.state.settings)
        r = read(web, p)
    else:
        r = verify(app, web, p, judge)
    assert not r['settled'] and r['outcome'] == ('withdrawn' if reason == 'during' else 'self_check')
    if reason == 'off':
        assert not judge.calls
    assert not process_next(app.state.session_factory, app.state.settings, None)


def test_concurrent_first_result(app, web, use):
    link, _ = use
    attempts = [start(web, link) for _ in range(2)]
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(lambda p: action(web, p, 'forgot').raise_for_status(), attempts))
    assert sum(read(web, p)['settled'] for p in attempts) == 1
    with app.state.session_factory() as db:
        assert count(db, LinkDailyResult) == 1 and db.get(SceneChunkLink, link['link_id']).interval_days == 1


def test_blind_entry_history_and_due(app, web, use):
    link, clock = use
    url = '/api/v1/review-next'
    assert web.get(url).raise_for_status().json() == {'link_id': link['link_id']}
    p = start(web, link)
    submit(app, web, p, 'unwind')
    assert web.get(url).json() == {'link_id': None}
    hist = web.get(L + link['link_id'] + '/history').json()
    assert hist['items'][0]['practice_id'] == p['practice_id']
    clock[0] += timedelta(days=1)
    assert web.get(url).json() == {'link_id': link['link_id']}
    assert start(web, link)['mode'] == 'free'


def test_only_due_30_day_success_offers_archive(app, web, use):
    link, clock = use
    clock[0] = BASE - timedelta(days=24)
    for step, days in enumerate([3, 7, 14, 30, 30], 1):
        p = start(web, link, 'free')
        submit(app, web, p)
        r = verify(app, web, p)
        assert r['can_archive'] == (step == 5)
        assert r['independent_streak'] == step and r['interval_days'] == days
        if step == 4:
            clock[0] += timedelta(days=29)
            early = start(web, link, 'free')
            submit(app, web, early)
            preview = verify(app, web, early)
            assert not preview['can_archive'] and preview['due_on'] == '2026-12-31'
            clock[0] += timedelta(days=1)
        else:
            clock[0] += timedelta(days=days)
    assert r['due_on'] == '2027-01-30'
    with app.state.session_factory() as db:
        assert db.get(SceneChunkLink, link['link_id']).status == 'active'
        assert count(db, LinkDailyResult) == 5


@pytest.mark.parametrize('choice', ['alternative', 'unsuitable'])
def test_replace_question_without_reusing_rejected_prompt(app, web, use, choice):
    link, _ = use
    p = start(web, link, 'free')
    submit(app, web, p, 'I relax on a walk.')
    verify(app, web, p, Judge(usage='absent', target_quote=''))
    r = action(web, p, 'respond', choice=choice, expected_version=2).raise_for_status().json()
    assert r['settled'] == (choice == 'alternative')
    assert web.post(P, json=request(link_id=link['link_id'], mode='free')).status_code == 409
    prepare = L + link['link_id'] + '/prepare'
    assert web.post(prepare, json=request()).status_code == 422
    app.state.text_provider = Provider('What makes a busy day easier for you?')
    web.post(prepare, json=request()).raise_for_status()
    assert start(web, link, 'free')['question'] != p['question']


def test_budget_consent_and_private_history(app, web, monkeypatch):
    import json
    import httpx
    from pydantic import SecretStr
    from test_accounts import client, register
    from ownwords.models import TextUsage
    from ownwords.providers import text

    settings = app.state.settings
    settings.auth_enabled = settings.v3_review_enabled = settings.v3_semantic_enabled = True
    settings.app_allowed_origins = 'https://testserver'
    settings.text_base_url = 'https://test.invalid'
    settings.text_api_key = SecretStr('mock')
    settings.text_model = 'mock'
    app.state.text_provider = Provider()
    a, b = client(app), client(app)
    register(app, a, 'admin', True)
    register(app, b, 'learner')
    consent(b, True)
    assert not a.get(PREF).json()['semantic_enabled']
    _, link = save(b)
    b.post(L + link['link_id'] + '/prepare', json=request()).raise_for_status()
    p = start(b, link, 'free')
    submitted = submit(app, b, p)
    assert a.get(P + '/' + p['practice_id']).status_code == 404
    assert a.get(L + link['link_id'] + '/history').status_code == 404
    assert action(a, p, 'correct', expected_version=1).status_code == 404
    assert not a.get('/api/v1/review-next').json()['link_id']
    original = text.CloudTextProvider

    def mock(req):
        payload = json.loads(req.content)
        context = json.loads(payload['messages'][1]['content'])
        verdict = Judge().complete('', context, {})
        return httpx.Response(
            200,
            json={'choices': [{'message': {'content': json.dumps(verdict)}}], 'usage': {'total_tokens': 17}},
        )

    monkeypatch.setattr(text, 'CloudTextProvider', lambda s: original(s, httpx.MockTransport(mock)))
    assert process_next(app.state.session_factory, settings, None)
    assert not _process_next(app.state.session_factory, settings, None, None, submitted['evaluation_job_id'])
    assert read(b, p)['outcome'] == 'independent'
    with app.state.session_factory() as db:
        usage = db.scalars(select(TextUsage)).one()
        assert usage.charged == 17 and usage.owner_id == db.get(SceneChunkLink, link['link_id']).owner_id


def test_chinese_hint_and_repeat_are_not_independent(app, web, use):
    link, _ = use
    p = start(web, link, 'free')
    action(web, p, 'hint').raise_for_status()
    submit(app, web, p)
    assert verify(app, web, p)['outcome'] == 'assisted'
    p = start(web, link, 'free')
    submit(app, web, p, 'unwind unwind')
    assert verify(app, web, p)['outcome'] == 'self_check'


def test_mutated_material_blocks_judgement(app, web, use):
    from ownwords.models import ChunkSense

    link, _ = use
    p = start(web, link, 'free')
    submit(app, web, p)
    with app.state.session_factory.begin() as db:
        db.scalar(select(ChunkSense)).gloss_zh = '解开缠绕的线'
    judge = Judge()
    assert process_next(app.state.session_factory, app.state.settings, None, judge)
    assert not judge.calls
    assert web.get(P + '/' + p['practice_id']).status_code == 409
    with app.state.session_factory() as db:
        assert count(db, LinkDailyResult) == 0
        assert db.get(LinkAssessment, (p['practice_id'], 2)).outcome == 'invalidated'


def test_exposure_at_open_survives_beijing_day_change(app,web,use):
    link,clock=use
    web.post(X,json=request(source='detail',link_ids=[link['link_id']])).raise_for_status()
    prompt=start(web,link,'free')
    clock[0]+=timedelta(days=1)
    submit(app,web,prompt)
    result=verify(app,web,prompt)
    assert result['outcome']=='assisted' and not result['independent_streak']
