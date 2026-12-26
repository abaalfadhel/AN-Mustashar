"""SQLite WAL persistence layer for AN-Mustashar AI v3.

Stores unified broadcast sessions, single-use replay-protected pairing codes,
revocable device tokens for iPhone reconnects, settings, masked provider overrides,
topics, banned words, and broadcast event logs.
"""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import sqlite3
import threading
import time
from typing import Any

from .config import register_runtime_secret
from .security import decrypt, encrypt, valid_ratio

ALLOWED_PROVIDER_KEYS = {
    "deepseek_api_key",
    "deepseek_base_url",
    "deepseek_model",
    "elevenlabs_api_key",
    "elevenlabs_voice_id",
    "elevenlabs_model_id",
    "public_api_base_url",
    "public_display_url",
    "tiktok_webhook_secret",
}

DEFAULT_SETTINGS: dict[str, Any] = {
    "dialect": "ar_msa",
    "tv_symbol": "OANDA:XAUUSD",
    "ticker_text": "بث تعليمي مباشر على تيك توك — لا نقدم توصيات مالية أو وعود أرباح",
    "aspect_ratio": "9:16",
    "custom_ratio_w": 9,
    "custom_ratio_h": 16,
    "safe_area": True,
    "lighting_preset": "studio_blue",
    "voice_speed": 1.0,
    "voice_volume": 1.0,
    "low_perf": False,
    "autopilot_interval_sec": 3,
    "welcome_enabled": True,
    "gift_thanks_enabled": True,
    "current_animation": "idle",
    "camera_zoom": "normal",
    "muted": False,
    "ticker_visible": True,
}

DEFAULT_TOPICS = [
    ("إدارة المخاطر في التداول", "اشرح مفهوم إدارة المخاطر وحجم الصفقة بأسلوب تعليمي واضح دون أي توصية مالية."),
    ("قراءة سوق الذهب XAUUSD", "قدّم فكرة تعليمية عامة عن العوامل التي تؤثر على حركة الذهب دون اختراع أسعار حالية."),
    ("شركات التمويل Prop Firms", "اشرح قواعد التراجع اليومي والالتزام في شركات التمويل بشكل محايد."),
    ("التحليل الفني والأساسي", "قارن بإيجاز بين دور التحليل الفني والأساسي في بناء خطة تعليمية."),
]


def _hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def mask_secret(val: str) -> str:
    if not val:
        return ""
    if len(val) <= 6:
        return "*" * len(val)
    return f"{val[:3]}••••{val[-4:]}"


