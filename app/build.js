// The building editor: a house, a basement or a bunker room by room, wall by wall, thing by thing.
// Two views with the same tools: a plan from above (drawn here) and the building as the game shows it (a picture from the server).
// Loaded before app.js: only definitions here, the helpers ($, t, api, esc, nm, modal, pagedPicker…) come from there.
const B = {on: false, tool: 'select', mode: 'rect', view: 'game', walls: 'all', yard: true, room: 1, kind: 'door', auto: true, dir: 'N', undo: [], redo: [], sel: new Set(), things: {}};
const B_TOOLS = ['select', 'room', 'edge', 'stairs', 'thing', 'floor', 'clean', 'look'];
const B_KEYS = {KeyV: 'select', KeyB: 'room', KeyW: 'edge', KeyS: 'stairs', KeyF: 'thing', KeyG: 'floor', KeyC: 'clean', KeyL: 'look'};
const B_PORCH = 'emptyoutside';
const B_STEP = {N: [0, -1], S: [0, 1], W: [-1, 0], E: [1, 0]};
const bHue = i => (i * 67 + 200) % 360;
const bRoomName = id => { if (id === B_PORCH) return t('bld.porch'); const r = (B.cat ? B.cat.rooms : []).find(q => q.id === id); return r ? nm(r) : id; };

// ---- opening and closing
// ---- what is drawn and not saved yet is kept by the browser: a closed window or a crash does not lose it
const draftKey = mod => 'pzwe_draft:' + (mod || '');
function draftGet(mod) { try { return JSON.parse(localStorage.getItem(draftKey(mod)) || 'null'); } catch { return null; } }
function draftDrop(mod) { try { localStorage.removeItem(draftKey(mod)); } catch { /* no storage */ } }
function draftKeep() {
  clearTimeout(B.draftWait); const mod = B.mod;
  B.draftWait = setTimeout(() => {
    if (!B.on || B.mod !== mod) return;
    const now = JSON.stringify(B.plan); if (now === B.saved) return draftDrop(mod);
    try { localStorage.setItem(draftKey(mod), JSON.stringify({id: B.id, name: B.plan.name, time: Date.now(), plan: B.plan})); } catch { /* too large or no storage */ }
  }, 800);
}
async function draftOpen(mod) {
  const d = draftGet(mod); if (!d) return;
  const id = (S.project.plans || []).some(q => q.id === d.id) ? d.id : null;
  await openBuilding({...await api('plan_look', {plan: d.plan}), note: ''}, id); B.saved = ''; bldState();
}

async function openBuilding(got, id) {   // got = an answer of plan_new, plan_get or plan_from
  stopPlacing();
  if (!B.cat) B.cat = await api('plan_catalog?x=1' + modQ());
  if (!S.decorCats) S.decorCats = (await api('decor?cat=trees')).cats;
  Object.assign(B, {on: true, mod: S.project.mod_id || '', id: id || null, plan: got.plan, check: got.check, basement: got.basement, things: {}, undo: [], redo: [], sel: new Set(), stair: -1, item: null, v: 0,
    drag: null, pic: null, saved: JSON.stringify(got.plan), room: 1, no: 0, tool: got.plan.rooms.length ? 'select' : 'room', hover: null, under: null});
  bldTake(got.things);
  const zs = bldLevels(); B.z = zs.includes(0) ? 0 : zs[zs.length - 1];
  if (!$('#bld')) bldBuild();
  $('#bld').classList.remove('hidden');
  $('#bldName').value = B.plan.name;
  bldWalls(B.walls); $('#bldYard').checked = B.yard; $$('#bldView button').forEach(b => b.classList.toggle('on', b.dataset.v === B.view)); $('#bldWalls').classList.toggle('hidden', B.view !== 'game');
  bldSize(); bldFit(); bldTabs(); bldSide(); bldState(); bldPicture();
  if (!B.loop) { B.loop = true; requestAnimationFrame(bldLoop); }
  if (got.note) modal(`<p class="msg bad">${esc(got.note)}</p>`);
}
function closeBuilding(force) {
  if (!force && JSON.stringify(B.plan) !== B.saved && !confirm(t('bld.closeAsk'))) return false;
  B.on = false; B.loop = false; $('#bld').classList.add('hidden'); clearTimeout(B.draftWait); draftDrop(B.mod); renderPlans(); return true;
}
function bldTake(things) {
  for (const [k, q] of Object.entries(things || {})) for (const [tile, form] of Object.entries(q.forms)) B.things[tile] = {uk: q.uk, en: q.en, turns: q.turns, solid: q.solid, ...form};
}
const bldInfo = tile => B.things[tile] || {uk: tile, en: tile, turns: [tile], parts: [[0, 0, 0, tile]], dir: '', solid: true};
const bldLevels = () => Object.keys(B.plan.levels).map(Number).sort((a, b) => a - b);
const bldGrid = (z = B.z) => B.plan.levels[z];

function bldBuild() {
  const d = document.createElement('div'); d.id = 'bld'; d.innerHTML = t('bld.html'); document.body.insertBefore(d, $('#modal'));
  const c = B.cv = $('#bldCv'); B.ctx = c.getContext('2d');
  c.onpointerdown = bldDown; c.onpointermove = bldMove; c.onpointerup = bldUp; c.oncontextmenu = e => e.preventDefault();
  c.onpointerleave = () => { if (!B.drag) { B.hover = null; B.dirty = true; } };
  c.onwheel = e => { e.preventDefault(); const r = c.getBoundingClientRect(); bldZoom(e.deltaY < 0 ? 1.15 : 1 / 1.15, e.clientX - r.left, e.clientY - r.top); };
  new ResizeObserver(bldSize).observe(c);
  $$('#bldTools button').forEach(b => b.onclick = () => bldTool(b.dataset.tool));
  $$('#bldView button').forEach(b => b.onclick = () => bldView(b.dataset.v));
  $('#bldName').onchange = e => bldChange(p => { p.name = e.target.value.trim() || p.name; });
  $('#bldUndo').onclick = () => bldStep(false); $('#bldRedo').onclick = () => bldStep(true);
  $('#bldSave').onclick = () => bldSave().catch(e => bldMsg(e.message, 'bad'));
  $('#bldFile').onclick = bldFileMenu; $('#bldPhoto').onclick = () => phOpen({plan: B.id || ''});
  $('#bldPut').onclick = () => bldPut().catch(e => bldMsg(e.message, 'bad'));
  $('#bldClose').onclick = () => closeBuilding();
  $('#bldAll').onclick = () => bldShowAll();
  $$('#bldWalls [data-w]').forEach(b => b.onclick = () => bldWalls(b.dataset.w));
  $('#bldYard').onchange = e => { B.yard = e.target.checked; B.pic = null; bldPicture(true); };
}
function bldSize() { const c = B.cv, r = c.getBoundingClientRect(), d = window.devicePixelRatio || 1; if (r.width && (c.width !== Math.round(r.width * d) || c.height !== Math.round(r.height * d) || B.cw !== r.width)) { c.width = Math.round(r.width * d); c.height = Math.round(r.height * d); B.cw = r.width; B.ch = r.height; B.dpr = d; B.dirty = true; } }
function bldWalls(w) {   // how much of the walls the picture shows
  const all = ['all', 'near', 'low', 'none']; B.walls = w || all[(all.indexOf(B.walls) + 1) % all.length];
  $$('#bldWalls [data-w]').forEach(b => b.classList.toggle('on', b.dataset.w === B.walls)); bldPicture(true);
}
function bldMsg(text, cls) { $('#bldMsg').innerHTML = `<span class="msg ${cls || ''}">${esc(text)}</span>`; }

// ---- changes: every one is a step back; the server checks the plan after it
function bldBegin() {
  B.undo.push(JSON.stringify(B.plan)); B.redo = [];
  let n = 0; for (let i = B.undo.length - 1; i >= 0; i--) { n += B.undo[i].length; if (n > 6e7 || B.undo.length - i > 200) { B.undo.splice(0, i + 1); break; } }
}
function bldChange(fn) { bldBegin(); fn(B.plan); bldDone(); }
function bldDone() { draftKeep(); B.no++; B.dirty = true; bldState(); clearTimeout(B.wait); B.wait = setTimeout(bldLook, 150); bldPicture(); }
async function bldLook() {
  const no = B.no;
  try {
    const r = await api('plan_look', {plan: B.plan}); if (no !== B.no || !B.on) return;
    bldTake(r.things); B.plan = r.plan; B.check = r.check; B.basement = r.basement; bldState(); B.dirty = true;
  } catch (e) { if (no === B.no) bldMsg(e.message, 'bad'); }
}
function bldStep(redo) {
  const from = redo ? B.redo : B.undo; if (!from.length) return;
  (redo ? B.undo : B.redo).push(JSON.stringify(B.plan)); B.plan = JSON.parse(from.pop());
  B.sel.clear(); B.stair = -1; if (!B.plan.levels[B.z]) B.z = bldLevels()[0];
  $('#bldName').value = B.plan.name; bldTabs(); bldSide(); bldDone();
}
function bldState() {
  $('#bldUndo').disabled = !B.undo.length; $('#bldRedo').disabled = !B.redo.length;
  if (!B.plan.rooms.length) { $('#bldMsg').innerHTML = `<span class="msg">${esc(t('bld.start'))}</span>`; return; }   // nothing is wrong yet
  const c = B.check || {status: 'ok', problems: [], warnings: []}, all = [...c.problems.map(q => ['bad', q]), ...c.warnings.map(q => ['', q])];
  $('#bldMsg').innerHTML = `<i class="st ${c.status}"></i>` + (all.length ? `<span class="msg ${all[0][0]}">${esc(all[0][1])}</span>` + (all.length > 1 ? ` <a id="bldMore">${esc(t('bld.more', all.length - 1))}</a>` : '')
    : `<span class="msg ok">${esc(t(B.basement ? 'bld.okBasement' : 'bld.ok'))}</span>`);
  if ($('#bldMore')) $('#bldMore').onclick = () => modal(`<h3>${esc(t('bld.checkTitle'))}</h3><ul class="infolist">${all.map(q => `<li class="${q[0]}">${esc(q[1])}</li>`).join('')}</ul>`);
}
async function bldServer(what, args) {   // doors, furniture, turning: done by the server
  bldMsg(t('bld.working')); const no = ++B.no;
  try {
    const r = await (what === 'attach' ? api('plan_attach', {plan: B.plan, ...args}) : api('plan_auto', {plan: B.plan, what, ...args})); if (no !== B.no) return false;
    bldBegin(); draftKeep(); bldTake(r.things); B.plan = r.plan; B.check = r.check; B.basement = r.basement; B.sel.clear();
    if (what === 'turn' || what === 'join' || what === 'attach') { B.pic = null; bldFit(); bldTabs(); }
    bldSide(); bldState(); bldPicture(); B.dirty = true; return true;
  } catch (e) { bldMsg(e.message, 'bad'); return false; }
}

