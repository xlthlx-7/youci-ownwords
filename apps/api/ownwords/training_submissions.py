"""Practice submissions and state transitions; retain endpoint transaction boundaries."""
from ownwords.ownership import current_owner, account_operation
import re
from sqlalchemy import func, select, update, text
from sqlalchemy.exc import IntegrityError
from ownwords.keyword_feedback import tokens
from ownwords.models import AudioAsset, TrainingAttempt, Job, now
from ownwords.services import find_expression, problem
from ownwords.training_schemas import AttemptCreate, AnswerCheck, Prepare, DrillAnswer, ServerTranscription
from ownwords.training_context import PracticeContext
from ownwords.training_queries import get_unit, get_attempt, attempt_view
from ownwords.training_evaluation import sentence_feedback
from ownwords.training_results import save_evaluation

def create_sentence_attempt(payload:AttemptCreate,runtime:PracticeContext):
    with runtime.session_factory() as db:
        unit=get_unit(db,payload.unit_id)
        if unit.kind!='sentence' or payload.stage not in (1,4):problem(422,'SENTENCE_REQUIRED','请选择一句进行练习')
    return create_attempt(payload,runtime)


def create_attempt(payload:AttemptCreate,runtime:PracticeContext):
    with runtime.session_factory() as db:
        previous=db.scalar(select(TrainingAttempt).where(TrainingAttempt.owner_id==current_owner(),TrainingAttempt.client_request_id==payload.client_request_id))
        if previous:
            if (previous.unit_id,previous.stage,previous.focus,previous.target)!=(payload.unit_id,payload.stage,payload.focus,payload.target): problem(409,'ATTEMPT_CONFLICT','练习请求内容变化，请重新开始')
            return attempt_view(get_attempt(db, previous.id))
        unit=get_unit(db,payload.unit_id)
        if unit.kind not in (('sentence',) if payload.stage==1 else ('sentence','paragraph') if payload.stage==4 else ('paragraph',)): problem(422,'INVALID_UNIT','当前阶段与练习单位不一致')
        expression=find_expression(db,unit.expression_id)
        from ownwords.practice_preparation import question_ready
        if (payload.stage==4 and not question_ready(unit,expression.revision)) or (payload.stage in (2,3) and not all(unit.cues.get(k) for k in ('outline_zh','keywords_en','question_en'))): problem(422,'CUES_REQUIRED','请先准备本段的练习提示')
        if payload.focus=='word':
            if payload.target not in [w.text for w in expression.words]: problem(422,'INVALID_TARGET','请选择材料关联的目标词组')
            # Only offer a word focus on units with an explicitly mapped reference usage.
            matches=[x for x in unit.cues.get('target_usages',[]) if x['word']==payload.target]
            if not matches: problem(422,'TARGET_NOT_IN_UNIT','该单位没有已校验的目标词用法，请选其他单位或场景重点')
        elif payload.target: problem(422,'INVALID_TARGET','场景重点不设置必需目标词')
        attempt=TrainingAttempt(owner_id=current_owner(),**payload.model_dump())
        db.add(attempt)
        try: db.commit()
        except IntegrityError:
            db.rollback();problem(409,'ATTEMPT_CONFLICT','练习已开始，请刷新恢复')
        return attempt_view(attempt)


def reveal(attempt_id:str,runtime:PracticeContext):
    with runtime.session_factory() as db:
        attempt=get_attempt(db,attempt_id)
        unit=get_unit(db,attempt.unit_id)
        if attempt.status not in ('draft','transcribing','awaiting_review','failed','uncertain'): problem(409,'ATTEMPT_FROZEN','本次回答已提交，请开始新的练习')
        events=[*attempt.hint_events,{'kind':'english_reference','at':now().isoformat()}]
        claimed=db.execute(update(TrainingAttempt).where(TrainingAttempt.id==attempt.id,TrainingAttempt.status.in_(['draft','transcribing','awaiting_review','failed','uncertain'])).values(hint_events=events))
        if claimed.rowcount!=1:
            db.rollback();problem(409,'ATTEMPT_FROZEN','本次回答已提交，请开始新的练习')
        db.commit()
        return {'reference':unit.en,'hints_used':len(events)}


def evaluate(attempt_id:str,payload:AnswerCheck,runtime:PracticeContext):
    return evaluate_answer(attempt_id, payload, runtime, compare_words=False)


def evaluate_sentence(attempt_id:str,payload:AnswerCheck,runtime:PracticeContext):
    return evaluate_answer(attempt_id, payload, runtime, compare_words=True)


