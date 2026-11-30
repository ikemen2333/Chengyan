"""Settings contain no credentials and no public network endpoints."""
import json
from .paths import DATA

DEFAULTS = {
    'model': 'qwen3.5:9b-q4_K_M',
    'embed_model': 'qwen3-embedding:0.6b',
    'ollama_url': 'http://127.0.0.1:11434',
    'course': '全部课程',
    'context': 16384,
    'max_tokens': 2048,
    'temperature': 0.6,
    'think_mode': True,
    'agentic_rag': True,
    'web_search': True,
    'save_sessions': True,
    'answer_mode': 'chat',
    'answer_language': 'auto',
    'kv_cache': 'q8_0',
    'strict_sources': False,
    'remember_history': True,
    'image_edge': 1536,
    'ocr_mode': 'auto',
    'prewarm': True,
    'width': 460,
    'bar_height': 36,
    'compact_lines': 1,
    'adaptive_bg': True,
    'font_size': 14,
    'opacity': 1.0,
    'x': None,
    'y': None,
    'always_on_top': False,
    'hover_controls': True,
    'close_to_tray': False,
    'background': '#ffffff',
    'foreground': '#252b38',
    'theme': 'cloud',
    'view_mode': 'chat',
    'interaction': 'chat',
    'chat_width': 1120,
    'chat_height': 780,
    'chat_x': None,
    'chat_y': None,
    'sidebar_collapsed': False,
    'show_confidence': True,
    'cloud_enabled': False,
    'cloud_provider': 'deepseek',
    'cloud_base_url': 'https://api.deepseek.com/v1',
    'cloud_model': 'deepseek-flash',
    'cloud_thinking_level': 'medium',
    'cloud_route_calc': True,
    'cloud_route_miss': True,
    'cloud_include_kb': True,
    'auto_check_updates': True,
    'settings_version': 6,
}


def load_settings():
    try:
        raw = json.loads((DATA / 'settings.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        raw = {}
    # Drop old provider, search and credential settings rather than carrying them forward.
    result = DEFAULTS | {k: v for k, v in raw.items() if k in DEFAULTS}
    ver = raw.get('settings_version', 0)
    if ver < 3:
        for key in ('font_size', 'width', 'bar_height', 'opacity', 'always_on_top',
                    'theme', 'view_mode', 'interaction', 'background', 'foreground'):
            result[key] = DEFAULTS[key]
    if ver < 4:
        # Upgrade v3 conservative limits (4096 ctx / f16 / 800 max_tokens) to v4 defaults.
        if raw.get('context') in (None, 4096):
            result['context'] = DEFAULTS['context']
        if raw.get('kv_cache') in (None, 'f16'):
            result['kv_cache'] = DEFAULTS['kv_cache']
        if raw.get('max_tokens') in (None, 800):
            result['max_tokens'] = DEFAULTS['max_tokens']
        if raw.get('bar_height') in (None, 54):
            result['bar_height'] = DEFAULTS['bar_height']
        result['settings_version'] = 4
    if ver < 5:
        result['think_mode'] = True
        result['settings_version'] = 5
    if ver < 6:
        result['settings_version'] = 6

    result['font_size'] = max(11, min(32, int(result['font_size'])))
    result['width'] = max(260, min(3000, int(result['width'])))
    result['bar_height'] = max(32, min(260, int(result['bar_height'])))
    result['compact_lines'] = 2 if int(result.get('compact_lines', 1)) >= 2 else 1
    result['opacity'] = max(0.35, min(1.0, float(result['opacity'])))
    result['context'] = max(4096, min(131072, int(result['context'])))
    result['max_tokens'] = max(128, min(8192, int(result['max_tokens'])))
    result['temperature'] = max(0.0, min(1.5, float(result.get('temperature', 0.6))))
    if result['kv_cache'] not in ('f16', 'q8_0', 'q4_0'):
        result['kv_cache'] = 'q8_0'
    if result['answer_mode'] not in ('chat', 'auto', 'choice', 'fill', 'essay', 'explain'):
        result['answer_mode'] = 'chat'
    if result.get('answer_language') not in ('auto', 'en', 'zh'):
        result['answer_language'] = 'auto'
    if result['theme'] not in ('cloud', 'sand', 'sage', 'night'):
        result['theme'] = 'cloud'
    if result.get('cloud_provider') not in ('deepseek', 'gemini', 'custom'):
        result['cloud_provider'] = 'deepseek'
    if result.get('cloud_thinking_level') not in ('low', 'medium', 'high', 'xhigh'):
        result['cloud_thinking_level'] = 'medium'
    for flag_key in ('cloud_enabled', 'cloud_route_calc', 'cloud_route_miss', 'cloud_include_kb', 'auto_check_updates'):
        result[flag_key] = bool(result.get(flag_key, DEFAULTS[flag_key]))
    result['close_to_tray'] = bool(result.get('close_to_tray', False))
    return result


def save_settings(settings):
    result = DEFAULTS | {k: v for k, v in settings.items() if k in DEFAULTS}
    result['settings_version'] = 6
    temp = DATA / 'settings.tmp'
    temp.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    temp.replace(DATA / 'settings.json')
