// Roads, bridges, tracks, fences, parkings: lines drawn on the map by their points. Uses the globals of app.js, like build.js.
const LINE_COL = {rail: '#b98a5a', fence: '#ff9f43', parking: '#5aa9e6', zebra: '#ffffff', power: '#7fe3ff'};
async function linesCat() { if (!S.linesCat) S.linesCat = await api('lines'); return S.linesCat; }
const lineSteps = (a, b) => Math.abs(a[0] - b[0]) + Math.abs(a[1] - b[1]);
const lineLength = q => Math.round(q.points.slice(1).reduce((s, p, i) => s + Math.hypot(p[0] - q.points[i][0], p[1] - q.points[i][1]), 0));
const lineCol = q => q.kind === 'road' ? (q.level ? '#d9c2ff' : landColor(q.surface)) : LINE_COL[q.kind];
function lineCurve(pts) {   // the same curve the server lays
  const out = [];
  for (let i = 0; i < pts.length - 1; i++) {
    const p = [pts[Math.max(0, i - 1)], pts[i], pts[i + 1], pts[Math.min(pts.length - 1, i + 2)]];
    for (let k = 0; k < 12; k++) { const u = k / 12; out.push([0, 1].map(j => { const [a, b, c, d] = p.map(v => v[j]); return 0.5 * (2 * b + (c - a) * u + (2 * a - 5 * b + 4 * c - d) * u * u + (3 * b - a - 3 * c + d) * u ** 3); })); }
  }
  return [...out, pts[pts.length - 1]];
}
function drawLine(q, now) {
  const pts = q.points, flat = S.view !== '3d'; if (!pts.length) return;
  const xs = pts.map(p => toScreen(...p)), pad = (q.width || 4) * S.s + 40;
  if (Math.max(...xs.map(p => p[0])) < -pad || Math.max(...xs.map(p => p[1])) < -pad || Math.min(...xs.map(p => p[0])) > W + pad || Math.min(...xs.map(p => p[1])) > H + pad) return;
  ctx.save(); ctx.lineJoin = 'round'; ctx.strokeStyle = ctx.fillStyle = lineCol(q); ctx.globalAlpha = now ? .85 : .6;
  if (q.kind === 'parking') {
    if (pts[1]) { rectPath(...dragRect(pts[0], pts[1])); ctx.fill(); ctx.globalAlpha = 1; ctx.lineWidth = 1.5; ctx.stroke(); }
    return ctx.restore();
  }
  if (q.kind === 'power') {   // the wires and the towers, where power.towers() puts them
    const path = pts.map(p => toScreen(p[0] + .5, p[1] + .5)); ctx.globalAlpha = 1; ctx.lineWidth = 1.5;
    ctx.beginPath(); path.forEach(([x, y], i) => i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)); ctx.stroke();
    pts.forEach((b, i) => { const a = pts[i - 1] || b, n = i ? Math.max(1, Math.round(lineSteps(a, b) / Math.max(q.span || 300, 40))) : 1;
      for (let k = 1; k <= n; k++) { const [x, y] = toScreen(a[0] + (b[0] - a[0]) * k / n + .5, a[1] + (b[1] - a[1]) * k / n + .5), r = Math.max(3, 2.5 * S.s); ctx.strokeRect(x - r, y - r, 2 * r, 2 * r); ctx.beginPath(); ctx.moveTo(x - r, y - r); ctx.lineTo(x + r, y + r); ctx.moveTo(x + r, y - r); ctx.lineTo(x - r, y + r); ctx.stroke(); } });
    return ctx.restore();
  }
  const off = q.kind !== 'fence' && (q.width || 1) % 2 ? .5 : 0;   // the middle of an even road lies between two squares
  const way = (q.curve && pts.length > 2 ? lineCurve(pts) : pts).map(p => [p[0] + off, p[1] + off]), path = way.map(p => toScreen(...p));
  ctx.beginPath(); path.forEach(([x, y], i) => i ? ctx.lineTo(x, y) : ctx.moveTo(x, y));
  if (q.kind === 'fence') { ctx.lineWidth = 3; ctx.stroke(); }
  else inWorld(() => {   // as wide as it will be on the ground
    ctx.beginPath(); way.forEach(([x, y], i) => i ? ctx.lineTo(x, y) : ctx.moveTo(x, y));
    if (q.narrow && q.narrow !== q.width) return lineWedge(way, q.width, q.narrow);
    ctx.lineWidth = Math.max(2 / (flat ? S.s : a3d()), q.width || 1); if (q.kind === 'zebra') ctx.setLineDash([1, 1]); ctx.stroke();
  });
  ctx.globalAlpha = 1; ctx.strokeStyle = q.level ? '#6c4bb0' : '#000'; ctx.lineWidth = q.level ? 2 : 1;
  if (q.kind !== 'fence' && q.kind !== 'zebra') ctx.stroke();
  for (const g of q.gates || []) {
    const n = g.kind === 'wide' ? 4 : 1, a = lineAt(pts, g.at), b = lineAt(pts, g.at + n);
    if (a && b) { ctx.strokeStyle = '#3fe07a'; ctx.lineWidth = 6; ctx.beginPath(); ctx.moveTo(...toScreen(...a)); ctx.lineTo(...toScreen(...b)); ctx.stroke(); }
  }
  ctx.restore();
}
function lineAt(pts, n) {   // the place n squares along the line
  for (let i = 1; i < pts.length; i++) {
    const d = lineSteps(pts[i - 1], pts[i]);
    if (n <= d) return [0, 1].map(j => pts[i - 1][j] + (pts[i][j] - pts[i - 1][j]) * n / (d || 1));
    n -= d;
  }
  return pts[pts.length - 1];
}
function drawLines() {
  const L = S.lining;
  const away = S.dist && S.dist.plan && S.dist.replace;   // a district being made anew shows its new lines
  if (layerOn('lines')) (S.project.lines || []).forEach((q, i) => { if ((!L || L.index !== i) && !(away && q.group === away)) drawLine(q); });
  if (!L) return;
  if (L.set) {
    (L.lines || []).forEach(q => drawLine(q, true));
    if (S.mouse && !L.at) { const r = L.size >> 1; rectPath(S.mouse[0] - r, S.mouse[1] - r, 2 * r, 2 * r); ctx.lineWidth = 2; ctx.strokeStyle = '#fff'; ctx.setLineDash([6, 4]); ctx.stroke(); ctx.setLineDash([]); }
    return;
  }
  const next = S.mouseXY && !L.gate && L.grab === undefined && !lineFull() ? lineSnap(linePoint(S.mouseXY)) : null;
  drawLine({...L.f, points: next ? [...L.pts, next] : L.pts}, true);
  L.pts.forEach(p => { const [x, y] = toScreen(...p); ctx.beginPath(); ctx.arc(x, y, 6, 0, 7); ctx.fillStyle = '#fff'; ctx.fill(); ctx.lineWidth = 2; ctx.strokeStyle = L.r && L.r.status === 'block' ? '#e8534a' : '#1c1e22'; ctx.stroke(); });
}
const lineFull = () => (S.lining.f.kind === 'parking' || S.lining.f.kind === 'zebra') && S.lining.pts.length > 1;
function lineSnap(p, from) {   // straight on north, south, east or west when asked to
  const L = S.lining, a = from || L.pts[L.pts.length - 1];
  if (!a || !L.straight || L.f.kind === 'parking') return p;
  return Math.abs(p[0] - a[0]) >= Math.abs(p[1] - a[1]) ? [p[0], a[1]] : [a[0], p[1]];
}
const linePoint = xy => toWorld(...xy).map(S.lining.f.kind === 'fence' ? Math.round : Math.floor);   // a fence goes from corner to corner of squares
const lineMouse = e => { const r = cv.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
function lineHit(e) { const [mx, my] = lineMouse(e); return S.lining.pts.findIndex(p => { const [x, y] = toScreen(...p); return Math.hypot(x - mx, y - my) < 10; }); }
function lineDown(e) {   // true = a point was taken by the mouse
  const L = S.lining; if (!L || L.set || L.gate || e.button !== 0) return false;
  const i = lineHit(e); if (i < 0) return false;
  L.grab = i; return true;
}
function lineDrag(e) {
  const L = S.lining, i = L.grab, p = linePoint(lineMouse(e)), a = L.pts[i - 1], b = L.pts[i + 1];
  if (L.straight && L.f.kind !== 'parking') {   // straight lines stay straight: an end slides along, a corner takes its neighbours with it
    const old = L.pts[i], j = q => q[0] === old[0] ? 0 : q[1] === old[1] ? 1 : -1;
    for (const [q, k] of [[a, i - 1], [b, i + 1]]) if (q && j(q) >= 0) { const s = j(q); if (a && b) { const n = [...q]; n[s] = p[s]; L.pts[k] = n; } else p[s] = q[s]; }
  }
  L.pts[i] = p; redraw();
}
function lineUp() { const L = S.lining; if (!L || L.grab === undefined) return false; delete L.grab; lineCheck(); return true; }
function lineClick(X, Y, e) {
  const L = S.lining;
  if (L.set) { L.at = [X, Y]; return setCheck(); }
  if (L.gate) return lineGate(X, Y);
  if (lineFull()) L.pts = [];
  const p = lineSnap(linePoint(lineMouse(e))), last = L.pts[L.pts.length - 1];
  if (last && last[0] === p[0] && last[1] === p[1]) return;
  L.pts.push(p); lineCheck();
}
function lineKey(e) {
  const L = S.lining; if (!L) return false;
  if (L.set && e.code === 'KeyR') { L.turn = (L.turn + 1) % 4; if (L.at) setCheck(); redraw(); return true; }
  if (e.key === 'Backspace' && !L.set && L.pts.length) { lineBack(); return true; }
  if (e.key === 'Enter' && $('#lnDo') && !$('#lnDo').disabled) { $('#lnDo').click(); return true; }
  return false;
}
function lineBack() { const L = S.lining; L.pts.pop(); lineCheck(); }
function lineGate(X, Y) {   // a click on the fence puts a gate there or takes it away
  const L = S.lining, ps = (L.r && L.r.pieces) || [];
  let best = -1, bd = 2;
  ps.forEach(([side, x, y], i) => { const d = Math.hypot((side === 'N' ? x + .5 : x) - X - .5, (side === 'N' ? y : y + .5) - Y - .5); if (d < bd) { bd = d; best = i; } });
  if (best < 0) return;
  const size = g => g.kind === 'wide' ? 4 : 1, hit = L.f.gates.findIndex(g => best >= g.at && best < g.at + size(g));
  if (hit >= 0) L.f.gates.splice(hit, 1); else L.f.gates.push({at: L.gate === 'wide' ? Math.max(0, best - 1) : best, kind: L.gate});
  lineCheck(hit < 0);
}
async function lineCheck(gateIsNew) {
  const L = S.lining, no = L.no = (L.no || 0) + 1, need = $('#lnDo'); redraw();
  $('#lnBack').disabled = !L.pts.length; need.disabled = true;
  if (L.f.gates) { const n = L.pts.slice(1).reduce((s, p, i) => s + lineSteps(p, L.pts[i]), 0); L.f.gates = L.f.gates.filter(g => g.at < n); }
  if (L.pts.length < 2) { L.r = null; $('#lnState').textContent = t(L.pts.length ? 'line.next' : 'line.first'); return; }
  try {
    const r = await api('line_check', {mod_id: S.project.mod_id, lines: [{...L.f, points: L.pts}]});
    if (S.lining !== L || L.no !== no) return;
    L.r = r; if (L.f.gates && r.lines[0]) L.f.gates = r.lines[0].gates;
    lineState(r, t('line.size', lineLength({points: L.pts}))); need.disabled = r.status === 'block'; redraw();
  } catch (e) {
    if (S.lining !== L || L.no !== no) return;
    if (gateIsNew) { L.f.gates.pop(); await lineCheck(); if (S.lining !== L) return; }
    $('#lnState').innerHTML = `<span class="msg bad">${esc(e.message)}</span>`; redraw();
  }
}
function lineState(r, text) {
  $('#lnState').innerHTML = `${esc(text)}<ul class="zn">${r.problems.map(p => `<li class="bad">${esc(p)}</li>`).join('')}${r.warnings.map(p => `<li class="warn">${esc(p)}</li>`).join('')}</ul>`;
}
const lineOpt = (rows, now) => rows.map(([v, name]) => `<option value="${esc(String(v))}" ${String(v) === String(now) ? 'selected' : ''}>${esc(name)}</option>`).join('');
const lineColours = none => [...(none ? [['', t('line.none')]] : []), ...['yellow', 'yellow_new', 'white', 'white_new'].map(c => [c, t(`line.${c}`)])];
function lineField(k) {   // one field of the form
  const f = S.lining.f, v = f[k], row = html => `<label class="zn"><span>${esc(t(`line.f_${k}`))}</span>${html}</label>`;
  if (typeof v === 'boolean') return `<label class="chk"><input type="checkbox" data-f="${k}" ${v ? 'checked' : ''}> ${esc(t(`line.f_${k}`))}</label>`;
  const num = (a, b) => row(`<input type="number" data-f="${k}" min="${a}" max="${b}" step="1" value="${v}">`), sel = rows => row(`<select data-f="${k}">${lineOpt(rows, v)}</select>`);
  if (k === 'surface' || k === 'walk_surface') {
    const rows = S.linesCat.surfaces.filter(q => q.id !== 'forest').map(q => [q.id, nm(q)]);
    return sel([...rows, ...(rows.some(r => r[0] === v) ? [] : [[v, v]]), ['?', t('line.otherFloor')]]);
  }
  if (k === 'center' || k === 'edge') return sel([...lineColours(true), ...(k === 'center' ? [['double', t('line.double')]] : [])]);
  if (k === 'color') return sel(lineColours());
  if (k === 'dir') return sel(['N', 'S', 'E', 'W'].map(d => [d, t(`zone.dir${d}`)]));
  if (k === 'access') return sel([['', t('line.none')], ['stairs', t('line.stairs')], ['ramps', t('line.ramps')]]);
  if (k === 'level') return sel([-2, -1, 0, 1, 2, 3].map(z => [z, z ? t(z < 0 ? 'line.under' : 'line.over', Math.abs(z)) : t('line.ground')]));
  return num(...{width: [1, 32], narrow: [0, 32], walk: [0, 8], lamps: [0, 80], piers: [0, 64], span: [40, 2000]}[k]);
}
function lineWedge(way, wide, last) {   // a road that comes to another width at its end
  const d = way.map((p, i) => i ? Math.hypot(p[0] - way[i - 1][0], p[1] - way[i - 1][1]) : 0), all = d.reduce((a, b) => a + b, 0) || 1;
  let gone = 0; ctx.lineCap = 'round';
  for (let i = 1; i < way.length; i++) for (let k = 0, n = Math.max(1, Math.ceil(d[i] / 4)), a = way[i - 1], b = way[i]; k < n; k++) {
    const u = (gone += d[i] / n) / all, at = v => [a[0] + (b[0] - a[0]) * v, a[1] + (b[1] - a[1]) * v];
    ctx.beginPath(); ctx.moveTo(...at(k / n)); ctx.lineTo(...at((k + 1) / n)); ctx.lineWidth = wide + (last - wide) * u * u * (3 - 2 * u); ctx.stroke();
  }
}
function lineForm() {
  const L = S.lining, f = L.f, c = S.linesCat, box = $('#check'), fence = f.kind === 'fence', open = $('#lnMore')?.open;
  const main = {road: ['surface', 'width'], rail: ['surface', 'width'], parking: ['dir', 'surface', 'color', 'zone'], zebra: ['width'], power: ['span'], fence: []}[f.kind];
  const more = f.kind !== 'road' ? [] : f.level ? ['level', 'access', 'piers', 'center', 'edge', 'guard', 'curve']
    : ['narrow', 'walk', ...(f.walk ? ['walk_surface'] : []), 'center', 'edge', 'lamps', 'level', 'curb', 'drains', 'curve', 'bridge', ...(f.bridge ? ['guard'] : [])];
  const st = fence && c.fences.find(q => q.id === f.style);
  box.innerHTML = t('line.form', esc(t(fence ? 'line.titleFence' : 'line.titleRoad')),
    fence ? `<label class="zn"><span>${esc(t('line.f_style'))}</span><select id="lnPreset">${lineOpt(c.fences.map(q => [q.id, nm(q)]), f.style)}</select></label>
      <div class="row tilecur"><img src="${spriteUrl(st.tile)}" alt="">${st.gates.map(g => `<button data-gate="${g}" aria-pressed="${L.gate === g}" class="${L.gate === g ? 'on' : ''}">${esc(t(`line.gate_${g}`))}</button>`).join('')}</div>`
      + (L.gate ? `<p class="note">${esc(t('line.gateHint'))}</p>` : '')
      : `<label class="zn"><span>${esc(t('line.f_preset'))}</span><select id="lnPreset">${lineOpt(c.presets.map(q => [q.id, nm(q)]), L.preset)}</select></label>`,
    main.map(lineField).join(''), more.length ? `<details id="lnMore" ${open ? 'open' : ''}><summary>${esc(t('line.more'))}</summary>${more.map(lineField).join('')}</details>` : '',
    `<label class="chk ${f.kind === 'parking' ? 'hidden' : ''}"><input type="checkbox" id="lnStraight" ${L.straight ? 'checked' : ''} ${['rail', 'zebra', 'power'].includes(f.kind) ? 'disabled' : ''}> ${esc(t('line.straight'))}</label>`,
    esc(t(L.index === undefined ? 'line.apply' : 'zone.save')));
  $('#lnPreset').onchange = e => { fence ? (f.style = e.target.value, L.gate = null, f.gates = []) : linePreset(e.target.value); lineForm(); lineCheck(); };
  $('#lnStraight').onchange = e => { L.straight = e.target.checked; };
  $$('#check [data-gate]').forEach(b => b.onclick = () => { L.gate = L.gate === b.dataset.gate ? null : b.dataset.gate; lineForm(); lineCheck(); });
  $$('#check [data-f]').forEach(el => el.onchange = () => {
    const k = el.dataset.f, set = v => { f[k] = v; if (['level', 'bridge', 'walk'].includes(k)) { if (k === 'level' && !v) f.access = ''; if (k === 'level' && v) f.guard = true; } lineForm(); lineCheck(); };
    if (el.value === '?') { el.value = f[k]; return floorDialog(set); }
    set(el.type === 'checkbox' ? el.checked : el.type === 'number' ? Math.round(+el.value || 0) : k === 'level' ? +el.value : el.value);
  });
  $('#lnBack').onclick = lineBack; $('#lnCancel').onclick = stopPlacing; $('#lnDo').onclick = lineSave;
}
function linePreset(id) {
  const L = S.lining, q = S.linesCat.presets.find(v => v.id === id); L.preset = id; L.f = structuredClone(q.line);
  L.straight = !L.f.curve; if (['parking', 'zebra'].includes(L.f.kind)) L.pts = L.pts.slice(0, 2);
}
async function startLine(kind, index) {
  if (!(await ensureProject())) return;
  await linesCat(); await landCat(); stopPlacing(); S.hidden.delete('lines'); if (S.view === '3d') setView('terrain'); if (S.s < 1.5) S.s = 3;
  const old = index === undefined ? null : S.project.lines[index], box = $('#check'); box.classList.remove('hidden'); cv.classList.add('placing');
  S.lining = {pts: old ? structuredClone(old.points) : [], index, gate: null, straight: true};
  if (old) {
    const {points, ...f} = structuredClone(old), same = q => q.line.kind === f.kind && q.line.surface === f.surface && !!q.line.level === !!f.level && !!q.line.bridge === !!f.bridge;
    Object.assign(S.lining, {f, straight: !f.curve && points.every((p, i) => !i || p[0] === points[i - 1][0] || p[1] === points[i - 1][1]), preset: (S.linesCat.presets.find(same) || {}).id});
  } else if (kind === 'fence') S.lining.f = {kind: 'fence', style: S.fenceLast || 'picket', gates: []};
  else linePreset(S.lineLast || 'street');
  lineForm(); lineCheck();
}
async function lineSave() {
  const L = S.lining, line = {...L.f, points: L.pts}; $('#lnState').innerHTML = t('dens.writing'); $('#lnDo').disabled = true;
  try {
    const r = L.index === undefined ? await api('line_add', {mod_id: S.project.mod_id, lines: [line]}) : await api('line_edit', {mod_id: S.project.mod_id, index: L.index, fields: line});
    if (L.f.kind === 'fence') S.fenceLast = L.f.style; else S.lineLast = L.preset;
    lineDone(r, L.index === undefined ? 'line.added' : 'line.saved');
  } catch (e) { if (S.lining === L) { $('#lnState').innerHTML = `<span class="msg bad">${esc(e.message)}</span>`; $('#lnDo').disabled = false; } }
}
function lineDone(r, key) { stopPlacing(); setProject(r.project); loadProjects(S.project.mod_id); tab('project'); msg(t(key) + ' ' + t('line.newWorld'), 'ok'); }
async function startSet() {
  if (!(await ensureProject())) return;
  await linesCat(); await landCat(); stopPlacing(); S.hidden.delete('lines'); if (S.view === '3d') setView('terrain'); if (S.s < 1.5) S.s = 3;
  const c = S.linesCat, box = $('#check'), L = S.lining = {set: 'cross', size: 48, turn: 0, preset: 'street', style: 'picket', pts: []}; box.classList.remove('hidden'); cv.classList.add('placing');
  const form = () => {
    const fence = L.set === 'yard', roads = c.presets.filter(q => q.line.kind === 'road' && !q.line.level && q.line.surface !== 'water' && !q.line.bridge);
    box.innerHTML = t('line.setForm', lineOpt(c.templates.map(q => [q.id, nm(q)]), L.set), L.size,
      L.set === 'fuel' ? 'hidden' : '', esc(t(fence ? 'line.f_style' : 'line.road')), lineOpt((fence ? c.fences : roads).map(q => [q.id, nm(q)]), fence ? L.style : L.preset));
    $('#lsWhat').onchange = e => { L.set = e.target.value; form(); if (L.at) setCheck(); };
    $('#lsSize').onchange = e => { L.size = Math.max(16, Math.min(200, Math.round(+e.target.value || 48))); e.target.value = L.size; if (L.at) setCheck(); };
    $('#lsKind').onchange = e => { L[fence ? 'style' : 'preset'] = e.target.value; if (L.at) setCheck(); };
    $('#lsTurn').onclick = () => { L.turn = (L.turn + 1) % 4; if (L.at) setCheck(); };
    $('#lnCancel').onclick = stopPlacing;
    $('#lnDo').onclick = async () => {
      $('#lnState').innerHTML = t('dens.writing'); $('#lnDo').disabled = true;
      try { lineDone(await api('line_template', setBody(L)), 'line.added'); }
      catch (e) { if (S.lining === L) $('#lnState').innerHTML = `<span class="msg bad">${esc(e.message)}</span>`; }
    };
  };
  form();
}
const setBody = L => ({mod_id: S.project.mod_id, what: L.set, x: L.at[0], y: L.at[1], size: L.size, turn: L.turn, preset: L.preset, style: L.style});
async function setCheck() {
  const L = S.lining, no = L.no = (L.no || 0) + 1; $('#lnDo').disabled = true;
  try {
    const r = await api('template_check', setBody(L)); if (S.lining !== L || L.no !== no) return;
    L.lines = r.lines; lineState(r, t('line.setAt', L.at[0], L.at[1])); $('#lnDo').disabled = r.status === 'block';
  } catch (e) { if (S.lining === L && L.no === no) { L.lines = null; $('#lnState').innerHTML = `<span class="msg bad">${esc(e.message)}</span>`; } }
  redraw();
}
function renderLines() {
  const p = S.project, ls = p.lines || [], c = S.linesCat;
  if (ls.length && !c) { linesCat().then(renderLines).catch(() => {}); return; }
  const name = q => q.kind === 'fence' ? nm(c.fences.find(v => v.id === q.style)) : q.kind !== 'road' ? nm(c.kinds.find(v => v.id === q.kind))
    : q.level ? t(q.level < 0 ? 'line.tunnel' : 'line.flyover') : q.bridge ? t('line.bridge') : `${t('line.road')}: ${nm(c.surfaces.find(v => v.id === q.surface) || {uk: q.surface, en: q.surface})}`;
  const item = (q, i) => t('line.item', i, lineCol(q), i + 1, esc(q.name || name(q)), esc(t('line.info', lineLength(q), q.points[0].join(', ')) + (q.gates && q.gates.length ? ' · ' + t('line.gates', q.gates.length) : '')));
  const sets = new Map(); ls.forEach((q, i) => { const k = q.group || `#${i}`; if (k.startsWith('district-')) return; sets.set(k, [...(sets.get(k) || []), i]); });
  $('#projLines').innerHTML = t('line.head', ls.filter(q => !(q.group || '').startsWith('district-')).length, [...sets].map(([k, ids]) => k[0] === '#' ? item(ls[ids[0]], ids[0])
    : `<details class="item"><summary class="t">${esc(k === 'link' ? t('link.name') : nm(c.templates.find(v => v.id === k.split('-')[0]) || {uk: k, en: k}))} <span class="muted">(${ids.length})</span></summary>
      <div class="row"><button data-act="go" data-i="${ids[0]}">${esc(t('line.show'))}</button><button data-act="delg" data-i="${ids[0]}">${esc(t('line.delSet'))}</button></div>${ids.map(i => item(ls[i], i)).join('')}</details>`).join(''));
  $('#lnRoad').onclick = () => startLine('road').catch(e => alert(e.message)); $('#lnFence').onclick = () => startLine('fence').catch(e => alert(e.message)); $('#lnSet').onclick = () => startSet().catch(e => alert(e.message));
  $$('#projLines [data-act]').forEach(b => b.onclick = () => {
    const i = +(b.dataset.i ?? b.closest('[data-l]').dataset.l), a = ls[i].points, m = a[a.length >> 1], at = b.dataset.act, mid = a.length === 2 ? [0, 1].map(j => (a[0][j] + a[1][j]) / 2) : m;
    if (S.view === '3d') setView('terrain');
    if (at === 'go' || at === 'edit') goTo(...mid, Math.max(S.s, 3));
    if (at === 'edit') startLine(ls[i].kind, i).catch(e => alert(e.message));
    if (at === 'del' || at === 'delg') { stopPlacing(); takeOut('line_remove', {mod_id: p.mod_id, index: i, group: at === 'delg'}); }
  });
}
