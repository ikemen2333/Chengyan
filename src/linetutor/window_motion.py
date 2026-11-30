"""Direct dragging, all-edge resizing, and clean click-vs-drag detection for a frameless bar."""
from PySide6.QtCore import QObject, QEvent, Qt, QRect, Signal


class WindowMotion(QObject):
    finished = Signal()
    clicked = Signal(object)

    def __init__(self, window, drag_widgets):
        super().__init__(window)
        self.window = window
        self.drag_widgets = set(drag_widgets)
        self.operation = None
        self.origin = None
        self.geometry = None
        self._moved = False
        self._pressed_widget = None
        for widget in [window, *drag_widgets]:
            widget.setMouseTracking(True)
            widget.installEventFilter(self)

    def edges(self, point):
        w = self.window
        margin = 8
        return (
            point.x() < margin,
            point.x() >= w.width() - margin,
            point.y() < margin,
            point.y() >= w.height() - margin,
        )

    def eventFilter(self, watched, event):
        kind = event.type()
        if kind not in (
            QEvent.Type.MouseMove,
            QEvent.Type.MouseButtonPress,
            QEvent.Type.MouseButtonRelease,
            QEvent.Type.Leave,
        ):
            return False
        if kind == QEvent.Type.Leave:
            if self.operation is None:
                watched.unsetCursor()
            return False
        point = self.window.mapFromGlobal(event.globalPosition().toPoint())
        edges = self.edges(point)
        if kind == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
            if any(edges):
                self.operation = edges
            elif watched in self.drag_widgets or watched is self.window:
                self.operation = 'move'
            else:
                return False
            self.origin = event.globalPosition().toPoint()
            self.geometry = QRect(self.window.geometry())
            self._moved = False
            self._pressed_widget = watched
            watched.grabMouse()
            return True
        if kind == QEvent.Type.MouseButtonRelease and self.operation is not None:
            op = self.operation
            was_moved = self._moved
            target = self._pressed_widget
            watched.releaseMouse()
            self.operation = None
            self._pressed_widget = None
            if op == 'move' and not was_moved:
                self.clicked.emit(target)
            else:
                self.finished.emit()
            return True
        if kind == QEvent.Type.MouseMove:
            if self.operation is not None:
                delta = event.globalPosition().toPoint() - self.origin
                if abs(delta.x()) >= 4 or abs(delta.y()) >= 4:
                    self._moved = True
                if not self._moved and self.operation == 'move':
                    return True
                r = QRect(self.geometry)
                if self.operation == 'move':
                    r.moveTopLeft(r.topLeft() + delta)
                else:
                    left, right, top, bottom = self.operation
                    w = self.window
                    if left:
                        r.setLeft(min(r.right() - w.minimumWidth() + 1, r.left() + delta.x()))
                    if right:
                        r.setRight(max(r.left() + w.minimumWidth() - 1, r.right() + delta.x()))
                    if top:
                        r.setTop(min(r.bottom() - w.minimumHeight() + 1, r.top() + delta.y()))
                    if bottom:
                        r.setBottom(max(r.top() + w.minimumHeight() - 1, r.bottom() + delta.y()))
                    if r.width() > w.maximumWidth():
                        r.setWidth(w.maximumWidth())
                    if r.height() > w.maximumHeight():
                        r.setHeight(w.maximumHeight())
                self.window.setGeometry(r)
                return True
            left, right, top, bottom = edges
            cursor = Qt.CursorShape.ArrowCursor
            if (left and top) or (right and bottom):
                cursor = Qt.CursorShape.SizeFDiagCursor
            elif (left and bottom) or (right and top):
                cursor = Qt.CursorShape.SizeBDiagCursor
            elif left or right:
                cursor = Qt.CursorShape.SizeHorCursor
            elif top or bottom:
                cursor = Qt.CursorShape.SizeVerCursor
            elif watched in self.drag_widgets:
                cursor = Qt.CursorShape.SizeAllCursor
            watched.setCursor(cursor)
        return False
