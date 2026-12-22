'use strict';
// Редактор світу: карта (місцевість / типи будівель / 3D), об'єкт під кліком, каталог, розміщення, проєкт.
// Усі виклики — ті самі функції, що й MCP-інструменти editor_* (pzwe/editor_api.py).

const $ = s => document.querySelector(s);
const $$ = s => Array.from(document.querySelectorAll(s));
// Texts: the server puts window.PZWE_TEXTS (app/i18n/<lang>.json, chosen by ?lang=) into the page.
// The format is the server configurator's: flat keys, {0} {1} … for values (see docs/INTEGRATION.md).
const TEXTS = (window.PZWE_TEXTS && window.PZWE_TEXTS.worldEditor) || {};
const LANG = (window.PZWE_TEXTS && window.PZWE_TEXTS.lang) || 'uk';
const LOCALE = LANG === 'en' ? 'en-GB' : 'uk-UA';
// Started by another program (the server configurator, docs/INTEGRATION.md): the server says so in the page.
const EMBEDDED = !!window.PZWE_EMBEDDED;
function t(key, ...args) {
  let s = TEXTS[key] ?? key;
  args.forEach((a, i) => { s = s.split('{' + i + '}').join(String(a)); });
  return s;
}
(function pageSetup() {
  const q = new URLSearchParams(location.search);
  // the language the user picked last time (the standalone window; a host passes ?lang= itself)
  const saved = localStorage.getItem('pzwe_lang');
  if (!EMBEDDED && !q.get('lang') && saved && saved !== LANG) { q.set('lang', saved); location.replace('?' + q); }
  const theme = q.get('theme');  // light | dark; without it: dark, or the host's choice
  if (theme === 'light' || theme === 'dark') document.documentElement.dataset.theme = theme;
  if (EMBEDDED) document.documentElement.dataset.embedded = '1';
  document.documentElement.lang = LANG;
})();
const nm = o => (LANG === 'en' && o.en) || o.uk;  // {uk, en} names (supply kits, cars)
// room names: the game's own (bedroom, kitchen…) are already English; Ukrainian ones come in rooms_uk / room_uk
const roomUk = (map, n) => (LANG === 'en' ? null : (map || {})[n]) || n || '—';
function translatePage(root = document) {
  root.querySelectorAll('[data-i18n]').forEach(e => { if (TEXTS[e.dataset.i18n] !== undefined) e.innerHTML = t(e.dataset.i18n); });
  root.querySelectorAll('[data-i18n-title]').forEach(e => { if (TEXTS[e.dataset.i18nTitle] !== undefined) e.title = t(e.dataset.i18nTitle); });
  root.querySelectorAll('[data-i18n-placeholder]').forEach(e => { if (TEXTS[e.dataset.i18nPlaceholder] !== undefined) e.placeholder = t(e.dataset.i18nPlaceholder); });
  if (TEXTS['page.title'] !== undefined) document.title = t('page.title');
}
// Server data comes in both languages: x and x_en (titles, info lines, type labels, town names). For English
// the page shows x_en in place of x. `group` stays the id (filters compare it); `group_label` is what is shown.
function localize(o) {
  if (Array.isArray(o)) { o.forEach(localize); return o; }
  if (!o || typeof o !== 'object') return o;
  for (const k of Object.keys(o)) {
    const v = o[k];
    if (v && typeof v === 'object') localize(v);
    if (k.endsWith('_en') && v != null) {
      const base = k.slice(0, -3);
      if (base === 'group') o.group_label = LANG === 'en' ? v : o.group;
      else if (LANG === 'en' && base in o) o[base] = v;
    }
  }
  return o;
}
const api = async (path, body) => {
  const headers = {'X-PZWE-Lang': LANG};  // the server answers messages in this language where it can
  const r = await fetch('api/' + path, body === undefined ? {headers} :
    {method: 'POST', headers: {...headers, 'Content-Type': 'application/json'}, body: JSON.stringify(body)});
  const text = await r.text();
  let j;
  try { j = JSON.parse(text); }
  catch (e) { throw new Error(t('api.unknownCall', path.split('?')[0], r.status)); }
  if (!r.ok || j.error) throw new Error(j.error || r.statusText);
  return localize(j);
};
const modQ = () => S.project.mod_id ? '&mod_id=' + encodeURIComponent(S.project.mod_id) : '';
const MOVE_COL = '#50b4ff';
const GONE_COL = '#e8534a';
const CLEAR_COL = '#3fbf6a';
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));

const S = {
  info: null, view: 'terrain', cX: 6000, cY: 5400, s: 0.5,
  buildings: [], bucket: new Map(), types: {},
  tiles: new Map(), cells3d: new Map(), cellsLoading: new Set(),
  catalog: [], catGroup: '', catSel: null,  // '' = all groups
  placing: null, ghost: null, lastCheck: null,
  project: {mod_id: '', name: '', map: 'Muldraugh, KY', placements: [], mtime: 0}, projChecks: [],
  selected: null, hover: null, mouse: null,
};
const cv = $('#map'), ctx = cv.getContext('2d');
let W = 0, H = 0, dirty = true;
const redraw = () => { dirty = true; };

// ------------------------------------------------------------------ camera
function a3d() { return S.s * 0.75; }
function toScreen(X, Y, z = 0) {
  if (S.view === '3d') {
    const a = a3d(), dx = X - S.cX, dy = Y - S.cY;
    return [W / 2 + (dx - dy) * a, H / 2 + (dx + dy) * a / 2 - z];
  }
  return [W / 2 + (X - S.cX) * S.s, H / 2 + (Y - S.cY) * S.s];
}
function toWorld(sx, sy) {
  if (S.view === '3d') {
    const a = a3d(), u = (sx - W / 2) / a, v = (sy - H / 2) * 2 / a;
    return [S.cX + (u + v) / 2, S.cY + (v - u) / 2];
  }
  return [S.cX + (sx - W / 2) / S.s, S.cY + (sy - H / 2) / S.s];
}
function visibleBox() {
  const pts = [[0, 0], [W, 0], [0, H], [W, H]].map(p => toWorld(p[0], p[1] + (S.view === '3d' ? H * 0.3 : 0)));
  const xs = pts.map(p => p[0]), ys = pts.map(p => p[1]);
  return [Math.min(...xs) - 64, Math.min(...ys) - 64, Math.max(...xs) + 64, Math.max(...ys) + 64];
}
function goTo(x, y, s) { S.cX = x; S.cY = y; if (s) S.s = s; redraw(); }

// ------------------------------------------------------------------ data
function tile(level, x, y) {
  const k = level + '/' + x + '/' + y;
  let t = S.tiles.get(k);
  if (!t) {
    t = new Image(); t.ok = false; t.onload = () => { t.ok = true; redraw(); };
    t.onerror = () => { t.bad = true; };
    t.src = `tile/${level}/${x}/${y}.png`;
    S.tiles.set(k, t);
    if (S.tiles.size > 1500) S.tiles.delete(S.tiles.keys().next().value);
  }
  return t;
}
function buildBuckets() {
  S.bucket.clear();
  S.buildings.forEach((b, i) => {
    const xs = b.p.filter((_, j) => j % 2 === 0), ys = b.p.filter((_, j) => j % 2 === 1);
    b.x0 = Math.min(...xs); b.x1 = Math.max(...xs); b.y0 = Math.min(...ys); b.y1 = Math.max(...ys);
    for (let cx = b.x0 >> 8; cx <= b.x1 >> 8; cx++) for (let cy = b.y0 >> 8; cy <= b.y1 >> 8; cy++) {
      const k = cx + ',' + cy; if (!S.bucket.has(k)) S.bucket.set(k, []); S.bucket.get(k).push(i);
    }
  });
}
function buildingsIn(box) {
  const seen = new Set(), out = [];
  for (let cx = Math.floor(box[0] / 256); cx <= Math.floor(box[2] / 256); cx++)
    for (let cy = Math.floor(box[1] / 256); cy <= Math.floor(box[3] / 256); cy++)
      for (const i of S.bucket.get(cx + ',' + cy) || []) if (!seen.has(i)) { seen.add(i); out.push(S.buildings[i]); }
  return out;
}
async function loadCell3d(cx, cy) {
  const k = cx + ',' + cy;
  if (S.cells3d.has(k) || S.cellsLoading.has(k)) return;
  S.cellsLoading.add(k); status();
  try { const r = await api(`cell3d?cx=${cx}&cy=${cy}`); S.cells3d.set(k, r.buildings); }
  catch (e) { S.cells3d.set(k, []); }
  S.cellsLoading.delete(k); status(); redraw();
}
function status() {
  const n = S.cellsLoading.size;
  $('#status').innerHTML = n ? t('map.readingCells', n) : '';
}

// ------------------------------------------------------------------ drawing
function drawTilesFlat() {
  const L = Math.max(0, Math.min(4, Math.floor(Math.log2(1 / S.s))));
  const T = 256 << L, box = visibleBox();
  ctx.imageSmoothingEnabled = S.s < 1;
  for (let tx = Math.max(0, Math.floor(box[0] / T)); tx <= Math.floor(box[2] / T); tx++)
    for (let ty = Math.max(0, Math.floor(box[1] / T)); ty <= Math.floor(box[3] / T); ty++) {
      const [sx, sy] = toScreen(tx * T, ty * T);
      const t = tile(L, tx, ty);
      if (t.ok) ctx.drawImage(t, sx, sy, T * S.s + 0.5, T * S.s + 0.5);
      else if (L < 4) { // a coarser tile while this one loads
        const T2 = T * 2, t2 = tile(L + 1, tx >> 1, ty >> 1);
        if (t2.ok) ctx.drawImage(t2, (tx & 1) * 128, (ty & 1) * 128, 128, 128, sx, sy, T * S.s + 0.5, T * S.s + 0.5);
      }
    }
}
function drawTilesIso() {
  const a = a3d();
  const L = Math.max(0, Math.min(4, Math.floor(Math.log2(1 / (a * 1.3)))));
  const T = 256 << L, box = visibleBox();
  ctx.save();
  ctx.setTransform(a, a / 2, -a, a / 2, W / 2 - (S.cX - S.cY) * a, H / 2 - (S.cX + S.cY) * a / 2);
  ctx.imageSmoothingEnabled = a < 1;
  for (let tx = Math.max(0, Math.floor(box[0] / T)); tx <= Math.floor(box[2] / T); tx++)
    for (let ty = Math.max(0, Math.floor(box[1] / T)); ty <= Math.floor(box[3] / T); ty++) {
      const t = tile(L, tx, ty);
      if (t.ok) ctx.drawImage(t, tx * T, ty * T, T + 0.6, T + 0.6);
    }
  ctx.restore();
}
function shade(hex, k) {
  const n = parseInt(hex.slice(1), 16);
  const c = [n >> 16, (n >> 8) & 255, n & 255].map(v => Math.max(0, Math.min(255, Math.round(v * k))));
  return `rgb(${c[0]},${c[1]},${c[2]})`;
}
function typeColor(t) { return (S.types[t] || S.types.other || {color: '#ccc'}).color; }
function polyPath(p, z = 0) {
  ctx.beginPath();
  for (let i = 0; i < p.length; i += 2) { const [x, y] = toScreen(p[i], p[i + 1], z); i ? ctx.lineTo(x, y) : ctx.moveTo(x, y); }
  ctx.closePath();
}
function drawTypesFlat() {
  ctx.fillStyle = 'rgba(16,18,22,0.5)'; ctx.fillRect(0, 0, W, H);
  const list = buildingsIn(visibleBox());
  for (const b of list) {
    polyPath(b.p); ctx.fillStyle = typeColor(b.t); ctx.fill();
    if (S.s > 0.6) { ctx.strokeStyle = 'rgba(0,0,0,.6)'; ctx.lineWidth = 1; ctx.stroke(); }
  }
}
const FLOORS = {outbuilding: 1, home: 2};
function drawBuildings3d() {
  const a = a3d(), fh = a * 2.4, box = visibleBox();
  const cells = [];
  for (let cx = Math.floor(box[0] / 256); cx <= Math.floor(box[2] / 256); cx++)
    for (let cy = Math.floor(box[1] / 256); cy <= Math.floor(box[3] / 256); cy++) cells.push([cx, cy]);
  const exact = a >= 0.35 && cells.length <= 16;
  $('#hint3d').classList.toggle('hidden', exact || a < 0.08);
  if (a < 0.08) return;
  const items = [];
  const lotCells = new Set();
  if (exact) for (const [cx, cy] of cells) {
    const k = cx + ',' + cy, list = S.cells3d.get(k);
    if (!list) { loadCell3d(cx, cy); continue; }
    lotCells.add(k);
    for (const b of list) for (const r of b.r) items.push({d: r[0] + r[2] + r[1] + r[3], box: r, h: b.f * fh, c: typeColor(b.t)});
  }
  for (const b of buildingsIn(box)) {
    const k = ((b.x0 + b.x1) >> 9) + ',' + ((b.y0 + b.y1) >> 9);
    if (lotCells.has(k)) continue;
    items.push({d: b.x1 + b.y1, poly: b.p, h: (FLOORS[b.t] || 2) * fh, c: typeColor(b.t)});
  }
  items.sort((p, q) => p.d - q.d);
  for (const it of items) {
    if (it.box) {
      const [x, y, w, h] = it.box, z = it.h;
      face([[x, y + h], [x + w, y + h]], z, shade(it.c, 0.62));
      face([[x + w, y], [x + w, y + h]], z, shade(it.c, 0.8));
      polyPath([x, y, x + w, y, x + w, y + h, x, y + h], z); ctx.fillStyle = it.c; ctx.fill();
      if (a > 0.7) { ctx.strokeStyle = shade(it.c, 0.5); ctx.lineWidth = 1; ctx.stroke(); }
    } else {
      const p = it.poly, n = p.length / 2, faces = [];
      for (let i = 0; i < n; i++) {
        const j = (i + 1) % n, x0 = p[2 * i], y0 = p[2 * i + 1], x1 = p[2 * j], y1 = p[2 * j + 1];
        faces.push({d: (x0 + x1 + y0 + y1) / 2, e: [[x0, y0], [x1, y1]], k: Math.abs(x1 - x0) > Math.abs(y1 - y0) ? 0.62 : 0.8});
      }
      faces.sort((u, v) => u.d - v.d);
      for (const f of faces) face(f.e, it.h, shade(it.c, f.k));
      polyPath(p, it.h); ctx.fillStyle = it.c; ctx.fill();
    }
  }
}
function face(e, z, col) {
  const [p0, p1] = e, A = toScreen(p0[0], p0[1]), B = toScreen(p1[0], p1[1]);
  ctx.beginPath(); ctx.moveTo(A[0], A[1]); ctx.lineTo(B[0], B[1]); ctx.lineTo(B[0], B[1] - z); ctx.lineTo(A[0], A[1] - z);
  ctx.closePath(); ctx.fillStyle = col; ctx.fill();
}
function rectPath(x, y, w, h) { polyPath([x, y, x + w, y, x + w, y + h, x, y + h]); }
const ST_COL = {ok: '#3fbf6a', warn: '#e8b33d', block: '#e8534a', unk: '#9aa1ad'};
function drawFootprint(f, st, label, dashed) {
  rectPath(f.x, f.y, f.w, f.h);
  ctx.fillStyle = (ST_COL[st] || ST_COL.unk) + '33'; ctx.fill();
  ctx.setLineDash(dashed ? [6, 4] : []); ctx.lineWidth = 2; ctx.strokeStyle = ST_COL[st] || ST_COL.unk; ctx.stroke();
  ctx.setLineDash([]);
  if (f.sx !== undefined) {
    const [x, y] = toScreen(f.sx + 0.5, f.sy + 0.5), r = Math.max(4, Math.min(9, S.s * 3));
    ctx.beginPath(); ctx.arc(x, y, r, 0, 7); ctx.fillStyle = '#ffa040'; ctx.fill(); ctx.strokeStyle = '#000'; ctx.lineWidth = 1.5; ctx.stroke();
  }
  if (label) {
    const [x, y] = toScreen(f.x + f.w, f.y);
    ctx.font = '600 13px Segoe UI'; ctx.lineWidth = 3; ctx.strokeStyle = '#000';
    ctx.strokeText(label, x + 6, y + 4); ctx.fillStyle = ST_COL[st] || '#fff'; ctx.fillText(label, x + 6, y + 4);
  }
}
function drawOverlays() {
  S.project.placements.forEach((p, i) => {
    const it = S.catalog.find(c => c.name === p.basement); if (!it) return;
    const f = {x: p.x - it.stairx, y: p.y - it.stairy, w: it.width, h: it.height, sx: p.x, sy: p.y};
    drawFootprint(f, (S.projChecks[i] || {}).status || 'unk', `${i + 1}. ${it.title}`);
  });
  if (S.placing && S.houseSpots && S.houseSpots.name === S.placing.name) {
    for (const g of S.houseSpots.ground) {
      rectPath(g[0], g[1], g[2], g[3]); ctx.strokeStyle = 'rgba(255,255,255,.5)'; ctx.lineWidth = 1; ctx.stroke();
    }
    const r = Math.max(3, Math.min(10, S.s * 0.35));
    for (const p of S.houseSpots.spots) {
      const [x, y] = toScreen(p.x + 0.5, p.y + 0.5);
      ctx.beginPath(); ctx.arc(x, y, r, 0, 7);
      ctx.fillStyle = p.status === 'ok' ? '#3fbf6a' : '#8fd16a'; ctx.fill();
      ctx.strokeStyle = '#0b2b14'; ctx.lineWidth = 1.5; ctx.stroke();
    }
  }
  if (S.placing && S.ghost) {
    const it = S.placing;
    const st = S.lastCheck && S.lastCheck.x === S.ghost[0] && S.lastCheck.y === S.ghost[1] ? S.lastCheck.r.status : 'unk';
    drawFootprint({x: S.ghost[0] - it.stairx, y: S.ghost[1] - it.stairy, w: it.width, h: it.height, sx: S.ghost[0], sy: S.ghost[1]},
      st, it.title, true);
  }
  (S.project.moved || []).forEach((m, i) => {
    const [x, y, w, h] = m.bbox;
    rectPath(x, y, w, h); ctx.fillStyle = 'rgba(80,180,255,.28)'; ctx.fill();
    ctx.lineWidth = 2; ctx.strokeStyle = MOVE_COL; ctx.stroke();
    const [lx, ly] = toScreen(x + w, y);
    ctx.font = '600 13px Segoe UI'; ctx.lineWidth = 3; ctx.strokeStyle = '#000';
    const lbl = t('map.movedHouse', i + 1);
    ctx.strokeText(lbl, lx + 6, ly + 4); ctx.fillStyle = MOVE_COL; ctx.fillText(lbl, lx + 6, ly + 4);
  });
  (S.project.demolished || []).forEach((d, i) => {
    const [x, y, w, h] = d.bbox;
    rectPath(x, y, w, h); ctx.fillStyle = 'rgba(232,83,74,.22)'; ctx.fill();
    ctx.lineWidth = 2; ctx.strokeStyle = GONE_COL; ctx.setLineDash([6, 4]); ctx.stroke(); ctx.setLineDash([]);
    const [lx, ly] = toScreen(x + w, y);
    ctx.font = '600 13px Segoe UI'; ctx.lineWidth = 3; ctx.strokeStyle = '#000';
    const lbl = t('map.demolishedN', i + 1);
    ctx.strokeText(lbl, lx + 6, ly + 4); ctx.fillStyle = GONE_COL; ctx.fillText(lbl, lx + 6, ly + 4);
  });
  (S.project.cleared || []).forEach((a, i) => {
    const [x, y, w, h] = a.rect;
    rectPath(x, y, w, h); ctx.fillStyle = 'rgba(63,191,106,.18)'; ctx.fill();
    ctx.lineWidth = 2; ctx.strokeStyle = CLEAR_COL; ctx.setLineDash([2, 3]); ctx.stroke(); ctx.setLineDash([]);
    const [lx, ly] = toScreen(x + w, y);
    ctx.font = '600 13px Segoe UI'; ctx.lineWidth = 3; ctx.strokeStyle = '#000';
    const lbl = t('map.clearedN', i + 1);
    ctx.strokeText(lbl, lx + 6, ly + 4); ctx.fillStyle = CLEAR_COL; ctx.fillText(lbl, lx + 6, ly + 4);
  });
  if (S.clearing && S.clearing.a && S.mouse) {
    const [x, y, w, h] = clearRect(S.clearing.a, S.clearing.b || S.mouse);
    rectPath(x, y, w, h); ctx.fillStyle = 'rgba(63,191,106,.25)'; ctx.fill();
    ctx.lineWidth = 2; ctx.strokeStyle = w > 200 || h > 200 ? '#e8534a' : CLEAR_COL; ctx.stroke();
    const [lx, ly] = toScreen(x + w, y + h);
    ctx.font = '600 13px Segoe UI'; ctx.lineWidth = 3; ctx.strokeStyle = '#000';
    ctx.strokeText(`${w} × ${h}`, lx + 6, ly + 4); ctx.fillStyle = '#fff'; ctx.fillText(`${w} × ${h}`, lx + 6, ly + 4);
  }
  if (S.moving && S.ghost) {
    const [x, y] = S.ghost, mv = S.moving;
    const st = S.lastMove && S.lastMove.x === x && S.lastMove.y === y ? S.lastMove.r.status : 'unk';
    drawFootprint({x: x - mv.m, y: y - mv.m, w: mv.w + 2 * mv.m, h: mv.h + 2 * mv.m}, st, '', true);
    drawFootprint({x, y, w: mv.w, h: mv.h}, st, mv.title, false);
  }
  drawZones();
  drawExtras();
  if (S.selected && S.selected.lot) {
    const [x, y, w, h] = S.selected.lot.bbox;
    rectPath(x, y, w, h); ctx.lineWidth = 2; ctx.strokeStyle = '#fff'; ctx.setLineDash([4, 3]); ctx.stroke(); ctx.setLineDash([]);
  }
}
function draw() {
  if (!dirty || !S.info) return;
  dirty = false;
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.fillStyle = '#14161a'; ctx.fillRect(0, 0, W, H);
  if (S.view === '3d') { drawTilesIso(); drawBuildings3d(); }
  else { drawTilesFlat(); if (S.view === 'types') drawTypesFlat(); }
  drawOverlays();
}
function loop() { draw(); requestAnimationFrame(loop); }
function resize() {
  const r = cv.getBoundingClientRect(), d = window.devicePixelRatio || 1;
  W = r.width; H = r.height; cv.width = W * d; cv.height = H * d;
  ctx.setTransform(d, 0, 0, d, 0, 0); redraw();
}
// keep device pixel ratio in the transforms
const _toScreen = toScreen;

