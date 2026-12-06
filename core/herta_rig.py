import math
import os
import random
import time
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QCursor, QPainter, QPixmap


class Spring1D:
    """Bộ dao động lò xo tắt dần cho nhịp nảy và nghiêng đầu."""

    def __init__(self, stiffness: float = 160.0, damping: float = 14.0):
        self.pos = 0.0
        self.vel = 0.0
        self.target = 0.0
        self.stiffness = stiffness
        self.damping = damping

    def impulse(self, force: float):
        self.vel += force

    def update(self, dt: float):
        force = -self.stiffness * (self.pos - self.target) - self.damping * self.vel
        self.vel += force * dt
        self.pos += self.vel * dt
        return self.pos


class HertaRig25D:
    """Bộ diễn hoạt 2.5D sub-pixel mượt 60FPS, nhún theo nhạc và mắt tự nhiên."""

    def __init__(self, layers_dir: str, size: int = 240, anim_cfg: dict | None = None):
        self.layers_dir = layers_dir
        self.size = size
        self.pixmaps: dict[str, QPixmap] = {}
        self.anim_cfg = anim_cfg or {}
        self._load_layers()

        # Trạng thái biểu cảm & thoại
        self.mood = "idle"
        self.mouth_state = "closed"
        self._mouth_timer = 0.0
        self._mouth_seq = ["half", "open", "half", "closed", "half", "open", "closed"]
        self._mouth_idx = 0
        self.blush_alpha = 0.0
        self.is_blinking = False
        self._next_blink_time = time.time() + random.uniform(2.5, 4.8)
        self._blink_end_time = 0.0
        self._breath_offset = 0.0

        # Theo dõi chuột & Mắt tự nhiên khi chuột đứng im
        self.look_x = 0.0
        self.look_y = 0.0
        self._last_global_cursor = QPointF(QCursor.pos())
        self._cursor_moved_at = time.time()
        self._idle_gaze_x = 0.0
        self._idle_gaze_y = 0.0
        self._next_idle_gaze_at = time.time() + 1.5
        self._idle_bob = 0.0

        # Nhún theo nhạc (Beat Detector)
        self.bass_smooth = 0.0
        self._bass_avg = 0.08
        self._beat_cooldown_until = 0.0
        self._beat_dir = 1.0
        self._music_bob = 0.0

        # Tương tác xoa đầu / chọc má
        self.last_mouse_pos: QPointF | None = None
        self._headpat_travel = 0.0
        self._headpat_cooldown_until = 0.0
        self.headpat_energy = 0.0

        # Vật lý lò xo
        self.bounce_spring = Spring1D(stiffness=190.0, damping=13.0)
        self.tilt_spring = Spring1D(stiffness=120.0, damping=12.0)
        self.hair_sway = 0.0

    def apply_settings(self, anim_cfg: dict) -> None:
        self.anim_cfg = anim_cfg or {}

    def _cfg(self, key: str, default):
        return self.anim_cfg.get(key, default)

    def _load_layers(self):
        if not os.path.isdir(self.layers_dir):
            return
        for fname in os.listdir(self.layers_dir):
            if fname.lower().endswith((".png", ".webp")):
                key = os.path.splitext(fname)[0]
                pm = QPixmap(os.path.join(self.layers_dir, fname))
                if not pm.isNull():
                    self.pixmaps[key] = pm.scaled(
                        self.size,
                        self.size,
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )

    def has_layers(self) -> bool:
        return "03_head_base" in self.pixmaps

    def set_mood(self, mood: str):
        self.mood = mood

    def on_mouse_move(self, local_pos: QPointF) -> str | None:
        now = time.time()
        head_zone = QRectF(
            self.size * 0.22,
            self.size * 0.06,
            self.size * 0.56,
            self.size * 0.28,
        )

        triggered_event = None
        if head_zone.contains(local_pos) and self.last_mouse_pos is not None:
            dx = local_pos.x() - self.last_mouse_pos.x()
            if abs(dx) > 1.5:
                self.headpat_energy = min(100.0, self.headpat_energy + abs(dx) * 0.45)
                self._headpat_travel += abs(dx)
                self.tilt_spring.target = max(-7.0, min(7.0, dx * 0.35))

                if self._headpat_travel >= 95.0 and now >= self._headpat_cooldown_until:
                    self._headpat_travel = 0.0
                    self._headpat_cooldown_until = now + 2.2
                    self.bounce_spring.impulse(-75.0)
                    triggered_event = "headpat"
        else:
            self.tilt_spring.target = 0.0

        self.last_mouse_pos = local_pos
        return triggered_event

    def on_mouse_click(self, local_pos: QPointF) -> str | None:
        cheek_zone = QRectF(
            self.size * 0.28,
            self.size * 0.32,
            self.size * 0.44,
            self.size * 0.24,
        )
        if cheek_zone.contains(local_pos):
            self.bounce_spring.impulse(-125.0)
            self.tilt_spring.impulse(random.choice([-11.0, 11.0]))
            self.mood = "angry"
            return "poke_cheek"
        return None

    def update(
        self,
        dt: float,
        widget_global_center: QPointF,
        bass_level: float = 0.0,
        is_speaking: bool = False,
    ):
        now = time.time()

        # 1. Kiểm tra chuột có đang đứng im không
        cursor = QPointF(QCursor.pos())
        move_dist = abs(cursor.x() - self._last_global_cursor.x()) + abs(
            cursor.y() - self._last_global_cursor.y()
        )
        if move_dist > 2.0:
            self._last_global_cursor = cursor
            self._cursor_moved_at = now

        idle_eye_enabled = bool(self._cfg("idle_eye_enabled", True))
        idle_delay = float(self._cfg("idle_eye_delay_sec", 2.5))
        track_strength = float(self._cfg("eye_track_strength", 1.0))

        if idle_eye_enabled and (now - self._cursor_moved_at >= idle_delay):
            # Chuyển động mắt tự nhiên (saccades + dừng nhẹ)
            if now >= self._next_idle_gaze_at:
                if random.random() < 0.42:
                    # Nhìn thẳng / hơi lên về phía người dùng
                    self._idle_gaze_x = random.uniform(-0.18, 0.18)
                    self._idle_gaze_y = random.uniform(-0.12, 0.08)
                else:
                    # Liếc tự nhiên sang các hướng xung quanh
                    self._idle_gaze_x = random.uniform(-0.75, 0.75)
                    self._idle_gaze_y = random.uniform(-0.35, 0.35)
                self._next_idle_gaze_at = now + random.uniform(1.4, 3.4)

            # Thêm vi chuyển động mắt rất nhẹ cho có hồn
            target_x = self._idle_gaze_x + math.sin(now * 0.9) * 0.06
            target_y = self._idle_gaze_y + math.cos(now * 0.7) * 0.04
            follow_rate = min(1.0, dt * 4.5)
        else:
            dx = max(-450.0, min(450.0, cursor.x() - widget_global_center.x())) / 450.0
            dy = max(-450.0, min(450.0, cursor.y() - widget_global_center.y())) / 450.0
            target_x = dx * track_strength
            target_y = dy * track_strength
            follow_rate = min(1.0, dt * 9.0)

        target_x = max(-0.45, min(0.45, target_x))
        target_y = max(-0.32, min(0.32, target_y))
        self.look_x += (target_x - self.look_x) * follow_rate
        self.look_y += (target_y - self.look_y) * follow_rate

        # 2. Nhún theo nhạc (Beat Detector + Groove)
        bass_clamped = max(0.0, min(1.0, bass_level))
        self.bass_smooth += (bass_clamped - self.bass_smooth) * min(1.0, dt * 14.0)
        self._bass_avg += (bass_clamped - self._bass_avg) * min(1.0, dt * 2.2)

        music_enabled = bool(self._cfg("music_bounce_enabled", True))
        music_strength = float(self._cfg("music_bounce_strength", 1.0))

        if music_enabled and music_strength > 0.01:
            # Khi phát hiện đỉnh beat bass -> tạo xung nhún rõ rệt xuống dưới + lắc đầu nhịp nhàng
            is_beat = (
                bass_clamped > 0.22
                and bass_clamped > (self._bass_avg * 1.22 + 0.04)
                and now >= self._beat_cooldown_until
            )
            if is_beat:
                self._beat_cooldown_until = now + 0.24
                self._beat_dir *= -1.0
                power = min(1.0, (bass_clamped - self._bass_avg) * 2.4 + 0.35)
                self.bounce_spring.impulse(135.0 * power * music_strength)
                self.tilt_spring.impulse(5.5 * self._beat_dir * power * music_strength)

            # Độ nhún nền liên tục theo biên độ bass
            target_bob = (self.bass_smooth ** 1.3) * 7.5 * music_strength
            self._music_bob += (target_bob - self._music_bob) * min(1.0, dt * 14.0)
        else:
            self._music_bob *= max(0.0, 1.0 - dt * 8.0)

        # 3. Nhịp thở sub-pixel & lắc tóc mềm
        breath_amp = float(self._cfg("breath_amp", 2.2))
        self._breath_offset = math.sin(now * 2.2) * breath_amp
        self._idle_bob = math.sin(now * 1.6) * 2.2
        self.hair_sway = (
            math.sin(now * 1.7) * 2.2
            + self.bass_smooth * 5.0 * (music_strength if music_enabled else 0.0)
        )

        # 4. Vật lý lò xo & má hồng
        self.bounce_spring.update(dt)
        self.tilt_spring.update(dt)
        self.headpat_energy = max(0.0, self.headpat_energy - dt * 18.0)

        if self.headpat_energy > 40.0 and self.mood != "angry":
            self.mood = "blush"
        elif self.headpat_energy <= 10.0 and self.mood == "blush":
            self.mood = "idle"

        target_blush = 1.0 if (self.mood == "blush" or self.headpat_energy > 35.0) else 0.0
        self.blush_alpha += (target_blush - self.blush_alpha) * min(1.0, dt * 5.0)

        # 5. Chớp mắt tự nhiên
        if not self.is_blinking and now >= self._next_blink_time:
            self.is_blinking = True
            self._blink_end_time = now + 0.14
        elif self.is_blinking and now >= self._blink_end_time:
            self.is_blinking = False
            self._next_blink_time = now + random.uniform(2.6, 5.2)

        # 6. Nhép miệng 3 mức (closed / half / open)
        if is_speaking:
            step_sec = max(0.05, float(self._cfg("mouth_speed_ms", 110)) / 1000.0)
            self._mouth_timer += dt
            if self._mouth_timer >= step_sec:
                self._mouth_timer = 0.0
                self._mouth_idx = (self._mouth_idx + 1) % len(self._mouth_seq)
                self.mouth_state = self._mouth_seq[self._mouth_idx]
        else:
            self._mouth_timer = 0.0
            self.mouth_state = "closed"

    def render(self, painter: QPainter, offset_x: float = 0.0, offset_y: float = 0.0):
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        # Tổng dịch chuyển dọc dạng số thực (sub-pixel, tuyệt đối không ép int)
        body_y = (
            self._breath_offset * 0.6
            + self._idle_bob * 0.65
            + self.bounce_spring.pos * 0.45
            + self._music_bob * 0.55
        )
        head_y = self._breath_offset + self._idle_bob + self.bounce_spring.pos + self._music_bob

        head_px = self.look_x * 4.0
        head_py = self.look_y * 3.0 + head_y
        head_angle = self.tilt_spring.pos + self.look_x * 3.5
        pivot = QPointF(offset_x + self.size * 0.5, offset_y + self.size * 0.55 + body_y * 0.5)

        # 1. Tóc sau bám theo cụm đầu (sub-pixel)
        if "01_back_hair" in self.pixmaps:
            painter.save()
            painter.translate(pivot)
            painter.rotate(head_angle * 0.65 + self.hair_sway * 0.35)
            painter.translate(-pivot)
            painter.drawPixmap(
                QPointF(offset_x + head_px * 0.85, offset_y + head_py * 0.92),
                self.pixmaps["01_back_hair"],
            )
            painter.restore()

        # 2. Thân áo (nhún rõ theo nhịp thở & nhạc, sub-pixel mượt)
        if "02_body" in self.pixmaps:
            painter.drawPixmap(
                QPointF(offset_x + self.look_x * 1.0, offset_y + body_y),
                self.pixmaps["02_body"],
            )

        # 3. Cụm đầu
        painter.save()
        painter.translate(pivot)
        painter.rotate(head_angle)
        painter.translate(-pivot)

        head_pt = QPointF(offset_x + head_px, offset_y + head_py)

        if "03_head_base" in self.pixmaps:
            painter.drawPixmap(head_pt, self.pixmaps["03_head_base"])

        # 4. Má hồng
        if self.blush_alpha > 0.01 and "04_blush" in self.pixmaps:
            painter.setOpacity(self.blush_alpha)
            painter.drawPixmap(head_pt, self.pixmaps["04_blush"])
            painter.setOpacity(1.0)

        # 5. Mắt & Đồng tử (hỗ trợ nhắm mắt khi chớp hoặc khi đang được xoa đầu)
        close_on_pat = bool(self._cfg("close_eyes_on_headpat", True)) and self.headpat_energy > 45.0
        if (self.is_blinking or close_on_pat) and "05_eyes_closed" in self.pixmaps:
            painter.drawPixmap(head_pt, self.pixmaps["05_eyes_closed"])
        else:
            eye_key = (
                f"05_eyes_{self.mood}"
                if f"05_eyes_{self.mood}" in self.pixmaps
                else "05_eyes_idle"
            )
            if eye_key in self.pixmaps:
                painter.drawPixmap(head_pt, self.pixmaps[eye_key])
            if "05b_pupils" in self.pixmaps:
                painter.drawPixmap(
                    QPointF(
                        offset_x + head_px + self.look_x * 5.5,
                        offset_y + head_py + self.look_y * 4.0,
                    ),
                    self.pixmaps["05b_pupils"],
                )

        # 6. Miệng (06_mouth_closed / 06_mouth_half / 06_mouth_open)
        mouth_key = f"06_mouth_{self.mouth_state}"
        if mouth_key not in self.pixmaps:
            mouth_key = "06_mouth_closed"
        if mouth_key in self.pixmaps:
            painter.drawPixmap(head_pt, self.pixmaps[mouth_key])

        # 7. Tóc mái trước bám sát đầu
        if "07_front_hair" in self.pixmaps:
            painter.drawPixmap(
                QPointF(offset_x + head_px + self.hair_sway * 0.25, offset_y + head_py),
                self.pixmaps["07_front_hair"],
            )

        painter.restore()
        painter.restore()