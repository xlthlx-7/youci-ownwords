"""HTTP adapters for practice services; business logic lives outside the router."""
from fastapi import APIRouter, Request, Query
from ownwords.training_schemas import AttemptCreate, AnswerCheck, Prepare, DrillAnswer, ServerTranscription
from ownwords.training_context import PracticeContext
from ownwords import training_queries, training_submissions, training_cues

router = APIRouter(prefix='/api/v1')


def practice_context(request: Request) -> PracticeContext:
    return PracticeContext(request.app.state.session_factory, request.state.settings, request.app.state.text_provider)


@router.get('/expressions/{expression_id}/training')
def training(expression_id:str,request:Request):
    return training_queries.training(expression_id, practice_context(request))


@router.post('/expressions/{expression_id}/training/prepare')
def prepare(expression_id:str,payload:Prepare,request:Request):
    return training_cues.prepare(expression_id, payload, practice_context(request))


@router.get('/practice/queue')
def sentence_queue(request:Request,scene_path:str=Query(default='',max_length=40)):
    return training_queries.sentence_queue(practice_context(request), scene_path)


@router.get('/expressions/{expression_id}/practice')
def sentence_practice(expression_id:str,request:Request):
    return training_queries.sentence_practice(expression_id, practice_context(request))


@router.post('/practice/attempts',status_code=201)
def create_sentence_attempt(payload:AttemptCreate,request:Request):
    return training_submissions.create_sentence_attempt(payload, practice_context(request))


@router.post('/training/attempts',status_code=201)
def create_attempt(payload:AttemptCreate,request:Request):
    return training_submissions.create_attempt(payload, practice_context(request))


@router.get('/training/attempts/{attempt_id}')
def read_attempt(attempt_id:str,request:Request):
    return training_queries.read_attempt(attempt_id, practice_context(request))


@router.post('/training/attempts/{attempt_id}/hint')
def reveal(attempt_id:str,request:Request):
    return training_submissions.reveal(attempt_id, practice_context(request))


@router.post('/training/attempts/{attempt_id}/evaluate',status_code=202)
def evaluate(attempt_id:str,payload:AnswerCheck,request:Request):
    return training_submissions.evaluate(attempt_id, payload, practice_context(request))


@router.post('/practice/attempts/{attempt_id}/evaluate')
def evaluate_sentence(attempt_id:str,payload:AnswerCheck,request:Request):
    return training_submissions.evaluate_sentence(attempt_id, payload, practice_context(request))


@router.post('/practice/attempts/{attempt_id}/server-transcription',status_code=202)
def request_server_transcription(attempt_id:str,payload:ServerTranscription,request:Request):
    return training_submissions.request_server_transcription(attempt_id, payload, practice_context(request))


@router.post('/training/attempts/{attempt_id}/drills/{index}')
def drill(attempt_id:str,index:int,payload:DrillAnswer,request:Request):
    return training_submissions.drill(attempt_id, index, payload, practice_context(request))


@router.post('/training/attempts/{attempt_id}/retry-transcription',status_code=202)
def retry_transcription(attempt_id:str,payload:Prepare,request:Request):
    return training_submissions.retry_transcription(attempt_id, payload, practice_context(request))


@router.post('/training/attempts/{attempt_id}/drills/{index}/hint')
def drill_hint(attempt_id:str,index:int,request:Request):
    return training_submissions.drill_hint(attempt_id, index, practice_context(request))