// ------------------------------------------------------------------ input
let drag = null, moved = false;
cv.addEventListener('mousedown', e => {
  if (S.zoning && S.zoning.done) { const i = zoneHit(...zoneXY(e)); if (i >= 0) { S.zoning.grab = i; return; } }
  drag = [e.clientX, e.clientY, S.cX, S.cY]; moved = false; cv.classList.add('drag'); });
addEventListener('mouseup', e => {
  if (S.zoning && S.zoning.grab !== undefined) { delete S.zoning.grab; return zoneCheck(); }
  cv.classList.remove('drag');
  if (drag && !moved && e.target === cv) click(e);
  drag = null;
});
cv.addEventListener('mousemove', e => {
  const r = cv.getBoundingClientRect(), mx = e.clientX - r.left, my = e.clientY - r.top;
  S.mouseXY = [mx, my];
  if (S.zoning && S.zoning.grab !== undefined) return zoneDrag(e);
  if (drag) {
    const dx = e.clientX - drag[0], dy = e.clientY - drag[1];
    if (Math.abs(dx) + Math.abs(dy) > 3) moved = true;
    if (moved) {
      const [x0, y0] = toWorld(W / 2, H / 2), [x1, y1] = toWorld(W / 2 + dx, H / 2 + dy);
      S.cX = drag[2] - (x1 - x0); S.cY = drag[3] - (y1 - y0); redraw();
    }
  }
  const [X, Y] = toWorld(mx, my).map(Math.floor);
  S.mouse = [X, Y];
  $('#coords').textContent = t('map.coords', X, Y, X >> 8, Y >> 8);
  if (S.zoning && !S.zoning.done) redraw();
  if (S.moving) { S.ghost = moveCorner(X, Y); redraw(); }
  if (S.clearing && S.clearing.a && !S.clearing.b) redraw();
  if (S.placing) {
    S.ghost = [X, Y];
    if (S.houseSpots && S.houseSpots.name === S.placing.name) {   // snap to the nearest allowed point
      let best = null, bd = 1.6;
      for (const p of S.houseSpots.spots) { const d = Math.hypot(p.x - X, p.y - Y); if (d < bd) { bd = d; best = p; } }
      S.ghost = best ? [best.x, best.y] : null;
    }
    redraw();
  }
});
cv.addEventListener('wheel', e => {
  e.preventDefault();
  const r = cv.getBoundingClientRect(), mx = e.clientX - r.left, my = e.clientY - r.top;
  const [x0, y0] = toWorld(mx, my);
  S.s = Math.max(0.03, Math.min(24, S.s * (e.deltaY < 0 ? 1.25 : 0.8)));
  const [x1, y1] = toWorld(mx, my);
  S.cX += x0 - x1; S.cY += y0 - y1; redraw();
}, {passive: false});
addEventListener('keydown', e => {
  if (e.target.tagName === 'INPUT') return;
  if (zoneKey(e)) { e.preventDefault(); return; }
  if ((e.ctrlKey || e.metaKey) && (e.code === 'KeyZ' || e.code === 'KeyY')) {
    e.preventDefault(); undoRedo(e.code === 'KeyY' || e.shiftKey); return;
  }
  const v = {'1': 'terrain', '2': 'types', '3': '3d'}[e.key];
  if (v) setView(v);
  if (e.key === 'Escape') stopPlacing();
});
async function click(e) {
  if (S.zoning) return zoneClick(e);
  const r = cv.getBoundingClientRect();
  const [X, Y] = toWorld(e.clientX - r.left, e.clientY - r.top).map(Math.floor);
  if (S.placing && S.houseSpots && S.houseSpots.name === S.placing.name) {
    const near = S.houseSpots.spots.reduce((best, p) => {
      const d = Math.hypot(p.x - X, p.y - Y); return d < best.d ? {p, d} : best;
    }, {p: null, d: 1.6});
    if (!near.p) { $('#status').textContent = t('place.noEntryHere'); return; }
    return checkAt(near.p.x, near.p.y);
  }
  if (S.clearing) {
    if (!S.clearing.a || S.clearing.b) { S.clearing = {a: [X, Y], b: null}; $('#check').classList.add('hidden');
      $('#placingHint').textContent = t('map.pickOppositeCorner'); redraw(); return; }
    S.clearing.b = [X, Y]; redraw(); return clearAsk(...clearRect(S.clearing.a, S.clearing.b));
  }
  if (S.moving) return moveCheckAt(...moveCorner(X, Y));
  if (S.placing) return checkAt(X, Y);
  showObject(X, Y);
}

// ------------------------------------------------------------------ views
function setView(v) {
  S.view = v;
  $$('#views button').forEach(b => b.classList.toggle('on', b.dataset.view === v));
  $('#legend').classList.toggle('hidden', v === 'terrain');
  $('#hint3d').classList.add('hidden');
  redraw();
}
$$('#views button').forEach(b => b.onclick = () => setView(b.dataset.view));
$$('.tabs button').forEach(b => b.onclick = () => tab(b.dataset.tab));
function tab(t) {
  $$('.tabs button').forEach(b => b.classList.toggle('on', b.dataset.tab === t));
  $$('.tab').forEach(x => x.classList.toggle('on', x.id === 'tab-' + t));
}
$('#goto').onsubmit = e => {
  e.preventDefault();
  const m = $('#gotoXY').value.match(/(\d+)\D+(\d+)/);
  if (m) goTo(+m[1], +m[2], Math.max(S.s, 2));
};
$('#towns').onchange = e => {
  const o = e.target.selectedOptions[0];
  if (o && o.dataset.x) goTo(+o.dataset.x, +o.dataset.y, 1.2);
  e.target.value = '';
};
function modal(html) { $('#modal .body').innerHTML = html; $('#modal').classList.remove('hidden'); }
$('#modal').onclick = e => { if (e.target.id === 'modal' || e.target.classList.contains('close') || e.target.dataset.close) $('#modal').classList.add('hidden'); };
document.addEventListener('click', e => { if (e.target.matches('img[data-zoom]')) modal(`<img src="${e.target.src}">`); });

// ------------------------------------------------------------------ object info
async function showObject(X, Y) {
  tab('object');
  $('#objectInfo').innerHTML = t('common.reading');
  try {
    const r = await api(`at?x=${X}&y=${Y}` + modQ());
    S.selected = r; redraw();
    const b = r.lot, v = r.vector;
    if (!b && r.demolished !== null && r.demolished !== undefined) {
      const d = S.project.demolished[r.demolished];
      $('#objectInfo').innerHTML = t('info.demolishedHere', X, Y, r.cell, esc((S.types[d.type] || {}).label || d.type), d.rooms, esc(S.project.mod_id), r.demolished + 1);
      $('#undemolish').onclick = () => restoreDemolished(r.demolished);
      return;
    }
    if (!b && !v && r.cleared !== null && r.cleared !== undefined) {
      const a = S.project.cleared[r.cleared];
      $('#objectInfo').innerHTML = t('info.clearedHere', X, Y, r.cell, a.rect[2], a.rect[3], esc(S.project.mod_id), r.cleared + 1, a.what === 'trees' ? t('clear.treesOnly') : t('clear.everything'));
      $('#unclear').onclick = () => unclearArea(r.cleared);
      return;
    }
    if (!b && !v) {
      $('#objectInfo').innerHTML = t('info.emptyPlace', X, Y, r.cell);
      $('#closeup').onclick = () => closeup(X - 30, Y - 30, 60, 60);
      $('#clearArea').onclick = () => startClearing(X, Y);
      extrasHere(X, Y);
      return;
    }
    const ty = b ? b.type : v.t;
    const rooms = b ? Object.entries(b.rooms).filter(([n]) => n !== 'emptyoutside')
      .map(([n, c]) => `<div>${esc(n)}${c > 1 ? ' ×' + c : ''}</div>`).join('') : '';
    $('#objectInfo').innerHTML = t('info.building', typeColor(ty), esc(S.types[ty].label), v && v.tone ? t('info.kind', esc(v.tone)) : '', b ? t('info.floors', b.floors, b.basement ? t('info.plusBasement') : '', esc(b.room), b.level, b.bbox[2], b.bbox[3]) : '', X, Y, r.cell, rooms ? t('info.rooms', rooms) : '', r.moved !== null && r.moved !== undefined ? t('info.movedHere', esc(S.project.mod_id), r.moved + 1) : '', b && b.ground && b.ground.length ? t('info.btnAddBasement') : '', r.moved !== null && r.moved !== undefined ? t('info.btnUnmove')
        : b && b.ground && b.ground.length ? t('info.btnMoveDemolish') : '', r.moved !== null && r.moved !== undefined ? '' : t('info.btnCloseup'));
    if ($('#closeup')) $('#closeup').onclick = () => b ? closeup(b.bbox[0] - 8, b.bbox[1] - 8, b.bbox[2] + 16, b.bbox[3] + 16)
      : closeup(X - 30, Y - 30, 60, 60);
    if ($('#addBasement')) $('#addBasement').onclick = () => houseBasements(X, Y);
    if ($('#moveHouse')) $('#moveHouse').onclick = () => startMoving(b, X, Y);
    if ($('#demolish')) $('#demolish').onclick = () => demolishAsk(X, Y);
    if ($('#unmove')) $('#unmove').onclick = () => removeMoved(r.moved);
    extrasHere(X, Y);
  } catch (e) { $('#objectInfo').innerHTML = `<p class="msg bad">${esc(e.message)}</p>`; }
}

