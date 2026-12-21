"""Đua xúc xắc với Herta bằng giọng nói.

Trong Auris, nói “Roll dice” để mở khay, bấm viên của bạn để đổ
và nói “Stop” để đóng.

Chạy thử không cần Qt bằng python features/f05_herta_dice/__init__.py.
Nhận giọng offline cần vosk==0.3.45 và models/vosk-model-small-en-us-0.15.
Hiệu ứng âm thanh tùy chọn đặt tại media/dice_roll.ogg và media/dice_land.ogg.
"""

from array import array
import json
import logging
from math import cos, hypot, isfinite, pi, sin, tau
from os import getenv
from pathlib import Path
from queue import Empty, Full, Queue
from random import choice, randint
import re
import sys
from threading import Event, Thread
from time import monotonic
from unicodedata import normalize


FEATURE_META = {
    "id": "f05_herta_dice",
    "name": "Đua xúc xắc với Herta",
    "description": "Đua tới đích qua 20 ô thưởng phạt bằng hai viên xúc xắc.",
    "author": "Auris",
    "hardware": ["mic"],
    "default_enabled": True,
}

START_TEXT = "Ai tới đích trước thì thắng. Đừng trách ta nếu đổ trúng ô phạt nhé!"
STOP_TEXT = "Được rồi, ta cất xúc xắc đây."
ROUND_LINES = {
    "win": ("angry", (
        ("Hừ, viên của ngươi hôm nay nhiệt tình nhỉ.", "dice_win_01.ogg"),
        ("Được, ván này ta chịu. Đổ tiếp!", "dice_win_02.ogg"),
        ("Cười bé thôi. Vẫn còn ván sau đấy.", "dice_win_03.ogg"),
    )),
    "loss": ("smug", (
        ("Thấy chưa? Ta còn chưa kịp chọn viên đẹp.", "dice_loss_01.ogg"),
        ("Lại đây, ta cho ngươi cơ hội gỡ.", "dice_loss_02.ogg"),
        ("Ngươi vừa thua ta hay thua chính viên xúc xắc của mình vậy?", "dice_loss_03.ogg"),
    )),
}

DEFAULT_ROUND_INTERVAL_SEC = 2.0
ROLL_DURATION_MS = 3000
CAPTION_DURATION_MS = 2600
FIREWORKS_DURATION_SEC = 2.8
MOVE_STEP_MS = 185
START_COMMAND = "roll dice"
STOP_COMMAND = "stop"
COMMAND_HELP = "Gõ “Roll dice” để mở khay, nhấn Enter để đổ, hoặc gõ “Stop” để kết thúc."
VOICE_MODEL = "vosk-model-small-en-us-0.15"
STOP_WORD_CONFIDENCE = 0.82
LOG = logging.getLogger(FEATURE_META["id"])

# Each entry specifies the label, the effect shown on the board, and its rule.
BOARD_TILES = (
    ("Xuất phát", "Bắt đầu", "edge", 0),
    ("Tiếp lực", "+1 ô", "bonus", 1),
    ("Trượt chân", "−2 ô", "penalty", -2),
    ("Tăng tốc", "+2 ô", "bonus", 2),
    ("Cửa kẹt", "−1 ô", "penalty", -1),
    ("Khiên", "Chặn phạt", "shield", 0),
    ("Đường hầm", "+3 ô", "bonus", 3),
    ("Vấp dây", "−2 ô", "penalty", -2),
    ("Tiếp lực", "+1 ô", "bonus", 1),
    ("Ngã rẽ", "+1 hay +3/−2", "fork", 0),
    ("Sàn trơn", "−2 ô", "penalty", -2),
    ("Lò xo", "+2 ô", "bonus", 2),
    ("Cửa kẹt", "−1 ô", "penalty", -1),
    ("Khiên", "Chặn phạt", "shield", 0),
    ("Đường hầm", "+3 ô", "bonus", 3),
    ("Vấp dây", "−2 ô", "penalty", -2),
    ("Tiếp lực", "+1 ô", "bonus", 1),
    ("Sàn trơn", "−2 ô", "penalty", -2),
    ("Bệ phóng", "+2 ô", "bonus", 2),
    ("Đích", "Về đích", "edge", 0),
)
BOARD_CELLS = (
    tuple((5, column) for column in range(6))
    + tuple((row, 5) for row in range(4, -1, -1))
    + tuple((0, column) for column in range(4, -1, -1))
    + tuple((row, 0) for row in range(1, 5))
)
FINISH = len(BOARD_TILES) - 1
RACERS = {"player": "Bạn", "herta": "Herta"}
TILE_COLORS = {
    "Xuất phát": ("#007d78", "#d3f6ea"),
    "Tiếp lực": ("#097b91", "#d3f3fa"),
    "Trượt chân": ("#bf4049", "#ffe0e1"),
    "Tăng tốc": ("#377623", "#e6f6c8"),
    "Cửa kẹt": ("#a95315", "#ffead4"),
    "Khiên": ("#2a5fbd", "#dceaff"),
    "Đường hầm": ("#763eaa", "#eedfff"),
    "Vấp dây": ("#af365f", "#ffdeeb"),
    "Ngã rẽ": ("#886104", "#fff1b8"),
    "Sàn trơn": ("#b24c2b", "#ffe1d7"),
    "Lò xo": ("#227946", "#d9f8df"),
    "Bệ phóng": ("#5a4bc3", "#e5e1ff"),
    "Đích": ("#99590b", "#ffeab5"),
}

DIE_PIPS = (
    ((0, 0),),
    ((-1, -1), (1, 1)),
    ((-1, -1), (0, 0), (1, 1)),
    ((-1, -1), (1, -1), (-1, 1), (1, 1)),
    ((-1, -1), (1, -1), (0, 0), (-1, 1), (1, 1)),
    ((-1, -1), (1, -1), (-1, 0), (1, 0), (-1, 1), (1, 1)),
)

