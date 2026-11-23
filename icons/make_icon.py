"""Draws the app icon (a pin, traced from a 151x182 reference image) as transparent PNGs at icon sizes.

    QT_QPA_PLATFORM=offscreen python3 icons/make_icon.py render icons      # writes icons/<size>.png
    QT_QPA_PLATFORM=offscreen python3 icons/make_icon.py check ref.png     # overlap with the reference
"""
import math, sys
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPainterPath

app = QGuiApplication([])
# geometry measured from the source, in its pixels
CX, CY, R, HOLE, TIP, TIPR = 76.0, 72.0, 64.0, 34.5, 175.0, 5.0
COLOR = QColor(229, 231, 228)

def pin_path():
    d = TIP - CY
    a = math.asin(R / d)                     # angle between the tip-to-centre line and the tangent
    t = math.pi / 2 - a                      # tangent point, measured from straight down
    lx, ly = CX - R * math.sin(t), CY + R * math.cos(t)
    rx = CX + R * math.sin(t)
    # a rounded tip: stop the straight sides a little before the point
    f = 1 - TIPR * 2.2 / math.hypot(CX - lx, TIP - ly)
    p = QPainterPath()
    p.moveTo(lx, ly)
    start_deg = 270 - math.degrees(t)        # Qt angles: 0 = 3 o'clock, counter-clockwise
    p.arcTo(QRectF(CX - R, CY - R, 2 * R, 2 * R), start_deg, -(360 - 2 * math.degrees(t)))
    p.lineTo(rx + (CX - rx) * f, ly + (TIP - ly) * f)
    p.quadTo(CX, TIP, lx + (CX - lx) * f, ly + (TIP - ly) * f)
    p.closeSubpath()
    hole = QPainterPath()
    hole.addEllipse(QPointF(CX, CY + .5), HOLE, HOLE)
    return p.subtracted(hole)

def render(size, path):
    img = QImage(size, size, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    top, bottom = CY - R, TIP
    s = size * 0.9 / (bottom - top)          # pin fills 90% of the height, centred
    g = QPainter(img)
    g.setRenderHint(QPainter.Antialiasing)
    g.translate(size / 2, size / 2)
    g.scale(s, s)
    g.translate(-CX, -(top + bottom) / 2)
    g.setPen(Qt.NoPen)
    g.setBrush(COLOR)
    g.drawPath(path)
    g.end()
    return img

path = pin_path()
if sys.argv[1] == "check":                   # overlap with the source, at its own scale
    src = QImage(sys.argv[2])
    img = QImage(src.size(), QImage.Format_ARGB32); img.fill(Qt.transparent)
    g = QPainter(img); g.setRenderHint(QPainter.Antialiasing); g.setPen(Qt.NoPen); g.setBrush(Qt.white); g.drawPath(path); g.end()
    inter = union = 0
    for y in range(src.height()):
        for x in range(src.width()):
            a, b = src.pixelColor(x, y).red() > 128, img.pixelColor(x, y).alpha() > 128
            inter += a and b; union += a or b
    print(f"IoU {inter / union:.4f}")
else:
    for n in (16, 22, 24, 32, 48, 64, 128, 256, 512):
        render(n, path).save(f"{sys.argv[2]}/{n}.png")
