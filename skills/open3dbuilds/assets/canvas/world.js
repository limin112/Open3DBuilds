'use strict';
// The 3D view. Knows meshes, poses and animations, nothing about events or panels.
const T = Engine;
const FRONT = 0,
  BACK = 1,
  DOUBLE = 2;
const JADE = 0x1b8a7c,
  RUST = 0xd0552a,
  INK = 0x163c37;
const calm = matchMedia('(prefers-reduced-motion: reduce)');
const ease = (t) => (t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2);
const mix = (a, b, t) => a + (b - a) * t;

const VIEWS = {
  iso: [0.86, -1.35, 1.05],
  front: [0, -1, 0],
  back: [0, 1, 0],
  left: [-1, 0, 0],
  right: [1, 0, 0],
  top: [0, -0.0001, 1],
  bottom: [0, -0.0001, -1],
};

/** Pose of a moving part at t from 0 to 1. Same rule as geometry.at in the engine. */
function motionPose(m, t) {
  if (!m) return new T.Matrix4();
  let angle, shift;
  if (m.frames) {
    const f = m.frames;
    let i = 1;
    while (i < f.length - 1 && f[i][0] < t) i++;
    const u = Math.min(1, Math.max(0, (t - f[i - 1][0]) / (f[i][0] - f[i - 1][0])));
    const at = (k) => mix(f[i - 1][k], f[i][k], u);
    angle = at(1);
    shift = [at(2), at(3), at(4)];
  } else {
    angle = m.degrees * t;
    shift = m.slide.map((x) => x * t);
  }
  const pivot = new T.Vector3(...m.pivot);
  return new T.Matrix4()
    .makeTranslation(...shift)
    .multiply(new T.Matrix4().makeTranslation(pivot.x, pivot.y, pivot.z))
    .multiply(new T.Matrix4().makeRotationAxis(new T.Vector3(...m.axis), (angle * Math.PI) / 180))
    .multiply(new T.Matrix4().makeTranslation(-pivot.x, -pivot.y, -pivot.z));
}

/** Binary mesh from mesher.Display.pack */
function readMesh(buffer) {
  const head = new DataView(buffer);
  if (head.getUint32(0, false) !== 0x42414d31) throw Error('Unknown mesh format');
  const [points, faces, edges] = [4, 8, 12].map((at) => head.getUint32(at, true));
  let at = 16;
  const position = new Float32Array(buffer, at, points * 3);
  at += points * 12;
  const packed = new Int16Array(buffer, at, points * 3);
  at += points * 6 + ((4 - ((points * 6) % 4)) % 4);
  const normal = new Float32Array(points * 3);
  for (let i = 0; i < normal.length; i++) normal[i] = packed[i] / 32767;
  const surface = new T.BufferGeometry();
  surface.setAttribute('position', new T.BufferAttribute(position, 3));
  surface.setAttribute('normal', new T.BufferAttribute(normal, 3));
  surface.setIndex(new T.BufferAttribute(new Uint32Array(buffer, at, faces * 3), 1));
  surface.computeBoundingBox();
  surface.computeBoundingSphere();
  const outline = new T.BufferGeometry();
  outline.setAttribute('position', surface.attributes.position);
  outline.setIndex(new T.BufferAttribute(new Uint32Array(buffer, at + faces * 12, edges * 2), 1));
  return { surface, outline };
}