// ---- house -> basement or bunker -> stair points inside the house
async function houseBasements(X, Y) {
  const box = $('#houseBasements');
  box.innerHTML = t('basement.picking');
  const r = await api(`house_basements?x=${X}&y=${Y}` + modQ());
  const sec = (title, note, list) => list.length ? `<h4>${title} <span class="muted">(${list.length})</span></h4>
    <p class="note">${note}</p><div class="list hb">${list.map(i => t('basement.item', esc(i.name), esc(i.title), (i.info || []).length ? '<button class="info">i</button>' : '', i.width, i.height, i.levels, (i.info || []).map(l => `<li>${esc(l)}</li>`).join(''))).join('')}</div>` : '';
  box.innerHTML = t('basement.intro', r.house_area) +
    sec(t('basement.fit'), t('basement.fitNote'), r.fits) +
    sec(t('basement.bunkers'), t('basement.bunkersNote'), r.bunkers) +
    sec(t('basement.bigger'), t('basement.biggerNote'), r.bigger);
  $$('#houseBasements .info').forEach(b => b.onclick = ev => {
    ev.stopPropagation(); b.closest('.item').querySelector('.infolist').classList.toggle('hidden'); b.classList.toggle('on');
  });
  $$('#houseBasements .item').forEach(el => el.onclick = () => {
    $$('#houseBasements .item').forEach(x => x.classList.toggle('sel', x === el));
    houseSpots(X, Y, el.dataset.name);
  });
}
async function houseSpots(X, Y, name) {
  const it = S.catalog.find(c => c.name === name); if (!it) return;
  $('#status').innerHTML = t('basement.searchingEntry');
  try {
    const r = await api(`house_spots?x=${X}&y=${Y}&name=${encodeURIComponent(name)}` + (S.project.mod_id ? `&mod_id=${encodeURIComponent(S.project.mod_id)}` : ''));
    S.houseSpots = {name, spots: r.spots, ground: r.building.ground, rejected: r.rejected, r, X, Y};
    const [bx, by, bw, bh] = r.building.bbox;
    if (S.view === '3d') setView('terrain');
    goTo(bx + bw / 2, by + bh / 2, Math.min(14, Math.max(4, Math.min((W - 80) / bw, (H - 80) / bh) * 0.6)));
    startPlacing(it);
    const why = Object.entries(r.rejected).map(([k, v]) => `${k}: ${v}`).join(', ');
    $('#placingName').textContent = `${it.title} — ${r.spots.length ? t('basement.clickGreen') : t('basement.noRoom')}`;
    $('#status').innerHTML = r.spots.length ? t('basement.points', r.spots.length) + (why ? t('basement.rejected', esc(why)) : '')
      + t('basement.btnPlan') : t('basement.noPlace', esc(why));
    if ($('#planAgain')) $('#planAgain').onclick = () => housePlan(it, r);
    redraw();
    if (r.spots.length) housePlan(it, r);
  } catch (e) { $('#status').textContent = e.message; }
}
// the ground floor of the house with every point where the entrance can go; click one to put the basement there
S.hvCache = {}; S.hvTab = 'top';
async function housePlan(it, r) {
  const key = r.building.bbox.join('_');
  if (!S.hvCache[key]) {
    modal(t('plan.drawing'));
    try { S.hvCache[key] = await api(`house_views?x=${S.houseSpots.X}&y=${S.houseSpots.Y}` + modQ()); }
    catch (e) { S.hvCache[key] = null; $('#modal .body').innerHTML = `<p class="msg bad">${esc(e.message)}</p>`; }
  }
  const views = S.hvCache[key];
  if (S.hvTab !== 'plan' && views) return houseView(it, r, views);
  houseSchema(it, r);
}
// a view as the game draws it, the entrance points over it
function houseView(it, r, views) {
  const v = views[S.hvTab], best = r.spots.find(s => s.best) || r.spots[0];
  const roomName = n => roomUk(r.rooms_uk, n);
  let proj, rad;
  if (v.kind === 'top') { proj = (X, Y) => [(X - v.x0) * v.P, (Y - v.y0) * v.P]; rad = v.P * 0.32; }
  else {
    proj = (X, Y) => { const rx = X - v.x0, ry = Y - v.y0;
      return [((rx - ry) * v.DW / 2 + v.h * v.DW / 2) * v.s - v.ox, ((rx + ry) * v.DH / 2 + v.top) * v.s - v.oy]; };
    rad = v.DH * v.s * 0.3;
  }
  const poly = (x, y, w, h) => [proj(x, y), proj(x + w, y), proj(x + w, y + h), proj(x, y + h)].map(p => p.map(n => n.toFixed(1)).join(',')).join(' ');
  const [W, H] = v.size;
  modal(t('plan.view', esc(it.title), S.hvTab === 'top' ? 'primary' : '', S.hvTab === 'iso' ? 'primary' : '', encodeURIComponent(v.file), W, H, r.spots.map((s, i) => { const [cx, cy] = proj(s.x + .5, s.y + .5);
          return `<g class="spot" data-i="${i}"><circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="${(s.best ? rad * 1.4 : rad).toFixed(1)}"
          fill="${s.best ? '#ffd23f' : s.status === 'ok' ? '#3fbf6a' : '#8fd16a'}" stroke="#0b2b14" stroke-width="${(rad / 4).toFixed(1)}"/></g>`; }).join('')));
  let sel = S.hvSel && r.spots.includes(S.hvSel) ? S.hvSel : best;
  const sw = (rad / 3).toFixed(1);
  const show = (s, pick) => {
    if (!s) return;
    $('#hpFoot').innerHTML = `<polygon points="${poly(s.x - it.stairx, s.y - it.stairy, it.width, it.height)}" fill="rgba(255,80,80,.08)"
      stroke="#ff5050" stroke-width="${sw}" stroke-dasharray="${rad} ${rad / 2}"/>`;
    $('#hpStairs').innerHTML = s.stairs.map(q => `<polygon points="${poly(q[0], q[1], 1, 1)}" fill="#e0a030" opacity=".8"/>`).join('')
      + `<polygon points="${poly(s.entry[0], s.entry[1], 1, 1)}" fill="none" stroke="#e0a030" stroke-width="${sw}"/>`;
    if (pick) { sel = s; S.hvSel = s; }
    const ws = s.warnings.filter(w => !w.startsWith(t('plan.entryInside')) && !w.startsWith(t('plan.overUnderground')));
    $('#hpInfo').innerHTML = t('plan.pointInfo', s === sel ? t('plan.selected') : t('plan.point'), s.x, s.y, esc(roomName(s.room)), s.rooms.length > 1 ? t('plan.stairsRooms', s.rooms.map(roomName).map(esc).join(', ')) : '', s.best ? t('plan.best') : '', ws.length ? `<ul>${ws.map(w => `<li class="warn">${esc(w)}</li>`).join('')}</ul>` : '');
  };
  $$('#hplan .spot').forEach(g => {
    const s = r.spots[+g.dataset.i];
    g.onmouseenter = () => show(s); g.onmouseleave = () => show(sel); g.onclick = () => show(s, true);
  });
  $$('#hplan [data-hv]').forEach(b => b.onclick = () => { S.hvTab = b.dataset.hv; housePlan(it, r); });
  show(sel, true);
  $('#hpBest').onclick = () => show(best, true);
  $('#hpMap').onclick = () => $('#modal').classList.add('hidden');
  $('#hpPut').onclick = () => { $('#modal').classList.add('hidden'); goTo(sel.x, sel.y, Math.max(S.s, 6)); checkAt(sel.x, sel.y, it); };
}
function houseSchema(it, r) {
  const [bx, by, bw, bh] = r.building.bbox, pad = 1.5;
  const best = r.spots.find(s => s.best) || r.spots[0];
  const roomName = n => roomUk(r.rooms_uk, n);
  // one label per room, on its biggest rectangle
  const big = {};
  r.building.ground.forEach(g => { if (!big[g[4]] || g[2] * g[3] > big[g[4]][2] * big[g[4]][3]) big[g[4]] = g; });
  const vb = `${bx - pad} ${by - pad} ${bw + 2 * pad} ${bh + 2 * pad}`;
  const scale = Math.min(620 / (bw + 2 * pad), 460 / (bh + 2 * pad));
  modal(t('plan.rooms', esc(it.title), vb, Math.round((bw + 2 * pad) * scale), Math.round((bh + 2 * pad) * scale), r.building.ground.map(g => `<rect class="room ${esc(g[4])}" x="${g[0]}" y="${g[1]}" width="${g[2]}" height="${g[3]}"/>`).join(''), Object.values(big).map(g => { const t = roomName(g[4]), fs = Math.max(.35, Math.min(.9, (g[2] - .2) / (t.length * .56), g[3] * .6));
        return `<text class="lbl" style="font-size:${fs.toFixed(2)}px" x="${g[0] + g[2] / 2}" y="${g[1] + g[3] / 2 + fs * .35}">${esc(t)}</text>`; }).join(''), r.spots.map((s, i) => `<g class="spot" data-i="${i}"><circle cx="${s.x + .5}" cy="${s.y + .5}" r="${s.best ? .45 : .3}"
        fill="${s.best ? '#ffd23f' : s.status === 'ok' ? '#3fbf6a' : '#8fd16a'}" stroke="#0b2b14" stroke-width=".08"/></g>`).join('')));
  let sel = best;
  const show = (s, pick) => {
    if (!s) return;
    const fx = s.x - it.stairx, fy = s.y - it.stairy;
    $('#hpFoot').innerHTML = `<rect x="${fx}" y="${fy}" width="${it.width}" height="${it.height}" fill="none" stroke="#ff6060"
      stroke-width=".12" stroke-dasharray=".5 .3"/>`;
    $('#hpStairs').innerHTML = s.stairs.map(q => `<rect x="${q[0]}" y="${q[1]}" width="1" height="1" fill="#e0a030" opacity=".85"/>`).join('')
      + `<rect x="${s.entry[0]}" y="${s.entry[1]}" width="1" height="1" fill="none" stroke="#e0a030" stroke-width=".12"/>`;
    if (pick) sel = s;
    const ws = s.warnings.filter(w => !w.startsWith(t('plan.entryInside')) && !w.startsWith(t('plan.overUnderground')));
    $('#hpInfo').innerHTML = t('plan.pointInfo', s === sel ? t('plan.selected') : t('plan.point'), s.x, s.y, esc(roomName(s.room)), s.rooms.length > 1 ? t('plan.stairsRooms', s.rooms.map(roomName).map(esc).join(', ')) : '', s.best ? t('plan.best') : '', ws.length ? `<ul>${ws.map(w => `<li class="warn">${esc(w)}</li>`).join('')}</ul>` : '');
  };
  $$('#hplan .spot').forEach(g => {
    const s = r.spots[+g.dataset.i];
    g.onmouseenter = () => show(s);
    g.onmouseleave = () => show(sel);
    g.onclick = () => show(s, true);
  });
  show(sel, true);
  $$('#hplan [data-hv]').forEach(b => b.onclick = () => { S.hvTab = b.dataset.hv; housePlan(it, r); });
  $('#hpBest').onclick = () => show(best, true);
  $('#hpMap').onclick = () => $('#modal').classList.add('hidden');
  $('#hpPut').onclick = () => { $('#modal').classList.add('hidden'); goTo(sel.x, sel.y, Math.max(S.s, 6)); checkAt(sel.x, sel.y, it); };
}
async function closeup(x, y, w, h, marks) {
  modal(t('common.drawing'));
  try {
    const r = await api('closeup', {x, y, w: Math.min(140, w), h: Math.min(140, h), marks: marks || []});
    modal(`<img src="file?path=${encodeURIComponent(r.file)}&t=${Date.now()}">`);
  } catch (e) { modal(`<p class="msg bad">${esc(e.message)}</p>`); }
}

