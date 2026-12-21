"""Nhắc khi gục đầu hoặc nhắm cả hai mắt."""

import argparse
import atexit
import logging
from dataclasses import dataclass, fields
from math import atan2, degrees, hypot, isfinite
from os import getenv
from pathlib import Path
from sys import path as module_path
from threading import Condition, Thread
from time import monotonic


FEATURE_META = {
    "id": "f04_anti_sleep",
    "name": "Chống buồn ngủ & Yapping tương tác",
    "description": "Nhắc khi gục đầu hoặc nhắm cả hai mắt.",
    "author": "Auris",
    "hardware": ["camera"],
    "default_enabled": True,
}

REMINDERS = (
    ("Ngủ gật rồi à? Mở mắt ra coi. Ta còn chưa nói xong đâu đấy!",
     "smug", "LOW", "sleepy_whisper.ogg"),
    ("Này, mở mắt ra. Ta đang nói với ngươi đấy!",
     "angry", "NORMAL", "wake_up.ogg"),
)
HEAD_REMINDERS = (
    ("Gục đầu rồi à? Ngẩng lên coi. Ta còn chưa nói xong đâu đấy!",
     "sleepy_whisper.ogg"),
    ("Này, ngẩng đầu lên. Ta đang nói với ngươi đấy!", "wake_up.ogg"),
)
MODEL_NAME = "face_landmarker.task"
LOG = logging.getLogger("f04_anti_sleep")
EYE_CONTOURS = (
    (362, 263, 385, 380, 387, 373),
    (33, 133, 160, 144, 158, 153),
)


@dataclass(frozen=True)
class Settings:
    eyes_closed_sec: float = 8.0
    head_down_sec: float = 8.0
    head_down_deg: float = 30.0
    followup_sec: float = 15.0
    cooldown_sec: float = 180.0
    eye_closed_score: float = 0.60
    eye_closed_ratio: float = 0.19
    frame_gap_sec: float = 4.5

    @classmethod
    def read(cls, ctx):
        values = {}
        for field in fields(cls):
            value = float(ctx.get_setting(field.name, field.default))
            if not isfinite(value) or value < 0:
                raise ValueError(f"Giá trị không hợp lệ: {field.name}")
            values[field.name] = value
        if (not 0 < values["eye_closed_score"] <= 1
                or not 0 < values["eye_closed_ratio"] < 1
                or not values["frame_gap_sec"]):
            raise ValueError("Ngưỡng nhận diện mắt hoặc frame_gap_sec ngoài phạm vi")
        if not 0 < values["head_down_deg"] < 90:
            raise ValueError("head_down_deg phải nằm giữa 0 và 90 độ")
        return cls(**values)


class ReminderTracker:
    def __init__(self):
        self.last_frame = None
        self.last_sent = float("-inf")
        self.reset_episode()

    def reset_episode(self):
        self.since = {}
        self.reason = None
        self.followup_due = None
        self.sent = 0

    def expire(self, now, settings):
        if self.last_frame is not None and now - self.last_frame > settings.frame_gap_sec:
            self.last_frame = None
            self.reset_episode()

    def observe(self, closed, head_down, sampled_at, now, settings):
        """Return a reminder only when a fresh frame confirms a sign."""
        self.expire(sampled_at, settings)
        if now - sampled_at > settings.frame_gap_sec:
            self.expire(now, settings)
            return 0
        self.last_frame = sampled_at
        signs = {
            name: duration
            for name, present, duration in (
                ("head_down", head_down, settings.head_down_sec),
                ("eyes_closed", closed, settings.eyes_closed_sec),
            )
            if present
        }
        if not signs or (self.reason is not None and self.reason not in signs):
            self.reset_episode()
            return 0
        self.since = {name: self.since.get(name, sampled_at) for name in signs}

        if self.sent == 0:
            if now - self.last_sent < settings.cooldown_sec:
                return 0
            reason = next((name for name, duration in signs.items()
                           if sampled_at - self.since[name] >= duration), None)
            if reason is None:
                return 0
            self.reason = reason
            self.followup_due = now + settings.followup_sec
        elif self.sent != 1 or sampled_at < self.followup_due:
            return 0

        self.sent += 1
        self.last_sent = now
        return self.sent


