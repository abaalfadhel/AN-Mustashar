const $ = id => document.getElementById(id);
const avatar = { setAnim() {}, setMouth() {}, theme() {}, screenRect: null };
import("./avatar.js").then(m => Object.assign(avatar, m.createAvatar($("scene"))))
  .then(() => { settings && avatar.theme(settings); })
  .catch(() => { $("subtitle").textContent = "تعذر تحميل المجسم ثلاثي الأبعاد (تحقق من الإنترنت ودعم WebGL)"; });

function placeChart() {
  const r = avatar.screenRect?.();
  if (!r) return;
  for (const [k, v] of Object.entries(r)) $("tv").style[k] = `${v * 100}%`;
  $("credit").style.top = `${(r.top + r.height) * 100}%`;   // on the TV's lower bezel
  $("credit").style.left = `${r.left * 100}%`;
}
function loadChart() {   // TradingView's official embed widget; its logo and credit stay visible
  const box = document.createElement("div"); box.className = "tradingview-widget-container";
  box.innerHTML = '<div class="tradingview-widget-container__widget" style="height:100%;width:100%"></div>';
  const script = document.createElement("script");
  script.src = "https://s3.tradingview.com/external-embedding/embed-widget-advanced-chart.js";
  script.async = true;
  script.textContent = JSON.stringify({ autosize: true, symbol: "OANDA:XAUUSD", interval: "1", timezone: "Asia/Baghdad", theme: "dark", style: "1", locale: "en", hide_side_toolbar: true, hide_top_toolbar: true, hide_legend: true, hide_volume: true, withdateranges: false, allow_symbol_change: false, save_image: false, calendar: false, details: false });
  box.append(script); $("tv").replaceChildren(box);
}
loadChart();
setInterval(placeChart, 500);
let settings, audioCtx, analyser, current = null;
const post = (path, data) => fetch(path, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(data) });

function show(anim) { avatar.setAnim(anim); $("state").textContent = "● " + ({ talking: "يتحدث", thinking: "يفكر", happy: "شكراً", greeting: "أهلاً", warning: "انتباه", clap: "تصفيق", idle: "ينتظر", listening: "يستمع", reaction: "سؤال مهم" }[anim] || anim); }

function stop() {
  if (!current) return;
  clearInterval(current.timer); clearTimeout(current.guard);
  current.node?.pause(); speechSynthesis?.cancel();
  current = null; avatar.setMouth(0); show("idle");
}
function finish(job) {
  if (current !== job) return;
  stop(); post("/api/spoken", { id: job.id });
}
function speak(msg) {
  stop();
  const job = current = { id: msg.id };
  $("subtitle").textContent = msg.text;
  show(msg.anim === "talking" && /مخاطر|خسارة|احذر|انتبه/.test(msg.text) ? "warning" : msg.anim);
  if (msg.audio) {   // mouth follows the real loudness of the audio
    const node = job.node = new Audio(msg.audio);
    node.volume = msg.volume;
    const src = audioCtx.createMediaElementSource(node);
    src.connect(analyser);
    const data = new Uint8Array(analyser.fftSize);
    job.timer = setInterval(() => {
      analyser.getByteTimeDomainData(data);
      const rms = Math.sqrt(data.reduce((a, v) => a + ((v - 128) / 128) ** 2, 0) / data.length);
      avatar.setMouth(Math.min(1, rms * 5));
    }, 40);
    node.onended = node.onerror = () => finish(job);
    node.play().catch(() => finish(job));
    return;
  }
  // Browser voice exposes no audio samples: the mouth follows word boundaries while it speaks.
  const u = new SpeechSynthesisUtterance(msg.text);
  Object.assign(u, { lang: "ar-SA", rate: msg.rate, pitch: msg.pitch, volume: msg.volume });
  const voice = speechSynthesis.getVoices().find(v => v.name === msg.voice) || speechSynthesis.getVoices().find(v => v.lang.startsWith("ar"));
  if (voice) u.voice = voice;
  let level = 0, speaking = false;
  u.onstart = () => { speaking = true; clearTimeout(job.guard); job.guard = setTimeout(() => finish(job), 8000 + msg.text.length * 150); };
  u.onboundary = () => { level = 1; };
  job.timer = setInterval(() => { level *= 0.75; avatar.setMouth(speaking ? 0.2 + level * 0.8 : 0); }, 60);
  u.onend = () => finish(job);
  const silent = () => { $("state").textContent = "⚠ لا يوجد صوت في هذا المتصفح (نص فقط)"; clearTimeout(job.guard); job.guard = setTimeout(() => finish(job), 1500 + msg.text.length * 60); };
  u.onerror = () => { if (current === job) silent(); };
  job.guard = setTimeout(silent, 3000);
  speechSynthesis.speak(u);
}

$("begin").onclick = async () => {
  const check = await fetch("/api/state");
  if (!check.ok) { location.href = "/"; return; }
  audioCtx = new AudioContext(); analyser = audioCtx.createAnalyser(); analyser.fftSize = 512; analyser.connect(audioCtx.destination);
  await audioCtx.resume();
  $("begin").hidden = true;
  const source = new EventSource("/api/stream?role=stage");
  source.onmessage = m => {
    const e = JSON.parse(m.data);
    if (e.type === "hello") { settings = e.settings; $("title").textContent = settings.title; avatar.theme(settings); show("idle"); }
    if (e.type === "speak") speak(e);
    if (e.type === "anim") show(e.anim);
    if (e.type === "stop") { stop(); $("subtitle").textContent = ""; }
    if (e.type === "replaced") { source.close(); stop(); $("subtitle").textContent = "فُتح المسرح في نافذة أخرى"; }
  };
};
if (location.hash === "#preview") {   // avatar studio: /stage.html#preview
  const nav = $("preview"); nav.hidden = false;
  for (const a of ["idle", "talking", "listening", "thinking", "happy", "greeting", "reaction", "typing", "pointing", "nod", "warning", "clap"]) {
    const b = document.createElement("button"); b.textContent = a;
    b.onclick = () => { show(a); avatar.setMouth(a === "talking" ? 0.7 : 0); };
    nav.append(b);
  }
}