def request_server_transcription(attempt_id:str,payload:ServerTranscription,runtime:PracticeContext):
    settings=runtime.settings
    owner=current_owner()
    with account_operation(settings,owner), runtime.session_factory() as db:
        db.execute(text('BEGIN IMMEDIATE'))
        attempt=get_attempt(db,attempt_id)
        unit=get_unit(db,attempt.unit_id)
        if unit.kind!='sentence' or attempt.stage not in (1,4):
            problem(422,'SENTENCE_REQUIRED','请选择一句进行练习')
        previous=db.scalar(select(Job).where(Job.owner_id==owner,Job.client_request_id==payload.client_request_id))
        if previous:
            if (previous.kind!='transcription' or previous.attempt_id!=attempt.id
                or (previous.result_json or {}).get('replaces_device_transcription')!=payload.transcription_job_id):
                problem(409,'REQUEST_CONFLICT','请求编号属于其他任务')
            return {'job_id':previous.id}
        source=db.get(Job,attempt.transcription_job_id) if attempt.transcription_job_id else None
        metadata=((source.result_json or {}).get('result') or {}) if source else {}
        if (not source or source.id!=payload.transcription_job_id or source.owner_id!=owner
            or source.attempt_id!=attempt.id or source.kind!='transcription' or source.status!='succeeded'
            or metadata.get('provider')!='ios_on_device' or attempt.status not in ('awaiting_review','succeeded','uncertain','failed')):
            problem(409,'SERVER_TRANSCRIPTION_NOT_AVAILABLE','只有当前已保存的手机端转写可以重新识别')
        if not settings.stt_configured:
            problem(503,'STT_NOT_CONFIGURED','尚未配置服务器转写服务')
        if settings.auth_enabled:
            pending=db.scalar(select(func.count()).select_from(Job).where(Job.owner_id==owner,Job.status.in_(['queued','running'])))
            if pending>=settings.auth_max_pending_jobs:
                problem(429,'TASK_LIMIT','已有录音正在处理，请稍后再试')
        audio=db.get(AudioAsset,source.audio_id) if source.audio_id else None
        if not audio or audio.owner_id!=owner:
            problem(404,'AUDIO_NOT_FOUND','本次录音已不可用')
        job=Job(owner_id=owner,kind='transcription',audio_id=audio.id,attempt_id=attempt.id,
                client_request_id=payload.client_request_id,result_json={'replaces_device_transcription':source.id})
        db.add(job);db.flush()
        attempt.transcription_job_id=job.id
        attempt.evaluation_job_id=None
        attempt.status='transcribing'
        db.commit()
        return {'job_id':job.id}


def evaluate_answer(attempt_id, payload, runtime, *, compare_words):
    with account_operation(runtime.settings,current_owner()):
        with runtime.session_factory() as db:
            attempt=get_attempt(db,attempt_id)
            unit=get_unit(db,attempt.unit_id)
            if compare_words and (unit.kind!='sentence' or attempt.stage not in (1,4)):
                problem(422,'SENTENCE_REQUIRED','请选择一句进行练习')
            previous=db.scalar(select(Job).where(Job.owner_id==current_owner(),Job.client_request_id==payload.client_request_id))
            if previous:
                submitted=previous.result_json or {}
                if (previous.kind!='evaluation' or previous.attempt_id!=attempt.id
                    or submitted.get('submitted_answer')!=payload.answer
                    or submitted.get('transcription_job_id', payload.transcription_job_id)!=payload.transcription_job_id
                    or bool(submitted.get('keyword_feedback'))!=compare_words):
                    problem(409,'ANSWER_CONFLICT','同一评价请求的内容已经变化')
                return {'job_id':previous.id}
            old_job_id=attempt.evaluation_job_id
            replacing=bool(payload.replace_job_id and payload.replace_job_id==old_job_id and attempt.status=='succeeded')
            if payload.replace_job_id and not replacing: problem(409,'ANSWER_FROZEN','反馈已变化，请重新载入')
            if old_job_id and attempt.status not in ('failed','uncertain') and not replacing:
                problem(409,'ANSWER_FROZEN','回答已提交，请恢复结果或开始新的练习')
            job=db.get(Job,payload.transcription_job_id)
            if not job or job.owner_id!=current_owner() or job.attempt_id!=attempt.id or job.id!=attempt.transcription_job_id or job.kind!='transcription' or job.status!='succeeded': problem(422,'TRANSCRIPT_REQUIRED','请先完成本次录音转写并核对文字')
            transcript_metadata = (job.result_json or {}).get('result') or {}
            if payload.automatic and transcript_metadata.get('confirmation_required'):
                problem(422, 'TRANSCRIPT_CONFIRMATION_REQUIRED', '请确认设备识别文字后再查看反馈')
            if payload.automatic and payload.answer.strip()!=job.result_text.strip():
                problem(422,'TRANSCRIPT_CHANGED','自动反馈必须使用原始转写；修改后请手动确认')
            if compare_words and not tokens(payload.answer):
                problem(422,'ANSWER_REQUIRED','请核对识别文字后再查看反馈')
            if not compare_words and runtime.text_provider is None and not runtime.settings.text_configured:
                problem(503,'TEXT_NOT_CONFIGURED','评价需要配置文本 AI')
            if not compare_words and runtime.settings.auth_enabled:
                pending=len(db.scalars(select(Job.id).where(Job.owner_id==current_owner(),Job.status.in_(['queued','running']))).all())
                if pending>=runtime.settings.auth_max_pending_jobs:problem(429,'TASK_LIMIT','已有练习正在处理，请稍后再试')
            claimed=db.execute(update(TrainingAttempt).where(TrainingAttempt.id==attempt.id,
                TrainingAttempt.evaluation_job_id==old_job_id,TrainingAttempt.transcription_job_id==job.id).values(status='queued',answer_text=payload.answer))
            if claimed.rowcount!=1: db.rollback();problem(409,'ALREADY_SUBMITTED','回答已提交，请恢复这次结果')
            result_data={'submitted_answer':payload.answer,'automatic':payload.automatic,'transcription_job_id':job.id}
            feedback_job=Job(owner_id=current_owner(),kind='evaluation',attempt_id=attempt.id,client_request_id=payload.client_request_id)
            if compare_words:
                result,mastery=sentence_feedback(db,attempt,unit,payload.answer)
                fresh_server_result=old_job_id is None and bool((job.result_json or {}).get('replaces_device_transcription'))
                save_evaluation(db,attempt,unit,result,mastery,fresh_server_result=fresh_server_result)
                feedback_job.status='succeeded'
                feedback_job.completed_at=attempt.completed_at
                result_data.update(keyword_feedback=True,result=result)
            feedback_job.result_json=result_data
            db.add(feedback_job);db.flush()
            attempt.evaluation_job_id=feedback_job.id
            db.commit()
            return {'job_id':feedback_job.id}


