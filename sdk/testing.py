import os
import time
import logging
from core.event_bus import EventBus
from core.config_manager import ConfigManager
from sdk.audio_dsp import EqualizerApoClient
from sdk.hardware_hub import LazyHardwareHub
from sdk.context import FeatureContext

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s", datefmt="%H:%M:%S")

def run_standalone(setup_fn, feature_id: str = "standalone_test", feature_dir: str = ".") -> None:
    """Chạy thử 1 tính năng độc lập ngay trên Terminal mà không cần mở giao diện PySide6."""
    bus = EventBus()
    config = ConfigManager()
    eq = EqualizerApoClient(config)
    hub = LazyHardwareHub(bus, config)

    bus.subscribe("SPEECH_REQUEST", lambda d: print(
        f"\n>>> [HERTA {d.get('priority')} | mood={d.get('mood')}] {d.get('text')} (voice={d.get('voice_path')})"
    ))

    ctx = FeatureContext(feature_id, os.path.abspath(feature_dir), bus, config, eq, hub)
    logging.info(f"[Standalone Test] Đang chạy thử '{feature_id}'. Nhấn Ctrl+C để thoát...")
    setup_fn(ctx)

    try:
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        logging.info("[Standalone Test] Đang dọn dẹp âm thanh và dừng thiết bị...")
        eq.clear_filter(feature_id)
        hub.stop_all()