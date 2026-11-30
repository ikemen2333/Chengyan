"""Build a per-user installer from the reviewed, privacy-clean portable release."""
from pathlib import Path
import argparse
import hashlib
import json
import shutil
import subprocess
import tomllib
import zipfile

ROOT = Path(__file__).resolve().parent.parent


def _default_compiler():
    candidates = [
        ROOT / '.tools/inno/compiler/ISCC.exe',
        Path.home() / 'AppData/Local/Programs/Inno Setup 6/ISCC.exe',
        Path('C:/Program Files (x86)/Inno Setup 7/ISCC.exe'),
        Path('C:/Program Files (x86)/Inno Setup 6/ISCC.exe'),
        Path('C:/Program Files/Inno Setup 6/ISCC.exe'),
    ]
    for p in candidates:
        if p.is_file():
            return p
    return candidates[0]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--compiler', type=Path, default=_default_compiler())
    args = parser.parse_args()
    version = tomllib.loads((ROOT/'pyproject.toml').read_text(encoding='utf-8'))['project']['version']
    output = args.output.resolve()
    portable = output/f'Chengyan-v{version}-windows-x64.zip'
    manifest_path = output/'release.json'
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    with portable.open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    if manifest['sha256'].get(portable.name) != digest:
        raise RuntimeError('Portable release checksum mismatch')
    staging = (ROOT/'build/installer-staging').resolve()
    if not staging.is_relative_to((ROOT/'build').resolve()):
        raise RuntimeError('Invalid staging directory')
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)
    with zipfile.ZipFile(portable) as archive:
        for name in archive.namelist():
            target = (staging/name).resolve()
            if not target.is_relative_to(staging/'Chengyan'):
                raise RuntimeError('Invalid release member')
            if name.startswith(('Chengyan/data/', 'Chengyan/runtime/')):
                raise RuntimeError('Private data in release')
        archive.extractall(staging)
    payload = staging/'Chengyan'
    shutil.copy2(ROOT/'packaging/installed.flag', payload/'installed.flag')
    values = {'VERSION': version, 'ICON': ROOT/'assets/Chengyan.ico',
              'OUTPUT': output, 'LICENSE': ROOT/'LICENSE', 'PAYLOAD': payload}
    template = (ROOT/'packaging/windows-installer.iss').read_text(encoding='utf-8')
    compiler_dir = args.compiler.resolve().parent
    cn_isl = compiler_dir / 'Languages' / 'ChineseSimplified.isl'
    if not cn_isl.is_file():
        unofficial_cn = compiler_dir / 'Languages' / 'Unofficial' / 'ChineseSimplified.isl'
        if unofficial_cn.is_file():
            template = template.replace('compiler:Languages\\ChineseSimplified.isl', str(unofficial_cn))
        else:
            template = ''.join(ln for ln in template.splitlines(keepends=True) if 'ChineseSimplified.isl' not in ln)
    for key, value in values.items():
        template = template.replace('@@'+key+'@@', str(value))
    script = ROOT/'build/windows-installer.iss'
    script.write_text(template, encoding='utf-8-sig')
    subprocess.run([str(args.compiler.resolve()), '/Qp', str(script)], check=True)
    installer = output/f'Chengyan-v{version}-setup-x64.exe'
    with installer.open('rb') as stream:
        manifest['sha256'][installer.name] = hashlib.file_digest(stream, 'sha256').hexdigest()
    manifest['installer'] = {'scope': 'current_user', 'app_id': 'Chengyan.Desktop',
                             'compiler': args.compiler.resolve().parent.name, 'signed': False}
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    (output/'SHA256SUMS.txt').write_text(''.join(f'{v}  {k}\n' for k,v in manifest['sha256'].items()), encoding='ascii')
    print(f'Installer: {installer} ({installer.stat().st_size/1e6:.1f} MB)', flush=True)


if __name__ == '__main__':
    main()
