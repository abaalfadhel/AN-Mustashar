import httpx
from .config import settings

class VoiceError(RuntimeError):
    pass

async def synthesize(text: str) -> bytes:
    if not settings.elevenlabs_api_key:
        raise VoiceError("ElevenLabs API key is not configured")
    if not text.strip() or len(text) > 4000:
        raise VoiceError("Text must contain 1–4000 characters")

    url = f"https://api.elevenlabs.io/v1/text-to-speech/{settings.elevenlabs_voice_id}"
    headers = {
        "xi-api-key": settings.elevenlabs_api_key,
        "accept": "audio/mpeg",
        "content-type": "application/json"
    }
    payload = {
        "text": text,
        "model_id": settings.elevenlabs_model_id,
        "voice_settings": {"stability": 0.5, "similarity_boost": 0.75}
    }
    async with httpx.AsyncClient(timeout=60.0) as client:
        response = await client.post(url, headers=headers, json=payload)
        if response.status_code >= 400:
            raise VoiceError(f"ElevenLabs request failed ({response.status_code})")
        return response.content
