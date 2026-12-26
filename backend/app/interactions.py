"""Priority queue, deduplication, cooldowns, and like-batching for live audience events."""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from time import monotonic
from typing import Literal

EventKind = Literal["gift", "question", "join", "follow", "like", "share", "chat"]

DEFAULT_PRIORITIES = {
    "gift_major": 100,
    "important_question": 90,
    "question": 75,
    "gift_small": 65,
    "chat": 45,
    "follow": 35,
    "join": 25,
    "share": 20,
    "like_batch": 15,
}


@dataclass
class LiveEvent:
    event_id: str
    kind: EventKind
    user_name: str = "صديقنا"
    text: str = ""
    gift_name: str = ""
    count: int = 1
    source: str = "manual"
    is_simulated: bool = False
    classification: str = ""
    priority: int = 0
    created_at: float = field(default_factory=monotonic)


def compute_priority(
    event: LiveEvent,
    priorities: dict[str, int] | None = None,
    gift_min_count_major: int = 5,
) -> int:
    p = {**DEFAULT_PRIORITIES, **(priorities or {})}
    if event.kind == "gift":
        return int(p["gift_major"] if event.count >= gift_min_count_major else p["gift_small"])
    if event.kind in ("question", "chat"):
        if event.classification == "important_question":
            return int(p["important_question"])
        if event.classification == "question":
            return int(p["question"])
        if event.classification == "greeting":
            return int(p["join"])
        if event.classification in ("spam", "blocked", "joke"):
            return 0
        return int(p["chat"])
    if event.kind == "follow":
        return int(p["follow"])
    if event.kind == "join":
        return int(p["join"])
    if event.kind == "share":
        return int(p["share"])
    if event.kind == "like":
        return int(p["like_batch"])
    return 0


class LikeBatcher:
    """Aggregates likes so the presenter thanks the audience periodically instead of per-like."""

    def __init__(self, threshold: int = 25, interval_seconds: float = 60.0):
        self.threshold = threshold
        self.interval_seconds = interval_seconds
        self._pending_count = 0
        self._last_flush = monotonic()

    def add(self, count: int = 1) -> None:
        self._pending_count += max(1, int(count))

    @property
    def pending_count(self) -> int:
        return self._pending_count

    def flush_if_ready(self, force: bool = False) -> LiveEvent | None:
        now = monotonic()
        if self._pending_count <= 0:
            return None
        elapsed = now - self._last_flush
        if force or self._pending_count >= self.threshold or elapsed >= self.interval_seconds:
            total = self._pending_count
            self._pending_count = 0
            self._last_flush = now
            return LiveEvent(
                event_id=f"like-batch-{int(now * 1000)}-{total}",
                kind="like",
                user_name="الجمهور",
                text=f"تجميع {total} إعجاب",
                count=total,
                classification="like_batch",
                priority=DEFAULT_PRIORITIES["like_batch"],
            )
        return None


class InteractionQueue:
    """Bounded priority queue with TTL deduplication and like batching."""

    def __init__(self, capacity: int = 300, dedupe_seconds: int = 60):
        self._items: deque[LiveEvent] = deque(maxlen=capacity)
        self._seen: dict[str, float] = {}
        self._dedupe_seconds = dedupe_seconds
        self.like_batcher = LikeBatcher()

    def push(
        self,
        event: LiveEvent,
        *,
        priorities: dict[str, int] | None = None,
        gift_min_count_major: int = 5,
    ) -> bool:
        now = monotonic()
        # Prune expired dedupe keys
        self._seen = {k: ts for k, ts in self._seen.items() if now - ts < self._dedupe_seconds}
        if event.event_id in self._seen:
            return False
        self._seen[event.event_id] = now

        # Aggregate likes instead of enqueueing each individual like
        if event.kind == "like":
            self.like_batcher.add(event.count)
            batched = self.like_batcher.flush_if_ready()
            if batched:
                batched.source = event.source
                batched.is_simulated = event.is_simulated
                batched.priority = compute_priority(batched, priorities, gift_min_count_major)
                self._items.append(batched)
            return True

        event.priority = compute_priority(event, priorities, gift_min_count_major)
        event.created_at = now
        if event.priority <= 0:
            return False
        self._items.append(event)
        return True

    def pop_next(self) -> LiveEvent | None:
        batched = self.like_batcher.flush_if_ready()
        if batched and batched.priority > 0:
            self._items.append(batched)
        if not self._items:
            return None
        # Highest priority first, FIFO tie-breaker (oldest created_at wins)
        best_index = max(
            range(len(self._items)),
            key=lambda i: (self._items[i].priority, -self._items[i].created_at),
        )
        self._items.rotate(-best_index)
        event = self._items.popleft()
        self._items.rotate(best_index)
        return event

    def peek_pending(self, limit: int = 20) -> list[LiveEvent]:
        ordered = sorted(self._items, key=lambda e: (-e.priority, e.created_at))
        return ordered[:limit]

    def clear(self) -> None:
        self._items.clear()

    def __len__(self) -> int:
        return len(self._items)
