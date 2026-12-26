"""Stdlib checks on the static frontend and URL validation."""
import re, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _env  # noqa: E402,F401
from app.security import valid_deepseek_url

ROOT = Path(__file__).resolve().parents[2]

class StaticTests(unittest.TestCase):
    def test_local_links_exist_and_are_relative(self):
        for page in ROOT.glob("*.html"):
            for link in re.findall(r'(?:href|src)="(\.?/[^"$]*)"', page.read_text("utf-8")):
                self.assertTrue(link.startswith("./"), link)
                self.assertTrue((ROOT / link).exists(), link)

    def test_owner_token_not_persisted(self):
        for call in re.findall(r"(?:local|session)Storage\.setItem\([^;]*", (ROOT / "control.html").read_text("utf-8")):
            self.assertNotIn("oken", call)

    def test_deepseek_url(self):
        for ok in ("https://api.deepseek.com", "https://api.deepseek.com/v1", "https://API.deepseek.com:443"):
            self.assertTrue(valid_deepseek_url(ok), ok)
        for bad in ("http://api.deepseek.com", "https://api.deepseek.com.evil.com", "https://api.deepseek.com@evil.com",
                    "https://evil.com/api.deepseek.com", "https://api.deepseek.com\\@evil.com", "https://api.deepseek.com:8443"):
            self.assertFalse(valid_deepseek_url(bad), bad)
