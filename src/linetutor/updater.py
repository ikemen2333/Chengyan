"""Silent GitHub Releases update checker and SHA256-verified installer fetcher."""
import hashlib
from pathlib import Path
import re
import sys

import certifi
import requests

from .design import VERSION
from .paths import APP_DIR, DATA

REPO = 'ikemen2333/Chengyan'
LATEST_API = f'https://api.github.com/repos/{REPO}/releases/latest'
RELEASES_URL = f'https://github.com/{REPO}/releases/latest'


def parse_version(tag):
    nums = [int(x) for x in re.findall(r'\d+', str(tag or ''))]
    while len(nums) < 3:
        nums.append(0)
    return tuple(nums[:4])


def is_newer(latest_tag, current_version=VERSION):
    return parse_version(latest_tag) > parse_version(current_version)


def _select_asset(assets):
    names = {a.get('name', ''): a for a in (assets or []) if a.get('browser_download_url')}
    if sys.platform == 'darwin':
        for name, a in names.items():
            if name.endswith('.dmg'):
                return a
        return None
    if sys.platform == 'win32':
        if (APP_DIR / 'installed.flag').is_file():
            for name, a in names.items():
                if 'setup-x64.exe' in name:
                    return a
        for name, a in names.items():
            if 'windows-x64.zip' in name:
                return a
        for name, a in names.items():
            if 'setup-x64.exe' in name:
                return a
    return None


def check_for_updates(current_version=VERSION, timeout=5):
    """Return update metadata dict if a newer GitHub Release exists; fail silently offline."""
    try:
        resp = requests.get(
            LATEST_API,
            headers={'User-Agent': f'Chengyan/{current_version}', 'Accept': 'application/vnd.github+json'},
            verify=certifi.where(),
            timeout=(3, timeout),
        )
        if not resp.ok:
            return None
        data = resp.json()
        tag = (data.get('tag_name') or '').strip()
        if not tag or not is_newer(tag, current_version):
            return None
        assets = data.get('assets') or []
        asset = _select_asset(assets)
        sums = next((a for a in assets if a.get('name') == 'SHA256SUMS.txt'), None)
        return {
            'version': tag.lstrip('v'),
            'tag': tag,
            'html_url': data.get('html_url') or RELEASES_URL,
            'notes': (data.get('body') or '').strip(),
            'asset_name': asset.get('name', '') if asset else '',
            'asset_url': asset.get('browser_download_url', '') if asset else '',
            'asset_size': int(asset.get('size', 0) or 0) if asset else 0,
            'sha256_url': sums.get('browser_download_url', '') if sums else '',
        }
    except Exception:
        return None


def download_and_verify_update(info, on_progress=None):
    url = (info or {}).get('asset_url')
    name = Path((info or {}).get('asset_name') or 'update.bin').name
    if not url:
        raise RuntimeError('当前系统未找到对应安装包资源。')

    cache_dir = DATA / 'update-cache'
    cache_dir.mkdir(parents=True, exist_ok=True)
    target = cache_dir / name
    tmp = cache_dir / (name + '.part')

    expected_sha = ''
    if info.get('sha256_url'):
        sresp = requests.get(info['sha256_url'], verify=certifi.where(), timeout=(5, 20))
        sresp.raise_for_status()
        for line in sresp.text.splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[1].strip('*') == name:
                expected_sha = parts[0].strip().lower()
                break
        if not expected_sha:
            raise RuntimeError(f'校验清单中未找到 {name}。')

    with requests.get(url, stream=True, verify=certifi.where(), timeout=(8, 120)) as resp:
        resp.raise_for_status()
        total = int(resp.headers.get('Content-Length') or info.get('asset_size') or 0)
        done = 0
        hasher = hashlib.sha256()
        with tmp.open('wb') as f:
            for chunk in resp.iter_content(chunk_size=1024 * 256):
                if not chunk:
                    continue
                f.write(chunk)
                hasher.update(chunk)
                done += len(chunk)
                if on_progress:
                    on_progress(done, total)

    actual_sha = hasher.hexdigest().lower()
    if expected_sha and actual_sha != expected_sha:
        tmp.unlink(missing_ok=True)
        raise RuntimeError('更新安装包 SHA256 校验失败，已中止安装。')

    tmp.replace(target)
    return target
