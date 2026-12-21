"""Apply a gentle presence-band EQ after sustained listening."""

import atexit
import os
import threading
from pathlib import Path
from time import monotonic


FEATURE_META = {
    "id": "f02_auto_eq",
    "name": "Auto-EQ bù mỏi tai",
    "description": "Giảm nhẹ dải mid sau một khoảng nghe liên tục.",
    "author": "Auris",
    "hardware": ["audio"],
    "default_enabled": False,
}


def setup(ctx):
    lock = threading.Lock()
    state = {"elapsed": 0.0, "last_active": None, "applied": False}

    def values():
        return (
            float(ctx.get_setting("listen_minutes", 75.0)) * 60,
            float(ctx.get_setting("filter_freq_hz", 3000.0)),
            float(ctx.get_setting("filter_gain_db", -2.5)),
            float(ctx.get_setting("filter_q", 1.0)),
            float(ctx.get_setting("audio_threshold_db", -45.0)),
            float(ctx.get_setting("quiet_reset_sec", 300.0)),
        )

    def on_audio(rms_db, _bars):
        listen_seconds, frequency, gain, q, threshold, quiet_reset = values()
        now = monotonic()
        apply_now = clear_now = False
        with lock:
            if not ctx.is_enabled():
                clear_now = state["applied"]
                state.update(elapsed=0.0, last_active=None, applied=False)
            elif rms_db >= threshold:
                previous = state["last_active"]
                if previous is not None:
                    state["elapsed"] += min(now - previous, 0.25)
                state["last_active"] = now
                if state["elapsed"] >= listen_seconds and not state["applied"]:
                    state["applied"] = True
                    apply_now = True
            elif (state["last_active"] is not None
                  and now - state["last_active"] >= quiet_reset):
                clear_now = state["applied"]
                state.update(elapsed=0.0, last_active=None, applied=False)

        if apply_now:
            ctx.eq.apply_filter(frequency, gain, q)
            ctx.say(
                "T-Tớ chỉ thấy dải mid hơi chói nên tiện tay chỉnh thôi. Không phải lo cho tai cậu đâu!",
                mood="blush", voice_file="eq_blush.ogg", priority="NORMAL")
        elif clear_now:
            ctx.eq.clear()

    def test_feature(request):
        if request.get("id") != FEATURE_META["id"] or not ctx.is_enabled():
            return
        _, frequency, gain, q, _, _ = values()
        ctx.eq.apply_filter(frequency, gain, q)
        ctx.say("Đang thử bộ lọc EQ trong 8 giây nhé.", mood="blush",
            voice_file="eq_test.ogg" if
            (Path(ctx.media_dir) / "eq_test.ogg").is_file() else None,
            priority="NORMAL")
        timer = threading.Timer(8.0, ctx.eq.clear)
        timer.daemon = True
        timer.start()

    ctx.hardware.subscribe_audio(on_audio)
    ctx.bus.subscribe("FEATURE_TEST", test_feature)
    atexit.register(ctx.eq.clear)


if __name__ == "__main__":
    from sdk.testing import run_standalone
    run_standalone(setup, FEATURE_META["id"], os.path.dirname(__file__))