// Rawi: flat cartoon host drawn on a 2D canvas inside one of four sets.
const SETS = {
  horror: { label: "رعب", x: 663, desk: 600, music: "غموض ورعب", role: "تحكي قصص رعب وغموض خيالية بتشويق، مناسبة للعموم بلا دموية",
    front: [[[764, 483], [762, 499], [756, 513], [746, 524], [734, 532], [721, 534], [708, 532], [696, 524], [686, 513], [680, 499], [678, 483], [680, 467], [686, 453], [696, 442], [708, 434], [721, 432], [734, 434], [746, 442], [756, 453], [762, 467]], [[716, 478], [745, 468], [772, 498], [792, 503], [802, 516], [790, 530], [805, 570], [784, 590], [764, 582], [733, 530]], [[790, 503], [836, 462], [985, 384], [1024, 382], [1030, 400], [858, 486], [800, 514]]] },
  adventure: { label: "مغامرات", x: 757, desk: 600, music: "مغامرة", role: "تحكي مغامرات ورحلات واستكشافات بحماس", front: [] },
  stories: { label: "قصص", x: 668, desk: 592, music: "حكاية", role: "تحكي قصصاً هادئة ذات عبرة", front: [] },
  info: { label: "معلومات", x: 668, desk: 606, music: "هادئة", role: "تقدم معلومات عامة وعلمية مبسطة، ولا تذكر شيئاً لست متأكداً منه", front: [] },
};
const canvas = document.getElementById("scene"), g = canvas.getContext("2d");
const images = Object.fromEntries(Object.keys(SETS).map(k => [k, Object.assign(new Image(), { src: BACKGROUNDS[k] })]));
let kind = "stories", format = "9:16", anim = "idle", mouth = 0, gesture = 0, gestureUntil = 0;
const state = { lx: -110, ly: 0, rx: 110, ry: 0 };

document.getElementById("panel").insertAdjacentHTML("afterbegin", `
<label>الديكور / نوع الفيديو<select id="set">${Object.entries(SETS).map(([k, s]) => `<option value="${k}">${s.label}</option>`).join("")}</select></label>
<label>المقاس<select id="format"><option value="9:16">طولي 9:16 (تيك توك)</option><option value="16:9">عرضي 16:9 (يوتيوب)</option></select></label>`);
document.getElementById("set").value = kind;
document.getElementById("set").onchange = e => { kind = e.target.value; };
document.getElementById("format").onchange = e => { format = e.target.value; };

const CHAR = {
  id: "rawi", name: "راوي", canvas,
  persona: () => `أنت راوي، راوٍ رقمي ${SETS[kind].role}. تحدث بعربية واضحة ومشوقة.`,
  task: topic => `الموضوع: ${topic || "اختر موضوعاً يناسب " + SETS[kind].label}.`,
  setAnim: a => { anim = a; }, setMouth: v => { mouth = v; },
  gesture: () => { gesture = 1 + Math.floor(Math.random() * 4); gestureUntil = Date.now() + 2400; },
};