class World {
  constructor(canvas, source) {
    this.canvas = canvas;
    this.source = source; // async (name) => ArrayBuffer
    this.parts = new Map();
    this.meshes = new Map();
    this.tweens = new Set();
    this.follow = true;
    this.plates = null;
    this.travel = 0;
    this.motions = {};
    this.selected = null;
    this.onframe = () => {};
    this.onlook = () => {};
    const plain = T.drawsWithoutCard();
    this.renderer = new T.WebGLRenderer({ canvas, antialias: !plain, alpha: true });
    this.renderer.outputColorSpace = T.SRGBColorSpace;
    this.renderer.shadowMap.enabled = !plain;
    this.renderer.shadowMap.type = T.VSMShadowMap;
    this.renderer.localClippingEnabled = true;
    this.scene = new T.Scene();
    this.camera = new T.OrthographicCamera(-1, 1, 1, -1, 0.1, 1e5);
    this.camera.up.set(0, 0, 1);
    this.controls = new T.OrbitControls(this.camera, canvas);
    Object.assign(this.controls, { enableDamping: false, zoomToCursor: true, screenSpacePanning: true });
    // A click alone keeps the camera following. Only a real turn, shift or zoom takes it over.
    let held = false;
    this.controls.addEventListener('start', () => (held = true));
    this.controls.addEventListener('end', () => (held = false));
    this.controls.addEventListener('change', () => {
      if (held && this.follow) {
        this.follow = false;
        this.stop('camera');
        this.onlook();
      }
      this.touch();
    });
    this.lights();
    this.ground = new T.Group();
    this.overlay = new T.Group();
    this.bench = new T.Group();
    this.scene.add(this.ground, this.overlay, this.bench);
    this.home = new T.Box3(new T.Vector3(-60, -60, 0), new T.Vector3(60, 60, 40));
    this.plan = null;
    this.direction = new T.Vector3(...VIEWS.iso).normalize();
    this.grid();
    this.resize();
    this.frame(false);
    new ResizeObserver(() => this.resize()).observe(canvas.parentElement);
  }

  lights() {
    const env = new T.PMREMGenerator(this.renderer),
      room = new T.RoomEnvironment();
    this.scene.environment = env.fromScene(room, 0.04).texture;
    this.scene.environmentIntensity = 0.24;
    room.dispose();
    env.dispose();
    const fill = new T.DirectionalLight(0xe5f5ff, 0.36);
    fill.position.set(2, 1.5, 2);
    this.sun = new T.DirectionalLight(0xfff8f1, 1.6);
    this.sun.castShadow = true;
    this.sun.shadow.mapSize.set(1024, 1024);
    this.sun.shadow.radius = 5;
    this.sun.shadow.blurSamples = 12;
    this.sun.shadow.bias = -0.0003;
    this.floor = new T.Mesh(
      new T.PlaneGeometry(1, 1),
      new T.ShadowMaterial({ color: 0x1b3837, opacity: 0.15 }),
    );
    this.floor.receiveShadow = true;
    this.scene.add(
      new T.HemisphereLight(0xf7fcff, 0xf4eee4, 0.62),
      this.sun,
      this.sun.target,
      fill,
      this.floor,
    );
  }

  // Meshes ------------------------------------------------------------------------------------

  /** Geometry by content hash. Old ones are dropped once many have piled up. */
  load(name) {
    let entry = this.meshes.get(name);
    if (!entry) {
      entry = this.source(name).then(readMesh);
      entry.catch(() => this.meshes.delete(name));
    }
    this.meshes.delete(name);
    this.meshes.set(name, entry);
    if (this.meshes.size > 180) {
      const used = new Set([...this.parts.values()].map((p) => p.mesh));
      for (const [key, old] of this.meshes) {
        if (used.has(key) || key === name) continue;
        this.meshes.delete(key);
        old.then((g) => (g.surface.dispose(), g.outline.dispose())).catch(() => {});
        if (this.meshes.size <= 120) break;
      }
    }
    return entry;
  }

  // Animation ---------------------------------------------------------------------------------

  /** Run draw(0..1). Finishes at once when nobody can see it. */
  tween(key, duration, draw, shape = ease) {
    this.stop(key);
    if (document.hidden || duration <= 0) {
      draw(1);
      this.touch();
      return Promise.resolve();
    }
    return new Promise((done) => {
      const item = { key, start: performance.now(), duration, draw, shape, done };
      this.tweens.add(item);
      this.touch();
    });
  }

  stop(key, finish = false) {
    for (const item of this.tweens) {
      if (item.key !== key) continue;
      this.tweens.delete(item);
      if (finish) item.draw(1);
      item.done();
    }
  }

  /** Jump to the end of everything that is moving, for example when the tab is hidden. */
  settle() {
    for (const item of [...this.tweens]) {
      this.tweens.delete(item);
      item.draw(1);
      item.done();
    }
    this.touch();
  }

