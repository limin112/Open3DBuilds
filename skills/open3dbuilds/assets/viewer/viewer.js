'use strict';
const $ = (id) => document.getElementById(id);
const T = Engine,
  V = (x = 0, y = 0, z = 0) => new T.Vector3(x, y, z),
  M = () => new T.Matrix4();
const { report: r, meshes, fields, machines = {}, printerGroups = [] } = JSON.parse($('project').textContent);
for (const m of [machines.common, r.machine])
  if (m?.id === 'common' || (m === machines.common && m))
    m.name = L('全部内置机型的共用范围', 'Any listed printer');
const live = document.documentElement.dataset.live === '1',
  stage = $('stage'),
  canvas = $('world'),
  panel = $('panel');
const esc = (v) =>
  String(v ?? '').replace(
    /[&<>"']/g,
    (k) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[k],
  );
const num = (x, n = 2) => Number(x.toFixed(n)).toString(),
  size = (v) => v.map((x) => num(x)).join(' × '),
  fmt = (b) => (b > 1048576 ? (b / 1048576).toFixed(1) + ' MB' : Math.max(1, Math.round(b / 1024)) + ' KB');
const raw = (b) => Uint8Array.from(atob(b), (ch) => ch.charCodeAt(0)),
  floats = (b) => new Float32Array(raw(b).buffer),
  ints = (b) => new Uint32Array(raw(b).buffer);
const proc = {
  print: L('打印', 'Print'),
  cut: L('切割', 'Cut'),
  buy: L('采购', 'Buy'),
  reference: L('参照', 'Reference'),
};
const icons = {
  design: 'M3 7 12 2 21 7 12 12Z M3 7V17L12 22 21 17V7 M12 12V22',
  try: 'M8 3H16 M10 3V9L3.8 19A1.5 1.5 0 0 0 5 21H19A1.5 1.5 0 0 0 20.2 19L14 9V3 M8 14H16',
  make: 'M3 10H21V21H3Z M8 10V4H16V10 M3 15H21 M10 14V17H14V14',
  down: 'M12 3V15 M7 10L12 15 17 10 M4 15V20H20V15',
  chevron: 'M6 9 12 15 18 9',
  x: 'M6 6L18 18M18 6 6 18',
  pointer: 'M5 3 20 12 13 13 10 20Z M13 13 19 20',
  measure: 'M2 16 16 2 22 8 8 22Z M6 12 9 15 M10 8 13 11 M14 4 17 7',
  pin: 'M20 10C20 15 12 22 12 22S4 15 4 10A8 8 0 1 1 20 10 M15 10a3 3 0 1 1-6 0a3 3 0 1 1 6 0',
  sketch: 'M3 20 4.5 14.5 16 3 21 8 9.5 19.5Z M13 6 18 11 M3 20 2.5 21 M13 21H22',
  explode: 'M3 6 12 2 21 6 12 10Z M3 12 12 16 21 12 M3 18 12 22 21 18',
  section:
    'M12 2 21 7V17L12 22 3 17V7Z M12 2V22 M3 7 12 12 21 7 M4 11 7 9 M4 15 10 11 M6 18 12 14 M9 20 12 18',
  dims: 'M3 6H21 M3 3V9 M21 3V9 M3 13H21V21H3Z M6 4 4 6 6 8 M18 4 20 6 18 8',
  edges: 'M3 7 12 2 21 7V17L12 22 3 17Z M3 7 12 12 21 7 M12 12V22 M3 17 12 12 M21 17 12 12 M12 2V12',
  plus: 'M12 5V19 M5 12H19',
  minus: 'M5 12H19',
  home: 'M4 9V4H9 M15 4H20V9 M4 15V20H9 M15 20H20V15 M9 9H15V15H9Z',
  photo: 'M3 7H7L9 4H15L17 7H21V20H3Z M16 13A4 4 0 1 1 8 13A4 4 0 1 1 16 13',
  eye: 'M2 12Q12 -3 22 12Q12 27 2 12Z M15 12a3 3 0 1 1-6 0a3 3 0 1 1 6 0',
  off: 'M3 3 21 21M10 5Q17 5 22 12L19 16 M5 8 2 12Q8 21 16 18 M10 10A3 3 0 0 0 14 14',
  play: 'M7 4 20 12 7 20Z',
  pause: 'M7 5V19M17 5V19',
  reset: 'M4 10A8 8 0 1 1 5 17 M4 4V10H10',
  check: 'M4 12 9 17 20 6',
  clock: 'M21 12a9 9 0 1 1-18 0a9 9 0 1 1 18 0 M12 6V12L16 15',
  help: 'M21 12a9 9 0 1 1-18 0a9 9 0 1 1 18 0 M9 9a3 3 0 1 1 5 2l-2 2v1M12 17h.01',
};
const ico = (key, n = 17) =>
  `<svg width="${n}" height="${n}" viewBox="0 0 24 24" fill="${key === 'play' ? 'currentColor' : 'none'}" stroke="currentColor" stroke-width="${key === 'pause' ? 3.5 : 1.75}" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${icons[key]}"/></svg>`;
const btn = (act, icon, label = '', cls = 'flat', tip = label) =>
  `<button data-act="${esc(act)}" aria-label="${esc(tip)}" title="${esc(tip)}" class="${cls}${label ? '' : ' icon'}">${icon ? ico(icon) : ''}${esc(label)}</button>`;
const sub = (title, content, right = '') =>
  `<div class="block"><div class="between"><h2>${esc(title)}</h2>${right}</div>${content}</div>`;
const pair = (k, v) => `<div class="readout"><span>${esc(k)}</span><b>${esc(v)}</b></div>`;
const swatch = (p) => `<i class="swatch" style="--c:${colorOf(p)}"></i>`;
const warn = (t) => `<div class="warning">${esc(t)}</div>`;
const fileButton = (name) =>
  r.files[name] || name === 'report.json'
    ? `<button class="download" data-act="file:${esc(name)}"><span>${esc(name.split('/').pop())}</span><small>${r.files[name] ? fmt(r.files[name].bytes) : ''}</small>${ico('down', 15)}</button>`
    : '';
const items = (a) => (a.length ? `<ul>${a.map((v) => `<li>${esc(v)}</li>`).join('')}</ul>` : '');
const range = (id, value, max = 100, step = 1, min = 0, label = L('位置', 'Position')) =>
  `<input type="range" id="${id}" min="${min}" max="${max}" value="${value}" step="${step}" aria-label="${esc(label)}">`;
const parts = r.parts,
  find = (id) => parts.find((p) => p.id === id),
  physical = parts.filter((p) => p.process !== 'reference'),
  hasDrive = Boolean(r.driver.span);
const trialPaths = [{ driver: r.driver, interference: r.interference }, ...(r.scenes || [])];
let pathIndex = 0,
  spin = null,
  impulseGain = 1;
const drive = () => trialPaths[pathIndex].driver;
const moving = (p) => (pathIndex ? trialPaths[pathIndex].motions[p.id] || {} : p.motion);
let settings = structuredClone(r.settings);
settings.sketches ??= [];
const printParts = parts.filter((p) => p.process === 'print');
const colorOf = (p) => settings.colors?.[p.id] || p.color;
const checked = (p) => !settings.printIds || settings.printIds.includes(p.id);
let plan = r.beds ? planPlates(parts, settings, r.gap) : null,
  planChanged = false,
  openParts = false;
let tab = 'design',
  mode = 'pointer',
  hidden = new Set(),
  selected = '',
  group = [],
  comments = [],
  points = [],
  dims = false,
  edges = false;
let exploded = 0,
  section = false,
  sectionAxis = 1,
  sectionPos = 50,
  flip = true,
  travel = 0,
  playing = false,
  direction = 1,
  bed = 0;
let trial = hasDrive ? 'drive' : r.studies.length ? 'stress' : 'rigid',
  study = 0,
  scale = 1,
  forceFactor = 1;
let frameTravel = false,
  hold,
  busy = false,
  zipData,
  sketch,
  motion,
  fieldObject,
  fieldGeom,
  fieldExtras = [],
  fieldLabels = [],
  markerCache = [],
  dirty = true;
let last = performance.now(),
  frame = 0;
const initialSize = V(...r.size),
  baseCenter = V(...r.bounds[0]).lerp(V(...r.bounds[1]), 0.5),
  span = initialSize.length();
const toast = (message, duration = 3300) => {
  clearTimeout(hold);
  $('toast').textContent = message;
  $('toast').className = 'show';
  hold = setTimeout(() => ($('toast').className = ''), duration);
};
function dialog(title, body) {
  $('dcontent').innerHTML =
    `<div class="between"><h2>${esc(title)}</h2>${btn('close', 'x', '', 'flat', L('关闭', 'Close'))}</div>` +
    body;
  if (!$('dialog').open) $('dialog').showModal();
}
function save(bytes, name, type = 'application/octet-stream') {
  const link = document.createElement('a'),
    url = URL.createObjectURL(new Blob([bytes], { type }));
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 15000);
}
/** With the canvas running, a note goes straight to the agent. */
async function tellAgent({ part, point, normal, radiusMm, text }) {
  const area = radiusMm ? L(`（半径 ${radiusMm} mm 内）`, ` (within ${radiusMm} mm)`) : '';
  const body = JSON.stringify({ part, label: find(part).label, point, normal, text: text + area });
  const headers = { 'Content-Type': 'application/json' };
  const sent = await fetch('../note', { method: 'POST', headers, body }).catch(() => ({ ok: false }));
  toast(
    sent.ok
      ? L('批注已送到画布，智能体会在下一步读取', 'Sent to the canvas. The agent reads it at its next step')
      : L(
          '没有送达画布，可用修改单导出',
          'Not delivered to the canvas. You can export a change request instead',
        ),
  );
}
const when = (time) =>
  new Date(time).toLocaleString(lang === 'zh' ? 'zh-CN' : 'en', { dateStyle: 'medium', timeStyle: 'short' });
const archive = () => (zipData ??= raw($('archive').textContent.trim()));
function downloadFile(name) {
  const result = T.unzipSync(archive(), { filter: (q) => q.name === name });
  if (!result[name]) return toast(L('制作包中没有该文件', 'This file is not in the package'));
  save(result[name], name.split('/').pop());
}
$('download').innerHTML = ico('down') + L('<span>下载制作包</span>', '<span>Download</span>');
$('download').title = L(
  '下载全部制作文件和工程源文件',
  'Download all production files and the project source',
);
$('download').setAttribute('aria-label', L('下载制作包', 'Download package'));
function saveOriginal() {
  save(archive(), `build-${r.version}.zip`, 'application/zip');
}
$('download').onclick = () => {
  if (!plateError && !geometryPending() && !planChanged) return saveOriginal();
  const reason = plateError
    ? L(
        '上次排盘未成功。请先在「制作」中确认机型。',
        'The last layout failed. Choose a printer under “Make” first.',
      )
    : geometryPending()
      ? L('几何尺寸或草图尚未重建。', 'Dimensions or sketches are not rebuilt yet.')
      : L('当前排盘已改变。', 'The current layout has changed.');
  const original = r.beds
    ? L('保存时的机型为 ', 'The saved version uses ') +
      r.machine.name +
      L('，共 ', ', ') +
      r.beds +
      L(' 盘。', ' plates.')
    : '';
  const current =
    planChanged && !plateError && !geometryPending()
      ? btn('currentPlates', 'down', L('下载当前排盘 ZIP', 'Download current plates as ZIP'), 'solid')
      : '';
  dialog(
    L('选择下载内容', 'Choose a download'),
    `<p>${esc(reason)}${L('原版制作包不包含未重建的修改。', 'The original package does not include changes that were not rebuilt. ')}${esc(original)}</p><div class="actions">${current}${btn('originalKit', 'down', L('下载原版制作包', 'Download original package'), 'small')}</div>`,
  );
};
$('version').innerHTML = ico('clock', 15) + esc(r.version) + ico('chevron', 13);
$('brand').textContent = 'Open3DBuilds';
$('tagline').textContent = L('3D 制作台', '3D studio');
stage.setAttribute('aria-label', L('三维工作区', '3D workspace'));
canvas.setAttribute('aria-label', L('交互式三维模型', 'Interactive 3D model'));
$('axis').title = L('点击坐标轴查看正交视图', 'Click an axis for a straight view');
$('language').textContent = lang === 'zh' ? 'EN' : '中';
$('language').title = L('切换到英文', 'Switch to Chinese');
$('language').onclick = () => {
  remember(lang === 'zh' ? 'en' : 'zh');
  location.reload();
};
$('back').hidden = !live;
$('back').onclick = (event) => {
  // The canvas is still open in the tab that opened this one.
  if (!window.opener || window.opener.closed) return;
  event.preventDefault();
  window.close();
};
$('back').textContent = L('‹ 画布', '‹ Canvas');
$('version').title = L('版本与编辑说明', 'Versions and help');
$('version').onclick = showHistory;
$('meta').innerHTML =
  `<h1>${esc(r.title)}</h1><div class="spec">${size(r.size)} mm<i></i><span>${many(physical.length, '个零件', 'part')}</span></div>`;
