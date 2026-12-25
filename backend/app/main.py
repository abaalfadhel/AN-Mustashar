from contextlib import asynccontextmanager
from uuid import uuid4
from fastapi import FastAPI, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from .config import settings
from .brain import generate_reply, BrainError
from .voice import synthesize, VoiceError
from .policies import moderate_input

sessions: dict[str, dict] = {}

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

@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    sessions.clear()

app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "Authorization"],
)

@app.get("/health")
async def health():
    return {
        "status": "ok",
        "service": "AN-Mustashar API",
        "providers_configured": {
            "deepseek": bool(settings.deepseek_api_key),
            "elevenlabs": bool(settings.elevenlabs_api_key),
        }
    }

@app.post(settings.api_prefix + "/sessions")
async def start_session(payload: StartSession):
    session_id = str(uuid4())
    sessions[session_id] = {
        "status": "active",
        "topics": payload.topics[:20],
        "language": payload.language,
        "last_topic_index": 0
    }
    return {"session_id": session_id, "status": "active"}

@app.post(settings.api_prefix + "/sessions/{session_id}/stop")
async def stop_session(session_id: str):
    session = sessions.get(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    session["status"] = "stopped"
    return {"session_id": session_id, "status": "stopped"}

@app.post(settings.api_prefix + "/chat")
async def chat(payload: ChatRequest):
    allowed, reason = moderate_input(payload.message)
    if not allowed:
        return {"status": "refused", "reason": reason, "reply": "لا أستطيع المساعدة في هذا الطلب. يمكنني مساعدتك بمعلومات آمنة وموثوقة."}
    try:
        reply = await generate_reply(payload.message, context=payload.context, mode=payload.mode)
        return {"status": "ok", "reply": reply}
    except BrainError as exc:
        raise HTTPException(status_code=503, detail=str(exc))

@app.post(settings.api_prefix + "/voice")
async def voice(payload: SpeechRequest):
    try:
        audio = await synthesize(payload.text)
        return Response(content=audio, media_type="audio/mpeg", headers={"Cache-Control": "no-store"})
    except VoiceError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