  touch() {
    if (this.pending) return;
    this.pending = requestAnimationFrame(() => {
      this.pending = 0;
      const now = performance.now();
      for (const item of [...this.tweens]) {
        const t = Math.min(1, (now - item.start) / item.duration);
        item.draw(item.shape(t));
        if (t < 1) continue;
        this.tweens.delete(item);
        item.done();
      }
      this.draw();
      if (this.tweens.size) this.touch();
    });
  }

  draw() {
    this.aim();
    this.renderer.render(this.scene, this.camera);
    this.onframe();
  }

  // Parts -------------------------------------------------------------------------------------

  part(id, look) {
    let part = this.parts.get(id);
    if (!part) {
      const group = new T.Group();
      group.matrixAutoUpdate = false;
      const face = new T.MeshStandardMaterial({
        roughness: 0.5,
        metalness: 0.05,
        side: DOUBLE,
        polygonOffset: true,
        polygonOffsetFactor: 1,
        polygonOffsetUnits: 1,
      });
      const line = new T.LineBasicMaterial({ color: INK, transparent: true, opacity: 0.42 });
      const body = new T.Mesh(new T.BufferGeometry(), face);
      const wire = new T.LineSegments(new T.BufferGeometry(), line);
      body.castShadow = body.receiveShadow = true;
      body.userData.id = id;
      group.add(body, wire);
      group.visible = false;
      this.scene.add(group);
      part = { id, group, body, wire, face, line, mesh: null, hidden: false, pose: new T.Matrix4() };
      this.parts.set(id, part);
    }
    if (look) {
      part.look = look;
      this.paint(part);
    }
    return part;
  }

  paint(part) {
    const glass = part.look.process === 'reference';
    const lit = part.id === this.selected;
    const color = this.plates?.parts[part.id]?.color || part.look.color;
    part.face.color.set(color);
    part.face.emissive.setHex(lit ? JADE : 0x000000);
    part.face.emissiveIntensity = lit ? 0.22 : 0;
    const opacity = glass ? 0.28 : part.faint ? 0.16 : 1;
    if (part.face.transparent !== opacity < 1) part.face.needsUpdate = true;
    part.face.transparent = opacity < 1;
    part.face.opacity = opacity;
    part.face.depthWrite = opacity === 1;
    // A phone on its stand shares a face with it. The one of the phone goes behind, or both flicker.
    part.face.polygonOffsetFactor = part.face.polygonOffsetUnits = glass ? 4 : 1;
    part.body.castShadow = opacity === 1;
    part.line.color.setHex(lit ? JADE : INK);
    part.line.opacity = lit ? 0.95 : part.faint ? 0.2 : 0.42;
    this.touch();
  }

  /** Swap in a new shape, without any animation. */
  async set(id, name, look) {
    const part = this.part(id, look);
    const { surface, outline } = await this.load(name);
    this.dress(part, name, surface, outline);
  }

  dress(part, name, surface, outline) {
    part.mesh = name;
    part.body.geometry = surface;
    part.wire.geometry = outline;
    part.box = surface.boundingBox;
    part.group.visible = !part.hidden;
    this.place(part);
    this.touch();
  }

