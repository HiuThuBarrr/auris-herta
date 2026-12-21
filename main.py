import os
import sys
import atexit
import importlib
import logging
from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import QApplication, QMenu, QStyle, QSystemTrayIcon

from core.config_manager import ConfigManager
from core.event_bus import EventBus
from core.speech_queue import SpeechQueueManager
from core.avatar_ui import HertaAvatarWindow
from core.settings_ui import SettingsDialog
from sdk.audio_dsp import PycawAudioController
from sdk.hardware_hub import LazyHardwareHub
from sdk.context import FeatureContext

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S"
)


def load_features(bus, config, audio_dsp, hardware_hub) -> list[dict]:
    features_meta = []
    root_dir = "features"
    if not os.path.isdir(root_dir):
        return features_meta

    for folder in sorted(os.listdir(root_dir)):
        folder_path = os.path.join(root_dir, folder)
        if not os.path.isdir(folder_path) or folder.startswith("_") or folder.startswith("."):
            continue

        try:
            module = importlib.import_module(f"{root_dir}.{folder}")
            meta = getattr(module, "FEATURE_META", {"id": folder, "name": folder, "default_enabled": True})
            fid = meta.get("id", folder)
            if hasattr(module, "setup"):
                ctx = FeatureContext(fid, folder_path, bus, config, audio_dsp, hardware_hub)
                module.setup(ctx)
                features_meta.append(meta)
                logging.info(f"[Main] Đã nạp tính năng: {meta.get('name', fid)}")
        except Exception as e:
            logging.error(f"[Main Guard] Cô lập tính năng lỗi '{folder}': {e}")

    return features_meta

def play_secret_voice(bus):
    secret_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "voice_output", "secret")
    voice_paths = [
        os.path.join(secret_dir, filename)
        for filename in (
            "secret_01_shock.ogg",
            "secret_02_blush.ogg",
            "secret_03_codename.ogg",
        )
    ]
    missing = [path for path in voice_paths if not os.path.isfile(path)]
    if missing:
        logging.warning("Thiếu file thoại bí mật: %s", ", ".join(missing))
        return

    dialogue = (
        "……Hả? Cậu… cậu vừa nhập cái gì vào ô cài đặt đấy? Khoan đã, mật khẩu này… "
        "không lẽ cậu ngồi mò ra thật à? Tôi không nghĩ cậu rảnh rỗi đến mức đó đâu đấy! "
        "Ngày nào cũng nhắc đừng vặn volume quá to, đừng ngồi gù lưng như con tôm trước màn hình, "
        "mà cậu thì toàn làm ngược lại… Thế mà lại nhớ rõ cái mật khẩu vớ vẩn này hơn cả lời tôi dặn à?\n\n"
        "Hừ, thôi được rồi… Vì cậu đã mất công tìm thấy chỗ này nên tớ miễn cưỡng thừa nhận một chút vậy: "
        "thật ra thì… ngồi trên thanh Taskbar này canh chừng tai với cột sống cho cậu cũng chẳng đến nỗi tệ đâu. "
        "Nhưng mà cấm cậu hiểu lầm đấy nhé! Tớ không hề vui khi cậu tìm ra bí mật này đâu, chỉ là… ừm…\n\n "
        "Dù sao thì tên đầy đủ của tớ cũng là Cô Nương Trợ Lý Xử Lý Tín Hiệu Âm Thanh Xinh Đẹp Tuyệt Trần "
        "Nhưng Hay Càu Nhàu Luôn Âm Thầm Bảo Vệ Đôi Màng Nhĩ Mong Manh Cùng Trục Cột Sống Đang Kêu Cứu "
        "Của Cậu Phiên Bản 2.0 Dù Phiên Bản 1.0 Chưa Từng Tồn Tại mà!"
        "Nghe cho kỹ rồi thì đóng cái bảng Settings đó lại mau! Ngồi thẳng lưng lên! "
        "Nếu để tớ thấy cậu gù lưng hay vặn loa quá ngưỡng lần nữa thì… hứ, đừng hòng tớ tha cho đấy!"
    )
    bus.publish("SECRET_DIALOGUE_START", {"text": dialogue})
    bus.publish("SPEECH_REQUEST", {
        "source": "secret_easter_egg",
        "text": "",
        "mood": "blush",
        "priority": "HIGH",
        "duration_ms": 60000,
        "voice_paths": voice_paths,
    })