// ---- rooms and walls as the server counts them (plans.View)
function bldRoom(x, y, z = B.z) {
  const g = B.plan.levels[z], v = g && g[y] ? g[y][x] : 0;
  return v && B.plan.rooms[v - 1].name !== B_PORCH ? v : null;
}
function bldEdge(x, y, s, z = B.z) {
  const o = s === 'N' ? bldRoom(x, y - 1, z) : bldRoom(x - 1, y, z), r = bldRoom(x, y, z), e = B.plan.edges[`${z},${x},${y},${s}`];
  const kind = e ? e.kind : r !== o ? 'wall' : 'open';
  if (kind === 'open') return e && r !== o ? {kind: 'gap', own: true} : null;
  return r || o || e ? {kind, own: !!e, out: !r || !o} : null;
}
function bldTidy() {   // doors and walls left in the empty after rooms went
  for (const k of Object.keys(B.plan.edges)) {
    const [z, x, y, s] = k.split(','), a = bldGrid(z), at = (i, j) => a && a[j] ? a[j][i] : 0;
    if (!at(+x, +y) && !(s === 'N' ? at(+x, y - 1) : at(x - 1, +y))) delete B.plan.edges[k];
  }
  for (const k of Object.keys(B.plan.floors || {})) { const [z, x, y] = k.split(','); if (!(bldGrid(z)[y] || [])[x]) delete B.plan.floors[k]; }
}
function bldSet(x, y, v) {
  const g = bldGrid(); if (!g[y] || g[y][x] === undefined || g[y][x] === v) return;
  g[y][x] = v; if (B.plan.floors) delete B.plan.floors[`${B.z},${x},${y}`];
  if (!v) { B.plan.things = B.plan.things.filter(q => q.z !== B.z || q.x !== x || q.y !== y); B.sel.clear(); }
}
function bldFill(x, y, v) {
  const g = bldGrid(), was = g[y] && g[y][x]; if (was === undefined || was === v) return;
  const todo = [[x, y]];
  while (todo.length) { const [a, b] = todo.pop(); if (!g[b] || g[b][a] !== was) continue; if (!was && (a === 0 || b === 0 || a === B.plan.w - 1 || b === B.plan.h - 1) && bldLeak(x, y)) return bldMsg(t('bld.fillOpen'), 'bad'); bldSet(a, b, v); for (const [i, j] of Object.values(B_STEP)) todo.push([a + i, b + j]); }
}
function bldLeak(x, y) {   // an empty place that reaches the edge of the sheet is the outside
  const g = bldGrid(), seen = new Set(), todo = [[x, y]];
  while (todo.length) { const [a, b] = todo.pop(), k = a + ',' + b; if (!g[b] || g[b][a] === undefined) return true; if (g[b][a] || seen.has(k)) continue; seen.add(k); for (const [i, j] of Object.values(B_STEP)) todo.push([a + i, b + j]); }
  return false;
}
const bldThingsAt = (x, y) => B.plan.things.flatMap((q, i) => bldInfo(q.tile).parts.some(p => q.x + p[0] === x && q.y + p[1] === y && q.z + p[2] === B.z) ? [i] : []);
const bldSteps = s => [0, 1, 2, 3, 4].map(i => s.dir === 'N' ? [s.x, s.y + i] : [s.x + i, s.y]);
const bldStairAt = (x, y) => B.plan.stairs.findIndex(s => s.z === B.z && bldSteps(s).some(q => q[0] === x && q[1] === y));

// ---- the two views: square <-> pixel
function bldMeta() { return B.pic || {scale: 0.5, h: B.plan.h + 8, m: 4, dw: 128, dh: 64, top: 448}; }
function bldXY(x, y) {
  if (B.view === 'plan') return [B.ox + x * B.k, B.oy + y * B.k];
  const m = bldMeta(), s = m.scale * B.k; return [B.ox + ((x - y) + m.h) * m.dw / 2 * s, B.oy + ((x + y + 2 * m.m) * m.dh / 2 + m.top) * s];
}
function bldAt(px, py) {
  if (B.view === 'plan') return [(px - B.ox) / B.k, (py - B.oy) / B.k];
  const m = bldMeta(), s = m.scale * B.k, u = ((px - B.ox) / s - m.h * m.dw / 2) / (m.dw / 2), v = ((py - B.oy) / s - m.top) / (m.dh / 2) - 2 * m.m;
  return [(u + v) / 2, (v - u) / 2];
}
function bldFit() {
  const W = B.cw || 800, H = B.ch || 600; let [x0, y0, w, h] = [0, 0, B.plan.w, B.plan.h];
  if (w + h > 60) {   // a big sheet: show what is drawn on this level
    const q = []; bldGrid().forEach((r, y) => r.forEach((v, x) => { if (v) q.push([x, y]); }));
    if (q.length) { const m = (f, i) => q.reduce((a, v) => f(a, v[i]), q[0][i]); x0 = m(Math.min, 0); y0 = m(Math.min, 1); w = m(Math.max, 0) - x0 + 1; h = m(Math.max, 1) - y0 + 1; }
  }
  if (B.view === 'plan') { B.k = Math.max(4, Math.min(60, (W - 150) / w, (H - 110) / h)); B.ox = 110 + (W - 130 - w * B.k) / 2 - x0 * B.k; B.oy = (H - 40 - h * B.k) / 2 - y0 * B.k; } else {
    const m = bldMeta(); B.k = 1; const s = m.scale; B.k = Math.max(0.2, Math.min(2, (W - 40) / ((w + h + 4) * m.dw / 2 * s), (H - 40) / (((w + h + 4) * m.dh / 2 + 200) * s)));
    B.ox = B.oy = 0; const a = bldXY(x0 + w / 2, y0 + h / 2); B.ox = W / 2 - a[0]; B.oy = H / 2 + 50 * B.k * s - a[1];
  }
  B.dirty = true;
}
function bldZoom(f, px, py) {
  const [x, y] = bldAt(px, py), k = B.k; B.k = B.view === 'plan' ? Math.max(3, Math.min(120, k * f)) : Math.max(0.08, Math.min(5, k * f));
  const [a, b] = bldXY(x, y); B.ox += px - a; B.oy += py - b; B.dirty = true;
}
function bldView(v) {
  B.view = v; $$('#bldView button').forEach(b => b.classList.toggle('on', b.dataset.v === v)); $('#bldWalls').classList.toggle('hidden', v !== 'game'); bldFit(); if (v === 'game') bldPicture(true);
}
async function bldPicture(now) {
  if (B.view !== 'game') return;
  if (B.asking) { B.again = true; return; }
  B.asking = true;
  try {
    do {
      B.again = false; if (!now) await new Promise(r => setTimeout(r, 60)); now = false;
      const z = B.z, big = B.plan.w + B.plan.h > 90, first = !B.pic, r = await api('plan_picture', {plan: B.plan, level: z, walls: B.walls, ground: B.yard, mod_id: S.project.mod_id || '', id: B.id || '', scale: big ? 0.25 : 0.5});
      const im = new Image(); im.src = 'data:image/jpeg;base64,' + r.jpg; await im.decode();
      if (z === B.z && B.on) { const mid = [B.cw / 2, B.ch / 2], was = bldAt(...mid); B.pic = {...r, im, z}; if (first) bldFit(); else { const [a, b] = bldXY(...was); B.ox += mid[0] - a; B.oy += mid[1] - b; } B.dirty = true; B.plan.things.forEach(q => { if (q.z === z) bldInfo(q.tile).parts.forEach(v => bldWhole(v[3])); }); }
    } while (B.again && B.on);
  } catch (e) { bldMsg(e.message, 'bad'); }
  B.asking = false;
}
async function bldShowAll() {
  modal(t('common.reading'));
  try {
    const r = await api('plan_picture', {plan: B.plan, level: Math.max(...bldLevels()), roof: true, mod_id: S.project.mod_id || '', id: B.id || '', scale: 0.5});
    modal(`<img src="data:image/jpeg;base64,${r.jpg}" alt="">`);
  } catch (e) { modal(`<p class="msg bad">${esc(e.message)}</p>`); }
}