  /** Show one operation: a new part grows, removed material flashes and leaves, added material settles. */
  async evolve(id, step, look, duration) {
    const part = this.part(id, look);
    const ghosts = ['removed', 'added'].filter((k) => step[k]);
    const [{ surface, outline }, ...extra] = await Promise.all(
      [step.mesh, ...ghosts.map((k) => step[k])].map((n) => this.load(n)),
    );
    const first = !part.mesh;
    const quick = duration <= 0 || calm.matches || document.hidden || part.hidden;
    if (quick) return this.dress(part, step.mesh, surface, outline);
    if (first) {
      this.dress(part, step.mesh, surface, outline);
      this.frame(true);
      return this.grow(part, duration * 1.35);
    }
    if (!ghosts.length) {
      this.dress(part, step.mesh, surface, outline);
      return this.tween(id, duration * 0.6, (t) => (part.face.emissiveIntensity = 0.35 * (1 - t))).then(() =>
        this.paint(part),
      );
    }
    const shown = ghosts.map((kind, i) => {
      const ghost = new T.Mesh(
        extra[i].surface,
        new T.MeshBasicMaterial({
          color: kind === 'removed' ? RUST : JADE,
          transparent: true,
          opacity: 0,
          side: DOUBLE,
          depthWrite: false,
          polygonOffset: true,
          polygonOffsetFactor: -2,
          polygonOffsetUnits: -2,
        }),
      );
      ghost.renderOrder = 3;
      part.group.add(ghost);
      return { ghost, kind };
    });
    let swapped = false;
    const swap = () => {
      if (swapped) return;
      swapped = true;
      this.dress(part, step.mesh, surface, outline);
      this.frame(true);
    };
    if (!step.added) swap();
    await this.tween(
      id,
      duration,
      (t) => {
        if (t > 0.45) swap();
        for (const { ghost, kind } of shown)
          ghost.material.opacity =
            kind === 'removed'
              ? 0.85 * (1 - t) ** 1.4
              : t < 0.45
                ? 0.8 * (t / 0.45)
                : 0.8 * (1 - (t - 0.45) / 0.55);
      },
      (t) => t,
    );
    swap();
    for (const { ghost } of shown) {
      part.group.remove(ghost);
      ghost.material.dispose();
    }
  }

  /** Layer by layer, like the print. Back faces in one flat color look like a solid section. */
  async grow(part, duration) {
    const { min, max } = part.box.clone().applyMatrix4(part.group.matrix);
    const height = Math.max(max.z - min.z, 0.01),
      band = height * 0.03 + 0.05;
    const below = new T.Plane(new T.Vector3(0, 0, -1), min.z),
      above = new T.Plane(new T.Vector3(0, 0, 1), -min.z);
    const inside = new T.Mesh(
      part.body.geometry,
      new T.MeshBasicMaterial({ color: 0xa6ddd1, side: BACK, clippingPlanes: [below] }),
    );
    const edge = new T.Mesh(
      part.body.geometry,
      new T.MeshBasicMaterial({
        color: 0x74d3c2,
        clippingPlanes: [below, above],
        polygonOffset: true,
        polygonOffsetFactor: -1,
        polygonOffsetUnits: -1,
      }),
    );
    part.group.add(inside, edge);
    part.face.side = FRONT;
    part.face.clippingPlanes = part.line.clippingPlanes = [below];
    part.face.clipShadows = true;
    part.face.needsUpdate = part.line.needsUpdate = true;
    await this.tween(part.id, duration, (t) => {
      below.constant = min.z + (height + band) * t;
      above.constant = band - below.constant;
    });
    part.group.remove(inside, edge);
    inside.material.dispose();
    edge.material.dispose();
    part.face.side = DOUBLE;
    part.face.clippingPlanes = part.line.clippingPlanes = null;
    part.face.needsUpdate = part.line.needsUpdate = true;
    this.touch();
  }

  drop(id) {
    const part = this.parts.get(id);
    if (!part) return;
    this.stop(id);
    this.scene.remove(part.group);
    part.face.dispose();
    part.line.dispose();
    this.parts.delete(id);
    if (this.selected === id) this.selected = null;
    this.touch();
  }

  hide(id, hidden) {
    const part = this.parts.get(id);
    if (!part) return;
    part.hidden = hidden;
    part.group.visible = Boolean(part.mesh) && !hidden;
    this.touch();
  }

  select(id) {
    const before = this.selected;
    this.selected = id;
    for (const key of [before, id]) if (this.parts.has(key)) this.paint(this.parts.get(key));
  }

  /** Show overlapping volumes in rust. With focus, everything else turns see-through. */
  alarm(hits, focus) {
    while (this.overlay.children.length) this.overlay.remove(this.overlay.children[0]);
    for (const part of this.parts.values()) {
      part.faint = focus && hits.length > 0;
      this.paint(part);
    }
    const mine = (this.alarms = (this.alarms || 0) + 1);
    for (const hit of hits) {
      if (!hit.mesh) continue;
      this.load(hit.mesh).then(({ surface }) => {
        if (mine !== this.alarms) return;
        const mark = new T.Mesh(
          surface,
          new T.MeshBasicMaterial({
            color: RUST,
            side: DOUBLE,
            depthTest: false,
            transparent: true,
            opacity: 0.92,
          }),
        );
        mark.renderOrder = 5;
        this.overlay.add(mark);
        this.touch();
      });
    }
  }

