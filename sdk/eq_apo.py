import math
import threading
from pathlib import Path


_CONFIG_LOCK = threading.RLock()


class EqualizerApoClient:
    """Manage one feature-owned Equalizer APO include file."""

    def __init__(self, config, feature_id: str):
        self.config = config
        self.feature_id = feature_id
        self.filename = f"auris_{feature_id}.txt"

    def _directory(self) -> Path:
        return Path(self.config.get("eq_apo_config_dir", "runtime_eq"))

    def apply_filter(self, freq_hz: float, gain_db: float, q: float) -> None:
        values = (float(freq_hz), float(gain_db), float(q))
        if (not all(math.isfinite(value) for value in values)
                or not 20 <= values[0] <= 20000
                or not -24 <= values[1] <= 24
                or not 0.1 <= values[2] <= 20):
            raise ValueError("Equalizer filter values are outside supported limits")

        directory = self._directory()
        directory.mkdir(parents=True, exist_ok=True)
        filter_path = directory / self.filename
        config_path = directory / "config.txt"
        include = f"Include: {self.filename}"
        contents = (
            f"Filter: ON PK Fc {values[0]:g} Hz Gain {values[1]:g} dB Q {values[2]:g}\n"
        )

        with _CONFIG_LOCK:
            filter_path.write_text(contents, encoding="utf-8")
            lines = config_path.read_text(encoding="utf-8").splitlines() if config_path.is_file() else []
            if include not in lines:
                lines.append(include)
                config_path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")

    def clear(self) -> None:
        directory = self._directory()
        filter_path = directory / self.filename
        config_path = directory / "config.txt"
        include = f"Include: {self.filename}"

        with _CONFIG_LOCK:
            if config_path.is_file():
                lines = config_path.read_text(encoding="utf-8").splitlines()
                remaining = [line for line in lines if line.strip() != include]
                if remaining != lines:
                    config_path.write_text("\n".join(remaining).rstrip() + "\n", encoding="utf-8")
            filter_path.unlink(missing_ok=True)