# Each face has an outward normal and two axes along the surface.
DIE_FACES = (
    ((0, 1, 0), (1, 0, 0), (0, 0, -1)),
    ((0, 0, 1), (1, 0, 0), (0, 1, 0)),
    ((1, 0, 0), (0, 0, -1), (0, 1, 0)),
    ((-1, 0, 0), (0, 0, 1), (0, 1, 0)),
    ((0, 0, -1), (-1, 0, 0), (0, 1, 0)),
    ((0, -1, 0), (1, 0, 0), (0, 0, 1)),
)

# Model pitch and roll required to place each result on the upward face.
TOP_FACE_ANGLES = ((0, 0), (-pi / 2, 0), (0, pi / 2),
                   (0, -pi / 2), (pi / 2, 0), (pi, 0))


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def cross(a, b):
    ax, ay, az = a
    bx, by, bz = b
    return ay * bz - az * by, az * bx - ax * bz, ax * by - ay * bx


def die_surface(face, u, v, depth=1.0):
    normal, right, up = face
    return tuple(depth * n + u * r + v * t for n, r, t in zip(normal, right, up))


def rounded_vertex(vertex):
    corner = tuple(max(-0.76, min(0.76, axis)) for axis in vertex)
    offset = tuple(axis - inner for axis, inner in zip(vertex, corner))
    factor = 0.24 / hypot(*offset)
    return tuple(inner + delta * factor for inner, delta in zip(corner, offset))


def make_die_geometry():
    coordinates = (-1.0, -0.90, -0.76, 0.76, 0.90, 1.0)
    spans = tuple(zip(coordinates, coordinates[1:]))
    patches, faces = [], []
    for value, face in enumerate(DIE_FACES, 1):
        for u0, u1 in spans:
            for v0, v1 in spans:
                corners = tuple(rounded_vertex(die_surface(face, u, v))
                                for u, v in ((u0, v0), (u1, v0), (u1, v1), (u0, v1)))
                a, b, _, d = corners
                normal = cross(tuple(y - x for x, y in zip(a, b)),
                               tuple(y - x for x, y in zip(a, d)))
                length = hypot(*normal)
                patches.append((tuple(x / length for x in normal), corners))
        radius = 0.16 if value == 1 else 0.118
        circles = [
            tuple(die_surface(face, x * 0.42 + radius * cos(tau * step / 16),
                              y * 0.42 + radius * sin(tau * step / 16), 1.002)
                  for step in range(16))
            for x, y in DIE_PIPS[value - 1]
        ]
        faces.append((value, face[0], circles))
    return patches, faces


def die_rotation(pitch, roll, yaw):
    """Rotate in model space, then apply the fixed view of the table."""
    cx, sx = cos(pitch), sin(pitch)
    cz, sz = cos(roll), sin(roll)
    cy, sy = cos(yaw - 0.42), sin(yaw - 0.42)
    cv, sv = cos(0.92), sin(0.92)

    def rotate(point):
        x, y, z = point
        y, z = cx * y - sx * z, sx * y + cx * z
        x, y = cz * x - sz * y, sz * x + cz * y
        x, z = cy * x + sy * z, -sy * x + cy * z
        return x, cv * y - sv * z, sv * y + cv * z

    return rotate


def parse_command(text):
    words = re.findall(r"[^\W_]+", normalize("NFC", text).casefold())
    command = " ".join(words)
    if command == START_COMMAND:
        return "start"
    if command == STOP_COMMAND:
        return "stop"
    return None


def confirmed_stop(result):
    words = result.get("result") or ()
    return (parse_command(result.get("text", "")) == "stop"
            and bool(words)
            and all(word.get("conf", 0) >= STOP_WORD_CONFIDENCE for word in words))


class DiceRace:
    def __init__(self):
        self.active = False
        self.positions = dict.fromkeys(RACERS, 0)
        self.shields = set()
        self.winner = None

    def start(self):
        if self.active and self.winner is None:
            return False
        self.active = True
        self.positions = dict.fromkeys(RACERS, 0)
        self.shields.clear()
        self.winner = None
        return True

    def stop(self):
        was_active = self.active
        self.active = False
        return was_active

    def move(self, racer, distance):
        destination = max(0, min(FINISH, self.positions[racer] + distance))
        self.positions[racer] = destination
        if destination == FINISH:
            self.winner = racer
        return destination

    def apply_tile(self, racer, take_risk=False):
        title, _, effect, distance = BOARD_TILES[self.positions[racer]]
        had_shield = racer in self.shields
        self.shields.discard(racer)
        if effect == "shield":
            self.shields.add(racer)
            return self.positions[racer], f"{RACERS[racer]} nhận khiên cho lượt sau."
        if effect == "fork":
            distance = choice((3, -2)) if take_risk else 1
        if distance < 0 and had_shield:
            return self.positions[racer], f"Khiên đã chặn ô {title} cho {RACERS[racer]}."
        if distance:
            message = f"{title} · {RACERS[racer]} {'tiến' if distance > 0 else 'lùi'} {abs(distance)} ô."
        else:
            message = ""
        return self.move(racer, distance), message


def next_racer(racer, face):
    if face == 6:
        return racer
    return "herta" if racer == "player" else "player"


def round_interval(ctx):
    try:
        value = float(ctx.get_setting("round_interval_sec", DEFAULT_ROUND_INTERVAL_SEC))
        if isfinite(value) and 0 < value * 1000 <= 2_147_483_647:
            return value
    except (TypeError, ValueError, OverflowError):
        pass
    LOG.warning("round_interval_sec không hợp lệ. Dùng 2 giây.")
    return DEFAULT_ROUND_INTERVAL_SEC