def drill(attempt_id:str,index:int,payload:DrillAnswer,runtime:PracticeContext):
    with runtime.session_factory() as db:
        attempt=get_attempt(db,attempt_id)
        get_unit(db,attempt.unit_id)
        if not attempt.feedback or index<0 or index>=len(attempt.feedback['weak_spots']): problem(422,'INVALID_DRILL','补练片段不存在')
        weak=attempt.feedback['weak_spots'][index]
        normalize=lambda x: re.sub(r'\s+',' ',x.strip()).casefold().rstrip('.,!?')
        correct=normalize(payload.answer)==normalize(weak['quote'])
        attempt.drills={**attempt.drills,str(index):{**attempt.drills.get(str(index),{}),'answer':payload.answer,'recalled':correct,'at':now().isoformat()}}
        db.commit()
        return {'recalled':correct,'message':'片段已回忆，请撤掉英文参考后完整复测。' if correct else '先核对这个片段，再遮住它试一次；局部练习不改变整段状态。','mastery':attempt.mastery}


def retry_transcription(attempt_id:str,payload:Prepare,runtime:PracticeContext):
    with runtime.session_factory() as db:
        db.execute(text('BEGIN IMMEDIATE'))
        attempt=get_attempt(db,attempt_id)
        get_unit(db,attempt.unit_id)
        prior=db.scalar(select(Job).where(Job.owner_id==current_owner(),Job.client_request_id==payload.client_request_id))
        if prior:
            if prior.attempt_id!=attempt.id or prior.kind!='transcription': problem(409,'REQUEST_CONFLICT','请求编号属于其他任务')
            return {'job_id':prior.id}
        old=db.get(Job,attempt.transcription_job_id) if attempt.transcription_job_id else None
        if not old or old.status!='failed' or attempt.evaluation_job_id: problem(409,'RETRY_NOT_AVAILABLE','只有这次失败的转写可以重试，其他情况请开始新的练习')
        device_source=(old.result_json or {}).get('replaces_device_transcription')
        job=Job(owner_id=current_owner(),kind='transcription',audio_id=old.audio_id,attempt_id=attempt.id,
                client_request_id=payload.client_request_id,
                result_json={'replaces_device_transcription':device_source} if device_source else None)
        db.add(job);db.flush()
        attempt.transcription_job_id=job.id;attempt.status='transcribing'
        db.commit()
        return {'job_id':job.id}


def drill_hint(attempt_id:str,index:int,runtime:PracticeContext):
    with runtime.session_factory() as db:
        attempt=get_attempt(db,attempt_id)
        get_unit(db,attempt.unit_id)
        if not attempt.feedback or index<0 or index>=len(attempt.feedback['weak_spots']): problem(422,'INVALID_DRILL','补练片段不存在')
        old=attempt.drills.get(str(index),{})
        count=old.get('hints',0)+1
        attempt.drills={**attempt.drills,str(index):{**old,'hints':count,'hint_at':now().isoformat()}}
        db.commit()
        return {'quote':attempt.feedback['weak_spots'][index]['quote'],'hints':count}
