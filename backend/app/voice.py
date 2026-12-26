"""ElevenLabs TTS service with Arabic financial pronunciation normalization and safe chunking."""
from __future__ import annotations

import re

import httpx

from .config import get_provider, redact_secrets


class VoiceError(RuntimeError):
    pass


FINANCIAL_TERM_MAP: list[tuple[str, str]] = [
    (r"\bXAUUSD\b", "الذهب مقابل الدولار"),
    (r"\bXAU/USD\b", "الذهب مقابل الدولار"),
    (r"\bEURUSD\b", "اليورو مقابل الدولار"),
    (r"\bEUR/USD\b", "اليورو مقابل الدولار"),
    (r"\bGBPUSD\b", "الجنيه الإسترليني مقابل الدولار"),
    (r"\bGBP/USD\b", "الجنيه الإسترليني مقابل الدولار"),
    (r"\bUSDJPY\b", "الدولار مقابل الين"),
    (r"\bDXY\b", "مؤشر الدولار"),
    (r"\bProp\s*Firms?\b", "شركات التمويل"),
    (r"\bFunding\s*Accounts?\b", "حسابات التمويل"),
    (r"\bDrawdown\b", "التراجع"),
    (r"\bStop\s*Loss\b", "وقف الخسارة"),
    (r"\bTake\s*Profit\b", "جني الأرباح"),
    (r"\bRisk\s*Management\b", "إدارة المخاطر"),
    (r"\bForex\b", "الفوركس"),
    (r"\bRSI\b", "مؤشر آر إس آي"),
    (r"\bMACD\b", "مؤشر الماكد"),
    (r"\bNFP\b", "بيانات الوظائف الأمريكية"),
    (r"\bCPI\b", "مؤشر التضخم"),
    (r"\bFOMC\b", "الاحتياطي الفيدرالي"),
    (r"\bOTP\b", "رمز التحقق"),
    (r"\bAPI\b", "واجهة البرمجة"),
    (r"\bAN-Mustashar\b", "المستشار"),
]


def normalize_for_arabic_tts(text: str) -> str:
    """Improve pronunciation of financial acronyms, percentages, and whitespace for Arabic TTS."""
    out = (text or "").strip()
    for pattern, replacement in FINANCIAL_TERM_MAP:
        out = re.sub(pattern, replacement, out, flags=re.IGNORECASE)
    out = out.replace("%", " بالمئة ")
    out = re.sub(r"\s+", " ", out).strip()
    return out


def chunk_text_for_tts(text: str, max_chars: int = 380) -> list[str]:
    """Split long speech text cleanly on Arabic/Latin sentence boundaries."""
    clean = normalize_for_arabic_tts(text)
    if not clean:
        return []
    if len(clean) <= max_chars:
        return [clean]

    sentences = re.split(r"(?<=[.!؟،؛])\s+", clean)
    chunks: list[str] = []
    current = ""
    for sentence in sentences:
        s = sentence.strip()
        if not s:
            continue
        if len(s) > max_chars:
            words = s.split()
            for w in words:
                if len(current) + len(w) + 1 <= max_chars:
                    current = (current + " " + w).strip()
                else:
                    if current:
                        chunks.append(current)
                    current = w
        elif len(current) + len(s) + 1 <= max_chars:
            current = (current + " " + s).strip()
        else:
            if current:
                chunks.append(current)
            current = s
    if current:
        chunks.append(current)
    return chunks


async def synthesize(
    text: str,
    *,
    stability: float = 0.5,
    similarity_boost: float = 0.75,
    speed: float = 1.0,
) -> bytes:
    """Generate MP3 audio from ElevenLabs without exposing API keys."""
    api_key = get_provider("elevenlabs_api_key")
    voice_id = get_provider("elevenlabs_voice_id") or "dtZya8QgrkOnEbmiQOmI"
    model_id = get_provider("elevenlabs_model_id") or "eleven_multilingual_v2"

    if not api_key:
        raise VoiceError("مفتاح ElevenLabs غير مضبوط. أضفه من لوحة المالك (تبويب مفاتيح API) أو من متغيرات البيئة.")

    normalized = normalize_for_arabic_tts(text)
    if not normalized or len(normalized) > 4000:
        raise VoiceError("يجب أن يحتوي النص على 1 إلى 4000 حرف.")

    stability = max(0.0, min(1.0, float(stability)))
    similarity_boost = max(0.0, min(1.0, float(similarity_boost)))
    speed = max(0.7, min(1.2, float(speed)))

    url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}"
    headers = {
        "xi-api-key": api_key,
        "accept": "audio/mpeg",
        "content-type": "application/json",
    }
    payload = {
        "text": normalized,
        "model_id": model_id,
        "voice_settings": {
            "stability": stability,
            "similarity_boost": similarity_boost,
            "speed": speed,
        },
    }

    try:
        async with httpx.AsyncClient(timeout=45.0) as client:
            response = await client.post(url, headers=headers, json=payload)
    except httpx.TimeoutException as exc:
        raise VoiceError("انتهت مهلة الاتصال بخدمة ElevenLabs.") from exc
    except httpx.RequestError as exc:
        raise VoiceError(redact_secrets(f"تعذر الاتصال بخدمة ElevenLabs: {type(exc).__name__}")) from exc

    if response.status_code == 401:
        raise VoiceError("مفتاح ElevenLabs غير صالح.")
    if response.status_code == 429:
        raise VoiceError("تم تجاوز الحصة أو حد الطلبات لدى ElevenLabs.")
    if response.status_code >= 400:
        # Keep provider diagnostics useful while ensuring credentials are never exposed.
        try:
            error_data = response.json()
            detail = error_data.get("detail", error_data) if isinstance(error_data, dict) else error_data
            if isinstance(detail, dict):
                message = detail.get("message") or detail.get("detail") or detail.get("status") or str(detail)
                message = str(message)
                status = detail.get("status")
                if status and str(status) not in message:
                    message = f"{status}: {message}"
            else:
                message = str(detail)
        except (ValueError, TypeError):
            message = response.text or "لم تُرجع الخدمة تفاصيل إضافية."

        message = redact_secrets(message)
        message = re.sub(r"[\r\n\t]+", " ", message).strip()
        message = message[:500] if message else "لم تُرجع الخدمة تفاصيل إضافية."
        raise VoiceError(
            f"فشل توليد الصوت من ElevenLabs (HTTP {response.status_code}). "
            f"تفاصيل آمنة من المزود: {message}"
        )
    if not response.content:
        raise VoiceError("أعاد ElevenLabs ملف صوت فارغاً.")
    return response.content
