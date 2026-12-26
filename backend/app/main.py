"""AN-Mustashar AI v4 — Dual-Screen Virtual Streaming Studio API.

Pure, ultra-fast dual-screen architecture:
- شاشة التحكم (control.html — Android Tablet): Owner-authenticated full studio control.
- شاشة التسجيل (display.html — iPhone): Pure display & audio only, controlled remotely
  from شاشة التحكم over a single unified WebSocket session stored in SQLite WAL.
"""
from __future__ import annotations

import asyncio
import base64
import logging
import os
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from hmac import compare_digest
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from . import __version__
from .brain import BrainError, generate_reply
from .config import redact_secrets, register_runtime_secret, settings
from .db import ALLOWED_PROVIDER_KEYS, Database, mask_secret
from .policies import moderate_input
from .security import valid_deepseek_url, valid_ratio
from .speech import SpeechController
from .tiktok_adapter import build_adapter
from .voice import VoiceError, synthesize

logger = logging.getLogger("an_mustashar")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

db = Database(settings.effective_db_path)
request_windows: dict[str, deque[float]] = defaultdict(deque)
connections: dict[str, set[WebSocket]] = defaultdict(set)
display_sockets: dict[str, dict[WebSocket, str]] = defaultdict(dict)  # ws -> device_id
controller_sockets: dict[str, set[WebSocket]] = defaultdict(set)
autopilot_tasks: dict[str, asyncio.Task[Any]] = {}
playback_events: dict[str, asyncio.Event] = defaultdict(asyncio.Event)
recent_context: dict[str, deque[str]] = defaultdict(lambda: deque(maxlen=6))
speech: dict[str, SpeechController] = defaultdict(SpeechController)
speech_locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

VALID_ANIMATIONS = {
    "idle", "greeting", "talking", "listening", "thinking", "explaining",
    "pointing", "presenting", "celebrating", "thanking", "surprised",
    "laughing", "serious", "goodbye", "error", "welcome_viewer", "gift_reaction",
}
VALID_LIGHTING = {"studio_blue", "royal_gold", "violet_pulse", "warm_broadcast", "minimal_dark"}
VALID_RATIOS = {"16:9", "9:16", "19:6", "custom"}
VALID_ZOOMS = {"close", "normal", "wide"}


def _get_effective_provider(key: str, env_default: str = "") -> tuple[str, str]:
    override = db.get_provider_value(key)
    if override:
        return override, "dashboard"
    if env_default:
        return env_default, "env"
    return "", "missing"


def _effective_deepseek() -> tuple[str, str, str]:
    key, _ = _get_effective_provider("deepseek_api_key", settings.deepseek_api_key)
    base, src = _get_effective_provider("deepseek_base_url", settings.deepseek_base_url)
    if src == "dashboard" and not valid_deepseek_url(base):
        base = settings.deepseek_base_url
    model, _ = _get_effective_provider("deepseek_model", settings.deepseek_model)
    return key, base, model


def _effective_elevenlabs() -> tuple[str, str, str]:
    key, _ = _get_effective_provider("elevenlabs_api_key", settings.elevenlabs_api_key)
    voice_id, _ = _get_effective_provider("elevenlabs_voice_id", settings.elevenlabs_voice_id)
    model_id, _ = _get_effective_provider("elevenlabs_model_id", settings.elevenlabs_model_id)
    return key, voice_id or "dtZya8QgrkOnEbmiQOmI", model_id or "eleven_multilingual_v2"


def _providers_masked_view() -> dict[str, dict[str, Any]]:
    mapping = {
        "gemini_api_key": (settings.gemini_api_key, True),
        "gemini_model": (settings.gemini_model, False),
        "deepseek_api_key": (settings.deepseek_api_key, True),
        "deepseek_base_url": (settings.deepseek_base_url, False),
        "deepseek_model": (settings.deepseek_model, False),
        "elevenlabs_api_key": (settings.elevenlabs_api_key, True),
        "elevenlabs_voice_id": (settings.elevenlabs_voice_id, False),
        "elevenlabs_model_id": (settings.elevenlabs_model_id, False),
        "public_api_base_url": (settings.public_api_base_url, False),
        "public_display_url": (settings.public_display_url, False),
    }
    out: dict[str, dict[str, Any]] = {}
    for k, (env_val, is_secret) in mapping.items():
        val, src = _get_effective_provider(k, env_val)
        out[k] = {
            "configured": bool(val),
            "source": src,
            "masked": ("••••" if val else "") if is_secret else val,
        }
    return out


