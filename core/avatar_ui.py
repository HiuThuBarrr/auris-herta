import os
import logging
from PySide6.QtCore import Qt, QTimer, Signal, QObject, QPoint
from PySide6.QtGui import QPixmap, QPainter, QColor, QBrush, QFont, QAction
from PySide6.QtWidgets import QWidget, QApplication, QMenu

class UiBridge(QObject):
    """Cầu nối an toàn luồng (Thread-safe) để cập nhật UI từ các luồng nền."""
    update_state_signal = Signal(str, str, int)  # (sprite_name, speech_text, duration_ms)

class HertaAvatarWindow(QWidget):
    """Cửa sổ nhân vật 2D trong suốt nằm ở góc dưới bên phải màn hình."""

    def __init__(self, bus):
        super().__init__()
        self.bus = bus
        self.bridge = UiBridge()
        self.bridge.update_state_signal.connect(self._apply_visual_state)

        self.current_sprite_name = "idle"
        self.speech_text = ""
        self.pixmap: QPixmap | None = None
        self._drag_pos: QPoint | None = None

        self._init_window()
        self._load_sprite("idle")

        self.speech_timer = QTimer(self)
        self.speech_timer.setSingleShot(True)
        self.speech_timer.timeout.connect(self._clear_speech)

        # Lắng nghe sự kiện từ EventBus
        self.bus.subscribe("HERTA_REACT", self._on_herta_react)

    def _init_window(self) -> None:
        self.setWindowTitle("Auris")
        self.setFixedSize(260, 320)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        # Đặt vị trí mặc định ở góc dưới bên phải (trên thanh Taskbar)
        screen = QApplication.primaryScreen().availableGeometry()
        self.move(screen.width() - self.width() - 20, screen.height() - self.height())

    def _load_sprite(self, sprite_name: str) -> None:
        path = os.path.join("assets", "avatar", f"{sprite_name}.png")
        if os.path.exists(path):
            self.pixmap = QPixmap(path).scaled(
                220, 220,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation
            )
        else:
            logging.warning(f"[UI Warning] Không tìm thấy ảnh '{path}', dùng hình tạm.")
            self.pixmap = None
        self.current_sprite_name = sprite_name
        self.update()

    def _on_herta_react(self, data: dict) -> None:
        sprite = data.get("sprite", "idle")
        text = data.get("text", "")
        duration = data.get("duration_ms", 4000)
        self.bridge.update_state_signal.emit(sprite, text, duration)

    def _apply_visual_state(self, sprite: str, text: str, duration_ms: int) -> None:
        self._load_sprite(sprite)
        self.speech_text = text
        self.update()
        if duration_ms > 0:
            self.speech_timer.start(duration_ms)

    def _clear_speech(self) -> None:
        self.speech_text = ""
        self._load_sprite("idle")

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # 1. Vẽ bong bóng thoại nếu có
        if self.speech_text:
            bubble_rect = self.rect().adjusted(10, 5, -10, -230)
            painter.setBrush(QBrush(QColor(25, 25, 35, 230)))
            painter.setPen(QColor(180, 140, 255))
            painter.drawRoundedRect(bubble_rect, 12, 12)

            painter.setPen(QColor(255, 255, 255))
            painter.setFont(QFont("Segoe UI", 9))
            painter.drawText(
                bubble_rect.adjusted(10, 6, -10, -6),
                Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                self.speech_text
            )

        # 2. Vẽ nhân vật Herta (hoặc hình tròn placeholder nếu chưa có ảnh)
        avatar_x, avatar_y = 20, 95
        if self.pixmap:
            painter.drawPixmap(avatar_x, avatar_y, self.pixmap)
        else:
            color = QColor(255, 105, 135, 220) if self.current_sprite_name == "angry" else QColor(130, 170, 255, 220)
            painter.setBrush(QBrush(color))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(55, 115, 150, 150)

            painter.setPen(QColor(255, 255, 255))
            painter.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
            painter.drawText(55, 115, 150, 150, Qt.AlignmentFlag.AlignCenter, f"Herta\n[{self.current_sprite_name}]")

    # Kéo thả nhân vật quanh màn hình
    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event) -> None:
        if self._drag_pos and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_pos)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_pos = None

    # Menu chuột phải
    def contextMenuEvent(self, event) -> None:
        menu = QMenu(self)
        test_action = QAction("Chọc thử Herta (Test)", self)
        test_action.triggered.connect(lambda: self.bus.publish("TEST_TRIGGER", {}))

        quit_action = QAction("Thoát Auris", self)
        quit_action.triggered.connect(QApplication.instance().quit)

        menu.addAction(test_action)
        menu.addSeparator()
        menu.addAction(quit_action)
        menu.exec(event.globalPos())