$('hint').textContent = L(
  '拖动旋转　滚轮缩放　右键平移',
  'Drag to rotate　Scroll to zoom　Right-drag to pan',
);
const plain = T.drawsWithoutCard();
function makeRenderer() {
  try {
    return new T.WebGLRenderer({ canvas, antialias: !plain, alpha: true, preserveDrawingBuffer: true });
  } catch (err) {
    $('failure').hidden = false;
    $('failure').textContent = L(
      '当前浏览器无法启动 WebGL 2。请在支持硬件加速的浏览器中打开。右上角仍可下载完整制作包。',
      'This browser cannot start WebGL 2. Open the page in a browser with hardware acceleration. The package can still be downloaded at the top right.',
    );
    throw err;
  }
}
const renderer = makeRenderer(),
  scene = new T.Scene(),
  camera = new T.OrthographicCamera(-1, 1, 1, -1, 0.01, span * 60);
renderer.outputColorSpace = T.SRGBColorSpace;
renderer.shadowMap.enabled = !plain;
renderer.shadowMap.type = T.VSMShadowMap;
renderer.localClippingEnabled = true;
camera.up.set(0, 0, 1);
const controls = new T.OrbitControls(camera, canvas);
controls.enableDamping = false;
controls.zoomToCursor = true;
controls.screenSpacePanning = true;
controls.addEventListener('change', () => (dirty = true));
const env = new T.PMREMGenerator(renderer),
  room = new T.RoomEnvironment();
scene.environment = env.fromScene(room, 0.04).texture;
scene.environmentIntensity = 0.21;
room.dispose();
env.dispose();
const sky = new T.HemisphereLight(0xf7fcff, 0xffefd8, 0.73);
const sun = new T.DirectionalLight(0xfff6ec, 1.85);
const fill = new T.DirectionalLight(0xe5f5ff, 0.36);
fill.position.set(2, 1.5, 2);
sun.castShadow = true;
sun.shadow.mapSize.set(1024, 1024);
sun.shadow.radius = 5;
sun.shadow.blurSamples = 12;
sun.shadow.normalBias = span * 0.001;
sun.shadow.bias = -0.00022;
scene.add(sky, sun, sun.target, fill);
const floor = new T.Mesh(
  new T.PlaneGeometry(span * 30, span * 30),
  new T.ShadowMaterial({ color: 0x1b3837, opacity: exploded ? 0.055 : 0.14 }),
);
floor.receiveShadow = true;
scene.add(floor);
const plate = new T.Group();
scene.add(plate);
const lineMaterial = (color, opacity = 1) =>
  new T.LineBasicMaterial({ color, transparent: opacity < 1, opacity });
function segments(values, material) {
  return new T.LineSegments(
    new T.BufferGeometry().setAttribute('position', new T.Float32BufferAttribute(values, 3)),
    material,
  );
}
function plateObject() {
  if (!r.beds) return;
  while (plate.children.length) disposeObject(plate.children[0]);
  let [w, h] = plan.bed;
  const base = new T.Mesh(
    new T.BoxGeometry(w, h, Math.min(w, h) * 0.012),
    new T.MeshStandardMaterial({ color: 0xe3eae7, roughness: 0.8 }),
  );
  base.position.set(w / 2, h / 2, -Math.min(w, h) * 0.006 - 0.1);
  base.receiveShadow = true;
  plate.add(base);
  const pts = [];
  for (let i = 0; i <= w; i += 10) pts.push(i, 0, -0.05, i, h, -0.05);
  for (let i = 0; i <= h; i += 10) pts.push(0, i, -0.05, w, i, -0.05);
  plate.add(segments(pts, lineMaterial(0x93aba2, 0.48)));
  const edge = plan.machine.margin + plan.machine.reserve;
  const boxes = (x, y, w, h, color) => {
    const lines = [
      x,
      y,
      -0.01,
      x + w,
      y,
      -0.01,
      x + w,
      y,
      -0.01,
      x + w,
      y + h,
      -0.01,
      x + w,
      y + h,
      -0.01,
      x,
      y + h,
      -0.01,
      x,
      y + h,
      -0.01,
      x,
      y,
      -0.01,
    ];
    plate.add(segments(lines, lineMaterial(color, 0.87)));
  };
  boxes(edge, edge, w - 2 * edge, h - 2 * edge, 0x1d8577);
  for (const [x, y, x2, y2] of plan.machine.exclude) {
    const block = new T.Mesh(
      new T.PlaneGeometry(x2 - x, y2 - y),
      new T.MeshBasicMaterial({ color: 0xe47848, transparent: true, opacity: 0.8, side: T.DoubleSide }),
    );
    block.position.set((x + x2) / 2, (y + y2) / 2, 0);
    plate.add(block);
    const safe = Math.max(plan.machine.margin, r.gap) + plan.machine.reserve;
    const lo = Math.max(0, x - safe),
      bottom = Math.max(0, y - safe);
    boxes(lo, bottom, Math.min(w, x2 + safe) - lo, Math.min(h, y2 + safe) - bottom, 0xb9411d);
  }
}
plateObject();
const nodes = new Map(),
  clipPlane = new T.Plane(),
  clipMat = lineMaterial(0xd75c29);
const contours = new T.Group();
scene.add(contours);
for (const p of parts) {
  const src = meshes[p.id];
  const geo = new T.BufferGeometry();
  geo.setAttribute('position', new T.BufferAttribute(floats(src.vertices), 3));
  geo.setIndex(new T.BufferAttribute(ints(src.faces), 1));
  geo.computeBoundingBox();
  const smooth = T.toCreasedNormals(geo, Math.PI * 0.24);
  const mat = new T.MeshStandardMaterial({
    color: p.color,
    roughness: p.roughness,
    metalness: p.metallic,
    side: T.DoubleSide,
  });
  if (p.process === 'reference') {
    mat.transparent = true;
    mat.opacity = 0.3;
    mat.depthWrite = false;
    // Where it touches another part, its own face goes behind. Otherwise both flicker.
    mat.polygonOffset = true;
    mat.polygonOffsetFactor = mat.polygonOffsetUnits = 3;
  }
  const mesh = new T.Mesh(smooth, mat);
  mesh.matrixAutoUpdate = false;
  mesh.name = p.id;
  mesh.castShadow = mesh.receiveShadow = p.process !== 'reference';
  const lines = new T.LineSegments(new T.EdgesGeometry(geo, 25), lineMaterial(0x163c37, 0.3));
  mesh.add(lines);
  scene.add(mesh);
  nodes.set(p.id, { p, mesh, lines, geo, mat });
}
function transform(p, t = travel, x = exploded) {
  const m = moving(p);
  if (bed && plan.rows.get(p.id)?.plate === bed) return plan.rows.get(p.id).matrix.clone();
  const a = M();
  if (m.axis) {
    const pivot = V(...m.pivot);
    let angle, trans;
    if (m.frames) {
      const f = m.frames;
      let j = 1;
      while (j < f.length - 1 && f[j][0] < t) j++;
      const lo = f[j - 1],
        hi = f[j],
        s = (t - lo[0]) / (hi[0] - lo[0]);
      angle = lo[1] + s * (hi[1] - lo[1]);
      trans = V(...lo.slice(2))
        .lerp(V(...hi.slice(2)), s)
        .add(pivot);
    } else {
      angle = m.degrees * t;
      trans = pivot.clone().addScaledVector(V(...m.slide), t);
    }
    a.makeTranslation(...trans.toArray())
      .multiply(M().makeRotationAxis(V(...m.axis), (angle * Math.PI) / 180))
      .multiply(M().makeTranslation(...pivot.negate().toArray()));
  }
  const delta = V(...p.explode).multiplyScalar(x);
  return M()
    .makeTranslation(...delta.toArray())
    .multiply(a);
}
function disposeObject(obj) {
  obj.traverse((v) => {
    if (v.geometry) v.geometry.dispose();
    if (v.material && v.material !== clipMat) v.material.dispose();
  });
  obj.removeFromParent();
}
function updateSection() {
  while (contours.children.length) disposeObject(contours.children[0]);
  const a = sectionAxis,
    normal = V().setComponent(a, flip ? 1 : -1),
    value = r.bounds[0][a] + (r.size[a] * sectionPos) / 100;
  clipPlane.set(normal, flip ? -value : value);
  for (const { mesh, lines, mat, geo } of nodes.values()) {
    mat.clippingPlanes = lines.material.clippingPlanes = section ? [clipPlane] : [];
    mat.clipShadows = true;
    if (!section || !mesh.visible) continue;
    const plane = clipPlane.clone().applyMatrix4(mesh.matrix.clone().invert()),
      v = geo.attributes.position,
      ix = geo.index.array;
    const coords = [],
      tri = [V(), V(), V()],
      dist = [0, 0, 0],
      point = V();
    for (let i = 0; i < ix.length; i += 3) {
      for (let j = 0; j < 3; j++) {
        tri[j].fromBufferAttribute(v, ix[i + j]);
        dist[j] = plane.distanceToPoint(tri[j]);
      }
      if (dist[0] < 0 === dist[1] < 0 && dist[1] < 0 === dist[2] < 0) continue;
      for (let j = 0; j < 3; j++) {
        const k = (j + 1) % 3;
        if (dist[j] < 0 !== dist[k] < 0) {
          point
            .copy(tri[j])
            .lerp(tri[k], dist[j] / (dist[j] - dist[k]))
            .applyMatrix4(mesh.matrix);
          coords.push(point.x, point.y, point.z);
        }
      }
    }
    contours.add(segments(coords, clipMat));
  }
  dirty = true;
}
function updateScene(sectionChanged = true) {
  plate.visible = !!bed;
  for (const { mesh, lines, mat, p } of nodes.values()) {
    mesh.visible = !fieldObject && (bed ? plan.rows.get(p.id)?.plate === bed : !hidden.has(p.id));
    mat.color.set((bed && plan.rows.get(p.id)?.color) || colorOf(p));
    const active = selected === p.id || group.includes(p.id);
    mat.emissive.setHex(active ? 0x753211 : 0);
    mat.emissiveIntensity = active ? 0.56 : 0;
    lines.visible = edges || active;
    lines.material.color.setHex(active ? 0x953917 : 0x183d39);
    lines.material.opacity = active ? 0.8 : 0.28;
    mesh.matrix.copy(transform(p));
    mesh.matrixWorldNeedsUpdate = true;
  }
  if (sectionChanged) updateSection();
  dirty = true;
}
function boundsOfScene() {
  let b = new T.Box3();
  for (const { mesh, p, geo } of nodes.values()) {
    if (!mesh.visible) continue;
    b.union(geo.boundingBox.clone().applyMatrix4(mesh.matrix));
    if (hasDrive && frameTravel && !exploded && !bed && moving(p).axis) {
      for (let j = 0; j <= 12; j++) b.union(geo.boundingBox.clone().applyMatrix4(transform(p, j / 12, 0)));
    }
  }
  if (fieldObject) b.setFromObject(fieldObject).expandByScalar(span * 0.08);
  if (bed) b.expandByPoint(V()).expandByPoint(V(plan.bed[0], plan.bed[1], 0));
  return b.isEmpty() ? new T.Box3(V(...r.bounds[0]), V(...r.bounds[1])) : b;
}
function lightAt(center, rad, bottom) {
  sun.position.copy(center).add(V(-1.2, -1.65, 3.3).multiplyScalar(rad));
  sun.target.position.copy(center);
  Object.assign(sun.shadow.camera, {
    left: -rad,
    right: rad,
    bottom: -rad,
    top: rad,
    near: rad * 0.4,
    far: rad * 7,
  });
  sun.shadow.camera.updateProjectionMatrix();
  floor.position.set(center.x, center.y, bottom - span * 0.0015);
  floor.visible = !bed && !fieldObject;
  floor.material.opacity = exploded ? 0.045 : 0.16;
}
function fit(dir, resetZoom = true) {
  let w = stage.clientWidth,
    h = stage.clientHeight;
  if (!w || !h) return;
  const b = boundsOfScene(),
    c = b.getCenter(V()),
    rad = Math.max(1, b.getSize(V()).length());
  const eye = dir ? V(...dir).normalize() : camera.position.clone().sub(controls.target).normalize();
  if (eye.lengthSq() === 0) eye.copy(V(...r.view));
  camera.up.copy(Math.abs(eye.z) > 0.999 ? V(0, eye.z > 0 ? 1 : -1, 0) : V(0, 0, 1));
  camera.position.copy(c).addScaledVector(eye, rad * 4);
  controls.target.copy(c);
  camera.lookAt(c);
  camera.near = 0.001;
  camera.far = Math.max(rad * 40, span * 15);
  camera.updateMatrixWorld(true);
  const viewBox = new T.Box3();
  const local = M(),
    pt = V();
  function project(geo, mat, quick = false) {
    local.multiplyMatrices(camera.matrixWorldInverse, mat);
    const pos = geo.attributes.position;
    for (let i = 0; i < pos.count; i += quick ? Math.max(1, Math.floor(pos.count / 1600)) : 1)
      viewBox.expandByPoint(pt.fromBufferAttribute(pos, i).applyMatrix4(local));
  }
  if (fieldObject || bed || motion) viewBox.copy(b).applyMatrix4(camera.matrixWorldInverse);
  else
    for (const { mesh, p, geo } of nodes.values()) {
      if (!mesh.visible) continue;
      project(geo, mesh.matrix);
      if (hasDrive && frameTravel && !exploded && moving(p).axis)
        for (let j = 0; j <= 12; j++) project(geo, transform(p, j / 12, 0), true);
    }
  if (viewBox.isEmpty()) viewBox.copy(b).applyMatrix4(camera.matrixWorldInverse);
  const mob = matchMedia('(max-width:800px)').matches;
  const tall = h >= 520,
    availW = Math.max(w * 0.6, w - (mob ? 66 : Math.max(140, w * 0.2))),
    availH = Math.max(h * 0.4, h - (tall ? 245 : mob ? 185 : 170));
  const extent = viewBox.getSize(V()),
    mid = viewBox.getCenter(V());
  const ratio = Math.max(extent.x / availW, extent.y / availH, 0.0001);
  const centerX = mob ? 12 : 17,
    centerY = mob ? 10 : 11;
  camera.left = mid.x - ratio * (w / 2 + centerX);
  camera.right = camera.left + w * ratio;
  camera.top = mid.y + ratio * (h / 2 - centerY);
  camera.bottom = camera.top - h * ratio;
  if (resetZoom) camera.zoom = 1;
  camera.updateProjectionMatrix();
  controls.update();
  lightAt(c, rad * 0.83, motion ? r.bounds[0][2] : b.min.z);
  dirty = true;
}
function resize() {
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2.5));
  renderer.setSize(stage.clientWidth, stage.clientHeight, false);
  fit(null, false);
}

