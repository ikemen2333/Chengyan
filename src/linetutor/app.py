"""Adaptive floating mini-chat bar (primary app) and companion conversation controller."""
import atexit
import ctypes
from ctypes import wintypes
import hashlib
import subprocess
import sys
import time
from PySide6.QtCore import Qt, QPoint, QRect, QRectF, QTimer, QBuffer, QIODevice, QAbstractNativeEventFilter, Signal, QUrl
from PySide6.QtGui import QFont, QColor, QKeySequence, QShortcut, QCursor, QPainter, QPen, QDesktopServices
from PySide6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, QStackedWidget, QLabel, QToolButton,
    QPushButton, QFrame, QSystemTrayIcon, QMenu,
)
from .core import Tutor, Ollama, Library, load_settings, save_settings, image_bytes, ROOT, DATA
from .capture import RegionCaptureOverlay, grab_screen_region
from .paths import APP_DIR
from .secrets import get_cloud_api_key
from .updater import check_for_updates, download_and_verify_update
from .service import stop_service
from .sessions import SessionStore
from .ambient import sample_window_background, derive_ambient_palette, color_distance
from .widgets import SingleLineView, MiniPromptInput, GripHandle, Worker, app_icon
from .settings_ui import SettingsDialog
from .library_ui import LibraryDialog, DetailsDialog
from .chat_ui import ChatWindow, plain_answer
from .design import APP_NAME, VERSION, stylesheet, palette, icon, CaptionStyle, polish_caption
from .window_motion import WindowMotion

STYLE = stylesheet()


class Hotkeys(QAbstractNativeEventFilter):
    def __init__(self, window, enabled=True):
        super().__init__()
        self.window = window
        self.registered = []
        if not enabled or sys.platform != 'win32':
            return
        self.user32 = ctypes.windll.user32
        for identifier, key in ((1001, 0x20), (1002, 0x56), (1003, 0x41), (1004, 0x52)):
            if self.user32.RegisterHotKey(None, identifier, 0x4000 | 0x0001 | 0x0002, key):
                self.registered.append(identifier)

    def nativeEventFilter(self, event_type, message):
        if bytes(event_type) in (b'windows_generic_MSG', b'windows_dispatcher_MSG'):
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == 0x0312:
                if msg.wParam == 1001:
                    self.window.toggle_visible()
                elif msg.wParam == 1002:
                    self.window.paste_submit()
                elif msg.wParam == 1003:
                    self.window.capture_region_submit()
                elif msg.wParam == 1004:
                    self.window.recapture_last_region_submit()
                return True, 0
        return False, 0

    def close(self):
        for identifier in self.registered:
            self.user32.UnregisterHotKey(None, identifier)
        self.registered = []


