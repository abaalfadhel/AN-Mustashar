import asyncio, contextlib, hmac, json, os, secrets, time
from collections import defaultdict, deque
from pathlib import Path

from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from .ai import AI
from .engine import Engine
from .hub import Hub
from .store import Store, SECRETS
from .tiktok import TikTok
from . import voice

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"
STUDIO = Path(__file__).resolve().parents[2] / "studio"
SESSION_SECONDS = 12 * 3600
CSP = ("default-src 'self'; script-src 'self' https://cdn.jsdelivr.net https://s3.tradingview.com; "
       "frame-src https://*.tradingview.com https://*.tradingview-widget.com; media-src 'self' blob:; "
       "style-src 'self' 'unsafe-inline'; frame-ancestors 'none'")
STUDIO_CSP = ("default-src 'self' data: blob:; "
              "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://s3.tradingview.com; "
              "connect-src 'self' https://api.deepseek.com https://api.elevenlabs.io https://*.tradingview.com https://*.tradingview-widget.com; "
              "img-src 'self' data: blob: https://*.tradingview.com; "
              "frame-src https://*.tradingview.com https://*.tradingview-widget.com; "
              "media-src 'self' blob: data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'")


class SecurityHeaders:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        path = scope.get("path", "") if scope["type"] == "http" else ""
        csp = STUDIO_CSP if path.startswith("/studio") else CSP

        async def wrapped(message):
            if message["type"] == "http.response.start":
                message["headers"] = list(message.get("headers", [])) + [
                    (b"content-security-policy", csp.encode()), (b"x-content-type-options", b"nosniff"),
                    (b"referrer-policy", b"strict-origin-when-cross-origin"), (b"cache-control", b"no-store")]
            await send(message)
        await self.app(scope, receive, wrapped if scope["type"] == "http" else send)


