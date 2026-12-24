'use strict';
// Turns the event log of a project into the page: panels, timeline, notes and the order of animations.
const $ = (id) => document.getElementById(id);
const recorded = $('replay') ? JSON.parse($('replay').textContent) : null;
const state = {
  title: '',
  summary: '',
  rows: new Map(), // parts, planned or real
  params: {},
  checks: null,
  motion: [],
  plates: null,
  release: null,
  outdated: false, // the design changed after the last release
  run: null,
  failed: null,
  stage: '',
  engine: null, // the last event about the CAD engine while it is being installed
  steps: 0,
  notes: new Map(),
  feed: [],
  frames: [], // one entry per visible operation
  cursor: null, // index into frames while looking back, null when following
  view: 'assembly',
  doing: null, // what the agent named, or the note it read, until the next run
  tool: null, // its last command drew nothing: see TOOLS
  busy: null, // such a command is running right now
  listening: false,
  sign: 0, // when the agent did something the last time
  since: 0, // when it began with what it does now
  left: false, // it waited for notes and then stopped
  ahead: 0, // clock of the computer that runs the canvas, compared with this one
  page: '', // which edition of this page the server has
  connected: Boolean(recorded),
  speed: 1,
};
const queue = [];
let pumping = false,
  started = Boolean(recorded),
  backlog = [],
  instant = false, // events change the state but are not shown one by one
  playing = false,
  paused = false,
  path = 0,
  swing = 0,
  highlighted = null;

const world = (() => {
  try {
    return new World($('world'), fetchMesh);
  } catch (error) {
    $('empty').innerHTML =
      `<b>${L('这个浏览器无法显示 3D', 'This browser cannot show 3D')}</b><p>${L('请换用支持 WebGL 2 的浏览器，并打开硬件加速。', 'Use a browser with WebGL 2 and hardware acceleration.')}</p>`;
    throw error;
  }
})();

async function fetchMesh(name) {
  if (!recorded) {
    const reply = await fetch('mesh/' + name);
    if (!reply.ok) throw Error('Missing mesh ' + name);
    return reply.arrayBuffer();
  }
  const packed = Uint8Array.from(atob(recorded.meshes[name]), (c) => c.charCodeAt(0));
  const stream = new Blob([packed]).stream().pipeThrough(new DecompressionStream('gzip'));
  return new Response(stream).arrayBuffer();
}

async function post(address, data) {
  try {
    const reply = await fetch(address, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    });
    const answer = await reply.json();
    if (!reply.ok) throw Error(answer.error);
    return answer;
  } catch (error) {
    toast(L('没有发送成功：', 'Not sent: ') + error.message, true);
    return null;
  }
}

// Events in, one after another ----------------------------------------------------------------

function receive(event) {
  if (!started) return backlog.push(event);
  for (const key of ['mesh', 'removed', 'added'])
    if (event.type === 'op' && event[key] && !instant && queue.length < 60)
      world.load(event[key]).catch(() => {});
  queue.push(event);
  lag();
  pump();
}

async function pump() {
  if (pumping) return;
  pumping = true;
  while (queue.length) {
    const event = queue.shift();
    try {
      await apply(event);
    } catch (error) {
      console.error(event.type, error);
    }
    while (paused) await new Promise((next) => setTimeout(next, 80));
  }
  if (instant) await arrive();
  pumping = false;
  if (recorded) {
    paint();
    cursor();
  }
}

/** Show the state reached so far, without playing what led to it. */
async function arrive() {
  if (state.frames.length) await goto(state.frames.length - 1);
  instant = false;
  world.frame(false);
  everything();
}

/** Operations that arrived but are not shown yet. */
const behind = () => queue.filter((e) => e.type === 'op').length;

/** Time for one operation. A long queue plays faster. The button for the latest state skips the rest. */
function pace() {
  if (instant || queue.some((e) => e.type === 'look')) return 0;
  if (recorded) return 520 / state.speed;
  return Math.min(720, Math.max(90, 9000 / (behind() + 1)));
}
const breathe = (ms) =>
  recorded && !instant ? new Promise((next) => setTimeout(next, ms / state.speed)) : null;

const row = (id) => {
  if (!state.rows.has(id)) state.rows.set(id, { id, label: id, status: 'planned' });
  return state.rows.get(id);
};
const look = (id) => {
  const r = row(id);
  return { color: r.color || '#4e8c89', process: r.process || 'print' };
};

/** The agent did something. Without news about what comes next, the current work goes on. */
function sign(e, doing) {
  state.sign = e.t;
  state.left = false;
  state.tool = null;
  if (doing === undefined) return;
  state.doing = doing;
  state.since = e.t;
}

