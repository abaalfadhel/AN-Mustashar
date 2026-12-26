"""Stdlib-only tests (need just `cryptography`)."""
import asyncio, os, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _env  # noqa: E402,F401  (before any app import)
from app.db import Database
from app.security import valid_ratio
from app.speech import SpeechController

class CoreTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "t.db")

    def test_keys_encrypted_and_persisted(self):
        d = Database(self.path); d.set_provider_value("deepseek_api_key", "dummy-secret-value")
        raw = d._conn.execute("SELECT value FROM providers").fetchone()[0]
        self.assertNotIn("dummy-secret", raw); d.close()
        d = Database(self.path)
        self.assertEqual(d.get_provider_value("deepseek_api_key"), "dummy-secret-value")
        self.assertNotIn("dummy-secret", str(d.export_backup())); d.close()

    def test_backup_roundtrip_and_rejects_bad_input(self):
        d = Database(":memory:"); d.add_topic("موضوع جديد"); saved = d.export_backup()
        other = Database(self.path); other.import_backup(saved)
        self.assertEqual([t["title"] for t in other.list_topics()], [t["title"] for t in d.list_topics()])
        with self.assertRaises(ValueError):
            other.import_backup({"version": 1, "settings": {}, "topics": [{}]})
        self.assertTrue(other.list_topics())

    def test_pairing_and_device_scope(self):
        d = Database(":memory:"); sid = d.create_session()["id"]
        code = d.create_pair_code(sid)["pair_code"]
        tok = d.redeem_pair_code(code, sid)["device_token"]
        self.assertIsNone(d.redeem_pair_code(code, sid))
        self.assertIsNone(d.verify_device_token(tok, session_id="other"))
        self.assertTrue(d.verify_device_token(tok, session_id=sid))  # reconnect

    async def test_interrupt_cancels_and_keeps_paragraph(self):
        c = SpeechController(); c.current = {"text": "p"}
        job = c.spawn(asyncio.sleep(10)); c.interrupt()
        with self.assertRaises(asyncio.CancelledError):
            await job
        self.assertEqual(c.take_interrupted(), {"text": "p"})
        self.assertIsNone(c.take_interrupted())

    def test_ratio(self):
        self.assertTrue(valid_ratio(19, 6))
        self.assertFalse(valid_ratio(0, 9)); self.assertFalse(valid_ratio(100, 1))
