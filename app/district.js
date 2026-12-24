// Districts: houses of the game along the streets of an area. The form with the houses shown on the map before they are put.
'use strict';
const DIST_COL = {home: '#7fc4ff', shop: '#ffc861', food: '#ff9f6b', office: '#b79cff', services: '#b79cff', industry: '#c0b49a', farm: '#b8d86b'};
async function distCat() { return S.distCat || (S.distCat = await api('district_kinds')); }

async function startDistrict(id) {
  if (!(await ensureProject())) return;
  const c = await distCat(); await landCat(); await linesCat(); stopPlacing();
  if (S.view === '3d') setView('terrain');
  const old = id && S.project.districts.find(d => d.id === id);
  S.dist = {kw: structuredClone(old ? old.rules : S.distLast || c.defaults), rect: old ? old.rect : null, replace: id || null, no: 0};
  cv.classList.add('placing');
  if (old) { distGo(old); distForm(); distPlan(); return; }
  if (S.s < .4) S.s = .6;
  distPick();
}
function distPick() {
  const D = S.dist; D.a = D.plan = null; $('#check').classList.add('hidden');
  $('#placingName').textContent = t('dist.title'); $('#placingHint').textContent = t('dist.click'); $('#placing').classList.remove('hidden'); redraw();
}
const distGo = d => goTo(d.rect[0] + d.rect[2] / 2, d.rect[1] + d.rect[3] / 2, Math.max(.5, Math.min(3, Math.min(W, H) * .8 / Math.max(d.rect[2], d.rect[3]))));
function distClick(X, Y) {
  const D = S.dist; if (D.busy || D.rect && $('#placing').classList.contains('hidden')) return;
  if (!D.a) { D.a = [X, Y]; D.rect = null; $('#placingHint').textContent = t('map.pickOppositeCorner'); return redraw(); }
  const r = dragRect(D.a, [X, Y]), most = S.distCat.area_max;
  if (Math.min(r[2], r[3]) < 20 || Math.max(r[2], r[3]) > most) { $('#placingHint').textContent = t('dist.size', most); return; }
  D.rect = r; D.a = null; $('#placing').classList.add('hidden'); distForm(); distPlan();
}
function distForm() {
  const D = S.dist, k = D.kw, box = $('#check'); box.classList.remove('hidden');
  box.innerHTML = t('dist.form', S.distCat.uses.map(u => `<option value="${u.id}" ${u.id === k.use ? 'selected' : ''}>${esc(nm(u))}</option>`).join(''),
    k.density, k.setback, k.floors[0], k.floors[1], k.fences ? 'checked' : '', k.drives ? 'checked' : '', k.trees ? 'checked' : '', k.seed, esc(t(D.replace ? 'dist.again' : 'dist.put')));
  const f = $('#dsForm'), el = n => f.elements[n]; let timer = 0;
  const fit = () => f.querySelectorAll('.nocamp').forEach(q => q.classList.toggle('hidden', el('use').value === 'camp'));
  fit();
  const read = () => {
    const lo = +el('lo').value || 1, hi = Math.max(lo, +el('hi').value || lo);
    D.kw = {use: el('use').value, density: +el('density').value, setback: +el('setback').value, floors: [lo, hi], fences: el('fences').checked,
      drives: el('drives').checked, trees: el('trees').checked, seed: Math.trunc(+el('seed').value) || 0};
  };
  f.oninput = () => {
    f.querySelectorAll('[data-of]').forEach(o => { o.textContent = el(o.dataset.of).value; });
    fit(); read(); $('#dsDo').disabled = true; clearTimeout(timer); timer = setTimeout(() => S.dist === D && distPlan(), 350);
  };
  f.onsubmit = e => { e.preventDefault(); if (!$('#dsDo').disabled) distPut(); };
  $('#dsDice').onclick = () => { el('seed').value = Math.floor(Math.random() * 1e6); f.oninput(); };
  $('#dsArea').onclick = distPick; $('#dsCancel').onclick = stopPlacing;
}
async function distPlan() {
  const D = S.dist, no = ++D.no; $('#dsDo').disabled = true; $('#dsState').textContent = t('dist.looking');
  try {
    const r = await api('district_plan', {mod_id: S.project.mod_id, rect: D.rect, replace: D.replace, ...D.kw});
    if (S.dist !== D || D.no !== no) return;
    D.plan = r; const by = {}; r.houses.forEach(h => { by[h.type] = (by[h.type] || 0) + 1; });
    const types = Object.entries(by).sort((a, b) => b[1] - a[1]).map(([k, n]) => `<i class="chip" style="background:${DIST_COL[k] || '#ccc'}"></i>${esc((S.types[k] || {}).label || k)}: ${n}`).join(' · ');
    $('#dsState').innerHTML = (r.houses.length ? `<b>${esc(t('dist.count', r.houses.length))}</b><br>${types}` : '') + `<ul class="zn">${r.warnings.map(w => `<li class="warn">${esc(w)}</li>`).join('')}</ul>`;
    $('#dsDo').disabled = !r.houses.length;
  } catch (e) { if (S.dist === D && D.no === no) { D.plan = null; $('#dsState').innerHTML = `<span class="msg bad">${esc(e.message)}</span>`; } }
  redraw();
}
async function distPut() {
  const D = S.dist; D.busy = true; $('#dsState').textContent = t('dist.putting');
  $$('#check input, #check select, #check button').forEach(b => { b.disabled = true; });
  try {
    const r = await api('district_put', {mod_id: S.project.mod_id, rect: D.rect, replace: D.replace, ...D.kw}), n = r.result.changed.houses;
    S.distLast = D.kw; if (S.dist === D) stopPlacing();
    setProject(r.project); loadProjects(S.project.mod_id); tab('project'); msg(t('dist.done', n) + ' ' + t('line.newWorld'), 'ok');
  } catch (e) {
    if (S.dist !== D) return alert(e.message);
    D.busy = false; distForm(); $('#dsState').innerHTML = `<span class="msg bad">${esc(e.message)}</span>`;
  }
}

