"""OKLCH color picker docker.

- Square: lightness (up) x chroma (right) at the current hue. Outside the sRGB
  gamut the square shows the panel background, so the edge is the gamut edge.
- Strip: hue, drawn at the current lightness and chroma (clipped to gamut).
- Fields: L (%), C, h; a text field takes or gives 'oklch(L% C h)' or '#rrggbb'.
Picks go to Krita's foreground color; a foreground color set elsewhere
(other selectors, color sampler) is read back about 4 times a second.
Colors are treated as sRGB: Krita converts them to the image's color space.
"""
from krita import DockWidget, Krita, ManagedColor
from PyQt5.QtCore import Qt, QTimer, QPointF, QRectF, pyqtSignal
from PyQt5.QtGui import QColor, QImage, QPainter, QPainterPath, QPen
from PyQt5.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QDoubleSpinBox,
                             QLabel, QLineEdit, QSizePolicy)

from . import oklab

PLANE_RES = (96, 72)     # rendered grid of the square, scaled up smoothly
STRIP_RES = 120          # rendered columns of the hue strip
POLL_MS = 250


def _qcolor(L, C, h):
    return QColor.fromRgbF(*oklab.oklch_to_srgb(L, min(C, oklab.max_chroma(L, h)), h))


class Plane(QWidget):
    """Lightness x chroma at one hue."""
    picked = pyqtSignal(float, float)   # L, C

    def __init__(self, picker):
        super().__init__()
        self.picker = picker
        self.image = None
        self.edge = []        # (C, L) points of the gamut edge, top to bottom
        self.image_hue = None
        self.setMinimumSize(120, 100)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setCursor(Qt.CrossCursor)

    def _render(self, h):
        w, ht = PLANE_RES
        img = QImage(w, ht, QImage.Format_RGB32)
        edge = []
        for y in range(ht):
            L = 1.0 - y / (ht - 1)
            cmax = oklab.max_chroma(L, h)
            edge.append((cmax, L))
            for x in range(w):
                c = min(oklab.C_MAX * x / (w - 1), cmax)
                r, g, b = oklab.oklch_to_srgb(L, c, h)
                img.setPixel(x, y, 0xFF000000 | (round(r * 255) << 16) | (round(g * 255) << 8) | round(b * 255))
        self.image, self.edge, self.image_hue = img, edge, h

    def _to_widget(self, C, L):
        return QPointF(C / oklab.C_MAX * (self.width() - 1), (1.0 - L) * (self.height() - 1))

    def paintEvent(self, _event):
        L, C, h = self.picker.lch
        if self.image is None or self.image_hue != h:
            self._render(h)
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), self.palette().window().color().darker(115))
        gamut = QPainterPath(self._to_widget(0, 1.0))
        for c, l in self.edge:
            gamut.lineTo(self._to_widget(c, l))
        gamut.lineTo(self._to_widget(0, 0.0))
        gamut.closeSubpath()
        p.save()
        p.setClipPath(gamut)
        p.drawImage(QRectF(self.rect()), self.image)
        p.restore()
        pt = self._to_widget(C, L)
        ring = QColor(Qt.black) if L > 0.6 else QColor(Qt.white)
        p.setPen(QPen(ring, 1.5))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(pt, 5, 5)

    def _pick(self, pos):
        L = 1.0 - min(1.0, max(0.0, pos.y() / max(1, self.height() - 1)))
        C = oklab.C_MAX * min(1.0, max(0.0, pos.x() / max(1, self.width() - 1)))
        self.picked.emit(L, min(C, oklab.max_chroma(L, self.picker.lch[2])))

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._pick(e.pos())

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.LeftButton:
            self._pick(e.pos())


class HueStrip(QWidget):
    picked = pyqtSignal(float)   # h

    def __init__(self, picker):
        super().__init__()
        self.picker = picker
        self.image = None
        self.image_key = None
        self.setFixedHeight(16)
        self.setCursor(Qt.CrossCursor)

    def paintEvent(self, _event):
        L, C, h = self.picker.lch
        # Keep a visible strip for greys: show hues at a moderate chroma.
        shown_c = C if C > 0.02 else 0.1
        key = (round(L, 3), round(shown_c, 3))
        if self.image is None or self.image_key != key:
            img = QImage(STRIP_RES, 1, QImage.Format_RGB32)
            for x in range(STRIP_RES):
                img.setPixelColor(x, 0, _qcolor(L, shown_c, 360.0 * x / (STRIP_RES - 1)))
            self.image, self.image_key = img, key
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawImage(QRectF(self.rect()), self.image)
        x = h / 360.0 * (self.width() - 1)
        p.setPen(QPen(QColor(Qt.black), 3))
        p.drawLine(QPointF(x, 0), QPointF(x, self.height()))
        p.setPen(QPen(QColor(Qt.white), 1))
        p.drawLine(QPointF(x, 0), QPointF(x, self.height()))

    def _pick(self, pos):
        self.picked.emit(360.0 * min(1.0, max(0.0, pos.x() / max(1, self.width() - 1))))

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._pick(e.pos())

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.LeftButton:
            self._pick(e.pos())


