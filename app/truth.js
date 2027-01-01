// A real town against the real one: the outlines of its buildings over the map, the list of those that differ, corrections of one
// building (they stay when the town is made anew) and making only a part of the town anew.
'use strict';
const TRUTH_COL = {ok: '#62d98a', near: '#ffd54a', off: '#ff7a45', lost: '#ff4d6d'};
const TRUTH_KINDS = ['house', 'flats', 'shop', 'office', 'works', 'school', 'hospital', 'church', 'garages', 'shed', 'barn'];

async function renderTruth(box) {   // its part of the «Project» tab, under the map
  const mod = S.project.mod_id, m = S.project.new_map;
  if (S.truth && S.truth.mod !== mod) S.truth = null;
  if (!m || !m.real) { S.truth = null; return; }
  const T = S.truth = S.truth || {mod, on: false, rings: [], got: null, no: 0}, div = document.createElement('div');
  div.className = 'truth'; box.append(div); T.got = null;
  let a; try { a = await api('town_truth?mod_id=' + encodeURIComponent(mod)); } catch (e) { return; }
  if (S.truth !== T || !div.isConnected) return;
  T.about = a;
  if (!a.known) { div.innerHTML = m.city ? t('truth.old') : ''; T.on = false; return; }
  const waits = a.fixes.filter(f => !f.done).length, c = a.counts;
  div.innerHTML = t('truth.box', T.on ? 'checked' : '', (c.ok || 0) + (c.near || 0), (c.off || 0) + (c.lost || 0));
  $('#ttOn').onchange = e => { T.on = e.target.checked; truthLoad(); redraw(); };
  $('#ttList').onclick = () => truthList(0);
  if (a.small) return;
  div.insertAdjacentHTML('beforeend', t('truth.tools', waits) + (a.fixes.length ? `<ul class="zn">${a.fixes.map((f, i) => `<li><button type="button" class="link" data-f="${i}">${esc(f.id)}</button>${f.done ? '' : ' · ' + t('truth.waits')}</li>`).join('')}</ul>` : ''));
  $('#ttPick').onclick = () => truthTool('one'); $('#ttArea').onclick = () => truthTool('area');
  $('#ttApply').hidden = !waits; $('#ttApply').onclick = () => truthRenew(null);
  div.querySelectorAll('[data-f]').forEach(b => { b.onclick = () => truthCard(a.fixes[b.dataset.f].id, true); });
}

function truthTool(what) {
  stopPlacing(); if (S.view === '3d') setView('terrain');
  const T = S.truth; T.tool = what; T.a = T.rect = null; if (what === 'one' && !T.on) { T.on = true; const q = $('#ttOn'); if (q) q.checked = true; }
  cv.classList.add('placing'); if (S.s < .25) S.s = .4;
  $('#placingName').textContent = t(what === 'one' ? 'truth.pick' : 'truth.area');
  $('#placingHint').textContent = t(what === 'one' ? 'truth.pickHint' : 'dist.click'); $('#placing').classList.remove('hidden'); redraw();
}
function truthOff() { const T = S.truth; if (T) { T.tool = T.a = T.rect = T.one = null; } }   // stopPlacing() calls it

async function truthClick(X, Y) {
  const T = S.truth;
  if (T.tool === 'one') {
    try { const q = await api(`town_house?mod_id=${encodeURIComponent(T.mod)}&x=${X}&y=${Y}`); if (q.house) truthCard(q.house.id, false, q.house); else $('#placingHint').textContent = t('truth.none'); }
    catch (e) { $('#placingHint').textContent = e.message; }
    return;
  }
  if (!T.a) { T.a = [X, Y]; $('#placingHint').textContent = t('map.pickOppositeCorner'); return redraw(); }
  const r = dragRect(T.a, [X, Y]); stopPlacing(); truthRenew(r);
}
function truthRenew(area) {
  if (confirm(t(area ? 'truth.askArea' : 'truth.askFixes'))) jobStart('quarter', {area, agree: true}).catch(e => msg(esc(e.message), 'bad'));
}