def _sync_runtime_secrets() -> None:
    for k, v in db.list_provider_overrides().items():
        if "key" in k or "token" in k or "secret" in k:
            register_runtime_secret(v)


def _display_connected(session_id: str) -> bool:
    return bool(display_sockets.get(session_id))


def _controller_count(session_id: str) -> int:
    return len(controller_sockets.get(session_id, set()))


def _cleanup_ws(session_id: str, ws: WebSocket) -> None:
    connections[session_id].discard(ws)
    controller_sockets[session_id].discard(ws)
    dev_id = display_sockets[session_id].pop(ws, None)
    if dev_id:
        db.set_device_connected(dev_id, False)


async def broadcast(session_id: str, payload: dict[str, Any]) -> None:
    dead: list[WebSocket] = []
    for ws in list(connections.get(session_id, set())):
        try:
            await ws.send_json(payload)
        except Exception:
            dead.append(ws)
    for ws in dead:
        _cleanup_ws(session_id, ws)


def _status_snapshot(session_id: str | None = None) -> dict[str, Any]:
    session = db.get_session(session_id) if session_id else db.get_active_session()
    sid = session["id"] if session else None
    ds_key, _, _ = _effective_deepseek()
    gemini_key = settings.gemini_api_key
    el_key, el_voice, el_model = _effective_elevenlabs()
    st = db.get_settings()
    return {
        "session": session,
        "display_connected": _display_connected(sid) if sid else False,
        "display_count": len(display_sockets.get(sid, {})) if sid else 0,
        "controller_count": _controller_count(sid) if sid else 0,
        "version": __version__,
        "providers": {
            "deepseek": bool(ds_key),
            "gemini": bool(gemini_key),
            "elevenlabs": bool(el_key),
        },
        "voice": {
            "voice_id": el_voice,
            "model_id": el_model,
            "speed": st.get("voice_speed", 1.0),
            "volume": st.get("voice_volume", 1.0),
            "muted": bool(st.get("muted", False)),
        },
        "settings": st,
        "tiktok": build_adapter(settings.tiktok_mode).status(),
    }


async def speak_on_session(
    session_id: str,
    text: str,
    *,
    mode: str = "ask",  # ask | direct | segment
    animation: str = "talking",
    wait_for_playback: bool = False,
    source: str = "control",
) -> str:
    clean = (text or "").strip()
    if not clean:
        raise ValueError("النص فارغ.")
    banned = [b["phrase"] for b in db.list_banned_words()]
    allowed, reason = moderate_input(clean, extra_banned_words=banned)
    if not allowed:
        db.log_event("policy_block", source, f"تم رفض نص وفق السياسة ({reason}).", session_id=session_id)
        await broadcast(session_id, {"type": "notice", "message": "تم رفض الطلب وفق السياسة التحريرية."})
        return "⚠️ تم رفض الطلب وفق السياسة التحريرية."

    async with speech_locks[session_id]:
        await broadcast(session_id, {"type": "state", "state": "thinking", "animation": "thinking"})
        if mode == "direct":
            reply = clean
        else:
            ds_key, ds_base, ds_model = _effective_deepseek()
            ctx = "\n".join(recent_context[session_id])
            if mode == "segment":
                ctx = (ctx + "\nقدّم فقرة بث عربية تعليمية شيقة مدتها نحو دقيقة، ولا تخترع أسعاراً أو أخباراً مباشرة.").strip()
            else:
                ctx = (ctx + "\nأجب عن سؤال مالك البث بإجابة عربية واضحة ومختصرة ومهنية دون وعود أرباح.").strip()
            brain_mode = "segment" if mode == "segment" else "reply"
            old_ds = (settings.deepseek_api_key, settings.deepseek_base_url, settings.deepseek_model)
            settings.deepseek_api_key, settings.deepseek_base_url, settings.deepseek_model = ds_key, ds_base, ds_model
            try:
                reply = await generate_reply(clean, context=ctx, mode=brain_mode)
            finally:
                settings.deepseek_api_key, settings.deepseek_base_url, settings.deepseek_model = old_ds

        el_key, el_voice, el_model = _effective_elevenlabs()
        old_el = (settings.elevenlabs_api_key, settings.elevenlabs_voice_id, settings.elevenlabs_model_id)
        settings.elevenlabs_api_key, settings.elevenlabs_voice_id, settings.elevenlabs_model_id = el_key, el_voice, el_model
        try:
            audio = await synthesize(reply)
        finally:
            settings.elevenlabs_api_key, settings.elevenlabs_voice_id, settings.elevenlabs_model_id = old_el

        recent_context[session_id].append(reply[:240])
        st = db.get_settings()
        if wait_for_playback:
            playback_events[session_id].clear()
        payload = (
            {
                "type": "speech",
                "text": reply,
                "mode": mode,
                "source": source,
                "animation": animation if animation in VALID_ANIMATIONS else "talking",
                "speed": st.get("voice_speed", 1.0),
                "volume": 0.0 if st.get("muted") else st.get("voice_volume", 1.0),
                "audio_mime": "audio/mpeg",
                "audio_base64": base64.b64encode(audio).decode("ascii"),
                "created_at": int(time.time()),
            }
        )
        if source == "autopilot":
            speech[session_id].current = payload
        await broadcast(session_id, payload)
        db.log_event("speech", source, reply[:220], session_id=session_id, meta={"mode": mode})
        if wait_for_playback and _display_connected(session_id):
            try:
                await asyncio.wait_for(playback_events[session_id].wait(), timeout=150)
            except asyncio.TimeoutError:
                await broadcast(session_id, {"type": "notice", "message": "انتهت مهلة انتظار انتهاء الصوت على شاشة التسجيل."})
        if wait_for_playback:
            speech[session_id].current = None
        return reply


