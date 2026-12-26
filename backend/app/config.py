"""Central configuration and secret redaction for AN-Mustashar AI v4 (Control + Recording screens)."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Any

try:
    from pydantic_settings import BaseSettings, SettingsConfigDict
    _HAS_PYDANTIC_SETTINGS = True
except ImportError:
    _HAS_PYDANTIC_SETTINGS = False


def _resolve_db_path(database_url: str, fallback: str = "an_mustashar.sqlite3") -> str:
    val = (database_url or "").strip()
    if not val:
        return fallback
    if val.startswith("sqlite:///"):
        return val[len("sqlite:///"):] or fallback
    if val.startswith("sqlite://"):
        return val[len("sqlite://"):] or fallback
    return val


if _HAS_PYDANTIC_SETTINGS:
    class Settings(BaseSettings):
        model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

        app_name: str = "AN-Mustashar AI Studio API"
        environment: str = "development"
        api_prefix: str = "/api/v1"
        allowed_origins: str = "https://abaalfadhel.github.io"

        owner_access_token: str = ""

        gemini_api_key: str = ""
        gemini_model: str = "gemini-3.8-flash"

        deepseek_api_key: str = ""
        deepseek_base_url: str = "https://api.deepseek.com"
        deepseek_model: str = "deepseek-chat"

        elevenlabs_api_key: str = ""
        elevenlabs_voice_id: str = "dtZya8QgrkOnEbmiQOmI"
        elevenlabs_model_id: str = "eleven_multilingual_v2"

        public_api_base_url: str = ""
        public_display_url: str = "https://abaalfadhel.github.io/AN-Mustashar/display.html"

        database_url: str = ""
        db_path: str = "an_mustashar.sqlite3"

        tiktok_mode: str = "disconnected"
        tiktok_webhook_secret: str = ""

        max_input_chars: int = 2500
        max_output_tokens: int = 450
        request_timeout_seconds: float = 35.0
        rate_limit_per_minute: int = 60
        pair_code_ttl_seconds: int = 300
        device_token_ttl_seconds: int = 86400 * 7

        @property
        def cors_origins(self) -> list[str]:
            return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]

        @property
        def effective_db_path(self) -> str:
            return _resolve_db_path(self.database_url, self.db_path) if self.database_url else self.db_path
else:
    @dataclass
    class Settings:
        app_name: str = "AN-Mustashar AI Studio API"
        environment: str = os.getenv("ENVIRONMENT", "development")
        api_prefix: str = "/api/v1"
        allowed_origins: str = os.getenv("ALLOWED_ORIGINS", "https://abaalfadhel.github.io")

        owner_access_token: str = os.getenv("OWNER_ACCESS_TOKEN", "")

        gemini_api_key: str = os.getenv("GEMINI_API_KEY", "")
        gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")

        deepseek_api_key: str = os.getenv("DEEPSEEK_API_KEY", "")
        deepseek_base_url: str = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
        deepseek_model: str = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")

        elevenlabs_api_key: str = os.getenv("ELEVENLABS_API_KEY", "")
        elevenlabs_voice_id: str = os.getenv("ELEVENLABS_VOICE_ID", "dtZya8QgrkOnEbmiQOmI")
        elevenlabs_model_id: str = os.getenv("ELEVENLABS_MODEL_ID", "eleven_multilingual_v2")

        public_api_base_url: str = os.getenv("PUBLIC_API_BASE_URL", "")
        public_display_url: str = os.getenv(
            "PUBLIC_DISPLAY_URL", "https://abaalfadhel.github.io/AN-Mustashar/display.html"
        )

        database_url: str = os.getenv("DATABASE_URL", "")
        db_path: str = os.getenv("DB_PATH", "an_mustashar.sqlite3")

        tiktok_mode: str = os.getenv("TIKTOK_MODE", "disconnected")
        tiktok_webhook_secret: str = os.getenv("TIKTOK_WEBHOOK_SECRET", "")

        max_input_chars: int = int(os.getenv("MAX_INPUT_CHARS", "2500") or 2500)
        max_output_tokens: int = int(os.getenv("MAX_OUTPUT_TOKENS", "450") or 450)
        request_timeout_seconds: float = float(os.getenv("REQUEST_TIMEOUT_SECONDS", "35.0") or 35.0)
        rate_limit_per_minute: int = int(os.getenv("RATE_LIMIT_PER_MINUTE", "60") or 60)
        pair_code_ttl_seconds: int = int(os.getenv("PAIR_CODE_TTL_SECONDS", "300") or 300)
        device_token_ttl_seconds: int = int(os.getenv("DEVICE_TOKEN_TTL_SECONDS", str(86400 * 7)) or 86400 * 7)

        @property
        def cors_origins(self) -> list[str]:
            return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]

        @property
        def effective_db_path(self) -> str:
            return _resolve_db_path(self.database_url, self.db_path) if self.database_url else self.db_path


settings = Settings()
_EXTRA_SECRETS: set[str] = set()


def get_provider(key: str, default: str = "") -> str:
    val = getattr(settings, key, None)
    if val is not None and str(val).strip():
        return str(val).strip()
    return default


def register_runtime_secret(value: str) -> None:
    if value and len(value) >= 8:
        _EXTRA_SECRETS.add(value)


def redact_secrets(text: Any) -> str:
    s = str(text or "")
    candidates = {
        settings.owner_access_token,
        settings.deepseek_api_key,
        settings.gemini_api_key,
        settings.elevenlabs_api_key,
        settings.tiktok_webhook_secret,
        *_EXTRA_SECRETS,
    }
    for secret in candidates:
        if secret and len(secret) >= 6:
            s = s.replace(secret, "[REDACTED]")
    s = re.sub(r"Bearer\s+[A-Za-z0-9\-._~+/]+=*", "Bearer [REDACTED]", s, flags=re.IGNORECASE)
    s = re.sub(r"sk-[A-Za-z0-9]{12,}", "sk-[REDACTED]", s)
    return s
