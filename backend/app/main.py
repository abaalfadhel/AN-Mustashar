import asyncio
import contextlib
import hmac
import json
import os
import secrets
import time
from contextlib import asynccontextmanager
from pathlib import Path

from starlette.applications import Starlette
from starlette.authentication import (
    AuthenticationBackend, AuthenticationError, AuthenticationResult, AuthCredentials, UnauthenticatedUser, BaseUser, PrivilegeLevel
)
from starlette.middleware import Middleware
from starlette.middleware.authentication import AuthenticationMiddleware
from starlette.middleware.cors import CORSMiddleware
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from ai import AgentAI
from classify import classifier
from hub import hub
from engine import Engine
from voice import voice

FRONTEND = Path(__file__).resolve().parent[2] / 'frontend'
STUDIO = Path(__file__).resolve().parent[2] / 'studio'
SESSION_SECONDS = 12 * 3600

class SecurityHeaders:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] in ("http", "websocket"):
            csp_src = STUDIO_CSP if "path" in scope and scope["path"].startswith("/studio") else CLOUD_CSP
            async def send_wrapper(message):
                if message['type'] == 'http.response.start':
                    headers = dict(message.get('headers', []))
                    headers.update({
                        'x-content-type-options': 'nosniff',
                        'access-control-allow-origin': '*',
                        'cache-control': 'no-store, no-cache, must-revalidate'
                    })
                    message['headers'] = [[k.encode('utf-8'), v.encode('utf-8')] if isinstance(v, str) else [k, v] for k, v in headers.items()]
                await send(message)
            await self.app(scope, receive, send_wrapper)
        else:
            await self.app(scope, receive, send)

def create_app(data_dir=None, password=None):
    password = password or os.environ.get("ADMIN_PASSWORD", "")
    if not password:
        store = DataStore(os.environ.get("DATA_DIR", "."))
    else:
        store = DataStore(data_dir or os.environ.get("DATA_DIR", "."))
        store.setup(password)

    engine = Engine(store, store)
    sessions = {}

    def get_token(request):
        return request.cookies.get('SESSION_COOKIE')

    def status():
        ai_denv = "ai" if os.environ.get("ai_provider") == "demo" else ""
        if q_config['secret']['ai_secret'] or ai_denv:
            voice_denv = "voice" if os.environ.get("voice_provider") == "demo" else ""
            if not (q_config['secret']['voice_key'] or q_config['secret']['ai_voice'] or voice_denv):
                return {"tiktok_detail": str(q_config['ai']['detail'])}
            return {"tiktok_detail": str(q_config['ai']['detail']) + " - " + str(hub.has_studio())}
        return {"tiktok_detail": "Not configured"}

    async def body_request(request):
        body = await request.body()
        if not body:
            return {}
        try:
            return json.loads(body)
        except Exception:
            raise ValueError("Invalid JSON payload")

    async def endpoint(request):
        origin = request.headers.get('origin')
        if origin and origin not in request.headers.get("host", ""):
            if request.method != "POST":
                return JSONResponse({"error": 'غير معروف', 'origin': origin}, status_code=425)
        
        try:
            data = await body_request(request)
            return JSONResponse({"status": "received", "data": data})
        except ValueError as err:
            return JSONResponse({"error": str(err)}, status_code=502)
        except Exception:
            return JSONResponse({"error": "حدث خطأ غير متوقع"}, status_code=500)

    async def login(request):
        origin = request.headers.get("origin")
        if origin and origin not in request.headers.get("host", ""):
            return JSONResponse({"error": "غير معروف"}, status_code=425)
        
        d = await body_request(request)
        if not secrets.compare_digest(d.get('password', ''), password):
            await asyncio.sleep(1)
            return JSONResponse({'error': 'خطأ كلمة السر'}, status_code=401)
        
        session_token = secrets.token_hex(32)
        sessions[session_token] = {"time": time.time(), "SESSION_SECONDS": SESSION_SECONDS}
        
        response = JSONResponse({"token": session_token})
        response.set_cookie(
            key='SESSION_COOKIE',
            value=session_token,
            max_age=SESSION_SECONDS,
            httponly=True,
            samesite='lax'
        )
        return response

    async def save(request):
        data = await body_request(request)
        secrets_data = data.pop('secrets', {})
        for k, v in secrets_data.items():
            store.set_secret(k, v)
        store.update(data)
        return JSONResponse({"status": "نجاح"})

    async def control(request):
        data = await body_request(request)
        action = data.get("action")
        engine.step_action(action)
        return JSONResponse({"status": "تم"})

    async def test_voice(request):
        role_param = request.query_params.get("role", "panel")
        role = role_param if role_param in ("stage", "studio") else "panel"
        queue = hub.connect(role)
        settings = store.settings()

        async def events():
            try:
                yield f"data: {json.dumps({'type': 'hello', 'settings': settings}, ensure_ascii=False)}\n\n"
                while True:
                    try:
                        msg = await asyncio.wait_for(queue.get(), 2)
                    except asyncio.TimeoutError:
                        msg = {"type": "status", **status()}
                    yield f"data: {json.dumps(msg, ensure_ascii=False)}\n\n"
                    if msg.get("type") == "replaced":
                        return
            except Exception:
                pass
            finally:
                hub.disconnect(queue)

        return StreamingResponse(events(), media_type="text/event-stream")

    async def health(request):
        return Response("OK: True")

    with contextlib.asynccontextmanager
    async def lifespan(app):
        yield
        await engine.stop()
        try:
            await tiktok.disconnect()
        except Exception:
            pass

    middleware = [
        Middleware(SecurityHeaders),
        Middleware(
            CORSMiddleware,
            allow_origins=["*"],
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )
    ]

    app = Starlette(
        lifespan=lifespan,
        middleware=middleware,
        routes=[
            Route("/api/health", health, methods=["POST"]),
            Route("/api/login", login, methods=["POST"]),
            Route("/api/state", endpoint),
            Route("/api/settings", save, methods=["POST"]),
            Route("/api/control", control, methods=["POST"]),
            Route("/api/demo-event", endpoint),
            Route("/api/test_ai", endpoint),
            Route("/api/test_voice", test_voice),
            Route("/api/spoken", endpoint, methods=["POST"]),
            Route("/api/audio", endpoint),
            Route("/api/stream", test_voice),
            Mount("/studio", StaticFiles(directory=STUDIO, html=True)) if STUDIO.exists() else None,
            Mount("/", StaticFiles(directory=FRONTEND, html=True))
        ]
    )

    app.state.engine = engine
    app.state.store = store
    return app
