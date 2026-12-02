"""Flagship companion conversation workspace — airy typography, floating composer, clean editorial cards."""
import sys
from pathlib import Path
import time
from PySide6.QtCore import Qt, QTimer, Signal, QPoint, QEvent
from PySide6.QtGui import QPixmap, QTextDocument, QAction
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QToolButton,
    QScrollArea, QFrame, QTextBrowser, QPlainTextEdit, QFileDialog,
    QSizePolicy, QMenu, QInputDialog, QApplication, QLineEdit,
)
from .core import MODE_LABELS
from .library import Library, SUPPORTED
from .library_ui import DetailsDialog
from .markdown_view import render_markdown_html
from .secrets import get_cloud_api_key
from .settings import load_settings
from .widgets import app_icon, Switch, ModernComboBox
from .design import APP_NAME, icon, palette, soft_shadow, polish_menu


def plain_answer(text):
    doc = QTextDocument()
    doc.setMarkdown(text)
    return doc.toPlainText().strip()


class ChatInput(QPlainTextEdit):
    submitted = Signal()
    imagePasted = Signal(object)
    filesDropped = Signal(list)
    focusChanged = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.textChanged.connect(self._adjust_height)
        self._adjust_height()

    def _adjust_height(self):
        doc_h = int(self.document().size().height()) + 8
        self.setFixedHeight(max(34, min(140, doc_h)))

    def focusInEvent(self, event):
        self.focusChanged.emit(True)
        super().focusInEvent(event)

    def focusOutEvent(self, event):
        self.focusChanged.emit(False)
        super().focusOutEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not (
            event.modifiers() & Qt.KeyboardModifier.ShiftModifier
        ):
            self.submitted.emit()
            return
        super().keyPressEvent(event)

    def insertFromMimeData(self, source):
        if source.hasImage():
            self.imagePasted.emit(source.imageData())
            return
        super().insertFromMimeData(source)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dropEvent(self, event):
        if event.mimeData().hasUrls():
            paths = [u.toLocalFile() for u in event.mimeData().urls() if u.toLocalFile()]
            if paths:
                self.filesDropped.emit(paths)
                event.acceptProposedAction()
                return
        super().dropEvent(event)