async def interrupt_session(session_id: str, reason: str = "interrupt") -> None:
    db.update_session(session_id, autopilot=False, current_animation="listening")
    task = autopilot_tasks.pop(session_id, None)
    if task and not task.done():
        task.cancel()
    speech[session_id].interrupt()
    await broadcast(session_id, {"type": "control", "action": reason})
    await broadcast(session_id, {"type": "state", "state": "listening", "animation": "listening"})


async def autopilot_loop(session_id: str) -> None:
    saved = speech[session_id].take_interrupted()
    if saved:
        speech[session_id].current = saved
        playback_events[session_id].clear()
        await broadcast(session_id, saved)
        if _display_connected(session_id):
            try:
                await asyncio.wait_for(playback_events[session_id].wait(), timeout=150)
            except asyncio.TimeoutError:
                pass
        speech[session_id].current = None
    while True:
        sess = db.get_session(session_id)
        if not sess or sess["status"] != "active" or not sess["autopilot"]:
            break
        topics = db.list_topics(enabled_only=True)
        if not topics:
            break
        idx = sess["last_topic_index"] % len(topics)
        topic = topics[idx]
        db.update_session(session_id, current_topic=topic["title"], last_topic_index=idx + 1, current_animation="presenting")
        await broadcast(session_id, {"type": "topic", "topic": topic["title"]})
        try:
            await speak_on_session(
                session_id,
                topic["prompt"] or topic["title"],
                mode="segment",
                animation="explaining",
                wait_for_playback=True,
                source="autopilot",
            )
        except asyncio.CancelledError:
            raise
        except (BrainError, VoiceError) as exc:
            err = redact_secrets(exc)
            db.update_session(session_id, autopilot=False, current_animation="error")
            db.log_event("error", "autopilot", err, session_id=session_id)
            await broadcast(session_id, {"type": "error", "message": err})
            await broadcast(session_id, {"type": "state", "state": "error", "animation": "error"})
            break
        st = db.get_settings()
        await asyncio.sleep(max(1, int(st.get("autopilot_interval_sec", 3))))


async def start_autopilot(session_id: str) -> None:
    sess = db.get_session(session_id)
    if not sess or sess["status"] != "active":
        raise RuntimeError("لا توجد جلسة نشطة.")
    db.update_session(session_id, autopilot=True)
    old = autopilot_tasks.get(session_id)
    if old and not old.done():
        return
    autopilot_tasks[session_id] = asyncio.create_task(autopilot_loop(session_id))
    await broadcast(session_id, {"type": "state", "state": "autopilot", "animation": "presenting"})


async def apply_studio_setting(session_id: str, patch: dict[str, Any]) -> dict[str, Any]:
    updated = db.update_settings(patch)
    if "current_animation" in patch:
        db.update_session(session_id, current_animation=patch["current_animation"])
    await broadcast(session_id, {"type": "settings", "settings": updated})
    return updated


