// A small floating lab assistant. Its pose is driven by the current operation,
// and its face reacts only to a recorded solver result.
import * as T from './vendor/three.js';

const PI = Math.PI;
const tumBlue = getComputedStyle(document.documentElement).getPropertyValue('--accent').trim();
const tumDark = getComputedStyle(document.documentElement).getPropertyValue('--accent-dark').trim();
function group(parent, x = 0, y = 0, z = 0) {
  const g = new T.Group();
  g.position.set(x, y, z);
  parent.add(g);
  return g;
}
function mesh(g, geo, mat, x, y, z) {
  const m = new T.Mesh(geo, mat);
  m.position.set(x, y, z);
  g.add(m);
  return m;
}
function material(color, roughness = 0.28, metalness = 0.1) {
  return new T.MeshStandardMaterial({ color, roughness, metalness });
}
const pearl = material(0xf6f7fa, 0.22),
  shell = material(0xe4e9f1, 0.29),
  graph = material(0x282e39, 0.32, 0.5),
  rubber = material(0x12161f, 0.48),
  chrome = material(0x9ca5b4, 0.2, 0.79),
  silver = material(0xc9d2dc, 0.32, 0.48),
  blue = material(tumBlue, 0.24, 0.14),
  darkBlue = material(tumDark, 0.32),
  cyan = new T.MeshBasicMaterial({ color: 0x79faff });
const ballGeo = new T.SphereGeometry(1, 48, 32);
function ball(g, x, y, z, rx, ry, rz, m) {
  const o = mesh(g, ballGeo, m, x, y, z);
  o.scale.set(rx, ry, rz);
  return o;
}
function drum(g, x, y, z, r, h, m, axis = 'y', top = r) {
  const o = mesh(g, new T.CylinderGeometry(top, r, h, 80), m, x, y, z);
  if (axis === 'x') o.rotation.z = PI / 2;
  if (axis === 'z') o.rotation.x = PI / 2;
  return o;
}
function ring(g, x, y, z, r, d, m, axis = 'y') {
  const o = mesh(g, new T.TorusGeometry(r, d, 12, 100), m, x, y, z);
  if (axis === 'y') o.rotation.x = PI / 2;
  if (axis === 'x') o.rotation.y = PI / 2;
  return o;
}
function block(g, x, y, z, w, h, d, m, r = 0.03) {
  return mesh(g, new T.RoundedBoxGeometry(w, h, d, 4, r), m, x, y, z);
}
// Project a subdivided cube onto a superellipsoid for smoothly curved
// enamel surfaces. The visor's UVs are projected directly onto the front.
function dome(g, x, y, z, rx, ry, rz, mat, power = 3.1, taper = 0) {
  const geo = new T.BoxGeometry(2, 2, 2, 32, 28, 24);
  const { position, normal, uv } = geo.attributes;
  const point = new T.Vector3(),
    n = new T.Vector3();
  const grad = (k) => Math.sign(k) * Math.abs(k) ** (power - 1);
  for (let i = 0; i < position.count; i++) {
    point.fromBufferAttribute(position, i);
    point.multiplyScalar(
      (Math.abs(point.x) ** power + Math.abs(point.y) ** power + Math.abs(point.z) ** power) **
        (-1 / power),
    );
    const { x: a, y: b, z: c } = point;
    n.set(grad(a) / rx, grad(b) / ry, grad(c) / rz).normalize();
    position.setXYZ(i, a * rx * (1 + b * taper), b * ry, c * rz);
    normal.setXYZ(i, n.x, n.y, n.z);
    uv.setXY(i, 0.5 + 0.5 * a, 0.5 + 0.5 * b);
  }
  return mesh(g, geo, mat, x, y, z);
}

