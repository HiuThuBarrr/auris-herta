import os
import logging
from ctypes import cast, POINTER
import comtypes
from comtypes import CLSCTX_ALL
from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume


class PycawAudioController:
    """Điều khiển trực tiếp Windows Volume (%) và hiệu ứng làm đục tiếng (muddy) tạm thời."""

    def __init__(self, config_manager):
        self.config = config_manager
        self._muddy_sessions: list[tuple] = []
        self._is_muddy = False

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

    def get_volume_percent(self) -> float:
        """Đọc thẳng mức % trên thanh trượt âm lượng Windows (0..100)."""
        try:
            vol = self._get_endpoint()
            return float(vol.GetMasterVolumeLevelScalar() * 100.0)
        except Exception as e:
            logging.debug(f"[Pycaw] Lỗi đọc volume: {e}")
            return 0.0

    def set_volume_percent(self, percent: float) -> None:
        """Đặt thẳng mức % cho thanh trượt âm lượng Windows."""
        try:
            vol = self._get_endpoint()
            target = max(0.0, min(1.0, float(percent) / 100.0))
            vol.SetMasterVolumeLevelScalar(target, None)
        except Exception as e:
            logging.debug(f"[Pycaw] Lỗi đặt volume: {e}")

    def set_balance(self, pan: float) -> None:
        """Bẻ cân bằng kênh Trái/Phải (-1.0 đến +1.0)."""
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
        except Exception as e:
            logging.debug(f"[Pycaw] Lỗi chỉnh balance: {e}")

    def apply_muddy_punishment(self, safe_volume_pct: float) -> None:
        """
        Phạt tức thì:
        1. Kéo Windows Volume về đúng mức trần an toàn.
        2. Bóp nghẹt âm lượng các app đang phát + bẻ lệch pha/kênh tạo cảm giác muddy, bí tiếng.
        """
        self.set_volume_percent(safe_volume_pct)
        self.set_balance(-0.65)

        if self._is_muddy:
            return

        try:
            try:
                comtypes.CoInitialize()
            except OSError:
                pass
            my_pid = os.getpid()
            for session in AudioUtilities.GetAllSessions():
                if session.Process and session.Process.pid != my_pid:
                    svol = session.SimpleAudioVolume
                    orig = float(svol.GetMasterVolume())
                    if orig > 0.08:
                        # Bóp nghẹt xuống 22% để âm thanh bí, đục lại rõ rệt
                        svol.SetMasterVolume(orig * 0.22, None)
                        self._muddy_sessions.append((svol, orig))
            self._is_muddy = True
        except Exception as e:
            logging.debug(f"[Pycaw] Lỗi apply_muddy_punishment: {e}")

    def clear_muddy_punishment(self) -> None:
        """Gỡ trạng thái muddy và trả cân bằng loa về 50/50."""
        self.set_balance(0.0)
        for svol, orig in self._muddy_sessions:
            try:
                svol.SetMasterVolume(orig, None)
            except Exception:
                pass
        self._muddy_sessions.clear()
        self._is_muddy = False

    def reset_all(self) -> None:
        self.clear_muddy_punishment()
        logging.info("[Pycaw] Đã khôi phục âm thanh về trạng thái bình thường.")


class ScopedAudioClient:
    def __init__(self, root_client: PycawAudioController, feature_id: str):
        self._root = root_client
        self._fid = feature_id

    def get_volume_percent(self) -> float:
        return self._root.get_volume_percent()

    def set_volume_percent(self, percent: float) -> None:
        self._root.set_volume_percent(percent)

    def set_balance(self, pan: float) -> None:
        self._root.set_balance(pan)

    def apply_muddy(self, safe_volume_pct: float) -> None:
        self._root.apply_muddy_punishment(safe_volume_pct)

    def clear_muddy(self) -> None:
        self._root.clear_muddy_punishment()

    def reset(self) -> None:
        self._root.reset_all()