const axis = $('axis'),
  brush = axis.getContext('2d');
let directions = [];
function drawAxis() {
  brush.clearRect(0, 0, 184, 184);
  const inv = camera.quaternion.clone().invert();
  directions = [];
  for (const [index, color] of ['#c56145', '#3f8865', '#517eab'].entries()) {
    for (const sign of [-1, 1]) {
      const dir = V().setComponent(index, sign);
      const { x, y, z } = dir.clone().applyQuaternion(inv);
      directions.push({ x: 92 + x * 62, y: 92 - y * 62, z, dir, color, label: 'XYZ'[index], sign });
    }
  }
  directions.sort((a, b) => a.z - b.z);
  for (const a of directions) {
    brush.strokeStyle = a.color;
    brush.lineWidth = 3;
    brush.globalAlpha = a.sign === 1 ? 0.86 : 0.35;
    brush.beginPath();
    brush.moveTo(92, 92);
    brush.lineTo(a.x, a.y);
    brush.stroke();
    brush.fillStyle = a.color;
    brush.beginPath();
    brush.arc(a.x, a.y, a.sign > 0 ? 16 : 7, 0, Math.PI * 2);
    brush.fill();
    if (a.sign > 0) {
      brush.font = '600 18px Arial';
      brush.textAlign = 'center';
      brush.textBaseline = 'middle';
      brush.fillStyle = '#fff';
      brush.fillText(a.label, a.x, a.y + 1);
    }
  }
}
axis.onclick = (e) => {
  const rect = axis.getBoundingClientRect();
  const q = [...directions]
    .reverse()
    .find(
      (a) =>
        Math.hypot(
          a.x - ((e.clientX - rect.left) * 184) / rect.width,
          a.y - ((e.clientY - rect.top) * 184) / rect.height,
        ) < 21,
    );
  fit(q ? q.dir.toArray() : r.view);
};
function screen(v) {
  const p = v.clone().project(camera);
  return [((1 + p.x) * stage.clientWidth) / 2, ((1 - p.y) * stage.clientHeight) / 2];
}
function worldPoint(pin) {
  return V(...pin.point).applyMatrix4(nodes.get(pin.part).mesh.matrix);
}
const overlay = $('overlay');
let overlayKey = '';
function overlayLabels() {
  let labels = [],
    lines = [],
    rings = [];
  function add(q, label, cls = '') {
    labels.push([screen(q), label, cls]);
  }
  function line(a, b, label, cls = '') {
    lines.push([screen(a), screen(b)]);
    add(a.clone().lerp(b, 0.5), label, cls);
  }
  if (dims && !motion && !fieldObject) {
    const b = new T.Box3();
    for (const n of nodes.values())
      if (n.mesh.visible && (!selected || n.p.id === selected))
        b.union(n.geo.boundingBox.clone().applyMatrix4(n.mesh.matrix));
    if (!b.isEmpty()) {
      const { min: lo, max: hi } = b,
        d = b.getSize(V()),
        o = d.length() * 0.065;
      const a = V(lo.x, lo.y - o, lo.z),
        c = V(hi.x, lo.y - o, lo.z);
      line(a, c, num(d.x) + ' mm', 'dim');
      line(V(hi.x + o, lo.y, lo.z), V(hi.x + o, hi.y, lo.z), num(d.y) + ' mm', 'dim');
      line(V(lo.x - o, lo.y, lo.z), V(lo.x - o, lo.y, hi.z), num(d.z) + ' mm', 'dim');
    }
  }
  if (mode === 'measure') {
    for (const [i, p] of points.entries()) add(worldPoint(p), 'AB'[i], 'pin');
    if (points.length === 2) {
      const [a, b] = points.map(worldPoint);
      line(a, b, num(a.distanceTo(b), 3) + ' mm');
    }
  }
  if (mode === 'pin')
    comments.forEach((q, i) => {
      if (!nodes.get(q.part).mesh.visible) return;
      const center = worldPoint(q);
      add(center, i + 1, 'pin');
      if (q.radiusMm > 0)
        rings.push([
          ...screen(center),
          (q.radiusMm * camera.zoom * stage.clientWidth) / (camera.right - camera.left),
        ]);
    });
  if (fieldObject) for (const [pos, label] of fieldLabels) add(pos, label);
  const key = labels.length + '_' + lines.length + '_' + rings.length + '_' + mode;
  if (key !== overlayKey) {
    overlayKey = key;
    overlay.innerHTML =
      `<svg width="100%" height="100%" style="position:absolute;inset:0">${lines.map(() => '<path stroke="#32716b" stroke-width="1.15" fill="none"/>').join('')}${rings.map(() => '<circle stroke="#DB5D28" stroke-width="1.8" stroke-dasharray="5 2" fill="#EE732E" fill-opacity=".13"/>').join('')}</svg>` +
      labels.map(() => '<span></span>').join('');
    markerCache = [...overlay.querySelectorAll('span')];
  }
  lines.forEach(([[ax, ay], [bx, by]], i) => {
    const length = Math.hypot(ax - bx, ay - by) || 1,
      dx = (5 * (by - ay)) / length,
      dy = (5 * (ax - bx)) / length;
    overlay.firstChild.children[i].setAttribute(
      'd',
      `M${ax} ${ay}L${bx} ${by}M${ax - dx} ${ay - dy}l${2 * dx} ${2 * dy}M${bx - dx} ${by - dy}l${2 * dx} ${2 * dy}`,
    );
  });
  rings.forEach(([x, y, r], i) => {
    const c = overlay.firstChild.children[lines.length + i];
    c.setAttribute('cx', x);
    c.setAttribute('cy', y);
    c.setAttribute('r', r);
  });
  labels.forEach(([[x, y], label, cls], i) => {
    const el = markerCache[i];
    el.style.left = x + 'px';
    el.style.top = y + 'px';
    el.textContent = label;
    el.className = 'marker ' + cls;
  });
}
const ray = new T.Raycaster();
let press;
canvas.addEventListener('pointerdown', (e) => {
  press = [e.clientX, e.clientY, e.button];
});
canvas.addEventListener('pointerup', (e) => {
  if (
    !press ||
    press[2] !== 0 ||
    Math.hypot(e.clientX - press[0], e.clientY - press[1]) > 4 ||
    fieldObject ||
    motion ||
    bed
  )
    return;
  const box = canvas.getBoundingClientRect();
  ray.setFromCamera(
    new T.Vector2(((e.clientX - box.left) / box.width) * 2 - 1, 1 - ((e.clientY - box.top) / box.height) * 2),
    camera,
  );
  const hit = ray
    .intersectObjects(
      [...nodes.values()].map((x) => x.mesh).filter((m) => m.visible),
      false,
    )
    .find((h) => !section || clipPlane.distanceToPoint(h.point) >= 0);
  if (!hit) {
    if (mode === 'pointer') select('');
    return;
  }
  const part = hit.object.name;
  const point = hit.point
    .clone()
    .applyMatrix4(hit.object.matrix.clone().invert())
    .toArray()
    .map((x) => +x.toFixed(5));
  if (mode === 'measure') {
    if (points.length >= 2) points = [];
    points.push({ part, point });
    renderPanel();
    dirty = true;
  } else if (mode === 'pin') {
    dialog(
      L('标注修改位置', 'Mark a change'),
      `<p>${esc(find(part).label)} · ${size(point)} mm</p>${L('<textarea id="memo" maxlength="800" placeholder="希望这里怎么改？">', '<textarea id="memo" maxlength="800" placeholder="What should change here?">')}</textarea>${inputField('pinRadius', L('圈选半径', 'Radius'), 0, 'mm', 0, Math.ceil(span), 0.5)}<div class="note">${L('填 0 只标记一个点。半径指定以该点为球心的关注区域。', '0 marks a single point. A radius marks the area around it.')}</div><div class="actions">${btn('addNote', 'pin', L('保存标注', 'Save note'), 'solid')}</div>`,
    );
    $('memo').focus();
    $('dialog').querySelector('[data-act="addNote"]').onclick = () => {
      if (!$('memo').value.trim()) return $('memo').focus();
      const radiusMm = $('pinRadius').valueAsNumber;
      if (!$('pinRadius').reportValidity()) return;
      const normal = hit.face.normal.toArray().map((x) => +x.toFixed(6));
      const comment = { part, point, normal, radiusMm, text: $('memo').value.trim() };
      comments.push(comment);
      if (live) tellAgent(comment);
      $('dialog').close();
      renderPanel();
      dirty = true;
    };
  } else select(part);
});
function select(id) {
  selected = selected === id ? '' : id;
  group = [];
  updateScene(false);
  renderPanel();
  const info = $('selection');
  if (info && tab === 'design') info.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
}
function stopTrial() {
  playing = false;
  motion = null;
  spin = null;
  if (fieldObject) {
    disposeObject(fieldObject);
    fieldObject = null;
    fieldExtras.forEach(disposeObject);
    fieldExtras = [];
    fieldLabels = [];
    fieldGeom = null;
  }
}
function stressView() {
  stopTrial();
  const data = fields[study],
    def = r.studies[study];
  const src = floats(data.vertices),
    faces = ints(data.faces),
    disp = floats(data.disp),
    values = floats(data.stress);
  const positions = new Float32Array(faces.length * 3),
    colors = new Float32Array(faces.length * 3);
  const heat = ['#214e9b', '#2287c3', '#1ead9e', '#f7ca55', '#e34c31'].map((c) => new T.Color(c));
  const color = new T.Color();
  for (let i = 0; i < values.length; i++) {
    const u = Math.min(3.99999, (4 * values[i]) / Math.max(def.peak, 1e-12)),
      k = Math.floor(u);
    color.copy(heat[k]).lerp(heat[k + 1], u - k);
    for (let j = 0; j < 3; j++) color.toArray(colors, (i * 3 + j) * 3);
  }
  const g = new T.BufferGeometry();
  g.setAttribute('position', new T.BufferAttribute(positions, 3));
  g.setAttribute('color', new T.BufferAttribute(colors, 3));
  fieldGeom = { g, src, faces, disp, positions };
  fieldObject = new T.Mesh(g, new T.MeshBasicMaterial({ side: T.DoubleSide, vertexColors: true }));
  scene.add(fieldObject);
  const origin = V(...data.loadCenter),
    dir = V(...def.force).normalize(),
    length = span * 0.16;
  const start = origin.clone().addScaledVector(dir, -length);
  const arrow = new T.ArrowHelper(dir, start, length, 0xe26135, length * 0.32, length * 0.16);
  scene.add(arrow);
  fieldExtras = [arrow];
  fieldLabels = [
    [V(...data.fixedCenter), L('固支', 'Fixed')],
    [start, L('载荷', 'Load')],
  ];
  updateField();
}
function updateField() {
  const { g, src, faces, disp, positions } = fieldGeom;
  for (let i = 0; i < faces.length; i++)
    for (let j = 0; j < 3; j++) {
      const index = faces[i] * 3 + j;
      positions[i * 3 + j] = src[index] + disp[index] * scale * forceFactor;
    }
  g.attributes.position.needsUpdate = true;
  g.computeBoundingBox();
  g.computeBoundingSphere();
  const c = r.studies[study];
  fieldLabels[1][1] = num(Math.hypot(...c.force) * forceFactor, 2) + ' N';
  dirty = true;
}
function rigidBody(push = 0, drop = 0) {
  stopTrial();
  const world = new T.World({ gravity: new T.Vec3(0, 0, -9.81), allowSleep: true });
  world.defaultContactMaterial.friction = 0.42;
  world.defaultContactMaterial.restitution = 0.1;
  world.solver.iterations = 20;
  const mass = physical.reduce((sum, p) => sum + p.solidGrams, 0) / 1000;
  const cg = physical.reduce((s, p) => s.addScaledVector(V(...p.center), p.solidGrams / (mass * 1000)), V());
  const body = new T.Body({
    mass,
    position: new T.Vec3(0, 0, (cg.z - r.bounds[0][2] + drop) / 1000),
    linearDamping: 0.1,
    angularDamping: 0.2,
    allowSleep: true,
  });
  for (const p of physical) {
    const offset = V(...p.bounds[0])
      .lerp(V(...p.bounds[1]), 0.5)
      .sub(cg)
      .multiplyScalar(0.001);
    body.addShape(new T.Box(new T.Vec3(...p.size.map((x) => x * 0.0005))), new T.Vec3(...offset.toArray()));
  }
  const floorBody = new T.Body({ mass: 0, shape: new T.Ground() });
  world.addBody(floorBody);
  world.addBody(body);
  if (push)
    body.applyImpulse(new T.Vec3(push * mass, 0, 0), new T.Vec3(0, 0, (r.bounds[1][2] - cg.z) * 0.001));
  motion = { world, body, cg, elapsed: 0, mass };
  updateRigid(0);
}
function updateRigid(dt) {
  const { world, body, cg } = motion;
  if (dt) world.step(1 / 240, Math.min(0.05, dt), 16);
  motion.elapsed += dt;
  const q = body.quaternion,
    p = body.position;
  const mat = M()
    .makeTranslation(cg.x + p.x * 1000, cg.y + p.y * 1000, r.bounds[0][2] + p.z * 1000)
    .multiply(M().makeRotationFromQuaternion(new T.Quaternion(q.x, q.y, q.z, q.w)))
    .multiply(M().makeTranslation(-cg.x, -cg.y, -cg.z));
  for (const { mesh } of nodes.values()) {
    mesh.matrix.copy(mat);
    mesh.matrixWorldNeedsUpdate = true;
  }
  if ($('simValue')) $('simValue').textContent = `${num(p.x * 1000, 1)} mm`;
  if ($('simSpeed')) $('simSpeed').textContent = `${num(body.velocity.length(), 3)} m/s`;
  dirty = true;
}
function track() {
  if ($('travel')) $('travel').value = travel * 1000;
  if ($('angle')) $('angle').textContent = num(travel * drive().span, 1) + ' ' + drive().unit;
}
function animate(time) {
  const dt = Math.min(0.05, (time - last) / 1000);
  last = time;
  if (playing && hasDrive) {
    const a = drive();
    if (spin) {
      spin.time += dt;
      const m = a.spin,
        x = spin.time / m.tau;
      const omega = spin.start * Math.exp(-x);
      travel = spin.initial + (spin.start * m.tau * (1 - Math.exp(-x)) * 180) / (Math.PI * a.span);
      if ($('rpm')) $('rpm').textContent = num((omega * 30) / Math.PI, 1) + ' rpm';
      if (x > 6) {
        spin = null;
        playing = false;
        renderContext();
        renderPanel();
      }
    } else travel += (direction * dt) / a.seconds;
    if (a.loop) travel = ((travel % 1) + 1) % 1;
    else if (travel >= 1 || travel <= 0) {
      travel = Math.max(0, Math.min(1, travel));
      direction *= -1;
    }
    updateScene(false);
    track();
  }
  if (motion && motion.elapsed < 4) updateRigid(dt);
  if (dirty) {
    renderer.render(scene, camera);
    drawAxis();
    overlayLabels();
    dirty = false;
  }
  frame = requestAnimationFrame(animate);
}