  // Where parts are ---------------------------------------------------------------------------

  place(part) {
    const spot = this.plates && this.plates.parts[part.id];
    if (this.plates) part.group.visible = Boolean(spot && part.mesh) && !part.hidden;
    else part.group.visible = Boolean(part.mesh) && !part.hidden;
    part.goal = spot
      ? new T.Matrix4()
          .makeTranslation(...this.berth(spot.plate), 0)
          .multiply(new T.Matrix4().set(...spot.matrix.flat()))
      : motionPose(this.motions[part.id], this.travel);
    if (!part.flying) this.settlePose(part, part.goal);
  }

  settlePose(part, matrix) {
    part.group.matrix.copy(matrix);
    part.group.matrixWorldNeedsUpdate = true;
  }

  berth(plate) {
    const [w, d] = this.plates.machine.bed,
      gap = Math.max(w, d) * 0.14,
      columns = Math.ceil(Math.sqrt(this.plates.count));
    const column = (plate - 1) % columns,
      row = Math.floor((plate - 1) / columns);
    return [column * (w + gap), -row * (d + gap)];
  }

  move(t, motions = this.motions) {
    this.travel = t;
    this.motions = motions;
    for (const part of this.parts.values()) this.place(part);
    this.touch();
  }

  /** Same as lay, without the flight. */
  lie(plates) {
    this.plates = plates;
    this.table();
    for (const part of this.parts.values()) {
      this.place(part);
      this.paint(part);
    }
  }

  /** Fly between the assembly and the print plates. */
  async lay(plates) {
    const from = new Map([...this.parts.values()].map((p) => [p.id, p.group.matrix.clone()]));
    this.plates = plates;
    this.table();
    for (const part of this.parts.values()) {
      part.flying = true;
      this.place(part);
      this.paint(part);
    }
    this.follow = true;
    this.frame(true, 900);
    const split = (m) => {
      const p = new T.Vector3(),
        q = new T.Quaternion(),
        s = new T.Vector3();
      m.decompose(p, q, s);
      return [p, q, s];
    };
    const paths = [...this.parts.values()].map((p) => [p, split(from.get(p.id)), split(p.goal)]);
    const lift = this.reach().getSize(new T.Vector3()).length() * 0.12;
    await this.tween('lay', calm.matches ? 0 : 900, (t) => {
      for (const [part, a, b] of paths) {
        const spot = a[0].clone().lerp(b[0], t);
        spot.z += Math.sin(Math.PI * t) * lift;
        this.settlePose(part, new T.Matrix4().compose(spot, a[1].clone().slerp(b[1], t), a[2]));
      }
    });
    for (const [part] of paths) {
      part.flying = false;
      this.place(part);
    }
    this.touch();
  }

  table() {
    while (this.bench.children.length) this.bench.remove(this.bench.children[0]);
    this.ground.visible = !this.plates;
    if (!this.plates) return;
    const { bed, exclude } = this.plates.machine,
      [w, d] = bed;
    for (let n = 1; n <= this.plates.count; n++) {
      const [x, y] = this.berth(n);
      const slab = new T.Mesh(
        new T.BoxGeometry(w, d, 3),
        new T.MeshStandardMaterial({ color: 0xe3eae7, roughness: 0.85 }),
      );
      slab.position.set(x + w / 2, y + d / 2, -1.62);
      slab.receiveShadow = true;
      const lines = [];
      for (let i = 0; i <= w; i += 10) lines.push(x + i, y, -0.08, x + i, y + d, -0.08);
      for (let i = 0; i <= d; i += 10) lines.push(x, y + i, -0.08, x + w, y + i, -0.08);
      this.bench.add(slab, segments(lines, 0x93aba2, 0.5));
      for (const [a, b, c, e] of exclude || []) {
        const zone = new T.Mesh(
          new T.PlaneGeometry(c - a, e - b),
          new T.MeshBasicMaterial({ color: 0xe47848, transparent: true, opacity: 0.75 }),
        );
        zone.position.set(x + (a + c) / 2, y + (b + e) / 2, -0.04);
        this.bench.add(zone);
      }
    }
  }

