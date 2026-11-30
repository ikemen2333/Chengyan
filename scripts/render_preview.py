"""Render the real UI with synthetic, temporary data for release documentation."""
import os
os.environ['QT_QPA_PLATFORM']='offscreen'
from pathlib import Path
import sys,tempfile
from unittest.mock import patch,MagicMock
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'src'))
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QFontDatabase
from linetutor.app import MainWindow

root=Path(__file__).resolve().parent.parent
app=QApplication([]); app.setStyle('Fusion')
QFontDatabase.addApplicationFont('C:/Windows/Fonts/msyh.ttc')
def preview_font(): app.setStyleSheet(app.styleSheet().replace('"Segoe UI","Microsoft YaHei UI"','"Microsoft YaHei"'))
with tempfile.TemporaryDirectory() as directory,patch('linetutor.settings.DATA',Path(directory)),patch('linetutor.chat_ui.Library',return_value=MagicMock(courses=lambda:[])):
    main=MainWindow(native=False); main.show_chat(normal=True); main.chat.resize(1120,780)
    preview_font()
    for _ in range(4): app.processEvents()
    assert main.chat.grab().save(str(root/'assets/chat-preview.png'))
    record={'question':'如何把一个复杂的想法讲清楚？','image':None,'result':None}
    main.sessions[0]['title']='把复杂想法讲清楚'
    main.records.append(record); main.turnStarted.emit(record)
    main.complete(record,{'kind':'explain','answer':'先说最重要的结论，再补上原因。\n\n可以试试这个顺序：\n\n1. **一句话说清主张**：你想让对方记住什么？\n2. **用一个例子解释**：把抽象概念放进具体情境。\n3. **留出追问的空间**：确认对方真正关心的部分。',
                         'display':'先说结论，再补原因。','stats':{},'history':[],'references':[],'warnings':[]})
    main.configure(main.settings|{'theme':'night'})
    preview_font()
    for _ in range(4): app.processEvents()
    assert main.chat.grab().save(str(root/'assets/chat-night-preview.png'))
    main.configure(main.settings|{'theme':'cloud','width':800,'bar_height':54}); main.show_compact(); main.answer.finish('B  |  把握：高')
    preview_font()
    for _ in range(4): app.processEvents()
    assert main.grab().save(str(root/'assets/compact-preview.png'))
    main.hide_current(); main.hotkeys.close(); app.removeNativeEventFilter(main.hotkeys)
print('UI previews rendered from real widgets; synthetic data only.')
