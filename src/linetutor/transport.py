"""Inference transport: loopback only, redirects and environment proxies disabled."""
import base64
from contextlib import contextmanager
import json
import threading
import time
from urllib.parse import urlsplit
import numpy as np
import requests
from .settings import load_settings

MAX_THINK_SECONDS = 90.0


class Cancelled(Exception):
    pass


class CancelToken:
    """Thread-safe cancellation token supporting instant socket-close abort callbacks."""

    def __init__(self):
        self._event = threading.Event()
        self._lock = threading.Lock()
        self._callbacks = []

    def is_set(self):
        return self._event.is_set()

    def clear(self):
        self._event.clear()

    def register(self, callback):
        with self._lock:
            if self._event.is_set():
                try:
                    callback()
                except Exception:
                    pass
                return
            self._callbacks.append(callback)

    def unregister(self, callback):
        with self._lock:
            try:
                self._callbacks.remove(callback)
            except ValueError:
                pass

    def set(self):
        with self._lock:
            self._event.set()
            cbs = list(self._callbacks)
            self._callbacks.clear()
        for cb in cbs:
            try:
                cb()
            except Exception:
                pass


def checked(cancel):
    if cancel and cancel.is_set():
        raise Cancelled('已停止')


@contextmanager
def abort_on_cancel(cancel, *closables):
    """Close blocking HTTP streams/sessions immediately when cancel is triggered."""
    if not cancel or not hasattr(cancel, 'register'):
        yield
        return

    def _abort():
        for obj in closables:
            if obj is not None:
                try:
                    obj.close()
                except Exception:
                    pass

    cancel.register(_abort)
    try:
        yield
    finally:
        cancel.unregister(_abort)


def validate_loopback(url):
    p = urlsplit(url)
    if (
        p.scheme not in ('http', 'https')
        or p.hostname not in ('localhost', '127.0.0.1', '::1')
        or p.username
        or p.password
        or p.query
        or p.fragment
        or p.path not in ('', '/', '/v1', '/v1/')
    ):
        raise ValueError('离线模式只允许本机推理地址（127.0.0.1、localhost 或 ::1）。')
    return url.rstrip('/')


def _has_repetition_loop(text):
    """Detect degenerate repeating blocks at the tail of streamed reasoning/content."""
    if not text:
        return False
    tail = text[-900:]
    if len(tail) >= 160:
        for size in (64, 48):
            if len(tail) >= size * 3:
                for start in range(0, len(tail) - size * 2, 16):
                    seg = tail[start:start + size]
                    if len(set(seg.strip())) > 3 and tail.count(seg) >= 3:
                        return True
    short = text[-400:]
    if len(short) >= 120:
        for start in range(0, len(short) - 48, 12):
            seg = short[start:start + 24]
            if len(set(seg.strip())) > 3 and short.count(seg) >= 4:
                return True
    return False


