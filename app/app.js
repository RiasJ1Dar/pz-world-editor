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
// rooms the game reports as name@level: "hall (−17…−1), kitchen (0)"
function roomLevels(s) {
  const by = new Map();
  for (const r of s.rooms || []) {
    const [n, z] = r.split('@'), name = roomUk(s.rooms_uk, n);
    by.set(name, [...(by.get(name) || []), ...(z === undefined ? [] : [+z])]);
  }
  const sign = z => String(z).replace('-', '−');
  return [...by].map(([n, zs]) => {
    zs = [...new Set(zs)].sort((a, b) => a - b);
    const runs = [];
    for (const z of zs) { const r = runs[runs.length - 1]; if (r && r[1] === z - 1) r[1] = z; else runs.push([z, z]); }
    return zs.length ? `${n} (${runs.map(([a, b]) => a === b ? sign(a) : sign(a) + '…' + sign(b)).join(', ')})` : n;
  }).join(', ');
}
function translatePage(root = document) {
  root.querySelectorAll('[data-i18n]').forEach(e => { if (TEXTS[e.dataset.i18n] !== undefined) e.innerHTML = t(e.dataset.i18n); });
  root.querySelectorAll('[data-i18n-aria-label]').forEach(e => { if (TEXTS[e.dataset.i18nAriaLabel] !== undefined) e.setAttribute('aria-label', t(e.dataset.i18nAriaLabel)); });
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
let writing = 0, wrote = 0;   // our own changes under way and done: the check for changes from outside must not take them for others'
const api = async (path, body) => {
  if (body === undefined) return apiCall(path);
  writing++;
  try { return await apiCall(path, body); } finally { writing--; wrote++; }
};
const apiCall = async (path, body) => {
  const headers = {'X-PZWE-Lang': LANG};  // the server answers messages in this language where it can
  let r, text;
  try {
    r = await fetch('api/' + path, body === undefined ? {headers} :
      {method: 'POST', headers: {...headers, 'Content-Type': 'application/json'}, body: JSON.stringify(body)});
    text = await r.text();
  } catch (e) { throw Object.assign(new Error(t('api.lost')), {lost: true}); }
  let j;
  try { j = JSON.parse(text); }
  catch (e) { throw new Error(t('api.unknownCall', path.split('?')[0], r.status)); }
  const work = j.state !== undefined || j.running !== undefined;  // how a long work goes: its own failure is an answer, not a failed call
  if (!r.ok || j.error && !work) throw new Error(j.error || r.statusText);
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
function goTo(x, y, s) { S.whole = false; S.cX = x; S.cY = y; if (s) S.s = s; redraw(); }
function wholeMap() {   // also after the window changes its size, until the person moves the map
  if (!S.info || !W || !H) return;
  const [w, h] = S.info.size; goTo(w / 2, h / 2, Math.min(W / w, H / h) * 0.95); S.whole = true;
}
function zoomAt(mx, my, k) {
  const [x0, y0] = toWorld(mx, my); S.whole = false;
  S.s = Math.max(0.03, Math.min(24, S.s * k));
  const [x1, y1] = toWorld(mx, my); S.cX += x0 - x1; S.cY += y0 - y1; redraw();
}
$$('#zoomBar button').forEach(b => b.onclick = () => b.dataset.z === 'all' ? wholeMap() : zoomAt(W / 2, H / 2, b.dataset.z === 'in' ? 1.6 : 0.625));

// ------------------------------------------------------------------ data
function tile(level, x, y, from = 'tile') {
  const k = from + '/' + level + '/' + x + '/' + y;
  let t = S.tiles.get(k);
  if (!t) {
    t = new Image(); t.ok = false; t.onload = () => { t.ok = true; redraw(); };
    t.onerror = () => { t.bad = true; };
    t.src = k + '.png';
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
  ctx.transform(a, a / 2, -a, a / 2, W / 2 - (S.cX - S.cY) * a, H / 2 - (S.cX + S.cY) * a / 2);
  ctx.imageSmoothingEnabled = a < 1;
  for (let tx = Math.max(0, Math.floor(box[0] / T)); tx <= Math.floor(box[2] / T); tx++)
    for (let ty = Math.max(0, Math.floor(box[1] / T)); ty <= Math.floor(box[3] / T); ty++) {
      const t = tile(L, tx, ty);
      if (t.ok) ctx.drawImage(t, tx * T, ty * T, T + 0.6, T + 0.6);
    }
  ctx.restore();
}
function drawVoid() {   // the game has no map there: its picture is plain grey, which looks like asphalt
  ctx.fillStyle = ctx.strokeStyle = '#14161a'; ctx.lineWidth = 1.5;   // the line covers the seams between the parts
  for (const [x, y, w, h] of S.info.void || []) { polyPath([x, y, x + w, y, x + w, y + h, x, y + h]); ctx.fill(); ctx.stroke(); }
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
    mapLabel(label, x + 6, y + 4, ST_COL[st] || '#fff');
  }
}
function mapLabel(text, x, y, col) {   // names on the map: one that would cover another goes a line lower
  ctx.font = '600 13px Segoe UI';
  const w = ctx.measureText(text).width, hit = q => q[0] < x + w && x < q[0] + q[2] && Math.abs(q[1] - y) < 15;
  for (let i = 0; i < 8 && S.labels.some(hit); i++) y += 15;
  S.labels.push([x, y, w]);
  ctx.lineWidth = 3; ctx.strokeStyle = '#000'; ctx.strokeText(text, x, y); ctx.fillStyle = col; ctx.fillText(text, x, y);
}
function drawOverlays() {
  S.labels = [];
  drawLand();   // the ground first: houses and bunkers stand on it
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
    if (S.dist && S.dist.plan && S.dist.replace && m.group === S.dist.replace) return;   // its new houses are shown instead
    const [x, y, w, h] = m.bbox;
    rectPath(x, y, w, h); ctx.fillStyle = 'rgba(80,180,255,.28)'; ctx.fill();
    ctx.lineWidth = m.group ? 1 : 2; ctx.strokeStyle = MOVE_COL; ctx.stroke();
    if (m.group) return;
    const [lx, ly] = toScreen(x + w, y);
    mapLabel(t('map.movedHouse', i + 1), lx + 6, ly + 4, MOVE_COL);
  });
  (S.project.demolished || []).forEach((d, i) => {
    const [x, y, w, h] = d.bbox;
    rectPath(x, y, w, h); ctx.fillStyle = 'rgba(232,83,74,.22)'; ctx.fill();
    ctx.lineWidth = 2; ctx.strokeStyle = GONE_COL; ctx.setLineDash([6, 4]); ctx.stroke(); ctx.setLineDash([]);
    const [lx, ly] = toScreen(x + w, y);
    mapLabel(t('map.demolishedN', i + 1), lx + 6, ly + 4, GONE_COL);
  });
  (S.project.cleared || []).forEach((a, i) => {
    const [x, y, w, h] = a.rect;
    rectPath(x, y, w, h); ctx.fillStyle = 'rgba(63,191,106,.18)'; ctx.fill();
    ctx.lineWidth = 2; ctx.strokeStyle = CLEAR_COL; ctx.setLineDash([2, 3]); ctx.stroke(); ctx.setLineDash([]);
    const [lx, ly] = toScreen(x + w, y);
    mapLabel(t('map.clearedN', i + 1), lx + 6, ly + 4, CLEAR_COL);
  });
  if (S.clearing && S.clearing.a && S.mouse) {
    const [x, y, w, h] = clearRect(S.clearing.a, S.clearing.b || S.mouse);
    rectPath(x, y, w, h); ctx.fillStyle = 'rgba(63,191,106,.25)'; ctx.fill();
    ctx.lineWidth = 2; ctx.strokeStyle = w > 512 || h > 512 ? '#e8534a' : CLEAR_COL; ctx.stroke();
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
  drawLines();
  drawDistrict(); drawTruth();
  drawDensity();
  drawZones();
  drawLight(); drawPhotos();
  drawExtras();
  drawSpawns();
  drawObjects();
  drawRoute();
  if (S.selected && S.selected.lot) {
    const [x, y, w, h] = S.selected.lot.bbox;
    rectPath(x, y, w, h); ctx.lineWidth = 2; ctx.strokeStyle = '#fff'; ctx.setLineDash([4, 3]); ctx.stroke(); ctx.setLineDash([]);
  }
}
function draw() {
  if (!dirty || !S.info) return;
  dirty = false;
  const d = window.devicePixelRatio || 1; ctx.setTransform(d, 0, 0, d, 0, 0);
  ctx.fillStyle = '#14161a'; ctx.fillRect(0, 0, W, H);
  if (S.view === '3d') { drawTilesIso(); drawVoid(); drawBuildings3d(); }
  else { drawTilesFlat(); drawVoid(); if (S.view === 'types') drawTypesFlat(); }
  drawOverlays();
}
function loop() { draw(); requestAnimationFrame(loop); }
function resize() {
  const r = cv.getBoundingClientRect(), d = window.devicePixelRatio || 1;
  W = r.width; H = r.height; cv.width = W * d; cv.height = H * d;
  ctx.setTransform(d, 0, 0, d, 0, 0); if (S.whole) wholeMap(); redraw();
}
// keep device pixel ratio in the transforms
const _toScreen = toScreen;

// ------------------------------------------------------------------ input
let drag = null, moved = false;
cv.addEventListener('contextmenu', e => { if (S.brush) e.preventDefault(); });
cv.addEventListener('mousedown', e => {
  if (S.brush && e.button === 0) { S.brush.on = true; S.brush.last = null; return brushAt(e); }
  if (lineDown(e)) return;
  if (S.zoning && S.zoning.done) { const i = zoneHit(...zoneXY(e)); if (i >= 0) { S.zoning.grab = i; return; } }
  drag = [e.clientX, e.clientY, S.cX, S.cY]; moved = false; cv.classList.add('drag'); });
addEventListener('mouseup', e => {
  if (S.brush && S.brush.on) { S.brush.on = false; if (S.brush.land && S.brush.land.up) S.brush.land.up(); return; }
  if (lineUp()) return;
  if (S.zoning && S.zoning.grab !== undefined) { delete S.zoning.grab; return zoneCheck(); }
  cv.classList.remove('drag');
  if (drag && !moved && e.target === cv) click(e);
  drag = null;
});
cv.addEventListener('mousemove', e => {
  const r = cv.getBoundingClientRect(), mx = e.clientX - r.left, my = e.clientY - r.top;
  S.mouseXY = [mx, my];
  if (S.zoning && S.zoning.grab !== undefined) return zoneDrag(e);
  if (S.lining && S.lining.grab !== undefined) return lineDrag(e);
  if (S.brush && S.brush.on) return brushAt(e);
  if (S.brush) redraw();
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
  $('#coords').textContent = t('map.coords', X, Y, X >> 8, Y >> 8) + lightHere(X, Y);
  if (S.zoning && !S.zoning.done) redraw();
  if (S.moving) { S.ghost = moveCorner(X, Y); redraw(); }
  if (S.clearing && S.clearing.a && !S.clearing.b) redraw();
  if (S.decoring || S.lining || S.dist && S.dist.a || S.truth && S.truth.a) redraw();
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
  zoomAt(mx, my, e.deltaY < 0 ? 1.25 : 0.8);
}, {passive: false});
addEventListener('keydown', e => {
  if ($('#ask')?.open) return;
  if (modalOn()) { if (e.key === 'Escape') closeModal(); return; }
  if (/^(INPUT|SELECT|TEXTAREA)$/.test(e.target.tagName)) return;
  if (zoneKey(e) || lineKey(e)) { e.preventDefault(); return; }
  if ((e.ctrlKey || e.metaKey) && (e.code === 'KeyZ' || e.code === 'KeyY')) {
    e.preventDefault(); undoRedo(e.code === 'KeyY' || e.shiftKey); return;
  }
  const by = {ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1]}[e.key];
  if (e.target === cv && by) { e.preventDefault(); const k = (e.shiftKey ? .5 : .12) * Math.min(W, H) / S.s; goTo(S.cX + by[0] * k, S.cY + by[1] * k); return; }
  if (e.target === cv && /^[-+=_]$/.test(e.key)) { e.preventDefault(); zoomAt(W / 2, H / 2, /[+=]/.test(e.key) ? 1.25 : .8); return; }
  const v = {'1': 'terrain', '2': 'types', '3': '3d'}[e.key];
  if (v) setView(v);
  if (S.decoring && e.code === 'KeyR') decorTurn();
  if (e.key === 'Escape') {
    const busy = !$('#placing').classList.contains('hidden') || !$('#check').classList.contains('hidden');
    stopPlacing(); if (!busy && $('#tab-catalog.on.detail')) closeDetail(true);
  }
});
async function click(e) {
  if (S.brush) return;
  if (S.zoning) return zoneClick(e);
  const r = cv.getBoundingClientRect();
  const [X, Y] = toWorld(e.clientX - r.left, e.clientY - r.top).map(Math.floor);
  if (S.spawning) { const i = S.spawning.index; stopPlacing(); return spawnDialog(X, Y, i); }
  if (S.decoring) return decorClick(X, Y);
  if (S.lining) return lineClick(X, Y, e);
  if (S.dist) return distClick(X, Y);
  if (S.truth && S.truth.tool) return truthClick(X, Y);
  if (S.objecting) { const q = S.objecting; stopPlacing(); return q.index === undefined ? objectDialog(q.kind, X, Y, undefined, q.key) : moveObject(X, Y, q.index); }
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
  $$('.tabs button').forEach(b => { b.classList.toggle('on', b.dataset.tab === t); b.setAttribute('aria-pressed', String(b.dataset.tab === t)); });
  $$('.tab').forEach(x => x.classList.toggle('on', x.id === 'tab-' + t));
}
$('#goto').onsubmit = e => {
  e.preventDefault();
  const m = $('#gotoXY').value.match(/(\d+)\D+(\d+)/);
  const bad = !m ? t('goto.bad') : S.info && (+m[1] >= S.info.size[0] || +m[2] >= S.info.size[1]) ? t('goto.out', ...S.info.size) : '';
  $('#gotoXY').setCustomValidity(bad); if (bad) return $('#gotoXY').reportValidity();
  goTo(+m[1], +m[2], Math.max(S.s, 2));
};
$('#gotoXY').oninput = e => e.target.setCustomValidity('');
$('#towns').onchange = e => {
  const o = e.target.selectedOptions[0];
  if (o && o.dataset.x) goTo(+o.dataset.x, +o.dataset.y, 1.2);
  e.target.value = '';
};
const modalOn = () => !$('#modal').classList.contains('hidden');
const BEHIND = ['#top', 'main', '#check', '#bld'];
let modalFrom = null, modalDown = false;
function modal(html) {   // a window over everything; called again while open it only gets other contents
  if (!modalOn()) modalFrom = document.activeElement;
  $('#modal .body').innerHTML = html; $('#modal').classList.remove('hidden');
  BEHIND.forEach(k => { if ($(k)) $(k).inert = true; });
  const box = $('#modal .box'); box.tabIndex = -1; box.setAttribute('role', 'dialog'); box.setAttribute('aria-modal', 'true');
  ($('#modal .body').querySelector('input:not([type=checkbox]):not([type=hidden]),textarea,select') || box).focus({preventScroll: true});
}
function closeModal() {
  $('#modal').classList.add('hidden'); BEHIND.forEach(k => { if ($(k)) $(k).inert = false; });
  if (modalFrom && modalFrom.isConnected && modalFrom !== document.body) modalFrom.focus({preventScroll: true});
  modalFrom = null;
}
$('#modal').onmousedown = e => { modalDown = e.target.id === 'modal'; };
$('#modal').onclick = e => {   // a click beside a form must not throw away what was typed
  const beside = e.target.id === 'modal' && modalDown && !$('#modal .body').querySelector('input,select:not(#inFloors),textarea');
  if (beside || e.target.classList.contains('close') || e.target.dataset.close) closeModal();
};
// a card's title takes the keyboard for the whole card
function pickable(sel) {
  $$(sel).forEach(el => { const q = el.querySelector('.t > span:not(.st)') || el.querySelector('.t'); if (!q) return; q.dataset.pick = ''; q.tabIndex = 0; q.setAttribute('role', 'button'); });
  if (S.pickFocus) { const q = $$(sel).find(el => el.dataset.name === S.pickFocus); if (q) { S.pickFocus = null; q.querySelector('[data-pick]').focus(); } }
}
document.addEventListener('keydown', e => {
  if ((e.key !== 'Enter' && e.key !== ' ') || !e.target.matches('[data-pick],h4[aria-expanded]')) return;
  e.preventDefault(); e.stopPropagation(); const it = e.target.closest('.item'); if (it) S.pickFocus = it.dataset.name; e.target.click();
}, true);
$('#objectInfo').addEventListener('click', e => {
  const k = e.target.dataset.start; if (!k) return;
  if (k === 'house') newBuilding('house').catch(er => alert(er.message)); else tab(k);
});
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
        : b && b.ground && b.ground.length ? t('info.btnMoveDemolish') : '', (r.moved !== null && r.moved !== undefined ? '' : t('info.btnCloseup')) + (b && b.rooms ? t('info.btnInside') + t('bld.btnEdit') : ''));
    if ($('#closeup')) $('#closeup').onclick = () => b ? closeup(b.bbox[0] - 8, b.bbox[1] - 8, b.bbox[2] + 16, b.bbox[3] + 16)
      : closeup(X - 30, Y - 30, 60, 60);
    if ($('#seeInside')) $('#seeInside').onclick = () => insideView((S.types[ty] || {}).label || ty, [{kind: 'map', id: `${X},${Y}`, slug: S.project ? S.project.mod_id : ''}]);
    if ($('#addBasement')) $('#addBasement').onclick = () => houseBasements(X, Y);
    if ($('#editHouse')) $('#editHouse').onclick = () => {
      const m = (S.project.moved || [])[r.moved], own = m && m.source && m.source.plan;
      own ? editPlan(own).catch(e => alert(e.message)) : editGameBuilding({x: X, y: Y});
    };
    if ($('#moveHouse')) $('#moveHouse').onclick = () => startMoving(b, X, Y);
    if ($('#roomNames')) $('#roomNames').onclick = () => roomsDialog(X, Y);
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
    <p class="note">${note}</p><div class="list hb">${list.map(i => t('basement.item', esc(i.name), esc(i.title), t('cat.infoBtn'), i.width, i.height, i.levels, (i.info || []).map(l => `<li>${esc(l)}</li>`).join(''))).join('')}</div>` : '';
  box.innerHTML = t('basement.intro', r.house_area) +
    sec(t('basement.fit'), t('basement.fitNote'), r.fits) +
    sec(t('basement.bunkers'), t('basement.bunkersNote'), r.bunkers) +
    sec(t('basement.bigger'), t('basement.biggerNote'), r.bigger);
  $$('#houseBasements .info').forEach(b => b.onclick = ev => {
    ev.stopPropagation(); const i = [...r.fits, ...r.bunkers, ...r.bigger].find(q => q.name === b.closest('.item').dataset.name);
    insideView(i.title, [{kind: 'basement', id: i.name}], i.info);
  });
  $$('#houseBasements .item').forEach(el => el.onclick = () => {
    $$('#houseBasements .item').forEach(x => x.classList.toggle('sel', x === el));
    houseSpots(X, Y, el.dataset.name);
  });
  pickable('#houseBasements .item');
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
  $('#hpMap').onclick = () => closeModal();
  $('#hpPut').onclick = () => { closeModal(); goTo(sel.x, sel.y, Math.max(S.s, 6)); checkAt(sel.x, sel.y, it); };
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
  $('#hpMap').onclick = () => closeModal();
  $('#hpPut').onclick = () => { closeModal(); goTo(sel.x, sel.y, Math.max(S.s, 6)); checkAt(sel.x, sel.y, it); };
}
async function closeup(x, y, w, h, marks) {
  modal(t('common.drawing'));
  try {
    const r = await api('closeup', {x, y, w: Math.min(140, w), h: Math.min(140, h), marks: marks || [], mod_id: S.project.mod_id || null});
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
      closeDetail(); await loadKits(); loadCatalogList();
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
  closeDetail();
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
    <div class="item${S.catSel === i.name ? ' sel' : ''}${shot(i) ? ' shot' : ''}" data-name="${esc(i.name)}">${shot(i) ? `<img class="th" data-src="${esc(shot(i))}" alt="">` : ''}
      <div class="t"><span>${esc(i.title)}</span>${t('cat.infoBtn')}</div>
      <div class="s">${sub(i)}</div>
    </div>`).join('') || t('cat.nothing'));
  $$('#catList .item').forEach(el => el.onclick = () => kitsOn ? kitDetail(el.dataset.name) : houses ? houseDetail(el.dataset.name) : catDetail(el.dataset.name));
  $$('#catList .info').forEach(b => b.onclick = ev => { ev.stopPropagation(); lookInside(b.closest('.item').dataset.name); });
  pickable('#catList .item'); lookShots();
}
const shot = i => S.catKind === 'kits' ? `house_preview?v=2&id=${encodeURIComponent(i.design)}` : S.catKind === 'houses' ? `house_preview?v=2&id=${encodeURIComponent(i.name)}`
  : i.preview ? `preview?v=2&name=${encodeURIComponent(i.name)}&level=0` : '';