const handlers = {
  session(e) {
    sign(e, null);
    if (e.title) state.title = e.title;
    speak(e.lang);
  },
  design(e) {
    state.title = e.title && e.title !== 'Untitled' ? e.title : state.title;
    state.summary = e.summary || state.summary;
    speak(e.lang);
  },
  async plan(e) {
    sign(e, null);
    if (e.title) state.title = e.title;
    if (e.summary) state.summary = e.summary;
    for (const p of e.parts || []) Object.assign(row(p.id), { label: p.label });
    if (e.size) world.envelope(e.size);
    if (e.parts || e.summary) note('plan', { summary: e.summary, count: (e.parts || []).length });
    paint();
    await breathe(700);
  },
  doing(e) {
    sign(e, { text: e.text });
    paint('state');
  },
  async say(e) {
    sign(e);
    note('say', { text: e.text });
    await breathe(500);
  },
  /** The first use installs the CAD engine in the background. */
  engine(e) {
    state.engine = ENGINE[e.name] ? { name: e.name, t: state.engine?.t || e.t } : null;
    const known = state.feed.findLast((f) => f.type === 'engine');
    if (known && known.stage !== 'failed')
      feed(Object.assign(known, { ...e, type: 'engine', stage: e.name }));
    else note('engine', { ...e, type: 'engine', stage: e.name });
    paint('state');
  },
  'run.start'(e) {
    if (e.kind === 'step') state.steps++;
    if (e.by !== 'user') sign(e);
    state.run = e;
    state.stage = '';
    state.failed = null;
    note('run', { key: e.run, kind: e.kind, by: e.by, step: state.steps, active: true });
    paint();
  },
  stage(e) {
    state.stage = e.name;
    const entry = state.feed.findLast((f) => f.type === 'run' && f.active);
    if (entry) feed(Object.assign(entry, { stage: e.name }));
    paint();
  },
  'run.end'(e) {
    const entry = state.feed.findLast((f) => f.key === e.run);
    if (entry)
      feed(
        Object.assign(entry, {
          active: false,
          ok: e.ok,
          error: e.error,
          seconds: e.seconds,
          parts: e.parts,
          interrupted: e.interrupted,
        }),
      );
    // A step that failed is still the thing to work on.
    if (state.run?.by !== 'user') sign(e, e.ok ? null : state.doing);
    state.failed = e.ok ? null : { by: state.run?.by, kind: state.run?.kind };
    state.run = null;
    state.stage = '';
    if (state.frames.length && ![...state.rows.values()].some((r) => r.status === 'planned'))
      world.envelope(null);
    paint();
  },
  part(e) {
    const { type, t, status, mesh, ...rest } = e;
    const r = Object.assign(row(e.id), rest, { status: status === 'done' ? 'done' : 'building' });
    if (r.hidden) world.hide(e.id, true);
    if (world.parts.has(e.id)) world.part(e.id, look(e.id));
    paint('left');
  },
  async op(e) {
    state.engine = null;
    if (state.view === 'plates') await switchTo('assembly');
    if (state.release) state.outdated = true;
    state.plates = null;
    state.frames.push(e);
    chip(e, state.frames.length - 1);
    if (state.cursor !== null || instant) return;
    empty();
    caption(e);
    await world.evolve(e.part, e, look(e.part), pace());
    if (instant) return;
    measure();
  },
  'part.gone'(e) {
    state.frames.push({ op: 'gone', part: e.id, label: row(e.id).label, info: {} });
    chip(state.frames.at(-1), state.frames.length - 1);
    state.rows.delete(e.id);
    if (state.cursor === null) world.drop(e.id);
    if (state.release) state.outdated = true;
    state.plates = null;
    paint();
  },
  params(e) {
    state.params = e.items;
    paint('left');
  },
  checks(e) {
    state.checks = e;
    highlighted = null;
    if (state.cursor === null) world.alarm(e.overlaps, false);
    paint('left');
  },
  motion(e) {
    state.motion = e.paths;
    path = 0;
    world.move(0, e.paths[0]?.motions || {});
    trial();
  },
  plates(e) {
    state.plates = e;
    paint();
  },
  release(e) {
    state.release = e;
    state.outdated = false;
    // The design is complete. Whatever was planned and never came was solved in another way.
    for (const r of [...state.rows.values()]) if (r.status === 'planned') state.rows.delete(r.id);
    note('release', { ...e });
    paint();
  },
  note(e) {
    const known = state.feed.find((f) => f.key === e.id);
    state.notes.set(e.id, { ...e, status: 'new' });
    // A slider that moves again before the agent looked updates its message.
    if (known) feed(known);
    else note('note', { key: e.id, id: e.id });
    pins();
  },
  'note.read'(e) {
    mark(e.ids, { status: 'read' });
    const asked = e.ids.filter((id) => state.notes.has(id) && state.notes.get(id).kind !== 'param');
    sign(e, asked.length ? { notes: asked } : undefined);
    paint('state');
  },
  'note.done'(e) {
    mark(e.ids, { status: 'done', reply: e.text });
    const rest = state.doing?.notes?.filter((id) => !e.ids.includes(id));
    sign(e, rest ? (rest.length ? { notes: rest } : null) : undefined);
    paint('state');
  },
  async look(e) {
    if (recorded) return;
    sign(e);
    state.tool = 'look';
    paint('state');
    if (instant) await arrive();
    try {
      const picture = await world.picture(e.view, e.part, e.plates ? state.plates : null, e.all);
      await fetch('shot?id=' + e.id, { method: 'POST', body: picture });
    } catch (error) {
      console.error(error);
    }
  },
};
const apply = (e) => handlers[e.type]?.(e);

function mark(ids, change) {
  for (const id of ids) {
    const n = state.notes.get(id);
    if (!n) continue;
    Object.assign(n, change);
    const entry = state.feed.find((f) => f.key === id);
    if (entry) feed(entry);
  }
  pins();
}

// Looking back --------------------------------------------------------------------------------

/** Shapes as they were after frame k. */
function snapshot(k) {
  const shapes = new Map();
  for (const f of state.frames.slice(0, k + 1))
    f.op === 'gone' ? shapes.delete(f.part) : shapes.set(f.part, f.mesh);
  return shapes;
}
let visit = 0;
async function goto(k) {
  const mine = ++visit,
    last = state.frames.length - 1;
  if (last < 0) return;
  k = Math.max(0, Math.min(last, k));
  if (state.view === 'plates') await switchTo('assembly');
  state.cursor = k === last ? null : k;
  rest();
  const shapes = snapshot(k);
  await Promise.all([...shapes].map(([, mesh]) => world.load(mesh)));
  if (mine !== visit) return;
  world.settle();
  for (const id of [...world.parts.keys()]) if (!shapes.has(id)) world.drop(id);
  await Promise.all(
    [...shapes].map(([id, mesh]) =>
      world.parts.get(id)?.mesh === mesh ? null : world.set(id, mesh, look(id)),
    ),
  );
  world.alarm(state.cursor === null ? state.checks?.overlaps || [] : [], false);
  caption(state.frames[k], state.cursor === null);
  measure();
  cursor();
  paint('state');
}

async function play() {
  if (playing) return stop();
  if (state.frames.length < 2) return;
  playing = true;
  rest();
  let k = state.cursor ?? state.frames.length - 1;
  if (k >= state.frames.length - 1) {
    for (const id of [...world.parts.keys()]) world.drop(id);
    k = -1;
  }
  state.cursor = Math.max(k, 0);
  world.alarm([], false);
  cursor();
  paint('state');
  while (playing && ++k < state.frames.length) {
    const f = state.frames[k];
    state.cursor = k;
    cursor();
    caption(f);
    if (f.op === 'gone') world.drop(f.part);
    else await world.evolve(f.part, f, look(f.part), 420);
    measure();
  }
  if (playing) {
    playing = false;
    goto(state.frames.length - 1);
  }
}
function stop() {
  playing = false;
  cursor();
  trial();
}

// Panels --------------------------------------------------------------------------------------

