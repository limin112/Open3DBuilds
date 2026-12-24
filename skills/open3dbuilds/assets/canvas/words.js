'use strict';
// Everything that is read rather than computed: languages, operation names and icons.
let lang = (navigator.language || 'en').startsWith('zh') ? 'zh' : 'en';
const L = (zh, en) => (lang === 'zh' ? zh : en);
const esc = (v) =>
  String(v ?? '').replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
  );
const num = (x, digits = 2) => String(Number(Number(x).toFixed(digits)));
const dims = (v) => v.map((x) => num(x, 1)).join(' × ');
const volume = (mm3) => (mm3 >= 100 ? num(mm3 / 1000, mm3 < 10000 ? 2 : 1) + ' cm³' : num(mm3, 2) + ' mm³');

const PATHS = {
  box: 'M4 8 12 3.5 20 8 12 12.5Z M4 8V16.5L12 21 20 16.5V8 M12 12.5V21',
  round: 'M4.5 6.5a7.5 3 0 1 0 15 0a7.5 3 0 1 0-15 0 M4.5 6.5V17.5a7.5 3 0 0 0 15 0V6.5',
  ball: 'M20 12a8 8 0 1 1-16 0a8 8 0 1 1 16 0 M4 12a8 3 0 0 0 16 0',
  extrude: 'M5 17H19V21H5Z M12 13V3 M8.5 6.5 12 3 15.5 6.5',
  turn: 'M12 3V21 M7 7C3.5 8 3.5 11 7 12.2 M17 7C22 8.5 21 14 13.5 14.4 M16 11.8 13.3 14.4 16 17',
  sweep: 'M4 19C4 10 9 16 12 11S15 4 20 5 M17.5 2.5 20.3 5 17.8 8',
  text: 'M5 6V4H19V6 M12 4V20 M9 20H15',
  union: 'M4 4H14V10H20V20H10V14H4Z',
  cut: 'M4 4H14V10H10V14H4Z M17 10H20V13 M20 17V20H17 M13 20H10V17',
  hole: 'M4 7 12 3 20 7V17L12 21 4 17Z M15.5 12a3.5 3.5 0 1 1-7 0a3.5 3.5 0 1 1 7 0',
  fillet: 'M4 20V13A9 9 0 0 1 13 4H20 M4 8V4H8',
  chamfer: 'M4 20V12L12 4H20 M4 8V4H8',
  shell: 'M4 5H20V20H4Z M8 5V16H16V5',
  mirror: 'M12 3V21 M9 7 4 17H9Z M15 7 20 17H15Z',
  split: 'M3 12H21 M6 8V4H18V8 M6 16V20H18V16',
  edit: 'M4 20 5 15.5 16 4.5 19.5 8 8.5 19Z M13.5 7 17 10.5',
  import: 'M12 3V14 M7.5 9.5 12 14 16.5 9.5 M4 16V20H20V16',
  gone: 'M5 7H19 M9 7V4H15V7 M7 7 8 20H16L17 7',
  check: 'M5 12.5 10 17.5 19 7',
  cross: 'M6 6 18 18 M18 6 6 18',
  eye: 'M2.5 12Q12 1 21.5 12Q12 23 2.5 12Z M15 12a3 3 0 1 1-6 0a3 3 0 1 1 6 0',
  off: 'M4 4 20 20 M10 6.4Q17 5.5 21.5 12L19.4 14.6 M6 8.2 2.5 12Q8 19.4 15 17.4',
  play: 'M8 5 19 12 8 19Z',
  pause: 'M8 5V19 M16 5V19',
  end: 'M6 5 14 12 6 19Z M18 5V19',
  home: 'M4 9V4H9 M15 4H20V9 M4 15V20H9 M15 20H20V15',
  plate: 'M3 15 12 10.5 21 15 12 19.5Z M8 12.5V7L12 5 16 7V12.5',
  send: 'M4 12 20 4 14 20 11 13Z',
  down: 'M12 4V15 M7.5 10.5 12 15 16.5 10.5 M5 20H19',
  hammer: 'M13 7 4.5 15.5 7.5 18.5 16 10 M10.5 4.5C14 2.5 17 4 19 6L20.5 9.5 17 11Z',
  open: 'M10 5H5V19H19V14 M13 4H20V11 M20 4 11 13',
  replay: 'M4.5 11A8 8 0 1 1 6.5 17.5 M4 5V11H10',
  globe: 'M20.5 12a8.5 8.5 0 1 1-17 0a8.5 8.5 0 1 1 17 0 M3.5 12H20.5 M12 3.5Q19 12 12 20.5Q5 12 12 3.5',
  chat: 'M4 5H20V16H12L7 20V16H4Z',
  parts: 'M4 6H20 M4 12H20 M4 18H20',
};
const icon = (name, size = 16) =>
  `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${PATHS[name] || PATHS.edit}"/></svg>`;