async def next_topic_on_session(session_id: str) -> str:
    sess = db.get_session(session_id)
    if not sess:
        raise RuntimeError("لا توجد جلسة نشطة.")
    topics = db.list_topics(enabled_only=True)
    if not topics:
        return "لا توجد مواضيع مفعلة حالياً."
    idx = sess["last_topic_index"] % len(topics)
    topic = topics[idx]
    db.update_session(session_id, current_topic=topic["title"], last_topic_index=idx + 1)
    await broadcast(session_id, {"type": "topic", "topic": topic["title"]})
    return await speak_on_session(session_id, topic["prompt"] or topic["title"], mode="segment", animation="presenting", source="control")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if len(os.getenv("ENCRYPTION_KEY", "")) >= 32:
        db.encrypt_legacy()
    _sync_runtime_secrets()
    yield
    for t in list(autopilot_tasks.values()):
        t.cancel()


app = FastAPI(title=settings.app_name, version=__version__, lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)


@app.middleware("http")
async def security_and_rate_limit(request: Request, call_next):
    if request.url.path != "/health":
        ip = request.client.host if request.client else "unknown"
        now = time.monotonic()
        win = request_windows[ip]
        while win and now - win[0] > 60:
            win.popleft()
        if len(win) >= settings.rate_limit_per_minute:
            return Response(content='{"detail":"Rate limit exceeded"}', status_code=429, media_type="application/json")
        win.append(now)
    resp = await call_next(request)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["X-Frame-Options"] = "DENY"
    return resp


def require_owner(authorization: str | None = Header(default=None)) -> None:
    configured = settings.owner_access_token
    if not configured:
        raise HTTPException(status_code=503, detail="OWNER_ACCESS_TOKEN غير مضبوط على الخادم.")
    supplied = authorization.removeprefix("Bearer ").strip() if authorization else ""
    if not supplied or not compare_digest(supplied, configured):
        raise HTTPException(status_code=401, detail="مصادقة المالك مطلوبة.")


class CreateSessionReq(BaseModel):
    language: str = "ar"
    topics: list[str] | None = None


class PairRedeemReq(BaseModel):
    session_id: str = Field(min_length=4, max_length=64)
    pair_code: str = Field(min_length=4, max_length=32)


class SpeakReq(BaseModel):
    text: str = Field(min_length=1, max_length=2500)
    mode: str = Field(default="ask", pattern="^(ask|direct|segment)$")
    animation: str = "talking"


class SettingsPatchReq(BaseModel):
    dialect: str | None = None
    tv_symbol: str | None = None
    ticker_text: str | None = None
    ticker_visible: bool | None = None
    aspect_ratio: str | None = None
    custom_ratio_w: int | None = None
    custom_ratio_h: int | None = None
    safe_area: bool | None = None
    camera_zoom: str | None = None
    lighting_preset: str | None = None
    voice_speed: float | None = Field(default=None, ge=0.7, le=1.3)
    voice_volume: float | None = Field(default=None, ge=0.0, le=1.0)
    muted: bool | None = None
    low_perf: bool | None = None
    current_animation: str | None = None


class TopicReq(BaseModel):
    title: str = Field(min_length=2, max_length=120)
    prompt: str = Field(default="", max_length=600)


class ProviderPatchReq(BaseModel):
    deepseek_api_key: str | None = None
    deepseek_base_url: str | None = None
    deepseek_model: str | None = None
    elevenlabs_api_key: str | None = None
    elevenlabs_voice_id: str | None = None
    elevenlabs_model_id: str | None = None
    public_api_base_url: str | None = None
    public_display_url: str | None = None


def _checked_patch(payload: SettingsPatchReq) -> dict[str, Any]:
    patch = payload.model_dump(exclude_none=True)
    if "lighting_preset" in patch and patch["lighting_preset"] not in VALID_LIGHTING:
        raise HTTPException(status_code=400, detail="نمط إضاءة غير صالح.")
    if "current_animation" in patch and patch["current_animation"] not in VALID_ANIMATIONS:
        raise HTTPException(status_code=400, detail="حركة غير صالحة.")
    if "aspect_ratio" in patch and patch["aspect_ratio"] not in VALID_RATIOS:
        raise HTTPException(status_code=400, detail="نسبة عرض غير صالحة.")
    if "camera_zoom" in patch and patch["camera_zoom"] not in VALID_ZOOMS:
        raise HTTPException(status_code=400, detail="وضع كاميرا غير صالح.")
    st = {**db.get_settings(), **patch}
    if not valid_ratio(st["custom_ratio_w"], st["custom_ratio_h"]):
        raise HTTPException(status_code=400, detail="أبعاد مخصصة غير صالحة.")
    if len(patch.get("ticker_text", "")) > 300 or len(patch.get("tv_symbol", "")) > 40:
        raise HTTPException(status_code=400, detail="النص طويل جداً.")
    return patch


