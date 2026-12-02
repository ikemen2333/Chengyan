"""Custom flagship UI widgets: ModernComboBox, ThemeCard, Switch, MiniPromptInput, SingleLineView, Worker."""
import re
import threading
import time
from PySide6.QtCore import Qt, QThread, Signal, QPoint, QPointF, QRectF, QSize, QEvent
from PySide6.QtGui import QPainter, QTextLayout, QTextOption, QColor, QPen, QFont, QPainterPath
from PySide6.QtWidgets import (
    QWidget, QCheckBox, QComboBox, QPushButton, QFrame, QVBoxLayout, QHBoxLayout,
    QScrollArea, QApplication, QSizePolicy, QLineEdit,
)
from .transport import Cancelled, CancelToken


class Worker(QThread):
    token = Signal(str)
    think = Signal(str)
    trace = Signal(object)
    status = Signal(str)
    result = Signal(object)
    failed = Signal(str)

    def __init__(self, task, parent=None):
        super().__init__(parent)
        self.task = task
        self.cancel = CancelToken()

    def run(self):
        try:
            self.result.emit(self.task(self))
        except Cancelled:
            self.failed.emit('已停止')
        except Exception as exc:
            self.failed.emit(str(exc))


def app_icon():
    from .design import brand_icon
    return brand_icon()


class Switch(QCheckBox):
    """Apple/iOS-style toggle switch supporting both labeled and standalone right-aligned rows."""

    def __init__(self, text='', parent=None):
        super().__init__(text, parent)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.setMinimumHeight(34)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.toggled.connect(lambda _: self.update())

    def sizeHint(self):
        txt = self.text().strip()
        if not txt:
            return QSize(44, 34)
        return QSize(self.fontMetrics().horizontalAdvance(txt) + 58, 34)

    def minimumSizeHint(self):
        return self.sizeHint()

    def hitButton(self, point):
        return self.rect().contains(point)

    def enterEvent(self, event):
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event):
        from .design import palette
        t = palette(QApplication.instance().property('uiTheme') or 'cloud')
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        has_text = bool(self.text().strip())
        track_w, track_h = 38.0, 21.0
        tx = 2.0 if has_text else (self.width() - track_w) / 2.0
        ty = (self.height() - track_h) / 2.0

        p.setPen(Qt.PenStyle.NoPen)
        if self.isChecked():
            track_col = QColor(t['accent'])
        else:
            track_col = QColor(t['hover'] if self.underMouse() else t['line'])
        p.setBrush(track_col)
        p.drawRoundedRect(QRectF(tx, ty, track_w, track_h), track_h / 2.0, track_h / 2.0)

        # Subtle thumb shadow halo + crisp 17px white thumb
        thumb_d = 17.0
        thumb_x = tx + (track_w - thumb_d - 2.0 if self.isChecked() else 2.0)
        thumb_y = ty + 2.0
        p.setBrush(QColor(0, 0, 0, 28))
        p.drawEllipse(QRectF(thumb_x, thumb_y + 0.7, thumb_d, thumb_d))
        p.setBrush(QColor('#ffffff'))
        p.drawEllipse(QRectF(thumb_x, thumb_y, thumb_d, thumb_d))

        if has_text:
            p.setPen(QColor(t['text'] if self.isEnabled() else t['muted']))
            p.setFont(self.font())
            p.drawText(
                QRectF(tx + track_w + 10.0, 0, max(0.0, self.width() - tx - track_w - 10.0), self.height()),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                self.text(),
            )


