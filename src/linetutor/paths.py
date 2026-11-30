"""Writable installation paths for both source and the Windows executable."""
from pathlib import Path
import sys
import os

def storage_root(app_directory,local_directory,override=None):
    """Installed binaries keep persistent data outside the uninstallable program directory."""
    if override: return Path(override).resolve()
    app_directory=Path(app_directory).resolve()
    # Programs is outside packaged development hosts' redirected AppData cache.
    # Keep this sibling directory separate from the uninstallable Chengyan program.
    if (app_directory/'installed.flag').is_file(): return Path(local_directory).resolve()/'Programs/ChengyanData'
    return app_directory


PROJECT_ROOT = Path(__file__).resolve().parents[2]
APP_DIR = Path(sys.executable).resolve().parent if getattr(sys, 'frozen', False) else PROJECT_ROOT/'app'
_DEFAULT_LOCAL = (
    Path.home() / 'Library/Application Support'
    if sys.platform == 'darwin'
    else os.environ.get('LOCALAPPDATA', str(Path.home() / 'AppData/Local'))
)
if sys.platform == 'darwin' and not os.environ.get('LINETUTOR_HOME') and (APP_DIR / 'installed.flag').is_file():
    ROOT = (Path.home() / 'Library/Application Support/ChengyanData').resolve()
else:
    ROOT = storage_root(APP_DIR, _DEFAULT_LOCAL, os.environ.get('LINETUTOR_HOME'))
DATA = ROOT / 'data'
DATA.mkdir(parents=True, exist_ok=True)
