"""Short stories, grounded optional phrases and explicit follow-up confirmation."""

import re
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import Field, ValidationError
from sqlalchemy.orm import Session

from ownwords.keyword_feedback import WORD, grounded_quote
from ownwords.link_routes import enabled
from ownwords.link_service import confirm_links, expression_links
from ownwords.models import ParagraphPreference, Word
from ownwords.ownership import current_owner
from ownwords.review_routes import write
from ownwords.schemas import ChunkOption, ConfirmedLink, IntentAssignment
from ownwords.services import attach_named, find_expression, problem
from ownwords.training_schemas import Prepare

Database = Annotated[Session, Depends(enabled)]
router = APIRouter(prefix="/api/v1")
LEVELS = {
    1: "简单。使用高频生活词和短主谓句，避免从句和生僻词。",
    2: "适中。使用自然日常口语和常见搭配，可用简单连接词。",
    3: "进阶。使用准确地道的搭配，可用从句表达条件、转折或因果，保持口语自然。",
}


class Preference(Prepare):
    max_sentences: int = Field(strict=True, ge=1, le=5)
    difficulty: int = Field(strict=True, ge=1, le=3)
    expected_revision: int = Field(strict=True, ge=0)


@router.get("/paragraph-preferences")
def preferences(db: Database):
    row = db.get(ParagraphPreference, current_owner())
    return {
        "max_sentences": row.max_sentences if row else 3,
        "difficulty": row.difficulty if row else 2,
        "revision": row.revision if row else 0,
    }


@router.post("/paragraph-preferences")
def update(payload: Preference, db: Database):
    def change():
        row = db.get(ParagraphPreference, current_owner())
        if (row.revision if row else 0) != payload.expected_revision:
            problem(409, "REVISION_CONFLICT", "偏好已变化，请重新读取后再选")
        row = row or ParagraphPreference(owner_id=current_owner())
        row.max_sentences, row.difficulty = payload.max_sentences, payload.difficulty
        db.add(row)
        db.flush()
        return preferences(db)

    return write(db, "paragraph.preference", payload, None, change)


def clean_options(raw, lines, selected):
    """Optional output can fail independently. Never guess a repeated citation."""
    used = {w.casefold() for w in selected}
    result = []
    for item in raw[:12] if isinstance(raw, list) else []:
        if len(used) >= 3:
            break
        try:
            option = ChunkOption.model_validate(item)
        except ValidationError:
            continue
        i, quote = option.sentence_index, option.quote
        key = option.text.casefold()
        if key in used or i >= len(lines) or any(c in key for c in ",，\n\r"):
            continue
        if not grounded_quote(option.text, quote, lines[i]) or sum(line.count(quote) for line in lines) != 1:
            continue
        start = lines[i].index(quote)
        end = start + len(quote)
        if (start and lines[i][start - 1].isalnum()) or (end < len(lines[i]) and lines[i][end].isalnum()):
            continue
        result.append(option.model_dump())
        used.add(key)
    return result


def instruction(pref, payload, schema):
    limit = pref["max_sentences"]
    quota = 3 - len(payload.focus or [])
    material = schema.get("$defs", {}).get("GeneratedMaterial")
    if material:
        material["properties"]["sentences"]["maxItems"] = limit
    schema["properties"]["recommendations"] = {
        "type": "array",
        "maxItems": quota,
        "items": ChunkOption.model_json_schema(),
    }
    schema["required"] = [*schema.get("required", []), "recommendations"]
    return f"""根据用户提供的事实组织一段 1 至 {limit} 句的简短个人表达。最多 {limit} 句，信息少就只写一句。禁止编造原因、人物、时间或结果。
material.task 用可复用的中文动宾短语概括沟通目的，2 到 24 个汉字，不带人名、时间和标点。
难度 {pref["difficulty"]}，{LEVELS[pref["difficulty"]]} 指定的目标词和词义优先保留。
正文 material 外另设根字段 recommendations。仅此字段需要引用和索引。给出正文里额外值得学的 0 至 {quota} 个英语说法，不重复 focus，不为推荐凑句。优先可复用的交际表达、搭配和衔接。
没有指定词的场景表达优先推荐一个核心语块，放在首位。每项含 text 标准词形、meaning 简短中文义项、quote 英文原文中的连续实际词形（保留大小写）、sentence_index 从 0 开始的所在句序号。无法可靠引用时返回空数组。"""