class _ModernComboPopup(QFrame):
    """Frameless, translucent, rounded floating dropdown menu matching macOS/Material 3."""

    def __init__(self, combo):
        super().__init__(combo, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint | Qt.WindowType.NoDropShadowWindowHint)
        self.combo = combo
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._margin = 8
        self._option_buttons = []

        outer = QVBoxLayout(self)
        outer.setContentsMargins(self._margin, self._margin, self._margin, self._margin)
        outer.setSpacing(0)

        self._scroll = QScrollArea(self)
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setStyleSheet('QScrollArea {background:transparent;border:0;}')

        self._container = QWidget()
        self._container.setStyleSheet('background:transparent;')
        self._list_lay = QVBoxLayout(self._container)
        self._list_lay.setContentsMargins(6, 6, 6, 6)
        self._list_lay.setSpacing(2)
        self._scroll.setWidget(self._container)
        outer.addWidget(self._scroll)

    def rebuild(self):
        from .design import palette, icon
        theme_key = QApplication.instance().property('uiTheme') or 'cloud'
        t = palette(theme_key)
        self._theme = t

        while self._list_lay.count():
            item = self._list_lay.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._option_buttons = []

        cur = self.combo.currentIndex()
        row_h = 32
        for idx in range(self.combo.count()):
            text = self.combo.itemText(idx)
            selected = idx == cur
            btn = QPushButton(self._container)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFixedHeight(row_h)
            btn.setFlat(True)
            btn.setProperty('idx', idx)

            bl = QHBoxLayout(btn)
            bl.setContentsMargins(10, 0, 10, 0)
            bl.setSpacing(8)
            from PySide6.QtWidgets import QLabel
            lbl = QLabel(text, btn)
            lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            lbl.setStyleSheet(
                f"color:{t['text']};"
                f"font-size:13px;font-weight:{'600' if selected else '500'};background:transparent;"
            )
            bl.addWidget(lbl, 1)
            if selected:
                chk = QLabel(btn)
                chk.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                chk.setPixmap(icon('check', t['text']).pixmap(14, 14))
                chk.setStyleSheet('background:transparent;')
                bl.addWidget(chk, 0)

            bg_sel = t['soft'] if selected else 'transparent'
            btn.setStyleSheet(
                f"QPushButton {{background:{bg_sel};border:0;border-radius:7px;padding:0;text-align:left;}}"
                f"QPushButton:hover {{background:{t['hover']};}}"
            )
            btn.clicked.connect(lambda _=False, i=idx: self._choose(i))
            self._list_lay.addWidget(btn)
            self._option_buttons.append(btn)

        count = max(1, self.combo.count())
        visible_rows = min(count, 7)
        content_h = visible_rows * row_h + max(0, visible_rows - 1) * 2 + 12
        max_text_w = max((self.fontMetrics().horizontalAdvance(self.combo.itemText(i)) for i in range(self.combo.count())), default=100)
        card_w = max(self.combo.width(), max_text_w + 56, 150)
        card_w = min(card_w, 380)
        self._scroll.setFixedSize(card_w, content_h)
        self.setFixedSize(card_w + self._margin * 2, content_h + self._margin * 2)

    def _choose(self, idx):
        self.combo.setCurrentIndex(idx)
        self.hide()

    def keyPressEvent(self, event):
        key = event.key()
        if key == Qt.Key.Key_Escape:
            self.hide()
            return
        cur = self.combo.currentIndex()
        if key == Qt.Key.Key_Down and cur < self.combo.count() - 1:
            self.combo.setCurrentIndex(cur + 1)
            self.rebuild()
            return
        if key == Qt.Key.Key_Up and cur > 0:
            self.combo.setCurrentIndex(cur - 1)
            self.rebuild()
            return
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.hide()
            return
        super().keyPressEvent(event)

    def hideEvent(self, event):
        self.combo._popup_open = False
        self.combo._closed_at = time.monotonic()
        self.combo.update()
        super().hideEvent(event)

    def paintEvent(self, event):
        from .design import palette
        t = getattr(self, '_theme', None) or palette(QApplication.instance().property('uiTheme') or 'cloud')
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        m = self._margin
        card_rect = QRectF(m, m, self.width() - m * 2, self.height() - m * 2)

        # Clean subtle ambient shadow behind floating menu card
        for expand, alpha in ((2.5, 9), (1.0, 15)):
            sc = QColor(0, 0, 0, min(55, alpha + (14 if t['name'] == '夜色' else 0)))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(sc)
            p.drawRoundedRect(card_rect.adjusted(-expand, -expand + 1.5, expand, expand + 2.5), 11.5, 11.5)

        p.setPen(QPen(QColor(t['line']), 1.0))
        p.setBrush(QColor(t['surface']))
        p.drawRoundedRect(card_rect, 10.0, 10.0)


