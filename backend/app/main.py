from contextlib import asynccontextmanager
from collections import defaultdict, deque
from hmac import compare_digest
from time import monotonic
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Response, Header, Request, Depends
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from .config import settings
from .brain import generate_reply, BrainError
from .voice import synthesize, VoiceError
from .policies import moderate_input

sessions: dict[str, dict] = {}
request_windows: dict[str, deque] = defaultdict(deque)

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

@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    sessions.clear()
    request_windows.clear()

app = FastAPI(title=settings.app_name, version="0.2.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "Authorization"],
)

@app.middleware("http")
async def basic_rate_limit(request: Request, call_next):
    if request.url.path == "/health":
        return await call_next(request)
    key = request.client.host if request.client else "unknown"
    now = monotonic()
    window = request_windows[key]
    while window and now - window[0] > 60:
        window.popleft()
    if len(window) >= settings.rate_limit_per_minute:
        return Response(content='{"detail":"Rate limit exceeded"}', status_code=429, media_type="application/json")
    window.append(now)
    return await call_next(request)

@app.get("/health")
async def health():
    return {
        "status": "ok",
        "service": "AN-Mustashar API",
        "auth_configured": bool(settings.owner_access_token),
        "providers_configured": {
            "deepseek": bool(settings.deepseek_api_key),
            "elevenlabs": bool(settings.elevenlabs_api_key),
        }
    }

@app.post(settings.api_prefix + "/sessions", dependencies=[Depends(require_owner)])
async def start_session(payload: StartSession):
    session_id = str(uuid4())
    sessions[session_id] = {
        "status": "active",
        "topics": payload.topics[:20],
        "language": payload.language,
        "last_topic_index": 0
    }
    return {"session_id": session_id, "status": "active"}

@app.post(settings.api_prefix + "/sessions/{session_id}/stop", dependencies=[Depends(require_owner)])
async def stop_session(session_id: str):
    session = sessions.get(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    session["status"] = "stopped"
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
        segment = await generate_reply(
            topic,
            context="قدّم فقرة بث عربية مترابطة، تعليمية، سهلة النطق، ولا تخترع بيانات سوق مباشرة.",
            mode="segment",
        )
        return {"status": "ok", "topic": topic, "segment": segment}
    except BrainError as exc:
        raise HTTPException(status_code=503, detail=str(exc))

@app.post(settings.api_prefix + "/chat", dependencies=[Depends(require_owner)])
async def chat(payload: ChatRequest):
    allowed, reason = moderate_input(payload.message)
    if not allowed:
        return {"status": "refused", "reason": reason, "reply": "لا أستطيع المساعدة في هذا الطلب. يمكنني مساعدتك بمعلومات آمنة وموثوقة."}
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