// Operation: icon, Chinese, English, and how to read its numbers.
const wide = (i) => (i.r ? ` ⌀${num(i.r * 2)}` : '');
const deep = (i) => (i.h ? ` ${num(Math.abs(i.h))}` : '');
const OPS = {
  box: ['box', '方块', 'Box', (i) => (i.x ? ` ${dims([i.x, i.y, i.z])}` : '')],
  cylinder: ['round', '圆柱', 'Cylinder', (i) => wide(i) + (i.h ? ' ×' + deep(i) : '')],
  sphere: ['ball', '球', 'Sphere', wide],
  wedge: ['box', '楔形', 'Wedge'],
  extrude: ['extrude', '拉伸', 'Extrude', deep],
  twistExtrude: ['extrude', '扭转拉伸', 'Twist', (i) => deep(i) + (i.deg ? ` ${num(i.deg)}°` : '')],
  revolve: ['turn', '旋转成形', 'Revolve', (i) => (i.deg && i.deg !== 360 ? ` ${num(i.deg)}°` : '')],
  loft: ['sweep', '放样', 'Loft'],
  sweep: ['sweep', '扫掠', 'Sweep'],
  text: ['text', '文字', 'Text', (i) => (i.text ? ` “${i.text}”` : '')],
  union: ['union', '合并', 'Add'],
  cut: ['cut', '切除', 'Cut'],
  intersect: ['cut', '求交', 'Intersect'],
  cutBlind: ['cut', '切槽', 'Pocket', deep],
  cutThruAll: ['cut', '贯穿切除', 'Cut through'],
  hole: ['hole', '打孔', 'Hole', (i) => ` ⌀${num(i.d || 0)}`],
  cboreHole: ['hole', '沉头孔', 'Counterbore', (i) => ` ⌀${num(i.d || 0)} / ${num(i.head || 0)}`],
  cskHole: ['hole', '锥孔', 'Countersink', (i) => ` ⌀${num(i.d || 0)} / ${num(i.head || 0)}`],
  fillet: ['fillet', '圆角', 'Fillet', (i) => (i.r ? ` R${num(i.r)}` : '')],
  chamfer: ['chamfer', '倒角', 'Chamfer', (i) => (i.r ? ` ${num(i.r)}` : '')],
  shell: ['shell', '抽壳', 'Shell', (i) => (i.t ? ` ${num(Math.abs(i.t))}` : '')],
  split: ['split', '分割', 'Split'],
  mirror: ['mirror', '镜像', 'Mirror'],
  solid: ['box', '实体', 'Solid'],
  import: ['import', '导入模型', 'Imported model'],
  edit: ['edit', '修改', 'Edit'],
  gone: ['gone', '移除', 'Removed'],
};
function operation(op, info = {}) {
  const [, zh, en, detail] = OPS[op] || OPS.edit;
  return L(zh, en) + (detail ? detail(info) : '') + (info.n > 1 ? ` ×${info.n}` : '');
}
const glyph = (op) => (OPS[op] || OPS.edit)[0];
const TROUBLE = {
  radius: () => L('这里做不出圆角或倒角', 'The fillet or chamfer does not work here'),
  shell: () => L('壁厚放不进圆角', 'The wall does not fit the rounded edges'),
  profile: () => L('草图轮廓没有闭合', 'The sketch profile is not closed'),
  empty: () => L('这个零件还没有实体', 'This part has no solid yet'),
  open: () =>
    L(
      '零件表面没有闭合，多半是轮廓自己交叉了',
      'The surface is not closed. An outline probably crosses itself',
    ),
};
const ENGINE = {
  download: () => L('正在下载，只有第一次需要', 'Downloading. Needed only once'),
  check: () => L('第一次启动，系统正在检查新文件', 'First start. The system checks the new files'),
};
/** Commands of the agent that change nothing on the canvas. */
const TOOLS = {
  look: () => L('正在看图检查', 'Checking a picture of it'),
  try: () => L('正在试算，画布先不变', 'Trying something, the canvas stays as it is'),
  verify: () => L('正在核对导出的文件', 'Checking the exported files'),
  'check-printers': () => L('正在检查其他打印机', 'Checking other printers'),
  'slice-check': () => L('正在试切片', 'Slicing for a check'),
};
const STAGES = {
  design: () => L('运行设计', 'Running the design'),
  mesh: () => L('检查实体', 'Checking solids'),
  fit: () => L('检查配合与运动', 'Checking fit and motion'),
  plates: () => L('排列打印盘', 'Arranging print plates'),
  files: () => L('导出 STEP、STL、3MF', 'Exporting STEP, STL, 3MF'),
  stress: () => L('计算受力', 'Solving strength'),
};
