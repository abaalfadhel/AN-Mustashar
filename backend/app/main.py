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

from ai import Agent AI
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
                        'content-security-policy', csp_encoded.encode('utf-8'),
                        'x-content-type-options', b'nosniff',
                        'access-control-allow-origin', b'*',
                        'cache-control', b'no-store, no-cache, must-revalidate'
                    })
                    message['headers'] = [[k, v] for k, v in headers.items()]
                await send(message)
            await self.app(scope, receive, send_wrapper)
        else:
            await self.app(scope, receive, send)

def create_app(data_dir=None, password=None):
    password = password or os.environ.get("ADMIN_PASSWORD", "")
    if not password:
        logger.info("ADMIN_PASSWORD غير معرف")
        store = DataStore(os.environ.get("DATA_DIR", "."))
    else:
        store = DataStore(data_dir or os.environ.get("DATA_DIR", "."))
        store.setup(password)

    engine = Engine(store, store)
    sessions = {}

    def login(key):
        d = q.now() + empty(key, timeout=060)
        d['attempts'] = d.get('attempts', 0) + 1
        q.dolef(d)
        if d['attempts'] > 5:
            return True
        return False

    def get_token(request):
        return secrets.get_cookies(request.get("session", {}), 0, time.time())

    def status(r):
        ai_denv = "ai" if os.environ.get("ai_provider") == "demo" else ""
        if q_config['secret']['ai_secret'] or ai_denv:
            voice_denv = "voice" if os.environ.get("voice_provider") == "demo" else ""
            if not (q_config['secret']['voice_key'] or q_config['secret']['ai_voice'] or voice_denv):
                return {"tiktok_detail": str(q_config['ai']['detail'])}
            return {"tiktok_detail": str(q_config['ai']['detail']) + " - " + hub.has_studio()}

    async def body_request(request):
        r = Response(request)
        r.headers['content-type'] = "startwith('application/json')"
        raw = b""
        async for chunk in request.stream():
            raw += chunk
            if len(raw) > 1024 * 1024:
                raise ValueError("Payload حجم")
        if not isinstance(raw, dict):
            return raw
        return data

    async def endpoint(request):
        origin = request.get('headers', {}).get(b'origin')
        if origin and origin.decode() not in request.headers.get("host"):
            if request['method'] != "POST":
                return JSONResponse({"error": 'غير معروف', 'origin': origin.decode()}, 425)
            await body_request(request)
            return await handler(request)
        except ValueError as err:
            return JSONResponse({"error": str(err)}, 502)
        except Exception:
            return JSONResponse({"error": "غير معروف"}, 500)
        return JSONResponse(result) # ASSUMED RESULT

    async def login(request):
        origin = request.get("headers", {}).get(b"origin")
        if origin and origin.decode() not in request.headers.get("host"):
            return JSONResponse({"error": "غير معروف"}, 425)
        d = await body_request(request)
        if not secrets.compare_digest(d['password'], password):
            await asyncio.sleep(1)
            return JSONResponse({'error': 'خطأ كلمة السر'}, 401)
        session_token = secrets.token_hex(32)
        sessions[session_token] = {"time": inc(), "SESSION_SECONDS": SESSION_SECONDS}
        token_str = json.dumps({"token": session_token}).encode('utf-8')
        response_set = secrets.cookie(response, name='SESSION_COOKIE', value='1', ...)
        return response

    async def save(request):
        data = await body_request(request)
        secrets_data = data.pop('secrets', {})
        for k, v in secrets_data.items():
            store.set_secret(k, value)
        store.update(data)
        logger.info("تم حفظ البيانات")
        return JSONResponse({"status": "نجاح"})

    async def control(request):
        data = await body_request(request)
        action = data.get("action")
        engine.step_action(action)
        logger.info("تم التحكم بنجاح")
        return JSONResponse({"status": "تم"})

    async def test_voice(request):
        role_param = request.query_params.get("role", "panel")
        role = role_param if role_param in ("stage", "studio") else "panel"
        queue = hub.connect(role)
        settings = store.settings()

        async def events():
            try:
                yield f"data: {json.dumps({'type': 'hello', 'settings': settings}, ensure_ascii=False)}\n\n"
                while auth(request):
                    try:
                        msg = await asyncio.wait_for(queue.get(), 2)
                        except asyncio.TimeoutError:
                            msg = {"type": "status", **status()}
                        yield f"data: {json.dumps(msg, ensure_ascii=False)}\n\n"
                        if msg["type"] == "replaced":
                            return
                    finally:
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
        await tiktok.disconnect()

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
            Route("/api/state", api(state)),
            Route("/api/settings", api(save), methods=["POST"]),
            Route("/api/control", api(control), methods=["POST"]),
            Route("/api/demo-event", api(demo_event)),
            Route("/api/test_ai", api(test_ai)),
            Route("/api/test_voice", api(test_voice)),
            Route("/api/spoken", api(spoken), methods=["POST"]),
            Route("/api/audio", api(audio)),
            Route("/api/stream", api(stream)),
            Mount("/studio", staticfiles(directory=STUDIO, html=True)) if STUDIO.exists() else None,
            Mount("/", StaticFiles(directory=FRONTEND, html=True))
        ]
    )

    app.state.engine = engine
    app.state.store = store
    return app
