"""Shared visual tokens, Apple/Google calibrated palettes, soft shadows, and crisp vector icons."""
from PySide6.QtCore import Qt, QRectF, QPointF, QObject, QEvent
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap, QLinearGradient
from PySide6.QtWidgets import QGraphicsDropShadowEffect

APP_NAME = '澄言'
VERSION = '0.6.1'

THEMES = {
    'cloud': {
        'name': '云白',
        'window': '#fcfcfa',
        'canvas_alt': '#f4f4f1',
        'side': '#f5f5f2',
        'surface': '#ffffff',
        'soft': '#efefec',
        'hover': '#e7e7e3',
        'composer_bg': '#ffffff',
        'composer_focus': '#ffffff',
        'text': '#18181b',
        'text2': '#3f3f46',
        'muted': '#71717a',
        'line': '#e4e4e0',
        'line_subtle': '#ededeb',
        'accent': '#3f5f8a',
        'accent_hover': '#2f4b72',
        'accent_text': '#ffffff',
        'ink_btn': '#18181b',
        'ink_btn_hover': '#27272a',
        'ink_btn_text': '#ffffff',
        'user': '#efefec',
        'danger': '#dc2626',
        'badge_bg': '#efefec',
        'badge_text': '#3f3f46',
        'shadow_alpha': 14,
    },
    'sand': {
        'name': '暖砂',
        'window': '#fdfbf7',
        'canvas_alt': '#efe9df',
        'side': '#f4eee4',
        'surface': '#fffefa',
        'soft': '#ece5da',
        'hover': '#e2d8c9',
        'composer_bg': '#f5f0e7',
        'composer_focus': '#fffefa',
        'text': '#2c2722',
        'text2': '#524a40',
        'muted': '#82786a',
        'line': '#dfd5c6',
        'line_subtle': '#ebe4d8',
        'accent': '#9c6334',
        'accent_hover': '#845127',
        'accent_text': '#ffffff',
        'ink_btn': '#2c2722',
        'ink_btn_hover': '#3f3831',
        'ink_btn_text': '#ffffff',
        'user': '#f2e4d2',
        'danger': '#c8372d',
        'badge_bg': '#ede5d9',
        'badge_text': '#524a40',
        'shadow_alpha': 14,
    },
    'sage': {
        'name': '青雾',
        'window': '#fbfdfc',
        'canvas_alt': '#e8f0ec',
        'side': '#eef5f1',
        'surface': '#ffffff',
        'soft': '#e6f0eb',
        'hover': '#dae8e1',
        'composer_bg': '#eff6f2',
        'composer_focus': '#ffffff',
        'text': '#1c2d26',
        'text2': '#3b5248',
        'muted': '#667c72',
        'line': '#d4e2da',
        'line_subtle': '#e3ede7',
        'accent': '#2f7a5e',
        'accent_hover': '#24634c',
        'accent_text': '#ffffff',
        'ink_btn': '#1c2d26',
        'ink_btn_hover': '#2a4238',
        'ink_btn_text': '#ffffff',
        'user': '#dff0e7',
        'danger': '#c8372d',
        'badge_bg': '#e5efe9',
        'badge_text': '#2d453b',
        'shadow_alpha': 14,
    },
    'night': {
        'name': '夜色',
        'window': '#13151a',
        'canvas_alt': '#0e1015',
        'side': '#161920',
        'surface': '#1c2028',
        'soft': '#242934',
        'hover': '#2d3341',
        'composer_bg': '#1c2028',
        'composer_focus': '#202530',
        'text': '#f1f3f7',
        'text2': '#c5cbd6',
        'muted': '#8891a2',
        'line': '#2a303d',
        'line_subtle': '#212632',
        'accent': '#7c9aff',
        'accent_hover': '#95aeff',
        'accent_text': '#101420',
        'ink_btn': '#f1f3f7',
        'ink_btn_hover': '#ffffff',
        'ink_btn_text': '#13151a',
        'user': '#252b38',
        'danger': '#f87171',
        'badge_bg': '#242934',
        'badge_text': '#c5cbd6',
        'shadow_alpha': 42,
    },
}