async def _say_job(sid: str, text: str, mode: str, anim: str, resume: bool) -> None:
    try:
        await speak_on_session(sid, text, mode=mode, animation=anim, source="control", wait_for_playback=resume)
    except (BrainError, VoiceError) as exc:
        await broadcast(sid, {"type": "error", "message": redact_secrets(exc)})
    if resume:
        speech[sid].resume_after = False
        await start_autopilot(sid)


async def _next_job(sid: str) -> None:
    try:
        await next_topic_on_session(sid)
    except (BrainError, VoiceError) as exc:
        await broadcast(sid, {"type": "error", "message": redact_secrets(exc)})


@app.get(settings.api_prefix + "/backup", dependencies=[Depends(require_owner)])
async def export_backup():
    return db.export_backup()


@app.post(settings.api_prefix + "/backup", dependencies=[Depends(require_owner)])
async def import_backup(data: dict[str, Any]):
    try:
        db.import_backup(data)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"status": "restored"}


@app.get("/health")
async def health():
    ds_key, _, _ = _effective_deepseek()
    gemini_key = settings.gemini_api_key
    el_key, _, _ = _effective_elevenlabs()
    return {
        "status": "ok",
        "service": "AN-Mustashar AI Studio API",
        "version": __version__,
        "mode": "dual_screen_direct",
        "auth_configured": bool(settings.owner_access_token),
        "providers_configured": {
            "deepseek": bool(ds_key),
            "gemini": bool(gemini_key),
            "elevenlabs": bool(el_key),
        },
        "active_session": bool(db.get_active_session()),
    }


@app.get(settings.api_prefix + "/setup/status", dependencies=[Depends(require_owner)])
async def setup_status():
    ds_key, _, ds_model = _effective_deepseek()
    el_key, el_voice, el_model = _effective_elevenlabs()
    active = db.get_active_session()
    disp = _display_connected(active["id"]) if active else False
    return {
        "checks": {
            "backend": {"ok": True, "detail": f"FastAPI v{__version__} يعمل"},
            "database": {"ok": True, "detail": f"SQLite WAL ({settings.effective_db_path})"},
            "gemini": {"ok": bool(settings.gemini_api_key), "detail": f"النموذج: {settings.gemini_model}" if settings.gemini_api_key else "أضف GEMINI_API_KEY"},
            "deepseek": {"ok": bool(ds_key), "detail": f"النموذج: {ds_model}" if ds_key else "اختياري — يُستخدم عند عدم ضبط Gemini"},
            "elevenlabs": {"ok": bool(el_key), "detail": f"الصوت: {el_voice} ({el_model})" if el_key else "أضف ELEVENLABS_API_KEY"},
            "websocket": {"ok": True, "detail": "المسار /ws/sessions/{id} جاهز"},
            "recording_screen": {"ok": disp, "detail": "شاشة التسجيل متصلة الآن" if disp else "أنشئ رمز ربط وافتحه على الآيفون"},
        },
        "providers": _providers_masked_view(),
    }


@app.get(settings.api_prefix + "/providers", dependencies=[Depends(require_owner)])
async def get_providers():
    return {"providers": _providers_masked_view()}


@app.post(settings.api_prefix + "/providers", dependencies=[Depends(require_owner)])
async def save_providers(payload: ProviderPatchReq):
    data = payload.model_dump(exclude_none=True)
    if data.get("deepseek_base_url") and not valid_deepseek_url(data["deepseek_base_url"]):
        raise HTTPException(status_code=400, detail="عنوان DeepSeek غير مسموح.")
    if len(os.getenv("ENCRYPTION_KEY", "")) < 32:
        raise HTTPException(status_code=503, detail="اضبط ENCRYPTION_KEY قبل حفظ المفاتيح.")
    for k, v in data.items():
        if k in ALLOWED_PROVIDER_KEYS:
            db.set_provider_value(k, str(v))
    return {"status": "saved", "providers": _providers_masked_view()}


