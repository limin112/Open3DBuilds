'use strict';
// Interface language: a choice made in this tab, else the language of the design.
const remember = (value) => {
  try {
    if (value) sessionStorage.setItem('lang', value);
    return sessionStorage.getItem('lang');
  } catch {
    return null; // storage is off for some local files
  }
};
const lang = remember() || document.documentElement.lang.slice(0, 2);
document.documentElement.lang = lang === 'zh' ? 'zh-CN' : 'en';
const L = (zh, en) => (lang === 'zh' ? zh : en);
/** many(3, '个零件', 'part') is "3 个零件" or "3 parts". */
const many = (n, zh, en) => (lang === 'zh' ? `${n} ${zh}` : `${n} ${en}${n === 1 ? '' : 's'}`);
// Offline implementation of the same free-rectangle layout as geometry.pack.
// The input poses are exact print rotations and translations from the CAD runner.
function planPlates(parts, options, gap) {
  const profile = machineInfo(options),
    [W, H, Z] = profile.bed;
  const brim = profile.reserve,
    edge = profile.margin + brim,
    sep = gap + 2 * brim,
    clearance = Math.max(gap, profile.margin) + brim;
  const jobs = parts.filter(
    (p) => p.process === 'print' && (!options.printIds || options.printIds.includes(p.id)),
  );
  if (!jobs.length) throw Error(L('至少保留一个待打印零件。', 'Keep at least one part to print.'));
  if (!options.bed.every((x) => Number.isFinite(x) && x >= 1 && x <= 5000))
    throw Error(L('请检查打印空间。', 'Check the print volume.'));
  const better = (a, b) => {
    for (let i = 0; i < a.length; i++) if (a[i] !== b[i]) return a[i] < b[i];
    return false;
  };
  function divide(spaces, X, Y, A, B) {
    const free = [];
    for (const [x, y, w, h] of spaces) {
      if (X >= x + w - 1e-7 || Y >= y + h - 1e-7 || X + A <= x + 1e-7 || Y + B <= y + 1e-7) {
        free.push([x, y, w, h]);
        continue;
      }
      if (X > x + 1e-7) free.push([x, y, X - x, h]);
      if (X + A < x + w - 1e-7) free.push([X + A, y, x + w - X - A, h]);
      if (Y > y + 1e-7) free.push([x, y, w, Y - y]);
      if (Y + B < y + h - 1e-7) free.push([x, Y + B, w, y + h - Y - B]);
    }
    return free.filter(
      ([x, y, w, h], i) =>
        !free.some(
          ([a, b, u, v], j) =>
            i !== j &&
            (i > j || a !== x || b !== y || u !== w || v !== h) &&
            a <= x &&
            b <= y &&
            a + u >= x + w &&
            b + v >= y + h,
        ),
    );
  }
  let spaces = [[edge, edge, W - 2 * edge + sep, H - 2 * edge + sep]];
  for (const [x, y, x2, y2] of profile.exclude)
    spaces = divide(
      spaces,
      x + sep - clearance,
      y + sep - clearance,
      x2 - x + 2 * clearance - sep,
      y2 - y + 2 * clearance - sep,
    );
  const ink = (p) => (options.singleColor || options.colors?.[p.id] || p.color).toUpperCase();
  const together = options.assembled && jobs.length > 1;
  let packable = jobs;
  if (together) {
    if (new Set(jobs.map((p) => p.material)).size > 1)
      throw Error(L('保持装配要求同一材料。', 'Keeping the assembly together needs a single material.'));
    if (options.colorLimit && new Set(jobs.map(ink)).size > options.colorLimit)
      throw Error(L('保持装配时颜色数超过单盘上限。', 'The assembly has more colors than one plate allows.'));
    const lo = [0, 1, 2].map((i) => Math.min(...jobs.map((p) => p.bounds[0][i]))),
      hi = [0, 1, 2].map((i) => Math.max(...jobs.map((p) => p.bounds[1][i])));
    if (
      jobs.some(
        (p) =>
          Math.abs(p.bounds[0][2] - lo[2]) > 0.0001 ||
          p.printRot.some((a) => a !== 0) ||
          p.contactArea < 0.0001,
      )
    )
      throw Error(
        L(
          '装配打印会悬空、改变指定朝向或缺少平底。请按件排盘。',
          'Printed as assembled, something would float, lose its print orientation or lack a flat base. Arrange the parts one by one.',
        ),
      );
    packable = [
      {
        ...jobs[0],
        label: L('装配整体', 'Whole assembly'),
        stock: hi.map((x, i) => x - lo[i]),
        pose: [
          [1, 0, 0, -lo[0]],
          [0, 1, 0, -lo[1]],
          [0, 0, 1, -lo[2]],
          [0, 0, 0, 1],
        ],
      },
    ];
  }
  let best;
  for (let order = 0; order < 4; order++) {
    const score = ({ stock: [a, b] }) => [a * b, Math.max(a, b), Math.min(a, b), a + b][order];
    const plates = [],
      rows = new Map();
    for (const p of [...packable].sort((p, q) => score(q) - score(p))) {
      const [a, b, z] = p.stock,
        color = ink(p);
      if (z > Z + 1e-6)
        throw Error(`${p.label}${L(' 高度超过打印空间。', ' is taller than the print volume.')}`);
      let place;
      const existing = plates.length;
      for (let n = 0; n <= existing; n++) {
        if (!plates[n])
          plates.push({
            material: p.material,
            colors: new Set(),
            free: spaces,
            boxes: [],
            parts: [],
          });
        const q = plates[n];
        if (
          p.material !== q.material ||
          (options.colorLimit && !q.colors.has(color) && q.colors.size >= options.colorLimit)
        )
          continue;
        for (const [x, y, w, h] of q.free)
          for (const rot of [0, 1]) {
            const u = (rot ? b : a) + sep,
              v = (rot ? a : b) + sep;
            if (u > w + 1e-6 || v > h + 1e-6) continue;
            const values = [Math.min(w - u, h - v), Math.max(w - u, h - v), y, x, rot];
            if (!place || better(values, place.values)) place = { x, y, u, v, rot, values };
          }
        if (!place) continue;
        const { x, y, u, v, rot } = place;
        q.free = divide(q.free, x, y, u, v);

        const matrix = new Engine.Matrix4().makeRotationZ((rot * Math.PI) / 2);
        matrix.setPosition(x + rot * b, y, 0);
        matrix.multiply(new Engine.Matrix4().set(...p.pose.flat()));
        q.boxes.push({ box: [x, y, x + u - sep, y + v - sep], matrix });
        for (const part of together ? jobs : [p]) {
          const paint = ink(part);
          q.colors.add(paint);
          q.parts.push(part);
          rows.set(part.id, { matrix, color: paint, plate: n + 1 });
        }
        break;
      }
      if (!place)
        throw Error(
          `${p.label}${L(' 放不下。保持原尺寸，请增大打印空间或更换朝向。', ' does not fit. Keep the size and choose a larger bed or another orientation.')}`,
        );
    }
    const values = [plates.length, plates.reduce((s, p) => s + p.colors.size, 0)];
    if (!best || better(values, best.values)) best = { values, plates, rows, bed: [W, H, Z] };
  }
  for (const plate of best.plates) {
    const boxes = plate.boxes;
    const dx = (W - Math.min(...boxes.map((q) => q.box[0])) - Math.max(...boxes.map((q) => q.box[2]))) / 2;
    const dy = (H - Math.min(...boxes.map((q) => q.box[1])) - Math.max(...boxes.map((q) => q.box[3]))) / 2;
    for (const [u, v] of [
      [dx, dy],
      [dx, 0],
      [0, dy],
    ]) {
      if (
        boxes.every(({ box: [x, y, x2, y2] }) =>
          profile.exclude.every(
            ([a, b, c, d]) =>
              x2 + u <= a - clearance + 1e-7 ||
              y2 + v <= b - clearance + 1e-7 ||
              x + u >= c + clearance - 1e-7 ||
              y + v >= d + clearance - 1e-7,
          ),
        )
      ) {
        for (const { matrix } of boxes) {
          matrix.elements[12] += u;
          matrix.elements[13] += v;
        }
        break;
      }
    }
    delete plate.boxes;
  }
  best.machine = profile;
  best.options = structuredClone(options);
  return best;
}
function machineInfo(opts) {
  const key = opts.printer || 'custom';
  const m =
    key === 'custom'
      ? { name: L('自定义矩形平台', 'Custom rectangular bed'), bed: opts.bed, nozzles: [] }
      : machines[key];
  if (!m || m.bed.some((n, i) => opts.bed[i] !== n))
    throw Error(
      L(
        '打印机和平台尺寸不匹配。请重新选择。',
        'The printer and the bed size do not match. Choose the printer again.',
      ),
    );
  const extra = opts.keepouts || [],
    [w, h] = m.bed;
  if (
    extra.length > 24 ||
    extra.some(
      (a) =>
        a.length !== 4 ||
        a.some((n) => !Number.isFinite(n)) ||
        a[0] < 0 ||
        a[1] < 0 ||
        a[2] > w ||
        a[3] > h ||
        a[2] <= a[0] ||
        a[3] <= a[1],
    )
  )
    throw Error(
      L(
        '禁放区必须在平台内。请填写左下与右上坐标。',
        'Keep-out areas must lie on the bed. Enter the lower left and upper right corners.',
      ),
    );
  const reserve = opts.reserve ?? 0,
    nozzle = opts.nozzle ?? 0.4,
    margin = opts.margin ?? 9;
  if (!Number.isFinite(margin) || margin < 0 || margin > 100)
    throw Error(L('边缘预留需要在 0 到 100 mm 之间。', 'The edge margin must be between 0 and 100 mm.'));
  if (!Number.isFinite(reserve) || reserve < 0 || reserve > 60)
    throw Error(
      L('单侧预留量需要在 0 到 60 mm 之间。', 'The extra space per side must be between 0 and 60 mm.'),
    );
  if (
    !Number.isFinite(nozzle) ||
    nozzle < 0.05 ||
    nozzle > 5 ||
    (m.nozzles.length && !m.nozzles.includes(nozzle))
  )
    throw Error(L('请确认喷嘴直径。', 'Check the nozzle diameter.'));
  return {
    ...m,
    id: key,
    exclude: [...(m.exclude || []), ...extra],
    origin: m.origin || [0, 0],
    reserve,
    nozzle,
    margin,
  };
}
function plateSetup(p, opts) {
  const base = p.designSetup === undefined ? p.setup : p.designSetup;
  return Object.keys(opts.sliceOverrides || {}).length
    ? { ...(base || { walls: 3, infill: 20, layer: 0.2 }), ...opts.sliceOverrides }
    : base;
}

