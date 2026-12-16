"""Local service credentials, redacted API views and atomic cross-process reloads."""
import fcntl
import json
import os
import tempfile
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4
from typing import Literal
from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator, model_validator
from ownwords.config import Settings
from ownwords.services import problem

router=APIRouter(prefix='/api/v1/service-settings',tags=['service-settings'])
FIELDS=('text_base_url','text_model','text_api_key','text_timeout_seconds','text_json_mode',
        'stt_provider','stt_base_url','stt_model','stt_api_key','stt_timeout_seconds')
SECRET_FIELDS={'text_api_key','stt_api_key'}

class ServiceConfigError(Exception):
    pass

def config_path(base:Settings)->Path:
    return base.storage_root/'service-settings.json'

def read_document(base:Settings):
    path=config_path(base)
    if not path.exists():return 'environment',{}
    try:
        if path.stat().st_size>32_768:raise ValueError()
        document=json.loads(path.read_text())
        revision=document['revision'];values=document['values']
        if not isinstance(revision,str) or not revision or not isinstance(values,dict) or set(values)!=set(FIELDS):raise ValueError()
        # Explicit constructor arguments prevent unrelated environment overrides.
        checked=Settings(_env_file=None,**{**base.model_dump(),**values})
        return revision,{name:getattr(checked,name) for name in FIELDS}
    except (OSError,ValueError,TypeError,KeyError):
        raise ServiceConfigError('服务配置文件无法读取，请检查本机配置文件；未回退到其他服务。') from None

def load_service_settings(base:Settings)->Settings:
    _,values=read_document(base)
    return base.model_copy(update=values)

def public_settings(base:Settings):
    revision,values=read_document(base);s=base.model_copy(update=values)
    return {'revision':revision,'source':'environment' if revision=='environment' else 'settings',
        'text':{'base_url':s.text_base_url,'model':s.text_model,'has_api_key':bool(s.text_api_key.get_secret_value()),
                'timeout_seconds':s.text_timeout_seconds,'json_mode':s.text_json_mode,'configured':s.text_configured},
        'transcription':{'provider':s.stt_provider,'base_url':s.stt_base_url,'model':s.stt_model,
                'has_api_key':bool(s.stt_api_key.get_secret_value()),'timeout_seconds':s.stt_timeout_seconds,
                'configured':s.stt_configured,'local_available':s.model_copy(update={'stt_provider':'local'}).stt_configured,
                'preview_available':s.preview_available}}

