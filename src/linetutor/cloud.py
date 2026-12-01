"""Optional external OpenAI-compatible cloud client (DeepSeek, Gemini, or custom endpoints)."""
import json
import time
from urllib.parse import urlsplit

import certifi
import requests

from .secrets import get_cloud_api_key
from .settings import load_settings
from .transport import MAX_THINK_SECONDS, Cancelled, _has_repetition_loop, abort_on_cancel, checked

CLOUD_PRESETS = {
    'deepseek': {
        'label': 'DeepSeek 官方',
        'base_url': 'https://api.deepseek.com/v1',
        'default_model': 'deepseek-flash',
        'models': ['deepseek-flash', 'deepseek-v4-pro'],
    },
    'gemini': {
        'label': 'Google Gemini',
        'base_url': 'https://generativelanguage.googleapis.com/v1beta/openai',
        'default_model': 'gemini-4-hydrogen',
        'models': ['gemini-4-hydrogen', 'gemini-4-neon', 'gemini-4-carbon', 'gemini-3.5-flash-lite'],
    },
    'custom': {
        'label': '自定义兼容服务',
        'base_url': '',
        'default_model': '',
        'models': [],
    },
}


def validate_cloud_url(url):
    raw = (url or '').strip()
    if not raw:
        raise ValueError('请填写云端服务地址。')
    p = urlsplit(raw)
    is_loopback = p.hostname in ('127.0.0.1', 'localhost', '::1')
    if p.scheme != 'https' and not (p.scheme == 'http' and is_loopback):
        raise ValueError('云端服务地址必须使用 HTTPS（本地测试地址除外）。')
    if not p.netloc or p.username or p.password or p.query or p.fragment:
        raise ValueError('云端服务地址格式无效。')
    return raw.rstrip('/')


def _convert_messages(messages):
    converted = []
    for m in messages:
        if m.get('images'):
            parts = [{'type': 'text', 'text': m.get('content', '')}]
            for img_b64 in m['images']:
                parts.append({'type': 'image_url', 'image_url': {'url': 'data:image/png;base64,' + img_b64}})
            converted.append({'role': m['role'], 'content': parts})
            continue
        entry = {'role': m['role'], 'content': m.get('content') or ''}
        if m.get('thinking'):
            entry['reasoning_content'] = m['thinking']
        if m.get('tool_calls'):
            norm_calls = []
            for idx, tc in enumerate(m['tool_calls']):
                fn = tc.get('function') or {}
                raw_args = fn.get('arguments', {})
                args_str = raw_args if isinstance(raw_args, str) else json.dumps(raw_args, ensure_ascii=False)
                item = {
                    'id': tc.get('id') or f'call_{idx}',
                    'type': 'function',
                    'function': {'name': fn.get('name', ''), 'arguments': args_str},
                }
                if tc.get('extra_content'):
                    item['extra_content'] = tc['extra_content']
                norm_calls.append(item)
            entry['tool_calls'] = norm_calls
        if m.get('tool_call_id'):
            entry['tool_call_id'] = m['tool_call_id']
        converted.append(entry)
    return converted


def _trailing_tag_prefix(text, tag):
    max_k = min(len(text), len(tag) - 1)
    for k in range(max_k, 0, -1):
        if text.endswith(tag[:k]):
            return k
    return 0