let shotEye = null, shotsOn = 0; const shotWait = new Set();
function lookShots() {   // small pictures of the rows in sight, three at a time: a new one takes the program up to a second
  if (shotEye) shotEye.disconnect(); shotWait.clear();
  shotEye = new IntersectionObserver(es => { es.forEach(e => e.isIntersecting ? shotWait.add(e.target) : shotWait.delete(e.target)); nextShot(); }, {root: $('#catList'), rootMargin: '120px'});
  $$('#catList img.th').forEach(im => shotEye.observe(im));
}
function nextShot() {
  while (shotsOn < 3 && shotWait.size) {
    const im = shotWait.values().next().value; shotWait.delete(im); shotEye.unobserve(im);
    if (!im.isConnected || im.src) continue;
    shotsOn++; const end = ok => { shotsOn--; im.classList.add(ok ? 'ok' : 'none'); nextShot(); };
    im.onload = () => end(true); im.onerror = () => end(false); im.src = im.dataset.src;
  }
}
// one card takes the whole tab; «back» returns to the same place of the list
function pickRow(name) {
  S.catSel = name; $$('#catList .item').forEach(e => e.classList.toggle('sel', e.dataset.name === name));
  const box = $('#tab-catalog'); if (!box.classList.contains('detail')) S.catTop = $('#catList').scrollTop;
  const rows = $$('#catList .item[data-name]').map(e => e.dataset.name), at = rows.indexOf(name);
  $('#catBack [data-b="-1"]').disabled = at < 1; $('#catBack [data-b="1"]').disabled = at < 0 || at >= rows.length - 1;
}
function closeDetail(back) {
  const box = $('#tab-catalog'); $('#catDetail').classList.add('hidden');
  if (!box.classList.contains('detail')) return;
  box.classList.remove('detail'); $('#catList').scrollTop = S.catTop || 0;
  const row = back && $('#catList .item.sel'); if (row) { row.scrollIntoView({block: 'nearest'}); row.focus({preventScroll: true}); }
}
$$('#catBack button').forEach(b => b.onclick = () => {
  if (b.dataset.b === 'list') return closeDetail(true);
  const rows = $$('#catList .item[data-name]').map(e => e.dataset.name), to = rows[rows.indexOf(S.catSel) + +b.dataset.b];
  if (to) (S.catKind === 'kits' ? kitDetail : S.catKind === 'houses' ? houseDetail : catDetail)(to);
});
function seeDetail() {
  $('#catDetail').classList.remove('hidden'); $('#tab-catalog').classList.add('detail'); $('#tab-catalog').scrollTop = 0;
}
$('#catSearch').oninput = loadCatalogList;
$('#catSort').onchange = loadCatalogList;
function catDetail(name) {
  const i = S.catalog.find(c => c.name === name); if (!i) return;
  pickRow(name);
  const d = $('#catDetail'); seeDetail();
  d.innerHTML = t('cat.basementDetails', esc(i.title), (i.preview ? `<img data-inside src="preview?v=2&name=${encodeURIComponent(i.name)}&level=0" alt="">` : '') + `<button data-inside>${esc(t('inside.open'))}</button>`, (i.info || []).length ? `<ul class="infolist">${i.info.map(l => `<li>${esc(l)}</li>`).join('')}</ul>` : '', i.width, i.height, i.levels, i.levels, i.stairDir === 'N' ? t('cat.fromNorth') : t('cat.fromWest'), esc(i.name), (i.in_map || []).length ? t('cat.inMapBtn', i.in_map.length > 1 ? ` (${i.in_map.length})` : '') : '') + t('bld.btnEditBasement');
  $('#placeBtn').onclick = () => startPlacing(i);
  $('#editBasement').onclick = () => i.own && i.mod === S.project.mod_id ? editPlan(i.own).catch(e => alert(e.message)) : editGameBuilding({basement: i.name});
  let k = 0;
  if ($('#inMapBtn')) $('#inMapBtn').onclick = () => {
    const p = i.in_map[k++ % i.in_map.length];
    if (S.view === '3d') setView('terrain');
    goTo(p.x + i.width / 2, p.y + i.height / 2, Math.max(2, Math.min(10, 500 / Math.max(i.width, i.height))));
    $('#status').textContent = t('cat.inGameLine', i.title, p.x, p.y, p.town, p.depth);
  };
}
function lookInside(name) {   // the i button of a row and the picture of a card
  const kit = S.catKind === 'kits' && curItems().find(c => c.name === name), i = kit || (S.catKind === 'houses' ? S.houses : S.catalog).find(c => (c.id || c.name) === name); if (!i) return;
  const under = kit && S.catalog.find(c => c.name === i.basement);
  insideView(i.title, kit ? [{kind: 'house', id: i.design}, {kind: 'basement', id: i.basement}] : [{kind: S.catKind === 'houses' ? 'house' : 'basement', id: name}], [...(i.info || []), ...((under && under.info) || [])]);
}
$('#catDetail').addEventListener('click', e => { if (e.target.closest('[data-inside]')) lookInside(S.catSel); });
function houseDetail(id) {
  const i = (S.houses || []).find(c => c.id === id); if (!i) return;
  pickRow(id);
  const d = $('#catDetail'); seeDetail();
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
  pickRow(name);
  const bunker = S.catalog.find(c => c.name === i.basement);
  const d = $('#catDetail'); seeDetail();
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
  truthOff();
  S.placing = null; S.ghost = null; S.houseSpots = null; S.moving = null; S.lastMove = null; S.clearing = null; S.zoning = null; S.brush = null; S.spawning = null; S.objecting = null; S.decoring = null; S.lining = null; S.dist = null; S.route = null;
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
  pickable('#catList .item');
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
  $('#catList').innerHTML = t('mods.modPage', esc(c.name), c.maps.map(m => esc(m.name) + ' ' + (FMT[m.format] || m.format)).join(', '), c.counts.buildings, c.counts.new, c.problems.length ? ' · ' + esc(c.problems.join('; ')) : '', (c.maps.some(m => m.format === 'b41') ? t('mods.convertRow') : '') + '<div id="modTiles" aria-live="polite"></div>', S.modVanilla ? 'checked' : '', list.map((b, i) => t('mods.building', i, modBuildingTitle(b), b.floors, b.basement ? t('info.plusBasement') : '', b.vanilla ? t('mods.inGame') : '', b.n_rooms, esc(Object.keys(b.rooms).slice(0, 6).join(', ')), esc(b.map), b.bbox[0], b.bbox[1], (b.no_tiles || []).length ? t('mods.missingTiles', esc(b.no_tiles.slice(0, 4).join(', '))) : (b.tiles_from || []).length ? t('mods.tilesFrom', esc(b.tiles_from.join(', '))) : '', (b.no_tiles || []).length ? t('mods.needTiles') : '')).join('')
      || t('mods.noNew'));
  $('#modBack').onclick = () => { S.modCat = null; renderMods(); };
  $('#modRe').onclick = () => openMod(c.source, true);
  if ($('#modConv')) $('#modConv').onclick = () => convertMod(c.source, false);
  drawModTiles(c);
  $('#modVan').onchange = e => { S.modVanilla = e.target.checked; renderModBuildings(); };
  $$('#catList .item[data-b]').forEach(el => el.querySelectorAll('button').forEach(btn => btn.onclick = async ev => {
    ev.stopPropagation(); const b = list[+el.dataset.b];
    if (btn.dataset.act === 'look') {
      insideView(`${(S.types[b.type] || {}).label || b.type} ${b.bbox[2]}×${b.bbox[3]} · ${c.name}`, [{kind: 'mod', id: b.key, slug: c.slug}]);
    }
    if (btn.dataset.act === 'put') startMovingSource(b, c);
  }));
}
// ---- buildings of tiles nobody here has: where the tiles are and a button that gets them
function drawModTiles(c) {
  const box = $('#modTiles'); if (!box) return;
  const said = c.tilesSaid ? `<p class="msg ${c.tilesSaid.bad ? 'bad' : 'ok'}">${esc(c.tilesSaid.text)}</p>` : '';
  if (!c.buildings.some(b => (b.no_tiles || []).length)) { box.innerHTML = said; return; }
  if (c.tilesBusy) { box.innerHTML = `<p class="muted"><span class="spin"></span>${esc(c.tilesBusy)}</p>`; return; }
  const r = c.tilesNeed;
  if (!r) {
    box.innerHTML = said + `<p class="muted"><span class="spin"></span>${esc(t('tiles.looking'))}</p>`;
    if (!c.tilesAsked) {
      c.tilesAsked = true;
      api('mod_tiles_needed', {slug: c.slug}).then(x => { c.tilesNeed = x; }, e => { c.tilesNeed = {error: e.message}; })
        .then(() => { if (S.modCat === c) drawModTiles(c); });
    }
    return;
  }
  if (r.error) { box.innerHTML = said + `<p class="msg bad">${esc(r.error)}</p>`; return; }
  const some = r.here.length || r.download.length;
  box.innerHTML = `<div class="my6">${said}<p>${esc(t('tiles.wait', r.buildings))}</p>`
    + (r.here.length ? `<p class="muted">${esc(t('tiles.here', r.here.map(m => m.name).join(', ')))}</p>` : '')
    + (r.download.length ? `<p class="muted">${esc(t('tiles.steam'))}</p>` + r.download.map(d => `<label class="inline"><input type="checkbox" data-dl="${esc(d.id)}" checked> ${esc(d.title)} · ${mb(d.size)}${d.b42 ? '' : ' · ' + esc(t('tiles.old'))}</label>`).join('') : '')
    + (r.offline || !some ? `<p class="muted">${esc(t(r.offline ? 'tiles.offline' : 'tiles.none'))}</p>` : '')
    + `<div class="row">${some ? `<button id="tilesGet">${esc(t(r.download.length ? 'tiles.get' : 'tiles.make'))}</button>` : ''}${r.page ? `<a href="${esc(r.page)}" target="_blank" rel="noopener noreferrer">${esc(t('tiles.page'))}</a>` : ''}</div></div>`;
  if (some) $('#tilesGet').onclick = () => getModTiles(c, $$('#modTiles [data-dl]').filter(x => x.checked).map(x => x.dataset.dl));
}
async function getModTiles(c, ids) {
  const busy = text => { c.tilesBusy = text; if (S.modCat === c) drawModTiles(c); };
  try {
    let failed = 0;
    if (ids.length) {
      busy(t('tiles.loading'));
      let j = await api('workshop_download', {ids});
      while (j.state === 'running') { await new Promise(ok => setTimeout(ok, 2500)); j = await api('workshop_status', {}); }
      failed = j.failed.length;
    }
    busy(t('tiles.making'));
    const r = await api('mod_tiles_ready', {slug: c.slug});
    if (S.modCat !== c) return;
    await openMod(c.source, false);
    S.modCat.tilesSaid = {bad: !r.buildings, text: t(r.buildings ? 'tiles.done' : 'tiles.nothing', r.buildings, r.left) + (failed ? ' ' + t('tiles.failed', failed) : '')};
    drawModTiles(S.modCat);
  } catch (e) { c.tilesSaid = {bad: true, text: e.message}; busy(''); }
}
async function convertMod(path, overwrite) {
  const msg = $('#convMsg');
  try { await api('mod_convert_start', {path, overwrite}); }
  catch (e) { msg.innerHTML = `<span class="bad">${esc(e.message)}</span>`; return; }
  $('#modConv').disabled = true;
  const poll = async () => {
    let j;
    try { j = await api('mod_convert_status', {}); }
    catch (e) { const m = $('#convMsg'); if (m) { m.innerHTML = `<span class="bad">${esc(e.message)}</span>`; setTimeout(poll, 3000); } return; }
    const m = $('#convMsg'); if (!m) return;
    if (j.state === 'running') { m.innerHTML = t('mods.converting', Math.round(Date.now() / 1000 - j.started)); return setTimeout(poll, 3000); }
    $('#modConv').disabled = false;
    if (j.state === 'error') {
      if (j.exists && confirm(t('mods.replaceB42'))) return convertMod(path, true);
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
S.ws = {limit: 50, sel: new Set(), data: null, q: '', kind: 'maps'};
const mb = b => b >= 2 ** 30 ? (b / 2 ** 30).toFixed(1) + t('common.gb') : Math.max(1, Math.round(b / 2 ** 20)) + t('common.mb');
async function openWorkshop(refresh) {
  modal(t('ws.loading', S.ws.limit || S.ws.kind === 'tiles' ? '' : t('ws.allSlow')));
  try { S.ws.data = await api('workshop_list', {limit: S.ws.limit, refresh: !!refresh, kind: S.ws.kind}); }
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
  const kinds = document.createElement('div'); kinds.className = 'bar mt6'; kinds.setAttribute('role', 'group'); kinds.setAttribute('aria-label', t('ws.kinds'));
  kinds.innerHTML = ['maps', 'tiles'].map(k => `<button data-kind="${k}" class="${S.ws.kind === k ? 'primary' : ''}" aria-pressed="${S.ws.kind === k}">${esc(t('ws.kind_' + k))}</button>`).join('');
  const show = $('#ws [data-top]').previousSibling;   // the word before the buttons of the top
  $('#ws h3').after(kinds);
  if (S.ws.kind === 'tiles') {
    $('#ws h3 .muted').textContent = t('ws.tilesTotal', d.total);
    $$('#ws [data-top]').forEach(b => b.classList.add('hidden')); if (show && show.nodeType === 3) show.textContent = '';
    const p = document.createElement('p'); p.className = 'muted'; p.textContent = t('ws.tilesHint'); kinds.after(p);
  }
  $$('#ws [data-kind]').forEach(b => b.onclick = () => { if (S.ws.kind !== b.dataset.kind) { S.ws.kind = b.dataset.kind; S.ws.q = ''; S.ws.sel.clear(); openWorkshop(); } });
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
  if ($('#wiLib')) $('#wiLib').onclick = () => { closeModal(); tab('catalog');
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
  let j; try { j = await api('workshop_status', {}); }
  catch (e) { const b = $('#wsJob'); if (b) { b.innerHTML = `<p class="msg bad">${esc(e.message)}</p>`; setTimeout(pollWorkshop, 5000); } return; }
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
    : j.state === 'done' ? t('ws.done', j.ok.length, j.failed.length, j.skipped.length, j.library.filter(x => !x.error && x.buildings != null).length, j.library.reduce((a, x) => a + (x.buildings || 0), 0), j.failed.map(f => `<div class="muted">✗ ${esc(f.id)}: ${esc(f.why)}</div>`).join(''), j.library.filter(x => x.error).map(x => t('ws.notMap', esc(x.name))).join(''))
      + j.library.filter(x => x.things).map(x => `<div class="muted">${esc(t('ws.things', x.name, x.things))}</div>`).join('')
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
    S.selected = null; setProject(r.project); loadProjects(S.project.mod_id); $('#objectInfo').innerHTML = t('move.removed'); gone(t('proj.takenOut'));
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
    S.selected = null; setProject(r.project); loadProjects(S.project.mod_id); $('#objectInfo').innerHTML = t('clear.backDone'); gone(t('proj.takenOut'));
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
    S.selected = null; setProject(r.project); loadProjects(S.project.mod_id); $('#objectInfo').innerHTML = t('dem.backDone'); gone(t('proj.takenOut'));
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
function hasExtras(p) { return !!((p.stashes || []).length || (p.vehicles || []).length || (p.safe_zones || []).length || p.spawn || (p.game_zones || []).length || (p.spawn_points || []).length || (p.objects || []).length); }
async function extrasCat() { return S.extrasCat || (S.extrasCat = await api('extras')); }
function extrasHere(X, Y) {
  const box = document.createElement('div'); box.className = 'addhere';
  box.innerHTML = t('extras.menu');
  $('#objectInfo').appendChild(box);
  box.querySelectorAll('button[data-x]').forEach(b => b.onclick = () => extraDialog(b.dataset.x, X, Y, 0));
  box.querySelectorAll('button[data-draw]').forEach(b => b.onclick = () => startZone(b.dataset.draw));
  box.querySelectorAll('button[data-point]').forEach(b => b.onclick = () => spawnDialog(X, Y));
  const way = box.querySelector('[data-way]');
  way.onclick = () => showReach(X, Y, 0, box.querySelector('.way'));
  box.querySelector('[data-light]').onclick = () => lightPanel(X, Y);
  box.querySelector('[data-photo]').onclick = () => phOpen({at: [X, Y]});
  box.querySelectorAll('button[data-obj]').forEach(b => b.onclick = () => objectDialog(b.dataset.obj, X, Y));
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
      setProject(r); closeModal(); tab('project');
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
      setProject(p); closeModal();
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
    if (b.dataset.act === 'del') takeOut('extra_remove', {mod_id: p.mod_id, kind: r.k, index: r.i});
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
  FarmLand: '#b9c04a', Forest: '#4fb35f', DeepForest: '#2f8a48', Vegitation: '#86c96a', Nav: '#9aa1ad', Ranch: '#ffd27a', AnimalPath: '#ff9f43', AnimalEat: '#a3e36b', AnimalSleep: '#8fa8ff', density: '#ff5c4d', rooms: '#b08cff'};
async function zonesCat() { return S.zonesCat || (S.zonesCat = await api('zones')); }
const zoneType = id => nm((S.zonesCat || {types: []}).types.find(x => x.id === id) || {uk: id});
const zoneName = q => { const l = ((S.zonesCat || {names: {}}).names[q.type] || []).find(x => x.id === q.name); return l ? nm(l) : q.name; };
async function startZone(shape, index, own) {   // own: another drawing tool with the same shapes (density, room names)
  stopPlacing();
  if (own) { S.zoning = {shape, pts: [], done: false, index, own, f: own.f}; return drawStart(own.title, shape); }
  await zonesCat();
  const old = index === undefined ? null : S.project.game_zones[index];
  S.zoning = {shape, pts: [], done: false, index, f: old ? {type: old.type, name: old.name, dir: old.dir || 'N', face: old.face !== false}
    : S.zoneLast || {type: 'ParkingStall', name: 'parkingstall', dir: 'N', face: true}};
  drawStart(t('zone.title'), shape);
}
function drawStart(title, shape) {
  $('#placingName').textContent = title;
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
  if (S.zoning.own) return S.zoning.own.form();
  const z = S.zoning, f = z.f, c = S.zonesCat, opt = (id, label, on) => `<option value="${esc(id)}" ${on ? 'selected' : ''}>${esc(label)}</option>`;
  const list = c.names[f.type], known = !list || list.some(n => n.id === f.name);
  const names = !list ? '' : (known ? '' : opt(f.name, f.name, true)) + list.map(n => opt(n.id, nm(n) === n.id ? n.id : `${nm(n)} (${n.id})`, n.id === f.name)).join('');
  const box = $('#check'); box.classList.remove('hidden');
  box.innerHTML = t('zone.form', c.types.map(y => opt(y.id, nm(y), y.id === f.type)).join(''), list ? '' : 'hidden', names,
    f.type === 'ParkingStall' ? '' : 'hidden', Object.entries({N: t('zone.dirN'), S: t('zone.dirS'), E: t('zone.dirE'), W: t('zone.dirW')}).map(([d, l]) => opt(d, l, d === f.dir)).join(''), f.face ? 'checked' : '',
    z.index === undefined ? t('zone.add') : t('zone.save'));
  $('#znType').onchange = e => { f.type = e.target.value; f.name = c.names[f.type] ? c.names[f.type][0].id : ''; zoneForm(); zoneCheck(); };
  const share = () => { const n = f.type === 'ParkingStall' && (list || []).find(q => q.id === f.name); $('#znCommon').textContent = n && n.common ? t('zone.common', n.common) : ({Ranch: 1, AnimalPath: 1, AnimalEat: 1, AnimalSleep: 1})[f.type] ? t('zone.' + f.type) : ''; };
  $('#znName').onchange = e => { f.name = e.target.value; share(); zoneCheck(); }; share();
  $('#znDir').onchange = e => { f.dir = e.target.value; zoneCheck(); };
  $('#znFace').onchange = e => { f.face = e.target.checked; zoneCheck(); };
  $('#znCancel').onclick = stopPlacing;
  $('#znDo').onclick = saveZone;
}
async function zoneCheck() {
  if (S.zoning.own) return S.zoning.own.check();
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
    if (b.dataset.act === 'del') { stopPlacing(); takeOut('zone_remove', {mod_id: p.mod_id, index: i}); }
  }));
  if (!S.zonesCat && zs.length) zonesCat().then(renderZones);
}
function drawZone(q, label) {
  const col = ZONE_COL[q.type];
  if (q.type === 'AnimalPath') {   // a line the animals walk along, not an area
    const b = q.rect; polyPath(q.points ? q.points.flat() : [b[0], b[1], b[0] + b[2], b[1], b[0] + b[2], b[1] + b[3], b[0], b[1] + b[3]]);
    ctx.setLineDash([10, 6]); ctx.lineWidth = 4; ctx.strokeStyle = col; ctx.stroke(); ctx.setLineDash([]);
  } else for (const r of q.rects) {
    rectPath(...r); ctx.fillStyle = col + '38'; ctx.fill(); ctx.lineWidth = 1; ctx.strokeStyle = col;
    if (!q.points || q.type === 'ParkingStall') ctx.stroke();
    if (q.type === 'ParkingStall' && S.s > 2) {   // the lines between the places
      const [w, h] = q.dir === 'N' || q.dir === 'S' ? [3, 5] : [5, 3];
      ctx.strokeStyle = col + '90';
      for (let x = r[0]; x < r[0] + r[2]; x += w) for (let y = r[1]; y < r[1] + r[3]; y += h) { rectPath(x, y, w, h); ctx.stroke(); }
    }
  }
  if (q.points && q.type !== 'AnimalPath') { polyPath(q.points.flat()); ctx.lineWidth = 2; ctx.strokeStyle = col; ctx.stroke(); }
  if (!label) return;
  const b = zoneBox(q.rects), [x, y] = toScreen(b[0] + b[2], b[1]);
  ctx.font = '600 12px Segoe UI'; ctx.lineWidth = 3; ctx.strokeStyle = '#000';
  ctx.strokeText(label, x + 6, y + 4); ctx.fillStyle = col; ctx.fillText(label, x + 6, y + 4);
}
function drawZones() {
  const z = S.zoning;
  if (layerOn('zones')) (S.project.game_zones || []).forEach((q, i) => { if (!z || z.index !== i) drawZone(q, S.s > 0.4 ? `${i + 1}. ${q.name ? zoneName(q) : zoneType(q.type)}` : ''); });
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
// ------------------------------------------------------------------ zombie density: a layer of 8x8 blocks, areas and a brush
const DENS_STEPS = [0, 1, 2, 4, 7, 10, 30, 100, 255];
const densTitle = v => t(`dens.v${DENS_STEPS.filter(x => x <= v).pop()}`);
const densColor = v => v > 10 ? [205, 70, 255, 150 + Math.min(90, v / 3)] : [255, 60 + 14 * (10 - v), 40, 60 + 17 * v];
S.densOn = false; S.dens = {}; S.densWait = {};
function densHex(hex) { const a = new Uint8Array(1024); for (let i = 0; i < 1024; i++) a[i] = parseInt(hex.substr(2 * i, 2), 16); return a; }
async function densLoad(keys) {
  const id = S.project.mod_id, box = S.dens;
  keys.forEach(k => { box[k] = null; });
  try {
    const r = await api(`density_cells?cells=${keys.join(',')}` + modQ());
    if (S.dens !== box || S.project.mod_id !== id) return;
    keys.forEach(k => { const c = r.cells[k]; box[k] = c ? {v: densHex(c.now || c.game)} : false; });
    redraw();
  } catch (e) { keys.forEach(k => { delete box[k]; }); S.densOn = false; $('#status').textContent = e.message; renderDensity(); }
}
function densImage(c) {
  if (c.img) return c.img;
  const o = document.createElement('canvas'); o.width = o.height = 32;
  const g = o.getContext('2d'), d = g.createImageData(32, 32);
  for (let x = 0; x < 32; x++) for (let y = 0; y < 32; y++) { const v = c.v[x * 32 + y]; if (v) d.data.set(densColor(v), 4 * (y * 32 + x)); }
  g.putImageData(d, 0, 0); return c.img = o;
}
function densAt(bx, by) { const c = S.dens[`${bx >> 5}_${by >> 5}`]; return c ? c.v[(bx & 31) * 32 + (by & 31)] : null; }
function drawDensity() {
  const flat = S.view !== '3d', d = S.project.density || {};
  if ((S.densOn || S.brush && !S.brush.land) && flat && S.s >= 0.08) {
    const [x0, y0] = toWorld(0, 0), [x1, y1] = toWorld(W, H), miss = [];
    for (let cx = Math.max(0, x0 >> 8); cx <= x1 >> 8; cx++) for (let cy = Math.max(0, y0 >> 8); cy <= y1 >> 8; cy++) {
      const k = `${cx}_${cy}`, c = S.dens[k];
      if (c === undefined) { miss.push(k); continue; }
      if (!c) continue;
      const [ax, ay] = toScreen(cx * 256, cy * 256), [bx, by] = toScreen(cx * 256 + 256, cy * 256 + 256);
      ctx.imageSmoothingEnabled = false; ctx.drawImage(densImage(c), ax, ay, bx - ax, by - ay); ctx.imageSmoothingEnabled = true;
    }
    while (miss.length) densLoad(miss.splice(0, 48));
  }
  if (layerOn('density')) (d.areas || []).forEach((a, i) => {
    if (S.zoning && S.zoning.own && S.zoning.f.type === 'density' && S.zoning.index === i) return;
    drawZone({type: 'density', rects: a.rects, points: a.points}, S.s > 0.4 ? t('dens.label', i + 1, a.value) : '');
  });
  const b = S.brush; if (!b || b.land) return;
  for (const [k, v] of b.blocks) {
    const [x, y] = k.split(',').map(Number); rectPath(x * 8, y * 8, 8, 8);
    const c = densColor(v === null ? 0 : v); ctx.fillStyle = v ? `rgba(${c[0]},${c[1]},${c[2]},.75)` : 'rgba(120,160,255,.45)'; ctx.fill();
  }
  if (S.mouse) { const [x, y, n] = brushBox(); rectPath(x * 8, y * 8, n * 8, n * 8); ctx.lineWidth = 2; ctx.strokeStyle = '#fff'; ctx.stroke(); }
}
function brushBox(p = S.mouse) { const n = S.brush.size, o = n >> 1; return [(p[0] >> 3) - o, (p[1] >> 3) - o, n]; }
function brushAt(e) {
  const r = cv.getBoundingClientRect(); S.mouse = toWorld(e.clientX - r.left, e.clientY - r.top).map(Math.floor);
  if (S.brush.land) return S.brush.land.at(S.mouse);
  const b = S.brush, a = b.last || S.mouse, steps = Math.max(1, Math.ceil(Math.max(Math.abs(S.mouse[0] - a[0]), Math.abs(S.mouse[1] - a[1])) / 8));
  for (let q = 0; q <= steps; q++) brushStamp([0, 1].map(k => Math.round(a[k] + (S.mouse[k] - a[k]) * q / steps)));   // a fast mouse leaves no gaps
  b.last = S.mouse;
  $('#dnCount').textContent = t('dens.count', b.blocks.size); $('#dnDo').disabled = !b.blocks.size; redraw();
}
function brushStamp(p) {
  const [x, y, n] = brushBox(p), b = S.brush;
  for (let i = x; i < x + n; i++) for (let j = y; j < y + n; j++) if (i >= 0 && j >= 0 && b.blocks.size < 65536) b.blocks.set(`${i},${j}`, b.erase ? null : b.value);
}
function densPick(v) {
  return t('dens.pick', DENS_STEPS.map(x => `<option value="${x}" ${x === v ? 'selected' : ''}>${x} — ${esc(densTitle(x))}</option>`).join('')
    + (DENS_STEPS.includes(v) ? '' : `<option value="${v}" selected>${v}</option>`));
}
function startBrush() {
  stopPlacing(); S.densOn = true;
  if (S.view === '3d') setView('terrain');
  if (S.s < 0.5) S.s = 1;
  S.brush = {value: S.densLast === undefined ? 4 : S.densLast, size: 3, erase: false, blocks: new Map()};
  const box = $('#check'), b = S.brush; box.classList.remove('hidden'); cv.classList.add('placing');
  box.innerHTML = t('dens.brush', densPick(b.value));
  $('#dnVal').onchange = e => { b.value = +e.target.value; };
  $('#dnSize').oninput = e => { b.size = +e.target.value; $('#dnSizeV').textContent = `${b.size * 8}×${b.size * 8}`; };
  $('#dnErase').onchange = e => { b.erase = e.target.checked; };
  $('#dnCancel').onclick = stopPlacing;
  $('#dnDo').onclick = async () => {
    if (!S.project.mod_id && !(await newProject())) return;
    $('#dnCount').innerHTML = t('dens.writing'); $('#dnDo').disabled = true;
    try {
      const r = await api('density_paint', {mod_id: S.project.mod_id, blocks: [...b.blocks].map(([k, v]) => [...k.split(',').map(Number), v])});
      S.densLast = b.value; stopPlacing(); setProject(r.project); loadProjects(S.project.mod_id); tab('project'); msg(t('dens.done'), 'ok');
    } catch (e) { $('#dnCount').innerHTML = `<span class="msg bad">${esc(e.message)}</span>`; $('#dnDo').disabled = false; }
  };
  renderDensity(); redraw();
}
function densityArea(shape, index) {
  const old = index === undefined ? null : S.project.density.areas[index];
  const own = {title: t('dens.title'), f: {type: 'density', value: old ? old.value : S.densLast === undefined ? 4 : S.densLast},
    check() {},
    form() {
      const box = $('#check'); box.classList.remove('hidden');
      box.innerHTML = t('dens.form', densPick(own.f.value), t(old ? 'zone.save' : 'dens.add'));
      $('#dnVal').onchange = e => { own.f.value = +e.target.value; };
      $('#dnCancel').onclick = stopPlacing;
      $('#dnDo').onclick = async () => {
        if (!S.project.mod_id && !(await newProject())) return;
        const a = {mod_id: S.project.mod_id, value: own.f.value, ...zoneShape()};
        $('#dnState').innerHTML = t('dens.writing'); $('#dnDo').disabled = true;
        try {
          const r = old ? await api('density_edit', {...a, index}) : await api('density_add', a);
          S.densLast = own.f.value; S.densOn = true; stopPlacing(); setProject(r.project); loadProjects(S.project.mod_id); tab('project'); msg(t('dens.done'), 'ok');
        } catch (e) { $('#dnState').innerHTML = `<span class="msg bad">${esc(e.message)}</span>`; $('#dnDo').disabled = false; }
      };
    }};
  startZone(shape, index, own);
  if (old) {
    S.zoning.pts = old.rect ? [[old.rect[0], old.rect[1]], [old.rect[0] + old.rect[2], old.rect[1] + old.rect[3]]] : old.points.map(p => p.slice());
    finishZone();
  }
}
function renderDensity() {
  const p = S.project, d = p.density || {}, areas = d.areas || [], n = Object.keys(d.paint || {}).length;
  $('#projDensity').innerHTML = t('dens.head', areas.length + (n ? 1 : 0), S.densOn ? 'checked' : '',
    areas.map((a, i) => { const b = zoneBox(a.rects); return t('dens.item', i, i + 1, a.value, esc(densTitle(a.value)), `${b[2]}×${b[3]} · ${b[0]}, ${b[1]}`); }).join('')
    + (n ? t('dens.painted', n) : ''));
  $('#dnShow').onchange = e => { S.densOn = e.target.checked; if (S.densOn && S.view === '3d') setView('terrain'); redraw(); };
  $$('#projDensity [data-draw]').forEach(b => b.onclick = () => b.dataset.draw === 'brush' ? startBrush() : densityArea(b.dataset.draw));
  $$('#projDensity .item').forEach(el => el.querySelectorAll('button').forEach(b => b.onclick = async () => {
    const i = el.dataset.i === '' ? null : +el.dataset.i;
    if (b.dataset.act === 'del') {
      stopPlacing(); msg(t('dens.writing'));
      try { const r = await api('density_remove', {mod_id: p.mod_id, ...(i === null ? {} : {index: i})}); setProject(r.project); gone(t('dens.removed')); } catch (e) { msg(esc(e.message), 'bad'); }
      return;
    }
    if (S.view === '3d') setView('terrain');
    S.densOn = true;
    const k = Object.keys(d.paint || {})[0], r = i === null ? [...k.split(',').map(v => v * 8), 8, 8] : zoneBox(areas[i].rects);
    goTo(r[0] + r[2] / 2, r[1] + r[3] / 2, Math.max(S.s, 1.5)); renderDensity();
    if (b.dataset.act === 'edit') densityArea(areas[i].rect ? 'rect' : 'poly', i);
  }));
}

// ------------------------------------------------------------------ layers of the project: what is seen and what is locked
S.hidden = new Set();
const LAYER_ROWS = [['houses', p => (p.moved || []).length + (p.demolished || []).length + (p.cleared || []).length], ['bunkers', p => (p.placements || []).length],
  ['ground', p => Object.keys((p.ground || {}).cells || {}).length], ['decor', p => (p.decor || []).length], ['lines', p => (p.lines || []).length], ['zones', p => (p.game_zones || []).length],
  ['density', p => ((p.density || {}).areas || []).length + ((p.density || {}).paint ? 1 : 0)], ['rooms', p => (p.room_names || []).length],
  ['spawns', p => (p.spawn_points || []).length], ['objects', p => (p.objects || []).length]];
const HIDEABLE = ['ground', 'decor', 'lines', 'zones', 'density', 'spawns', 'objects'];
const layerOn = k => !S.hidden.has(k);
function renderLayers() {
  const p = S.project, locked = p.locked || [], rows = LAYER_ROWS.filter(([k, n]) => n(p) || locked.includes(k));
  $('#projLayers').innerHTML = !rows.length ? '' : t('layer.head', rows.map(([k]) => {
    const lock = locked.includes(k);
    return `<div class="lay" data-k="${k}"><span>${esc(t(`layer.${k}`))}</span>`
      + (HIDEABLE.includes(k) ? `<button data-a="see" aria-pressed="${layerOn(k)}">${esc(t(layerOn(k) ? 'layer.shown' : 'layer.hidden'))}</button>` : '')
      + `<button data-a="lock" aria-pressed="${lock}">${esc(t(lock ? 'layer.locked' : 'layer.open'))}</button></div>`;
  }).join(''));
  $$('#projLayers .lay button').forEach(b => b.onclick = async () => {
    const k = b.parentElement.dataset.k;
    if (b.dataset.a === 'see') { S.hidden.has(k) ? S.hidden.delete(k) : S.hidden.add(k); renderLayers(); return redraw(); }
    try { setProject((await api('layer_lock', {mod_id: p.mod_id, layer: k, on: !locked.includes(k)})).project); } catch (e) { msg(esc(e.message), 'bad'); }
  });
}

// ------------------------------------------------------------------ painted ground
S.landImg = {}; S.landCat = null; S.landLast = {what: 'grass', radius: 2, shape: 'brush'};
async function landCat() { return S.landCat || (S.landCat = (await api('ground')).kinds); }
const landColor = what => what === 'erase' ? '#ffffff' : ((S.landCat || []).find(k => k.id === what) || {color: '#c06fd0'}).color;
async function landLoad(k) {   // a cell of the project's raster as a picture, one pixel for a square
  const box = S.landImg; box[k] = false;
  await landCat();
  const raw = Uint8Array.from(atob(S.project.ground.cells[k]), c => c.charCodeAt(0));
  const a = new Uint8Array(await new Response(new Blob([raw]).stream().pipeThrough(new DecompressionStream('deflate'))).arrayBuffer());
  const c = document.createElement('canvas'); c.width = c.height = 256;
  const g = c.getContext('2d'), d = g.createImageData(256, 256), col = {};
  S.landCat.forEach(q => { col[q.code] = [1, 3, 5].map(i => parseInt(q.color.substr(i, 2), 16)); });
  for (let i = 0; i < 65536; i++) if (a[i]) d.data.set([...(col[a[i]] || [192, 111, 208]), 205], 4 * i);
  g.putImageData(d, 0, 0);
  if (S.landImg === box) { box[k] = c; redraw(); }
}
function drawLand() {
  const p = S.project, box = visibleBox();
  if (layerOn('ground')) drawNewMap();
  if (layerOn('ground')) for (const k of Object.keys((p.ground || {}).cells || {})) {
    const c = S.landImg[k]; if (c === undefined) { landLoad(k).catch(() => {}); continue; } if (!c) continue;
    const [x, y] = k.split(',').map(v => v * 256);
    if (x + 256 < box[0] || y + 256 < box[1] || x > box[2] || y > box[3]) continue;
    inWorld(() => { ctx.imageSmoothingEnabled = false; ctx.drawImage(c, x, y, 256, 256); });
  }
  if (layerOn('decor')) (p.decor || []).forEach((q, i) => drawThing(q, S.pickedDecor && S.pickedDecor.includes(i) ? '#fff' : '#ffd23e'));
  const d = S.decoring;
  if (d) {
    d.pending.forEach(q => drawThing(q, '#3fbf6a'));
    if (S.mouse && d.item) decorSpots(...S.mouse).forEach(([x, y]) => drawThing({x, y, z: 0, tile: d.item.tiles[d.v], parts: d.item.parts[d.v]}, '#ffffff', true));
  }
  const b = S.brush; if (!b || !b.land) return;
  for (const s of b.land.strokes) drawStroke(s);
  if (S.mouse && b.land.radius) {
    const r = b.land.shape === 'area' ? 1 : b.land.radius, n = 2 * r - 1;
    rectPath(S.mouse[0] - r + 1, S.mouse[1] - r + 1, n, n); ctx.lineWidth = 2; ctx.strokeStyle = '#fff'; ctx.stroke();
  }
}
function drawStroke(s) {
  ctx.save(); ctx.globalAlpha = .75; ctx.fillStyle = ctx.strokeStyle = landColor(s.what);
  if (s.shape === 'area') { rectPath(...s.rect); ctx.fill(); }
  else {
    ctx.lineWidth = (2 * s.radius - 1) * S.s; ctx.lineCap = s.radius > 1 ? 'round' : 'square'; ctx.lineJoin = 'round'; ctx.beginPath();
    s.points.forEach(([x, y], i) => { const [a, b] = toScreen(x + .5, y + .5); i ? ctx.lineTo(a, b) : ctx.moveTo(a, b); });
    if (s.points.length === 1) { const [a, b] = toScreen(s.points[0][0] + .5, s.points[0][1] + .5); ctx.lineTo(a + .01, b); }
    ctx.stroke();
  }
  ctx.restore();
}
function drawThing(q, col, ghost) {
  const n = q.parts.filter(v => v[2] === 0), [sx, sy] = toScreen(q.x, q.y);
  if (sx < -400 || sy < -400 || sx > W + 400 || sy > H + 400) return;
  ctx.save(); ctx.fillStyle = col + (ghost ? '66' : 'aa'); ctx.strokeStyle = '#000'; ctx.lineWidth = 1;
  if (S.view !== '3d' && S.s < 2) { ctx.fillRect(sx - 1, sy - 1, 3, 3); return ctx.restore(); }
  for (const [dx, dy] of n) { rectPath(q.x + dx, q.y + dy, 1, 1); ctx.fill(); ctx.stroke(); }
  ctx.restore();
}
function dragRect(a, b) { const x = Math.min(a[0], b[0]), y = Math.min(a[1], b[1]); return [x, y, Math.abs(a[0] - b[0]) + 1, Math.abs(a[1] - b[1]) + 1]; }
async function startLand() {
  if (!(await ensureProject())) return;
  await landCat(); stopPlacing(); S.hidden.delete('ground');
  if (S.view === '3d') setView('terrain');
  if (S.s < 1) S.s = 2;
  const L = {...S.landLast, strokes: []}, box = $('#check'); box.classList.remove('hidden'); cv.classList.add('placing');
  const paint = () => {
    $('#ldCount').textContent = t('land.count', L.strokes.length);
    $('#ldDo').disabled = $('#ldBack').disabled = !L.strokes.length;
    $$('#ldKinds button').forEach(b => b.classList.toggle('on', b.dataset.w === L.what));
    $('#ldOwn').classList.toggle('on', !S.landCat.some(k => k.id === L.what) && L.what !== 'erase');
    $('#ldRow').classList.toggle('hidden', L.shape === 'area');
    redraw();
  };
  box.innerHTML = t('land.form', S.landCat.map(k => `<button data-w="${k.id}"><i class="chip" style="background:${k.color}"></i>${esc(nm(k))}</button>`).join(''), L.radius * 2 - 1, L.radius);
  L.at = p => {
    const last = L.strokes[L.strokes.length - 1];
    if (!S.brush.last) { S.brush.last = p; L.strokes.push(L.shape === 'area' ? {what: L.what, shape: 'area', from: p, rect: [...p, 1, 1]} : {what: L.what, shape: 'brush', radius: L.radius, points: [p]}); }
    else if (last.shape === 'area') last.rect = dragRect(last.from, p);
    else { const q = last.points[last.points.length - 1]; if (q[0] !== p[0] || q[1] !== p[1]) last.points.push(p); }
    paint();
  };
  S.brush = {land: L};
  $('#ldShape').value = L.shape; $('#ldShape').onchange = e => { L.shape = e.target.value; paint(); };
  $('#ldSize').oninput = e => { L.radius = +e.target.value; $('#ldSizeV').textContent = `${L.radius * 2 - 1}`; redraw(); };
  $$('#ldKinds button').forEach(b => b.onclick = () => { L.what = b.dataset.w; paint(); });
  $('#ldOwn').onclick = () => floorDialog(q => { L.what = q; paint(); });
  $('#ldBack').onclick = () => { L.strokes.pop(); paint(); };
  $('#ldCancel').onclick = stopPlacing;
  $('#ldDo').onclick = async () => {
    $('#ldCount').innerHTML = t('dens.writing'); $('#ldDo').disabled = true;
    try {
      const r = await api('ground_paint', {mod_id: S.project.mod_id, strokes: L.strokes.map(({from, ...s}) => s)});
      S.landLast = {what: L.what, radius: L.radius, shape: L.shape}; stopPlacing(); setProject(r.project); loadProjects(S.project.mod_id); tab('project');
      const c = r.result.changed; msg(t('land.done', c.painted) + (c.skipped ? ' ' + t('land.dry', c.skipped) : ''), 'ok');
    } catch (e) { $('#ldCount').innerHTML = `<span class="msg bad">${esc(e.message)}</span>`; $('#ldDo').disabled = false; }
  };
  paint();
}
// pictures from the server page by page: floors, trees, things
function pagedPicker(box, call, picked, cats) {
  let rows = [], total = 0, sel = null, cat = cats ? cats[0].id : '', run = 0;
  box.innerHTML = `<label class="pgsrc hidden">${esc(t('own.from'))}<select><option value="">${esc(t('own.fromGame'))}</option></select></label>`
    + (cats ? `<select class="pgcat">${cats.map(c => `<option value="${c.id}">${esc(nm(c))}</option>`).join('')}</select>` : '')
    + `<input type="search" placeholder="${esc(t('land.search'))}"><div class="tilepick"></div>`;
  const grid = box.querySelector('.tilepick'), inp = box.querySelector('input'), src = box.querySelector('.pgsrc select');
  tileMods().then(mods => {   // the mods on this computer that bring tiles of their own
    src.insertAdjacentHTML('beforeend', mods.map(m => `<option value="${esc(m.id)}">${esc(m.name)}</option>`).join(''));
    src.value = mods.some(m => m.id === S.tileFrom) ? S.tileFrom : ''; src.parentElement.classList.toggle('hidden', !mods.length);
    if (src.value) { if (cats) box.querySelector('.pgcat').classList.add('hidden'); load(); }
  }).catch(() => {});
  src.onchange = e => { e.stopPropagation(); S.tileFrom = src.value; inp.value = ''; if (cats) box.querySelector('.pgcat').classList.toggle('hidden', !!src.value); load().catch(fail); };
  const fail = e => { grid.innerHTML = `<p class="msg bad">${esc(e.message)}</p>`; };
  const load = async more => {
    const me = ++run; if (!more) rows = [];
    const r = await api(`${call}?search=${encodeURIComponent(inp.value.trim())}&offset=${rows.length}` + (cats ? `&cat=${inp.value.trim() ? '' : cat}` : '') + (src.value ? `&source=${encodeURIComponent(src.value)}` : '') + modQ());
    if (me !== run) return;
    rows = rows.concat(r.items); total = r.total; draw();
  };
  const draw = () => {
    grid.innerHTML = rows.map((q, i) => { const n = (q.tiles || [q.tile]); return `<button data-i="${i}" class="${q === sel ? 'on' : ''}" title="${esc(nm(q))}"><img loading="lazy" src="${spriteUrl(n[n.length > 4 ? 3 : 0])}"><small>${esc(nm(q))}</small></button>`; }).join('')
      + (rows.length < total ? `<button data-more="1">${esc(t('land.more', total - rows.length))}</button>` : rows.length ? '' : `<small class="muted">${esc(t('land.none'))}</small>`);
    grid.querySelectorAll('[data-i]').forEach(b => b.onclick = () => { sel = rows[+b.dataset.i]; grid.querySelectorAll('button').forEach(x => x.classList.toggle('on', x === b)); picked(sel); });
    const m = grid.querySelector('[data-more]'); if (m) m.onclick = () => load(true);
  };
  let wait; inp.oninput = () => { clearTimeout(wait); wait = setTimeout(() => load(), 220); };
  if (cats) box.querySelector('.pgcat').onchange = e => { cat = e.target.value; inp.value = ''; load(); };
  load().catch(fail);
}
function floorDialog(done) {
  modal(t('land.floors') + '<div id="flBox"></div>');
  pagedPicker($('#flBox'), 'floors', q => { closeModal(); done(q.tile); });
}

// ------------------------------------------------------------------ trees and things on the map
async function startDecor() {
  if (!(await ensureProject())) return;
  if (!S.decorCats) S.decorCats = (await api('decor?cat=trees')).cats;
  stopPlacing(); S.hidden.delete('decor'); if (S.view === '3d') setView('terrain'); if (S.s < 4) S.s = 6;
  const box = $('#check'); box.classList.remove('hidden'); cv.classList.add('placing');
  S.decoring = {item: null, v: 0, how: 'one', pending: []};
  box.innerHTML = t('decor.form');
  pagedPicker($('#dcBox'), 'decor', q => { S.decoring.item = q; S.decoring.v = q.tiles.length > 4 ? 3 : 0; decorShow(); }, S.decorCats);
  $('#dcHow').onchange = e => { S.decoring.how = e.target.value; redraw(); };
  $('#dcBack').onclick = () => { S.decoring.pending.splice(S.decoring.lastAt || 0); S.decoring.lastAt = 0; decorShow(); };
  $('#dcCancel').onclick = stopPlacing;
  $('#dcDo').onclick = async () => {
    const d = S.decoring; $('#dcState').innerHTML = t('dens.writing'); $('#dcDo').disabled = true;
    try {
      const r = await api('decor_add', {mod_id: S.project.mod_id, items: d.pending.map(({x, y, z, tile}) => ({x, y, z, tile}))});
      stopPlacing(); setProject(r.project); loadProjects(S.project.mod_id); tab('project'); msg(t('decor.done', r.result.changed), 'ok');
    } catch (e) { $('#dcState').innerHTML = `<span class="msg bad">${esc(e.message)}</span>`; $('#dcDo').disabled = false; }
  };
  decorShow();
}
function decorShow() {
  const d = S.decoring, q = d.item;
  $('#dcCur').innerHTML = q ? `<span>${esc(nm(q))}${q.size[0] * q.size[1] > 1 ? ` · ${q.size[0]}×${q.size[1]}` : ''}</span>`
    + (q.tiles.length > 1 ? `<button id="dcTurn" title="R">↻ ${d.v + 1}/${q.tiles.length}</button>` : '') + d.item.parts[d.v].slice(0, 4).map(v => `<img src="${spriteUrl(v[3])}">`).join('') : '';
  if ($('#dcTurn')) $('#dcTurn').onclick = decorTurn;
  $('#dcState').textContent = d.pending.length ? t('decor.count', d.pending.length) : t(q ? 'decor.click' : 'decor.choose');
  $('#dcDo').disabled = $('#dcBack').disabled = !d.pending.length; redraw();
}
function decorTurn() { const d = S.decoring; if (d.item) { d.v = (d.v + 1) % d.item.tiles.length; decorShow(); } }
function decorSpots(x, y) {   // one, three in a row, four corners of a yard: the step is the size of the thing and three squares
  const d = S.decoring, w = d.item.size[0] + 2, h = d.item.size[1] + 2;
  return {one: [[x, y]], row: [0, 1, 2].map(i => [x + i * w, y]), col: [0, 1, 2].map(i => [x, y + i * h]), corners: [[x, y], [x + 2 * w, y], [x, y + 2 * h], [x + 2 * w, y + 2 * h]]}[d.how];
}
async function decorClick(X, Y) {
  const d = S.decoring; if (!d.item) return;
  const items = decorSpots(X, Y).map(([x, y]) => ({x, y, z: 0, tile: d.item.tiles[d.v]}));
  try {
    const r = await api('decor_check', {mod_id: S.project.mod_id, items, pending: d.pending.map(({x, y, z, tile}) => ({x, y, z, tile}))});
    if (S.decoring !== d) return;
    if (r.status === 'block') { $('#dcState').innerHTML = `<span class="msg bad">${r.problems.map(esc).join(' ')}</span>`; return; }
    d.lastAt = d.pending.length; d.pending.push(...r.objects); decorShow();
    if (r.warnings.length) $('#dcState').textContent += ' ' + r.warnings.join(' ');
  } catch (e) { $('#dcState').innerHTML = `<span class="msg bad">${esc(e.message)}</span>`; }
}
function startDecorPick() {   // drag over placed things: take them away or move them together
  stopPlacing(); S.hidden.delete('decor'); if (S.view === '3d') setView('terrain'); if (S.s < 2) S.s = 4;
  const box = $('#check'), L = {strokes: [], rect: null}; let ids = [];
  box.classList.remove('hidden'); cv.classList.add('placing'); box.innerHTML = t('decor.pick');
  const show = () => { $('#dcState').textContent = t('decor.picked', ids.length); $$('#check [data-m]').forEach(b => b.disabled = !ids.length); S.pickedDecor = ids; redraw(); };
  L.at = p => {
    if (!S.brush.last) S.brush.last = p;
    const [x, y, w, h] = dragRect(S.brush.last, p); L.strokes = [{what: 'erase', shape: 'area', rect: [x, y, w, h]}];
    ids = (S.project.decor || []).flatMap((q, i) => q.parts.some(v => q.x + v[0] >= x && q.x + v[0] < x + w && q.y + v[1] >= y && q.y + v[1] < y + h) ? [i] : []); show();
  };
  S.brush = {land: L};
  const run = async (call, extra, done) => {
    $('#dcState').innerHTML = t('dens.writing');
    try { const r = await api(call, {mod_id: S.project.mod_id, index: ids, ...extra}); S.pickedDecor = null; stopPlacing(); setProject(r.project); msg(t(done, ids.length), 'ok'); }
    catch (e) { $('#dcState').innerHTML = `<span class="msg bad">${esc(e.message)}</span>`; }
  };
  $('#dcDel').onclick = () => run('decor_remove', {}, 'decor.removed');
  $('#dcMove').onclick = () => run('decor_move', {dx: Math.round(+$('#dcDx').value || 0), dy: Math.round(+$('#dcDy').value || 0)}, 'decor.moved');
  $('#dcCancel').onclick = () => { S.pickedDecor = null; stopPlacing(); };
  show();
}
function renderLand() {
  const p = S.project, cells = Object.keys((p.ground || {}).cells || {}), n = (p.decor || []).length;
  $('#projLand').innerHTML = t('land.head', (cells.length ? t('land.item', cells.length) : '') + (n ? t('decor.item', n) : ''));
  $('#ldStart').onclick = () => startLand().catch(e => alert(e.message)); $('#dcStart').onclick = () => startDecor().catch(e => alert(e.message));
  $$('#projLand .item button').forEach(b => b.onclick = () => {
    const k = cells[0] && cells[0].split(',').map(v => v * 256 + 128), q = (p.decor || [])[0];
    if (b.dataset.act === 'pick') return startDecorPick();
    if (S.view === '3d') setView('terrain');
    b.dataset.act === 'goLand' ? goTo(k[0], k[1], 2) : goTo(q.x, q.y, 6);
  });
}

// ------------------------------------------------------------------ room names: a building or an area
async function roomNames() { return S.roomNames || (S.roomNames = (await api('room_names')).rooms); }
const roomTitle = id => { const r = (S.roomNames || []).find(x => x.id === id); return r && nm(r) !== id ? `${nm(r)} (${id})` : id; };
const roomOptions = (list, first) => `<option value="">${esc(first)}</option>` + list.filter(r => r.id !== 'emptyoutside')
  .map(r => `<option value="${esc(r.id)}">${esc(roomTitle(r.id))}${r.loot ? '' : ' · ' + esc(t('rooms.noLoot'))}</option>`).join('');
async function roomsDialog(X, Y) {
  modal(t('common.reading'));
  try {
    const [list, b] = await Promise.all([roomNames(), api(`building_rooms?x=${X}&y=${Y}` + modQ())]);
    const rows = b.rooms.filter(r => r.id !== 'emptyoutside');
    modal(t('rooms.dlg', rows.map(r => `<label class="zn"><span>${esc(roomTitle(r.id))}${r.count > 1 ? ' ×' + r.count : ''}</span><select data-from="${esc(r.id)}">${roomOptions(list.filter(x => x.id !== r.id), t('rooms.same'))}</select></label>`).join('')));
    $$('#modal select[data-from]').forEach((s, i) => { s.value = rows[i].to || ''; });
    $('#rmOk').onclick = async () => {
      const names = Object.fromEntries($$('#modal select[data-from]').filter(s => s.value).map(s => [s.dataset.from, s.value]));
      if (!S.project.mod_id && !Object.keys(names).length) return closeModal();
      if (!S.project.mod_id && !(await newProject())) return;
      $('#rmMsg').innerHTML = t('dens.writing'); $('#rmOk').disabled = true;
      try {
        const r = await api('room_rename', {mod_id: S.project.mod_id, names, at: [X, Y]});
        closeModal(); setProject(r.project); loadProjects(S.project.mod_id); await showObject(X, Y);
        $('#status').textContent = t('rooms.done', r.result.rooms_renamed);
      } catch (e) { $('#rmMsg').innerHTML = `<span class="msg bad">${esc(e.message)}</span>`; $('#rmOk').disabled = false; }
    };
  } catch (e) { modal(`<p class="msg bad">${esc(e.message)}</p>`); }
}
async function roomsArea(shape) {
  const list = await roomNames(), f = {type: 'rooms', from: '', to: '', level: '', mode: 'intersects'};
  const args = () => ({names: {[f.from || '*']: f.to}, level: f.level === '' ? null : +f.level, mode: f.mode, ...zoneShape(), mod_id: S.project.mod_id || null});
  const own = {title: t('rooms.title'), f, no: 0,
    async check() {
      const z = S.zoning, no = ++own.no; $('#rmDo').disabled = true;
      if (!f.to) { $('#rmState').textContent = t('rooms.pickNew'); return; }
      try {
        const r = await api('room_rename_check', args());
        if (S.zoning !== z || own.no !== no) return;
        const by = {}; r.rooms.forEach(q => { by[q.name] = (by[q.name] || 0) + 1; });
        $('#rmState').innerHTML = r.total ? t('rooms.found', r.total, Object.entries(by).map(([n, c]) => `${esc(roomTitle(n))} ×${c}`).join(', ')) : t('rooms.none');
        own.rooms = r.rooms; $('#rmDo').disabled = !r.total; redraw();
      } catch (e) { if (S.zoning === z) $('#rmState').innerHTML = `<span class="msg bad">${esc(e.message)}</span>`; }
    },
    form() {
      const box = $('#check'); box.classList.remove('hidden');
      box.innerHTML = t('rooms.form', roomOptions(list, t('rooms.any')), roomOptions(list, t('rooms.choose')));
      $('#rmFrom').onchange = e => { f.from = e.target.value; own.check(); };
      $('#rmTo').onchange = e => { f.to = e.target.value; own.check(); };
      $('#rmLevel').onchange = e => { f.level = e.target.value; own.check(); };
      $('#rmMode').onchange = e => { f.mode = e.target.checked ? 'contained' : 'intersects'; own.check(); };
      $('#rmCancel').onclick = stopPlacing;
      $('#rmDo').onclick = async () => {
        if (!S.project.mod_id && !(await newProject())) return;
        const a = args(); $('#rmState').innerHTML = t('dens.writing'); $('#rmDo').disabled = true;
        try {
          const r = await api('room_rename', a);
          stopPlacing(); setProject(r.project); loadProjects(S.project.mod_id); tab('project'); msg(t('rooms.done', r.result.rooms_renamed), 'ok');
        } catch (e) { $('#rmState').innerHTML = `<span class="msg bad">${esc(e.message)}</span>`; $('#rmDo').disabled = false; }
      };
    }};
  startZone(shape, undefined, own);
}
function renderRooms() {
  const p = S.project, qs = p.room_names || [];
  $('#projRooms').innerHTML = t('rooms.head', qs.length, qs.map((q, i) => {
    const b = q.at ? q.bbox : zoneBox(q.rects);
    return t('rooms.item', i, i + 1, q.from ? esc(roomTitle(q.from)) : esc(t('rooms.any')), esc(roomTitle(q.to)), (q.at ? t('rooms.building') : `${b[2]}×${b[3]}`) + ` · ${b[0]}, ${b[1]}`);
  }).join(''));
  $$('#projRooms [data-draw]').forEach(b => b.onclick = () => roomsArea(b.dataset.draw));
  $$('#projRooms .item').forEach(el => el.querySelectorAll('button').forEach(b => b.onclick = async () => {
    const i = +el.dataset.i, q = qs[i], r = q.at ? q.bbox : zoneBox(q.rects);
    if (b.dataset.act === 'go') { if (S.view === '3d') setView('terrain'); return goTo(r[0] + r[2] / 2, r[1] + r[3] / 2, Math.max(S.s, 3)); }
    msg(t('dens.writing'));
    try { const x = await api('room_rename_remove', {mod_id: p.mod_id, index: i}); setProject(x.project); gone(t('rooms.removed')); } catch (e) { msg(esc(e.message), 'bad'); }
  }));
  if (qs.length && !S.roomNames) roomNames().then(renderRooms);
}
const EMPTY = () => ({mod_id: '', name: '', map: 'Muldraugh, KY', placements: [], mtime: 0});
// ------------------------------------------------------------------ spawn points: where a new player can appear
const SPAWN_COL = '#c9a2ff';
async function spawnsCat() { return S.spawnsCat || (S.spawnsCat = await api('spawns')); }
const spawnWho = q => (q.professions || []).map(k => S.spawnsCat ? nm(S.spawnsCat.professions.find(x => x.id === k) || {uk: k}) : k).join(', ') || t('spawn.all');
async function startSpawn(index) {
  if (!(await ensureProject())) return;
  stopPlacing(); if (S.view === '3d') setView('terrain');
  S.spawning = {index}; cv.classList.add('placing');
  $('#placingName').textContent = t('spawn.placing'); $('#placingHint').textContent = t('spawn.hint'); $('#placing').classList.remove('hidden');
}
async function spawnDialog(X, Y, index) {
  if (!(await ensureProject())) return;
  const c = await spawnsCat(), old = index === undefined ? null : S.project.spawn_points[index], on = new Set(old && old.professions || []);
  const ask = z => api('spawn_check', {mod_id: S.project.mod_id, x: X, y: Y, z, index});
  let z = old ? old.z : 0, r = await ask(z);
  if (z && r.status === 'block' && !r.levels.includes(z)) r = await ask(z = 0);   // moved to where there is no such floor
  modal(t('spawn.dlg', r.levels.length > 1 ? t('spawn.floor', r.levels.map(l => `<option value="${l}" ${l === z ? 'selected' : ''}>${l}</option>`).join('')) : '',
    c.professions.map(k => `<label><input type="checkbox" value="${k.id}" ${on.has(k.id) ? 'checked' : ''}><span>${esc(nm(k))}</span></label>`).join(''),
    t(old ? 'spawn.save' : 'spawn.add')));
  const show = () => {
    const q = r.point || {x: X, y: Y};
    $('#spState').innerHTML = `<p class="msg ${r.status === 'ok' ? 'ok' : r.status === 'warn' ? '' : 'bad'}">${esc([`${q.x}, ${q.y}` + (q.room ? ' · ' + t('spawn.room', q.room) : ''), ...r.problems, ...r.warnings].join(' · '))}</p>`;
    $('#spOk').disabled = r.status === 'block';
  };
  show();
  if ($('#spZ')) $('#spZ').onchange = async e => { z = +e.target.value; r = await ask(z); show(); };
  $('#spOk').onclick = async () => {
    const a = {mod_id: S.project.mod_id, x: X, y: Y, z, professions: [...document.querySelectorAll('.kits input:checked')].map(i => i.value)};
    if (old) a.index = index;
    try {
      setProject(await api(old ? 'spawn_edit' : 'spawn_add', a)); closeModal(); tab('project');
      msg(esc(t(old ? 'spawn.saved' : 'spawn.added')) + t(EMBEDDED ? 'extras.saveHintHost' : 'extras.saveHint'), 'ok');
    } catch (e) { $('#spState').innerHTML = `<p class="msg bad">${esc(e.message)}</p>`; }
  };
}
function renderSpawns() {
  const p = S.project, qs = p.spawn_points || [];
  $('#projSpawns').innerHTML = t('spawn.head', qs.length, qs.map((q, i) => t('spawn.item', i, SPAWN_COL, i + 1,
    esc(q.room ? t('spawn.house', q.room) : t('spawn.outdoors')), esc(`${q.x}, ${q.y}${q.z ? t('extras.dotLevel', q.z) : ''} · ${spawnWho(q)}`))).join(''),
    qs.length ? t('spawn.region', esc(p.name || p.mod_id)) : '');
  $('#projSpawns [data-new]').onclick = () => startSpawn();
  $$('#projSpawns .item').forEach(el => el.querySelectorAll('button').forEach(b => b.onclick = async () => {
    const i = +el.dataset.p, q = qs[i];
    if (S.view === '3d') setView('terrain');
    if (b.dataset.act === 'go') goTo(q.x, q.y, Math.max(S.s, 4));
    if (b.dataset.act === 'edit') spawnDialog(q.x, q.y, i);
    if (b.dataset.act === 'move') { goTo(q.x, q.y, Math.max(S.s, 4)); startSpawn(i); }
    if (b.dataset.act === 'del') { stopPlacing(); takeOut('spawn_remove', {mod_id: p.mod_id, index: i}); }
  }));
  if (!S.spawnsCat && qs.some(q => q.professions)) spawnsCat().then(renderSpawns);
}
function drawSpawns() {
  if (!layerOn('spawns')) return;
  (S.project.spawn_points || []).forEach((q, i) => {
    const [x, y] = toScreen(q.x + 0.5, q.y + 0.5), r = Math.max(5, Math.min(10, S.s * 2.5));
    ctx.beginPath(); ctx.arc(x, y, r, 0, 7); ctx.fillStyle = SPAWN_COL; ctx.fill(); ctx.strokeStyle = '#000'; ctx.lineWidth = 1.5; ctx.stroke();
    if (S.s < 0.4) return;
    ctx.font = '600 12px Segoe UI'; ctx.lineWidth = 3; ctx.strokeText(t('spawn.label', i + 1), x + r + 3, y + 4);
    ctx.fillStyle = SPAWN_COL; ctx.fillText(t('spawn.label', i + 1), x + r + 3, y + 4);
  });
}
// ------------------------------------------------------------------ objects: doors and keys, containers, lights, obstacles
const OBJ_COL = {model: '#c79bff', door: '#ff9f43', key: '#ffd76e', container: '#8fd3c8', light: '#fff3b0', obstacle: '#b0b6c2'};
const LIGHTS = [['#ffffff', 'white'], ['#ffd9a0', 'warm'], ['#ff5a4a', 'red'], ['#5aff7a', 'green'], ['#6fa8ff', 'blue']];
async function objectsCat() { return S.objectsCat || (S.objectsCat = await api('objects')); }
const ownGroups = kind => ((S.project && S.project.own_tiles || {}).things || []).filter(q => q.kind === kind)
  .map(q => ({uk: q.name, en: q.name, type: '', own: true, tiles: q.files.slice(0, kind === 'door' ? 1 : 99).map((_, i) => `${S.project.own_tiles.set}_${q.at + i}`)}));
const objTile = (kind, tile) => {
  const g = [...(S.objectsCat ? S.objectsCat.tiles[kind] : []), ...ownGroups(kind), ...Object.values(S.modTiles || {}).flatMap(m => m.tiles[kind])].find(q => q.tiles.includes(tile));
  return g ? nm(g) : tile;
};
async function tileMods() { return S.tileMods || (S.tileMods = (await api('own_tiles')).mods); }
async function modTiles(id) { S.modTiles = S.modTiles || {}; return S.modTiles[id] || (S.modTiles[id] = await api('mod_tiles?id=' + encodeURIComponent(id))); }
async function tileSource(box, kind, tile, mod, none, changed) {   // the picker with a choice where the tiles come from
  const mods = await tileMods(), own = ownGroups(kind);
  box.innerHTML = `<label>${esc(t('own.from'))}<select data-src="1"><option value="">${esc(t('own.fromGame'))}</option>${mods.map(m => `<option value="${esc(m.id)}" ${m.id === mod ? 'selected' : ''}>${esc(m.name)}</option>`).join('')}</select></label><div></div>`;
  const src = box.querySelector('select'), inner = box.lastElementChild;
  const show = async () => {
    let g;
    try { g = src.value ? (await modTiles(src.value)).tiles[kind] : own.concat(S.objectsCat.tiles[kind]); } catch (e) { inner.innerHTML = `<p class="msg bad">${esc(e.message)}</p>`; return; }
    if (!g.length) inner.innerHTML = `<p class="muted">${esc(t('own.noneInMod'))}</p>`; else tilePicker(inner, g, tile, none, changed);
  };
  src.onchange = e => { e.stopPropagation(); show(); };
  if (!mods.length) src.parentElement.classList.add('hidden');
  await show();
}
const spriteUrl = name => 'sprite?name=' + encodeURIComponent(name);
const doorsOf = p => (p.objects || []).map((o, i) => ({o, i})).filter(q => q.o.kind === 'door');
const rgbHex = c => '#' + c.map(v => Math.round(v * 255).toString(16).padStart(2, '0')).join('');
async function startObject(kind, index) {
  if (!(await ensureProject())) return;
  stopPlacing(); if (S.view === '3d') setView('terrain');
  S.objecting = {kind, index}; cv.classList.add('placing');
  $('#placingName').textContent = t(`obj.kind.${kind}`); $('#placingHint').textContent = t(kind === 'door' ? 'obj.hintDoor' : 'obj.hint');
  $('#placing').classList.remove('hidden');
}
async function moveObject(X, Y, index) {
  const o = S.project.objects[index];
  if (o.kind === 'door') return objectDialog('door', X, Y, index);   // which edge: ask again
  try { setProject(await api('object_edit', {mod_id: S.project.mod_id, index, x: X, y: Y})); } catch (e) { alert(e.message); }
}
function tilePicker(box, groups, tile, none, changed) {   // things with pictures, a search and ↻ for the turned variants
  let g = groups.find(q => q.tiles.includes(tile)) || null;
  box.innerHTML = `<input type="search" placeholder="${esc(t('obj.search', groups.length))}"><div class="tilepick"></div><div class="row tilecur"></div>`;
  const grid = box.querySelector('.tilepick'), cur = box.querySelector('.tilecur');
  const list = () => {
    const w = box.querySelector('input').value.trim().toLowerCase();
    const hit = groups.filter(q => !w || (q.uk + ' ' + q.en + ' ' + q.type + ' ' + q.tiles[0]).toLowerCase().includes(w));
    grid.innerHTML = (none && !w ? `<button data-g="-1" class="${g ? '' : 'on'}">${esc(none)}</button>` : '')
      + hit.slice(0, 80).map(q => `<button data-g="${groups.indexOf(q)}" class="${q === g ? 'on' : ''}" title="${esc(nm(q))}"><img loading="lazy" src="${spriteUrl(q.tiles[0])}"><small>${esc(nm(q))}</small></button>`).join('')
      + (hit.length > 80 ? `<small class="muted">${esc(t('obj.more', hit.length - 80))}</small>` : '');
    grid.querySelectorAll('button').forEach(b => b.onclick = () => { g = groups[+b.dataset.g] || null; tile = g ? g.tiles[0] : ''; list(); show(); changed(tile); });
  };
  const show = () => {
    cur.innerHTML = g ? `<span>${esc(nm(g))}</span>` + (g.tiles.length > 1 ? `<button data-turn="1">↻ ${g.tiles.indexOf(tile) + 1}/${g.tiles.length}</button><img src="${spriteUrl(tile)}">` : '') : '';
    const b = cur.querySelector('[data-turn]');
    if (b) b.onclick = () => { tile = g.tiles[(g.tiles.indexOf(tile) + 1) % g.tiles.length]; show(); changed(tile); };
  };
  box.querySelector('input').oninput = list; list(); show();
}
async function objectDialog(kind, X, Y, index, keyNo, start) {   // start: what is chosen already when the kind was changed inside
  if (!(await ensureProject())) return;
  const c = await objectsCat(), p = S.project, old = index === undefined ? null : p.objects[index];
  const moved = !!old && (old.x !== X || old.y !== Y);
  const f = {...(old && !start ? {} : {locked: true, open: false, fill: 'kits', kits: ['food', 'water'], color: [1, 0.85, 0.63], radius: 8, power: 'always', key: keyNo}), ...(old || {}), ...(start || {}), kind};
  let skin = f.look || kind === 'model' ? 'model' : 'tile', use = f.use || 'scenery', models = null;
  let z = old ? old.z : 0, at = [X, Y], r = null, timer = 0;
  const probe = await api('object_check', {kind, x: X, y: Y, z, fields: {}, mod_id: p.mod_id, index});
  if (!$('#modal')) return;
  let doors = probe.here.doors, hasBox = probe.here.container;
  let mode = start || kind === 'model' ? 'new' : old ? (old.tile || old.look ? 'new' : 'map') : kind === 'container' ? (hasBox ? 'map' : 'new') : kind === 'door' ? (doors.some(d => d.what === 'door') ? 'map' : 'new') : 'new';
  if (kind === 'door' && old && !moved) at = [old.x, old.y]; else delete f.dir;
  const others = doorsOf(p).filter(q => q.i !== index);
  const sel = (id, rows, v) => `<select id="${id}">${rows.map(([k, s]) => `<option value="${esc(String(k))}" ${String(k) === String(v) ? 'selected' : ''}>${esc(s)}</option>`).join('')}</select>`;
  const lab = (s, h) => `<label>${esc(s)}${h}</label>`;
  const chk = (id, s, on) => `<label class="chk"><input type="checkbox" id="${id}" ${on ? 'checked' : ''}><span>${esc(s)}</span></label>`;
  let h = kind === 'model' || start ? lab(t('mdl.use'), sel('obUse', ['scenery', 'item', 'obstacle', 'container', 'light', 'door'].map(k => [k, t(`mdl.use.${k}`)]), kind === 'model' ? use : kind)) : '';
  const skins = `<div id="obSkins">${lab(t('mdl.skin'), sel('obSkin', [['tile', t('mdl.skin.tile')], ['model', t('mdl.skin.model')]], skin))}</div><div id="obTile"></div>`;
  if (kind === 'model') h += '<div id="obTile"></div>';
  if (probe.levels.length > 1 && !(kind === 'door')) h += lab(t('obj.level'), sel('obZ', probe.levels.map(l => [l, l]), z));
  if (kind === 'door') {
    h += `<div id="obDoors"></div>${skins}` + chk('obLocked', t('obj.locked'), f.locked) + chk('obOpen', t('obj.open'), f.open)
      + (others.length ? lab(t('obj.whichKey'), sel('obKey', [['', t('obj.ownKey')], ...others.map(q => [q.o.key, t('obj.keyAs', q.i + 1)])], others.some(q => q.o.key === f.key) ? f.key : '')) : '');
  }
  if (kind === 'key') h += lab(t('obj.keyFor'), sel('obKey', doorsOf(p).map(q => [q.o.key, t('obj.doorN', q.i + 1, `${q.o.x}, ${q.o.y}`)]), f.key)) + `<p class="muted">${esc(t(hasBox ? 'obj.keyBox' : 'obj.keyFloor'))}</p>`;
  if (kind === 'container') {
    h += (hasBox ? lab(t('obj.which'), sel('obMode', [['map', t('obj.mapBox', objTile('container', hasBox))], ['new', t('obj.newBox')]], mode)) : '') + skins
      + lab(t('obj.fill'), sel('obFill', [['kits', t('obj.fillKits')], ['loot', t('obj.fillLoot')], ['empty', t('obj.fillEmpty')]], f.fill))
      + `<div class="kits" id="obKits">${c.kits.map(k => `<label><input type="checkbox" value="${k.id}" ${(f.kits || []).includes(k.id) ? 'checked' : ''}><span>${esc(nm(k))}</span></label>`).join('')}</div>`
      + `<div id="obLoot"><input id="obLootName" list="obLootList" value="${esc(f.loot || '')}" placeholder="${esc(t('obj.lootHint', c.loot.length))}"><datalist id="obLootList">${c.loot.map(q => `<option value="${q.id}">${esc((q.uk ? nm(q) : '') + (q.mod ? ' [' + q.mod + ']' : ''))}</option>`).join('')}</datalist></div>`
      + lab(t('obj.capacity'), `<input type="number" id="obCap" min="${c.capacity[0]}" max="${c.capacity[1]}" value="${f.capacity || ''}" placeholder="${esc(t('obj.asGame'))}">`);
  }
  if (kind === 'light') h += lab(t('obj.color'), `<div class="row"><input type="color" id="obColor" value="${rgbHex(f.color)}">${LIGHTS.map(([v, n]) => `<button data-col="${v}" title="${esc(t(`obj.col.${n}`))}" style="background:${v};flex:none;width:28px;height:28px"></button>`).join('')}</div>`)
    + lab(t('obj.radius'), `<div class="row"><input type="range" id="obRadius" min="${c.radius[0]}" max="${c.radius[1]}" value="${f.radius}"><b id="obRadiusV">${f.radius}</b></div>`)
    + lab(t('obj.power'), sel('obPower', [['always', t('obj.powerAlways')], ['grid', t('obj.powerGrid')]], f.power)) + `<p>${esc(t('obj.lamp'))}</p>${skins}`;
  if (kind === 'obstacle') h += skins;
  if (kind === 'container' || kind === 'obstacle' || kind === 'door') h += lab(t('obj.hp'), `<input type="number" id="obHp" min="1" max="${c.hp_max}" value="${f.hp || ''}" placeholder="${esc(t(kind === 'door' ? 'obj.hpDoor' : 'obj.hpNone'))}">`);
  modal(t('obj.dlg', esc(t(`obj.kind.${kind}`)), h, t(old ? 'spawn.save' : 'spawn.add')));
  const fields = () => {
    const v = id => $(id) ? $(id).value : '', num = id => v(id) ? +v(id) : undefined, a = {};
    const tile = mode === 'new' && skin === 'tile' ? f.tile : undefined;
    if (skin === 'model' && (mode === 'new' || kind === 'light')) { a.look = f.look; if (kind === 'container' || kind === 'obstacle') a.cells = f.cells; }
    if (kind === 'model') a.use = use;
    if (kind === 'door') Object.assign(a, {dir: f.dir, tile, locked: $('#obLocked').checked, open: $('#obOpen').checked, key: v('#obKey') ? +v('#obKey') : old && !others.some(q => q.o.key === old.key) ? old.key : undefined});
    if (kind === 'key') a.key = +v('#obKey');
    if (kind === 'container') {
      Object.assign(a, {tile, fill: v('#obFill'), capacity: num('#obCap')});
      if (a.fill === 'kits') a.kits = [...document.querySelectorAll('#obKits input:checked')].map(i => i.value);
      if (a.fill === 'loot') a.loot = v('#obLootName').trim();
    }
    if (kind === 'light') Object.assign(a, {tile: skin === 'tile' ? f.tile : undefined, power: v('#obPower'), radius: +v('#obRadius'), color: [1, 3, 5].map(i => Math.round(parseInt(v('#obColor').slice(i, i + 2), 16) / 255 * 1000) / 1000)});
    if (kind === 'obstacle') a.tile = tile;
    if (mode === 'new' && num('#obHp')) a.hp = num('#obHp');
    return a;
  };
  const say = (cls, s) => { $('#obState').innerHTML = `<p class="msg ${cls}">${esc(s)}</p>`; };
  const check = () => { clearTimeout(timer); timer = setTimeout(async () => {
    if (!$('#obState')) return;
    if (skin === 'model' && !f.look && (mode === 'new' || kind === 'light')) { $('#obOk').disabled = true; return say('', t('mdl.pick')); }
    if (kind === 'door' && !f.dir || mode === 'new' && skin === 'tile' && !f.tile && kind !== 'light' && kind !== 'key') { $('#obOk').disabled = true; return say('', t(kind === 'door' && !f.dir ? 'obj.pickDoor' : 'obj.pickTile')); }
    try { r = await api('object_check', {kind, x: at[0], y: at[1], z, fields: fields(), mod_id: p.mod_id, index}); } catch (e) { r = {status: 'block', problems: [e.message], warnings: []}; }
    if (!$('#obState')) return;
    say(r.status === 'ok' ? 'ok' : r.status === 'warn' ? '' : 'bad', [`${at[0]}, ${at[1]}`, ...r.problems, ...r.warnings].join(' · ')); $('#obOk').disabled = r.status === 'block';
  }, 150); };
  const parts = () => {   // show only what the choices need
    if ($('#obKits')) { const m = $('#obFill').value; $('#obKits').classList.toggle('hidden', m !== 'kits'); $('#obLoot').classList.toggle('hidden', m !== 'loot'); }
    for (const k of ['#obTile', '#obSkins']) if ($(k)) $(k).classList.toggle('hidden', mode === 'map' && kind !== 'light');
    if ($('#obHp')) $('#obHp').closest('label').classList.toggle('hidden', mode === 'map');
  };
  const drawDoors = () => {
    const rows = doors.filter(d => d.what === 'door').map(d => ({...d, m: 'map'})).concat(doors.filter(d => d.what === 'frame').map(d => ({...d, m: 'new'})));
    for (const dir of ['N', 'W']) if (!doors.some(d => d.x === X && d.y === Y && d.dir === dir)) rows.push({x: X, y: Y, dir, m: 'new', what: 'open'});
    const mine = d => d.x === at[0] && d.y === at[1] && d.dir === f.dir;
    if (!f.dir && rows.length && rows[0].what !== 'open') { at = [rows[0].x, rows[0].y]; f.dir = rows[0].dir; mode = rows[0].m; }
    $('#obDoors').innerHTML = rows.map((d, i) => `<label class="chk"><input type="radio" name="obDoor" value="${i}" ${mine(d) ? 'checked' : ''}><span>${esc(t(`obj.edge.${d.what}`, `${d.x}, ${d.y}`, t(`obj.side${d.dir}`)))}</span></label>`).join('');
    $$('#obDoors input').forEach(e => e.onchange = () => { const d = rows[+e.value]; at = [d.x, d.y]; f.dir = d.dir; mode = d.m; parts(); check(); });
  };
  if (kind === 'door') drawDoors();
  const skinBox = () => skin === 'model' ? (models = modelPicker($('#obTile'), f.look, f.cells, kind === 'container' || kind === 'obstacle', (v, c) => { f.look = v || undefined; f.cells = c && c.length ? c : undefined; check(); })).item(use === 'item' && kind === 'model')
    : tileSource($('#obTile'), kind === 'light' ? 'lamp' : kind, f.tile, f.tile_mod, kind === 'light' ? t('obj.noLamp') : '', v => { f.tile = v || undefined; check(); });
  if ($('#obTile')) skinBox();
  if ($('#obSkin')) $('#obSkin').onchange = e => { skin = e.target.value; skinBox(); };
  if ($('#obUse')) $('#obUse').onchange = e => {
    const k = e.target.value;
    if (kind === 'model' && (k === 'scenery' || k === 'item')) { use = k; models.item(k === 'item'); return; }
    e.stopPropagation(); clearTimeout(timer);
    objectDialog(k === 'scenery' || k === 'item' ? 'model' : k, X, Y, index, keyNo, {look: f.look, cells: f.cells, use: k, tile: undefined});
  };
  if ($('#obMode')) $('#obMode').onchange = e => { mode = e.target.value; parts(); };
  if ($('#obZ')) $('#obZ').addEventListener('change', e => { z = +e.target.value; });
  if ($('#obRadius')) $('#obRadius').oninput = e => { $('#obRadiusV').textContent = e.target.value; };
  $$('#modal [data-col]').forEach(b => b.onclick = () => { $('#obColor').value = b.dataset.col; check(); });
  if ($('#obFill')) $('#obFill').addEventListener('change', parts);
  $('#obForm').addEventListener('change', check); if ($('#obLootName')) $('#obLootName').oninput = check;
  parts(); check();
  $('#obOk').onclick = async () => {
    const a = {mod_id: p.mod_id, x: at[0], y: at[1], z, fields: fields()};
    a.kind = kind; if (old) a.index = index;
    try {
      setProject(await api(old ? 'object_edit' : 'object_add', a)); closeModal(); tab('project');
      msg(esc(t(old ? 'obj.saved' : 'obj.added') + (kind === 'door' && !old && a.fields.locked ? ' ' + t('obj.needKey') : '')) + t(EMBEDDED ? 'extras.saveHintHost' : 'extras.saveHint'), 'ok');
    } catch (e) { say('bad', e.message); }
  };
}
function objLine(o) {
  const doors = doorsOf(S.project), s = [`${o.x}, ${o.y}${o.z ? t('extras.dotLevel', o.z) : ''}`];
  if (o.kind === 'door') s.push(t(o.locked ? 'obj.sLocked' : 'obj.sFree'), ...(o.open ? [t('obj.sOpen')] : []), t(o.tile || o.look ? 'obj.sNew' : 'obj.sMap'),
    ...(o.locked && !(S.project.objects || []).some(q => q.kind === 'key' && q.key === o.key) ? [t('obj.sNoKey')] : []));
  if (o.kind === 'key') { const n = doors.filter(q => q.o.key === o.key).map(q => q.i + 1); s.push(n.length ? t('obj.sFor', n.join(', ')) : t('obj.sForNone')); }
  if (o.look) s.push(lookName(o.look));
  if (o.kind === 'model') s.push(t(`mdl.s.${o.use}`)); else if (o.look && o.kind !== 'door') { /* named above */ }
  else if (o.tile && o.kind !== 'door') s.push(objTile(o.kind === 'light' ? 'lamp' : o.kind, o.tile)); else if (o.kind === 'container') s.push(t('obj.sMap'));
  if (o.kind === 'container') s.push(o.fill === 'loot' ? o.loot : o.fill === 'kits' ? o.kits.map(k => S.objectsCat ? nm(S.objectsCat.kits.find(q => q.id === k) || {uk: k}) : k).join(', ') : t('obj.fillEmpty'));
  if (o.kind === 'light') s.push(t('obj.sRadius', o.radius));
  if (o.hp) s.push(t('obj.sHp', o.hp));
  return s.join(' · ');
}
function lookName(q) {   // the name of a model; asked for once, until then its id
  const k = q.model + '|' + (q.mod || ''), all = S.lookNames || (S.lookNames = {});
  if (all[k] === undefined) { all[k] = null; api(modelUrl('model_info', q)).then(r => { all[k] = r; renderObjects(); }, () => {}); }
  return all[k] ? nm(all[k]) : q.model.split('.').pop().replace(/_/g, ' ');
}
function renderObjects() {
  const p = S.project, os = p.objects || [];
  $('#projObjects').innerHTML = t('obj.head', os.length, os.map((o, i) => t('obj.item', i, OBJ_COL[o.kind], i + 1, esc(t(`obj.kind.${o.kind}`)), esc(objLine(o)),
    o.kind === 'door' ? t('obj.keyBtn') : '')).join(''));
  $$('#projObjects [data-obj]').forEach(b => b.onclick = () => startObject(b.dataset.obj));
  $$('#projObjects .item').forEach(el => el.querySelectorAll('button').forEach(b => b.onclick = async () => {
    const i = +el.dataset.p, o = os[i];
    if (S.view === '3d') setView('terrain');
    if (b.dataset.act === 'go') goTo(o.x, o.y, Math.max(S.s, 4));
    if (b.dataset.act === 'edit') objectDialog(o.kind, o.x, o.y, i);
    if (b.dataset.act === 'move') { goTo(o.x, o.y, Math.max(S.s, 4)); startObject(o.kind, i); }
    if (b.dataset.act === 'key') { goTo(o.x, o.y, Math.max(S.s, 4)); await startObject('key'); S.objecting.key = o.key; }
    if (b.dataset.act === 'del') { stopPlacing(); takeOut('object_remove', {mod_id: p.mod_id, index: i}); }
  }));
  if (!S.objectsCat && os.length) objectsCat().then(renderObjects);
  const mod = (os.find(o => o.tile_mod && !(S.modTiles || {})[o.tile_mod]) || {}).tile_mod;
  if (mod && !(S.modMissing || (S.modMissing = {}))[mod]) modTiles(mod).then(renderObjects, () => { S.modMissing[mod] = true; });
}

// ------------------------------------------------------------------ own tiles
const TILE_KINDS = ['container', 'obstacle', 'lamp', 'door'];
function renderOwnTiles() {
  const o = S.project.own_tiles, things = o ? o.things : [];
  $('#projTiles').innerHTML = t('own.head', things.length, things.map((q, i) => `<div class="item tileitem" data-p="${i}"><img src="${spriteUrl(`${o.set}_${q.at}`)}&v=${q.files[0]}"><div><b>${esc(q.name)}</b><small>${esc(t(`own.kind.${q.kind}`))}${q.kind !== 'door' && q.files.length > 1 ? ' · ' + esc(t('own.turns', q.files.length)) : ''}</small>
    <div class="row"><button data-act="edit">${esc(t('own.edit'))}</button><button data-act="del">${esc(t('own.del'))}</button></div></div></div>`).join(''));
  $('#projTiles [data-new]').onclick = () => tileDialog();
  $$('#projTiles .item button').forEach(b => b.onclick = async () => {
    const i = +b.closest('.item').dataset.p;
    if (b.dataset.act === 'edit') return tileDialog(i);
    try { setProject(await api('own_tile_remove', {mod_id: S.project.mod_id, index: i})); gone(t('proj.takenOut')); } catch (e) { alert(e.message); }
  });
}
async function shrink(file) {   // a big photo is made smaller here; a small file goes as it is, so a ready frame stays exact
  const url = await new Promise((ok, no) => { const r = new FileReader(); r.onload = () => ok(r.result); r.onerror = no; r.readAsDataURL(file); });
  const im = new Image(); im.src = url;
  try { await im.decode(); } catch (e) { throw new Error(t('own.notPicture', file.name)); }
  if (im.width <= 512 && im.height <= 512 && url.length < 700000) return url;
  const k = Math.min(1, 480 / Math.max(im.width, im.height)), c = document.createElement('canvas');
  c.width = Math.max(1, Math.round(im.width * k)); c.height = Math.max(1, Math.round(im.height * k));
  c.getContext('2d').drawImage(im, 0, 0, c.width, c.height);
  return c.toDataURL('image/png');
}
async function tileDialog(index) {
  if (!(await ensureProject())) return;
  await objectsCat();
  const p = S.project, cat = await api('own_tiles?mod_id=' + encodeURIComponent(p.mod_id)), old = index === undefined ? null : p.own_tiles.things[index];
  let kind = old ? old.kind : 'container', copy = old ? old.copy : cat.default[kind], src = [], frames = [], timer = 0, run = 0;
  const oldPics = old ? old.files.map((f, i) => spriteUrl(`${p.own_tiles.set}_${old.at + i}`) + '&v=' + f) : [];
  const need = () => old ? old.files.length : kind === 'door' ? 4 : 0;
  modal(t('own.dlg', esc(t(old ? 'own.titleEdit' : 'own.title')), old ? '' : TILE_KINDS.map(k => `<option value="${k}">${esc(t(`own.kind.${k}`))}</option>`).join(''), old ? esc(old.name) : '', esc(t(old ? 'spawn.save' : 'own.add'))));
  if (old) $('#owKind').closest('label').classList.add('hidden');
  const say = (cls, s) => { $('#owState').innerHTML = s ? `<p class="msg ${cls}">${esc(s)}</p>` : ''; };
  const show = () => {
    const pics = frames.length ? frames : oldPics;
    $('#owPics').innerHTML = pics.map((u, i) => `<figure><img class="${frames.length ? 'frame' : ''}" src="${u}"><small>${esc(kind === 'door' ? t(`own.door${i}`) : pics.length > 1 ? t('own.turn', i + 1) : '')}</small></figure>`).join('');
    $('#owHint').textContent = old ? t('own.hintSame', need()) : t(kind === 'door' ? 'own.hintDoor' : 'own.hint');
    const wrong = src.length && need() && src.length !== need();
    if (wrong) say('bad', t('own.count', need(), src.length));
    $('#owOk').disabled = !!wrong || !old && !frames.length || !$('#owName').value.trim();
    $('#owFit').classList.toggle('hidden', !src.length);
  };
  const fit = () => { clearTimeout(timer); timer = setTimeout(async () => {
    const mine = ++run, out = [];
    try { for (const data of src) out.push((await api('own_tile_fit', {data, size: +$('#owSize').value, up: +$('#owUp').value})).frame); } catch (e) { if ($('#owState')) say('bad', e.message); return; }
    if (mine !== run || !$('#owState')) return;
    frames = out; say('', ''); show();
  }, 150); };
  const picker = () => tilePicker($('#owCopy'), S.objectsCat.tiles[kind], copy, '', v => { copy = v; });
  $('#owFiles').onchange = async e => {
    try { src = []; frames = []; for (const f of [...e.target.files].slice(0, cat.pictures_max)) src.push(await shrink(f)); fit(); } catch (x) { src = []; show(); say('bad', x.message); }
  };
  $('#owKind').onchange = e => { kind = e.target.value; copy = cat.default[kind]; picker(); show(); };
  $('#owSize').oninput = fit; $('#owUp').oninput = fit; $('#owName').oninput = show;
  picker(); show();
  $('#owOk').onclick = async () => {
    const a = {mod_id: p.mod_id, name: $('#owName').value, copy};
    if (frames.length) a.frames = frames;
    if (old) a.index = index; else a.kind = kind;
    try {
      setProject(await api(old ? 'own_tile_edit' : 'own_tile_add', a)); closeModal(); tab('project');
      msg(esc(t(old ? 'own.saved' : 'own.added')), 'ok');
    } catch (e) { say('bad', e.message); }
  };
}
function drawObjects() {
  if (!layerOn('objects')) return;
  (S.project.objects || []).forEach((o, i) => {
    const col = OBJ_COL[o.kind], r = Math.max(4, Math.min(9, S.s * 2)), k = S.s;
    const [x, y] = toScreen(o.x + 0.5, o.y + 0.5);
    ctx.lineWidth = 1.5; ctx.strokeStyle = '#000'; ctx.fillStyle = col; ctx.beginPath();
    if (o.kind === 'door') {   // a bar on the edge it stands on
      const [a, b] = toScreen(o.x, o.y), w = Math.max(3, k * 0.35), l = Math.max(10, k);
      if (o.dir === 'N') ctx.rect(a, b - w / 2, l, w); else ctx.rect(a - w / 2, b, w, l);
    } else if (o.kind === 'key') { ctx.moveTo(x, y - r); ctx.lineTo(x + r, y); ctx.lineTo(x, y + r); ctx.lineTo(x - r, y); ctx.closePath(); }
    else if (o.kind === 'light') {
      ctx.arc(x, y, o.radius * k, 0, 7); ctx.save(); ctx.globalAlpha = 0.13; ctx.fillStyle = rgbHex(o.color); ctx.fill(); ctx.restore();
      ctx.beginPath(); ctx.fillStyle = rgbHex(o.color); ctx.arc(x, y, r, 0, 7);
    } else {
      (o.cells || []).forEach(([a, b]) => { ctx.save(); ctx.globalAlpha = 0.35; ctx.fillRect(...toScreen(o.x + a, o.y + b), k, k); ctx.restore(); });
      if (o.kind === 'model') { ctx.moveTo(x, y - r); ctx.lineTo(x + r, y + r); ctx.lineTo(x - r, y + r); ctx.closePath(); } else ctx.rect(x - r, y - r, 2 * r, 2 * r);
    }
    ctx.fill(); ctx.stroke();
    if (k < 3) return;
    ctx.font = '600 11px Segoe UI'; ctx.lineWidth = 3; ctx.strokeText(String(i + 1), x + r + 2, y + 4); ctx.fillStyle = col; ctx.fillText(String(i + 1), x + r + 2, y + 4);
  });
}
// ------------------------------------------------------------------ the project looked over, and the way to a place
const DOC_COL = {ok: '#4cc38a', warn: '#ffcf5a', error: '#ff6b5e', part: '#ffcf5a', none: '#7d8698', info: '#8ab4ff'};
async function runDoctor() {
  const p = S.project; if (!p) return;
  modal(t('doc.wait'));
  let r; try { r = await api('doctor?mod_id=' + encodeURIComponent(p.mod_id)); } catch (e) { return modal(`<p class="msg bad">${esc(e.message)}</p>`); }
  const dot = c => `<i class="mark" role="img" title="${esc(t(`doc.mark.${c}`))}" aria-label="${esc(t(`doc.mark.${c}`))}" style="background:${DOC_COL[c]}">${{ok: '✓', warn: '!', error: '✕', part: '!', none: '–', info: 'i'}[c]}</i>`;
  const order = {error: 0, warn: 1, info: 2}, fs = r.findings.slice().sort((a, b) => order[a.level] - order[b.level]);
  modal(t('doc.dlg', t(`doc.st.${r.status}`), r.checks.map(c => `<div class="docrow">${dot(c.status)}<b>${esc(c.label)}</b> <span class="muted">${esc(c.text)}</span></div>`).join(''),
    fs.map((f, i) => `<div class="docrow">${dot(f.level)}<span>${esc(f.text)}</span>${f.x === undefined ? '' : `<button data-f="${i}">${esc(t('doc.go'))}</button>`}</div>`).join('')
    + (r.total > fs.length ? `<p class="muted">${esc(t('obj.more', r.total - fs.length))}</p>` : '')));
  $$('#modal [data-f]').forEach(b => b.onclick = () => { const f = fs[+b.dataset.f]; closeModal(); if (S.view === '3d') setView('terrain'); goTo(f.x, f.y, Math.max(S.s, 6)); });
}
async function showReach(X, Y, Z, out) {
  out.textContent = t('doc.walking'); out.className = 'way msg';
  try {
    const r = await api(`reach?x=${X}&y=${Y}&z=${Z}&mod_id=${S.project ? encodeURIComponent(S.project.mod_id) : ''}`);
    S.route = r.ok ? r.path : null; out.textContent = r.text; out.className = 'way msg ' + (r.ok ? 'ok' : 'bad'); redraw();
  } catch (e) { out.textContent = e.message; out.className = 'way msg bad'; }
}
function drawRoute() {
  if (!S.route) return;
  ctx.save(); ctx.lineWidth = 3; ctx.lineJoin = 'round';
  for (let i = 1; i < S.route.length; i++) {   // upstairs and downstairs parts are dashed
    const a = S.route[i - 1], b = S.route[i], [x, y] = toScreen(a[0] + .5, a[1] + .5), [u, v] = toScreen(b[0] + .5, b[1] + .5);
    ctx.setLineDash(b[2] ? [6, 5] : []); ctx.strokeStyle = '#2fe0d0'; ctx.beginPath(); ctx.moveTo(x, y); ctx.lineTo(u, v); ctx.stroke();
  }
  ctx.restore();
}
function setProject(p) {
  if (S.zoning && S.zoning.index !== undefined || S.spawning && S.spawning.index !== undefined || S.objecting && S.objecting.index !== undefined || S.lining && S.lining.index !== undefined) stopPlacing();   // the zone being changed may have another number now
  if ((p || {}).mod_id !== S.project.mod_id) { msg(S.testing ? t('test.going', esc(S.testing)) + testRow() : ''); testStops(); } else if ($('#projMsg [data-undo]')) msg('');
  lightStale(); S.project = p || EMPTY(); S.dens = {}; S.landImg = {}; refreshProject(); refreshHistory();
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
  const d = document.createElement('dialog'); d.id = 'ask'; d.innerHTML = t('proj.newForm'); document.body.append(d);
  const name = d.querySelector('[name=name]'), id = d.querySelector('[name=id]'), out = d.querySelector('.msg'); let own = false, ok = false;
  const fill = () => { if (!own) id.value = latin(name.value) || 'MyMod'; };
  name.oninput = fill; id.oninput = () => { own = true; }; fill();
  d.querySelector('[data-no]').onclick = () => d.close();
  d.querySelector('form').onsubmit = async e => {
    e.preventDefault(); const k = id.value.trim(), fresh = d.querySelector('[name=fresh]').checked;
    if (!/^[A-Za-z0-9_-]+$/.test(k)) { out.textContent = t('proj.newBad'); id.focus(); return; }
    try { setProject(await api('project_new', {mod_id: k, name: name.value.trim() || k})); await loadProjects(k); ok = true; d.close(); if (fresh) setTimeout(() => mapDialog().catch(er => alert(er.message))); }
    catch (er) { out.textContent = er.message; id.focus(); }
  };
  d.showModal(); name.select();
  await new Promise(r => { d.onclose = r; }); d.remove();
  return ok;
}
function latin(s) {   // a folder name out of a name in Ukrainian
  const m = {а: 'a', б: 'b', в: 'v', г: 'h', ґ: 'g', д: 'd', е: 'e', є: 'ie', ж: 'zh', з: 'z', и: 'y', і: 'i', ї: 'i', й: 'i', к: 'k', л: 'l', м: 'm', н: 'n', о: 'o', п: 'p', р: 'r', с: 's', т: 't', у: 'u', ф: 'f', х: 'kh', ц: 'ts', ч: 'ch', ш: 'sh', щ: 'shch', ю: 'iu', я: 'ia', ы: 'y', э: 'e', ё: 'io'};
  return s.split(/[^\p{L}\p{N}]+/u).map(w => { const v = [...w.toLowerCase()].map(c => m[c] ?? (/[a-z0-9]/.test(c) ? c : '')).join(''); return v.charAt(0).toUpperCase() + v.slice(1); }).join('').slice(0, 40);
}
async function addPlacement(name, x, y) {
  if (!S.project.mod_id && !(await newProject())) return;
  try { setProject(await api('project_add', {mod_id: S.project.mod_id, name, x, y})); tab('project'); }
  catch (e) { alert(e.message); }
}
async function refreshProject() {
  const p = S.project;
  renderLayers(); renderMap(); renderDistricts(); renderLand(); renderLines(); renderPlans();
  $('#projId').value = p.mod_id || ''; $('#projName').value = p.name || '';
  $('#projId').disabled = true;
  const moved = p.moved || [], gone = p.demolished || [], cut = p.cleared || [];
  const count = p.placements.length + moved.length + gone.length + cut.length
    + (p.stashes || []).length + (p.vehicles || []).length + (p.safe_zones || []).length + (p.spawn ? 1 : 0) + (p.game_zones || []).length + (p.decor || []).length + (p.ground ? 1 : 0) + (p.spawn_points || []).length + (p.objects || []).length;
  $('#projCount').textContent = count; $('#projCount').classList.toggle('hidden', !count);
  S.projChecks = p.placements.length && p.mod_id
    ? (await api('project_checks?mod_id=' + encodeURIComponent(p.mod_id)).catch(() => ({checks: []}))).checks : [];
  $('#projList').innerHTML = p.placements.map((q, i) => {
    const it = S.catalog.find(c => c.name === q.basement) || {title: q.basement};
    const c = S.projChecks[i] || {}, st = c.status || 'unk';
    const why = [...(c.problems || []), ...(c.warnings || [])].map(esc).join('<br>');
    return t('proj.placement', i, st, i + 1, esc(it.title), q.x, q.y, esc(q.basement), why ? `<div class="s">${why}</div>` : '');
  }).join('') || (moved.length || gone.length || cut.length || hasExtras(p) || (p.lines || []).length || (p.decor || []).length || p.ground || p.density || p.new_map || (p.room_names || []).length ? '' : t('proj.empty'));
  const single = moved.filter(m => !m.group).length;   // the houses of districts have a part of their own
  $('#projMoved').innerHTML = single ? t('proj.movedHead', single, moved.map((m, i) => m.group ? '' : t('proj.movedItem', i, MOVE_COL, i + 1, esc((S.types[m.type] || {}).label || m.type), m.floors, m.rooms, m.bbox[2], m.bbox[3], m.to[0], m.to[1], m.source ? (m.source.plan ? esc(m.source.name) : t('proj.fromMod', esc(m.source.mod))) : t('proj.takenFrom', m.src[0], m.src[1]))).join('')) : '';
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
    if (b.dataset.act === 'del') takeOut('project_remove', {mod_id: p.mod_id, index: i});
    if (b.dataset.act === 'furnish') furnishDialog(i);
    if (b.dataset.act === 'edit') editGameBuilding({basement: q.basement, x: q.x, y: q.y});
  }));
  renderExtras();
  renderZones(); renderDensity(); renderRooms();
  renderSpawns();
  renderObjects(); renderOwnTiles(); phLoad();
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
  api('job').then(q => { if (q.running && q.name !== 'preview') jobFollow(q); }).catch(() => {});   // a map still being made
  const q = S.project.placements[0]; if (go && q) goTo(q.x + 20, q.y, Math.max(S.s, 1.5));
}
$('#projSelect').onchange = e => { if (e.target.value) openProject(e.target.value, true); };
$('#projNew').onclick = newProject;
$('#projName').onchange = async e => {
  if (S.project.mod_id) setProject(await api('project_set', {mod_id: S.project.mod_id, name: e.target.value}));
};
function gone(text) { msg(text + t('proj.undoBtn'), 'ok'); $('#projMsg [data-undo]').onclick = () => undoRedo(false); }
async function takeOut(route, body) {   // removing from the project: always said, always one click to undo
  try { const r = await api(route, body); setProject(r.project || r); gone(t('proj.takenOut')); }
  catch (e) { msg(esc(e.message), 'bad'); }
}
// parts of the project tab fold; empty ones are folded until the person opens them
const folds = {};   // also works when the browser keeps nothing
const FEW = 8, longer = new Set();
function shortLists() {   // a long list shows its first rows; the rest come with one press and stay until another project is opened
  $$('#tab-project .tabbody > div[id]').forEach(part => part.querySelectorAll('.list').forEach(list => {
    const rows = [...list.children].filter(e => e.classList.contains('item')), old = list.querySelector(':scope > .morerows');
    if (rows.length <= FEW + 2) { if (old) old.remove(); return; }
    const all = longer.has(part.id) || !!S.find, text = all ? t('proj.fewer') : t('proj.more', rows.length - FEW);
    rows.forEach((e, i) => e.classList.toggle('beyond', !all && i >= FEW));
    if (S.find) { if (old) old.remove(); return; }
    if (old && old.textContent === text) return;
    if (old) old.remove();
    const b = document.createElement('button'); b.className = 'morerows'; b.textContent = text; b.setAttribute('aria-expanded', String(all));
    b.onclick = () => { if (all) longer.delete(part.id); else longer.add(part.id); shortLists(); part.querySelector('.morerows').focus(); };
    list.append(b);
  }));
}
function foldParts() {
  shortLists();
  let mine = {}; try { mine = JSON.parse(localStorage.getItem('pzwe_fold') || '{}'); } catch { /* no storage */ }
  Object.assign(mine, folds);
  $$('.tabbody h4').forEach(h => {
    const key = (h.firstChild ? h.firstChild.textContent : '').trim(), part = h.parentElement.id;
    const shut = !S.find && (mine[key] ?? (/\(0\)\s*$/.test(h.textContent) || part === 'projLayers'));
    h.setAttribute('aria-expanded', String(!shut)); h.tabIndex = 0; h.setAttribute('role', 'button');
    h.onclick = () => { folds[key] = !shut; try { localStorage.setItem('pzwe_fold', JSON.stringify({...mine, ...folds})); } catch { /* no storage */ } foldParts(); };
    for (let e = h.nextElementSibling; e && e.tagName !== 'H4'; e = e.nextElementSibling) e.classList.toggle('folded', shut);
  });
  navParts();
}
// the project by kinds of work, and a search through everything in it
const PARTS = {build: ['projList', 'projPlans', 'projMoved', 'projDist'], map: ['projMap', 'projLand', 'projLines', 'projLayers'],
  game: ['projExtras', 'projZones', 'projDensity', 'projRooms', 'projSpawns', 'projObjects'], more: ['projTiles', 'projPhotos']};
