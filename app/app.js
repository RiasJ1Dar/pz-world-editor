'use strict';
// Редактор світу: карта (місцевість / типи будівель / 3D), об'єкт під кліком, каталог, розміщення, проєкт.
// Усі виклики — ті самі функції, що й MCP-інструменти editor_* (pzwe/editor_api.py).

const $ = s => document.querySelector(s);
const $$ = s => Array.from(document.querySelectorAll(s));
const api = async (path, body) => {
  const r = await fetch('/api/' + path, body === undefined ? {} :
    {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
  const text = await r.text();
  let j;
  try { j = JSON.parse(text); }
  catch (e) { throw new Error(`Програма не знає виклику «${path.split('?')[0]}» (${r.status}). Перезапустіть вікно.`); }
  if (!r.ok || j.error) throw new Error(j.error || r.statusText);
  return j;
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
  catalog: [], catGroup: 'Усі', catSel: null,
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
    t.src = `/tile/${level}/${x}/${y}.png`;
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
  $('#status').innerHTML = n ? `<span class="spin"></span>Читаю клітинки гри: ${n}` : '';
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
    const t = `Будинок ${i + 1} (перенесено)`;
    ctx.strokeText(t, lx + 6, ly + 4); ctx.fillStyle = MOVE_COL; ctx.fillText(t, lx + 6, ly + 4);
  });
  (S.project.demolished || []).forEach((d, i) => {
    const [x, y, w, h] = d.bbox;
    rectPath(x, y, w, h); ctx.fillStyle = 'rgba(232,83,74,.22)'; ctx.fill();
    ctx.lineWidth = 2; ctx.strokeStyle = GONE_COL; ctx.setLineDash([6, 4]); ctx.stroke(); ctx.setLineDash([]);
    const [lx, ly] = toScreen(x + w, y);
    ctx.font = '600 13px Segoe UI'; ctx.lineWidth = 3; ctx.strokeStyle = '#000';
    const t = `Знесено ${i + 1}`;
    ctx.strokeText(t, lx + 6, ly + 4); ctx.fillStyle = GONE_COL; ctx.fillText(t, lx + 6, ly + 4);
  });
  (S.project.cleared || []).forEach((a, i) => {
    const [x, y, w, h] = a.rect;
    rectPath(x, y, w, h); ctx.fillStyle = 'rgba(63,191,106,.18)'; ctx.fill();
    ctx.lineWidth = 2; ctx.strokeStyle = CLEAR_COL; ctx.setLineDash([2, 3]); ctx.stroke(); ctx.setLineDash([]);
    const [lx, ly] = toScreen(x + w, y);
    ctx.font = '600 13px Segoe UI'; ctx.lineWidth = 3; ctx.strokeStyle = '#000';
    const t = `Вирубано ${i + 1}`;
    ctx.strokeText(t, lx + 6, ly + 4); ctx.fillStyle = CLEAR_COL; ctx.fillText(t, lx + 6, ly + 4);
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
cv.addEventListener('mousedown', e => { drag = [e.clientX, e.clientY, S.cX, S.cY]; moved = false; cv.classList.add('drag'); });
addEventListener('mouseup', e => {
  cv.classList.remove('drag');
  if (drag && !moved && e.target === cv) click(e);
  drag = null;
});
cv.addEventListener('mousemove', e => {
  const r = cv.getBoundingClientRect(), mx = e.clientX - r.left, my = e.clientY - r.top;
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
  $('#coords').textContent = `x ${X}, y ${Y} · клітинка ${X >> 8},${Y >> 8}`;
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
  const v = {'1': 'terrain', '2': 'types', '3': '3d'}[e.key];
  if (v) setView(v);
  if (e.key === 'Escape') stopPlacing();
});
async function click(e) {
  const r = cv.getBoundingClientRect();
  const [X, Y] = toWorld(e.clientX - r.left, e.clientY - r.top).map(Math.floor);
  if (S.placing && S.houseSpots && S.houseSpots.name === S.placing.name) {
    const near = S.houseSpots.spots.reduce((best, p) => {
      const d = Math.hypot(p.x - X, p.y - Y); return d < best.d ? {p, d} : best;
    }, {p: null, d: 1.6});
    if (!near.p) { $('#status').textContent = 'Тут вхід зробити не можна — виберіть зелену точку'; return; }
    return checkAt(near.p.x, near.p.y);
  }
  if (S.clearing) {
    if (!S.clearing.a || S.clearing.b) { S.clearing = {a: [X, Y], b: null}; $('#check').classList.add('hidden');
      $('#placingHint').textContent = '— клікніть протилежний кут · Esc — скасувати'; redraw(); return; }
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
  $('#objectInfo').innerHTML = '<span class="spin"></span>Читаю…';
  try {
    const r = await api(`at?x=${X}&y=${Y}` + modQ());
    S.selected = r; redraw();
    const b = r.lot, v = r.vector;
    if (!b && r.demolished !== null && r.demolished !== undefined) {
      const d = S.project.demolished[r.demolished];
      $('#objectInfo').innerHTML = `<div class="kv"><b>Місце</b><span>${X}, ${Y} (клітинка ${r.cell})</span></div>
        <p class="note">Тут був будинок (${esc((S.types[d.type] || {}).label || d.type)}, ${d.rooms} кімнат): його знесено модом
        «${esc(S.project.mod_id)}» (знесено ${r.demolished + 1}). На карті місцевості він ще видний, бо вона малюється з файлів гри.</p>
        <button id="undemolish">Повернути будинок</button>`;
      $('#undemolish').onclick = () => restoreDemolished(r.demolished);
      return;
    }
    if (!b && !v && r.cleared !== null && r.cleared !== undefined) {
      const a = S.project.cleared[r.cleared];
      $('#objectInfo').innerHTML = `<div class="kv"><b>Місце</b><span>${X}, ${Y} (клітинка ${r.cell})</span></div>
        <p class="note">Ділянку ${a.rect[2]}×${a.rect[3]} вирубано модом «${esc(S.project.mod_id)}» (вирубано ${r.cleared + 1}:
        ${a.what === 'trees' ? 'лише дерева' : 'дерева, кущі й підлісок'}). На карті місцевості дерев не видно й так.</p>
        <button id="unclear">Повернути рослини</button>`;
      $('#unclear').onclick = () => unclearArea(r.cleared);
      return;
    }
    if (!b && !v) {
      $('#objectInfo').innerHTML = `<div class="kv"><b>Місце</b><span>${X}, ${Y} (клітинка ${r.cell})</span></div>
        <p class="muted">Тут немає будівлі.</p>
        <button id="closeup">Показати це місце зблизька</button>
        <button id="clearArea">Вирубати ділянку (дерева, кущі)</button>`;
      $('#closeup').onclick = () => closeup(X - 30, Y - 30, 60, 60);
      $('#clearArea').onclick = () => startClearing(X, Y);
      extrasHere(X, Y);
      return;
    }
    const t = b ? b.type : v.t;
    const rooms = b ? Object.entries(b.rooms).filter(([n]) => n !== 'emptyoutside')
      .map(([n, c]) => `<div>${esc(n)}${c > 1 ? ' ×' + c : ''}</div>`).join('') : '';
    $('#objectInfo').innerHTML = `
      <div class="kv">
        <b>Тип</b><span><i class="chip" style="background:${typeColor(t)}"></i>${esc(S.types[t].label)}</span>
        ${v && v.tone ? `<b>Вид</b><span>${esc(v.tone)}</span>` : ''}
        ${b ? `<b>Поверхів</b><span>${b.floors}${b.basement ? ' + підвал' : ''}</span>
        <b>Кімната тут</b><span>${esc(b.room)} (рівень ${b.level})</span>
        <b>Розмір</b><span>${b.bbox[2]} × ${b.bbox[3]}</span>` : ''}
        <b>Місце</b><span>${X}, ${Y} · клітинка ${r.cell}</span>
      </div>
      ${rooms ? `<div><b class="muted">Кімнати</b><div class="rooms">${rooms}</div></div>` : ''}
      ${r.moved !== null && r.moved !== undefined ? `<p class="note">Цей будинок перенесено сюди модом «${esc(S.project.mod_id)}» (будинок ${r.moved + 1}).
        На карті місцевості його не видно, бо вона малюється з файлів гри: його обведено блакитним.</p>` : ''}
      ${b && b.ground && b.ground.length ? '<button id="addBasement" class="primary">Додати підвал чи бункер</button>' : ''}
      ${r.moved !== null && r.moved !== undefined ? '<button id="unmove">Прибрати перенесений будинок</button>'
        : b && b.ground && b.ground.length ? '<button id="moveHouse">Перенести будинок в інше місце</button><button id="demolish">Знести будинок</button>' : ''}
      ${r.moved !== null && r.moved !== undefined ? '' : '<button id="closeup">Показати зблизька, як у грі</button>'}
      <div id="houseBasements"></div>`;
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
  box.innerHTML = '<span class="spin"></span>Підбираю підвали…';
  const r = await api(`house_basements?x=${X}&y=${Y}` + modQ());
  const sec = (title, note, list) => list.length ? `<h4>${title} <span class="muted">(${list.length})</span></h4>
    <p class="note">${note}</p><div class="list hb">${list.map(i => `
      <div class="item" data-name="${esc(i.name)}"><div class="t"><span>${esc(i.title)}</span>${(i.info || []).length ? '<button class="info">i</button>' : ''}</div>
      <div class="s">${i.width}×${i.height} · ${i.levels} рівн. вглиб</div>
      <ul class="infolist hidden">${(i.info || []).map(l => `<li>${esc(l)}</li>`).join('')}</ul></div>`).join('')}</div>` : '';
  box.innerHTML = `<p class="note">Будинок займає ${r.house_area} клітинок. Виберіть, що буде під ним, і програма покаже, де можна зробити вхід.</p>` +
    sec('Пасують під будинок', 'Розміром не більші за сам будинок.', r.fits) +
    sec('Бункери й спецоб\'єкти', 'Під землею можуть виходити за межі будинку, вхід усе одно в будинку.', r.bunkers) +
    sec('Більші підвали', 'Ширші за будинок: під землею підуть під подвір\'я чи сусідів.', r.bigger);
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
  $('#status').innerHTML = '<span class="spin"></span>Шукаю, де в будинку можна зробити вхід…';
  try {
    const r = await api(`house_spots?x=${X}&y=${Y}&name=${encodeURIComponent(name)}` + (S.project.mod_id ? `&mod_id=${encodeURIComponent(S.project.mod_id)}` : ''));
    S.houseSpots = {name, spots: r.spots, ground: r.building.ground, rejected: r.rejected, r, X, Y};
    const [bx, by, bw, bh] = r.building.bbox;
    if (S.view === '3d') setView('terrain');
    goTo(bx + bw / 2, by + bh / 2, Math.min(14, Math.max(4, Math.min((W - 80) / bw, (H - 80) / bh) * 0.6)));
    startPlacing(it);
    const why = Object.entries(r.rejected).map(([k, v]) => `${k}: ${v}`).join(', ');
    $('#placingName').textContent = `${it.title} — ${r.spots.length ? 'клікніть зелену точку, де буде вхід' : 'у цьому будинку місця для входу немає'}`;
    $('#status').innerHTML = r.spots.length ? `Можливих точок входу: ${r.spots.length}` + (why ? ` · відкинуто: ${esc(why)}` : '')
      + ' <button id="planAgain">Схема будинку</button>' : `Немає місця: ${esc(why)}`;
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
    modal('<span class="spin"></span>Малюю будинок, як у грі (зверху й ізометрію)…');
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
  const roomName = n => (r.rooms_uk || {})[n] || n || '—';
  let proj, rad;
  if (v.kind === 'top') { proj = (X, Y) => [(X - v.x0) * v.P, (Y - v.y0) * v.P]; rad = v.P * 0.32; }
  else {
    proj = (X, Y) => { const rx = X - v.x0, ry = Y - v.y0;
      return [((rx - ry) * v.DW / 2 + v.h * v.DW / 2) * v.s - v.ox, ((rx + ry) * v.DH / 2 + v.top) * v.s - v.oy]; };
    rad = v.DH * v.s * 0.3;
  }
  const poly = (x, y, w, h) => [proj(x, y), proj(x + w, y), proj(x + w, y + h), proj(x, y + h)].map(p => p.map(n => n.toFixed(1)).join(',')).join(' ');
  const [W, H] = v.size;
  modal(`<div id="hplan"><h3>Де буде вхід у «${esc(it.title)}»</h3>
    <div class="tabs2"><button data-hv="top" class="${S.hvTab === 'top' ? 'primary' : ''}">Зверху</button>
      <button data-hv="iso" class="${S.hvTab === 'iso' ? 'primary' : ''}">Ізометрія</button>
      <button data-hv="plan">Схема кімнат</button>
      <span class="muted" style="align-self:center">Перший поверх, як у грі. Точки — де можна поставити сходи вниз; жовта — найкраща.</span></div>
    <div class="stage"><img src="/file?path=${encodeURIComponent(v.file)}">
      <svg class="ov" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">
        <g id="hpFoot"></g><g id="hpStairs"></g>
        ${r.spots.map((s, i) => { const [cx, cy] = proj(s.x + .5, s.y + .5);
          return `<g class="spot" data-i="${i}"><circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="${(s.best ? rad * 1.4 : rad).toFixed(1)}"
          fill="${s.best ? '#ffd23f' : s.status === 'ok' ? '#3fbf6a' : '#8fd16a'}" stroke="#0b2b14" stroke-width="${(rad / 4).toFixed(1)}"/></g>`; }).join('')}
      </svg></div>
    <div class="legend muted" style="margin:6px 0"><span><i class="dot" style="background:#ffd23f"></i>найкраща</span>
      <span><i class="dot" style="background:#3fbf6a"></i>можна</span><span><i class="dot" style="background:#8fd16a"></i>можна, є зауваження</span>
      <span><i class="dot" style="background:#e0a030;border-radius:0"></i>сходи</span><span>червоний пунктир — підвал під землею</span></div>
    <div id="hpInfo"></div>
    <div class="row"><button id="hpPut" class="primary">Поставити вхід тут</button><button id="hpBest">Найкраща точка</button>
      <button id="hpMap">Вибрати на карті</button></div></div>`);
  let sel = S.hvSel && r.spots.includes(S.hvSel) ? S.hvSel : best;
  const sw = (rad / 3).toFixed(1);
  const show = (s, pick) => {
    if (!s) return;
    $('#hpFoot').innerHTML = `<polygon points="${poly(s.x - it.stairx, s.y - it.stairy, it.width, it.height)}" fill="rgba(255,80,80,.08)"
      stroke="#ff5050" stroke-width="${sw}" stroke-dasharray="${rad} ${rad / 2}"/>`;
    $('#hpStairs').innerHTML = s.stairs.map(q => `<polygon points="${poly(q[0], q[1], 1, 1)}" fill="#e0a030" opacity=".8"/>`).join('')
      + `<polygon points="${poly(s.entry[0], s.entry[1], 1, 1)}" fill="none" stroke="#e0a030" stroke-width="${sw}"/>`;
    if (pick) { sel = s; S.hvSel = s; }
    const ws = s.warnings.filter(w => !w.startsWith('Вхід усередині будинку') && !w.startsWith('Над підземною'));
    $('#hpInfo').innerHTML = `<b>${s === sel ? 'Вибрано' : 'Точка'}: ${s.x}, ${s.y}</b> · кімната: ${esc(roomName(s.room))}
      ${s.rooms.length > 1 ? ` <span class="warn">(сходи зачіпають кілька кімнат: ${s.rooms.map(roomName).map(esc).join(', ')})</span>` : ''}
      ${s.best ? ' · <b>найкраща</b>' : ''}${ws.length ? `<ul>${ws.map(w => `<li class="warn">${esc(w)}</li>`).join('')}</ul>` : ''}`;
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
  const roomName = n => (r.rooms_uk || {})[n] || n || '—';
  // one label per room, on its biggest rectangle
  const big = {};
  r.building.ground.forEach(g => { if (!big[g[4]] || g[2] * g[3] > big[g[4]][2] * big[g[4]][3]) big[g[4]] = g; });
  const vb = `${bx - pad} ${by - pad} ${bw + 2 * pad} ${bh + 2 * pad}`;
  const scale = Math.min(620 / (bw + 2 * pad), 460 / (bh + 2 * pad));
  modal(`<div id="hplan"><h3>Де буде вхід у «${esc(it.title)}»</h3>
    <div class="tabs2"><button data-hv="top">Зверху</button><button data-hv="iso">Ізометрія</button>
      <button data-hv="plan" class="primary">Схема кімнат</button></div>
    <p class="note">Перший поверх будинку згори (як на карті). Точки — де можна поставити сходи вниз; жовта — найкраща
      (за кімнатою: гараж, хол, комора…). Наведіть на точку, щоб побачити сходи, клікніть — щоб вибрати.</p>
    <svg viewBox="${vb}" width="${Math.round((bw + 2 * pad) * scale)}" height="${Math.round((bh + 2 * pad) * scale)}">
      ${r.building.ground.map(g => `<rect class="room ${esc(g[4])}" x="${g[0]}" y="${g[1]}" width="${g[2]}" height="${g[3]}"/>`).join('')}
      ${Object.values(big).map(g => { const t = roomName(g[4]), fs = Math.max(.35, Math.min(.9, (g[2] - .2) / (t.length * .56), g[3] * .6));
        return `<text class="lbl" style="font-size:${fs.toFixed(2)}px" x="${g[0] + g[2] / 2}" y="${g[1] + g[3] / 2 + fs * .35}">${esc(t)}</text>`; }).join('')}
      <g id="hpFoot"></g><g id="hpStairs"></g>
      ${r.spots.map((s, i) => `<g class="spot" data-i="${i}"><circle cx="${s.x + .5}" cy="${s.y + .5}" r="${s.best ? .45 : .3}"
        fill="${s.best ? '#ffd23f' : s.status === 'ok' ? '#3fbf6a' : '#8fd16a'}" stroke="#0b2b14" stroke-width=".08"/></g>`).join('')}
    </svg>
    <div class="legend muted" style="margin:6px 0"><span><i class="dot" style="background:#ffd23f"></i>найкраща</span>
      <span><i class="dot" style="background:#3fbf6a"></i>можна</span><span><i class="dot" style="background:#8fd16a"></i>можна, є зауваження</span>
      <span><i class="dot" style="background:#e0a030;border-radius:0"></i>сходи</span><span>пунктир — підвал під землею</span></div>
    <div id="hpInfo"></div>
    <div class="row"><button id="hpPut" class="primary">Поставити вхід тут</button><button id="hpBest">Найкраща точка</button>
      <button id="hpMap">Вибрати на карті</button></div></div>`);
  let sel = best;
  const show = (s, pick) => {
    if (!s) return;
    const fx = s.x - it.stairx, fy = s.y - it.stairy;
    $('#hpFoot').innerHTML = `<rect x="${fx}" y="${fy}" width="${it.width}" height="${it.height}" fill="none" stroke="#ff6060"
      stroke-width=".12" stroke-dasharray=".5 .3"/>`;
    $('#hpStairs').innerHTML = s.stairs.map(q => `<rect x="${q[0]}" y="${q[1]}" width="1" height="1" fill="#e0a030" opacity=".85"/>`).join('')
      + `<rect x="${s.entry[0]}" y="${s.entry[1]}" width="1" height="1" fill="none" stroke="#e0a030" stroke-width=".12"/>`;
    if (pick) sel = s;
    const ws = s.warnings.filter(w => !w.startsWith('Вхід усередині будинку') && !w.startsWith('Над підземною'));
    $('#hpInfo').innerHTML = `<b>${s === sel ? 'Вибрано' : 'Точка'}: ${s.x}, ${s.y}</b> · кімната: ${esc(roomName(s.room))}
      ${s.rooms.length > 1 ? ` <span class="warn">(сходи зачіпають кілька кімнат: ${s.rooms.map(roomName).map(esc).join(', ')})</span>` : ''}
      ${s.best ? ' · <b>найкраща</b>' : ''}${ws.length ? `<ul>${ws.map(w => `<li class="warn">${esc(w)}</li>`).join('')}</ul>` : ''}`;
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
  modal('<span class="spin"></span>Малюю, як у грі (кілька секунд)…');
  try {
    const r = await api('closeup', {x, y, w: Math.min(140, w), h: Math.min(140, h), marks: marks || []});
    modal(`<img src="/file?path=${encodeURIComponent(r.file)}&t=${Date.now()}">`);
  } catch (e) { modal(`<p class="msg bad">${esc(e.message)}</p>`); }
}

// ------------------------------------------------------------------ catalog
S.catKind = 'basements'; S.catGroup = 'Усі'; S.catSize = 0; S.houses = null;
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
    $('#catList').innerHTML = '<div class="empty"><span class="spin"></span>Читаю будинки карти…</div>';
    const c = await api('houses?limit=5000');
    S.houses = c.items.map(i => ({...i, name: i.id, width: i.w, height: i.h}));
  }
}
async function loadKits() {
  if (!S.kits[S.kitBunker]) {
    $('#catList').innerHTML = '<div class="empty"><span class="spin"></span>Шукаю відокремлені будинки під цей бункер (перший раз — до хвилини)…</div>';
    const r = await api(`kits?basement=${encodeURIComponent(S.kitBunker)}&limit=200`);
    S.kits[S.kitBunker] = r.items.map(k => ({...k, name: `${k.x},${k.y}`, title: k.kit_title, group: '', width: k.w, height: k.h, area: k.w * k.h}));
  }
}
const kitBunkers = () => (S.catalog || []).filter(c => c.group === "Бункери й спецоб'єкти" && c.levels > 1);
const SIZE_SETS = {
  kits: [['Усі', 0, 1e9]],
  basements: [['Усі розміри', 0, 1e9], ['Малі (до 150)', 0, 150], ['Середні (150–600)', 150, 600], ['Великі (понад 600)', 600, 1e9]],
  houses: [['Усі розміри', 0, 1e9], ['Малі (до 120)', 0, 120], ['Середні (120–250)', 120, 250], ['Великі (понад 250)', 250, 1e9]],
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
    $('#catSearch').placeholder = 'Пошук: місто, гараж, 3 спальні…';
    return;
  }
  const groups = ['Усі', ...new Set(curItems().map(i => i.group))];
  if (!groups.includes(S.catGroup)) S.catGroup = 'Усі';
  $('#catGroups').innerHTML = groups.map(g => `<button class="${g === S.catGroup ? 'on' : ''}">${esc(g)}</button>`).join('');
  $$('#catGroups button').forEach(b => b.onclick = () => { S.catGroup = b.textContent; loadCatalogList(); $$('#catGroups button').forEach(x => x.classList.toggle('on', x === b)); });
  const sizes = SIZE_SETS[S.catKind];
  $('#catSizes').innerHTML = sizes.map((s, k) => `<button data-k="${k}" class="${k === S.catSize ? 'on' : ''}">${s[0]}</button>`).join('');
  $$('#catSizes button').forEach(b => b.onclick = () => {
    S.catSize = +b.dataset.k; $$('#catSizes button').forEach(x => x.classList.toggle('on', x === b)); loadCatalogList();
  });
  $('#catSort').querySelector('[value=depth]').hidden = S.catKind === 'houses';
  $('#catSort').querySelector('[value=common]').hidden = S.catKind !== 'houses';
  if ($('#catSort').selectedOptions[0].hidden) $('#catSort').value = 'size';
  $('#catSearch').placeholder = S.catKind === 'houses' ? 'Пошук: будинок, гараж, 3 спальні, заправка…' : 'Пошук: бункер, школа, будинок…';
}
$$('#catKind button').forEach(b => b.onclick = async () => {
  S.catKind = b.dataset.k; S.catSize = 0; S.catGroup = 'Усі'; S.catSel = null;
  $$('#catKind button').forEach(x => x.classList.toggle('on', x === b));
  $('#catDetail').classList.add('hidden');
  if (S.catKind === 'mods') {
    $('#catSort').hidden = true; $('#catSizes').innerHTML = ''; $('#catGroups').innerHTML = '';
    $('#catSearch').placeholder = 'Пошук будівлі: магазин, бар, 2 пов., склад…';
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
  const list = curItems().filter(i => (kitsOn || S.catGroup === 'Усі' || i.group === S.catGroup) &&
    (!q || (i.title + ' ' + i.name + ' ' + (i.info || []).join(' ')).toLowerCase().includes(q)) && itemArea(i) > lo && itemArea(i) <= hi);
  const by = $('#catSort').value, area = itemArea;
  list.sort({
    size: (a, b) => area(a) - area(b) || (a.levels || a.floors) - (b.levels || b.floors),
    size_desc: (a, b) => area(b) - area(a) || (b.levels || b.floors) - (a.levels || a.floors),
    depth: (a, b) => a.levels - b.levels || area(a) - area(b),
    common: (a, b) => (b.count || 0) - (a.count || 0) || area(a) - area(b),
    name: (a, b) => a.title.localeCompare(b.title, 'uk', {numeric: true}),
  }[by]);
  if (kitsOn) list.sort((a, b) => b.gap - a.gap);
  const sub = i => kitsOn
    ? `${i.town ? esc(i.town) + ' · ' : ''}до сусідів ${i.gap} кл. · гараж на ${i.cars} маш. · сходи: ${esc(i.room_uk || i.room)}`
    : houses
    ? `${i.w}×${i.h} · ${i.area} кв. на землі · таких на карті: ${i.count}`
    : `${i.width}×${i.height} · ${i.levels || '?'} рівн. вглиб · сходи ${i.stairDir === 'N' ? 'з півночі' : 'із заходу'}`;
  $('#catList').innerHTML = `<div class="s muted">Знайдено: ${list.length}${list.length > 400 ? ' (показано 400, уточніть пошук)' : ''}</div>` + (list.slice(0, 400).map(i => `
    <div class="item${S.catSel === i.name ? ' sel' : ''}" data-name="${esc(i.name)}">
      <div class="t"><span>${esc(i.title)}</span>${(i.info || []).length ? `<button class="info" title="Опис">i</button>` : ''}</div>
      <div class="s">${sub(i)}</div>
      <ul class="infolist hidden">${(i.info || []).map(l => `<li>${esc(l)}</li>`).join('')}${houses ? '' : `<li class="muted">Файл гри: ${esc(i.name)}</li>`}</ul>
    </div>`).join('') || '<div class="empty">Нічого не знайдено</div>');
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
  d.innerHTML = `<div class="t"><b>${esc(i.title)}</b></div>
    ${i.preview ? `<img data-zoom src="/preview?name=${encodeURIComponent(i.name)}&level=0" alt="">` : ''}
    ${(i.info || []).length ? `<ul class="infolist">${i.info.map(l => `<li>${esc(l)}</li>`).join('')}</ul>` : ''}
    <div class="kv"><b>Місце під землею</b><span>${i.width} × ${i.height} клітинок</span>
      <b>Глибина</b><span>${i.levels} рівн. (z −${i.levels}…−1)</span>
      <b>Сходи</b><span>${i.stairDir === 'N' ? 'з півночі' : 'із заходу'}, верх сходів — точка кліку</span>
      <b>Файл гри</b><span>${esc(i.name)}</span></div>
    ${(i.in_map || []).length ? `<button id="inMapBtn">Показати, де він уже є в грі${i.in_map.length > 1 ? ` (${i.in_map.length})` : ''}</button>` : ''}
    <button class="primary" id="placeBtn">Розмістити на карті</button>`;
  $('#placeBtn').onclick = () => startPlacing(i);
  let k = 0;
  if ($('#inMapBtn')) $('#inMapBtn').onclick = () => {
    const p = i.in_map[k++ % i.in_map.length];
    if (S.view === '3d') setView('terrain');
    goTo(p.x + i.width / 2, p.y + i.height / 2, Math.max(2, Math.min(10, 500 / Math.max(i.width, i.height))));
    $('#status').textContent = `${i.title}: ${p.x}, ${p.y}, найближче місто — ${p.town}, глибина ${p.depth} рівн.`;
  };
}
function houseDetail(id) {
  const i = (S.houses || []).find(c => c.id === id); if (!i) return;
  S.catSel = id; loadCatalogList();
  const d = $('#catDetail'); d.classList.remove('hidden');
  d.innerHTML = `<div class="t"><b>${esc(i.title)}</b></div>
    <img data-zoom src="/house_preview?id=${encodeURIComponent(id)}" alt="">
    <ul class="infolist">${i.info.map(l => `<li>${esc(l)}</li>`).join('')}</ul>
    <div class="row"><button id="hShow">Показати на карті</button><button id="hNext" ${i.count > 1 ? '' : 'disabled'}>Інша копія (${i.count})</button></div>
    <button class="primary" id="hBasement">Додати сюди підвал чи бункер</button>`;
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
  d.innerHTML = `<div class="t"><b>${esc(i.title)}</b></div>
    <img data-zoom src="/house_preview?id=${encodeURIComponent(i.design)}" alt="">
    <ul class="infolist">${i.info.map(l => `<li>${esc(l)}</li>`).join('')}${bunker ? (bunker.info || []).map(l => `<li class="muted">${esc(l)}</li>`).join('') : ''}</ul>
    <div class="row"><button id="kShow">Показати на карті</button><button id="kCheck">Перевірити місце сходів</button></div>
    <button class="primary" id="kAdd">Додати комплект у проєкт</button>`;
  $('#kShow').onclick = () => { if (S.view === '3d') setView('terrain'); goTo(i.stairs.x, i.stairs.y, 8); };
  $('#kCheck').onclick = () => { $('#kShow').onclick(); if (bunker) checkAt(i.stairs.x, i.stairs.y, bunker); };
  $('#kAdd').onclick = () => addPlacement(i.basement, i.stairs.x, i.stairs.y);
}
function startPlacing(i) {
  S.placing = i; S.ghost = null; S.lastCheck = null;
  $('#placingName').textContent = i.title;
  $('#placingHint').textContent = '— клікніть на карті туди, де будуть сходи вниз · Esc — скасувати';
  $('#placing').classList.remove('hidden'); cv.classList.add('placing');
  if (S.s < 1) S.s = 1.5;
  redraw();
}
function stopPlacing() {
  S.placing = null; S.ghost = null; S.houseSpots = null; S.moving = null; S.lastMove = null; S.clearing = null;
  $('#placing').classList.add('hidden'); cv.classList.remove('placing'); $('#check').classList.add('hidden'); redraw();
}
// ---- buildings from other people's map mods (B41 or B42): open a mod, put its buildings into yours
S.mods = null; S.modCat = null; S.modVanilla = false;
const FMT = {b41: 'B41', b42: 'B42'};
async function renderMods() {
  const list = $('#catList');
  if (S.modCat) return renderModBuildings();
  if (!S.mods) {
    list.innerHTML = '<div class="empty"><span class="spin"></span>Шукаю моди з картами на цьому комп\'ютері…</div>';
    try { S.mods = await api('mods_available', {}); } catch (e) { list.innerHTML = `<p class="msg bad">${esc(e.message)}</p>`; return; }
    if (S.modCat || S.modOpening) return S.modCat && renderModBuildings();
  }
  const q = $('#catSearch').value.trim().toLowerCase();
  const opened = S.mods.opened.filter(m => !q || (m.name + ' ' + (m.id || '')).toLowerCase().includes(q));
  const inLib = new Set(S.mods.opened.map(m => m.source));
  const avail = S.mods.available.filter(m => !inLib.has(m.path)).filter(m => !q || (m.name + ' ' + (m.id || '')).toLowerCase().includes(q));
  const row = (m, i, kind) => `<div class="item" data-${kind}="${i}"><div class="t">${esc(m.name)}</div>
    <div class="s">${kind === 'o' ? `будівель ${m.counts.buildings}, нових ${m.counts.new} · ${esc(m.maps.join(', '))}`
      : `${{workshop: 'Steam Workshop', downloaded: 'завантажено SteamCMD', local: 'mods'}[m.where] || m.where} · лоти ${FMT[m.format] || m.format}${m.id ? ' · ' + esc(m.id) : ''}`}</div></div>`;
  list.innerHTML = `<div class="row"><button id="wsOpen" class="primary">Бібліотека Steam Workshop…${S.wsUpdates && S.wsUpdates.length
      ? `<span class="badge" title="Є новіші версії">${S.wsUpdates.length}</span>` : ''}</button></div>
    <p class="note">Відкрийте чужий мод карти (B41 чи B42): редактор знайде в ньому будівлі, і будь-яку можна поставити у свій мод.
    Так можна зібрати будинки з кількох модів в один.</p>
    <div class="row"><input id="modPath" placeholder="Шлях до .zip або теки мода" style="flex:2"><button id="modOpen" class="primary">Відкрити</button></div>
    ${opened.length ? `<h4>Бібліотека: відкриті моди <span class="muted">(${opened.length})</span></h4>` + opened.map((m, i) => row(m, i, 'o')).join('') : ''}
    <h4>Ще не відкриті моди з картами на цьому комп'ютері <span class="muted">(${avail.length})</span></h4>${avail.map((m, i) => row(m, i, 'a')).join('')}`;
  $('#wsOpen').onclick = () => openWorkshop();
  $('#modOpen').onclick = () => { const p = $('#modPath').value.trim().replace(/^"|"$/g, ''); if (p) openMod(p); };
  $$('#catList .item[data-o]').forEach(el => el.onclick = () => openMod(opened[+el.dataset.o].source));
  $$('#catList .item[data-a]').forEach(el => el.onclick = () => openMod(avail[+el.dataset.a].path));
}
async function openMod(path, refresh) {
  S.modOpening = true;
  $('#catList').innerHTML = '<div class="empty"><span class="spin"></span>Відкриваю мод і читаю його будівлі (великі карти — до кількох хвилин)…</div>';
  try { S.modCat = await api('mod_open', {path, refresh: !!refresh}); S.mods = null; S.modOpening = false; renderModBuildings(); }
  catch (e) { S.modOpening = false; $('#catList').innerHTML = `<p class="msg bad">${esc(e.message)}</p><button onclick="S.modCat=null;renderMods()">Назад</button>`; }
}
function modBuildingTitle(b) {
  return `${esc((S.types[b.type] || {}).label || b.type)} ${b.bbox[2]}×${b.bbox[3]}`;
}
function renderModBuildings() {
  const c = S.modCat, q = $('#catSearch').value.trim().toLowerCase();
  const all = c.buildings.filter(b => S.modVanilla || !b.vanilla);
  const list = all.filter(b => !q || (((S.types[b.type] || {}).label || '') + ' ' + b.type + ' ' + Object.keys(b.rooms).join(' ')
    + ' ' + b.floors + ' пов').toLowerCase().includes(q)).slice(0, 400);
  $('#catList').innerHTML = `<div class="row"><button id="modBack">← Інші моди</button><button id="modRe" title="Прочитати мод заново">Оновити</button></div>
    <h4>${esc(c.name)} <span class="muted">${c.maps.map(m => esc(m.name) + ' ' + (FMT[m.format] || m.format)).join(', ')}</span></h4>
    <div class="muted">будівель ${c.counts.buildings}, з них нових (яких немає в грі) ${c.counts.new}${c.problems.length ? ' · ' + esc(c.problems.join('; ')) : ''}</div>
    ${c.maps.some(m => m.format === 'b41') ? `<div class="row" style="margin:6px 0"><button id="modConv"
      title="Уся карта мода (лоти, кімнати, щільність зомбі, точки появи, Lua й текстури) стане новим модом під B42">Перевести карту в B42</button>
      <span id="convMsg" class="muted">Карта зроблена під B41.</span></div>` : ''}
    <label class="inline"><input type="checkbox" id="modVan" ${S.modVanilla ? 'checked' : ''}> показати й ті, що є в самій грі</label>
    ${list.map((b, i) => `<div class="item" data-b="${i}"><div class="t">${modBuildingTitle(b)} · ${b.floors} пов.${b.basement ? ' + підвал' : ''}${b.vanilla ? ' <span class="muted">(є в грі)</span>' : ''}</div>
      <div class="s">${b.n_rooms} кімнат: ${esc(Object.keys(b.rooms).slice(0, 6).join(', '))} · ${esc(b.map)} ${b.bbox[0]}, ${b.bbox[1]}</div>
      ${b.missing_tilesets.length ? `<div class="s warn">Тайли мода, яких у грі немає: ${esc(b.missing_tilesets.slice(0, 4).join(', '))}</div>` : ''}
      <div class="row" style="margin-top:6px"><button data-act="look">Подивитись</button>
      <button data-act="put" class="primary" ${b.missing_tilesets.length ? 'disabled title="Спершу потрібні тайли мода"' : ''}>Поставити у свій мод</button></div></div>`).join('')
      || '<div class="empty">Тут нових будівель немає.</div>'}`;
  $('#modBack').onclick = () => { S.modCat = null; renderMods(); };
  $('#modRe').onclick = () => openMod(c.source, true);
  if ($('#modConv')) $('#modConv').onclick = () => convertMod(c.source, false);
  $('#modVan').onchange = e => { S.modVanilla = e.target.checked; renderModBuildings(); };
  $$('#catList .item[data-b]').forEach(el => el.querySelectorAll('button').forEach(btn => btn.onclick = async ev => {
    ev.stopPropagation(); const b = list[+el.dataset.b];
    if (btn.dataset.act === 'look') {
      modal('<span class="spin"></span>Малюю будівлю…');
      try {
        const r = await api('mod_building_preview', {slug: c.slug, key: b.key});
        modal(`<h3>${modBuildingTitle(b)} · ${b.floors} пов. · з мода «${esc(c.name)}»</h3><img style="max-width:100%" src="/file?path=${encodeURIComponent(r.file)}">`);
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
    if (j.state === 'running') { m.innerHTML = `<span class="spin"></span>Перекладаю карту в B42 (${Math.round(Date.now() / 1000 - j.started)} с; велика карта — до 10 хв)…`; return setTimeout(poll, 3000); }
    $('#modConv').disabled = false;
    if (j.state === 'error') {
      if (/уже є/.test(j.error) && confirm('Мод B42 уже є. Замінити його новою конвертацією?')) return convertMod(path, true);
      m.innerHTML = `<span class="bad">${esc(j.error)}</span>`; return;
    }
    const r = j.result, mp = r.maps;
    m.innerHTML = `${r.ok ? '<span class="ok">Готово</span>' : '<span class="bad">Не все зібралось</span>'}: мод <b>${esc(r.mod_id)}</b> —
      ${mp.map(x => `${esc(x.name)}: клітинки B41 → B42: ${x.cells_b41} → ${x.cells_b42}, будівель ${x.buildings}${x.compiled ? '' : ' (не зібрано)'}`).join('; ')}.
      ${r.warnings.map(w => `<div class="warn">${esc(w)}</div>`).join('')}`;
  };
  poll();
}
function startMovingSource(b, c) {
  startMoving({bbox: b.bbox, type: b.type}, b.bbox[0], b.bbox[1]);
  S.moving.source = {import: c.slug, key: b.key};
  S.moving.title = `${(S.types[b.type] || {}).label || 'Будівля'} ${b.bbox[2]}×${b.bbox[3]} з мода «${c.name}»`;
  $('#placingName').textContent = 'поставити: ' + S.moving.title;
  $('#status').textContent = 'Клікніть на карті, де стоятиме будівля (пунктир — двір). Найкраще — вільна чи вирубана ділянка.';
  tab('object');
}
// ---- the building library from Steam Workshop: pick (top N, or one by one), see the size, download with SteamCMD
const WS_ST = {new: 'нове', have: 'скачано', update: 'є оновлення', steam: 'підписка Steam', gone: 'видалено'};
S.ws = {limit: 50, sel: new Set(), data: null, q: ''};
const mb = b => b >= 2 ** 30 ? (b / 2 ** 30).toFixed(1) + ' ГБ' : Math.max(1, Math.round(b / 2 ** 20)) + ' МБ';
async function openWorkshop(refresh) {
  modal(`<div id="ws"><h3>Бібліотека зі Steam Workshop</h3><div class="empty"><span class="spin"></span>
    Читаю список карт у Workshop${S.ws.limit ? '' : ' (усі — до кількох хвилин уперше)'}…</div></div>`);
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
  $('#ws').innerHTML = `<h3>Бібліотека зі Steam Workshop <span class="muted">карт у Workshop: ${d.total}</span></h3>
    <div class="bar">Показати:
      ${tops.map(n => `<button data-top="${n}" class="${S.ws.limit === n ? 'primary' : ''}">топ-${n}</button>`).join('')}
      <button data-top="0" class="${!S.ws.limit ? 'primary' : ''}">усі</button>
      <input id="wsQ" placeholder="Пошук за назвою" value="${esc(S.ws.q)}" style="flex:1;min-width:140px">
      <button id="wsRe" title="Узяти свіжий список зі Steam">Оновити список</button></div>
    <div class="bar" style="margin-top:6px">
      <button id="wsAllNew">Позначити всі нові (${d.items.filter(x => x.state === 'new').length})</button>
      <button id="wsAllUp">Позначити всі оновлення (${d.counts.update})</button>
      <button id="wsNone">Зняти позначки</button>
      <span class="muted">скачано ${d.counts.have} · підписок Steam ${d.counts.steam} · оновлень ${d.counts.update}</span></div>
    <div class="list">${items.map(x => `<label class="wsrow">
      <input type="checkbox" data-id="${x.id}" ${S.ws.sel.has(x.id) ? 'checked' : ''} ${wsCan(x) ? '' : 'disabled'}
        title="${wsCan(x) ? '' : 'Уже є на комп\'ютері: двічі не качається'}">
      <span class="muted">${x.rank}</span>
      ${x.preview ? `<img loading="lazy" src="${esc(x.preview)}?imw=96&imh=96&impolicy=Letterbox">` : '<span></span>'}
      <span><b>${esc(x.title || x.id)}</b><br><span class="muted">${esc((x.builds || []).join(', ') || 'збірка не вказана')}
        ${x.in_library ? ' · у бібліотеці будинків' : ''}</span></span>
      <span>${x.size ? mb(x.size) : ''}</span><span class="wst ${x.state}">${WS_ST[x.state] || x.state}</span>
      <span class="acts"><button data-info="${x.id}" title="Опис, усі картинки, що в моді є">Інфо</button>
        <button data-steam="${x.id}" title="Відкрити сторінку мода в Steam">Steam ↗</button></span></label>`).join('')}</div>
    <div class="foot"><div class="bar"><b id="wsSum"></b><button id="wsGo" class="primary">Скачати</button></div>
      <div id="wsJob"></div></div>`;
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
const wsDate = t => t ? new Date(t * 1000).toLocaleDateString('uk-UA') : '—';
async function wsInfo(id) {
  let box = $('#wsInfo'); if (!box) { box = document.createElement('div'); box.id = 'wsInfo'; $('#ws').appendChild(box); }
  $('#ws').style.position = 'relative';
  box.innerHTML = '<span class="spin"></span>Читаю сторінку мода…';
  let c; try { c = await api('workshop_info', {item_id: id}); } catch (e) { box.innerHTML = `<p class="msg bad">${esc(e.message)}</p><button id="wiBack">← Назад</button>`; $('#wiBack').onclick = () => box.remove(); return; }
  const it = (S.ws.data.items.find(x => x.id === id) || {}), lib = c.here && c.here.library;
  box.innerHTML = `<div class="bar"><button id="wiBack">← До списку</button><b style="flex:1">${esc(c.title)}</b>
      <button id="wiSteam">Сторінка в Steam ↗</button></div>
    ${c.pictures.length ? `<img class="big" id="wiBig" src="${esc(c.pictures[0])}">
      <div class="gal">${c.pictures.map((p, i) => `<img data-i="${i}" class="${i ? '' : 'on'}" loading="lazy" src="${esc(p)}?imw=200&imh=120&impolicy=Letterbox">`).join('')}</div>` : ''}
    <div class="muted">${mb(c.size)} · підписників ${c.subs.toLocaleString('uk-UA')} · створено ${wsDate(c.created)} · оновлено ${wsDate(c.updated)}
      · ${esc(c.tags.join(', '))}</div>
    <p>${c.here ? (c.here.where === 'steam' ? 'Є на комп\'ютері як підписка Steam.' : 'Скачано.')
        + (lib ? ` У бібліотеці будинків: будівель ${lib.counts.buildings}, нових ${lib.counts.new} (${esc(lib.maps.join(', '))}).` : ' Карт із будівлями в ньому немає або його ще не відкрито.')
      : 'Ще не скачано.'}</p>
    <div class="bar">${lib ? '<button id="wiLib" class="primary">Будівлі мода</button>' : ''}
      ${it.state === 'new' || it.state === 'update' ? `<button id="wiPick">${S.ws.sel.has(id) ? 'Зняти з вибору' : 'Додати до вибору'}</button>` : ''}</div>
    <h4>Опис</h4><div class="desc">${esc(c.description) || '—'}</div>`;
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
  $('#wsSum').innerHTML = `Вибрано ${picked.length}, ${mb(bytes)} · вільно на диску ${mb(d.free_bytes)}`
    + (over ? ' <span class="bad">— не влізе</span>' : '');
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
    ? `<p><span class="spin"></span>SteamCMD качає ${j.done}/${j.total} (${mb(j.bytes || 0)}): ${esc((j.current || []).slice(0, 3).join(', '))}…</p>`
    : j.state === 'done' ? `<p class="msg ok">Готово: скачано ${j.ok.length}, не вдалося ${j.failed.length}, пропущено ${j.skipped.length}.
        У бібліотеку додано ${j.library.filter(x => !x.error).length} модів
        (${j.library.reduce((a, x) => a + (x.buildings || 0), 0)} будівель).</p>
        ${j.failed.map(f => `<div class="muted">✗ ${esc(f.id)}: ${esc(f.why)}</div>`).join('')}
        ${j.library.filter(x => x.error).map(x => `<div class="muted">не карта: ${esc(x.name)}</div>`).join('')}`
    : j.state === 'error' ? `<p class="msg bad">${esc(j.error || 'помилка')}</p>` : '';
}
async function checkWorkshopUpdates() {   // when the editor starts: newer versions of downloaded maps
  try { S.wsUpdates = (await api('workshop_updates', {})).updates; if (S.catKind === 'mods' && !S.modCat) renderMods(); }
  catch (e) { /* offline: no badge */ }
}
// ---- move a game house to a new place (a map mod: the mod's own copy of that 256x256 cell)
function startMoving(b, X, Y) {
  stopPlacing();
  S.moving = {src: [X, Y], w: b.bbox[2], h: b.bbox[3], m: 6,
    title: `${(S.types[b.type] || {}).label || 'Будинок'} ${b.bbox[2]}×${b.bbox[3]}`};
  $('#placingName').textContent = 'перенесення: ' + S.moving.title;
  $('#placingHint').textContent = '— клікніть туди, де буде будинок (курсор — його середина) · Esc — скасувати';
  $('#placing').classList.remove('hidden'); cv.classList.add('placing');
  if (S.view === '3d') setView('terrain');
  if (S.s < 1) S.s = 1.5;
  $('#status').textContent = 'Пунктир — двір, який переїде разом із будинком. Будинок не можна ставити на межі клітинок карти.';
  redraw();
}
function moveCorner(X, Y) { return [X - (S.moving.w >> 1), Y - (S.moving.h >> 1)]; }
async function moveCheckAt(x, y) {
  const mv = S.moving; if (!mv) return;
  const box = $('#check'); box.classList.remove('hidden');
  box.innerHTML = '<span class="spin"></span>Перевіряю нове місце…';
  S.ghost = [x, y]; redraw();
  try {
    const r = await api('house_move_check', {src_x: mv.src[0], src_y: mv.src[1], dst_x: x, dst_y: y,
      mod_id: S.project.mod_id || null, margin: mv.m, source: mv.source || null});
    S.lastMove = {x, y, r}; redraw();
    const head = {ok: 'Місце вільне', warn: 'Можна, але зверніть увагу', block: 'Сюди не можна'}[r.status];
    const cell = r.dest_cell.join(',');
    box.innerHTML = `<h3><span class="st ${r.status}"></span>${head}</h3>
      <div class="muted">${esc(mv.title)} · новий кут ${x}, ${y} · клітинка карти ${cell}</div>
      <ul>${r.problems.map(p => `<li class="bad">${esc(p)}</li>`).join('')}${r.warnings.map(p => `<li class="warn">${esc(p)}</li>`).join('')}</ul>
      <p class="note">Мод замінить клітинку карти ${cell} (256×256) своєю копією: будинок переїде разом із двором (${mv.m} клітинок довкола),
      дерева поруч буде зрізано. Старий будинок лишиться на своєму місці: після перенесення його можна знести.</p>
      <div class="row"><button class="primary" id="mvDo" ${r.status === 'block' ? 'disabled' : ''}>Перенести сюди</button>
      <button id="mvLook">Як там зараз</button><button id="mvCancel">Скасувати</button></div>`;
    $('#mvDo').onclick = () => doMove(x, y);
    $('#mvCancel').onclick = stopPlacing;
    $('#mvLook').onclick = () => closeup(x - mv.m - 4, y - mv.m - 4, mv.w + 2 * mv.m + 8, mv.h + 2 * mv.m + 8,
      [{x, y, w: mv.w, h: mv.h, label: 'будинок', color: MOVE_COL},
       {x: x - mv.m, y: y - mv.m, w: mv.w + 2 * mv.m, h: mv.h + 2 * mv.m, label: 'двір', color: '#ffa040'}]);
  } catch (e) { box.innerHTML = `<p class="msg bad">${esc(e.message)}</p><button onclick="this.parentNode.classList.add('hidden')">Закрити</button>`; }
}
async function doMove(x, y) {
  const mv = S.moving; if (!mv) return;
  if (!S.project.mod_id && !(await newProject())) return;
  const box = $('#check'); box.classList.remove('hidden');
  box.innerHTML = '<span class="spin"></span>Переношу будинок: збираю клітинку карти заново (5–30 с)…';
  try {
    const r = await api('house_move', {mod_id: S.project.mod_id, src_x: mv.src[0], src_y: mv.src[1], dst_x: x, dst_y: y, margin: mv.m,
      source: mv.source || null});
    const res = r.result;
    if (!res.copied) throw new Error((res.problems || []).join(' ') || 'Не вдалося зібрати клітинку карти');
    stopPlacing(); setProject(r.project); loadProjects(S.project.mod_id);
    const px = mv.source ? x + 1 : mv.src[0] + res.shift[0], py = mv.source ? y + 1 : mv.src[1] + res.shift[1];
    goTo(x + mv.w / 2, y + mv.h / 2, Math.max(S.s, 4));
    box.classList.remove('hidden');
    box.innerHTML = `<h3><span class="st ok"></span>Будинок перенесено</h3>
      <div class="muted">${res.rooms} кімнат · ${res.squares} клітинок · зрізано дерев: ${res.trees_cut} · мод ${esc(S.project.mod_id)}</div>
      <p class="note">Будинок з'явиться в грі з цим модом (у новому світі). На карті його обведено блакитним.
      Не забудьте «Зберегти мод» у вкладці «Проєкт».</p>
      <div class="row"><button class="primary" id="mvBase">Додати під нього підвал чи бункер</button>
      ${mv.source ? '' : '<button id="mvDemolish">Знести старий будинок</button>'}<button id="mvClose">Закрити</button></div>`;
    $('#mvClose').onclick = () => box.classList.add('hidden');
    if ($('#mvDemolish')) $('#mvDemolish').onclick = () => demolishAsk(mv.src[0], mv.src[1]);
    $('#mvBase').onclick = async () => { box.classList.add('hidden'); await showObject(px, py); if ($('#addBasement')) houseBasements(px, py); };
  } catch (e) { box.innerHTML = `<p class="msg bad">${esc(e.message)}</p><button onclick="this.parentNode.classList.add('hidden')">Закрити</button>`; }
}
async function removeMoved(i) {
  if (!confirm(`Прибрати перенесений будинок ${i + 1}? Клітинку карти буде зібрано заново без нього (старі файли підуть у резервну копію).`)) return;
  $('#status').innerHTML = '<span class="spin"></span>Прибираю будинок і збираю клітинку карти заново…';
  try {
    const r = await api('house_move_remove', {mod_id: S.project.mod_id, index: i});
    S.selected = null; setProject(r.project); loadProjects(S.project.mod_id); $('#objectInfo').innerHTML = '<div class="empty">Будинок прибрано.</div>';
    $('#status').textContent = 'Перенесений будинок прибрано';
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
  $('#placingName').textContent = 'вирубка ділянки';
  $('#placingHint').textContent = '— клікніть один кут ділянки, потім протилежний (до 200×200) · Esc — скасувати';
  $('#placing').classList.remove('hidden'); cv.classList.add('placing');
  if (S.s < 2) goTo(X, Y, 3);
  redraw();
}
async function clearAsk(x, y, w, h, what) {
  what = what || 'all';
  const box = $('#check'); box.classList.remove('hidden');
  box.innerHTML = '<span class="spin"></span>Рахую дерева й кущі…';
  try {
    const r = await api('area_clear_check', {x, y, w, h, what, mod_id: S.project.mod_id || null});
    const c = r.counts;
    box.innerHTML = `<h3><span class="st ${r.status === 'block' ? 'block' : 'ok'}"></span>${r.status === 'block' ? 'Цю ділянку не вирубати' : 'Вирубати ділянку?'}</h3>
      <div class="muted">${w}×${h} клітинок, кут ${x}, ${y} · дерев ${c.trees} · кущів ${c.bushes} · підліску ${c.undergrowth}</div>
      <div class="row" style="margin:6px 0"><label><input type="radio" name="clWhat" value="all" ${what === 'all' ? 'checked' : ''}> дерева, кущі й підлісок</label>
      <label><input type="radio" name="clWhat" value="trees" ${what === 'trees' ? 'checked' : ''}> лише дерева</label></div>
      <ul>${r.problems.map(p => `<li class="bad">${esc(p)}</li>`).join('')}${r.warnings.map(p => `<li class="warn">${esc(p)}</li>`).join('')}</ul>
      <p class="note">Трава, земля, дороги й будівлі лишаються. Мод замінить клітинку карти своєю копією; повернути рослини можна будь-коли.</p>
      <div class="row"><button class="primary" id="clDo" ${r.status === 'block' ? 'disabled' : ''}>Вирубати</button>
      <button id="clLook">Як там зараз</button><button id="clCancel">Скасувати</button></div>`;
    $$('input[name=clWhat]').forEach(el => el.onchange = () => clearAsk(x, y, w, h, el.value));
    $('#clDo').onclick = () => doClear(x, y, w, h, what);
    $('#clCancel').onclick = () => { box.classList.add('hidden'); stopPlacing(); };
    $('#clLook').onclick = () => closeup(x - 6, y - 6, w + 12, h + 12, [{x, y, w, h, label: 'вирубаю', color: CLEAR_COL}]);
  } catch (e) { box.innerHTML = `<p class="msg bad">${esc(e.message)}</p><button onclick="this.parentNode.classList.add('hidden')">Закрити</button>`; }
}
async function doClear(x, y, w, h, what) {
  if (!S.project.mod_id && !(await newProject())) return;
  const box = $('#check'); box.classList.remove('hidden');
  box.innerHTML = '<span class="spin"></span>Вирубую: збираю клітинку карти заново (5–30 с)…';
  try {
    const r = await api('area_clear', {mod_id: S.project.mod_id, x, y, w, h, what});
    const res = r.result;
    if (!res.copied) throw new Error((res.problems || []).join(' ') || 'Не вдалося зібрати клітинку карти');
    S.clearing = null; $('#placing').classList.add('hidden'); cv.classList.remove('placing');
    setProject(r.project); loadProjects(S.project.mod_id);
    box.innerHTML = `<h3><span class="st ok"></span>Ділянку вирубано</h3>
      <div class="muted">прибрано рослин: ${res.removed} · мод ${esc(S.project.mod_id)}</div>
      <p class="note">У грі з цим модом (у новому світі) тут буде галявина. На карті ділянку обведено зеленим пунктиром.
      Не забудьте «Зберегти мод» у вкладці «Проєкт».</p>
      <div class="row"><button id="clLook2">Показати зблизька</button><button id="clClose">Закрити</button></div>`;
    $('#clClose').onclick = () => box.classList.add('hidden');
    $('#clLook2').onclick = () => closeup(x - 6, y - 6, w + 12, h + 12, [{x, y, w, h, label: 'вирубано', color: CLEAR_COL}]);
    redraw();
  } catch (e) { box.innerHTML = `<p class="msg bad">${esc(e.message)}</p><button onclick="this.parentNode.classList.add('hidden')">Закрити</button>`; }
}
async function unclearArea(i) {
  if (!confirm(`Повернути рослини на вирубану ділянку ${i + 1}? Клітинку карти буде зібрано заново (старі файли підуть у резервну копію).`)) return;
  $('#status').innerHTML = '<span class="spin"></span>Повертаю рослини і збираю клітинку карти заново…';
  try {
    const r = await api('area_clear_remove', {mod_id: S.project.mod_id, index: i});
    S.selected = null; setProject(r.project); loadProjects(S.project.mod_id); $('#objectInfo').innerHTML = '<div class="empty">Рослини повернуто.</div>';
    $('#status').textContent = 'Вирубану ділянку повернуто';
  } catch (e) { $('#status').textContent = e.message; }
}
// ---- take a game house off the map (also a map mod: its cell is built again without the house)
async function demolishAsk(X, Y) {
  const box = $('#check'); box.classList.remove('hidden');
  box.innerHTML = '<span class="spin"></span>Дивлюся, що знесу…';
  try {
    const r = await api('house_demolish_check', {x: X, y: Y, mod_id: S.project.mod_id || null});
    const b = r.building, [ax, ay, aw, ah] = r.area;
    const head = r.status === 'block' ? 'Цей будинок не знести' : 'Знести будинок?';
    const nrooms = Object.entries(b.rooms).filter(([n]) => n !== 'emptyoutside').reduce((a, [, c]) => a + c, 0);
    box.innerHTML = `<h3><span class="st ${r.status === 'block' ? 'block' : 'warn'}"></span>${head}</h3>
      <div class="muted">${esc((S.types[b.type] || {}).label || b.type)} ${b.bbox[2]}×${b.bbox[3]} · ${b.floors} пов. ·
        ${nrooms} кімнат · клітинка карти ${b.cell.join(',')}</div>
      <ul>${r.problems.map(p => `<li class="bad">${esc(p)}</li>`).join('')}${r.warnings.map(p => `<li class="warn">${esc(p)}</li>`).join('')}</ul>
      <p class="note">Зникнуть кімнати, поверхи, дах і підвал будинку; на його місці буде трава з двору, а в дворі (2 клітинки довкола)
      лишиться лише земля, рослини й доріжки. Сусідні будівлі не зачіпаю. Мод замінить клітинку карти своєю копією; повернути будинок можна будь-коли.</p>
      <div class="row"><button class="primary" id="dmDo" ${r.status === 'block' ? 'disabled' : ''}>Знести</button>
      <button id="dmLook">Як там зараз</button><button id="dmCancel">Скасувати</button></div>`;
    $('#dmDo').onclick = () => doDemolish(X, Y);
    $('#dmCancel').onclick = () => box.classList.add('hidden');
    $('#dmLook').onclick = () => closeup(ax - 6, ay - 6, aw + 12, ah + 12,
      [{x: ax, y: ay, w: aw, h: ah, label: 'знесу', color: GONE_COL}]);
  } catch (e) { box.innerHTML = `<p class="msg bad">${esc(e.message)}</p><button onclick="this.parentNode.classList.add('hidden')">Закрити</button>`; }
}
async function doDemolish(X, Y) {
  if (!S.project.mod_id && !(await newProject())) return;
  const box = $('#check'); box.classList.remove('hidden');
  box.innerHTML = '<span class="spin"></span>Зношу будинок: збираю клітинку карти заново (5–30 с)…';
  try {
    const r = await api('house_demolish', {mod_id: S.project.mod_id, x: X, y: Y});
    const res = r.result;
    if (!res.copied) throw new Error((res.problems || []).join(' ') || 'Не вдалося зібрати клітинку карти');
    setProject(r.project); loadProjects(S.project.mod_id); S.selected = null;
    $('#objectInfo').innerHTML = '<div class="empty">Будинок знесено.</div>';
    box.innerHTML = `<h3><span class="st ok"></span>Будинок знесено</h3>
      <div class="muted">${res.rooms} кімнат · змінено клітинок: ${res.squares_cleared} · мод ${esc(S.project.mod_id)}</div>
      <p class="note">У грі з цим модом (у новому світі) тут буде порожня ділянка. На карті місце обведено червоним пунктиром.
      Не забудьте «Зберегти мод» у вкладці «Проєкт».</p>
      <div class="row"><button id="dmClose">Закрити</button></div>`;
    $('#dmClose').onclick = () => box.classList.add('hidden');
    redraw();
  } catch (e) { box.innerHTML = `<p class="msg bad">${esc(e.message)}</p><button onclick="this.parentNode.classList.add('hidden')">Закрити</button>`; }
}
async function restoreDemolished(i) {
  if (!confirm(`Повернути знесений будинок ${i + 1}? Клітинку карти буде зібрано заново (старі файли підуть у резервну копію).`)) return;
  $('#status').innerHTML = '<span class="spin"></span>Повертаю будинок і збираю клітинку карти заново…';
  try {
    const r = await api('house_demolish_remove', {mod_id: S.project.mod_id, index: i});
    S.selected = null; setProject(r.project); loadProjects(S.project.mod_id); $('#objectInfo').innerHTML = '<div class="empty">Будинок повернуто.</div>';
    $('#status').textContent = 'Знесений будинок повернуто';
  } catch (e) { $('#status').textContent = e.message; }
}
async function checkAt(X, Y, it) {
  it = it || S.placing;
  const box = $('#check'); box.classList.remove('hidden');
  box.innerHTML = '<span class="spin"></span>Перевіряю місце…';
  try {
    const r = await api('check', {name: it.name, x: X, y: Y, mod_id: S.project.mod_id || null});
    S.lastCheck = {x: X, y: Y, r}; S.ghost = [X, Y]; redraw();
    const head = {ok: 'Місце вільне', warn: 'Можна, але зверніть увагу', block: 'Сюди не можна'}[r.status];
    box.innerHTML = `<h3><span class="st ${r.status}"></span>${head}</h3>
      <div class="muted">${esc(it.title)} · сходи на ${X}, ${Y} · рівні ${r.z_range ? r.z_range.join('…') : '?'}</div>
      <ul>${r.problems.map(p => `<li class="bad">${esc(p)}</li>`).join('')}${r.warnings.map(p => `<li class="warn">${esc(p)}</li>`).join('')}</ul>
      <div class="row"><button class="primary" id="chkAdd" ${r.status === 'block' ? 'disabled' : ''}>Додати в проєкт</button>
      <button id="chkLook">Зблизька</button><button id="chkCancel">Скасувати</button></div>`;
    $('#chkAdd').onclick = () => { addPlacement(it.name, X, Y); stopPlacing(); };
    $('#chkCancel').onclick = stopPlacing;
    $('#chkLook').onclick = () => {
      const f = r.footprint;
      closeup(f.x - 6, f.y - 6, f.w + 12, f.h + 12, [{x: f.x, y: f.y, w: f.w, h: f.h, label: it.title, color: '#ff4040'},
        {x: X - 1, y: Y - 1, w: 3, h: 3, label: 'вхід', color: '#ffa040'}]);
    };
    return r;
  } catch (e) { box.innerHTML = `<p class="msg bad">${esc(e.message)}</p><button onclick="this.parentNode.classList.add('hidden')">Закрити</button>`; }
}

// ------------------------------------------------------------------ stashes, cars, safe zones, start point
const STASH_COL = '#f2c14e', CAR_COL = '#5fb3ff', SAFE_COL = '#3fbf6a';
function hasExtras(p) { return !!((p.stashes || []).length || (p.vehicles || []).length || (p.safe_zones || []).length || p.spawn); }
async function extrasCat() { return S.extrasCat || (S.extrasCat = await api('extras')); }
function extrasHere(X, Y) {
  const box = document.createElement('div'); box.className = 'addhere';
  box.innerHTML = `<b class="muted">Додати сюди у свій мод</b>
    <div class="row"><button data-x="stash">Схованка з припасами</button><button data-x="vehicle">Машина</button></div>
    <div class="row"><button data-x="zone">Без зомбі навколо</button><button data-x="spawn">Почати гру тут</button></div>`;
  $('#objectInfo').appendChild(box);
  box.querySelectorAll('button').forEach(b => b.onclick = () => extraDialog(b.dataset.x, X, Y, 0));
}
async function ensureProject() { return S.project.mod_id || await newProject(); }
async function extraDialog(kind, X, Y, z) {
  if (!(await ensureProject())) return;
  const c = await extrasCat();
  const where = `${X}, ${Y}${z ? ` (рівень ${z})` : ''}`;
  const kitsHtml = c.kits.map(k => `<label><input type="checkbox" value="${k.id}" ${c.default_kits.includes(k.id) ? 'checked' : ''}>
    <span>${esc(k.uk)}<small>${k.items.slice(0, 4).map(i => i[0].replace('Base.', '')).join(', ')}${k.items.length > 4 ? '…' : ''}</small></span></label>`).join('');
  const body = {
    stash: `<h3>Схованка з припасами</h3><p class="muted">На ${where} з'явиться дерев'яний ящик з вибраним (один раз у кожному новому світі).
      Генератор і каністри з бензином лягають на підлогу поруч.</p><div class="kits">${kitsHtml}</div>`,
    vehicle: `<h3>Машина</h3><p class="muted">На ${where} стоятиме машина: повний бак, ключ у бардачку.</p>
      <select id="exCar">${c.vehicles.map(v => `<option value="${v.script}">${esc(v.uk)}</option>`).join('')}</select>
      <select id="exDir"><option value="N">Передом на північ (вгору)</option><option value="E">Передом на схід (праворуч)</option>
      <option value="S" selected>Передом на південь (вниз)</option><option value="W">Передом на захід (ліворуч)</option></select>`,
    zone: `<h3>Без зомбі навколо</h3><p class="muted">Зомбі, що зайдуть у квадрат навколо ${where}, зникатимуть.</p>
      <label>Радіус: <b id="exRv">20</b> клітинок</label><input id="exR" type="range" min="${c.zone_r[0]}" max="${c.zone_r[1]}" value="20">`,
    spawn: `<h3>Почати гру тут</h3><p class="muted">Нова одиночна гра з цим модом почнеться на ${where}, хоч би яке місто ви вибрали.
      На сервері місце появи задає конфігуратор сервера.</p>`,
  }[kind];
  modal(`<div class="dlg">${body}<div class="row" style="margin-top:12px"><button class="primary" id="exOk">Додати</button>
    <button data-close="1">Скасувати</button></div><div id="exMsg" class="msg"></div></div>`);
  if ($('#exR')) $('#exR').oninput = e => { $('#exRv').textContent = e.target.value; };
  $('#exOk').onclick = async () => {
    const a = {mod_id: S.project.mod_id, kind, x: X, y: Y, z};
    if (kind === 'stash') a.kits = [...document.querySelectorAll('.kits input:checked')].map(i => i.value);
    if (kind === 'vehicle') { a.script = $('#exCar').value; a.dir = $('#exDir').value; }
    if (kind === 'zone') a.r = +$('#exR').value;
    try {
      const r = await api('extra_add', a);
      setProject(r); $('#modal').classList.add('hidden'); tab('project');
      msg(esc('Додано. ' + (r.check_warnings || []).join(' ')) + '\nЩоб це потрапило в гру, натисніть «Зберегти мод» або «Встановити в гру».',
        (r.check_warnings || []).length ? 'bad' : 'ok');
    } catch (e) { $('#exMsg').className = 'msg bad'; $('#exMsg').textContent = e.message; }
  };
}
async function furnishDialog(i) {
  const c = await extrasCat(), q = S.project.placements[i];
  const it = S.catalog.find(x => x.name === q.basement) || {title: q.basement};
  modal(`<div class="dlg"><h3>Облаштувати: ${esc(it.title)}</h3>
    <p class="muted">Нова гра почнеться всередині бункера, у найбільшій кімнаті першого справжнього поверху. Там же стоятиме ящик з припасами.</p>
    <div class="kits">${c.kits.map(k => `<label><input type="checkbox" value="${k.id}" ${c.default_kits.includes(k.id) ? 'checked' : ''}><span>${esc(k.uk)}</span></label>`).join('')}</div>
    <label><input type="checkbox" id="fuSpawn" checked> Починати гру в бункері</label><br>
    <label>Без зомбі біля входу, радіус: <b id="exRv">20</b> (0 — не треба)</label><input id="exR" type="range" min="0" max="${c.zone_r[1]}" value="20">
    <div class="row" style="margin-top:12px"><button class="primary" id="exOk">Облаштувати</button><button data-close="1">Скасувати</button></div>
    <div id="exMsg" class="msg"></div></div>`);
  $('#exR').oninput = e => { $('#exRv').textContent = e.target.value; };
  $('#exOk').onclick = async () => {
    let r = +$('#exR').value; if (r && r < c.zone_r[0]) r = c.zone_r[0];
    try {
      const p = await api('bunker_furnish', {mod_id: S.project.mod_id, index: i, zone_r: r, spawn: $('#fuSpawn').checked,
        kits: [...document.querySelectorAll('.kits input:checked')].map(x => x.value)});
      setProject(p); $('#modal').classList.add('hidden');
      const f = p.furnished;
      msg(esc(`Облаштовано: рівень ${f.z}, кімната «${f.room}».`) + '\n' + p.extras.map(esc).join('\n')
        + '\nЩоб це потрапило в гру, натисніть «Зберегти мод» або «Встановити в гру».', 'ok');
    } catch (e) { $('#exMsg').className = 'msg bad'; $('#exMsg').textContent = e.message; }
  };
}
function renderExtras() {
  const p = S.project, c = S.extrasCat;
  const kitName = id => c ? (c.kits.find(k => k.id === id) || {uk: id}).uk.toLowerCase() : id;
  const carName = s => c ? (c.vehicles.find(v => v.script === s) || {uk: s}).uk : s.replace('Base.', '');
  const lvl = z => z ? ` · рівень ${z}` : '';
  const rows = [
    ...(p.stashes || []).map((e, i) => ({k: 'stash', i, x: e.x, y: e.y, col: STASH_COL, t: `Схованка ${i + 1}`, s: `${e.x}, ${e.y}${lvl(e.z)} · ${e.kits.map(kitName).join(', ')}`})),
    ...(p.vehicles || []).map((e, i) => ({k: 'vehicle', i, x: e.x, y: e.y, col: CAR_COL, t: carName(e.script), s: `${e.x}, ${e.y} · ключ у бардачку, повний бак`})),
    ...(p.safe_zones || []).map((e, i) => ({k: 'zone', i, x: e.x, y: e.y, col: SAFE_COL, t: `Без зомбі ${i + 1}`, s: `радіус ${e.r} навколо ${e.x}, ${e.y}`})),
    ...(p.spawn ? [{k: 'spawn', i: 0, x: p.spawn.x, y: p.spawn.y, col: '#fff', t: 'Старт гри', s: `${p.spawn.x}, ${p.spawn.y}${lvl(p.spawn.z)} · лише одиночна гра`}] : []),
  ];
  $('#projExtras').innerHTML = rows.length ? `<h4>Припаси, машини, зони <span class="muted">(${rows.length})</span></h4><div class="list">${rows.map(r => `
    <div class="item" data-k="${r.k}" data-i="${r.i}"><div class="t"><i class="chip" style="background:${r.col}"></i>${esc(r.t)}</div>
    <div class="s">${esc(r.s)}</div><div class="row" style="margin-top:6px"><button data-act="go">Показати</button><button data-act="del">Прибрати</button></div></div>`).join('')}</div>` : '';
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
    label(z.x + z.r + 1, z.y - z.r, 'Без зомбі', SAFE_COL);
  });
  (p.vehicles || []).forEach(v => {
    const ns = v.dir === 'N' || v.dir === 'S';
    rectPath(ns ? v.x - 1 : v.x - 2, ns ? v.y - 2 : v.y - 1, ns ? 3 : 5, ns ? 5 : 3);
    ctx.fillStyle = 'rgba(95,179,255,.35)'; ctx.fill(); ctx.lineWidth = 2; ctx.strokeStyle = CAR_COL; ctx.stroke();
    label(v.x + 3, v.y, 'Машина', CAR_COL);
  });
  const dot = (x, y, col, sq) => {
    const [sx, sy] = toScreen(x + 0.5, y + 0.5), r = Math.max(5, Math.min(10, S.s * 2.5));
    ctx.beginPath(); if (sq) ctx.rect(sx - r, sy - r, 2 * r, 2 * r); else ctx.arc(sx, sy, r, 0, 7);
    ctx.fillStyle = col; ctx.fill(); ctx.strokeStyle = '#000'; ctx.lineWidth = 1.5; ctx.stroke();
  };
  (p.stashes || []).forEach(e => { dot(e.x, e.y, STASH_COL, true); label(e.x + 1, e.y, 'Схованка' + (e.z ? ` (${e.z})` : ''), STASH_COL); });
  if (p.spawn) { dot(p.spawn.x, p.spawn.y, '#fff'); label(p.spawn.x + 1, p.spawn.y + 1, 'Старт' + (p.spawn.z ? ` (${p.spawn.z})` : ''), '#fff'); }
}

// ------------------------------------------------------------------ project (file on disk = shared with Claude via MCP)
const EMPTY = () => ({mod_id: '', name: '', map: 'Muldraugh, KY', placements: [], mtime: 0});
function setProject(p) { S.project = p || EMPTY(); refreshProject(); }
async function newProject() {
  const id = prompt('Новий мод для розміщень. Назва папки (латиницею, без пробілів):', 'MyBunkers');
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
    + (p.stashes || []).length + (p.vehicles || []).length + (p.safe_zones || []).length + (p.spawn ? 1 : 0);
  S.projChecks = p.placements.length && p.mod_id
    ? (await api('project_checks?mod_id=' + encodeURIComponent(p.mod_id)).catch(() => ({checks: []}))).checks : [];
  $('#projList').innerHTML = p.placements.map((q, i) => {
    const it = S.catalog.find(c => c.name === q.basement) || {title: q.basement};
    const c = S.projChecks[i] || {}, st = c.status || 'unk';
    const why = [...(c.problems || []), ...(c.warnings || [])].map(esc).join('<br>');
    return `<div class="item" data-i="${i}"><div class="t"><span class="st ${st}"></span>${i + 1}. ${esc(it.title)}</div>
      <div class="s">сходи на ${q.x}, ${q.y} · ${esc(q.basement)}</div>${why ? `<div class="s">${why}</div>` : ''}
      <div class="row" style="margin-top:6px"><button data-act="go">Показати</button><button data-act="del">Видалити</button></div>
      <button data-act="furnish" style="width:100%;margin-top:6px" title="Старт гри всередині, ящик з припасами, без зомбі біля входу">Облаштувати бункер</button></div>`;
  }).join('') || (moved.length || gone.length || cut.length || hasExtras(p) ? '' : '<div class="empty">Порожньо. Відкрийте «Каталог», виберіть бункер і натисніть «Розмістити».</div>');
  $('#projMoved').innerHTML = moved.length ? `<h4>Перенесені будинки <span class="muted">(${moved.length})</span></h4><div class="list">${moved.map((m, i) => `
    <div class="item" data-m="${i}"><div class="t"><i class="chip" style="background:${MOVE_COL}"></i>Будинок ${i + 1}: ${esc((S.types[m.type] || {}).label || m.type)}</div>
    <div class="s">${m.floors} пов. · ${m.rooms} кімнат · ${m.bbox[2]}×${m.bbox[3]} · кут ${m.to[0]}, ${m.to[1]} · ${m.source ? 'з мода «' + esc(m.source.mod) + '»' : 'узято з ' + m.src[0] + ', ' + m.src[1]}</div>
    <div class="row" style="margin-top:6px"><button data-act="go">Показати</button><button data-act="del">Прибрати</button></div></div>`).join('')}</div>` : '';
  $('#projMoved').innerHTML += gone.length ? `<h4>Знесені будинки <span class="muted">(${gone.length})</span></h4><div class="list">${gone.map((d, i) => `
    <div class="item" data-d="${i}"><div class="t"><i class="chip" style="background:${GONE_COL}"></i>Знесено ${i + 1}: ${esc((S.types[d.type] || {}).label || d.type)}</div>
    <div class="s">${d.floors} пов. · ${d.rooms} кімнат · ${d.bbox[2]}×${d.bbox[3]} · кут ${d.bbox[0]}, ${d.bbox[1]}</div>
    <div class="row" style="margin-top:6px"><button data-act="go">Показати</button><button data-act="back">Повернути</button></div></div>`).join('')}</div>` : '';
  $('#projMoved').innerHTML += cut.length ? `<h4>Вирубані ділянки <span class="muted">(${cut.length})</span></h4><div class="list">${cut.map((a, i) => `
    <div class="item" data-c="${i}"><div class="t"><i class="chip" style="background:${CLEAR_COL}"></i>Вирубано ${i + 1}: ${a.rect[2]}×${a.rect[3]}</div>
    <div class="s">${a.what === 'trees' ? 'лише дерева' : 'дерева, кущі й підлісок'} · дерев ${a.counts.trees} · кут ${a.rect[0]}, ${a.rect[1]}</div>
    <div class="row" style="margin-top:6px"><button data-act="go">Показати</button><button data-act="back">Повернути рослини</button></div></div>`).join('')}</div>` : '';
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
  redraw();
}
async function loadProjects(select) {
  const r = await api('projects');
  $('#projSelect').innerHTML = '<option value="">— відкрити мод —</option>' +
    r.projects.map(p => `<option value="${esc(p.mod_id)}">${esc(p.name)} (${p.placements})</option>`).join('');
  if (select) $('#projSelect').value = select;
}
async function openProject(id, go) {
  setProject(await api('project?mod_id=' + encodeURIComponent(id)));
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
  if (!S.project.mod_id) return msg('Спершу створіть або відкрийте мод.', 'bad');
  msg('<span class="spin"></span>Збираю мод…');
  try {
    const r = await api('build', {mod_id: S.project.mod_id});
    msg(`Мод зібрано: ${esc(r.mod)}${r.warnings.length ? '\n' + r.warnings.map(esc).join('\n') : ''}`, 'ok');
    loadProjects(S.project.mod_id);
  } catch (e) { msg(esc(e.message), 'bad'); }
};
$('#projGame').onclick = async () => {
  if (!S.project.mod_id) return msg('Спершу створіть або відкрийте мод.', 'bad');
  msg('<span class="spin"></span>Зберігаю мод і кладу в гру…');
  try {
    const r = await api('install_game', {mod_id: S.project.mod_id});
    msg(`Мод «${esc(r.name)}» у грі.\n` + r.steps.map(t => '• ' + esc(t)).join('\n'), 'ok');
    loadProjects(S.project.mod_id);
  } catch (e) { msg(esc(e.message), 'bad'); }
};
$('#projTest').onclick = async () => {
  const pp = S.project, mapEdits = (pp.cleared || []).length + (pp.demolished || []).length + (pp.moved || []).length;
  if (!pp.mod_id || (!pp.placements.length && !mapEdits && !hasExtras(pp)))
    return msg('Спершу додайте підвал чи бункер або змініть карту: перевірка в грі ставить гравця туди.', 'bad');
  msg('<span class="spin"></span>Збираю мод і запускаю гру з тимчасовим профілем (2–4 хв). Вікно гри з\'явиться і закриється саме.');
  try {
    const t = await api('test', {mod_id: S.project.mod_id});
    const poll = async () => {
      const s = await api('test?id=' + encodeURIComponent(t.id));
      if (s.state === 'running') return setTimeout(poll, 3000);
      if (s.state === 'error') return msg(esc(s.error), 'bad');
      const v = s.result || {};
      if (s.kind) {
        const txt = {cleared: s.ok ? `Ділянка в грі чиста: дерев довкола гравця (${2 * s.radius + 1}×${2 * s.radius + 1}) немає.` : `У грі на ділянці ще є дерева: ${s.trees}.`,
          demolished: s.ok ? 'Будинку в грі немає: довкола жодної кімнати.' : `На місці знесеного будинку гра ще бачить кімнати: ${esc(s.rooms.join(', '))}.`,
          moved: s.ok ? `Перенесений будинок у грі на місці: кімнати ${esc(s.rooms.join(', '))}.` : 'На новому місці будинку в грі не видно.',
          extras: (s.extras.lines || []).map(esc).join('\n')}[s.kind];
        msg(txt, s.ok ? 'ok' : 'bad');
        if (s.screenshot) $('#projMsg').insertAdjacentHTML('beforeend', `<img data-zoom style="width:100%;margin-top:8px" src="/file?path=${encodeURIComponent(s.screenshot)}">`);
        return;
      }
      msg((s.bunker_found ? `У грі все на місці: кімнати ${esc(s.rooms.join(', '))}.` : 'Під землею біля входу кімнат не знайдено — треба дивитися.') +
        `\nПідлога по рівнях: ${esc(v.floor_squares_by_level || '?')}` +
        (s.extras && s.extras.lines.length ? '\n' + s.extras.lines.map(esc).join('\n') : ''),
        s.bunker_found && (!s.extras || s.extras.ok) ? 'ok' : 'bad');
      if (s.screenshot) $('#projMsg').insertAdjacentHTML('beforeend', `<img data-zoom style="width:100%;margin-top:8px" src="/file?path=${encodeURIComponent(s.screenshot)}">`);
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
        $('#status').textContent = 'Проєкт змінено ззовні — оновлено'; setTimeout(status, 4000);
      }
    }
  } catch (e) { /* server busy */ }
  setTimeout(syncLoop, 1500);
}

// ------------------------------------------------------------------ first run: game, PZ Mapping Tools, tiles
const SETUP_NAMES = {game: 'Project Zomboid', tools: 'PZ Mapping Tools', tiles: 'Тайли (з файлів гри)', ini: 'Налаштування PZTools.ini'};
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
    if (!st.checks.game.ok) $('#setupStep').innerHTML = '<span style="color:var(--bad)">Гру не знайдено в бібліотеках Steam. Задайте змінну середовища PZWE_GAME_DIR і перезапустіть.</span>';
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
  modal(`<div class="dlg tour"><h3>Як почати: свій бункер за 3 кроки</h3><ol>
    <li><b>Виберіть бункер.</b> Вкладка «Каталог» → бункер чи підвал → «Розмістити» → клікніть на карті, де будуть сходи вниз.
      Зелене — можна, жовте — можна з увагою, червоне — не можна.</li>
    <li><b>Облаштуйте його</b> (за бажанням). Вкладка «Проєкт» → «Облаштувати бункер»: гра почнеться всередині, з ящиком припасів,
      а біля входу не буде зомбі. Клік на будь-яке місце карти дає ще «Схованку», «Машину», «Без зомбі навколо», «Почати гру тут».</li>
    <li><b>Покладіть у гру.</b> «Встановити в гру» → у грі «Моди» → увімкніть свій мод → створіть <b>новий</b> світ.</li>
  </ol><p class="muted">Ще можна переносити й зносити будинки, вирубувати ліс і брати будівлі з чужих модів-карт: клікніть на будинок.
    Ця підказка — кнопка «?» угорі.</p>
  <div class="row"><button class="primary" data-close="1">Зрозуміло</button></div></div>`);
  localStorage.setItem('pzwe_tour', '1');
}
$('#helpBtn').onclick = tour;
async function checkUpdate() {
  try {
    const u = await api('update');
    if (u.newer && u.url) {
      const a = $('#updateLink'); a.href = u.url; a.textContent = `Вийшла версія ${u.latest}`;
      a.title = `У вас ${u.current}. Відкриється сторінка завантаження на GitHub.`; a.classList.remove('hidden');
    }
  } catch (e) { /* offline */ }
}

// ------------------------------------------------------------------ start
(async function init() {
  addEventListener('resize', resize); resize();
  await ensureSetup();
  S.info = await api('info'); S.types = S.info.types;
  $('#legend').innerHTML = Object.entries(S.types).map(([k, t]) => `<div><i style="background:${t.color}"></i>${esc(t.label)}</div>`).join('');
  const t = await api('towns');
  $('#towns').innerHTML += t.towns.map(x => `<option data-x="${x.x}" data-y="${x.y}">${esc(x.name)}</option>`).join('');
  const b = await api('buildings'); S.buildings = b.buildings; buildBuckets();
  const W0 = S.info.size[0], H0 = S.info.size[1];
  goTo(W0 / 2, H0 / 2, Math.min(W / W0, H / H0) * 0.95);
  loop();
  await loadCatalog(); await loadProjects();
  checkWorkshopUpdates(); checkUpdate();
  if (!localStorage.getItem('pzwe_tour')) tour();
  const u = new URLSearchParams(location.search);
  if (u.get('mod')) { await openProject(u.get('mod'), !u.get('x')); tab('project'); }
  if (u.get('x')) goTo(+u.get('x'), +u.get('y'), 2);
  syncLoop();
})();