function plate3mf(model, parts, opts, enabled) {
  const { zipSync, strToU8 } = Engine;
  const files = {},
    bambu = [],
    prusa = [],
    ranges = [];
  const numStr = (n) => String(Number(n.toPrecision(10)));
  const metadata = (key, value, type = '') =>
    `<metadata${type ? ' type="' + type + '"' : ''} key="${key}" value="${value}"/>`;
  if (enabled)
    parts.forEach((p, i) => {
      const cfg = plateSetup(p, opts);
      if (!cfg) return;
      if (
        !/^[a-zA-Z][a-zA-Z0-9_-]{0,60}$/.test(p.id) ||
        !Number.isInteger(cfg.walls) ||
        !Number.isFinite(cfg.infill) ||
        !Number.isFinite(cfg.layer) ||
        !Number.isInteger(p.triangles) ||
        p.triangles < 1 ||
        cfg.walls < 1 ||
        cfg.walls > 100 ||
        cfg.infill < 0 ||
        cfg.infill > 100
      )
        throw Error(L('请核对零件和切片参数。', 'Check the part and its slicing settings.'));
      // Resource 1 is the base material table. Height ranges use object order starting at 1.
      const oid = i + 2,
        fill = numStr(cfg.infill) + '%';
      const vals = { wall_loops: cfg.walls, sparse_infill_density: fill };
      const pe = { perimeters: cfg.walls, fill_density: fill };
      if (cfg.infill === 100) {
        vals.sparse_infill_pattern = 'zig-zag';
        pe.fill_pattern = 'rectilinear';
      }
      bambu.push(
        `<object id="${oid}">${Object.entries({ name: p.id, ...vals })
          .map(([k, v]) => metadata(k, v))
          .join('')}<part id="${oid}" subtype="normal_part">${metadata('name', p.id)}</part></object>`,
      );
      prusa.push(
        `<object id="${oid}">${Object.entries({ name: p.id, ...pe })
          .map(([k, v]) => metadata(k, v, 'object'))
          .join(
            '',
          )}<volume firstid="0" lastid="${p.triangles - 1}">${metadata('name', p.id, 'volume')}</volume></object>`,
      );
      if (cfg.layer >= 0.01 && cfg.layer <= 0.8 * opts.nozzle) {
        const options = { extruder: 0, layer_height: numStr(cfg.layer), ...vals };
        ranges.push(
          `<object id="${i + 1}"><range min_z="0" max_z="${numStr(p.stock[2])}">${Object.entries(options)
            .map(([k, v]) => `<option opt_key="${k}">${v}</option>`)
            .join('')}</range></object>`,
        );
      }
    });
  const xmlFile = (name, tag, content) => {
    if (content.length)
      files['Metadata/' + name] = strToU8(
        `<?xml version="1.0" encoding="UTF-8"?><${tag}>${content.join('')}</${tag}>`,
      );
  };
  xmlFile('model_settings.config', 'config', bambu);
  xmlFile('Slic3r_PE_model.config', 'config', prusa);
  xmlFile('layer_config_ranges.xml', 'objects', ranges);
  const types = bambu.length
    ? '<Default Extension="config" ContentType="application/xml"/><Default Extension="xml" ContentType="application/xml"/>'
    : '';
  files['[Content_Types].xml'] = strToU8(
    `<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>${types}</Types>`,
  );
  files['_rels/.rels'] = strToU8(
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Target="/3D/3dmodel.model" Id="rId1" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>',
  );
  files['3D/3dmodel.model'] = model;
  return zipSync(files, { level: 5 });
}
function offline3mf(plan, index, nodes, enabled = !!plan.options.embedSettings) {
  const { strToU8, Vector3 } = Engine;
  const xml = (v) =>
    String(v).replace(
      /[&<>"']/g,
      (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&apos;' })[c],
    );
  const base = [],
    items = [],
    objects = [];
  plan.plates[index].parts.forEach((p, i) => {
    const { matrix, color } = plan.rows.get(p.id),
      obj = nodes.get(p.id).geo,
      v = obj.attributes.position,
      ix = obj.index.array;
    const id = i + 2;
    base.push(`<base name="${xml(p.material)} ${p.id}" displaycolor="${color}FF"/>`);
    items.push(`<item objectid="${id}"/>`);
    const lines = [`<object id="${id}" type="model" name="${p.id}" pid="1" pindex="${i}"><mesh><vertices>`],
      q = new Vector3();
    for (let j = 0; j < v.count; j++) {
      q.fromBufferAttribute(v, j).applyMatrix4(matrix);
      q.x += plan.machine.origin[0];
      q.y += plan.machine.origin[1];
      lines.push(
        `<vertex x="${q.x.toPrecision(10)}" y="${q.y.toPrecision(10)}" z="${Math.max(0, q.z).toPrecision(10)}"/>`,
      );
    }
    lines.push('</vertices><triangles>');
    for (let j = 0; j < ix.length; j += 3)
      lines.push(`<triangle v1="${ix[j]}" v2="${ix[j + 1]}" v3="${ix[j + 2]}"/>`);
    lines.push('</triangles></mesh></object>');
    objects.push(lines.join(''));
  });
  const model = `<model xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" unit="millimeter" xml:lang="en-US"><resources><basematerials id="1">${base.join('')}</basematerials>${objects.join('')}</resources><build>${items.join('')}</build></model>`;
  return plate3mf(strToU8(model), plan.plates[index].parts, plan.options, enabled);
}