function lightStudio(scene) {
  // Strip lights in a procedural reflection map give the visor and metal
  // joints soft highlights without remote textures or a large HDR file.
  const canvas = document.createElement('canvas');
  canvas.width = 1024;
  canvas.height = 512;
  const ctx = canvas.getContext('2d');
  const grad = ctx.createLinearGradient(0, 0, 0, 512);
  for (const [p, c] of [
    [0, '#fff'],
    [0.46, '#bac8dd'],
    [0.51, '#536074'],
    [0.67, '#8e98ab'],
    [1, '#eaf3ff'],
  ])
    grad.addColorStop(p, c);
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, 1024, 512);
  for (const [x, y, w, h] of [
    [32, 80, 170, 115],
    [400, 130, 38, 172],
    [593, 95, 278, 50],
    [887, 176, 35, 102],
  ]) {
    ctx.fillStyle = '#fff';
    ctx.fillRect(x, y, w, h);
  }
  const env = new T.CanvasTexture(canvas);
  env.mapping = T.EquirectangularReflectionMapping;
  env.colorSpace = T.SRGBColorSpace;
  scene.environment = env;
  scene.environmentIntensity = 0.62;
  scene.add(new T.HemisphereLight(0xfffcf8, 0xc0c6d3, 0.83));
  for (const [x, y, z, c, p] of [
    [-5, 8, 6, 0xfff9f1, 2.1],
    [4, 2, 3, 0xe7f5ff, 0.58],
    [2, 5, -4, 0xd6eaff, 2.3],
  ]) {
    const light = new T.DirectionalLight(c, p);
    light.position.set(x, y, z);
    scene.add(light);
  }
}
function gradientPlane(parent, y, r, alpha) {
  const c = document.createElement('canvas');
  c.width = c.height = 256;
  const ctx = c.getContext('2d'),
    g = ctx.createRadialGradient(128, 128, 0, 128, 128, 128);
  for (const [p, a] of [
    [0, 0.9],
    [0.42, 0.64],
    [0.71, 0.26],
    [1, 0],
  ])
    g.addColorStop(p, 'rgba(26,31,42,' + a + ')');
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, 256, 256);
  const o = mesh(
    parent,
    new T.PlaneGeometry(2 * r, 2 * r),
    new T.MeshBasicMaterial({
      map: new T.CanvasTexture(c),
      transparent: true,
      opacity: alpha,
      depthWrite: false,
    }),
    0,
    y,
    0,
  );
  o.rotation.x = -PI / 2;
  return o;
}
function pedestal(scene) {
  const g = group(scene);
  gradientPlane(g, -0.16, 3.8, 0.29);
  gradientPlane(g, -0.15, 2.9, 0.45);
  drum(g, 0, -0.076, 0, 2.03, 0.15, graph);
  drum(g, 0, 0.014, 0, 2.145, 0.092, chrome);
  drum(g, 0, 0.075, 0, 2.15, 0.088, pearl, 'y', 2.11);
  drum(g, 0, 0.128, 0, 2.115, 0.037, silver);
  drum(g, 0, 0.155, 0, 2.068, 0.036, pearl);
  drum(g, 0, 0.178, 0, 1.76, 0.03, graph);
  drum(g, 0, 0.194, 0, 1.72, 0.026, shell);
  ring(g, 0, 0.207, 0, 1.58, 0.019, blue);
  ring(g, 0, 0.211, 0, 1.1, 0.009, chrome);
  for (let i = 0; i < 48; i++) {
    const t = (i * PI) / 24,
      r = 1.913;
    const tick = block(
      g,
      r * Math.sin(t),
      0.175,
      r * Math.cos(t),
      i % 6 ? 0.018 : 0.064,
      0.01,
      i % 6 ? 0.072 : 0.16,
      i % 6 ? chrome : graph,
      0.004,
    );
    tick.rotation.y = t;
  }
  for (let i = 0; i < 4; i++) {
    const strip = mesh(g, new T.TorusGeometry(2.139, 0.032, 10, 36, 0.46), blue, 0, 0.062, 0);
    strip.rotation.x = PI / 2;
    strip.rotation.z = (i * PI) / 2 + 1.32;
  }
  return gradientPlane(g, 0.216, 1.52, 0.46);
}

