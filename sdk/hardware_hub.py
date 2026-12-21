import threading
import logging
import numpy as np
import time


class LazyHardwareHub:
    """Chia sẻ chung 1 luồng WASAPI / Webcam / Mic. Chỉ bật thiết bị khi có feature đăng ký."""

    def __init__(self, bus, config):
        self.bus = bus
        self.config = config
        self._stop_event = threading.Event()

        self._audio_subs: list = []
        self._camera_subs: list = []
        self._mic_subs: list = []
        self._mic_pcm_subs: list = []
        self._mic_lock = threading.Lock()

        self._audio_thread: threading.Thread | None = None
        self._camera_thread: threading.Thread | None = None
        self._mic_thread: threading.Thread | None = None

        self.latest_rms_db: float = -60.0
        self.latest_vol_pct: float = 0.0
        self.latest_effective_db: float = -60.0
        self._last_vol_check: float = 0.0
        self._cached_vol_info: tuple[float, float] = (50.0, -10.0)

    def subscribe_audio(self, callback) -> None:
        self._audio_subs.append(callback)
        self.start_audio()

    def start_audio(self) -> None:
        """Start WASAPI loopback even when audio is consumed through the event bus."""
        if self._audio_thread is None or not self._audio_thread.is_alive():
            self._audio_thread = threading.Thread(target=self._audio_loop, daemon=True, name="Hub-WASAPI")
            self._audio_thread.start()

    def subscribe_camera(self, callback) -> None:
        if callback not in self._camera_subs:
            self._camera_subs.append(callback)
        if not self._camera_thread:
            self._camera_thread = threading.Thread(target=self._camera_loop, daemon=True, name="Hub-Camera")
            self._camera_thread.start()

    def unsubscribe_camera(self, callback) -> None:
        if callback in self._camera_subs:
            self._camera_subs.remove(callback)

    def subscribe_mic(self, callback) -> None:
        with self._mic_lock:
            if callback not in self._mic_subs:
                self._mic_subs.append(callback)
            self._start_mic()

    def unsubscribe_mic(self, callback) -> None:
        with self._mic_lock:
            if callback in self._mic_subs:
                self._mic_subs.remove(callback)

    def subscribe_mic_pcm(self, callback) -> None:
        """Subscribe to (PCM16 mono bytes, sample rate) from the shared mic."""
        with self._mic_lock:
            if callback not in self._mic_pcm_subs:
                self._mic_pcm_subs.append(callback)
            self._start_mic()

    def unsubscribe_mic_pcm(self, callback) -> None:
        with self._mic_lock:
            if callback in self._mic_pcm_subs:
                self._mic_pcm_subs.remove(callback)

    def _start_mic(self) -> None:
        if not self._stop_event.is_set() and (
                self._mic_thread is None or not self._mic_thread.is_alive()):
            self._mic_thread = threading.Thread(target=self._mic_loop, daemon=True, name="Hub-Mic")
            self._mic_thread.start()

    def refresh_permissions(self) -> None:
        logging.info("[HardwareHub] Đã cập nhật quyền phần cứng từ Settings.")

    def _audio_loop(self) -> None:
        """Đọc luồng WASAPI Loopback (đầu ra hệ thống), tính dBFS và dải FFT 12 cột theo thang logarit."""
        try:
            import pyaudiowpatch as pyaudio
            p = pyaudio.PyAudio()
            wasapi_info = p.get_host_api_info_by_type(pyaudio.paWASAPI)
            default_speakers = p.get_device_info_by_index(wasapi_info["defaultOutputDevice"])
            if not default_speakers["isLoopbackDevice"]:
                for loopback in p.get_loopback_device_info_generator():
                    if default_speakers["name"] in loopback["name"]:
                        default_speakers = loopback
                        break

            rate = int(default_speakers["defaultSampleRate"])
            channels = int(default_speakers["maxInputChannels"])
            chunk = 1024

            stream = p.open(
                format=pyaudio.paInt16,
                channels=channels,
                rate=rate,
                frames_per_buffer=chunk,
                input=True,
                input_device_index=default_speakers["index"],
            )
            logging.info(f"[HardwareHub] Đã bật WASAPI Loopback: {default_speakers['name']}")

            window = np.hanning(chunk)
            max_bin = min(350, (chunk // 2))
            edges = np.geomspace(2, max_bin, 13).astype(int)
            edges[0] = 1

            while not self._stop_event.is_set():
                raw = stream.read(chunk, exception_on_overflow=False)
                samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
                if channels > 1:
                    samples = samples.reshape(-1, channels).mean(axis=1)

                # Loại bỏ DC offset
                samples = samples - np.mean(samples)
                rms = float(np.sqrt(np.mean(samples ** 2)) + 1e-9)
                rms_db = float(20.0 * np.log10(rms))
                self.latest_rms_db = rms_db
                _, cur_vol_db = self.get_master_volume_info()
                self.latest_effective_db = rms_db + cur_vol_db

                # Tính phổ FFT với cửa sổ Hann và chia 12 cột theo thang logarit + dB
                fft = np.abs(np.fft.rfft(samples * window))
                bars = []
                for i in range(12):
                    start = int(edges[i])
                    end = max(start + 1, int(edges[i + 1]))
                    mag = float(np.max(fft[start:end])) + 1e-9
                    db = 20.0 * np.log10(mag / (chunk / 4.0))
                    level = (db + 55.0) / 50.0
                    bars.append(max(0.05, min(1.0, level)))

                self.bus.publish("VISUALIZER_DATA", {"bars": bars})

                for cb in list(self._audio_subs):
                    try:
                        cb(rms_db, bars)
                    except Exception as e:
                        logging.error(f"[HardwareHub-Audio] Lỗi callback: {e}")

            stream.stop_stream()
            stream.close()
            p.terminate()
        except Exception as e:
            logging.warning(f"[HardwareHub] Không mở được WASAPI Loopback ({e}). Tạm dừng đọc âm thanh hệ thống.")

    def get_master_volume_info(self) -> tuple[float, float]:
        """Trả về (volume_percent [0..100], volume_db [<= 0.0]). Tự cache 0.25s để nhẹ CPU."""
        now = time.time()
        if now - self._last_vol_check < 0.25:
            return self._cached_vol_info

        try:
            import comtypes
            from ctypes import cast, POINTER
            from comtypes import CLSCTX_ALL
            from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

            # Bỏ qua lỗi RPC_E_CHANGED_MODE nếu luồng WASAPI đã khởi tạo COM trước đó
            try:
                comtypes.CoInitialize()
            except OSError:
                pass

            devices = AudioUtilities.GetSpeakers()

            # Tương thích cả pycaw bản mới (.EndpointVolume) lẫn bản cũ (.Activate)
            if hasattr(devices, "EndpointVolume"):
                volume = devices.EndpointVolume
            else:
                raw_dev = getattr(devices, "_dev", devices)
                interface = raw_dev.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
                volume = cast(interface, POINTER(IAudioEndpointVolume))

            vol_pct = float(volume.GetMasterVolumeLevelScalar() * 100.0)
            vol_db = float(volume.GetMasterVolumeLevel())

            self._cached_vol_info = (vol_pct, vol_db)
            self._last_vol_check = now
            self.latest_vol_pct = vol_pct
            return vol_pct, vol_db
        except Exception as e:
            logging.error(f"[HardwareHub] Lỗi đọc Windows Volume: {e}")
            return self._cached_vol_info

    def _camera_loop(self) -> None:
        """Đọc Webcam chu kỳ thấp (1 frame / 2 giây), tự nhả thiết bị khi bị tắt trong Settings."""
        try:
            import cv2
        except ImportError:
            logging.warning("[HardwareHub] Chưa cài opencv-python (requirements-vision.txt). Bỏ qua Camera.")
            return

        cap = None
        active_index = None
        while not self._stop_event.is_set():
            if not self.config.get("enable_camera", True) or not self._camera_subs:
                if cap is not None:
                    cap.release()
                    cap = None
                    active_index = None
                    logging.info("[HardwareHub] Đã giải phóng Webcam.")
                self._stop_event.wait(2.0)
                continue

            idx = int(self.config.get("camera_index", 0))
            if cap is not None and idx != active_index:
                cap.release()
                cap = None
                active_index = None
            if cap is None:
                cap = cv2.VideoCapture(idx)
                if not cap.isOpened():
                    logging.warning(f"[HardwareHub] Không mở được Webcam index={idx}.")
                    cap = None
                    self._stop_event.wait(5.0)
                    continue
                active_index = idx

            ret, frame = cap.read()
            if ret:
                for cb in tuple(self._camera_subs):
                    try:
                        cb(frame)
                    except Exception as e:
                        logging.error(f"[HardwareHub-Camera] Lỗi callback: {e}")

            self._stop_event.wait(2.0)

        if cap is not None:
            cap.release()

    def _mic_loop(self) -> None:
        """Read one shared mic stream for speech input and RMS subscribers."""
        try:
            import sounddevice as sd
        except ImportError:
            logging.warning("[HardwareHub] Thiếu sounddevice. Bỏ qua Micro.")
            return

        rate = 16000
        block_size = rate // 4
        while not self._stop_event.is_set():
            if not self.config.get("enable_mic", True) or not (self._mic_subs or self._mic_pcm_subs):
                self._stop_event.wait(0.25)
                continue
            try:
                with sd.RawInputStream(samplerate=rate, channels=1, dtype="int16",
                                       blocksize=block_size) as stream:
                    rms_window = b""
                    next_rms = 0.0
                    while not self._stop_event.is_set() and self.config.get("enable_mic", True):
                        with self._mic_lock:
                            rms_subs, pcm_subs = tuple(self._mic_subs), tuple(self._mic_pcm_subs)
                        if not (rms_subs or pcm_subs):
                            break
                        data, overflowed = stream.read(block_size)
                        if self._stop_event.is_set() or not self.config.get("enable_mic", True):
                            break
                        if overflowed:
                            rms_window = b""
                            continue
                        pcm = bytes(data)
                        for cb in pcm_subs:
                            try:
                                cb(pcm, rate)
                            except Exception:
                                logging.exception("[HardwareHub-Mic] Lỗi callback PCM.")
                        now = time.monotonic()
                        if rms_subs and now >= next_rms:
                            rms_window += pcm
                            if len(rms_window) >= rate:
                                samples = np.frombuffer(rms_window, dtype=np.int16).astype(np.float32)
                                rms = float(np.sqrt(np.mean((samples / 32768) ** 2)) + 1e-9)
                                rms_db = float(20.0 * np.log10(rms))
                                for cb in rms_subs:
                                    try:
                                        cb(rms_db)
                                    except Exception:
                                        logging.exception("[HardwareHub-Mic] Lỗi callback RMS.")
                                next_rms, rms_window = now + 2.0, b""
            except Exception as e:
                logging.warning(f"[HardwareHub] Lỗi đọc Micro: {e}")
                self._stop_event.wait(5.0)

    def reset_audio_balance(self) -> None:
        """Đưa cân bằng loa trái/phải về 50/50 qua pycaw."""
        try:
            from ctypes import cast, POINTER
            from comtypes import CLSCTX_ALL
            from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
            devices = AudioUtilities.GetSpeakers()
            interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
            volume = cast(interface, POINTER(IAudioEndpointVolume))
            master = volume.GetMasterVolumeLevelScalar()
            for ch in range(volume.GetChannelCount()):
                volume.SetChannelVolumeLevelScalar(ch, master, None)
            logging.info("[HardwareHub] Đã cân bằng lại kênh âm thanh hệ thống (50/50).")
        except Exception as e:
            logging.debug(f"[HardwareHub] Bỏ qua reset balance: {e}")

    def stop_all(self) -> None:
        self._stop_event.set()
