import os
import threading
import logging
from typing import Any
from sdk.audio_dsp import ScopedAudioClient
from sdk.eq_apo import EqualizerApoClient


class FeatureContext:
    """Đối tượng duy nhất truyền vào hàm setup(ctx) của mỗi feature."""

    def __init__(self, feature_id: str, feature_dir: str, bus, config, audio_dsp, hardware_hub):
        self.id = feature_id
        self.dir = feature_dir
        self.media_dir = os.path.join(feature_dir, "media")
        self.bus = bus
        self.config = config
        self.audio = ScopedAudioClient(audio_dsp, feature_id)
        self.eq = EqualizerApoClient(config, feature_id)
        self.hardware = hardware_hub

    def is_enabled(self) -> bool:
        return self.config.is_feature_enabled(self.id, True)

    def get_setting(self, key: str, default: Any = None) -> Any:
        return self.config.get_feature_setting(self.id, key, default)

    def set_setting(self, key: str, value: Any) -> None:
        self.config.set_feature_setting(self.id, key, value)

    def say(
        self,
        text: str,
        mood: str = "idle",
        voice_file: str | None = None,
        priority: str = "NORMAL",
        duration_ms: int = 4000,
    ) -> None:
        if not self.is_enabled():
            return

        voice_path = None
        if voice_file:
            candidate = os.path.join(self.media_dir, voice_file)
            if os.path.exists(candidate):
                voice_path = candidate
            else:
                logging.warning(f"[{self.id}] Thiếu file thoại: {candidate} (chỉ hiện chữ)")

        self.bus.publish("SPEECH_REQUEST", {
            "source": self.id,
            "text": text,
            "mood": mood,
            "voice_path": voice_path,
            "priority": priority,
            "duration_ms": duration_ms,
        })

    def run_background(self, target_fn, interval_sec: float = 1.0) -> None:
        """Vòng lặp nền an toàn: tự ngủ khi feature bị tắt, tự bắt lỗi không làm sập app."""
        def _loop():
            while True:
                try:
                    if self.is_enabled():
                        target_fn()
                except Exception as e:
                    logging.error(f"[CrashGuard - {self.id}] {e}")
                threading.Event().wait(interval_sec)

        threading.Thread(target=_loop, daemon=True, name=f"Feature-{self.id}").start()