/** A number with its unit. Degrees and percent follow the number directly. */
const amount = (value, unit, digits = 3) =>
  (num(value, digits) + (/^[°%]/.test(unit) ? '' : ' ') + unit).trim();

function paint(only) {
  document.documentElement.lang = lang === 'zh' ? 'zh-CN' : 'en';
  if (!only) header();
  if (!only || only === 'left') left();
  if (!only || only === 'state' || only === 'left') status();
  empty();
}

function header() {
  $('brand').textContent = 'Open3DBuilds';
  $('title').innerHTML = `<h1>${esc(state.title || L('新设计', 'New design'))}</h1>`;
  document.title = `${state.title || L('新设计', 'New design')} · Open3DBuilds`;
  const buttons = [];
  if (state.plates)
    buttons.push(
      `<span class="switch" role="group">${['assembly', 'plates']
        .map(
          (v) =>
            `<button data-act="view:${v}" aria-pressed="${state.view === v}">${v === 'assembly' ? L('装配', 'Assembly') : L('打印盘', 'Plates')}</button>`,
        )
        .join('')}</span>`,
    );
  if (recorded) {
    buttons.push(button('speed', '', state.speed + '×', L('播放速度', 'Playback speed')));
    buttons.push(button('again', 'replay', L('重新播放', 'Play again')));
  } else {
    if (state.release)
      buttons.push(
        button(
          'studio',
          'open',
          L('工作台', 'Studio'),
          L(
            '打开最近发布的版本：测量、剖切、试运动、改排盘',
            'Open the last version: measure, section, move, arrange plates',
          ),
        ),
      );
    if (state.frames.length)
      buttons.push(
        button(
          'build',
          'hammer',
          L('发布版本', 'Publish'),
          L('运行全部检查并导出打印文件', 'Run every check and export the print files'),
          state.outdated || !state.release ? 'solid' : '',
        ),
      );
  }
  buttons.push(
    button('lang', '', lang === 'zh' ? 'EN' : '中', L('切换到英文', 'Switch to Chinese'), 'quiet'),
  );
  $('actions').innerHTML = buttons.join('');
}
const button = (act, glyph, text, tip = text, cls = '') =>
  `<button data-act="${act}" class="${cls}" title="${esc(tip)}" aria-label="${esc(tip)}">${glyph ? icon(glyph) : ''}<span>${esc(text)}</span></button>`;

// What happens right now ----------------------------------------------------------------------

const time = () => Date.now() / 1000 + state.ahead;
const QUIET = 300; // seconds without a sign of the agent until the page stops calling it busy

/** Its look, the words, a detail, the time it began, and whether the agent is at work between two runs. */
function activity() {
  const { run, doing, release } = state,
    published = release && !state.outdated && L(`${release.version} 已发布`, `${release.version} published`);
  if (!state.connected)
    return {
      kind: 'bad',
      text: L('画布已断开', 'Canvas disconnected'),
      detail: L('让智能体重新打开', 'Ask the agent to open it again'),
    };
  if (state.cursor !== null) return { kind: 'past', text: L('正在回看', 'Looking back') };
  if (state.engine)
    return {
      kind: 'busy',
      text: L('正在安装 CAD 引擎', 'Installing the CAD engine'),
      detail: ENGINE[state.engine.name](),
      since: state.engine.t,
    };
  if (run) {
    const text = {
      step:
        run.by === 'user'
          ? L('按你的参数重算', 'Rebuilding with your parameters')
          : doing?.text || L(`第 ${state.steps} 步`, `Step ${state.steps}`),
      restore: L('恢复旧版本', 'Restoring an earlier version'),
    }[run.kind];
    return {
      kind: 'busy',
      text: text || L('发布版本', 'Publishing a version'),
      detail: STAGES[state.stage]?.() || L('正在构建', 'Building'),
      since: run.t,
    };
  }
  if (recorded) return { kind: 'ok', text: L('回放', 'Replay') };
  if (state.listening)
    return {
      kind: 'ear',
      text: L('智能体正在等你的意见', 'The agent is waiting for your notes'),
      detail: L('点零件，或在对话里写', 'Click a part, or write in the chat here'),
      agent: true,
    };
  const quiet = time() - state.sign,
    here = state.sign && !state.left && (state.busy || quiet < QUIET),
    detail =
      TOOLS[state.busy || state.tool]?.() ||
      (state.failed?.by === 'agent' && L('上一步没有成功，正在修正', 'The last step failed, fixing it'));
  const mine = state.failed?.by === 'user'; // the person at the canvas tried something
  if (here && (doing || detail || (!published && !mine))) {
    const asked = doing?.notes && state.notes.get(doing.notes[0]);
    const named = !asked
      ? doing?.text
      : asked.kind === 'build'
        ? L('正在修，好让它能发布', 'Repairing it, so that it can be published')
        : L('正在处理你的留言：', 'Working on your note: ') + asked.text;
    const next = state.frames.length
      ? L('正在准备下一步', 'Preparing the next step')
      : state.rows.size
        ? L('正在设计第一个零件', 'Designing the first part')
        : L('正在准备计划', 'Making a plan');
    return {
      kind: 'busy',
      text: named || detail || next,
      detail: named && detail,
      since: state.since,
      agent: true,
    };
  }
  if (mine)
    return {
      kind: 'bad',
      text:
        state.failed.kind === 'build'
          ? L('发布没有成功', 'Publishing failed')
          : L('上一步没有成功', 'The last step failed'),
    };
  const call = L('留言会保存，回到智能体那边说一声', 'Notes are kept. Tell the agent where you talk to it');
  if (published) return { kind: 'ok', text: published, detail: !here && call, agent: !here };
  if (!state.sign) return { kind: 'idle', text: L('等待下一步', 'Waiting for the next step') };
  const minutes = Math.floor(quiet / 60);
  if (state.left || minutes >= 60)
    return { kind: 'idle', text: L('智能体已离开', 'The agent has left'), detail: call, agent: true };
  return {
    kind: 'idle',
    text: L(`${minutes} 分钟没有新动静`, `No sign of the agent for ${minutes} min`),
    detail: L('可能还在想，也可能停了', 'It may be thinking, or it has stopped'),
    agent: true,
  };
}

