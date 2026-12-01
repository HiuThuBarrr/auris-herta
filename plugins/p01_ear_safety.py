"""
Plugin p01_ear_safety: Giám sát Master Volume của Windows theo thời gian thực.
- Vượt 75%: Tự động hạ về 50% và cảnh báo.
- Cố tình tăng lại trong vòng 10 giây: Phạt lệch âm thanh sang 1 bên tai trong 10 giây.
"""
import time
import threading
import logging
from ctypes import cast, POINTER
import comtypes
from comtypes import CLSCTX_ALL
from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

SAFE_LIMIT = 0.75       # Ngưỡng cảnh báo (75%)
RESET_LEVEL = 0.50      # Mức âm lượng kéo về khi cảnh báo (50%)
PUNISH_WINDOW = 10.0    # Thời gian thử thách (giây)
PUNISH_DURATION = 10.0  # Thời gian bị phạt lệch kênh (giây)


def _get_volume_interface():
    devices = AudioUtilities.GetSpeakers()
    interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
    return cast(interface, POINTER(IAudioEndpointVolume))


def register(bus) -> None:
    def monitor_loop():
        # Bắt buộc khởi tạo COM khi dùng pycaw trong luồng phụ trên Windows
        comtypes.CoInitialize()
        try:
            volume = _get_volume_interface()
            last_warn_time = 0.0
            is_punishing = False

            while True:
                time.sleep(0.5)
                if is_punishing:
                    continue

                current_vol = volume.GetMasterVolumeLevelScalar()

                if current_vol > SAFE_LIMIT:
                    now = time.time()

                    # Nếu tái phạm trong vòng 10 giây -> Kích hoạt hình phạt lệch kênh
                    if (now - last_warn_time) <= PUNISH_WINDOW:
                        is_punishing = True
                        logging.info("[p01_ear_safety] Tái phạm! Kích hoạt phạt lệch kênh.")
                        volume.SetMasterVolumeLevelScalar(0.45, None)

                        # Ép âm thanh chỉ phát bên tai trái (kênh 0), tắt kênh phải (kênh 1)
                        if volume.GetChannelCount() >= 2:
                            volume.SetChannelVolumeLevelScalar(0, 0.45, None)
                            volume.SetChannelVolumeLevelScalar(1, 0.02, None)

                        bus.publish("HERTA_REACT", {
                            "sprite": "angry",
                            "text": "Nói không nghe đúng không?! Cứng đầu thì nghe một bên tai cho tỉnh táo nhé!",
                            "duration_ms": int(PUNISH_DURATION * 1000)
                        })
                        bus.publish("PLAY_VOICE", {"file": "angry_punish.ogg"})

                        time.sleep(PUNISH_DURATION)

                        # Trả lại cân bằng 2 bên tai
                        if volume.GetChannelCount() >= 2:
                            volume.SetChannelVolumeLevelScalar(0, RESET_LEVEL, None)
                            volume.SetChannelVolumeLevelScalar(1, RESET_LEVEL, None)
                        volume.SetMasterVolumeLevelScalar(RESET_LEVEL, None)

                        bus.publish("HERTA_REACT", {
                            "sprite": "idle",
                            "text": "Hứ, lần này ta tha đấy. Liệu hồn mà giữ nguyên mức âm lượng này!",
                            "duration_ms": 4000
                        })
                        is_punishing = False
                        last_warn_time = 0.0

                    # Cảnh báo lần đầu
                    else:
                        last_warn_time = now
                        percent = int(current_vol * 100)
                        logging.info(f"[p01_ear_safety] Âm lượng quá cao ({percent}%), hạ về 50%.")
                        volume.SetMasterVolumeLevelScalar(RESET_LEVEL, None)

                        bus.publish("HERTA_REACT", {
                            "sprite": "angry",
                            "text": f"Ê! Vặn tận {percent}% định làm hỏng màng nhĩ à? Ta hạ xuống 50% rồi đấy!",
                            "duration_ms": 4500
                        })
                        bus.publish("PLAY_VOICE", {"file": "warn_volume.ogg"})

        except Exception as e:
            logging.error(f"[p01_ear_safety] Lỗi luồng giám sát âm lượng: {e}")
        finally:
            comtypes.CoUninitialize()

    thread = threading.Thread(target=monitor_loop, daemon=True)
    thread.start()