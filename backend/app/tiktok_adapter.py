"""Decoupled TikTok LIVE Integration Layer.

Honesty & Compliance Notice:
- Screen sharing from a phone to TikTok LIVE does NOT provide comment, gift, or viewer events
  to a web app.
- TikTok does NOT offer an open, unauthenticated public WebSocket API for LIVE comments/gifts
  suitable for arbitrary web apps. Unofficial scraping libraries rely on reverse-engineered
  signatures and may break or violate platform terms.
- Therefore, this layer provides:
  1. `disconnected`: honest default state when no external authorized source is configured.
  2. `webhook`: accepts normalized events pushed from an authorized external relay via
     owner-authenticated `POST /api/v1/events/ingest`.
  3. `simulation`: generates clearly labeled test events (`is_simulated=True`, `source='simulation'`)
     so the priority queue, comment classifier, and interrupt/resume loop can be verified safely
     without ever pretending they are real TikTok LIVE events.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any
from uuid import uuid4

from .interactions import EventKind, LiveEvent


class BaseLiveAdapter(ABC):
    mode: str = "disconnected"

    @abstractmethod
    def status(self) -> dict[str, Any]:
        raise NotImplementedError

    @abstractmethod
    def normalize(self, raw: dict[str, Any]) -> LiveEvent:
        raise NotImplementedError


class DisconnectedAdapter(BaseLiveAdapter):
    mode = "disconnected"

    def status(self) -> dict[str, Any]:
        return {
            "mode": "disconnected",
            "connected": False,
            "official_tiktok_direct": False,
            "message": "لا يوجد مصدر أحداث TikTok LIVE مربوط حالياً. استخدم وضع المحاكاة للاختبار أو اربط مصدر أحداث خارجي عبر Webhook.",
        }

    def normalize(self, raw: dict[str, Any]) -> LiveEvent:
        raise RuntimeError("TikTok adapter is disconnected")


class WebhookEventAdapter(BaseLiveAdapter):
    mode = "webhook"

    def __init__(self, username: str = ""):
        self.username = username

    def status(self) -> dict[str, Any]:
        return {
            "mode": "webhook",
            "connected": False,
            "username": self.username,
            "official_tiktok_direct": False,
            "message": "مسار استقبال أحداث Webhook غير منفذ بعد؛ لا يوجد اتصال.",
        }

    def normalize(self, raw: dict[str, Any]) -> LiveEvent:
        kind = str(raw.get("kind", "chat")).lower()
        allowed_kinds: set[str] = {"gift", "question", "join", "follow", "like", "share", "chat"}
        if kind not in allowed_kinds:
            kind = "chat"
        return LiveEvent(
            event_id=str(raw.get("event_id") or f"wh-{uuid4().hex[:12]}"),
            kind=kind,  # type: ignore[arg-type]
            user_name=str(raw.get("user_name") or "متابع")[:100],
            text=str(raw.get("text") or "")[:500],
            gift_name=str(raw.get("gift_name") or "")[:100],
            count=max(1, min(int(raw.get("count") or 1), 10000)),
            source="webhook",
            is_simulated=False,
        )


class SimulationAdapter(BaseLiveAdapter):
    mode = "simulation"

    def status(self) -> dict[str, Any]:
        return {
            "mode": "simulation",
            "connected": True,
            "official_tiktok_direct": False,
            "is_simulated": True,
            "message": "وضع المحاكاة مفعّل للاختبار فقط — جميع الأحداث المولّدة مُعلّمة بوضوح كمحاكاة وليست أحداث TikTok حقيقية.",
        }

    def normalize(self, raw: dict[str, Any]) -> LiveEvent:
        kind = str(raw.get("kind", "question")).lower()
        allowed_kinds: set[str] = {"gift", "question", "join", "follow", "like", "share", "chat"}
        if kind not in allowed_kinds:
            kind = "chat"
        return LiveEvent(
            event_id=str(raw.get("event_id") or f"sim-{uuid4().hex[:12]}"),
            kind=kind,  # type: ignore[arg-type]
            user_name=str(raw.get("user_name") or "مختبر")[:100],
            text=str(raw.get("text") or "")[:500],
            gift_name=str(raw.get("gift_name") or "")[:100],
            count=max(1, min(int(raw.get("count") or 1), 10000)),
            source="simulation",
            is_simulated=True,
        )


def build_adapter(mode: str, username: str = "") -> BaseLiveAdapter:
    m = (mode or "disconnected").strip().lower()
    if m == "webhook":
        return WebhookEventAdapter(username=username)
    if m == "simulation":
        return SimulationAdapter()
    return DisconnectedAdapter()
