import math
import os
import logging
from ctypes import cast, POINTER
import comtypes
from comtypes import CLSCTX_ALL
from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume


class PycawAudioController:
    """Điều khiển âm thanh Windows trực tiếp qua pycaw (không cần Equalizer APO)."""

    def __init__(self, config_manager):
        self.config = config_manager
        self._last_balance_set: float = 0.0

    def _get_endpoint(self):
        try:
            comtypes.CoInitialize()
        except OSError:
            pass

        devices = AudioUtilities.GetSpeakers()
        if hasattr(devices, "EndpointVolume"):
            return devices.EndpointVolume

        raw_dev = getattr(devices, "_dev", devices)
        interface = raw_dev.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
        return cast(interface, POINTER(IAudioEndpointVolume))

    def get_volume_info(self) -> tuple[float, float]:
        """Trả về (volume_percent [0..100], physical_attenuation_db [<= 0.0])."""
        try:
            vol = self._get_endpoint()
            scalar = float(vol.GetMasterVolumeLevelScalar())
            pct = scalar * 100.0
            # Quy đổi suy hao tuyến tính sang dB chuẩn xác (30% -> -10.46 dB)
            phys_db = 20.0 * math.log10(max(1e-4, scalar))
            return pct, phys_db
        except Exception as e:
            logging.debug(f"[Pycaw] Lỗi đọc volume: {e}")
            return 50.0, -6.02

    def clamp_volume(self, max_percent: float) -> bool:
        """Ép âm lượng hệ thống kéo xuống max_percent nếu đang vượt ngưỡng."""
        try:
            vol = self._get_endpoint()
            target = max(0.0, min(1.0, max_percent / 100.0))
            current = float(vol.GetMasterVolumeLevelScalar())
            if current > target:
                vol.SetMasterVolumeLevelScalar(target, None)
                return True
            return False
        except Exception as e:
            logging.debug(f"[Pycaw] Lỗi ép trần volume: {e}")
            return False

    def step_down_session_volume(self, step: float = 0.15, min_scalar: float = 0.2) -> bool:
        """Hạ bớt âm lượng riêng của ứng dụng đang phát nhạc ồn nhất (Spotify, Chrome...)."""
        try:
            try:
                comtypes.CoInitialize()
            except OSError:
                pass
            my_pid = os.getpid()
            changed = False
            for session in AudioUtilities.GetAllSessions():
                if session.Process and session.Process.pid != my_pid:
                    svol = session.SimpleAudioVolume
                    cur = float(svol.GetMasterVolume())
                    if cur > min_scalar:
                        svol.SetMasterVolume(max(min_scalar, cur - step), None)
                        changed = True
            return changed
        except Exception as e:
            logging.debug(f"[Pycaw] Lỗi hạ session volume: {e}")
            return False

    def set_balance(self, pan: float) -> None:
        """Bẻ cân bằng kênh Trái/Phải: -1.0 (trái) đến +1.0 (phải)."""
        try:
            pan = max(-1.0, min(1.0, float(pan)))
            vol = self._get_endpoint()
            if vol.GetChannelCount() < 2:
                return

            master = float(vol.GetMasterVolumeLevelScalar())
            left_scalar = master * min(1.0, 1.0 - pan)
            right_scalar = master * min(1.0, 1.0 + pan)

            vol.SetChannelVolumeLevelScalar(0, max(0.0, min(1.0, left_scalar)), None)
            vol.SetChannelVolumeLevelScalar(1, max(0.0, min(1.0, right_scalar)), None)
            self._last_balance_set = pan
        except Exception as e:
            logging.debug(f"[Pycaw] Lỗi chỉnh balance: {e}")

    def reset_all(self) -> None:
        self.set_balance(0.0)
        logging.info("[Pycaw] Đã trả cân bằng kênh âm thanh về 50/50.")


class ScopedAudioClient:
    def __init__(self, root_client: PycawAudioController, feature_id: str):
        self._root = root_client
        self._fid = feature_id

    def get_volume_info(self) -> tuple[float, float]:
        return self._root.get_volume_info()

    def clamp_volume(self, max_percent: float) -> bool:
        return self._root.clamp_volume(max_percent)

    def step_down_session_volume(self, step: float = 0.15, min_scalar: float = 0.2) -> bool:
        return self._root.step_down_session_volume(step, min_scalar)

    def set_balance(self, pan: float) -> None:
        self._root.set_balance(pan)

    def reset(self) -> None:
        self._root.reset_all()