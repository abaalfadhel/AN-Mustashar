"""Encryption at rest for provider keys, plus input validation."""
import base64, hashlib, os
from urllib.parse import urlsplit
from cryptography.fernet import Fernet, InvalidToken

PREFIX = "enc:v1:"

def _box():
    raw = os.getenv("ENCRYPTION_KEY", "")
    if len(raw) < 32:
        raise RuntimeError("ENCRYPTION_KEY (32+ chars) is not configured")
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(raw.encode()).digest()))

def encrypt(value):
    return PREFIX + _box().encrypt(value.encode()).decode()

def decrypt(value):
    if not value.startswith(PREFIX):
        return value  # legacy plaintext, re-encrypted at startup
    try:
        return _box().decrypt(value[len(PREFIX):].encode()).decode()
    except (InvalidToken, RuntimeError):
        return ""  # wrong or missing key: treat as not configured

def valid_ratio(w, h):
    return all(type(x) is int and 1 <= x <= 100 for x in (w, h)) and 0.25 <= w / h <= 4

def valid_deepseek_url(url):
    if not url.isascii() or any(c <= " " or c == "\\" for c in url):
        return False
    try:
        u = urlsplit(url)
    except ValueError:
        return False
    return (u.scheme == "https" and u.netloc.lower() in ("api.deepseek.com", "api.deepseek.com:443")
            and not u.query and not u.fragment)
