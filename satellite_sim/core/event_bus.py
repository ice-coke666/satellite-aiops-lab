"""Async publish-subscribe event bus for inter-module communication."""
from __future__ import annotations

import asyncio
from collections import defaultdict
from typing import Any, Callable, Awaitable


class EventBus:
    """Lightweight async pub/sub. All inter-module events go through here."""

    TOPICS = (
        "telemetry.updated",   # SatelliteState
        "fault.injected",      # FaultEvent
        "fault.resolved",      # FaultEvent
        "command.received",    # Command
        "command.executed",    # (Command, result_str)
        "mode.changed",        # (old_mode, new_mode)
        "sim.tick",            # datetime
        "health.alert",        # HealthAlert
    )

    def __init__(self) -> None:
        self._subscribers: dict[str, list[Callable]] = defaultdict(list)
        self._queue: asyncio.Queue = asyncio.Queue(maxsize=10000)

    def subscribe(self, topic: str, handler: Callable[[Any], Awaitable | None]) -> None:
        self._subscribers[topic].append(handler)

    def unsubscribe(self, topic: str, handler: Callable) -> None:
        try:
            self._subscribers[topic].remove(handler)
        except ValueError:
            pass

    def publish(self, topic: str, payload: Any) -> None:
        """Non-blocking publish; events are dispatched on next dispatch_all()."""
        try:
            self._queue.put_nowait((topic, payload))
        except asyncio.QueueFull:
            pass  # Drop if queue is full to avoid blocking

    async def dispatch_all(self) -> None:
        """Drain the queue and call all subscribers. Call once per sim tick."""
        while not self._queue.empty():
            try:
                topic, payload = self._queue.get_nowait()
            except asyncio.QueueEmpty:
                break
            for handler in list(self._subscribers.get(topic, [])):
                try:
                    result = handler(payload)
                    if asyncio.iscoroutine(result):
                        await result
                except Exception as e:
                    print(f"[EventBus] Handler error on topic '{topic}': {e}")


# Global singleton
_bus: EventBus | None = None


def get_event_bus() -> EventBus:
    global _bus
    if _bus is None:
        _bus = EventBus()
    return _bus