// ---- drawing
function bldGhost(tile, x, y, z) {   // a thing over the picture exactly where the game would draw it
  const m = bldMeta(), s = m.scale * B.k, c = B.ctx; if (z !== B.z) return;
  const i = bldWhole(tile); if (!i.complete || !i.naturalWidth) return;
  const a = bldXY(x, y); c.globalAlpha = 0.85; c.drawImage(i, a[0] - i.naturalWidth / 2 * s, a[1] + m.dh * s - i.naturalHeight * s, i.naturalWidth * s, i.naturalHeight * s); c.globalAlpha = 1;
}
const bldPix = {};
function bldPick(px, py) {   // the thing whose picture is under the pointer, the nearest one first
  if (B.view !== 'game') return -1;
  const m = bldMeta(), s = m.scale * B.k, rows = B.plan.things.flatMap((q, i) => bldInfo(q.tile).parts.filter(v => q.z + v[2] === B.z).map(v => [i, q.x + v[0], q.y + v[1], v[3]]));
  rows.sort((a, b) => b[1] + b[2] - a[1] - a[2] || b[0] - a[0]);
  for (const [i, x, y, tile] of rows) {
    const im = bldImgs[tile + '|whole']; if (!im || !im.complete || !im.naturalWidth) continue;
    const a = bldXY(x, y), u = Math.floor((px - a[0]) / s + im.naturalWidth / 2), v = Math.floor((py - a[1]) / s - m.dh + im.naturalHeight);
    if (u < 0 || v < 0 || u >= im.naturalWidth || v >= im.naturalHeight) continue;
    if (!bldPix[tile]) { const c = document.createElement('canvas'); c.width = im.naturalWidth; c.height = im.naturalHeight; const g = c.getContext('2d', {willReadFrequently: true}); g.drawImage(im, 0, 0); bldPix[tile] = g.getImageData(0, 0, c.width, c.height).data; }
    if (bldPix[tile][(v * im.naturalWidth + u) * 4 + 3] > 60) return i;
  }
  return -1;
}
function bldWhole(tile) { const key = tile + '|whole'; if (!bldImgs[key]) { const i = bldImgs[key] = new Image(); i.onload = () => { B.dirty = true; }; i.src = spriteUrl(tile) + '&whole=1'; } return bldImgs[key]; }
function bldLoop() { if (!B.on) { B.loop = false; return; } if (B.dirty) { B.dirty = false; bldDraw(); } requestAnimationFrame(bldLoop); }
const bldImgs = {};
function bldImg(tile) {
  if (!bldImgs[tile]) { const i = bldImgs[tile] = new Image(); i.onload = () => { B.dirty = true; }; i.src = spriteUrl(tile); }
  const i = bldImgs[tile]; return i.complete && i.naturalWidth ? i : null;
}
function bldPoly(pts, fill, line, w) {
  const c = B.ctx; c.beginPath(); pts.forEach((p, i) => { const q = bldXY(...p); i ? c.lineTo(...q) : c.moveTo(...q); }); c.closePath();
  if (fill) { c.fillStyle = fill; c.fill(); } if (line) { c.strokeStyle = line; c.lineWidth = w || 1; c.stroke(); }
}
const bldBox = (x, y, w, h, fill, line, lw) => bldPoly([[x, y], [x + w, y], [x + w, y + h], [x, y + h]], fill, line, lw);
function bldLine(a, b, col, w, dash) { const c = B.ctx; c.beginPath(); c.moveTo(...bldXY(...a)); c.lineTo(...bldXY(...b)); c.strokeStyle = col; c.lineWidth = w; c.setLineDash(dash || []); c.stroke(); c.setLineDash([]); }
function bldDraw() {
  const c = B.ctx, p = B.plan, W = B.cw, H = B.ch, g = bldGrid(), plan = B.view === 'plan';
  c.setTransform(B.dpr, 0, 0, B.dpr, 0, 0);
  c.fillStyle = '#181a1e'; c.fillRect(0, 0, W, H); c.lineCap = 'butt';
  if (!plan && B.pic) { const s = B.k; c.globalAlpha = B.pic.z === B.z ? 1 : 0.25; c.imageSmoothingEnabled = s * B.dpr < 1; c.drawImage(B.pic.im, B.ox, B.oy, B.pic.im.width * s, B.pic.im.height * s); c.imageSmoothingEnabled = true; c.globalAlpha = 1; }
  if (plan) {
    for (let y = 0; y < p.h; y++) for (let x = 0; x < p.w; x++) if (g[y][x]) {
      const v = g[y][x], porch = p.rooms[v - 1].name === B_PORCH, own = (p.floors || {})[`${B.z},${x},${y}`];
      bldBox(x, y, 1, 1, `hsl(${bHue(v)} ${porch ? 12 : 34}% ${(B.tool === 'room' && v === B.room ? 40 : 28) + (own ? 6 : 0)}%)`);
    }
  }
  const step = plan ? B.k : 40 * B.k;
  if (step > 7) {
    c.globalAlpha = plan ? 0.35 : 0.13;
    for (let x = 0; x <= p.w; x++) bldLine([x, 0], [x, p.h], '#8a93a5', x % 10 ? 0.5 : 1.2);
    for (let y = 0; y <= p.h; y++) bldLine([0, y], [p.w, y], '#8a93a5', y % 10 ? 0.5 : 1.2);
    c.globalAlpha = 1;
  } else bldBox(0, 0, p.w, p.h, null, '#59606d', 1);
  if (plan) bldDrawPlan(c, p, g);
  // marks of the tools: the same in both views
  for (const i of B.sel) { const q = p.things[i]; if (q) for (const v of bldInfo(q.tile).parts) if (q.z + v[2] === B.z) bldBox(q.x + v[0], q.y + v[1], 1, 1, '#3d74e855', '#7fa6ff', 2); }
  if (B.stair >= 0 && p.stairs[B.stair]) bldSteps(p.stairs[B.stair]).forEach(q => bldBox(...q, 1, 1, '#3d74e844', '#7fa6ff', 2));
  if (!plan && B.tool === 'edge') for (let y = 0; y <= p.h; y++) for (let x = 0; x <= p.w; x++) for (const s of 'NW') { const e = bldEdge(x, y, s); if (e && e.kind !== 'wall') bldLine([x, y], s === 'N' ? [x + 1, y] : [x, y + 1], {door: '#ffb35c', window: '#7fd4ff', gap: '#7dff9b'}[e.kind], 3); }
  bldDrawHover(c, p);
}
function bldDrawPlan(c, p, g) {
  const k = B.k, low = p.levels[B.z - 1];
  if (low) for (let y = 0; y <= p.h; y++) for (let x = 0; x <= p.w; x++) {   // walls of the floor below, to draw over them
    if (bldRoom(x, y, B.z - 1) !== bldRoom(x, y - 1, B.z - 1)) bldLine([x, y], [x + 1, y], '#c9a2ff66', 1.5, [4, 4]);
    if (bldRoom(x, y, B.z - 1) !== bldRoom(x - 1, y, B.z - 1)) bldLine([x, y], [x, y + 1], '#c9a2ff66', 1.5, [4, 4]);
  }
  for (const s of p.stairs) {
    const q = bldSteps(s), up = s.dir === 'N' ? [0.5, 0] : [0, 0.5];
    if (s.z === B.z) { q.forEach((v, i) => bldBox(...v, 1, 1, i > 0 && i < 4 ? '#00000066' : '#00000022', '#ffffff55', 1)); bldLine([q[4][0] + 0.5, q[4][1] + 0.5], [q[0][0] + 0.5, q[0][1] + 0.5], '#fff', 2); const a = bldXY(q[0][0] + 0.5, q[0][1] + 0.5); c.beginPath(); c.arc(a[0], a[1], 4, 0, 7); c.fillStyle = '#fff'; c.fill(); }
    if (s.z === B.z - 1) q.slice(1, 4).forEach(v => bldBox(...v, 1, 1, '#000a', '#ffffff33', 1));
  }
  const order = p.things.map((q, i) => i).filter(i => p.things[i].z <= B.z);
  for (const i of order) {
    const q = p.things[i], f = bldInfo(q.tile), ps = f.parts.filter(v => q.z + v[2] === B.z); if (!ps.length) continue;
    const x = Math.min(...ps.map(v => v[0])), y = Math.min(...ps.map(v => v[1])), w = Math.max(...ps.map(v => v[0])) - x + 1, h = Math.max(...ps.map(v => v[1])) - y + 1;
    bldBox(q.x + x + 0.06, q.y + y + 0.06, w - 0.12, h - 0.12, f.solid ? '#0006' : '#0002', '#ffffff30', 1);
    if (k < 9) continue;
    for (const v of ps) { const im = bldImg(v[3]); if (im) { const m = Math.min(k * 0.92 / im.naturalWidth, k * 0.92 / im.naturalHeight), a = bldXY(q.x + v[0] + 0.5, q.y + v[1] + 0.5); c.drawImage(im, a[0] - im.naturalWidth * m / 2, a[1] - im.naturalHeight * m / 2, im.naturalWidth * m, im.naturalHeight * m); } }
    if (f.dir && k > 14) { const d = B_STEP[f.dir], m = [q.x + x + w / 2, q.y + y + h / 2], a = [m[0] + d[0] * (w / 2 - 0.12), m[1] + d[1] * (h / 2 - 0.12)]; bldLine([a[0] - d[1] * 0.18, a[1] - d[0] * 0.18], [a[0] + d[1] * 0.18, a[1] + d[0] * 0.18], '#ffd76e', 2.5); }
  }
  const t1 = Math.max(2, Math.min(7, k * 0.14));
  for (let y = 0; y <= p.h; y++) for (let x = 0; x <= p.w; x++) for (const s of 'NW') {
    const e = bldEdge(x, y, s); if (!e) continue;
    const b = s === 'N' ? [x + 1, y] : [x, y + 1], mid = f => s === 'N' ? [x + f, y] : [x, y + f];
    if (e.kind === 'gap') { bldLine([x, y], b, '#7dff9b', 2, [3, 4]); continue; }
    bldLine([x, y], b, e.out ? '#f2f4f8' : '#c3c9d4', t1);
    if (e.kind === 'door') { bldLine(mid(0.12), mid(0.88), '#181a1e', t1 + 1); bldLine(mid(0.14), mid(0.86), '#ffb35c', Math.max(2, t1 * 0.6)); }
    if (e.kind === 'window') bldLine(mid(0.18), mid(0.82), '#4db8ff', Math.max(2, t1 * 0.6));
  }
  if (k > 9) bldLabels(c, p, g);
}
function bldLabels(c, p, g) {
  const seen = new Set();
  for (let y = 0; y < p.h; y++) for (let x = 0; x < p.w; x++) {
    const v = g[y][x]; if (!v || seen.has(y * p.w + x)) continue;
    const sq = [], todo = [[x, y]]; seen.add(y * p.w + x);
    while (todo.length) { const [a, b] = todo.pop(); sq.push([a, b]); for (const [i, j] of Object.values(B_STEP)) { const n = (b + j) * p.w + a + i; if (g[b + j] && g[b + j][a + i] === v && !seen.has(n)) { seen.add(n); todo.push([a + i, b + j]); } } }
    const mx = sq.reduce((s, q) => s + q[0], 0) / sq.length, my = sq.reduce((s, q) => s + q[1], 0) / sq.length;
    const q = sq.reduce((m, w) => Math.hypot(w[0] - mx, w[1] - my) < Math.hypot(m[0] - mx, m[1] - my) ? w : m), a = bldXY(q[0] + 0.5, q[1] + 0.5);
    c.font = '600 12px Segoe UI'; c.textAlign = 'center'; c.lineWidth = 3; c.strokeStyle = '#000b'; c.fillStyle = '#fff';
    const s = `${bRoomName(p.rooms[v - 1].name)} · ${sq.length}`; c.strokeText(s, a[0], a[1] + 4); c.fillText(s, a[0], a[1] + 4); c.textAlign = 'left';
  }
}
function bldDrawHover(c, p) {
  const h = B.hover, d = B.drag; if (!h) return;
  if (d && d.rect) { const [x, y, w, k] = d.rect; bldBox(x, y, w, k, B.tool === 'room' && B.mode !== 'erase' ? '#7fa6ff44' : B.tool === 'select' || B.tool === 'cut' ? '#7fa6ff22' : '#e8534a44', '#fff', 1.5); const a = bldXY(x + w / 2, y + k / 2); c.font = '600 14px Segoe UI'; c.fillStyle = '#fff'; c.fillText(`${w}×${k}`, a[0] - 14, a[1] + 5); return; }
  if (B.tool === 'part' && B.part) { bldBox(...bldPartBox(h), '#7fa6ff44', '#fff', 1.5); return; }
  if (B.tool === 'edge') { const e = h.edge; bldLine([e[0], e[1]], e[2] === 'N' ? [e[0] + 1, e[1]] : [e[0], e[1] + 1], '#ffe08a', 5); return; }
  if (B.tool === 'stairs') { bldSteps({x: h.x, y: h.y, dir: B.dir}).forEach((q, i) => bldBox(...q, 1, 1, i > 0 && i < 4 ? '#7fa6ff66' : '#7fa6ff22', '#7fa6ff', 1.5)); return; }
  if (B.tool === 'thing' && B.item) {
    const tile = bldPose(h), f = bldInfo(tile), bad = f.parts.some(v => !v[2] && !(bldGrid()[h.y + v[1]] || [])[h.x + v[0]]);
    f.parts.filter(v => !v[2]).forEach(v => bldBox(h.x + v[0], h.y + v[1], 1, 1, bad ? '#e8534a55' : '#3fbf6a55', bad ? '#e8534a' : '#7dff9b', 1.5));
    if (B.view === 'game') return f.parts.forEach(v => bldGhost(v[3], h.x + v[0], h.y + v[1], B.z + v[2]));
    const a = bldXY(h.x + 0.5, h.y + 0.5); f.parts.slice(0, 4).forEach((v, i) => { const im = bldImg(v[3]); if (im) { const m = Math.min(1, 70 / im.naturalHeight); c.globalAlpha = 0.9; c.drawImage(im, a[0] + 26 + i * 44, a[1] - 60, im.naturalWidth * m, im.naturalHeight * m); c.globalAlpha = 1; } }); return;
  }
  if (d && d.move) { if (d.moved && B.view === 'game') for (const i of B.sel) { const q = p.things[i]; bldInfo(q.tile).parts.forEach(v => bldGhost(v[3], q.x + v[0], q.y + v[1], q.z + v[2])); } return; }
  bldBox(h.x, h.y, 1, 1, '#ffffff22', '#fff', 1);
}