let told = '';
function status() {
  const { kind, text, detail, since, agent } = activity();
  const html = `<i></i><b>${esc(text)}</b>${detail ? `<span>${esc(detail)}</span>` : ''}`;
  if (told !== kind + agent + html) {
    told = kind + agent + html;
    atEnd(() => {
      for (const id of ['state', 'now']) {
        $(id).className = kind;
        $(id).firstElementChild.innerHTML = html;
      }
      // During a run, its entry in the conversation shows the same.
      $('now').hidden = !agent;
    });
  }
  const gone = Math.max(0, Math.floor(time() - since));
  const clock = since && !recorded ? `${Math.floor(gone / 60)}:${String(gone % 60).padStart(2, '0')}` : '';
  for (const id of ['state', 'now']) $(id).lastElementChild.textContent = clock;
}
if (!recorded) setInterval(status, 1000);

function empty() {
  const waiting = [...state.rows.values()].filter((r) => r.status === 'planned').length;
  const shown = state.frames.length > 0;
  $('empty').hidden = shown;
  if (shown) return;
  $('empty').innerHTML = waiting
    ? `<b>${L(`计划 ${waiting} 个零件`, `${waiting} part${waiting > 1 ? 's' : ''} planned`)}</b><p>${L('第一个零件做好后会从底部长出来', 'The first one will grow from the ground up')}</p>`
    : `<b>${L('画布已就绪', 'The canvas is ready')}</b><p>${L('智能体每做完一步，结果就会出现在这里', 'Every step the agent takes will appear here')}</p>`;
}

function left() {
  const rows = [...state.rows.values()],
    real = rows.filter((r) => r.status !== 'planned');
  const clash = new Set((state.checks?.overlaps || []).flatMap((o) => [o.a, o.b]));
  const list = rows
    .map((r) => {
      const planned = r.status === 'planned',
        bad = clash.has(r.id);
      const detail = planned
        ? L('计划中', 'Planned')
        : r.status === 'building'
          ? L('构建中', 'Building')
          : r.size
            ? dims(r.size) + ' mm'
            : '';
      return `<li class="${r.status}${bad ? ' bad' : ''}${world.selected === r.id ? ' on' : ''}"><button data-act="part:${esc(r.id)}" ${planned ? 'disabled' : ''}><i style="--c:${esc(r.color || 'transparent')}"></i><span>${esc(r.label)}<small>${esc(detail)}</small></span></button>${planned ? '' : `<button class="eye" data-act="hide:${esc(r.id)}" aria-label="${r.hidden ? L('显示', 'Show') : L('隐藏', 'Hide')} ${esc(r.label)}">${icon(r.hidden ? 'off' : 'eye', 15)}</button>`}</li>`;
    })
    .join('');
  const count = rows.length
    ? `<small>${real.length}${rows.length > real.length ? ' / ' + rows.length : ''}</small>`
    : '';
  $('left').firstElementChild.innerHTML =
    `<h2>${L('零件', 'Parts')}${count}</h2>` +
    (list ? `<ul class="parts">${list}</ul>` : `<p class="hint">${L('还没有零件', 'No parts yet')}</p>`) +
    checks() +
    params();
}

function checks() {
  const c = state.checks;
  if (!c) return '';
  // Short numbers, except where a small difference explains why a check fails.
  const figure = (x, exact) => Number(Math.abs(x) < 1 || exact ? x.toPrecision(exact ? 6 : 3) : x.toFixed(2));
  const items = c.items.map((q) => {
    const bound = [q.min != null ? `≥ ${num(q.min, 3)}` : '', q.max != null ? `≤ ${num(q.max, 3)}` : '']
      .filter(Boolean)
      .join(', ');
    return `<li class="${q.ok ? 'ok' : 'bad'}" title="${esc(q.note)}">${icon(q.ok ? 'check' : 'cross', 14)}<span>${esc(q.label)}<small>${esc(amount(figure(q.value, !q.ok), q.unit, 6))} · ${bound}</small></span></li>`;
  });
  const name = (id) => esc(state.rows.get(id)?.label || id);
  if (c.overlaps.length)
    items.unshift(
      ...c.overlaps.map(
        (o, i) =>
          `<li class="bad"><button data-act="hit:${i}" aria-pressed="${highlighted === i}">${icon('cross', 14)}<span>${name(o.a)} × ${name(o.b)}<small>${L('重叠', 'Overlap')} ${num(o.mm3, 3)} mm³${o.at ? ` · ${L('行程', 'at')} ${num(o.at * 100, 0)}%` : ''}</small></span></button></li>`,
      ),
    );
  else if (c.pairs)
    items.unshift(
      `<li class="ok">${icon('check', 14)}<span>${L('零件互不重叠', 'No overlapping parts')}<small>${L(`${c.pairs} 对`, `${c.pairs} pair${c.pairs > 1 ? 's' : ''}`)}</small></span></li>`,
    );
  if (!items.length) return '';
  const good = c.items.filter((q) => q.ok).length + (c.pairs && !c.overlaps.length ? 1 : 0);
  return `<h2>${L('检查', 'Checks')}<small>${good} / ${items.length}</small></h2><ul class="checks">${items.join('')}</ul>`;
}

function params() {
  const items = Object.entries(state.params);
  if (!items.length) return '';
  const active = document.activeElement;
  const editing = active?.dataset?.param;
  const html = items
    .map(([key, p]) => {
      const changed = p.value !== p.default;
      return `<label class="param${changed ? ' changed' : ''}"><span>${esc(p.label)}</span><output>${esc(amount(p.value, p.unit))}</output><input type="range" data-param="${esc(key)}" min="${p.min}" max="${p.max}" step="${p.step}" value="${p.value}" ${recorded ? 'disabled' : ''}></label>`;
    })
    .join('');
  if (editing) setTimeout(() => document.querySelector(`[data-param="${CSS.escape(editing)}"]`)?.focus());
  return `<h2>${L('参数', 'Parameters')}</h2><div class="params">${html}</div>`;
}

// Feed ----------------------------------------------------------------------------------------

function note(type, data) {
  const entry = { ...data, type, key: data.key || type + state.feed.length };
  state.feed.push(entry);
  feed(entry);
}

function feed(entry) {
  const box = $('feed');
  atEnd(() => {
    let node = box.querySelector(`[data-key="${CSS.escape(entry.key)}"]`);
    if (!node) {
      node = document.createElement('div');
      node.dataset.key = entry.key;
      box.append(node);
    }
    node.className = 'item ' + entry.type;
    node.innerHTML = story(entry);
  });
}