class ServiceInput(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
    base_url:str=Field(max_length=500)
    model:str=Field(max_length=120)
    api_key:SecretStr|None=None
    clear_api_key:bool=False
    timeout_seconds:int=Field(default=90,ge=10,le=300)

    @field_validator('base_url')
    @classmethod
    def valid_url(cls,value):
        if not value:return value
        u=urlsplit(value)
        if u.scheme!='https' or not u.hostname or u.username or u.password or u.query or u.fragment:
            raise ValueError('需要无账号或查询参数的 HTTPS 根地址')
        if u.path.rstrip('/').endswith(('/chat/completions','/audio/transcriptions')):
            raise ValueError('请输入 API 根地址，不包含具体接口后缀')
        return value.rstrip('/')

    @field_validator('api_key')
    @classmethod
    def valid_key(cls,value):
        if value is None:return None
        raw=value.get_secret_value().strip()
        if not raw:return None
        if len(raw)>4096 or any(c in raw for c in '\r\n\x00'):
            raise ValueError('密钥格式不正确')
        return SecretStr(raw)

    @model_validator(mode='after')
    def key_action(self):
        if self.api_key is not None and self.clear_api_key:raise ValueError('不能同时替换和清除密钥')
        return self

class TextInput(ServiceInput):
    json_mode:bool=True

class TranscriptionInput(ServiceInput):
    provider:Literal['local','cloud']='cloud'

class UpdateServices(BaseModel):
    model_config=ConfigDict(extra='forbid')
    expected_revision:str=Field(min_length=1,max_length=80)
    text:TextInput
    transcription:TranscriptionInput

def save_settings(base:Settings,payload:UpdateServices):
    base.storage_root.mkdir(parents=True,exist_ok=True)
    fd=os.open(base.storage_root/'.service-settings.lock',os.O_CREAT|os.O_RDWR,0o600)
    with os.fdopen(fd,'a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        revision,values=read_document(base)
        if revision!=payload.expected_revision:problem(409,'SERVICE_SETTINGS_CONFLICT','服务配置已在其他页面修改，请刷新后重试；当前输入仍保留。')
        current=base.model_copy(update=values);updates={}
        for prefix,section in (('text',payload.text),('stt',payload.transcription)):
            old_key=getattr(current,prefix+'_api_key').get_secret_value()
            old_url=getattr(current,prefix+'_base_url').rstrip('/')
            # Never silently send an old provider's credential to a new address.
            if old_key and section.base_url!=old_url and section.api_key is None and not section.clear_api_key:
                problem(422,'SERVICE_KEY_REQUIRED','更换服务地址时，请重新填写该服务密钥，或选择清除原密钥。')
            updates[prefix+'_base_url']=section.base_url
            updates[prefix+'_model']=section.model
            updates[prefix+'_timeout_seconds']=section.timeout_seconds
            updates[prefix+'_api_key']=SecretStr('' if section.clear_api_key else section.api_key.get_secret_value() if section.api_key is not None else old_key)
        updates['text_json_mode']=payload.text.json_mode
        updates['stt_provider']=payload.transcription.provider
        effective=current.model_copy(update=updates)
        stored={name:(getattr(effective,name).get_secret_value() if name in SECRET_FIELDS else getattr(effective,name)) for name in FIELDS}
        document={'revision':str(uuid4()),'values':stored}
        temp=None
        try:
            tmpfd,temp=tempfile.mkstemp(prefix='.service-settings-',dir=base.storage_root)
            with os.fdopen(tmpfd,'w') as out:
                json.dump(document,out,ensure_ascii=False);out.flush();os.fsync(out.fileno())
            os.chmod(temp,0o600)
            os.replace(temp,config_path(base));temp=None
        finally:
            if temp is not None:Path(temp).unlink(missing_ok=True)
    return public_settings(base)

@router.get('')
def get_services(request:Request):
    from ownwords.accounts import require_admin
    require_admin(request)
    return public_settings(request.app.state.settings)

@router.put('')
def update_services(payload:UpdateServices,request:Request):
    from ownwords.accounts import require_admin
    require_admin(request)
    try:
        return save_settings(request.app.state.settings,payload)
    except OSError:
        problem(503,'SERVICE_SETTINGS_WRITE_FAILED','配置无法保存，请检查运行服务的电脑是否有可写空间；原配置未被主动清除。')

@router.post('/test-text')
def test_text(request:Request):
    from ownwords.accounts import require_admin
    require_admin(request)
    from ownwords.intent_assist import Reuse, connection_probe, parse_action
    from ownwords.ownership import current_owner
    from ownwords.providers.text import CloudTextProvider
    from ownwords.providers.transcription import ProviderError
    s=request.state.settings
    if not s.text_configured:problem(422,'TEXT_NOT_CONFIGURED','请先保存完整的文本 AI 配置。')
    provider=request.app.state.text_provider or CloudTextProvider(s.model_copy(update={'text_timeout_seconds':min(s.text_timeout_seconds,20)}))
    try:
        if s.intent_assist_enabled(current_owner()):
            probe=connection_probe(request.app.state.intent_token_counter,s.text_model)
            if len(probe.candidates)==2:
                result=provider.complete(probe.prompt,probe.context,probe.schema)
                try:
                    action=parse_action(result.get("classification"))
                except ValueError:
                    action=None
                if isinstance(action,Reuse) and action.ref=="c2":
                    return {'ok':True,'message':'文本 AI 连接正常，已将示例归入已有情景「请求推迟会议」。'}
                return {'ok':True,'message':'文本 AI 已连接，但未能正确复用示例情景。请核对模型设置。'}
        result=provider.complete('连接测试。只返回 JSON 对象 {"ok":true}，不要添加解释。',{}, {'type':'object','properties':{'ok':{'type':'boolean'}},'required':['ok']})
        if not isinstance(result,dict) or result.get('ok') is not True:raise ValueError()
    except ProviderError as exc:
        problem(502,exc.code,exc.message)
    except Exception:
        problem(502,'TEXT_TEST_FAILED','连接测试未返回预期结果，请检查模型与接口兼容性。')
    return {'ok':True,'message':'文本 AI 连接正常'}