// ------------------------------------------------------------------ catalog
S.catKind = 'basements'; S.catGroup = ''; S.catSize = 0; S.houses = null;
S.kits = {}; S.kitBunker = 'lot_basement_government_06_secret';
async function loadCatalog() {
  const c = await api('catalog');
  S.catalog = c.items;
  renderCatalogFilters();
  loadCatalogList();
  refreshProject();
}
async function loadHouses() {
  if (!S.houses) {
    $('#catList').innerHTML = t('cat.readingHouses');
    const c = await api('houses?limit=5000');
    S.houses = c.items.map(i => ({...i, name: i.id, width: i.w, height: i.h}));
  }
}
async function loadKits() {
  if (!S.kits[S.kitBunker]) {
    $('#catList').innerHTML = t('cat.findingKitHouses');
    const r = await api(`kits?basement=${encodeURIComponent(S.kitBunker)}&limit=200`);
    S.kits[S.kitBunker] = r.items.map(k => ({...k, name: `${k.x},${k.y}`, title: k.kit_title, group: '', width: k.w, height: k.h, area: k.w * k.h}));
  }
}
const BUNKER_GROUP = "Бункери й спецоб'єкти";  // a group id from the server (data, not a label)
const ALL_LABEL = t('cat.all');
const kitBunkers = () => (S.catalog || []).filter(c => c.group === BUNKER_GROUP && c.levels > 1);
const SIZE_SETS = {
  kits: [[t('cat.all'), 0, 1e9]],
  basements: [[t('cat.allSizes'), 0, 1e9], [t('cat.small150'), 0, 150], [t('cat.medium600'), 150, 600], [t('cat.large600'), 600, 1e9]],
  houses: [[t('cat.allSizes'), 0, 1e9], [t('cat.small120'), 0, 120], [t('cat.medium250'), 120, 250], [t('cat.large250'), 250, 1e9]],
};
const curItems = () => S.catKind === 'houses' ? (S.houses || []) : S.catKind === 'kits' ? (S.kits[S.kitBunker] || []) : S.catalog;
const itemArea = i => S.catKind !== 'basements' ? i.area : i.width * i.height;
function renderCatalogFilters() {
  const kitsOn = S.catKind === 'kits';
  $('#catSort').hidden = kitsOn;
  if (kitsOn) {
    $('#catGroups').innerHTML = kitBunkers().map(b => `<button data-n="${esc(b.name)}" class="${b.name === S.kitBunker ? 'on' : ''}">${esc(b.title)}</button>`).join('');
    $$('#catGroups button').forEach(b => b.onclick = async () => {
      S.kitBunker = b.dataset.n; S.catSel = null; $$('#catGroups button').forEach(x => x.classList.toggle('on', x === b));
      $('#catDetail').classList.add('hidden'); await loadKits(); loadCatalogList();
    });
    $('#catSizes').innerHTML = '';
    $('#catSearch').placeholder = t('cat.searchKits');
    return;
  }
  const groups = ['', ...new Set(curItems().map(i => i.group))];  // group names come from the server (data)
  if (!groups.includes(S.catGroup)) S.catGroup = '';
  const glabel = {};
  curItems().forEach(i => { glabel[i.group] = i.group_label || i.group; });
  $('#catGroups').innerHTML = groups.map(g => `<button data-g="${esc(g)}" class="${g === S.catGroup ? 'on' : ''}">${esc(g ? glabel[g] : ALL_LABEL)}</button>`).join('');
  $$('#catGroups button').forEach(b => b.onclick = () => { S.catGroup = b.dataset.g; loadCatalogList(); $$('#catGroups button').forEach(x => x.classList.toggle('on', x === b)); });
  const sizes = SIZE_SETS[S.catKind];
  $('#catSizes').innerHTML = sizes.map((s, k) => `<button data-k="${k}" class="${k === S.catSize ? 'on' : ''}">${s[0]}</button>`).join('');
  $$('#catSizes button').forEach(b => b.onclick = () => {
    S.catSize = +b.dataset.k; $$('#catSizes button').forEach(x => x.classList.toggle('on', x === b)); loadCatalogList();
  });
  $('#catSort').querySelector('[value=depth]').hidden = S.catKind === 'houses';
  $('#catSort').querySelector('[value=common]').hidden = S.catKind !== 'houses';
  if ($('#catSort').selectedOptions[0].hidden) $('#catSort').value = 'size';
  $('#catSearch').placeholder = S.catKind === 'houses' ? t('cat.searchHouses') : t('cat.searchBasements');
}
$$('#catKind button').forEach(b => b.onclick = async () => {
  S.catKind = b.dataset.k; S.catSize = 0; S.catGroup = ''; S.catSel = null;
  $$('#catKind button').forEach(x => x.classList.toggle('on', x === b));
  $('#catDetail').classList.add('hidden');
  if (S.catKind === 'mods') {
    $('#catSort').hidden = true; $('#catSizes').innerHTML = ''; $('#catGroups').innerHTML = '';
    $('#catSearch').placeholder = t('cat.searchMods');
    return renderMods();
  }
  if (S.catKind === 'houses') await loadHouses();
  if (S.catKind === 'kits') await loadKits();
  renderCatalogFilters(); loadCatalogList();
});
function loadCatalogList() {
  if (S.catKind === 'mods') return renderMods();
  const houses = S.catKind === 'houses', kitsOn = S.catKind === 'kits';
  const q = $('#catSearch').value.trim().toLowerCase();
  const [, lo, hi] = SIZE_SETS[S.catKind][S.catSize];
  const list = curItems().filter(i => (kitsOn || !S.catGroup || i.group === S.catGroup) &&
    (!q || (i.title + ' ' + i.name + ' ' + (i.info || []).join(' ')).toLowerCase().includes(q)) && itemArea(i) > lo && itemArea(i) <= hi);
  const by = $('#catSort').value, area = itemArea;
  list.sort({
    size: (a, b) => area(a) - area(b) || (a.levels || a.floors) - (b.levels || b.floors),
    size_desc: (a, b) => area(b) - area(a) || (b.levels || b.floors) - (a.levels || a.floors),
    depth: (a, b) => a.levels - b.levels || area(a) - area(b),
    common: (a, b) => (b.count || 0) - (a.count || 0) || area(a) - area(b),
    name: (a, b) => a.title.localeCompare(b.title, LANG, {numeric: true}),
  }[by]);
  if (kitsOn) list.sort((a, b) => b.gap - a.gap);
  const sub = i => kitsOn
    ? t('cat.kitLine', i.town ? esc(i.town) + ' · ' : '', i.gap, i.cars, esc(LANG === 'en' ? i.room : (i.room_uk || i.room)))
    : houses
    ? t('cat.houseLine', i.w, i.h, i.area, i.count)
    : t('cat.basementLine', i.width, i.height, i.levels || '?', i.stairDir === 'N' ? t('cat.fromNorth') : t('cat.fromWest'));
  $('#catList').innerHTML = t('cat.found', list.length, list.length > 400 ? t('cat.shown400') : '') + (list.slice(0, 400).map(i => `
    <div class="item${S.catSel === i.name ? ' sel' : ''}" data-name="${esc(i.name)}">
      <div class="t"><span>${esc(i.title)}</span>${(i.info || []).length ? t('cat.infoBtn') : ''}</div>
      <div class="s">${sub(i)}</div>
      <ul class="infolist hidden">${(i.info || []).map(l => `<li>${esc(l)}</li>`).join('')}${houses ? '' : t('cat.gameFile', esc(i.name))}</ul>
    </div>`).join('') || t('cat.nothing'));
  $$('#catList .item').forEach(el => el.onclick = () => kitsOn ? kitDetail(el.dataset.name) : houses ? houseDetail(el.dataset.name) : catDetail(el.dataset.name));
  $$('#catList .info').forEach(b => b.onclick = ev => {
    ev.stopPropagation(); b.closest('.item').querySelector('.infolist').classList.toggle('hidden'); b.classList.toggle('on');
  });
}
$('#catSearch').oninput = loadCatalogList;
$('#catSort').onchange = loadCatalogList;
function catDetail(name) {
  const i = S.catalog.find(c => c.name === name); if (!i) return;
  S.catSel = name; loadCatalogList();
  const d = $('#catDetail'); d.classList.remove('hidden');
  d.innerHTML = t('cat.basementDetails', esc(i.title), i.preview ? `<img data-zoom src="preview?name=${encodeURIComponent(i.name)}&level=0" alt="">` : '', (i.info || []).length ? `<ul class="infolist">${i.info.map(l => `<li>${esc(l)}</li>`).join('')}</ul>` : '', i.width, i.height, i.levels, i.levels, i.stairDir === 'N' ? t('cat.fromNorth') : t('cat.fromWest'), esc(i.name), (i.in_map || []).length ? t('cat.inMapBtn', i.in_map.length > 1 ? ` (${i.in_map.length})` : '') : '');
  $('#placeBtn').onclick = () => startPlacing(i);
  let k = 0;
  if ($('#inMapBtn')) $('#inMapBtn').onclick = () => {
    const p = i.in_map[k++ % i.in_map.length];
    if (S.view === '3d') setView('terrain');
    goTo(p.x + i.width / 2, p.y + i.height / 2, Math.max(2, Math.min(10, 500 / Math.max(i.width, i.height))));
    $('#status').textContent = t('cat.inGameLine', i.title, p.x, p.y, p.town, p.depth);
  };
}
function houseDetail(id) {
  const i = (S.houses || []).find(c => c.id === id); if (!i) return;
  S.catSel = id; loadCatalogList();
  const d = $('#catDetail'); d.classList.remove('hidden');
  d.innerHTML = t('cat.houseDetails', esc(i.title), encodeURIComponent(id), i.info.map(l => `<li>${esc(l)}</li>`).join(''), i.count > 1 ? '' : 'disabled', i.count);
  let k = 0, places = null;
  const show = async () => {
    if (!places) places = await api(`house_places?design_id=${encodeURIComponent(id)}`);
    const [px, py] = places[k % places.length];
    if (S.view === '3d') setView('terrain');
    goTo(px + i.w / 2, py + i.h / 2, 8);
    return [px, py];
  };
  $('#hShow').onclick = show;
  $('#hNext').onclick = () => { k++; show(); };
  $('#hBasement').onclick = async () => {
    const [px, py] = await show();
    for (let dy = 0; dy < Math.min(i.h, 6); dy++) for (let dx = 0; dx < Math.min(i.w, 6); dx++) {
      const b = await api(`at?x=${px + dx}&y=${py + dy}`).catch(() => null);
      if (b && b.lot && b.lot.ground && b.lot.ground.length) { tab('object'); await showObject(px + dx, py + dy); return houseBasements(px + dx, py + dy); }
    }
  };
}
function kitDetail(name) {
  const i = curItems().find(c => c.name === name); if (!i) return;
  S.catSel = name; loadCatalogList();
  const bunker = S.catalog.find(c => c.name === i.basement);
  const d = $('#catDetail'); d.classList.remove('hidden');
  d.innerHTML = t('cat.kitDetails', esc(i.title), encodeURIComponent(i.design), i.info.map(l => `<li>${esc(l)}</li>`).join(''), bunker ? (bunker.info || []).map(l => `<li class="muted">${esc(l)}</li>`).join('') : '');
  $('#kShow').onclick = () => { if (S.view === '3d') setView('terrain'); goTo(i.stairs.x, i.stairs.y, 8); };
  $('#kCheck').onclick = () => { $('#kShow').onclick(); if (bunker) checkAt(i.stairs.x, i.stairs.y, bunker); };
  $('#kAdd').onclick = () => addPlacement(i.basement, i.stairs.x, i.stairs.y);
}
function startPlacing(i) {
  S.placing = i; S.ghost = null; S.lastCheck = null;
  $('#placingName').textContent = i.title;
  $('#placingHint').textContent = t('place.clickStairs');
  $('#placing').classList.remove('hidden'); cv.classList.add('placing');
  if (S.s < 1) S.s = 1.5;
  redraw();
}
function stopPlacing() {
  S.placing = null; S.ghost = null; S.houseSpots = null; S.moving = null; S.lastMove = null; S.clearing = null; S.zoning = null;
  $('#placing').classList.add('hidden'); cv.classList.remove('placing'); $('#check').classList.add('hidden'); redraw();
}
// ---- buildings from other people's map mods (B41 or B42): open a mod, put its buildings into yours
S.mods = null; S.modCat = null; S.modVanilla = false;
const FMT = {b41: 'B41', b42: 'B42'};
async function renderMods() {
  const list = $('#catList');
  if (S.modCat) return renderModBuildings();
  if (!S.mods) {
    list.innerHTML = t('mods.searching');
    try { S.mods = await api('mods_available', {}); } catch (e) { list.innerHTML = `<p class="msg bad">${esc(e.message)}</p>`; return; }
    if (S.modCat || S.modOpening) return S.modCat && renderModBuildings();
  }
  const q = $('#catSearch').value.trim().toLowerCase();
  const opened = S.mods.opened.filter(m => !q || (m.name + ' ' + (m.id || '')).toLowerCase().includes(q));
  const inLib = new Set(S.mods.opened.map(m => m.source));
  const avail = S.mods.available.filter(m => !inLib.has(m.path)).filter(m => !q || (m.name + ' ' + (m.id || '')).toLowerCase().includes(q));
  const row = (m, i, kind) => `<div class="item" data-${kind}="${i}"><div class="t">${esc(m.name)}</div>
    <div class="s">${kind === 'o' ? t('mods.counts', m.counts.buildings, m.counts.new, esc(m.maps.join(', ')))
      : t('mods.lots', {workshop: 'Steam Workshop', downloaded: t('mods.bySteamcmd'), local: 'mods'}[m.where] || m.where, FMT[m.format] || m.format, m.id ? ' · ' + esc(m.id) : '')}</div></div>`;
  list.innerHTML = t('mods.page', S.wsUpdates && S.wsUpdates.length
      ? t('mods.badge', S.wsUpdates.length) : '', opened.length ? t('mods.libHead', opened.length) + opened.map((m, i) => row(m, i, 'o')).join('') : '', avail.length, avail.map((m, i) => row(m, i, 'a')).join(''));
  $('#wsOpen').onclick = () => openWorkshop();
  $('#modOpen').onclick = () => { const p = $('#modPath').value.trim().replace(/^"|"$/g, ''); if (p) openMod(p); };
  $$('#catList .item[data-o]').forEach(el => el.onclick = () => openMod(opened[+el.dataset.o].source));
  $$('#catList .item[data-a]').forEach(el => el.onclick = () => openMod(avail[+el.dataset.a].path));
}
async function openMod(path, refresh) {
  S.modOpening = true;
  $('#catList').innerHTML = t('mods.opening');
  try { S.modCat = await api('mod_open', {path, refresh: !!refresh}); S.mods = null; S.modOpening = false; renderModBuildings(); }
  catch (e) { S.modOpening = false; $('#catList').innerHTML = t('mods.errorBack', esc(e.message)); }
}
function modBuildingTitle(b) {
  return `${esc((S.types[b.type] || {}).label || b.type)} ${b.bbox[2]}×${b.bbox[3]}`;
}
function renderModBuildings() {
  const c = S.modCat, q = $('#catSearch').value.trim().toLowerCase();
  const all = c.buildings.filter(b => S.modVanilla || !b.vanilla);
  const list = all.filter(b => !q || (((S.types[b.type] || {}).label || '') + ' ' + b.type + ' ' + Object.keys(b.rooms).join(' ')
    + ' ' + b.floors + t('common.floorsShort')).toLowerCase().includes(q)).slice(0, 400);
  $('#catList').innerHTML = t('mods.modPage', esc(c.name), c.maps.map(m => esc(m.name) + ' ' + (FMT[m.format] || m.format)).join(', '), c.counts.buildings, c.counts.new, c.problems.length ? ' · ' + esc(c.problems.join('; ')) : '', c.maps.some(m => m.format === 'b41') ? t('mods.convertRow') : '', S.modVanilla ? 'checked' : '', list.map((b, i) => t('mods.building', i, modBuildingTitle(b), b.floors, b.basement ? t('info.plusBasement') : '', b.vanilla ? t('mods.inGame') : '', b.n_rooms, esc(Object.keys(b.rooms).slice(0, 6).join(', ')), esc(b.map), b.bbox[0], b.bbox[1], b.missing_tilesets.length ? t('mods.missingTiles', esc(b.missing_tilesets.slice(0, 4).join(', '))) : '', b.missing_tilesets.length ? t('mods.needTiles') : '')).join('')
      || t('mods.noNew'));
  $('#modBack').onclick = () => { S.modCat = null; renderMods(); };
  $('#modRe').onclick = () => openMod(c.source, true);
  if ($('#modConv')) $('#modConv').onclick = () => convertMod(c.source, false);
  $('#modVan').onchange = e => { S.modVanilla = e.target.checked; renderModBuildings(); };
  $$('#catList .item[data-b]').forEach(el => el.querySelectorAll('button').forEach(btn => btn.onclick = async ev => {
    ev.stopPropagation(); const b = list[+el.dataset.b];
    if (btn.dataset.act === 'look') {
      modal(t('mods.drawing'));
      try {
        const r = await api('mod_building_preview', {slug: c.slug, key: b.key});
        modal(t('mods.preview', modBuildingTitle(b), b.floors, esc(c.name), encodeURIComponent(r.file)));
      } catch (e) { modal(`<p class="msg bad">${esc(e.message)}</p>`); }
    }
    if (btn.dataset.act === 'put') startMovingSource(b, c);
  }));
}
async function convertMod(path, overwrite) {
  const msg = $('#convMsg');
  try { await api('mod_convert_start', {path, overwrite}); }
  catch (e) { msg.innerHTML = `<span class="bad">${esc(e.message)}</span>`; return; }
  $('#modConv').disabled = true;
  const poll = async () => {
    const j = await api('mod_convert_status', {}); const m = $('#convMsg'); if (!m) return;
    if (j.state === 'running') { m.innerHTML = t('mods.converting', Math.round(Date.now() / 1000 - j.started)); return setTimeout(poll, 3000); }
    $('#modConv').disabled = false;
    if (j.state === 'error') {
      if (/уже є/.test(j.error) && confirm(t('mods.replaceB42'))) return convertMod(path, true);
      m.innerHTML = `<span class="bad">${esc(j.error)}</span>`; return;
    }
    const r = j.result, mp = r.maps;
    m.innerHTML = t('mods.convDone', r.ok ? t('common.doneOk') : t('mods.notAllBuilt'), esc(r.mod_id), mp.map(x => t('mods.convCells', esc(x.name), x.cells_b41, x.cells_b42, x.buildings, x.compiled ? '' : t('mods.notBuilt'))).join('; '), r.warnings.map(w => `<div class="warn">${esc(w)}</div>`).join(''));
  };
  poll();
}
function startMovingSource(b, c) {
  startMoving({bbox: b.bbox, type: b.type}, b.bbox[0], b.bbox[1]);
  S.moving.source = {import: c.slug, key: b.key};
  S.moving.title = t('mods.putTitle', (S.types[b.type] || {}).label || t('mods.buildingWord'), b.bbox[2], b.bbox[3], c.name);
  $('#placingName').textContent = t('mods.putPrefix') + S.moving.title;
  $('#status').textContent = t('mods.putHint');
  tab('object');
}
// ---- the building library from Steam Workshop: pick (top N, or one by one), see the size, download with SteamCMD
const WS_ST = {new: t('ws.stNew'), have: t('ws.stHave'), update: t('ws.stUpdate'), steam: t('ws.stSteam'), gone: t('ws.stGone')};
S.ws = {limit: 50, sel: new Set(), data: null, q: ''};
const mb = b => b >= 2 ** 30 ? (b / 2 ** 30).toFixed(1) + t('common.gb') : Math.max(1, Math.round(b / 2 ** 20)) + t('common.mb');
async function openWorkshop(refresh) {
  modal(t('ws.loading', S.ws.limit ? '' : t('ws.allSlow')));
  try { S.ws.data = await api('workshop_list', {limit: S.ws.limit, refresh: !!refresh}); }
  catch (e) { $('#ws').innerHTML = `<p class="msg bad">${esc(e.message)}</p>`; return; }
  S.ws.sel = new Set([...S.ws.sel].filter(i => S.ws.data.items.some(x => x.id === i && wsCan(x))));
  renderWorkshop();
  if (S.ws.data.job && S.ws.data.job.state === 'running') pollWorkshop();
}
const wsCan = x => x.state === 'new' || x.state === 'update';
function renderWorkshop() {
  const d = S.ws.data, q = S.ws.q.toLowerCase();
  const items = d.items.filter(x => !q || (x.title || '').toLowerCase().includes(q) || x.id.includes(q));
  const tops = [20, 50, 100, 200, 500];
  $('#ws').innerHTML = t('ws.page', d.total, tops.map(n => t('ws.top', n, S.ws.limit === n ? 'primary' : '', n)).join(''), !S.ws.limit ? 'primary' : '', esc(S.ws.q), d.items.filter(x => x.state === 'new').length, d.counts.update, d.counts.have, d.counts.steam, d.counts.update, items.map(x => t('ws.row', x.id, S.ws.sel.has(x.id) ? 'checked' : '', wsCan(x) ? '' : 'disabled', wsCan(x) ? '' : t('ws.alreadyHave'), x.rank, x.preview ? `<img loading="lazy" src="${esc(x.preview)}?imw=96&imh=96&impolicy=Letterbox">` : '<span></span>', esc(x.title || x.id), esc((x.builds || []).join(', ') || t('ws.noBuild')), x.in_library ? t('ws.inLib') : '', x.size ? mb(x.size) : '', x.state, WS_ST[x.state] || x.state, x.id, x.id)).join(''));
  $$('#ws [data-top]').forEach(b => b.onclick = () => { S.ws.limit = +b.dataset.top || null; openWorkshop(); });
  $('#wsQ').oninput = e => { S.ws.q = e.target.value; const p = e.target.selectionStart; renderWorkshop();
    const i = $('#wsQ'); i.focus(); i.setSelectionRange(p, p); };
  $('#wsRe').onclick = () => openWorkshop(true);
  $('#wsAllNew').onclick = () => { d.items.filter(x => x.state === 'new').forEach(x => S.ws.sel.add(x.id)); renderWorkshop(); };
  $('#wsAllUp').onclick = () => { d.items.filter(x => x.state === 'update').forEach(x => S.ws.sel.add(x.id)); renderWorkshop(); };
  $('#wsNone').onclick = () => { S.ws.sel.clear(); renderWorkshop(); };
  $$('#ws input[data-id]').forEach(c => c.onchange = () => { c.checked ? S.ws.sel.add(c.dataset.id) : S.ws.sel.delete(c.dataset.id); wsSum(); });
  $('#wsGo').onclick = wsDownload;
  $$('#ws [data-info]').forEach(b => b.onclick = e => { e.preventDefault(); wsInfo(b.dataset.info); });
  $$('#ws [data-steam]').forEach(b => b.onclick = e => { e.preventDefault();
    window.open('https://steamcommunity.com/sharedfiles/filedetails/?id=' + b.dataset.steam, '_blank'); });
  $$('#ws .wsrow img').forEach(im => {   // hold the mouse over a picture: it grows
    let t; im.onmouseenter = e => { t = setTimeout(() => wsPeek(im, e), 700); };
    im.onmouseleave = () => { clearTimeout(t); const p = $('#wsPeek'); if (p) p.remove(); };
  });
  $('#wsJob').innerHTML = wsJobHtml(d.job);
  wsSum();
}
function wsPeek(im, e) {
  const p = document.createElement('img'); p.id = 'wsPeek'; p.src = im.src.split('?')[0] + '?imw=512&imh=512&impolicy=Letterbox';
  const r = im.getBoundingClientRect(); p.style.left = (r.right + 10) + 'px'; p.style.top = Math.max(8, r.top - 120) + 'px';
  document.body.appendChild(p);
}
const wsDate = s => s ? new Date(s * 1000).toLocaleDateString(LOCALE) : '—';
async function wsInfo(id) {
  let box = $('#wsInfo'); if (!box) { box = document.createElement('div'); box.id = 'wsInfo'; $('#ws').appendChild(box); }
  $('#ws').style.position = 'relative';
  box.innerHTML = t('ws.readingPage');
  let c; try { c = await api('workshop_info', {item_id: id}); } catch (e) { box.innerHTML = t('ws.errorBack', esc(e.message)); $('#wiBack').onclick = () => box.remove(); return; }
  const it = (S.ws.data.items.find(x => x.id === id) || {}), lib = c.here && c.here.library;
  box.innerHTML = t('ws.info', esc(c.title), c.pictures.length ? `<img class="big" id="wiBig" src="${esc(c.pictures[0])}">
      <div class="gal">${c.pictures.map((p, i) => `<img data-i="${i}" class="${i ? '' : 'on'}" loading="lazy" src="${esc(p)}?imw=200&imh=120&impolicy=Letterbox">`).join('')}</div>` : '', mb(c.size), c.subs.toLocaleString(LOCALE), wsDate(c.created), wsDate(c.updated), esc(c.tags.join(', ')), c.here ? (c.here.where === 'steam' ? t('ws.haveSteam') : t('ws.haveDl'))
        + (lib ? t('ws.libCounts', lib.counts.buildings, lib.counts.new, esc(lib.maps.join(', '))) : t('ws.noMaps'))
      : t('ws.notDl'), lib ? t('ws.btnLib') : '', it.state === 'new' || it.state === 'update' ? `<button id="wiPick">${S.ws.sel.has(id) ? t('ws.unselect') : t('ws.select')}</button>` : '', esc(c.description) || '—');
  $('#wiBack').onclick = () => box.remove();
  $('#wiSteam').onclick = () => window.open(c.url, '_blank');
  $$('#wsInfo .gal img').forEach(g => g.onclick = () => { $('#wiBig').src = c.pictures[+g.dataset.i];
    $$('#wsInfo .gal img').forEach(o => o.classList.toggle('on', o === g)); });
  if ($('#wiLib')) $('#wiLib').onclick = () => { $('#modal').classList.add('hidden'); tab('catalog');
    document.querySelector('#catKind [data-k=mods]').click(); openMod(c.here.path); };
  if ($('#wiPick')) $('#wiPick').onclick = () => { S.ws.sel.has(id) ? S.ws.sel.delete(id) : S.ws.sel.add(id); box.remove(); renderWorkshop(); };
}
function wsSum() {
  const d = S.ws.data, picked = d.items.filter(x => S.ws.sel.has(x.id));
  const bytes = picked.reduce((a, x) => a + (x.size || 0), 0), over = bytes > d.free_bytes - 2 ** 30;
  $('#wsSum').innerHTML = t('ws.sum', picked.length, mb(bytes), mb(d.free_bytes))
    + (over ? t('ws.noFit') : '');
  $('#wsGo').disabled = !picked.length || over || (d.job && d.job.state === 'running');
}
async function wsDownload() {
  const ids = [...S.ws.sel];
  S.ws.reloaded = false;
  try { S.ws.data.job = await api('workshop_download', {ids}); S.ws.sel.clear(); wsSum(); pollWorkshop(); }
  catch (e) { $('#wsJob').innerHTML = `<p class="msg bad">${esc(e.message)}</p>`; }
}
async function pollWorkshop() {
  const j = await api('workshop_status', {});
  if (S.ws.data) S.ws.data.job = j;
  const box = $('#wsJob');
  if (box) box.innerHTML = wsJobHtml(j);
  if (j.state === 'running') setTimeout(pollWorkshop, 2500);
  else if (j.state === 'done' && S.ws.data && !S.ws.reloaded) { S.ws.reloaded = true; S.mods = null; openWorkshop(); }
}
function wsJobHtml(j) {
  if (!j) return '';
  return j.state === 'running'
    ? t('ws.downloading', j.done, j.total, mb(j.bytes || 0), esc((j.current || []).slice(0, 3).join(', ')))
    : j.state === 'done' ? t('ws.done', j.ok.length, j.failed.length, j.skipped.length, j.library.filter(x => !x.error).length, j.library.reduce((a, x) => a + (x.buildings || 0), 0), j.failed.map(f => `<div class="muted">✗ ${esc(f.id)}: ${esc(f.why)}</div>`).join(''), j.library.filter(x => x.error).map(x => t('ws.notMap', esc(x.name))).join(''))
    : j.state === 'error' ? `<p class="msg bad">${esc(j.error || t('common.error'))}</p>` : '';
}
async function checkWorkshopUpdates() {   // when the editor starts: newer versions of downloaded maps
  try { S.wsUpdates = (await api('workshop_updates', {})).updates; if (S.catKind === 'mods' && !S.modCat) renderMods(); }
  catch (e) { /* offline: no badge */ }
}
// ---- move a game house to a new place (a map mod: the mod's own copy of that 256x256 cell)
function startMoving(b, X, Y) {
  stopPlacing();
  S.moving = {src: [X, Y], w: b.bbox[2], h: b.bbox[3], m: 6,
    title: `${(S.types[b.type] || {}).label || t('move.houseWord')} ${b.bbox[2]}×${b.bbox[3]}`};
  $('#placingName').textContent = t('move.prefix') + S.moving.title;
  $('#placingHint').textContent = t('move.click');
  $('#placing').classList.remove('hidden'); cv.classList.add('placing');
  if (S.view === '3d') setView('terrain');
  if (S.s < 1) S.s = 1.5;
  $('#status').textContent = t('move.hint');
  redraw();
}
function moveCorner(X, Y) { return [X - (S.moving.w >> 1), Y - (S.moving.h >> 1)]; }
async function moveCheckAt(x, y) {
  const mv = S.moving; if (!mv) return;
  const box = $('#check'); box.classList.remove('hidden');
  box.innerHTML = t('move.checking');
  S.ghost = [x, y]; redraw();
  try {
    const r = await api('house_move_check', {src_x: mv.src[0], src_y: mv.src[1], dst_x: x, dst_y: y,
      mod_id: S.project.mod_id || null, margin: mv.m, source: mv.source || null});
    S.lastMove = {x, y, r}; redraw();
    const head = {ok: t('check.free'), warn: t('check.warn'), block: t('check.no')}[r.status];
    const cell = r.dest_cell.join(',');
    box.innerHTML = t('move.check', r.status, head, esc(mv.title), x, y, cell, r.problems.map(p => `<li class="bad">${esc(p)}</li>`).join(''), r.warnings.map(p => `<li class="warn">${esc(p)}</li>`).join(''), cell, mv.m, r.status === 'block' ? 'disabled' : '');
    $('#mvDo').onclick = () => doMove(x, y);
    $('#mvCancel').onclick = stopPlacing;
    $('#mvLook').onclick = () => closeup(x - mv.m - 4, y - mv.m - 4, mv.w + 2 * mv.m + 8, mv.h + 2 * mv.m + 8,
      [{x, y, w: mv.w, h: mv.h, label: t('move.lblHouse'), color: MOVE_COL},
       {x: x - mv.m, y: y - mv.m, w: mv.w + 2 * mv.m, h: mv.h + 2 * mv.m, label: t('move.lblYard'), color: '#ffa040'}]);
  } catch (e) { box.innerHTML = t('common.errorClose', esc(e.message)); }
}
async function doMove(x, y) {
  const mv = S.moving; if (!mv) return;
  if (!S.project.mod_id && !(await newProject())) return;
  const box = $('#check'); box.classList.remove('hidden');
  box.innerHTML = t('move.doing');
  try {
    const r = await api('house_move', {mod_id: S.project.mod_id, src_x: mv.src[0], src_y: mv.src[1], dst_x: x, dst_y: y, margin: mv.m,
      source: mv.source || null});
    const res = r.result;
    if (!res.copied) throw new Error((res.problems || []).join(' ') || t('common.cellFailed'));
    stopPlacing(); setProject(r.project); loadProjects(S.project.mod_id);
    const px = mv.source ? x + 1 : mv.src[0] + res.shift[0], py = mv.source ? y + 1 : mv.src[1] + res.shift[1];
    goTo(x + mv.w / 2, y + mv.h / 2, Math.max(S.s, 4));
    box.classList.remove('hidden');
    box.innerHTML = t('move.done', res.rooms, res.squares, res.trees_cut, esc(S.project.mod_id), mv.source ? '' : t('move.btnDemolishOld'));
    $('#mvClose').onclick = () => box.classList.add('hidden');
    if ($('#mvDemolish')) $('#mvDemolish').onclick = () => demolishAsk(mv.src[0], mv.src[1]);
    $('#mvBase').onclick = async () => { box.classList.add('hidden'); await showObject(px, py); if ($('#addBasement')) houseBasements(px, py); };
  } catch (e) { box.innerHTML = t('common.errorClose', esc(e.message)); }
}
async function removeMoved(i) {
  if (!confirm(t('move.confirmRemove', i + 1))) return;
  $('#status').innerHTML = t('move.removing');
  try {
    const r = await api('house_move_remove', {mod_id: S.project.mod_id, index: i});
    S.selected = null; setProject(r.project); loadProjects(S.project.mod_id); $('#objectInfo').innerHTML = t('move.removed');
    $('#status').textContent = t('move.removedStatus');
  } catch (e) { $('#status').textContent = e.message; }
}
// ---- clear an area of trees and bushes (a map mod, like moving and demolishing)
function clearRect(a, b) {
  const x = Math.min(a[0], b[0]), y = Math.min(a[1], b[1]);
  return [x, y, Math.abs(a[0] - b[0]) + 1, Math.abs(a[1] - b[1]) + 1];
}
function startClearing(X, Y) {
  stopPlacing();
  S.clearing = {a: null, b: null};
  $('#placingName').textContent = t('clear.title');
  $('#placingHint').textContent = t('clear.click');
  $('#placing').classList.remove('hidden'); cv.classList.add('placing');
  if (S.s < 2) goTo(X, Y, 3);
  redraw();
}
async function clearAsk(x, y, w, h, what) {
  what = what || 'all';
  const box = $('#check'); box.classList.remove('hidden');
  box.innerHTML = t('clear.counting');
  try {
    const r = await api('area_clear_check', {x, y, w, h, what, mod_id: S.project.mod_id || null});
    const c = r.counts;
    box.innerHTML = t('clear.check', r.status === 'block' ? 'block' : 'ok', r.status === 'block' ? t('clear.cannot') : t('clear.ask'), w, h, x, y, c.trees, c.bushes, c.undergrowth, what === 'all' ? 'checked' : '', what === 'trees' ? 'checked' : '', r.problems.map(p => `<li class="bad">${esc(p)}</li>`).join(''), r.warnings.map(p => `<li class="warn">${esc(p)}</li>`).join(''), r.status === 'block' ? 'disabled' : '');
    $$('input[name=clWhat]').forEach(el => el.onchange = () => clearAsk(x, y, w, h, el.value));
    $('#clDo').onclick = () => doClear(x, y, w, h, what);
    $('#clCancel').onclick = () => { box.classList.add('hidden'); stopPlacing(); };
    $('#clLook').onclick = () => closeup(x - 6, y - 6, w + 12, h + 12, [{x, y, w, h, label: t('clear.lblClear'), color: CLEAR_COL}]);
  } catch (e) { box.innerHTML = t('common.errorClose', esc(e.message)); }
}
async function doClear(x, y, w, h, what) {
  if (!S.project.mod_id && !(await newProject())) return;
  const box = $('#check'); box.classList.remove('hidden');
  box.innerHTML = t('clear.doing');
  try {
    const r = await api('area_clear', {mod_id: S.project.mod_id, x, y, w, h, what});
    const res = r.result;
    if (!res.copied) throw new Error((res.problems || []).join(' ') || t('common.cellFailed'));
    S.clearing = null; $('#placing').classList.add('hidden'); cv.classList.remove('placing');
    setProject(r.project); loadProjects(S.project.mod_id);
    box.innerHTML = t('clear.done', res.removed, esc(S.project.mod_id));
    $('#clClose').onclick = () => box.classList.add('hidden');
    $('#clLook2').onclick = () => closeup(x - 6, y - 6, w + 12, h + 12, [{x, y, w, h, label: t('clear.lblCleared'), color: CLEAR_COL}]);
    redraw();
  } catch (e) { box.innerHTML = t('common.errorClose', esc(e.message)); }
}
async function unclearArea(i) {
  if (!confirm(t('clear.confirmBack', i + 1))) return;
  $('#status').innerHTML = t('clear.backDoing');
  try {
    const r = await api('area_clear_remove', {mod_id: S.project.mod_id, index: i});
    S.selected = null; setProject(r.project); loadProjects(S.project.mod_id); $('#objectInfo').innerHTML = t('clear.backDone');
    $('#status').textContent = t('clear.backStatus');
  } catch (e) { $('#status').textContent = e.message; }
}
// ---- take a game house off the map (also a map mod: its cell is built again without the house)
async function demolishAsk(X, Y) {
  const box = $('#check'); box.classList.remove('hidden');
  box.innerHTML = t('dem.checking');
  try {
    const r = await api('house_demolish_check', {x: X, y: Y, mod_id: S.project.mod_id || null});
    const b = r.building, [ax, ay, aw, ah] = r.area;
    const head = r.status === 'block' ? t('dem.cannot') : t('dem.ask');
    const nrooms = Object.entries(b.rooms).filter(([n]) => n !== 'emptyoutside').reduce((a, [, c]) => a + c, 0);
    box.innerHTML = t('dem.check', r.status === 'block' ? 'block' : 'warn', head, esc((S.types[b.type] || {}).label || b.type), b.bbox[2], b.bbox[3], b.floors, nrooms, b.cell.join(','), r.problems.map(p => `<li class="bad">${esc(p)}</li>`).join(''), r.warnings.map(p => `<li class="warn">${esc(p)}</li>`).join(''), r.status === 'block' ? 'disabled' : '');
    $('#dmDo').onclick = () => doDemolish(X, Y);
    $('#dmCancel').onclick = () => box.classList.add('hidden');
    $('#dmLook').onclick = () => closeup(ax - 6, ay - 6, aw + 12, ah + 12,
      [{x: ax, y: ay, w: aw, h: ah, label: t('dem.lbl'), color: GONE_COL}]);
  } catch (e) { box.innerHTML = t('common.errorClose', esc(e.message)); }
}
async function doDemolish(X, Y) {
  if (!S.project.mod_id && !(await newProject())) return;
  const box = $('#check'); box.classList.remove('hidden');
  box.innerHTML = t('dem.doing');
  try {
    const r = await api('house_demolish', {mod_id: S.project.mod_id, x: X, y: Y});
    const res = r.result;
    if (!res.copied) throw new Error((res.problems || []).join(' ') || t('common.cellFailed'));
    setProject(r.project); loadProjects(S.project.mod_id); S.selected = null;
    $('#objectInfo').innerHTML = t('dem.doneEmpty');
    box.innerHTML = t('dem.done', res.rooms, res.squares_cleared, esc(S.project.mod_id));
    $('#dmClose').onclick = () => box.classList.add('hidden');
    redraw();
  } catch (e) { box.innerHTML = t('common.errorClose', esc(e.message)); }
}
async function restoreDemolished(i) {
  if (!confirm(t('dem.confirmBack', i + 1))) return;
  $('#status').innerHTML = t('dem.backDoing');
  try {
    const r = await api('house_demolish_remove', {mod_id: S.project.mod_id, index: i});
    S.selected = null; setProject(r.project); loadProjects(S.project.mod_id); $('#objectInfo').innerHTML = t('dem.backDone');
    $('#status').textContent = t('dem.backStatus');
  } catch (e) { $('#status').textContent = e.message; }
}
async function checkAt(X, Y, it) {
  it = it || S.placing;
  const box = $('#check'); box.classList.remove('hidden');
  box.innerHTML = t('check.checking');
  try {
    const r = await api('check', {name: it.name, x: X, y: Y, mod_id: S.project.mod_id || null});
    S.lastCheck = {x: X, y: Y, r}; S.ghost = [X, Y]; redraw();
    const head = {ok: t('check.free'), warn: t('check.warn'), block: t('check.no')}[r.status];
    box.innerHTML = t('check.result', r.status, head, esc(it.title), X, Y, r.z_range ? r.z_range.join('…') : '?', r.problems.map(p => `<li class="bad">${esc(p)}</li>`).join(''), r.warnings.map(p => `<li class="warn">${esc(p)}</li>`).join(''), r.status === 'block' ? 'disabled' : '');
    $('#chkAdd').onclick = () => { addPlacement(it.name, X, Y); stopPlacing(); };
    $('#chkCancel').onclick = stopPlacing;
    $('#chkLook').onclick = () => {
      const f = r.footprint;
      closeup(f.x - 6, f.y - 6, f.w + 12, f.h + 12, [{x: f.x, y: f.y, w: f.w, h: f.h, label: it.title, color: '#ff4040'},
        {x: X - 1, y: Y - 1, w: 3, h: 3, label: t('check.lblEntry'), color: '#ffa040'}]);
    };
    return r;
  } catch (e) { box.innerHTML = t('common.errorClose', esc(e.message)); }
}