class Ollama:
    def __init__(self, settings=None):
        self.settings = settings or load_settings()
        self.base = validate_loopback(self.settings['ollama_url'])
        self.is_openai = self.base.endswith('/v1')
        self.session = requests.Session()
        self.session.trust_env = False

    def models(self):
        if self.is_openai:
            response = self.session.get(self.base + '/models', timeout=(2, 4), allow_redirects=False)
            response.raise_for_status()
            return [m['id'] for m in response.json().get('data', []) if m.get('id')]
        response = self.session.get(self.base + '/api/tags', timeout=(2, 4), allow_redirects=False)
        response.raise_for_status()
        return [m['name'] for m in response.json().get('models', [])]

    def chat_models(self):
        return [m for m in self.models() if 'embed' not in m.lower()]

    def warmup(self):
        if self.is_openai:
            return
        body = {
            'model': self.settings['model'],
            'prompt': '',
            'keep_alive': '5m',
            'options': {'num_ctx': self.settings['context']},
            'stream': False,
        }
        response = self.session.post(
            self.base + '/api/generate',
            json=body,
            timeout=(2, 120),
            allow_redirects=False,
        )
        if response.status_code >= 500:
            time.sleep(1.0)
            response = self.session.post(
                self.base + '/api/generate',
                json=body,
                timeout=(2, 120),
                allow_redirects=False,
            )
        response.raise_for_status()
        # Warm the vision path too, so its first kernel initialization occurs before
        # the user's first screenshot rather than being mistaken for slow OCR.
        import io
        from PIL import Image
        image = Image.new('RGB', (96, 96), 'white')
        out = io.BytesIO()
        image.save(out, format='PNG')
        self.stream(
            [{'role': 'user', 'content': 'Reply OK.', 'images': [base64.b64encode(out.getvalue()).decode('ascii')]}],
            lambda _: None,
            num_predict=1,
            think=False,
        )

    def stream(
        self,
        messages,
        on_token,
        cancel=None,
        schema=None,
        tools=None,
        think=None,
        on_think=None,
        **overrides,
    ):
        """Stream a chat completion. Returns (content_text, stats_dict) where stats may contain
        'thinking' and 'tool_calls' for thinking/tool-calling turns."""
        checked(cancel)
        if self.is_openai:
            return self._stream_openai(messages, on_token, cancel, tools=tools, think=think, on_think=on_think, **overrides)

        use_think = True if think is None else bool(think)
        default_temp = 0.0 if schema else float(self.settings.get('temperature', 0.6))
        default_presence = 1.2 if use_think else (0.0 if schema else 0.4)
        options = {
            'num_ctx': self.settings['context'],
            'num_predict': self.settings['max_tokens'],
            'temperature': default_temp,
            'presence_penalty': default_presence,
            'repeat_penalty': 1.05,
            'num_thread': 6,
        } | overrides
        body = {
            'model': self.settings['model'],
            'messages': messages,
            'stream': True,
            'think': use_think,
            'keep_alive': '5m',
            'options': options,
        }
        if schema:
            body['format'] = schema
        if tools:
            body['tools'] = tools

        start = time.perf_counter()
        first = None
        output = []
        thinking_parts = []
        tool_calls = []
        stats = {}
        loop_stopped = False
        think_chunks = 0
        out_chunks = 0

        try:
            with abort_on_cancel(cancel, self.session):
                for attempt in range(2):
                    checked(cancel)
                    with self.session.post(
                        self.base + '/api/chat',
                        json=body,
                        stream=True,
                        timeout=(3, 240),
                        allow_redirects=False,
                    ) as response:
                        with abort_on_cancel(cancel, response):
                            if response.status_code >= 500 and attempt == 0:
                                checked(cancel)
                                time.sleep(1.0)
                                continue
                            if not response.ok:
                                raise RuntimeError(f'本地模型请求失败（HTTP {response.status_code}）：{response.text[:240]}')
                            for raw in response.iter_lines(chunk_size=1):
                                checked(cancel)
                                if not raw:
                                    continue
                                event = json.loads(raw)
                                if event.get('error'):
                                    raise RuntimeError(event['error'])
                                msg = event.get('message', {})
                                think_chunk = msg.get('thinking', '')
                                if think_chunk:
                                    first = first or time.perf_counter()
                                    thinking_parts.append(think_chunk)
                                    if on_think:
                                        on_think(think_chunk)
                                    think_chunks += 1
                                token = msg.get('content', '')
                                if token:
                                    first = first or time.perf_counter()
                                    output.append(token)
                                    on_token(token)
                                    out_chunks += 1
                                if msg.get('tool_calls'):
                                    tool_calls.extend(msg['tool_calls'])
                                if not event.get('done'):
                                    if token and out_chunks % 20 == 0:
                                        if _has_repetition_loop(''.join(output[-120:])):
                                            loop_stopped = True
                                            break
                                    elif think_chunk and not output and not tool_calls:
                                        if (time.perf_counter() - start) >= MAX_THINK_SECONDS or (
                                            think_chunks % 20 == 0 and _has_repetition_loop(''.join(thinking_parts[-120:]))
                                        ):
                                            loop_stopped = True
                                            break
                                if event.get('done'):
                                    stats = event
                            break
        except Cancelled:
            raise
        except Exception:
            checked(cancel)
            raise

        checked(cancel)
        duration = stats.get('eval_duration', 0) / 1e9
        return ''.join(output), {
            'total_seconds': round(time.perf_counter() - start, 3),
            'first_token_seconds': round(first - start, 3) if first else None,
            'tokens_per_second': round(stats.get('eval_count', 0) / duration, 1) if duration else None,
            'output_tokens': stats.get('eval_count', 0),
            'prompt_seconds': round(stats.get('prompt_eval_duration', 0) / 1e9, 3),
            'truncated': stats.get('done_reason') == 'length',
            'loop_stopped': loop_stopped,
            'thinking': ''.join(thinking_parts),
            'tool_calls': tool_calls,
        }

    def _stream_openai(self, messages, on_token, cancel=None, tools=None, think=None, on_think=None, **overrides):
        """OpenAI-compatible loopback endpoint (e.g., local llama.cpp gateway on 127.0.0.1:8080/v1)."""
        converted = []
        for m in messages:
            if m.get('images'):
                parts = [{'type': 'text', 'text': m.get('content', '')}]
                for img_b64 in m['images']:
                    parts.append({'type': 'image_url', 'image_url': {'url': 'data:image/png;base64,' + img_b64}})
                converted.append({'role': m['role'], 'content': parts})
            else:
                entry = {'role': m['role'], 'content': m.get('content') or ''}
                if m.get('thinking'):
                    entry['reasoning_content'] = m['thinking']
                if m.get('tool_calls'):
                    norm_calls = []
                    for idx, tc in enumerate(m['tool_calls']):
                        fn = tc.get('function') or {}
                        raw_args = fn.get('arguments', {})
                        args_str = raw_args if isinstance(raw_args, str) else json.dumps(raw_args, ensure_ascii=False)
                        norm_calls.append({
                            'id': tc.get('id') or f'call_{idx}',
                            'type': 'function',
                            'function': {'name': fn.get('name', ''), 'arguments': args_str},
                        })
                    entry['tool_calls'] = norm_calls
                if m.get('tool_call_id'):
                    entry['tool_call_id'] = m['tool_call_id']
                converted.append(entry)
        use_think = True if think is None else bool(think)
        max_tok = overrides.get('num_predict', self.settings['max_tokens'])
        body = {
            'model': self.settings['model'],
            'messages': converted,
            'stream': True,
            'temperature': overrides.get('temperature', self.settings.get('temperature', 0.6)),
            'presence_penalty': overrides.get('presence_penalty', 1.2 if use_think else 0.4),
            'max_tokens': max_tok if (isinstance(max_tok, int) and max_tok > 0) else 8192,
        }
        if tools:
            body['tools'] = tools
        start = time.perf_counter()
        first = None
        output = []
        thinking_parts = []
        tool_accum = {}
        finish_reason = None
        loop_stopped = False
        think_chunks = 0
        out_chunks = 0

        try:
            with abort_on_cancel(cancel, self.session):
                with self.session.post(
                    self.base + '/chat/completions',
                    json=body,
                    stream=True,
                    timeout=(3, 240),
                    allow_redirects=False,
                ) as response:
                    with abort_on_cancel(cancel, response):
                        if not response.ok:
                            raise RuntimeError(f'本地模型请求失败（HTTP {response.status_code}）：{response.text[:240]}')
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
                            reasoning = delta.get('reasoning_content') or delta.get('reasoning') or ''
                            if reasoning:
                                first = first or time.perf_counter()
                                thinking_parts.append(reasoning)
                                if on_think:
                                    on_think(reasoning)
                                think_chunks += 1
                            token = delta.get('content') or ''
                            if token:
                                first = first or time.perf_counter()
                                output.append(token)
                                on_token(token)
                                out_chunks += 1
                            for tc in delta.get('tool_calls') or []:
                                idx = tc.get('index', 0)
                                slot = tool_accum.setdefault(idx, {'id': tc.get('id', f'call_{idx}'), 'function': {'name': '', 'arguments': ''}})
                                if tc.get('id'):
                                    slot['id'] = tc['id']
                                fn = tc.get('function') or {}
                                if fn.get('name'):
                                    slot['function']['name'] += fn['name']
                                if fn.get('arguments'):
                                    slot['function']['arguments'] += fn['arguments']
                            if finish_reason is None:
                                if token and out_chunks % 20 == 0 and _has_repetition_loop(''.join(output[-120:])):
                                    loop_stopped = True
                                    break
                                if reasoning and not output and not tool_accum:
                                    if (time.perf_counter() - start) >= MAX_THINK_SECONDS or (
                                        think_chunks % 20 == 0 and _has_repetition_loop(''.join(thinking_parts[-120:]))
                                    ):
                                        loop_stopped = True
                                        break
        except Cancelled:
            raise
        except Exception:
            checked(cancel)
            raise

        checked(cancel)
        parsed_calls = []
        for idx in sorted(tool_accum):
            slot = tool_accum[idx]
            raw_args = slot['function']['arguments']
            try:
                args = json.loads(raw_args) if raw_args else {}
            except ValueError:
                args = {}
            parsed_calls.append({'id': slot['id'], 'function': {'name': slot['function']['name'], 'arguments': args}})
        return ''.join(output), {
            'total_seconds': round(time.perf_counter() - start, 3),
            'first_token_seconds': round(first - start, 3) if first else None,
            'tokens_per_second': None,
            'output_tokens': len(output),
            'prompt_seconds': None,
            'truncated': finish_reason == 'length',
            'loop_stopped': loop_stopped,
            'thinking': ''.join(thinking_parts),
            'tool_calls': parsed_calls,
        }

    def embed(self, texts, gpu=True):
        embed_base = 'http://127.0.0.1:11434' if self.is_openai else self.base
        use_gpu = bool(gpu) and not self.is_openai
        opts = {'num_ctx': 2048} if use_gpu else {'num_gpu': 0, 'num_ctx': 2048}
        payload = {
            'model': self.settings['embed_model'],
            'input': texts,
            'truncate': True,
            'keep_alive': '30s' if use_gpu else '5m',
            'options': opts,
        }
        response = self.session.post(
            embed_base + '/api/embed',
            json=payload,
            timeout=(3, 180),
            allow_redirects=False,
        )
        if response.status_code >= 500 and use_gpu:
            fallback = dict(payload, keep_alive='5m', options={'num_gpu': 0, 'num_ctx': 2048})
            response = self.session.post(
                embed_base + '/api/embed',
                json=fallback,
                timeout=(3, 180),
                allow_redirects=False,
            )
        response.raise_for_status()
        vectors = np.asarray(response.json()['embeddings'], dtype=np.float32)
        if vectors.ndim != 2 or vectors.shape[0] != len(texts):
            raise RuntimeError('语义模型返回了不完整的索引。')
        return vectors / np.maximum(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-12)

    def unload_embed(self):
        """Release embedding model VRAM immediately after bulk indexing."""
        embed_base = 'http://127.0.0.1:11434' if self.is_openai else self.base
        try:
            self.session.post(
                embed_base + '/api/embed',
                json={'model': self.settings['embed_model'], 'input': '', 'keep_alive': 0},
                timeout=(2, 10),
                allow_redirects=False,
            )
        except Exception:
            pass

    def unload_chat(self):
        """Release chat model VRAM on demand from either Ollama or local /v1 gateway."""
        try:
            if self.is_openai:
                admin_base = self.base[:-3]
                self.session.post(
                    admin_base + '/admin/unload',
                    timeout=(2, 10),
                    allow_redirects=False,
                )
            else:
                self.session.post(
                    self.base + '/api/generate',
                    json={'model': self.settings['model'], 'prompt': '', 'keep_alive': 0},
                    timeout=(2, 10),
                    allow_redirects=False,
                )
        except Exception:
            pass