def palette(key='cloud'):
    return THEMES.get(key, THEMES['cloud'])


def soft_shadow(widget, theme_key='cloud', blur=22, y=4):
    """Apply a subtle ambient elevation shadow cleanly (safe on headless platforms too)."""
    t = palette(theme_key)
    effect = widget.graphicsEffect()
    if not isinstance(effect, QGraphicsDropShadowEffect):
        effect = QGraphicsDropShadowEffect(widget)
        widget.setGraphicsEffect(effect)
    effect.setBlurRadius(blur)
    effect.setOffset(0, y)
    c = QColor('#000000')
    c.setAlpha(t.get('shadow_alpha', 22))
    effect.setColor(c)


def polish_menu(menu, theme_key='cloud'):
    """Style a QMenu as a crisp frameless rounded macOS-style floating popup."""
    t = palette(theme_key)
    menu.setWindowFlags(
        menu.windowFlags() | Qt.WindowType.FramelessWindowHint | Qt.WindowType.NoDropShadowWindowHint
    )
    menu.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    menu.setStyleSheet(
        f"QMenu {{background:{t['surface']};color:{t['text']};border:1px solid {t['line']};"
        f"border-radius:12px;padding:6px;font-size:13px;}}"
        f"QMenu::item {{padding:7px 20px 7px 14px;border-radius:8px;margin:1px 0;color:{t['text']};}}"
        f"QMenu::item:selected {{background:{t['soft']};color:{t['text']};}}"
        f"QMenu::separator {{height:1px;background:{t['line_subtle']};margin:5px 8px;}}"
    )


def polish_caption(window, key):
    import sys
    import ctypes
    if sys.platform != 'win32':
        return
    t = palette(key)
    try:
        hwnd = int(window.winId())
        dwm = ctypes.windll.dwmapi.DwmSetWindowAttribute
        dark = ctypes.c_int(int(key == 'night'))
        dwm(ctypes.c_void_p(hwnd), 20, ctypes.byref(dark), 4)
        caption_bg = t['canvas_alt'] if window.objectName() in ('settingsRoot', 'libraryRoot') else t['window']
        for attribute, color in ((35, caption_bg), (36, t['text'])):
            c = QColor(color)
            value = ctypes.c_uint(c.red() | (c.green() << 8) | (c.blue() << 16))
            dwm(ctypes.c_void_p(hwnd), attribute, ctypes.byref(value), 4)
        corners = ctypes.c_int(2)
        dwm(ctypes.c_void_p(hwnd), 33, ctypes.byref(corners), 4)
    except (OSError, RuntimeError):
        pass


class CaptionStyle(QObject):
    def __init__(self, parent, theme):
        super().__init__(parent)
        self.theme = theme

    def eventFilter(self, watched, event):
        from PySide6.QtWidgets import QDialog, QMainWindow
        if event.type() == QEvent.Type.Show and isinstance(watched, (QDialog, QMainWindow)):
            polish_caption(watched, self.theme())
            if isinstance(watched, QDialog):
                area = watched.screen().availableGeometry().adjusted(8, 8, -8, -8)
                frame = watched.frameGeometry()
                x = max(area.left(), min(frame.x(), area.right() - frame.width() + 1))
                y = max(area.top(), min(frame.y(), area.bottom() - frame.height() + 1))
                watched.move(watched.pos() + QPointF(x - frame.x(), y - frame.y()).toPoint())
        return False


