"""Posture geometry and timers. All timestamps are monotonic seconds."""
from dataclasses import dataclass, fields
from math import atan2, degrees, hypot, isfinite
from statistics import median


@dataclass(frozen=True)
class Settings:
    sample_sec: float = 3
    calibration_sec: float = 10
    warn_sec: float = 10
    pan_delay_sec: float = 15
    recovery_sec: float = 10
    cooldown_sec: float = 180
    drop_fraction: float = 0.15
    tilt_deg: float = 7
    quiet_channel: float = 0.4
    min_confidence: float = 0.5
    frame_timeout_sec: float = 5
    poll_sec: float = 0.25

    @classmethod
    def read(cls, get):
        values = {}
        for field in fields(cls):
            value = float(get(field.name, field.default))
            if not isfinite(value) or value < 0:
                raise ValueError(field.name)
            values[field.name] = value
        s = cls(**values)
        if min(s.sample_sec, s.frame_timeout_sec, s.poll_sec) <= 0:
            raise ValueError("Sampling intervals must be positive")
        if max(s.drop_fraction, s.quiet_channel, s.min_confidence) > 1:
            raise ValueError("Fractions must be between 0 and 1")
        return s


def measure(poses, width, height, confidence):
    if not poses or len(poses[0]) < 13:
        return None
    nose, left, right = (poses[0][i] for i in (0, 11, 12))
    for p in (nose, left, right):
        if not (0 <= p.x <= 1 and 0 <= p.y <= 1):
            return None
        if any(v is None or not v >= confidence for v in (p.visibility, p.presence)):
            return None
    dx = abs(left.x - right.x) * width
    dy = (left.y - right.y) * height  # Positive means the user's LEFT shoulder is lower.
    span = hypot(dx, dy)
    if span < 1:
        return None
    return (((left.y + right.y) / 2 - nose.y) * height / span,
            degrees(atan2(dy, dx)))


def read_baseline(value):
    """Validate the two measurements stored in JSON."""
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        return None
    if any(type(number) not in (int, float) for number in value):
        return None
    try:
        ratio, angle = map(float, value)
    except OverflowError:
        return None
    if not isfinite(ratio) or ratio <= 0 or not -90 <= angle <= 90:
        return None
    return ratio, angle


class Tracker:
    def __init__(self, baseline=None):
        self.samples = []
        self.baseline = baseline
        self.previous_time = self.previous_bad = None
        self.calibration = self.bad = self.good = self.after_warning = 0.0
        self.warned = False
        self.pan = self.next_warning = 0.0

    def missing(self):
        self.previous_time = None
        self.pan = 0.0

    def update(self, pose, now, s):
        """Return a speech cue, if any. pan holds the desired signed balance."""
        if pose is None:
            self.missing()
            return
        delta = 0 if self.previous_time is None else now - self.previous_time
        self.previous_time = now
        ratio, angle = pose
        if self.baseline is None:
            if ratio <= 0:
                self.missing()
                return
            self.samples.append(pose)
            self.calibration += delta
            if self.calibration >= s.calibration_sec:
                self.baseline = tuple(median(axis) for axis in zip(*self.samples))
                self.samples.clear()
                return "calibrated"
            return

        ref_ratio, ref_angle = self.baseline
        tilted = abs(angle - ref_angle) > s.tilt_deg
        bad = tilted or ratio < ref_ratio * (1 - s.drop_fraction)
        elapsed = delta if self.previous_bad == bad else 0
        self.previous_bad = bad
        if bad:
            self.good = 0
            self.bad += elapsed
            if self.warned:
                self.after_warning += elapsed
                if self.after_warning >= s.pan_delay_sec:
                    direction = 1 if tilted and angle < 0 else -1
                    self.pan = direction * (1 - s.quiet_channel)
            elif self.bad >= s.warn_sec and now >= self.next_warning:
                self.warned = True
                return "warn"
        else:
            self.bad = self.after_warning = 0
            self.good += elapsed
            if self.warned and self.good >= s.recovery_sec:
                self.pan = 0.0
                self.warned = False
                self.next_warning = now + s.cooldown_sec
                return "recovered"
