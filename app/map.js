// A new map from nothing: the form with a picture of what comes out, its part of the «Project» tab, its ground on the map.
'use strict';
async function mapCat() { return S.mapCat || (S.mapCat = await api('map_kinds')); }
const mapFacts = m => t('nmap.info', m.cells[2] * 256, m.cells[3] * 256, m.shape ? m.shape.join('').split('1').length - 1 : m.cells[2] * m.cells[3]);

function renderMap() {
  const m = S.project.new_map, box = $('#projMap');
  if (!S.project.mod_id) { box.innerHTML = ''; return; }
  if (S.job && S.job.running && S.job.mod_id === S.project.mod_id) {
    if (!box.querySelector('.jobsay')) { box.innerHTML = t('job.title', esc(S.job.place || S.project.name || S.job.mod_id)) + '<div class="job"></div>'; jobWatch(box.querySelector('.job'), S.job); }
    return;
  }
  if (!m) { box.innerHTML = t('nmap.none'); $('#nmStart').onclick = () => mapDialog().catch(e => alert(e.message)); $('#nmPlace').onclick = () => placeDialog().catch(e => alert(e.message)); return; }
  box.innerHTML = t('nmap.item', esc(mapFacts(m)), m.alone ? '' : 'selected', m.alone ? 'selected' : '', m.zombies, m.real ? t('place.credit', esc(m.real.place || `${m.real.lat.toFixed(4)}, ${m.real.lon.toFixed(4)}`), esc(m.real.credit || '')) : '');
  $('#nmGo').onclick = mapGo;
  $('#nmGo').insertAdjacentHTML('afterend', `<button id="nmView">${t('nmap.view')}</button>`);
  $('#nmView').onclick = () => jobStart('view', {}).catch(e => msg(esc(e.message), 'bad'));
  $('#nmView').insertAdjacentHTML('afterend', `<button id="nmPart" title="${esc(t('nmap.partHint'))}">${t('nmap.part')}</button>`);
  $('#nmPart').onclick = () => {  // the middle of what the window shows, three cells across at most
    const [a, b, c, d] = visibleBox(), w = Math.min(512, c - a), h = Math.min(512, d - b);
    jobStart('view', {area: [(a + c - w) / 2, (b + d - h) / 2, w, h].map(Math.round)}).catch(e => msg(esc(e.message), 'bad'));
  };
  $('#nmPart').insertAdjacentHTML('afterend', `<button id="nmTour" title="${esc(t('tour.hint'))}">${t('tour.button')}</button>`);
  $('#nmTour').onclick = async () => {
    if (S.testing) return tab('project');  // its progress and the button that stops it are there
    const mod = S.project.mod_id;
    try { const job = await api('tour', {mod_id: mod}); testFollow(job.id, mod, 0, true); tab('project'); } catch (e) { msg(esc(e.message), 'bad'); }
  };
  if (m.city && m.real) {
    $('#nmPart').insertAdjacentHTML('afterend', `<button id="nmAgain" title="${esc(t('nmap.againHint'))}">${t('nmap.again')}</button>`);
    $('#nmAgain').onclick = () => { if (confirm(t('nmap.againAsk'))) jobStart('again', {agree: true}).catch(e => msg(esc(e.message), 'bad')); };
  }
  const sel = $('#nmAlone'); sel.add(new Option(t('nmap.over'), '2')); if (m.over) sel.value = '2';
  mapPlaces(m, box, sel); renderTruth(box);
  if (S.project.city_left) {
    box.insertAdjacentHTML('beforeend', t('job.unfinished', S.project.city_left));
    $('#nmMore').onclick = () => jobStart('continue', {}).catch(e => msg(esc(e.message), 'bad'));
  }
  const put = async body => {
    msg(t('nmap.changing'));
    try { setProject((await api('map_change', {mod_id: S.project.mod_id, ...body})).project); msg(t('nmap.changed'), 'ok'); }
    catch (e) { msg(esc(e.message), 'bad'); renderMap(); }
  };
  sel.onchange = () => { if (sel.value === '2') mapPlaces(m, box, sel); else put({where: sel.value === '1' ? 'alone' : 'beside'}); };
  box.onclick = e => { const b = e.target.closest('[data-where]'); if (b) put({where: b.dataset.where || $('#nmOver').value}); };
  $('#nmZombies').oninput = e => { $('#nmZombiesN').textContent = e.target.value; };
  $('#nmZombies').onchange = e => put({zombies: +e.target.value});
}
// The towns whose place the map can take, and what is wrong with the place it has now
async function mapPlaces(m, box, sel) {
  const id = S.project.mod_id, r = await api('map_ways?mod_id=' + encodeURIComponent(id)).catch(() => null);
  if (!r || id !== S.project.mod_id || S.project.new_map !== m || !sel.isConnected) return;
  box.querySelectorAll('.places').forEach(q => q.remove());
  const div = document.createElement('div'); div.className = 'places';
  if (r.problem) {
    const w = r.problem.ways;
    div.innerHTML = `<div class="msg bad">${r.problem.kind === 'maps' ? t('way.onmaps', r.problem.maps.map(esc).join(', ')) : t('way.ongame')}<ul>${wayLines(w).map(v => `<li>${v}</li>`).join('')}</ul></div><div class="row">` +
      (w.beside.at ? `<button data-where="beside">${t('way.takebeside')}</button>` : '') + (w.instead ? `<button data-where="${esc(w.instead.id)}">${t('way.takeinstead', esc(townName(w.instead)))}</button>` : '') + `<button data-where="alone">${t('way.takealone')}</button></div>`;
  }
  if (sel.value === '2') {
    const now = m.over || (r.ways.instead || {}).id;
    div.innerHTML += `<label>${t('way.which')}<select id="nmOver">${r.towns.map(q => `<option value="${esc(q.id)}" ${q.id === now ? 'selected' : ''}>${esc(townName(q))} — ${t('est.lost', q.houses)}</option>`).join('')}</select></label><div class="row"><button data-where="">${t('way.put')}</button></div>`;
  }
  if (!m.alone) div.innerHTML += `<div class="note">${t('link.note')}</div><div class="row"><select id="nmSort" aria-label="${t('link.sort')}">${['', 'village', 'town', 'city'].map(k => `<option value="${k}">${t('link.sort_' + (k || 'auto'))}</option>`).join('')}</select><button data-link="1">${t((S.project.lines || []).some(q => q.group === 'link') ? 'link.again' : 'link.lay')}</button>${(S.project.lines || []).some(q => q.group === 'link') ? `<button data-link="0">${t('link.off')}</button>` : ''}</div>`;
  sel.closest('label').after(div);
  div.querySelectorAll('[data-link]').forEach(b => { b.onclick = async () => {
    const on = b.dataset.link === '1'; if (on && (S.project.lines || []).some(q => q.group === 'link') && !confirm(t('link.askAgain'))) return;
    div.querySelectorAll('button').forEach(v => { v.disabled = true; }); msg(t('link.busy'));
    try { const q = await api('map_link', {mod_id: id, road: on, wires: on, sort: div.querySelector('#nmSort').value}), r = q.result.changed; setProject(q.project); loadProjects(id); tab('project'); msg(on ? r.road ? t(r.over ? 'link.joined' : 'link.done', r.road, r.wires) : t('link.none') : t('link.gone'), 'ok'); }
    catch (e) { msg(esc(e.message), 'bad'); mapPlaces(m, box, sel); }
  }; });
}
// The whole map as the game shows it, drawn from its files: drag to move, the wheel or the buttons to come closer
function mapView(id, size, part) {
  const d = document.createElement('dialog'), url = `city_view/${encodeURIComponent(id)}?part=${part ? 1 : 0}&t=${Date.now()}`; d.className = 'cityview';
  d.innerHTML = `<div class="row"><b>${t('nmap.view')}</b><span class="grow"></span><button data-z="0.8" aria-label="${t('nmap.farther')}">−</button><button data-z="1.25" aria-label="${t('nmap.closer')}">+</button><a class="button" href="${url}" download="${esc(id)}.jpg">${t('nmap.save')}</a><button data-x>${t('nmap.close')}</button></div><div class="cvbox" tabindex="0"><img alt="${t('nmap.view')}" src="${url}" draggable="false"></div>`;
  document.body.append(d); d.showModal();
  const box = d.querySelector('.cvbox'), im = d.querySelector('img'); let z = Math.min(box.clientWidth / size[0], box.clientHeight / size[1]), drag = null;
  const put = (k, x = box.clientWidth / 2, y = box.clientHeight / 2) => {
    const old = z; z = Math.max(.03, Math.min(2, z * k)); const u = (box.scrollLeft + x) / old, v = (box.scrollTop + y) / old;
    im.style.width = size[0] * z + 'px'; box.scrollLeft = u * z - x; box.scrollTop = v * z - y;
  };
  put(1);
  box.onwheel = e => { e.preventDefault(); const r = box.getBoundingClientRect(); put(e.deltaY < 0 ? 1.25 : .8, e.clientX - r.left, e.clientY - r.top); };
  box.onpointerdown = e => { box.setPointerCapture(e.pointerId); drag = [e.clientX + box.scrollLeft, e.clientY + box.scrollTop]; };
  box.onpointermove = e => { if (drag) { box.scrollLeft = drag[0] - e.clientX; box.scrollTop = drag[1] - e.clientY; } };
  box.onpointerup = box.onpointercancel = () => { drag = null; };
  d.querySelectorAll('[data-z]').forEach(b => { b.onclick = () => put(+b.dataset.z); });
  d.querySelector('[data-x]').onclick = () => d.close(); d.onclose = () => d.remove();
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
  inWorld(() => { ctx.fillStyle = landColor(m.ground); (m.road || []).forEach(([i, j]) => ctx.fillRect(i * 256, j * 256, 256, 256)); if (m.shape) m.shape.forEach((r, j) => [...r].forEach((v, i) => { if (v === '1') ctx.fillRect(x + i * 256, y + j * 256, 256, 256); })); else ctx.fillRect(x, y, w, h); });
  if (!m.city) return;   // a town made in parts: its picture comes in squares, as the game's map does
  const L = Math.max(0, Math.min(4, Math.floor(Math.log2(1 / S.s)))), T = 256 << L, box = visibleBox(), from = `city_tile/${encodeURIComponent(S.project.mod_id)}/${m.city}`;
  inWorld(() => {
    ctx.imageSmoothingEnabled = S.s < 1;
    for (let i = Math.max(0, Math.floor((box[0] - x) / T)); i * T < Math.min(w, box[2] - x); i++) for (let j = Math.max(0, Math.floor((box[1] - y) / T)); j * T < Math.min(h, box[3] - y); j++) {
      const q = tile(L, i, j, from); if (q.ok) ctx.drawImage(q, x + i * T, y + j * T, q.naturalWidth << L, q.naturalHeight << L);
    }
  });
}
