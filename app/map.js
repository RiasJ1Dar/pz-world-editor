// A new map from nothing: the form with a picture of what comes out, its part of the «Project» tab, its ground on the map.
'use strict';
async function mapCat() { return S.mapCat || (S.mapCat = await api('map_kinds')); }
const mapFacts = m => t('nmap.info', m.size, m.size, m.cells[2] * m.cells[3]);

function renderMap() {
  const m = S.project.new_map, box = $('#projMap');
  if (!S.project.mod_id) { box.innerHTML = ''; return; }
  if (!m) { box.innerHTML = t('nmap.none'); $('#nmStart').onclick = () => mapDialog().catch(e => alert(e.message)); $('#nmPlace').onclick = () => placeDialog().catch(e => alert(e.message)); return; }
  box.innerHTML = t('nmap.item', esc(mapFacts(m)), m.alone ? '' : 'selected', m.alone ? 'selected' : '', m.zombies, m.real ? t('place.credit', esc(m.real.place || `${m.real.lat.toFixed(4)}, ${m.real.lon.toFixed(4)}`), esc(m.real.credit || '')) : '');
  $('#nmGo').onclick = mapGo;
  const put = async body => {
    msg(t('nmap.changing'));
    try { setProject((await api('map_change', {mod_id: S.project.mod_id, ...body})).project); msg(t('nmap.changed'), 'ok'); }
    catch (e) { msg(esc(e.message), 'bad'); renderMap(); }
  };
  $('#nmAlone').onchange = e => put({alone: e.target.value === '1'});
  $('#nmZombies').oninput = e => { $('#nmZombiesN').textContent = e.target.value; };
  $('#nmZombies').onchange = e => put({zombies: +e.target.value});
}
function mapGo() {
  const m = S.project.new_map, q = (S.project.spawn_points || [])[0], [x, y, w, h] = m.cells.map(v => v * 256);
  goTo(q ? q.x : x + w / 2, q ? q.y : y + h / 2, Math.max(.4, Math.min(1.5, 700 / m.size)));
}

async function mapDialog() {
  const c = await mapCat(), opts = l => l.map(q => `<option value="${q.id}">${esc(nm(q))}</option>`).join('');
  const d = document.createElement('dialog'); d.id = 'ask'; d.className = 'wide'; d.innerHTML = t('nmap.form', opts(c.bases), opts(c.looks)); document.body.append(d);
  const f = d.querySelector('form'), out = d.querySelector('.msg'), pic = d.querySelector('img'), where = d.querySelector('.where'), go = d.querySelector('.primary');
  const el = n => f.elements[n]; let n = 0, timer = 0, busy = false, ok = false;
  for (const [k, v] of Object.entries(c.defaults)) if (k !== 'alone') { if (el(k).type === 'checkbox') el(k).checked = v; else el(k).value = v; }
  const body = () => ({size: +el('size').value, base: el('base').value, look: el('look').value, seed: Math.trunc(+el('seed').value) || 0, forest: +el('forest').value,
    zombies: +el('zombies').value, river: el('river').checked, alone: el('alone').value === '1', ...(el('cx').value !== '' && el('cy').value !== '' ? {at: [+el('cx').value, +el('cy').value]} : {})});
  const show = async () => {
    const me = ++n, b = body(); out.textContent = '';
    try {
      const r = await api('map_preview', b); if (me !== n) return;
      pic.src = 'data:image/png;base64,' + r.png; go.disabled = false;
      where.textContent = t('nmap.where', r.cells[0], r.cells[1]) + (b.size >= 1024 ? ' ' + t('nmap.slow') : '');
    } catch (e) { if (me === n) { out.textContent = e.message; go.disabled = true; } }
  };
  f.oninput = () => {
    d.querySelectorAll('[data-of]').forEach(o => { o.textContent = el(o.dataset.of).value; });
    ['forest', 'river'].forEach(k => { el(k).disabled = el('base').value === 'blank'; });
    clearTimeout(timer); timer = setTimeout(show, 250);
  };
  d.querySelector('[data-dice]').onclick = () => { el('seed').value = Math.floor(Math.random() * 1e6); f.oninput(); };
  d.querySelector('[data-no]').onclick = () => d.close();
  d.oncancel = e => { if (busy) e.preventDefault(); };
  f.onsubmit = async e => {
    e.preventDefault(); if (busy) return; busy = true; clearTimeout(timer); n++;
    const b = body(); out.textContent = ''; where.innerHTML = t('nmap.making'); d.querySelectorAll('button').forEach(q => { q.disabled = true; });
    try { setProject((await api('map_new', {mod_id: S.project.mod_id, ...b})).project); ok = true; d.close(); }
    catch (er) { out.textContent = er.message; where.textContent = ''; }
    busy = false; d.querySelectorAll('button').forEach(q => { q.disabled = false; });
  };
  f.oninput(); clearTimeout(timer); show(); d.showModal();
  await new Promise(r => { d.onclose = r; }); d.remove();
  if (ok) { tab('project'); mapGo(); gone(t('nmap.made')); }
  return ok;
}

// what follows is drawn in squares of the world, in flat and 3D views alike
function inWorld(fn) {
  ctx.save();
  if (S.view === '3d') { const a = a3d(); ctx.transform(a, a / 2, -a, a / 2, W / 2 - (S.cX - S.cY) * a, H / 2 - (S.cX + S.cY) * a / 2); }
  else { const [x, y] = toScreen(0, 0); ctx.transform(S.s, 0, 0, S.s, x, y); }
  fn(); ctx.restore();
}
function drawNewMap() {
  const m = S.project.new_map; if (!m) return;
  if (!S.landCat) { landCat().then(redraw).catch(() => {}); return; }
  const [x, y, w, h] = m.cells.map(v => v * 256);
  inWorld(() => { ctx.fillStyle = landColor(m.ground); ctx.fillRect(x, y, w, h); });
}
