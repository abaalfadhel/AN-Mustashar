"""Priority and de-duplication primitives for live events.

This module deliberately accepts normalized events only. A TikTok connector must
be added and verified separately before real LIVE events can reach this engine.
"""
from collections import deque
from dataclasses import dataclass
from time import monotonic
from typing import Literal

EventKind = Literal["gift", "question", "join", "follow", "like", "share", "chat"]

PRIORITY = {
    "gift": 100,
    "question": 80,
    "chat": 55,
    "follow": 40,
    "join": 35,
    "share": 25,
    "like": 10,
}

@dataclass
class LiveEvent:
    event_id: str
    kind: EventKind
    user_name: str = "صديقنا"
    text: str = ""
    gift_name: str = ""
    count: int = 1
    created_at: float = 0.0

class InteractionQueue:
    def __init__(self, capacity: int = 300, dedupe_seconds: int = 45):
        self._items = deque(maxlen=capacity)
        self._seen: dict[str, float] = {}
        self._dedupe_seconds = dedupe_seconds

    def push(self, event: LiveEvent) -> bool:
        now = monotonic()
        self._seen = {key: stamp for key, stamp in self._seen.items()
                      if now - stamp < self._dedupe_seconds}
        if event.event_id in self._seen:
            return False
        self._seen[event.event_id] = now
        event.created_at = now
        self._items.append(event)
        return True

    def pop_next(self) -> LiveEvent | None:
        if not self._items:
            return None
        best_index = max(range(len(self._items)),
                         key=lambda i: PRIORITY.get(self._items[i].kind, 0))
        self._items.rotate(-best_index)
        event = self._items.popleft()
        self._items.rotate(best_index)
        return event

    def __len__(self) -> int:
        return len(self._items)