const INK = "#141210", SKIN = "#fbeec2", SHIRT = "#74b4e6";
function shape(fill, draw, width = 8) { g.beginPath(); draw(); g.fillStyle = fill; g.fill(); g.lineWidth = width; g.strokeStyle = INK; g.stroke(); }
function arm(sx, sy, hx, hy, side, handTilt = 0) {
  // 2-segment inverse kinematics so the elbow bends naturally at any hand height.
  const L1 = 82, L2 = 80;
  const dx = hx - sx, dy = hy - sy;
  const rawDist = Math.hypot(dx, dy) || 0.001;
  const dist = Math.max(24, Math.min(L1 + L2 - 2, rawDist));
  const ux = dx / rawDist, uy = dy / rawDist;
  const cosA = Math.max(-1, Math.min(1, (L1 * L1 + dist * dist - L2 * L2) / (2 * L1 * dist)));
  const baseAngle = Math.atan2(uy, ux);
  const bend = Math.acos(cosA) * side;
  const ex = sx + Math.cos(baseAngle + bend) * L1;
  const ey = sy + Math.sin(baseAngle + bend) * L1;
  const wx = sx + ux * dist, wy = sy + uy * dist;
  const foreAngle = Math.atan2(wy - ey, wx - ex);

  g.lineCap = "round"; g.lineJoin = "round";
  // Full arm outline and skin (upper -> elbow -> wrist)
  for (const [w, c] of [[35, INK], [21, SKIN]]) {
    g.lineWidth = w; g.strokeStyle = c;
    g.beginPath(); g.moveTo(sx, sy); g.lineTo(ex, ey); g.lineTo(wx, wy); g.stroke();
  }
  // Short sleeve following the upper arm segment naturally
  const slx = sx + (ex - sx) * 0.62, sly = sy + (ey - sy) * 0.62;
  for (const [w, c] of [[50, INK], [36, SHIRT]]) {
    g.lineWidth = w; g.strokeStyle = c;
    g.beginPath(); g.moveTo(sx, sy); g.lineTo(slx, sly); g.stroke();
  }
  // Oriented rounded hand with small thumb
  g.save();
  g.translate(wx, wy);
  g.rotate(foreAngle + Math.PI / 2 + handTilt);
  shape(SKIN, () => { g.ellipse(0, 0, 18, 20, 0, 0, Math.PI * 2); }, 7);
  shape(SKIN, () => { g.ellipse(-side * 15, 2, 7, 10, -side * 0.55, 0, Math.PI * 2); }, 6);
  g.restore();
}
function scene(t) {
  const set = SETS[kind], img = images[kind];
  if (!img.complete || !img.naturalWidth) return;
  g.drawImage(img, 0, 0, 1344, 756);
  const x = set.x, breathe = Math.sin(t * 1.8) * 3, nod = mouth * 7;
  const hy = set.desk - 188 + breathe + nod;
  const tilt = anim === "thinking" ? 0.14 : anim === "talking" ? Math.sin(t * 2.1) * 0.05 + mouth * 0.03 : Math.sin(t * 0.7) * 0.02;
  // torso
  const top = set.desk - 108 + breathe;
  shape(SHIRT, () => { g.moveTo(x - 62, top); g.quadraticCurveTo(x, top + 24, x + 62, top); g.quadraticCurveTo(x + 104, top + 14, x + 104, top + 80); g.lineTo(x + 92, set.desk + 40); g.lineTo(x - 92, set.desk + 40); g.lineTo(x - 104, top + 80); g.quadraticCurveTo(x - 104, top + 14, x - 62, top); });
  // head
  g.save(); g.translate(x, hy); g.rotate(tilt);
  shape(SKIN, () => g.ellipse(0, 0, 100, 93, 0, 0, 7), 11);
  const blink = t % 4.2 < 0.13, scared = kind === "horror" && anim === "talking";
  const lookX = anim === "thinking" ? 7 : Math.sin(t * 0.9) * 3 + (scared ? Math.sin(t * 23) * 2 : 0), lookY = anim === "thinking" ? -8 : 0;
  for (const s of [-1, 1]) {
    if (blink) { g.lineWidth = 7; g.strokeStyle = INK; g.beginPath(); g.moveTo(s * 40 - 24, -8); g.lineTo(s * 40 + 24, -8); g.stroke(); continue; }
    shape("#fff", () => g.arc(s * 40, -8, scared ? 31 : 28, 0, 7), 7);
    shape(INK, () => g.arc(s * 40 + lookX, -8 + lookY, scared ? 7 : 11, 0, 7), 1);
    if (mouth > 0.55) { g.lineWidth = 7; g.strokeStyle = INK; g.beginPath(); g.moveTo(s * 20, -48); g.lineTo(s * 58, -52 - mouth * 6); g.stroke(); }
  }
  if (mouth > 0.05) shape("#5c1f24", () => g.ellipse(0, 46, 17 + mouth * 6, 3 + mouth * 22, 0, 0, 7), 6);
  else { g.lineWidth = 7; g.strokeStyle = INK; g.beginPath(); g.moveTo(-17, 45); g.lineTo(17, 45); g.stroke(); }
  g.restore();
  // desk and anything in front of the chair is painted again over the character
  const redraw = points => { g.save(); g.beginPath(); points.forEach(([px, py]) => g.lineTo(px, py)); g.clip(); g.drawImage(img, 0, 0, 1344, 756); g.restore(); };
  redraw([[0, set.desk], [1344, set.desk], [1344, 756], [0, 756]]);
  // hands with natural breathing, speech sway, and expressive IK gestures
  const active = Date.now() < gestureUntil && anim === "talking" ? gesture : 0;
  const wave = Math.sin(t * 6.5) * 11;
  const talkBeat = anim === "talking" ? (mouth * 16 + Math.sin(t * 4.2) * 6) : Math.sin(t * 1.6) * 2;
  let target = [-82, 16 - talkBeat * 0.35, 82, 16 - talkBeat * 0.5];
  let lTilt = 0, rTilt = 0;
  if (anim === "talking" && active === 0) {
    target = [-86 - mouth * 8, 12 - talkBeat * 0.55, 118 + mouth * 18, -32 - talkBeat + Math.cos(t * 3.1) * 7];
    rTilt = Math.sin(t * 4.2) * 0.12;
  }
  if (active === 1) { target = [-80, 14, 158, -118 + wave]; rTilt = Math.sin(t * 6.5) * 0.22; }
  if (active === 2) { target = [-158, -114 - wave, 80, 14]; lTilt = -Math.sin(t * 6.5) * 0.22; }
  if (active === 3) { target = [-154, -76 + wave * 0.8, 154, -76 - wave * 0.8]; lTilt = -0.18; rTilt = 0.18; }
  if (active === 4) { target = [-142, -108 + wave * 0.6, 128, -42 - wave * 0.6]; lTilt = -0.15; rTilt = 0.15; }
  if (anim === "thinking") { target = [-80, 16, 46, -108 + Math.sin(t * 2) * 3]; rTilt = -0.25; }
  if (anim === "happy") { target = [-152, -130 + wave * 1.1, 152, -130 - wave * 1.1]; lTilt = -0.25; rTilt = 0.25; }
  if (anim === "greeting") { target = [-80, 16, 156 + Math.sin(t * 9) * 18, -138]; rTilt = Math.sin(t * 9) * 0.35; }
  ["lx", "ly", "rx", "ry"].forEach((k, i) => state[k] += (target[i] - state[k]) * 0.14);
  arm(x - 86, set.desk - 66 + breathe, x + state.lx, set.desk + state.ly, -1, lTilt);
  arm(x + 86, set.desk - 66 + breathe, x + state.rx, set.desk + state.ry, 1, rTilt);
  set.front.forEach(redraw);
}
const blurred = {};
function frame(ms) {
  const [w, h] = format === "9:16" ? [1080, 1920] : [1920, 1080];
  if (canvas.width !== w) { canvas.width = w; canvas.height = h; }
  const set = SETS[kind], img = images[kind];
  g.fillStyle = "#0c0a09"; g.fillRect(0, 0, w, h);
  if (format === "16:9") { g.save(); g.scale(w / 1344, h / 756); scene(ms / 1000); g.restore(); }
  else if (img.naturalWidth) {
    if (!blurred[kind]) {
      const c = blurred[kind] = document.createElement("canvas"); c.width = 1080; c.height = 1920;
      const b = c.getContext("2d"); b.filter = "blur(30px) brightness(0.5)"; b.drawImage(img, 1344 / 2 - 212, 0, 425, 756, -40, -70, 1160, 2060);
    }
    g.drawImage(blurred[kind], 0, 0);
    const view = 640, s = w / view, height = 756 * s;
    g.save(); g.beginPath(); g.rect(0, (h - height) / 2, w, height); g.clip();
    g.translate(-(set.x - view / 2) * s, (h - height) / 2); g.scale(s, s); scene(ms / 1000); g.restore();
  }
  requestAnimationFrame(frame);
}
requestAnimationFrame(frame);
