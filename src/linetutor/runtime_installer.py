"""Explicit installer only; never imported by the offline inference path."""
import hashlib
import json
import os
import ssl
import sys
import tarfile
import urllib.error
import urllib.request
import zipfile
from .paths import ROOT, DATA
from .service import ollama_executable

VERSION = 'v0.40.13'
URL = f'https://github.com/ollama/ollama/releases/download/{VERSION}/ollama-windows-amd64.zip'
SHA256 = '7afa38624fa62ee5d8293422d0ab084c1bb4603134c7f4dafce11a033b57cc19'
MAC_URLS = (
    f'https://github.com/ollama/ollama/releases/download/{VERSION}/ollama-darwin.tgz',
    'https://github.com/ollama/ollama/releases/latest/download/ollama-darwin.tgz',
)


def _ssl_context():
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


def _write_progress(value):
    DATA.mkdir(parents=True, exist_ok=True)
    tmp = DATA / 'download-progress.tmp'
    tmp.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')
    tmp.replace(DATA / 'download-progress.json')


def _ensure_runtime_macos():
    exe = ollama_executable()
    if exe and exe.exists():
        return
    target = ROOT / 'runtime' / 'ollama'
    cache = DATA / 'install-cache'
    cache.mkdir(parents=True, exist_ok=True)
    archive = cache / 'ollama-darwin.tgz'
    last_err = None
    ctx = _ssl_context()
    for url in MAC_URLS:
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'Chengyan/0.5.0'})
            response = urllib.request.urlopen(req, timeout=60, context=ctx)
            total = int(response.headers.get('Content-Length', 0))
            completed = 0
            with response, archive.open('wb') as output:
                while chunk := response.read(1024 * 1024):
                    output.write(chunk)
                    completed += len(chunk)
                    _write_progress({
                        'model': '本地推理引擎 (Ollama macOS)',
                        'status': 'runtime_download',
                        'completed': completed,
                        'total': total,
                    })
            last_err = None
            break
        except urllib.error.HTTPError as exc:
            last_err = exc
            if exc.code != 404:
                raise
    if last_err is not None:
        raise last_err
    target.mkdir(parents=True, exist_ok=True)
    with tarfile.open(archive, 'r:gz') as tf:
        for member in tf.getmembers():
            dest = (target / member.name).resolve()
            if not dest.is_relative_to(target.resolve()):
                raise RuntimeError('安装包路径无效。')
        tf.extractall(target)
    for bin_path in [target / 'ollama', target / 'bin' / 'ollama', *target.rglob('ollama')]:
        if bin_path.is_file():
            os.chmod(bin_path, 0o755)
    (target / 'release.json').write_text(json.dumps({'version': VERSION, 'platform': 'darwin'}, encoding='utf-8'), encoding='utf-8')


def ensure_runtime():
    if sys.platform == 'darwin':
        _ensure_runtime_macos()
        return
    target = ROOT / 'runtime' / 'ollama'
    if (target / 'ollama.exe').exists() and (target / 'lib/ollama/cuda_v13/ggml-cuda.dll').exists():
        return
    cache = DATA / 'install-cache'
    cache.mkdir(parents=True, exist_ok=True)
    archive = cache / 'ollama-windows-amd64.zip'
    if not archive.exists():
        archive.touch()
    existing = archive.stat().st_size
    headers = {'User-Agent': 'Chengyan/0.5.0'}
    if existing:
        headers['Range'] = f'bytes={existing}-'
    request = urllib.request.Request(URL, headers=headers)
    try:
        response = urllib.request.urlopen(request, timeout=60, context=_ssl_context())
        if existing and response.status != 206:
            existing = 0
        total = int(response.headers.get('Content-Length', 0)) + existing
        with response, archive.open('ab' if existing else 'wb') as output:
            while chunk := response.read(1024 * 1024):
                output.write(chunk)
                existing += len(chunk)
                _write_progress({
                    'model': '本地推理引擎 (Ollama)',
                    'status': 'runtime_download',
                    'completed': existing,
                    'total': total,
                })
    except urllib.error.HTTPError as exc:
        if exc.code != 416:
            raise
    with archive.open('rb') as file:
        if hashlib.file_digest(file, 'sha256').hexdigest() != SHA256:
            raise RuntimeError('运行库校验失败。请清理 data/install-cache 中的安装包后重试。')
    target.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as zipped:
        for item in zipped.infolist():
            if not (target / item.filename).resolve().is_relative_to(target.resolve()):
                raise RuntimeError('安装包路径无效。')
        zipped.extractall(target)
    (target / 'release.json').write_text(json.dumps({'version': VERSION, 'sha256': SHA256, 'source': URL}), encoding='utf-8')