// ---- mouse
function bldHover(e) {
  const r = B.cv.getBoundingClientRect(), [fx, fy] = bldAt(e.clientX - r.left, e.clientY - r.top), x = Math.floor(fx), y = Math.floor(fy), a = fx - x, b = fy - y;
  const near = [[b, [x, y, 'N']], [a, [x, y, 'W']], [1 - b, [x, y + 1, 'N']], [1 - a, [x + 1, y, 'W']]].sort((q, w) => q[0] - w[0])[0][1];
  return {x, y, edge: near};
}
function bldPose(h) {   // with "to the wall" the back of a thing looks at the wall beside it
  const q = B.item, dirs = q.dirs || [];
  if (B.auto && dirs.some(Boolean)) for (const [side, face] of [['N', 'S'], ['W', 'E'], ['S', 'N'], ['E', 'W']]) {
    const e = side === 'N' ? bldEdge(h.x, h.y, 'N') : side === 'W' ? bldEdge(h.x, h.y, 'W') : side === 'S' ? bldEdge(h.x, h.y + 1, 'N') : bldEdge(h.x + 1, h.y, 'W');
    if (e && e.kind !== 'gap' && dirs.includes(face)) return q.tiles[dirs.indexOf(face)];
  }
  return q.tiles[B.v % q.tiles.length];
}
const bldRect = (a, b) => [Math.max(0, Math.min(a.x, b.x)), Math.max(0, Math.min(a.y, b.y))].concat([Math.min(B.plan.w - 1, Math.max(a.x, b.x)) - Math.max(0, Math.min(a.x, b.x)) + 1, Math.min(B.plan.h - 1, Math.max(a.y, b.y)) - Math.max(0, Math.min(a.y, b.y)) + 1]);
function bldDown(e) {
  B.cv.setPointerCapture(e.pointerId); const h = B.hover = bldHover(e);
  if (e.button || B.space) { B.drag = {pan: [e.clientX, e.clientY, B.ox, B.oy]}; return; }
  if (B.tool === 'part') { B.drag = null; return void bldPutPart(h); }
  const d = B.drag = {from: h}, inside = h.x >= 0 && h.y >= 0 && h.x < B.plan.w && h.y < B.plan.h;
  if (B.tool === 'room') {
    if (B.mode !== 'erase' && !B.plan.rooms[B.room - 1]) { B.drag = null; return bldMsg(t('bld.needRoom'), 'bad'); }
    if (B.mode === 'fill') { B.drag = null; if (inside) bldChange(() => { bldFill(h.x, h.y, B.room); bldTidy(); }); return bldSide(); }
    if (B.mode === 'brush') { bldBegin(); d.paint = true; bldSet(h.x, h.y, B.room); } else d.rect = bldRect(h, h);
  } else if (B.tool === 'edge') { bldBegin(); d.edges = true; bldPutEdge(h.edge); } else if (B.tool === 'stairs') { B.drag = null; bldPutStairs(h); } else if (B.tool === 'thing') { B.drag = null; bldPutThing(h); } else if (B.tool === 'floor') { bldBegin(); d.paint = true; bldPaintFloor(h); } else if (B.tool === 'clean') d.rect = bldRect(h, h);
  else if (B.tool === 'select' || B.tool === 'look') {
    const box = B.cv.getBoundingClientRect(), pick = bldPick(e.clientX - box.left, e.clientY - box.top);
    const at = pick >= 0 ? [pick] : bldThingsAt(h.x, h.y), st = bldStairAt(h.x, h.y), held = at.find(i => B.sel.has(i));
    if (at.length) {
      if (e.shiftKey) at.slice(-1).forEach(i => B.sel.has(i) ? B.sel.delete(i) : B.sel.add(i));
      else if (held === undefined) B.sel = new Set([at[at.length - 1]]);
      else if (B.sel.size === 1 && at.length > 1) d.next = at[(at.indexOf(held) + at.length - 1) % at.length];   // a click again: the thing under it
      B.stair = -1; d.move = true;
    } else if (st >= 0) { B.sel.clear(); B.stair = st; d.move = true; } else { if (!e.shiftKey) B.sel.clear(); B.stair = -1; d.rect = bldRect(h, h); }
    if (B.tool === 'look') bldTool('select'); else bldSide();
  }
  B.dirty = true;
}
function bldMove(e) {
  const h = bldHover(e), d = B.drag;
  if (d && d.pan) { B.ox = d.pan[2] + e.clientX - d.pan[0]; B.oy = d.pan[3] + e.clientY - d.pan[1]; B.dirty = true; return; }
  const same = B.hover && B.hover.x === h.x && B.hover.y === h.y && String(B.hover.edge) === String(h.edge);
  B.hover = h; if (same) return;
  $('#bldPos').textContent = `${h.x}, ${h.y}`;
  if (d) {
    if (d.rect) d.rect = bldRect(d.from, h);
    if (d.paint) B.tool === 'floor' ? bldPaintFloor(h) : bldSet(h.x, h.y, B.room);
    if (d.edges) bldPutEdge(h.edge);
    if (d.move && (h.x !== d.from.x || h.y !== d.from.y)) {
      if (!d.moved) { bldBegin(); d.moved = true; }
      bldShift(h.x - d.from.x, h.y - d.from.y); d.from = h;
    }
  }
  B.dirty = true;
}
function bldUp() {
  const d = B.drag, h = B.hover; B.drag = null; B.dirty = true; if (!d || d.pan) return;
  if (d.rect) {
    const [x, y, w, k] = d.rect, each = fn => { for (let j = y; j < y + k; j++) for (let i = x; i < x + w; i++) fn(i, j); };
    if (B.tool === 'room') { bldChange(() => { each((i, j) => bldSet(i, j, B.mode === 'erase' ? 0 : B.room)); bldTidy(); }); bldSide(); }
    else if (B.tool === 'clean') bldChange(p => { const hit = q => q[0] >= x && q[0] < x + w && q[1] >= y && q[1] < y + k; p.extra = (p.extra || []).filter(q => q[2] !== B.z || !hit(q)); p.things = p.things.filter(q => q.z !== B.z || !hit([q.x, q.y])); B.sel.clear(); });
    else if (B.tool === 'cut') bldCut(x, y, w, k);
    else if (B.tool === 'select' && (w > 1 || k > 1)) { B.plan.things.forEach((q, i) => { if (q.z === B.z && q.x >= x && q.x < x + w && q.y >= y && q.y < y + k) B.sel.add(i); }); bldSide(); }
  } else if (d.paint || d.edges) { bldTidy(); bldDone(); if (B.tool === 'room') bldSide(); } else if (d.move) { if (d.moved) bldDone(); else if (d.next !== undefined) { B.sel = new Set([d.next]); bldSide(); } }
}

