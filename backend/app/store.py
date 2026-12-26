"""SQLite storage. API keys are encrypted at rest and never returned to the browser."""
import json, os, sqlite3, threading
from pathlib import Path
from cryptography.fernet import Fernet, InvalidToken

DEFAULTS = {
    "ai_provider": "demo", "ai_base_url": "https://api.openai.com/v1", "ai_model": "",
    "creativity": 0.6, "persona_extra": "", "max_ai_calls_per_hour": 120,
    "voice_provider": "browser", "voice_base_url": "https://api.openai.com/v1",
    "voice_model": "tts-1", "voice_name": "", "speech_rate": 1.0, "pitch": 1.0, "volume": 1.0,
    "title": "المستشار — مباشر", "episode_topic": "", "sentences_per_segment": 5,
    "replies_per_minute": 4, "pause_seconds": 1.0, "allow_interrupt": True,
    "tiktok_username": "", "background": "#14100d", "light": "#ffc25c",
}
SECRETS = ("ai_key", "voice_key", "tiktok_sign_key")


class Store:
    def __init__(self, data_dir):
        self.dir = Path(data_dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        key_file = self.dir / "master.key"
        key = os.getenv("MASTER_KEY")
        if not key:
            if not key_file.exists():
                fd = os.open(key_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                os.write(fd, Fernet.generate_key())
                os.close(fd)
            key = key_file.read_text()
        self._fernet = Fernet(key.strip())
        self._db = sqlite3.connect(self.dir / "app.db", check_same_thread=False)
        self._lock = threading.Lock()
        with self._lock, self._db:
            self._db.execute("CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT)")

    def _get(self, k):
        with self._lock:
            row = self._db.execute("SELECT v FROM kv WHERE k=?", (k,)).fetchone()
        return row[0] if row else None

    def _set(self, k, v):
        with self._lock, self._db:
            self._db.execute("INSERT OR REPLACE INTO kv VALUES (?,?)", (k, v))

    def settings(self):
        saved = json.loads(self._get("settings") or "{}")
        return {**DEFAULTS, **saved}

    def update(self, changes):
        """Validate and save. Unknown fields are rejected."""
        current = self.settings()
        clean = {}
        ranges = {"creativity": (0, 1), "speech_rate": (0.5, 2), "pitch": (0.5, 2),
                  "volume": (0, 1), "sentences_per_segment": (2, 12), "replies_per_minute": (1, 12),
                  "pause_seconds": (0, 10), "max_ai_calls_per_hour": (10, 1000)}
        for k, v in changes.items():
            if k not in DEFAULTS:
                raise ValueError(f"حقل غير معروف: {k}")
            kind = type(DEFAULTS[k])
            if kind is bool:
                if not isinstance(v, bool):
                    raise ValueError(k)
            elif kind in (int, float):
                v = kind(float(v))
                lo, hi = ranges[k]
                if not lo <= v <= hi:
                    raise ValueError(f"{k}: المجال من {lo} إلى {hi}")
            else:
                v = str(v).strip()[:1000]
                if k.endswith("_base_url") and not v.startswith("https://"):
                    raise ValueError("الرابط يجب أن يبدأ بـ https://")
            clean[k] = v
        if clean.get("ai_provider", current["ai_provider"]) not in ("demo", "openai", "anthropic"):
            raise ValueError("ai_provider")
        if clean.get("voice_provider", current["voice_provider"]) not in ("browser", "openai", "elevenlabs"):
            raise ValueError("voice_provider")
        # A stored key must not be sent to a new destination: drop it when the destination changes.
        for prefix, secret in (("ai", "ai_key"), ("voice", "voice_key")):
            for field in (f"{prefix}_provider", f"{prefix}_base_url"):
                if field in clean and clean[field] != current[field]:
                    self._set(secret, "")
        self._set("settings", json.dumps({**current, **clean}, ensure_ascii=False))
        return self.settings()

    def set_secret(self, name, value):
        if name not in SECRETS:
            raise ValueError(name)
        value = str(value).strip()[:500]
        self._set(name, self._fernet.encrypt(value.encode()).decode() if value else "")

    def secret(self, name):
        raw = self._get(name)
        if not raw:
            return os.getenv(name.upper(), "")
        try:
            return self._fernet.decrypt(raw.encode()).decode()
        except InvalidToken:
            return ""
