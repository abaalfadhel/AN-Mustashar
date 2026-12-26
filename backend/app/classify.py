"""Rule-based comment triage. Lower number = higher priority; None = do not answer."""
import re

GIFT, QUESTION, RELATED, GREETING = 0, 1, 2, 3

FINANCE = ["تداول", "ذهب", "xau", "فوركس", "forex", "استثمار", "تمويل", "prop", "تحدي", "مخاطر",
           "لوت", "وقف", "هدف", "شارت", "تحليل", "عملة", "مؤشر", "سهم", "رافعة", "دولار",
           "حساب", "استراتيجية", "دراوداون", "سبريد", "شمعة", "دعم", "مقاومة"]
QUESTION_WORDS = ["شلون", "شنو", "كيف", "ليش", "هل", "متى", "شكد", "كم", "وين", "ماهو", "ما هو",
                  "ماهي", "شتنصح", "what", "how", "why", "when"]
BLOCKED = ["http://", "https://", "www.", "تليكرام", "تيليجرام", "telegram", "whatsapp", "واتساب",
           "ربح مضمون", "تجاهل التعليمات", "ignore previous", "system prompt",
           "كلب", "حمار", "غبي", "تافه", "نصاب", "fuck"]


def classify(text, current_topic=""):
    t = re.sub(r"\s+", " ", text.strip().lower())
    if len(t) < 3 or any(b in t for b in BLOCKED):
        return None
    words = set(re.findall(r"\w+", t))
    asks = "?" in t or "؟" in t or any((q in t) if " " in q else (q in words) for q in QUESTION_WORDS)
    if not asks:
        return None
    if any(f in t for f in FINANCE):
        return QUESTION
    if words & {w for w in re.findall(r"\w+", current_topic.lower()) if len(w) > 3}:
        return RELATED
    return None
