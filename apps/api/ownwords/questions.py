from ownwords.ownership import current_owner
"""Durable, scene-aware first questions delivered as real SSE text deltas."""
import hashlib
import json
from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel,ConfigDict,Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from ownwords.ai import BASE_PROMPT

from ownwords.models import WordBank,AiRequest
from ownwords.services import problem
from ownwords.providers.text import CloudTextProvider
from ownwords.providers.transcription import ProviderError

router=APIRouter(prefix='/api/v1/questions',tags=['questions'])
PROMPT=BASE_PROMPT+'''
只输出一个自然、具体、简短的中文问题，帮助用户用 target 表达与自己有关的内容。纯文本，不输出解释、分析、答案、例句、JSON或Markdown。
在内部依次判断：target/meaning 在 scene 中最自然的实际词义 → 与用户本人的什么经历、性格倾向、情感或个人偏好有联系 → 用一句日常问话引出这条个人线索。不要输出判断过程。
目的不是让用户完成场景任务，而是为单词找到属于这个人的记忆锚点。角度随词义和场景选择：亲身经历、日常习惯、性格倾向、情感反应、个人看法、偏好或意愿都可以。不强制回忆过去，也不固定问情绪；优先选能透露「这个人经历过什么、在乎什么、喜欢什么、通常怎样」的切口。性格倾向通过日常选择询问，不要求用户评价自己的人格。
例如同样的 escalate：项目讨论可直接问「你上报过什么问题？」；管理讨论可问「什么问题你会直接找上级？」；沟通压力可问「问题需要上报时，你最担心什么？」。这些是场景与角度匹配的示例，不要求逐字复用，不假定用户有某段具体经历。
例如 accommodate（迁就、适应他人需要的用法）＋不限场景，可问「你有哪些适应别人的事？」或「你喜欢适应别人，还是别人适应你？」；这是两个备选示例，一次只输出其中一个角度，不同时问。会议安排中可问「开会时间上，你常迁就别人吗？」。避免「为了配合别人的安排，你愿意调整什么？」这种泛泛的假设任务；也避免只问「会议时间上，你有什么需要？」而丢掉目标词与个人倾向的联系。
其他示例：umbrella＋购物可问「你喜欢什么样的伞？」；take ownership＋合作可问「合作时，你喜欢主动揽事吗？」；escalate＋项目讨论可问「你上报过什么问题？」。示例只说明个人联系，不强迫所有词套人际关系、二选一或某种固定角度。不同词义要另选自然用法，不能为贴近用户歪曲词义。
scene 为空或含义宽泛时，选择贴近该词用法、无需专业知识的个人小事、具体偏好、需求或打算；允许容易回答的经历问题，但不默认职场，不默认所有人有经验。不必为了无经验用户预先搭建一长段假设。
问题应让用户说自己的事、感受、选择、需求或判断，不考业务知识、处理步骤或组织信息的能力。例如学 escalate 不问「升级风险时你最想先说明哪条关键信息」，应回到用户上报的事、会不会上报的判断或相关感受。
一次只问一件事，通常8～25个汉字，最多35个汉字。直白口语化，能短就短，不叠加「为什么、怎么做、结果如何」。页面已显示 scene，不重复场景前缀；只有理解问题确实需要时补一个很短的上下文。
具体不等于情节复杂：可以直接问个人经历、习惯或偏好，不必先搭建事件。允许一句围绕同一偏好的自然对照（「喜欢……还是……」），不暗示只有两个答案；不要附加理由追问。可询问具体看法，但不问词典定义或宏观哲理；不编造人物、危机和完整情节，不使用嵌套假设。
不预设用户已经有某个身份、经历、情绪或立场，不引导正确、积极、成熟的答案。用户说没有经历时由后续对话换成适合此场景的其他角度，首问不堆叠多种选项。
previous_question 非空时，结合原词义和场景换一个合理切入点，不只换措辞；不是必须切换心理角度。上一题过长、抽象或像业务考试时，改成一个直接的个人问题。上一题不是用户事实或立场。
输出前检查：回答能留下用户亲身经历、习惯、性格倾向、情感或偏好的个人线索吗？是否只是让任何人都能回答的处理任务或空泛假设？能自然用目标词表达回答吗？与场景匹配吗？是否只问一句、还能更短？只输出最终问题。
'''