class Database:
    def __init__(self, path: str = "an_mustashar.sqlite3"):
        self.path = path
        self._lock = threading.RLock()
        if path != ":memory:":
            parent = os.path.dirname(os.path.abspath(path))
            if parent and not os.path.exists(parent):
                os.makedirs(parent, exist_ok=True)
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def _init_schema(self) -> None:
        with self._lock:
            cur = self._conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL;")
            cur.execute("PRAGMA foreign_keys=ON;")
            cur.executescript(
                """
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value_json TEXT NOT NULL,
                    updated_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS providers (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS topics (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    prompt TEXT NOT NULL DEFAULT '',
                    enabled INTEGER NOT NULL DEFAULT 1,
                    sort_order INTEGER NOT NULL DEFAULT 0,
                    created_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS banned_words (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    phrase TEXT NOT NULL UNIQUE,
                    created_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS sessions (
                    id TEXT PRIMARY KEY,
                    status TEXT NOT NULL DEFAULT 'active',
                    autopilot INTEGER NOT NULL DEFAULT 0,
                    current_topic TEXT NOT NULL DEFAULT '',
                    last_topic_index INTEGER NOT NULL DEFAULT 0,
                    language TEXT NOT NULL DEFAULT 'ar',
                    current_animation TEXT NOT NULL DEFAULT 'idle',
                    source TEXT NOT NULL DEFAULT 'control',
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS pair_codes (
                    code_hash TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    label TEXT NOT NULL DEFAULT 'شاشة التسجيل',
                    expires_at INTEGER NOT NULL,
                    used_at INTEGER,
                    created_at INTEGER NOT NULL,
                    FOREIGN KEY(session_id) REFERENCES sessions(id) ON DELETE CASCADE
                );
                CREATE TABLE IF NOT EXISTS devices (
                    id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    label TEXT NOT NULL,
                    token_hash TEXT NOT NULL UNIQUE,
                    connected INTEGER NOT NULL DEFAULT 0,
                    expires_at INTEGER NOT NULL,
                    revoked_at INTEGER,
                    last_seen_at INTEGER NOT NULL,
                    created_at INTEGER NOT NULL,
                    FOREIGN KEY(session_id) REFERENCES sessions(id) ON DELETE CASCADE
                );
                CREATE TABLE IF NOT EXISTS events_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT,
                    kind TEXT NOT NULL,
                    source TEXT NOT NULL,
                    message TEXT NOT NULL,
                    meta_json TEXT NOT NULL DEFAULT '{}',
                    created_at INTEGER NOT NULL
                );
                """
            )
            now = int(time.time())
            for k, v in DEFAULT_SETTINGS.items():
                cur.execute(
                    "INSERT OR IGNORE INTO settings (key, value_json, updated_at) VALUES (?, ?, ?)",
                    (k, json.dumps(v, ensure_ascii=False), now),
                )
            cur.execute("SELECT COUNT(*) FROM topics")
            if cur.fetchone()[0] == 0:
                for i, (title, prompt) in enumerate(DEFAULT_TOPICS):
                    cur.execute(
                        "INSERT INTO topics (title, prompt, enabled, sort_order, created_at) VALUES (?, ?, 1, ?, ?)",
                        (title, prompt, i, now),
                    )
            self._conn.commit()

    # ---------- Settings ----------
    def get_settings(self) -> dict[str, Any]:
        with self._lock:
            out = dict(DEFAULT_SETTINGS)
            for row in self._conn.execute("SELECT key, value_json FROM settings"):
                try:
                    out[row["key"]] = json.loads(row["value_json"])
                except Exception:
                    pass
            return out

    def update_settings(self, patch: dict[str, Any]) -> dict[str, Any]:
        now = int(time.time())
        with self._lock:
            for k, v in patch.items():
                self._conn.execute(
                    """
                    INSERT INTO settings (key, value_json, updated_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at
                    """,
                    (k, json.dumps(v, ensure_ascii=False), now),
                )
            self._conn.commit()
        return self.get_settings()

    # ---------- Provider overrides ----------
    def set_provider_value(self, key: str, value: str) -> None:
        if key not in ALLOWED_PROVIDER_KEYS:
            raise ValueError(f"Unsupported provider key: {key}")
        clean = (value or "").strip()
        if not clean:
            self.delete_provider_value(key)
            return
        if "key" in key or "token" in key or "secret" in key:
            register_runtime_secret(clean)
        now = int(time.time())
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO providers (key, value, updated_at) VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
                """,
                (key, encrypt(clean) if key.endswith(("key","secret")) else clean, now),
            )
            self._conn.commit()

    def get_provider_value(self, key: str) -> str | None:
        with self._lock:
            row = self._conn.execute("SELECT value FROM providers WHERE key = ?", (key,)).fetchone()
            return decrypt(row["value"]) if row else None

    def delete_provider_value(self, key: str) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM providers WHERE key = ?", (key,))
            self._conn.commit()

    def list_provider_overrides(self) -> dict[str, str]:
        with self._lock:
            return {r["key"]: decrypt(r["value"]) for r in self._conn.execute("SELECT key, value FROM providers")}

    def encrypt_legacy(self) -> None:
        with self._lock:
            rows = self._conn.execute("SELECT key, value FROM providers").fetchall()
        for r in rows:
            if r["key"].endswith(("key", "secret")) and not r["value"].startswith("enc:"):
                self.set_provider_value(r["key"], r["value"])

    # ---------- Backup (never includes keys, devices or sessions) ----------
    def export_backup(self) -> dict[str, Any]:
        return {"version": 1, "settings": self.get_settings(), "topics": self.list_topics(),
                "banned_words": [w["phrase"] for w in self.list_banned_words()]}

    def import_backup(self, data: dict[str, Any]) -> None:
        if not isinstance(data, dict) or data.get("version") != 1:
            raise ValueError("unsupported backup")
        st, topics, words = data.get("settings"), data.get("topics"), data.get("banned_words", [])
        if not (isinstance(st, dict) and isinstance(topics, list) and isinstance(words, list) and len(topics) <= 200 and len(words) <= 500):
            raise ValueError("invalid backup")
        if not all(isinstance(t, dict) and isinstance(t.get("title"), str) and 0 < len(t["title"]) <= 120 for t in topics):
            raise ValueError("invalid topics")
        clean = {k: v for k, v in st.items() if k in DEFAULT_SETTINGS and type(v) in (type(DEFAULT_SETTINGS[k]), int) and len(str(v)) <= 500}
        if not valid_ratio(clean.get("custom_ratio_w", 9), clean.get("custom_ratio_h", 16)):
            raise ValueError("invalid ratio")
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM topics")
            for i, t in enumerate(topics):
                self._conn.execute("INSERT INTO topics (title, prompt, enabled, sort_order, created_at) VALUES (?,?,?,?,0)",
                                   (t["title"], str(t.get("prompt", ""))[:600], int(bool(t.get("enabled", True))), i))
            for w in words:
                self._conn.execute("INSERT OR IGNORE INTO banned_words (phrase, created_at) VALUES (?,0)", (str(w)[:120],))
        self.update_settings(clean)

    # ---------- Topics ----------
    def list_topics(self, enabled_only: bool = False) -> list[dict[str, Any]]:
        with self._lock:
            q = "SELECT id, title, prompt, enabled, sort_order FROM topics"
            if enabled_only:
                q += " WHERE enabled = 1"
            q += " ORDER BY sort_order ASC, id ASC"
            return [
                {
                    "id": r["id"],
                    "title": r["title"],
                    "prompt": r["prompt"],
                    "enabled": bool(r["enabled"]),
                    "sort_order": r["sort_order"],
                }
                for r in self._conn.execute(q)
            ]

    def add_topic(self, title: str, prompt: str = "") -> dict[str, Any]:
        now = int(time.time())
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO topics (title, prompt, enabled, sort_order, created_at) VALUES (?, ?, 1, 99, ?)",
                (title.strip(), (prompt or title).strip(), now),
            )
            self._conn.commit()
            return {"id": cur.lastrowid, "title": title.strip(), "prompt": (prompt or title).strip(), "enabled": True}

    def delete_topic(self, topic_id: int) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM topics WHERE id = ?", (topic_id,))
            self._conn.commit()
            return cur.rowcount > 0

    # ---------- Banned words ----------
    def list_banned_words(self) -> list[dict[str, Any]]:
        with self._lock:
            return [
                {"id": r["id"], "phrase": r["phrase"]}
                for r in self._conn.execute("SELECT id, phrase FROM banned_words ORDER BY id DESC")
            ]

    def add_banned_word(self, phrase: str) -> dict[str, Any]:
        clean = phrase.strip()
        now = int(time.time())
        with self._lock:
            cur = self._conn.execute(
                "INSERT OR IGNORE INTO banned_words (phrase, created_at) VALUES (?, ?)",
                (clean, now),
            )
            self._conn.commit()
            row = self._conn.execute("SELECT id, phrase FROM banned_words WHERE phrase = ?", (clean,)).fetchone()
            return {"id": row["id"], "phrase": row["phrase"]}

    def delete_banned_word(self, word_id: int) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM banned_words WHERE id = ?", (word_id,))
            self._conn.commit()
            return cur.rowcount > 0

    # ---------- Unified Sessions ----------
    def create_session(self, source: str = "control", language: str = "ar") -> dict[str, Any]:
        now = int(time.time())
        sid = secrets.token_urlsafe(12)
        with self._lock:
            # Mark older active sessions as superseded so there is always ONE canonical active session
            self._conn.execute(
                "UPDATE sessions SET status = 'stopped', autopilot = 0, updated_at = ? WHERE status = 'active'",
                (now,),
            )
            self._conn.execute(
                """
                INSERT INTO sessions (id, status, autopilot, current_topic, last_topic_index, language, current_animation, source, created_at, updated_at)
                VALUES (?, 'active', 0, '', 0, ?, 'idle', ?, ?, ?)
                """,
                (sid, language, source, now, now),
            )
            self._conn.commit()
        return self.get_session(sid)  # type: ignore[return-value]

    def get_session(self, session_id: str) -> dict[str, Any] | None:
        with self._lock:
            r = self._conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
            if not r:
                return None
            return {
                "id": r["id"],
                "session_id": r["id"],
                "status": r["status"],
                "autopilot": bool(r["autopilot"]),
                "current_topic": r["current_topic"],
                "last_topic_index": r["last_topic_index"],
                "language": r["language"],
                "current_animation": r["current_animation"],
                "source": r["source"],
                "created_at": r["created_at"],
                "updated_at": r["updated_at"],
            }

    def get_active_session(self) -> dict[str, Any] | None:
        with self._lock:
            r = self._conn.execute(
                "SELECT id FROM sessions WHERE status = 'active' ORDER BY updated_at DESC LIMIT 1"
            ).fetchone()
            return self.get_session(r["id"]) if r else None

    def get_or_create_active_session(self, source: str = "system") -> dict[str, Any]:
        active = self.get_active_session()
        if active:
            return active
        return self.create_session(source=source)

    def update_session(self, session_id: str, **fields: Any) -> dict[str, Any] | None:
        allowed = {"status", "autopilot", "current_topic", "last_topic_index", "current_animation"}
        updates = {k: (int(v) if k == "autopilot" else v) for k, v in fields.items() if k in allowed}
        if not updates:
            return self.get_session(session_id)
        updates["updated_at"] = int(time.time())
        cols = ", ".join(f"{k} = ?" for k in updates)
        vals = list(updates.values()) + [session_id]
        with self._lock:
            self._conn.execute(f"UPDATE sessions SET {cols} WHERE id = ?", vals)
            self._conn.commit()
        return self.get_session(session_id)

    # ---------- Single-use replay-protected Pairing Codes ----------
    def create_pair_code(self, session_id: str, ttl_seconds: int = 300, label: str = "شاشة التسجيل") -> dict[str, Any]:
        now = int(time.time())
        # Human-friendly 8-char code (high entropy enough for 5-min TTL + rate limit)
        raw = secrets.token_urlsafe(6).replace("-", "X").replace("_", "Y")[:8].upper()
        expires_at = now + ttl_seconds
        with self._lock:
            self._conn.execute(
                "INSERT INTO pair_codes (code_hash, session_id, label, expires_at, used_at, created_at) VALUES (?, ?, ?, ?, NULL, ?)",
                (_hash_token(raw), session_id, label, expires_at, now),
            )
            self._conn.commit()
        return {"pair_code": raw, "session_id": session_id, "expires_at": expires_at, "expires_in": ttl_seconds}

    def redeem_pair_code(self, raw_code: str, session_id: str, device_ttl_seconds: int = 86400 * 7) -> dict[str, Any] | None:
        """Atomically redeem a single-use pairing code and issue a scoped revocable device_token."""
        clean = (raw_code or "").strip().upper()
        if not clean:
            return None
        code_hash = _hash_token(clean)
        now = int(time.time())
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM pair_codes WHERE code_hash = ? AND session_id = ?",
                (code_hash, session_id),
            ).fetchone()
            if not row:
                return None
            if row["used_at"] is not None:
                return None  # Replay blocked
            if row["expires_at"] < now:
                return None  # Expired
            self._conn.execute("UPDATE pair_codes SET used_at = ? WHERE code_hash = ?", (now, code_hash))
            device_id = secrets.token_urlsafe(8)
            raw_device_token = secrets.token_urlsafe(32)
            expires_at = now + device_ttl_seconds
            self._conn.execute(
                """
                INSERT INTO devices (id, session_id, role, label, token_hash, connected, expires_at, revoked_at, last_seen_at, created_at)
                VALUES (?, ?, 'display', ?, ?, 1, ?, NULL, ?, ?)
                """,
                (device_id, session_id, row["label"], _hash_token(raw_device_token), expires_at, now, now),
            )
            self._conn.commit()
            return {
                "device_id": device_id,
                "device_token": raw_device_token,
                "session_id": session_id,
                "expires_at": expires_at,
                "label": row["label"],
            }

    # ---------- Paired Devices ----------
    def verify_device_token(self, raw_token: str, session_id: str | None = None) -> dict[str, Any] | None:
        clean = (raw_token or "").strip()
        if not clean:
            return None
        now = int(time.time())
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM devices WHERE token_hash = ? AND revoked_at IS NULL AND expires_at >= ?",
                (_hash_token(clean), now),
            ).fetchone()
            if not row:
                return None
            if session_id and row["session_id"] != session_id:
                return None
            self._conn.execute("UPDATE devices SET last_seen_at = ? WHERE id = ?", (now, row["id"]))
            self._conn.commit()
            return {
                "id": row["id"],
                "session_id": row["session_id"],
                "role": row["role"],
                "label": row["label"],
                "connected": bool(row["connected"]),
                "expires_at": row["expires_at"],
                "last_seen_at": now,
            }

    def set_device_connected(self, device_id: str, connected: bool) -> None:
        now = int(time.time())
        with self._lock:
            self._conn.execute(
                "UPDATE devices SET connected = ?, last_seen_at = ? WHERE id = ?",
                (1 if connected else 0, now, device_id),
            )
            self._conn.commit()

    def list_devices(self, session_id: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            if session_id:
                rows = self._conn.execute(
                    "SELECT id, session_id, role, label, connected, expires_at, revoked_at, last_seen_at, created_at FROM devices WHERE session_id = ? ORDER BY created_at DESC",
                    (session_id,),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT id, session_id, role, label, connected, expires_at, revoked_at, last_seen_at, created_at FROM devices ORDER BY created_at DESC LIMIT 50"
                ).fetchall()
            return [
                {
                    "id": r["id"],
                    "session_id": r["session_id"],
                    "role": r["role"],
                    "label": r["label"],
                    "connected": bool(r["connected"]),
                    "expires_at": r["expires_at"],
                    "revoked": r["revoked_at"] is not None,
                    "last_seen_at": r["last_seen_at"],
                    "created_at": r["created_at"],
                }
                for r in rows
            ]

    def revoke_device(self, device_id: str) -> bool:
        now = int(time.time())
        with self._lock:
            cur = self._conn.execute(
                "UPDATE devices SET revoked_at = ?, connected = 0 WHERE id = ? AND revoked_at IS NULL",
                (now, device_id),
            )
            self._conn.commit()
            return cur.rowcount > 0

    # ---------- Event Log ----------
    def log_event(self, kind: str, source: str, message: str, session_id: str | None = None, meta: dict[str, Any] | None = None) -> None:
        now = int(time.time())
        with self._lock:
            self._conn.execute(
                "INSERT INTO events_log (session_id, kind, source, message, meta_json, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (session_id, kind, source, message[:800], json.dumps(meta or {}, ensure_ascii=False)[:1500], now),
            )
            # Keep log bounded to latest 500 entries
            self._conn.execute(
                "DELETE FROM events_log WHERE id NOT IN (SELECT id FROM events_log ORDER BY id DESC LIMIT 500)"
            )
            self._conn.commit()

    def list_events(self, limit: int = 50, session_id: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            if session_id:
                rows = self._conn.execute(
                    "SELECT id, session_id, kind, source, message, meta_json, created_at FROM events_log WHERE session_id = ? ORDER BY id DESC LIMIT ?",
                    (session_id, limit),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT id, session_id, kind, source, message, meta_json, created_at FROM events_log ORDER BY id DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            out = []
            for r in rows:
                try:
                    meta = json.loads(r["meta_json"])
                except Exception:
                    meta = {}
                out.append({
                    "id": r["id"],
                    "session_id": r["session_id"],
                    "kind": r["kind"],
                    "source": r["source"],
                    "message": r["message"],
                    "meta": meta,
                    "created_at": r["created_at"],
                })
            return out