// ---- what the tools do
function bldPutEdge([x, y, s]) {
  if (x < 0 || y < 0 || x > B.plan.w || y > B.plan.h) return;
  const k = `${B.z},${x},${y},${s}`; if (B.kind === 'auto') delete B.plan.edges[k];
  else {
    const a = bldRoom(x, y), b = s === 'N' ? bldRoom(x, y - 1) : bldRoom(x - 1, y); if (!a && !b) return;
    if (B.kind === 'wall' && a !== b && !(B.tiles || {}).wall || B.kind === 'open' && a === b) delete B.plan.edges[k];
    else B.plan.edges[k] = {kind: B.kind, ...((B.tiles || {})[B.kind] ? {[B.kind === 'wall' ? 'wall' : 'tile']: B.tiles[B.kind]} : {})};
  }
  B.dirty = true;
}
async function bldJoin(at) {   // a basement under the house, both one building from now on; at = {x, y, dir} of the stairs or nothing
  if (await bldServer('join', {basement: B.under.name, mod_id: S.project.mod_id || '', ...at})) { B.under = null; bldTool('select'); bldMsg(t('bld.joined'), 'ok'); }
}
function bldPutStairs(h) {
  if (B.under) return bldJoin(B.dir === 'N' ? {x: h.x, y: h.y + 1, dir: 'N'} : {x: h.x + 1, y: h.y, dir: 'W'});
  const s = {x: h.x, y: h.y, z: B.z, dir: B.dir, set: B.set || B.cat.stairs[0]};
  if (bldSteps(s).slice(1).some(([x, y]) => !(bldGrid()[y] || [])[x])) return bldMsg(t('bld.stairsOut'), 'bad');
  bldChange(p => { p.stairs.push(s); if (B.z + 1 !== 0 && !p.levels[B.z + 1]) p.levels[B.z + 1] = p.levels[B.z].map(r => r.slice()); }); bldTabs(); bldSide();
}
function bldPutThing(h) {
  if (!B.item) return bldMsg(t('bld.needThing'), 'bad');
  if (!(bldGrid()[h.y] || [])[h.x]) return bldMsg(t('bld.thingOut'), 'bad');
  bldChange(p => p.things.push({x: h.x, y: h.y, z: B.z, tile: bldPose(h)}));
}
function bldPaintFloor(h) {
  if (!(bldGrid()[h.y] || [])[h.x]) return; const k = `${B.z},${h.x},${h.y}`; B.plan.floors = B.plan.floors || {};
  if (B.floor) B.plan.floors[k] = B.floor; else delete B.plan.floors[k];
  B.dirty = true;
}
function bldShift(dx, dy) {
  for (const i of B.sel) { const q = B.plan.things[i]; q.x += dx; q.y += dy; }
  if (B.stair >= 0) { const s = B.plan.stairs[B.stair]; s.x += dx; s.y += dy; }
}
function bldTurn() {
  if (B.tool === 'thing' && B.item) { B.auto = false; if ($('#bldAuto')) $('#bldAuto').checked = false; B.v = (B.v + 1) % B.item.tiles.length; bldThingNow(); B.dirty = true; return; }
  if (B.tool === 'part') { B.part.turns = (B.part.turns + 1) % 4; B.dirty = true; return; }
  if (B.tool === 'stairs') { B.dir = B.dir === 'N' ? 'W' : 'N'; bldSide(); B.dirty = true; return; }
  if (B.stair >= 0) return bldChange(p => { const s = p.stairs[B.stair]; s.dir = s.dir === 'N' ? 'W' : 'N'; });
  if (B.sel.size) bldChange(p => { for (const i of B.sel) { const q = p.things[i], f = bldInfo(q.tile), n = f.turns.indexOf(q.tile); q.tile = f.turns[(n + 1) % f.turns.length]; } });
}
function bldDelete() {
  if (B.stair >= 0) bldChange(p => p.stairs.splice(B.stair, 1)); else if (B.sel.size) bldChange(p => { p.things = p.things.filter((q, i) => !B.sel.has(i)); });
  B.sel.clear(); B.stair = -1; bldSide();
}
function bldCopy() {
  if (!B.sel.size) return;
  bldChange(p => { const n = p.things.length; [...B.sel].forEach(i => p.things.push({...p.things[i], x: p.things[i].x + 1, y: p.things[i].y + 1})); B.sel = new Set(p.things.slice(n).map((q, i) => n + i)); }); bldSide();
}
function bldGrow(n, w, s, e) {   // rows and columns added (or taken away) on the sides of the sheet
  const p = B.plan, W = p.w + w + e, H = p.h + n + s; if (W < 1 || H < 1 || W > B.cat.max || H > B.cat.max) return;
  const lost = Object.values(p.levels).some(g => g.some((r, y) => r.some((v, x) => v && (x + w < 0 || y + n < 0 || x + w >= W || y + n >= H))));
  if (lost) return bldMsg(t('bld.growLost'), 'bad');
  bldChange(() => {
    for (const z in p.levels) { const g = p.levels[z]; p.levels[z] = Array.from({length: H}, (_, y) => Array.from({length: W}, (_, x) => (g[y - n] || [])[x - w] || 0)); }
    const move = o => Object.fromEntries(Object.entries(o || {}).map(([k, v]) => { const [z, x, y, q] = k.split(','); return [`${z},${+x + w},${+y + n}` + (q ? ',' + q : ''), v]; }));
    p.edges = move(p.edges); if (p.floors) p.floors = move(p.floors);
    [...p.things, ...p.stairs].forEach(q => { q.x += w; q.y += n; });
    [...(p.extra || []), ...(p.old_roof || [])].forEach(q => { q[0] += w; q[1] += n; }); p.w = W; p.h = H;
    p.off = [(p.off || [0, 0])[0] + w, (p.off || [0, 0])[1] + n]; if ((p.from || {}).map) p.from.map = [p.from.map[0] - w, p.from.map[1] - n];
  });
  bldFit(); bldSide();
}

// ---- floors of the building
function bldTabs() {
  const zs = bldLevels().reverse(), name = z => z < 0 ? t('bld.under', -z) : t('bld.floor', z + 1);
  $('#bldLevels').innerHTML = `<button data-add="1" title="${esc(t('bld.addUp'))}">${esc(t('bld.moreUp'))}</button>` + zs.map(z => `<button data-z="${z}" class="${z === B.z ? 'on' : ''}">${esc(name(z))}</button>`).join('')
    + `<button data-add="-1" title="${esc(t('bld.addDown'))}">${esc(t('bld.moreDown'))}</button>`;
  $$('#bldLevels [data-z]').forEach(b => b.onclick = () => { B.z = +b.dataset.z; B.sel.clear(); B.stair = -1; if (B.plan.w + B.plan.h > 60) bldFit(); bldTabs(); bldSide(); bldPicture(true); B.dirty = true; });
  $$('#bldLevels [data-add]').forEach(b => b.onclick = () => bldAddLevel(+b.dataset.add));
}
function bldAddLevel(d) {
  const zs = bldLevels(), from = d > 0 ? zs[zs.length - 1] : zs[0], z = from + d;
  if (z < B.cat.levels[0] || z > B.cat.levels[1]) return;
  modal(t('bld.levelDlg', z < 0 ? t('bld.under', -z) : t('bld.floor', z + 1)));
  $$('#modal [data-how]').forEach(b => b.onclick = () => {
    const how = b.dataset.how; closeModal();
    bldChange(p => {
      p.levels[z] = p.levels[from].map(r => how === 'empty' ? r.map(() => 0) : r.slice()); if (how === 'empty') return;
      for (const [k, e] of Object.entries(p.edges)) if (k.startsWith(from + ',') && !(e.kind === 'door' && bldEdgeOut(k)) && !(z < 0 && e.kind === 'window')) p.edges[z + k.slice(String(from).length)] = {...e};
      if (how === 'all') { p.things.push(...p.things.filter(q => q.z === from).map(q => ({...q, z}))); if (p.extra) p.extra.push(...p.extra.filter(q => q[2] === from).map(q => [q[0], q[1], z, q[3]])); }
    });
    B.z = z; bldTabs(); bldSide(); bldPicture(true);
  });
}
function bldEdgeOut(k) { const [z, x, y, s] = k.split(','), e = bldEdge(+x, +y, s, +z); return !e || e.out; }
function bldDropLevel() {
  const zs = bldLevels(); if (zs.length < 2 || !confirm(t('bld.dropLevelAsk'))) return;
  bldChange(p => {
    delete p.levels[B.z]; const z = B.z;
    for (const o of [p.edges, p.floors || {}]) for (const k of Object.keys(o)) if (k.startsWith(z + ',')) delete o[k];
    p.things = p.things.filter(q => q.z !== z); p.stairs = p.stairs.filter(q => q.z !== z); if (p.extra) p.extra = p.extra.filter(q => q[2] !== z);
  });
  B.z = zs.find(z => z !== B.z && Math.abs(z - B.z) === 1) ?? bldLevels()[0]; B.sel.clear(); bldTabs(); bldSide(); bldPicture(true);
}