S.part = 'all'; S.find = ''; let partHad = {};
function navParts() {
  const rows = id => id === 'projLayers' ? [] : $$(`#${id} .item`), n = {all: 0};
  for (const [k, ids] of Object.entries(PARTS)) n.all += n[k] = ids.reduce((a, id) => a + rows(id).length, 0);
  // something new came into a part that is out of sight: show everything again
  if (partHad.mod === S.project.mod_id && S.part !== 'all' && Object.keys(PARTS).some(k => k !== S.part && n[k] > partHad[k])) S.part = 'all';
  partHad = {...n, mod: S.project.mod_id};
  const chips = ['all', ...Object.keys(PARTS)].map(k => `<button data-p="${k}" class="${S.part === k ? 'on' : ''}" aria-pressed="${S.part === k}">${t(`proj.part.${k}`)}${n[k] ? ` <small>${n[k]}</small>` : ''}</button>`).join('');
  if ($('#projParts').dataset.now !== chips) {
    const had = document.activeElement && document.activeElement.closest('#projParts button');
    $('#projParts').dataset.now = chips; $('#projParts').innerHTML = chips;
    $$('#projParts button').forEach(b => b.onclick = () => { S.part = b.dataset.p; foldParts(); $('.tabbody').scrollTop = 0; });
    if (had) $(`#projParts [data-p="${had.dataset.p}"]`).focus();
  }
  $('#projFind').classList.toggle('hidden', n.all <= FEW && !S.find);
  let found = 0;
  for (const [k, ids] of Object.entries(PARTS)) for (const id of ids) {
    let hits = 0;
    rows(id).forEach(e => { const ok = !S.find || [...e.querySelectorAll('.t,.s')].map(x => x.textContent).join(' ').toLowerCase().includes(S.find); e.classList.toggle('nomatch', !ok); hits += ok; });
    const off = (S.part !== 'all' && S.part !== k) || (!!S.find && !hits);
    $('#' + id).classList.toggle('offpart', off); if (!off) found += hits;
  }
  $('.tabbody').classList.toggle('finding', !!S.find);
  const said = S.find ? t('proj.found', found) : ''; if ($('#projFound').textContent !== said) $('#projFound').textContent = said;
}
$('#projFind').oninput = e => { S.find = e.target.value.trim().toLowerCase(); foldParts(); };
new MutationObserver(foldParts).observe($('.tabbody'), {childList: true, subtree: true});
function busyMod(on) { ['#projSave', '#projTest', '#projGame'].forEach(k => { $(k).disabled = on; }); }
function msg(t, cls) { const m = $('#projMsg'); m.className = 'msg ' + (cls || ''); m.innerHTML = t; }
$('#projSave').onclick = async () => {
  if (!S.project.mod_id) return msg(t('proj.needMod'), 'bad');
  msg(t('proj.building')); busyMod(true);
  try {
    const r = await api('build', {mod_id: S.project.mod_id});
    msg(t('proj.built', esc(r.mod), r.warnings.length ? '\n' + r.warnings.map(esc).join('\n') : ''), 'ok');
    loadProjects(S.project.mod_id);
  } catch (e) { msg(esc(e.message), 'bad'); } finally { busyMod(false); }
};
$('#projGame').onclick = async () => {
  if (!S.project.mod_id) return msg(t('proj.needMod'), 'bad');
  if (EMBEDDED) return sendToHost();
  msg(t('proj.installing')); busyMod(true);
  try {
    const r = await api('install_game', {mod_id: S.project.mod_id});
    msg(t('proj.installed', esc(r.name)) + r.steps.map(t => '• ' + esc(t)).join('\n'), 'ok');
    loadProjects(S.project.mod_id); worldsAfter(S.project.mod_id);
  } catch (e) { msg(esc(e.message), 'bad'); } finally { busyMod(false); }
};
$('#projDoctor').onclick = runDoctor;
// Worlds that already use the mod: do its changes just appear, must the places seen before be made again, or does it take a new world
const worldShut = q => q.why.some(w => w.id === 'alone' || w.id === 'other' || (w.id === 'town' && (!q.has || q.maps.length))) || (q.server && q.maps.length > 0);   // the button cannot help it
async function worldsAfter(id) {
  const all = (await api('worlds?every=1&mod_id=' + encodeURIComponent(id)).catch(() => ({worlds: []}))).worlds, others = all.filter(q => !q.has && !worldShut(q));
  if (others.length) {   // worlds of a single player where the mod is not on yet
    const b = document.createElement('button'); b.textContent = t('worlds.addto'); b.onclick = () => worldsShow(id, others, t('worlds.titleadd'));
    const d = document.createElement('div'); d.className = 'row'; d.append(b); $('#projMsg').append(d);
  }
  const mine = all.filter(q => q.has && q.level !== 'free');
  if (mine.length) worldsShow(id, mine, t('worlds.title'));
  copiesOffer();
}
function worldSays(q) {
  if (q.done) return esc(q.done);
  const only = q.why.length && q.why.every(w => w.id === 'zones') && !worldShut(q), out = [];
  if (!q.has) out.push(t('worlds.without'));
  else if (q.maps.length) out.push(q.server ? t('worlds.nomapserver', esc(q.maps.join(';'))) : t('worlds.nomap'));
  if (q.why.length) out.push(t(only ? 'worlds.part' : 'worlds.new') + ' ' + q.why.map(w => esc(w.text)).join(' '));
  if (q.visited || q.basements.added.length) out.push(t(q.has && !q.maps.length ? 'worlds.old' : 'worlds.seen', q.visited, q.basements.added.length));
  if (q.basements.refused.length) out.push(t('worlds.refused', q.basements.refused.length));
  return out.join(' ');
}
async function copiesOffer() {   // a way back, if there is anything to come back from
  const r = await api('world_copies').catch(() => ({copies: []}));
  if (!r.copies.length || $('#projMsg [data-copies]')) return;
  const b = document.createElement('button'), d = document.createElement('div'); b.dataset.copies = 1; b.textContent = t('copies.open'); b.onclick = copiesShow;
  d.className = 'row'; d.append(b); $('#projMsg').append(d);
}
const megs = n => n < 1e6 ? t('copies.small') : t('copies.mb', Math.round(n / 1e6).toLocaleString(LANG === 'en' ? 'en' : 'uk'));
async function copiesShow() {
  const d = document.createElement('dialog'); d.id = 'ask'; d.className = 'wide'; document.body.append(d);
  const show = async (say, cls) => {
    let r; try { r = await api('world_copies'); } catch (e) { r = {copies: [], bytes: 0, folder: ''}; say = e.message; cls = 'bad'; }
    d.innerHTML = `<h3>${t('copies.title')}</h3>` + (r.copies.length ? `<p class="note">${t('copies.where', megs(r.bytes), esc(r.folder))}</p>` : `<p>${t('copies.none')}</p>`) +
      r.copies.map((q, i) => `<div class="item"><div class="t">${esc(q.name)}</div><div class="note">${esc(q.mode)}, ${new Date(q.at * 1000).toLocaleString(LANG === 'en' ? 'en' : 'uk')}, ${megs(q.bytes)}</div>` +
        `<p>${t(q.whole ? 'copies.whole' : 'copies.part')} ${q.why ? t('copies.why.' + q.why) : ''}</p>${q.why ? '' : `<div class="row"><button data-back="${i}">${t('copies.back')}</button></div>`}</div>`).join('') +
      `<div class="msg ${cls || ''}" role="status">${say ? esc(say) : ''}</div><div class="row"><button data-close>${t('worlds.close')}</button></div>`;
    d.querySelector('[data-close]').onclick = () => d.close();
    d.querySelectorAll('[data-back]').forEach(b => { b.onclick = async () => { const q = r.copies[+b.dataset.back];
      if (!await sure(t(q.whole ? 'copies.askwhole' : 'copies.askpart', q.name), t('copies.back'))) return;
      d.querySelectorAll('button').forEach(x => { x.disabled = true; });
      d.querySelector('.msg').innerHTML = `<span class="spin"></span>${t('copies.working')}`;
      try { await api('world_restore', {mode: q.mode, name: q.name, copy: q.copy, sure: q.name}); show(t('copies.done', q.name), 'ok'); } catch (e) { show(e.message, 'bad'); }
    }; });
  };
  d.onclose = () => d.remove();
  await show(); d.showModal();
}
async function worldsShow(id, list, title) {
  const d = document.createElement('dialog'); d.id = 'ask'; d.className = 'wide'; document.body.append(d);
  const show = () => {
    d.innerHTML = `<h3>${title}</h3>` + list.map((q, i) => `<div class="item"><div class="t">${esc(q.name)}</div><div class="note">${esc(q.mode)}, ${new Date(q.played * 1000).toLocaleString(LANG === 'en' ? 'en' : 'uk')}</div>` +
      `<p>${worldSays(q)}</p>` +
      (q.done ? '' : `<div class="row">${!worldShut(q) && (!q.has || q.maps.length || q.visited || q.basements.added.length) ? `<button data-refresh="${i}">${t(!q.has || q.maps.length ? 'worlds.add' : 'worlds.refresh')}</button>` : ''}${q.has ? `<button class="danger" data-renew="${i}">${t('worlds.renew')}</button>` : ''}</div>`) + '</div>').join('') +
      `<div class="msg bad" role="alert"></div><div class="row">${list.some(q => q.done) ? `<button data-copies>${t('copies.open')}</button>` : ''}<button data-close>${t('worlds.close')}</button></div>`;
    d.querySelector('[data-close]').onclick = () => d.close();
    d.querySelectorAll('[data-copies]').forEach(b => { b.onclick = () => { d.close(); copiesShow(); }; });
    const run = async (q, path, body, say) => {
      d.querySelectorAll('button').forEach(b => { b.disabled = true; });
      const m = d.querySelector('.msg'); m.className = 'msg'; m.innerHTML = `<span class="spin"></span>${t('worlds.working')}`;
      try { const r = await api(path, {mod_id: id, mode: q.mode, name: q.name, ...body}); q.done = say(r); show(); }
      catch (e) { show(); d.querySelector('.msg').textContent = e.message; }
    };
    d.querySelectorAll('[data-refresh]').forEach(b => { b.onclick = async () => { const q = list[+b.dataset.refresh], add = !q.has || q.maps.length > 0;
      if (await sure(add ? t('worlds.askadd', q.name, q.visited) : t((S.project.new_map ? 'worlds.ask0all' : 'worlds.ask0'), q.name), t(add ? 'worlds.add' : 'worlds.refresh')))
        run(q, 'world_refresh', {add: !q.has}, r => t(add ? 'worlds.added' : 'worlds.refreshed', r.chunks, r.basements, r.backup)); }; });
    d.querySelectorAll('[data-renew]').forEach(b => { b.onclick = async () => { const q = list[+b.dataset.renew];
      if (await sure(t('worlds.ask1', q.name), t('worlds.yes')) && await sure(t('worlds.ask2', q.name), t('worlds.yes2'))) run(q, 'world_renew', {sure: q.name}, r => t(r.server ? 'worlds.renewedserver' : 'worlds.renewed', r.moved)); }; });
  };
  show(); d.showModal(); await new Promise(r => { d.onclose = r; }); d.remove();
}
function sure(text, yes) {   // one question; «no» is the ready answer
  const d = document.createElement('dialog'); d.className = 'sure'; d.innerHTML = `<p></p><div class="row"><button data-no autofocus>${t('worlds.no')}</button><button class="danger" data-yes></button></div>`;
  d.querySelector('p').textContent = text; d.querySelector('[data-yes]').textContent = yes; document.body.append(d);
  return new Promise(r => { let ok = false; d.querySelector('[data-no]').onclick = () => d.close(); d.querySelector('[data-yes]').onclick = () => { ok = true; d.close(); }; d.onclose = () => { d.remove(); r(ok); }; d.showModal(); });
}
function testClock(gone = 0) {   // how long the check in the game has been going
  const from = Date.now() - gone * 1000, tick = setInterval(() => {
    if (!S.testing) return clearInterval(tick);
    const s = Math.round((Date.now() - from) / 1000), box = $('#projMsg'); if (!box.querySelector('.spin')) return;
    if (!box.querySelector('.clk')) box.insertAdjacentHTML('beforeend', '<span class="clk" aria-hidden="true"></span>');
    box.querySelector('.clk').textContent = ` ${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
  }, 1000);
}
$('#projTest').onclick = async () => {
  const pp = S.project, mapEdits = (pp.cleared || []).length + (pp.demolished || []).length + (pp.moved || []).length + (pp.lines || []).length + (pp.decor || []).length + (pp.ground ? 1 : 0);
  if (!pp.mod_id || (!pp.placements.length && !mapEdits && !hasExtras(pp)))
    return msg(t('test.needContent'), 'bad');
  const mod = pp.mod_id;
  msg(t('test.starting')); busyMod(true); S.testing = mod;
  try { const job = await api('test', {mod_id: mod}); testFollow(job.id, mod); }
  catch (e) { S.testing = null; busyMod(false); msg(esc(e.message), 'bad'); }
};
// the window was loaded anew while the check goes on
async function testResume() {
  if (S.testing) return;
  const q = await api('test_now').catch(() => ({}));
  if (q.id) testFollow(q.id, q.mod_id, q.seconds, q.kind === 'tour');
}
const testRow = () => `<div class="row"><button id="testStop">${esc(t('test.stop'))}</button></div>`;
function testStops() {
  const b = $('#testStop'); if (!b) return;
  b.onclick = async () => { b.disabled = true; b.textContent = t('test.stopping'); try { await api('test_stop', {}); } catch (x) { b.disabled = false; b.textContent = t('test.stop'); } };
}
const tourName = k => t('tour.k_' + k);
function tourShow(s) {   // what the round of a town found, stop by stop
  const bad = s.stops.filter(q => q.problems.length), row = q => {
    const say = q.problems.map(c => t('tour.p_' + c, c === 'stairs' ? q.where.slice(0, 3).map(v => v.join(', ')).join('; ') : c === 'floor' ? q.no_floor : c === 'slow' ? q.fps : '')).join('; ');
    return `<li><b>${esc(tourName(q.kind))}</b> <span class="muted">${q.x}, ${q.y}</span> <span class="${say ? 'bad' : 'ok'}">${say ? esc(say) : t('tour.fine')}</span><br>`
      + `<span class="muted">${t('tour.facts', q.stairs - q.bad_stairs, q.stairs, q.containers - q.empty, q.containers, q.items, q.zombies, q.cars, q.fps)}</span>`
      + (q.shot ? `<img data-zoom loading="lazy" alt="" src="file?path=${encodeURIComponent(q.shot)}">` : '') + '</li>';
  };
  return `<b>${s.ok ? t('tour.good', s.stops.length) : t('tour.found', bad.length, s.stops.length, s.of)}</b>` + (s.ended !== 'done' ? '<br>' + t('tour.closed', esc(s.ended)) : '')
    + (s.stops.length && !s.zombies ? '<br>' + t('tour.nozombies') : '') + `<ul class="tour">${s.stops.map(row).join('')}</ul>`
    + (s.errors.length ? `<details><summary>${t('tour.errors', s.errors.length)}</summary><pre>${s.errors.map(esc).join('\n')}</pre></details>` : '');
}
function testFollow(id, mod, gone = 0, tour = false) {
  const say = (text, cls) => { S.testing = null; busyMod(false); msg((S.project.mod_id === mod ? '' : `<b>${esc(mod)}</b>: `) + text, cls); };
  const begin = text => { msg(text + testRow()); testStops(); };
  begin(t(tour ? 'tour.starting' : 'test.starting')); busyMod(true); S.testing = mod; let miss = 0, at = 0; testClock(gone);
    const poll = async () => {
      let s;
      try { s = await api('test?id=' + encodeURIComponent(id)); miss = 0; }
      catch (e) { if (++miss < 5) return setTimeout(poll, 3000); return say(esc(e.message), 'bad'); }
      if (s.state === 'running') {
        if (s.at && s.at !== at && S.project.mod_id === mod) { at = s.at; begin(t('tour.at', s.at, s.of, esc(tourName(s.stop)))); }
        return setTimeout(poll, 3000);
      }
      if (s.state === 'unknown') return say(t('test.lost'), 'bad');
      if (s.state === 'stopped') return say(esc(s.error), '');
      if (s.state === 'error') return say(esc(s.error), 'bad');
      if (s.kind === 'tour') return say(tourShow(s), s.ok ? 'ok' : 'bad');
      const v = s.result || {};
      if (s.kind) {
        const txt = {cleared: s.ok ? t('test.clearOk', 2 * s.radius + 1, 2 * s.radius + 1) : t('test.clearBad', s.trees),
          demolished: s.ok ? t('test.demOk') : t('test.demBad', esc(roomLevels(s))),
          moved: s.ok ? t('test.moveOk', esc(roomLevels(s))) : t('test.moveBad'),
          drawn: s.kind === 'drawn' ? [t(s.right >= .9 * s.squares && s.squares ? 'test.drawnOk' : 'test.drawnBad', s.right, s.squares), ...s.extras.lines.map(esc)].join('\n') : '',
          extras: s.extras ? (s.extras.lines || []).map(esc).join('\n') : ''}[s.kind];
        say(txt, s.ok ? 'ok' : 'bad');
        if (s.screenshot) $('#projMsg').insertAdjacentHTML('beforeend', `<img data-zoom style="width:100%;margin-top:8px" src="file?path=${encodeURIComponent(s.screenshot)}">`);
        return;
      }
      say((s.bunker_found ? t('test.ok', esc(roomLevels(s))) : t('test.bad') + t('test.floors', esc(v.floor_squares_by_level || '?'))) +
        (s.extras && s.extras.lines.length ? '\n' + s.extras.lines.map(esc).join('\n') : ''),
        s.bunker_found && (!s.extras || s.extras.ok) ? 'ok' : 'bad');
      if (s.screenshot) $('#projMsg').insertAdjacentHTML('beforeend', `<img data-zoom style="width:100%;margin-top:8px" src="file?path=${encodeURIComponent(s.screenshot)}">`);
    };
    poll();
}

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
    if (S.project.mod_id && !writing) {
      const n = wrote, r = await api('project_mtime?mod_id=' + encodeURIComponent(S.project.mod_id));
      if (!writing && n === wrote && r.mtime && r.mtime !== S.project.mtime) {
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
  st = await api('setup');
  if (st.ready) return;
  const box = $('#setup'); box.classList.remove('hidden');
  const draw = st => {
    $('#setupWork').textContent = st.work;
    $('#setupList').innerHTML = Object.entries(st.checks).map(([k, c]) =>
      `<li class="${c.ok ? 'ok' : 'no'}"><b>${c.ok ? '✓' : '…'}</b>${esc(SETUP_NAMES[k] || k)}<small>${esc(c.path)}</small></li>`).join('');
    if (!$('#gameDir')) $('#setupStep').innerHTML = st.error ? `<span style="color:var(--bad)">${esc(st.error)}</span>` :
      st.running ? `${esc(st.step)} ${esc(st.progress)}` : '';
    $('#setupLog').textContent = (st.log || []).join('\n');
    $('#setupGo').disabled = !!st.running || !st.checks.game.ok;
    if (st.checks.game.ok || $('#gameDir')) return;
    $('#setupStep').innerHTML = t(EMBEDDED ? 'setup.noGameHost' : 'setup.noGame'); if (EMBEDDED) return;
    $('#gameForm').onsubmit = async e => {
      e.preventDefault(); const say = $('#gameSay'); say.className = 'msg';
      try { const q = await api('game_folder', {path: $('#gameDir').value}); say.className = 'msg ok'; say.textContent = t('setup.gameSaved', q.game); }
      catch (x) { say.className = 'msg bad'; say.textContent = x.message; }
    };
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
$('#helpBtn').onclick = () => guide();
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
    const r = await api('build', {mod_id: S.project.mod_id, host: true});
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
async function init() {
  translatePage(); langButton();
  if (EMBEDDED) {
    $('#projGame').textContent = t('host.projGame'); $('#projGame').title = t('host.projGameTitle');
  }
  addEventListener('resize', resize); resize();
  await ensureSetup();
  const slow = setTimeout(() => { $('#mapWait').innerHTML = t('map.firstTime'); $('#mapWait').classList.remove('hidden'); }, 1200);   // the first start reads the whole map of the game
  S.info = await api('info'); S.types = S.info.types;
  $('#legend').innerHTML = Object.entries(S.types).map(([k, t]) => `<div><i style="background:${t.color}"></i>${esc(t.label)}</div>`).join('');
  const tw = await api('towns');
  $('#towns').innerHTML += tw.towns.map(x => `<option data-x="${x.x}" data-y="${x.y}">${esc(x.name)}</option>`).join('');
  const b = await api('buildings'); S.buildings = b.buildings; buildBuckets(); clearTimeout(slow); $('#mapWait').classList.add('hidden');
  S.whole = true; wholeMap();
  loop();
  await loadCatalog(); await loadProjects();
  checkWorkshopUpdates();
  if (!EMBEDDED) checkUpdate();  // the host program checks for updates itself
  const u = new URLSearchParams(location.search);
  if (u.get('mod')) { await openProject(u.get('mod'), !u.get('x')); tab('project'); }
  if (u.get('x')) goTo(+u.get('x'), +u.get('y'), 2);
  let known = true; try { known = localStorage.getItem('pzwe_guide') || localStorage.getItem('pzwe_tour'); } catch { /* no storage */ }
  if (!known && !u.get('mod')) guide();
  HOST.send('ready', {version: S.info.version, lang: LANG, project: S.project.mod_id || null});
  syncLoop(); testResume();
}
init().catch(e => { // say it instead of an empty window
  console.error(e);
  const w = $('#mapWait'); w.classList.remove('hidden');
  w.innerHTML = t('init.failed', esc(e.message)); w.querySelector('button').onclick = () => location.reload();
});
