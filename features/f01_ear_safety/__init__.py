import os
import time

FEATURE_META = {
    "id": "f01_ear_safety",
    "name": "Bảo vệ thính giác (Lì là phạt)",
    "description": "Kiểm soát trần Windows Volume và độ lớn thực tế (dB) qua pycaw.",
    "author": "Thành viên 2",
    "hardware": ["wasapi"],
    "default_enabled": True,
}


def setup(ctx) -> None:
    state = {"loud_since": None, "punished": False, "last_log": 0.0}

    def on_audio(rms_db: float, _bars) -> None:
        now = time.time()
        max_vol_pct = float(ctx.get_setting("max_volume_pct", 30.0))
        limit_eff_db = float(ctx.get_setting("limit_effective_db", -24.0))

        vol_pct, phys_db = ctx.audio.get_volume_info()
        effective_db = rms_db + phys_db
        is_playing = rms_db > -55.0

        if now - state["last_log"] >= 1.0:
            state["last_log"] = now
            print(
                f"[f01] WinVol: {vol_pct:.0f}% ({phys_db:.1f}dB) "
                f"| WASAPI: {rms_db:.1f} dBFS | Thực tế: {effective_db:.1f} dB (Ngưỡng: {limit_eff_db:.0f} dB)"
            )

        if not ctx.is_enabled():
            if state["punished"]:
                ctx.audio.reset()
                state["punished"] = False
            return

        over_win_vol = is_playing and (vol_pct > max_vol_pct)
        over_eff_db = is_playing and (effective_db > limit_eff_db)

        if over_win_vol or over_eff_db:
            if over_win_vol:
                ctx.audio.clamp_volume(max_vol_pct)
            if over_eff_db:
                ctx.audio.step_down_session_volume(step=0.12, min_scalar=0.25)

            if state["loud_since"] is None:
                state["loud_since"] = now
            elif (now - state["loud_since"] >= 2.0) and not state["punished"]:
                state["punished"] = True
                ctx.audio.set_balance(-0.55)
                ctx.say(
                    text="Âm lượng thực tế vượt ngưỡng an toàn rồi đấy! Tôi ghìm nhỏ lại và bẻ lệch kênh cho cậu chừa!",
                    mood="angry",
                    voice_file="scold.ogg",
                    priority="HIGH",
                    duration_ms=4500,
                )
        else:
            state["loud_since"] = None
            if state["punished"] and (vol_pct <= max_vol_pct) and (effective_db <= limit_eff_db - 2.0):
                state["punished"] = False
                ctx.audio.reset()
                ctx.say(
                    text="Hạ xuống mức an toàn rồi thì tôi trả cân bằng âm thanh lại cho cậu.",
                    mood="blush",
                    priority="NORMAL",
                    duration_ms=3000,
                )

    ctx.hardware.subscribe_audio(on_audio)


if __name__ == "__main__":
    from sdk.testing import run_standalone
    run_standalone(setup, FEATURE_META["id"], os.path.dirname(__file__))