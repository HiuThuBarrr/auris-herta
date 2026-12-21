"""Offline posture reminders for Auris."""
import argparse
import atexit
import logging
from pathlib import Path
import sys
import threading
from time import monotonic

if __package__:
    from .logic import Settings, Tracker, measure, read_baseline
else:  # Also support python features/f03_posture_pan/__init__.py
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from features.f03_posture_pan.logic import Settings, Tracker, measure, read_baseline


FEATURE_META = {
    "id": "f03_posture_pan",
    "name": "Nhắc ngồi thẳng",
    "description": "So tư thế với mẫu ngồi thẳng và chỉnh cân bằng loa khi lệch lâu.",
    "author": "Auris",
    "hardware": ["camera"],
    "default_enabled": True,
}
WARN = "Lưng ngươi sắp thành dấu hỏi rồi đấy. Nhìn ta mà ngồi cho thẳng!"
RECOVERED = "Hừ, biết nghe lời sớm thì đỡ khổ rồi."
BASELINE_KEY = "posture_baseline"


def setup(ctx, *, persist_baseline=True):
    try:
        import cv2
        import mediapipe as mp
        from mediapipe.tasks import python
        from mediapipe.tasks.python import vision
    except ImportError as exc:
        logging.warning("[f03] Thiếu thư viện vision: %s", exc)
        return

    def test_feature(request):
        if request.get("id") == FEATURE_META["id"] and ctx.is_enabled():
            ctx.say("Đã nhận lệnh thử. Ta đang theo dõi tư thế qua camera.",
                    mood="idle", priority="NORMAL",
                    voice_file="posture_test.ogg" if
                    (Path(ctx.media_dir) / "posture_test.ogg").is_file() else None)

    # The hub has no unsubscribe. Keep at most one fresh frame while active.
    lock = threading.Lock()
    stop = threading.Event()
    active = subscribed = False
    latest = detector = None
    applied = 0.0
    tracker = Tracker()

    def receive(frame):
        nonlocal latest
        with lock:
            if active and not stop.is_set():
                latest = (monotonic(), frame)

    def balance(value):
        nonlocal applied
        if applied != value:
            applied = None  # Retry neutralization even after a partial failure.
            ctx.audio.set_balance(value)
            applied = value

    def deactivate():
        nonlocal active, latest, detector
        with lock:
            active = False
            latest = None
        try:
            balance(0.0)
        finally:
            if detector is not None:
                old, detector = detector, None
                old.close()

    def activate():
        nonlocal active, subscribed, detector, tracker
        settings = Settings.read(ctx.get_setting)
        model = Path(ctx.dir) / ctx.get_setting(
            "model_path", "models/pose_landmarker_lite.task")
        options = vision.PoseLandmarkerOptions(
            base_options=python.BaseOptions(model_asset_path=str(model)),
            running_mode=vision.RunningMode.IMAGE, num_poses=1)
        detector = vision.PoseLandmarker.create_from_options(options)
        cooldown = tracker.next_warning
        saved = read_baseline(ctx.get_setting(BASELINE_KEY, None)) if persist_baseline else None
        tracker = Tracker(saved)
        tracker.next_warning = cooldown
        with lock:
            active = True
        if not subscribed:
            ctx.hardware.subscribe_camera(receive)
            subscribed = True
        if saved is None:
            ctx.say("Ngồi thẳng và nhìn vào camera để ta lấy tư thế chuẩn.",
                    mood="idle", priority="NORMAL",
                    voice_file="posture_calibration.ogg" if
                    (Path(ctx.media_dir) / "posture_calibration.ogg").is_file() else None)
        else:
            logging.info("[f03] Đang dùng tư thế chuẩn đã lưu.")
        return settings

    def analyze(settings, last_frame, now):
        nonlocal latest
        with lock:
            sample, latest = latest, None
        if sample and now - sample[0] <= settings.frame_timeout_sec:
            stamp, frame = sample
            if (last_frame is not None and stamp - last_frame >
                    settings.sample_sec + settings.frame_timeout_sec):
                tracker.missing()
            last_frame = stamp
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            result = detector.detect(mp.Image(image_format=mp.ImageFormat.SRGB,
                                              data=rgb))
            h, w = rgb.shape[:2]
            pose = measure(result.pose_landmarks, w, h, settings.min_confidence)
            del sample, frame, rgb, result
            cue = tracker.update(pose, stamp, settings)
            if not stop.is_set() and ctx.is_enabled():
                was_neutral = applied == 0.0
                balance(tracker.pan)
                if was_neutral and tracker.pan != 0.0:
                    voice = "posture_punish.ogg" if (
                        Path(ctx.media_dir) / "posture_punish.ogg").is_file() else None
                    ctx.say("Vẫn không chịu ngồi thẳng à? Ta chỉnh loa cho cậu nhớ đời!",
                            mood="angry", priority="NORMAL",
                            voice_file=voice)
                if cue == "calibrated" and persist_baseline:
                    ctx.set_setting(BASELINE_KEY, list(tracker.baseline))
                    logging.info("[f03] Đã lấy tư thế chuẩn và ghi vào cài đặt.")
                elif cue == "warn":
                    voice = "posture_warn.ogg" if (
                        Path(ctx.media_dir) / "posture_warn.ogg").is_file() else None
                    ctx.say(WARN, mood="angry", priority="NORMAL",
                            voice_file=voice)
                elif cue == "recovered":
                    voice = "posture_recovered.ogg" if (
                        Path(ctx.media_dir) / "posture_recovered.ogg").is_file() else None
                    ctx.say(RECOVERED, mood="smug", priority="NORMAL", voice_file=voice)
        elif last_frame is not None and now - last_frame >= settings.frame_timeout_sec:
            tracker.missing()
            balance(0.0)
        return last_frame

    def run():
        failed = False
        poll = Settings().poll_sec
        due = 0
        last_frame = None
        try:
            while not stop.is_set():
                try:
                    if not ctx.is_enabled():
                        deactivate()
                        failed = False
                    elif not failed:
                        if not active:
                            settings = activate()
                            poll = settings.poll_sec
                            due = 0
                            last_frame = None
                        else:
                            settings = Settings.read(ctx.get_setting)
                            poll = settings.poll_sec
                        now = monotonic()
                        if now >= due:
                            due = now + settings.sample_sec
                            last_frame = analyze(settings, last_frame, now)
                except Exception:
                    logging.exception("[f03] Lỗi theo dõi tư thế. Tắt và bật lại để thử lại.")
                    failed = True
                    deactivate()
                stop.wait(poll)
        finally:
            deactivate()

    worker = threading.Thread(target=run, name="PosturePan", daemon=True)
    worker.start()

    def shutdown():
        stop.set()
        worker.join()

    atexit.register(shutdown)


