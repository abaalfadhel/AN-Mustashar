import asyncio
import base64
import secrets
import time
from contextlib import asynccontextmanager
from collections import defaultdict, deque
from hmac import compare_digest
from uuid import uuid4
import logging
from urllib.parse import urlencode

logger = logging.getLogger(__name__)
display_connections: set[str] = set()

from fastapi import FastAPI, HTTPException, Response, Header, Request, Depends, WebSocket, WebSocketDisconnect

display_websockets: dict[str, set[WebSocket]] = defaultdict(set)
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from .config import settings
from .brain import generate_reply, BrainError
from .voice import synthesize, VoiceError
from .policies import moderate_input

sessions: dict[str, dict] = {}
request_windows: dict[str, deque] = defaultdict(deque)
pair_codes: dict[str, dict] = {}
connections: dict[str, set[WebSocket]] = defaultdict(set)
autopilot_tasks: dict[str, asyncio.Task] = {}
playback_events: dict[str, asyncio.Event] = defaultdict(asyncio.Event)

class StartSession(BaseModel):
    topics: list[str] = Field(default_factory=lambda: ["التداول وإدارة المخاطر", "الذهب XAUUSD"])
    language: str = "ar"

class ChatRequest(BaseModel):
    session_id: str | None = None
    message: str = Field(min_length=1, max_length=2500)
    context: str = Field(default="", max_length=1500)
    mode: str = "reply"

class SpeechRequest(BaseModel):
    text: str = Field(min_length=1, max_length=4000)

def require_owner(authorization: str | None = Header(default=None)):
    configured = settings.owner_access_token
    if not configured:
        raise HTTPException(status_code=503, detail="Owner access token is not configured")
    supplied = authorization.removeprefix("Bearer ").strip() if authorization else ""
    if not supplied or not compare_digest(supplied, configured):
        raise HTTPException(status_code=401, detail="Owner authentication required")

async def broadcast(session_id: str, payload: dict):
    dead = []
    for ws in list(connections.get(session_id, set())):
        try:
            await ws.send_json(payload)
        except Exception:
            dead.append(ws)
    for ws in dead:
        connections[session_id].discard(ws)

async def speak_text(session_id: str, text: str, *, mode: str = "reply", context: str = "", wait_for_playback: bool = False):
    allowed, reason = moderate_input(text)
    if not allowed:
        await broadcast(session_id, {"type": "notice", "message": "تم رفض الطلب وفق سياسة المحتوى."})
        return
    reply = await generate_reply(text, context=context, mode=mode)
    audio = await synthesize(reply)
    if wait_for_playback:
        playback_events[session_id].clear()
    await broadcast(session_id, {
        "type": "speech", "text": reply, "audio_mime": "audio/mpeg",
        "audio_base64": base64.b64encode(audio).decode("ascii"),
        "created_at": int(time.time())
    })
    if wait_for_playback:
        try:
            await asyncio.wait_for(playback_events[session_id].wait(), timeout=150)
        except asyncio.TimeoutError:
            await broadcast(session_id, {"type": "notice", "message": "انتهت مهلة انتظار تشغيل الصوت على شاشة العرض."})

async def autopilot_loop(session_id: str):
    session = sessions.get(session_id)
    if not session:
        return
    while session.get("status") == "active" and session.get("autopilot"):
        topics = session.get("topics") or ["التثقيف المالي وإدارة المخاطر"]
        index = session.get("last_topic_index", 0) % len(topics)
        topic = topics[index]
        session["last_topic_index"] = (index + 1) % len(topics)
        try:
            await broadcast(session_id, {"type": "state", "state": "thinking", "topic": topic})
            await speak_text(session_id, topic, mode="segment",
                             context="اكتب فقرة بث عربية مفيدة ومترابطة مدتها نحو دقيقة. لا تخترع أسعاراً أو أخباراً مباشرة.",
                             wait_for_playback=True)
            await broadcast(session_id, {"type": "state", "state": "speaking", "topic": topic})
        except asyncio.CancelledError:
            raise
        except (BrainError, VoiceError) as exc:
            await broadcast(session_id, {"type": "error", "message": str(exc)})
            session["autopilot"] = False
            break
        await asyncio.sleep(2)


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    for task in autopilot_tasks.values():
        task.cancel()
    sessions.clear()
    request_windows.clear()
    pair_codes.clear()
    connections.clear()
    playback_events.clear()

