"""Resumable model installation, with a per-install process lock and atomic progress updates."""
import json
import sys
import time
import urllib.request

from .paths import DATA


def _lock_file(handle):
    handle.seek(0)
    if sys.platform == 'win32':
        import msvcrt
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)


def _unlock_file(handle):
    try:
        handle.seek(0)
        if sys.platform == 'win32':
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    except OSError:
        pass

BASE = 'http://127.0.0.1:11434'
EMBED_MODEL = 'qwen3-embedding:0.6b'
SUPPORTED_CHAT_MODELS = ('qwen3.5:9b-q4_K_M', 'qwen3.5:4b')


def state(value):
    DATA.mkdir(parents=True, exist_ok=True)
    tmp = DATA / 'download-progress.tmp'
    tmp.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')
    tmp.replace(DATA / 'download-progress.json')


def install(chat_model=None):
    target_chat = chat_model if chat_model in SUPPORTED_CHAT_MODELS else 'qwen3.5:9b-q4_K_M'
    DATA.mkdir(parents=True, exist_ok=True)
    lock = (DATA / 'download.lock').open('a+b')
    try:
        _lock_file(lock)
    except OSError:
        lock.close()
        return

    from .runtime_installer import ensure_runtime
    from .service import ensure_service

    try:
        try:
            ensure_runtime()
            ensure_service()
        except Exception as exc:
            state({'status': 'failed', 'error': str(exc)[:250]})
            raise

        for model in [target_chat, EMBED_MODEL]:
            for attempt in range(12):
                try:
                    request = urllib.request.Request(
                        BASE + '/api/pull',
                        data=json.dumps({'model': model, 'stream': True}).encode(),
                        headers={'Content-Type': 'application/json'},
                    )
                    last = 0
                    with urllib.request.urlopen(request, timeout=1800) as response:
                        for raw in response:
                            item = json.loads(raw)
                            if item.get('error'):
                                raise RuntimeError(item['error'])
                            if time.monotonic() - last > 0.6 or item.get('status') == 'success':
                                last = time.monotonic()
                                state({'model': model, 'chat_model': target_chat, **item})
                            if item.get('status') == 'success':
                                print(model + ' ready', flush=True)
                    break
                except Exception as exc:
                    state({'model': model, 'chat_model': target_chat, 'status': 'retrying', 'attempt': attempt + 1, 'error': str(exc)[:250]})
                    time.sleep(min(5 * (attempt + 1), 45))
            else:
                state({'model': model, 'chat_model': target_chat, 'status': 'failed', 'error': '下载多次失败，请检查网络后点击重试。'})
                return

        state({'status': 'all_ready', 'chat_model': target_chat})
    finally:
        _unlock_file(lock)
        lock.close()


if __name__ == '__main__':
    arg_model = None
    if '--model' in sys.argv:
        idx = sys.argv.index('--model')
        if idx + 1 < len(sys.argv):
            arg_model = sys.argv[idx + 1]
    install(arg_model)