function face(head) {
  const canvas = document.createElement('canvas');
  canvas.width = 768;
  canvas.height = 480;
  const c = canvas.getContext('2d'),
    map = new T.CanvasTexture(canvas);
  map.colorSpace = T.SRGBColorSpace;
  const display = new T.MeshBasicMaterial({ map });
  dome(head, 0, 0, 0.74, 1.404, 0.915, 0.465, display, 3.35);
  // The display shares the helmet curvature. Draw only when the expression changes.
  let last = '';
  return function update(mood, t, age, still) {
    const busy = ['generate', 'repair', 'solve'].includes(mood),
      ok = mood === 'happy',
      bad = mood === 'sad';
    const blink = still || ok ? 1 : Math.min(1, Math.abs(((t + 1.2) % 4.4) - 2.2) * 9);
    const surprise = bad && !still && age < 1.12;
    const look = busy && !still ? Math.round(Math.sin(2.25 * t) * 14) : 0;
    const key = [mood, blink.toFixed(1), surprise, look, busy ? Math.floor(t * 4) : 0].join();
    if (last === key) return;
    last = key;
    const surface = c.createLinearGradient(100, 0, 220, 480);
    for (const [p, color] of [
      [0, '#34445a'],
      [0.39, '#101928'],
      [0.65, '#09111d'],
      [1, '#162436'],
    ])
      surface.addColorStop(p, color);
    c.fillStyle = surface;
    c.fillRect(0, 0, 768, 480);
    const hue = bad ? '#ff9b59' : ok ? '#69ffcf' : '#70f6ff';
    c.strokeStyle = hue;
    c.fillStyle = hue;
    c.lineCap = 'round';
    c.lineJoin = 'round';
    c.shadowColor = hue;
    c.shadowBlur = 22;
    function curve(x, y, w, h, d) {
      c.lineWidth = d;
      c.beginPath();
      c.moveTo(x - w, y);
      c.quadraticCurveTo(x, y + h, x + w, y);
      c.stroke();
    }
    for (const s of [-1, 1]) {
      let x = 384 + 146 * s + look;
      if (ok) curve(x, 237, 59, -123, 32);
      else if (bad && !surprise) {
        curve(x, 233, 38, -17, 27);
        c.lineWidth = 15;
        c.beginPath();
        c.moveTo(x - 42 * s, 149);
        c.lineTo(x + 42 * s, 178);
        c.stroke();
      } else {
        const h = (surprise ? 76 : busy ? 85 : 106) * blink;
        c.beginPath();
        c.roundRect(x - 29, 218 - h / 2 + (busy ? -18 : 0), 58, Math.max(10, h), 29);
        c.fill();
      }
      if (!busy && !bad) {
        c.save();
        c.fillStyle = tumBlue;
        c.shadowColor = tumBlue;
        c.globalAlpha = 0.88;
        c.beginPath();
        c.ellipse(384 + s * 205, 293, 28, 10, 0, 0, 2 * PI);
        c.fill();
        c.restore();
      }
    }
    // Keep the amber eyes as the infeasibility cue.
    if (bad) c.strokeStyle = c.shadowColor = tumBlue;
    if (surprise) {
      c.lineWidth = 18;
      c.beginPath();
      c.arc(384, 323, 31, 0, 2 * PI);
      c.stroke();
    } else if (busy) {
      for (let i = 0; i < 3; i++) {
        c.globalAlpha = still || Math.floor(t * 4) % 3 === i ? 1 : 0.42;
        c.beginPath();
        c.arc(341 + i * 43, 310, 11, 0, 2 * PI);
        c.fill();
      }
    } else if (bad) curve(384, 349, 55, -55, 19);
    else if (ok) curve(384, 289, 88, 124, 23);
    else curve(384, 292, 52, 48, 18);
    c.globalAlpha = 1;
    c.shadowBlur = 0;
    // Reflected softboxes along the edge of the tinted glass.
    const shine = c.createLinearGradient(0, 0, 0, 176);
    shine.addColorStop(0, 'rgba(241,251,255,.32)');
    shine.addColorStop(1, 'rgba(220,233,255,0)');
    c.fillStyle = shine;
    c.beginPath();
    c.moveTo(0, 0);
    c.lineTo(768, 0);
    c.quadraticCurveTo(557, 110, 0, 204);
    c.fill();
    c.strokeStyle = '#ffffff63';
    c.lineWidth = 8;
    c.beginPath();
    c.moveTo(54, 128);
    c.quadraticCurveTo(75, 48, 173, 38);
    c.stroke();
    map.needsUpdate = true;
  };
}
function helmet(root) {
  const head = group(root, 0, 3.7, 0);
  dome(head, 0, 0, -0.045, 1.634, 1.171, 0.982, pearl, 3.1);
  dome(head, 0, 0, 0.317, 1.57, 1.098, 0.736, silver, 3.14);
  dome(head, 0, 0, 0.367, 1.571, 1.097, 0.704, pearl, 3.14);
  dome(head, 0, 0, 0.678, 1.468, 0.98, 0.487, graph, 3.35);
  // Back of the visor must end behind the display at every point.

  for (const side of [-1, 1]) {
    const ear = group(head, side * 1.52, -0.003, -0.06);
    drum(ear, 0, 0, 0, 0.61, 0.233, rubber, 'x');
    drum(ear, 0.14 * side, 0, 0, 0.565, 0.16, chrome, 'x');
    drum(ear, 0.246 * side, 0, 0, 0.54, 0.265, blue, 'x');
    ring(ear, 0.376 * side, 0, 0, 0.45, 0.03, darkBlue, 'x');
    drum(ear, 0.39 * side, 0, 0, 0.366, 0.04, graph, 'x');
    drum(ear, 0.415 * side, 0, 0, 0.299, 0.048, pearl, 'x');
    drum(ear, 0.447 * side, 0, 0, 0.119, 0.042, blue, 'x');
    for (let i = 0; i < 3; i++)
      block(head, side * (0.81 + 0.11 * i), -0.975, 0.546, 0.055, 0.095, 0.075, rubber, 0.017);
  }
  const aerial = group(head, -0.94, 0.97, -0.12);
  aerial.rotation.z = 0.27;
  drum(aerial, 0, 0.092, 0, 0.146, 0.26, graph);
  drum(aerial, 0, 0.19, 0, 0.156, 0.063, blue);
  drum(aerial, 0, 0.433, 0, 0.052, 0.51, chrome);
  ball(aerial, 0, 0.723, 0, 0.172, 0.172, 0.172, blue);
  const lamp = ball(aerial, -0.045, 0.788, 0.124, 0.049, 0.049, 0.049, cyan);
  return { head, draw: face(head), aerial, lamp };
}
function limb(body, side) {
  // The elbow and wrist inherit shoulder motion. Local +Y points up the arm.
  const arm = group(body, side * 0.903, 2.04, 0);
  arm.scale.setScalar(0.91);
  ball(arm, 0, 0, 0, 0.304, 0.307, 0.307, rubber);
  drum(arm, 0, -0.21, 0, 0.233, 0.45, graph);
  dome(arm, 0, -0.315, 0, 0.297, 0.378, 0.3, pearl, 2.45);
  drum(arm, 0, -0.55, 0, 0.272, 0.125, blue);
  const fore = group(arm, 0, -0.635, 0);
  // Bend toward the visor before swinging the forearm across the chest.
  fore.rotation.order = 'ZXY';
  ball(fore, 0, 0, 0, 0.229, 0.234, 0.229, graph);
  drum(fore, 0, -0.143, 0, 0.207, 0.19, chrome);
  dome(fore, 0, -0.41, 0, 0.278, 0.365, 0.288, shell, 2.65);
  drum(fore, 0, -0.656, 0, 0.241, 0.104, graph);
  drum(fore, 0, -0.714, 0, 0.218, 0.048, blue);
  const hand = group(fore, 0, -0.745, 0);
  dome(hand, 0, -0.146, 0, 0.233, 0.199, 0.206, graph, 2.7);
  for (let i = 0; i < 3; i++) {
    const finger = group(hand, -0.156 + i * 0.156, -0.259, 0);
    finger.rotation.z = (i - 1) * 0.14;
    finger.rotation.x = -0.28;
    dome(finger, 0, -0.087, 0, 0.074, 0.154, 0.139, rubber, 2.5);
    dome(finger, 0, -0.171, 0.063, 0.071, 0.109, 0.089, silver, 2.7);
  }
  const thumb = dome(hand, -side * 0.22, -0.164, 0.106, 0.1, 0.183, 0.107, graph, 2.3);
  thumb.rotation.z = -side * 0.44;
  return { side, arm, fore, hand };
}
function chestBadge(body) {
  const badge = group(body, 0, 1.9, 0.626);
  block(badge, 0, 0, 0, 0.96, 0.565, 0.132, chrome, 0.093);
  block(badge, 0, 0, 0.043, 0.914, 0.517, 0.106, pearl, 0.075);

  // The TUM wordmark is a single connected outline on a 73 × 38 grid.
  // Flip the SVG y-axis so the raised lettering faces out from the chest.
  const outline = new T.Shape();
  outline.moveTo(0, 38);
  for (const [x, y] of [
    [28, 0],
    [28, 31],
    [36, 31],
    [36, 0],
    [73, 0],
    [73, 38],
    [66, 38],
    [66, 7],
    [58, 7],
    [58, 38],
    [51, 38],
    [51, 7],
    [43, 7],
    [43, 38],
    [21, 38],
    [21, 7],
    [14, 7],
    [14, 38],
    [7, 38],
    [7, 7],
    [0, 7],
  ])
    outline.lineTo(x, 38 - y);
  outline.closePath();
  const letters = new T.ExtrudeGeometry(outline, {
    depth: 3,
    bevelThickness: 0.3,
    bevelSize: 0.25,
    bevelSegments: 2,
  });
  letters.translate(-36.5, -19, 0);
  mesh(badge, letters, blue, 0, 0, 0.096).scale.setScalar(0.01);
}

