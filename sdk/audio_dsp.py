import time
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
        """Trả về (volume_percent [0..100], volume_db [<= 0.0])."""
        try:
            vol = self._get_endpoint()
            pct = float(vol.GetMasterVolumeLevelScalar() * 100.0)
            db = float(vol.GetMasterVolumeLevel())
            return pct, db
        except Exception as e:
            logging.debug(f"[Pycaw] Lỗi đọc volume: {e}")
            return 50.0, -10.0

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

    def set_balance(self, pan: float) -> None:
        """
        Bẻ cân bằng kênh Trái/Phải:
        pan = -1.0 (lệch hẳn trái), 0.0 (cân bằng 50/50), +1.0 (lệch hẳn phải).
        """
        try:
            pan = max(-1.0, min(1.0, float(pan)))
            vol = self._get_endpoint()
            ch_count = vol.GetChannelCount()
            if ch_count < 2:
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
        """Khôi phục cân bằng kênh loa trái/phải về 50/50."""
        self.set_balance(0.0)
        logging.info("[Pycaw] Đã trả cân bằng kênh âm thanh về 50/50.")


class ScopedAudioClient:
    """Wrapper gắn sẵn feature_id để plugin gọi ctx.audio.clamp_volume / set_balance / reset."""

    def __init__(self, root_client: PycawAudioController, feature_id: str):
        self._root = root_client
        self._fid = feature_id

    def get_volume_info(self) -> tuple[float, float]:
        return self._root.get_volume_info()

    def clamp_volume(self, max_percent: float) -> bool:
        return self._root.clamp_volume(max_percent)

    def set_balance(self, pan: float) -> None:
        self._root.set_balance(pan)

    def reset(self) -> None:
        self._root.reset_all()