def stylesheet(key='cloud'):
    t = palette(key)
    return f'''
QWidget {{
    font-family:"Segoe UI Variable Text","Segoe UI","Microsoft YaHei UI";
    font-size:14px;
    color:{t['text']};
}}
QDialog,QMainWindow,QWidget#mainRoot {{background:{t['window']};}}
QDialog#settingsRoot,QDialog#libraryRoot {{background:{t['canvas_alt']};}}
QWidget#sidebar {{background:{t['side']};border-right:1px solid {t['line_subtle']};}}
QLabel {{background:transparent;}}
QLabel#muted {{color:{t['muted']};font-size:12px;}}
QLabel#sectionTitle {{color:{t['muted']};font-size:12px;font-weight:600;padding:0 2px;}}
QLabel#hero {{font-size:28px;font-weight:600;color:{t['text']};}}
QLabel#brand {{font-size:17px;font-weight:600;color:{t['text']};}}
QLabel#speaker {{font-size:13px;font-weight:600;color:{t['text']};}}
QFrame#chatHeader {{background:transparent;border:0;}}
QLabel#tracePill {{
    background:{t['soft']};
    color:{t['text2']};
    border:1px solid {t['line_subtle']};
    border-radius:8px;
    padding:2px 9px;
    font-size:11.5px;
    font-weight:500;
}}
QLabel#statPill {{
    background:{t['soft']};
    color:{t['text2']};
    border:1px solid {t['line_subtle']};
    border-radius:9px;
    padding:2px 9px;
    font-size:12px;
    font-weight:500;
}}
QLabel#valuePill {{
    background:{t['soft']};
    color:{t['text2']};
    border-radius:7px;
    padding:2px 8px;
    font-size:12px;
    font-weight:600;
}}

QPushButton,QToolButton {{
    background:{t['surface']};
    color:{t['text']};
    border:1px solid {t['line']};
    border-radius:10px;
    padding:7px 14px;
    font-size:13px;
    font-weight:500;
}}
QPushButton:hover,QToolButton:hover {{
    background:{t['soft']};
    border-color:{t['line']};
}}
QPushButton:pressed,QToolButton:pressed {{
    background:{t['hover']};
}}
QPushButton:disabled,QToolButton:disabled {{
    color:{t['muted']};
    background:{t['soft']};
    border-color:{t['line_subtle']};
}}

QPushButton#primary {{
    background:{t['ink_btn']};
    color:{t['ink_btn_text']};
    border:0;
    font-weight:600;
    padding:7px 16px;
    border-radius:10px;
}}
QPushButton#primary:hover {{background:{t['ink_btn_hover']};}}
QPushButton#primary:disabled {{background:{t['line']};color:{t['muted']};}}

QPushButton#sendCircle {{
    background:{t['ink_btn']};
    color:{t['ink_btn_text']};
    border:0;
    border-radius:16px;
    padding:0;
}}
QPushButton#sendCircle:hover {{background:{t['ink_btn_hover']};}}
QPushButton#sendCircle:disabled {{background:{t['line']};color:{t['muted']};}}

QPushButton#newChatBtn {{
    background:{t['surface']};
    color:{t['text']};
    border:1px solid {t['line']};
    border-radius:10px;
    padding:0 12px;
    font-size:13px;
    font-weight:600;
    text-align:left;
}}
QPushButton#newChatBtn:hover {{background:{t['soft']};border-color:{t['line']};}}

QPushButton#dangerQuiet {{
    background:transparent;
    color:{t['danger']};
    border:1px solid transparent;
    border-radius:9px;
    padding:6px 12px;
    font-size:13px;
}}
QPushButton#dangerQuiet:hover {{background:{t['soft']};}}

QPushButton#quiet,QToolButton#quiet {{
    background:transparent;
    border:0;
    color:{t['muted']};
    padding:5px 9px;
    border-radius:9px;
    font-weight:500;
}}
QPushButton#quiet:hover,QToolButton#quiet:hover {{
    background:{t['soft']};
    color:{t['text']};
}}

QPushButton#nav {{
    background:transparent;
    border:0;
    text-align:left;
    color:{t['text2']};
    padding:8px 12px;
    border-radius:10px;
    font-size:13px;
    font-weight:500;
}}
QPushButton#nav:hover {{background:{t['soft']};color:{t['text']};}}
QPushButton#nav:checked {{
    background:{t['hover']};
    color:{t['text']};
    border:0;
    font-weight:600;
}}

QPushButton#chip {{
    background:{t['soft']};
    color:{t['text2']};
    border:1px solid transparent;
    border-radius:9px;
    padding:3px 10px;
    font-size:12px;
    font-weight:500;
}}
QPushButton#chip:hover {{background:{t['hover']};color:{t['text']};}}
QPushButton#chip:checked {{
    background:{t['hover']};
    color:{t['text']};
    border:1px solid {t['line']};
    font-weight:600;
}}

QPushButton#suggestionCard {{
    background:{t['soft']};
    color:{t['text']};
    border:1px solid {t['line_subtle']};
    border-radius:12px;
    padding:10px 14px;
    font-size:13px;
    font-weight:500;
    text-align:left;
}}
QPushButton#suggestionCard:hover {{
    background:{t['hover']};
    border-color:{t['line']};
}}

QFrame#composer {{
    background:{t['composer_bg']};
    border:1px solid {t['line']};
    border-radius:20px;
}}
QFrame#composer[focused="true"] {{
    background:{t['composer_focus']};
    border:1px solid {t['muted']};
}}
QFrame#thinkBox {{
    background:transparent;
    border:0;
    border-radius:10px;
}}
QFrame#settingsCard,QFrame#kbCard,QFrame#kbToolbar,QFrame#onboardCard {{
    background:{t['surface']};
    border:1px solid {t['line']};
    border-radius:12px;
}}
QFrame#settingsFooter {{
    background:{t['canvas_alt']};
    border:0;
    border-top:1px solid {t['line_subtle']};
}}
QFrame#cardDivider {{
    background:{t['line_subtle']};
    border:0;
}}

QLineEdit,QComboBox,QSpinBox,QPlainTextEdit,QTextEdit,QTextBrowser {{
    background:{t['surface']};
    color:{t['text']};
    border:1px solid {t['line']};
    border-radius:10px;
    padding:6px 10px;
    selection-background-color:{t['user']};
    selection-color:{t['text']};
}}
QLineEdit:focus,QSpinBox:focus,QPlainTextEdit:focus,QTextEdit:focus {{
    border:1.5px solid {t['accent']};
}}
QLineEdit#pillSearch {{
    background:{t['soft']};
    border:1px solid transparent;
    border-radius:11px;
    padding:5px 10px;
    font-size:13px;
}}
QLineEdit#pillSearch:focus {{
    background:{t['surface']};
    border:1px solid {t['accent']};
}}
QFrame#kbToolbar QLineEdit {{
    background:{t['soft']};
    border:1px solid transparent;
    border-radius:10px;
    padding:5px 10px;
}}
QFrame#kbToolbar QLineEdit:focus {{
    background:{t['surface']};
    border:1px solid {t['accent']};
}}
QPlainTextEdit#prompt {{
    background:transparent;
    border:0;
    padding:4px 2px;
    font-size:15px;
}}
QPlainTextEdit#prompt:focus {{border:0;}}

QScrollArea,QScrollArea > QWidget > QWidget {{background:transparent;border:0;}}
QScrollBar:vertical {{width:6px;background:transparent;margin:4px 1px;}}
QScrollBar::handle:vertical {{background:{t['line']};border-radius:3px;min-height:32px;}}
QScrollBar::handle:vertical:hover {{background:{t['muted']};}}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {{height:0;}}
QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical {{background:transparent;}}
QScrollBar:horizontal {{height:6px;background:transparent;margin:1px 4px;}}
QScrollBar::handle:horizontal {{background:{t['line']};border-radius:3px;min-width:32px;}}
QScrollBar::add-line:horizontal,QScrollBar::sub-line:horizontal {{width:0;}}

QFrame#userCard {{
    background:{t['user']};
    border:0;
    border-radius:18px;
}}
QFrame#assistantCard {{
    background:transparent;
    border:0;
}}
QMenu {{
    background:{t['surface']};
    color:{t['text']};
    border:1px solid {t['line']};
    padding:6px;
    border-radius:12px;
}}
QMenu::item {{padding:7px 20px 7px 14px;border-radius:8px;}}
QMenu::item:selected {{background:{t['soft']};}}

QCheckBox {{spacing:9px;padding:5px 0;background:transparent;}}
QSlider::groove:horizontal {{height:4px;background:{t['line']};border-radius:2px;}}
QSlider::sub-page:horizontal {{background:{t['accent']};border-radius:2px;}}
QSlider::handle:horizontal {{
    width:16px;
    height:16px;
    margin:-6px 0;
    background:#ffffff;
    border:1.5px solid {t['accent']};
    border-radius:8px;
}}
QSlider::handle:horizontal:hover {{width:18px;height:18px;margin:-7px 0;border-radius:9px;}}

QTableWidget {{
    background:transparent;
    border:0;
    outline:0;
    selection-background-color:{t['user']};
    selection-color:{t['text']};
}}
QHeaderView {{
    background:{t['surface']};
    border:0;
}}
QHeaderView::section {{
    background:{t['surface']};
    border:0;
    border-bottom:1px solid {t['line_subtle']};
    padding:8px 10px;
    color:{t['muted']};
    font-size:12px;
    font-weight:600;
}}
QSplitter::handle {{background:transparent;width:8px;height:8px;}}
QProgressBar {{border:0;background:{t['soft']};border-radius:3px;text-align:center;}}
QProgressBar::chunk {{background:{t['accent']};border-radius:3px;}}
QToolTip {{
    background:{t['surface']};
    color:{t['text']};
    border:1px solid {t['line']};
    border-radius:8px;
    padding:6px 10px;
    font-size:12px;
}}
'''


