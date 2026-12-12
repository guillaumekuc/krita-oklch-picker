"""OKLCH color picker docker.

- Ring: hue, each at its most chromatic sRGB color; fixed, like Krita's ring.
  sRGB red sits at 9 o'clock and hue runs clockwise, as in Krita's selector.
- Triangle: fixed, pointing right as in Photoshop's wheel: the hue's most
  chromatic color (its cusp) at the right tip, white top-left, black
  bottom-left. Lightness is linear across it, so
  lines of equal L are straight; chroma runs from the grey edge (0) to the two
  outer edges (the sRGB gamut edge at that L). Every in-gamut color of the hue
  is in the triangle, chroma is stretched per row to fill it.
- Sliders, one row each: L and C drawn at the other two current values; h is
  fixed (each hue at its cusp) so the hue stays readable at low chroma.
- Swatch: foreground and background; click one to edit it here (it comes to the
  front, outlined). Nothing is swapped: Krita still paints with the foreground.
Picks go to the active one of Krita's two colors; a color set elsewhere is
read back about 4 times a second. Colors are sRGB (Krita converts them to the
image's color space).
"""
import math

from krita import DockWidget, Krita, ManagedColor
from PyQt5.QtCore import Qt, QTimer, QPointF, QRectF, QSize, pyqtSignal
from PyQt5.QtGui import (QColor, QImage, QPainter, QPainterPath, QPen,
                         QConicalGradient, QPolygonF)
from PyQt5.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QDoubleSpinBox,
                             QLabel, QSizePolicy, QAbstractSpinBox)

from . import oklab

HUE_AT_LEFT = 29.2      # OKLCH hue of sRGB red: placed at 9 o'clock
RING_STEP = 5           # degrees between ring color stops
TABLE_N = 128           # lightness samples of the gamut edge for one hue
TRI_RES = 80            # rendered width of the triangle, scaled up smoothly
SLIDER_RES = 48         # rendered samples of a slider gradient
POLL_MS = 250

_ring_stops = None


def ring_stops():
    """(hue, sRGB) of each hue's cusp, computed once."""
    global _ring_stops
    if _ring_stops is None:
        _ring_stops = []
        for i in range(0, 360 // RING_STEP + 1):
            h = (i * RING_STEP) % 360
            L, C = oklab.cusp(h)
            _ring_stops.append((h, oklab.oklch_to_srgb(L, C, h)))
    return _ring_stops


_seam = None
_hue_strip = [None]


def ring_seam_color():
    global _seam
    if _seam is None:
        h = (180 + HUE_AT_LEFT) % 360
        _seam = QColor.fromRgbF(*oklab.oklch_to_srgb(*oklab.cusp(h), h))
    return _seam


def _argb(rgb):
    r, g, b = rgb
    return 0xFF000000 | (round(r * 255) << 16) | (round(g * 255) << 8) | round(b * 255)


def _marker_ring(p, center, radius):
    """Selector circle: dark outside, light inside."""
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor(0, 0, 0, 200), 2))
    p.drawEllipse(center, radius + 1, radius + 1)
    p.setPen(QPen(QColor(255, 255, 255, 230), 1.5))
    p.drawEllipse(center, radius - 0.5, radius - 0.5)


def _marker_line(p, a, b):
    p.setPen(QPen(QColor(0, 0, 0, 200), 4, Qt.SolidLine, Qt.FlatCap))
    p.drawLine(a, b)
    p.setPen(QPen(QColor(255, 255, 255, 230), 1.5, Qt.SolidLine, Qt.FlatCap))
    p.drawLine(a, b)


