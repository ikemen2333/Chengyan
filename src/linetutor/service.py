"""Start only this installation's local inference service; no global environment edits."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import urllib.request

from .paths import ROOT, DATA
from .settings import load_settings

BASE = 'http://127.0.0.1:11434'


def ollama_executable():
    """Locate the private or system Ollama executable across Windows and macOS/POSIX."""
    if sys.platform == 'win32':
        return (ROOT / 'runtime' / 'ollama' / 'ollama.exe').resolve()
    for private_bin in (
        (ROOT / 'runtime' / 'ollama' / 'ollama').resolve(),
        (ROOT / 'runtime' / 'ollama' / 'bin' / 'ollama').resolve(),
    ):
        if private_bin.exists():
            return private_bin
    runtime_root = (ROOT / 'runtime' / 'ollama').resolve()
    if runtime_root.is_dir():
        for found in runtime_root.rglob('ollama'):
            if found.is_file():
                return found.resolve()
    for candidate in (
        Path('/Applications/Ollama.app/Contents/Resources/ollama'),
        Path('/opt/homebrew/bin/ollama'),
        Path('/usr/local/bin/ollama'),
    ):
        if candidate.exists():
            return candidate
    which = shutil.which('ollama')
    return Path(which).resolve() if which else (ROOT / 'runtime' / 'ollama' / 'ollama').resolve()


def available(base=BASE):
    try:
        with urllib.request.urlopen(base.rstrip('/') + '/api/version', timeout=2) as response:
            return json.load(response)
    except Exception:
        return None


def _installed_tags(base=BASE):
    try:
        with urllib.request.urlopen(base.rstrip('/') + '/api/tags', timeout=2) as response:
            return [m.get('name', '') for m in json.load(response).get('models', [])]
    except Exception:
        return None


def _has_local_manifests():
    manifests = (DATA / 'models' / 'manifests').resolve()
    return manifests.is_dir() and any(manifests.rglob('*'))


def stop_service():
    pid_file = DATA / 'service.pid'
    killed = False
    had_pid = pid_file.exists()
    if had_pid:
        try:
            pid = int(pid_file.read_text(encoding='ascii').strip())
            try:
                import psutil
                proc = psutil.Process(pid)
                for child in proc.children(recursive=True):
                    try:
                        child.kill()
                    except Exception:
                        pass
                proc.kill()
                killed = True
            except Exception:
                pass
            if sys.platform == 'win32':
                subprocess.run(
                    ['taskkill', '/PID', str(pid), '/T', '/F'],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
                killed = True
            else:
                try:
                    os.kill(pid, 15)
                    killed = True
                except Exception:
                    pass
        except Exception:
            pass
        try:
            pid_file.unlink(missing_ok=True)
        except Exception:
            pass

    # Unconditionally terminate any residual Chengyan ollama / llama-server processes
    try:
        import psutil
        runtime_dir = str((ROOT / 'runtime' / 'ollama').resolve()).lower()
        target_names = {'ollama.exe', 'llama-server.exe', 'ollama_llama_server.exe', 'ollama', 'llama-server'}
        matches = []
        for proc in psutil.process_iter(['pid', 'name', 'exe']):
            try:
                exe = (proc.info.get('exe') or '').lower()
                name = (proc.info.get('name') or '').lower()
            except Exception:
                continue
            is_ours = (
                (exe and runtime_dir and exe.startswith(runtime_dir))
                or (name in target_names and 'chengyan' in exe)
            )
            if is_ours:
                matches.append(proc)
        for proc in matches:
            try:
                for child in proc.children(recursive=True):
                    try:
                        child.kill()
                    except Exception:
                        pass
                proc.kill()
                if sys.platform == 'win32':
                    subprocess.run(
                        ['taskkill', '/PID', str(proc.pid), '/T', '/F'],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        creationflags=subprocess.CREATE_NO_WINDOW,
                    )
                killed = True
            except Exception:
                pass
    except Exception:
        pass

    if killed or had_pid:
        for _ in range(15):
            if not available():
                break
            time.sleep(0.2)
    return killed


def ensure_service():
    if available():
        # Auto-heal if a stale Ollama started across a Windows NTFS junction returns 0 models
        tags = _installed_tags()
        if tags == [] and _has_local_manifests():
            stop_service()
        else:
            return False
    exe = ollama_executable()
    if not exe.exists():
        raise RuntimeError('Ollama 运行环境尚未就绪。')
    DATA.mkdir(exist_ok=True)
    # CRITICAL on Windows: resolve NTFS junctions/symlinks so Ollama's Go manifest walker finds all models!
    models_dir = (DATA / 'models').resolve()
    models_dir.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    settings = load_settings()
    env.update(
        OLLAMA_MODELS=str(models_dir),
        OLLAMA_HOST='127.0.0.1:11434',
        OLLAMA_CONTEXT_LENGTH=str(settings.get('context', 16384)),
        OLLAMA_NUM_PARALLEL='1',
        OLLAMA_MAX_LOADED_MODELS='2',
        OLLAMA_KEEP_ALIVE='5m',
        OLLAMA_NO_CLOUD='1',
        OLLAMA_FLASH_ATTENTION='0',
    )
    if sys.platform == 'win32' and not (exe.parent / 'lib' / 'ollama' / 'cuda_v13' / 'ggml-cuda.dll').exists():
        env['OLLAMA_VULKAN'] = '1'
    popen_kwargs = {'creationflags': subprocess.CREATE_NO_WINDOW} if sys.platform == 'win32' else {}
    with (DATA / 'ollama.stdout.log').open('ab') as out, (DATA / 'ollama.stderr.log').open('ab') as err:
        process = subprocess.Popen(
            [str(exe), 'serve'],
            cwd=str(exe.parent),
            env=env,
            stdout=out,
            stderr=err,
            **popen_kwargs,
        )
    (DATA / 'service.pid').write_text(str(process.pid), encoding='ascii')
    for _ in range(60):
        if available():
            return True
        if process.poll() is not None:
            raise RuntimeError('本地推理服务启动失败，请查看 data/ollama.stderr.log。')
        time.sleep(0.5)
    raise RuntimeError('本地推理服务启动超时。')


def restart_service():
    stop_service()
    return ensure_service()


def install_models_explicitly(chat_model=None):
    target_chat = chat_model or 'qwen3.5:9b-q4_K_M'
    try:
        with urllib.request.urlopen(BASE + '/api/tags', timeout=3) as response:
            installed = {m['name'] for m in json.load(response).get('models', [])}
        if {target_chat, 'qwen3-embedding:0.6b'}.issubset(installed):
            tmp = DATA / 'download-progress.tmp'
            tmp.write_text(json.dumps({'status': 'all_ready', 'chat_model': target_chat}), encoding='utf-8')
            tmp.replace(DATA / 'download-progress.json')
            return
    except Exception:
        pass
    with (DATA / 'model-download.log').open('ab') as log:
        project = ROOT.parent
        venv_py = project / '.venv' / 'Scripts' / 'python.exe'
        py_bin = venv_py if (sys.platform == 'win32' and venv_py.exists()) else Path(sys.executable)
        command = (
            [sys.executable, '--download-models', '--model', target_chat]
            if getattr(sys, 'frozen', False)
            else [str(py_bin), str(project / 'scripts' / 'run.py'), '--download-models', '--model', target_chat]
        )
        popen_kwargs = {'creationflags': subprocess.CREATE_NO_WINDOW} if sys.platform == 'win32' else {}
        subprocess.Popen(command, cwd=str(ROOT), stdout=log, stderr=log, **popen_kwargs)


if __name__ == '__main__':
    ensure_service()
    print(json.dumps(available()))
