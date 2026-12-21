import os
import time

FEATURE_META = {
    "id": "f01_ear_safety",
    "name": "Bảo vệ thính giác (Trần Windows Volume)",
    "description": "Khóa trần % âm lượng Windows. Nếu kéo vượt trần sẽ làm muddy âm thanh và tự hồi sau vài giây.",
    "author": "Thành viên 2",
    "hardware": [],
    "default_enabled": True,
}


def setup(ctx) -> None:
    state = {
        "muddy_until": 0.0,
        "last_scold": 0.0,
    }

    def check_volume_guard() -> None:
        now = time.time()
        max_vol_pct = float(ctx.get_setting("max_volume_pct", 30.0))
        muddy_sec = float(ctx.get_setting("muddy_duration_sec", 4.0))

        cur_vol = ctx.audio.get_volume_percent()

        # 1. Nếu kéo vượt trần Windows Volume -> Phạt ngay lập tức
        if cur_vol > (max_vol_pct + 0.5):
            ctx.audio.apply_muddy(safe_volume_pct=max_vol_pct)
            state["muddy_until"] = now + muddy_sec

            if now - state["last_scold"] >= 3.5:
                state["last_scold"] = now
                ctx.say(
                    text=f"Tôi đã đặt trần {max_vol_pct:.0f}% rồi mà cậu vẫn cố kéo lên à? Chịu khó nghe bí tiếng vài giây cho chừa!",
                    mood="angry",
                    voice_file="scold.ogg",
                    priority="HIGH",
                    duration_ms=3500,
                )
            return

        # 2. Hết thời gian phạt muddy -> Tự động khôi phục âm thanh trong trẻo
        if state["muddy_until"] > 0.0 and now >= state["muddy_until"]:
            state["muddy_until"] = 0.0
            ctx.audio.clear_muddy()
            ctx.say(
                text="Hết thời gian phạt rồi đấy. Lần sau đừng có tự ý vặn quá tay nữa nhé!",
                mood="idle",
                voice_file="reset_ok.ogg",
                priority="NORMAL",
                duration_ms=2800,
            )

    # Quét nhẹ mỗi 0.25s, không cần bật WASAPI nếu chỉ giám sát trần Windows Volume
    ctx.run_background(check_volume_guard, interval_sec=0.25)


if __name__ == "__main__":
    from sdk.testing import run_standalone
    run_standalone(setup, FEATURE_META["id"], os.path.dirname(__file__))