# AN-Mustashar AI Studio v4.1.0

`control.html` للتابلت (تحكم كامل) و `display.html` للآيفون (عرض وصوت فقط).

## التشغيل محلياً
```bash
cd backend
pip install -r requirements.txt
cp .env.example .env    # املأ القيم
# للتجربة محلياً أضف في .env:  ALLOWED_ORIGINS=http://localhost:5500
uvicorn app.main:app --port 8000
# في نافذة ثانية من جذر المشروع:
python3 -m http.server 5500
```

## متغيرات البيئة
| المتغير | الوظيفة |
|---|---|
| `OWNER_ACCESS_TOKEN` | رمز دخول لوحة التحكم (32 حرفاً عشوائياً أو أكثر) |
| `ENCRYPTION_KEY` | يشفّر المفاتيح المحفوظة من اللوحة (32+). تغييره يبطلها |
| `DEEPSEEK_API_KEY`, `ELEVENLABS_API_KEY` | مفاتيح الخدمات |
| `ALLOWED_ORIGINS` | مثل `https://abaalfadhel.github.io` |
| `PUBLIC_DISPLAY_URL`, `DATABASE_URL`, `ELEVENLABS_VOICE_ID` | انظر `.env.example` |

## النشر
1. ارفع المشروع إلى مستودع `AN-Mustashar` (الفرع `main`).
2. GitHub: Settings ← Pages ← Source = GitHub Actions.
3. Render: New ← Blueprint، اختر المستودع، ثم أدخل الأسرار.
4. افتح `control.html`، أدخل رابط Render ورمز المالك، ثم ولّد رابط الربط للآيفون.

## حدود Render المجاني
القرص **غير دائم**: قاعدة SQLite تُمسح عند إعادة النشر أو التشغيل أو بعد سكون الخدمة.
- ضع المفاتيح في Environment وليس في اللوحة.
- نزّل نسخة احتياطية من «الإعدادات» بعد كل تعديل، واستعدها عند الحاجة.
- النسخة تشمل الإعدادات والمواضيع والكلمات المحظورة فقط. بعد المسح يلزم ربط الآيفون من جديد.
- الخدمة تنام عند الخمول، وأول طلب بعدها يتأخر.

## الاختبارات
`cd backend && python3 -m unittest discover -s tests -v`
