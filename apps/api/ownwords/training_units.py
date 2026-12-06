"""Stable content-derived unit index; no AI calls or practice preparation."""
import hashlib
import json
from sqlalchemy import select
from ownwords.models import TrainingUnit


def sync_units(db, expression):
    db.flush()
    sentences = expression.sentences
    existing = db.scalars(select(TrainingUnit).where(TrainingUnit.expression_id == expression.id)).all()
    by_key = {(u.kind,u.content_hash):u for u in existing}
    for unit in existing: unit.active = False
    support = expression.learning_support or {}
    paragraphs = support.get('paragraphs') or [list(range(len(sentences)))]
    groups = [('sentence',i,[i]) for i in range(len(sentences))] + [('paragraph',i,indices) for i,indices in enumerate(paragraphs)]
    active = []
    for kind,position,indices in groups:
        selected = [sentences[i] for i in indices]
        basis = [(s.id,s.en,s.zh) for s in selected]
        digest = hashlib.sha256(json.dumps(basis,ensure_ascii=False).encode()).hexdigest()
        key = kind,digest
        unit = by_key.get(key)
        if unit is None:
            cues = {}
            if kind == 'paragraph' and len(paragraphs) == 1 and support:
                cues = {k:support.get(k) for k in ('outline_zh','keywords_en','question_en')}
            unit = TrainingUnit(owner_id=expression.owner_id,expression_id=expression.id,kind=kind,position=position,content_hash=digest,
                sentence_ids=[s.id for s in selected],en=' '.join(s.en for s in selected),zh='\n'.join(s.zh for s in selected),cues=cues)
            db.add(unit)
        if support.get('target_usages'):
            selected_ids=[s.id for s in selected]
            usages=[{'word':x['word'],'quote':x['quote'],'sentence_index':selected_ids.index(sentences[x['sentence_index']].id)} for x in support['target_usages'] if x['sentence_index']<len(sentences) and sentences[x['sentence_index']].id in selected_ids]
            unit.cues={**unit.cues,'target_usages':usages}
        unit.active,unit.position = True,position
        active.append(unit)
    db.flush()
    return active