class OklchDocker(DockWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("OKLCH Color")
        self.lch = (0.7, 0.12, 250.0)
        self.sent_rgb = None      # last color sent to Krita, to ignore its echo

        root = QWidget(self)
        lay = QVBoxLayout(root)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(4)

        self.plane = Plane(self)
        self.strip = HueStrip(self)
        lay.addWidget(self.plane, 1)
        lay.addWidget(self.strip)

        row = QHBoxLayout()
        row.setSpacing(4)
        self.spin_l = self._spin(row, "L", 0, 100, 0.5, 1, "%")
        self.spin_c = self._spin(row, "C", 0, oklab.C_MAX, 0.005, 3, "")
        self.spin_h = self._spin(row, "h", 0, 360, 1, 1, "°")
        self.spin_h.setWrapping(True)
        lay.addLayout(row)

        row2 = QHBoxLayout()
        row2.setSpacing(4)
        self.swatch = QLabel()
        self.swatch.setFixedSize(22, 22)
        self.text = QLineEdit()
        self.text.setToolTip("oklch(L% C h) or #rrggbb, then Enter")
        self.text.returnPressed.connect(self._from_text)
        row2.addWidget(self.swatch)
        row2.addWidget(self.text, 1)
        lay.addLayout(row2)
        self.setWidget(root)

        self.plane.picked.connect(lambda L, C: self.set_lch(L, C, self.lch[2], send=True))
        self.strip.picked.connect(self._pick_hue)
        for spin in (self.spin_l, self.spin_c, self.spin_h):
            spin.valueChanged.connect(self._from_spins)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._poll_krita)
        self.timer.start(POLL_MS)
        self.set_lch(*self.lch, send=False)

    def _spin(self, row, label, lo, hi, step, decimals, suffix):
        row.addWidget(QLabel(label))
        spin = QDoubleSpinBox()
        spin.setRange(lo, hi)
        spin.setSingleStep(step)
        spin.setDecimals(decimals)
        spin.setSuffix(suffix)
        spin.setKeyboardTracking(False)
        row.addWidget(spin, 1)
        return spin

    # --- state ---------------------------------------------------------------
    def set_lch(self, L, C, h, send):
        cmax = oklab.max_chroma(L, h)
        self.lch = (L, min(C, cmax), h % 360.0)
        L, C, h = self.lch
        for spin, value in ((self.spin_l, L * 100), (self.spin_c, C), (self.spin_h, h)):
            spin.blockSignals(True)
            spin.setValue(value)
            spin.blockSignals(False)
        self.spin_c.setToolTip("Max in sRGB at this L and h: %.3f" % cmax)
        rgb = oklab.oklch_to_srgb(L, C, h)
        self.swatch.setStyleSheet("background: %s; border: 1px solid palette(mid);" % oklab.to_hex(rgb))
        self.text.setText("%s  %s" % (oklab.css_oklch(L, C, h), oklab.to_hex(rgb)))
        self.plane.update()
        self.strip.update()
        if send:
            self._send(rgb)

    def _pick_hue(self, h):
        L, C, _ = self.lch
        self.set_lch(L, C, h, send=True)

    def _from_spins(self, _value=None):
        self.set_lch(self.spin_l.value() / 100, self.spin_c.value(), self.spin_h.value(), send=True)

    def _from_text(self):
        text = self.text.text().split("  ")[0] if "oklch(" in self.text.text() else self.text.text()
        lch = oklab.parse(text, hue_if_grey=self.lch[2])
        if lch is not None:
            self.set_lch(*lch, send=True)

    # --- Krita ---------------------------------------------------------------
    def _view(self):
        win = Krita.instance().activeWindow()
        return win.activeView() if win else None

    def _send(self, rgb):
        view = self._view()
        if view is None or view.canvas() is None:
            return
        view.setForeGroundColor(ManagedColor.fromQColor(QColor.fromRgbF(*rgb), view.canvas()))
        self.sent_rgb = rgb

    def _poll_krita(self):
        if not self.isVisible():
            return
        view = self._view()
        if view is None or view.canvas() is None:
            return
        q = view.foregroundColor().colorForCanvas(view.canvas())
        rgb = (q.redF(), q.greenF(), q.blueF())
        ref = self.sent_rgb or oklab.oklch_to_srgb(*self.lch)
        if max(abs(a - b) for a, b in zip(rgb, ref)) <= 1.5 / 255:
            return   # our own color, or the same one
        self.sent_rgb = None
        self.set_lch(*oklab.srgb_to_oklch(*rgb, hue_if_grey=self.lch[2]), send=False)

    def canvasChanged(self, canvas):
        pass