def icon(name, color='#6e6e73'):
    pix = QPixmap(48, 48)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(2, 2)
    p.setPen(QPen(QColor(color), 1.65, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.setBrush(Qt.BrushStyle.NoBrush)
    if name == 'copy':
        p.drawRoundedRect(QRectF(8, 7, 11, 13), 2.2, 2.2)
        p.drawPolyline([QPointF(5, 16), QPointF(4, 16), QPointF(4, 3), QPointF(15, 3)])
    elif name == 'check':
        p.drawPolyline([QPointF(5, 12.5), QPointF(10, 17.5), QPointF(19, 7)])
    elif name == 'more':
        p.setBrush(QColor(color))
        p.setPen(Qt.PenStyle.NoPen)
        for x in (5, 12, 19):
            p.drawEllipse(QPointF(x, 12), 1.4, 1.4)
    elif name == 'plus':
        p.drawLine(5, 12, 19, 12)
        p.drawLine(12, 5, 12, 19)
    elif name == 'send':
        p.drawLine(12, 19, 12, 5)
        p.drawPolyline([QPointF(6.5, 10.5), QPointF(12, 5), QPointF(17.5, 10.5)])
    elif name == 'stop':
        p.setBrush(QColor(color))
        p.drawRoundedRect(QRectF(6.5, 6.5, 11, 11), 2.5, 2.5)
    elif name == 'chat':
        path = QPainterPath()
        path.moveTo(6, 4)
        path.lineTo(18, 4)
        path.quadTo(21, 4, 21, 7)
        path.lineTo(21, 15)
        path.quadTo(21, 18, 18, 18)
        path.lineTo(10, 18)
        path.lineTo(5, 21)
        path.lineTo(5, 18)
        path.quadTo(3, 18, 3, 15)
        path.lineTo(3, 7)
        path.quadTo(3, 4, 6, 4)
        p.drawPath(path)
    elif name == 'compact':
        p.drawRoundedRect(QRectF(2, 7, 20, 10), 3.5, 3.5)
        p.drawLine(6, 12, 14, 12)
        p.drawPoint(18, 12)
    elif name == 'book':
        p.drawRoundedRect(QRectF(4, 3, 16, 18), 2.5, 2.5)
        p.drawLine(8, 3, 8, 21)
        p.drawLine(11.5, 8.5, 17, 8.5)
        p.drawLine(11.5, 12.5, 16, 12.5)
    elif name == 'settings':
        for y, x in ((6, 9), (12, 15.5), (18, 8)):
            p.drawLine(3.5, y, max(3.5, x - 2.3), y)
            p.drawLine(min(20.5, x + 2.3), y, 20.5, y)
            p.drawEllipse(QPointF(x, y), 2.2, 2.2)
    elif name == 'image':
        p.drawRoundedRect(QRectF(3, 3, 18, 18), 3.2, 3.2)
        p.drawEllipse(QPointF(8, 8.2), 1.5, 1.5)
        p.drawPolyline([QPointF(4, 18), QPointF(10.5, 11.5), QPointF(15.5, 16.5), QPointF(19, 13)])
    elif name == 'pin':
        p.drawLine(12, 14, 12, 21)
        p.drawRoundedRect(QRectF(7, 4, 10, 9), 2, 2)
    elif name == 'refresh':
        p.drawArc(QRectF(4.5, 4.5, 15, 15), 35 * 16, 290 * 16)
        p.drawPolyline([QPointF(16.5, 4.5), QPointF(19.5, 7.5), QPointF(15.5, 9.5)])
    elif name == 'sidebar':
        p.drawRoundedRect(QRectF(3, 4, 18, 16), 3, 3)
        p.drawLine(9, 4, 9, 20)
    elif name == 'lines1':
        p.drawLine(5, 12, 19, 12)
    elif name == 'lines2':
        p.drawLine(5, 9, 19, 9)
        p.drawLine(5, 15, 16, 15)
    elif name == 'edit':
        p.drawPolyline([QPointF(4, 20), QPointF(5.5, 15), QPointF(15.5, 5), QPointF(19, 8.5), QPointF(9, 18.5), QPointF(4, 20)])
    elif name == 'search':
        p.drawEllipse(QPointF(10.5, 10.5), 6.0, 6.0)
        p.drawLine(15.0, 15.0, 19.5, 19.5)
    elif name == 'globe':
        p.drawEllipse(QPointF(12, 12), 8.5, 8.5)
        p.drawEllipse(QRectF(8.2, 3.5, 7.6, 17))
        p.drawLine(4, 9.5, 20, 9.5)
        p.drawLine(4, 14.5, 20, 14.5)
    elif name == 'chevron_down':
        p.drawPolyline([QPointF(6.5, 9.5), QPointF(12, 15), QPointF(17.5, 9.5)])
    elif name == 'palette':
        p.drawEllipse(QPointF(12, 12), 8.5, 8.5)
        p.setBrush(QColor(color))
        p.setPen(Qt.PenStyle.NoPen)
        for dx, dy in ((-3.5, -2.5), (0, -4), (3.8, -1.5), (-2.5, 3)):
            p.drawEllipse(QPointF(12 + dx, 12 + dy), 1.3, 1.3)
    elif name == 'cpu':
        p.drawRoundedRect(QRectF(6, 6, 12, 12), 2.5, 2.5)
        p.drawRoundedRect(QRectF(9.5, 9.5, 5, 5), 1, 1)
        for pos in (9, 15):
            p.drawLine(pos, 3, pos, 6)
            p.drawLine(pos, 18, pos, 21)
            p.drawLine(3, pos, 6, pos)
            p.drawLine(18, pos, 21, pos)
    elif name == 'database':
        p.drawEllipse(QRectF(5, 4, 14, 4.6))
        p.drawArc(QRectF(5, 9.7, 14, 4.6), 180 * 16, 180 * 16)
        p.drawArc(QRectF(5, 15.4, 14, 4.6), 180 * 16, 180 * 16)
        p.drawLine(5, 6.3, 5, 17.7)
        p.drawLine(19, 6.3, 19, 17.7)
    elif name == 'keyboard':
        p.drawRoundedRect(QRectF(2.5, 6, 19, 12), 2.8, 2.8)
        for x in (6, 10, 14, 18):
            p.drawPoint(x, 10)
        p.drawLine(7, 14.2, 17, 14.2)
    elif name == 'upload':
        p.drawLine(12, 15, 12, 4.5)
        p.drawPolyline([QPointF(7.5, 9), QPointF(12, 4.5), QPointF(16.5, 9)])
        p.drawPolyline([QPointF(4.5, 15.5), QPointF(4.5, 19.5), QPointF(19.5, 19.5), QPointF(19.5, 15.5)])
    elif name == 'folder':
        path = QPainterPath()
        path.moveTo(3, 7)
        path.quadTo(3, 5, 5, 5)
        path.lineTo(9.5, 5)
        path.lineTo(11.5, 7.5)
        path.lineTo(19, 7.5)
        path.quadTo(21, 7.5, 21, 9.5)
        path.lineTo(21, 17.5)
        path.quadTo(21, 19.5, 19, 19.5)
        path.lineTo(5, 19.5)
        path.quadTo(3, 19.5, 3, 17.5)
        path.closeSubpath()
        p.drawPath(path)
    elif name == 'note':
        p.drawRoundedRect(QRectF(5, 3.5, 14, 17), 2.5, 2.5)
        p.drawLine(8.5, 8.5, 15.5, 8.5)
        p.drawLine(8.5, 12.2, 15.5, 12.2)
        p.drawLine(8.5, 15.8, 12.5, 15.8)
    elif name == 'trash':
        p.drawLine(4.5, 6.5, 19.5, 6.5)
        p.drawLine(9, 4, 15, 4)
        p.drawPolyline([QPointF(6.5, 6.5), QPointF(7.5, 20), QPointF(16.5, 20), QPointF(17.5, 6.5)])
        p.drawLine(10, 10, 10, 16.5)
        p.drawLine(14, 10, 14, 16.5)
    elif name == 'sparkles':
        p.drawPolyline([QPointF(12, 3.5), QPointF(13.8, 10.2), QPointF(20.5, 12), QPointF(13.8, 13.8), QPointF(12, 20.5), QPointF(10.2, 13.8), QPointF(3.5, 12), QPointF(10.2, 10.2), QPointF(12, 3.5)])
    elif name == 'external':
        p.drawPolyline([QPointF(14, 4.5), QPointF(19.5, 4.5), QPointF(19.5, 10)])
        p.drawLine(11, 13, 19.5, 4.5)
        p.drawPolyline([QPointF(17.5, 14), QPointF(17.5, 19.5), QPointF(4.5, 19.5), QPointF(4.5, 6.5), QPointF(10, 6.5)])
    elif name == 'close':
        p.drawLine(6.5, 6.5, 17.5, 17.5)
        p.drawLine(17.5, 6.5, 6.5, 17.5)
    p.end()
    return QIcon(pix)


def brand_icon():
    pix = QPixmap(128, 128)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    gradient = QLinearGradient(10, 10, 118, 118)
    gradient.setColorAt(0, QColor('#2c2c31'))
    gradient.setColorAt(1, QColor('#161619'))
    p.setBrush(gradient)
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(4, 4, 120, 120, 32, 32)
    p.setPen(QPen(QColor('white'), 9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.setBrush(Qt.BrushStyle.NoBrush)
    path = QPainterPath()
    path.moveTo(82, 39)
    path.cubicTo(37, 14, 24, 90, 72, 91)
    path.cubicTo(84, 91, 91, 85, 95, 79)
    p.drawPath(path)
    p.drawLine(66, 56, 93, 56)
    p.drawLine(66, 70, 84, 70)
    p.end()
    return QIcon(pix)