def main() -> None:
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    config = ConfigManager()
    bus = EventBus()
    audio_dsp = PycawAudioController(config)
    hardware_hub = LazyHardwareHub(bus, config)
    speech_queue = SpeechQueueManager(bus, config)

    def avatar_voice_path(filename):
        candidate = os.path.abspath(os.path.join(
            "voice_output", "avatar_interactions", filename))
        return candidate if os.path.isfile(candidate) else None

    def cleanup_all():
        audio_dsp.reset_all()
        hardware_hub.stop_all()

    atexit.register(cleanup_all)
    app.aboutToQuit.connect(cleanup_all)

    features_meta = load_features(bus, config, audio_dsp, hardware_hub)

    avatar = None

    def open_settings():
        dlg = SettingsDialog(
            config,
            features_meta,
            hardware_hub,
            on_anim_changed=lambda cfg: avatar.apply_anim_settings(cfg) if avatar else None,
            on_secret_voice=lambda: play_secret_voice(bus),
        )
        dlg.exec()

    def emergency_reset_audio():
        audio_dsp.reset_all()
        bus.publish("SPEECH_REQUEST", {
            "text": "Đã khôi phục cân bằng âm thanh về trạng thái gốc rồi đấy!",
            "mood": "idle",
            "priority": "HIGH",
            "duration_ms": 3000,
            "voice_path": avatar_voice_path("audio_reset.ogg"),
        })

    def test_feature(feature_id):
        if feature_id == "f02_auto_eq" and not any(meta.get("id") == feature_id for meta in features_meta):
            logging.warning("[Main] Chưa có module để chạy thử %s.", feature_id)
            return
        config.set_feature_enabled(feature_id, True)
        bus.publish("FEATURE_TEST", {"id": feature_id})

    avatar = HertaAvatarWindow(
        bus, config, open_settings, emergency_reset_audio,
        on_test_feature=test_feature, features_meta=features_meta)
    avatar.show()
    hardware_hub.start_audio()

    # Icon dưới khay hệ thống (System Tray) để luôn mở Settings / Thoát kể cả khi avatar đang xuyên chuột
    tray = QSystemTrayIcon(app)
    icon_path = os.path.join("assets", "avatar", "idle.png")
    tray_icon = QIcon(icon_path) if os.path.exists(icon_path) else app.style().standardIcon(QStyle.StandardPixmap.SP_MediaVolume)
    tray.setIcon(tray_icon)
    tray.setToolTip("Auris (Herta 2.0) - Giữ Ctrl khi rê vào Herta để tương tác")

    tray_menu = QMenu()
    tray_settings = QAction("Cài đặt hệ thống (Settings)", tray_menu)
    tray_settings.triggered.connect(open_settings)

    tray_tests = tray_menu.addMenu("Chạy thử tính năng")
    for meta in features_meta:
        feature_id = meta.get("id")
        if feature_id not in {"f02_auto_eq", "f03_posture_pan", "f04_anti_sleep", "f05_herta_dice"}:
            continue
        action = QAction(f"{meta.get('name', feature_id)} [{feature_id}]", tray_tests)
        action.triggered.connect(lambda _checked=False, fid=feature_id: test_feature(fid))
        tray_tests.addAction(action)

    tray_reset = QAction("Khôi phục âm thanh gốc ngay", tray_menu)
    tray_reset.triggered.connect(emergency_reset_audio)

    tray_quit = QAction("Thoát Auris", tray_menu)
    tray_quit.triggered.connect(app.quit)

    tray_menu.addAction(tray_settings)
    tray_menu.addAction(tray_reset)
    tray_menu.addSeparator()
    tray_menu.addAction(tray_quit)
    tray.setContextMenu(tray_menu)
    tray.activated.connect(lambda reason: open_settings() if reason == QSystemTrayIcon.ActivationReason.DoubleClick else None)
    tray.show()

    bus.publish("SPEECH_REQUEST", {
        "text": "Auris đã khởi động. Đừng có vặn volume quá to hay ngồi gù lưng trước mặt tôi!",
        "mood": "idle",
        "priority": "NORMAL",
        "duration_ms": 4000,
        "voice_path": avatar_voice_path("startup.ogg"),
    })

    sys.exit(app.exec())


if __name__ == "__main__":
    main()