def check_story(result, pref, payload, raw):
    material = result.get("material")
    if not material:
        return
    lines = [s["en"] for s in material["sentences"]]

    # Rows are the canonical boundary. Reject obvious packed sentences while
    # allowing initials, clock abbreviations, titles and decimal points.
    def packed(line):
        stripped = re.sub(r"\b(?:Mr|Mrs|Ms|Dr|Prof|e\.g|i\.e|a\.m|p\.m|[A-Z])\.", "", line)
        return re.search(r'[!?。！？]+[”"’]*\s+\w|\.[”"’]*\s+[A-Z]|[\r\n]', stripped)

    if len(lines) > pref["max_sentences"] or any(packed(line) for line in lines):
        raise ValueError("Paragraph limit exceeded")
    result["recommendations"] = clean_options(raw, lines, [f.text for f in payload.focus or []])
    quotes = []
    for focus in payload.focus or []:
        size = len(WORD.findall(focus.text))
        if not size:
            continue
        for i, line in enumerate(lines):
            spans = list(WORD.finditer(line))
            found = next(
                (
                    q
                    for a, b in zip(spans, spans[size - 1 :])
                    if grounded_quote(focus.text, (q := line[a.start() : b.end()]), line)
                ),
                None,
            )
            if found:
                quotes.append({**focus.model_dump(), "quote": found, "sentence_index": i})
                break
    result["focus_quotes"] = quotes
    result["paragraph_preferences"] = pref


class Extension(Prepare):
    expected_revision: int = Field(ge=1, strict=True)
    index: int = Field(ge=0, le=2, strict=True)
    intent_id: str = Field(min_length=1, max_length=36)


@router.post("/expressions/{eid}/extensions")
def extend(eid: str, payload: Extension, db: Database):
    def add():
        expression = find_expression(db, eid)
        if not db.info["settings"].intent_confirmation_enabled(current_owner()):
            problem(403, "INTENT_DISABLED", "情景确认暂未开放")
        options = list(expression.optional_chunks or [])
        if expression.revision != payload.expected_revision or payload.index >= len(options):
            problem(409, "REVISION_CONFLICT", "原文已变化，请重新打开")
        option = options.pop(payload.index)
        links = expression_links(db, eid)
        scope = next((row for row in links if row["classification"]["intent_id"] == payload.intent_id), None)
        if (
            not scope
            or len(links) >= 3
            or any(row["word"].casefold() == option["text"].casefold() for row in links)
        ):
            problem(409, "EXAMPLE_CHANGED", "请核对原文归类和已选语块")
        i, quote = option["sentence_index"], option["quote"]
        lines = [s.en for s in expression.sentences]
        if not clean_options([option], lines, []):
            problem(409, "EXAMPLE_CHANGED", "原文引用已变化")
        start = lines[i].index(quote)
        if not any(w.normalized_text == option["text"].casefold() for w in expression.words):
            if len(expression.words) >= 20:
                problem(422, "WORD_LIMIT", "这份表达的词汇数量已达上限")
            expression.words.extend(attach_named(db, [option["text"]], Word))
        expression.optional_chunks = options
        choice = ConfirmedLink(
            word=option["text"],
            gloss_zh=option["meaning"],
            scene=scope["scene"],
            intent_zh=scope["intent_zh"],
            sentence_index=i,
            quote=quote,
            start_char=start,
            end_char=start + len(quote),
        )
        return confirm_links(
            db, expression, [choice], assignment=IntentAssignment.model_validate(scope["classification"])
        )

    return write(db, "paragraph.extend", payload, eid, add)
