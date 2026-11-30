"""Build a self-contained Windows app without bundling models or private data."""
import os
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/'src'))
os.environ['QT_QPA_PLATFORM']='offscreen'
windows=Path(os.environ.get('SystemRoot','C:/Windows'))
os.environ['PATH']=os.pathsep.join([str(ROOT/'.venv/Scripts'),sys.base_prefix,
    str(Path(sys.base_prefix)/'DLLs'),str(windows/'System32'),str(windows)])
from PySide6.QtWidgets import QApplication
from linetutor.widgets import app_icon
app=QApplication([]); (ROOT/'assets').mkdir(exist_ok=True)
assert app_icon().pixmap(256,256).save(str(ROOT/'assets/Chengyan.ico'),'ICO')
import PyInstaller.__main__
arguments=[str(ROOT/'scripts/run.py'),'--name','Chengyan','--onedir','--windowed','--noconfirm','--clean',
    '--icon',str(ROOT/'assets/Chengyan.ico'),'--paths',str(ROOT/'src'),
    '--version-file',str(ROOT/'packaging/windows-version.txt'),
    '--distpath',str(ROOT/'build/package'),'--workpath',str(ROOT/'build/pyinstaller'),
    '--specpath',str(ROOT/'build'),'--collect-all','rapidocr_onnxruntime',
    '--collect-submodules','pygments.lexers','--collect-submodules','pygments.styles',
    '--collect-data','docx','--collect-data','pptx','--collect-data','certifi','--log-level','WARN']
for module in ('PyQt5','PyQt6','PySide2','torch','tensorflow','paddle','paddlex','paddleocr',
               'scipy','pandas','matplotlib','IPython','jupyter','notebook','transformers','modelscope',
               'pytest','tkinter','ddgs','keyring','primp'):
    arguments+=['--exclude-module',module]
PyInstaller.__main__.run(arguments)
print('Package built at '+str(ROOT/'build/package/Chengyan'),flush=True)