/** Whoever reads the end of the conversation stays there when something changes its height. */
function atEnd(change) {
  const box = $('feed'),
    low = box.scrollHeight - box.scrollTop - box.clientHeight < 60;
  change();
  if (low) box.scrollTop = box.scrollHeight;
}

function story(f) {
  const names = (ids) => ids.map((id) => esc(state.rows.get(id)?.label || id)).join(L('、', ', '));
  switch (f.type) {
    case 'plan':
      return `${icon('parts')}<p>${f.count ? L(`计划做 ${f.count} 个零件`, `Planned ${f.count} part${f.count > 1 ? 's' : ''}`) : L('计划', 'Plan')}${f.summary ? `<small>${esc(f.summary)}</small>` : ''}</p>`;
    case 'say':
      return `<p>${esc(f.text)}</p>`;
    case 'engine':
      if (f.stage === 'failed')
        return `<span class="bad">${icon('cross')}</span><p class="bad">${L('CAD 引擎没有装好', 'The CAD engine was not installed')}<small>${esc(f.message)}</small></p>`;
      if (f.stage === 'ready')
        return `<span class="good">${icon('check')}</span><p>${L('CAD 引擎已装好', 'The CAD engine is installed')}<small>${L('以后不用再装', 'This was needed only once')} · ${num(f.seconds || 0, 0)} s</small></p>`;
      return `<i class="spin"></i><p>${L('正在安装 CAD 引擎', 'Installing the CAD engine')}<small>${esc(ENGINE[f.stage]?.() || '')}</small></p>`;
    case 'run': {
      const title =
        f.kind === 'build'
          ? L('发布版本', 'Publish')
          : f.kind === 'restore'
            ? L('恢复旧版本', 'Restore an earlier version')
            : f.by === 'user'
              ? L('按你的参数重算', 'Rebuilt with your parameters')
              : L(`第 ${f.step} 步`, `Step ${f.step}`);
      if (f.active)
        return `<i class="spin"></i><p>${title}<small>${esc(STAGES[f.stage]?.() || L('正在运行', 'Running'))}</small></p>`;
      if (f.interrupted) return `${icon('cross')}<p>${title}<small>${L('已中断', 'Interrupted')}</small></p>`;
      if (!f.ok) {
        const e = f.error || {};
        return `<span class="bad">${icon('cross')}</span><p class="bad">${title}${L('没有成功', ' failed')}<small>${e.line ? L(`第 ${e.line} 行：`, `Line ${e.line}: `) : ''}${esc(TROUBLE[e.code]?.() || e.message || '')}</small></p>`;
      }
      const p = f.parts || {},
        bits = [];
      if (p.new) bits.push(L('新增 ', 'New: ') + names(p.new));
      if (p.changed) bits.push(L('修改 ', 'Changed: ') + names(p.changed));
      if (p.removed) bits.push(L('移除 ', 'Removed: ') + names(p.removed));
      if (!bits.length)
        bits.push(
          f.kind !== 'step'
            ? L('检查通过，文件已导出', 'Checks passed, files exported')
            : L('形状没有变化', 'No change in shape'),
        );
      return `<span class="good">${icon('check')}</span><p>${title}<small>${bits.join(L('；', '. '))} · ${num(f.seconds || 0, 1)} s</small></p>`;
    }
    case 'note': {
      const n = state.notes.get(f.id);
      const head =
        n.kind === 'param'
          ? `${esc(n.label)} ${num(n.was, 3)} → ${num(n.value, 3)}`
          : n.kind === 'build'
            ? L('发布没有成功，请智能体来修', 'Publishing failed. The agent should repair it')
            : esc(n.text).replace(/\n/g, '<br>');
      const stage = {
        new: recorded
          ? ''
          : state.listening
            ? L('已送达', 'Delivered')
            : L('已保存，智能体在下一步读取', 'Saved. The agent reads it at its next step'),
        read: L('智能体已读', 'Read by the agent'),
        done: L('已处理', 'Done'),
      }[n.status];
      return `<div class="bubble ${n.status}"><p>${n.part ? `<button data-act="note:${n.id}">${n.id.slice(1)}</button>` : ''}${head}</p><small>${n.part ? esc(n.label) + ' · ' : ''}${stage}</small></div>${n.reply ? `<div class="answer"><p>${esc(n.reply)}</p></div>` : ''}`;
    }
    case 'release': {
      const file = (name, text) =>
        recorded ? '' : `<a href="file/${encodeURI(name)}" download>${icon('down', 14)}${esc(text)}</a>`;
      return `<div class="card"><b>${esc(f.version)} ${L('已发布', 'published')}</b><small>${L(`${f.parts} 个零件`, `${f.parts} part${f.parts > 1 ? 's' : ''}`)}${f.plates ? L(` · ${f.plates} 盘 · `, ` · ${f.plates} plate${f.plates > 1 ? 's' : ''} · `) + esc(printer(f.machine)) : ''}</small>${f.warnings?.length ? `<details><summary>${L(`${f.warnings.length} 条打印提示`, `${f.warnings.length} printing hint${f.warnings.length > 1 ? 's' : ''}`)}</summary>${f.warnings.map((w) => `<small>${esc(w)}</small>`).join('')}</details>` : ''}<div>${file('kit.zip', L('制作包', 'Everything'))}${(
        f.files || []
      )
        .filter((n) => n.endsWith('.3mf'))
        .map((n) => file(n, n))
        .join('')}</div></div>`;
    }
  }
  return '';
}

const printer = (m) =>
  m.id === 'common'
    ? L('全部内置机型的共用范围', 'Any listed printer')
    : m.id === 'custom'
      ? L('自定义平台', 'Custom bed')
      : m.name;

function compose() {
  const draft = $('compose').querySelector('textarea')?.value || '';
  $('compose').hidden = Boolean(recorded);
  $('compose').innerHTML =
    `<textarea rows="2" maxlength="4000" placeholder="${L('给智能体留言。点模型上的零件可以指着说。', 'Write to the agent. Click a part to point at something.')}" aria-label="${L('留言', 'Message')}"></textarea><button class="solid" aria-label="${L('发送', 'Send')}">${icon('send')}</button>`;
  $('compose').querySelector('textarea').value = draft;
}

// Timeline ------------------------------------------------------------------------------------