class HueTriangle(QWidget):
    picked = pyqtSignal(float, float, float)   # L, C, h

    def __init__(self, picker):
        super().__init__()
        self.picker = picker
        self.table_hue = None
        self.cmax = []
        self.Lc = 0.5
        self.image = None
        self.image_key = None
        self.mode = None
        self.setMinimumSize(150, 150)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def sizeHint(self):
        return QSize(260, 260)

    # --- hue table ----------------------------------------------------------
    def _table(self, h):
        if self.table_hue != h:
            self.cmax = [oklab.max_chroma(i / TABLE_N, h) for i in range(TABLE_N + 1)]
            self.Lc = oklab.cusp(h)[0]
            self.table_hue = h

    def cmax_at(self, L):
        x = min(1.0, max(0.0, L)) * TABLE_N
        i = min(TABLE_N - 1, int(x))
        return self.cmax[i] + (self.cmax[i + 1] - self.cmax[i]) * (x - i)

    # --- geometry -----------------------------------------------------------
    def _geometry(self):
        cx, cy = self.width() / 2, self.height() / 2
        R = min(cx, cy) - 2
        T = max(10.0, R * 0.14)
        r = R - T - 4
        # Points right, as Photoshop's wheel: cusp right, white top-left, black bottom-left.
        K = QPointF(cx - r / 2, cy + r * math.cos(math.pi / 6))
        W = QPointF(cx - r / 2, cy - r * math.cos(math.pi / 6))
        Cu = QPointF(cx + r, cy)
        return QPointF(cx, cy), R, T, K, W, Cu

    def to_point(self, L, C):
        _c, _R, _T, K, W, Cu = self._geometry()
        cm = self.cmax_at(L)
        u = min(1.0, C / cm) if cm > 1e-6 else 0.0
        G = K + (W - K) * L
        Lc = self.Lc
        if L >= Lc:
            t = (L - Lc) / (1 - Lc) if Lc < 1 else 0.0
            B = Cu + (W - Cu) * t
        else:
            B = K + (Cu - K) * (L / Lc if Lc > 0 else 0.0)
        return G + (B - G) * u

    def from_point(self, P, K, W, Cu):
        """Widget point -> (L, u); points outside are clamped onto the triangle."""
        return self._lu(P.x(), P.y(), K.x(), K.y(), W.x(), W.y(), Cu.x(), Cu.y())

    def _lu(self, x, y, kx, ky, wx, wy, cx, cy):
        den = (wy - cy) * (kx - cx) + (cx - wx) * (ky - cy)
        k = max(0.0, ((wy - cy) * (x - cx) + (cx - wx) * (y - cy)) / den)
        w = max(0.0, ((cy - ky) * (x - cx) + (kx - cx) * (y - cy)) / den)
        c = max(0.0, 1 - k - w)
        s = k + w + c
        w, c = w / s, c / s
        Lc = self.Lc
        L = w + c * Lc
        if L >= Lc:
            u = c * (1 - Lc) / (1 - L) if 1 - L > 1e-9 else 0.0
        else:
            u = c * Lc / L if L > 1e-9 else 0.0
        return min(1.0, max(0.0, L)), min(1.0, max(0.0, u))

    # --- painting -----------------------------------------------------------
    @staticmethod
    def _bounds(*pts):
        xs, ys = [q.x() for q in pts], [q.y() for q in pts]
        return min(xs), min(ys), max(xs), max(ys)

    def _render_triangle(self, K, W, Cu, h):
        left, top, right, bottom = self._bounds(K, W, Cu)
        scale = TRI_RES / max(1.0, right - left)
        iw = TRI_RES
        ih = max(2, int((bottom - top) * scale))
        img = QImage(iw, ih, QImage.Format_RGB32)
        pts = (K.x(), K.y(), W.x(), W.y(), Cu.x(), Cu.y())
        for j in range(ih):
            y = top + (j + 0.5) / scale
            for i in range(iw):
                L, u = self._lu(left + (i + 0.5) / scale, y, *pts)
                img.setPixel(i, j, _argb(oklab.oklch_to_srgb(L, u * self.cmax_at(L), h)))
        return img

    def paintEvent(self, _event):
        L, C, h = self.picker.lch
        self._table(h)
        center, R, T, K, W, Cu = self._geometry()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)

        # Ring: fixed hue colors.
        grad = QConicalGradient(center, 0)
        for hh, rgb in ring_stops():
            pos = ((180 + HUE_AT_LEFT - hh) % 360) / 360
            grad.setColorAt(pos, QColor.fromRgbF(*rgb))
        grad.setColorAt(0.0, ring_seam_color())   # 3 o'clock, where the gradient wraps
        grad.setColorAt(1.0, ring_seam_color())
        ring = QPainterPath()
        ring.addEllipse(center, R, R)
        ring.addEllipse(center, R - T, R - T)
        p.fillPath(ring, grad)

        # Triangle.
        left, top, right, bottom = self._bounds(K, W, Cu)
        key = (h, round(left), round(top), round(right), round(bottom))
        if self.image_key != key:
            self.image = self._render_triangle(K, W, Cu, h)
            self.image_key = key
        tri = QPainterPath()
        tri.addPolygon(QPolygonF([K, W, Cu]))
        tri.closeSubpath()
        p.save()
        p.setClipPath(tri)
        p.drawImage(QRectF(left, top, right - left, bottom - top), self.image)
        p.restore()

        # Markers.
        a = math.radians(180 + HUE_AT_LEFT - h)
        d = QPointF(math.cos(a), -math.sin(a))
        _marker_line(p, center + d * (R - T - 1), center + d * (R + 1))
        _marker_ring(p, self.to_point(L, C), 5)

    # --- mouse --------------------------------------------------------------
    def _hue_at(self, pos, center):
        a = math.degrees(math.atan2(-(pos.y() - center.y()), pos.x() - center.x()))
        return (180 + HUE_AT_LEFT - a) % 360

    def _handle(self, pos):
        center, R, T, K, W, Cu = self._geometry()
        L, C, h = self.picker.lch
        if self.mode == "ring":
            self.picked.emit(L, C, self._hue_at(pos, center))
        elif self.mode == "triangle":
            L, u = self.from_point(QPointF(pos), K, W, Cu)
            self.picked.emit(L, u * self.cmax_at(L), h)

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        center, R, T, _K, _W, _Cu = self._geometry()
        dist = math.hypot(e.pos().x() - center.x(), e.pos().y() - center.y())
        self.mode = "ring" if dist >= R - T - 2 else "triangle"
        self._handle(e.pos())

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.LeftButton and self.mode:
            self._handle(e.pos())

    def mouseReleaseEvent(self, _e):
        self.mode = None


