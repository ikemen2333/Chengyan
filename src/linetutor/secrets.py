"""Isolated credential storage: keys live only in DATA/secrets.json, never in settings.json or logs."""
import json
import os
import sys
from . import paths as _paths


def _secrets_path():
    return _paths.DATA / 'secrets.json'


def load_secrets():
    try:
        raw = json.loads(_secrets_path().read_text(encoding='utf-8'))
        if isinstance(raw, dict):
            return {str(k): str(v or '') for k, v in raw.items()}
    except (OSError, ValueError):
        pass
    return {}


def save_secrets(data):
    clean = {str(k): str(v or '') for k, v in (data or {}).items() if str(v or '').strip()}
    path = _secrets_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(clean, ensure_ascii=False, indent=2), encoding='utf-8')
    tmp.replace(path)
    if sys.platform != 'win32':
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass


def get_cloud_api_key(provider='deepseek'):
    data = load_secrets()
    prov = (provider or 'deepseek').strip().lower()
    key = data.get(prov, '').strip()
    if not key and prov != 'custom':
        return ''
    return key


def set_cloud_api_key(key, provider='deepseek'):
    data = load_secrets()
    prov = (provider or 'deepseek').strip().lower()
    cleaned = (key or '').strip()
    if cleaned:
        data[prov] = cleaned
    else:
        data.pop(prov, None)
    save_secrets(data)