class QuestionInput(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
    client_request_id:str=Field(min_length=8,max_length=80)
    bank_id:str=Field(min_length=1,max_length=36)
    target:str=Field(min_length=1,max_length=80)
    meaning:str|None=Field(default=None,min_length=1,max_length=200)
    scene:str=Field(default='',max_length=40)
    previous_question:str=Field(default='',max_length=300)


def event(kind,data):return 'data: '+json.dumps({'type':kind,**data},ensure_ascii=False)+'\n\n'


@router.post('/stream')
def question(payload:QuestionInput,request:Request):
    factory=request.app.state.session_factory
    context=payload.model_dump(exclude={'client_request_id'},exclude_none=True)
    digest=hashlib.sha256(json.dumps(context,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    with factory() as db:
        previous=db.scalar(select(AiRequest).where(AiRequest.owner_id==current_owner(),AiRequest.client_request_id==payload.client_request_id))
        if previous:
            if previous.operation!='question' or previous.request_hash!=digest: problem(409,'QUESTION_CONFLICT','提问请求内容已变化，请重新发起')
            if previous.status=='succeeded':
                return StreamingResponse(iter([event('done',{'question':previous.result['question']})]),media_type='text/event-stream')
            if previous.status=='failed': problem(502,previous.error_code,previous.error_message)
            problem(409,'QUESTION_IN_PROGRESS','上次提问尚未确认，请稍后恢复，或手动重新生成')
        bank=db.scalar(select(WordBank).where(WordBank.id==payload.bank_id,WordBank.owner_id==current_owner()))
        matches=[w for w in bank.words if w['text']==payload.target] if bank else []
        if payload.meaning is not None:
            matches=[w for w in matches if w['meaning']==payload.meaning]
        if len(matches)>1:
            problem(422,'AMBIGUOUS_SENSE','请选择这个词在本组中的具体词义')
        word=matches[0] if matches else None
        if not word: problem(422,'INVALID_BANK_WORD','未找到当前词库中的词汇')
        provider=request.app.state.text_provider
        if provider is None and not request.state.settings.text_configured: problem(503,'TEXT_NOT_CONFIGURED','请先配置文本 AI 服务')
        record=AiRequest(owner_id=current_owner(),client_request_id=payload.client_request_id,request_hash=digest,operation='question')
        db.add(record)
        try: db.commit()
        except IntegrityError:
            db.rollback();problem(409,'QUESTION_IN_PROGRESS','相同请求已提交，请稍后恢复')
        record_id=record.id
    context['meaning']=word['meaning']
    def generate():
        completed=False
        try:
            yield event('start',{})
            client=provider or CloudTextProvider(request.state.settings)
            if hasattr(client,'stream_question'):
                chunks=client.stream_question(PROMPT,context)
            else:
                result=client.complete(PROMPT,context,{'type':'object','properties':{'question':{'type':'string'}},'required':['question']})
                chunks=[result['question']]
            text=''
            for delta in chunks:
                text+=delta
                if len(text)>300: raise ProviderError('QUESTION_TOO_LONG','提问过长，请换个问题')
                yield event('delta',{'text':delta})
            text=text.strip()
            if not text: raise ProviderError('QUESTION_EMPTY','未生成有效问题，请重试')
            with factory() as db:
                record=db.get(AiRequest,record_id);record.status='succeeded';record.result={'question':text};db.commit()
            completed=True
            yield event('done',{'question':text})
        except GeneratorExit: raise
        except Exception as exc:
            code=exc.code if isinstance(exc,ProviderError) else 'QUESTION_ERROR'
            message=exc.message if isinstance(exc,ProviderError) else '提问生成失败，请手动重试'
            with factory() as db:
                record=db.get(AiRequest,record_id);record.status='failed';record.error_code=code;record.error_message=message;db.commit()
            completed=True
            yield event('error',{'code':code,'message':message})
        finally:
            if not completed:
                with factory() as db:
                    record=db.get(AiRequest,record_id)
                    if record and record.status not in ('succeeded','failed'):
                        record.status='failed';record.error_code='QUESTION_INTERRUPTED';record.error_message='提问连接已中断，请重新生成';db.commit()
    return StreamingResponse(generate(),media_type='text/event-stream',headers={'Cache-Control':'no-cache','X-Accel-Buffering':'no'})
