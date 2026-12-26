// Home page: choose Mustashar or Rawi with the same settings & recording sheet pattern.
const $ = id => document.getElementById(id);
const shared = {
  get(k) { try { return localStorage.getItem("shared_" + k); } catch { return null; } },
  set(k, v) { try { v ? localStorage.setItem("shared_" + k, v) : localStorage.removeItem("shared_" + k); } catch { /* storage blocked */ } },
};

$("panel").insertAdjacentHTML("beforeend", `
<small class="disclosure">مذيعان بالذكاء الاصطناعي · لا توصيات مالية · لا أسعار مختلقة</small>
<details open><summary>المفاتيح والصوت (مشتركة اختيارياً)</summary>
 <label>مفتاح DeepSeek<input id="dsKey" type="password" autocomplete="off"></label>
 <label>نموذج DeepSeek<select id="dsModel"><option>deepseek-flash</option><option>deepseek-v4-pro</option></select></label>
 <label>مفتاح ElevenLabs<input id="elKey" type="password" autocomplete="off"></label>
 <label>معرف الصوت (Voice ID)<input id="elVoice"></label>
 <label><input id="remember" type="checkbox">تذكر المفاتيح على هذا الجهاز</label>
 <small>المفاتيح لا تُكتب في أي ملف أو مستودع، وتُحفظ فقط في متصفحك إذا فعّلت التذكر.</small>
</details>
<details><summary>ربط الخادم (TikTok المباشر)</summary>
 <label>رابط الخادم<input id="serverUrl" placeholder="يُملأ تلقائياً عند الفتح من الخادم"></label>
 <label><input id="serverAuto" type="checkbox">اتصال تلقائي عند فتح الشخصية</label>
 <small>لقراءة التعليقات والهدايا فقط. لا تدخل كلمة مرور TikTok أو رمز OTP.</small>
</details>
<details><summary>التسجيل والبث من الهاتف</summary>
 <small><strong>راوي:</strong> يدعم التسجيل المباشر من داخل الإعدادات (زر «ابدأ التسجيل») بصيغة WebM أو MP4 حسب المتصفح.</small>
 <small><strong>المستشار:</strong> شارت TradingView لا يدخل في تسجيل الصفحة؛ استخدم «تسجيل الشاشة» أو مشاركة الشاشة في الهاتف مع «وضع البث».</small>
</details>
<div id="status"></div>`);

const KEYS = ["dsKey", "dsModel", "elKey", "elVoice"];
const defaultServer = location.protocol.startsWith("http") ? location.origin : "";
$("remember").checked = shared.get("remember") === "1";
KEYS.forEach(k => { const v = shared.get(k); if (v) $(k).value = v; });
$("serverUrl").value = shared.get("serverUrl") || defaultServer;
$("serverAuto").checked = shared.get("serverAuto") === "1";

const persist = () => {
  const on = $("remember").checked;
  shared.set("remember", on ? "1" : "");
  KEYS.forEach(k => shared.set(k, on ? $(k).value.trim() : ""));
  shared.set("serverUrl", $("serverUrl").value.trim());
  shared.set("serverAuto", $("serverAuto").checked ? "1" : "");
  $("status").textContent = "تم حفظ التفضيلات على هذا الجهاز";
};
[...KEYS, "remember", "serverUrl", "serverAuto"].forEach(k => $(k).addEventListener("change", persist));

$("gear").onclick = () => { $("panel").hidden = !$("panel").hidden; };
$("stage").onclick = e => { if (!e.target.closest("a")) $("panel").hidden = true; };
