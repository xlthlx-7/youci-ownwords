from ownwords.ownership import current_owner
import fcntl
import json
import logging
import signal
import time
from datetime import datetime, timedelta, timezone
from sqlalchemy import select, update, text as sql_text
from pydantic import ValidationError
from ownwords.config import get_settings, Settings
from ownwords.db import make_engine, sessions
from ownwords.models import AudioAsset, Expression, Job, TrainingAttempt, TrainingUnit, now
from ownwords.providers.transcription import transcription_provider, ProviderError, TranscriptionProvider
from ownwords.service_settings import load_service_settings, ServiceConfigError


def heartbeat_path(settings: Settings):
    return settings.storage_root / '.worker-heartbeat'


def worker_alive(settings: Settings) -> bool:
    try:
        return time.time() - heartbeat_path(settings).stat().st_mtime < max(settings.stt_timeout_seconds+30,settings.text_timeout_seconds) + 15
    except OSError:
        return False


def process_next(factory, settings: Settings, provider: TranscriptionProvider, text_provider=None) -> bool:
    from ownwords.ownership import owner_context
    with factory() as db:
        if not settings.auth_enabled:
            from sqlalchemy import inspect
            from ownwords.models import Account
            if inspect(db.bind).has_table('accounts') and db.scalar(select(Account.id).limit(1)):
                raise RuntimeError('已有账号，请启用 AUTH_ENABLED 后重启执行器')
        job=db.scalar(select(Job).where(Job.status=='queued').order_by(Job.created_at).limit(1))
        if job is None:return False
        owner,job_id=job.owner_id,job.id
    with owner_context(owner):return _process_next(factory,settings,provider,text_provider,job_id)


def _process_next(factory, settings, provider, text_provider, job_id):
    with factory() as db:
        job = db.scalar(select(Job).where(Job.id == job_id, Job.owner_id == current_owner(), Job.status == 'queued').order_by(Job.created_at).limit(1))
        if job is None:
            return False
        if settings.auth_enabled:
            from ownwords.models import Account
            if not db.scalar(select(Account.id).where(Account.owner_id==job.owner_id,Account.active.is_(True))):
                job.status='failed';job.error_code='ACCOUNT_UNAVAILABLE';job.error_message='账号暂不可用';db.commit();return True
        claimed = db.execute(update(Job).where(Job.id == job.id, Job.status == 'queued').values(status='running', started_at=now()))
        if claimed.rowcount != 1:
            return False
        job_id = job.id
        kind = job.kind
        link_evaluation = False
        if kind not in ('transcription','evaluation') or (kind=='evaluation' and not job.attempt_id):
            job.status='failed';job.error_code='UNKNOWN_JOB';job.completed_at=now();db.commit();return True
        if kind=='transcription' and (job.result_json or {}).get('replaces_device_transcription'):
            job.status='failed';job.error_code='DEVICE_ONLY';job.error_message='请在手机上重新录音'
            job.completed_at=now();db.commit();return True
        if kind=='transcription':
            audio = db.get(AudioAsset, job.audio_id)
            if not audio or audio.owner_id!=job.owner_id:
                job.status='failed';job.error_code='AUDIO_NOT_FOUND';job.error_message='录音不存在';db.commit();return True
            path = settings.storage_root / audio.storage_key
            mime = audio.mime_type
        if job.attempt_id:
            attempt=db.scalar(select(TrainingAttempt).join(TrainingUnit, TrainingUnit.id==TrainingAttempt.unit_id)
                .join(Expression, Expression.id==TrainingUnit.expression_id).where(TrainingAttempt.id==job.attempt_id,
                    Expression.owner_id==current_owner(), Expression.deleted_at.is_(None)))
            link_evaluation = bool(attempt and attempt.practice_scope=='link' and kind=='evaluation')
            if not attempt or (attempt.practice_scope=='link' and not link_evaluation and not settings.links_enabled(job.owner_id)):
                job.status='failed';job.error_code='MATERIAL_DELETED';job.error_message='这份表达已被删除'
                job.completed_at=now();db.commit();return True
            if kind=='evaluation' and not link_evaluation: attempt.status='evaluating'
        db.commit()
    started = time.monotonic()
    text, code, message, result = '', '', '', None
    try:
        if kind=='evaluation':
            from ownwords.providers.text import CloudTextProvider
            judge=text_provider or CloudTextProvider(settings)
            if link_evaluation:
                from ownwords.link_assessment import evaluate
                result=evaluate(factory,settings,job_id,judge)
            else:
                from ownwords.training_evaluation import process_evaluation
                result=process_evaluation(factory,job_id,judge)
        else:
            transcript=provider.transcribe(path,mime)
            text,result=transcript.text,transcript.metadata
    except ProviderError as exc:
        code, message = exc.code, exc.message
    except (ValidationError,ValueError):
        code,message='INVALID_EVALUATION','AI 返回的反馈证据不完整，本轮未更新成绩；可核对文字后重新检查'
    except Exception:
        code, message = 'WORKER_ERROR', '任务处理失败或返回结构无效，请核对服务与材料后重试'
    with factory() as db:
        db.execute(sql_text('BEGIN IMMEDIATE'))
        job = db.get(Job, job_id)
        if job.status != 'running':
            return True
        if link_evaluation:
            from ownwords.link_assessment import complete
            complete(db,settings,job,result,code)
            result=None  # Only the version-checked practice response may reveal feedback.
        job.status = 'failed' if code else 'succeeded'
        job.result_text = text
        job.result_json = {**(job.result_json or {}),'result':result}
        job.error_code, job.error_message = code, message
        job.elapsed_ms = int((time.monotonic() - started) * 1000)
        job.completed_at = now()
        if job.attempt_id and not link_evaluation:
            attempt=db.get(TrainingAttempt,job.attempt_id)
            current=(attempt.evaluation_job_id if kind=='evaluation' else attempt.transcription_job_id)==job.id
            if current:
                if code: attempt.status='failed'
                elif kind=='transcription':
                    attempt.raw_transcript=text
                    attempt.status='awaiting_review'
        db.commit()
    return True