class VoiceInput:
    """Recognize commands from shared microphone PCM without recording files."""

    def __init__(self, ctx, emit):
        self.ctx = ctx
        self.emit = emit
        self.stopped = Event()
        self.playing = Event()
        self.packets = Queue(maxsize=8)

    def start(self):
        Thread(target=self.run, name="HertaDiceVoice", daemon=True).start()

    def stop(self):
        self.stopped.set()

    def set_playing(self, playing):
        if playing:
            self.playing.set()
        else:
            self.playing.clear()

    def receive(self, pcm, rate):
        if not self.stopped.is_set():
            try:
                self.packets.put_nowait((monotonic(), pcm, rate))
            except Full:
                pass

    def report(self, kind, text):
        if not self.stopped.is_set():
            self.emit((self, kind, text))

    def run(self):
        hub = self.ctx.hardware
        subscribed = False
        diagnostics = getenv("AURIS_F05_VOICE_DEBUG") == "1"
        next_level = 0.0
        last_text = ""
        candidate = None
        candidate_since = 0.0
        try:
            from vosk import KaldiRecognizer, Model

            path = Path(self.ctx.dir) / self.ctx.get_setting("voice_model_path", f"models/{VOICE_MODEL}")
            if not path.is_dir():
                raise FileNotFoundError(path)
            model = Model(str(path.resolve()))
            if self.stopped.is_set():
                return
            command_words = set(START_COMMAND.split()) | set(STOP_COMMAND.split())
            if any(model.vosk_model_find_word(word) < 0 for word in command_words):
                raise ValueError("Model không hỗ trợ các từ trong lệnh tiếng Anh của f05.")
            start_grammar = json.dumps([START_COMMAND, "[unk]"])
            recognizer = None
            recognizer_playing = None
            awaiting_window_since = None
            sample_rate = 0
            last_packet = None
            hub.subscribe_mic_pcm(self.receive)
            subscribed = True
            self.report("status", "Đang chờ micro…")
            while not self.stopped.is_set():
                try:
                    stamp, pcm, rate = self.packets.get(timeout=0.25)
                except Empty:
                    continue
                if self.stopped.is_set():
                    break
                if monotonic() - stamp > 1.0:
                    continue
                playing = self.playing.is_set()
                mode_changed = playing != recognizer_playing
                if mode_changed or rate != sample_rate:
                    if playing:
                        # Decode ordinary speech so it can compete with the stop command.
                        recognizer = KaldiRecognizer(model, rate)
                        recognizer.SetWords(True)
                    else:
                        recognizer = KaldiRecognizer(model, rate, start_grammar)
                    recognizer_playing = playing
                    awaiting_window_since = None
                    sample_rate = rate
                    candidate = None
                    last_text = ""
                    if playing:
                        self.report("status", "Đang chơi. Nói “Stop” để đóng khay.")
                    else:
                        self.report("status", "Đang chờ lệnh “Roll dice”.")
                elif awaiting_window_since is not None:
                    if stamp - awaiting_window_since < 1.5:
                        continue
                    awaiting_window_since = None
                    candidate = None
                    recognizer.Reset()
                elif last_packet is not None and stamp - last_packet > 0.60:
                    recognizer.Reset()
                    candidate = None
                last_packet = stamp
                final = recognizer.AcceptWaveform(pcm)
                result = json.loads(recognizer.Result() if final else recognizer.PartialResult())
                text = result.get("text" if final else "partial", "")
                if playing:
                    command = "stop" if final and confirmed_stop(result) else None
                else:
                    command = "start" if parse_command(text) == "start" else None
                if diagnostics:
                    if stamp >= next_level:
                        samples = array("h", pcm)
                        peak = max(map(abs, samples), default=0) / 32768
                        LOG.info("Tín hiệu mic: %.1f%%", peak * 100)
                        next_level = stamp + 2.0
                    if text and (text != last_text or final):
                        LOG.info("Nhận dạng %s: %r", "chốt" if final else "tạm", text)
                    last_text = "" if final else text
                if final:
                    candidate = None
                elif command != candidate:
                    candidate, candidate_since = command, stamp
                elif command and stamp - candidate_since >= 0.20:
                    final = True
                    candidate = None
                    recognizer.Reset()
                if command and final:
                    awaiting_window_since = stamp
                    LOG.info("Đã nhận lệnh “%s”.", START_COMMAND if command == "start" else STOP_COMMAND)
                    self.report("command", command)
        except Exception as exc:
            if not self.stopped.is_set():
                LOG.warning("Nhận giọng nói của f05 chưa sẵn sàng: %s", exc)
        finally:
            if subscribed:
                hub.unsubscribe_mic_pcm(self.receive)


