"""Persist feedback, practice records and progress inside the caller transaction."""
from sqlalchemy import select
from ownwords.practice_summary import record_is_eligible
from ownwords.models import TrainingProgress, PracticeRecord, now
from ownwords.services import find_expression
from ownwords.word_learning import remember_expression_learning

def save_evaluation(db,attempt,unit,result,mastery,*,fresh_server_result=False):
    attempt.feedback,attempt.mastery=result,mastery
    attempt.status='uncertain' if mastery is None else 'succeeded'
    attempt.completed_at=now()
    if attempt.stage in (1,4):
        record=db.get(PracticeRecord,attempt.id)
        counted=result.get('counts_toward_practice')
        if mastery and record is None:
            eligible=record_is_eligible(attempt,result)
            db.add(PracticeRecord(attempt_id=attempt.id,expression_id=unit.expression_id,unit_id=unit.id,stage=attempt.stage,
                                  eligible=eligible,counts_toward_practice=counted if counted is not None else True,
                                  completed_at=attempt.completed_at))
            if eligible and unit.kind=='sentence':
                remember_expression_learning(db, find_expression(db, unit.expression_id), unit)
        elif record:
            if counted is not None:
                record.counts_toward_practice=counted
            if fresh_server_result:
                record.eligible=record_is_eligible(attempt,result)
                if record.eligible:
                    remember_expression_learning(db, find_expression(db, unit.expression_id), unit)
            elif record.eligible and attempt.answer_text.strip()!=attempt.raw_transcript.strip():
                if unit.kind=='sentence':
                    remember_expression_learning(db, find_expression(db, unit.expression_id), unit)
                record.eligible=False  # Corrected text cannot add evidence of independent speech.

    if mastery:
        progress=db.scalar(select(TrainingProgress).where(TrainingProgress.unit_id==unit.id,TrainingProgress.stage==attempt.stage,TrainingProgress.focus==attempt.focus,TrainingProgress.target==attempt.target))
        if progress is None:
            progress=TrainingProgress(unit_id=unit.id,stage=attempt.stage,focus=attempt.focus,target=attempt.target,mastery=mastery,latest_attempt_id=attempt.id)
            db.add(progress)
        progress.mastery,progress.latest_attempt_id,progress.updated_at=mastery,attempt.id,now()