def blink_scores(blendshapes):
    if len(blendshapes) != 1:
        return ()
    scores = {shape.category_name: shape.score for shape in blendshapes[0]}
    values = (scores.get("eyeBlinkLeft"), scores.get("eyeBlinkRight"))
    return values if all(value is not None and isfinite(value) for value in values) else ()


def eye_opening_ratios(faces, width, height):
    if len(faces) != 1 or len(faces[0]) <= 387:
        return ()
    face = faces[0]

    def span(a, b):
        return hypot((a.x - b.x) * width, (a.y - b.y) * height)

    ratios = []
    for contour in EYE_CONTOURS:
        points = [face[i] for i in contour]
        if not all(0 <= p.x <= 1 and 0 <= p.y <= 1 for p in points):
            return ()
        corner1, corner2, upper1, lower1, upper2, lower2 = points
        eye_width = span(corner1, corner2)
        if eye_width < 8:
            return ()
        ratios.append((span(upper1, lower1) + span(upper2, lower2)) / (2 * eye_width))
    return tuple(ratios)


def downward_pitch(matrices):
    if len(matrices) != 1:
        return None
    matrix = matrices[0]
    # Column 2 is the face's forward axis in camera space, where Y points up.
    x, y, z = (float(matrix[row][2]) for row in range(3))
    if not all(isfinite(axis) for axis in (x, y, z)) or hypot(x, y, z) < 1e-6:
        return None
    return degrees(atan2(-y, hypot(x, z)))


def create_alarm(ctx):
    """Keep feature-owned playback on the Qt main thread."""
    try:
        from PySide6.QtCore import QCoreApplication, QObject, Qt, QUrl, Signal, Slot
        from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
    except ImportError as exc:
        LOG.warning("Không mở được trình phát âm báo: %s", exc)
        return None

    app = QCoreApplication.instance()
    if app is None:
        return None

    class Alarm(QObject):
        requested = Signal(bool)

        def __init__(self):
            super().__init__(app)
            self.closed = False
            self.output = QAudioOutput(self)
            self.player = QMediaPlayer(self)
            self.player.setAudioOutput(self.output)
            self.player.setLoops(QMediaPlayer.Loops.Infinite)
            self.player.errorOccurred.connect(self.report_error)
            self.requested.connect(self.apply, Qt.ConnectionType.QueuedConnection)
            app.aboutToQuit.connect(self.close)

        def request(self, enabled):
            self.requested.emit(enabled)

        @Slot(bool)
        def apply(self, enabled):
            if self.closed or not enabled or not ctx.is_enabled():
                self.player.stop()
                return

            media = Path(ctx.media_dir)
            source = next((path for path in (
                media / "anti_sleep_alarm.mp3",
                media / "anti_sleep_followup.ogg",
            ) if path.is_file()), None)
            if source is None:
                LOG.warning("Thiếu âm báo trong %s", media)
                return
            try:
                volume = float(ctx.get_setting("alarm_volume", 0.35))
                if not isfinite(volume):
                    raise ValueError("alarm_volume")
            except (TypeError, ValueError):
                volume = 0.35
            self.output.setVolume(max(0.0, min(1.0, volume)))
            self.player.setSource(QUrl.fromLocalFile(str(source.resolve())))
            self.player.play()

        def report_error(self, _error, message):
            LOG.warning("Lỗi phát âm báo: %s", message)

        @Slot()
        def close(self):
            self.closed = True
            self.player.stop()

    return Alarm().request