app = FastAPI(title=settings.app_name, version="0.3.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=False,
    allow_methods=["GET", "POST"], allow_headers=["Content-Type", "Authorization"],
)

@app.middleware("http")
async def basic_rate_limit(request: Request, call_next):
    if request.url.path == "/health":
        return await call_next(request)
    key = request.client.host if request.client else "unknown"
    now = time.monotonic()
    window = request_windows[key]
    while window and now - window[0] > 60:
        window.popleft()
    if len(window) >= settings.rate_limit_per_minute:
        return Response(content='{"detail":"Rate limit exceeded"}', status_code=429, media_type="application/json")
    window.append(now)
    return await call_next(request)

@app.get("/health")
async def health():
    return {"status": "ok", "service": "AN-Mustashar API",
            "auth_configured": bool(settings.owner_access_token),
            "providers_configured": {"deepseek": bool(settings.deepseek_api_key),
                                     "elevenlabs": bool(settings.elevenlabs_api_key)}}

@app.post(settings.api_prefix + "/sessions", dependencies=[Depends(require_owner)])
async def start_session(payload: StartSession):
    session_id = str(uuid4())
    sessions[session_id] = {"status": "active", "topics": payload.topics[:20],
                            "language": payload.language, "last_topic_index": 0,
                            "autopilot": False, "created_at": int(time.time())}
    return {"session_id": session_id, "status": "active"}

@app.post(settings.api_prefix + "/sessions/{session_id}/pair-code", dependencies=[Depends(require_owner)])
async def create_pair_code(session_id: str):
    if session_id not in sessions:
        raise HTTPException(status_code=404, detail="Session not found")
    code = secrets.token_urlsafe(6)
    pair_codes[code] = {"session_id": session_id, "expires": time.time() + 300, "used": False}
    return {"pair_code": code, "expires_in": 300, "session_id": session_id}

