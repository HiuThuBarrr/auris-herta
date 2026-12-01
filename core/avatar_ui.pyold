import os
import logging
from PySide6.QtCore import Qt, Signal, QObject, QPoint
from PySide6.QtGui import QPixmap, QPainter, QColor, QBrush, QFont, QAction
from PySide6.QtWidgets import QWidget, QApplication, QMenu

class UiBridge(QObject):
    display_signal = Signal(str, str)
    visualizer_signal = Signal(list)

class HertaAvatarWindow(QWidget):
    """Cửa sổ Herta 2D trong suốt, Visualizer FFT và Menu chuột phải."""

    def __init__(self, bus, on_open_settings, on_reset_audio):
        super().__init__()
        self.bus = bus
        self.on_open_settings = on_open_settings
        self.on_reset_audio = on_reset_audio

        self.bridge = UiBridge()
        self.bridge.display_signal.connect(self._apply_display)
        self.bridge.visualizer_signal.connect(self._apply_visualizer)

        self.current_mood = "idle"
        self.speech_text = ""
        self.pixmap: QPixmap | None = None
        self.fft_bars: list[float] = [0.05] * 12
        self._drag_pos: QPoint | None = None

        self._init_window()
        self._load_sprite("idle")

        self.bus.subscribe(
            "AVATAR_DISPLAY",
            lambda d: self.bridge.display_signal.emit(d.get("mood", "idle"), d.get("text", ""))
        )
        self.bus.subscribe(
            "VISUALIZER_DATA",
            lambda d: self.bridge.visualizer_signal.emit(d.get("bars", []))
        )

    def _init_window(self) -> None:
        self.setWindowTitle("Auris")
        self.setFixedSize(260, 330)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        screen = QApplication.primaryScreen().availableGeometry()
        self.move(screen.width() - self.width() - 20, screen.height() - self.height())

    def _load_sprite(self, mood: str) -> None:
        path = os.path.join("assets", "avatar", f"{mood}.png")
        if os.path.exists(path):
            self.pixmap = QPixmap(path).scaled(
                210, 210,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation
            )
        else:
            self.pixmap = None
        self.current_mood = mood

    def _apply_display(self, mood: str, text: str) -> None:
        self._load_sprite(mood)
        self.speech_text = text
        self.update()

    def _apply_visualizer(self, bars: list) -> None:
        if bars:
            self.fft_bars = bars[:12]
            self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # 1. Bong bóng thoại
        if self.speech_text:
            rect = self.rect().adjusted(8, 5, -8, -240)
            painter.setBrush(QBrush(QColor(24, 24, 36, 235)))
            painter.setPen(QColor(180, 140, 255))
            painter.drawRoundedRect(rect, 12, 12)

            painter.setPen(QColor(255, 255, 255))
            painter.setFont(QFont("Segoe UI", 9))
            painter.drawText(
                rect.adjusted(10, 6, -10, -6),
                Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                self.speech_text
            )

        # 2. Ảnh nhân vật Herta (hoặc hình đại diện tạm nếu chưa có ảnh)
        if self.pixmap:
            painter.drawPixmap(25, 95, self.pixmap)
        else:
            colors = {
                "angry": QColor(240, 90, 120, 225),
                "blush": QColor(255, 150, 190, 225),
                "idle": QColor(125, 160, 250, 225),
            }
            painter.setBrush(QBrush(colors.get(self.current_mood, colors["idle"])))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(55, 110, 150, 150)

            painter.setPen(QColor(255, 255, 255))
            painter.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
            painter.drawText(
                55, 110, 150, 150,
                Qt.AlignmentFlag.AlignCenter,
                f"Herta\n[{self.current_mood}]"
            )

        # 3. Thanh Visualizer gọn dưới chân nhân vật
        bar_w, gap, base_y, max_h = 10, 5, 320, 32
        start_x = (self.width() - (len(self.fft_bars) * (bar_w + gap) - gap)) // 2
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor(175, 130, 255, 210)))
        for i, val in enumerate(self.fft_bars):
            h = max(4, int(min(1.0, val) * max_h))
            x = start_x + i * (bar_w + gap)
            painter.drawRoundedRect(x, base_y - h, bar_w, h, 3, 3)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event) -> None:
        if self._drag_pos and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_pos)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_pos = None

    def contextMenuEvent(self, event) -> None:
        menu = QMenu(self)

        test_act = QAction("Chọc thử Herta (Test)", self)
        test_act.triggered.connect(lambda: self.bus.publish("SPEECH_REQUEST", {
            "text": "Hứ! Bấm cái gì mà bấm? Ngồi thẳng cái lưng lên đi!",
            "mood": "angry",
            "priority": "NORMAL",
            "duration_ms": 3500
        }))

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