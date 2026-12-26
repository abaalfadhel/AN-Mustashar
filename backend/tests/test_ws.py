"""API/WebSocket auth tests (need requirements.txt installed)."""
import sys, unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _env  # noqa: E402,F401  (before any app import)
try:
    from fastapi.testclient import TestClient
    from starlette.websockets import WebSocketDisconnect
except ImportError:
    TestClient = None

@unittest.skipIf(TestClient is None, "fastapi not installed")
class WsAuthTests(unittest.TestCase):
    def setUp(self):
        from app.main import app
        self.client = TestClient(app)

    def _rejected(self, hello, code, headers=None):
        with self.assertRaises(WebSocketDisconnect) as caught:
            with self.client.websocket_connect("/ws/sessions/nope", headers=headers or {}) as ws:
                ws.send_json(hello); ws.receive_json()
        self.assertEqual(caught.exception.code, code)

    def test_bad_controller_token(self):
        self._rejected({"role": "controller", "token": "wrong"}, 4401)

    def test_display_without_credentials(self):
        self._rejected({"role": "display"}, 4403)

    def test_foreign_origin(self):
        self._rejected({"role": "display"}, 4403, {"origin": "https://evil.example"})

    def test_backup_requires_owner(self):
        self.assertIn(self.client.get("/api/v1/backup").status_code, (401, 503))


@unittest.skipIf(TestClient is None, "fastapi not installed")
class DualScreenFlowTests(unittest.TestCase):
    def setUp(self):
        from app import main
        from app.db import Database
        self.main = main
        main.db = Database(":memory:")
        main.request_windows.clear()
        self.auth = {"Authorization": "Bearer " + _env.os.environ["OWNER_ACCESS_TOKEN"]}
        for name, value in (("generate_reply", "فقرة"), ("synthesize", b"ID3")):
            p = patch("app.main." + name, new=AsyncMock(return_value=value))
            p.start(); self.addCleanup(p.stop)

    def until(self, ws, kind, **match):
        for _ in range(30):
            msg = ws.receive_json()
            if msg["type"] == kind and all(msg.get(k) == v for k, v in match.items()):
                return msg
        self.fail("missing " + kind)

    def test_settings_interrupt_resume_and_revoke(self):
        with TestClient(self.main.app) as client:
            sid = client.post("/api/v1/sessions", json={}, headers=self.auth).json()["id"]
            code = client.post(f"/api/v1/sessions/{sid}/pair-code", headers=self.auth).json()["pair_code"]
            url = f"/ws/sessions/{sid}"
            with client.websocket_connect(url) as phone, client.websocket_connect(url) as tablet:
                phone.send_json({"role": "display", "pair_code": code})
                paired = self.until(phone, "paired")
                self.until(phone, "connected")
                tablet.send_json({"role": "controller", "token": _env.os.environ["OWNER_ACCESS_TOKEN"]})
                self.until(tablet, "connected")

                tablet.send_json({"command": "settings", "settings": {"aspect_ratio": "16:9"}})
                self.assertEqual(self.until(phone, "settings")["settings"]["aspect_ratio"], "16:9")

                tablet.send_json({"command": "autopilot_start"})
                text = self.until(phone, "speech")["text"]
                tablet.send_json({"command": "pause"})
                self.until(phone, "control", action="pause")
                tablet.send_json({"command": "resume"})
                self.assertEqual(self.until(phone, "speech")["text"], text)
                tablet.send_json({"command": "display_cmd", "action": "stop_audio"})
                self.until(phone, "control", action="stop_audio")
                tablet.send_json({"command": "resume"})
                self.assertEqual(self.until(phone, "speech")["text"], text)
                tablet.send_json({"command": "pause"})
                self.until(phone, "control", action="pause")

                r = client.post(f"/api/v1/devices/{paired['device_id']}/revoke", headers=self.auth)
                self.assertEqual(r.status_code, 200)
            with self.assertRaises(WebSocketDisconnect) as caught:
                with client.websocket_connect(url) as again:
                    again.send_json({"role": "display", "device_token": paired["device_token"]})
                    again.receive_json()
            self.assertEqual(caught.exception.code, 4403)