  // Ground, plan and camera -------------------------------------------------------------------

  /** Bounds of what is visible, at rest. */
  reach(everything = false) {
    const box = new T.Box3();
    if (this.plates) {
      for (let n = 1; n <= this.plates.count; n++) {
        const [x, y] = this.berth(n),
          [w, d] = this.plates.machine.bed;
        box.expandByPoint(new T.Vector3(x, y, 0)).expandByPoint(new T.Vector3(x + w, y + d, 0));
      }
      return box;
    }
    for (const part of this.parts.values())
      if (part.mesh && !part.hidden && (everything || part.look?.process !== 'reference'))
        box.union(part.box);
    return box;
  }

  envelope(size) {
    if (this.plan) this.scene.remove(this.plan);
    this.plan = null;
    if (!size) {
      this.frame(true);
      return this.touch();
    }
    const [x, y, z] = size,
      low = [-x / 2, -y / 2, 0],
      high = [x / 2, y / 2, z];
    this.home = new T.Box3(new T.Vector3(...low), new T.Vector3(...high));
    const lines = [],
      dash = Math.max(x, y, z) / 60;
    const corner = (i) => [0, 1, 2].map((k) => ((i >> k) & 1 ? high[k] : low[k]));
    for (let i = 0; i < 8; i++)
      for (let k = 0; k < 3; k++) {
        if ((i >> k) & 1) continue;
        const a = corner(i),
          b = corner(i | (1 << k)),
          length = high[k] - low[k];
        for (let s = 0; s < length; s += dash * 2) {
          const p = [...a],
            q = [...a];
          p[k] = a[k] + s;
          q[k] = Math.min(a[k] + s + dash, b[k]);
          lines.push(...p, ...q);
        }
      }
    this.plan = segments(lines, 0x3c8f83, 0.55);
    this.scene.add(this.plan);
    this.frame(true);
  }

  /** Millimeter grid: 10 mm squares, a stronger line every 50 mm, fading out with distance. */
  grid() {
    const box = this.reach();
    if (box.isEmpty()) box.copy(this.home);
    const size = box.getSize(new T.Vector3()),
      center = box.getCenter(new T.Vector3());
    const span = Math.max(size.x, size.y, 60);
    const unit = span > 1500 ? 100 : span > 500 ? 50 : span < 12 ? 1 : 10;
    const radius = Math.ceil((span * 1.15) / unit) * unit;
    const key = [
      radius,
      unit,
      Math.round(center.x / unit),
      Math.round(center.y / unit),
      num(box.min.z, 2),
    ].join();
    if (key === this.gridKey) return;
    this.gridKey = key;
    this.unit = unit;
    const cx = Math.round(center.x / unit) * unit,
      cy = Math.round(center.y / unit) * unit,
      z = box.min.z - span * 0.0006;
    const points = [],
      colors = [];
    const line = (x1, y1, x2, y2, strong) => {
      const parts = 14;
      for (let i = 0; i < parts; i++)
        for (const t of [i / parts, (i + 1) / parts]) {
          const x = mix(x1, x2, t),
            y = mix(y1, y2, t),
            far = Math.hypot(x - cx, y - cy) / radius;
          points.push(x, y, z);
          colors.push(0.42, 0.55, 0.52, Math.max(0, 1 - far ** 1.8) * (strong ? 0.8 : 0.42));
        }
    };
    for (let i = -radius; i <= radius; i += unit) {
      const half = Math.sqrt(Math.max(0, radius ** 2 - i ** 2));
      line(cx + i, cy - half, cx + i, cy + half, Math.round((cx + i) / unit) % 5 === 0);
      line(cx - half, cy + i, cx + half, cy + i, Math.round((cy + i) / unit) % 5 === 0);
    }
    for (const child of [...this.ground.children]) {
      this.ground.remove(child);
      child.geometry.dispose();
    }
    const geometry = new T.BufferGeometry();
    geometry.setAttribute('position', new T.Float32BufferAttribute(points, 3));
    geometry.setAttribute('color', new T.Float32BufferAttribute(colors, 4));
    this.ground.add(
      new T.LineSegments(
        geometry,
        new T.LineBasicMaterial({ vertexColors: true, transparent: true, depthWrite: false }),
      ),
    );
    this.floor.position.set(center.x, center.y, z - 0.01);
    this.floor.scale.setScalar(span * 12);
  }