@app.delete(settings.api_prefix + "/providers/{key}", dependencies=[Depends(require_owner)])
async def delete_provider(key: str):
    if key not in ALLOWED_PROVIDER_KEYS:
        raise HTTPException(status_code=400, detail="مفتاح غير مدعوم.")
    db.delete_provider_value(key)
    return {"status": "deleted", "providers": _providers_masked_view()}


@app.get(settings.api_prefix + "/status", dependencies=[Depends(require_owner)])
async def studio_status():
    return _status_snapshot()


@app.post(settings.api_prefix + "/sessions", dependencies=[Depends(require_owner)])
async def create_or_reset_session(payload: CreateSessionReq):
    sess = db.create_session(source="control", language=payload.language)
    if payload.topics:
        for t in payload.topics[:20]:
            if t.strip():
                db.add_topic(t.strip())
    db.log_event("session", "control", "تم إنشاء جلسة استوديو جديدة.", session_id=sess["id"])
    return sess


@app.get(settings.api_prefix + "/sessions/active", dependencies=[Depends(require_owner)])
async def get_active_session():
    sess = db.get_or_create_active_session(source="control")
    return _status_snapshot(sess["id"])


@app.post(settings.api_prefix + "/sessions/{session_id}/pair-code", dependencies=[Depends(require_owner)])
async def generate_pair_code(session_id: str):
    sess = db.get_session(session_id)
    if not sess or sess["status"] != "active":
        raise HTTPException(status_code=404, detail="الجلسة غير نشطة.")
    res = db.create_pair_code(session_id, ttl_seconds=settings.pair_code_ttl_seconds, label="شاشة التسجيل (iPhone)")
    db.log_event("pair_code", "control", "تم إصدار رمز ربط جديد لشاشة التسجيل.", session_id=session_id)
    return res


@app.post(settings.api_prefix + "/display/pair")
async def redeem_display_pair(payload: PairRedeemReq):
    sess = db.get_session(payload.session_id)
    if not sess or sess["status"] != "active":
        raise HTTPException(status_code=404, detail="الجلسة غير نشطة.")
    redeemed = db.redeem_pair_code(payload.pair_code, payload.session_id, device_ttl_seconds=settings.device_token_ttl_seconds)
    if not redeemed:
        raise HTTPException(status_code=403, detail="رمز الربط غير صالح أو منتهي أو مستخدم مسبقاً.")
    db.log_event("device_paired", "display", "تم ربط شاشة التسجيل بنجاح.", session_id=payload.session_id, meta={"device_id": redeemed["device_id"]})
    return redeemed


@app.get(settings.api_prefix + "/devices", dependencies=[Depends(require_owner)])
async def list_devices():
    return {"devices": db.list_devices()}


@app.post(settings.api_prefix + "/devices/{device_id}/revoke", dependencies=[Depends(require_owner)])
async def revoke_device(device_id: str):
    if not db.revoke_device(device_id):
        raise HTTPException(status_code=404, detail="الجهاز غير موجود.")
    for socks in list(display_sockets.values()):
        for ws, dev in list(socks.items()):
            if dev == device_id:
                _cleanup_ws(ws=ws, session_id=next(s for s, m in display_sockets.items() if m is socks))
                try:
                    await ws.close(code=4403)
                except Exception:
                    pass
    return {"status": "revoked", "device_id": device_id}


@app.post(settings.api_prefix + "/sessions/{session_id}/speak", dependencies=[Depends(require_owner)])
async def speak_endpoint(session_id: str, payload: SpeakReq):
    sess = db.get_session(session_id)
    if not sess or sess["status"] != "active":
        raise HTTPException(status_code=404, detail="الجلسة غير نشطة.")
    resume_after = bool(sess["autopilot"])
    if resume_after:
        await interrupt_session(session_id, reason="interrupt")
    try:
        reply = await speak_on_session(session_id, payload.text, mode=payload.mode, animation=payload.animation, source="control", wait_for_playback=resume_after)
        return {"status": "ok", "reply": reply, "mode": payload.mode}
    except (BrainError, VoiceError) as exc:
        raise HTTPException(status_code=503, detail=redact_secrets(exc))
    finally:
        if resume_after and (db.get_session(session_id) or {}).get("status") == "active":
            await start_autopilot(session_id)


