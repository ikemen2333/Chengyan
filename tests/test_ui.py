import os
os.environ['QT_QPA_PLATFORM']='offscreen'
from pathlib import Path
import sys,tempfile,unittest,json
from unittest.mock import patch,MagicMock
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'src'))
from PySide6.QtCore import Qt,QPoint,QPointF,QEvent,QCoreApplication
from PySide6.QtGui import QWheelEvent,QFont
from PySide6.QtWidgets import QApplication,QLabel,QColorDialog
from PySide6.QtTest import QTest
from linetutor.widgets import SingleLineView,Switch
from linetutor.settings import DEFAULTS,load_settings
from linetutor.settings_ui import SettingsDialog
from linetutor.chat_ui import plain_answer
from linetutor.app import MainWindow,STYLE
app=QApplication.instance() or QApplication([]); app.setStyleSheet(STYLE)


class InterfaceTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.windows=[]
        self.patches=[patch('linetutor.settings.DATA',Path(self.temp.name)),
                      patch('linetutor.chat_ui.Library',return_value=MagicMock(courses=lambda:[]))]
        for item in self.patches: item.start()
    def tearDown(self):
        for w in self.windows:
            if isinstance(w,MainWindow):
                if w.chat: w.chat.hide(); w.chat.deleteLater()
                app.removeNativeEventFilter(w.hotkeys); w.hotkeys.close(); w.tray.hide()
            w.hide(); w.deleteLater()
        app.processEvents(); QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)
        for item in self.patches: item.stop()
        self.temp.cleanup()
    def main_window(self):
        w=MainWindow(native=False); self.windows.append(w); return w
    def test_only_selected_row_is_painted(self):
        multi=SingleLineView(); single=SingleLineView(); self.windows.extend([multi,single])
        for w in (multi,single):
            w.resize(500,70); font=QFont('Arial'); font.setPixelSize(20); w.setFont(font); w.show()
        multi.setPlainText('UNWANTED TOP\nTHE CURRENT ROW\nUNWANTED BOTTOM'); multi.row=1
        single.setPlainText('THE CURRENT ROW'); app.processEvents()
        self.assertEqual(multi.grab().toImage(),single.grab().toImage())
    def test_scroll_preserves_reading_position(self):
        view=SingleLineView(); self.windows.append(view); view.resize(300,40); view.show(); view.setPlainText('one\ntwo\nthree')
        event=QWheelEvent(QPointF(10,10),QPointF(10,10),QPoint(),QPoint(0,-120),Qt.MouseButton.NoButton,Qt.KeyboardModifier.NoModifier,Qt.ScrollPhase.ScrollUpdate,False)
        view.wheelEvent(event); self.assertEqual(view.row,1); view.add_token('\nfour'); self.assertEqual(view.row,1)
    def test_theme_presets_and_plain_preferences(self):
        d=SettingsDialog(DEFAULTS); self.windows.append(d); d.opacity.setValue(60); d.fontsize.setValue(22); d.choose_theme('sage')
        result=d.values(); self.assertEqual((result['theme'],result['opacity'],result['font_size']),('sage',.6,22))
        self.assertEqual(d.findChildren(QColorDialog),[])
        labels=' '.join(w.text() for w in d.findChildren(QLabel))
        for jargon in ('token','Ollama','OCR','API','嵌入','上下文长度'): self.assertNotIn(jargon,labels)
        self.assertFalse(d.windowFlags()&Qt.WindowType.WindowStaysOnTopHint)
    def test_legacy_pin_is_migrated_off(self):
        (Path(self.temp.name)/'settings.json').write_text(json.dumps({'settings_version':2,'always_on_top':True,'model':'keep-me'}),encoding='utf-8')
        settings=load_settings(); self.assertFalse(settings['always_on_top']); self.assertEqual(settings['model'],'keep-me')
        self.assertEqual(settings['view_mode'],'chat')
    def test_switch_and_small_preference_window_remain_readable(self):
        toggle=Switch('联系前文'); self.windows.append(toggle); toggle.show(); toggle.setFocus()
        QTest.keyClick(toggle,Qt.Key.Key_Space); self.assertTrue(toggle.isChecked())
        d=SettingsDialog(DEFAULTS); self.windows.append(d); d.resize(560,510); d.show(); app.processEvents()
        self.assertGreaterEqual(d.fontsize.height(),26); self.assertGreaterEqual(d.hover.height(),34)
    def test_mode_switch_does_not_leave_a_pinned_window_over_chat(self):
        main=self.main_window(); main.show_chat(normal=True); app.processEvents()
        self.assertFalse(main.isVisible()); self.assertTrue(main.chat.isVisible()); self.assertEqual(main.chat.mode.currentData(),'chat')
        main.show_compact(); app.processEvents(); self.assertFalse(main.chat.isVisible()); self.assertTrue(main.isVisible())
        main.set_pinned(True); main.show_chat(normal=True)
        self.assertFalse(main.isVisible()); self.assertFalse(main.chat.windowFlags()&Qt.WindowType.WindowStaysOnTopHint)
    def test_drag_text_and_resize_both_dimensions(self):
        main=self.main_window(); main.show_compact(); app.processEvents(); before=main.pos()
        image=main.grab().toImage()
        self.assertGreater(image.pixelColor(main.width()//2,main.height()//2).alpha(),0)
        QTest.mousePress(main.answer,Qt.MouseButton.LeftButton,pos=QPoint(40,15))
        QTest.mouseMove(main.answer,QPoint(100,35)); QTest.mouseRelease(main.answer,Qt.MouseButton.LeftButton,pos=QPoint(100,35))
        self.assertNotEqual(before,main.pos())
        width,height=main.width(),main.height()
        QTest.mousePress(main,Qt.MouseButton.LeftButton,pos=QPoint(width-2,height-2))
        QTest.mouseMove(main,QPoint(width+70,height+25)); QTest.mouseRelease(main,Qt.MouseButton.LeftButton,pos=QPoint(width+70,height+25))
        self.assertGreater(main.width(),width); self.assertGreater(main.height(),height)
    def test_sessions_keep_answers_and_copy_plain_text(self):
        main=self.main_window(); main.show_chat(); chat=main.chat
        record={'question':'Question','image':None,'result':None}; main.records.append(record); main.turnStarted.emit(record)
        result={'kind':'essay','answer':'**Answer**\n\nSecond paragraph.','display':'Answer','stats':{},'warnings':[],'references':[]}
        main.complete(record,result); app.processEvents(); chat.cards[-1][1].copy_text()
        self.assertEqual(QApplication.clipboard().text().splitlines(),['Answer','Second paragraph.'])
        main.new_session(); self.assertEqual(len(chat.cards),0); main.open_session(0)
        self.assertEqual(len(chat.cards),1); self.assertEqual(main.result['answer'],result['answer'])
        self.assertTrue(chat.input.isVisible())


if __name__=='__main__': unittest.main()