function inputField(id, label, value, unit, low = -1e5, high = 1e5, step = 0.1) {
  return `<div class="picker"><label for="${id}">${esc(label)}</label><div class="field"><input id="${id}" type="number" required step="any" min="${low}" max="${high}" value="${value}" data-step="${step}"><span>${esc(unit)}</span></div></div>`;
}
function selectField(id, label, values, value) {
  return `<div class="picker"><label for="${id}">${esc(label)}</label><div class="field"><select id="${id}">${values.map(([k, name]) => `<option value="${esc(k)}" ${value == k ? 'selected' : ''}>${esc(name)}</option>`).join('')}</select></div></div>`;
}
function parameterPanel() {
  const form = Object.entries(r.params)
    .map(([key, p]) =>
      inputField('param-' + key, p.label, settings.params[key], p.unit, p.min, p.max, p.step),
    )
    .join('');
  const after = settings.sketches.length
    ? `<h3>${L('草图特征', 'Sketch features')}</h3>${settings.sketches.map((s, i) => `<div class="between"><span class="meta">${esc(find(s.part)?.label)} · ${s.op === 'add' ? L('加料', 'Add material') : L('切除', 'Cut away')} · ${esc(s.plane)}</span>${btn('removeSketch:' + i, 'x', '', 'flat', L('移除草图', 'Remove sketch'))}</div>`).join('')}`
    : '';
  return sub(
    L('设计参数', 'Parameters'),
    `<div style="height:9px"></div>${form || L('<p>本工程未开放数值参数，可使用草图修改实体。</p>', '<p>This project has no numeric parameters. Use a sketch to change the solid.</p>')}${after}
    <div class="actions">${btn('apply', live ? 'check' : 'down', live ? L('应用并重建', 'Apply and rebuild') : L('导出修改单', 'Export change request'), live ? 'solid' : '')}${btn('revert', 'reset', '', '', L('重置未提交的修改', 'Reset unsent changes'))}${btn('help', 'help', '', 'flat', L('如何重建模型', 'How to rebuild the model'))}</div>
    <div class="note" id="pending">${live ? L('重建成功后保留旧版本。', 'A successful rebuild keeps the old version.') : L('修改单交给智能体重建。离线预览保留原尺寸。', 'Give the change request to your agent. The offline view keeps the original size.')}</div>`,
    `<span class="tag ${live ? 'live' : ''}"><i class="dot"></i>${live ? L('本地编辑', 'Local editing') : L('离线预览', 'Offline view')}</span>`,
  );
}
function partsPanel() {
  const p = find(selected);
  const info = p
    ? `<div id="selection" class="detail"><div class="between"><h3 class="row">${swatch(p)}${esc(p.label)}</h3>${btn('deselect', 'x', '', 'flat', L('取消选择', 'Clear selection'))}</div>
    ${pair(L('外包尺寸 · mm', 'Overall size · mm'), size(p.size))}${pair(L('材料 / 工艺', 'Material / process'), [p.material, proc[p.process]].filter(Boolean).join(' · '))}
    <div class="picker"><label for="partColor">${L('预览与排盘颜色', 'Color in view and on plates')}</label><input type="color" id="partColor" data-id="${p.id}" value="${colorOf(p)}"></div>${pair(L('实体体积', 'Solid volume'), num(p.volume / 1000) + ' cm³')}${p.solidGrams == null ? '' : pair(L('实心估重', 'Weight if solid'), num(p.solidGrams) + ' g')}
    ${p.note ? `<div class="note">${esc(p.note)}</div>` : ''}
    <div class="toolrow">${btn('isolate', 'eye', L('单独查看', 'Show only this'), 'small')}${p.cad ? btn('editSel', 'sketch', L('加减材料', 'Add or cut material'), 'small') : ''}</div>
    ${['step', 'stl', 'svg', 'dxf', 'pdf'].map((t) => fileButton('parts/' + p.id + '.' + t)).join('')}</div>`
    : '';
  return sub(
    L('零件', 'Parts'),
    info +
      `<div class="list">${parts
        .map(
          (q) => `<div class="partrow ${hidden.has(q.id) ? 'off' : ''} ${q.id === selected ? 'active' : ''}">
    <button class="flat" data-act="select:${q.id}">${swatch(q)}<span class="plabel">${esc(q.label)}</span><small class="muted">${esc(q.material)}</small></button>
    ${btn('eye:' + q.id, hidden.has(q.id) ? 'off' : 'eye', '', 'flat eye', hidden.has(q.id) ? L('显示 ', 'Show ') + q.label : L('隐藏 ', 'Hide ') + q.label)}</div>`,
        )
        .join('')}</div>`,
    hidden.size
      ? btn('all', '', L('全部显示', 'Show all'), 'flat small good')
      : `<span class="count">${parts.length === physical.length ? parts.length : `${many(physical.length, '件', 'part')} + ${parts.length - physical.length}${L(' 参照', ' reference')}`}</span>`,
  );
}
function checkPanel() {
  const a = trialPaths[pathIndex].interference;
  return sub(
    L('检查记录', 'Checks'),
    `<p class="row">${ico('check', 15)} ${L(`${physical.length} 个零件的网格封闭，体积为正`, physical.length === 1 ? 'The mesh is closed and has a positive volume' : `${physical.length} parts have closed meshes with positive volume`)}</p>
    ${a.pairs ? `<p class="row">${ico('check', 15)} ${L(`${a.pairs} 对零件，${a.samples} 个位置未检出干涉`, `No overlap in ${many(a.pairs, '', 'pair')} of parts at ${many(a.samples, '', 'position')}`)}</p>` : ''}
    ${r.checks.map((c) => pair(c.label, num(c.value, 4) + ' ' + c.unit)).join('')}
    <div class="note">${L('离散网格检查可能遗漏采样点之间的碰撞。零重叠不保证配合间隙。', 'Checks on sampled meshes can miss collisions between samples. Zero overlap does not guarantee clearance.')}</div>
    ${r.settings.sketches?.length ? warn(L('本版含手工特征，请重新核对基础设计的配合公式和装配说明。', 'This version contains hand-drawn features. Check the fit formulas and assembly notes of the base design again.')) : ''}
    ${fileButton('report.json')}`,
  );
}
function motionPanel() {
  const d = drive(),
    rotor = d.spin;
  const select =
    trialPaths.length > 1
      ? selectField(
          'motionScene',
          L('试验动作', 'Motion'),
          trialPaths.map((path, i) => [i, path.driver.label]),
          pathIndex,
        )
      : '';
  const rotate = rotor
    ? `<div class="detail">
    <div class="between"><h3>${L('拨转估算', 'Spin estimate')}</h3><b class="mono" id="rpm">${num(((spin ? spin.start * Math.exp(-spin.time / rotor.tau) : 0) * 30) / Math.PI, 1)} rpm</b></div>
    <div class="between"><span>${L('输入角冲量', 'Angular impulse')}</span><span class="mono" id="jValue">${num(rotor.impulse * impulseGain * 1e6, 2)} μN·m·s</span></div>
    ${range('impulse', impulseGain * 100, 200, 5, 5, L('输入角冲量', 'Angular impulse'))}
    <div class="toolrow">${btn('spin', '', L('正拨', 'Forward'), 'solid')}${btn('spin:back', '', L('反拨', 'Backward'), '')}</div>
    ${pair(L('等效转动惯量', 'Equivalent inertia'), num(rotor.inertia * 1e6, 3) + ' kg·mm²')}${pair(L('速度衰减时间常数', 'Speed decay time constant'), num(rotor.tau, 2) + ' s')}
    <div class="note">${L('从当前姿态静止起拨。采用实心均匀密度和理想速比，假设黏性阻尼为 ', 'Starts at rest in the current pose. Assumes solid uniform density, ideal ratios and a viscous damping of ')}${num(rotor.damping * 1e6, 3)}${L(' μN·m·s/rad。未实测摩擦、收缩与啮合。', ' μN·m·s/rad. Friction, shrinkage and meshing were not measured.')}</div></div>`
    : '';
  return `${select}<p>${esc(d.description || r.summary)}</p>${pair(L('完整行程', 'Full travel'), num(d.span, 3) + ' ' + d.unit)}${pair(L('单程时长', 'One way'), d.seconds + ' s')}
  <div class="actions">${btn('toggle', playing ? 'pause' : 'play', playing ? L('暂停运动', 'Pause motion') : L('播放运动', 'Play motion'), 'solid')}${btn('zero', 'reset', L('复位', 'Reset'), '')}</div>
  <p>${L('播放按预设的位移和转角驱动。不会因摩擦、卡滞或受力自动改变。', 'Playback follows the defined travel and angles. It does not react to friction, jamming or forces.')}</p>${rotate}`;
}
function stressPanel() {
  const c = r.studies[study];
  return `${
    r.studies.length > 1
      ? selectField(
          'study',
          L('算例', 'Case'),
          r.studies.map((q, i) => [i, q.label]),
          study,
        )
      : `<h3>${esc(c.label)}</h3>`
  }
    <div class="note">${esc(c.fixed)}${L(' 固支 · ', ' fixed · ')}${esc(c.loaded)}${L(' 端面受力 · ', ' loaded · ')}${num(c.young)} MPa · ν ${num(c.poisson, 3)}</div>
    <div class="detail">
      <div class="meta">${L('最大位移', 'Largest displacement')}</div><div class="mono big"><span id="maxdisp">${num(c.displacement * forceFactor, 4)}</span> mm</div>
      <div class="legend"></div><div class="between mono"><span>0</span><span id="maxstress">${num(c.peak * forceFactor, 4)} MPa</span></div>
      <div class="note">${L('von Mises 等效应力 · 单元重心值', 'von Mises stress · element centers')}</div>
    </div>
    <h3 class="between">${L('总载荷 ', 'Total load ')}<span class="mono" id="forceValue">${num(Math.hypot(...c.force) * forceFactor)} N</span></h3>
    ${range('force', 100 * forceFactor, 200, 5, 5, L('总载荷比例', 'Load scale'))}
    <h3 class="between">${L('形变显示倍率 ', 'Deformation shown ×')}<span class="mono" id="magValue">×${scale}</span></h3>
    ${range('mag', scale, 20, 1, 0, L('形变显示倍率', 'Displayed deformation'))}
    ${pair(L('二次四面体', 'Quadratic tetrahedra'), c.elements)}${pair(L('自由度', 'Degrees of freedom'), c.dofs)}${pair(L('受力面积', 'Loaded area'), num(c.area) + ' mm²')}
    <div class="note">${L('拖动载荷会线性缩放原解。形变倍率只影响画面，下载文件仍使用原始工况。', 'The load slider scales the original solution linearly. The deformation factor only affects the picture. Downloads keep the original case.')}</div>
    ${warn(L('线弹性静力估算。应力峰值对网格和固定方式敏感。未考虑连接、填充、分层、冲击与倾覆，不能用作安全承诺。', 'Linear elastic estimate. Stress peaks depend on mesh and supports. Joints, infill, layers, impact and tipping are not included. Not a safety statement.'))}`;
}
function rigidPanel() {
  return `<p>${L('将装配体视为一个刚体，从小高度释放，或对顶端施加沿 X 轴的水平冲量。', 'Treats the assembly as one rigid body. Drop it from a small height, or push its top along the X axis.')}</p>
    <div class="toolrow">${btn('push', '', L('轻推', 'Push'), 'solid')}${btn('drop', '', L('释放', 'Drop'), '')}${btn('rest', 'reset', L('复位', 'Reset'), '')}</div>
    ${pair(L('假设实心质量', 'Mass if solid'), num(physical.reduce((sum, p) => sum + p.solidGrams, 0)) + ' g')}
    ${pair(L('重力加速度', 'Gravity'), '9.81 m/s²')}${pair(L('摩擦 / 回弹系数', 'Friction / restitution'), '0.42 / 0.1')}
    ${pair(L('释放高度', 'Drop height'), num(dropHeight()) + ' mm')}${pair(L('初始水平速度', 'Initial speed'), num(pushSpeed(), 3) + ' m/s')}
    <div class="readout">${L('水平位移 ', 'Displacement ')}<b id="simValue">0 mm</b></div><div class="readout">${L('质心速度 ', 'Speed ')}<b id="simSpeed">0 m/s</b></div>
    ${warn(L('使用各零件包围盒近似接触，锁定所有活动件。只能看整体趋势，不能预测跌落破坏或真实稳定性。', 'Contacts use a box around each part and moving parts are locked. Shows the overall tendency only, not damage from a fall or real stability.'))}`;
}
const dropHeight = () => Math.min(25, span * 0.12),
  pushSpeed = () => Math.min(0.35, Math.sqrt(span * 0.0008));