class MainWindow(QWidget):
    """Unobtrusive, background-adaptive mini-chat floating bar + app controller."""
    turnStarted = Signal(object)
    answerToken = Signal(str)
    thinkToken = Signal(str)
    traceAdded = Signal(object)
    turnReady = Signal(object)
    phaseChanged = Signal(str)
    busyChanged = Signal(bool)

    def __init__(self, native=True):
        base_flags = (
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.NoDropShadowWindowHint
            | (Qt.WindowType.Tool if sys.platform == 'win32' else Qt.WindowType.Window)
        )
        super().__init__(None, base_flags)
        self.setWindowTitle(APP_NAME + ' · 迷你浮条')
        self.setWindowIcon(app_icon())
        self.setObjectName('bar')
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        self.native = native
        self.settings = load_settings()
        self.store = SessionStore() if self.settings.get('save_sessions', True) else None
        self.sessions = []
        self.session_index = 0
        self.records = []
        self.result = {}
        self.history = []
        self._init_sessions()

        self.caption_style = CaptionStyle(self, lambda: self.settings['theme'])
        QApplication.instance().installEventFilter(self.caption_style)

        self.worker = None
        self.chat = None
        self.busy = False
        self.quitting = False
        self._cleaned_up = False
        self._ipc_server = None
        self.active_workers = []
        self._restoring = True
        self._pending_update = None
        self.started_at = 0
        self.phase = ''
        self.has_tokens = False
        self.mini_attached = None
        self.ambient = None
        self._last_sampled_rgb = None
        self._hovered = False
        self._editing = False
        self._turn_seq = 0
        self._last_bar_qss = ''
        self._last_compact_status = ''
        self._last_capture = None
        self._capture_overlay = None
        self._copy_reset_timer = QTimer(self)
        self._copy_reset_timer.setSingleShot(True)
        self._copy_reset_timer.timeout.connect(self._restore_copy_icon)

        # ---- Ultra-Slim Translucent Single-Strip Mini-Chat Layout ----
        self.bar_row = QHBoxLayout(self)
        self.bar_row.setContentsMargins(10, 4, 8, 4)
        self.bar_row.setSpacing(5)

        self.handle = GripHandle(self)
        self.bar_row.addWidget(self.handle, 0, Qt.AlignmentFlag.AlignVCenter)

        # Single-strip stage: switches seamlessly between quiet answer & inline 1-line input
        self.stage = QStackedWidget(self)
        self.stage.setStyleSheet('background:transparent;border:0;')

        self.answer = SingleLineView(self, visible_lines=self.settings.get('compact_lines', 1))
        self.answer.setAccessibleName('当前回答')
        self.answer.activated.connect(lambda: self.show_chat(normal=True))
        self.answer.zoomRequested.connect(self.zoom)
        self.answer.positionChanged.connect(self.update_position)
        self.stage.addWidget(self.answer)

        self.input_strip = QWidget()
        self.input_strip.setStyleSheet('background:transparent;border:0;')
        in_row = QHBoxLayout(self.input_strip)
        in_row.setContentsMargins(0, 0, 0, 0)
        in_row.setSpacing(4)

        self.mini_attach = QPushButton('图 ×')
        self.mini_attach.setObjectName('miniBadge')
        self.mini_attach.hide()
        self.mini_attach.clicked.connect(self.clear_mini_image)
        in_row.addWidget(self.mini_attach)

        self.mini_input = MiniPromptInput(self)
        self.mini_input.setObjectName('miniInput')
        self.mini_input.setPlaceholderText('输入问题，Enter 发送 · Esc 返回')
        self.mini_input.submitted.connect(self.submit_mini)
        self.mini_input.imagePasted.connect(self.attach_mini_image)
        self.mini_input.escapePressed.connect(self._on_mini_escape)
        in_row.addWidget(self.mini_input, 1)

        self.mini_send = QToolButton()
        self.mini_send.setObjectName('miniBtn')
        self.mini_send.setFixedSize(26, 26)
        self.mini_send.clicked.connect(self._mini_action_clicked)
        in_row.addWidget(self.mini_send)
        self.stage.addWidget(self.input_strip)
        self.stage.setCurrentIndex(0)

        self.bar_row.addWidget(self.stage, 1)

        self.ref_badge = QToolButton()
        self.ref_badge.setObjectName('miniBadgeBtn')
        self.ref_badge.hide()
        self.ref_badge.clicked.connect(self.show_references)
        self.bar_row.addWidget(self.ref_badge, 0, Qt.AlignmentFlag.AlignVCenter)

        self.counter = QLabel('')
        self.counter.setObjectName('miniMuted')
        self.bar_row.addWidget(self.counter, 0, Qt.AlignmentFlag.AlignVCenter)

        self.controls = QWidget()
        self.controls.setStyleSheet('background:transparent;border:0;')
        buttons = QHBoxLayout(self.controls)
        buttons.setContentsMargins(2, 0, 0, 0)
        buttons.setSpacing(2)

        self.lines_button = QToolButton()
        self.lines_button.setObjectName('miniBtn')
        self.lines_button.setFixedSize(26, 26)
        self.lines_button.setAccessibleName('切换单双行')
        self.lines_button.clicked.connect(self.toggle_compact_lines)
        buttons.addWidget(self.lines_button)

        self.copy_button = QToolButton()
        self.copy_button.setObjectName('miniBtn')
        self.copy_button.setFixedSize(26, 26)
        self.copy_button.setAccessibleName('复制回答')
        self.copy_button.clicked.connect(self.copy_answer)
        self.copy_button.setEnabled(False)
        buttons.addWidget(self.copy_button)

        self.stop_mini_btn = QToolButton()
        self.stop_mini_btn.setObjectName('miniBtn')
        self.stop_mini_btn.setFixedSize(26, 26)
        self.stop_mini_btn.setAccessibleName('停止生成')
        self.stop_mini_btn.clicked.connect(self.stop)
        self.stop_mini_btn.hide()
        buttons.addWidget(self.stop_mini_btn)

        self.chat_button = QToolButton()
        self.chat_button.setObjectName('miniBtn')
        self.chat_button.setFixedSize(26, 26)
        self.chat_button.setAccessibleName('展开对话窗')
        self.chat_button.clicked.connect(lambda: self.show_chat(normal=True))
        buttons.addWidget(self.chat_button)

        self.more_button = QToolButton()
        self.more_button.setObjectName('miniBtn')
        self.more_button.setFixedSize(26, 26)
        self.more_button.setAccessibleName('更多')
        self.more_button.clicked.connect(self.show_more)
        buttons.addWidget(self.more_button)

        self.bar_row.addWidget(self.controls, 0, Qt.AlignmentFlag.AlignVCenter)

        self.motion = WindowMotion(self, [self.handle, self.answer, self.counter])
        self.motion.finished.connect(self._on_motion_finished)
        self.motion.clicked.connect(self._on_bar_clicked)

        self._geometry_timer = QTimer(self)
        self._geometry_timer.setSingleShot(True)
        self._geometry_timer.timeout.connect(self.save_geometry)

        self._ambient_debounce = QTimer(self)
        self._ambient_debounce.setSingleShot(True)
        self._ambient_debounce.timeout.connect(self.refresh_ambient_color)

        self._ambient_poll = QTimer(self)
        self._ambient_poll.setInterval(6000)
        self._ambient_poll.timeout.connect(self._poll_ambient)

        self._enter_timer = QTimer(self)
        self._enter_timer.setSingleShot(True)
        self._enter_timer.timeout.connect(self._confirm_hover)

        self._hover_timer = QTimer(self)
        self._hover_timer.setSingleShot(True)
        self._hover_timer.timeout.connect(self.hide_controls)

        self.pulse = QTimer(self)
        self.pulse.timeout.connect(self.update_status)

        self.tray = QSystemTrayIcon(app_icon(), self)
        self.tray.setToolTip(APP_NAME)
        menu = QMenu()
        menu.addAction('迷你浮条', self.show_compact)
        menu.addAction('完整对话窗', lambda: self.show_chat(normal=True))
        menu.addAction('框选截图提问 (Ctrl+Alt+A)', self.capture_region_submit)
        menu.addAction('重截上次区域 (Ctrl+Alt+R)', self.recapture_last_region_submit)
        menu.addAction('粘贴并提问', self.paste_submit)
        menu.addSeparator()
        menu.addAction('知识库资料', self.show_library)
        menu.addAction('外观与偏好', self.show_settings)
        menu.addAction('退出并释放内存', self.quit_app)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(
            lambda reason: self.toggle_visible()
            if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick)
            else None
        )
        if native:
            self.tray.show()

        self.hotkeys = Hotkeys(self, native)
        QApplication.instance().installNativeEventFilter(self.hotkeys)
        self.shortcuts = []
        for key, callback in [
            ('Escape', self.hide_current),
            ('Ctrl+Shift+C', self.copy_answer),
            ('Ctrl+N', self.new_session),
            ('Ctrl+Alt+A', self.capture_region_submit),
            ('Ctrl+Alt+R', self.recapture_last_region_submit),
        ]:
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.activated.connect(callback)
            self.shortcuts.append(shortcut)

        self.configure(self.settings, persist=False)
        self.answer.is_whisper = True
        self.answer.setPlainText('· 澄言')
        self._restoring = False
        self.setAcceptDrops(True)
        if native and self.settings['prewarm']:
            QTimer.singleShot(400, self.prewarm)
        if native and self.settings.get('auto_check_updates', True):
            QTimer.singleShot(4500, self._check_updates_silently)

    # ---- Session persistence helpers ----
    def _init_sessions(self):
        if self.store is not None:
            saved = self.store.list_sessions(limit=40)
            if saved:
                self.sessions = saved
                loaded = self.store.load_session(saved[0]['id'])
                if loaded:
                    self.sessions[0] = loaded
                    self.session_index = 0
                    self.records = loaded['records']
                    self.history = loaded['history']
                    self.result = self.records[-1].get('result') or {} if self.records else {}
                    return
            first = self.store.create_session('新对话', self.settings.get('answer_mode', 'chat'), self.settings.get('course', '全部课程'))
            self.sessions = [first]
            self.session_index = 0
            self.records = first['records']
            self.history = first['history']
        else:
            self.sessions = [{'id': 'mem-0', 'title': '新对话', 'records': [], 'history': []}]
            self.session_index = 0
            self.records = self.sessions[0]['records']
            self.history = self.sessions[0]['history']

    def _save_current_session(self):
        if not self.settings.get('save_sessions', True):
            return
        if self.store is None:
            self.store = SessionStore()
        session = self.sessions[self.session_index]
        session['records'] = self.records
        session['history'] = self.history
        session['course'] = self.settings.get('course', '全部课程')
        if not session.get('id') or str(session.get('id')).startswith('mem-'):
            created = self.store.create_session(session.get('title', '新对话'), self.settings.get('answer_mode', 'chat'), session['course'])
            session['id'] = created['id']
        self.store.save_session_turns(session)

    # ---- Colors & Ambient Background Matching ----
    def _bar_colors(self):
        if self.settings.get('adaptive_bg', True) and self.ambient is not None:
            return self.ambient
        t = palette(self.settings['theme'])
        return {
            'surface': t['surface'],
            'hover_surface': t['surface'],
            'menu_bg': t['surface'],
            'input_bg': t['soft'],
            'soft': t['soft'],
            'line': t['line'],
            'text': t['text'],
            'muted': t['muted'],
            'accent': t['accent'],
        }

    def _apply_bar_visuals(self):
        c = self._bar_colors()
        qss = (
            f"QWidget#bar {{background:transparent;border:0;}}"
            f"QLineEdit#miniInput {{background:transparent;color:{c['text']};border:0;padding:1px 2px;font-size:{self.settings['font_size']}px;selection-background-color:{c['soft']};}}"
            f"QLabel {{color:{c['muted']};background:transparent;}}"
            f"QLabel#miniMuted {{color:{c['muted']};font-size:11px;background:transparent;padding:0 2px;}}"
            f"QToolButton#miniBtn {{border:0;padding:0;border-radius:7px;background:transparent;color:{c['muted']};}}"
            f"QToolButton#miniBtn:hover {{background:{c['soft']};color:{c['text']};}}"
            f"QToolButton#miniBadgeBtn,QPushButton#miniBadge {{border:0;border-radius:6px;padding:2px 6px;background:{c['soft']};color:{c['muted']};font-size:11px;}}"
            f"QToolButton#miniBadgeBtn:hover {{color:{c['text']};}}"
        )
        if qss != getattr(self, '_last_bar_qss', ''):
            self._last_bar_qss = qss
            self.setStyleSheet(qss)
        font = QFont('Microsoft YaHei UI')
        font.setPixelSize(self.settings['font_size'])
        self.answer.setFont(font)
        self.answer.foreground = QColor(c['text'])
        self.answer.update()
        self.handle.dot_color = QColor(c['muted'])
        self.handle.update()
        self.lines_button.setIcon(icon('lines2' if self.settings.get('compact_lines', 1) >= 2 else 'lines1', c['muted']))
        self.copy_button.setIcon(icon('copy', c['muted']))
        if hasattr(self, 'stop_mini_btn'):
            self.stop_mini_btn.setIcon(icon('stop', c['muted']))
        self.chat_button.setIcon(icon('chat', c['muted']))
        self.more_button.setIcon(icon('more', c['muted']))
        self.mini_send.setIcon(icon('stop' if self.busy else 'send', c['muted']))
        self.update()

    def _sync_chrome_visibility(self):
        show_chrome = (not self.settings['hover_controls']) or self._hovered or self._editing
        self.handle.setVisible(show_chrome)
        self.controls.setVisible(show_chrome and not self._editing)
        self.counter.setVisible(show_chrome and not self._editing)
        if hasattr(self, 'stop_mini_btn'):
            self.stop_mini_btn.setVisible(show_chrome and self.busy and not self._editing)
            self.copy_button.setVisible(not self.busy)
        has_refs = bool(self.result.get('references'))
        self.ref_badge.setVisible(show_chrome and not self._editing and has_refs)
        self.update()

    def open_mini_input(self):
        self._editing = True
        self.stage.setCurrentIndex(1)
        self.mini_input.setFocus()
        self.mini_input.selectAll()
        self._sync_chrome_visibility()

    def close_mini_input(self):
        self._editing = False
        self.stage.setCurrentIndex(0)
        self._sync_chrome_visibility()

    def toggle_mini_input(self):
        if self._editing:
            self.close_mini_input()
        else:
            self.open_mini_input()

    def _on_bar_clicked(self, widget):
        if widget is self.answer and not self.busy:
            self.open_mini_input()

    def _on_mini_escape(self):
        if self._editing:
            self.close_mini_input()
        else:
            self.hide_current()

    def _min_bar_height(self):
        line_h = max(20, self.answer.fontMetrics().height() + 5)
        return 10 + line_h

    def _sync_vertical_layout(self):
        """Dynamically adapt visible line count and control alignment when user resizes height."""
        if not hasattr(self, 'answer') or not hasattr(self, 'bar_row'):
            return
        line_h = max(20, self.answer.fontMetrics().height() + 5)
        inner_h = max(line_h, self.height() - 12)
        fit = max(1, min(12, int(inner_h // line_h)))
        self.answer.set_visible_lines(fit)
        align = Qt.AlignmentFlag.AlignTop if fit >= 2 else Qt.AlignmentFlag.AlignVCenter
        for w in (self.handle, self.ref_badge, self.counter, self.controls):
            self.bar_row.setAlignment(w, align)
        c = self._bar_colors()
        self.lines_button.setIcon(icon('lines2' if fit >= 2 else 'lines1', c['muted']))

    def refresh_ambient_color(self, force=False):
        if not self.settings.get('adaptive_bg', True):
            if self.ambient is not None:
                self.ambient = None
                self._apply_bar_visuals()
            return
        if not self.native or not self.isVisible():
            return
        rgb = sample_window_background(self)
        if rgb is None:
            return
        if not force and self._last_sampled_rgb is not None and color_distance(rgb, self._last_sampled_rgb) < 36:
            return
        self._last_sampled_rgb = rgb
        self.ambient = derive_ambient_palette(rgb)
        self._apply_bar_visuals()

    def _poll_ambient(self):
        if (
            self.isVisible()
            and self.settings.get('adaptive_bg', True)
            and self.motion.operation is None
            and not self.busy
            and not self._hovered
        ):
            self.refresh_ambient_color(force=False)

    def _on_motion_finished(self):
        self.save_geometry()
        if self.settings.get('adaptive_bg', True):
            self._ambient_debounce.start(100)

    def persist(self):
        save_settings(self.settings)

    def configure(self, settings, persist=True):
        self._restoring = True
        was_visible = self.isVisible()
        self.settings = settings.copy()
        QApplication.instance().setProperty('uiTheme', self.settings['theme'])
        QApplication.instance().setStyleSheet(stylesheet(self.settings['theme']))
        for window in QApplication.topLevelWidgets():
            if window is not self and window.isWindow():
                polish_caption(window, self.settings['theme'])
        pin = bool(self.settings['always_on_top'])
        if bool(self.windowFlags() & Qt.WindowType.WindowStaysOnTopHint) != pin:
            self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, pin)
        self.setWindowOpacity(self.settings['opacity'])
        self.answer.set_visible_lines(self.settings.get('compact_lines', 1))
        if not self.settings.get('adaptive_bg', True):
            self.ambient = None
            self._last_sampled_rgb = None
        self._last_bar_qss = ''
        self._apply_bar_visuals()

        min_h = self._min_bar_height()
        self.setMinimumSize(260, min_h)
        self.setMaximumSize(3000, 260)
        self.resize(self.settings['width'], max(min_h, self.settings['bar_height']))

        x, y = self.settings['x'], self.settings['y']
        screen = QApplication.screenAt(QPoint(int(x or 0) + 30, int(y or 0) + 20)) or QApplication.primaryScreen()
        available = screen.availableGeometry()
        if x is None or y is None:
            x = available.x() + (available.width() - self.width()) // 2
            y = available.bottom() - self.height() - 28
        self.move(
            max(available.left(), min(int(x), available.right() - min(self.width(), available.width()) + 1)),
            max(available.top(), min(int(y), available.bottom() - self.height() + 1)),
        )
        self._sync_chrome_visibility()
        if self.chat:
            self.chat.sync_settings()
        self._restoring = False
        if persist:
            self.persist()
        if was_visible:
            self.show()
            if self.settings.get('adaptive_bg', True):
                self._ambient_debounce.start(100)

    def save_geometry(self):
        if self._restoring or not self.isVisible():
            return
        self.settings.update(x=self.x(), y=self.y(), width=self.width(), bar_height=self.height())
        self.persist()

    def paintEvent(self, event):
        c = self._bar_colors()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        active = self._hovered or self._editing or (self.motion.operation is not None)
        is_dark = c.get('is_dark', self.settings['theme'] == 'night')

        # True glass transparency: virtually invisible at rest (alpha=6 keeps hit-testing
        # intact without painting a visible slab), zero border on scroll/hover/read.
        fill = QColor(c['surface'])
        if not self.settings.get('adaptive_bg', True):
            fill.setAlpha(235 if active else 210)
        elif self._editing:
            fill.setAlpha(195 if is_dark else 215)
        elif self._hovered:
            fill.setAlpha(34 if is_dark else 42)
        elif not self.answer.is_whisper:
            fill.setAlpha(22 if is_dark else 26)
        else:
            fill.setAlpha(6)

        if self._editing or (self.motion.operation is not None) or (not self.settings.get('adaptive_bg', True)):
            pen_color = QColor(c['line'])
            pen_color.setAlpha(72 if is_dark else 96)
            painter.setPen(QPen(pen_color, 1))
        else:
            painter.setPen(Qt.PenStyle.NoPen)

        painter.setBrush(fill)
        painter.drawRoundedRect(QRectF(0.5, 0.5, self.width() - 1, self.height() - 1), 14, 14)

    def moveEvent(self, event):
        super().moveEvent(event)
        if hasattr(self, '_geometry_timer') and not self._restoring:
            self._geometry_timer.start(300)
        if hasattr(self, '_ambient_debounce') and not self._restoring and self.settings.get('adaptive_bg', True):
            self._ambient_debounce.start(220)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._sync_vertical_layout()
        if hasattr(self, '_geometry_timer') and not self._restoring:
            self._geometry_timer.start(300)

    def enterEvent(self, event):
        self._hover_timer.stop()
        if self.settings['hover_controls']:
            if not self._hovered:
                self._enter_timer.start(220)
        else:
            self._hovered = True
            self._sync_chrome_visibility()
        super().enterEvent(event)

    def _confirm_hover(self):
        if self.isVisible() and self.rect().contains(self.mapFromGlobal(QCursor.pos())):
            self._hovered = True
            self._sync_chrome_visibility()

    def leaveEvent(self, event):
        self._enter_timer.stop()
        if self.settings['hover_controls']:
            self._hover_timer.start(380)
        super().leaveEvent(event)

    def hide_controls(self):
        if QApplication.mouseButtons() != Qt.MouseButton.NoButton:
            self._hover_timer.start(400)
            return
        if not self.rect().contains(self.mapFromGlobal(QCursor.pos())):
            self._hovered = False
            if self._editing and not self.mini_input.text().strip() and self.mini_attached is None:
                self._editing = False
                self.stage.setCurrentIndex(0)
            self._sync_chrome_visibility()

    def update_position(self, index, total):
        if hasattr(self, 'counter'):
            self.counter.setText(f'{index}/{total}' if total > self.answer.visible_lines else '')

    def toggle_compact_lines(self):
        line_h = max(20, self.answer.fontMetrics().height() + 5)
        new_lines = 1 if self.answer.visible_lines >= 2 else 2
        self.settings['compact_lines'] = new_lines
        self.settings['bar_height'] = 14 + line_h * new_lines + (6 if new_lines == 2 else 0)
        self.configure(self.settings)
        self._sync_vertical_layout()

    def zoom(self, delta):
        self.settings['font_size'] = max(12, min(28, self.settings['font_size'] + delta))
        self.configure(self.settings)

    def current_view(self):
        return self.chat if self.settings['view_mode'] == 'chat' and self.chat is not None else self

    def hide_current(self):
        self._ambient_poll.stop()
        self.hide()
        if self.chat:
            self.chat.hide()

    def reveal(self, view):
        if view.isMinimized():
            view.showNormal()
        else:
            view.show()
        view.raise_()
        view.activateWindow()

    def toggle_visible(self):
        view = self.current_view()
        if view.isVisible() and not view.isMinimized():
            self.hide_current()
        elif self.settings['view_mode'] == 'chat':
            self.show_chat()
        else:
            self.show_compact(focus_input=True)

    def show_initial(self):
        if self.settings['view_mode'] == 'compact':
            self.show_compact()
        else:
            self.show_chat()

    def show_chat(self, normal=False):
        if self.chat is None:
            self.chat = ChatWindow(self)
            if self._pending_update:
                self.chat.show_update_banner(self._pending_update)
        self._ambient_poll.stop()
        self.hide()
        self.settings['view_mode'] = 'chat'
        if normal:
            self.settings['interaction'] = 'chat'
        if normal:
            self.chat.set_normal()
        self.persist()
        self.reveal(self.chat)
        self.chat.input.setFocus()

    def show_compact(self, focus_input=False):
        if self.chat:
            self.chat.hide()
        self.settings['view_mode'] = 'compact'
        self.persist()
        self.reveal(self)
        if focus_input:
            self.open_mini_input()
        else:
            self.close_mini_input()
        if self.native and self.settings.get('adaptive_bg', True):
            self._ambient_debounce.start(100)
            self._ambient_poll.start()

    def show_settings(self):
        owner = self.chat if self.chat and self.chat.isVisible() else self
        dialog = SettingsDialog(self.settings, owner)
        dialog.applied.connect(self.configure)
        dialog.updateRequested.connect(self.handle_update_action)
        dialog.exec()

    def show_library(self):
        if self.busy:
            self.notice('请等这次回答结束后再整理资料。')
            return
        owner = self.chat if self.chat and self.chat.isVisible() else self
        LibraryDialog(self.settings, owner).exec()
        if self.chat:
            self.chat.refresh_courses()

    def show_references(self):
        if self.result and self.result.get('references'):
            owner = self.chat if self.chat and self.chat.isVisible() else self
            DetailsDialog(self.result, owner).exec()

    def show_more(self):
        self.make_menu().exec(self.more_button.mapToGlobal(QPoint(0, self.more_button.height() + 4)))

    def make_menu(self):
        c = self._bar_colors()
        is_dark = c.get('is_dark', self.settings['theme'] == 'night')
        bg = QColor(c['menu_bg'])
        bg_rgba = f'rgba({bg.red()},{bg.green()},{bg.blue()},{238 if is_dark else 245})'
        sel = QColor(c['soft'])
        sel_rgba = f'rgba({sel.red()},{sel.green()},{sel.blue()},{190 if is_dark else 220})'
        brd = QColor(c['line'])
        brd_rgba = f'rgba({brd.red()},{brd.green()},{brd.blue()},{120 if is_dark else 160})'

        menu = QMenu(self)
        menu.setWindowFlags(menu.windowFlags() | Qt.WindowType.FramelessWindowHint | Qt.WindowType.NoDropShadowWindowHint)
        menu.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        menu.setStyleSheet(
            f"QMenu {{background:{bg_rgba};color:{c['text']};border:1px solid {brd_rgba};"
            f"border-radius:12px;padding:6px;font-size:13px;}}"
            f"QMenu::item {{padding:6px 18px 6px 14px;border-radius:7px;margin:1px 0;}}"
            f"QMenu::item:selected {{background:{sel_rgba};color:{c['text']};}}"
            f"QMenu::indicator {{width:10px;height:10px;margin-left:4px;border-radius:5px;border:1px solid {brd_rgba};background:transparent;}}"
            f"QMenu::indicator:checked {{background:{c['accent']};border-color:{c['accent']};}}"
            f"QMenu::separator {{height:1px;background:{brd_rgba};margin:5px 10px;}}"
        )
        menu.addAction('展开大窗', lambda: self.show_chat(normal=True))
        menu.addAction('框选截图提问 (Ctrl+Alt+A)', self.capture_region_submit)
        menu.addAction('重截上次区域 (Ctrl+Alt+R)', self.recapture_last_region_submit)
        menu.addAction('复制回答', self.copy_answer)
        cloud_ok = bool(
            self.settings.get('cloud_enabled')
            and get_cloud_api_key(self.settings.get('cloud_provider', 'deepseek'))
            and self.records
        )
        if cloud_ok:
            menu.addAction('用云端重算当前题', lambda: self.regenerate_last(force_route='cloud'))
        menu.addSeparator()

        adaptive = menu.addAction('自动融合背景')
        adaptive.setCheckable(True)
        adaptive.setChecked(bool(self.settings.get('adaptive_bg', True)))
        adaptive.triggered.connect(self.set_adaptive_bg)

        pin = menu.addAction('置顶悬浮')
        pin.setCheckable(True)
        pin.setChecked(self.settings['always_on_top'])
        pin.triggered.connect(self.set_pinned)

        lang_menu = menu.addMenu('回答语言')
        lang_menu.setStyleSheet(menu.styleSheet())
        cur_lang = self.settings.get('answer_language', 'auto')
        for label, code in [('跟随提问', 'auto'), ('纯英文 (English)', 'en'), ('简体中文', 'zh')]:
            act = lang_menu.addAction(label)
            act.setCheckable(True)
            act.setChecked(cur_lang == code)
            act.triggered.connect(lambda _=False, c=code: self.set_answer_language(c))

        web = menu.addAction('联网补查')
        web.setCheckable(True)
        web.setChecked(bool(self.settings.get('web_search', True)))
        web.triggered.connect(self.set_web_search)

        menu.addSeparator()
        menu.addAction('知识库资料', self.show_library)
        menu.addAction('外观与偏好', self.show_settings)
        menu.addAction('新对话', self.new_session)
        menu.addSeparator()
        menu.addAction('收起', self.hide_current)
        menu.addAction('退出并释放内存', self.quit_app)
        return menu

    def set_pinned(self, checked):
        self.settings['always_on_top'] = bool(checked)
        self.configure(self.settings)

    def set_adaptive_bg(self, checked):
        self.settings['adaptive_bg'] = bool(checked)
        self.configure(self.settings)
        if checked:
            self.refresh_ambient_color(force=True)

    def set_think_mode(self, checked):
        self.settings['think_mode'] = bool(checked)
        self.persist()
        if self.chat:
            self.chat.sync_settings()

    def set_answer_language(self, lang):
        self.settings['answer_language'] = lang if lang in ('auto', 'en', 'zh') else 'auto'
        self.persist()
        if self.chat:
            self.chat.sync_settings()

    def set_agentic_rag(self, checked):
        self.settings['agentic_rag'] = bool(checked)
        self.persist()
        if self.chat:
            self.chat.sync_settings()

    def set_web_search(self, checked):
        self.settings['web_search'] = bool(checked)
        self.persist()
        if self.chat:
            self.chat.sync_settings()

    # ---- Mini-input submission & image helpers ----
    def _mini_action_clicked(self):
        if self.busy:
            self.stop()
        else:
            self.submit_mini()

    def submit_mini(self):
        if self.busy:
            return
        q = self.mini_input.text().strip()
        if not q and not self.mini_attached:
            self.close_mini_input()
            return
        self.mini_input.remember(q)
        img = self.mini_attached
        if self.run_question(q, img, mode='chat', previous=True, compact=True):
            self.mini_input.clear()
            self.clear_mini_image()
            self.close_mini_input()

    def attach_mini_image(self, image):
        try:
            self.mini_attached = self.encode_qimage(image)
            self.mini_attach.show()
            self.open_mini_input()
            self.mini_input.setPlaceholderText('已贴图：输入问题按 Enter，或直接 Enter 提问')
        except Exception:
            self.notice('这张图片暂时无法打开。')

    def clear_mini_image(self):
        self.mini_attached = None
        self.mini_attach.hide()
        self.mini_input.setPlaceholderText('输入问题按 Enter 发送 · Ctrl+V 贴图 · Esc 返回')

    @staticmethod
    def encode_qimage(image):
        if hasattr(image, 'toImage'):
            image = image.toImage()
        if image.isNull():
            raise ValueError('图片为空。')
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        image.save(buffer, 'PNG')
        return image_bytes(bytes(buffer.data()), load_settings()['image_edge'])

    def clipboard_image(self):
        clipboard = QApplication.clipboard()
        if clipboard.mimeData().hasImage():
            return self.encode_qimage(clipboard.image())
        return None

    def _submit_captured_image(self, image):
        png = self.encode_qimage(image)
        if not self.current_view().isVisible() or self.current_view().isMinimized():
            self.show_initial()
        is_compact = self.settings['view_mode'] == 'compact'
        self.run_question('', png, compact=is_compact)

    def capture_region_submit(self):
        if self.busy:
            self.notice('正在回答，可点“停止”中断。')
            return
        screen = QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()
        if screen is None:
            self.notice('未检测到可用屏幕。')
            return
        pixmap = screen.grabWindow(0)
        if pixmap.isNull():
            self.notice('暂时无法读取屏幕画面。')
            return
        overlay = RegionCaptureOverlay(screen, pixmap)
        self._capture_overlay = overlay

        def on_captured(img, rect):
            self._capture_overlay = None
            self._last_capture = (overlay.screen_name, QRect(rect))
            try:
                self._submit_captured_image(img)
            except Exception:
                self.notice('这张图片暂时无法打开。')

        def on_cancelled():
            self._capture_overlay = None

        overlay.captured.connect(on_captured)
        overlay.cancelled.connect(on_cancelled)
        overlay.show()
        overlay.raise_()
        overlay.activateWindow()

    def recapture_last_region_submit(self):
        if self.busy:
            self.notice('正在回答，可点“停止”中断。')
            return
        if not self._last_capture:
            self.capture_region_submit()
            return
        screen_name, rect = self._last_capture
        screens = QApplication.screens()
        screen = next((s for s in screens if s.name() == screen_name), None) or QApplication.primaryScreen()
        if screen is None:
            self.notice('未检测到可用屏幕。')
            return
        img = grab_screen_region(screen, rect)
        if img is None:
            self.capture_region_submit()
            return
        try:
            self._submit_captured_image(img)
        except Exception:
            self.notice('暂时没能截取上次区域。')

    def paste_submit(self):
        if self.busy:
            self.notice('正在回答，可点“停止”中断。')
            return
        try:
            image = self.clipboard_image()
            text = '' if image else QApplication.clipboard().text().strip()
            if not image and not text:
                self.notice('先复制一张图片或一段文字。')
                return
            if not self.current_view().isVisible() or self.current_view().isMinimized():
                self.show_initial()
            is_compact = self.settings['view_mode'] == 'compact'
            self.run_question(text, image, compact=is_compact)
        except Exception:
            self.notice('暂时没能读取剪贴板，请重新复制后再试。')

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        from pathlib import Path
        paths = [Path(u.toLocalFile()) for u in event.mimeData().urls()]
        if paths and paths[0].suffix.lower() in ('.png', '.jpg', '.jpeg'):
            try:
                self.run_question('', image_bytes(paths[0].read_bytes(), self.settings['image_edge']), compact=True)
                event.acceptProposedAction()
            except Exception:
                self.notice('这张图片暂时无法打开。')

    # ---- Core Q&A execution ----
    @staticmethod
    def _compact_status_text(phase):
        txt = str(phase or '')
        if '云端' in txt:
            return '· 云端推演'
        if any(k in txt for k in ('资料', '搜索', '图片', '识别')):
            return '· 检索资料'
        return '· 思考中'

    def _set_compact_phase_display(self, phase):
        if self.settings.get('view_mode') != 'compact' or not self.busy:
            return
        txt = self._compact_status_text(phase)
        if txt != self._last_compact_status:
            self._last_compact_status = txt
            self.answer.is_whisper = True
            self.answer.setPlainText(txt)

    def run_question(self, question, image=None, mode=None, previous=None, compact=None, force_route=None):
        if self.busy:
            return False
        if compact is None:
            compact = self.settings['view_mode'] == 'compact'
        if mode is None:
            mode = (
                self.chat.mode.currentData()
                if self.settings['view_mode'] == 'chat' and self.chat
                else 'chat'
            )
        self._turn_seq += 1
        turn_id = self._turn_seq
        self.busy = True
        self.busyChanged.emit(True)
        self._apply_bar_visuals()
        self.mini_send.setToolTip('停止生成')
        self.has_tokens = False
        self.started_at = time.perf_counter()
        self.result = {}
        self.ref_badge.hide()
        self.phase = '正在准备…'
        self._last_compact_status = ''
        if self.settings.get('view_mode') == 'compact':
            self.answer.is_whisper = True
            self._set_compact_phase_display(self.phase)
        else:
            self.answer.clear()
        self.answer.follow = True
        self.copy_button.setEnabled(False)

        record = {'question': question, 'image': image, 'result': None, 'partial': '', 'thinking': '', 'traces': []}
        self.records.append(record)
        if len(self.records) == 1:
            self.sessions[self.session_index]['title'] = (question.strip() or '图片对话')[:45]
        self.turnStarted.emit(record)

        settings = self.settings.copy()
        if previous is None:
            if compact and image and not (question or '').strip():
                use_prev = False
            else:
                use_prev = mode in ('chat', 'explain', 'essay')
        else:
            use_prev = bool(previous)
        carry = self.history.copy() if use_prev else None

        worker = Worker(
            lambda w: Tutor(settings).answer(
                question,
                image,
                w.token.emit,
                w.status.emit,
                w.cancel,
                carry,
                mode,
                compact=compact,
                on_think=w.think.emit,
                on_trace=w.trace.emit,
                force_route=force_route,
            ),
            self,
        )
        self.worker = worker
        self.active_workers.append(worker)
        worker.token.connect(lambda tok, tid=turn_id: self.on_token(tok, tid))
        worker.think.connect(lambda chunk, tid=turn_id: self.on_think(chunk, tid))
        worker.trace.connect(lambda tr, tid=turn_id: self.on_trace(tr, tid))
        worker.status.connect(lambda ph, tid=turn_id: self.set_phase(ph, tid))
        worker.result.connect(lambda result, r=record, tid=turn_id: self.complete(r, result, tid))
        worker.failed.connect(lambda text, r=record, tid=turn_id: self.failed(r, text, tid))
        worker.finished.connect(lambda w=worker, tid=turn_id: self.finish_worker(w, tid))
        self.pulse.start(1000)
        worker.start()
        return True

    def regenerate_last(self, force_route=None):
        if self.busy or not self.records:
            return
        last = self.records.pop()
        if len(self.history) >= 2:
            self.history = self.history[:-2]
        self._save_current_session()
        if self.chat:
            self.chat.reload_records()
        self.run_question(last.get('question', ''), last.get('image'), force_route=force_route)

    def edit_and_resend(self, turn_index, new_question):
        if self.busy or turn_index < 0 or turn_index >= len(self.records):
            return
        target = self.records[turn_index]
        self.records = self.records[:turn_index]
        self.sessions[self.session_index]['records'] = self.records
        rebuilt = []
        for rec in self.records:
            res = rec.get('result') or {}
            if res.get('history'):
                rebuilt.extend(res['history'])
        self.history = rebuilt
        self.sessions[self.session_index]['history'] = self.history
        self._save_current_session()
        if self.chat:
            self.chat.reload_records()
        self.run_question(new_question, target.get('image'))

    def set_phase(self, phase, turn_id=None):
        if turn_id is not None and turn_id != self._turn_seq:
            return
        self.phase = phase
        self.phaseChanged.emit(phase)
        self.update_status()

    def update_status(self):
        if self.busy and not self.has_tokens:
            if self.settings.get('view_mode') == 'compact':
                self._set_compact_phase_display(self.phase)
            else:
                self.answer.setPlainText(f'{self.phase}  {time.perf_counter() - self.started_at:.0f}s')

    def on_think(self, chunk, turn_id=None):
        if turn_id is not None and turn_id != self._turn_seq:
            return
        if self.records:
            self.records[-1]['thinking'] = self.records[-1].get('thinking', '') + chunk
        self.thinkToken.emit(chunk)

    def on_trace(self, trace, turn_id=None):
        if turn_id is not None and turn_id != self._turn_seq:
            return
        if self.records:
            self.records[-1].setdefault('traces', []).append(trace)
        self.traceAdded.emit(trace)

    def on_token(self, token, turn_id=None):
        if turn_id is not None and turn_id != self._turn_seq:
            return
        if self.settings.get('view_mode') != 'compact':
            if not self.has_tokens:
                self.answer.is_whisper = False
                self.answer.clear()
                self.has_tokens = True
            self.answer.add_token(token)
        if self.records:
            self.records[-1]['partial'] = self.records[-1].get('partial', '') + token
        self.answerToken.emit(token)

    def complete(self, record, result, turn_id=None):
        if turn_id is not None and turn_id != self._turn_seq:
            return
        self.has_tokens = True
        self._last_compact_status = ''
        self.answer.is_whisper = False
        self.result = result
        record['result'] = result
        self.history = (self.history + result.get('history', []))[-24:]
        self.copy_button.setEnabled(True)
        self.sessions[self.session_index]['history'] = self.history.copy()
        self.sessions[self.session_index]['records'] = self.records
        self._save_current_session()

        refs = result.get('references') or []
        if refs:
            n_local = sum(1 for r in refs if r.get('kind', 'local') == 'local')
            n_web = sum(1 for r in refs if r.get('kind') == 'web')
            if n_local and n_web:
                self.ref_badge.setText(f'来源({len(refs)})')
            elif n_web:
                self.ref_badge.setText(f'联网({n_web})')
            else:
                self.ref_badge.setText(f'资料({n_local})')
        self._sync_chrome_visibility()

        display = result['display'] if self.settings['show_confidence'] else result['answer']
        self.answer.finish(display)
        self.turnReady.emit(result)
        self.set_phase('已完成', turn_id)

    def failed(self, record, text, turn_id=None):
        if turn_id is not None and turn_id != self._turn_seq:
            return
        self.has_tokens = True
        self._last_compact_status = ''
        if text == '已停止':
            message = '已停止'
        elif '未安装' in text:
            message = '离线模型未就绪，请在偏好设置中检查。'
        else:
            message = '这次没能完成回答：' + text[:80]
        result = {
            'answer': message, 'display': message, 'warnings': [], 'stats': {},
            'references': [], 'traces': [], 'thinking': '', 'kind': 'unknown',
        }
        self.result = result
        record['result'] = result
        self.answer.finish(message)
        self.turnReady.emit(result)
        self.phaseChanged.emit(message)

    def finish_worker(self, worker, turn_id=None):
        if worker in self.active_workers:
            self.active_workers.remove(worker)
        if worker is self.worker and (turn_id is None or turn_id == self._turn_seq):
            self.worker = None
            self.busy = False
            self.pulse.stop()
            self.busyChanged.emit(False)
            self._apply_bar_visuals()
            self._sync_chrome_visibility()
            self.mini_send.setToolTip('发送（Enter）')
        worker.deleteLater()
        if self.quitting and not self.active_workers:
            self._cleanup_resources()
            QApplication.quit()

    def stop(self):
        w = self.worker
        if not w and not self.busy:
            return
        self._turn_seq += 1
        if w is not None:
            w.cancel.set()
        self.worker = None
        self.busy = False
        self.pulse.stop()
        self.busyChanged.emit(False)
        self._last_compact_status = ''
        self.answer.is_whisper = True
        msg = '· 已停止' if self.settings.get('view_mode') == 'compact' else '已停止'
        self.answer.finish(msg)
        self._apply_bar_visuals()
        self._sync_chrome_visibility()
        self.mini_send.setToolTip('发送（Enter）')
        if self.chat:
            self.chat.status.setText('已停止')
        self.phaseChanged.emit('已停止')

    def prewarm(self):
        settings = self.settings.copy()

        def warm(_):
            client = Ollama(settings)
            installed = client.models()
            if settings['model'] not in installed:
                chat_avail = [m for m in installed if 'embed' not in m.lower()]
                if not chat_avail:
                    return 'NEEDS_SETUP'
            if settings['ocr_mode'] != 'off' and Library().documents():
                from .ocr import warmup_ocr
                warmup_ocr()
            client.warmup()
            return 'READY'

        def on_warm_done(status):
            if status == 'NEEDS_SETUP' and self.native and not self.busy:
                self._prompt_first_run_setup()
            elif status == 'READY' and self.chat:
                self.chat.status.setText('已就绪')

        def on_warm_fail(_):
            if self.native and not self.busy:
                self._prompt_first_run_setup()

        worker = Worker(warm, self)
        self.active_workers.append(worker)
        worker.result.connect(on_warm_done)
        worker.failed.connect(on_warm_fail)
        worker.finished.connect(lambda: self.finish_worker(worker))
        worker.start()

    def _prompt_first_run_setup(self):
        if getattr(self, '_setup_prompted', False):
            return
        self._setup_prompted = True
        from .model_ui import ModelDialog
        owner = self.chat if self.chat and self.chat.isVisible() else self
        dlg = ModelDialog(owner, theme_key=self.settings['theme'])

        def on_ready(model_name):
            if model_name and model_name != self.settings.get('model'):
                self.settings['model'] = model_name
                self.persist()
            self.prewarm()

        dlg.ready.connect(on_ready)
        dlg.exec()

    def _check_updates_silently(self):
        worker = Worker(lambda _: check_for_updates(VERSION), self)
        self.active_workers.append(worker)

        def on_done(info):
            if info:
                self._pending_update = info
                if self.chat:
                    self.chat.show_update_banner(info)

        worker.result.connect(on_done)
        worker.finished.connect(lambda: self.finish_worker(worker))
        worker.start()

    def handle_update_action(self, info):
        if not info:
            return
        is_win_installed = sys.platform == 'win32' and (APP_DIR / 'installed.flag').is_file() and 'setup-x64.exe' in info.get('asset_name', '')
        if not is_win_installed:
            QDesktopServices.openUrl(QUrl(info.get('html_url') or 'https://github.com/ikemen2333/Chengyan/releases/latest'))
            return
        if self.chat:
            self.chat.update_banner_btn.setEnabled(False)
            self.chat.update_banner_btn.setText('下载中…')

        worker = Worker(lambda _: download_and_verify_update(info), self)
        self.active_workers.append(worker)

        def on_downloaded(path):
            subprocess.Popen([str(path)])
            self.quit_app()

        def on_err(msg):
            if self.chat:
                self.chat.update_banner_btn.setEnabled(True)
                self.chat.update_banner_btn.setText('立即更新')
                self.chat.status.setText('更新下载失败：' + str(msg)[:80])
            QDesktopServices.openUrl(QUrl(info.get('html_url') or 'https://github.com/ikemen2333/Chengyan/releases/latest'))

        worker.result.connect(on_downloaded)
        worker.failed.connect(on_err)
        worker.finished.connect(lambda: self.finish_worker(worker))
        worker.start()

    def notice(self, text):
        if not self.busy:
            self.answer.finish(text)
        if self.chat:
            self.chat.status.setText(text)

    def copy_answer(self):
        ans = self.result.get('answer')
        if not ans:
            return
        QApplication.clipboard().setText(plain_answer(ans))
        c = self._bar_colors()
        self.copy_button.setIcon(icon('check', c['muted']))
        self._copy_reset_timer.start(1200)

    def _restore_copy_icon(self):
        c = self._bar_colors()
        self.copy_button.setIcon(icon('copy', c['muted']))

    # ---- Session CRUD ----
    def new_session(self):
        if self.busy:
            self.notice('请先停止当前回答。')
            return
        if self.store is not None and self.settings.get('save_sessions', True):
            created = self.store.create_session('新对话', self.settings.get('answer_mode', 'chat'), self.settings.get('course', '全部课程'))
            self.sessions.append(created)
            self.session_index = len(self.sessions) - 1
            self.records = created['records']
            self.history = created['history']
        else:
            new_s = {'id': f'mem-{len(self.sessions)}', 'title': '新对话', 'records': [], 'history': []}
            self.sessions.append(new_s)
            if len(self.sessions) > 20:
                self.sessions.pop(0)
            self.session_index = len(self.sessions) - 1
            self.records = new_s['records']
            self.history = new_s['history']
        self.result = {}
        self.ref_badge.hide()
        self.copy_button.setEnabled(False)
        self.answer.is_whisper = True
        self.answer.finish('· 澄言')
        if self.chat:
            self.chat.reload_records()
            self.chat.input.setFocus()

    def open_session(self, index):
        if self.busy or index < 0 or index >= len(self.sessions) or index == self.session_index:
            return
        session = self.sessions[index]
        if self.store is not None and 'records' not in session and session.get('id'):
            loaded = self.store.load_session(session['id'])
            if loaded:
                session = loaded
                self.sessions[index] = loaded
        self.session_index = index
        self.records = session.setdefault('records', [])
        self.history = session.setdefault('history', []).copy()
        self.result = self.records[-1].get('result') or {} if self.records else {}
        self.copy_button.setEnabled(bool(self.result.get('answer')))
        refs = self.result.get('references') or []
        self.ref_badge.setText(f'资料({len(refs)})')
        self.ref_badge.setVisible(bool(refs))
        self.answer.finish(self.result.get('display', '新的开始，问点什么？'))
        if self.chat:
            self.chat.reload_records()

    def delete_session(self, index):
        if self.busy or index < 0 or index >= len(self.sessions):
            return
        target = self.sessions.pop(index)
        if self.store is not None and target.get('id') and not str(target['id']).startswith('mem-'):
            self.store.delete_session(target['id'])
        if not self.sessions:
            self.new_session()
            return
        self.session_index = min(index, len(self.sessions) - 1)
        s = self.sessions[self.session_index]
        if self.store is not None and 'records' not in s and s.get('id'):
            loaded = self.store.load_session(s['id'])
            if loaded:
                s = loaded
                self.sessions[self.session_index] = loaded
        self.records = s.setdefault('records', [])
        self.history = s.setdefault('history', []).copy()
        self.result = self.records[-1].get('result') or {} if self.records else {}
        if self.chat:
            self.chat.reload_records()

    def rename_session(self, index, title):
        if index < 0 or index >= len(self.sessions):
            return
        title = title.strip() or '新对话'
        s = self.sessions[index]
        s['title'] = title
        if self.store is not None and s.get('id') and not str(s['id']).startswith('mem-'):
            self.store.rename_session(s['id'], title)
        if self.chat:
            self.chat.refresh_sessions()

    def contextMenuEvent(self, event):
        self.make_menu().exec(event.globalPos())

    def _cleanup_resources(self, stop_backend=None):
        if getattr(self, '_cleaned_up', False):
            return
        self._cleaned_up = True
        for timer_name in ('_ambient_poll', 'pulse', '_copy_reset_timer', '_geometry_timer', '_enter_timer', '_hover_timer', '_ambient_debounce'):
            t = getattr(self, timer_name, None)
            if t is not None:
                try:
                    t.stop()
                except Exception:
                    pass
        if self.chat is not None and hasattr(self.chat, 'geometry_timer'):
            try:
                self.chat.geometry_timer.stop()
            except Exception:
                pass
        for worker in list(self.active_workers):
            try:
                worker.cancel.set()
            except Exception:
                pass
        if stop_backend is None:
            stop_backend = bool(self.native)
        if stop_backend:
            try:
                stop_service()
            except Exception:
                pass
        deadline = time.monotonic() + 1.2
        for worker in list(self.active_workers):
            rem_ms = max(50, int((deadline - time.monotonic()) * 1000))
            if rem_ms <= 50:
                break
            try:
                if worker.isRunning():
                    worker.wait(min(400, rem_ms))
            except Exception:
                pass
        try:
            self.hotkeys.close()
        except Exception:
            pass
        try:
            self.tray.hide()
        except Exception:
            pass
        if getattr(self, '_ipc_server', None) is not None:
            try:
                self._ipc_server.close()
            except Exception:
                pass
            self._ipc_server = None
        if self.chat is not None:
            try:
                self.chat.hide()
            except Exception:
                pass

    def quit_app(self):
        self.quitting = True
        self.hide_current()
        self._cleanup_resources()
        QApplication.quit()

    def closeEvent(self, event):
        self._ambient_poll.stop()
        self.hide()
        event.ignore()


def main():
    from PySide6.QtNetwork import QLocalServer, QLocalSocket
    if sys.platform == 'win32':
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('Chengyan.Desktop')
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setStyle('Fusion')
    app.setQuitOnLastWindowClosed(False)
    app.setWindowIcon(app_icon())
    name = 'LineTutor-' + hashlib.sha256(str(ROOT).encode()).hexdigest()[:16]
    socket = QLocalSocket()
    socket.connectToServer(name)
    if socket.waitForConnected(300):
        socket.write(b'show')
        socket.waitForBytesWritten(1000)
        return 0
    server = QLocalServer()
    QLocalServer.removeServer(name)
    if not server.listen(name):
        raise RuntimeError('应用已打开，请从任务栏切换。')
    window = MainWindow()

    def incoming():
        connection = server.nextPendingConnection()
        if connection:
            connection.waitForReadyRead(300)
            connection.readAll()
            connection.disconnectFromServer()
            connection.deleteLater()
        window.show_initial()

    server.newConnection.connect(incoming)
    window._ipc_server = server
    app.aboutToQuit.connect(lambda: window._cleanup_resources())
    atexit.register(window._cleanup_resources)
    if '--compact' in sys.argv:
        window.show_compact()
    else:
        window.show_initial()
    return app.exec()
