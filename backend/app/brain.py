import httpx
from .config import settings
from .policies import SYSTEM_POLICY

class BrainError(RuntimeError):
    pass

async def generate_reply(message: str, *, context: str = "", mode: str = "reply") -> str:
    if not settings.deepseek_api_key:
        raise BrainError("DeepSeek API key is not configured")

    task = {
        "reply": "أجب عن تعليق المتابع بإجابة مباشرة ومناسبة للبث.",
        "segment": "اكتب فقرة بث أصلية ومفيدة مدتها نحو دقيقة عن الموضوع المحدد.",
        "welcome": "رحّب بالمتابع ترحيباً طبيعياً قصيراً دون مبالغة.",
        "thanks": "اشكر الداعم أو صاحب الهدية باحترام وبعبارة قصيرة."
    }.get(mode, "أجب بإيجاز.")

    payload = {
        "model": settings.deepseek_model,
        "messages": [
            {"role": "system", "content": SYSTEM_POLICY + "\nالمهمة الحالية: " + task},
            {"role": "system", "content": "سياق الجلسة المسموح: " + (context[:1500] or "لا يوجد")},
            {"role": "user", "content": message[:settings.max_input_chars]}
        ],
        "temperature": 0.65,
        "max_tokens": settings.max_output_tokens,
        "stream": False
    }
    headers = {"Authorization": f"Bearer {settings.deepseek_api_key}", "Content-Type": "application/json"}
    async with httpx.AsyncClient(timeout=settings.request_timeout_seconds) as client:
        response = await client.post(settings.deepseek_base_url.rstrip("/") + "/chat/completions", headers=headers, json=payload)
        if response.status_code >= 400:
            raise BrainError(f"DeepSeek request failed ({response.status_code})")
        data = response.json()
    try:
        text = data["choices"][0]["message"]["content"].strip()
    except (KeyError, IndexError, TypeError, AttributeError):
        raise BrainError("Unexpected response from DeepSeek")
    if not text:
        raise BrainError("DeepSeek returned an empty response")
    return text