function makePanel() {
  const files = Object.keys(r.files),
    templates = files.filter((n) => /\.(svg|dxf|pdf)$/.test(n) && n.startsWith('parts/'));
  const common = [
    'assembly.step',
    'model.glb',
    'bom.csv',
    'make.md',
    ...(!planChanged && !plateError && !geometryPending()
      ? files.filter((n) => /^plate-.*\.3mf$/.test(n))
      : []),
  ];
  const source = files.filter((n) => n.startsWith('source/'));
  return (
    sub(
      L('制作文件', 'Production files'),
      `${r.beds ? printPanel() : ''}
      <div class="actions">${btn('archive', 'down', (planChanged ? L('下载原版制作包 · ', 'Download original package · ') : L('下载完整制作包 · ', 'Download full package · ')) + fmt($('archive').textContent.trim().length * 0.75), r.beds ? 'small' : 'solid')}</div>
      <div style="margin-top:12px">${common.map(fileButton).join('')}</div>
    ${!r.files['assembly.step'] ? warn(L('装配中有网格零件，未导出整机 STEP。可单独下载实体零件的 STEP。', 'The assembly contains mesh parts, so there is no STEP of the whole. STEP files of the solid parts are available.')) : ''}
    ${templates.length ? `<details open><summary>${L('切割与纸样', 'Cutting and templates')}${ico('chevron')}</summary><p>${L('实际尺寸打印，先量 50 mm 校准线。模板不含刀缝补偿。', 'Print at actual size and measure the 50 mm calibration line first. Templates have no kerf compensation.')}</p>${templates.map(fileButton).join('')}</details>` : ''}
    ${['stl', 'step']
      .map((ext) => {
        const names = files.filter((n) => n.startsWith('parts/') && n.endsWith('.' + ext));
        return names.length
          ? `<details><summary>${L('分件 ', 'Separate parts ')}${ext.toUpperCase()} · ${names.length}${ico('chevron')}</summary>${names.map(fileButton).join('')}</details>`
          : '';
      })
      .join('')}
    <details><summary>${L('可编辑工程', 'Editable project')}${ico('chevron')}</summary>${source.map(fileButton).join('')}</details>`,
    ) +
    sub(
      L('备料与装配', 'Material and assembly'),
      items(r.supplies) +
        r.steps
          .map(
            (s, i) =>
              `<button data-act="step:${i}" class="step flat"><b>${String(i + 1).padStart(2, '0')}</b><span>${esc(s.text)}</span></button>`,
          )
          .join('') +
        items(r.notes),
    )
  );
}
function renderPanel() {
  const prev = panel.parentElement.scrollTop;
  let body = '';
  if (tab === 'design') {
    if (mode === 'measure') {
      body = sub(
        L('两点测量', 'Measure between two points'),
        L(
          '<p>依次点击模型的两个表面位置，读取当前姿态下的直线距离。第三次点击重新开始。</p>',
          '<p>Click two points on the surface to read the straight distance in the current pose. A third click starts over.</p>',
        ) +
          points
            .map((p, i) => pair('AB'[i] + ' · ' + find(p.part).label, size(worldPoint(p).toArray())))
            .join('') +
          (points.length === 2
            ? `<div class="detail"><div class="big mono">${num(worldPoint(points[0]).distanceTo(worldPoint(points[1])), 3)} mm</div>${pair('ΔX / Y / Z', size(worldPoint(points[1]).sub(worldPoint(points[0])).toArray()))}</div>`
            : '') +
          L(
            '<p>点位来自三角网格。精密配合请核对 CAD 尺寸。</p>',
            '<p>Points come from the triangle mesh. Use CAD dimensions for precise fits.</p>',
          ),
        btn('clear', 'reset', L('清空', 'Clear'), 'small'),
      );
    } else if (mode === 'pin') {
      body = sub(
        L('定位修改', 'Point at a change'),
        L(
          '<p>点击模型表面并写下修改意见，可用半径圈选区域。修改单包含零件 ID、原始装配坐标、法向与版本。</p>',
          '<p>Click the surface and write what should change. A radius marks an area. The change request contains part ID, assembly coordinates, normal and version.</p>',
        ) +
          comments
            .map(
              (q, i) =>
                `<div class="detail"><div class="between"><b>${i + 1} · ${esc(find(q.part).label)}</b>${btn('rmNote:' + i, 'x', '', 'flat', L('删除标注', 'Delete note'))}</div><p>${esc(q.text)}</p>${q.radiusMm ? pair(L('关注半径', 'Radius'), q.radiusMm + ' mm') : ''}</div>`,
            )
            .join('') +
          `<div class="actions">${btn('changes', 'down', L('导出标注与修改单', 'Export notes and change request'), 'solid')}</div>`,
      );
    } else if (mode === 'sketch') body = sketchPanel();
    else
      body = sub(
        L('设计说明', 'About this design'),
        `<p>${esc(r.summary)}</p>` +
          (r.notes.length
            ? `<details><summary class="muted">${L('查看设计条件', 'Show design conditions')}${ico('chevron', 14)}</summary>${items(r.notes)}</details>`
            : ''),
      );
    body += parameterPanel() + partsPanel();
  }
  if (tab === 'try') {
    const choices = [
      ...(hasDrive ? [['drive', L('机构运动', 'Mechanism')]] : []),
      ...(r.studies.length ? [['stress', L('应力', 'Stress')]] : []),
      ['rigid', L('刚体', 'Rigid body')],
    ];
    const modes = `<div class="switch">${choices.map(([key, name]) => btn('trial:' + key, '', name, trial === key ? 'on' : 'flat')).join('')}</div>`;
    body =
      sub(
        L('试验台', 'Test bench'),
        modes + (trial === 'drive' ? motionPanel() : trial === 'stress' ? stressPanel() : rigidPanel()),
      ) + checkPanel();
    if (r.notes.length) body += sub(L('设计条件', 'Design conditions'), items(r.notes));
  }
  if (tab === 'make') body = makePanel();
  panel.innerHTML = body;
  panel.parentElement.scrollTop = prev;
  if ($('sketchCanvas')) bindSketch();
  if ($('pending')) updatePending();
}
function renderTools() {
  $('tabs').innerHTML = [
    ['design', L('设计', 'Design')],
    ['try', L('试验', 'Test')],
    ['make', L('制作', 'Make')],
  ]
    .map(([id, name]) => btn('tab:' + id, id, name, tab === id ? 'current' : ''))
    .join('');
  const tools = [
    ['pointer', L('选择零件', 'Select parts')],
    ['measure', L('两点测量', 'Measure between two points')],
    ['pin', L('定位修改', 'Point at a change')],
    ['sketch', L('在基准面画草图', 'Sketch on a base plane')],
    null,
    ['explode', L('爆炸视图', 'Exploded view')],
    ['section', L('剖切', 'Section')],
    ['dims', L('显示外包尺寸', 'Show overall dimensions')],
    ['edges', L('显示棱线', 'Show edges')],
  ];
  $('toolbar').innerHTML = tools
    .filter((v) => v?.[0] !== 'explode' || parts.some((p) => p.explode.some((x) => x !== 0)))
    .filter((v) => v?.[0] !== 'sketch' || parts.some((p) => p.cad))
    .map((v) =>
      !v
        ? '<hr>'
        : btn(
            'tool:' + v[0],
            v[0],
            '',
            'flat ' + (mode === v[0] || { explode: exploded, section, dims, edges }[v[0]] ? 'on' : ''),
            v[1],
          ),
    )
    .join('');
  $('toolbar').hidden = tab !== 'design';
  $('camera').innerHTML =
    btn('home', 'home', '', 'flat', L('回到初始视角', 'Back to the first view')) +
    btn('zoomIn', 'plus', '', 'flat', L('放大', 'Zoom in')) +
    btn('zoomOut', 'minus', '', 'flat', L('缩小', 'Zoom out')) +
    '<hr>' +
    btn('capture', 'photo', '', 'flat optional', L('保存当前三维视图', 'Save this view as a picture'));
  canvas.classList.toggle('pick', mode === 'pin' || mode === 'measure');
  $('status').textContent =
    tab === 'design'
      ? {
          pin: L('点击模型，标注希望修改的位置', 'Click the model to mark what should change'),
          measure: L('选取两个表面点 · 单位 mm', 'Pick two points on the surface · mm'),
          sketch: L('在侧栏绘制草图，重建后生效', 'Draw in the side panel. Takes effect after a rebuild'),
        }[mode] || ''
      : bed
        ? `${L('第 ', 'Plate ')}${bed}${L(' 盘 · 网格 10 mm', ' · 10 mm grid')}`
        : fieldObject
          ? L('单件静力 · 线弹性估算', 'Single part · linear elastic estimate')
          : '';
  renderContext();
}
function renderContext() {
  const ctx = $('context');
  if (exploded)
    ctx.innerHTML =
      L('爆炸距离', 'Explode distance') +
      range('explode', exploded * 100, 150, 1, 1, L('爆炸距离', 'Explode distance')) +
      `<output id="explodeValue">${num(exploded * 100)}%</output>` +
      btn('explodeClose', 'x', '', 'flat', L('收合', 'Collapse'));
  else if (section)
    ctx.innerHTML =
      `${L('<select id="cutAxis" aria-label="剖切法向">', '<select id="cutAxis" aria-label="Section normal">')}${[0, 1, 2].map((i) => `<option value="${i}" ${i === sectionAxis ? 'selected' : ''}>${'XYZ'[i]}${L(' 轴', ' axis')}</option>`).join('')}</select>` +
      range('slice', sectionPos, 99, 1, 1, L('截面位置', 'Section position')) +
      btn('flip', '', L('反向', 'Flip'), 'flat small') +
      btn('sliceClose', 'x', '', 'flat', L('退出剖切', 'Leave section'));
  else if (
    !bed &&
    hasDrive &&
    ((tab === 'try' && trial === 'drive') || (tab === 'design' && mode === 'pointer'))
  ) {
    ctx.innerHTML =
      btn(
        'toggle',
        playing ? 'pause' : 'play',
        '',
        'solid',
        playing ? L('暂停运动', 'Pause motion') : L('播放运动', 'Play motion'),
      ) +
      `<span>${esc(drive().label)}</span>` +
      range('travel', travel * 1000, 1000, 1, 0, drive().label) +
      '<output id="angle"></output>' +
      btn('zero', 'reset', '', 'flat', L('行程归零', 'Back to start'));
    track();
  } else ctx.innerHTML = '';
}

