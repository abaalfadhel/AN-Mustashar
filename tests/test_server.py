"""Real uvicorn server, real HTTP, real Chrome."""
import shutil, socket, threading, time
import pytest, requests, uvicorn
from backend.app.main import create_app

PASSWORD = "test-password-123"


@pytest.fixture()
def server(tmp_path, monkeypatch):
    monkeypatch.setenv("COOKIE_SECURE", "0")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    srv = uvicorn.Server(uvicorn.Config(create_app(tmp_path, PASSWORD), port=port, log_level="error",
                                        timeout_graceful_shutdown=1))
    thread = threading.Thread(target=srv.run, daemon=True)
    thread.start()
    while not srv.started:
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    srv.should_exit = True
    thread.join(10)


def login(url):
    s = requests.Session()
    assert s.post(url + "/api/login", json={"password": PASSWORD}).status_code == 200
    return s


def test_auth_secrets_and_origin(server):
    assert requests.get(server + "/api/state").status_code == 401
    s = login(server)
    assert s.post(server + "/api/settings", json={"secrets": {"ai_key": "sk-hidden-value"}}).ok
    state = s.get(server + "/api/state")
    assert "sk-hidden-value" not in state.text and state.json()["keys"]["ai_key"]
    r = s.post(server + "/api/control", json={"action": "start"}, headers={"origin": "https://evil.example"})
    assert r.status_code == 403


def test_login_rate_limit(server):
    codes = [requests.post(server + "/api/login", json={"password": "x"}).status_code for _ in range(7)]
    assert codes[-1] == 429


def _find_browser():
    return shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chromium-browser")


@pytest.mark.skipif(not _find_browser(), reason="needs Chrome or Chromium")
def test_browser_flow(server):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=_find_browser())
        page = browser.new_context(viewport={"width": 390, "height": 844}).new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(server)
        page.fill("input[type=password]", PASSWORD)
        page.click("text=دخول")
        page.wait_for_selector("text=تشغيل")
        stage = page.context.new_page()
        stage.on("pageerror", lambda e: errors.append(str(e)))
        stage.goto(server + "/stage.html")
        stage.click("#begin")
        page.click("text=تشغيل")
        from playwright.sync_api import expect
        subtitle = stage.locator("#subtitle")
        expect(subtitle).to_contain_text("تجريبية", timeout=15000)
        first = subtitle.inner_text()
        expect(subtitle).not_to_have_text(first, timeout=30000)
        page.click("text=طوارئ")
        page.screenshot(path="/tmp/panel.png")
        stage.screenshot(path="/tmp/stage.png")
        assert not errors, errors
        browser.close()


def test_studio_mount_and_events_stream(server):
    # Studio pages are served and TradingView credit remains visible in mustashar.html
    for path in ("/studio/", "/studio/index.html", "/studio/rawi.html", "/studio/mustashar.html"):
        r = requests.get(server + path)
        assert r.status_code == 200, path
        assert "connect-src 'self' https://api.deepseek.com https://api.elevenlabs.io" in r.headers.get("content-security-policy", "")
    mustashar = requests.get(server + "/studio/mustashar.html").text
    assert "https://www.tradingview.com/" in mustashar and "TradingView" in mustashar

    # Authenticated studio SSE stream receives live gift and comment events
    import json
    s = login(server)
    with s.get(server + "/api/stream?role=studio", stream=True, timeout=10) as stream:
        assert stream.status_code == 200
        lines = stream.iter_lines(decode_unicode=True)
        hello = next(l for l in lines if l and l.startswith("data: "))
        assert json.loads(hello[6:])["type"] == "hello"

        assert s.post(server + "/api/demo-event", json={"kind": "comment", "user": "أحمد", "text": "ما هو وقف الخسارة؟"}).ok
        assert s.post(server + "/api/demo-event", json={"kind": "gift", "user": "نور", "text": "وردة"}).ok

        seen = []
        for l in lines:
            if not l or not l.startswith("data: "):
                continue
            ev = json.loads(l[6:])
            if ev.get("type") == "log":
                seen.append((ev["kind"], ev["user"], ev["text"]))
            if len(seen) >= 2:
                break
        assert ("comment", "أحمد", "ما هو وقف الخسارة؟") in seen
        assert ("gift", "نور", "وردة") in seen