@app.post(settings.api_prefix + "/sessions/{session_id}/autopilot/start", dependencies=[Depends(require_owner)])
async def api_start_autopilot(session_id: str):
    try:
        await start_autopilot(session_id)
        return {"status": "autopilot_started"}
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post(settings.api_prefix + "/sessions/{session_id}/pause", dependencies=[Depends(require_owner)])
async def api_pause(session_id: str):
    await interrupt_session(session_id, reason="pause")
    return {"status": "paused"}


@app.post(settings.api_prefix + "/sessions/{session_id}/resume", dependencies=[Depends(require_owner)])
async def api_resume(session_id: str):
    try:
        await start_autopilot(session_id)
        return {"status": "resumed"}
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post(settings.api_prefix + "/sessions/{session_id}/stop", dependencies=[Depends(require_owner)])
async def api_stop(session_id: str):
    await interrupt_session(session_id, reason="stop")
    db.update_session(session_id, status="stopped", current_animation="goodbye")
    await broadcast(session_id, {"type": "state", "state": "stopped", "animation": "goodbye"})
    return {"status": "stopped"}


@app.get(settings.api_prefix + "/settings", dependencies=[Depends(require_owner)])
async def get_settings():
    return db.get_settings()


@app.patch(settings.api_prefix + "/settings", dependencies=[Depends(require_owner)])
async def patch_settings(payload: SettingsPatchReq):
    patch = _checked_patch(payload)
    active = db.get_active_session()
    if active:
        return await apply_studio_setting(active["id"], patch)
    return db.update_settings(patch)


@app.get(settings.api_prefix + "/topics", dependencies=[Depends(require_owner)])
async def list_topics():
    return {"topics": db.list_topics()}


@app.post(settings.api_prefix + "/topics", dependencies=[Depends(require_owner)])
async def add_topic(payload: TopicReq):
    return db.add_topic(payload.title, payload.prompt)


@app.delete(settings.api_prefix + "/topics/{topic_id}", dependencies=[Depends(require_owner)])
async def delete_topic(topic_id: int):
    if not db.delete_topic(topic_id):
        raise HTTPException(status_code=404, detail="الموضوع غير موجود.")
    return {"status": "deleted"}


@app.get(settings.api_prefix + "/events", dependencies=[Depends(require_owner)])
async def list_events(limit: int = 40):
    return {"events": db.list_events(limit=min(max(limit, 1), 100))}


