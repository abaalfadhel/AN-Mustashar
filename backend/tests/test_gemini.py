"""Gemini provider tests using a mocked HTTP response."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _env  # noqa: E402,F401

from app import brain
from app.config import settings


class FakeResponse:
    status_code = 200

    @staticmethod
    def json():
        return {
            "candidates": [{
                "content": {"parts": [{"text": "مرحباً بك في الاستوديو."}]}
            }]
        }


class FakeClient:
    last_call = None

    def __init__(self, *args, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def post(self, url, *, headers, json):
        FakeClient.last_call = (url, headers, json)
        return FakeResponse()


class GeminiProviderTests(unittest.IsolatedAsyncioTestCase):
    async def test_gemini_is_used_when_key_is_configured(self):
        with patch.object(settings, "gemini_api_key", "test-gemini-secret"), \
             patch.object(settings, "gemini_model", "gemini-3.8-flash"), \
             patch("app.brain.httpx.AsyncClient", FakeClient):
            result = await brain.generate_reply("عرّفنا بإدارة المخاطر")

        self.assertIn("مرحباً", result)
        url, headers, payload = FakeClient.last_call
        self.assertIn("/models/gemini-3.8-flash:generateContent", url)
        self.assertEqual(headers["x-goog-api-key"], "test-gemini-secret")
        self.assertEqual(payload["contents"][0]["role"], "user")
        self.assertIn("systemInstruction", payload)


if __name__ == "__main__":
    unittest.main()
