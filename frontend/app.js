const root = document.getElementById("root");
const h = (tag, props = {}, ...kids) => {
  const el = Object.assign(document.createElement(tag), props);
  el.append(...kids.filter(k => k != null));
  return el;
};
async function api(path, data) {
  const r = await fetch(path, data === undefined ? {} :
    { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(data) });
  const out = await r.json();
  if (r.status === 401 && path !== "/api/login") { login(); throw new Error(out.error); }
  if (!r.ok) throw new Error(out.error);
  return out;
}
const toast = text => { const t = h("div", { className: "toast", textContent: text }); document.body.append(t); setTimeout(() => t.remove(), 4000); };
const button = (label, fn, cls = "") => h("button", { textContent: label, className: cls, onclick: () => Promise.resolve(fn()).catch(e => toast(e.message)) });

function login() {
  const input = h("input", { type: "password", placeholder: "كلمة مرور لوحة التحكم (ليست كلمة مرور TikTok)", autocomplete: "current-password" });
  root.replaceChildren(h("section", {}, h("h1", { textContent: "AN STREAMER AI" }), input,
    button("دخول", async () => { await api("/api/login", { password: input.value }); init(); })));
}

const FIELDS = {
  persona: [["persona_extra", "إضافات على شخصية المستشار", "textarea"], ["episode_topic", "موضوع الحلقة"], ["title", "عنوان البث"]],
  ai: [["ai_provider", "المزود", ["demo", "openai", "anthropic"]], ["ai_base_url", "الرابط (للمتوافقين مع OpenAI)"], ["ai_model", "اسم النموذج"], ["secret:ai_key", "مفتاح API"], ["creativity", "الإبداع (0 إلى 1، لا يُرسل لـ Anthropic)", "number"], ["max_ai_calls_per_hour", "حد الطلبات في الساعة", "number"]],
  voice: [["voice_provider", "المزود", ["browser", "openai", "elevenlabs"]], ["voice_base_url", "الرابط (OpenAI)"], ["voice_model", "نموذج الصوت (OpenAI)"], ["voice_name", "اسم أو معرف الصوت"], ["secret:voice_key", "مفتاح الصوت"], ["speech_rate", "السرعة (0.5 إلى 2)", "number"], ["pitch", "النبرة (صوت المتصفح)", "number"], ["volume", "مستوى الصوت (0 إلى 1)", "number"]],
  tiktok: [["tiktok_username", "اسم مستخدم TikTok بدون كلمة مرور"], ["secret:tiktok_sign_key", "مفتاح Euler Stream (اختياري)"]],
  broadcast: [["sentences_per_segment", "جمل كل فقرة", "number"], ["replies_per_minute", "أقصى ردود في الدقيقة", "number"], ["pause_seconds", "الصمت بين الجمل (ثوان)", "number"], ["allow_interrupt", "السماح بالمقاطعة", "checkbox"], ["background", "لون الخلفية", "color"], ["light", "لون الإضاءة", "color"]],
};

function form(group, state) {
  const inputs = {};
  const rows = FIELDS[group].map(([key, label, type]) => {
    const secret = key.startsWith("secret:");
    let input;
    if (Array.isArray(type)) input = h("select", {}, ...type.map(o => h("option", { value: o, textContent: o })));
    else if (type === "textarea") input = h("textarea", {});
    else input = h("input", { type: secret ? "password" : type || "text", step: "any" });
    if (secret) input.placeholder = state.keys[key.slice(7)] ? "محفوظ — اتركه فارغاً للإبقاء" : "غير مُدخل";
    else if (type === "checkbox") input.checked = state.settings[key];
    else input.value = state.settings[key];
    inputs[key] = input;
    return h("label", {}, label, input);
  });
  const save = async () => {
    const data = {}, secrets = {};
    for (const [key, el] of Object.entries(inputs)) {
      if (key.startsWith("secret:")) secrets[key.slice(7)] = el.value;
      else {
        const value = el.type === "checkbox" ? el.checked : el.value;
        if (String(value) !== String(state.settings[key])) data[key] = value;
      }
    }
    await api("/api/settings", { ...data, secrets });
    toast("تم الحفظ"); await init();
  };
  return h("div", {}, ...rows, button("حفظ", save));
}