class MessageCard(QFrame):
    editRequested = Signal(int, str)
    regenerateRequested = Signal()
    cloudRegenerateRequested = Signal()

    def __init__(self, role, text='', image=None, turn_index=0, theme_key='cloud', parent=None):
        super().__init__(parent)
        self.is_user = role == '你'
        self.turn_index = turn_index
        self.theme_key = theme_key
        self.setObjectName('assistantCard')
        self.raw = text
        self.thinking_raw = ''
        self._think_start = None
        self._think_elapsed = None
        self.traces = []
        self.code_blocks = []
        self.answer_result = None

        outer_lay = QVBoxLayout(self)
        outer_lay.setContentsMargins(0, 2, 0, 2)
        outer_lay.setSpacing(6)

        t_col = palette(self.theme_key)

        if self.is_user:
            # Clean rounded-2xl user bubble without clutter inside
            self.bubble = QFrame()
            self.bubble.setObjectName('userCard')
            bl = QVBoxLayout(self.bubble)
            bl.setContentsMargins(16, 11, 16, 11)
            bl.setSpacing(8)
            content_host = bl
            outer_lay.addWidget(self.bubble)
        else:
            self.bubble = None
            content_host = outer_lay

        # Assistant compact identity header + inline tool-trace pill badges
        if not self.is_user:
            hdr_row = QHBoxLayout()
            hdr_row.setContentsMargins(0, 0, 0, 2)
            hdr_row.setSpacing(8)
            ava = QLabel()
            ava.setPixmap(app_icon().pixmap(20, 20))
            hdr_row.addWidget(ava)
            spk = QLabel(APP_NAME)
            spk.setObjectName('speaker')
            hdr_row.addWidget(spk)
            self.trace_row = QWidget()
            self.trace_row.setObjectName('traceRow')
            self.trace_row.setStyleSheet('QWidget#traceRow {background:transparent;}')
            self.trace_lay = QHBoxLayout(self.trace_row)
            self.trace_lay.setContentsMargins(2, 0, 0, 0)
            self.trace_lay.setSpacing(6)
            self.trace_lay.addStretch()
            self.trace_row.hide()
            hdr_row.addWidget(self.trace_row, 1)
            outer_lay.insertLayout(0, hdr_row)
        else:
            self.trace_row = None
            self.trace_lay = None

        # Collapsible thinking disclosure (assistant only — sleek inline toggle, tonal bar on expand)
        self.think_frame = QFrame()
        self.think_frame.setObjectName('thinkBox')
        tl = QVBoxLayout(self.think_frame)
        tl.setContentsMargins(0, 2, 0, 4)
        tl.setSpacing(6)
        self.think_toggle = QPushButton('▸ 思考过程')
        self.think_toggle.setObjectName('quiet')
        self.think_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.think_toggle.setStyleSheet(
            f"text-align:left;font-size:12px;font-weight:500;color:{t_col['muted']};padding:2px 6px;border-radius:7px;"
        )
        self.think_toggle.clicked.connect(self._toggle_think)
        tl.addWidget(self.think_toggle, 0, Qt.AlignmentFlag.AlignLeft)
        self.think_view = QTextBrowser()
        self.think_view.setOpenLinks(False)
        self.think_view.setFrameShape(QFrame.Shape.NoFrame)
        self.think_view.setMaximumHeight(210)
        self.think_view.setStyleSheet(
            f"QTextBrowser {{background:{t_col['soft']};border:1px solid {t_col['line_subtle']};"
            f"border-radius:10px;padding:8px 12px;font-size:12.5px;line-height:1.55;color:{t_col['muted']};}}"
        )
        self.think_view.hide()
        tl.addWidget(self.think_view)
        self.think_frame.hide()
        if not self.is_user:
            outer_lay.addWidget(self.think_frame)

        if image:
            pix = QPixmap()
            pix.loadFromData(image)
            thumbnail = QLabel()
            thumbnail.setPixmap(
                pix.scaled(460, 200, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            )
            content_host.addWidget(thumbnail)

        self.content = QTextBrowser()
        self.content.setOpenExternalLinks(False)
        self.content.setOpenLinks(False)
        self.content.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.content.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.content.setFrameShape(QFrame.Shape.NoFrame)
        self.content.setStyleSheet(
            f"QTextBrowser {{background:transparent;border:0;padding:0;font-size:15px;color:{t_col['text']};}}"
        )
        self.content.document().setDocumentMargin(0)
        self.content.anchorClicked.connect(self._handle_anchor)
        self.content.setPlainText(text)
        self.content.installEventFilter(self)
        self.content.viewport().installEventFilter(self)
        content_host.addWidget(self.content)

        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setObjectName('muted')
        self.note.hide()
        outer_lay.addWidget(self.note)

        # Clean bottom micro-action row (outside user bubble / quiet under assistant answer)
        actions = QHBoxLayout()
        actions.setContentsMargins(2 if not self.is_user else 0, 0, 2, 0)
        actions.setSpacing(4)
        if self.is_user:
            actions.addStretch()

        self.meta = QLabel('')
        self.meta.setObjectName('muted')
        actions.addWidget(self.meta)

        self.copy = QPushButton('复制')
        self.copy.setObjectName('quiet')
        self.copy.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy.setStyleSheet('font-size:12px;padding:3px 8px;')
        self.copy.setIcon(icon('copy', t_col['muted']))
        self.copy.clicked.connect(self.copy_text)
        actions.addWidget(self.copy)

        if self.is_user:
            self.edit_btn = QPushButton('编辑')
            self.edit_btn.setObjectName('quiet')
            self.edit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.edit_btn.setStyleSheet('font-size:12px;padding:3px 8px;')
            self.edit_btn.setIcon(icon('edit', t_col['muted']))
            self.edit_btn.clicked.connect(self._request_edit)
            actions.addWidget(self.edit_btn)
            self.sources = QPushButton()
            self.sources.hide()
        else:
            self.regen_btn = QPushButton('重答')
            self.regen_btn.setObjectName('quiet')
            self.regen_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.regen_btn.setStyleSheet('font-size:12px;padding:3px 8px;')
            self.regen_btn.setIcon(icon('refresh', t_col['muted']))
            self.regen_btn.hide()
            self.regen_btn.clicked.connect(self.regenerateRequested.emit)
            actions.addWidget(self.regen_btn)

            self.cloud_regen_btn = QPushButton('云端重算')
            self.cloud_regen_btn.setObjectName('quiet')
            self.cloud_regen_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.cloud_regen_btn.setStyleSheet('font-size:12px;padding:3px 8px;')
            self.cloud_regen_btn.hide()
            self.cloud_regen_btn.clicked.connect(self.cloudRegenerateRequested.emit)
            actions.addWidget(self.cloud_regen_btn)

            self.sources = QPushButton('参考来源')
            self.sources.setObjectName('quiet')
            self.sources.setCursor(Qt.CursorShape.PointingHandCursor)
            self.sources.setStyleSheet('font-size:12px;padding:3px 8px;')
            self.sources.setIcon(icon('book', t_col['muted']))
            self.sources.hide()
            self.sources.clicked.connect(self.show_sources)
            actions.addWidget(self.sources)

            self.copy_md = QPushButton('Markdown')
            self.copy_md.setObjectName('quiet')
            self.copy_md.setCursor(Qt.CursorShape.PointingHandCursor)
            self.copy_md.setStyleSheet('font-size:12px;padding:3px 8px;')
            self.copy_md.hide()
            self.copy_md.clicked.connect(self.copy_markdown)
            actions.addWidget(self.copy_md)
            actions.addStretch()

        outer_lay.addLayout(actions)

        self._render_timer = QTimer(self)
        self._render_timer.setSingleShot(True)
        self._render_timer.timeout.connect(self._render_rich)

        self.content.document().contentsChanged.connect(self.fit_text)
        QTimer.singleShot(0, self.fit_text)

    def apply_theme(self, theme_key):
        self.theme_key = theme_key
        t_col = palette(theme_key)
        self.think_toggle.setStyleSheet(
            f"text-align:left;font-size:12px;font-weight:500;color:{t_col['muted']};padding:2px 6px;border-radius:7px;"
        )
        self.think_view.setStyleSheet(
            f"QTextBrowser {{background:{t_col['soft']};border:1px solid {t_col['line_subtle']};"
            f"border-radius:10px;padding:8px 12px;font-size:12.5px;line-height:1.55;color:{t_col['muted']};}}"
        )
        self.content.setStyleSheet(
            f"QTextBrowser {{background:transparent;border:0;padding:0;font-size:15px;color:{t_col['text']};}}"
        )
        self.copy.setIcon(icon('copy', t_col['muted']))
        if hasattr(self, 'edit_btn'):
            self.edit_btn.setIcon(icon('edit', t_col['muted']))
        if hasattr(self, 'regen_btn'):
            self.regen_btn.setIcon(icon('refresh', t_col['muted']))
        if hasattr(self, 'sources'):
            self.sources.setIcon(icon('book', t_col['muted']))
        if not self.is_user and self.raw:
            self._render_rich()

    def _think_collapsed_label(self):
        n = len(self.thinking_raw.strip())
        if n and self._think_elapsed is not None:
            return f'▸ 思考过程 · {self._think_elapsed:.1f}s · {n:,} 字'
        if n:
            return f'▸ 思考过程 · {n:,} 字'
        return '▸ 思考过程'

    def _toggle_think(self):
        showing = not self.think_view.isVisible()
        self.think_view.setVisible(showing)
        self.think_toggle.setText('▾ 思考过程' if showing else self._think_collapsed_label())
        QTimer.singleShot(0, self.fit_text)

    def _handle_anchor(self, url):
        if url.scheme() == 'codecopy':
            try:
                idx = int(url.path())
                QApplication.clipboard().setText(self.code_blocks[idx])
                self.meta.setText('已复制代码')
                QTimer.singleShot(1400, self, lambda: self.meta.setText(''))
            except (ValueError, IndexError):
                pass

    def _request_edit(self):
        text, ok = QInputDialog.getMultiLineText(self, '编辑并重发', '修改你的问题：', self.raw)
        if ok and text.strip():
            self.editRequested.emit(self.turn_index, text.strip())

    def eventFilter(self, watched, event):
        if watched in (self.content, self.content.viewport()) and event.type() == QEvent.Type.Resize:
            QTimer.singleShot(0, self.fit_text)
        return super().eventFilter(watched, event)

    def fit_text(self):
        if self.is_user:
            fm = self.content.fontMetrics()
            natural_w = max((fm.horizontalAdvance(ln) for ln in (self.raw or ' ').splitlines()), default=160) + 18
            width = min(520, max(120, natural_w))
            self.content.setMinimumWidth(min(width, 520))
            if self.content.viewport().width() > 120:
                width = min(520, self.content.viewport().width())
        else:
            width = max(120, self.content.viewport().width() or self.content.width())
        self.content.document().setTextWidth(width)
        height = int(self.content.document().size().height() + 8)
        if self.content.height() != height:
            self.content.setFixedHeight(max(24, height))
            self.content.updateGeometry()
            self.updateGeometry()

    def showEvent(self, event):
        super().showEvent(event)
        QTimer.singleShot(0, self.fit_text)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit_text()

    def append_think(self, chunk):
        if self._think_start is None:
            self._think_start = time.perf_counter()
        self.thinking_raw += chunk
        self._think_elapsed = time.perf_counter() - self._think_start
        self.think_frame.show()
        self.think_view.setPlainText(self.thinking_raw.strip())
        if not self.raw:
            self.think_view.show()
            n = len(self.thinking_raw.strip())
            self.think_toggle.setText(f'▾ 思考中… {self._think_elapsed:.1f}s · {n:,} 字')

    def add_trace(self, trace):
        self.traces.append(trace)
        self._update_trace_banner()

    def _update_trace_banner(self):
        if not self.traces:
            return
        local_hits = 0
        web_hits = 0
        calc_used = False
        cloud_label = ''
        details = []
        for tr in self.traces:
            tool = tr.get('tool', '')
            q = tr.get('query', '')
            hits = tr.get('hits', 0)
            if tool in ('preload_knowledge', 'search_knowledge'):
                local_hits += hits
                details.append(f'本地「{q}」({hits}条)')
            elif tool == 'read_document_context':
                details.append(f'精读 {q}')
            elif tool == 'search_web':
                web_hits += hits
                details.append(f'联网「{q}」({hits}条)')
            elif tool == 'calculate':
                calc_used = True
                details.append(f'精确计算 {q}')
            elif tool == 'run_python':
                calc_used = True
                details.append(f'沙箱程序验算：{q}')
            elif tool == 'cloud_route':
                cloud_label = cloud_label or q or '云端加速'
                details.append(f'由 {q or "云端模型"} 推演计算')
        pills = []
        if cloud_label:
            pills.append(cloud_label)
        if local_hits:
            pills.append(f'本地知识库 · {local_hits} 处')
        if web_hits:
            pills.append(f'联网检索 · {web_hits} 条')
        if calc_used:
            pills.append('程序验算')
        if pills and self.trace_lay is not None and self.trace_row is not None:
            while self.trace_lay.count() > 1:
                item = self.trace_lay.takeAt(0)
                w = item.widget()
                if w is not None:
                    w.hide()
                    w.setParent(None)
                    w.deleteLater()
            tip = '\n'.join(details)
            for label_txt in pills:
                badge = QLabel(label_txt)
                badge.setObjectName('tracePill')
                badge.setToolTip(tip)
                self.trace_lay.insertWidget(self.trace_lay.count() - 1, badge)
            self.trace_row.show()

    def append(self, token):
        self.raw += token
        if not self._render_timer.isActive():
            self._render_timer.start(80)

    def _render_rich(self):
        html_str, blocks = render_markdown_html(self.raw, self.theme_key)
        self.code_blocks = blocks
        self.content.setHtml(html_str)
        self.fit_text()

    def complete(self, result):
        self._render_timer.stop()
        self.answer_result = result
        self.raw = result['answer']
        if result.get('thinking'):
            self.thinking_raw = result['thinking']
            if self._think_elapsed is None and (result.get('stats') or {}).get('pipeline_seconds') is not None:
                self._think_elapsed = result['stats']['pipeline_seconds']
            self.think_view.setPlainText(self.thinking_raw)
            self.think_view.hide()
            self.think_toggle.setText(self._think_collapsed_label())
            self.think_frame.show()
        if result.get('traces'):
            self.traces = result['traces']
            self._update_trace_banner()

        self._render_rich()

        meta = []
        if not self.is_user and result.get('backend_label'):
            meta.append(result['backend_label'])
        if result.get('kind') in ('choice', 'fill', 'unknown'):
            meta.append('把握：' + result.get('confidence_label', '低'))
        self.meta.setText(' · '.join(meta))

        refs = result.get('references') or []
        if refs:
            self.sources.setText(f'来源 ({len(refs)})')
            self.sources.show()
        else:
            self.sources.hide()

        if result.get('warnings'):
            self.note.setText(' · '.join(result['warnings']))
            self.note.show()

        self.copy.setEnabled(True)
        if not self.is_user:
            self.regen_btn.show()
            cur_s = load_settings()
            cloud_ok = bool(cur_s.get('cloud_enabled') and get_cloud_api_key(cur_s.get('cloud_provider', 'deepseek')))
            self.cloud_regen_btn.setVisible(cloud_ok and result.get('backend', 'local') == 'local')
            if '```' in self.raw or '|' in self.raw:
                self.copy_md.show()
        self.fit_text()

    def copy_text(self):
        QApplication.clipboard().setText(plain_answer(self.raw))
        self.copy.setText('已复制')
        QTimer.singleShot(1200, self, lambda: self.copy.setText('复制'))

    def copy_markdown(self):
        QApplication.clipboard().setText(self.raw)
        self.copy_md.setText('已复制')
        QTimer.singleShot(1200, self, lambda: self.copy_md.setText('Markdown'))

    def show_sources(self):
        if self.answer_result:
            DetailsDialog(self.answer_result, self.window()).exec()


class ChatWindow(QMainWindow):
    def __init__(self, controller):
        if sys.platform == 'win32':
            flags = (
                Qt.WindowType.Tool
                | Qt.WindowType.WindowTitleHint
                | Qt.WindowType.WindowSystemMenuHint
                | Qt.WindowType.WindowMinMaxButtonsHint
                | Qt.WindowType.WindowCloseButtonHint
            )
            super().__init__(None, flags)
        else:
            super().__init__(None)
        self.controller = controller
        self.cards = []
        self.wrappers = []
        self.attached = None
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(app_icon())
        self.setMinimumSize(740, 560)
        self.resize(controller.settings['chat_width'], controller.settings['chat_height'])

        central = QWidget()
        central.setObjectName('mainRoot')
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ---- Flagship Airy Sidebar (244px) ----
        self.sidebar = QWidget()
        self.sidebar.setObjectName('sidebar')
        self.sidebar.setFixedWidth(244)
        side = QVBoxLayout(self.sidebar)
        side.setContentsMargins(12, 16, 12, 12)
        side.setSpacing(7)

        brand = QHBoxLayout()
        brand.setSpacing(9)
        mark = QLabel()
        mark.setPixmap(app_icon().pixmap(24, 24))
        brand.addWidget(mark)
        name = QLabel(APP_NAME)
        name.setObjectName('brand')
        brand.addWidget(name)
        brand.addStretch()
        self.collapse_side = QToolButton()
        self.collapse_side.setObjectName('quiet')
        self.collapse_side.setFixedSize(28, 28)
        self.collapse_side.setToolTip('收起侧栏')
        self.collapse_side.clicked.connect(self._toggle_sidebar)
        brand.addWidget(self.collapse_side)
        side.addLayout(brand)
        side.addSpacing(6)

        self.new_button = QPushButton('  新对话')
        self.new_button.setObjectName('newChatBtn')
        self.new_button.setFixedHeight(36)
        self.new_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.new_button.clicked.connect(controller.new_session)
        side.addWidget(self.new_button)

        self.session_search = QLineEdit()
        self.session_search.setObjectName('pillSearch')
        self.session_search.setPlaceholderText('搜索对话历史…')
        self.session_search.setClearButtonEnabled(True)
        self.session_search.setFixedHeight(32)
        self._search_action = QAction(self.session_search)
        self.session_search.addAction(self._search_action, QLineEdit.ActionPosition.LeadingPosition)
        self.session_search.textChanged.connect(self.refresh_sessions)
        side.addWidget(self.session_search)

        side.addSpacing(4)
        self.recent_label = QLabel('最近对话')
        self.recent_label.setObjectName('sectionTitle')
        side.addWidget(self.recent_label)

        self.session_scroll = QScrollArea()
        self.session_scroll.setWidgetResizable(True)
        self.session_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.session_list = QWidget()
        self.session_list.setObjectName('sessionList')
        self.session_list.setStyleSheet('QWidget#sessionList {background:transparent;}')
        self.sessions_layout = QVBoxLayout(self.session_list)
        self.sessions_layout.setContentsMargins(0, 2, 0, 0)
        self.sessions_layout.setSpacing(3)
        self.sessions_layout.addStretch()
        self.session_scroll.setWidget(self.session_list)
        side.addWidget(self.session_scroll, 1)

        side_sep = QFrame()
        side_sep.setObjectName('cardDivider')
        side_sep.setFixedHeight(1)
        side.addWidget(side_sep)

        self.library_button = QPushButton('  知识库')
        self.library_button.setObjectName('nav')
        self.library_button.setFixedHeight(34)
        self.library_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.library_button.clicked.connect(controller.show_library)
        side.addWidget(self.library_button)

        self.preferences = QPushButton('  偏好设置')
        self.preferences.setObjectName('nav')
        self.preferences.setFixedHeight(34)
        self.preferences.setCursor(Qt.CursorShape.PointingHandCursor)
        self.preferences.clicked.connect(controller.show_settings)
        side.addWidget(self.preferences)
        root.addWidget(self.sidebar)

        # ---- Main Calm Conversation Column ----
        main = QWidget()
        layout = QVBoxLayout(main)
        layout.setContentsMargins(0, 0, 0, 14)
        layout.setSpacing(6)
        root.addWidget(main, 1)

        header_bar = QFrame()
        header_bar.setObjectName('chatHeader')
        header_bar.setFixedHeight(50)
        toolbar = QHBoxLayout(header_bar)
        toolbar.setContentsMargins(24, 6, 24, 6)
        toolbar.setSpacing(8)
        self.toggle_side = QToolButton()
        self.toggle_side.setObjectName('quiet')
        self.toggle_side.setFixedSize(32, 32)
        self.toggle_side.setToolTip('展开侧栏')
        self.toggle_side.clicked.connect(self._toggle_sidebar)
        toolbar.addWidget(self.toggle_side)

        self.mode = ModernComboBox(variant='ghost')
        for key, label in MODE_LABELS.items():
            self.mode.addItem(label, key)
        self.mode.setCurrentIndex(
            max(0, self.mode.findData('chat' if controller.settings['interaction'] == 'chat' else controller.settings['answer_mode']))
        )
        self.mode.currentIndexChanged.connect(self.mode_changed)
        toolbar.addWidget(self.mode)
        toolbar.addStretch()

        self.compact = QPushButton(' 迷你浮条')
        self.compact.setObjectName('quiet')
        self.compact.setFixedHeight(32)
        self.compact.setCursor(Qt.CursorShape.PointingHandCursor)
        self.compact.clicked.connect(controller.show_compact)
        toolbar.addWidget(self.compact)

        self.export_button = QPushButton('导出')
        self.export_button.setObjectName('quiet')
        self.export_button.setFixedHeight(32)
        self.export_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.export_button.clicked.connect(self.export)
        toolbar.addWidget(self.export_button)
        layout.addWidget(header_bar)

        self._pending_update = None
        self.update_banner = QFrame()
        self.update_banner.setObjectName('updateBanner')
        ub_lay = QHBoxLayout(self.update_banner)
        ub_lay.setContentsMargins(24, 6, 24, 6)
        ub_lay.setSpacing(10)
        self.update_banner_lbl = QLabel('')
        self.update_banner_lbl.setStyleSheet('font-size:12.5px;')
        ub_lay.addWidget(self.update_banner_lbl, 1)
        self.update_banner_btn = QPushButton('立即更新')
        self.update_banner_btn.setObjectName('primary')
        self.update_banner_btn.setFixedHeight(26)
        self.update_banner_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.update_banner_btn.clicked.connect(
            lambda: self.controller.handle_update_action(self._pending_update) if self._pending_update else None
        )
        ub_lay.addWidget(self.update_banner_btn)
        close_upd = QPushButton('×')
        close_upd.setObjectName('quiet')
        close_upd.setFixedSize(26, 26)
        close_upd.setCursor(Qt.CursorShape.PointingHandCursor)
        close_upd.clicked.connect(self.update_banner.hide)
        ub_lay.addWidget(close_upd)
        self.update_banner.hide()
        layout.addWidget(self.update_banner)

        body_col = QWidget()
        body_col.setObjectName('chatBody')
        body_col.setStyleSheet('QWidget#chatBody {background:transparent;}')
        body_lay = QVBoxLayout(body_col)
        body_lay.setContentsMargins(28, 4, 28, 0)
        body_lay.setSpacing(10)
        layout.addWidget(body_col, 1)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        viewport = QWidget()
        center = QHBoxLayout(viewport)
        center.setContentsMargins(0, 6, 0, 6)
        center.addStretch()

        self.messages = QWidget()
        self.messages.setMaximumWidth(740)
        self.messages.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.messages_layout = QVBoxLayout(self.messages)
        self.messages_layout.setContentsMargins(0, 4, 0, 20)
        self.messages_layout.setSpacing(20)

        # Centered Welcome Hero with elevated tonal starter cards
        self.empty = QWidget()
        empty = QVBoxLayout(self.empty)
        empty.setContentsMargins(16, 68, 16, 20)
        empty.setSpacing(12)

        hero_icon = QLabel()
        hero_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hero_icon.setPixmap(app_icon().pixmap(52, 52))
        empty.addWidget(hero_icon)

        welcome = QLabel('有什么可以帮你？')
        welcome.setObjectName('hero')
        welcome.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty.addWidget(welcome)

        description = QLabel('优先检索本地知识库 · 支持深度思考、程序验算与联网补查')
        description.setObjectName('muted')
        description.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty.addWidget(description)

        empty.addSpacing(10)
        chips_row = QHBoxLayout()
        chips_row.setSpacing(10)
        chips_row.addStretch()
        self._starter_specs = []
        for chip_label, ico_name, chip_prompt in [
            ('梳理本地资料要点', 'book', '请基于我的本地知识库资料，帮我梳理核心知识点与结构框架：'),
            ('分步推导并代码验算', 'sparkles', '请分步深度推理并调用 Python 验算以下问题：'),
            ('纯英文专业解答', 'globe', 'Please answer concisely in academic English with key definitions: '),
        ]:
            chip_btn = QPushButton(' ' + chip_label)
            chip_btn.setObjectName('suggestionCard')
            chip_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            chip_btn.clicked.connect(lambda _=False, p=chip_prompt: self.set_prompt(p))
            chips_row.addWidget(chip_btn)
            self._starter_specs.append((chip_btn, ico_name))
        chips_row.addStretch()
        empty.addLayout(chips_row)
        empty.addStretch()
        self.messages_layout.addWidget(self.empty)
        self.messages_layout.addStretch()
        center.addWidget(self.messages, 1)
        center.addStretch()
        self.scroll.setWidget(viewport)
        body_lay.addWidget(self.scroll, 1)

        # ---- Floating Elevated Composer ----
        composer_wrap = QHBoxLayout()
        composer_wrap.addStretch()
        self.composer = QFrame()
        self.composer.setObjectName('composer')
        self.composer.setProperty('focused', False)
        self.composer.setMaximumWidth(740)
        self.composer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        compose = QVBoxLayout(self.composer)
        compose.setContentsMargins(14, 10, 12, 10)
        compose.setSpacing(6)

        self.attachment = QPushButton('已添加图片  ×')
        self.attachment.setObjectName('chip')
        self.attachment.hide()
        self.attachment.clicked.connect(self.clear_image)
        compose.addWidget(self.attachment, 0, Qt.AlignmentFlag.AlignLeft)

        self.input = ChatInput()
        self.input.setObjectName('prompt')
        self.input.setPlaceholderText('输入问题，或粘贴 / 拖入截图…')
        self.input.submitted.connect(self.submit)
        self.input.imagePasted.connect(self.attach_image)
        self.input.filesDropped.connect(self.handle_dropped_files)
        self.input.focusChanged.connect(self._on_composer_focus)
        compose.addWidget(self.input)

        options = QHBoxLayout()
        options.setSpacing(6)
        self.paste = QToolButton()
        self.paste.setObjectName('quiet')
        self.paste.setFixedSize(30, 30)
        self.paste.setCursor(Qt.CursorShape.PointingHandCursor)
        self.paste.setAccessibleName('粘贴图片')
        self.paste.setToolTip('粘贴或选择图片')
        self.paste.clicked.connect(self.paste_image)
        options.addWidget(self.paste)

        self.lang_chip = QPushButton('语言: 自动')
        self.lang_chip.setObjectName('chip')
        self.lang_chip.setCheckable(True)
        self.lang_chip.setFixedHeight(28)
        self.lang_chip.setCursor(Qt.CursorShape.PointingHandCursor)
        self.lang_chip.setToolTip('点击切换回答输出语言：跟随提问 / 纯英文 / 简体中文')
        self.lang_chip.clicked.connect(self._cycle_answer_language)
        options.addWidget(self.lang_chip)

        self.course = ModernComboBox(variant='pill')
        self.course.setMaximumWidth(148)
        self.course.setMinimumHeight(28)
        options.addWidget(self.course)

        # Kept in state (always on by default for natural conversation; uncluttered UI)
        self.previous = Switch('联系前文')
        self.previous.setChecked(True)
        self.previous.hide()

        options.addStretch()

        self.stop_button = QPushButton('停止')
        self.stop_button.setFixedHeight(30)
        self.stop_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.stop_button.clicked.connect(controller.stop)
        self.stop_button.setEnabled(False)
        self.stop_button.hide()
        options.addWidget(self.stop_button)

        self.send = QPushButton('')
        self.send.setObjectName('sendCircle')
        self.send.setFixedSize(32, 32)
        self.send.setCursor(Qt.CursorShape.PointingHandCursor)
        self.send.setToolTip('发送（Enter）')
        self.send.clicked.connect(self.submit)
        options.addWidget(self.send)
        compose.addLayout(options)
        composer_wrap.addWidget(self.composer, 1)
        composer_wrap.addStretch()
        body_lay.addLayout(composer_wrap)

        footer = QHBoxLayout()
        footer.setContentsMargins(4, 0, 4, 0)
        self.status = QLabel('')
        self.status.setObjectName('muted')
        footer.addWidget(self.status)
        footer.addStretch()
        body_lay.addLayout(footer)

        self.geometry_timer = QTimer(self)
        self.geometry_timer.setSingleShot(True)
        self.geometry_timer.timeout.connect(self.save_geometry)

        controller.turnStarted.connect(self.add_turn)
        controller.answerToken.connect(self.append_token)
        controller.thinkToken.connect(self.append_think)
        controller.traceAdded.connect(self.add_trace)
        controller.turnReady.connect(self.complete_turn)
        controller.phaseChanged.connect(self.status.setText)
        controller.busyChanged.connect(self.set_busy)

        self.sync_settings()
        self.refresh_courses()
        self.reload_records()

        x, y = controller.settings['chat_x'], controller.settings['chat_y']
        if x is not None and y is not None:
            screen = QApplication.screenAt(QPoint(x + 30, y + 30))
            if screen and screen.availableGeometry().contains(QPoint(x + 100, y + 100)):
                self.move(x, y)

    def _on_composer_focus(self, focused):
        self.composer.setProperty('focused', bool(focused))
        self.composer.style().unpolish(self.composer)
        self.composer.style().polish(self.composer)
        soft_shadow(
            self.composer,
            self.controller.settings['theme'],
            blur=24 if focused else 18,
            y=6 if focused else 4,
        )

    def _refresh_theme_icons(self):
        t = palette(self.controller.settings['theme'])
        self.collapse_side.setIcon(icon('sidebar', t['muted']))
        self.toggle_side.setIcon(icon('sidebar', t['muted']))
        self.new_button.setIcon(icon('plus', t['text']))
        self._search_action.setIcon(icon('search', t['muted']))
        self.library_button.setIcon(icon('book', t['muted']))
        self.preferences.setIcon(icon('settings', t['muted']))
        self.compact.setIcon(icon('compact', t['muted']))
        self.paste.setIcon(icon('image', t['muted']))
        self.lang_chip.setIcon(icon('globe', t['text'] if self.lang_chip.isChecked() else t['muted']))
        self.stop_button.setIcon(icon('stop', t['text']))
        self.send.setIcon(icon('send', t['ink_btn_text']))
        for chip_btn, ico_name in getattr(self, '_starter_specs', ()):
            chip_btn.setIcon(icon(ico_name, t['text2']))
        soft_shadow(self.composer, self.controller.settings['theme'], blur=18, y=4)
        self.update_banner.setStyleSheet(
            f"QFrame#updateBanner {{background:{t['soft']};border-bottom:1px solid {t['line']};}}"
        )
        self.refresh_sessions()

    def show_update_banner(self, info):
        if not info:
            self.update_banner.hide()
            return
        self._pending_update = info
        self.update_banner_lbl.setText(f"发现新版本 {info.get('tag', '')} · 升级不丢失本地模型与知识库")
        self.update_banner.show()

    def sync_settings(self):
        s = self.controller.settings
        lang = s.get('answer_language', 'auto')
        lang_labels = {'auto': '语言: 自动', 'en': '纯英文', 'zh': '纯中文'}
        self.lang_chip.blockSignals(True)
        self.lang_chip.setText(lang_labels.get(lang, '语言: 自动'))
        self.lang_chip.setChecked(lang in ('en', 'zh'))
        self.lang_chip.blockSignals(False)
        self.recent_label.setText('最近对话' if s.get('save_sessions', True) else '本次对话（无痕）')
        collapsed = bool(s.get('sidebar_collapsed', False))
        self.sidebar.setVisible(not collapsed)
        self.toggle_side.setVisible(collapsed)
        new_theme = s['theme']
        for _, reply in self.cards:
            if reply.theme_key != new_theme:
                reply.apply_theme(new_theme)
        for q_card, _ in self.cards:
            if q_card.theme_key != new_theme:
                q_card.apply_theme(new_theme)
        self._refresh_theme_icons()
        self.refresh_courses()

    def _toggle_sidebar(self):
        collapsed = self.sidebar.isVisible()
        self.sidebar.setVisible(not collapsed)
        self.toggle_side.setVisible(collapsed)
        self.controller.settings['sidebar_collapsed'] = collapsed
        self.controller.persist()

    def _cycle_answer_language(self):
        order = ('auto', 'en', 'zh')
        cur = self.controller.settings.get('answer_language', 'auto')
        next_lang = order[(order.index(cur) + 1) % len(order)] if cur in order else 'en'
        if hasattr(self.controller, 'set_answer_language'):
            self.controller.set_answer_language(next_lang)
        else:
            self.controller.settings['answer_language'] = next_lang
            self.controller.persist()
            self.sync_settings()

    def set_prompt(self, text):
        self.input.setPlainText(text)
        cursor = self.input.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        self.input.setTextCursor(cursor)
        self.input.setFocus()

    def mode_changed(self):
        pass

    def set_normal(self):
        self.mode.setCurrentIndex(self.mode.findData('chat'))

    def refresh_courses(self):
        lib = Library()
        courses = lib.courses()
        try:
            doc_count = len(lib.documents())
        except Exception:
            doc_count = 0
        self.library_button.setText(f'  知识库 ({doc_count})' if doc_count else '  知识库')
        course = self.controller.settings['course']
        self.course.clear()
        self.course.addItems(['全部资料'] + courses)
        self.course.setCurrentText(course if course != '全部课程' and self.course.findText(course) >= 0 else '全部资料')
        self.course.setVisible(bool(courses))

    def refresh_sessions(self):
        while self.sessions_layout.count() > 1:
            item = self.sessions_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        q = self.session_search.text().strip().lower() if hasattr(self, 'session_search') else ''
        for index, session in enumerate(self.controller.sessions):
            title = session.get('title') or '新对话'
            if q:
                hay = title.lower()
                for rec in session.get('records') or []:
                    hay += ' ' + str(rec.get('question', '')).lower()
                    hay += ' ' + str((rec.get('result') or {}).get('answer', '')).lower()
                if q not in hay:
                    continue
            button = QPushButton(title[:15] + ('…' if len(title) > 15 else ''))
            button.setObjectName('nav')
            t_cur = palette(self.controller.settings['theme'])
            is_active = index == self.controller.session_index
            button.setIcon(icon('chat', t_cur['badge_text'] if is_active else t_cur['muted']))
            button.setFixedHeight(38)
            button.setToolTip(title)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setCheckable(True)
            button.setChecked(is_active)
            button.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            button.customContextMenuRequested.connect(lambda pos, i=index, b=button: self._session_menu(i, b.mapToGlobal(pos)))
            button.clicked.connect(lambda checked, i=index: self.controller.open_session(i))
            self.sessions_layout.insertWidget(self.sessions_layout.count() - 1, button)

    def _session_menu(self, index, global_pos):
        menu = QMenu(self)
        polish_menu(menu, self.controller.settings['theme'])
        menu.addAction('重命名', lambda: self._rename_session(index))
        menu.addAction('删除对话', lambda: self.controller.delete_session(index))
        menu.exec(global_pos)

    def _rename_session(self, index):
        cur = self.controller.sessions[index].get('title', '新对话')
        text, ok = QInputDialog.getText(self, '重命名对话', '新名称：', text=cur)
        if ok and text.strip():
            self.controller.rename_session(index, text.strip())

    def reload_records(self):
        self.clear_session()
        for record in self.controller.records:
            self.add_turn(record)
            if record.get('result'):
                self.complete_turn(record['result'])
        self.refresh_sessions()

    def add_turn(self, record):
        self.empty.hide()
        turn_idx = len(self.cards)
        theme = self.controller.settings['theme']

        q_wrap = QWidget()
        q_wrap.setObjectName('bubbleRow')
        q_wrap.setStyleSheet('QWidget#bubbleRow {background:transparent;}')
        ql = QHBoxLayout(q_wrap)
        ql.setContentsMargins(0, 0, 0, 0)
        ql.addStretch(1)
        question = MessageCard('你', record['question'] or '图片', record.get('image'), turn_index=turn_idx, theme_key=theme)
        question.setMaximumWidth(560)
        question.setMinimumWidth(140)
        question.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        question.editRequested.connect(self.controller.edit_and_resend)
        ql.addWidget(question, 0)

        reply = MessageCard(APP_NAME, '…', turn_index=turn_idx, theme_key=theme)
        reply.copy.setEnabled(False)
        reply.raw = ''
        reply.regenerateRequested.connect(self.controller.regenerate_last)
        reply.cloudRegenerateRequested.connect(lambda: self.controller.regenerate_last(force_route='cloud'))
        if record.get('thinking'):
            reply.append_think(record['thinking'])
        for tr in record.get('traces') or []:
            reply.add_trace(tr)
        if record.get('partial'):
            reply.append(record['partial'])

        self.messages_layout.insertWidget(self.messages_layout.count() - 1, q_wrap)
        self.messages_layout.insertWidget(self.messages_layout.count() - 1, reply)
        self.cards.append((question, reply))
        self.wrappers.append((q_wrap, reply))
        self.refresh_sessions()
        self.scroll_bottom()

    def append_think(self, chunk):
        if self.cards:
            self.cards[-1][1].append_think(chunk)

    def add_trace(self, trace):
        if self.cards:
            self.cards[-1][1].add_trace(trace)

    def append_token(self, token):
        if not self.cards:
            return
        at_bottom = self.scroll.verticalScrollBar().value() >= self.scroll.verticalScrollBar().maximum() - 45
        self.cards[-1][1].append(token)
        if at_bottom:
            self.scroll_bottom()

    def complete_turn(self, result):
        if self.cards:
            self.cards[-1][1].complete(result)
            self.scroll_bottom()

    def scroll_bottom(self):
        QTimer.singleShot(0, self, lambda: self.scroll.verticalScrollBar().setValue(self.scroll.verticalScrollBar().maximum()))

    def set_busy(self, busy):
        self.send.setEnabled(not busy)
        self.paste.setEnabled(not busy)
        self.stop_button.setVisible(busy)
        self.stop_button.setEnabled(busy)

    def submit(self):
        if self.controller.busy:
            return
        question = self.input.toPlainText().strip()
        if not question and not self.attached:
            return
        self.controller.settings['course'] = '全部课程' if self.course.currentText() in ('', '全部资料') else self.course.currentText()
        if self.controller.run_question(
            question, self.attached, self.mode.currentData(), self.previous.isChecked(), compact=False
        ):
            self.input.clear()
            self.clear_image()

    def handle_dropped_files(self, paths):
        img_exts = {'.png', '.jpg', '.jpeg'}
        for p_str in paths:
            p = Path(p_str)
            if p.suffix.lower() in img_exts:
                try:
                    from .ocr import image_bytes
                    self.attached = image_bytes(p.read_bytes(), self.controller.settings['image_edge'])
                    self.attachment.setText(f'已添加图片：{p.name}  ×')
                    self.attachment.show()
                except Exception:
                    self.status.setText('图片暂时无法打开。')
                return
            if p.suffix.lower() in SUPPORTED:
                self.controller.show_library()
                return

    def paste_image(self):
        image = self.controller.clipboard_image()
        if image:
            self.attached = image
            self.attachment.setText('已添加图片  ×')
            self.attachment.show()
        else:
            self.status.setText('先复制一张图片，再点这里粘贴。')

    def attach_image(self, image):
        try:
            self.attached = self.controller.encode_qimage(image)
            self.attachment.setText('已添加图片  ×')
            self.attachment.show()
        except Exception:
            self.status.setText('这张图片暂时无法打开。')

    def clear_image(self):
        self.attached = None
        self.attachment.hide()

    def clear_session(self):
        for q_card, r_card in self.cards:
            q_card._render_timer.stop()
            r_card._render_timer.stop()
        for pair in self.wrappers:
            for w in pair:
                self.messages_layout.removeWidget(w)
                w.deleteLater()
        self.cards = []
        self.wrappers = []
        self.empty.show()
        self.input.clear()
        self.clear_image()

    def export(self):
        path, _ = QFileDialog.getSaveFileName(self, '导出对话', APP_NAME + '-对话.md', 'Markdown (*.md);;文本 (*.txt)')
        if not path:
            return
        blocks = ['# ' + APP_NAME + ' 对话\n']
        for record in self.controller.records:
            blocks.append('## 你\n' + (record['question'] or '（图片未导出）'))
            if record.get('result'):
                blocks.append('## ' + APP_NAME + '\n' + record['result']['answer'])
        Path(path).write_text('\n\n'.join(blocks), encoding='utf-8')
        self.status.setText('已导出。')

    def save_geometry(self):
        if self.isVisible() and not self.isMaximized() and not self.isMinimized():
            self.controller.settings.update(
                chat_x=self.x(), chat_y=self.y(), chat_width=self.width(), chat_height=self.height()
            )
            self.controller.persist()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, 'geometry_timer'):
            self.geometry_timer.start(350)

    def moveEvent(self, event):
        super().moveEvent(event)
        if hasattr(self, 'geometry_timer'):
            self.geometry_timer.start(350)

    def closeEvent(self, event):
        if getattr(self.controller, 'quitting', False):
            event.accept()
            return
        if self.controller.settings.get('close_to_tray', False) or self.controller.isVisible():
            self.hide()
            self.controller.hide()
            event.ignore()
            return
        event.accept()
        self.controller.quit_app()
