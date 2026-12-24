'use strict';
// Bed selection never changes the dimensions of the model. Use machine coordinates in downloads.
let plateError = '';
let nozzleNotice = '';
const isRealPrinter = ([key, value]) => key !== 'common' && !value.members;
function printerMenu(m) {
  const current = m.id;
  const group = printerGroups.find((g) => g.id === current || g.models.includes(current));
  const family = group?.id || (current === 'common' ? 'common' : 'catalog');
  const option = (key, title) =>
    `<option value="${esc(key)}"${family === key ? ' selected' : ''}>${esc(title)}</option>`;
  const exact =
    group?.models.length > 1
      ? selectField(
          'printer',
          L('具体型号', 'Exact model'),
          [
            [group.id, group.models.length + L(' 款共用范围', ' models, shared area')],
            ...group.models.map((id) => [id, machines[id].name.replace(/^(Bambu Lab|Creality) /, '')]),
          ],
          current,
        )
      : family === 'catalog'
        ? `<button data-act="${current === 'custom' ? 'machineSettings' : 'catalog'}" class="flat chosen-model">${esc(m.name)}${L(' · 更改', ' · change')}</button>`
        : '';
  const count = Object.entries(machines).filter(isRealPrinter).length;
  return `<div class="printer-menu" data-printer="${esc(current)}">
    <div class="between machine-title"><label for="printerFamily">${L('打印机', 'Printer')}</label>${btn('catalog', '', L('搜索全部 ', 'Search all ') + count + L(' 款', ' models'), 'flat good small')}</div>
    <select class="machine-choose" id="printerFamily">
    ${current === 'common' ? L('<option value="common" selected hidden>未指定 · 全部机型共用区</option>', '<option value="common" selected hidden>Any listed printer · shared area</option>') : ''}
    ${printerGroups.map((g) => option(g.id, g.title)).join('')}${option('catalog', L('其他', 'Other'))}</select>
    ${exact}
    ${m.members ? L('<div class="note">先按组内共用范围排盘。切片时请选实际型号。</div>', '<div class="note">Plates use the area shared by this family. Choose the exact model in your slicer.</div>') : ''}
    ${current === 'common' ? L('<div class="note">未指定机型时，按全部内置机型的共用范围排盘。</div>', '<div class="note">Without a printer, plates use the area that all listed printers share.</div>') : ''}
    </div>`;
}
function printerControls() {
  const m = plan.machine;
  const nozzle =
    m.nozzles.length > 1
      ? selectField(
          'nozzle',
          L('喷嘴直径', 'Nozzle diameter'),
          m.nozzles.map((x) => [x, x + ' mm']),
          m.nozzle,
        )
      : pair(L('喷嘴直径', 'Nozzle diameter'), m.nozzle + ' mm');
  const restricted = m.exclude.length
    ? `<div class="notebox">${L('橙色区域禁放 · ', 'Keep-out areas in orange · ')}${m.exclude.length}${L(' 处　', ': ')}${m.exclude.map(([a, b, c, d]) => num(c - a, 1) + ' × ' + num(d - b, 1) + ' mm').join(L('、', ', '))}</div>`
    : '';
  const modes = [
    ['mono', L('全部统一用色', 'One color for everything')],
    [1, L('保留原色 · 每盘单色', 'One color per plate')],
    [0, L('保留原色 · 不限色数', 'Design colors')],
    ...[2, 3, 4, 6, 8].map((v) => [v, L('每盘最多 ', 'At most ') + v + L(' 色', ' colors per plate')]),
  ];
  if (settings.colorLimit && !modes.some(([k]) => k === settings.colorLimit))
    modes.push([settings.colorLimit, settings.colorLimit + L(' 色', ' colors per plate')]);
  return `${printerMenu(m)}
    <div class="between"><span class="mono">${size(plan.bed)} mm</span>${btn('machineSettings', '', L('平台设置', 'Bed settings'), 'flat small good')}</div>
    ${restricted}
    ${m.limited ? L('<div class="note">按异形床内接矩形或多种配置的公共区域排盘。</div>', '<div class="note">Plates use the largest rectangle inside an odd-shaped bed, or the area shared by several setups.</div>') : ''}
    ${m.origin.some((n) => n !== 0) ? pair(L('平台左下角', 'Lower left corner of the bed'), m.origin.join(', ') + ' mm') : ''}
    ${nozzle}
    ${nozzleNotice ? '<div class="notebox" role="status">' + esc(nozzleNotice) + '</div>' : ''}
    ${selectField('limit', L('配色方式', 'Colors'), modes, settings.singleColor ? 'mono' : settings.colorLimit || 0)}
    ${settings.singleColor ? `<div class="picker"><label for="monoColor">${L('打印颜色', 'Print color')}</label><input id="monoColor" type="color" value="${esc(settings.singleColor)}"></div>` : ''}
    <div class="between"><span class="note">${Object.keys(settings.sliceOverrides || {}).length ? L('已统一切片建议', 'Same settings for all parts') : L('按零件查看建议', 'Suggestions per part')}</span>${btn('setupDialog', '', L('壁数、填充与层高', 'Walls, infill and layer height'), 'small flat good')}</div>
    ${exportOptions()}
    ${printParts.length > 1 ? `<label class="job assembly-toggle"><input type="checkbox" id="keepTogether" ${settings.assembled ? 'checked' : ''}><span>${L('保持装配位置', 'Keep the assembled position')}</span><small>${L('仅限共面件', 'coplanar parts only')}</small></label>` : ''}
    ${plateError ? warn(L('未应用新排盘。', 'The new layout was not applied. ') + plateError + L(' 当前仍是 ', ' Still using ') + m.name + L('。', '.')) + btn('ackPlate', '', L('继续使用当前机型', 'Keep the current printer'), 'small') : ''}`;
}
function choosePrinter(id) {
  if (id === 'catalog') {
    renderPanel();
    return showPrinters();
  }
  if (id === 'custom') {
    renderPanel();
    return editPlatform(true);
  }
  const m = machines[id];
  if (!m) return;
  const priorNozzle = settings.nozzle;
  if (settings.printer !== id) settings.keepouts = [];
  settings.printer = id;
  settings.bed = m.bed.slice();
  if (m.nozzles.length && !m.nozzles.includes(settings.nozzle))
    settings.nozzle = m.nozzles.includes(0.4)
      ? 0.4
      : m.nozzles.reduce((a, b) => (Math.abs(a - 0.4) <= Math.abs(b - 0.4) ? a : b));
  nozzleNotice =
    priorNozzle && priorNozzle !== settings.nozzle
      ? `${L('原喷嘴 ', 'The nozzle of ')}${priorNozzle}${L(' mm 不在当前列表中，已改用 ', ' mm is not listed for this printer. Now using ')}${settings.nozzle}${L(' mm，请按实机确认。', ' mm. Check it on your machine.')}`
      : '';
  arrange();
  if (plateError && m.members) showPrinters(m.members);
}
function showPrinters(shortlist = null) {
  dialog(
    shortlist
      ? L('共用范围排不下，请选具体型号', 'Does not fit the shared area. Choose an exact model')
      : L('选择打印机', 'Choose a printer'),
    `<p>${shortlist ? L('已保留原排盘。可尝试本组内的具体机型。', 'The previous layout is unchanged. Try an exact model of this family.') : L('按本地机型数据检查尺寸与禁区。喷嘴、耗材和支撑仍需在切片器中确认。', 'Checks sizes and keep-out areas from local printer data. Confirm nozzle, filament and supports in your slicer.')}</p>
  <div class="actions">${btn('customBed', '', L('自定义宽、深、高', 'Custom width, depth, height'), 'small')}${btn('useCommon', '', L('全部机型共用区', 'Area shared by all printers'), 'small')}</div>
  ${L('<input type="search" id="machineSearch" class="machine-choose" aria-label="搜索机型" placeholder="品牌或型号，如 A1 mini、K1、拓竹">', '<input type="search" id="machineSearch" class="machine-choose" aria-label="Search printers" placeholder="Brand or model, such as A1 mini or K1">')}
  <div id="matchCount" class="note"></div><div class="machine-list" id="machineList"></div>`,
  );
  const list = $('machineList'),
    field = $('machineSearch');
  const normalize = (s) =>
    s
      .toLowerCase()
      .replace(/拓竹|bambu\s*lab/g, 'bambu')
      .replace(/创想三维/g, 'creality')
      .replace(/爱乐酷/g, 'elegoo')
      .replace(/[^a-z0-9\u4e00-\u9fff]/g, '');
  const matches = () => {
    const input = normalize(field.value);
    const rows = Object.entries(machines)
      .filter(isRealPrinter)
      .filter(
        ([k, q]) =>
          (!shortlist || shortlist.includes(k)) &&
          [k, q.brand, q.name, q.brand + k].some((s) => normalize(s).includes(input)),
      );
    $('matchCount').textContent =
      L('找到 ', 'Found ') + rows.length + L(' 款 · 显示有效排盘空间（mm）', ' models · usable volume in mm');
    list.innerHTML =
      rows
        .map(
          ([k, q]) =>
            `<button data-act="pickMachine:${esc(k)}" class="flat"><span>${esc(q.name)}</span><small>${size(q.bed)}</small></button>`,
        )
        .join('') ||
      L('<p>没有匹配项，可按实机自定义平台。</p>', '<p>No match. You can enter a custom bed.</p>');
    list.scrollTop = 0;
  };
  field.oninput = matches;
  matches();
  field.focus();
}
function editPlatform(custom = false) {
  const m = plan.machine;
  custom = custom || m.id === 'custom';
  const rows = custom && m.id !== 'custom' ? [] : settings.keepouts || [];
  dialog(
    custom ? L('自定义矩形平台', 'Custom rectangular bed') : m.name,
    `
  <p>${custom ? L('填入切片器的可用矩形尺寸，原点在左下。圆形床请填写内接矩形。', 'Enter the usable rectangle from your slicer, origin at the lower left. For a round bed, use the rectangle inside it.') : L('有效排盘范围由机型决定。附加禁区可以避让固定夹、擦嘴或换料区域。', 'The printer defines the usable area. Add keep-out areas for clips, wiping or filament changes.')}</p>
  ${custom ? [L('宽度 X', 'Width X'), L('深度 Y', 'Depth Y'), L('高度 Z', 'Height Z')].map((a, i) => inputField('bed' + i, a, m.bed[i], 'mm', 1, 5000, 1)).join('') + inputField('customNozzle', L('喷嘴直径', 'Nozzle diameter'), m.nozzle, 'mm', 0.05, 5, 0.05) : pair(L('有效范围', 'Usable volume'), size(m.bed) + ' mm')}
  ${inputField('edgeSpace', L('平台边距', 'Edge margin'), m.margin, 'mm', 0, 100, 0.5)}
  ${inputField('reserveSpace', L('每件每侧额外留空', 'Extra space around each part'), m.reserve, 'mm', 0, 60, 0.5)}
  <p>${L('件间距 ', 'Spacing ')}${num(r.gap)}${L(' mm，额外留空叠加到边距与每件周围。请在切片器中生成并复核裙边。', ' mm. Extra space is added to the margin and around each part. Create and check the brim in your slicer.')}</p>
  <label for="blocked">${L('附加禁区，单位 mm', 'Extra keep-out areas in mm')}</label>
  <textarea id="blocked" rows="3" placeholder="0, 0, 18, 28">${esc(rows.map((a) => a.join(', ')).join('\n'))}</textarea>
  <div class="note">${L('每行依次填左下 X、左下 Y、右上 X、右上 Y，相对平台左下角。', 'One per line: left X, lower Y, right X, upper Y, measured from the lower left corner of the bed.')}${custom ? L('请包含实机禁印区。', 'Include the areas your machine cannot print on.') : L('保留机型自带的禁区。', 'Keep-out areas of the printer itself always apply.')}</div>
  <div class="actions">${btn(custom ? 'applyCustom' : 'applyBed', 'check', L('应用并重新排盘', 'Apply and arrange again'), 'solid')}</div>`,
  );
}
function commitPlatform(custom) {
  const inputs = [...$('dcontent').querySelectorAll('input')];
  if (!inputs.every((el) => el.reportValidity())) return;
  const blocked = $('blocked')
    .value.trim()
    .split(/\n/)
    .map((a) => a.trim())
    .filter(Boolean)
    .map((line) => line.split(/[,，\s]+/).map(Number));
  if (custom) {
    settings.bed = [0, 1, 2].map((i) => $('bed' + i).valueAsNumber);
    settings.printer = 'custom';
    settings.nozzle = $('customNozzle').valueAsNumber;
    nozzleNotice = '';
  }
  settings.keepouts = blocked;
  settings.margin = $('edgeSpace').valueAsNumber;
  settings.reserve = $('reserveSpace').valueAsNumber;
  $('dialog').close();
  arrange();
}
function effectiveSetup(p) {
  return plateSetup(p, settings);
}
function exportOptions() {
  const count = printParts.filter((p) => plan.rows.has(p.id) && effectiveSetup(p)).length;
  if (!count)
    return L(
      '<div class="note">尚未指定逐件参数。可在「壁数、填充与层高」中设置。</div>',
      '<div class="note">No settings per part yet. Set them under “Walls, infill and layer height”.</div>',
    );
  return `<label class="job assembly-toggle"><input id="embedSettings" type="checkbox" ${includeHints() ? 'checked' : ''}><span>${L('3MF 写入逐件参数', 'Write settings per part into the 3MF')}</span><small>${count} / ${plan.rows.size}${L(' 件', ' parts')}</small></label>
  <div class="note">${includeHints() ? L('附带壁数和填充建议。导入后逐件核对，层高和支撑请按实机确认。', 'Includes suggested walls and infill. Check each part after importing. Confirm layer height and supports on your machine.') : L('通用版只含模型、摆放与基础色，建议值见 ZIP 清单。', 'Contains models, positions and base colors only. Suggested values are in the ZIP list.')}</div>`;
}
function setupDialog() {
  const current = settings.sliceOverrides || {};
  const field = (key, title, unit, lo, hi, step) =>
    inputField('override-' + key, title, current[key] ?? '', unit, lo, hi, step).replace(
      'required',
      L('placeholder="逐件默认"', 'placeholder="default per part"'),
    );
  dialog(
    L('统一切片建议', 'Same settings for all parts'),
    `<p>${L('空白项保留各零件的推荐值。建议会写入排盘 ZIP 和修改单。勾选「3MF 写入逐件参数」可在文件中附带壁数和填充。请在切片器复核。', 'Leave a field empty to keep the suggestion of each part. Settings go into the plate ZIP and the change request. “Write settings per part into the 3MF” also stores walls and infill in the file. Check them in your slicer.')}</p>
 ${field('walls', L('壁线数量', 'Wall loops'), L('道', 'loops'), 1, 100, 1)}
 ${field('infill', L('填充密度', 'Infill'), '%', 0, 100, 1)}
 ${field('layer', L('层高', 'Layer height'), 'mm', 0.01, 2, 0.01)}
 <p>${L('当前喷嘴 ', 'Current nozzle ')}${num(plan.machine.nozzle)}${L(' mm，请按设备和材料核对合适层高。', ' mm. Choose a layer height that suits your machine and material.')}</p>
 <div class="actions">${btn('applySetup', 'check', L('应用建议', 'Apply'), 'solid')}${btn('resetSetup', '', L('恢复逐件默认', 'Back to defaults per part'), 'small')}</div>`,
  );
  $('override-walls').step = '1';
}
function commitSetup(reset) {
  const overrides = {};
  if (!reset)
    for (const key of ['walls', 'infill', 'layer']) {
      const f = $('override-' + key);
      if (!f.reportValidity()) return;
      if (f.value !== '') overrides[key] = f.valueAsNumber;
    }
  settings.sliceOverrides = overrides;
  $('dialog').close();
  arrange(false);
}
function plateWarnings(plate) {
  const notes = [];
  const m = plan.machine;
  if (m.margin + m.reserve < 9)
    notes.push(
      L(
        '边距小于 9 mm，请复查切片后的裙边与首层路径。',
        'The margin is below 9 mm. Check brim and first layer paths after slicing.',
      ),
    );
  if (settings.assembled)
    notes.push(
      L(
        '按装配位置保留间隙，请核对粘连与支撑，勿自动重新排盘。',
        'Parts keep their assembled gaps. Check for fusing and supports, and do not auto-arrange.',
      ),
    );
  if (m.members)
    notes.push(
      L(
        '本盘按组内共用范围放置，请在切片器选择实际型号。',
        'This plate uses the area shared by the family. Choose the exact model in your slicer.',
      ),
    );
  if (m.id === 'custom')
    notes.push(
      L('请核对机器的原点、夹具和禁印区。', 'Check origin, clips and keep-out areas of your machine.'),
    );
  if (plate.colors.size > 1)
    notes.push(
      L(
        '同盘多色。确认映射和换料塔空间，或按单料切片。',
        'Several colors on one plate. Check filament mapping and purge tower space, or slice in one color.',
      ),
    );
  const low = plate.parts.filter((p) => p.contactArea < 30);
  const over = plate.parts.filter((p) => p.overhangArea >= 15);
  const high = plate.parts.filter((p) => effectiveSetup(p)?.layer > m.nozzle * 0.8);
  const names = (a) => a.map((q) => q.label).join(L('、', ', '));
  if (low.length)
    notes.push(L('首层接触偏小，检查附着 · ', 'Small first layer contact, check adhesion · ') + names(low));
  if (over.length)
    notes.push(
      L('有悬空面，检查桥接和支撑 · ', 'Surfaces hang free, check bridges and supports · ') + names(over),
    );
  if (high.length)
    notes.push(
      L(
        '层高超过喷嘴直径的 80%，不会写入该层高，请先调整 · ',
        'Layer height is above 80% of the nozzle and will not be written. Adjust it first · ',
      ) + names(high),
    );
  return `<div class="preflight"><b>${L('排盘预检', 'Plate check')}</b><p>${L('已按原尺寸避开边界和已知禁区，实际打印前仍需切片。', 'Edges and known keep-out areas are clear at full size. Slice before printing.')}</p>${notes.map((text) => '<div>' + esc(text) + '</div>').join('')}</div>`;
}