function initSketch(part, plane = 'XY') {
  const p = find(part) || parts.find((p) => p.cad);
  if (!p || !p.cad) {
    sketch = null;
    return;
  }
  const [a, b, c, sign] = { XY: [0, 1, 2, 1], XZ: [0, 2, 1, -1], YZ: [1, 2, 0, 1] }[plane];
  let bottom = Math.min(...p.bounds.map((q) => q[c] * sign));
  sketch = {
    part: p.id,
    plane,
    kind: 'circle',
    op: 'cut',
    points: [],
    offset: +(bottom - 1).toFixed(4),
    depth: +(p.size[c] + 2).toFixed(4),
    a,
    b,
  };
}
function sketchPanel() {
  if (!sketch) initSketch(selected && find(selected).cad ? selected : undefined);
  if (!sketch)
    return sub(
      L('基准面草图', 'Sketch on a base plane'),
      L(
        '<p>网格零件不能使用实体草图。请导入 STEP。</p>',
        '<p>Mesh parts cannot take solid sketches. Import a STEP file instead.</p>',
      ),
    );
  const s = sketch;
  return sub(
    L('基准面草图', 'Sketch on a base plane'),
    L(
      '<p>按原始装配坐标绘制。背景线条是所选零件在基准面上的投影。</p>',
      '<p>Draw in the original assembly coordinates. The background shows the selected part projected onto the plane.</p>',
    ) +
      selectField(
        'skPart',
        L('目标零件', 'Part'),
        parts.filter((p) => p.cad).map((p) => [p.id, p.label]),
        s.part,
      ) +
      selectField(
        'skPlane',
        L('平面 / 正方向', 'Plane / positive direction'),
        [
          ['XY', 'XY / +Z'],
          ['XZ', 'XZ / −Y'],
          ['YZ', 'YZ / +X'],
        ],
        s.plane,
      ) +
      selectField(
        'skKind',
        L('轮廓', 'Profile'),
        [
          ['circle', L('圆', 'Circle')],
          ['rect', L('矩形', 'Rectangle')],
          ['polygon', L('多边形', 'Polygon')],
        ],
        s.kind,
      ) +
      L(
        '<canvas id="sketchCanvas" class="sketch" width="810" height="600" aria-label="草图画板"></canvas>',
        '<canvas id="sketchCanvas" class="sketch" width="810" height="600" aria-label="Sketch pad"></canvas>',
      ) +
      `<div class="between"><span class="note" id="skPt">${L('点击画板描点', 'Click the pad to place points')}</span>${btn('skUndo', 'reset', L('撤销点', 'Undo point'), 'flat small')}</div><div class="note">${s.kind === 'polygon' ? L('依次点击顶点，至少三点，自动闭合。', 'Click the corners one after another, at least three. The shape closes itself.') : s.kind === 'rect' ? L('依次点击两个对角。', 'Click two opposite corners.') : L('先点圆心，再点圆周。', 'Click the center, then a point on the circle.')}${L(' 位置吸附到 0.5 mm。', ' Points snap to 0.5 mm.')}</div>` +
      selectField(
        'skOp',
        L('操作', 'Operation'),
        [
          ['cut', L('切除', 'Cut away')],
          ['add', L('加料', 'Add material')],
        ],
        s.op,
      ) +
      inputField('skOffset', L('起始偏移', 'Start offset'), s.offset, 'mm') +
      inputField('skDepth', L('有向深度', 'Signed depth'), s.depth, 'mm') +
      `<div class="actions">${btn('addSketch', 'plus', L('加入修改单', 'Add to change request'), '')}</div><div class="note">${L('加料须与原件相连，切除须保留单个实体。加入后在设计参数中提交。', 'Added material must touch the part, and a cut must leave one solid. Submit it under Parameters afterwards.')}</div>`,
  );
}
function bindSketch() {
  const c = $('sketchCanvas'),
    ctx = c.getContext('2d'),
    s = sketch,
    p = find(s.part),
    a = s.a,
    b = s.b;
  const u = (p.bounds[0][a] + p.bounds[1][a]) / 2,
    v = (p.bounds[0][b] + p.bounds[1][b]) / 2,
    k = Math.min(710 / p.size[a], 500 / p.size[b]);
  const pos = ([x, y]) => [405 + (x - u) * k, 300 - (y - v) * k];
  const lines = nodes.get(p.id).lines.geometry.attributes.position.array;
  function draw() {
    ctx.clearRect(0, 0, 810, 600);
    ctx.lineWidth = 2;
    ctx.strokeStyle = '#ced8d4';
    ctx.beginPath();
    const tick = Math.pow(10, Math.round(Math.log10(65 / k))) * k;
    for (let x = (((405 - u * k) % tick) + tick) % tick; x < 810; x += tick) {
      ctx.moveTo(x, 0);
      ctx.lineTo(x, 600);
    }
    for (let y = (((300 + v * k) % tick) + tick) % tick; y < 600; y += tick) {
      ctx.moveTo(0, y);
      ctx.lineTo(810, y);
    }
    ctx.stroke();
    ctx.strokeStyle = '#527b74';
    ctx.lineWidth = 2.5;
    ctx.beginPath();
    for (let i = 0; i < lines.length; i += 6) {
      ctx.moveTo(...pos([lines[i + a], lines[i + b]]));
      ctx.lineTo(...pos([lines[i + 3 + a], lines[i + 3 + b]]));
    }
    ctx.stroke();
    ctx.strokeStyle = '#d75322';
    ctx.fillStyle = '#ee673448';
    ctx.lineWidth = 4;
    const pts = s.points.map(pos);
    ctx.beginPath();
    if (pts.length >= 2) {
      const [[x, y], [j, l]] = pts;
      if (s.kind === 'circle') ctx.arc(x, y, Math.hypot(j - x, l - y), 0, Math.PI * 2);
      else if (s.kind === 'rect') ctx.rect(x, y, j - x, l - y);
      else {
        ctx.moveTo(x, y);
        for (const q of pts.slice(1)) ctx.lineTo(...q);
        ctx.closePath();
      }
      ctx.fill();
      ctx.stroke();
    }
    ctx.fillStyle = '#d75322';
    for (const [x, y] of pts) {
      ctx.beginPath();
      ctx.arc(x, y, 7, 0, Math.PI * 2);
      ctx.fill();
    }
    $('skPt').textContent = s.points.length
      ? s.points.map((q) => q.join(', ')).join('  |  ') + ' mm'
      : L('点击画板描点', 'Click the pad to place points');
    if (s.kind === 'circle' && s.points.length === 2)
      $('skPt').textContent =
        L('直径 ', 'Diameter ') +
        num(Math.hypot(...s.points[0].map((v, i) => v - s.points[1][i])) * 2) +
        ' mm';
  }
  c.onclick = (e) => {
    if (s.points.length >= 2 && s.kind !== 'polygon') s.points = [];
    const round = (x) => Math.round(x * 2) / 2;
    if (s.points.length < 128)
      s.points.push([
        round(((e.offsetX / c.clientWidth) * 810 - 405) / k + u),
        round((300 - (e.offsetY / c.clientHeight) * 600) / k + v),
      ]);
    draw();
  };
  draw();
}
function updatePending() {
  const changed =
    planChanged ||
    Object.entries(r.params).some(([k, v]) => settings.params[k] !== v.value) ||
    settings.bed.some((n, i) => n !== r.bed[i]) ||
    JSON.stringify(settings.sketches) !== JSON.stringify(r.settings.sketches || []);
  if ($('pending'))
    $('pending').textContent = changed
      ? L(
          '有未应用的修改。当前画面和制作包仍为 ',
          'Some changes are not applied. The view and the package still show ',
        ) +
        r.version +
        L('。', '.')
      : live
        ? L('重建成功后保留旧版本。', 'A successful rebuild keeps the old version.')
        : L(
            '修改单交给智能体重建。离线预览保留原尺寸。',
            'Give the change request to your agent. The offline view keeps the original size.',
          );
}
function valid() {
  for (const [key, p] of Object.entries(r.params)) {
    const n = settings.params[key];
    if (!Number.isFinite(n) || n < p.min || n > p.max || (p.integer && !Number.isInteger(n))) {
      toast(
        `${p.label}${L(' 需要在 ', ' must be between ')}${p.min}${L(' 到 ', ' and ')}${p.max}${L(' 之间', ' ')}${p.integer ? L('，且为整数', ', as a whole number') : ''}`,
      );
      return false;
    }
  }
  if (settings.bed.some((x) => !Number.isFinite(x) || x < 1 || x > 5000)) {
    toast(L('请检查成型空间', 'Check the print volume'));
    return false;
  }
  return true;
}
const request = () => {
  const { pinned, ...changes } = settings; // the engine works out what differs from the design
  if (plan) changes.embedSettings = includeHints();
  return {
    base: r.revision,
    sourceHash: r.sourceHash,
    version: r.version,
    changes,
    comments,
  };
};
function changeFile() {
  if (!valid()) return;
  save(JSON.stringify(request(), null, 2), `changes-${r.version}.json`, 'application/json');
  toast(
    L(
      '已导出修改单。请将它与完整制作包一起交给智能体。',
      'Change request exported. Give it to your agent together with the full package.',
    ),
    5000,
  );
}
async function rebuild(restore) {
  if (!live) return changeFile();
  if (busy || (!restore && !valid())) return;
  if (comments.length) changeFile();
  busy = true;
  const modal = $('dialog');
  const prevent = (e) => e.preventDefault();
  modal.addEventListener('cancel', prevent);
  $('dcontent').innerHTML = L(
    '<h2>正在重建</h2><p>生成实体、检查干涉并更新制作文件。若几何不成立，旧版本会保留。</p>',
    '<h2>Rebuilding</h2><p>Creating solids, checking interference and updating the files. If the geometry fails, the old version stays.</p>',
  );
  if (!modal.open) modal.showModal();
  try {
    const res = await fetch('rebuild', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(restore ? { base: r.revision, restore } : request()),
    });
    const data = await res.json();
    if (!res.ok) throw Error(data.error || L('重建失败', 'Rebuild failed'));
    location.reload();
  } catch (err) {
    dialog(
      L('未创建新版本', 'No new version was created'),
      `<p>${L('上一次成功的模型仍然可用。请检查参数和构型。', 'The last good model is still available. Check the parameters and the shape.')}</p><pre>${esc(err.message)}</pre>${btn('close', '', L('返回调整', 'Back to editing'), 'solid')}`,
    );
  } finally {
    busy = false;
    modal.removeEventListener('cancel', prevent);
  }
}
function helpText() {
  return `<p>${L('离线文件可以旋转、测量、试验和下载。需要修改几何时，请将完整制作包与修改单一起交给智能体。', 'The offline file can rotate, measure, test and download. To change the geometry, give the full package and the change request to your agent.')}</p>
    <p>${L('安装 Open3DBuilds 技能后，请智能体在画布上打开这个工程。在那里可以调整参数或草图，并应用为新版本。', 'Install the Open3DBuilds skill, then ask your agent to open this project on the canvas. There you can change parameters or sketches and apply them as a new version.')}</p>
    <p>${L('制作包包含工程源码和输入文件。分享前请检查其中的数据。只运行可信来源的工程。', 'The package contains the project source and input files. Check them before sharing. Only run projects you trust.')}</p>`;
}
async function showHistory() {
  if (!live)
    return dialog(
      L('离线版本 · ', 'Offline version · ') + r.version,
      `<p>${esc(when(r.time))} · ${esc(r.revision)}</p>` +
        helpText() +
        fileButton('source/design.py') +
        fileButton('source/settings.json') +
        `<details><summary>${L('第三方开源许可', 'Third-party licenses')}${ico('chevron')}</summary><pre id="credits">${esc($('licenses').content.textContent)}</pre></details>`,
    );
  try {
    const history = await (await fetch('history')).json();
    dialog(
      L('版本记录', 'Versions'),
      `<p>${L('恢复会以旧参数新建版本。源代码不同的版本可用 restore --to 单独取回。', 'Restoring creates a new version with the old parameters. Versions with different source code can be copied out with restore --to.')}</p>` +
        history
          .reverse()
          .map(
            (v) =>
              `<div class="detail"><div class="between"><b>${esc(v.version)}</b>${v.revision === r.revision ? L('<span class="tag live">当前</span>', '<span class="tag live">Current</span>') : v.sourceHash === r.sourceHash ? btn('restore:' + v.version, 'reset', L('恢复', 'Restore'), 'small') : L('源码已变化', 'Source changed')}</div><div class="note">${esc(when(v.time))}</div><div class="note">${Object.entries(
                v.settings.params,
              )
                .map(([k, n]) => `${esc(r.params[k]?.label || k)} ${esc(n)}`)
                .join(' · ')}</div></div>`,
          )
          .join(''),
    );
  } catch (err) {
    toast(
      L(
        '无法读取本地版本，请检查编辑器是否仍在运行。',
        'Could not read the local versions. Check that the canvas is still running.',
      ),
    );
  }
}
function resetState() {
  stopTrial();
  frameTravel = false;
  travel = 0;
  direction = 1;
  mode = 'pointer';
  exploded = 0;
  section = false;
  bed = 0;
  selected = '';
  group = [];
  hidden.clear();
  dims = false;
  edges = false;
  points = [];
}
function changeTab(key) {
  resetState();
  tab = key;
  if (tab !== 'try' || trial !== 'drive') pathIndex = 0;
  frameTravel = tab === 'try' && trial === 'drive';
  updateScene();
  if (tab === 'try' && trial === 'stress') stressView();
  if (tab === 'make' && r.beds) bed = 1;
  updateScene();
  renderTools();
  renderPanel();
  fit(bed ? [0, -0.36, 1] : r.view);
  panel.parentElement.scrollTop = 0;
}
function setTool(key) {
  playing = false;
  if (key === 'edges') edges = !edges;
  else if (key === 'dims') dims = !dims;
  else if (key === 'explode') {
    section = false;
    exploded = exploded ? 0 : 0.8;
    mode = 'pointer';
    travel = 0;
    frameTravel = false;
  } else if (key === 'section') {
    section = !section;
    exploded = 0;
    mode = 'pointer';
    travel = 0;
    frameTravel = false;
  } else {
    mode = mode === key ? 'pointer' : key;
    if (mode === 'sketch') {
      section = false;
      exploded = 0;
      travel = 0;
      initSketch(selected && find(selected).cad ? selected : undefined);
    }
    if (mode === 'measure') points = [];
  }
  updateScene();
  renderTools();
  renderPanel();
  if (['explode', 'section', 'sketch'].includes(key)) fit();
  if (['sketch', 'measure', 'pin'].includes(key)) panel.parentElement.scrollTop = 0;
}
document.addEventListener('click', (e) => {
  const action = e.target.closest('[data-act]')?.dataset.act;
  if (!action || busy) return;
  const [key, ...bits] = action.split(':'),
    id = bits.join(':');
  switch (key) {
    case 'tab':
      changeTab(id);
      return;
    case 'tool':
      setTool(id);
      return;
    case 'select':
      select(id);
      return;
    case 'deselect':
      select('');
      return;
    case 'eye':
      if (hidden.has(id)) hidden.delete(id);
      else {
        hidden.add(id);
        if (selected === id) selected = '';
      }
      break;
    case 'all':
      hidden.clear();
      break;
    case 'isolate':
      hidden = new Set(parts.filter((p) => p.id !== selected).map((p) => p.id));
      break;
    case 'editSel':
      mode = 'pointer';
      setTool('sketch');
      return;
    case 'rmNote':
      comments.splice(+id, 1);
      break;
    case 'clear':
      points = [];
      break;
    case 'home':
      fit(bed ? [0, -0.36, 1] : r.view);
      return;
    case 'zoomIn':
    case 'zoomOut':
      camera.zoom = Math.min(50, Math.max(0.1, camera.zoom * (key === 'zoomIn' ? 1.22 : 1 / 1.22)));
      camera.updateProjectionMatrix();
      dirty = true;
      return;
    case 'capture': {
      const c = document.createElement('canvas');
      c.width = canvas.width;
      c.height = canvas.height;
      const g = c.getContext('2d');
      g.fillStyle = '#f4f6f4';
      g.fillRect(0, 0, c.width, c.height);
      g.drawImage(canvas, 0, 0);
      c.toBlob((blob) => save(blob, `model-${r.version}.png`, 'image/png'));
      return;
    }
    case 'spin': {
      const q = drive().spin;
      if (!q) return;
      spin = { start: q.omega * impulseGain * (id === 'back' ? -1 : 1), initial: travel, time: 0 };
      playing = true;
      direction = 1;
      if (!frameTravel) {
        frameTravel = true;
        fit();
      }
      renderContext();
      renderPanel();
      return;
    }
    case 'toggle':
      spin = null;
      playing = !playing;
      if (playing && !frameTravel) {
        frameTravel = true;
        fit();
      }
      if (direction < 0 && travel === 0) direction = 1;
      renderContext();
      if (tab === 'try') renderPanel();
      return;
    case 'zero':
      spin = null;
      playing = false;
      travel = 0;
      direction = 1;
      frameTravel = false;
      updateScene();
      fit();
      break;
    case 'explodeClose':
      setTool('explode');
      return;
    case 'sliceClose':
      setTool('section');
      return;
    case 'flip':
      flip = !flip;
      updateSection();
      return;
    case 'trial':
      trial = id;
      scale = 1;
      forceFactor = 1;
      changeTab('try');
      return;
    case 'push':
    case 'drop':
    case 'rest':
      stopTrial();
      updateScene();
      if (key === 'rest') {
        renderPanel();
        fit(r.view);
        return;
      }
      rigidBody(key === 'push' ? pushSpeed() : 0, key === 'drop' ? dropHeight() : 0);
      fit(r.view);
      camera.zoom = 0.77;
      camera.updateProjectionMatrix();
      return;
    case 'setupDialog':
      return setupDialog();
    case 'applySetup':
    case 'resetSetup':
      return commitSetup(key === 'resetSetup');
    case 'catalog':
      return showPrinters();
    case 'pickMachine':
      $('dialog').close();
      return choosePrinter(id);
    case 'customBed':
      return editPlatform(true);
    case 'useCommon':
      $('dialog').close();
      return choosePrinter('common');
    case 'machineSettings':
      return editPlatform();
    case 'applyCustom':
    case 'applyBed':
      return commitPlatform(key === 'applyCustom');
    case 'ackPlate':
      plateError = '';
      renderPanel();
      return;
    case 'arrange':
      return arrange();
    case 'allPrint':
      settings.printIds = null;
      openParts = true;
      return arrange();
    case 'originalKit':
      $('dialog').close();
      return saveOriginal();
    case 'currentPlates':
      $('dialog').close();
      return savePlates();
    case 'savePlate':
      return savePlate();
    case 'savePlates':
      return savePlates();
    case 'plate':
      bed = +id;
      group = [];
      break;
    case 'step':
      bed = 0;
      group = r.steps[+id].parts;
      break;
    case 'archive':
      $('download').click();
      return;
    case 'file':
      downloadFile(id);
      return;
    case 'close':
      $('dialog').close();
      return;
    case 'apply':
      rebuild();
      return;
    case 'help':
      dialog(L('如何修改模型', 'How to change the model'), helpText());
      return;
    case 'restore':
      rebuild(id);
      return;
    case 'changes':
      changeFile();
      return;
    case 'revert':
      settings = structuredClone(r.settings);
      settings.sketches ??= [];
      if (plan) return arrange(false);
      break;
    case 'skUndo':
      sketch.points.pop();
      break;
    case 'removeSketch':
      settings.sketches.splice(+id, 1);
      break;
    case 'addSketch': {
      if (
        sketch.points.length < (sketch.kind === 'polygon' ? 3 : 2) ||
        !Number.isFinite(sketch.depth) ||
        !Number.isFinite(sketch.offset) ||
        !sketch.depth
      )
        return toast(L('请补全轮廓，并检查深度和偏移。', 'Complete the profile and check depth and offset.'));
      const { a, b, ...patch } = sketch;
      settings.sketches.push(structuredClone(patch));
      sketch.points = [];
      toast(
        L(
          '已加入修改单。重建后更新几何。',
          'Added to the change request. The geometry updates after a rebuild.',
        ),
      );
      break;
    }
    default:
      return;
  }
  updateScene();
  renderTools();
  renderPanel();
  if (['isolate', 'plate', 'step', 'all'].includes(key)) fit(bed ? [0, -0.36, 1] : r.view);
});
document.addEventListener('input', (e) => {
  const k = e.target.id,
    x = e.target.valueAsNumber;
  if (k.startsWith('param-')) {
    settings.params[k.slice(6)] = x;
    updatePending();
  }
  if (k === 'impulse') {
    impulseGain = x / 100;
    $('jValue').textContent = num(drive().spin.impulse * impulseGain * 1e6, 2) + ' μN·m·s';
  }
  if (k === 'travel') {
    spin = null;
    if (!frameTravel) {
      frameTravel = true;
      fit();
    }
    if (playing) {
      playing = false;
      const toggle = $('context').querySelector('[data-act=toggle]');
      toggle.innerHTML = ico('play');
      toggle.title = L('播放运动', 'Play motion');
      toggle.setAttribute('aria-label', L('播放运动', 'Play motion'));
      if (tab === 'try') renderPanel();
    }
    travel = x / 1000;
    direction = travel === 1 ? -1 : 1;
    updateScene(false);
    track();
  }
  if (k === 'explode') {
    exploded = x / 100;
    $('explodeValue').textContent = x + '%';
    updateScene(false);
  }
  if (k === 'slice') {
    sectionPos = x;
    updateSection();
  }
  if (k === 'partColor') {
    settings.colors ??= {};
    settings.colors[e.target.dataset.id] = e.target.value;
    updateScene(false);
  }
  if (k === 'skOffset') sketch.offset = x;
  if (k === 'skDepth') sketch.depth = x;
  if (k === 'mag' || k === 'force') {
    if (k === 'mag') scale = x;
    else forceFactor = x / 100;
    const c = r.studies[study];
    $('magValue').textContent = '×' + scale;
    $('forceValue').textContent = num(Math.hypot(...c.force) * forceFactor) + ' N';
    $('maxdisp').textContent = num(c.displacement * forceFactor, 4);
    $('maxstress').textContent = num(c.peak * forceFactor, 4) + ' MPa';
    updateField();
  }
});
document.addEventListener('change', (e) => {
  const k = e.target.id,
    v = e.target.value;
  if (k === 'partColor') {
    if (plan) arrange(false);
    else {
      renderPanel();
      updateScene(false);
    }
  }
  if (k === 'printerFamily' || k === 'printer') return choosePrinter(v);
  if (k === 'nozzle') {
    nozzleNotice = '';
    settings.nozzle = +v;
    return arrange();
  }
  if (k === 'embedSettings') {
    settings.embedSettings = e.target.checked;
    return arrange(false);
  }
  if (k === 'keepTogether') {
    settings.assembled = e.target.checked;
    return arrange();
  }
  if (k === 'monoColor') {
    settings.singleColor = v;
    return arrange();
  }
  if (k === 'limit') {
    settings.singleColor = v === 'mono' ? '#247572' : null;
    settings.colorLimit = v === 'mono' ? 1 : +v;
    return arrange();
  }
  if (k.startsWith('job-')) {
    const selectedIds = printParts.filter((p) => $('job-' + p.id).checked).map((p) => p.id);
    if (!selectedIds.length) {
      e.target.checked = true;
      return toast(L('至少保留一件。', 'Keep at least one part.'));
    }
    settings.printIds = selectedIds.length === printParts.length ? null : selectedIds;
    openParts = true;
    return arrange();
  }
  if (k === 'cutAxis') {
    sectionAxis = +v;
    updateSection();
  }
  if (k === 'explode') fit();
  if (k === 'motionScene') {
    pathIndex = +v;
    changeTab('try');
  }
  if (k === 'study') {
    study = +v;
    changeTab('try');
  }
  if (k === 'skPart' || k === 'skPlane') {
    initSketch($('skPart').value, $('skPlane').value);
    renderPanel();
  }
  if (k === 'skKind') {
    sketch.kind = v;
    sketch.points = [];
    renderPanel();
  }
  if (k === 'skOp') sketch.op = v;
});
document.addEventListener('keydown', (e) => {
  if ($('dialog').open || e.target.matches('input,textarea,select,button')) return;
  if (e.key === 'Escape') {
    mode = 'pointer';
    selected = '';
    section = false;
    exploded = 0;
    spin = null;
    playing = false;
    updateScene();
    renderPanel();
    renderTools();
    fit();
  }
  if (e.key.toLowerCase() === 'f') fit(r.view);
});
$('dialog').onclick = (e) => {
  if (e.target === $('dialog') && !busy) $('dialog').close();
};
updateScene();
renderTools();
renderPanel();
resize();
fit(r.view);
new ResizeObserver(resize).observe(stage);
animate(performance.now());

