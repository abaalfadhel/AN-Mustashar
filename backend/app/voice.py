"""Server-side TTS. Returns MP3 bytes, or None when the browser should speak."""
import re
import requests


def synthesize(store, text):
    s = store.settings()
    provider = s["voice_provider"]
    if provider == "browser":
        return None
    key = store.secret("voice_key")
    if not key or not s["voice_name"]:
        raise RuntimeError("أدخل مفتاح الصوت واسم/معرف الصوت")
    if provider == "openai":
        r = requests.post(s["voice_base_url"].rstrip("/") + "/audio/speech", timeout=45,
                          allow_redirects=False, headers={"Authorization": f"Bearer {key}"},
                          json={"model": s["voice_model"], "voice": s["voice_name"], "input": text,
                                "speed": s["speech_rate"]})
    else:
        if not re.fullmatch(r"[A-Za-z0-9]+", s["voice_name"]):
            raise RuntimeError("معرف صوت ElevenLabs غير صالح")
        r = requests.post(f"https://api.elevenlabs.io/v1/text-to-speech/{s['voice_name']}", timeout=45,
                          allow_redirects=False, headers={"xi-api-key": key},
                          json={"text": text, "model_id": "eleven_multilingual_v2"})
    if r.status_code != 200:
        raise RuntimeError(f"مزود الصوت أرجع الرمز {r.status_code}")
    return r.content