class CloudClient:
    def __init__(self, settings=None, api_key=None):
        self.settings = settings or load_settings()
        provider = self.settings.get('cloud_provider', 'deepseek')
        preset = CLOUD_PRESETS.get(provider, CLOUD_PRESETS['custom'])
        raw_url = (self.settings.get('cloud_base_url') or preset['base_url']).strip()
        self.base = validate_cloud_url(raw_url)
        self.model = (self.settings.get('cloud_model') or preset['default_model']).strip()
        self.api_key = (api_key if api_key is not None else get_cloud_api_key(provider)).strip()
        self.session = requests.Session()
        self.session.verify = certifi.where()

    def provider_kind(self):
        low = self.base.lower()
        if 'generativelanguage.googleapis.com' in low:
            return 'gemini'
        if 'api.deepseek.com' in low:
            return 'deepseek'
        prov = (self.settings.get('cloud_provider') or '').lower()
        if prov in ('gemini', 'deepseek'):
            return prov
        return 'custom'

    def display_label(self):
        kind = self.provider_kind()
        if kind == 'deepseek':
            return '云端 DeepSeek'
        if kind == 'gemini':
            return '云端 Gemini'
        return '云端模型'

    def _headers(self):
        if not self.api_key:
            raise RuntimeError('未配置云端访问密钥，请先在偏好设置中填写。')
        return {
            'Authorization': f'Bearer {self.api_key}',
            'Content-Type': 'application/json',
        }

    def test_connection(self):
        try:
            resp = self.session.get(
                self.base + '/models',
                headers=self._headers(),
                timeout=(4, 12),
                allow_redirects=False,
            )
            if resp.ok:
                data = resp.json().get('data') or []
                return True, f'连接成功（可用模型 {len(data)} 个）'
            if resp.status_code in (401, 403):
                return False, f'密钥无效或无权限（HTTP {resp.status_code}）'
            return False, f'服务返回 HTTP {resp.status_code}：{resp.text[:120]}'
        except Exception as exc:
            return False, f'连接失败：{exc}'

    def _build_body(self, converted, tools=None, think=True, **overrides):
        kind = self.provider_kind()
        level = self.settings.get('cloud_thinking_level', 'medium')
        if level not in ('low', 'medium', 'high', 'xhigh'):
            level = 'medium'
        max_tok = overrides.get('num_predict', -1)
        body = {
            'model': self.model,
            'messages': converted,
            'stream': True,
            'max_tokens': max_tok if (isinstance(max_tok, int) and max_tok > 0) else 8192,
        }
        if tools:
            body['tools'] = tools
        use_think = True if think is None else bool(think)
        if kind == 'gemini':
            g_level = level if use_think else 'low'
            body['extra_body'] = {
                'google': {
                    'thinking_config': {
                        'thinking_level': g_level,
                        'include_thoughts': bool(use_think),
                    }
                }
            }
        elif kind == 'deepseek':
            if use_think:
                ds_effort = {'low': 'low', 'medium': 'high', 'high': 'high', 'xhigh': 'max'}[level]
                body['reasoning_effort'] = ds_effort
                body['thinking'] = {'type': 'enabled'}
            else:
                body['reasoning_effort'] = 'none'
                body['temperature'] = overrides.get('temperature', 0.6)
        else:
            if use_think:
                body['reasoning_effort'] = 'high' if level == 'xhigh' else level
            body['temperature'] = overrides.get('temperature', 0.6)
        return body

    def stream(self, messages, on_token, cancel=None, schema=None, tools=None, think=None, on_think=None, **overrides):
        if not self.model:
            raise RuntimeError('请先在偏好设置中指定云端模型名称。')
        converted = _convert_messages(messages)
        body = self._build_body(converted, tools=tools, think=think, **overrides)

        start = time.perf_counter()
        first = None
        output = []
        thinking_parts = []
        tool_accum = {}
        finish_reason = None
        loop_stopped = False
        think_chunks = 0
        out_chunks = 0
        in_thought = False
        pending = ''

        def _emit_think(text):
            nonlocal first, think_chunks
            if not text:
                return
            first = first or time.perf_counter()
            thinking_parts.append(text)
            if on_think:
                on_think(text)
            think_chunks += 1

        def _emit_answer(text):
            nonlocal first, out_chunks
            if not text:
                return
            first = first or time.perf_counter()
            output.append(text)
            on_token(text)
            out_chunks += 1

        try:
            with abort_on_cancel(cancel, self.session):
                with self.session.post(
                    self.base + '/chat/completions',
                    headers=self._headers(),
                    json=body,
                    stream=True,
                    timeout=(5, 180),
                    allow_redirects=False,
                ) as response:
                    with abort_on_cancel(cancel, response):
                        if not response.ok:
                            raise RuntimeError(f'云端服务请求失败（HTTP {response.status_code}）：{response.text[:240]}')
                        for raw_bytes in response.iter_lines(chunk_size=1):
                            checked(cancel)
                            raw = raw_bytes.decode('utf-8', errors='replace') if isinstance(raw_bytes, (bytes, bytearray)) else str(raw_bytes or '')
                            if not raw or not raw.startswith('data:'):
                                continue
                            payload = raw[5:].strip()
                            if payload == '[DONE]':
                                break
                            try:
                                chunk = json.loads(payload)
                            except ValueError:
                                continue
                            choices = chunk.get('choices') or []
                            if not choices:
                                continue
                            delta = choices[0].get('delta') or {}
                            finish_reason = choices[0].get('finish_reason') or finish_reason

                            extra_google = (delta.get('extra_content') or {}).get('google') or {}
                            google_thought = extra_google.get('thought')
                            reasoning = ''
                            for cand in (delta.get('reasoning_content'), delta.get('reasoning'), google_thought):
                                if isinstance(cand, str) and cand:
                                    reasoning = cand
                                    break
                            if reasoning:
                                _emit_think(reasoning)

                            token = delta.get('content')
                            if isinstance(token, str) and token:
                                buf = pending + token
                                pending = ''
                                while buf:
                                    if not in_thought:
                                        idx = buf.find('<thought>')
                                        if idx != -1:
                                            if idx > 0:
                                                (_emit_think if google_thought is True else _emit_answer)(buf[:idx])
                                            in_thought = True
                                            buf = buf[idx + 9:]
                                        else:
                                            keep = _trailing_tag_prefix(buf, '<thought>')
                                            head = buf[:len(buf) - keep] if keep else buf
                                            if head:
                                                (_emit_think if google_thought is True else _emit_answer)(head)
                                            pending = buf[len(buf) - keep:] if keep else ''
                                            break
                                    else:
                                        idx = buf.find('</thought>')
                                        if idx != -1:
                                            if idx > 0:
                                                _emit_think(buf[:idx])
                                            in_thought = False
                                            buf = buf[idx + 10:]
                                            if not output:
                                                buf = buf.lstrip('\r\n')
                                        else:
                                            keep = _trailing_tag_prefix(buf, '</thought>')
                                            head = buf[:len(buf) - keep] if keep else buf
                                            if head:
                                                _emit_think(head)
                                            pending = buf[len(buf) - keep:] if keep else ''
                                            break

                            for tc_delta in delta.get('tool_calls') or []:
                                idx = tc_delta.get('index', 0)
                                entry = tool_accum.setdefault(idx, {
                                    'id': tc_delta.get('id') or f'call_{idx}',
                                    'function': {'name': '', 'arguments': ''},
                                })
                                if tc_delta.get('id'):
                                    entry['id'] = tc_delta['id']
                                if tc_delta.get('extra_content'):
                                    entry['extra_content'] = tc_delta['extra_content']
                                elif delta.get('extra_content') and 'extra_content' not in entry:
                                    entry['extra_content'] = delta['extra_content']
                                fn = tc_delta.get('function') or {}
                                if fn.get('name'):
                                    entry['function']['name'] += fn['name']
                                if fn.get('arguments'):
                                    entry['function']['arguments'] += fn['arguments']

                            if not tool_accum:
                                if out_chunks >= 24 and out_chunks % 8 == 0 and _has_repetition_loop(''.join(output[-120:])):
                                    loop_stopped = True
                                    break
                                if not output:
                                    if (time.perf_counter() - start) >= MAX_THINK_SECONDS or (
                                        think_chunks >= 32 and think_chunks % 8 == 0 and _has_repetition_loop(''.join(thinking_parts[-120:]))
                                    ):
                                        loop_stopped = True
                                        break
        except Cancelled:
            raise
        except Exception:
            checked(cancel)
            raise

        if pending:
            (_emit_think if in_thought else _emit_answer)(pending)
            pending = ''

        checked(cancel)
        tool_calls = []
        for idx in sorted(tool_accum):
            tc = tool_accum[idx]
            raw_args = tc['function']['arguments']
            try:
                parsed_args = json.loads(raw_args) if raw_args else {}
            except ValueError:
                parsed_args = raw_args
            item = {
                'id': tc['id'],
                'function': {'name': tc['function']['name'], 'arguments': parsed_args},
            }
            if tc.get('extra_content'):
                item['extra_content'] = tc['extra_content']
            tool_calls.append(item)

        elapsed = round(time.perf_counter() - start, 3)
        return ''.join(output), {
            'total_seconds': elapsed,
            'first_token_seconds': round(first - start, 3) if first else None,
            'tokens_per_second': None,
            'output_tokens': len(output),
            'prompt_seconds': 0.0,
            'truncated': finish_reason == 'length',
            'loop_stopped': loop_stopped,
            'thinking': ''.join(thinking_parts),
            'tool_calls': tool_calls,
        }