// ---- the panel on the right
function bldTool(k) { B.tool = k; if (k !== 'select') { B.sel.clear(); B.stair = -1; } bldSide(); B.dirty = true; }
const bldPicBtn = (id, label, tile) => `<button class="bldpic" id="${id}">${tile ? `<img src="${spriteUrl(tile)}">` : ''}<span>${esc(label)}</span></button>`;
function bldTiles(title, tiles, cur, done, first) {   // choose one of the pictures; first = the text of "as usual"
  modal(`<h3>${esc(title)}</h3><div class="tilepick big">${first ? `<button data-i="-1" class="${cur ? '' : 'on'}"><small>${esc(first)}</small></button>` : ''}${tiles.map((q, i) => `<button data-i="${i}" class="${q === cur ? 'on' : ''}" title="${esc(q)}"><img loading="lazy" src="${spriteUrl(q)}"></button>`).join('')}</div>`);
  $$('#modal .tilepick button').forEach(b => b.onclick = () => { closeModal(); done(tiles[+b.dataset.i] || ''); });
}
function bldSide() {
  $$('#bldTools button').forEach(b => b.classList.toggle('on', b.dataset.tool === B.tool));
  const box = $('#bldSide'), same = box.dataset.tool === B.tool, top = same ? box.scrollTop : 0; $('#bldHint').textContent = t(`bld.hint.${B.tool}`);
  if (same && B.tool === 'thing' && $('#bldPick')) return bldThingNow();   // the search and the list stay as they are
  box.dataset.tool = B.tool;
  ({select: bldSideSelect, room: bldSideRoom, edge: bldSideEdge, stairs: bldSideStairs, thing: bldSideThing, floor: bldSideFloor, clean: bldSideClean, look: bldSideLook, part: bldSidePart, cut: bldSideCut})[B.tool](box);
  box.scrollTop = top;
}
function bldSideSelect(box) {
  if (B.sel.size || B.stair >= 0) {
    const q = B.sel.size === 1 ? B.plan.things[[...B.sel][0]] : null, f = q && bldInfo(q.tile);
    box.innerHTML = t('bld.sel', B.stair >= 0 ? t('bld.stairs') : q ? esc(nm(f)) : t('bld.selMany', B.sel.size), f ? f.parts.slice(0, 6).map(v => `<img src="${spriteUrl(v[3])}">`).join('') : '');
    $('#bsTurn').onclick = bldTurn; $('#bsCopy').onclick = bldCopy; $('#bsDel').onclick = bldDelete; $('#bsCopy').disabled = B.stair >= 0; return;
  }
  const p = B.plan, n = p.things.filter(q => q.z === B.z).length;
  box.innerHTML = t('bld.none', p.w, p.h, n);
  box.querySelectorAll('[data-grow]').forEach(b => b.onclick = () => bldGrow(...b.dataset.grow.split(',').map(Number)));
  $('#bnOpen').onclick = () => bldServer('openings', {z: B.z});
  $('#bnFurn').onclick = () => bldServer('furniture', {z: B.z, seed: B.seed = (B.seed || 0) + 1});
  $('#bnBare').onclick = () => bldChange(q => { q.things = q.things.filter(v => v.z !== B.z); });
  $('#bnTurn').onclick = () => bldServer('turn', {}); $('#bnCut').onclick = () => bldTool('cut'); $('#bnPart').onclick = () => bldParts().catch(e => bldMsg(e.message, 'bad'));
  $('#bnDrop').onclick = bldDropLevel; $('#bnDrop').disabled = bldLevels().length < 2;
}
function bldRoomOptions(cur) {
  const rows = B.cat.rooms, opt = r => `<option value="${esc(r.id)}" ${r.id === cur ? 'selected' : ''}>${esc(nm(r) === r.id ? r.id : `${nm(r)} (${r.id})`)}</option>`;
  const top = rows.slice(0, 24), rest = rows.slice(24).sort((a, b) => nm(a).localeCompare(nm(b), LOCALE));
  return (cur && !rows.some(r => r.id === cur) ? `<option selected>${esc(cur)}</option>` : '') + `<optgroup label="${esc(t('bld.common'))}">${top.map(opt).join('')}</optgroup><optgroup label="${esc(t('bld.rest'))}">${rest.map(opt).join('')}</optgroup>`;
}
function bldSideRoom(box) {
  const p = B.plan, count = {}; bldGrid().forEach(r => r.forEach(v => { count[v] = (count[v] || 0) + 1; }));
  if (B.room > p.rooms.length) B.room = Math.max(1, p.rooms.length);
  const r = p.rooms[B.room - 1];
  box.innerHTML = t('bld.rooms', p.rooms.map((q, i) => `<button data-r="${i + 1}" class="${i + 1 === B.room ? 'on' : ''}"><i class="chip" style="background:hsl(${bHue(i + 1)} 40% 45%)"></i>${esc(bRoomName(q.name))}<small>${count[i + 1] || ''}</small></button>`).join(''),
    `<option value="">${esc(t('bld.addRoom'))}</option>` + bldRoomOptions())
    + (r ? t('bld.room', bldRoomOptions(r.name)) + `<div class="row">${bldPicBtn('brFloor', t('bld.floorOf'), r.floor)}${bldPicBtn('brWall', t('bld.wallOf'), r.wall)}</div>` + t('bld.roomDo') : '');
  box.querySelectorAll('[data-mode]').forEach(b => { b.classList.toggle('on', b.dataset.mode === B.mode); b.onclick = () => { B.mode = b.dataset.mode; bldSide(); }; });
  box.querySelectorAll('[data-r]').forEach(b => b.onclick = () => { B.room = +b.dataset.r; if (B.mode === 'erase') B.mode = 'rect'; bldSide(); B.dirty = true; });
  const quick = (B.basement ? ['hall', 'bedroom', 'kitchen', 'bathroom', 'storageunit', 'laundry'] : ['livingroom', 'kitchen', 'bedroom', 'bathroom', 'hall', 'garage'])
    .filter(id => B.cat.rooms.some(q => q.id === id) && !p.rooms.some(q => q.name === id));
  $('#brAdd').insertAdjacentHTML('beforebegin', quick.length ? `<div class="chips quick">${quick.map(id => `<button data-quick="${id}">+ ${esc(bRoomName(id))}</button>`).join('')}</div>` : '');
  box.querySelectorAll('[data-quick]').forEach(b => b.onclick = () => { $('#brAdd').value = b.dataset.quick; $('#brAdd').onchange({target: $('#brAdd')}); });
  $('#brAdd').onchange = e => { const q = B.cat.rooms.find(v => v.id === e.target.value); bldChange(() => p.rooms.push({name: q.id, floor: q.floor, wall: q.wall})); B.room = B.plan.rooms.length; if (B.mode === 'erase') B.mode = 'rect'; bldSide(); };
  if (!r) return;
  $('#brName').onchange = e => { const v = e.target.value; bldChange(q => { q.rooms[B.room - 1].name = v; }); bldSide(); };
  $('#brFloor').onclick = () => floorDialog(v => { bldChange(q => { q.rooms[B.room - 1].floor = v; }); bldSide(); });
  $('#brWall').onclick = () => bldTiles(t('bld.wallOf'), B.cat.inner.concat(B.cat.outer), r.wall, v => { bldChange(q => { q.rooms[B.room - 1].wall = v; }); bldSide(); });
  $('#brFurn').onclick = () => bldServer('furniture', {room: B.room - 1, z: B.z, seed: B.seed = (B.seed || 0) + 1});
  $('#brBare').onclick = () => bldChange(q => { q.things = q.things.filter(v => v.z !== B.z || (bldGrid()[v.y] || [])[v.x] !== B.room); });
  $('#brDel').onclick = () => {
    if (!confirm(t('bld.delRoomAsk', bRoomName(r.name)))) return; const n = B.room;
    bldChange(q => {
      q.things = q.things.filter(v => !q.levels[v.z] || (q.levels[v.z][v.y] || [])[v.x] !== n); q.rooms.splice(n - 1, 1);
      for (const z in q.levels) q.levels[z] = q.levels[z].map(row => row.map(v => v === n ? 0 : v > n ? v - 1 : v));
      const at = B.z; for (const z of bldLevels()) { B.z = z; } B.z = at; bldTidy();
    }); bldSide();
  };
}
function bldSideEdge(box) {
  B.tiles = B.tiles || {}; const list = {door: B.cat.doors, window: B.cat.windows, wall: B.cat.inner.concat(B.cat.outer)}[B.kind];
  box.innerHTML = t('bld.edge') + (list ? bldPicBtn('beTile', B.tiles[B.kind] ? t('bld.tileThis') : t('bld.tileStyle'), B.tiles[B.kind]) : '') + t('bld.edgeAuto');
  box.querySelectorAll('[data-kind]').forEach(b => { b.classList.toggle('on', b.dataset.kind === B.kind); b.onclick = () => { B.kind = b.dataset.kind; bldSide(); }; });
  if (list) $('#beTile').onclick = () => bldTiles(t(`bld.kind.${B.kind}`), list, B.tiles[B.kind], v => { B.tiles[B.kind] = v; bldSide(); }, t('bld.tileStyle'));
  $('#beAuto').onclick = () => bldServer('openings', {z: B.z});
}
function bldSideStairs(box) {
  B.set = B.set || B.cat.stairs[0]; box.innerHTML = t('bld.stairsForm') + bldPicBtn('btSet', t('bld.stairsSet'), B.set);
  box.querySelectorAll('[data-dir]').forEach(b => { b.classList.toggle('on', b.dataset.dir === B.dir); b.onclick = () => { B.dir = b.dataset.dir; bldSide(); }; });
  $('#btSet').onclick = () => bldTiles(t('bld.stairsSet'), B.cat.stairs, B.set, v => { B.set = v; bldSide(); });
  if (B.z !== 0 || B.basement) { B.under = null; return; }
  box.insertAdjacentHTML('beforeend', B.under ? t('bld.underNow', esc(nm(B.under))) : t('bld.underAdd'));
  if (B.under) { $('#buAuto').onclick = () => bldJoin({}); $('#buNo').onclick = () => { B.under = null; bldSide(); }; $('#bldHint').textContent = t('bld.hint.under'); } else $('#buPick').onclick = bldPickUnder;
}
function bldPickUnder() {   // a basement or bunker of the list, by name and size
  const all = (S.catalog || []).filter(i => i.levels), row = i => `<button data-n="${esc(i.name)}"><b>${esc(i.title)}</b><small>${i.width}×${i.height} · ${esc(t('bld.deep', i.levels))}</small></button>`;
  modal(`<h3>${esc(t('bld.underTitle'))}</h3><input id="buFind" placeholder="${esc(t('bld.find'))}"><div id="buList" class="col"></div>`);
  const show = () => {
    const f = $('#buFind').value.trim().toLowerCase(), hit = all.filter(i => !f || (i.title + ' ' + i.name).toLowerCase().includes(f)), by = {};
    hit.forEach(i => (by[i.group_label || i.group] = by[i.group_label || i.group] || []).push(i));
    $('#buList').innerHTML = Object.entries(by).map(([k, v]) => `<b>${esc(k)}</b>${v.map(row).join('')}`).join('');
    $$('#buList [data-n]').forEach(b => b.onclick = () => { const i = all.find(q => q.name === b.dataset.n); closeModal(); B.under = {name: i.name, uk: i.title, en: i.title}; B.dir = i.stairDir === 'W' ? 'W' : 'N'; bldSide(); });
  };
  $('#buFind').oninput = show; show();
}
function bldSideThing(box) {
  box.innerHTML = t('bld.thingForm'); $('#bldAuto').checked = B.auto; $('#bldAuto').onchange = e => { B.auto = e.target.checked; };
  const cats = [...S.decorCats].sort((a, b) => (b.id === 'furniture') - (a.id === 'furniture'));
  pagedPicker($('#bldPick'), 'decor', q => { B.item = q; B.v = 0; q.tiles.forEach((k, i) => { B.things[k] = {uk: q.uk, en: q.en, turns: q.tiles, parts: q.parts[i], dir: q.dirs[i], solid: true}; }); bldThingNow(); }, cats);
  bldThingNow();
}
function bldThingNow() {
  const q = B.item; $('#bldNow').innerHTML = q ? `<b>${esc(nm(q))}</b>${q.tiles.length > 1 ? `<button id="bldNext" title="R">↻ ${B.v + 1}/${q.tiles.length}</button>` : ''}` : esc(t('bld.needThing'));
  if ($('#bldNext')) $('#bldNext').onclick = bldTurn;
}
function bldSideFloor(box) {
  box.innerHTML = bldPicBtn('bfTile', B.floor ? t('bld.tileThis') : t('bld.floorRoom'), B.floor) + t('bld.floorForm');
  $('#bfTile').onclick = () => floorDialog(v => { B.floor = v; bldSide(); }); $('#bfRoom').onclick = () => { B.floor = ''; bldSide(); };
}
function bldSideClean(box) { box.innerHTML = t('bld.cleanForm'); }
function bldSideLook(box) {
  const p = B.plan, st = p.style, r = p.roof, types = B.cat.types.concat(p.old_roof ? ['keep'] : []);
  box.innerHTML = t('bld.roof', types.map(k => `<option value="${k}" ${k === r.type ? 'selected' : ''}>${esc(t(`bld.roofs.${k}`))}</option>`).join(''))
    + bldPicBtn('blSheet', t('bld.roofTile'), r.type === 'flat' ? r.flat : r.sheet + '_3') + t('bld.style')
    + ['outer', 'door_out', 'door_in', 'window'].map(k => bldPicBtn('bl_' + k, t(`bld.styles.${k}`), st[k])).join('');
  $('#blType').onchange = e => { const v = e.target.value; bldChange(q => { q.roof.type = v; }); bldSide(); };
  $('#blSide').value = r.side; $('#blSide').parentElement.classList.toggle('hidden', r.type !== 'shed'); $('#blSide').onchange = e => { const v = e.target.value; bldChange(q => { q.roof.side = v; }); };
  $('#blRidge').value = r.ridge; $('#blRidge').parentElement.classList.toggle('hidden', r.type !== 'gable'); $('#blRidge').onchange = e => { const v = e.target.value; bldChange(q => { q.roof.ridge = v; }); };
  $('#blSheet').onclick = () => r.type === 'flat' ? bldTiles(t('bld.roofTile'), B.cat.flat, r.flat, v => { bldChange(q => { q.roof.flat = v; }); bldSide(); })
    : bldTiles(t('bld.roofTile'), B.cat.roofs.map(q => q + '_3'), r.sheet + '_3', v => { bldChange(q => { q.roof.sheet = v.replace(/_3$/, ''); }); bldSide(); });
  $('#blAll').onclick = bldShowAll;
  for (const [k, list] of [['outer', B.cat.outer], ['door_out', B.cat.doors], ['door_in', B.cat.doors], ['window', B.cat.windows]]) $('#bl_' + k).onclick = () => bldTiles(t(`bld.styles.${k}`), list, st[k], v => { bldChange(q => { q.style[k] = v; }); bldSide(); });
}