// ------------------------------------------------------------------ stashes, cars, safe zones, start point
const STASH_COL = '#f2c14e', CAR_COL = '#5fb3ff', SAFE_COL = '#3fbf6a';
function hasExtras(p) { return !!((p.stashes || []).length || (p.vehicles || []).length || (p.safe_zones || []).length || p.spawn || (p.game_zones || []).length); }
async function extrasCat() { return S.extrasCat || (S.extrasCat = await api('extras')); }
function extrasHere(X, Y) {
  const box = document.createElement('div'); box.className = 'addhere';
  box.innerHTML = t('extras.menu');
  $('#objectInfo').appendChild(box);
  box.querySelectorAll('button[data-x]').forEach(b => b.onclick = () => extraDialog(b.dataset.x, X, Y, 0));
  box.querySelectorAll('button[data-draw]').forEach(b => b.onclick = () => startZone(b.dataset.draw));
}
async function ensureProject() { return S.project.mod_id || await newProject(); }
async function extraDialog(kind, X, Y, z) {
  if (!(await ensureProject())) return;
  const c = await extrasCat();
  const where = `${X}, ${Y}${z ? t('extras.level', z) : ''}`;
  const kitsHtml = c.kits.map(k => `<label><input type="checkbox" value="${k.id}" ${c.default_kits.includes(k.id) ? 'checked' : ''}>
    <span>${esc(nm(k))}<small>${k.items.slice(0, 4).map(i => i[0].replace('Base.', '')).join(', ')}${k.items.length > 4 ? '…' : ''}</small></span></label>`).join('');
  const body = {
    stash: t('extras.stashDlg', where, kitsHtml),
    vehicle: t('extras.carDlg', where, c.vehicles.map(v => `<option value="${v.script}">${esc(nm(v))}</option>`).join('')),
    zone: t('extras.zoneDlg', where, c.zone_r[0], c.zone_r[1]),
    spawn: t('extras.spawnDlg', where),
  }[kind];
  modal(t('extras.dlg', body));
  if ($('#exR')) $('#exR').oninput = e => { $('#exRv').textContent = e.target.value; };
  $('#exOk').onclick = async () => {
    const a = {mod_id: S.project.mod_id, kind, x: X, y: Y, z};
    if (kind === 'stash') a.kits = [...document.querySelectorAll('.kits input:checked')].map(i => i.value);
    if (kind === 'vehicle') { a.script = $('#exCar').value; a.dir = $('#exDir').value; }
    if (kind === 'zone') a.r = +$('#exR').value;
    try {
      const r = await api('extra_add', a);
      setProject(r); $('#modal').classList.add('hidden'); tab('project');
      msg(esc(t('extras.added') + (r.check_warnings || []).join(' ')) + t(EMBEDDED ? 'extras.saveHintHost' : 'extras.saveHint'),
        (r.check_warnings || []).length ? 'bad' : 'ok');
    } catch (e) { $('#exMsg').className = 'msg bad'; $('#exMsg').textContent = e.message; }
  };
}
async function furnishDialog(i) {
  const c = await extrasCat(), q = S.project.placements[i];
  const it = S.catalog.find(x => x.name === q.basement) || {title: q.basement};
  modal(t('extras.furnishDlg', esc(it.title), c.kits.map(k => `<label><input type="checkbox" value="${k.id}" ${c.default_kits.includes(k.id) ? 'checked' : ''}><span>${esc(nm(k))}</span></label>`).join(''), c.zone_r[1]));
  $('#exR').oninput = e => { $('#exRv').textContent = e.target.value; };
  $('#exOk').onclick = async () => {
    let r = +$('#exR').value; if (r && r < c.zone_r[0]) r = c.zone_r[0];
    try {
      const p = await api('bunker_furnish', {mod_id: S.project.mod_id, index: i, zone_r: r, spawn: $('#fuSpawn').checked,
        kits: [...document.querySelectorAll('.kits input:checked')].map(x => x.value)});
      setProject(p); $('#modal').classList.add('hidden');
      const f = p.furnished;
      msg(esc(t('extras.furnished', f.z, f.room)) + '\n' + p.extras.map(esc).join('\n')
        + t(EMBEDDED ? 'extras.saveHintHost' : 'extras.saveHint'), 'ok');
    } catch (e) { $('#exMsg').className = 'msg bad'; $('#exMsg').textContent = e.message; }
  };
}
function renderExtras() {
  const p = S.project, c = S.extrasCat;
  const kitName = id => c ? nm(c.kits.find(k => k.id === id) || {uk: id}).toLowerCase() : id;
  const carName = s => c ? nm(c.vehicles.find(v => v.script === s) || {uk: s}) : s.replace('Base.', '');
  const lvl = z => z ? t('extras.dotLevel', z) : '';
  const rows = [
    ...(p.stashes || []).map((e, i) => ({k: 'stash', i, x: e.x, y: e.y, col: STASH_COL, t: t('extras.stashN', i + 1), s: `${e.x}, ${e.y}${lvl(e.z)} · ${e.kits.map(kitName).join(', ')}`})),
    ...(p.vehicles || []).map((e, i) => ({k: 'vehicle', i, x: e.x, y: e.y, col: CAR_COL, t: carName(e.script), s: t('extras.carLine', e.x, e.y)})),
    ...(p.safe_zones || []).map((e, i) => ({k: 'zone', i, x: e.x, y: e.y, col: SAFE_COL, t: t('extras.zoneN', i + 1), s: t('extras.zoneLine', e.r, e.x, e.y)})),
    ...(p.spawn ? [{k: 'spawn', i: 0, x: p.spawn.x, y: p.spawn.y, col: '#fff', t: t('extras.spawnTitle'), s: t('extras.spawnLine', p.spawn.x, p.spawn.y, lvl(p.spawn.z))}] : []),
  ];
  $('#projExtras').innerHTML = rows.length ? t('extras.head', rows.length, rows.map(r => t('extras.item', r.k, r.i, r.col, esc(r.t), esc(r.s))).join('')) : '';
  $$('#projExtras .item').forEach(el => el.querySelectorAll('button').forEach(b => b.onclick = async ev => {
    ev.stopPropagation(); const r = rows.find(x => x.k === el.dataset.k && x.i === +el.dataset.i);
    if (b.dataset.act === 'go') { if (S.view === '3d') setView('terrain'); goTo(r.x, r.y, Math.max(S.s, 4)); }
    if (b.dataset.act === 'del') setProject(await api('extra_remove', {mod_id: p.mod_id, kind: r.k, index: r.i}));
  }));
  if (!c && rows.length) extrasCat().then(renderExtras);
}
function drawExtras() {
  const p = S.project;
  const label = (x, y, t, col) => {
    const [lx, ly] = toScreen(x, y);
    ctx.font = '600 12px Segoe UI'; ctx.lineWidth = 3; ctx.strokeStyle = '#000';
    ctx.strokeText(t, lx + 8, ly + 4); ctx.fillStyle = col; ctx.fillText(t, lx + 8, ly + 4);
  };
  (p.safe_zones || []).forEach(z => {
    rectPath(z.x - z.r, z.y - z.r, 2 * z.r + 1, 2 * z.r + 1); ctx.fillStyle = 'rgba(63,191,106,.10)'; ctx.fill();
    ctx.lineWidth = 2; ctx.strokeStyle = SAFE_COL; ctx.setLineDash([8, 5]); ctx.stroke(); ctx.setLineDash([]);
    label(z.x + z.r + 1, z.y - z.r, t('map.lblZone'), SAFE_COL);
  });
  (p.vehicles || []).forEach(v => {
    const ns = v.dir === 'N' || v.dir === 'S';
    rectPath(ns ? v.x - 1 : v.x - 2, ns ? v.y - 2 : v.y - 1, ns ? 3 : 5, ns ? 5 : 3);
    ctx.fillStyle = 'rgba(95,179,255,.35)'; ctx.fill(); ctx.lineWidth = 2; ctx.strokeStyle = CAR_COL; ctx.stroke();
    label(v.x + 3, v.y, t('map.lblCar'), CAR_COL);
  });
  const dot = (x, y, col, sq) => {
    const [sx, sy] = toScreen(x + 0.5, y + 0.5), r = Math.max(5, Math.min(10, S.s * 2.5));
    ctx.beginPath(); if (sq) ctx.rect(sx - r, sy - r, 2 * r, 2 * r); else ctx.arc(sx, sy, r, 0, 7);
    ctx.fillStyle = col; ctx.fill(); ctx.strokeStyle = '#000'; ctx.lineWidth = 1.5; ctx.stroke();
  };
  (p.stashes || []).forEach(e => { dot(e.x, e.y, STASH_COL, true); label(e.x + 1, e.y, t('map.lblStash') + (e.z ? ` (${e.z})` : ''), STASH_COL); });
  if (p.spawn) { dot(p.spawn.x, p.spawn.y, '#fff'); label(p.spawn.x + 1, p.spawn.y + 1, t('map.lblStart') + (p.spawn.z ? ` (${p.spawn.z})` : ''), '#fff'); }
}

