"""Imported first by every test module, so settings never depend on file order."""
import os, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
_TMP = tempfile.TemporaryDirectory()
os.environ.update(
    DATABASE_URL="sqlite:///" + os.path.join(_TMP.name, "test.sqlite3"),
    OWNER_ACCESS_TOKEN="owner-test-token-very-secure-9876543210",
    ENCRYPTION_KEY="unit-test-only-key-" + "x" * 24,
    DEEPSEEK_API_KEY="sk-test-dummy-deepseek-not-real-000000",
    ELEVENLABS_API_KEY="el-test-dummy-elevenlabs-not-real-0000",
    ALLOWED_ORIGINS="https://abaalfadhel.github.io",
    ENVIRONMENT="testing", RATE_LIMIT_PER_MINUTE="60", TIKTOK_MODE="disconnected",
)