function assistant(scene) {
  const body = group(scene);
  // A tapered breastplate, recessed chest badge and articulated waist.
  drum(body, 0, 2.567, 0, 0.49, 0.5, graph);
  drum(body, 0, 2.51, 0, 0.558, 0.093, blue);
  dome(body, 0, 1.86, 0, 0.91, 0.705, 0.641, pearl, 2.7, 0.17);
  dome(body, 0, 1.211, 0, 0.654, 0.23, 0.502, graph, 2.4);
  drum(body, 0, 1.104, 0, 0.45, 0.127, blue);
  drum(body, 0, 1.005, 0, 0.396, 0.125, rubber, 'y', 0.45);
  ring(body, 0, 0.943, 0, 0.323, 0.039, cyan);
  for (let s of [-1, 1]) {
    const boot = group(body, s * 0.545, 1.033, 0);
    boot.rotation.z = s * 0.16;
    ball(boot, 0, 0.101, 0, 0.255, 0.24, 0.241, graph);
    dome(boot, 0, -0.155, 0.044, 0.329, 0.296, 0.429, shell, 2.85);
    dome(boot, 0, -0.305, 0.047, 0.318, 0.142, 0.408, graph, 2.8);
    dome(boot, 0, -0.36, 0.05, 0.287, 0.103, 0.38, blue, 2.6);
  }
  chestBadge(body);
  for (let i = 0; i < 4; i++)
    block(body, (i - 1.5) * 0.11, 1.483, 0.578, 0.062, 0.047, 0.022, graph, 0.009);
  return { body, ...helmet(body), limbs: [limb(body, -1), limb(body, 1)] };
}