def setup(ctx):
    try:
        import cv2
        import mediapipe as mp
        from mediapipe.tasks import python
        from mediapipe.tasks.python import vision
    except ImportError as exc:
        LOG.warning("Thiếu thư viện Vision: %s", exc)
        return

    def test_feature(request):
        if request.get("id") == FEATURE_META["id"] and ctx.is_enabled():
            ctx.say("Đã nhận lệnh thử. Ta đang kiểm tra mắt và góc cúi đầu.",
                    mood="idle", priority="NORMAL",
                    voice_file="anti_sleep_test.ogg" if
                    (Path(ctx.media_dir) / "anti_sleep_test.ogg").is_file() else None)

    ctx.bus.subscribe("FEATURE_TEST", test_feature)

    request_alarm = create_alarm(ctx)
    diagnostics = getenv("AURIS_F04_DEBUG") == "1"
    condition = Condition()
    pending = None
    accepting = stopped = False

    def receive(frame):
        nonlocal pending
        with condition:
            if accepting and not stopped and ctx.is_enabled():
                pending = (monotonic(), frame)
                condition.notify()

    def run():
        nonlocal pending, accepting
        tracker = ReminderTracker()
        detector = None
        subscribed = failed = False
        alarm_active = False

        def sync_alarm():
            nonlocal alarm_active
            active = tracker.sent == 2
            if active != alarm_active:
                alarm_active = active
                if request_alarm is not None:
                    request_alarm(active)

        try:
            while True:
                with condition:
                    condition.wait_for(lambda: stopped or pending is not None, timeout=0.25)
                    if stopped:
                        return
                    sample, pending = pending, None

                if not ctx.is_enabled():
                    with condition:
                        accepting = False
                        pending = None
                    tracker.reset_episode()
                    tracker.last_frame = None
                    sync_alarm()
                    failed = False
                    continue
                if failed:
                    continue

                try:
                    settings = Settings.read(ctx)
                    if not accepting:
                        if detector is None:
                            model = Path(ctx.dir) / ctx.get_setting(
                                "model_path", f"models/{MODEL_NAME}")
                            if not model.is_file():
                                raise FileNotFoundError(model)
                            options = vision.FaceLandmarkerOptions(
                                base_options=python.BaseOptions(model_asset_path=str(model)),
                                running_mode=vision.RunningMode.IMAGE,
                                num_faces=1,
                                output_face_blendshapes=True,
                                output_facial_transformation_matrixes=True,
                            )
                            detector = vision.FaceLandmarker.create_from_options(options)
                        with condition:
                            accepting = True
                        if not subscribed:
                            ctx.hardware.subscribe_camera(receive)
                            subscribed = True
                            if diagnostics:
                                LOG.info("Đang chờ hình từ webcam")

                    if sample is None:
                        tracker.expire(monotonic(), settings)
                        sync_alarm()
                        continue
                    stamp, frame = sample
                    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                    image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
                    result = detector.detect(image)
                    pitch = downward_pitch(result.facial_transformation_matrixes)
                    height, width = rgb.shape[:2]
                    scores = blink_scores(result.face_blendshapes)
                    ratios = eye_opening_ratios(result.face_landmarks, width, height)
                    score_closed = bool(scores) and min(scores) >= settings.eye_closed_score
                    lids_closed = (bool(ratios) and (pitch is None or abs(pitch) <= 40)
                                   and max(ratios) <= settings.eye_closed_ratio)
                    face_visible = bool(result.face_landmarks)
                    closed = face_visible and (score_closed or lids_closed)
                    head_down = face_visible and pitch is not None and pitch >= settings.head_down_deg
                    if diagnostics:
                        if face_visible:
                            LOG.info("Gục đầu=%s, nhắm hai mắt=%s, góc cúi=%s, Blink=%s, mí mắt=%s",
                                     head_down, closed, f"{pitch:.1f}°" if pitch is not None else "?",
                                     tuple(round(score, 2) for score in scores),
                                     tuple(round(ratio, 2) for ratio in ratios))
                        else:
                            LOG.info("Không thấy mặt, đặt lại bộ đếm")
                    del sample, frame, rgb, image, result
                    if stopped or not ctx.is_enabled():
                        tracker.reset_episode()
                        tracker.last_frame = None
                        sync_alarm()
                        continue
                    reminder = tracker.observe(closed, head_down, stamp, monotonic(), settings)
                    if reminder:
                        text, mood, priority, asset = REMINDERS[reminder - 1]
                        if tracker.reason == "head_down":
                            text, asset = HEAD_REMINDERS[reminder - 1]
                        voice = asset if asset and (Path(ctx.media_dir) / asset).is_file() else None
                        ctx.say(text, mood=mood, voice_file=voice, priority=priority)
                    sync_alarm()
                except Exception as exc:
                    LOG.warning("Tạm dừng theo dõi mắt: %s. Tắt và bật tính năng để thử lại.", exc)
                    with condition:
                        accepting = False
                        pending = None
                    tracker.reset_episode()
                    tracker.last_frame = None
                    sync_alarm()
                    failed = True
                    if detector is not None:
                        old, detector = detector, None
                        old.close()
        finally:
            tracker.reset_episode()
            sync_alarm()
            if detector is not None:
                detector.close()

    worker = Thread(target=run, name="AntiSleep", daemon=True)

    def shutdown():
        nonlocal stopped, pending
        with condition:
            stopped = True
            pending = None
            condition.notify_all()
        worker.join(timeout=2)

    worker.start()
    atexit.register(shutdown)