// Links from the optional compatibility report choose a known offline layout only.
if (!live && r.beds) {
  const target = new URLSearchParams(location.hash.slice(1)).get('printer');
  if (target) {
    changeTab('make');
    if (!Object.hasOwn(machines, target)) {
      plateError = L(
        '链接中的机型不在此版本中，请重新选择。',
        'The printer in the link is not part of this version. Choose another one.',
      );
      renderPanel();
    } else if (target !== plan.machine.id) choosePrinter(target);
  }
}

// Unmodified legacy files keep the validated, geometry-only payload.
function includeHints() {
  return settings.embedSettings ?? plateKey(settings) !== plateKey(r.settings);
}
function plateKey(p, geometryOnly = false) {
  return JSON.stringify([
    p.bed,
    p.colors || {},
    p.colorLimit || 0,
    p.printIds || null,
    p.printer,
    geometryOnly ? null : p.nozzle,
    p.reserve || 0,
    p.margin ?? 9,
    p.keepouts || [],
    p.singleColor || null,
    p.assembled || false,
    geometryOnly ? null : p.sliceOverrides || {},
  ]);
}
function arrange(go = true) {
  try {
    const next = planPlates(parts, settings, r.gap);
    plateError = '';
    plan = next;
    plan.limit = settings.colorLimit || 0;
    planChanged =
      plateKey(settings) !== plateKey(r.settings) || includeHints() !== !!r.settings.embedSettings;
    if (go) bed = 1;
    plateObject();
    updateScene();
    renderTools();
    renderPanel();
    if (go) fit([0, -0.36, 1]);
    $('download').innerHTML =
      ico('down') +
      `<span>${planChanged ? L('原版制作包', 'Original package') : L('下载制作包', 'Download package')}</span>`;
    if (go) toast(`${many(plan.plates.length, '盘', 'plate')} · ${many(plan.rows.size, '件', 'part')}`, 1500);
  } catch (error) {
    plateError = error.message;
    nozzleNotice = '';
    const keys = [
      'bed',
      'printer',
      'nozzle',
      'reserve',
      'margin',
      'keepouts',
      'assembled',
      'singleColor',
      'sliceOverrides',
      'embedSettings',
      'printIds',
      'colorLimit',
      'colors',
    ];
    for (const k of keys) {
      if (k in plan.options) settings[k] = structuredClone(plan.options[k]);
      else delete settings[k];
    }
    updateScene();
    toast(error.message, 5500);
    renderPanel();
  }
}
function geometryPending() {
  return (
    Object.entries(r.params).some(([k, v]) => v.value !== settings.params[k]) ||
    JSON.stringify(settings.sketches) !== JSON.stringify(r.settings.sketches || [])
  );
}
// Preserve the original manufacturing payload and checksums until the layout changes.
const plateFile = (i) => `plate-${String(i + 1).padStart(2, '0')}.3mf`;
function originalPlates() {
  return T.unzipSync(archive(), { filter: (q) => /^plate-\d+\.3mf$/.test(q.name) });
}
function platePayload(i, saved) {
  const name = plateFile(i);
  const order = saved ? printParts.filter((p) => p.bed === i + 1) : plan.plates[i].parts;
  if (!saved) return { order, data: offline3mf(plan, i, nodes, includeHints()) };
  if (!planChanged) return { order, data: saved[name] };
  // A settings-only edit preserves the original double-precision model XML.
  const geometry = T.unzipSync(saved[name], { filter: (q) => q.name === '3D/3dmodel.model' })[
    '3D/3dmodel.model'
  ];
  return { order, data: plate3mf(geometry, order, settings, includeHints()) };
}
function preservedGeometry() {
  return plateKey(settings, true) === plateKey(r.settings, true) ? originalPlates() : null;
}
function savePlate() {
  if (plateError || geometryPending())
    return toast(L('请先解决排盘问题或重建模型。', 'Solve the layout problem or rebuild the model first.'));
  if (!bed) return toast(L('请先选择一盘。', 'Choose a plate first.'));
  const name = plateFile(bed - 1);
  if (!planChanged) return downloadFile(name);
  save(platePayload(bed - 1, preservedGeometry()).data, plan.machine.id + '-' + r.version + '-' + name);
}
function savePlates() {
  if (plateError || geometryPending())
    return toast(L('请先解决排盘问题或重建模型。', 'Solve the layout problem or rebuild the model first.'));
  const files = {},
    map = [];
  const stored = preservedGeometry();
  plan.plates.forEach((q, i) => {
    const name = plateFile(i);
    const { order: ordered, data } = platePayload(i, stored);
    files[name] = [data, { level: 0 }];
    map.push({
      file: name,
      ...(!planChanged ? { sha256: r.files[name].sha256 } : {}),
      embeddedSettings: includeHints() && ordered.some((p) => !!effectiveSetup(p)),
      parts: ordered.map((p) => ({
        id: p.id,
        label: p.label,
        color: plan.rows.get(p.id).color,
        material: p.material,
        slicingSuggestion: effectiveSetup(p),
        ...(includeHints() && effectiveSetup(p)
          ? {
              embeddedLayerRange:
                effectiveSetup(p).layer >= 0.01 && effectiveSetup(p).layer <= 0.8 * plan.machine.nozzle,
            }
          : {}),
      })),
    });
  });
  files['plates.json'] = T.strToU8(
    JSON.stringify(
      {
        geometry: r.revision,
        layout: !planChanged ? 'original' : stored ? 'settings-only' : 'repacked',
        bed: plan.bed,
        printer: plan.machine,
        sliceOverrides: settings.sliceOverrides || {},
        colors: settings.singleColor || 'design',
        assembled: !!settings.assembled,
        colorLimit: settings.colorLimit || 0,
        plates: map,
      },
      null,
      2,
    ),
  );
  save(T.zipSync(files), `plates-${plan.machine.id}-${r.version}.zip`, 'application/zip');
}
function printPanel() {
  const q = plan.plates[bed - 1],
    n = plan.plates.length;
  const changed = geometryPending();
  const selected = plan.rows.size !== printParts.length;
  const quick =
    !plateError && !changed
      ? `<div class="actions">${btn('savePlates', 'down', selected ? L('试打零件 ZIP', 'Test parts ZIP') : L('全部排盘 ZIP', 'All plates ZIP'), 'solid')}${bed ? btn('savePlate', 'down', n > 1 ? L('第 ', 'Plate ') + bed + L(' 盘 3MF', ' as 3MF') : L('本盘 3MF', 'This plate as 3MF'), '') : ''}</div>`
      : '';
  return `<div class="between" style="margin:13px 0 6px"><h2>${L('打印排盘', 'Print plates')}</h2><span class="tag live">${many(plan.rows.size, '件', 'part')} · ${many(n, '盘', 'plate')}</span></div>
    ${printerControls()}
    ${quick}
    ${quick && plan.plates.some((p) => p.colors.size > 1) ? L('<div class="note">同盘有多色。单料打印可选「全部统一用色」或「每盘单色」。</div>', '<div class="note">Several colors on one plate. To print in one color, choose “One color for everything” or “one color per plate”.</div>') : ''}
    <details id="jobs" ${openParts ? 'open' : ''}><summary class="meta">${L('选择试打零件 · ', 'Choose parts for a test print · ')}${plan.rows.size} / ${printParts.length}${ico('chevron', 14)}</summary>
    <div class="list">${printParts.map((p) => `<label class="job"><input id="job-${p.id}" type="checkbox" ${checked(p) ? 'checked' : ''}>${swatch(p)}<span>${esc(p.label)}</span><small>${plan.rows.get(p.id)?.plate ? `${L('第 ', 'Plate ')}${plan.rows.get(p.id).plate}${L(' 盘', ' ')}` : L('跳过', 'Skipped')}</small></label>`).join('')}</div>
    ${btn('allPrint', '', L('选择全部', 'Select all'), 'flat small good')}</details>
    <div class="toolrow">${btn('plate:0', 'design', L('装配', 'Assembly'), bed ? 'small' : 'small on')}${plan.plates.map((_, i) => btn('plate:' + (i + 1), '', L('第 ', 'Plate ') + (i + 1) + L(' 盘', ' '), bed === i + 1 ? 'small on' : 'small')).join('')}</div>
    ${
      q
        ? `<div class="detail"><div class="between"><b>${many(q.parts.length, '件', 'part')} · ${esc(q.material)}</b><span class="inline">${[...q.colors].map((c) => `<i class="swatch" style="--c:${c}" title="${c}"></i>`).join('')}</span></div>
    <div class="note">${esc(q.parts.map((p) => p.label).join(L('、', ', ')))}</div>
    ${pair(
      L('实心估重', 'Weight if solid'),
      num(
        q.parts.reduce((s, p) => s + p.solidGrams, 0),
        1,
      ) + ' g',
    )}
    <details><summary class="meta">${L('逐件切片建议', 'Slicing suggestions per part')}${ico('chevron', 14)}</summary>${q.parts
      .map(
        (p) => `<h3>${esc(p.label)} <small>${esc(p.id)}</small></h3>
    ${effectiveSetup(p) ? `<div class="note">${effectiveSetup(p).walls}${L(' 道壁 · ', ' walls · ')}${effectiveSetup(p).infill}${L('% 填充 · ', '% infill · ')}${effectiveSetup(p).layer}${L(' mm 层高', ' mm layers')}</div>` : ''}
    <div class="note">${L('贴床 ', 'On the bed ')}${num(p.contactArea, 1)}${L(' mm² · 悬空 ', ' mm² · hanging free ')}${num(p.overhangArea, 1)} mm²<br>${esc(p.note)}</div>`,
      )
      .join('')}
    <div class="note">${L('悬空面指比 45° 更平、下面没有材料的面。短的可以直接桥接，其余需要支撑。', 'Free surfaces are flatter than 45° with nothing below. Short ones can be bridged, others need supports.')}</div></details></div>`
        : ''
    }
    ${q && !plateError && !changed ? plateWarnings(q) : ''}
    ${changed ? warn(L('有未重建的几何修改。重新生成模型后才能下载新排盘。', 'Some geometry changes are not rebuilt. Rebuild the model before downloading new plates.')) : ''}
    ${plan.rows.size !== printParts.length ? warn(L('仅排入部分试打件，完整装配还需要其他零件。', 'Only some parts are on the plates. The full assembly needs the others too.')) : ''}
    ${planChanged && !plateError ? `<p>${L('排盘已更新，请重新切片。原版制作包保留改动前的数据。', 'The plates changed. Slice them again. The original package keeps the earlier data.')}</p><div class="actions">${btn('apply', live ? 'check' : 'down', live ? L('重建完整制作包', 'Rebuild the full package') : L('导出修改单', 'Export change request'), '')}</div>` : ''}
    <p>${L('每份 3MF 对应一盘。请在切片器选择实机和耗材，复核壁数、填充、层高、料槽及支撑。若参数未读入，请按逐件建议设置。', 'Each 3MF is one plate. Choose your printer and filament in the slicer and check walls, infill, layer height, filament slots and supports. If settings were not read, enter the suggestions per part.')}</p>`;
}