class LchSlider(QWidget):
    """One of L, C, h. L and C are drawn at the other two current values; h is fixed."""
    moved = pyqtSignal(float)
    RANGES = {"L": (0.0, 1.0), "C": (0.0, oklab.C_MAX), "h": (0.0, 360.0)}

    def __init__(self, picker, kind):
        super().__init__()
        self.picker = picker
        self.kind = kind
        self.lo, self.hi = self.RANGES[kind]
        self.setFixedHeight(18)
        self.setCursor(Qt.PointingHandCursor)

    def _x(self, v):
        return (v - self.lo) / (self.hi - self.lo) * (self.width() - 1)

    def paintEvent(self, _event):
        L, C, h = self.picker.lch
        want_c = self.picker.want_c
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        r = QRectF(self.rect())
        p.fillRect(r, self.palette().window().color().darker(120))
        end = 1.0
        if self.kind == "h":
            if _hue_strip[0] is None:
                img = QImage(len(ring_stops()), 1, QImage.Format_RGB32)
                for i, (_hh, rgb) in enumerate(ring_stops()):
                    img.setPixel(i, 0, _argb(rgb))
                _hue_strip[0] = img
            p.drawImage(r, _hue_strip[0])
            _marker_line(p, QPointF(self._x(h), 0), QPointF(self._x(h), self.height()))
            return
        if self.kind == "C":
            end = oklab.max_chroma(L, h) / oklab.C_MAX
        img = QImage(SLIDER_RES, 1, QImage.Format_RGB32)
        for i in range(SLIDER_RES):
            v = self.lo + (self.hi - self.lo) * end * i / (SLIDER_RES - 1)
            if self.kind == "L":
                rgb = oklab.oklch_to_srgb(v, min(want_c, oklab.max_chroma(v, h)), h)
            else:
                rgb = oklab.oklch_to_srgb(L, v, h)
            img.setPixel(i, 0, _argb(rgb))
        p.drawImage(QRectF(r.x(), r.y(), r.width() * end, r.height()), img)
        value = {"L": L, "C": C, "h": h}[self.kind]
        x = self._x(value)
        _marker_line(p, QPointF(x, 0), QPointF(x, self.height()))

    def _pick(self, pos):
        t = min(1.0, max(0.0, pos.x() / max(1, self.width() - 1)))
        self.moved.emit(self.lo + t * (self.hi - self.lo))

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._pick(e.pos())

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.LeftButton:
            self._pick(e.pos())