def create_app(data_dir=None, password=None):
    password = password or os.getenv("ADMIN_PASSWORD", "")
    if len(password) < 10:
        raise SystemExit("ضع ADMIN_PASSWORD بطول 10 أحرف على الأقل")
    store = Store(data_dir or os.getenv("DATA_DIR", "data"))
    hub = Hub()
    engine = Engine(store, AI(store), hub)
    tiktok = TikTok(store, engine)
    sessions, attempts = {}, defaultdict(deque)

    def limited(key, maximum, window=60):
        q, now = attempts[key], time.monotonic()
        while q and now - q[0] > window:
            q.popleft()
        if len(q) >= maximum:
            return True
        q.append(now)
        return False

    def authed(request):
        return sessions.get(request.cookies.get("session", ""), 0) > time.time()

    def status():
        s = store.settings()
        ai = "Demo" if s["ai_provider"] == "demo" else (
            "Configured" if store.secret("ai_key") and s["ai_model"] else "Configuration Required")
        if engine.error:
            ai = "Error"
        sound = "Browser" if s["voice_provider"] == "browser" else (
            "Configured" if store.secret("voice_key") and s["voice_name"] else "Configuration Required")
        return {**engine.snapshot(), "ai": ai, "voice": sound, "tiktok": tiktok.state,
                "tiktok_detail": tiktok.detail, "studio": hub.has_studio()}

    async def body(request):
        if not request.headers.get("content-type", "").startswith("application/json"):
            raise ValueError("JSON فقط")
        raw = b""
        async for chunk in request.stream():
            raw += chunk
            if len(raw) > 16_000:
                raise ValueError("الطلب كبير")
        data = json.loads(raw or b"{}")
        if not isinstance(data, dict):
            raise ValueError("JSON غير صالح")
        return data

    def api(handler, public=False):
        async def endpoint(request: Request):
            ip = request.client.host
            if not public and not authed(request):
                return JSONResponse({"error": "سجّل الدخول"}, 401)
            if request.method == "POST":
                origin = request.headers.get("origin")
                if origin and origin.split("://", 1)[-1] != request.headers.get("host"):
                    return JSONResponse({"error": "مصدر غير مسموح"}, 403)
                if limited(("post", ip), 300):
                    return JSONResponse({"error": "طلبات كثيرة"}, 429)
            try:
                result = await handler(request)
            except (ValueError, TypeError) as exc:
                return JSONResponse({"error": str(exc)}, 400)
            except RuntimeError as exc:
                return JSONResponse({"error": str(exc)}, 502)
            except Exception as exc:
                return JSONResponse({"error": type(exc).__name__}, 502)
            return result if isinstance(result, Response) else JSONResponse(result)
        return endpoint

    async def login(request):
        if limited(("login", request.client.host), 5):
            return JSONResponse({"error": "محاولات كثيرة، انتظر دقيقة"}, 429)
        given = str((await body(request)).get("password", ""))
        if not hmac.compare_digest(given.encode(), password.encode()):
            return JSONResponse({"error": "كلمة المرور خطأ"}, 401)
        token = secrets.token_urlsafe(32)
        sessions[token] = time.time() + SESSION_SECONDS
        response = JSONResponse({"ok": True})
        response.set_cookie("session", token, max_age=SESSION_SECONDS, httponly=True, samesite="strict",
                            secure=os.getenv("COOKIE_SECURE", "1") == "1")
        return response

    async def state(request):
        return {"status": status(), "settings": store.settings(), "log": list(engine.log),
                "keys": {k: bool(store.secret(k)) for k in SECRETS}}

    async def save(request):
        data = await body(request)
        keys = data.pop("secrets", {})
        store.update(data)
        for name, value in keys.items():
            if value:
                store.set_secret(name, value)
        return {"ok": True}

    async def control(request):
        action = (await body(request)).get("action")
        if action == "start":
            engine.start()
        elif action in ("stop", "emergency"):
            await engine.stop(emergency=action == "emergency")
            if action == "emergency":
                await tiktok.disconnect()
        elif action == "tiktok_connect":
            tiktok.connect()
        elif action == "tiktok_disconnect":
            await tiktok.disconnect()
        else:
            raise ValueError("أمر غير معروف")
        return status()

    async def demo_event(request):
        d = await body(request)
        if d.get("kind") not in ("comment", "gift", "follow"):
            raise ValueError("نوع غير معروف")
        priority = engine.add_event(d["kind"], d.get("user") or "مشاهد تجريبي", d.get("text", ""), demo=True)
        return {"priority": priority}

    async def test_ai(request):
        if store.settings()["ai_provider"] == "demo":
            return {"real": False, "text": "وضع تجريبي: لا يوجد مزود متصل"}
        parts = await asyncio.to_thread(engine.ai.reply, "فحص", "ما هو وقف الخسارة؟")
        return {"real": True, "text": " ".join(parts)}

    async def test_voice(request):
        audio = await asyncio.to_thread(voice.synthesize, store, "مرحباً، أنا المستشار، مذيع بالذكاء الاصطناعي.")
        if audio is None:
            return {"real": False, "text": "صوت المتصفح: اختبره من صفحة المسرح"}
        return {"real": True, "text": f"استلمنا {len(audio)} بايت من المزود"}

    async def spoken(request):
        engine.done(str((await body(request)).get("id")))
        return {"ok": True}

    async def audio(request):
        data = engine.audio.get(request.path_params["uid"])
        return Response(data, media_type="audio/mpeg") if data else Response(status_code=404)

    async def stream(request):
        role_param = request.query_params.get("role", "panel")
        role = role_param if role_param in ("stage", "studio") else "panel"
        queue = hub.connect(role)
        settings = store.settings()

        async def events():
            try:
                yield f"data: {json.dumps({'type': 'hello', 'settings': settings}, ensure_ascii=False)}\n\n"
                while authed(request):
                    try:
                        msg = await asyncio.wait_for(queue.get(), 2)
                    except asyncio.TimeoutError:
                        msg = {"type": "status", **status()}
                    yield f"data: {json.dumps(msg, ensure_ascii=False)}\n\n"
                    if msg["type"] == "replaced":
                        return
            finally:
                hub.disconnect(queue)
        return StreamingResponse(events(), media_type="text/event-stream")

    async def health(request):
        return {"ok": True}

    @contextlib.asynccontextmanager
    async def lifespan(app):
        yield
        await engine.stop()
        await tiktok.disconnect()

    app = Starlette(lifespan=lifespan, middleware=[Middleware(SecurityHeaders)], routes=[
        Route("/api/health", api(health, public=True)),
        Route("/api/login", api(login, public=True), methods=["POST"]),
        Route("/api/state", api(state)),
        Route("/api/settings", api(save), methods=["POST"]),
        Route("/api/control", api(control), methods=["POST"]),
        Route("/api/demo-event", api(demo_event), methods=["POST"]),
        Route("/api/test/ai", api(test_ai), methods=["POST"]),
        Route("/api/test/voice", api(test_voice), methods=["POST"]),
        Route("/api/spoken", api(spoken), methods=["POST"]),
        Route("/api/audio/{uid}", api(audio)),
        Route("/api/stream", api(stream)),
        *([Mount("/studio", StaticFiles(directory=STUDIO, html=True))] if STUDIO.exists() else []),
        Mount("/", StaticFiles(directory=FRONTEND, html=True)),
    ])
    app.state.engine, app.state.store = engine, store
    return app
