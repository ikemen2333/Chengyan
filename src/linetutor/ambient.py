"""Ambient background color sampling for a truly unobtrusive, seamless floating mini-bar."""
from PySide6.QtCore import QRect
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication


def relative_luminance(r, g, b):
    """WCAG relative luminance in [0, 1]."""
    def linear(c):
        v = c / 255.0
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * linear(r) + 0.7152 * linear(g) + 0.0722 * linear(b)


def color_distance(c1, c2):
    """Euclidean RGB distance for change detection."""
    return ((c1[0] - c2[0]) ** 2 + (c1[1] - c2[1]) ** 2 + (c1[2] - c2[2]) ** 2) ** 0.5


def shift_rgb(rgb, delta):
    return tuple(max(0, min(255, int(round(c + delta)))) for c in rgb)


def hex_rgb(rgb):
    return '#{:02x}{:02x}{:02x}'.format(*rgb)


def dominant_rgb(samples):
    """Compute a robust dominant/median background color from RGB tuples,
    ignoring outlier text/border pixels by clustering around the median."""
    if not samples:
        return None
    rs = sorted(c[0] for c in samples)
    gs = sorted(c[1] for c in samples)
    bs = sorted(c[2] for c in samples)
    mid = len(samples) // 2
    med = (rs[mid], gs[mid], bs[mid])
    inliers = [c for c in samples if color_distance(c, med) <= 36]
    pool = inliers if len(inliers) >= max(3, len(samples) // 5) else samples
    n = len(pool)
    return (
        int(round(sum(c[0] for c in pool) / n)),
        int(round(sum(c[1] for c in pool) / n)),
        int(round(sum(c[2] for c in pool) / n)),
    )


def derive_ambient_palette(bg_rgb):
    """Derive a seamless camouflage palette: exact background color match (zero tint box),
    subtle hover-only hairline border, and calm readable text."""
    r, g, b = bg_rgb
    lum = relative_luminance(r, g, b)
    is_dark = lum < 0.42

    # Exact background color match so the bar blends seamlessly into the page behind it!
    surface = (r, g, b)
    if is_dark:
        hover_surface = shift_rgb(surface, 9)
        soft = shift_rgb(surface, 18)
        hover_line = shift_rgb(surface, 34)
        menu_bg = shift_rgb(surface, 14)
        text = (212, 217, 226)
        muted = (130, 138, 154)
        accent = (138, 162, 240)
    else:
        hover_surface = shift_rgb(surface, -4 if (r + g + b) > 740 else 4)
        soft = shift_rgb(surface, -12)
        hover_line = shift_rgb(surface, -26)
        menu_bg = (255, 255, 255) if (r + g + b) > 700 else shift_rgb(surface, 6)
        text = (56, 62, 74)
        muted = (134, 142, 156)
        accent = (88, 112, 212)

    return {
        'raw_bg': bg_rgb,
        'is_dark': is_dark,
        'surface': hex_rgb(surface),
        'hover_surface': hex_rgb(hover_surface),
        'menu_bg': hex_rgb(menu_bg),
        'input_bg': hex_rgb(surface),
        'soft': hex_rgb(soft),
        'line': hex_rgb(hover_line),
        'text': hex_rgb(text),
        'muted': hex_rgb(muted),
        'accent': hex_rgb(accent),
    }


def sample_window_background(window):
    """Sample screen pixels immediately around the floating bar's perimeter (without hiding
    or flickering the window). Returns an RGB tuple or None if sampling is unavailable."""
    if not window or not window.isVisible():
        return None
    geo = window.frameGeometry()
    screen = QApplication.screenAt(geo.center()) or QApplication.primaryScreen()
    if screen is None:
        return None
    sgeo = screen.geometry()
    pad = 4
    thickness = 5

    strips = [
        QRect(geo.left(), geo.top() - pad - thickness, geo.width(), thickness),       # top
        QRect(geo.left(), geo.bottom() + pad + 1, geo.width(), thickness),            # bottom
        QRect(geo.left() - pad - thickness, geo.top(), thickness, geo.height()),      # left
        QRect(geo.right() + pad + 1, geo.top(), thickness, geo.height()),             # right
    ]

    samples = []
    for strip in strips:
        clipped = strip.intersected(sgeo)
        if clipped.width() < 2 or clipped.height() < 2:
            continue
        lx = clipped.x() - sgeo.x()
        ly = clipped.y() - sgeo.y()
        try:
            pix = screen.grabWindow(0, lx, ly, clipped.width(), clipped.height())
        except Exception:
            continue
        if pix.isNull():
            continue
        img = pix.toImage()
        w, h = img.width(), img.height()
        if w <= 0 or h <= 0:
            continue
        step_x = max(1, w // 12)
        step_y = max(1, h // 4)
        for y in range(0, h, step_y):
            for x in range(0, w, step_x):
                c = QColor(img.pixel(x, y))
                samples.append((c.red(), c.green(), c.blue()))

    return dominant_rgb(samples)
