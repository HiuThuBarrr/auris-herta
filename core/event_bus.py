import logging
from collections import defaultdict
from typing import Callable, Any

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S"
)

class EventBus:
    """Trạm trung chuyển sự kiện Pub/Sub trung tâm giữa Core và Plugins."""

    def __init__(self):
        self._subscribers: dict[str, list[Callable[[Any], None]]] = defaultdict(list)

    def subscribe(self, event_name: str, callback: Callable[[Any], None]) -> None:
        """Đăng ký lắng nghe một sự kiện."""
        self._subscribers[event_name].append(callback)
        logging.info(f"[EventBus] Đã đăng ký '{callback.__name__}' vào sự kiện '{event_name}'")

    def publish(self, event_name: str, data: dict | None = None) -> None:
        """Phát một sự kiện tới tất cả các module đang lắng nghe."""
        payload = data or {}
        for callback in self._subscribers.get(event_name, []):
            try:
                callback(payload)
            except Exception as e:
                logging.error(f"[EventBus] Lỗi khi xử lý '{event_name}' tại {callback.__name__}: {e}")