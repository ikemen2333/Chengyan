"""Build a self-contained macOS .app bundle and drag-to-Applications .dmg without bundling models or private data."""
import argparse
import hashlib
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tomllib

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'src'))


def _build_icns(png_path, icns_path):
    if sys.platform != 'darwin':
        return None
    iconset = ROOT / 'build/Chengyan.iconset'
    if iconset.exists():
        shutil.rmtree(iconset)
    iconset.mkdir(parents=True, exist_ok=True)
    specs = [
        (16, 'icon_16x16.png'), (32, 'icon_16x16@2x.png'),
        (32, 'icon_32x32.png'), (64, 'icon_32x32@2x.png'),
        (128, 'icon_128x128.png'), (256, 'icon_128x128@2x.png'),
        (256, 'icon_256x256.png'), (512, 'icon_256x256@2x.png'),
        (512, 'icon_512x512.png'),
    ]
    try:
        for size, fname in specs:
            subprocess.run(
                ['sips', '-z', str(size), str(size), str(png_path), '--out', str(iconset / fname)],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        subprocess.run(
            ['iconutil', '-c', 'icns', str(iconset), '-o', str(icns_path)],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return icns_path
    except Exception:
        return None
    finally:
        if iconset.exists():
            shutil.rmtree(iconset, ignore_errors=True)


def main():
    version = tomllib.loads((ROOT / 'pyproject.toml').read_text(encoding='utf-8'))['project']['version']
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, default=ROOT / f'releases/{version}')
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)

    os.environ['QT_QPA_PLATFORM'] = 'offscreen'
    from PySide6.QtWidgets import QApplication
    from linetutor.widgets import app_icon

    app = QApplication([])
    assets_dir = ROOT / 'build/assets'
    assets_dir.mkdir(parents=True, exist_ok=True)
    png_path = assets_dir / 'Chengyan.png'
    assert app_icon().pixmap(512, 512).save(str(png_path), 'PNG')
    icon_file = _build_icns(png_path, assets_dir / 'Chengyan.icns') or png_path

    import PyInstaller.__main__

    arguments = [
        str(ROOT / 'scripts/run.py'),
        '--name', 'Chengyan',
        '--onedir',
        '--windowed',
        '--noconfirm',
        '--clean',
        '--icon', str(icon_file),
        '--osx-bundle-identifier', 'app.chengyan.desktop',
        '--paths', str(ROOT / 'src'),
        '--distpath', str(ROOT / 'build/package'),
        '--workpath', str(ROOT / 'build/pyinstaller'),
        '--specpath', str(ROOT / 'build'),
        '--collect-all', 'rapidocr_onnxruntime',
        '--collect-submodules', 'pygments.lexers',
        '--collect-submodules', 'pygments.styles',
        '--collect-data', 'docx',
        '--collect-data', 'pptx',
        '--collect-data', 'certifi',
        '--log-level', 'WARN',
    ]
    for module in (
        'PyQt5', 'PyQt6', 'PySide2', 'torch', 'tensorflow', 'paddle', 'paddlex', 'paddleocr',
        'scipy', 'pandas', 'matplotlib', 'IPython', 'jupyter', 'notebook', 'transformers',
        'modelscope', 'pytest', 'tkinter', 'ddgs', 'keyring', 'primp',
    ):
        arguments += ['--exclude-module', module]
    PyInstaller.__main__.run(arguments)

    bundle = ROOT / 'build/package/Chengyan.app'
    macos_dir = bundle / 'Contents/MacOS'
    if macos_dir.is_dir():
        shutil.copy2(ROOT / 'packaging/installed.flag', macos_dir / 'installed.flag')
    print(f'macOS app built at {bundle}', flush=True)

    if sys.platform == 'darwin':
        arch = 'arm64' if platform.machine().lower() in ('arm64', 'aarch64') else 'x64'
        dmg_stage = ROOT / 'build/dmg-staging'
        if dmg_stage.exists():
            shutil.rmtree(dmg_stage)
        dmg_stage.mkdir(parents=True)
        shutil.copytree(bundle, dmg_stage / 'Chengyan.app', symlinks=True)
        (dmg_stage / 'Applications').symlink_to('/Applications')
        for doc_name in ('README.md', 'LICENSE', 'THIRD_PARTY_NOTICES.md', 'CHANGELOG.md'):
            src_doc = ROOT / doc_name
            if src_doc.is_file():
                shutil.copy2(src_doc, dmg_stage / doc_name)
        dmg_path = out / f'Chengyan-v{version}-macos-{arch}.dmg'
        subprocess.run(
            ['hdiutil', 'create', '-volname', 'Chengyan', '-srcfolder', str(dmg_stage), '-ov', '-format', 'UDZO', str(dmg_path)],
            check=True,
        )
        with dmg_path.open('rb') as stream:
            digest = hashlib.file_digest(stream, 'sha256').hexdigest()
        (out / f'{dmg_path.name}.sha256').write_text(f'{digest}  {dmg_path.name}\n', encoding='ascii')
        print(f'DMG: {dmg_path} ({dmg_path.stat().st_size / 1e6:.1f} MB)', flush=True)


if __name__ == '__main__':
    main()