function drawDistrict() {
  const D = S.dist; if (!D) return;
  const r = D.rect || D.a && S.mouse && dragRect(D.a, S.mouse), most = S.distCat.area_max;
  if (r) {
    const bad = Math.min(r[2], r[3]) < 20 || Math.max(r[2], r[3]) > most;
    rectPath(...r); ctx.lineWidth = 2; ctx.strokeStyle = bad ? '#e8534a' : '#fff'; ctx.setLineDash([6, 4]); ctx.stroke(); ctx.setLineDash([]);
    if (!D.rect) { const [x, y] = toScreen(r[0] + r[2], r[1] + r[3]); mapLabel(`${r[2]} × ${r[3]}`, x + 6, y + 4, bad ? '#e8534a' : '#fff'); }
  }
  if (!D.plan) return;
  D.plan.lines.forEach(q => drawLine(q, true));
  for (const h of D.plan.houses) {
    const [x, y, w, d] = h.bbox, front = {n: [x, y, w, 1], s: [x, y + d - 1, w, 1], w: [x, y, 1, d], e: [x + w - 1, y, 1, d]}[h.side];
    rectPath(x, y, w, d); ctx.fillStyle = DIST_COL[h.type] || '#ccc'; ctx.globalAlpha = .85; ctx.fill();
    ctx.globalAlpha = 1; ctx.lineWidth = 1; ctx.strokeStyle = '#10202c'; ctx.stroke();
    if (S.s > 1) { rectPath(...front); ctx.fillStyle = '#10202c'; ctx.fill(); }   // the side with the front door
  }
}

function renderDistricts() {
  const ds = S.project.districts || [], c = S.distCat, box = $('#projDist');
  if (!S.project.mod_id) { box.innerHTML = ''; return; }
  if (ds.length && !c) { distCat().then(renderDistricts).catch(() => {}); return; }
  box.innerHTML = t('dist.head', ds.length, ds.map((d, i) => t('dist.item', esc(d.id), i + 1, esc(d.real ? t('place.houses') : nm(c.uses.find(u => u.id === d.rules.use))), esc(t('dist.count', d.houses)), d.rect[2], d.rect[3], d.real ? 'hidden' : '')).join(''));
  $('#dsStart').onclick = () => startDistrict().catch(e => alert(e.message));
  $$('#projDist [data-act]').forEach(b => b.onclick = () => {
    const id = b.closest('[data-ds]').dataset.ds, d = ds.find(q => q.id === id);
    if (b.dataset.act === 'go') { stopPlacing(); if (S.view === '3d') setView('terrain'); distGo(d); }
    if (b.dataset.act === 'again') startDistrict(id).catch(e => alert(e.message));
    if (b.dataset.act === 'del') { stopPlacing(); takeOut('district_remove', {mod_id: S.project.mod_id, id}); }
  });
}