def recover_interrupted(factory, settings: Settings):
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=max(settings.stt_timeout_seconds+30,settings.text_timeout_seconds) + 30)
    with factory() as db:
        interrupted=db.scalars(select(Job).where(Job.status=='running',Job.started_at<cutoff)).all()
        for job in interrupted:
            if job.attempt_id:
                attempt=db.get(TrainingAttempt,job.attempt_id)
                if attempt and attempt.practice_scope=='link' and job.kind=='evaluation':
                    from ownwords.link_assessment import complete
                    from ownwords.ownership import owner_context
                    with owner_context(job.owner_id):
                        complete(db,settings,job,error='INTERRUPTED')
                elif attempt: attempt.status='failed'
            job.status='failed'
            job.error_code='INTERRUPTED'
            job.error_message='任务执行中断，请核对后手动重试'
            job.completed_at=now()
        db.commit()


def main():
    run(get_settings())


def run(settings: Settings):
    if settings.app_mode != 'local':
        raise SystemExit('M1 尚未实现服务器身份校验，不能以非本地模式启动。')
    settings.storage_root.mkdir(parents=True, exist_ok=True)
    engine = make_engine(settings)
    factory = sessions(engine, settings)
    running = True
    def stop(*_):
        nonlocal running
        running = False
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    from ownwords.notebook_worker import process_notebook, recover
    with (settings.storage_root / '.worker.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit('已有任务执行器，不能重复启动。') from None
        try:
            # Expired requests require user retry, never automatic rebilling.
            with factory() as db:
                recover(db,settings)
                db.commit()
            last_check = time.monotonic()
            while running:
                heartbeat_path(settings).write_text(json.dumps({'timestamp': time.time()}))
                try:
                    active=load_service_settings(settings)
                except ServiceConfigError:
                    time.sleep(1)
                    continue
                recover_interrupted(factory, active)
                if not process_next(factory, active, transcription_provider(active)):
                    if time.monotonic()-last_check>60:
                        with factory() as db:
                            recover(db,active)
                            db.commit()
                        last_check=time.monotonic()
                    try:
                        if process_notebook(factory,active):
                            continue
                    except Exception as exc:
                        logging.warning("Notebook queue unavailable (%s)",type(exc).__name__)
                    time.sleep(1)
        finally:
            heartbeat_path(settings).unlink(missing_ok=True)
            engine.dispose()

if __name__ == '__main__':
    main()