class FgBgSwatch(QWidget):
    """Foreground (top-left) and background (bottom-right). Clicking one makes it the
    color the picker edits: it comes to the front, outlined. Nothing is swapped, and
    Krita still paints with the foreground."""
    activate = pyqtSignal(str)   # "fg" or "bg"
    S = 30          # square size

    def __init__(self, picker):
        super().__init__()
        self.picker = picker
        self.setFixedSize(46, 46)
        self.setToolTip("Click foreground or background to edit it here. Painting still uses the foreground.")

    def _rects(self):
        s = self.S
        fg = QRectF(1, 1, s, s)
        bg = QRectF(self.width() - s - 1, self.height() - s - 1, s, s)
        return fg, bg

    def paintEvent(self, _event):
        fg_r, bg_r = self._rects()
        picker = self.picker
        own = oklab.oklch_to_srgb(*picker.lch)
        rects = {"fg": fg_r, "bg": bg_r}
        active = picker.active
        inactive = "bg" if active == "fg" else "fg"
        p = QPainter(self)
        p.setPen(QPen(self.palette().mid().color(), 1))
        p.setBrush(QColor.fromRgbF(*picker.other_rgb))
        p.drawRect(rects[inactive].adjusted(0.5, 0.5, -0.5, -0.5))
        # Active color in front: dark outline outside, light inside, like the markers.
        p.setPen(QPen(QColor(0, 0, 0), 1))
        p.setBrush(QColor.fromRgbF(*own))
        p.drawRect(rects[active].adjusted(0.5, 0.5, -0.5, -0.5))
        p.setPen(QPen(QColor(255, 255, 255, 230), 1))
        p.setBrush(Qt.NoBrush)
        p.drawRect(rects[active].adjusted(1.5, 1.5, -1.5, -1.5))

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        fg_r, bg_r = self._rects()
        pos = QPointF(e.pos())
        front = self.picker.active
        if (fg_r if front == "fg" else bg_r).contains(pos):
            return                      # already active (the front square wins the overlap)
        if fg_r.contains(pos):
            self.activate.emit("fg")
        elif bg_r.contains(pos):
            self.activate.emit("bg")


