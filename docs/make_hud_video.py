"""Render the demo video of the on-screen gesture guide from its own drawing code.

Run from anywhere:  QT_QPA_PLATFORM=offscreen python3 docs/make_hud_video.py
Offscreen, with a simulated A+ (no personal data). Writes the frames and hud-demo.mp4 /
hud-demo.gif into a temporary folder (printed at the end); docs/images/hud-demo.gif is the
GIF made smaller (fps 12, 720 px, 96 colours).
"""
import math
import tempfile
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "kloopy"))

from PyQt6.QtCore import QPoint, QPointF, Qt  # noqa: E402
from PyQt6.QtGui import QColor, QFont, QImage, QLinearGradient, QPainter, QPainterPath, QPen  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

app = QApplication([])

from kloopy import hud  # noqa: E402
from kloopy import hud_link  # noqa: E402
from kloopy.devices import MODELS_BY_ID  # noqa: E402
from kloopy.hid_device import MockPloopyDevice  # noqa: E402

hud_link.load_macro_names = lambda m, serial="": {}
hud_link.load_layer_names = lambda m, serial="": {0: "Base", 3: "Desktops"}

OUT = Path(tempfile.mkdtemp(prefix="kloopy-video-"))
FRAMES = OUT / "frames"
FRAMES.mkdir(exist_ok=True)
for f in FRAMES.glob("*.png"):
    f.unlink()
W, H, FPS = 1280, 720, 30

dev = MockPloopyDevice(model=MODELS_BY_ID["aplus"], simulate_custom_firmware=True)
link = hud.DeviceLink(dev, "demo")
link.start()

frame_no = 0


def backdrop(p: QPainter) -> None:
    g = QLinearGradient(0, 0, W, H)
    g.setColorAt(0.0, QColor("#2a3346"))
    g.setColorAt(1.0, QColor("#11151d"))
    p.fillRect(0, 0, W, H, g)
    # a faint "window" so the overlay reads as on top of a desktop
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(255, 255, 255, 16))
    p.drawRoundedRect(90, 70, 520, 330, 12, 12)
    p.drawRoundedRect(700, 360, 480, 300, 12, 12)


def pointer(p: QPainter, at: QPointF) -> None:
    path = QPainterPath()
    x, y = at.x(), at.y()
    path.moveTo(x, y)
    path.lineTo(x, y + 22)
    path.lineTo(x + 6, y + 17)
    path.lineTo(x + 10, y + 26)
    path.lineTo(x + 14, y + 24)
    path.lineTo(x + 10, y + 15)
    path.lineTo(x + 17, y + 15)
    path.closeSubpath()
    p.setPen(QPen(QColor("black"), 1.5))
    p.setBrush(QColor("white"))
    p.drawPath(path)


def caption(p: QPainter, text: str) -> None:
    f = QFont()
    f.setPixelSize(26)
    f.setBold(True)
    p.setFont(f)
    p.setPen(QColor(235, 238, 245))
    p.drawText(40, H - 40, text)


def emit(ring, at: QPoint, text: str, show_ring: bool = True) -> None:
    global frame_no
    img = QImage(W, H, QImage.Format.Format_ARGB32)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    backdrop(p)
    if show_ring and ring.opacity > 0:
        pm = ring.grab()
        size = ring.ring_size
        top_left = QPoint(at.x() - size // 2 - ring.ring_x(), at.y() - size // 2)
        p.drawPixmap(top_left, pm)
    pointer(p, QPointF(at))
    caption(p, text)
    p.end()
    img.save(str(FRAMES / f"f{frame_no:05d}.png"))
    frame_no += 1


def scene(settings: hud.HudSettings, layer: int, text: str, at: QPoint, circles: float, fire: int,
          panel: bool = False) -> None:
    ring = hud.GestureRing("window", settings.size)
    ring.apply_look(settings)
    ring.set_labels(link.labels_for(layer), False, "")
    ring.set_layer_color(link.layer_color(layer))
    ring.set_layer(layer, link.layer_names.get(layer, ""))
    if panel:
        ring.set_buttons([], link.layer_title(layer), picture=lambda w, h: link.picture(layer, w, h))
    ring.begin(40)
    # pause before the ring (the hold delay), pointer still
    for _ in range(int(FPS * 0.5)):
        emit(ring, at, text, show_ring=False)
    # fade in, then roll the ball round (the capped total: the direction follows quickly)
    steps = int(FPS * 1.6 * circles)
    for i in range(steps):
        ring.opacity = min(1.0, i / 6)
        a = 2 * math.pi * circles * i / steps - math.pi / 2
        r = 70
        x, y = int(r * math.cos(a)), int(r * math.sin(a))
        ring.move_to(x, y, _direction(x, y) if i >= 4 else hud.GESTURE_NONE)
        emit(ring, at, text)
    # settle on the direction to fire, release: it flashes, then the ring fades
    ang = math.radians(45 * fire)
    for i in range(int(FPS * 0.6)):
        ring.move_to(int(80 * math.cos(ang)), int(80 * math.sin(ang)), fire)
        emit(ring, at, text)
    ring.flash(fire)
    for _ in range(int(FPS * 0.45)):
        emit(ring, at, text)
    for i in range(int(FPS * 0.35)):
        ring.opacity = max(0.0, 1 - i / (FPS * 0.35))
        emit(ring, at, text)
    for _ in range(int(FPS * 0.4)):
        emit(ring, at, text, show_ring=False)
    ring.deleteLater()


def _direction(x: int, y: int) -> int:
    d = math.degrees(math.atan2(y, x))
    return int(((d + 360 + 22.5) % 360) // 45) % 8


scene(hud.HudSettings(size=380), 0, "Hold the gesture button and roll: the ring follows",
      QPoint(640, 330), circles=1.5, fire=0)
scene(hud.HudSettings(size=380, style="minimal"), 3, "Minimal style: only what fires",
      QPoint(640, 330), circles=1.0, fire=6)
scene(hud.HudSettings(size=340, style="labels", buttons="picture"), 3,
      "Labels only, with the trackball's buttons beside it", QPoint(420, 340), circles=1.0, fire=4,
      panel=True)

print("frames:", frame_no)
mp4 = OUT / "hud-demo.mp4"
subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(FPS), "-i", str(FRAMES / "f%05d.png"),
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", str(mp4)], check=True)
gif = OUT / "hud-demo.gif"
subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(mp4), "-vf",
                "fps=12,scale=720:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=96:stats_mode=diff[p];"
                "[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle",
                str(gif)], check=True)
print(mp4, mp4.stat().st_size // 1024, "KB;", gif, gif.stat().st_size // 1024, "KB")