class ModernComboBox(QComboBox):
    """Bespoke Apple/Google dropdown control with vector chevron and frameless floating menu."""

    def __init__(self, parent=None, variant='input'):
        super().__init__(parent)
        self.variant = variant
        self._popup = None
        self._popup_open = False
        self._closed_at = 0.0
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(28 if variant == 'pill' else 32)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)

    def sizeHint(self):
        fm = self.fontMetrics()
        texts = [self.itemText(i) for i in range(self.count())] + [self.currentText(), '选择']
        max_w = max(fm.horizontalAdvance(s) for s in texts)
        pad = 34 if self.variant == 'ghost' else 42
        w = max_w + pad
        if self.minimumWidth() > 0:
            w = max(w, self.minimumWidth())
        return QSize(w, 28 if self.variant == 'pill' else 32)

    def enterEvent(self, event):
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            if not self.isEnabled() or self.count() == 0:
                return
            if self._popup_open or (time.monotonic() - self._closed_at) < 0.18:
                self.hidePopup()
                return
            self.showPopup()
            return
        super().mousePressEvent(event)

    def showPopup(self):
        if self.count() == 0:
            return
        if self._popup is None:
            self._popup = _ModernComboPopup(self)
        self._popup.rebuild()
        m = self._popup._margin
        below = self.mapToGlobal(QPoint(0, self.height() + 4))
        x = below.x() - m
        y = below.y() - m

        screen = QApplication.screenAt(below) or QApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            if y + self._popup.height() > avail.bottom() - 4:
                above = self.mapToGlobal(QPoint(0, -4))
                y = above.y() - self._popup.height() + m
            x = max(avail.left() + 4 - m, min(x, avail.right() - self._popup.width() + m - 4))
            y = max(avail.top() + 4 - m, y)

        self._popup.move(x, y)
        self._popup_open = True
        self.update()
        self._popup.show()
        self._popup.raise_()

    def hidePopup(self):
        if self._popup is not None and self._popup.isVisible():
            self._popup.hide()
        self._popup_open = False
        self.update()

    def paintEvent(self, event):
        from .design import palette
        t = palette(QApplication.instance().property('uiTheme') or 'cloud')
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        rect = QRectF(self.rect()).adjusted(0.75, 0.75, -0.75, -0.75)
        hovered = self.underMouse() and self.isEnabled()
        active = self._popup_open or self.hasFocus()

        if self.variant == 'ghost':
            bg = QColor(t['soft']) if (hovered or self._popup_open) else QColor(0, 0, 0, 0)
            pen = Qt.PenStyle.NoPen
        elif self.variant == 'pill':
            bg = QColor(t['hover'] if (hovered or self._popup_open) else t['soft'])
            pen = QPen(QColor(t['muted'] if self._popup_open else t['line_subtle']), 1.0)
        else:
            bg = QColor(t['surface'] if self._popup_open else (t['hover'] if hovered else t['soft']))
            pen = QPen(QColor(t['muted'] if active else t['line_subtle']), 1.1 if active else 1.0)

        p.setPen(pen)
        p.setBrush(bg)
        p.drawRoundedRect(rect, 9.0 if self.variant == 'pill' else 10.0, 9.0 if self.variant == 'pill' else 10.0)

        font = QFont(self.font())
        if self.variant == 'ghost':
            font.setPixelSize(14)
            font.setWeight(QFont.Weight.DemiBold)
            left_pad = 8
        elif self.variant == 'pill':
            font.setPixelSize(12)
            font.setWeight(QFont.Weight.Medium)
            left_pad = 10
        else:
            font.setPixelSize(13)
            font.setWeight(QFont.Weight.Medium)
            left_pad = 12
        p.setFont(font)

        fm = p.fontMetrics()
        text_rect = QRectF(left_pad, 0, max(10.0, self.width() - left_pad - 24), self.height())
        elided = fm.elidedText(self.currentText(), Qt.TextElideMode.ElideRight, int(text_rect.width()))
        p.setPen(QColor(t['text'] if self.isEnabled() else t['muted']))
        p.drawText(text_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, elided)

        # Anti-aliased geometric chevron
        cx = self.width() - 14.0
        cy = self.height() / 2.0
        chev_col = QColor(t['text'] if self._popup_open else t['muted'])
        p.setPen(QPen(chev_col, 1.65, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.setBrush(Qt.BrushStyle.NoBrush)
        if self._popup_open:
            p.drawPolyline([QPointF(cx - 4.0, cy + 2.0), QPointF(cx, cy - 2.0), QPointF(cx + 4.0, cy + 2.0)])
        else:
            p.drawPolyline([QPointF(cx - 4.0, cy - 2.0), QPointF(cx, cy + 2.0), QPointF(cx + 4.0, cy - 2.0)])


class ThemeCard(QPushButton):
    """Visual miniature app preview card for choosing themes in Preferences."""

    def __init__(self, theme_key, parent=None):
        super().__init__(parent)
        self.theme_key = theme_key
        self.setCheckable(True)
        self.setMinimumSize(112, 86)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        from .design import palette
        self.setText(palette(theme_key)['name'])

    def enterEvent(self, event):
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event):
        from .design import palette
        card_t = palette(self.theme_key)
        active_t = palette(QApplication.instance().property('uiTheme') or 'cloud')
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        rect = QRectF(1.5, 1.5, self.width() - 3, self.height() - 3)
        checked = self.isChecked()
        border_col = active_t['ink_btn'] if checked else (active_t['muted'] if self.underMouse() else active_t['line'])
        p.setPen(QPen(QColor(border_col), 1.6 if checked else 1.0))
        p.setBrush(QColor(active_t['surface']))
        p.drawRoundedRect(rect, 11.0, 11.0)

        # Mini app window preview in top 56px
        prev = QRectF(8, 8, self.width() - 16, self.height() - 34)
        p.setPen(QPen(QColor(card_t['line']), 0.8))
        p.setBrush(QColor(card_t['window']))
        p.drawRoundedRect(prev, 6.0, 6.0)

        # Mini sidebar strip
        side_w = max(18.0, prev.width() * 0.28)
        clip = QPainterPath()
        clip.addRoundedRect(prev, 6.0, 6.0)
        p.save()
        p.setClipPath(clip)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(card_t['side']))
        p.drawRect(QRectF(prev.left(), prev.top(), side_w, prev.height()))

        # Mini chat elements inside preview
        cx = prev.left() + side_w + 7
        cw = prev.right() - cx - 7
        p.setBrush(QColor(card_t['user']))
        p.drawRoundedRect(QRectF(cx + cw * 0.35, prev.top() + 8, cw * 0.65, 9), 4, 4)
        p.setBrush(QColor(card_t['muted']))
        p.drawRoundedRect(QRectF(cx, prev.top() + 23, cw * 0.78, 5), 2.5, 2.5)
        p.drawRoundedRect(QRectF(cx, prev.top() + 32, cw * 0.54, 5), 2.5, 2.5)
        p.setBrush(QColor(card_t['ink_btn']))
        p.drawEllipse(QPointF(prev.right() - 10, prev.bottom() - 9), 4.0, 4.0)
        p.restore()

        # Checkmark badge when selected
        if checked:
            bx, by = self.width() - 15.0, 13.0
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(active_t['ink_btn']))
            p.drawEllipse(QPointF(bx, by), 7.5, 7.5)
            p.setPen(QPen(QColor(active_t['ink_btn_text']), 1.7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.drawPolyline([QPointF(bx - 3.2, by + 0.2), QPointF(bx - 0.7, by + 2.7), QPointF(bx + 3.5, by - 2.3)])

        # Theme label at bottom
        f = QFont(self.font())
        f.setPixelSize(12)
        f.setWeight(QFont.Weight.DemiBold if checked else QFont.Weight.Medium)
        p.setFont(f)
        p.setPen(QColor(active_t['accent'] if checked else active_t['text']))
        p.drawText(
            QRectF(4, self.height() - 24, self.width() - 8, 20),
            Qt.AlignmentFlag.AlignCenter,
            card_t['name'],
        )


class MiniPromptInput(QLineEdit):
    """Single-line unobtrusive prompt input for the floating mini-chat bar.
    Supports Enter to send, Ctrl+V image paste, Up/Down prompt history, and Escape to hide."""
    submitted = Signal()
    imagePasted = Signal(object)
    escapePressed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._history = []
        self._hist_idx = -1
        self._draft = ''
        self.setFrame(False)
        self.setPlaceholderText('问点什么，Enter 发送 · Ctrl+V 贴图…')

    def remember(self, text):
        text = text.strip()
        if text and (not self._history or self._history[-1] != text):
            self._history.append(text)
            if len(self._history) > 30:
                self._history.pop(0)
        self._hist_idx = -1
        self._draft = ''

    def keyPressEvent(self, event):
        key = event.key()
        mods = event.modifiers()
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.submitted.emit()
            return
        if key == Qt.Key.Key_Escape:
            self.escapePressed.emit()
            return
        if key == Qt.Key.Key_V and (mods & Qt.KeyboardModifier.ControlModifier):
            cb = QApplication.clipboard()
            if cb.mimeData().hasImage():
                self.imagePasted.emit(cb.image())
                return
        if key == Qt.Key.Key_Up and self._history:
            if self._hist_idx == -1:
                self._draft = self.text()
                self._hist_idx = len(self._history) - 1
            elif self._hist_idx > 0:
                self._hist_idx -= 1
            self.setText(self._history[self._hist_idx])
            self.setCursorPosition(len(self.text()))
            return
        if key == Qt.Key.Key_Down and self._hist_idx != -1:
            if self._hist_idx < len(self._history) - 1:
                self._hist_idx += 1
                self.setText(self._history[self._hist_idx])
            else:
                self._hist_idx = -1
                self.setText(self._draft)
            self.setCursorPosition(len(self.text()))
            return
        super().keyPressEvent(event)


class GripHandle(QWidget):
    """Minimal, pixel-crisp 2x3 dot grip drawn smoothly (replaces jagged unicode braille)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.dot_color = QColor('#8892a4')
        self.setFixedSize(14, 24)
        self.setCursor(Qt.CursorShape.SizeAllCursor)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = QColor(self.dot_color)
        c.setAlpha(150)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        cx = self.width() / 2.0
        cy = self.height() / 2.0
        for dx in (-2.2, 2.2):
            for dy in (-4.4, 0.0, 4.4):
                p.drawEllipse(QPointF(cx + dx, cy + dy), 1.05, 1.05)


class SingleLineView(QWidget):
    """Exact N-line painted answer reader (1, 2, or auto-fit N lines on vertical resize):
    partial adjacent rows are never clipped in."""
    positionChanged = Signal(int, int)
    zoomRequested = Signal(int)
    activated = Signal()

    def __init__(self, parent=None, visible_lines=1):
        super().__init__(parent)
        self._text = ''
        self.lines = ['']
        self.row = 0
        self.visible_lines = max(1, int(visible_lines))
        self.follow = True
        self.wheel_remainder = 0
        self.foreground = QColor('#252b38')
        self.is_whisper = False
        self.setMinimumWidth(40)
        self.setAccessibleName('单行回答阅读器')

    def set_visible_lines(self, count):
        count = max(1, min(12, int(count)))
        if self.visible_lines != count:
            self.visible_lines = count
            self.row = min(self.row, self.max_row())
            self.update()
            self.notify_position()

    def max_row(self):
        return max(0, len(self.lines) - self.visible_lines)

    def toPlainText(self):
        return self._text

    def setPlainText(self, text):
        self._text = str(text)
        self.row = 0
        self.follow = True
        self.reflow()
        self.setAccessibleDescription(self._text)

    def clear(self):
        self.setPlainText('')

    def add_token(self, token):
        old = self.row
        self._text += token
        self.reflow()
        self.row = self.max_row() if self.follow else min(old, self.max_row())
        self.update()
        self.notify_position()

    def finish(self, text):
        self.setPlainText(text)
        self.follow = False
        self.row = 0
        self.update()
        self.notify_position()

    _BARE_HEADER_RE = re.compile(
        r'^(?:(?:the\s+)?(?:correct|final|key)\s+answer|answer|result|正确答案|参考答案|最终答案|答案|结论)\s*[:：]?\s*$',
        re.I,
    )
    _INLINE_PREFIX_RE = re.compile(
        r'^(?:(?:the\s+)?(?:correct|final|key)\s+answer\s*(?:is\s+|[:：]\s*)|(?:answer|result|正确答案|参考答案|最终答案|答案|结论)\s*[:：]\s*)',
        re.I,
    )

    def reflow(self):
        clean = self._text.replace('**', '').replace('`', '')
        clean = re.sub(r'^#{1,6}\s*', '', clean, flags=re.MULTILINE)
        clean = clean.replace('$$', '$')
        width = max(20, self.width() - 4)
        paragraphs = []
        for idx_p, raw_para in enumerate(clean.splitlines()):
            para = raw_para.strip()
            if not para:
                continue
            if not paragraphs and self._BARE_HEADER_RE.match(para):
                continue
            if not paragraphs:
                stripped = self._INLINE_PREFIX_RE.sub('', para).strip()
                para = stripped or para
            paragraphs.append(para)
        result = []
        for paragraph in paragraphs:
            layout = QTextLayout(paragraph, self.font())
            option = QTextOption()
            option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
            layout.setTextOption(option)
            layout.beginLayout()
            while True:
                line = layout.createLine()
                if not line.isValid():
                    break
                line.setLineWidth(width)
                result.append(paragraph[line.textStart():line.textStart() + line.textLength()])
            layout.endLayout()
        self.lines = result or ['']
        self.row = min(self.row, self.max_row())
        self.update()
        self.notify_position()

    def notify_position(self):
        total = len(self.lines)
        shown = min(total, self.row + self.visible_lines)
        self.positionChanged.emit(self.row + 1 if self.visible_lines == 1 else shown, total)

    def resizeEvent(self, event):
        self.reflow()
        super().resizeEvent(event)

    def changeEvent(self, event):
        if event.type() == QEvent.Type.FontChange:
            self.reflow()
        super().changeEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setClipRect(self.rect())
        pen_color = QColor(self.foreground)
        if self.is_whisper:
            pen_color.setAlpha(105)
        painter.setPen(pen_color)
        painter.setFont(self.font())
        if self.visible_lines == 1:
            painter.drawText(
                QRectF(2, 0, max(1, self.width() - 4), self.height()),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextSingleLine,
                self.lines[self.row],
            )
            return
        pad = 4.0
        line_h = max(20.0, self.fontMetrics().height() + 5.0)
        fit_rows = max(1, min(self.visible_lines, int((self.height() - pad * 2) // line_h) or 1))
        for idx in range(fit_rows):
            line_idx = self.row + idx
            if line_idx >= len(self.lines):
                break
            painter.drawText(
                QRectF(2, pad + idx * line_h, max(1, self.width() - 4), line_h),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextSingleLine,
                self.lines[line_idx],
            )

    def wheelEvent(self, event):
        delta = event.angleDelta().y() or event.pixelDelta().y() * 4
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.zoomRequested.emit(1 if delta > 0 else -1)
            event.accept()
            return
        self.wheel_remainder += delta
        steps = int(self.wheel_remainder / 120)
        if steps:
            self.wheel_remainder -= steps * 120
            self.row = max(0, min(self.max_row(), self.row - steps))
            self.follow = False
            self.update()
            self.notify_position()
        event.accept()

    def mouseDoubleClickEvent(self, event):
        self.activated.emit()
