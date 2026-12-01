"""
Plugin mẫu p00_demo: Minh họa cách lắng nghe sự kiện và kích hoạt phản ứng Tsundere của Herta.
Các thành viên hãy copy cấu trúc file này để tạo p01, p02...
"""
import logging

def register(bus) -> None:
    def on_test_trigger(data: dict) -> None:
        logging.info("[Plugin p00_demo] Nhận tín hiệu chọc Herta!")
        bus.publish("HERTA_REACT", {
            "sprite": "angry",
            "text": "Hứ! Bấm cái gì mà bấm? Lo làm việc và giữ thẳng cái lưng lên đi!",
            "duration_ms": 4000
        })
        bus.publish("PLAY_VOICE", {"file": "test.ogg"})

    bus.subscribe("TEST_TRIGGER", on_test_trigger)