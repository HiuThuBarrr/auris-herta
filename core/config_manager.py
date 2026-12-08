import json
import os
import logging
from typing import Any

DEFAULT_CONFIG = {
    "camera_index": 0,
    "enable_camera": True,
    "enable_mic": True,
    "voice_volume": 0.85,
    "ducking_level": 0.3,
    "low_priority_cooldown_sec": 180,
    "enabled_features": {},
    "feature_settings": {},
    "avatar_anim": {
        "breath_amp": 2.2,               # Biên độ nhịp thở (px)
        "music_bounce_enabled": True,    # Bật nhún theo nhạc
        "music_bounce_strength": 1.0,    # Độ mạnh nhún theo nhạc (0.0 -> 2.5)
        "idle_eye_enabled": True,        # Tự đảo mắt tự nhiên khi chuột đứng im
        "idle_eye_delay_sec": 2.5,       # Thời gian chuột đứng im để chuyển sang mắt tự nhiên
        "eye_track_strength": 1.0,       # Độ nhạy liếc mắt theo chuột (0.0 -> 1.5)
        "close_eyes_on_headpat": True,   # Nhắm mắt khi được xoa đầu
        "mouth_speed_ms": 110,            # Tốc độ nhép miệng (ms)
        "hover_ghost_enabled": False,    # Bật/tắt mờ đi & bấm xuyên qua khi di chuột vào
        "hover_ghost_opacity": 0.25      # Độ mờ khi chuột đè lên (0.05 -> 0.90)
    }
}

class ConfigManager:
    """Quản lý config.json an toàn, tự khôi phục nếu tệp bị lỗi cấu trúc."""

    def __init__(self, path: str = "config.json"):
        self.path = path
        self.data = self._load()

    def _load(self) -> dict:
        if not os.path.exists(self.path):
            self._save(DEFAULT_CONFIG)
            return json.loads(json.dumps(DEFAULT_CONFIG))
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                loaded = json.load(f)
            merged = json.loads(json.dumps(DEFAULT_CONFIG))
            merged.update(loaded)
            anim_merged = DEFAULT_CONFIG["avatar_anim"].copy()
            anim_merged.update(loaded.get("avatar_anim", {}))
            merged["avatar_anim"] = anim_merged
            return merged
        except Exception as e:
            logging.error(f"[Config] Lỗi đọc {self.path} ({e}), khôi phục mặc định.")
            self._save(DEFAULT_CONFIG)
            return json.loads(json.dumps(DEFAULT_CONFIG))

    def _save(self, data: dict) -> None:
        try:
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=4, ensure_ascii=False)
        except Exception as e:
            logging.error(f"[Config] Không thể lưu {self.path}: {e}")

    def get(self, key: str, default: Any = None) -> Any:
        return self.data.get(key, default)

    def set(self, key: str, value: Any) -> None:
        self.data[key] = value
        self._save(self.data)

    def is_feature_enabled(self, feature_id: str, default: bool = True) -> bool:
        return self.data["enabled_features"].get(feature_id, default)

    def set_feature_enabled(self, feature_id: str, enabled: bool) -> None:
        self.data["enabled_features"][feature_id] = enabled
        self._save(self.data)

    def get_feature_setting(self, feature_id: str, key: str, default: Any = None) -> Any:
        return self.data["feature_settings"].get(feature_id, {}).get(key, default)

    def set_feature_setting(self, feature_id: str, key: str, value: Any) -> None:
        if feature_id not in self.data["feature_settings"]:
            self.data["feature_settings"][feature_id] = {}
        self.data["feature_settings"][feature_id][key] = value
        self._save(self.data)