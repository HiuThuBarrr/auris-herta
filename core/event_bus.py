import logging
from collections import defaultdict
from typing import Callable, Any

class EventBus:
    """Trạm Pub/Sub bọc chống crash cho toàn bộ hệ thống."""

    def __init__(self):
        self._subscribers: dict[str, list[Callable[[dict], None]]] = defaultdict(list)

    def subscribe(self, event_name: str, callback: Callable[[dict], None]) -> None:
        self._subscribers[event_name].append(callback)

    def publish(self, event_name: str, data: dict | None = None) -> None:
        payload = data or {}
        for cb in list(self._subscribers.get(event_name, [])):
            try:
                cb(payload)
            except Exception as e:
                logging.error(f"[EventBus] Lỗi tại sự kiện '{event_name}' ({cb.__name__}): {e}")