def simulate():
    settings = Settings()
    normal = (False, False)
    eyes = (True, False)
    head = (False, True)

    def feed(tracker, start, end, signals):
        return [(t, cue) for t in range(start, end + 1)
                if (cue := tracker.observe(*signals, t, t, settings))]

    for signals, reason in ((eyes, "eyes_closed"), (head, "head_down")):
        tracker = ReminderTracker()
        assert feed(tracker, 0, 27, signals) == [(8, 1), (23, 2)]
        assert tracker.reason == reason and tracker.sent == 2
        assert feed(tracker, 28, 28, normal) == [] and tracker.sent == 0
        assert feed(tracker, 29, 203, signals) == [(203, 1)]

    tracker = ReminderTracker()
    assert feed(tracker, 0, 5, eyes) == []
    assert feed(tracker, 6, 13, head) == []
    assert feed(tracker, 14, 14, head) == [(14, 1)]
    assert feed(tracker, 15, 29, normal) == [] and tracker.sent == 0

    tracker = ReminderTracker()
    assert feed(tracker, 0, 10, eyes) == [(8, 1)]
    assert feed(tracker, 16, 30, eyes) == []
    tracker = ReminderTracker()
    assert feed(tracker, 0, 23, head) == [(8, 1), (23, 2)]
    tracker.expire(28, settings)
    assert tracker.sent == 0

    assert downward_pitch([[[0, 0, 0], [0, 0, -1], [0, 0, 1]]]) == 45
    assert downward_pitch([[[0, 0, 0], [0, 0, 1], [0, 0, 1]]]) == -45
    print("OK: two independent 8s triggers, 15s follow-up, 180s cooldown and cancellation")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=FEATURE_META["name"])
    parser.add_argument("--simulate", action="store_true", help="Mô phỏng không cần webcam")
    args = parser.parse_args()
    if args.simulate:
        simulate()
    else:
        module_path.insert(0, str(Path(__file__).resolve().parents[2]))
        try:
            from sdk.testing import run_standalone
        except ImportError as exc:
            parser.exit(1, f"sdk.testing hiện không tải được ({exc}). "
                           "Chạy --simulate hoặc thử webcam bằng python main.py.\n")
        run_standalone(setup, FEATURE_META["id"], str(Path(__file__).resolve().parent))