@app.websocket("/ws/sessions/{session_id}")
async def session_ws(websocket: WebSocket, session_id: str):
    origin = websocket.headers.get("origin")
    if origin and origin not in settings.cors_origins:
        await websocket.close(code=4403)
        return
    await websocket.accept()
    recent: deque[float] = deque(maxlen=60)
    role = None
    device_id: str | None = None
    try:
        auth = await asyncio.wait_for(websocket.receive_json(), timeout=12)
        role = auth.get("role")
        if role == "controller":
            supplied = str(auth.get("token", ""))
            if not settings.owner_access_token or not compare_digest(supplied, settings.owner_access_token):
                await websocket.close(code=4401)
                return
        elif role == "display":
            dev_tok = str(auth.get("device_token", "")).strip()
            pair_code = str(auth.get("pair_code", "")).strip()
            if dev_tok:
                dev = db.verify_device_token(dev_tok, session_id=session_id)
                if not dev:
                    await websocket.close(code=4403)
                    return
                device_id = dev["id"]
                db.set_device_connected(device_id, True)
            elif pair_code:
                redeemed = db.redeem_pair_code(pair_code, session_id, device_ttl_seconds=settings.device_token_ttl_seconds)
                if not redeemed:
                    await websocket.close(code=4403)
                    return
                device_id = redeemed["device_id"]
                await websocket.send_json({"type": "paired", "device_token": redeemed["device_token"], "device_id": device_id, "expires_at": redeemed["expires_at"]})
            else:
                await websocket.close(code=4403)
                return
        else:
            await websocket.close(code=4400)
            return

        sess = db.get_session(session_id)
        if not sess or sess["status"] != "active":
            await websocket.close(code=4404)
            return

        connections[session_id].add(websocket)
        if role == "display":
            display_sockets[session_id][websocket] = device_id or "display"
        else:
            controller_sockets[session_id].add(websocket)

        await websocket.send_json({"type": "connected", "role": role, "session_id": session_id, "settings": db.get_settings()})
        await broadcast(session_id, {"type": "peer", "role": role, "status": "connected", "display_connected": _display_connected(session_id)})

        while True:
            data = await websocket.receive_json()
            if role == "display":
                ev = data.get("event")
                if ev == "playback_ended":
                    playback_events[session_id].set()
                    await broadcast(session_id, {"type": "display_event", "event": "playback_ended"})
                elif ev == "audio_blocked":
                    await broadcast(session_id, {"type": "notice", "message": "الصوت محجوب: المس شاشة الآيفون مرة واحدة."})
                elif ev == "playback_started":
                    await broadcast(session_id, {"type": "display_event", "event": "playback_started"})
                elif ev == "ping":
                    await websocket.send_json({"type": "pong"})
                continue

            if data.get("event") == "ping" or data.get("command") == "ping":
                await websocket.send_json({"type": "pong"})
                continue
            now = time.monotonic()
            if role == "controller" and len(recent) == 60 and now - recent[0] < 60:
                await websocket.send_json({"type": "error", "message": "تجاوزت حد الأوامر، انتظر قليلاً."})
                continue
            recent.append(now)
            cmd = str(data.get("command") or "")
            if cmd == "say":
                text = str(data.get("text") or "").strip()[:2500]
                mode = str(data.get("mode") or "ask")
                if mode not in {"ask", "direct", "segment"}:
                    mode = "ask"
                anim = str(data.get("animation") or ("talking" if mode == "direct" else "explaining"))
                if text:
                    ctl = speech[session_id]
                    was_auto = ctl.resume_after or bool((db.get_session(session_id) or {}).get("autopilot"))
                    ctl.resume_after = was_auto
                    if was_auto:
                        await interrupt_session(session_id)
                    speech[session_id].spawn(_say_job(session_id, text, mode, anim, was_auto))
            elif cmd == "animation":
                anim = str(data.get("animation") or "idle")
                if anim in VALID_ANIMATIONS:
                    await apply_studio_setting(session_id, {"current_animation": anim})
                    await broadcast(session_id, {"type": "animation", "animation": anim})
            elif cmd == "settings":
                patch = data.get("settings") or {}
                try:
                    safe_patch = _checked_patch(SettingsPatchReq(**patch))
                    await apply_studio_setting(session_id, safe_patch)
                except (HTTPException, ValueError, TypeError):
                    await websocket.send_json({"type": "error", "message": "إعدادات غير صالحة."})
            elif cmd == "overlay_card":
                title = str(data.get("title") or "").strip()[:60]
                body = str(data.get("body") or "").strip()[:140]
                kind = str(data.get("kind") or "welcome")
                if title or body:
                    await broadcast(session_id, {"type": "overlay_card", "title": title, "body": body, "kind": kind})
                    db.log_event("overlay", "control", f"بطاقة شاشة: {title} — {body}", session_id=session_id)
            elif cmd == "clear_overlay":
                await broadcast(session_id, {"type": "clear_overlay"})
            elif cmd == "display_cmd":
                action = str(data.get("action") or "")
                if action in {"stop_audio", "reload", "mute", "unmute"}:
                    if action == "mute":
                        await apply_studio_setting(session_id, {"muted": True})
                    elif action == "unmute":
                        await apply_studio_setting(session_id, {"muted": False})
                    if action == "stop_audio":
                        speech[session_id].resume_after = False
                        await interrupt_session(session_id, reason=action)
                    else:
                        await broadcast(session_id, {"type": "control", "action": action})
                    db.log_event("display_cmd", "control", f"أمر عن بعد لشاشة التسجيل: {action}", session_id=session_id)
            elif cmd == "autopilot_start":
                await start_autopilot(session_id)
            elif cmd in ("pause", "interrupt"):
                speech[session_id].resume_after = False
                await interrupt_session(session_id, reason=cmd)
            elif cmd == "resume":
                await start_autopilot(session_id)
            elif cmd == "next":
                await interrupt_session(session_id)
                speech[session_id].interrupted = None
                speech[session_id].spawn(_next_job(session_id))
            elif cmd == "stop":
                await interrupt_session(session_id, reason="stop")
                db.update_session(session_id, status="stopped", current_animation="goodbye")
                await broadcast(session_id, {"type": "state", "state": "stopped", "animation": "goodbye"})
    except (WebSocketDisconnect, asyncio.TimeoutError, RuntimeError):
        pass
    finally:
        _cleanup_ws(session_id, websocket)
        await broadcast(session_id, {"type": "peer", "role": role or "unknown", "status": "disconnected", "display_connected": _display_connected(session_id)})