  resize() {
    const { clientWidth: w, clientHeight: h } = this.canvas.parentElement;
    if (!w || !h) return;
    this.renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
    this.renderer.setSize(w, h, false);
    this.width = w;
    this.height = h;
    this.lens(this.scale || 1);
    if (this.follow) this.frame(false);
    this.touch();
  }

  /** Millimeters per pixel at zoom 1. */
  lens(scale) {
    this.scale = scale;
    const w = (this.width * scale) / 2,
      h = (this.height * scale) / 2;
    Object.assign(this.camera, { left: -w, right: w, top: h, bottom: -h });
    this.camera.updateProjectionMatrix();
  }

  /** Smallest view of a box from the current direction. Margins keep it clear of the panels. */
  fit(box, direction, width = this.width, height = this.height, fill = [0.7, 0.62]) {
    const probe = new T.OrthographicCamera(-1, 1, 1, -1);
    probe.up.set(0, 0, 1);
    const center = box.getCenter(new T.Vector3());
    probe.position.copy(center).add(direction);
    probe.lookAt(center);
    probe.updateMatrixWorld();
    const view = probe.matrixWorld.clone().invert(),
      low = new T.Vector2(Infinity, Infinity),
      high = new T.Vector2(-Infinity, -Infinity);
    for (let i = 0; i < 8; i++) {
      const p = new T.Vector3(
        i & 1 ? box.max.x : box.min.x,
        i & 2 ? box.max.y : box.min.y,
        i & 4 ? box.max.z : box.min.z,
      ).applyMatrix4(view);
      low.min(new T.Vector2(p.x, p.y));
      high.max(new T.Vector2(p.x, p.y));
    }
    const scale = Math.max(
      (high.x - low.x) / (width * fill[0]),
      (high.y - low.y) / (height * fill[1]),
      0.004,
    );
    return { center, scale };
  }

  /** Keep the model in view while it grows, until someone takes the camera. */
  frame(animate, duration = 650, direction = null) {
    if (!this.follow && !direction) return;
    const box = this.reach();
    if (!this.plates && (box.isEmpty() || this.plan)) box.union(this.home);
    this.grid();
    const goal = direction || this.direction.clone();
    const { center, scale } = this.fit(box, goal);
    const from = {
      target: this.controls.target.clone(),
      scale: this.scale / this.camera.zoom,
      direction: this.camera.position.clone().sub(this.controls.target).normalize(),
    };
    if (!Number.isFinite(from.direction.x) || from.direction.lengthSq() < 0.5) from.direction.copy(goal);
    if (direction) this.direction.copy(direction);
    const same =
      from.target.distanceTo(center) < scale * 2 &&
      Math.abs(from.scale / scale - 1) < 0.01 &&
      from.direction.distanceTo(goal) < 0.002;
    if (same && animate) return;
    return this.tween('camera', animate && !calm.matches ? duration : 0, (t) => {
      this.camera.zoom = 1;
      this.lens(Math.exp(mix(Math.log(from.scale || scale), Math.log(scale), t)));
      this.controls.target.lerpVectors(from.target, center, t);
      const look = from.direction.clone().lerp(goal, t).normalize();
      this.camera.position.copy(this.controls.target).addScaledVector(look, 1);
      this.stand(look);
    });
  }

  /** Far enough away to never cut through the model. The distance has no effect on the picture. */
  stand(look) {
    const far =
      Math.max(this.reach().getSize(new T.Vector3()).length() || 0, this.scale * this.height, 100) * 4;
    this.camera.position.copy(this.controls.target).addScaledVector(look, far);
    this.camera.near = far * 0.01;
    this.camera.far = far * 4;
    this.camera.updateProjectionMatrix();
    this.camera.lookAt(this.controls.target);
    this.camera.updateMatrixWorld();
  }