def setup(ctx):
    from PySide6.QtCore import QPointF, QRectF, QTimer, QUrl, Qt, Signal, Slot
    from PySide6.QtGui import QBrush, QColor, QCursor, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
    from PySide6.QtWidgets import (
        QAbstractButton, QApplication, QFrame, QGridLayout, QLabel,
        QPushButton, QHBoxLayout, QVBoxLayout, QWidget,
    )

    app = QApplication.instance()
    if app is None or getattr(app, "_auris_dice_window", None) is not None:
        return

    patches, faces = make_die_geometry()
    avatar = QPixmap(str(Path(ctx.dir).resolve().parents[1] / "assets" / "avatar" / "idle.png"))
    herta_head = avatar.copy(round(avatar.width() * .31), round(avatar.height() * .016),
                            round(avatar.width() * .40), round(avatar.height() * .39))

    class Die(QAbstractButton):
        def __init__(self, name, direction):
            super().__init__()
            self.direction = direction
            self.turn = direction * 0.23
            self.face = 1
            self.angles = (0.0, 0.0, self.turn)
            self.origin = self.target = self.angles
            self.hop = self.slide = 0
            self.setAccessibleName(name)
            self.setAccessibleDescription("1 điểm")
            self.setMinimumSize(176, 194)

        def start_roll(self, result):
            self.origin = tuple((angle + pi) % tau - pi for angle in self.angles)
            pitch, roll = TOP_FACE_ANGLES[result - 1]
            self.target = (pitch, roll, self.turn + (result - 3) * 0.09)
            self.setAccessibleDescription("Đang lăn")

        def animate(self, progress):
            ease = 1 - (1 - progress) ** 2.5
            turns = (tau, self.direction * tau, self.direction * tau)
            self.angles = tuple(a + (b + spin - a) * ease
                                for a, b, spin in zip(self.origin, self.target, turns))
            # Two decreasing bounces, followed by a short settling motion.
            if progress < 0.46:
                airtime, height = progress / 0.46, 0.53
            elif progress < 0.75:
                airtime, height = (progress - 0.46) / 0.29, 0.23
            else:
                airtime, height = (progress - 0.75) / 0.25, 0.08
            self.hop = height * 4 * airtime * (1 - airtime)
            self.slide = self.direction * -0.44 * (1 - progress) ** 2
            self.update()

        def settle(self, result):
            self.face = result
            self.angles = self.target
            self.hop = self.slide = 0
            self.setAccessibleDescription(f"{result} điểm")
            self.update()

        def paintEvent(self, _event):
            rotate = die_rotation(*self.angles)
            scale = min(self.width() / 3.8, self.height() / 4.2)
            camera = 5.8
            light = (-0.42, 0.71, 0.57)
            vertices = {}

            def project(point):
                x, y, z = point
                zoom = camera / (camera - z)
                return QPointF((x * zoom + self.slide) * scale, -y * zoom * scale)

            painter = QPainter(self)
            try:
                painter.setRenderHint(QPainter.RenderHint.Antialiasing)
                painter.translate(self.width() / 2, self.height() * 0.56)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(8, 17, 34, int(78 - 68 * self.hop)))
                painter.drawEllipse(QRectF(
                    (self.slide - 1.08) * scale, 1.37 * scale, 2.16 * scale, 0.34 * scale))

                visible = []
                for normal, corners in patches:
                    normal = rotate(normal)
                    points = []
                    for point in corners:
                        if point not in vertices:
                            vertices[point] = rotate(point)
                        points.append(vertices[point])
                    if camera * normal[2] <= dot(normal, points[0]):
                        continue
                    glow = max(0.0, dot(normal, light))
                    gray = round(181 + 74 * glow)
                    color = QColor(gray - 7, gray - 2, gray)
                    polygon = QPolygonF([project(point) for point in points])
                    visible.append((sum(point[2] for point in points), color, polygon))
                visible.sort(key=lambda patch: patch[0])
                lowest = max(point.y() for _, _, polygon in visible for point in polygon)
                painter.translate(0, (1.47 - self.hop) * scale - lowest)
                for _, color, polygon in visible:
                    painter.setBrush(color)
                    painter.setPen(QPen(color, 0.45))
                    painter.drawPolygon(polygon)

                painter.setPen(Qt.PenStyle.NoPen)
                for value, normal, circles in faces:
                    if rotate(normal)[2] * camera <= 1.002:
                        continue
                    painter.setBrush(QColor("#a91226" if value in (1, 4) else "#183b9f"))
                    for circle in circles:
                        painter.drawPolygon(QPolygonF([project(rotate(point)) for point in circle]))
            finally:
                painter.end()

    class Pawn(QWidget):
        def __init__(self, role, parent):
            super().__init__(parent)
            self.role = role
            self.swing = 0.0
            self.setFixedSize(39, 47)
            self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            self.setAccessibleName(f"Nhân vật {RACERS[role]}")

        def stride(self, phase):
            self.swing = sin(tau * phase)
            self.update()

        def paintEvent(self, _event):
            p = QPainter(self)
            herta = self.role == "herta"
            suit = QColor("#644390" if herta else "#1376a7")
            trim = QColor("#f9e2a3" if herta else "#aee5ff")
            ink = QColor("#25223c")
            try:
                p.setRenderHint(QPainter.RenderHint.Antialiasing)
                p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(24, 39, 61, 52))
                p.drawEllipse(QRectF(5, 39, 29, 7))
                p.translate(0, -abs(self.swing) * 1.6)
                for side in (-1, 1):
                    x = 19.5 + side * 4
                    foot = x + side * self.swing * 5
                    p.setPen(QPen(ink, 4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                    p.drawLine(QPointF(x, 32), QPointF(foot, 41))
                    p.drawLine(QPointF(foot, 41), QPointF(foot + side * 3, 41))
                    p.setPen(QPen(suit, 4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                    p.drawLine(QPointF(19.5 + side * 7, 26),
                               QPointF(19.5 + side * (10 - self.swing * 2), 32))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(suit)
                if herta:
                    p.drawPolygon(QPolygonF([QPointF(14, 23), QPointF(25, 23),
                                             QPointF(30, 36), QPointF(9, 36)]))
                else:
                    p.drawRoundedRect(QRectF(12, 23, 15, 13), 4, 4)
                p.setBrush(trim)
                p.drawRoundedRect(QRectF(17, 27, 5, 6), 2, 2)
                if herta and not herta_head.isNull():
                    p.drawPixmap(QRectF(5, 0, 29, 28), herta_head, QRectF(herta_head.rect()))
                else:
                    p.setBrush(QColor("#edb18c" if not herta else "#f4c49e"))
                    p.drawRoundedRect(QRectF(9, 5, 21, 21), 9, 9)
                    p.setBrush(suit if not herta else QColor("#d2a75a"))
                    p.drawRoundedRect(QRectF(8, 3, 23, 10), 5, 5)
                    p.setBrush(ink)
                    for eye in (15.5, 23.5):
                        p.drawEllipse(QPointF(eye, 17), 1.2, 1.6)
            finally:
                p.end()

    class Celebration(QWidget):
        bursts = (
            (.05, .18, .32, "#ff5da2"),
            (.24, .82, .34, "#8ba4ff"),
            (.72, .31, .20, "#3ce9cf"),
            (1.02, .71, .20, "#ffd368"),
            (1.52, .17, .56, "#d18bff"),
            (1.82, .83, .55, "#ff7777"),
        )

        def __init__(self, parent):
            super().__init__(parent)
            self.started = None
            self.setAccessibleName("Cúp chiến thắng và pháo hoa")
            self.winner = QLabel()
            self.winner.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.winner.setStyleSheet("color: #fff3d3; font-size: 25px; font-weight: 700;")
            self.replay_button = QPushButton("Đua lại")
            self.replay_button.setMinimumWidth(146)
            self.replay_button.setCursor(Qt.CursorShape.PointingHandCursor)
            self.replay_button.setStyleSheet("""
                QPushButton { background: #ffca58; color: #33200a; border: 1px solid #ffdf8c;
                              border-radius: 9px; padding: 9px 16px; font-weight: 700; }
                QPushButton:hover { background: #ffe18e; }
            """)
            controls = QVBoxLayout(self)
            controls.setContentsMargins(18, 12, 18, 48)
            controls.setSpacing(14)
            controls.addStretch()
            controls.addWidget(self.winner)
            controls.addWidget(self.replay_button, 0, Qt.AlignmentFlag.AlignHCenter)
            self.timer = QTimer(self)
            self.timer.setInterval(16)
            self.timer.timeout.connect(self.animate)
            self.hide()

        def celebrate(self, winner):
            self.setGeometry(self.parentWidget().rect())
            self.winner.setText(f"{RACERS[winner]} về đích trước!")
            self.started = monotonic()
            self.show()
            self.raise_()
            self.timer.start()

        def animate(self):
            if self.started is None:
                return
            if monotonic() - self.started >= FIREWORKS_DURATION_SEC:
                self.timer.stop()
            self.update()

        def reset(self):
            self.timer.stop()
            self.started = None
            self.winner.clear()
            self.hide()

        def paintEvent(self, _event):
            if self.started is None:
                return
            age = monotonic() - self.started
            p = QPainter(self)
            try:
                p.setRenderHint(QPainter.RenderHint.Antialiasing)
                p.fillRect(self.rect(), QColor(5, 11, 24, round(224 * min(1, age / .22))))
                self.draw_fireworks(p, age)
                self.draw_cup(p, age)
            finally:
                p.end()

        def draw_fireworks(self, p, age):
            radius = min(self.height() * .24, self.width() * .20)
            for delay, x, y, color in self.bursts:
                progress = (age - delay) / .92
                if not 0 <= progress < 1:
                    continue
                ink = QColor(color)
                ink.setAlphaF((1 - progress) ** 1.25)
                p.setPen(QPen(ink, 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                origin_x, origin_y = x * self.width(), y * self.height()
                expansion = 1 - (1 - progress) ** 2
                for i in range(21):
                    angle = tau * i / 21 + delay
                    distance = radius * (.58 + .10 * (i % 5))
                    dx, dy = cos(angle) * distance, sin(angle) * distance
                    tail = max(0, expansion - .12)
                    fall = radius * progress * progress * .32
                    p.drawLine(QPointF(origin_x + dx * tail, origin_y + dy * tail + fall),
                               QPointF(origin_x + dx * expansion, origin_y + dy * expansion + fall))

        def draw_cup(self, p, age):
            size = min(1.75, self.height() / 200, self.width() / 220)
            intro = min(1, age / .28)
            p.translate(self.width() / 2, self.height() * .43)
            size *= .72 + .28 * (1 - (1 - intro) ** 2)
            p.scale(size, size)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 198, 73, 42))
            p.drawEllipse(QRectF(-52, -51, 104, 104))

            gold = QLinearGradient(-34, -40, 35, 37)
            gold.setColorAt(0, QColor("#fff3a0"))
            gold.setColorAt(.46, QColor("#f5b72e"))
            gold.setColorAt(1, QColor("#ba6c12"))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor("#cb8217"), 5))
            for side in (-1, 1):
                handle = QPainterPath(QPointF(side * 26, -24))
                handle.cubicTo(side * 57, -34, side * 48, 2, side * 23, 6)
                p.drawPath(handle)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(gold))
            p.drawRoundedRect(QRectF(-5, 7, 10, 27), 4, 4)
            p.drawRoundedRect(QRectF(-23, 31, 46, 10), 4, 4)
            cup = QPainterPath(QPointF(-30, -31))
            cup.lineTo(30, -31)
            cup.cubicTo(29, -5, 19, 15, 0, 15)
            cup.cubicTo(-19, 15, -29, -5, -30, -31)
            cup.closeSubpath()
            p.drawPath(cup)
            p.setBrush(QColor("#fff0b5"))
            star = [QPointF(sin(tau * i / 10) * (12 if i % 2 == 0 else 5),
                            -12 - cos(tau * i / 10) * (12 if i % 2 == 0 else 5))
                    for i in range(10)]
            p.drawPolygon(QPolygonF(star))

    class DiceWindow(QWidget):
        voice_event = Signal(object)
        test_requested = Signal()

        def __init__(self):
            super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint)
            self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
            self.setWindowTitle(FEATURE_META["name"])
            self.setObjectName("race_board")
            self.setStyleSheet("""
                #race_board { background: #f3e5cd; border: 1px solid #b69768; }
                QLabel { color: #183043; }
                QPushButton { background: #244f68; color: white; border: 1px solid #6d96b9;
                              border-radius: 8px; padding: 6px 10px; }
                QPushButton:hover { background: #34627e; }
            """)
            self.game = DiceRace()
            self.interval = DEFAULT_ROUND_INTERVAL_SEC
            self.shutting_down = False
            self.voice_input = None
            self.roll_started = 0.0
            self.phase = "idle"
            self.racer = "player"
            self.last_roll = None
            self.shown_positions = dict.fromkeys(RACERS, 0)
            self.movement = None
            self.step_started = 0.0
            self.rolling_die = None
            self.rolling_value = None
            self.avatar_display = {}
            self.own_caption = None
            self.voice_event.connect(self.handle_voice, Qt.ConnectionType.QueuedConnection)
            self.test_requested.connect(lambda: self.process_command("start"),
                                        Qt.ConnectionType.QueuedConnection)

            grid = QGridLayout(self)
            grid.setContentsMargins(12, 12, 12, 12)
            grid.setSpacing(6)
            self.tiles = []
            for index, ((row, column), tile) in enumerate(zip(BOARD_CELLS, BOARD_TILES)):
                grid.addWidget(self.make_tile(index, tile), row, column)
            panel = QWidget()
            grid.addWidget(panel, 1, 1, 4, 4)
            center = QGridLayout(panel)
            center.setContentsMargins(8, 0, 8, 0)
            center.setColumnStretch(0, 1)
            center.setColumnStretch(1, 1)
            self.positions = {role: QLabel() for role in RACERS}
            self.player_die, self.herta_die = Die("Bạn", 1), Die("Herta", -1)
            self.player_die.clicked.connect(self.begin_roll)
            self.player_die.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            self.player_die.setCursor(Qt.CursorShape.PointingHandCursor)
            self.player_die.setToolTip("Bấm để đổ xúc xắc của bạn")
            self.player_die.setEnabled(False)
            self.herta_die.setEnabled(False)
            for column, (role, die) in enumerate(zip(RACERS, (self.player_die, self.herta_die))):
                heading = QLabel(RACERS[role])
                heading_font = heading.font()
                heading_font.setPointSize(17)
                heading_font.setBold(True)
                heading.setFont(heading_font)
                heading.setAlignment(Qt.AlignmentFlag.AlignCenter)
                position = self.positions[role]
                position.setAlignment(Qt.AlignmentFlag.AlignCenter)
                position.setAccessibleName(f"Vị trí của {RACERS[role]}")
                center.addWidget(heading, 0, column)
                center.addWidget(position, 1, column)
                die.setMinimumSize(146, 135)
                center.addWidget(die, 2, column)
            self.turn_status = QLabel()
            self.turn_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.turn_status.setWordWrap(True)
            self.turn_status.setMinimumHeight(36)
            center.addWidget(self.turn_status, 3, 0, 1, 2)
            controls = QHBoxLayout()
            self.safe_button = QPushButton("Chắc ăn · +1")
            self.risk_button = QPushButton("Liều · +3 hoặc −2")
            self.safe_button.clicked.connect(lambda: self.choose_fork(False))
            self.risk_button.clicked.connect(lambda: self.choose_fork(True))
            for button in (self.safe_button, self.risk_button):
                button.hide()
                controls.addWidget(button)
            center.addLayout(controls, 4, 0, 1, 2)
            self.pawns = {role: Pawn(role, self) for role in RACERS}
            self.celebration = Celebration(self)
            self.replay_button = self.celebration.replay_button
            self.replay_button.clicked.connect(lambda: self.process_command("start"))
            self.update_board()

            self.roll_timer = QTimer(self)
            self.roll_timer.setSingleShot(True)
            self.roll_timer.setTimerType(Qt.TimerType.PreciseTimer)
            self.roll_timer.timeout.connect(self.advance_turn)
            self.reveal_timer = QTimer(self)
            self.reveal_timer.setSingleShot(True)
            self.reveal_timer.setTimerType(Qt.TimerType.PreciseTimer)
            self.reveal_timer.timeout.connect(self.reveal)
            self.animation_timer = QTimer(self)
            self.animation_timer.setInterval(32)
            self.animation_timer.timeout.connect(self.animate_dice)
            self.movement_timer = QTimer(self)
            self.movement_timer.setInterval(16)
            self.movement_timer.timeout.connect(self.step_token)
            self.caption_timer = QTimer(self)
            self.caption_timer.setSingleShot(True)
            self.caption_timer.timeout.connect(self.clear_avatar_line)
            ctx.bus.subscribe("AVATAR_DISPLAY", self.observe_avatar_display)
            self.enabled_timer = QTimer(self)
            self.enabled_timer.setInterval(200)
            self.enabled_timer.timeout.connect(self.check_enabled)

            self.effect_paths = {
                name: Path(ctx.media_dir) / filename
                for name, filename in (("roll", "dice_roll.ogg"), ("land", "dice_land.ogg"))
            }
            self.effect_player = None
            if any(path.is_file() for path in self.effect_paths.values()):
                try:
                    from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
                except ImportError:
                    LOG.warning("Bỏ qua hiệu ứng xúc xắc vì thiếu Qt Multimedia.")
                else:
                    self.effect_output = QAudioOutput(self)
                    self.effect_output.setVolume(0.35)
                    self.effect_player = QMediaPlayer(self)
                    self.effect_player.setAudioOutput(self.effect_output)

            self.check_enabled()
            self.enabled_timer.start()

        def make_tile(self, index, tile):
            title, effect, _, _ = tile
            ribbon, paper = TILE_COLORS[title]
            frame = QFrame()
            frame.setObjectName("race_tile")
            frame.setMinimumSize(105, 90)
            frame.setAccessibleName(f"Ô {index + 1}: {title}, {effect}")
            frame.setStyleSheet(
                f"#race_tile {{ background: {paper}; border: 1px solid {ribbon}; border-radius: 9px; }}"
                f"#tile_title {{ background: {ribbon}; color: white; border-radius: 5px; padding: 4px 1px; }}"
                f"#tile_effect {{ color: {ribbon}; }}"
            )
            contents = QVBoxLayout(frame)
            contents.setContentsMargins(4, 4, 4, 2)
            contents.setSpacing(2)
            title_label = QLabel(f"{index + 1:02}  {title}")
            title_label.setObjectName("tile_title")
            title_font = title_label.font()
            title_font.setBold(True)
            title_label.setFont(title_font)
            title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            contents.addWidget(title_label)
            effect_label = QLabel(effect)
            effect_label.setObjectName("tile_effect")
            effect_font = effect_label.font()
            effect_font.setBold(True)
            effect_label.setFont(effect_font)
            effect_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            contents.addWidget(effect_label)
            contents.addStretch()
            self.tiles.append(frame)
            return frame

        def check_enabled(self):
            enabled = not self.shutting_down and ctx.is_enabled()
            if not enabled and self.game.active:
                self.stop_game()
            use_mic = (enabled and ctx.config.get("enable_mic", True)
                       and ctx.get_setting("voice_commands_enabled", True))
            if use_mic and self.voice_input is None:
                LOG.info("Đang tải nhận dạng tiếng Anh…")
                self.voice_input = VoiceInput(ctx, self.emit_voice_event)
                self.voice_input.start()
            elif not use_mic and self.voice_input is not None:
                self.voice_input.stop()
                self.voice_input = None

        def emit_voice_event(self, event):
            self.voice_event.emit(event)

        @Slot(object)
        def handle_voice(self, event):
            source, kind, value = event
            if (source is not self.voice_input or self.shutting_down
                    or not ctx.is_enabled() or not ctx.config.get("enable_mic", True)
                    or not ctx.get_setting("voice_commands_enabled", True)):
                return
            if kind == "status":
                LOG.info("%s", value)
            elif kind == "command":
                self.process_command(value)

        def process_command(self, command):
            if command == "start":
                if not self.game.start():
                    return
                try:
                    self.interval = max(DEFAULT_ROUND_INTERVAL_SEC, round_interval(ctx))
                    self.shown_positions = dict.fromkeys(RACERS, 0)
                    self.update_board()
                    self.celebration.reset()
                    for die in (self.player_die, self.herta_die):
                        die.start_roll(1)
                        die.settle(1)
                    self.ready_for_player()
                    self.open_tray()
                except Exception:
                    self.stop_game()
                    LOG.exception("Không mở được khay xúc xắc. Có thể thử lại lệnh chơi.")
                    return
                self.show_avatar_line(START_TEXT, "smug", "dice_start.ogg")
                if self.voice_input is not None:
                    self.voice_input.set_playing(True)
                LOG.info("Khay xúc xắc đã mở.")
            elif command == "stop":
                self.show_avatar_line(STOP_TEXT, "idle", "dice_stop.ogg")
                self.stop_game(preserve_caption=True)

        def open_tray(self):
            self.adjustSize()
            screen = app.screenAt(QCursor.pos()) or app.primaryScreen()
            if screen is not None:
                area = screen.availableGeometry()
                center = area.center()
                self.move(max(area.left(), center.x() - self.width() // 2),
                          max(area.top(), center.y() - self.height() // 2))
            self.showNormal()
            self.layout().activate()
            self.update_board()
            self.raise_()
            if not self.isVisible():
                raise RuntimeError("Qt không hiển thị cửa sổ xúc xắc")

        def play_effect(self, name):
            path = self.effect_paths[name]
            if self.effect_player is not None and path.is_file():
                self.effect_player.stop()
                self.effect_player.setSource(QUrl.fromLocalFile(str(path.resolve())))
                self.effect_player.play()

        def begin_roll(self):
            if self.phase == "ready":
                self.start_die_roll("player")

        def ready_for_player(self):
            self.phase = "ready"
            self.turn_status.setText("Bấm vào xúc xắc của bạn để đổ.")
            self.player_die.setEnabled(True)

        def advance_turn(self):
            if not self.game.active or not ctx.is_enabled():
                self.stop_game()
                return
            if self.phase == "between":
                if next_racer(self.racer, self.last_roll) == "player":
                    self.ready_for_player()
                else:
                    self.start_die_roll("herta")

        def start_die_roll(self, racer):
            if not self.game.active or not ctx.is_enabled():
                self.stop_game()
                return
            self.phase = "rolling"
            self.racer = racer
            self.player_die.setEnabled(False)
            self.turn_status.setText(f"{RACERS[racer]} đang đổ…")
            die = self.player_die if racer == "player" else self.herta_die
            self.rolling_die = die
            self.rolling_value = randint(1, 6)
            die.start_roll(self.rolling_value)
            self.roll_started = monotonic()
            self.animate_dice()
            self.animation_timer.start()
            self.play_effect("roll")
            self.reveal_timer.start(ROLL_DURATION_MS)

        def animate_dice(self):
            if self.rolling_die is not None:
                progress = min(1.0, (monotonic() - self.roll_started) * 1000 / ROLL_DURATION_MS)
                self.rolling_die.animate(progress)

        def reveal(self):
            self.animation_timer.stop()
            if not ctx.is_enabled():
                self.stop_game()
                return
            die = self.rolling_die
            if die is None:
                return
            self.last_roll = self.rolling_value
            die.settle(self.last_roll)
            self.rolling_die = self.rolling_value = None
            self.play_effect("land")
            self.turn_status.setText(f"{RACERS[self.racer]} đổ được {self.last_roll}.")
            target = self.game.move(self.racer, self.last_roll)
            self.animate_token(target, self.land_on_tile)

        def animate_token(self, target, arrival):
            if self.shown_positions[self.racer] == target:
                self.update_board()
                arrival()
                return
            self.phase = "moving"
            self.movement = target, arrival
            self.step_started = monotonic()
            self.movement_timer.start()

        def step_token(self):
            if not self.game.active or not ctx.is_enabled():
                self.stop_game()
                return
            if self.movement is None:
                return
            target, arrival = self.movement
            current = self.shown_positions[self.racer]
            following = current + (1 if target > current else -1)
            now = monotonic()
            progress = min(1.0, (now - self.step_started) * 1000 / MOVE_STEP_MS)
            self.place_pawn(self.racer, current, following, progress)
            if progress < 1.0:
                return
            self.step_started = now
            self.shown_positions[self.racer] = following
            self.update_board()
            if following == target:
                self.movement_timer.stop()
                self.movement = None
                arrival()

        def land_on_tile(self):
            if self.game.winner is not None:
                self.finish_turn()
                return
            if BOARD_TILES[self.game.positions[self.racer]][2] == "fork" and self.racer == "player":
                self.phase = "choice"
                self.turn_status.setText("Ngã rẽ · Đi chắc hay thử vận may?")
                self.safe_button.show()
                self.risk_button.show()
                return
            take_risk = self.game.positions["herta"] <= self.game.positions["player"]
            self.resolve_tile(take_risk)

        def choose_fork(self, take_risk):
            if self.phase == "choice" and ctx.is_enabled():
                self.safe_button.hide()
                self.risk_button.hide()
                self.resolve_tile(take_risk)

        def resolve_tile(self, take_risk):
            target, message = self.game.apply_tile(self.racer, take_risk)
            if message:
                self.turn_status.setText(message)
            self.animate_token(target, self.finish_turn)

        def finish_turn(self):
            if self.game.winner is not None:
                self.phase = "finished"
                self.turn_status.setText(f"{RACERS[self.game.winner]} về đích trước!")
                self.celebration.celebrate(self.game.winner)
                mood, lines = ROUND_LINES["win" if self.game.winner == "player" else "loss"]
                line, voice_file = choice(lines)
                self.show_avatar_line(line, mood, voice_file)
                return
            if self.last_roll == 6:
                self.turn_status.setText(f"{self.turn_status.text()} Ra 6, {RACERS[self.racer]} được đổ tiếp!")
            self.phase = "between"
            self.roll_timer.start(round(self.interval * 1000))

        def place_pawn(self, role, start, end, progress=0.0):
            pawn = self.pawns[role]
            a, b = self.tiles[start].geometry(), self.tiles[end].geometry()
            offset = -19 if role == "player" else 19
            x = a.center().x() + (b.center().x() - a.center().x()) * progress + offset
            y = a.bottom() + (b.bottom() - a.bottom()) * progress
            pawn.move(round(x - pawn.width() / 2), round(y - pawn.height() + 1))
            pawn.stride(progress if start != end else 0)
            pawn.raise_()

        def update_board(self):
            for role, position in self.positions.items():
                index = self.shown_positions[role]
                self.place_pawn(role, index, index)
                shield = " · Có khiên" if role in self.game.shields else ""
                position.setText(f"Ô {index + 1}/{len(BOARD_TILES)}{shield}")

        def resizeEvent(self, event):
            super().resizeEvent(event)
            if hasattr(self, "pawns"):
                self.update_board()
            if hasattr(self, "celebration"):
                self.celebration.setGeometry(self.rect())

        def observe_avatar_display(self, payload):
            self.avatar_display = payload

        def show_avatar_line(self, text, mood, voice_file=None):
            if self.avatar_display.get("text") and self.avatar_display is not self.own_caption:
                return
            # Feature-owned text goes straight to the avatar so closing the game can cancel it.
            self.own_caption = {"text": text, "mood": mood}
            ctx.bus.publish("AVATAR_DISPLAY", self.own_caption)
            voice_path = Path(ctx.media_dir) / voice_file if voice_file else None
            if voice_path is not None and voice_path.is_file():
                ctx.bus.publish("SPEECH_REQUEST", {
                    "source": FEATURE_META["id"],
                    "text": text,
                    "mood": mood,
                    "priority": "NORMAL",
                    "duration_ms": CAPTION_DURATION_MS,
                    "voice_path": str(voice_path.resolve()),
                })
            self.caption_timer.start(CAPTION_DURATION_MS)

        def clear_avatar_line(self):
            self.caption_timer.stop()
            if self.own_caption is not None and self.avatar_display is self.own_caption:
                ctx.bus.publish("AVATAR_DISPLAY", {"text": "", "mood": "idle"})
            self.own_caption = None

        def stop_game(self, preserve_caption=False):
            self.roll_timer.stop()
            self.reveal_timer.stop()
            self.animation_timer.stop()
            self.movement_timer.stop()
            self.movement = None
            self.phase = "idle"
            self.safe_button.hide()
            self.risk_button.hide()
            self.celebration.reset()
            self.rolling_die = self.rolling_value = None
            self.player_die.setEnabled(False)
            if self.effect_player is not None:
                self.effect_player.stop()
            self.game.stop()
            if self.voice_input is not None:
                self.voice_input.set_playing(False)
            if not preserve_caption:
                self.clear_avatar_line()
            self.turn_status.clear()
            self.hide()

        def closeEvent(self, event):
            self.stop_game()
            event.accept()

        def shutdown(self):
            self.shutting_down = True
            self.enabled_timer.stop()
            self.check_enabled()

    window = DiceWindow()
    app._auris_dice_window = window
    ctx.bus.subscribe(
        "FEATURE_TEST",
        lambda request: window.test_requested.emit()
        if request.get("id") == FEATURE_META["id"] and ctx.is_enabled() else None,
    )
    app.aboutToQuit.connect(window.shutdown)


def run_terminal():
    """Test the race without Qt or microphone input."""
    game = DiceRace()
    commands = Queue()

    def read_commands():
        for line in sys.stdin:
            commands.put(line)
        commands.put(None)

    def end_turn():
        if game.winner is not None:
            print(f"{RACERS[game.winner]} về đích trước!", flush=True)
            return "finished", None
        if face == 6:
            print(f"Ra 6, {RACERS[racer]} được đổ tiếp!", flush=True)
        return "between", monotonic() + DEFAULT_ROUND_INTERVAL_SEC

    def apply_tile(take_risk):
        position, message = game.apply_tile(racer, take_risk)
        print(f"{message} {RACERS[racer]} ở ô {position + 1}/{len(BOARD_TILES)}.", flush=True)
        return end_turn()

    print(f"{COMMAND_HELP} Nhấn Ctrl+C để thoát bài thử.", flush=True)
    Thread(target=read_commands, daemon=True).start()
    phase, due = "idle", None
    racer, face = "player", 0
    try:
        while True:
            timeout = None if due is None else max(0.0, due - monotonic())
            try:
                line = commands.get(timeout=timeout)
            except Empty:
                if phase == "rolling":
                    face = randint(1, 6)
                    position = game.move(racer, face)
                    print(f"{RACERS[racer]} đổ {face}, tới ô {position + 1}/{len(BOARD_TILES)}.", flush=True)
                    if game.winner is not None:
                        phase, due = end_turn()
                    elif racer == "player" and BOARD_TILES[position][2] == "fork":
                        phase, due = "choice", None
                        print("Ngã rẽ. Gõ Safe để tiến 1 ô hoặc Risk để thử vận may.", flush=True)
                    else:
                        phase, due = apply_tile(game.positions["herta"] <= game.positions["player"])
                elif phase == "between":
                    racer = next_racer(racer, face)
                    if racer == "player":
                        phase, due = "ready", None
                        print("Tới lượt bạn. Nhấn Enter để đổ.", flush=True)
                    else:
                        phase, due = "rolling", monotonic() + ROLL_DURATION_MS / 1000
                        print("Herta đang đổ…", flush=True)
                continue
            if line is None:
                break
            command = parse_command(line)
            if command == "start" and game.start():
                print(f"Herta: {START_TEXT}", flush=True)
                print("Nhấn Enter để đổ xúc xắc của bạn.", flush=True)
                racer, phase, due = "player", "ready", None
            elif command == "stop" and game.stop():
                phase, due = "idle", None
                print(f"Herta: {STOP_TEXT}", flush=True)
            elif not line.strip() and phase == "ready":
                print("Bạn đang đổ…", flush=True)
                phase, due = "rolling", monotonic() + ROLL_DURATION_MS / 1000
            elif phase == "choice" and line.strip().casefold() in {"safe", "risk"}:
                phase, due = apply_tile(line.strip().casefold() == "risk")
            elif command is None and line.strip():
                print(COMMAND_HELP, flush=True)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    run_terminal()