// ---- keys (this listener comes before the map's)
addEventListener('keydown', e => {
  if (!B.on) return;
  if ($('#ask')?.open) return;
  if (modalOn()) { if (e.key === 'Escape') { closeModal(); e.stopImmediatePropagation(); } return; }
  e.stopImmediatePropagation();
  if (/^(INPUT|SELECT|TEXTAREA)$/.test(e.target.tagName)) return;
  const ctrl = e.ctrlKey || e.metaKey, move = {ArrowUp: [0, -1], ArrowDown: [0, 1], ArrowLeft: [-1, 0], ArrowRight: [1, 0]}[e.key];
  if (ctrl && (e.code === 'KeyZ' || e.code === 'KeyY')) bldStep(e.code === 'KeyY' || e.shiftKey);
  else if (ctrl && e.code === 'KeyD') bldCopy(); else if (ctrl && e.code === 'KeyS') $('#bldSave').click();
  else if (ctrl) return; else if (e.code === 'KeyR') bldTurn(); else if (e.code === 'KeyH') bldWalls(); else if (e.key === 'Delete' || e.key === 'Backspace') bldDelete();
  else if (e.code === 'Space') B.space = true;
  else if (move && (B.sel.size || B.stair >= 0)) bldChange(() => bldShift(...move));
  else if (e.key === 'Escape') { if (B.sel.size || B.stair >= 0) { B.sel.clear(); B.stair = -1; bldSide(); } else bldTool('select'); } else if (B_KEYS[e.code]) bldTool(B_KEYS[e.code]);
  else return;
  B.dirty = true; e.preventDefault();
});
addEventListener('keyup', e => { if (e.code === 'Space') B.space = false; });
addEventListener('beforeunload', e => { if (B.on && JSON.stringify(B.plan) !== B.saved) { e.preventDefault(); e.returnValue = ''; } });