// The character is controlled by one state, so a saved but untested candidate
// cannot trigger the celebration for a successful solve.
export function createScene(view) {
  const renderer = new T.WebGLRenderer({ alpha: true, antialias: true, powerPreference: 'low-power' });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  const canvas = renderer.domElement;
  canvas.setAttribute('aria-hidden', 'true');
  view.append(canvas);
  const scene = new T.Scene(),
    camera = new T.PerspectiveCamera(26, 1, 0.1, 80);
  lightStudio(scene);
  const shade = pedestal(scene),
    bot = assistant(scene);
  const { body, head, limbs, draw, aerial, lamp } = bot;
  const reduce = matchMedia('(prefers-reduced-motion: reduce)');
  const gaze = { x: 0, y: 0 };
  let mood = 'idle',
    since = 0,
    yaw = -0.21,
    pitch = 0.175,
    zoom = 1,
    drag,
    frame,
    last = 0;
  let width = 0,
    height = 0,
    active = true;
  const orbit = group(scene, 0, 3.55, 0);
  const streak = new T.MeshBasicMaterial({ color: tumBlue, transparent: true, opacity: 0.32 });
  for (let i = 0; i < 2; i++) {
    const arc = mesh(orbit, new T.TorusGeometry(2.48, 0.013, 8, 90, 2.4), streak, 0, 0, 0);
    arc.rotation.set(PI / 2, 0, i * PI);
    for (let k = 0; k < 3; k++) {
      let size = 0.085 - k * 0.019,
        a = i * PI - 0.114 * k;
      ball(orbit, 2.48 * Math.cos(a), 0, 2.48 * Math.sin(a), size, size, size, k ? pearl : blue);
    }
  }
  const bits = Array.from({ length: 24 }, (_, i) =>
    block(scene, 0, 0, 0, 0.087, 0.194, 0.036, [blue, cyan, chrome, blue][i % 4], 0.01),
  );
  function layout() {
    width = view.clientWidth;
    height = view.clientHeight;
    if (!width || !height) return;
    renderer.setSize(width, height, false);
    camera.aspect = width / height;
    const usable = height - (height < 545 ? 140 : height < 720 ? 195 : 235);
    const span = Math.max((6.6 * height) / Math.max(usable, 210), 6.52 / camera.aspect);
    camera.fov = (360 / PI) * Math.atan(span / 34);
    camera.updateProjectionMatrix();
    request();
  }
  function request() {
    if (!frame && active && width && height && !document.hidden) frame = requestAnimationFrame(animate);
  }
  function animate(now) {
    frame = null;
    if (!active || !width || !height || document.hidden) return;
    const still = reduce.matches;
    const busy = ['solve', 'generate', 'repair'].includes(mood),
      ok = mood === 'happy',
      bad = mood === 'sad';
    const elapsed = (now - last) / 1000,
      age = (now - since) / 1000;
    if (!still && !drag && elapsed < 1 / (busy || age < 2 ? 30 : 10)) {
      request();
      return;
    }
    last = now;
    const t = still ? 0 : now / 1000;
    const mix = still ? 1 : 1 - Math.exp(-Math.min(0.1, elapsed) * 9);
    function ease(obj, axis, target) {
      obj[axis] += (target - obj[axis]) * mix;
    }
    const up = ok && !still ? Math.max(0, Math.sin(age * 8)) * Math.exp(-age * 1.1) : 0;
    const jump = up * 0.34;
    camera.position.set(
      17 * Math.sin(yaw) * Math.cos(pitch),
      2.34 + 17 * Math.sin(pitch),
      17 * Math.cos(yaw) * Math.cos(pitch),
    );
    camera.lookAt(0, 2.34, 0);
    camera.zoom = zoom;
    camera.updateProjectionMatrix();
    const drift = still ? 0 : 0.062 * Math.sin(t * 2.35);
    ease(body.position, 'y', drift + jump + (bad ? -0.19 : busy ? 0.045 : 0));
    shade.material.opacity = 0.53 - (drift + jump) * 0.55;
    body.rotation.y = still ? 0 : Math.sin(t * 1.08) * 0.043;
    ease(
      head.rotation,
      'x',
      bad
        ? 0.092
        : busy
          ? -0.256 + 0.045 * Math.cos(2 * t)
          : -0.128 + gaze.y * 0.079 + 0.028 * Math.sin(1.7 * t),
    );
    ease(
      head.rotation,
      'z',
      bad
        ? -0.116
        : busy
          ? 0.14 + 0.062 * Math.cos(t * 2)
          : ok
            ? 0.089
            : -0.043 + 0.031 * Math.sin(t * 1.68),
    );
    ease(head.rotation, 'y', busy ? -0.15 + 0.133 * Math.sin(t * 1.8) : -0.056 + gaze.x * 0.16);
    aerial.rotation.z = 0.24 + 0.068 * Math.sin(t * (busy ? 6 : 2.56));
    lamp.scale.setScalar(0.05 + (busy ? 0.021 * Math.sin(t * 6) : 0));
    for (const { side, arm, fore, hand } of limbs) {
      const wave = mood === 'idle' && side === 1,
        chin = busy && side === -1;
      let shoulder = 0.27 + 0.06 * Math.sin(t * 1.62),
        bend = 0.09,
        reach = 0.24;
      if (wave) {
        shoulder = 1.04;
        bend = 1.18 + 0.14 * Math.sin(t * 3);
        reach = 0.47;
      }
      if (chin) {
        shoulder = 0.38;
        bend = -2.22;
        reach = 0.82;
      }
      if (busy && !chin) {
        shoulder = 0.37;
        bend = 0.48;
        reach = 0.4;
      }
      if (ok) {
        shoulder = 1.61 + jump;
        bend = 0.42 + 0.14 * Math.cos(t * 3);
        reach = 0.28;
      }
      if (bad) {
        shoulder = 0.186;
        bend = 0.04;
        reach = 0.11;
      }
      if (mood === 'ready' && side === 1) {
        shoulder = 0.95;
        bend = 0.82;
        reach = 0.44;
      }
      ease(arm.rotation, 'z', side * shoulder);
      ease(arm.rotation, 'x', -reach);
      ease(fore.rotation, 'z', side * bend);
      ease(fore.rotation, 'x', chin ? -1 : -0.18);
      ease(hand.rotation, 'z', wave ? 0.23 * Math.sin(t * 3.1) : 0.05 * side);
    }
    orbit.visible = busy;
    orbit.rotation.set(0.21, 1.7 * t, 0.21);
    bits.forEach((b, i) => {
      const f = (age - (i % 5) * 0.084) / 1.78;
      b.visible = ok && !still && f >= 0 && f < 1;
      if (b.visible) {
        b.position.set(
          (i % 2 ? 1 : -1) * (1 + f * (1 + (i % 6) * 0.54)),
          2.2 + f * (10 + (i % 7) * 0.63) - 14 * f * f,
          0.24 + Math.sin(i * 53) * 1.24,
        );
        b.rotation.set(i + t * 2, t * 7 + i, i + f * 3);
        b.scale.setScalar(Math.min(1, (1 - f) * 3));
      }
    });
    draw(mood, t, age, still);
    renderer.render(scene, camera);
    if (!still) request();
  }
  function reset() {
    yaw = -0.21;
    pitch = 0.175;
    zoom = 1;
    gaze.x = 0;
    gaze.y = 0;
    request();
  }
  canvas.addEventListener('pointerdown', (e) => {
    drag = { x: e.clientX, y: e.clientY, yaw, pitch };
    canvas.setPointerCapture(e.pointerId);
  });
  canvas.addEventListener('pointermove', (e) => {
    if (drag) {
      yaw = drag.yaw - (e.clientX - drag.x) * 0.008;
      pitch = T.MathUtils.clamp(drag.pitch + (e.clientY - drag.y) * 0.006, -0.08, 0.88);
      request();
    } else if (!reduce.matches) {
      const bounds = canvas.getBoundingClientRect();
      gaze.x = (2 * (e.clientX - bounds.left)) / width - 1;
      gaze.y = (2 * (e.clientY - bounds.top)) / height - 1;
    }
  });
  canvas.addEventListener('pointerleave', () => {
    gaze.x = 0;
    gaze.y = 0;
  });
  canvas.addEventListener('lostpointercapture', () => (drag = null));
  canvas.addEventListener(
    'wheel',
    (e) => {
      if (e.ctrlKey || innerWidth < 761) return;
      e.preventDefault();
      zoom = T.MathUtils.clamp(zoom * Math.exp(-e.deltaY * 0.0012), 0.68, 1.65);
      request();
    },
    { passive: false },
  );
  const resize=new ResizeObserver(layout); resize.observe(view);
  const visibility=new IntersectionObserver(([entry]) => {
    active = entry.isIntersecting;
    request();
  }); visibility.observe(view);
  document.addEventListener('visibilitychange', request);
  reduce.addEventListener('change', request);
  layout();
  return {
    reset,
    dispose(){
      active=false;
      cancelAnimationFrame(frame);
      resize.disconnect(); visibility.disconnect();
      document.removeEventListener('visibilitychange',request);
      reduce.removeEventListener('change',request);
      scene.traverse(o=>{
        o.geometry?.dispose();
        for(const m of [o.material].flat()) {m?.map?.dispose();m?.dispose();}
      });
      renderer.dispose(); renderer.forceContextLoss(); canvas.remove();
    },
    express(next) {
      if (mood === next) return;
      mood = next;
      since = performance.now();
      reset();
    },
  };
}
