import ctypes
import os
import sys
import time
from PySide6.QtCore import QPoint, QPointF, Qt, QTimer, Signal, QObject
from PySide6.QtGui import QAction, QBrush, QColor, QCursor, QFont, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QWidget

from core.herta_rig import HertaRig25D


class UiBridge(QObject):
    display_signal = Signal(str, str)
    visualizer_signal = Signal(list)


HEADPAT_LINES = [
    ("Xoa đầu làm gì thế hả cậu... Đừng có tưởng thế là tớ thích đâu nhé!", "blush"),
    ("Lại xoa nữa à? Tóc tôi rối hết cả lên rồi đây này, cậu chịu trách nhiệm đi!", "angry"),
    ("Hừm... lực tay cũng vừa phải đấy. Nhưng đừng có làm quá, tớ ngại đấy...", "blush"),
    ("Cậu rảnh quá ha? Xoa thêm lần nữa là tôi phạt giảm volume của cậu đấy!", "idle"),
]

POKE_LINES = [
    ("Chọc má tôi làm gì?! Cậu nghĩ mình đang rảnh lắm à?", "angry"),
    ("Má tôi không phải chỗ để cậu chọc hoài đâu nhé! Bỏ tay ra ngay!", "angry"),
]


class HertaAvatarWindow(QWidget):
    """Cửa sổ Herta 2.5D trong suốt, Visualizer FFT, né chuột xuyên thấu và Menu chuột phải."""

    def __init__(self, bus, config, on_open_settings, on_reset_audio):
        super().__init__()
        self.bus = bus
        self.config = config
        self.on_open_settings = on_open_settings
        self.on_reset_audio = on_reset_audio

        self.bridge = UiBridge()
        self.bridge.display_signal.connect(self._apply_display)
        self.bridge.visualizer_signal.connect(self._apply_visualizer)

        self.current_mood = "idle"
        self.speech_text = ""
        self.fallback_pixmap: QPixmap | None = None
        self.fft_bars: list[float] = [0.05] * 12

        self._drag_pos: QPoint | None = None
        self._press_global_pos: QPoint | None = None
        self._dragging = False
        self._headpat_idx = 0
        self._poke_idx = 0
        self._last_react_time = 0.0

        # Trạng thái làm mờ & bấm xuyên qua khi hover
        self._anim_cfg = dict(config.get("avatar_anim", {}))
        self._is_click_through = False
        self._current_opacity = 1.0

        self.rig = HertaRig25D(
            layers_dir=os.path.join("assets", "avatar", "layers"),
            size=240,
            anim_cfg=self._anim_cfg,
        )

        self._init_window()
        self._load_fallback_sprite("idle")

        self.bus.subscribe(
            "AVATAR_DISPLAY",
            lambda d: self.bridge.display_signal.emit(d.get("mood", "idle"), d.get("text", "")),
        )
        self.bus.subscribe(
            "VISUALIZER_DATA",
            lambda d: self.bridge.visualizer_signal.emit(d.get("bars", [])),
        )

        self._last_tick = time.time()
        self._anim_timer = QTimer(self)
        self._anim_timer.timeout.connect(self._on_anim_tick)
        self._anim_timer.start(16)

    def _init_window(self) -> None:
        self.setWindowTitle("Auris")
        self.setFixedSize(280, 370)
        self.setMouseTracking(True)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        screen = QApplication.primaryScreen().availableGeometry()
        self.move(screen.width() - self.width() - 20, screen.height() - self.height())

    def apply_anim_settings(self, anim_cfg: dict) -> None:
        self._anim_cfg = dict(anim_cfg or {})
        self.rig.apply_settings(self._anim_cfg)
        if not self._anim_cfg.get("hover_ghost_enabled", False):
            self._set_click_through(False)

    def _set_click_through(self, enable: bool) -> None:
        """Bật/tắt trạng thái bấm xuyên qua cửa sổ trên Windows mà không gây nháy hình."""
        if self._is_click_through == enable:
            return
        self._is_click_through = enable

        if sys.platform == "win32":
            hwnd = int(self.winId())
            GWL_EXSTYLE = -20
            WS_EX_TRANSPARENT = 0x00000020
            WS_EX_LAYERED = 0x00080000
            style = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            if enable:
                style |= WS_EX_TRANSPARENT | WS_EX_LAYERED
            else:
                style &= ~WS_EX_TRANSPARENT
            ctypes.windll.user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)
        else:
            self.setAttribute(Qt.WidgetAttribute.WA_TransparentForInput, enable)

    def _is_ctrl_pressed(self) -> bool:
        """Kiểm tra phím Ctrl vật lý toàn hệ thống (không phụ thuộc cửa sổ đang focus)."""
        if sys.platform == "win32":
            VK_CONTROL = 0x11
            return bool(ctypes.windll.user32.GetAsyncKeyState(VK_CONTROL) & 0x8000)
        return bool(QApplication.keyboardModifiers() & Qt.KeyboardModifier.ControlModifier)

    def _update_hover_ghost(self, dt: float) -> None:
        ghost_enabled = bool(self._anim_cfg.get("hover_ghost_enabled", False))
        ctrl_held = self._is_ctrl_pressed()

        if not ghost_enabled or ctrl_held:
            self._set_click_through(False)
            target_opacity = 1.0
        else:
            local_cursor = self.mapFromGlobal(QCursor.pos())
            is_hovered = self.rect().contains(local_cursor) and not self._dragging
            self._set_click_through(is_hovered)
            target_opacity = (
                float(self._anim_cfg.get("hover_ghost_opacity", 0.25))
                if is_hovered
                else 1.0
            )

        self._current_opacity += (target_opacity - self._current_opacity) * min(1.0, dt * 16.0)#chuyen nmuot ma

    def _load_fallback_sprite(self, mood: str) -> None:
        path = os.path.join("assets", "avatar", f"{mood}.png")
        if os.path.exists(path):
            self.fallback_pixmap = QPixmap(path).scaled(
                210,
                210,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        else:
            self.fallback_pixmap = None

    def _apply_display(self, mood: str, text: str) -> None:
        self.current_mood = mood
        self._load_fallback_sprite(mood)
        self.speech_text = text
        self.rig.set_mood(mood)
        self.update()

    def _apply_visualizer(self, bars: list) -> None:
        if bars:
            self.fft_bars = bars[:12]

    def _rig_offset(self) -> tuple[float, float]:
        ox = (self.width() - self.rig.size) / 2.0
        oy = 86.0
        return ox, oy

    def _trigger_reaction(self, text: str, mood: str) -> None:
        self._apply_display(mood, text)
        self.bus.publish(
            "SPEECH_REQUEST",
            {
                "text": text,
                "mood": mood,
                "priority": "NORMAL",
                "duration_ms": 3000,
            },
        )

    def _on_anim_tick(self) -> None:
        now = time.time()
        dt = min(0.05, max(0.001, now - self._last_tick))
        self._last_tick = now

        self._update_hover_ghost(dt)

        ox, oy = self._rig_offset()
        center_global = self.mapToGlobal(
            QPoint(int(ox + self.rig.size / 2), int(oy + self.rig.size / 2))
        )
        bass = float(sum(self.fft_bars[:3]) / 3.0) if len(self.fft_bars) >= 3 else 0.0
        speaking = bool(self.speech_text.strip())

        self.rig.update(
            dt,
            QPointF(center_global),
            bass_level=bass,
            is_speaking=speaking,
        )
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setOpacity(max(0.05, min(1.0, self._current_opacity)))

        if self.speech_text:
            rect = self.rect().adjusted(8, 6, -8, -284)
            painter.setBrush(QBrush(QColor(24, 24, 36, 235)))
            painter.setPen(QColor(180, 140, 255))
            painter.drawRoundedRect(rect, 12, 12)

            painter.setPen(QColor(255, 255, 255))
            painter.setFont(QFont("Segoe UI", 9))
            painter.drawText(
                rect.adjusted(10, 6, -10, -6),
                Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                self.speech_text,
            )

        ox, oy = self._rig_offset()
        if self.rig.has_layers():
            self.rig.render(painter, ox, oy)
        elif self.fallback_pixmap:
            painter.drawPixmap(int(ox + 15), int(oy + 10), self.fallback_pixmap)
        else:
            colors = {
                "angry": QColor(240, 90, 120, 225),
                "blush": QColor(255, 150, 190, 225),
                "idle": QColor(125, 160, 250, 225),
            }
            painter.setBrush(QBrush(colors.get(self.current_mood, colors["idle"])))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(65, 110, 150, 150)

            painter.setPen(QColor(255, 255, 255))
            painter.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
            painter.drawText(
                65,
                110,
                150,
                150,
                Qt.AlignmentFlag.AlignCenter,
                f"Herta\n[{self.current_mood}]",
            )

        bar_w, gap, base_y, max_h = 10, 5, 360, 32
        start_x = (self.width() - (len(self.fft_bars) * (bar_w + gap) - gap)) // 2
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor(175, 130, 255, 210)))
        for i, val in enumerate(self.fft_bars):
            h = max(4, int(min(1.0, val) * max_h))
            x = start_x + i * (bar_w + gap)
            painter.drawRoundedRect(x, base_y - h, bar_w, h, 3, 3)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_global_pos = event.globalPosition().toPoint()
            self._drag_pos = self._press_global_pos - self.frameGeometry().topLeft()
            self._dragging = False

    def mouseMoveEvent(self, event) -> None:
        ox, oy = self._rig_offset()
        local_rig_pos = QPointF(event.position().x() - ox, event.position().y() - oy)
        event_name = self.rig.on_mouse_move(local_rig_pos)

        now = time.time()
        if event_name == "headpat" and (now - self._last_react_time > 1.8):
            self._last_react_time = now
            line, mood = HEADPAT_LINES[self._headpat_idx % len(HEADPAT_LINES)]
            self._headpat_idx += 1
            self._trigger_reaction(line, mood)

        if self._drag_pos and (event.buttons() & Qt.MouseButton.LeftButton):
            if (event.globalPosition().toPoint() - self._press_global_pos).manhattanLength() > 5:
                self._dragging = True
            if self._dragging:
                self.move(event.globalPosition().toPoint() - self._drag_pos)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and not self._dragging:
            ox, oy = self._rig_offset()
            local_rig_pos = QPointF(event.position().x() - ox, event.position().y() - oy)
            action = self.rig.on_mouse_click(local_rig_pos)
            now = time.time()
            if action == "poke_cheek" and (now - self._last_react_time > 1.4):
                self._last_react_time = now
                line, mood = POKE_LINES[self._poke_idx % len(POKE_LINES)]
                self._poke_idx += 1
                self._trigger_reaction(line, mood)

        self._drag_pos = None
        self._press_global_pos = None
        self._dragging = False

    def contextMenuEvent(self, event) -> None:
        menu = QMenu(self)

        test_act = QAction("Chọc thử Herta (Test)", self)
        test_act.triggered.connect(
            lambda: self._trigger_reaction(
                "Hứ! Bấm cái gì mà bấm? Ngồi thẳng cái lưng lên đi, cậu nghe tôi nói không?",
                "angry",
            )
        )

        settings_act = QAction("Cài đặt hệ thống (Settings)", self)
        settings_act.triggered.connect(self.on_open_settings)

        reset_act = QAction("Khôi phục âm thanh gốc ngay", self)
        reset_act.triggered.connect(self.on_reset_audio)

        quit_act = QAction("Thoát Auris", self)
        quit_act.triggered.connect(QApplication.instance().quit)

        menu.addAction(test_act)
        menu.addAction(settings_act)
        menu.addSeparator()
        menu.addAction(reset_act)
        menu.addAction(quit_act)
        menu.exec(event.globalPos())