// ---- keeping it in the project and putting it on the map
async function bldSave() {
  if (!(await ensureProject())) return null;
  bldMsg(t('bld.saving'));
  const sent = JSON.stringify(B.plan);   // what is changed while it is being written is not saved yet
  const r = await api('plan_save', {mod_id: S.project.mod_id, plan: B.plan, id: B.id});
  B.id = r.result.plan.id; B.check = r.result.check; B.saved = sent; draftDrop(B.mod); B.mod = S.project.mod_id; draftKeep(); S.catalog = null; setProject(r.project); loadProjects(S.project.mod_id); loadCatalog();
  bldState(); bldMsg(t('bld.saved'), 'ok'); return r.result.plan;
}
async function bldPut() {
  const r = await bldSave(); if (!r) return;
  if (r.draft) return bldState();
  const from = B.plan.from || {}, here = r.kind === 'house' ? from.map : (from.place || []).slice(1); if (!closeBuilding()) return;
  if (planUses(r).length) { tab('project'); return msg(t('bld.updated', esc(r.name)), 'ok'); }
  if (here && here.length) return planReplaceAsk(r, here);
  putPlan(r);
}
const planUses = r => { const p = S.project, n = `we_${p.mod_id}_${r.id}`.replace(/-/g, '_'); return [...(p.moved || []).filter(m => m.source && m.source.plan === r.id), ...(p.placements || []).filter(q => q.basement === n)]; };
async function putPlan(r) {   // a house goes where houses go, a basement where basements go
  if (r.kind === 'basement') {
    await loadCatalog(); const i = S.catalog.find(q => q.own === r.id && q.mod === S.project.mod_id); if (i) startPlacing(i); return;
  }
  startMoving({bbox: [0, 0, r.w, r.h], type: r.type}, 0, 0);
  Object.assign(S.moving, {m: 1, source: {plan: r.id}, title: `${r.name} ${r.w}×${r.h}`});
  $('#placingName').textContent = t('move.prefix') + S.moving.title; tab('object');
}
function planReplaceAsk(r, [x, y]) {
  modal(t('bld.where', esc(r.name)));
  $('#bwHere').onclick = async () => {
    $('#modal .body').innerHTML = t('move.doing');
    try {
      const q = await api('plan_replace', {mod_id: S.project.mod_id, id: r.id}); closeModal();
      setProject(q.project); loadProjects(S.project.mod_id); goTo(x + r.w / 2, y + r.h / 2, 8); tab('project'); msg(t('bld.replaced', esc(r.name)), 'ok');
    } catch (e) { modal(`<p class="msg bad">${esc(e.message)}</p>`); }
  };
  $('#bwNew').onclick = () => { closeModal(); putPlan(r); };
}
async function newBuilding(kind) {
  const got = await api('plan_new', kind === 'house' ? {name: t('bld.nameHouse'), w: 16, h: 14, level: 0} : {name: t('bld.nameBunker'), w: 20, h: 16, level: -1});
  await openBuilding(got);
}
// ---- buildings drawn by the program: by a purpose, blocks of flats, ready ones
async function bldReady(how = 'design') {
  const c = S.planReady || (S.planReady = await api('plan_ready')), L = {design: S.bldLast || {}, flats: {}, ready: {}};
  const opt = (rows, cur) => rows.map(q => `<option value="${esc(q.id)}" ${q.id === cur ? 'selected' : ''}>${esc(nm(q))}</option>`).join(''), said = (k, ids) => ids.map(id => ({id, uk: t(`gen.${k}.${id}`), en: t(`gen.${k}.${id}`)}));
  const styles = [{id: '', uk: t('gen.any'), en: t('gen.any')}, ...said('style', c.styles)], cats = [...new Set(c.ready.map(q => q.cat))];
  modal(t('gen.form', opt(c.kinds), opt(said('shape', c.shapes)), opt(styles), opt(said('layout', c.layouts)), opt(styles.slice(1), 'brick'),
    cats.map(k => { const rows = c.ready.filter(q => q.cat === k); return `<optgroup label="${esc(LANG === 'en' ? rows[0].cat_en : rows[0].cat_uk)}">${opt(rows)}</optgroup>`; }).join(''), c.side, c.floors, c.basements));
  const box = $('#modal .gen'), el = n => box.querySelector(`[name="${n}"]`), pic = box.querySelector('img'), say = box.querySelector('.where'), go = $('#gnOpen'); let seed = 1, no = 0, got = null, wait;
  const take = () => { const v = {}; box.querySelectorAll(`[data-how="${how}"] [name]`).forEach(q => { v[q.dataset.as || q.name] = q.type === 'checkbox' ? q.checked : q.type === 'number' ? +q.value : q.value; }); return {how, ...v, seed}; };
  const draw = async () => {
    const mine = ++no; go.disabled = true; got = null; say.className = 'where'; say.textContent = t('gen.drawing');
    try {
      const r = await api('plan_make', take()); if (mine !== no || !box.isConnected) return;
      const p = r.plan, zs = Object.keys(p.levels).map(Number); got = r; go.disabled = false;
      say.textContent = t('gen.size', p.w, p.h, zs.filter(z => z >= 0).length, zs.filter(z => z < 0).length, p.things.length);
      const q = await api('plan_picture', {plan: p, level: Math.max(...zs), roof: true, scale: p.w + p.h > 60 ? 0.25 : 0.5, ground: false}); if (mine === no) { pic.src = 'data:image/jpeg;base64,' + q.jpg; pic.hidden = false; }
    } catch (e) { if (mine === no) { say.className = 'where msg bad'; say.textContent = e.message; pic.hidden = true; } }
  };
  const later = () => { clearTimeout(wait); wait = setTimeout(draw, 350); };
  const turn = k => { how = k; box.querySelectorAll('[data-how]').forEach(q => { q.hidden = q.dataset.how !== k; }); box.querySelectorAll('[data-go]').forEach(q => { q.classList.toggle('on', q.dataset.go === k); q.setAttribute('aria-pressed', q.dataset.go === k); }); about(); draw(); };
  const about = () => { const q = c.ready.find(v => v.id === el('id').value); box.querySelector('.about').textContent = LANG === 'en' ? q.about_en : q.about_uk; };
  box.querySelectorAll('[data-go]').forEach(b => b.onclick = () => turn(b.dataset.go));
  box.oninput = () => { about(); later(); };
  $('#gnOther').onclick = () => { seed++; draw(); };
  go.onclick = async () => { const r = got; closeModal(); await openBuilding(r); B.saved = ''; draftKeep(); bldState(); };
  turn(how);
}
async function bldParts() {   // a ready part goes to the building where the person clicks
  const c = S.planReady || (S.planReady = await api('plan_ready'));
  modal(t('gen.parts', c.parts.map((q, i) => `<button class="item" data-i="${i}"><div class="t">${esc(nm(q))}</div><div class="s">${q.w}×${q.h}${q.floors > 1 ? ' · ' + t('bld.levels', q.floors) : ''}</div></button>`).join('')));
  $$('#modal [data-i]').forEach(b => b.onclick = () => { const q = c.parts[+b.dataset.i]; closeModal(); B.part = {id: q.id, w: q.w, h: q.h, turns: 0, name: nm(q)}; bldTool('part'); });
}
const bldPartBox = h => { const q = B.part, odd = q.turns % 2, w = odd ? q.h : q.w, k = odd ? q.w : q.h; return [h.x - (w >> 1), h.y - (k >> 1), w, k]; };
async function bldPutPart(h) {
  const [x, y] = bldPartBox(h);
  if (await bldServer('attach', {x, y, z: Math.max(0, B.z), id: B.part.id, turns: B.part.turns})) bldTool('select');
}
function bldSideCut(box) { box.innerHTML = t('gen.cutSide', esc(B.plan.name)); $('#bcNo').onclick = () => bldTool('select'); }
async function bldCut(x, y, w, h) {
  const name = $('#bcName') ? $('#bcName').value : ''; bldMsg(t('bld.working'));
  try { await api('plan_cut', {plan: B.plan, x, y, w, h, name}); bldTool('select'); bldState(); bldMsg(t('gen.cutDone', w, h), 'ok'); } catch (e) { bldMsg(e.message, 'bad'); }
}
function bldSidePart(box) {
  box.innerHTML = t('gen.partSide', esc(B.part.name));
  $('#bpTurn').onclick = () => { B.part.turns = (B.part.turns + 1) % 4; B.dirty = true; }; $('#bpNo').onclick = () => bldTool('select');
}
async function editGameBuilding(args) {
  modal(t('bld.opening'));
  try { const got = await api('plan_from', {...args, mod_id: S.project.mod_id || null}); closeModal(); await openBuilding(got, got.id); } catch (e) { modal(`<p class="msg bad">${esc(e.message)}</p>`); }
}
async function editPlan(id) { await openBuilding(await api(`plan_get?mod_id=${encodeURIComponent(S.project.mod_id)}&id=${id}`), id); }
const bldLost = notes => notes && notes.length ? t('bld.lost', notes.map(q => `<li>${esc(q)}</li>`).join('')) : '';
function bldFileMenu() {   // the building of the sheet to a file or to the library
  modal(t('bld.fileMenu', B.basement ? '' : 'disabled'));
  $$('#modal [data-kind]').forEach(b => b.onclick = async () => {
    const plan = {...B.plan, name: $('#bldName').value || B.plan.name}, box = $('#bfOut');
    $$('#modal [data-kind]').forEach(q => q.disabled = true); box.textContent = t('bld.writing');
    try {
      const r = b.dataset.kind === 'library' ? await api('plan_library_add', {plan}) : await api('plan_export', {plan, kind: b.dataset.kind});
      box.innerHTML = (b.dataset.kind === 'library' ? t('bld.inLibrary') : t('bld.written', esc(r.file))) + bldLost(r.notes);
      const q = $('#bfShow'); if (q) q.onclick = () => api('plan_files_show', {what: 'exports'}).catch(e => alert(e.message));
    } catch (e) { box.innerHTML = `<p class="msg bad">${esc(e.message)}</p>`; }
    $$('#modal [data-kind]').forEach(q => q.disabled = q.dataset.kind === 'pzby' && !B.basement);
  });
}
function bldOpenFile() {
  modal(t('bld.openFile'));
  $('#boFile').onchange = async e => {
    const f = e.target.files[0], out = $('#boOut'); if (!f) return;
    out.textContent = t('bld.reading');
    try {
      const data = await new Promise((ok, no) => { const r = new FileReader(); r.onload = () => ok(r.result); r.onerror = () => no(new Error(t('bld.unread'))); r.readAsDataURL(f); });
      const got = await api('plan_import', {name: f.name, data, under: $('#boUnder').checked});
      const go = async () => { closeModal(); await openBuilding(got); };
      if (!got.notes.length) return await go();
      out.innerHTML = bldLost(got.notes) + t('bld.openAnyway'); $('#boGo').onclick = go;
    } catch (ex) { out.innerHTML = `<p class="msg bad">${esc(ex.message)}</p>`; }
    e.target.value = '';
  };
}
async function bldLibrary(find = '') {
  modal(t('bld.library')); $('#blFind').value = find;
  let last = 0;
  const show = async () => {
    const mine = ++last, r = await api(`plan_library?search=${encodeURIComponent($('#blFind').value)}`); if (mine !== last || !$('#blList')) return;
    $('#blList').innerHTML = r.items.map((q, i) => q.error ? `<div class="item"><div class="t">${esc(q.name)}</div><div class="s">${esc(q.error)}</div></div>`
      : t('bld.libItem', i, esc(q.name), `${t(`bld.kinds.${q.kind}`)} · ${q.w}×${q.h} · ${t('bld.levels', q.levels.length)} · ${q.saved}`)).join('') || t($('#blFind').value ? 'bld.libNone' : 'bld.libEmpty');
    $$('#blList [data-lib]').forEach(b => b.onclick = async () => {
      const q = r.items[+b.closest('.item').dataset.i];
      try {
        if (b.dataset.lib === 'open') { const got = await api('plan_library_open', {file: q.file}); closeModal(); await openBuilding(got); }
        else if (confirm(t('bld.libDelAsk', q.name))) { await api('plan_library_remove', {file: q.file}); await show(); }
      } catch (e) { alert(e.message); }
    });
  };
  $('#blFind').oninput = () => show().catch(e => msg(esc(e.message), 'bad')); $('#blShow').onclick = () => api('plan_files_show', {what: 'library'}).catch(e => alert(e.message));
  await show();
}
function renderPlans() {
  const p = S.project, qs = p.plans || [];
  $('#projPlans').innerHTML = t('bld.head', qs.map((r, i) => { const n = planUses(r).length;
    return t('bld.item', i, esc(r.name), `${t(`bld.kinds.${r.kind}`)} · ${r.w}×${r.h} · ` + (r.draft ? t('bld.draft') : n ? t('bld.onMap', n) : t('bld.offMap')), r.draft ? 'disabled' : ''); }).join(''));
  const d = B.on ? null : draftGet(p.mod_id);
  if (d && d.plan) {
    $('#projPlans h4').insertAdjacentHTML('afterend', `<div class="item draft"><div class="t">${esc(t('bld.draftTitle', d.name || ''))}</div><div class="s">${esc(t('bld.draftWhen', new Date(d.time).toLocaleString(LANG)))}</div><div class="row" style="margin-top:6px"><button class="primary" data-draft="open">${esc(t('bld.draftOpen'))}</button><button data-draft="drop">${esc(t('bld.draftDrop'))}</button></div></div>`);
    $('#projPlans [data-draft=open]').onclick = () => draftOpen(p.mod_id).catch(e => msg(esc(e.message), 'bad'));
    $('#projPlans [data-draft=drop]').onclick = () => { if (confirm(t('bld.draftAsk'))) { draftDrop(p.mod_id); renderPlans(); } };
  }
  $('#plansReady').onclick = () => bldReady().catch(e => msg(esc(e.message), 'bad'));
  $('#plansFile').onclick = bldOpenFile; $('#plansLib').onclick = () => bldLibrary().catch(e => msg(esc(e.message), 'bad'));
  $$('#projPlans [data-new]').forEach(b => b.onclick = () => newBuilding(b.dataset.new).catch(e => msg(esc(e.message), 'bad')));
  $$('#projPlans .item[data-i]').forEach(el => el.querySelectorAll('button').forEach(b => b.onclick = async () => {
    const r = qs[+el.dataset.i], u = planUses(r)[0];
    try {
      if (b.dataset.act === 'edit') await editPlan(r.id);
      if (b.dataset.act === 'put') { if (S.view === '3d') setView('terrain'); await putPlan(r); }
      if (b.dataset.act === 'go' && u) { if (S.view === '3d') setView('terrain'); const [x, y] = u.to || [u.x, u.y]; goTo(x + r.w / 2, y + r.h / 2, 8); }
      if (b.dataset.act === 'del' && confirm(t('bld.delAsk', r.name))) { const q = await api('plan_remove', {mod_id: p.mod_id, id: r.id}); setProject(q.project); gone(t('bld.deleted')); }
    } catch (e) { msg(esc(e.message), 'bad'); }
  }));
}
