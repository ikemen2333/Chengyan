"""Zero-dimming screen region selector and silent repeat-region grabber."""
from PySide6.QtCore import Qt, QRect, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget


def crop_pixmap_logical(pixmap, logical_rect):
    """Crop a screen QPixmap using logical screen-local coordinates, respecting HiDPI scaling."""
    if pixmap is None or pixmap.isNull() or logical_rect is None:
        return None
    norm = logical_rect.normalized()
    if norm.width() < 8 or norm.height() < 8:
        return None
    dpr = float(pixmap.devicePixelRatio() or 1.0)
    x = max(0, int(round(norm.x() * dpr)))
    y = max(0, int(round(norm.y() * dpr)))
    w = min(pixmap.width() - x, int(round(norm.width() * dpr)))
    h = min(pixmap.height() - y, int(round(norm.height() * dpr)))
    if w < 8 or h < 8:
        return None
    cropped = pixmap.copy(x, y, w, h)
    if cropped.isNull():
        return None
    return cropped.toImage()


def grab_screen_region(screen, logical_rect):
    """Silently capture a previously chosen screen region without overlays or screen dimming."""
    if screen is None or logical_rect is None:
        return None
    pixmap = screen.grabWindow(0)
    return crop_pixmap_logical(pixmap, logical_rect)


class RegionCaptureOverlay(QWidget):
    """Completely transparent overlay for region snips with zero screen dimming."""

    captured = Signal(object, object)
    cancelled = Signal()

    def __init__(self, screen, pixmap, parent=None):
        super().__init__(
            parent,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.screen_name = screen.name() if screen is not None else ''
        self._pixmap = pixmap
        self._origin = None
        self._current = None
        self.setCursor(Qt.CursorShape.CrossCursor)
        if screen is not None:
            self.setGeometry(screen.geometry())

    def _selected_rect(self):
        if self._origin is None or self._current is None:
            return QRect()
        return QRect(self._origin, self._current).normalized()

    def paintEvent(self, event):
        painter = QPainter(self)
        # Keep alpha=1 across the desktop so mouse events hit without dimming the screen.
        painter.fillRect(self.rect(), QColor(0, 0, 0, 1))
        rect = self._selected_rect()
        if rect.width() >= 4 and rect.height() >= 4:
            pen = QPen(QColor(115, 122, 134, 155), 1, Qt.PenStyle.DashLine)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(rect.adjusted(0, 0, -1, -1))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.RightButton:
            self._abort()
            return
        if event.button() == Qt.MouseButton.LeftButton:
            self._origin = event.position().toPoint()
            self._current = self._origin
            self.update()

    def mouseMoveEvent(self, event):
        if self._origin is not None:
            self._current = event.position().toPoint()
            self.update()

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton or self._origin is None:
            return
        self._current = event.position().toPoint()
        rect = self._selected_rect()
        self._origin = None
        self._current = None
        self.hide()
        if rect.width() >= 12 and rect.height() >= 12:
            img = crop_pixmap_logical(self._pixmap, rect)
            if img is not None:
                self.captured.emit(img, rect)
                self.close()
                return
        self.cancelled.emit()
        self.close()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self._abort()
            return
        super().keyPressEvent(event)

    def _abort(self):
        self._origin = None
        self._current = None
        self.hide()
        self.cancelled.emit()
        self.close()
