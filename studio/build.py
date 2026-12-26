"""Builds the two self-contained pages (rawi.html, mustashar.html) from the sources here and ../frontend."""
import base64
from pathlib import Path

HERE = Path(__file__).parent
read = lambda p: (HERE / p).read_text(encoding="utf-8")
uri = lambda p: "data:image/jpeg;base64," + base64.b64encode((HERE / p).read_bytes()).decode()


def page(title, extra_css, stage, script):
    return f'''<!doctype html>
<html lang="ar" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title><style>
{read("studio.css")}{extra_css}</style></head><body>
<div id="stage">{stage}</div><p id="caption"></p>
<button id="gear" aria-label="الإعدادات">⚙</button><div id="panel" hidden></div>
<script type="module">
{script}
</script></body></html>
'''


backgrounds = "const BACKGROUNDS = {" + ",".join(f'{n}:"{uri(n + ".jpg")}"' for n in ("horror", "adventure", "stories", "info")) + "};\n"
(HERE / "rawi.html").write_text(page("راوي", "#scene{max-width:100vw;max-height:100dvh}\n", '<canvas id="scene"></canvas>',
                                     backgrounds + read("rawi.js") + read("studio.js")), encoding="utf-8")

avatar = read("../frontend/avatar.js")
avatar = avatar[avatar.index("function createAvatar"):]
old_css = "#tv{position:absolute;z-index:0;overflow:hidden;pointer-events:none;direction:ltr;background:#131722}\n" \
          "#tv .tradingview-widget-container{width:100%;height:100%}\n#scene{position:relative;z-index:1;width:100%;height:100%;display:block}\n" \
          "#stage{display:block}\n#credit{position:absolute;z-index:2;margin:0;font-size:8px;line-height:10px;color:#8d8170;text-decoration:none;direction:ltr}\n"
tv = read("../frontend/stage.js")
tv = tv[tv.index("function placeChart"):tv.index("loadChart();\nsetInterval")]
adapter = '''const avatar = createAvatar(document.getElementById("scene"), "''' + uri("../frontend/logo.jpg") + '''");
const CHAR = {
  id: "mustashar", name: "المستشار", canvas: null,
  persona: () => "أنت المستشار، روبوت متخصص في التداول والاستثمار وشركات التمويل. لا تختلق أسعاراً أو أخباراً، ولا تضمن ربحاً، ولا تعط توصية شراء أو بيع. إن سئلت عن السعر فأحل إلى الشارت خلفك.",
  task: topic => `الموضوع: ${topic || "اختر موضوعاً تعليمياً في التداول أو إدارة المخاطر"}.`,
  setAnim: a => avatar.setAnim(a), setMouth: v => avatar.setMouth(v), gesture: () => {},
};
'''
(HERE / "mustashar.html").write_text(page("المستشار", old_css, '<div id="tv"></div><canvas id="scene"></canvas><a id="credit" href="https://www.tradingview.com/" rel="noopener nofollow" target="_blank">TradingView</a>',
    'import * as THREE from "https://cdn.jsdelivr.net/npm/three@0.170.0/build/three.module.js";\n' + avatar + adapter + read("studio.js") +
    "const $tv = id => document.getElementById(id);\n" + tv.replace('$("', '$tv("') + "loadChart();\nsetInterval(placeChart, 500);\n"), encoding="utf-8")
home_stage = """<div class="home-stage">
  <h1>AN STREAMER AI</h1>
  <p class="home-sub">اختر الشخصية للبدء — نفس طريقة الإعداد والتسجيل من الهاتف (زر ⚙).</p>
  <div class="cards">
    <a class="card" href="mustashar.html">
      <strong>المستشار</strong>
      <span>روبوت ثلاثي الأبعاد في استوديو تداول مع شارت TradingView للذهب (XAUUSD فريم دقيقة).</span>
      <em>تسجيل الشاشة في الهاتف</em>
    </a>
    <a class="card" href="rawi.html">
      <strong>راوي</strong>
      <span>شخصية كرتونية بأربعة ديكورات: رعب، مغامرات، قصص، معلومات.</span>
      <em>تسجيل مباشر داخل الصفحة</em>
    </a>
  </div>
  <p class="home-note">مذيعان بالذكاء الاصطناعي · المحتوى تعليمي وليس توصية شراء أو بيع · لا تُدخل كلمة مرور TikTok أو OTP.</p>
  <p class="home-note"><a href="/">لوحة التحكم الرئيسية بالخادم</a></p>
</div>"""
(HERE / "index.html").write_text(page("AN STREAMER AI — اختيار الشخصية", "", home_stage, read("home.js")), encoding="utf-8")
print("built")
