"""Ownership-checked practice queries and views."""
from ownwords.ownership import current_owner
from sqlalchemy import select
from ownwords.practice_summary import practice_summary
from ownwords.models import Expression, TrainingUnit, TrainingAttempt, TrainingProgress
from ownwords.services import find_expression, problem, iso
from ownwords.training_units import sync_units
from ownwords.training_context import PracticeContext

def get_unit(db, unit_id, active=True):
    unit = db.scalar(select(TrainingUnit).join(Expression, Expression.id==TrainingUnit.expression_id).where(
        TrainingUnit.id==unit_id, TrainingUnit.owner_id==current_owner(),
        Expression.owner_id==current_owner(), Expression.deleted_at.is_(None)))
    if not unit: problem(404,'NOT_FOUND','练习单位不存在')
    if active and not unit.active: problem(409,'MATERIAL_CHANGED','材料正文已修改，请回到材料重新开始；历史尝试仍保留')
    return unit


def get_attempt(db, attempt_id):
    attempt = db.scalar(select(TrainingAttempt).join(TrainingUnit, TrainingUnit.id==TrainingAttempt.unit_id)
        .join(Expression, Expression.id==TrainingUnit.expression_id).where(
            TrainingAttempt.id==attempt_id, TrainingAttempt.owner_id==current_owner(),
            Expression.owner_id==current_owner(), Expression.deleted_at.is_(None)))
    if not attempt: problem(404,'NOT_FOUND','练习记录不存在')
    return attempt


def unit_sentences(db, unit):
    expression = find_expression(db,unit.expression_id)
    selected = {s.id:s for s in expression.sentences}
    if any(i not in selected for i in unit.sentence_ids): problem(409,'MATERIAL_CHANGED','练习引用的句子已修改')
    return [{'en':selected[i].en,'zh':selected[i].zh} for i in unit.sentence_ids]


def attempt_view(attempt):
    return {'id':attempt.id,'unit_id':attempt.unit_id,'stage':attempt.stage,'focus':attempt.focus,'target':attempt.target,
        'status':attempt.status,'hints_used':len(attempt.hint_events),'transcription_job_id':attempt.transcription_job_id,
        'evaluation_job_id':attempt.evaluation_job_id,'raw_transcript':attempt.raw_transcript,'answer_text':attempt.answer_text,
        'feedback':attempt.feedback,'mastery':attempt.mastery,'drills':attempt.drills,'created_at':iso(attempt.created_at)}


def training(expression_id:str,runtime:PracticeContext):
    from ownwords.practice_preparation import question_ready
    with runtime.session_factory() as db:
        expression = find_expression(db,expression_id)
        units = sync_units(db,expression)
        progress = db.scalars(select(TrainingProgress).where(TrainingProgress.unit_id.in_([u.id for u in units]))).all()
        attempts = db.scalars(select(TrainingAttempt).where(TrainingAttempt.unit_id.in_([u.id for u in units])).order_by(TrainingAttempt.created_at.desc()).limit(100)).all()
        db.commit()
        target_map={u.id:[x['word'] for x in u.cues.get('target_usages',[]) if x['word'] in [w.text for w in expression.words]] for u in units}
        return {'expression_id':expression.id,'revision':expression.revision,'title':expression.title,'source':expression.source,'task':expression.task,'practice_summary':practice_summary(expression),'bank_word':expression.bank_word,'word_bank_id':expression.word_bank_id,'scenes':[s.name for s in expression.scenes],
            'words':[w.text for w in expression.words],
            'units':[{'id':u.id,'kind':u.kind,'position':u.position,'zh':u.zh if u.kind=='sentence' else '','en':u.en,'sentence_ids':u.sentence_ids,'practice_summary':practice_summary(expression,u.id) if u.kind=='sentence' else None,'highlights':[x['quote'] for x in u.cues.get('target_usages',[])],
                      'cues':{k:u.cues.get(k) if k!='question_en' or question_ready(u,expression.revision) else None for k in ('outline_zh','keywords_en','question_en')},'targets':target_map[u.id],'cues_ready':bool(u.cues.get('outline_zh') and u.cues.get('keywords_en') and u.cues.get('question_en'))} for u in units],
            'progress':[{'unit_id':p.unit_id,'stage':p.stage,'focus':p.focus,'target':p.target,'mastery':p.mastery} for p in progress],
            'attempts':[attempt_view(a) for a in attempts]}


def sentence_queue(runtime:PracticeContext,scene_path:str=''):
    from ownwords.models import Scene
    from ownwords.scenes import path_parts,prefixes
    from sqlalchemy import and_,or_
    with runtime.session_factory() as db:
        statement=select(Expression).where(Expression.owner_id==current_owner(), Expression.deleted_at.is_(None))
        scope=''
        if scene_path:
            key=' / '.join(path_parts(scene_path)).casefold()
            known={p.casefold():p for name in db.scalars(select(Scene.name).where(Scene.owner_id==current_owner())) for p in prefixes(name)}
            if key not in known:problem(404,'SCENE_NOT_FOUND','场景已变更，请重新选择')
            scope=known[key]
            statement=statement.where(Expression.scenes.any(and_(Scene.owner_id==current_owner(),or_(Scene.normalized_name==key,Scene.normalized_name.startswith(key+' / ',autoescape=True)))))
        expressions=db.scalars(statement.order_by(Expression.created_at.desc())).all()
        items=[]
        for expression in expressions:
            for unit in sync_units(db,expression):
                if unit.kind=='sentence':
                    summary=practice_summary(expression,unit.id)
                    items.append({'expression_id':expression.id,'unit_id':unit.id,'position':unit.position,'summary':summary})
        items.sort(key=lambda q:(q['summary']['level'],q['summary']['chinese_count']+q['summary']['english_count'],q['position']))
        db.commit()
        return {'items':items,'scene_path':scope}


def sentence_practice(expression_id:str,runtime:PracticeContext):
    result=training(expression_id,runtime)
    result['units']=[u for u in result['units'] if u['kind']=='sentence']
    ids={u['id'] for u in result['units']}
    result['attempts']=[a for a in result['attempts'] if a['unit_id'] in ids and a['stage'] in (1,4)]
    return result


def read_attempt(attempt_id:str,runtime:PracticeContext):
    with runtime.session_factory() as db: return attempt_view(get_attempt(db,attempt_id))
