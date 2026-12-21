import os
import time
import heapq
import logging
from dataclasses import dataclass, field
from PySide6.QtCore import QObject, Signal, QTimer, QUrl
from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput

PRIORITY_MAP = {"HIGH": 0, "NORMAL": 1, "LOW": 2}

@dataclass(order=True)
class SpeechItem:
    priority_val: int
    seq: int
    text: str = field(compare=False)
    mood: str = field(compare=False)
    voice_path: str | None = field(compare=False)
    duration_ms: int = field(compare=False)
    voice_paths: tuple[str, ...] = field(compare=False, default=())
    source: str = field(compare=False, default="")

class SpeechQueueManager(QObject):
    """Hàng đợi thoại ưu tiên (HIGH/NORMAL/LOW) + Chống spam + QMediaPlayer + Audio Ducking."""
    _enqueue_signal = Signal(dict)

    def __init__(self, bus, config, parent=None):
        super().__init__(parent)
        self.bus = bus
        self.config = config
        self._queue: list[SpeechItem] = []
        self._seq = 0
        self._is_speaking = False
        self._current_priority = 99
        self._last_low_time = 0.0
        self._ducked_sessions = []

        # Trình phát âm thanh tích hợp sẵn của PySide6 (chạy trên Main Thread)
        self.audio_output = QAudioOutput(self)
        self.audio_output.setVolume(float(self.config.get("voice_volume", 0.85)))
        self.player = QMediaPlayer(self)
        self.player.setAudioOutput(self.audio_output)
        self.player.mediaStatusChanged.connect(self._on_media_status)

        self._fallback_timer = QTimer(self)
        self._fallback_timer.setSingleShot(True)
        self._fallback_timer.timeout.connect(self._finish_current)

        self._enqueue_signal.connect(self._handle_enqueue)
        self.bus.subscribe("SPEECH_REQUEST", lambda d: self._enqueue_signal.emit(d))

    def _handle_enqueue(self, data: dict) -> None:
        prio_str = str(data.get("priority", "NORMAL")).upper()
        prio_val = PRIORITY_MAP.get(prio_str, 1)
        now = time.time()

        # Chống spam cho thoại mức LOW (yapping)
        if prio_val == 2:
            cooldown = self.config.get("low_priority_cooldown_sec", 180)
            if self._is_speaking or (now - self._last_low_time < cooldown):
                logging.debug("[SpeechQueue] Bỏ qua thoại LOW do đang bận hoặc trong thời gian hồi.")
                return
            self._last_low_time = now

        self._seq += 1
        item = SpeechItem(
            priority_val=prio_val,
            seq=self._seq,
            text=data.get("text", ""),
            mood=data.get("mood", "idle"),
            voice_path=data.get("voice_path"),
            duration_ms=int(data.get("duration_ms", 4000)),
            voice_paths=tuple(data.get("voice_paths", ())),
            source=str(data.get("source", "")),
        )

        # Thoại HIGH ngắt ngay thoại LOW đang phát
        if self._is_speaking and prio_val == 0 and self._current_priority == 2:
            self.player.stop()
            self._fallback_timer.stop()
            self._is_speaking = False

        heapq.heappush(self._queue, item)
        if not self._is_speaking:
            self._play_next()

    def _play_next(self) -> None:
        if not self._queue:
            self._restore_ducking()
            self.bus.publish("AVATAR_DISPLAY", {"text": "", "mood": "idle"})
            return

        item = heapq.heappop(self._queue)
        self._is_speaking = True
        self._current_priority = item.priority_val
        self._current_source = item.source
        self._current_voice_paths = tuple(
            path for path in item.voice_paths if os.path.isfile(path)
        )
        self._current_voice_index = 0
        self.audio_output.setVolume(float(self.config.get("voice_volume", 0.85)))

        self.bus.publish("AVATAR_DISPLAY", {"text": item.text, "mood": item.mood})

        if self._current_voice_paths:
            self._play_sequence_voice()
        elif item.voice_path and os.path.exists(item.voice_path):
            self._apply_ducking()
            self.player.setSource(QUrl.fromLocalFile(os.path.abspath(item.voice_path)))
            self.player.play()
        else:
            if item.voice_path:
                logging.warning(f"[SpeechQueue] Không tìm thấy file thoại: {item.voice_path}")
            self._fallback_timer.start(max(1500, item.duration_ms))

    def _on_media_status(self, status) -> None:
        if status == QMediaPlayer.MediaStatus.EndOfMedia:
            if self._current_voice_paths and self._current_voice_index + 1 < len(self._current_voice_paths):
                self._current_voice_index += 1
                self._play_sequence_voice()
                return
            self._finish_current()
        elif status == QMediaPlayer.MediaStatus.InvalidMedia:
            self._finish_current()

    def _play_sequence_voice(self) -> None:
        self._apply_ducking()
        path = self._current_voice_paths[self._current_voice_index]
        self.player.setSource(QUrl.fromLocalFile(os.path.abspath(path)))
        self.player.play()

    def _finish_current(self) -> None:
        source = getattr(self, "_current_source", "")
        self._is_speaking = False
        self._current_priority = 99
        self._current_voice_paths = ()
        self._current_voice_index = 0
        if source:
            self.bus.publish("SPEECH_FINISHED", {"source": source})
        self._play_next()

    def _apply_ducking(self) -> None:
        """Hạ nhỏ âm lượng các ứng dụng khác trên Windows khi Herta nói."""
        if self._ducked_sessions:
            return
        try:
            from pycaw.pycaw import AudioUtilities
            duck_ratio = float(self.config.get("ducking_level", 0.3))
            my_pid = os.getpid()
            for session in AudioUtilities.GetAllSessions():
                if session.Process and session.Process.pid != my_pid:
                    vol = session.SimpleAudioVolume
                    orig = vol.GetMasterVolume()
                    if orig > 0.05:
                        vol.SetMasterVolume(orig * duck_ratio, None)
                        self._ducked_sessions.append((vol, orig))
        except Exception as e:
            logging.debug(f"[Ducking] Bỏ qua audio ducking: {e}")

    def _restore_ducking(self) -> None:
        for vol, orig in self._ducked_sessions:
            try:
                vol.SetMasterVolume(orig, None)
            except Exception:
                pass
        self._ducked_sessions.clear()