const control = action => async () => { render(await api("/api/control", { action })); };
const test = kind => async () => { const r = await api(`/api/test/${kind}`, {}); toast((r.real ? "✅ " : "ℹ️ ") + r.text); };

let statusBox, logBox;
function render(s) {
  const rows = [["النظام", s.running ? "يعمل" : "متوقف"], ["الذكاء", s.ai], ["الصوت", s.voice], ["TikTok", s.tiktok],
    ["صفحة المسرح", s.stage ? "Connected" : "Not Connected"], ["استوديو راوي/المستشار", s.studio ? "Connected" : "Not Connected"], ["الموضوع", s.topic || "—"], ["التعليقات", s.comments],
    ["الإجابات", s.answers], ["الهدايا", s.gifts], ["بالانتظار", s.queue], ["المدة", `${Math.floor(s.uptime / 60)}:${String(s.uptime % 60).padStart(2, "0")}`]];
  statusBox.replaceChildren(...rows.map(([k, v]) => h("div", { className: "stat" }, h("small", { textContent: k }), h("b", { textContent: v }))),
    s.error ? h("p", { className: "error", textContent: s.error }) : "",
    s.tiktok_detail ? h("p", { textContent: s.tiktok_detail }) : "");
}
const NAMES = { comment: "تعليق", gift: "هدية", follow: "متابع", answer: "رد", error: "خطأ" };
const addLog = e => { logBox.prepend(h("li", { textContent: `${e.demo ? "[تجريبي] " : ""}${NAMES[e.kind]} — ${e.user}: ${e.text}` })); while (logBox.children.length > 100) logBox.lastChild.remove(); };

let source;
async function init() {
  const state = await api("/api/state");
  statusBox = h("div", { className: "grid" }); logBox = h("ul");
  const user = h("input", { placeholder: "اسم المشاهد" }), text = h("input", { placeholder: "نص التعليق أو اسم الهدية" });
  const send = kind => async () => { await api("/api/demo-event", { kind, user: user.value, text: text.value }); };
  const section = (title, ...kids) => h("details", {}, h("summary", { textContent: title }), ...kids);
  root.replaceChildren(
    h("h1", { textContent: "AN STREAMER AI — المستشار" }),
    h("section", {}, statusBox,
      button("▶ تشغيل", control("start")), button("⏸ إيقاف", control("stop")), button("🛑 طوارئ", control("emergency"), "danger"),
      h("a", { href: "stage.html", target: "_blank", textContent: "فتح المسرح 9:16 (المذيع والصوت)" }),
      h("a", { href: "/studio/", target: "_blank", textContent: "فتح استوديو الشخصيات (راوي والمستشار)" })),
    section("١. المستشار وشخصيته", form("persona", state)),
    section("٢. الذكاء الاصطناعي", h("p", { textContent: "المفتاح من لوحة المطورين لدى OpenAI أو Anthropic أو مزود متوافق (خدمة مدفوعة غالباً). احفظ ثم اختبر. تغيير المزود أو الرابط يمسح المفتاح المحفوظ." }), form("ai", state), button("اختبار الذكاء", test("ai"))),
    section("٣. الصوت", h("p", { textContent: "browser مجاني وجودته حسب هاتفك. openai أو elevenlabs يحتاجان مفتاحاً من موقعهما." }), form("voice", state), button("اختبار الصوت", test("voice"))),
    section("٤. TikTok (غير رسمي، على مسؤوليتك)", h("p", { textContent: "قراءة فقط: تعليقات ومتابعون وهدايا. قد يتوقف أو يخالف شروط TikTok. لا تدخل كلمة مرور أو OTP." }), form("tiktok", state), button("اتصال", control("tiktok_connect")), button("قطع", control("tiktok_disconnect"))),
    section("٥. البث والمظهر", form("broadcast", state)),
    section("٦. أحداث تجريبية", user, text, button("تعليق", send("comment")), button("هدية", send("gift")), button("متابع", send("follow"))),
    section("٧. السجل المباشر", logBox));
  render(state.status); state.log.forEach(addLog);
  source?.close();
  source = new EventSource("/api/stream");
  source.onmessage = m => { const e = JSON.parse(m.data); if (e.type === "status") render(e); if (e.type === "log") addLog(e); };
}
init().catch(() => {});