class OklchDocker(DockWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("OKLCH Color")
        self.lch = (0.7, 0.12, 250.0)
        self.want_c = 0.12        # chroma asked for; shown C is clipped to the gamut
        self.sent_rgb = None      # last color sent to Krita, to ignore its echo
        self.active = "fg"        # which of Krita's two colors this picker edits
        self.other_rgb = (1.0, 1.0, 1.0)   # the one it does not

        root = QWidget(self)
        lay = QVBoxLayout(root)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(4)
        self.wheel = HueTriangle(self)
        self.wheel.picked.connect(self._from_wheel)
        lay.addWidget(self.wheel, 1)

        bottom = QHBoxLayout()
        bottom.setContentsMargins(2, 4, 2, 0)
        bottom.setSpacing(10)
        self.swatch = FgBgSwatch(self)
        self.swatch.activate.connect(self._set_active)
        bottom.addWidget(self.swatch, 0, Qt.AlignVCenter)
        rows = QVBoxLayout()
        rows.setSpacing(4)
        bottom.addLayout(rows, 1)
        lay.addLayout(bottom)

        self.sliders, self.spins = {}, {}
        for kind, decimals, unit, scale in (("L", 1, "%", 100), ("C", 3, "", 1), ("h", 1, "\u00b0", 1)):
            row = QHBoxLayout()
            row.setSpacing(8)
            lab = QLabel(kind)
            lab.setFixedWidth(10)
            lab.setAlignment(Qt.AlignCenter)
            slider = LchSlider(self, kind)
            slider.moved.connect(lambda v, k=kind: self._from_slider(k, v))
            spin = QDoubleSpinBox()
            spin.setButtonSymbols(QAbstractSpinBox.NoButtons)
            lo, hi = LchSlider.RANGES[kind]
            spin.setRange(lo * scale, hi * scale)
            spin.setDecimals(decimals)
            spin.setKeyboardTracking(False)
            spin.setFixedWidth(48)
            spin.setAlignment(Qt.AlignRight)
            spin.valueChanged.connect(lambda v, k=kind, sc=scale: self._from_slider(k, v / sc))
            unit_lab = QLabel(unit)
            unit_lab.setFixedWidth(12)
            row.addWidget(lab)
            row.addWidget(slider, 1)
            row.addWidget(spin)
            row.addSpacing(-4)
            row.addWidget(unit_lab)
            rows.addLayout(row)
            self.sliders[kind], self.spins[kind] = slider, (spin, scale)
        self.setWidget(root)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._poll_krita)
        self.timer.start(POLL_MS)
        self.set_lch(*self.lch, send=False)

    # --- state ---------------------------------------------------------------
    def set_lch(self, L, C, h, send):
        L, h = min(1.0, max(0.0, L)), h % 360.0
        self.lch = (L, min(C, oklab.max_chroma(L, h)), h)
        for kind, value in zip("LCh", self.lch):
            spin, scale = self.spins[kind]
            spin.blockSignals(True)
            spin.setValue(value * scale)
            spin.blockSignals(False)
            self.sliders[kind].update()
        self.spins["C"][0].setToolTip("Max in sRGB at this L and h: %.3f" % oklab.max_chroma(L, h))
        self.wheel.update()
        self.swatch.update()
        if send:
            self._send(oklab.oklch_to_srgb(*self.lch))

    def _from_wheel(self, L, C, h):
        if h == self.lch[2]:
            self.want_c = C              # triangle pick: this chroma is the one asked for
        self.set_lch(L, self.want_c if h != self.lch[2] else C, h, send=True)

    def _from_slider(self, kind, v):
        L, C, h = self.lch
        if kind == "L":
            self.set_lch(v, self.want_c, h, send=True)
        elif kind == "C":
            self.want_c = v
            self.set_lch(L, v, h, send=True)
        else:
            self.set_lch(L, self.want_c, v, send=True)

    # --- Krita ---------------------------------------------------------------
    def _view(self):
        win = Krita.instance().activeWindow()
        return win.activeView() if win else None

    def _set_active(self, which):
        if which == self.active:
            return
        old = oklab.oklch_to_srgb(*self.lch)
        self.active = which
        self.sent_rgb = None
        if not self._poll_krita(force=True):        # no canvas: swap what we hold
            new, self.other_rgb = self.other_rgb, old
            L, C, h = oklab.srgb_to_oklch(*new, hue_if_grey=self.lch[2])
            self.want_c = C
            self.set_lch(L, C, h, send=False)

    def _send(self, rgb):
        view = self._view()
        if view is None or view.canvas() is None:
            return
        color = ManagedColor.fromQColor(QColor.fromRgbF(*rgb), view.canvas())
        if self.active == "fg":
            view.setForeGroundColor(color)
        else:
            view.setBackGroundColor(color)
        self.sent_rgb = rgb

    def _poll_krita(self, force=False):
        """Read Krita's colors; the active one drives the picker. False if no canvas."""
        if not force and not self.isVisible():
            return False
        view = self._view()
        if view is None or view.canvas() is None:
            return False
        f = view.foregroundColor().colorForCanvas(view.canvas())
        b = view.backgroundColor().colorForCanvas(view.canvas())
        fg = (f.redF(), f.greenF(), f.blueF())
        bg = (b.redF(), b.greenF(), b.blueF())
        rgb, other = (fg, bg) if self.active == "fg" else (bg, fg)
        if other != self.other_rgb:
            self.other_rgb = other
            self.swatch.update()
        ref = self.sent_rgb or oklab.oklch_to_srgb(*self.lch)
        if not force and max(abs(a - b) for a, b in zip(rgb, ref)) <= 1.5 / 255:
            return True   # our own color, or the same one
        self.sent_rgb = None
        L, C, h = oklab.srgb_to_oklch(*rgb, hue_if_grey=self.lch[2])
        self.want_c = C
        self.set_lch(L, C, h, send=False)
        return True

    def canvasChanged(self, canvas):
        pass