function timeline() {
  $('timeline').innerHTML =
    `<button data-act="play" aria-label="${L('播放构建过程', 'Play the build')}" title="${L('播放构建过程', 'Play the build')}">${icon('play')}</button><div class="chips" role="group" aria-label="${L('操作历史', 'Operation history')}"></div><button data-act="live" class="live" title="${L('跳到最新的状态', 'Go to the latest state')}"><i></i>${recorded ? L('最后', 'End') : L('最新', 'Latest')}<span></span></button>`;
  state.frames.forEach(chip);
  cursor();
}
function chip(f, k) {
  const box = $('timeline').querySelector('.chips'),
    r = state.rows.get(f.part);
  const before = state.frames[k - 1];
  const node = document.createElement('button');
  node.dataset.act = 'frame:' + k;
  node.style.setProperty('--c', r?.color || '#9aa');
  node.title = `${r?.label || f.label || f.part} · ${operation(f.op, f.info)}`;
  node.setAttribute('aria-label', node.title);
  node.innerHTML = icon(glyph(f.op), 14);
  if (before && before.part !== f.part) node.className = 'first';
  box.append(node);
  $('timeline').classList.add('ready');
  if (!instant) cursor();
}
let marked = null;
function cursor() {
  const chips = $('timeline').querySelector('.chips');
  if (!chips) return;
  const now = state.cursor ?? state.frames.length - 1;
  marked?.classList.remove('now');
  marked = chips.children[now];
  marked?.classList.add('now');
  chips.style.setProperty('--now', now);
  chips.classList.toggle('past', state.cursor !== null);
  if (state.cursor !== null || chips.dataset.past)
    [...chips.children].forEach((n, i) => n.classList.toggle('later', state.cursor !== null && i > now));
  chips.dataset.past = state.cursor !== null ? '1' : '';
  if (marked)
    chips.scrollTo({
      left: marked.offsetLeft - chips.clientWidth * 0.7,
      behavior: playing || pumping ? 'auto' : 'smooth',
    });
  lag();
  $('timeline').querySelector('[data-act=play]').innerHTML = icon(
    playing || (recorded && pumping && !paused) ? 'pause' : 'play',
  );
}

/** How far the page is behind, on the button that leads to the latest state. */
function lag() {
  const node = $('timeline').querySelector('.live'),
    waiting = behind();
  if (!node) return;
  node.classList.toggle('on', state.cursor === null && !waiting);
  node.lastChild.textContent = waiting ? '+' + waiting : '';
}

let fading;
function caption(f, quiet = false) {
  const box = $('caption');
  clearTimeout(fading);
  if (quiet) return box.classList.remove('on');
  box.innerHTML = `<i style="--c:${esc(state.rows.get(f.part)?.color || '#9aa')}"></i>${icon(glyph(f.op))}<b>${esc(state.rows.get(f.part)?.label || f.label || f.part)}</b><span>${esc(operation(f.op, f.info))}</span>`;
  box.classList.add('on');
  if (state.cursor === null || playing) fading = setTimeout(() => box.classList.remove('on'), 2200);
}

function measure() {
  const box = world.reach();
  if (world.plates) {
    $('measure').textContent = `${printer(state.plates.machine)} · ${dims(state.plates.machine.bed)} mm`;
    return;
  }
  const size = box.isEmpty() ? null : box.getSize(new Engine.Vector3()).toArray();
  const grid = L(`网格 ${world.unit} mm`, `${world.unit} mm grid`);
  $('measure').textContent = size ? `${dims(size)} mm · ${grid}` : grid;
}

// Notes on the model --------------------------------------------------------------------------

function pins() {
  const box = $('pins');
  const wanted = [...state.notes.values()].filter((n) => n.point);
  while (box.children.length > wanted.length) box.lastChild.remove();
  wanted.forEach((n, i) => {
    const node = box.children[i] || box.appendChild(document.createElement('button'));
    node.dataset.act = 'note:' + n.id;
    node.className = n.status;
    node.textContent = n.id.slice(1);
    node.title = n.text;
    node.setAttribute('aria-label', L('批注 ', 'Note ') + n.id.slice(1));
  });
  float();
}
/** Keep everything that is attached to the model in place while the camera moves. */
function float() {
  const nodes = $('pins').children;
  [...state.notes.values()]
    .filter((n) => n.point)
    .forEach((n, i) => {
      const at = world.project(n.part, n.point);
      if (!nodes[i]) return;
      stick(nodes[i], at);
    });
  stick($('spot'), draft?.point && world.project(draft.id, draft.point));
}
function stick(node, at) {
  node.hidden = !at;
  if (at) node.style.transform = `translate(${at[0]}px, ${at[1]}px)`;
}
world.onframe = float;
world.onlook = () => $('views').classList.add('free');

