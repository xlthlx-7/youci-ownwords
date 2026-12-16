"""One explicit cloud request per operation; no hidden fallback or billing retries."""
import json
import re
from typing import Protocol
from urllib.parse import urlsplit
import httpx
from ownwords.config import Settings
from ownwords.ownership import current_owner
from ownwords import budget
from ownwords.providers.transcription import ProviderError


def message_payload(system, context, schema):
    """The budget comparison must see exactly the messages used on the wire."""
    return [
        {"role":"system","content":system+"\n只输出符合以下 JSON Schema 的 JSON 对象，不输出 Markdown：\n"+json.dumps(schema,ensure_ascii=False)},
        {"role":"user","content":json.dumps(context,ensure_ascii=False)},
    ]


class TextProvider(Protocol):
    def complete(self, system: str, context: dict, schema: dict) -> dict: ...


class CloudTextProvider:
    def __init__(self, settings: Settings, transport=None, *, max_output_tokens=6000):
        self.settings = settings
        self.transport = transport
        self.max_output_tokens = max_output_tokens
        self.owner_id = current_owner()
        self.last_total_tokens = None

    def _apply_fast_mode(self, body: dict, hostname: str):
        """Use documented provider controls; never add vendor fields to unknown gateways."""
        if hostname == 'api.deepseek.com':
            body['thinking'] = {'type': 'disabled'}
        elif hostname == 'api.openai.com':
            body['max_completion_tokens'] = body.pop('max_tokens')
            model = self.settings.text_model
            # Only date suffixes are snapshots; a "-pro" variant may have different constraints.
            no_thinking = ('gpt-6-luna', 'gpt-6-sol', 'gpt-6.1-terra', 'gpt-5.5')
            if any(model == family or re.fullmatch(re.escape(family) + r'-\d{4}-\d{2}-\d{2}', model) for family in no_thinking):
                body['reasoning_effort'] = 'none'
            elif model.startswith('gpt-6'):
                # Astra / 6.1 Sol / 6.2 do not accept "none". Preserve a supported low setting.
                body['reasoning_effort'] = 'low'

    def complete(self, system: str, context: dict, schema: dict) -> dict:
        s = self.settings
        if not s.text_configured:
            raise ProviderError('TEXT_NOT_CONFIGURED', '请在设置 → AI 与语音服务中配置文本 AI')
        url = urlsplit(s.text_base_url)
        if url.scheme != 'https' or not url.hostname or url.username or url.password or url.query or url.fragment:
            raise ProviderError('TEXT_INVALID_URL', '文本 AI 根地址必须是无账号、查询参数或片段的 HTTPS 地址')
        body = {'model': s.text_model, 'messages': message_payload(system,context,schema), 'max_tokens': self.max_output_tokens}
        self._apply_fast_mode(body, url.hostname)
        if s.text_json_mode:
            body['response_format'] = {'type': 'json_object'}
        ticket=budget.reserve(s,self.owner_id,budget.estimate(body));usage=None
        try:
            with httpx.Client(timeout=httpx.Timeout(s.text_timeout_seconds, connect=10), follow_redirects=False, transport=self.transport) as client:
                with client.stream('POST', s.text_base_url.rstrip('/') + '/chat/completions',
                                   headers={'Authorization': 'Bearer ' + s.text_api_key.get_secret_value()}, json=body) as response:
                    if not response.is_success:
                        raise ProviderError('TEXT_HTTP_ERROR', f'文本 AI 返回 HTTP {response.status_code}，请检查服务与配置；不会自动重试')
                    raw = bytearray()
                    for chunk in response.iter_bytes():
                        raw.extend(chunk)
                        if len(raw) > 2 * 1024 * 1024:
                            raise ProviderError('TEXT_INVALID_RESPONSE', 'AI 返回内容过大，请缩短材料后重试')
            data = json.loads(raw)
            usage=data['usage'].get('total_tokens') if isinstance(data.get('usage'),dict) else None
            self.last_total_tokens = usage if type(usage) is int and usage >= 0 else None
            choice = data['choices'][0]
            if choice.get('finish_reason') not in ('stop', None):
                raise ProviderError('TEXT_INCOMPLETE', 'AI 未完整生成结果，请缩短材料或调整模型后重试')
            content = choice['message']['content']
            if not isinstance(content, str):
                raise ValueError('Non-text response')
            result = json.loads(content)
            if not isinstance(result, dict):
                raise ValueError('Non-object response')
            return result
        except ProviderError:
            raise
        except httpx.TimeoutException:
            raise ProviderError('TEXT_TIMEOUT', '文本 AI 请求超时，输入已保留；请核对服务后手动重试') from None
        except httpx.RequestError:
            raise ProviderError('TEXT_CONNECTION_ERROR', '无法连接文本 AI，输入已保留，请检查服务地址与网络') from None
        except (ValueError, KeyError, IndexError, TypeError):
            raise ProviderError('TEXT_INVALID_RESPONSE', 'AI 返回格式不完整或不是有效 JSON，未替换当前草稿') from None
        finally:
            budget.settle(s,ticket,usage)

    def stream_question(self, system: str, context: dict):
        """Yield real upstream text deltas, never simulate typing from a complete response."""
        yield from self._stream_text(system,context,1000)

    def stream_material(self, system: str, context: dict, schema: dict):
        prompt=system+'\n仅输出符合以下JSON Schema的JSON，不输出代码围栏：\n'+json.dumps(schema,ensure_ascii=False)
        prompt+='\n为尽早展示结果，先输出status，再输出material，material内优先依次输出memory_anchor、sentences，再输出其他必需字段。信息不足时按既定needs_input结构返回。'
        yield from self._stream_text(prompt,context,6000)

    def _stream_text(self, system: str, context: dict, max_tokens: int):
        s=self.settings
        if not s.text_configured:
            raise ProviderError('TEXT_NOT_CONFIGURED','尚未配置文本 AI，请在设置中查看服务状态')
        url=urlsplit(s.text_base_url)
        if url.scheme!='https' or not url.hostname or url.username or url.password or url.query or url.fragment:
            raise ProviderError('TEXT_INVALID_URL','文本 AI 根地址必须是无账号和查询参数的 HTTPS 地址')
        body={'model':s.text_model,'stream':True,'messages':[{'role':'system','content':system},{'role':'user','content':json.dumps(context,ensure_ascii=False)}],'max_tokens':max_tokens}
        self._apply_fast_mode(body, url.hostname)
        if url.hostname in ('api.openai.com','api.deepseek.com'):body['stream_options']={'include_usage':True}
        ticket=budget.reserve(s,self.owner_id,budget.estimate(body));usage=None
        try:
            size=0;finished=False
            with httpx.Client(timeout=httpx.Timeout(s.text_timeout_seconds,connect=10),follow_redirects=False,transport=self.transport) as client:
                with client.stream('POST',s.text_base_url.rstrip('/')+'/chat/completions',headers={'Authorization':'Bearer '+s.text_api_key.get_secret_value()},json=body) as response:
                    if not response.is_success:
                        raise ProviderError('TEXT_HTTP_ERROR',f'文本 AI 返回 HTTP {response.status_code}，请检查服务；不会自动重试')
                    for line in response.iter_lines():
                        size+=len(line)
                        if size>2*1024*1024: raise ValueError('stream too large')
                        if not line.startswith('data:'): continue
                        value=line[5:].strip()
                        if value=='[DONE]': break
                        data=json.loads(value)
                        if isinstance(data.get('usage'),dict):usage=data['usage'].get('total_tokens')
                        if data.get('error'): raise ValueError('upstream stream error')
                        choices=data.get('choices',[])
                        if not choices: continue
                        choice=choices[0]
                        if choice.get('finish_reason'):
                            if choice['finish_reason']!='stop': raise ProviderError('TEXT_INCOMPLETE','内容未完整生成，请手动重试')
                            finished=True
                        content=choice.get('delta',{}).get('content')
                        if content:
                            if not isinstance(content,str): raise ValueError('invalid text')
                            yield content
            if not finished: raise ProviderError('TEXT_INCOMPLETE','生成中断，请手动恢复或重试')
        except ProviderError: raise
        except httpx.TimeoutException:
            raise ProviderError('TEXT_TIMEOUT','生成超时，请手动重试') from None
        except httpx.RequestError:
            raise ProviderError('TEXT_CONNECTION_ERROR','生成连接中断，请手动恢复；不会自动重复请求') from None
        except (ValueError,KeyError,IndexError,TypeError):
            raise ProviderError('TEXT_INVALID_RESPONSE','生成返回格式异常，请手动重试') from None
        finally:
            budget.settle(s,ticket,usage)