  aim() {
    const box = this.reach();
    if (box.isEmpty()) box.copy(this.home);
    const size = box.getSize(new T.Vector3()).length(),
      center = box.getCenter(new T.Vector3());
    this.sun.target.position.copy(center);
    this.sun.position.copy(center).add(new T.Vector3(-0.7, -0.9, 1.9).multiplyScalar(size));
    const cam = this.sun.shadow.camera,
      r = size * 0.72;
    if (Math.abs(cam.right - r) > 1e-3) {
      Object.assign(cam, { left: -r, right: r, top: r, bottom: -r, near: size * 0.2, far: size * 5 });
      cam.updateProjectionMatrix();
      this.sun.shadow.normalBias = size * 0.001;
    }
  }

  look(name) {
    this.follow = true;
    this.frame(true, 500, new T.Vector3(...VIEWS[name]).normalize());
  }

  // Picking and labels ------------------------------------------------------------------------

  pick(x, y) {
    const ray = new T.Raycaster();
    ray.setFromCamera(new T.Vector2((x / this.width) * 2 - 1, 1 - (y / this.height) * 2), this.camera);
    const bodies = [...this.parts.values()].filter((p) => p.group.visible && p.mesh).map((p) => p.body);
    const hit = ray.intersectObjects(bodies, false)[0];
    if (!hit) return null;
    const part = this.parts.get(hit.object.userData.id);
    // Notes belong to the design, so store them in assembly coordinates, not on the plate.
    const back = part.group.matrix.clone().invert();
    const point = hit.point.clone().applyMatrix4(back),
      normal = hit.face.normal.clone();
    return { id: part.id, point: point.toArray(), normal: normal.toArray() };
  }

  /** Pixel position of a point on a part. Null when the part is not shown. */
  project(id, point) {
    const part = this.parts.get(id);
    if (!part?.group.visible) return null;
    const p = new T.Vector3(...point).applyMatrix4(part.group.matrix).project(this.camera);
    return [((p.x + 1) / 2) * this.width, ((1 - p.y) / 2) * this.height];
  }

  /** A picture for the agent, independent of what the person is looking at. */
  async picture(view, only, plates = null, everything = false, width = 1400, height = 1000) {
    this.settle();
    const before = this.plates;
    if (plates !== before) this.lie(plates);
    const shown = [...this.parts.values()].map((p) => [p, p.group.visible]);
    if (only && !this.parts.get(only)?.mesh) throw Error('Unknown part ' + only);
    if (only) for (const [p] of shown) p.group.visible = p.id === only;
    const box = only
      ? this.parts.get(only).box.clone().applyMatrix4(this.parts.get(only).group.matrix)
      : this.reach(everything);
    if (box.isEmpty()) box.copy(this.home);
    const look = new T.Vector3(...VIEWS[view]).normalize(),
      { center, scale } = this.fit(box, look, width, height, [0.9, 0.9]),
      eye = new T.OrthographicCamera(
        (-width * scale) / 2,
        (width * scale) / 2,
        (height * scale) / 2,
        (-height * scale) / 2,
      );
    const far = box.getSize(new T.Vector3()).length() * 4 + 100;
    eye.up.set(0, 0, 1);
    eye.position.copy(center).addScaledVector(look, far);
    eye.near = 0.01;
    eye.far = far * 3;
    eye.lookAt(center);
    eye.updateProjectionMatrix();
    const plan = this.plan?.visible;
    if (this.plan) this.plan.visible = false;
    this.aim();
    this.renderer.setPixelRatio(1);
    this.renderer.setSize(width, height, false);
    this.renderer.setClearColor(0xffffff, 1);
    this.renderer.render(this.scene, eye);
    const blob = await new Promise((done) => this.canvas.toBlob(done, 'image/png'));
    this.renderer.setClearColor(0x000000, 0);
    if (this.plan) this.plan.visible = plan;
    for (const [p, was] of shown) p.group.visible = was;
    if (plates !== before) this.lie(before);
    this.resize();
    this.draw();
    return blob;
  }
}

function segments(values, color, opacity) {
  return new T.LineSegments(
    new T.BufferGeometry().setAttribute('position', new T.Float32BufferAttribute(values, 3)),
    new T.LineBasicMaterial({ color, transparent: true, opacity }),
  );
}