let draft = null;
function popover(hit, x, y) {
  draft = hit;
  world.select(hit.id);
  left();
  const r = row(hit.id),
    box = $('popover');
  const facts = [
    r.size && dims(r.size) + ' mm',
    r.volume && volume(r.volume),
    r.process === 'print'
      ? r.material
      : { cut: L('切割', 'Cut'), buy: L('采购', 'Bought'), reference: L('参照', 'Reference') }[r.process],
  ].filter(Boolean);
  box.innerHTML = `<header><i style="--c:${esc(r.color)}"></i><b>${esc(r.label)}</b><button type="button" data-act="hide:${esc(hit.id)}" aria-label="${L('隐藏', 'Hide')}">${icon('off', 15)}</button><button type="button" data-act="dismiss" aria-label="${L('关闭', 'Close')}">${icon('cross', 15)}</button></header><small>${esc(facts.join(' · '))}</small>${recorded ? '' : `<textarea rows="3" maxlength="4000" placeholder="${L('这里要怎么改？', 'What should change here?')}" aria-label="${L('批注', 'Note')}"></textarea><footer><span>${L('回车发送', 'Enter to send')}</span><button class="solid">${icon('send')}${L('发送', 'Send')}</button></footer>`}`;
  place(box, x, y);
  float();
  box.querySelector('textarea')?.focus({ preventScroll: true });
}
/** Beside the point, so that the point stays visible. Below or above it on a narrow screen. */
function place(box, x, y) {
  box.hidden = false;
  const w = box.offsetWidth,
    h = box.offsetHeight;
  const inside = (at, size, room) => at >= 10 && at + size <= room - 10;
  let left = [x + 20, x - 20 - w].find((at) => inside(at, w, world.width)),
    top = y - 24;
  if (left === undefined) {
    left = x - w / 2;
    top = inside(y + 24, h, world.height) ? y + 24 : y - 24 - h;
  }
  box.style.left = Math.max(10, Math.min(left, world.width - w - 10)) + 'px';
  box.style.top = Math.max(10, Math.min(top, world.height - h - 10)) + 'px';
}
function dismiss() {
  draft = null;
  $('popover').hidden = true;
  float();
  world.select(null);
  if (highlighted !== null) {
    highlighted = null;
    world.alarm(state.checks?.overlaps || [], false);
  }
  left();
}
function reveal(id) {
  const n = state.notes.get(id);
  if (!n?.point) return;
  const at = world.project(n.part, n.point);
  if (!at) return;
  const box = $('popover');
  draft = null;
  float();
  world.select(n.part);
  box.innerHTML = `<header><em class="${n.status}">${n.id.slice(1)}</em><b>${esc(n.label)}</b><button type="button" data-act="dismiss" aria-label="${L('关闭', 'Close')}">${icon('cross', 15)}</button></header><p>${esc(n.text)}</p>${n.reply ? `<p class="answer">${esc(n.reply)}</p>` : ''}`;
  place(box, ...at);
}
async function send(text, hit) {
  text = text.trim();
  if (!text) return false;
  const data = { text };
  if (hit)
    Object.assign(data, { part: hit.id, label: row(hit.id).label, point: hit.point, normal: hit.normal });
  const answer = await post('note', data);
  if (answer)
    toast(
      state.listening
        ? L('已发给智能体', 'Sent to the agent')
        : L(
            '已保存。智能体没在等待时，请回到对话里说一声“看批注”。',
            'Saved. If the agent is idle, tell it in the chat to read your notes.',
          ),
    );
  return Boolean(answer);
}

let hush;
function toast(text, bad = false) {
  clearTimeout(hush);
  $('toast').textContent = text;
  $('toast').className = 'on' + (bad ? ' bad' : '');
  hush = setTimeout(() => ($('toast').className = ''), 4200);
}

// Motion and plates ---------------------------------------------------------------------------

function trial() {
  const box = $('trial');
  box.hidden = !state.motion.length || state.view === 'plates' || state.cursor !== null || playing;
  if (box.hidden) return;
  const { driver } = state.motion[path];
  const pick =
    state.motion.length > 1
      ? `<select aria-label="${L('运动', 'Motion')}">${state.motion.map((m, i) => `<option value="${i}" ${i === path ? 'selected' : ''}>${esc(m.driver.label)}</option>`).join('')}</select>`
      : `<b>${esc(driver.label)}</b>`;
  box.innerHTML = `<button data-act="swing" aria-label="${L('播放运动', 'Play the motion')}">${icon(swing ? 'pause' : 'play')}</button>${pick}<input type="range" min="0" max="1" step="0.001" value="${world.travel}" aria-label="${L('行程', 'Travel')}"><output>${esc(amount(world.travel * driver.span, driver.unit, 1))}</output>`;
}
/** Back to the assembled position. The history has no motion. */
function rest() {
  if (swing) swinging();
  if (world.travel) world.move(0);
  trial();
}
function travel(t) {
  world.move(t);
  const { driver } = state.motion[path];
  const box = $('trial');
  if (box.hidden) return;
  box.querySelector('input').value = t;
  box.querySelector('output').textContent = amount(t * driver.span, driver.unit, 1);
}
function swinging() {
  if (swing) {
    cancelAnimationFrame(swing);
    swing = 0;
    return trial();
  }
  const { driver } = state.motion[path];
  let last = performance.now(),
    t = world.travel >= 1 ? 0 : world.travel,
    way = 1;
  const tick = (now) => {
    t += (way * (now - last)) / 1000 / driver.seconds;
    last = now;
    if (driver.loop) t %= 1;
    else if (t >= 1 || t <= 0) {
      t = Math.max(0, Math.min(1, t));
      way = -way;
    }
    travel(t);
    swing = requestAnimationFrame(tick);
  };
  swing = requestAnimationFrame(tick);
  trial();
}

async function switchTo(view) {
  if (state.view === view || (view === 'plates' && !state.plates)) return;
  if (swing) swinging();
  if (state.cursor !== null) await goto(state.frames.length - 1);
  state.view = view;
  $('popover').hidden = true;
  if (state.motion.length) world.move(0);
  world.alarm(view === 'plates' ? [] : state.checks?.overlaps || [], false);
  header();
  trial();
  await world.lay(view === 'plates' ? state.plates : null);
  measure();
}

function views() {
  const names = {
    iso: L('斜', 'Iso'),
    front: L('前', 'Front'),
    right: L('右', 'Right'),
    top: L('顶', 'Top'),
  };
  $('views').innerHTML =
    `<button data-act="look:home" class="home" title="${L('适应窗口并继续跟随', 'Fit and keep following')}" aria-label="${L('适应窗口并继续跟随', 'Fit and keep following')}">${icon('home')}</button>` +
    Object.entries(names)
      .map(([key, text]) => `<button data-act="look:${key}">${text}</button>`)
      .join('');
  $('tabs').innerHTML = [
    ['stage', 'box', L('画布', 'Canvas')],
    ['left', 'parts', L('零件', 'Parts')],
    ['right', 'chat', L('动态', 'Activity')],
  ]
    .map(
      ([key, glyph, text]) =>
        `<button data-act="tab:${key}" aria-pressed="${(document.body.dataset.tab || 'stage') === key}">${icon(glyph)}${text}</button>`,
    )
    .join('');
  $('world').setAttribute('aria-label', L('三维画布', '3D canvas'));
}

function everything() {
  paint();
  timeline();
  views();
  compose();
  trial();
  $('feed').innerHTML = '';
  state.feed.forEach(feed);
  $('feed').scrollTop = $('feed').scrollHeight;
  measure();
}

/** The page follows the language of the design until the person chooses one. */
function speak(wanted) {
  if (!wanted || wanted === lang || sessionStorage.getItem('lang')) return paint();
  lang = wanted;
  everything();
}

// Input ---------------------------------------------------------------------------------------