@app.post(settings.api_prefix + "/sessions/{session_id}/stop", dependencies=[Depends(require_owner)])
async def stop_session(session_id: str):
    session = sessions.get(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    session["status"] = "stopped"
    session["autopilot"] = False
    task = autopilot_tasks.pop(session_id, None)
    if task:
        task.cancel()
    await broadcast(session_id, {"type": "state", "state": "stopped"})
    return {"session_id": session_id, "status": "stopped"}

@app.post(settings.api_prefix + "/sessions/{session_id}/next", dependencies=[Depends(require_owner)])
async def next_segment(session_id: str):
    session = sessions.get(session_id)
    if not session or session.get("status") != "active":
        raise HTTPException(status_code=404, detail="Active session not found")
    topics = session.get("topics") or ["التداول وإدارة المخاطر"]
    index = session.get("last_topic_index", 0) % len(topics)
    topic = topics[index]
    session["last_topic_index"] = (index + 1) % len(topics)
    try:
        segment = await generate_reply(topic, context="قدّم فقرة بث عربية تعليمية ولا تخترع بيانات سوق مباشرة.", mode="segment")
        return {"status": "ok", "topic": topic, "segment": segment}
    except BrainError as exc:
        raise HTTPException(status_code=503, detail=str(exc))

@app.post(settings.api_prefix + "/chat", dependencies=[Depends(require_owner)])
async def chat(payload: ChatRequest):
    allowed, reason = moderate_input(payload.message)
    if not allowed:
        return {"status": "refused", "reason": reason, "reply": "لا أستطيع المساعدة في هذا الطلب. يمكنني تقديم معلومات آمنة وموثوقة."}
    try:
        reply = await generate_reply(payload.message, context=payload.context, mode=payload.mode)
        return {"status": "ok", "reply": reply}
    except BrainError as exc:
        raise HTTPException(status_code=503, detail=str(exc))

@app.post(settings.api_prefix + "/voice", dependencies=[Depends(require_owner)])
async def voice(payload: SpeechRequest):
    try:
        audio = await synthesize(payload.text)
        return Response(content=audio, media_type="audio/mpeg", headers={"Cache-Control": "no-store"})
    except VoiceError as exc:
        raise HTTPException(status_code=503, detail=str(exc))

@app.websocket("/ws/sessions/{session_id}")
async def session_socket(websocket: WebSocket, session_id: str):
    await websocket.accept()
    role = None
    try:
        auth = await asyncio.wait_for(websocket.receive_json(), timeout=10)
        role = auth.get("role")
        if role == "controller":
            supplied = str(auth.get("token", ""))
            if not settings.owner_access_token or not compare_digest(supplied, settings.owner_access_token):
                await websocket.close(code=4401)
                return
        elif role == "display":
            code = str(auth.get("pair_code", ""))
            record = pair_codes.get(code)
            if not record or record["session_id"] != session_id or record["expires"] < time.time() or record["used"]:
                await websocket.close(code=4403)
                return
            record["used"] = True
        else:
            await websocket.close(code=4400)
            return
        if session_id not in sessions or sessions[session_id].get("status") != "active":
            await websocket.close(code=4404)
            return
        connections[session_id].add(websocket)
        if role == "display":
            display_connections.add(session_id)
            display_websockets[session_id].add(websocket)
        await websocket.send_json({"type": "connected", "role": role, "session_id": session_id})
        await broadcast(session_id, {"type": "peer", "role": role, "status": "connected"})
        while True:
            data = await websocket.receive_json()
            if role == "display":
                if data.get("event") == "playback_ended":
                    playback_events[session_id].set()
                continue
            command = data.get("command")
            if command == "say":
                text = str(data.get("text", "")).strip()[:2500]
                if text:
                    await broadcast(session_id, {"type": "state", "state": "thinking"})
                    try:
                        await speak_text(session_id, text, mode="reply")
                    except (BrainError, VoiceError) as exc:
                        await broadcast(session_id, {"type": "error", "message": str(exc)})
            elif command == "autopilot_start":
                session = sessions[session_id]
                session["autopilot"] = True
                old = autopilot_tasks.get(session_id)
                if old and not old.done():
                    old.cancel()
                autopilot_tasks[session_id] = asyncio.create_task(autopilot_loop(session_id))
                await broadcast(session_id, {"type": "state", "state": "autopilot"})
            elif command in ("pause", "interrupt"):
                sessions[session_id]["autopilot"] = False
                task = autopilot_tasks.pop(session_id, None)
                if task:
                    task.cancel()
                await broadcast(session_id, {"type": "control", "action": command})
            elif command == "resume":
                sessions[session_id]["autopilot"] = True
                task = autopilot_tasks.get(session_id)
                if not task or task.done():
                    autopilot_tasks[session_id] = asyncio.create_task(autopilot_loop(session_id))
                await broadcast(session_id, {"type": "state", "state": "autopilot"})
            elif command == "stop":
                sessions[session_id]["status"] = "stopped"
                sessions[session_id]["autopilot"] = False
                task = autopilot_tasks.pop(session_id, None)
                if task:
                    task.cancel()
                await broadcast(session_id, {"type": "control", "action": "stop"})
    except (WebSocketDisconnect, asyncio.TimeoutError):
        pass
    finally:
        connections[session_id].discard(websocket)
        if role == "display":
            display_websockets[session_id].discard(websocket)
            if not display_websockets[session_id]:
                display_connections.discard(session_id)
