import * as THREE from "https://cdn.jsdelivr.net/npm/three@0.170.0/build/three.module.js";

export function createAvatar(canvas, logoUrl = "logo.jpg") {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  const scene = new THREE.Scene();
  scene.background = new THREE.Color("#14100d");
  const camera = new THREE.PerspectiveCamera(35, 9 / 16, 0.1, 50);
  camera.position.set(0, 0.4, 10);
  camera.lookAt(0, 0.2, 0);

  const metal = (color, rough = 0.3) => new THREE.MeshStandardMaterial({ color, metalness: 0.75, roughness: rough });
  const black = metal("#1b1f27"), silver = metal("#c5ccd8"), glow = new THREE.MeshBasicMaterial({ color: "#ffc25c" });
  const add = (parent, geo, mat, x = 0, y = 0, z = 0) => { const m = new THREE.Mesh(geo, mat); m.position.set(x, y, z); parent.add(m); return m; };

  const robot = new THREE.Group(); scene.add(robot);
  const dark = metal("#0c1018", 0.15), gold = metal("#c9a24a", 0.2);
  const rounded = (w, h, d, r) => {
    const sh = new THREE.Shape(), x = -w / 2, y = -h / 2;
    sh.moveTo(x + r, y); sh.lineTo(x + w - r, y); sh.quadraticCurveTo(x + w, y, x + w, y + r);
    sh.lineTo(x + w, y + h - r); sh.quadraticCurveTo(x + w, y + h, x + w - r, y + h);
    sh.lineTo(x + r, y + h); sh.quadraticCurveTo(x, y + h, x, y + h - r);
    sh.lineTo(x, y + r); sh.quadraticCurveTo(x, y, x + r, y);
    const g = new THREE.ExtrudeGeometry(sh, { depth: d, bevelEnabled: true, bevelSize: 0.03, bevelThickness: 0.03, bevelSegments: 4, curveSegments: 16 });
    g.translate(0, 0, -d / 2); return g;
  };
  const ring = (parent, r, tube, mat, x, y, z) => add(parent, new THREE.TorusGeometry(r, tube, 12, 64), mat, x, y, z);

  // Torso: armour plate, chest screen, collar, segmented waist.
  add(robot, new THREE.CapsuleGeometry(0.72, 0.65, 12, 48), black, 0, -1.05, 0).scale.z = 0.8;
  add(robot, rounded(1.0, 0.72, 0.12, 0.2), silver, 0, -0.92, 0.55);
  add(robot, rounded(0.74, 0.42, 0.04, 0.08), dark, 0, -0.9, 0.66);
  const bars = [0, 1, 2, 3, 4, 5, 6].map(i => add(robot, new THREE.BoxGeometry(0.05, 0.2, 0.02), glow, -0.27 + i * 0.09, -0.9, 0.72));
  const core = ring(robot, 0.11, 0.025, glow, 0, -1.45, 0.62);
  add(robot, new THREE.SphereGeometry(0.055, 24, 16), glow, 0, -1.45, 0.62);
  [-1, 1].forEach(s => [0, 1, 2].forEach(i => add(robot, new THREE.BoxGeometry(0.2, 0.025, 0.03), gold, s * 0.38, -1.36 - i * 0.09, 0.57)));
  ring(robot, 0.4, 0.07, silver, 0, -0.12, 0).rotation.x = Math.PI / 2;
  [0, 1, 2].forEach(i => ring(robot, 0.21, 0.05, i % 2 ? black : gold, 0, -0.02 + i * 0.09, 0).rotation.x = Math.PI / 2);
  [0, 1, 2].forEach(i => add(robot, new THREE.CylinderGeometry(0.5 - i * 0.04, 0.46 - i * 0.04, 0.11, 48), i % 2 ? silver : black, 0, -2.02 - i * 0.12, 0));

  // Head: shell, framed visor, ringed eyes, equaliser mouth, ear modules, antenna.
  const head = new THREE.Group(); head.position.y = 0.95; robot.add(head);
  add(head, new THREE.SphereGeometry(0.85, 64, 48), silver).scale.set(1.1, 0.92, 0.85);
  add(head, rounded(1.42, 0.92, 0.12, 0.34), gold, 0, -0.01, 0.66);
  add(head, rounded(1.3, 0.8, 0.12, 0.3), dark, 0, -0.01, 0.71);
  const eyes = [-0.31, 0.31].map(x => {
    const eye = new THREE.Group(); eye.position.set(x, 0.12, 0.82); head.add(eye);
    ring(eye, 0.15, 0.022, glow, 0, 0, 0);
    add(eye, new THREE.SphereGeometry(0.075, 24, 16), glow).scale.z = 0.4;
    add(eye, new THREE.SphereGeometry(0.022, 12, 8), new THREE.MeshBasicMaterial({ color: "#ffffff" }), 0.03, 0.03, 0.035);
    return eye;
  });
  [-1, 1].forEach(s => add(head, new THREE.BoxGeometry(0.28, 0.035, 0.03), glow, s * 0.31, 0.33, 0.81).rotation.z = -s * 0.08);
  const mouth = [...Array(9)].map((_, i) => add(head, new THREE.BoxGeometry(0.035, 0.04, 0.02), glow, -0.22 + i * 0.055, -0.22, 0.82));
  [-1, 1].forEach(s => {
    add(head, new THREE.CylinderGeometry(0.27, 0.27, 0.16, 48), black, s * 0.95, 0, 0).rotation.z = Math.PI / 2;
    ring(head, 0.19, 0.022, glow, s * 1.04, 0, 0).rotation.y = Math.PI / 2;
    add(head, new THREE.CylinderGeometry(0.1, 0.1, 0.06, 32), silver, s * 1.05, 0, 0).rotation.z = Math.PI / 2;
  });
  add(head, rounded(0.34, 0.1, 0.5, 0.04), black, 0, 0.75, 0);
  add(head, new THREE.CylinderGeometry(0.02, 0.035, 0.32, 16), silver, 0, 0.95, 0);
  const halo = ring(head, 0.14, 0.015, glow, 0, 1.02, 0);
  const tip = add(head, new THREE.SphereGeometry(0.07, 24, 16), glow, 0, 1.02, 0);

  // Arms: layered shoulders, elbow joints, hands with fingers.
  const arms = [-1, 1].map(s => {
    const arm = new THREE.Group(); arm.position.set(s * 0.93, -0.55, 0); robot.add(arm);
    add(arm, new THREE.SphereGeometry(0.27, 32, 24, 0, Math.PI * 2, 0, Math.PI / 2), silver, 0, 0.02, 0);
    add(arm, new THREE.SphereGeometry(0.18, 24, 16), black);
    ring(arm, 0.27, 0.025, glow, 0, 0.02, 0).rotation.x = Math.PI / 2;
    add(arm, new THREE.CapsuleGeometry(0.11, 0.3, 8, 24), black, 0, -0.35, 0);
    add(arm, new THREE.SphereGeometry(0.13, 24, 16), gold, 0, -0.62, 0);
    add(arm, new THREE.CylinderGeometry(0.17, 0.12, 0.42, 32), silver, 0, -0.9, 0);
    ring(arm, 0.135, 0.018, glow, 0, -1.08, 0).rotation.x = Math.PI / 2;
    add(arm, rounded(0.2, 0.18, 0.12, 0.06), black, 0, -1.22, 0);
    [-0.07, 0, 0.07].forEach(x => add(arm, new THREE.CapsuleGeometry(0.028, 0.11, 4, 12), silver, x, -1.39, 0));
    add(arm, new THREE.CapsuleGeometry(0.032, 0.08, 4, 12), silver, -s * 0.14, -1.27, 0.03).rotation.z = -s * 0.7;
    return arm;
  });

  // Studio set: walnut wall, wall screen, shelves, anchor desk, microphone.
  const matte = (color, rough = 0.65) => new THREE.MeshStandardMaterial({ color, roughness: rough, metalness: 0.05 });
  const wood = matte("#3a2417", 0.55), slat = matte("#4a2f1d", 0.6), wall = matte("#17120f"), brass = metal("#d4a84a", 0.28);
  const lamp = new THREE.MeshBasicMaterial({ color: "#ffd9a0" });
  add(scene, new THREE.BoxGeometry(9, 10, 0.1), wall, 0, 0, -2.4);
  for (let n = -12; n <= 12; n++) add(scene, new THREE.BoxGeometry(0.13, 10, 0.1), slat, n * 0.27, 0, -2.3);

  add(scene, new THREE.BoxGeometry(4.04, 1.96, 0.12), black, 0, 2.76, -1.86);
  // See-through screen: the TradingView chart sits behind the canvas, so the robot stays in front of it.
  add(scene, new THREE.PlaneGeometry(3.9, 1.82), new THREE.MeshBasicMaterial({ color: "#000000", opacity: 0, blending: THREE.NoBlending }), 0, 2.76, -1.79);

  [-1, 1].forEach(side => {
    [0.95, -0.15].forEach(y => {
      add(scene, new THREE.BoxGeometry(0.85, 0.07, 0.45), wood, side * 1.62, y, -2.02);
      add(scene, new THREE.BoxGeometry(0.8, 0.02, 0.02), lamp, side * 1.62, y - 0.05, -1.8);
    });
  });
  [[-1.82, 1.06], [-1.56, 1.06], [-1.69, 1.2]].forEach(([x, y]) => add(scene, rounded(0.2, 0.08, 0.2, 0.02), brass, x, y, -1.95));
  [0, 1, 2, 3].forEach(n => add(scene, new THREE.BoxGeometry(0.11, 0.42 - (n % 2) * 0.07, 0.24), matte(["#6d2e2a", "#c9a24a", "#2f4a43", "#e6d8bd"][n]), 1.4 + n * 0.14, 1.18 - (n % 2) * 0.035, -1.98));
  add(scene, new THREE.CylinderGeometry(0.13, 0.1, 0.2, 24), matte("#d9c9ad"), -1.65, -0.01, -1.95);
  [-0.09, 0, 0.09].forEach((x, n) => add(scene, new THREE.SphereGeometry(0.12, 16, 12), matte("#3f6b3a"), -1.65 + x, 0.17 + (n === 1 ? 0.09 : 0), -1.95));
  add(scene, new THREE.SphereGeometry(0.17, 24, 16), lamp, 1.65, 0.07, -1.95);

  // Desk
  add(scene, rounded(4.3, 0.12, 1.1, 0.04), wood, 0, -1.42, 1.15);
  add(scene, new THREE.BoxGeometry(3.9, 1.9, 0.12), matte("#211712"), 0, -2.43, 1.55);
  add(scene, new THREE.BoxGeometry(3.9, 0.025, 0.02), lamp, 0, -1.53, 1.63);
  const plate = document.createElement("canvas"); plate.width = 512; plate.height = 128;
  const pg = plate.getContext("2d"); pg.fillStyle = "#211712"; pg.fillRect(0, 0, 512, 128);
  pg.fillStyle = "#e7c474"; pg.font = "bold 72px sans-serif"; pg.textAlign = "center"; pg.direction = "rtl"; pg.fillText("المستشار", 256, 90);
  const plateMap = new THREE.CanvasTexture(plate); plateMap.colorSpace = THREE.SRGBColorSpace;
  add(scene, new THREE.PlaneGeometry(1.5, 0.375), new THREE.MeshBasicMaterial({ map: plateMap }), 0, -1.95, 1.62);

  // Broadcast microphone on a boom arm
  const rod = (from, to, r) => {
    const p = new THREE.Vector3(...from), q = new THREE.Vector3(...to);
    const m = add(scene, new THREE.CylinderGeometry(r, r, p.distanceTo(q), 12), black);
    m.position.copy(p).add(q).multiplyScalar(0.5);
    m.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), q.sub(p).normalize());
  };
  add(scene, new THREE.CylinderGeometry(0.16, 0.18, 0.07, 32), black, 1.3, -1.32, 1.2);
  rod([1.3, -1.3, 1.2], [1.25, -0.55, 1.1], 0.028);
  rod([1.25, -0.55, 1.1], [0.72, -0.66, 1.1], 0.028);
  const mic = add(scene, new THREE.CapsuleGeometry(0.11, 0.2, 8, 24), metal("#2a2a2e", 0.45), 0.62, -0.68, 1.1);
  mic.rotation.z = 1.35;
  add(scene, new THREE.TorusGeometry(0.115, 0.018, 12, 32), brass, 0.66, -0.675, 1.1).rotation.y = Math.PI / 2;

  // Open laptop, turned towards the viewer: base, keyboard, trackpad, hinge, lid with bezel.
  const alu = metal("#8b8b91", 0.35), laptop = new THREE.Group();
  laptop.position.set(-0.98, -1.32, 1.3); laptop.rotation.y = 2.5; scene.add(laptop);   // keyboard faces the robot
  add(laptop, rounded(0.86, 0.5, 0.025, 0.04), alu).rotation.x = -Math.PI / 2;
  for (let row = 0; row < 4; row++) for (let col = 0; col < 11; col++)
    add(laptop, new THREE.BoxGeometry(0.056, 0.012, 0.045), black, -0.33 + col * 0.066, 0.045, -0.16 + row * 0.062);
  add(laptop, new THREE.BoxGeometry(0.24, 0.006, 0.1), black, 0, 0.043, 0.15);
  add(laptop, new THREE.CylinderGeometry(0.022, 0.022, 0.72, 16), black, 0, 0.04, -0.25).rotation.z = Math.PI / 2;
  const lid = new THREE.Group(); lid.position.set(0, 0.05, -0.25); lid.rotation.x = -0.22; laptop.add(lid);
  add(lid, rounded(0.86, 0.54, 0.02, 0.04), alu, 0, 0.27, 0);
  add(lid, new THREE.PlaneGeometry(0.8, 0.48), new THREE.MeshBasicMaterial({ color: "#ffd9a0" }), 0, 0.27, 0.045);
  const logo = new THREE.TextureLoader().load(logoUrl); logo.colorSpace = THREE.SRGBColorSpace;
  add(lid, new THREE.PlaneGeometry(0.72, 0.45), new THREE.MeshBasicMaterial({ map: logo }), 0, 0.27, -0.045).rotation.y = Math.PI;

  add(scene, new THREE.CylinderGeometry(0.11, 0.1, 0.25, 32), matte("#e9dcc3", 0.35), 0.95, -1.22, 1.5);
  add(scene, new THREE.TorusGeometry(0.07, 0.018, 10, 24), matte("#e9dcc3", 0.35), 1.07, -1.22, 1.5);

  scene.add(new THREE.HemisphereLight("#fff1de", "#140d08", 1.4));
  const key = new THREE.DirectionalLight("#ffffff", 2.2); key.position.set(3, 4, 5); scene.add(key);
  const rim = new THREE.PointLight("#ffc25c", 10); rim.position.set(-2.5, 1.5, -1); scene.add(rim);

  let anim = "idle", mouthLevel = 0;
  renderer.setAnimationLoop(ms => {
    const t = ms / 1000;
    const w = canvas.clientWidth, h = canvas.clientHeight;
    const ratio = renderer.getPixelRatio();
    if (canvas.width !== Math.floor(w * ratio) || canvas.height !== Math.floor(h * ratio)) {
      renderer.setSize(w, h, false); camera.aspect = w / h;
      // tall phones: widen the view so the whole TV stays on screen
      camera.fov = 2 * Math.atan(Math.tan(35 * Math.PI / 360) * Math.max(1, (9 / 16) / camera.aspect)) * 180 / Math.PI;
      camera.updateProjectionMatrix();
    }
    robot.position.y = -0.35 + Math.sin(t * 1.6) * 0.05;
    // While talking, vary the gesture every few seconds. When idle, sometimes work on the laptop.
    let act = anim;
    if (anim === "talking") act = ["talking", "talking", "pointing", "talking", "typing", "nod"][Math.floor(t / 3.5) % 6];
    if (anim === "idle") act = ["idle", "typing", "idle", "look"][Math.floor(t / 5) % 4];
    const wave = Math.sin(t * 8), tap = Math.sin(t * 15);
    // [head x, y, z], then each arm as [forward, sideways]
    let pose = [0, Math.sin(t * 0.5) * 0.08, 0], left = [-1.27, -0.05], right = [-1.27, 0.05];
    if (act === "talking") { pose = [Math.sin(t * 4) * 0.05, Math.sin(t * 1.3) * 0.18, 0]; right = [-0.7 - Math.sin(t * 3) * 0.25, 0.7]; }
    if (act === "typing") { pose = [0.16, -0.38, 0]; left = [-1.27 + tap * 0.05, -0.05]; right = [-1.3 - tap * 0.05, -0.5]; }
    if (act === "look") pose = [0.14, -0.4, 0];
    if (act === "pointing") { pose = [-0.2, 0.25, 0]; right = [-0.2, 2.45]; }
    if (act === "nod") pose = [Math.sin(t * 6) * 0.14, 0, 0];
    if (act === "warning") { pose = [0.05, Math.sin(t * 6) * 0.22, 0]; right = [-0.9, 1.5 + wave * 0.08]; }
    if (act === "listening") pose = [0.05, 0.1, 0.25];
    if (act === "thinking") { pose = [-0.2, 0.2, 0.18]; right = [-1.9, -0.5]; }
    if (act === "greeting") { right = [-0.2, 2.2 + wave * 0.35]; pose = [0, 0, -0.08]; }
    if (act === "happy") { pose = [-0.08, 0, Math.sin(t * 7) * 0.14]; left = [-0.2, -2.3 - wave * 0.15]; right = [-0.2, 2.3 + wave * 0.15]; }
    if (act === "clap") { const c = Math.abs(Math.sin(t * 9)); left = [-1.6, 0.15 + c * 0.4]; right = [-1.6, -0.15 - c * 0.4]; pose = [0.05, 0, 0]; }
    if (act === "reaction") { pose = [-0.16, 0, 0]; left = [-0.6, -1.0]; right = [-0.6, 1.0]; }
    const ease = 0.12;   // glide between poses
    ["x", "y", "z"].forEach((k, n) => head.rotation[k] += (pose[n] - head.rotation[k]) * ease);
    [left, right].forEach(([fx, side], n) => {
      arms[n].rotation.x += (fx - arms[n].rotation.x) * ease;
      arms[n].rotation.z += (side - arms[n].rotation.z) * ease;
    });
    const blink = t % 4 < 0.12 ? 0.1 : act === "reaction" ? 1.35 : act === "happy" || act === "clap" ? 0.45 : 1;
    eyes.forEach(e => e.scale.y = blink);
    mouth.forEach((m, i) => m.scale.y = 1 + mouthLevel * (3 + 3 * Math.abs(Math.sin(t * 14 + i * 1.7))));
    bars.forEach((b, i) => b.scale.y = 0.35 + Math.abs(Math.sin(t * 2 + i * 0.8)) * (0.5 + mouthLevel));
    halo.rotation.y = t * 2; tip.scale.setScalar(1 + Math.sin(t * 4) * 0.12);
    core.scale.setScalar(1 + Math.sin(t * 2.5) * 0.08);
    renderer.render(scene, camera);
  });
  const screenRect = () => {   // where the TV screen lands on the canvas, as fractions
    camera.updateMatrixWorld();
    const a = new THREE.Vector3(-1.95, 3.67, -1.79).project(camera);
    const b = new THREE.Vector3(1.95, 1.85, -1.79).project(camera);
    return { left: (a.x + 1) / 2, top: (1 - a.y) / 2, width: (b.x - a.x) / 2, height: (a.y - b.y) / 2 };
  };
  return {
    screenRect,
    setAnim: a => { anim = a; },
    setMouth: v => { mouthLevel = v; },
    theme: s => { scene.background.set(s.background); rim.color.set(s.light); },
  };
}
