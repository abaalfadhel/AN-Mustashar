import asyncio
import pytest
from backend.app.ai import AI
from backend.app.classify import classify, QUESTION
from backend.app.engine import Engine
from backend.app.hub import Hub
from backend.app.store import Store


def test_classification():
    assert classify("شلون أحسب اللوت بالذهب؟") == QUESTION
    assert classify("هلو شباب") is None
    assert classify("كيف الذهب؟ ادخلوا https://x.y") is None


def test_secrets_encrypted_and_dropped_on_destination_change(tmp_path):
    s = Store(tmp_path)
    s.set_secret("ai_key", "sk-very-secret")
    assert b"sk-very-secret" not in (tmp_path / "app.db").read_bytes()
    assert s.secret("ai_key") == "sk-very-secret"
    s.update({"ai_base_url": "https://other.example/v1"})
    assert s.secret("ai_key") == ""


def test_bad_settings_rejected(tmp_path):
    s = Store(tmp_path)
    for bad in ({"speech_rate": 9}, {"ai_base_url": "http://x"}, {"nope": 1}):
        with pytest.raises(ValueError):
            s.update(bad)


def make(tmp_path, spoken, delay=0.01):
    """Engine with a fake stage that records sentences and detects overlap."""
    store, hub = Store(tmp_path), Hub()
    store.update({"pause_seconds": 0})
    engine = Engine(store, AI(store), hub)
    hub.connect("stage")
    active = []

    def publish(message, stage=False):
        if message["type"] != "speak":
            return
        assert not active, "two utterances at once"
        active.append(1)
        spoken.append((message["kind"], message["text"]))

        def finish():
            active.clear()
            engine.done(message["id"])
        asyncio.get_running_loop().call_later(delay, finish)
    hub.publish = publish
    return engine


def test_interrupt_then_resume_at_same_sentence(tmp_path):
    spoken = []

    async def run():
        e = make(tmp_path, spoken)
        await e.step()                       # prepare segment
        parts = list(e.segment)
        await e.step()                       # sentence 1
        e.add_event("comment", "علي", "كيف أحدد وقف الخسارة؟")
        await e.step()                       # answer + resume
        await e.step()                       # sentence 2
        assert spoken[0][1] == parts[0]
        assert spoken[-1] == ("segment", parts[1])
        assert [k for k, _ in spoken].count("reply") == 3
        assert spoken[-2][0] == "resume"
    asyncio.run(run())


def test_greeting_waits_and_rate_limit(tmp_path):
    spoken = []

    async def run():
        e = make(tmp_path, spoken)
        await e.step()
        e.add_event("follow", "سارة")
        await e.step()
        assert spoken[-1][0] == "segment"    # greeting does not interrupt
        e.store.update({"replies_per_minute": 1})
        e.add_event("gift", "a", "Rose")
        e.add_event("gift", "b", "Rose")
        await e.step()
        await e.step()
        assert e.stats["answers"] == 1
    asyncio.run(run())


def test_keeps_talking_and_emergency_stop(tmp_path):
    spoken = []

    async def run():
        e = make(tmp_path, spoken, delay=0.001)
        e.start()
        await asyncio.sleep(0.5)
        assert len(spoken) > 16              # passed all demo segments and continued
        e.add_event("gift", "a", "Rose")
        await e.stop(emergency=True)
        count = len(spoken)
        await asyncio.sleep(0.05)
        assert len(spoken) == count and not e.queue
    asyncio.run(run())


def test_provider_failure_is_reported_without_key(tmp_path):
    store = Store(tmp_path)
    store.update({"ai_provider": "openai"})
    with pytest.raises(RuntimeError) as info:
        AI(store).reply("a", "b")
    assert "API" in str(info.value)