// ------------------------------------------------------------------ game zones: parking, zombie types, terrain
const ZONE_COL = {ParkingStall: '#5fb3ff', ZombiesType: '#ff6fae', TownZone: '#d9a566', TrailerPark: '#c98f5a', Farm: '#e3cf57',
  FarmLand: '#b9c04a', Forest: '#4fb35f', DeepForest: '#2f8a48', Vegitation: '#86c96a', Nav: '#9aa1ad'};
async function zonesCat() { return S.zonesCat || (S.zonesCat = await api('zones')); }
const zoneType = id => nm((S.zonesCat || {types: []}).types.find(x => x.id === id) || {uk: id});
const zoneName = q => { const l = ((S.zonesCat || {names: {}}).names[q.type] || []).find(x => x.id === q.name); return l ? nm(l) : q.name; };
async function startZone(shape, index) {
  stopPlacing();
  await zonesCat();
  const old = index === undefined ? null : S.project.game_zones[index];
  S.zoning = {shape, pts: [], done: false, index, f: old ? {type: old.type, name: old.name, dir: old.dir || 'N', face: old.face !== false}
    : S.zoneLast || {type: 'ParkingStall', name: 'parkingstall', dir: 'N', face: true}};
  $('#placingName').textContent = t('zone.title');
  $('#placingHint').textContent = t(shape === 'rect' ? 'zone.clickRect' : 'zone.clickPoly');
  $('#placing').classList.remove('hidden'); cv.classList.add('placing');
  if (S.view === '3d') setView('terrain');
  if (S.s < 1) { S.s = 2; redraw(); }
  redraw();
}
function editZone(i) {
  const q = S.project.game_zones[i];
  startZone(q.rect ? 'rect' : 'poly', i).then(() => {
    const z = S.zoning;
    z.pts = q.rect ? [[q.rect[0], q.rect[1]], [q.rect[0] + q.rect[2], q.rect[1] + q.rect[3]]] : q.points.map(p => p.slice());
    finishZone();
  });
}
const zoneCorner = (sx, sy) => toWorld(sx, sy).map(Math.round);   // zones are drawn on tile corners
const zoneXY = e => { const r = cv.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
function zoneRect(a, b) { return [Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.abs(a[0] - b[0]), Math.abs(a[1] - b[1])]; }
function zoneHandles() {
  const z = S.zoning; if (!z) return [];
  if (z.shape === 'poly' || z.pts.length < 2) return z.pts;
  const [a, b] = z.pts; return [a, [b[0], a[1]], b, [a[0], b[1]]];
}
function zoneHit(sx, sy) {   // the corner under the mouse
  return zoneHandles().findIndex(p => { const [x, y] = toScreen(p[0], p[1]); return Math.hypot(x - sx, y - sy) < 10; });
}
function zoneClick(e) {
  const z = S.zoning, [sx, sy] = zoneXY(e), p = zoneCorner(sx, sy);
  if (z.done) return;
  if (z.shape === 'rect') {
    if (!z.pts.length) { z.pts = [p]; $('#placingHint').textContent = t('map.pickOppositeCorner'); return redraw(); }
    if (p[0] === z.pts[0][0] || p[1] === z.pts[0][1]) return;
    z.pts = [z.pts[0], p]; return finishZone();
  }
  if (z.pts.length >= 3 && zoneHit(sx, sy) === 0) return finishZone();
  const last = z.pts[z.pts.length - 1];
  if (last && last[0] === p[0] && last[1] === p[1]) return;   // a double click
  z.pts.push(p); redraw();
}
function zoneKey(e) {   // true = the key was for the drawing
  const z = S.zoning; if (!z || z.done) return false;
  if (e.key === 'Enter' && z.shape === 'poly' && z.pts.length >= 3) { finishZone(); return true; }
  if (e.key === 'Backspace' && z.pts.length) { z.pts.pop(); redraw(); return true; }
  return false;
}
function zoneDrag(e) {
  const z = S.zoning, p = zoneCorner(...zoneXY(e)), i = z.grab;
  if (z.shape === 'poly') z.pts[i] = p;
  else {   // corners go round: 0 and 2 are the two kept points, 1 and 3 share a side with each
    const [a, b] = z.pts;
    z.pts = [[i === 0 || i === 3 ? p[0] : a[0], i === 0 || i === 1 ? p[1] : a[1]], [i === 1 || i === 2 ? p[0] : b[0], i === 2 || i === 3 ? p[1] : b[1]]];
  }
  redraw();
}
function finishZone() {
  S.zoning.done = true; $('#placingHint').textContent = t('zone.dragHint'); cv.classList.remove('placing');
  zoneForm(); zoneCheck();
}
function zoneShape() { const z = S.zoning; return z.shape === 'poly' ? {points: z.pts} : {rect: zoneRect(...z.pts)}; }
function zoneForm() {
  const z = S.zoning, f = z.f, c = S.zonesCat, opt = (id, label, on) => `<option value="${esc(id)}" ${on ? 'selected' : ''}>${esc(label)}</option>`;
  const list = c.names[f.type], known = !list || list.some(n => n.id === f.name);
  const names = !list ? '' : (known ? '' : opt(f.name, f.name, true)) + list.map(n => opt(n.id, nm(n) === n.id ? n.id : `${nm(n)} (${n.id})`, n.id === f.name)).join('');
  const box = $('#check'); box.classList.remove('hidden');
  box.innerHTML = t('zone.form', c.types.map(y => opt(y.id, nm(y), y.id === f.type)).join(''), list ? '' : 'hidden', names,
    f.type === 'ParkingStall' ? '' : 'hidden', Object.entries({N: t('zone.dirN'), S: t('zone.dirS'), E: t('zone.dirE'), W: t('zone.dirW')}).map(([d, l]) => opt(d, l, d === f.dir)).join(''), f.face ? 'checked' : '',
    z.index === undefined ? t('zone.add') : t('zone.save'));
  $('#znType').onchange = e => { f.type = e.target.value; f.name = c.names[f.type] ? c.names[f.type][0].id : ''; zoneForm(); zoneCheck(); };
  $('#znName').onchange = e => { f.name = e.target.value; zoneCheck(); };
  $('#znDir').onchange = e => { f.dir = e.target.value; zoneCheck(); };
  $('#znFace').onchange = e => { f.face = e.target.checked; zoneCheck(); };
  $('#znCancel').onclick = stopPlacing;
  $('#znDo').onclick = saveZone;
}
async function zoneCheck() {
  const z = S.zoning, no = z.no = (z.no || 0) + 1;
  $('#znDo').disabled = true;
  try {
    const r = await api('zone_check', {...z.f, ...zoneShape(), mod_id: S.project.mod_id || null, ...(z.index === undefined ? {} : {index: z.index})});
    if (S.zoning !== z || z.no !== no) return;   // an older answer
    z.r = r;
    const b = r.zone ? zoneBox(r.zone.rects) : null;
    $('#znState').innerHTML = t('zone.state', r.status, t({ok: 'zone.ok', warn: 'zone.warn', block: 'zone.block'}[r.status]),
      b ? `${b[2]}×${b[3]} · ${b[0]}, ${b[1]}` : '', r.places ? ' · ' + t('zone.places', r.places) : '',
      r.problems.map(p => `<li class="bad">${esc(p)}</li>`).join('') + r.warnings.map(p => `<li class="warn">${esc(p)}</li>`).join(''));
    $('#znDo').disabled = r.status === 'block'; redraw();
  } catch (e) { if (S.zoning === z && $('#znState')) $('#znState').innerHTML = `<p class="msg bad">${esc(e.message)}</p>`; }
}
async function saveZone() {
  const z = S.zoning;
  if (!S.project.mod_id && !(await newProject())) return;
  try {
    const a = {mod_id: S.project.mod_id, ...z.f, ...zoneShape()};
    setProject(z.index === undefined ? await api('zone_add', a) : await api('zone_edit', {...a, index: z.index}));
    S.zoneLast = z.f; stopPlacing(); tab('project'); loadProjects(S.project.mod_id);
    msg(t(z.index === undefined ? 'zone.added' : 'zone.saved') + t(EMBEDDED ? 'extras.saveHintHost' : 'extras.saveHint'), 'ok');
  } catch (e) { $('#znState').innerHTML = `<p class="msg bad">${esc(e.message)}</p>`; }
}
function zoneBox(rects) {
  const x = Math.min(...rects.map(r => r[0])), y = Math.min(...rects.map(r => r[1]));
  return [x, y, Math.max(...rects.map(r => r[0] + r[2])) - x, Math.max(...rects.map(r => r[1] + r[3])) - y];
}
function renderZones() {
  const p = S.project, zs = p.game_zones || [];
  $('#projZones').innerHTML = t('zone.head', zs.length, zs.map((q, i) => {
    const b = zoneBox(q.rects), n = q.rects.reduce((s, r) => s + r[2] * r[3], 0);
    return t('zone.item', i, ZONE_COL[q.type], i + 1, esc(zoneType(q.type)) + (q.name ? ': ' + esc(zoneName(q)) : ''),
      `${b[2]}×${b[3]} · ${b[0]}, ${b[1]}` + (q.type === 'ParkingStall' ? ' · ' + t('zone.places', Math.floor(n / 15)) : ''));
  }).join(''));
  $$('#projZones [data-draw]').forEach(b => b.onclick = () => startZone(b.dataset.draw));
  $$('#projZones .item').forEach(el => el.querySelectorAll('button').forEach(b => b.onclick = async () => {
    const i = +el.dataset.z, r = zoneBox(zs[i].rects), go = () => goTo(r[0] + r[2] / 2, r[1] + r[3] / 2, Math.max(S.s, 3));
    if (S.view === '3d') setView('terrain');
    if (b.dataset.act === 'go') go();
    if (b.dataset.act === 'edit') { go(); editZone(i); }
    if (b.dataset.act === 'del') { stopPlacing(); setProject(await api('zone_remove', {mod_id: p.mod_id, index: i})); }
  }));
  if (!S.zonesCat && zs.length) zonesCat().then(renderZones);
}
function drawZone(q, label) {
  const col = ZONE_COL[q.type];
  for (const r of q.rects) {
    rectPath(...r); ctx.fillStyle = col + '38'; ctx.fill(); ctx.lineWidth = 1; ctx.strokeStyle = col;
    if (!q.points || q.type === 'ParkingStall') ctx.stroke();
    if (q.type === 'ParkingStall' && S.s > 2) {   // the lines between the places
      const [w, h] = q.dir === 'N' || q.dir === 'S' ? [3, 5] : [5, 3];
      ctx.strokeStyle = col + '90';
      for (let x = r[0]; x < r[0] + r[2]; x += w) for (let y = r[1]; y < r[1] + r[3]; y += h) { rectPath(x, y, w, h); ctx.stroke(); }
    }
  }
  if (q.points) { polyPath(q.points.flat()); ctx.lineWidth = 2; ctx.strokeStyle = col; ctx.stroke(); }
  if (!label) return;
  const b = zoneBox(q.rects), [x, y] = toScreen(b[0] + b[2], b[1]);
  ctx.font = '600 12px Segoe UI'; ctx.lineWidth = 3; ctx.strokeStyle = '#000';
  ctx.strokeText(label, x + 6, y + 4); ctx.fillStyle = col; ctx.fillText(label, x + 6, y + 4);
}
function drawZones() {
  const z = S.zoning;
  (S.project.game_zones || []).forEach((q, i) => { if (!z || z.index !== i) drawZone(q, S.s > 0.4 ? `${i + 1}. ${q.name ? zoneName(q) : zoneType(q.type)}` : ''); });
  if (!z || !z.pts.length) return;
  if (z.done && z.r && z.r.zone && z.grab === undefined) drawZone(z.r.zone);
  const now = !z.done && S.mouseXY ? zoneCorner(...S.mouseXY) : null, bad = z.done && z.r && z.r.status === 'block';
  ctx.lineWidth = 2; ctx.strokeStyle = bad ? '#e8534a' : ZONE_COL[z.f.type]; ctx.setLineDash([6, 4]);
  if (z.shape === 'rect') { const b = z.pts[1] || now; if (b) { rectPath(...zoneRect(z.pts[0], b)); ctx.stroke(); } }
  else {
    ctx.beginPath();
    [...z.pts, ...(now ? [now] : [])].forEach((p, i) => { const [x, y] = toScreen(p[0], p[1]); if (i) ctx.lineTo(x, y); else ctx.moveTo(x, y); });
    if (z.done) ctx.closePath();
    ctx.stroke();
  }
  ctx.setLineDash([]);
  zoneHandles().forEach((p, i) => {
    const [x, y] = toScreen(p[0], p[1]);
    ctx.beginPath(); ctx.arc(x, y, i || z.done ? 5 : 7, 0, 7); ctx.fillStyle = '#fff'; ctx.fill(); ctx.strokeStyle = '#000'; ctx.lineWidth = 1.5; ctx.stroke();
  });
  if (now && z.shape === 'rect') {
    const r = zoneRect(z.pts[0], now), [x, y] = toScreen(r[0] + r[2], r[1] + r[3]);
    ctx.font = '600 13px Segoe UI'; ctx.lineWidth = 3; ctx.strokeStyle = '#000';
    ctx.strokeText(`${r[2]} × ${r[3]}`, x + 6, y + 4); ctx.fillStyle = '#fff'; ctx.fillText(`${r[2]} × ${r[3]}`, x + 6, y + 4);
  }
}

// ------------------------------------------------------------------ project (file on disk = shared with Claude via MCP)
const EMPTY = () => ({mod_id: '', name: '', map: 'Muldraugh, KY', placements: [], mtime: 0});
function setProject(p) {
  if (S.zoning && S.zoning.index !== undefined) stopPlacing();   // the zone being changed may have another number now
  S.project = p || EMPTY(); refreshProject(); refreshHistory();
}
async function refreshHistory() {
  const id = S.project.mod_id;
  const h = id ? await api('project_history?mod_id=' + encodeURIComponent(id)).catch(() => null) : null;
  S.history = h || {};
  $('#projUndo').disabled = !(h && h.undo); $('#projRedo').disabled = !(h && h.redo);
  $('#projUndo').title = h && h.undo ? t('hist.undo', esc(h.undo), h.undo_steps) : t('hist.undoNone');
  $('#projRedo').title = h && h.redo ? t('hist.redo', esc(h.redo), h.redo_steps) : t('hist.redoNone');
}
async function undoRedo(redo) {
  if (!S.project.mod_id || !(redo ? S.history?.redo : S.history?.undo)) return;
  const what = redo ? S.history.redo : S.history.undo;
  $('#status').textContent = t(redo ? 'hist.redoing' : 'hist.undoing', what);
  try {
    const p = await api(redo ? 'project_redo' : 'project_undo', {mod_id: S.project.mod_id});
    setProject(p);
    $('#status').textContent = t(redo ? 'hist.redone' : 'hist.undone', what);
  } catch (e) { alert(e.message); refreshHistory(); }
}
$('#projUndo').onclick = () => undoRedo(false);
$('#projRedo').onclick = () => undoRedo(true);
async function newProject() {
  const id = prompt(t('proj.newPrompt'), 'MyBunkers');
  if (!id) return false;
  try { setProject(await api('project_new', {mod_id: id.trim(), name: id.trim()})); await loadProjects(id.trim()); return true; }
  catch (e) { alert(e.message); return false; }
}
async function addPlacement(name, x, y) {
  if (!S.project.mod_id && !(await newProject())) return;
  try { setProject(await api('project_add', {mod_id: S.project.mod_id, name, x, y})); tab('project'); }
  catch (e) { alert(e.message); }
}
async function refreshProject() {
  const p = S.project;
  $('#projId').value = p.mod_id || ''; $('#projName').value = p.name || '';
  $('#projId').disabled = true;
  const moved = p.moved || [], gone = p.demolished || [], cut = p.cleared || [];
  $('#projCount').textContent = p.placements.length + moved.length + gone.length + cut.length
    + (p.stashes || []).length + (p.vehicles || []).length + (p.safe_zones || []).length + (p.spawn ? 1 : 0) + (p.game_zones || []).length;
  S.projChecks = p.placements.length && p.mod_id
    ? (await api('project_checks?mod_id=' + encodeURIComponent(p.mod_id)).catch(() => ({checks: []}))).checks : [];
  $('#projList').innerHTML = p.placements.map((q, i) => {
    const it = S.catalog.find(c => c.name === q.basement) || {title: q.basement};
    const c = S.projChecks[i] || {}, st = c.status || 'unk';
    const why = [...(c.problems || []), ...(c.warnings || [])].map(esc).join('<br>');
    return t('proj.placement', i, st, i + 1, esc(it.title), q.x, q.y, esc(q.basement), why ? `<div class="s">${why}</div>` : '');
  }).join('') || (moved.length || gone.length || cut.length || hasExtras(p) ? '' : t('proj.empty'));
  $('#projMoved').innerHTML = moved.length ? t('proj.movedHead', moved.length, moved.map((m, i) => t('proj.movedItem', i, MOVE_COL, i + 1, esc((S.types[m.type] || {}).label || m.type), m.floors, m.rooms, m.bbox[2], m.bbox[3], m.to[0], m.to[1], m.source ? t('proj.fromMod', esc(m.source.mod)) : t('proj.takenFrom', m.src[0], m.src[1]))).join('')) : '';
  $('#projMoved').innerHTML += gone.length ? t('proj.demHead', gone.length, gone.map((d, i) => t('proj.demItem', i, GONE_COL, i + 1, esc((S.types[d.type] || {}).label || d.type), d.floors, d.rooms, d.bbox[2], d.bbox[3], d.bbox[0], d.bbox[1])).join('')) : '';
  $('#projMoved').innerHTML += cut.length ? t('proj.clearHead', cut.length, cut.map((a, i) => t('proj.clearItem', i, CLEAR_COL, i + 1, a.rect[2], a.rect[3], a.what === 'trees' ? t('clear.treesOnly') : t('clear.everything'), a.counts.trees, a.rect[0], a.rect[1])).join('')) : '';
  $$('#projMoved .item[data-c]').forEach(el => el.querySelectorAll('button').forEach(b => b.onclick = ev => {
    ev.stopPropagation(); const i = +el.dataset.c, a = cut[i];
    if (b.dataset.act === 'go') { if (S.view === '3d') setView('terrain'); goTo(a.rect[0] + a.rect[2] / 2, a.rect[1] + a.rect[3] / 2, Math.max(S.s, 3)); }
    if (b.dataset.act === 'back') unclearArea(i);
  }));
  $$('#projMoved .item[data-d]').forEach(el => el.querySelectorAll('button').forEach(b => b.onclick = ev => {
    ev.stopPropagation(); const i = +el.dataset.d, d = gone[i];
    if (b.dataset.act === 'go') { if (S.view === '3d') setView('terrain'); goTo(d.bbox[0] + d.bbox[2] / 2, d.bbox[1] + d.bbox[3] / 2, Math.max(S.s, 4)); }
    if (b.dataset.act === 'back') restoreDemolished(i);
  }));
  $$('#projMoved .item[data-m]').forEach(el => el.querySelectorAll('button').forEach(b => b.onclick = ev => {
    ev.stopPropagation(); const i = +el.dataset.m, m = moved[i];
    if (b.dataset.act === 'go') { if (S.view === '3d') setView('terrain'); goTo(m.bbox[0] + m.bbox[2] / 2, m.bbox[1] + m.bbox[3] / 2, Math.max(S.s, 4)); }
    if (b.dataset.act === 'del') removeMoved(i);
  }));
  $$('#projList .item').forEach(el => el.querySelectorAll('button').forEach(b => b.onclick = async ev => {
    ev.stopPropagation(); const i = +el.dataset.i, q = p.placements[i];
    if (b.dataset.act === 'go') goTo(q.x + 20, q.y, Math.max(S.s, 2));
    if (b.dataset.act === 'del') setProject(await api('project_remove', {mod_id: p.mod_id, index: i}));
    if (b.dataset.act === 'furnish') furnishDialog(i);
  }));
  renderExtras();
  renderZones();
  redraw();
}
async function loadProjects(select) {
  const r = await api('projects');
  $('#projSelect').innerHTML = t('proj.openOption') +
    r.projects.map(p => `<option value="${esc(p.mod_id)}">${esc(p.name)} (${p.placements})</option>`).join('');
  if (select) $('#projSelect').value = select;
}
async function openProject(id, go) {
  setProject(await api('project?mod_id=' + encodeURIComponent(id)));
  HOST.send('project', {mod_id: id, name: S.project.name || id});
  $('#projSelect').value = id;
  const q = S.project.placements[0]; if (go && q) goTo(q.x + 20, q.y, Math.max(S.s, 1.5));
}
$('#projSelect').onchange = e => { if (e.target.value) openProject(e.target.value, true); };
$('#projNew').onclick = newProject;
$('#projName').onchange = async e => {
  if (S.project.mod_id) setProject(await api('project_set', {mod_id: S.project.mod_id, name: e.target.value}));
};
function msg(t, cls) { const m = $('#projMsg'); m.className = 'msg ' + (cls || ''); m.innerHTML = t; }
$('#projSave').onclick = async () => {
  if (!S.project.mod_id) return msg(t('proj.needMod'), 'bad');
  msg(t('proj.building'));
  try {
    const r = await api('build', {mod_id: S.project.mod_id});
    msg(t('proj.built', esc(r.mod), r.warnings.length ? '\n' + r.warnings.map(esc).join('\n') : ''), 'ok');
    loadProjects(S.project.mod_id);
  } catch (e) { msg(esc(e.message), 'bad'); }
};
$('#projGame').onclick = async () => {
  if (!S.project.mod_id) return msg(t('proj.needMod'), 'bad');
  if (EMBEDDED) return sendToHost();
  msg(t('proj.installing'));
  try {
    const r = await api('install_game', {mod_id: S.project.mod_id});
    msg(t('proj.installed', esc(r.name)) + r.steps.map(t => '• ' + esc(t)).join('\n'), 'ok');
    loadProjects(S.project.mod_id);
  } catch (e) { msg(esc(e.message), 'bad'); }
};
$('#projTest').onclick = async () => {
  const pp = S.project, mapEdits = (pp.cleared || []).length + (pp.demolished || []).length + (pp.moved || []).length;
  if (!pp.mod_id || (!pp.placements.length && !mapEdits && !hasExtras(pp)))
    return msg(t('test.needContent'), 'bad');
  msg(t('test.starting'));
  try {
    const job = await api('test', {mod_id: S.project.mod_id});
    const poll = async () => {
      const s = await api('test?id=' + encodeURIComponent(job.id));
      if (s.state === 'running') return setTimeout(poll, 3000);
      if (s.state === 'error') return msg(esc(s.error), 'bad');
      const v = s.result || {};
      if (s.kind) {
        const txt = {cleared: s.ok ? t('test.clearOk', 2 * s.radius + 1, 2 * s.radius + 1) : t('test.clearBad', s.trees),
          demolished: s.ok ? t('test.demOk') : t('test.demBad', esc(s.rooms.join(', '))),
          moved: s.ok ? t('test.moveOk', esc(s.rooms.join(', '))) : t('test.moveBad'),
          extras: (s.extras.lines || []).map(esc).join('\n')}[s.kind];
        msg(txt, s.ok ? 'ok' : 'bad');
        if (s.screenshot) $('#projMsg').insertAdjacentHTML('beforeend', `<img data-zoom style="width:100%;margin-top:8px" src="file?path=${encodeURIComponent(s.screenshot)}">`);
        return;
      }
      msg((s.bunker_found ? t('test.ok', esc(s.rooms.join(', '))) : t('test.bad')) +
        t('test.floors', esc(v.floor_squares_by_level || '?')) +
        (s.extras && s.extras.lines.length ? '\n' + s.extras.lines.map(esc).join('\n') : ''),
        s.bunker_found && (!s.extras || s.extras.ok) ? 'ok' : 'bad');
      if (s.screenshot) $('#projMsg').insertAdjacentHTML('beforeend', `<img data-zoom style="width:100%;margin-top:8px" src="file?path=${encodeURIComponent(s.screenshot)}">`);
    };
    poll();
  } catch (e) { msg(esc(e.message), 'bad'); }
};

// changes made by Claude (MCP) land in the same file: pick them up
async function syncLoop() {
  try {  // «Відкрити в редакторі» from the server configurator: POST /api/goto {mod, x, y}
    const g = await api('goto_poll');
    if (S.gotoSeq === undefined) S.gotoSeq = g.seq;
    else if (g.seq > S.gotoSeq) {
      S.gotoSeq = g.seq;
      if (g.mod) { await loadProjects(g.mod); await openProject(g.mod, g.x == null); tab('project'); }
      if (g.x != null && g.y != null) goTo(g.x, g.y, Math.max(S.s, 2));
    }
  } catch (e) { /* server busy or project missing */ }
  try {
    if (S.project.mod_id) {
      const r = await api('project_mtime?mod_id=' + encodeURIComponent(S.project.mod_id));
      if (r.mtime && r.mtime !== S.project.mtime) {
        await openProject(S.project.mod_id, false);
        $('#status').textContent = t('proj.changedOutside'); setTimeout(status, 4000);
      }
    }
  } catch (e) { /* server busy */ }
  setTimeout(syncLoop, 1500);
}

// ------------------------------------------------------------------ first run: game, PZ Mapping Tools, tiles
const SETUP_NAMES = {game: 'Project Zomboid', tools: 'PZ Mapping Tools', tiles: t('setup.tiles'), ini: t('setup.ini')};
async function ensureSetup() {
  let st;
  try { st = await api('setup'); } catch (e) { return; }
  if (st.ready) return;
  const box = $('#setup'); box.classList.remove('hidden');
  const draw = st => {
    $('#setupWork').textContent = st.work;
    $('#setupList').innerHTML = Object.entries(st.checks).map(([k, c]) =>
      `<li class="${c.ok ? 'ok' : 'no'}"><b>${c.ok ? '✓' : '…'}</b>${esc(SETUP_NAMES[k] || k)}<small>${esc(c.path)}</small></li>`).join('');
    $('#setupStep').innerHTML = st.error ? `<span style="color:var(--bad)">${esc(st.error)}</span>` :
      st.running ? `${esc(st.step)} ${esc(st.progress)}` : '';
    $('#setupLog').textContent = (st.log || []).join('\n');
    $('#setupGo').disabled = !!st.running || !st.checks.game.ok;
    if (!st.checks.game.ok) $('#setupStep').innerHTML = t('setup.noGame');
  };
  draw(st);
  await new Promise(done => {
    const poll = async () => {
      try { st = await api('setup'); draw(st); } catch (e) { /* busy */ }
      if (st.ready && !st.running) return done();
      setTimeout(poll, st.running ? 700 : 2000);
    };
    $('#setupGo').onclick = async () => { $('#setupGo').disabled = true; try { draw(await api('setup_start', {})); } catch (e) { $('#setupStep').textContent = e.message; } };
    poll();
  });
  box.classList.add('hidden');
}

// ------------------------------------------------------------------ first run: how to start; is there a newer version
function tour() {
  modal(t('tour.body'));
  localStorage.setItem('pzwe_tour', '1');
}
$('#helpBtn').onclick = tour;
async function checkUpdate() {
  try {
    const u = await api('update');
    if (u.newer && u.url) {
      const a = $('#updateLink'); a.href = u.url; a.textContent = t('update.available', u.latest);
      a.title = t('update.title', u.current); a.classList.remove('hidden');
    }
  } catch (e) { /* offline */ }
}

// ------------------------------------------------------------------ the host program (docs/INTEGRATION.md)
// Messages are plain objects. Editor → host: {source: 'pzwe', api: 1, type, ...}; host → editor: {target: 'pzwe', type, ...}.
// Two ways to host the page: an <iframe> on the same origin (the host proxies /worlded/ to the editor), or a
// separate WebView2 (chrome.webview). Messages from anywhere else are ignored.
const HOST = {
  frame: window.parent !== window,
  view: !!(window.chrome && window.chrome.webview),
  send(type, data = {}) {
    if (!EMBEDDED) return;
    const m = {source: 'pzwe', api: 1, type, ...data};
    if (this.frame) window.parent.postMessage(m, location.origin);
    else if (this.view) window.chrome.webview.postMessage(m);
  },
};
async function hostMessage(d) {
  if (!d || d.target !== 'pzwe') return;
  if (d.type === 'goto') {
    if (d.mod) { await loadProjects(d.mod); await openProject(d.mod, d.x == null); tab('project'); }
    if (d.x != null && d.y != null) goTo(+d.x, +d.y, Math.max(S.s, 2));
  } else if (d.type === 'installed') {   // the host's answer to 'install'
    msg(esc(d.message || ''), d.ok ? 'ok' : 'bad');
  } else if (d.type === 'reload') {
    loadProjects(S.project.mod_id); if (S.project.mod_id) openProject(S.project.mod_id, false);
  }
}
if (EMBEDDED) {
  addEventListener('message', e => { if (e.source === window.parent && e.origin === location.origin) hostMessage(e.data); });
  if (HOST.view) window.chrome.webview.addEventListener('message', e => hostMessage(e.data));
}
// «Поставити на сервер»: save the mod here, then the host puts the folder on its server (WorldMods in the configurator)
async function sendToHost() {
  msg(t('host.sending'));
  try {
    const r = await api('build', {mod_id: S.project.mod_id});
    HOST.send('install', {mod_id: S.project.mod_id, name: S.project.name || S.project.mod_id, dir: r.mod,
      warnings: r.warnings || []});
    msg(t('host.sent', esc(S.project.name || S.project.mod_id)) + (r.warnings.length ? '\n' + r.warnings.map(esc).join('\n') : ''), 'ok');
    loadProjects(S.project.mod_id);
  } catch (e) { msg(esc(e.message), 'bad'); }
}
function langButton() {
  if (EMBEDDED) return;
  const b = document.createElement('button');
  b.id = 'langBtn'; b.textContent = t('lang.switch'); b.title = t('lang.switchTitle');
  b.onclick = () => {
    const to = LANG === 'en' ? 'uk' : 'en', q = new URLSearchParams(location.search);
    localStorage.setItem('pzwe_lang', to); q.set('lang', to); location.search = '?' + q;
  };
  $('#helpBtn').before(b);
}

// ------------------------------------------------------------------ start
(async function init() {
  translatePage(); langButton();
  if (EMBEDDED) {
    $('#projGame').textContent = t('host.projGame'); $('#projGame').title = t('host.projGameTitle');
  }
  addEventListener('resize', resize); resize();
  await ensureSetup();
  S.info = await api('info'); S.types = S.info.types;
  $('#legend').innerHTML = Object.entries(S.types).map(([k, t]) => `<div><i style="background:${t.color}"></i>${esc(t.label)}</div>`).join('');
  const tw = await api('towns');
  $('#towns').innerHTML += tw.towns.map(x => `<option data-x="${x.x}" data-y="${x.y}">${esc(x.name)}</option>`).join('');
  const b = await api('buildings'); S.buildings = b.buildings; buildBuckets();
  const W0 = S.info.size[0], H0 = S.info.size[1];
  goTo(W0 / 2, H0 / 2, Math.min(W / W0, H / H0) * 0.95);
  loop();
  await loadCatalog(); await loadProjects();
  checkWorkshopUpdates();
  if (!EMBEDDED) {  // the host program shows its own first-run help and checks for updates itself
    checkUpdate();
    if (!localStorage.getItem('pzwe_tour')) tour();
  }
  const u = new URLSearchParams(location.search);
  if (u.get('mod')) { await openProject(u.get('mod'), !u.get('x')); tab('project'); }
  if (u.get('x')) goTo(+u.get('x'), +u.get('y'), 2);
  HOST.send('ready', {version: S.info.version, lang: LANG, project: S.project.mod_id || null});
  syncLoop();
})();