const truthSays = q => t('truth.is.' + q.state, q.far, q.like);
async function truthCard(id, go, q) {
  const T = S.truth;
  try { q = q || (await api(`town_house?mod_id=${encodeURIComponent(T.mod)}&id=${encodeURIComponent(id)}`)).house; } catch (e) { return msg(esc(e.message), 'bad'); }
  stopPlacing(); T.one = q; if (S.view === '3d') setView('terrain');
  const fix = q.fix || {}, box = $('#check'), opt = (v, text, now) => `<option value="${v}" ${v === (now || '') ? 'selected' : ''}>${esc(text)}</option>`;
  box.classList.remove('hidden');
  box.innerHTML = t('truth.card', esc(q.id), esc(truthSays(q)), q.houses ? t('truth.now', q.floors || 1) : '', `https://www.openstreetmap.org/${encodeURI(q.id)}`) + (T.about && T.about.small ? t('truth.smallForm') : t('truth.form',
    opt('', t('truth.asIs'), fix.kind) + TRUTH_KINDS.map(k => opt(k, t('truth.kind.' + k), fix.kind)).join(''), fix.floors || '', q.floors || 1,
    opt('', t('truth.asIs'), fix.front) + ['n', 'e', 's', 'w'].map(k => opt(k, t('truth.side.' + k), fix.front)).join(''), fix.gone ? 'checked' : ''));
  if (!/^(way|relation)\/\d+$/.test(q.id)) { const a = box.querySelector('a'); if (a) a.remove(); }
  $('#ttBack').onclick = () => truthList(T.offset || 0); $('#ttClose').onclick = stopPlacing;
  if (go) {   // the building in the middle of what the card leaves free
    const low = Math.min(H * .7, box.offsetTop + box.offsetHeight), s = Math.max(.8, Math.min(4, Math.min(W, H - low) * .7 / Math.max(q.box[2], q.box[3])));
    goTo(q.x, q.y - low / 2 / s, s);
  }
  redraw();
  const f = $('#ttForm'); if (!f) return;
  const el = n => f.elements[n], save = async (fix, renew) => {
    try { const r = await api('town_fix', {mod_id: T.mod, id: q.id, fix}); stopPlacing(); setProject(r.project); msg(t(fix ? 'truth.saved' : 'truth.taken'), 'ok'); if (renew) truthRenew(null); }
    catch (e) { $('#ttState').textContent = e.message; }
  };
  const read = () => el('gone').checked ? {gone: true} : {kind: el('kind').value || null, floors: +el('floors').value || null, front: el('front').value || null};
  const fit = () => ['kind', 'floors', 'front'].forEach(n => { el(n).disabled = el('gone').checked; }); el('gone').onchange = fit; fit();
  f.onsubmit = e => { e.preventDefault(); const v = read(); save(Object.values(v).some(Boolean) ? v : null, e.submitter && e.submitter.name === 'now'); };
  const back = $('#ttUndo'); back.hidden = !q.fix; back.onclick = () => save(null);
}

async function truthList(offset) {
  const T = S.truth, box = $('#check'), n = 30; if (!T) return;
  let r; try { r = await api(`town_doubts?mod_id=${encodeURIComponent(T.mod)}&offset=${offset}&count=${n}&what=${T.what || ''}`); } catch (e) { return msg(esc(e.message), 'bad'); }
  stopPlacing(); T.offset = offset; box.classList.remove('hidden');
  box.innerHTML = t('truth.list', r.all, ['', 'lost', 'off', 'near'].map(k => `<option value="${k}" ${k === (T.what || '') ? 'selected' : ''}>${esc(t('truth.what.' + (k || 'all')))}</option>`).join('')) +
    `<ul class="zn tall">${r.rows.map(q => `<li><button type="button" class="link" data-id="${esc(q.id)}"><i class="chip" style="background:${TRUTH_COL[q.state]}"></i>${q.x}, ${q.y}</button> · ${esc(truthSays(q))}${q.fix ? ' · ' + t('truth.fixed') : ''}</li>`).join('')}</ul>
    <div class="row"><button type="button" id="ttPrev" ${offset ? '' : 'disabled'}>‹</button><span class="note">${r.all ? offset + 1 : 0}–${Math.min(offset + n, r.all)} / ${r.all}</span><button type="button" id="ttNext" ${offset + n < r.all ? '' : 'disabled'}>›</button><button type="button" id="ttClose">${t('truth.close')}</button></div>`;
  $('#ttPrev').setAttribute('aria-label', t('truth.prev')); $('#ttNext').setAttribute('aria-label', t('truth.next'));
  $('#ttWhat').onchange = e => { T.what = e.target.value; truthList(0); };
  $('#ttPrev').onclick = () => truthList(Math.max(0, offset - n)); $('#ttNext').onclick = () => truthList(offset + n); $('#ttClose').onclick = stopPlacing;
  box.querySelectorAll('[data-id]').forEach(b => { b.onclick = () => truthCard(b.dataset.id, true); });
}

async function truthLoad() {   // the outlines round what the window shows, asked once for each place
  const T = S.truth; if (!T || !T.on || T.busy || S.s < .12) return;
  const [a, b, c, d] = visibleBox(), g = T.got;
  if (g && a >= g[0] && b >= g[1] && c <= g[2] && d <= g[3]) return;
  const mx = (c - a) / 3, my = (d - b) / 3, want = [a - mx, b - my, c + mx, d + my].map(Math.round); T.busy = true;
  try {
    const r = await api(`town_rings?mod_id=${encodeURIComponent(T.mod)}&area=${[want[0], want[1], want[2] - want[0], want[3] - want[1]].join(',')}`);
    T.rings = r.rings; T.got = r.more ? [a, b, c, d] : want;
  } catch (e) { T.got = want; T.rings = []; }
  T.busy = false; if (S.truth === T) redraw();
}
function drawTruth() {
  const T = S.truth; if (!T || S.view === '3d') return;
  if (T.on && S.s >= .12) {
    truthLoad(); ctx.lineJoin = 'round';
    for (const [id, state, p] of T.rings) {
      ctx.beginPath();
      for (let i = 0; i < p.length; i += 2) { const [x, y] = toScreen(p[i], p[i + 1]); i ? ctx.lineTo(x, y) : ctx.moveTo(x, y); }
      ctx.closePath(); ctx.lineWidth = 3.5; ctx.strokeStyle = 'rgba(0,0,0,.55)'; ctx.stroke(); ctx.lineWidth = 1.6; ctx.strokeStyle = TRUTH_COL[state]; ctx.stroke();
    }
  }
  const box = T.one && T.one.box || T.a && S.mouse && dragRect(T.a, S.mouse);
  if (box) { rectPath(...box); ctx.lineWidth = 2; ctx.strokeStyle = '#fff'; ctx.setLineDash([6, 4]); ctx.stroke(); ctx.setLineDash([]); }
}