const actions = {
  part(id) {
    if (world.selected === id) return dismiss();
    $('popover').hidden = true;
    world.select(id);
    left();
  },
  hide(id) {
    const r = row(id);
    r.hidden = !r.hidden;
    world.hide(id, r.hidden);
    if (draft?.id === id) dismiss();
    left();
  },
  hit(i) {
    i = Number(i);
    if (highlighted === i) return dismiss();
    const o = state.checks.overlaps[i];
    dismiss();
    highlighted = i;
    if (o.at && state.motion.length) {
      const k = Math.max(
        0,
        state.motion.findIndex((m) => m.driver.label === o.path),
      );
      path = k;
      world.move(o.at, state.motion[k].motions);
      trial();
    }
    world.alarm([o], true);
    left();
  },
  frame: (k) => (stop(), goto(Number(k))),
  live() {
    stop();
    if (!queue.length) return goto(state.frames.length - 1);
    instant = true;
    paused = false;
    world.settle();
  },
  play() {
    if (recorded && pumping) {
      paused = !paused;
      return cursor();
    }
    return play();
  },
  view: switchTo,
  swing: swinging,
  look(name) {
    $('views').classList.remove('free');
    world.look(name === 'home' ? 'iso' : name);
  },
  note: reveal,
  dismiss,
  async build() {
    if (await post('build', { ok: true }))
      toast(L('已开始：检查并导出打印文件', 'Started: running checks and exporting files'));
  },
  studio: () => open('studio/', 'open3dbuilds-studio'),
  again: () => location.reload(),
  speed() {
    state.speed = { 1: 2, 2: 4, 4: 1 }[state.speed];
    header();
  },
  lang() {
    lang = lang === 'zh' ? 'en' : 'zh';
    sessionStorage.setItem('lang', lang);
    everything();
  },
  tab(name) {
    document.body.dataset.tab = name;
    views();
    world.resize();
  },
};
document.addEventListener('click', (event) => {
  const target = event.target.closest('[data-act]');
  if (!target) return;
  const [name, ...rest] = target.dataset.act.split(':');
  actions[name]?.(rest.join(':'));
});
document.addEventListener('submit', async (event) => {
  event.preventDefault();
  const box = event.target.querySelector('textarea');
  if (!box) return;
  const hit = event.target.id === 'popover' ? draft : null;
  if (!(await send(box.value, hit))) return;
  if (hit) dismiss();
  else box.value = '';
});
document.addEventListener('keydown', (event) => {
  const typing = event.target.matches('textarea, input, select');
  // Enter also confirms a word in Chinese and Japanese input. Only send when no word is open.
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing && event.target.matches('textarea')) {
    event.preventDefault();
    event.target.form.requestSubmit();
  }
  if (event.key === 'Escape') dismiss();
  if (typing || event.metaKey || event.ctrlKey || event.altKey) return;
  const now = state.cursor ?? state.frames.length - 1;
  if (event.key === 'ArrowLeft') actions.frame(now - 1);
  if (event.key === 'ArrowRight') actions.frame(now + 1);
  if (event.key === 'Home') actions.frame(0);
  if (event.key === 'End') actions.live();
  if (event.key === ' ' && !event.target.matches('button')) {
    event.preventDefault();
    actions.play();
  }
});
document.addEventListener('input', (event) => {
  if (event.target.dataset.param) {
    const p = state.params[event.target.dataset.param];
    event.target.previousElementSibling.textContent = amount(event.target.value, p.unit);
  } else if (event.target.closest('#trial') && event.target.type === 'range') {
    if (swing) swinging();
    travel(Number(event.target.value));
  }
});
document.addEventListener('change', (event) => {
  if (event.target.dataset.param)
    post('param', { values: { [event.target.dataset.param]: Number(event.target.value) } });
  else if (event.target.matches('#trial select')) {
    path = Number(event.target.value);
    world.move(0, state.motion[path].motions);
    trial();
  }
});
let press = null;
$('world').addEventListener('pointerdown', (event) => (press = [event.offsetX, event.offsetY, event.button]));
$('world').addEventListener('pointerup', (event) => {
  if (!press || press[2] !== 0 || Math.hypot(event.offsetX - press[0], event.offsetY - press[1]) > 5) return;
  const hit = world.pick(event.offsetX, event.offsetY);
  if (hit) popover(hit, event.offsetX, event.offsetY);
  else dismiss();
});
document.addEventListener('visibilitychange', () => (document.hidden ? world.settle() : world.touch()));

// Start ---------------------------------------------------------------------------------------

if (sessionStorage.getItem('lang')) lang = sessionStorage.getItem('lang');
everything();
if (recorded) {
  recorded.events.forEach(receive);
} else {
  const stream = new EventSource('events');
  stream.onopen = () => {
    state.connected = true;
    paint('state');
  };
  stream.onerror = () => {
    state.connected = false;
    paint('state');
  };
  stream.onmessage = (message) => receive(JSON.parse(message.data));
  stream.addEventListener('presence', (message) => {
    const waited = state.listening;
    Object.assign(state, JSON.parse(message.data));
    // Without notes, the agent ends its work here. Notes that it read are a sign of a moment ago.
    if (waited && !state.listening && time() - state.sign > 3) state.left = true;
    paint('state');
  });
  stream.addEventListener('reset', () => location.reload());
  stream.addEventListener('ready', (message) => {
    const { now, page } = JSON.parse(message.data);
    // The skill was updated while this tab was open.
    if (state.page && state.page !== page) return location.reload();
    state.page = page;
    state.ahead = now - Date.now() / 1000;
    if (started) return;
    // The first visit plays the build. After a reload the current state is there at once.
    // The agent stops waiting for a picture after 20 seconds.
    const waiting = backlog.filter((e) => e.type !== 'look' || Date.now() / 1000 - e.t < 20),
      key = 'seen ' + waiting.find((e) => e.type === 'session')?.id;
    const fresh = !sessionStorage.getItem(key) && waiting.some((e) => e.type === 'op');
    sessionStorage.setItem(key, '1');
    started = true;
    backlog = [];
    instant = !fresh;
    if (fresh) {
      // The build plays from the beginning. Its name and the studio are there right away.
      waiting.filter((e) => e.type === 'session' || e.type === 'design').forEach(apply);
      state.release = waiting.findLast((e) => e.type === 'release') || null;
      paint();
    }
    waiting.forEach(receive);
  });
}