def simulate():
    """Exercise the normal state machine with a virtual clock and no devices."""
    s = Settings(calibration_sec=2, warn_sec=3, pan_delay_sec=2,
                 recovery_sec=2, cooldown_sec=3)
    t = Tracker()
    upright, slouch, right_low = (1, 0), (0.8, 0), (1, -9)
    for now in range(3):
        t.update(upright, now, s)
    for now in range(3, 6):
        assert t.update(slouch, now, s) is None
    assert t.update(slouch, 6, s) == "warn"
    assert t.update(slouch, 7, s) is None and t.pan == 0
    t.update(slouch, 8, s)
    assert t.pan == -0.6
    t.update(right_low, 9, s)
    assert t.pan == 0.6
    t.update(None, 10, s)
    assert t.pan == 0
    t.update(upright, 30, s)
    assert t.update(upright, 31, s) is None
    assert t.update(upright, 32, s) == "recovered" and t.next_warning == 35
    assert read_baseline(list(t.baseline)) == upright
    for invalid in (None, [0, 0], [1, 91], [True, 0], [1, float("nan")], ["1", 0]):
        assert read_baseline(invalid) is None
    restarted = Tracker(read_baseline(list(t.baseline)))
    for now in range(3):
        assert restarted.update(slouch, now, s) is None
    assert restarted.update(slouch, 3, s) == "warn"
    assert restarted.baseline == upright
    print("OK: calibration, saved baseline, warning, pan, recovery, cooldown")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--simulate", action="store_true")
    mode.add_argument("--fast", action="store_true", help="Dùng thời gian ngắn khi thử với camera")
    mode.add_argument("--reset-calibration", action="store_true",
                      help="Xóa tư thế chuẩn đã lưu khi Auris đang tắt")
    args = parser.parse_args()
    if args.simulate:
        simulate()
    elif args.reset_calibration:
        from core.config_manager import ConfigManager

        config = ConfigManager(str(Path(__file__).resolve().parents[2] / "config.json"))
        config.set_feature_setting(FEATURE_META["id"], BASELINE_KEY, None)
        print("OK: posture baseline reset. Start Auris to calibrate again.")
    else:
        def start(ctx):
            if args.fast:
                # In-memory overrides for this standalone process only.
                ctx.config.data["feature_settings"][ctx.id] = dict(
                    ctx.config.data["feature_settings"].get(ctx.id, {}),
                    sample_sec=2, calibration_sec=3, warn_sec=4, pan_delay_sec=2,
                    recovery_sec=2, cooldown_sec=6)
            setup(ctx, persist_baseline=not args.fast)

        try:
            from sdk.testing import run_standalone
        except ImportError as exc:
            if "EqualizerApoClient" not in str(exc):
                raise
            # Current sdk.testing targets an older DSP. Use the same wiring as main.py.
            from core.config_manager import ConfigManager
            from core.event_bus import EventBus
            from sdk.context import FeatureContext
            from sdk.audio_dsp import PycawAudioController
            from sdk.hardware_hub import LazyHardwareHub

            config, bus = ConfigManager(), EventBus()
            hub = LazyHardwareHub(bus, config)
            bus.subscribe("SPEECH_REQUEST", lambda event: print(event["text"], flush=True))
            start(FeatureContext(FEATURE_META["id"], str(Path(__file__).parent),
                                 bus, config, PycawAudioController(config), hub))
            try:
                while True:
                    threading.Event().wait(1)
            except KeyboardInterrupt:
                hub.stop_all()
        else:
            run_standalone(start, FEATURE_META["id"], str(Path(__file__).parent))
