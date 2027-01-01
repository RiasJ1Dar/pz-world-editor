// A new map of a real place: search, a map of OpenStreetMap under a frame, a look at the result. The internet only after a yes.
'use strict';
const OSM_CREDIT = '<a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">© OpenStreetMap contributors</a>';

// a small map to drag under a frame that stays in the middle; at = {lat, lon, z}
function placeMap(cv, at, look) {
  const tiles = new Map(), N = 256; let queued = false, drag = null;
  const px = () => { const n = N * 2 ** at.z, s = Math.sin(at.lat * Math.PI / 180); return [(at.lon + 180) / 360 * n, (.5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI)) * n]; };
  const put = (x, y) => { const n = N * 2 ** at.z; at.lon = Math.max(-178, Math.min(178, x / n * 360 - 180)); at.lat = Math.max(-83, Math.min(83, Math.atan(Math.sinh(Math.PI * (1 - 2 * y / n))) * 180 / Math.PI)); };
  const metre = () => N * 2 ** at.z / (40075017 * Math.cos(at.lat * Math.PI / 180)); // pixels in a metre
  const draw = () => {
    queued = false; if (!cv.isConnected) return;
    const w = cv.clientWidth, h = cv.clientHeight, k = devicePixelRatio || 1, c = cv.getContext('2d'), css = getComputedStyle(document.documentElement);
    if (cv.width !== Math.round(w * k)) cv.width = Math.round(w * k);
    if (cv.height !== Math.round(h * k)) cv.height = Math.round(h * k);
    c.setTransform(k, 0, 0, k, 0, 0); c.fillStyle = css.getPropertyValue('--bg'); c.fillRect(0, 0, w, h);
    const o = look(), [cx, cy] = px(), x0 = cx - w / 2, y0 = cy - h / 2, top = 2 ** at.z;
    if (o.net) for (let x = Math.floor(x0 / N); x * N < x0 + w; x++) for (let y = Math.floor(y0 / N); y * N < y0 + h; y++) {
      if (x < 0 || y < 0 || x >= top || y >= top) continue;
      const id = `${at.z}/${x}/${y}`; let im = tiles.get(id);
      if (!im) { im = new Image(); im.onload = ask; im.onerror = () => { im.bad = true; }; im.src = `place_tile/${id}.png?agree=1`; tiles.set(id, im); }
      if (im.complete && im.naturalWidth) c.drawImage(im, x * N - x0, y * N - y0);
    }
    else { c.fillStyle = css.getPropertyValue('--muted'); c.font = '13px system-ui, sans-serif'; c.textAlign = 'center'; c.fillText(t('place.off'), w / 2, 24, w - 110); }
    const line = o.border && o.border.map(([lon, lat]) => { const n = N * 2 ** at.z, k = Math.sin(lat * Math.PI / 180); return [(lon + 180) / 360 * n - x0, (.5 - Math.log((1 + k) / (1 - k)) / (4 * Math.PI)) * n - y0]; });
    if (line) { c.beginPath(); line.forEach(p => c.lineTo(...p)); c.closePath(); c.fillStyle = '#ffb02e22'; c.fill(); c.lineJoin = 'round'; c.lineWidth = 5; c.strokeStyle = '#000a'; c.stroke(); c.lineWidth = 2.5; c.strokeStyle = '#ffb02e'; c.stroke(); }
    const s = o.side * metre(); if (o.bare) return;
    c.save(); c.translate(w / 2, h / 2); c.rotate(-(o.turn || 0) * Math.PI / 180);
    c.lineWidth = 5; c.strokeStyle = '#000a'; c.strokeRect(-s / 2, -s / 2, s, s); c.lineWidth = 2.5; c.strokeStyle = '#ffb02e'; c.strokeRect(-s / 2, -s / 2, s, s); c.restore();
  };
  const ask = () => { if (!queued) { queued = true; requestAnimationFrame(draw); } };
  const zoom = d => { at.z = Math.max(2, Math.min(18, at.z + d)); ask(); };
  cv.onpointerdown = e => { if (look().still) return; cv.setPointerCapture(e.pointerId); drag = [e.clientX, e.clientY, ...px()]; };
  cv.onpointermove = e => { if (!drag) return; put(drag[2] - e.clientX + drag[0], drag[3] - e.clientY + drag[1]); cv.dispatchEvent(new Event('moved')); ask(); };
  cv.onpointerup = cv.onpointercancel = () => { drag = null; };
  cv.onwheel = e => { e.preventDefault(); zoom(e.deltaY < 0 ? 1 : -1); };
  cv.onkeydown = e => {
    const d = {ArrowLeft: [-40, 0], ArrowRight: [40, 0], ArrowUp: [0, -40], ArrowDown: [0, 40]}[e.key];
    if (d && look().still) return; if (d) { const [x, y] = px(); put(x + d[0], y + d[1]); cv.dispatchEvent(new Event('moved')); ask(); } else if (e.key === '+' || e.key === '=') zoom(1); else if (e.key === '-') zoom(-1); else return;
    e.preventDefault();
  };
  const fit = side => { at.z = 18; while (at.z > 2 && side * metre() > Math.min(cv.clientWidth, cv.clientHeight) * .7) at.z--; ask(); };
  return {ask, zoom, fit};
}

// long work in the background (pzwe/jobs.py): what it does now, how much is left, a button to stop it. Ends with the last status.
const clock = s => s < 90 ? t('job.sec', Math.max(1, Math.round(s / 5) * 5)) : s < 5400 ? t('job.min', Math.round(s / 60)) : t('job.hour', (s / 3600).toFixed(1));
async function jobWatch(box, q) {
  box.innerHTML = t('job.box'); box.hidden = false;
  const say = box.querySelector('.jobsay'), bar = box.querySelector('progress'), stop = box.querySelector('[data-stop]');
  stop.onclick = () => { stop.disabled = true; say.textContent = t('job.stopping'); api('job_stop', {}).catch(() => {}); };
  while (q.running && box.isConnected) {
    if (q.all) { bar.max = q.all; bar.value = q.done; } else bar.removeAttribute('value');
    if (!stop.disabled) say.textContent = [q.stage ? t('job.' + q.stage) : t('job.wait'), q.all ? `${q.done} / ${q.all}` : '', q.left ? t('job.left', clock(q.left)) : ''].filter(Boolean).join(' · ');
    await new Promise(r => setTimeout(r, 700)); q = await api('job').catch(() => q);
  }
  return q;
}
// a map that is being made: shown in the «Project» tab, whatever else is open
async function jobFollow(q) {
  if (S.job) return; S.job = q; renderMap();
  while (S.job.running) { await new Promise(r => setTimeout(r, 1000)); S.job = await api('job').catch(() => S.job); }
  q = S.job; S.job = null;
  const c = q.result && q.result.result && q.result.result.changed, link = c && c.link;
  if (!q.failed && q.name !== 'view') S.placeForm = null;
  if (q.mod_id !== S.project.mod_id) { renderMap(); msg(q.failed ? t('job.elsebad', esc(q.place || q.mod_id), esc(q.failed)) : t('job.elsedone', esc(q.place || q.mod_id)), q.failed ? 'bad' : 'ok'); return; }
  try { setProject(await api('project?mod_id=' + encodeURIComponent(q.mod_id))); } catch (e) { renderMap(); }
  if (q.failed) msg(esc(q.failed), 'bad'); else if (q.name === 'view') mapView(q.mod_id, q.result.size, q.result.part); else { if (q.name !== 'quarter') mapGo(); gone([t('nmap.made'), ...(c && c.notes || []).map(esc), link && !link.road && !link.over ? t('link.none') : ''].filter(Boolean).join('<br>')); }
}
async function jobStart(what, body) { jobFollow(await api('place_start', {what, mod_id: S.project.mod_id, ...body})); }

// How a map of this size can be added to the world as it is now (worldroom.ways): beside the game's map, instead of a town, by itself
const townName = q => LANG === 'en' ? q.name_en : q.name;
function wayLines(w) {
  const b = w.beside, own = b.own.length ? b.own.map(esc).join(', ') : '';
  return [b.at ? t(own ? 'way.withown' : 'way.beside', own) : t('way.no', b.biggest * 256) + (own ? ' ' + t('way.taken', own) : ''),
    w.instead ? t('way.instead', esc(townName(w.instead)), w.instead.houses) : t('way.noinstead'), t('way.alone')];
}
async function waySamples(box) {
  if (box.dataset.ready) return; box.dataset.ready = '1'; box.textContent = t('way.counting');
  try {
    const r = await api('map_ways?mod_id=' + encodeURIComponent(S.project.mod_id || ''));
    box.innerHTML = r.samples.map(q => `<div class="mt8"><b>${esc(townName(q))}</b> (${q.size} × ${q.size})<ul>${wayLines(q).map(v => `<li>${v}</li>`).join('')}</ul></div>`).join('');
  } catch (e) { box.textContent = e.message; box.dataset.ready = ''; }
}
function borderCells(ring, size, scale) { // how many cells of 256 squares the border of a town takes
  const xs = ring.map(p => p[0]), ys = ring.map(p => p[1]), w = Math.min(...xs), n = Math.max(...ys), k = 111320 / scale, c = Math.cos(n * Math.PI / 180);
  const at = ring.map(p => [(p[0] - w) * k * c + 32, (n - p[1]) * k + 32]), got = new Set(), m = size / 256;
  for (let y = 32; y < size; y += 64) {
    const cut = [];
    at.forEach((a, i) => { const b = at[(i + 1) % at.length]; if (a[1] > y !== b[1] > y) cut.push(a[0] + (y - a[1]) * (b[0] - a[0]) / (b[1] - a[1])); });
    cut.sort((a, b) => a - b);
    for (let i = 0; i + 1 < cut.length; i += 2) for (let x = Math.floor(cut[i] / 256); x <= cut[i + 1] / 256; x++) got.add(x + m * Math.floor(y / 256));
  }
  return got.size;
}

async function placeDialog() {
  const c = await mapCat(), d = document.createElement('dialog'); d.id = 'ask'; d.className = 'wide place';
  d.innerHTML = t('place.form', c.looks.map(q => `<option value="${q.id}">${esc(nm(q))}</option>`).join(''), OSM_CREDIT); document.body.append(d);
  const f = d.querySelector('form'), el = n => f.elements[n], out = d.querySelector('.msg'), say = d.querySelector('.where'), pic = d.querySelector('img'), go = d.querySelector('.primary');
  const cv = d.querySelector('canvas'), list = d.querySelector('.found'), at = {lat: 37.9369, lon: -85.9918, z: 14}; // Muldraugh itself
  let turn = null, file = null, place = 'Muldraugh', busy = false, ok = false, seen = '', asked = '', fits = true, way = 'town', town = null, settled = false, wish = '', extra = [], grid = null;
  const job = d.querySelector('.job'), est = d.querySelector('.est'), old = el('over');
  el('agree').checked = localStorage.getItem('we.osm') === '1';
  const side = () => +el('size').value * +el('scale').value;
  const map = placeMap(cv, at, () => ({net: el('agree').checked, side: side(), turn, still: way === 'town', bare: way === 'town' && !settled, border: way === 'town' && town && town.border}));
  const setSize = v => { if (![...el('size').options].some(o => +o.value === v)) { const o = new Option(`${v} × ${v}`, v); el('size').add(o, [...el('size').options].find(q => +q.value > v)); } el('size').value = v; };
  const nums = () => { el('lat').value = at.lat.toFixed(5); el('lon').value = at.lon.toFixed(5); };
  const body = () => ({lat: at.lat, lon: at.lon, size: +el('size').value, scale: +el('scale').value, look: el('look').value, zombies: +el('zombies').value, houses: el('houses').checked,
    paths: el('paths').checked, fences: el('fences').checked, alone: el('alone').value === '1', over: el('alone').value === '2' ? old.value : null, wealth: el('wealth').checked, sky: el('sky').checked, supply: el('supply').checked, form: el('form').value, straight: el('straight').checked, turn: el('straight').checked ? null : 0, agree: el('agree').checked, place, ...(extra.length ? {extra} : {}), ...(way === 'town' ? town ? {town: town.border, fit: true} : {} : file ? {file: file.id} : {})});
  const stale = () => { // what the picture shows is no longer what would be made
    const now = JSON.stringify(body()) !== seen; pic.classList.toggle('stale', now && !!seen); go.disabled = busy || !fits || (way === 'town' ? !town : now);
    d.querySelectorAll('[data-net]').forEach(q => { q.disabled = busy || !el('agree').checked; }); d.querySelector('[data-look]').disabled = busy || (way === 'town' ? !town || !el('agree').checked : !(el('agree').checked || file));
    d.querySelectorAll('[data-of]').forEach(o => { o.textContent = el(o.dataset.of).value; }); d.querySelector('.side').textContent = t('place.side', Math.round(side()));
  };
  const reckon = async () => { // will it fit, in how many parts, how long: before anything is downloaded
    const over = el('alone').value === '2', cells = way === 'town' && town && +el('size').value > 1024 ? borderCells(town.border, +el('size').value, +el('scale').value) : 0, key = [el('size').value, el('alone').value, cells].join(); if (key === asked) return; asked = key;
    old.closest('label').hidden = !over;
    const r = await api(`place_estimate?size=${el('size').value}&alone=${el('alone').value === '1'}&over=${over}&cells=${cells}&mod_id=${encodeURIComponent(S.project.mod_id || '')}`).catch(e => ({error: e.message}));
    if (key !== asked) return;
    if (r.error) { est.textContent = r.error; return; }
    const gb = v => (v / 1e9).toFixed(1), p = r.power;
    fits = r.fits && (r.beside || over);
    est.classList.toggle('bad', !fits);
    est.innerHTML = [r.why.includes('memory') ? t('est.memory', gb(r.memory), gb(p.memory)) : r.why.includes('disk') ? t('est.disk', gb(r.disk), gb(r.disk_free)) : r.pieces > 1 ? t('est.parts', r.pieces) : t('est.once'),
      el('alone').value === '0' ? wayLines(r.ways).slice(0, r.beside ? 1 : 3).join('<br>') + (r.beside ? '' : `<span class="row mt8">${r.ways.instead ? `<button type="button" data-take="2">${t('way.takeinstead', esc(townName(r.ways.instead)))}</button>` : ''}<button type="button" data-take="1">${t('way.takealone')}</button></span>`) : '', t('est.cost', r.minutes, gb(r.disk), p.cores, p.helpers)].filter(Boolean).join('<br>');
    est.querySelectorAll('[data-take]').forEach(b => { b.onclick = () => { wish = b.dataset.take === '2' ? r.ways.instead.id : ''; el('alone').value = b.dataset.take; reckon(); }; });
    if (r.towns) {
      const was = old.value;
      old.innerHTML = r.towns.map(q => `<option value="${esc(q.id)}">${esc(LANG === "en" ? q.name_en : q.name)}</option>`).join(""); const to = wish || was || (r.ways.instead || {}).id; wish = ''; if (r.towns.some(q => q.id === to)) old.value = to;
      old.onchange = () => { const q = r.towns.find(v => v.id === old.value); d.querySelector('.lost').textContent = q ? [t('est.lost', q.houses), q.others.length ? t('est.others', q.others.join(', ')) : '', q.whole ? '' : t('est.notwhole')].filter(Boolean).join(' ') : ''; };
      old.onchange();
    }
    stale();
  };
  const move = (lat, lon, name) => { at.lat = lat; at.lon = lon; place = name; turn = null; nums(); map.fit(side()); stale(); };
  const work = async (text, fn) => {
    if (busy) return; busy = true; out.textContent = ''; say.innerHTML = text; stale(); d.querySelectorAll('button').forEach(q => { q.disabled = true; });
    try { await fn(); } catch (e) { out.textContent = e.message; say.textContent = ''; }
    busy = false; d.querySelectorAll('button').forEach(q => { q.disabled = false; }); stale();
  };
  const choose = q => { if (way === 'town' && q.border) pick(q); else { if (way === 'town') setWay('square'); whole(q); } };
  const whole = q => { // the size that takes the whole place in
    const [w, s, e, n] = q.box, k = 111320 / +el('scale').value, need = Math.max((e - w) * k * Math.cos(q.lat * Math.PI / 180), (n - s) * k);
    const all = [...el('size').options].map(o => +o.value), fit = all.find(v => v >= Math.max(512, need)) || all[all.length - 1], big = need > 512;
    el('size').value = fit; move(big ? (s + n) / 2 : q.lat, big ? (w + e) / 2 : q.lon, q.name.split(',').slice(0, 2).join(','));
    say.textContent = need > fit ? t('est.toobig', Math.round(need), fit) : big ? t('est.whole', fit) : ''; reckon();
  };
  const pick = q => { // the whole town: what its border takes; the exact middle and size are found with the data
    const [w, s, e, n] = q.box, k = 111320 / +el('scale').value, need = Math.max((e - w) * k * Math.cos(q.lat * Math.PI / 180), (n - s) * k) + 64;
    const step = need <= 1024 ? 256 : need <= 4096 ? 512 : 1024, most = Math.max(...[...el('size').options].map(o => +o.value)), fit = Math.min(most, Math.ceil(need / step) * step);
    town = q; settled = false; pic.hidden = true; seen = ''; setSize(fit); move((s + n) / 2, (w + e) / 2, q.name.split(',').slice(0, 2).join(','));
    say.textContent = t(need > most ? 'est.toobig' : 'town.found', need > most ? Math.round(need) : q.name, need > most ? most : (((e - w) * 111.32 * Math.cos(q.lat * Math.PI / 180))).toFixed(1), ((n - s) * 111.13).toFixed(1), fit); reckon();
  };
  const setWay = v => {
    way = v; settled = false; pic.hidden = true; seen = ''; d.dataset.way = v; say.textContent = v === 'town' && !town ? t('town.start') : '';
    d.querySelectorAll('[data-way]').forEach(q => { q.classList.toggle('on', q.dataset.way === v); q.setAttribute('aria-pressed', q.dataset.way === v); }); if (v === 'town' && town) pick(town); stale(); map.ask();
  };
  const find = () => work(t('place.finding'), async () => {
    const r = await api('place_search', {text: el('text').value, agree: el('agree').checked});
    list.innerHTML = r.places.map((q, i) => `<button type="button" data-i="${i}">${esc(q.name)}</button>`).join(''); say.textContent = r.places.length ? '' : t('place.none');
    list.querySelectorAll('button').forEach(b => b.onclick = () => { const q = r.places[+b.dataset.i]; list.innerHTML = ''; choose(q); });
    const first = way === 'town' && r.places.find(q => q.border); if (first) { choose(first); if (r.places.length < 2) list.innerHTML = ''; } else if (way === 'town' && r.places.length) say.textContent = t('town.none');
  });
  // places the map lacks: what it is and its address, or a click on the picture
  const kinds = el('exNeed'), addr = el('exAddr'), rows = d.querySelector('.exrows'), needs = (await api('place_needs').catch(() => ({needs: []}))).needs;
  kinds.innerHTML = needs.map(q => `<option value="${esc(q.id)}">${esc(nm(q))}</option>`).join(''); if (needs.some(q => q.id === 'medical')) kinds.value = 'medical';
  const high = el('exFloors'); kinds.insertAdjacentHTML('beforeend', `<option value="floors">${esc(t('ex.floors'))}</option>`);
  kinds.onchange = () => { high.hidden = kinds.value !== 'floors'; };
  const exShow = () => {
    rows.innerHTML = extra.map((q, i) => `<div class="row"><span>${esc(q.floors ? t('ex.has', q.floors) : nm(needs.find(v => v.id === q.need) || {uk: q.need, en: q.need}))}: ${esc(q.addr)}</span><button type="button" data-ex="${i}" aria-label="${esc(t('ex.off', q.addr))}">×</button></div>`).join('');
    rows.querySelectorAll('[data-ex]').forEach(b => { b.onclick = () => { extra.splice(+b.dataset.ex, 1); exShow(); }; }); stale();
  };
  const exAdd = () => { if (!addr.value.trim()) { addr.focus(); return; } if (kinds.value === 'floors' && !high.reportValidity()) return;
    extra.push(kinds.value === 'floors' ? {floors: +high.value, addr: addr.value.trim()} : {need: kinds.value, addr: addr.value.trim()}); addr.value = ''; exShow(); };
  d.querySelector('[data-exadd]').onclick = exAdd;
  addr.onkeydown = e => { if (e.key === 'Enter') { e.preventDefault(); exAdd(); } };
  pic.onclick = e => { // the point of the picture: the server gives a net of its places
    const box = d.querySelector('.extras'); if (!grid || !box.open) return;
    const r = pic.getBoundingClientRect(), k = Math.min(r.width / pic.naturalWidth, r.height / pic.naturalHeight), w = pic.naturalWidth * k, h = pic.naturalHeight * k;
    const u = (e.clientX - r.left - (r.width - w) / 2) / w, v = (e.clientY - r.top - (r.height - h) / 2) / h; if (u < 0 || v < 0 || u > 1 || v > 1) return;
    const n = grid.length - 1, x = Math.min(n - 1, Math.floor(u * n)), y = Math.min(n - 1, Math.floor(v * n)), p = u * n - x, q = v * n - y;
    addr.value = [0, 1].map(i => ((grid[y][x][i] * (1 - p) + grid[y][x + 1][i] * p) * (1 - q) + (grid[y + 1][x][i] * (1 - p) + grid[y + 1][x + 1][i] * p) * q).toFixed(6)).join(', '); addr.focus();
  };
  cv.addEventListener('moved', () => { turn = null; place = ''; nums(); stale(); });
  el('text').onkeydown = e => { if (e.key === 'Enter') { e.preventDefault(); if (el('agree').checked && el('text').value.trim()) find(); } };
  d.querySelector('[data-find]').onclick = () => { if (el('text').value.trim()) find(); else el('text').focus(); };
  d.querySelectorAll('[data-zoom]').forEach(b => { b.onclick = () => map.zoom(+b.dataset.zoom); });
  el('agree').onchange = () => { localStorage.setItem('we.osm', el('agree').checked ? '1' : '0'); };
  el('file').onchange = () => work(t('place.reading'), async () => {
    const q = el('file').files[0]; file = null; if (!q) return;
    if (q.size > 22e6) throw new Error(t('place.big'));
    const url = await new Promise((r, no) => { const w = new FileReader(); w.onload = () => r(w.result); w.onerror = () => no(w.error); w.readAsDataURL(q); });
    file = await api('place_file', {name: q.name, data: url.slice(url.indexOf(',') + 1)});
    const [w, s, e, n] = file.box; move((s + n) / 2, (w + e) / 2, q.name); say.textContent = t('place.file', file.items);
  });
  f.oninput = e => {
    if (e.target.name === 'lat' || e.target.name === 'lon') { const v = +e.target.value; if (e.target.value !== '' && Number.isFinite(v) && Math.abs(v) <= (e.target.name === 'lat' ? 83 : 178)) { at[e.target.name] = v; turn = null; place = ''; } }
    if (way === 'town' && ['scale', 'straight'].includes(e.target.name)) { settled = false; if (town) pick(town); }
    if (['size', 'scale'].includes(e.target.name)) map.fit(side());
    stale(); map.ask(); reckon();
  };
  d.querySelector('[data-look]').onclick = () => work(t('place.looking'), async () => {
    const b = body(), q = await jobWatch(job, await api('place_start', {what: 'preview', ...b})); job.hidden = true;
    if (q.failed) throw new Error(q.failed);
    const r = q.result;
    pic.src = 'data:image/png;base64,' + r.png; pic.hidden = false; turn = r.turn; grid = r.grid;
    if (way === 'town') { settled = true; at.lat = r.lat; at.lon = r.lon; setSize(r.size); nums(); reckon(); seen = JSON.stringify(body()); map.fit(side()); } else seen = JSON.stringify(b);
    map.ask();
    say.innerHTML = [way === 'town' ? r.outside ? t('town.outside', r.outside) : t('town.all', r.side[0], r.side[1]) : '', t('place.count', r.count.streets, r.count.houses, r.count.buildings), r.turn ? t('place.turned', Math.abs(r.turn)) : '', ...r.notes].filter(Boolean).map(esc).join('<br>');
  });
  d.querySelector('[data-no]').onclick = () => d.close();
  d.oncancel = e => { if (busy) e.preventDefault(); };
  f.onsubmit = e => {
    e.preventDefault(); if (go.disabled) return;
    if (addr.value.trim()) exAdd(); // typed but not added yet
    S.placeForm = {way, town, extra, at: {...at}, place, vals: Object.fromEntries([...f.elements].filter(q => q.name && q.type !== 'file').map(q => [q.name, q.type === 'checkbox' ? q.checked : q.value]))}; // a failure must not cost what was filled in
    work(t('place.making'), async () => { await jobStart('new', body()); ok = true; d.close(); });
  };
  d.querySelectorAll('[data-way]').forEach(q => { q.onclick = () => setWay(q.dataset.way); });
  d.querySelectorAll('.samples').forEach(q => { q.closest('details').ontoggle = () => waySamples(q); });
  const was = S.placeForm;
  if (was) {
    Object.entries(was.vals).forEach(([n, v]) => { const q = el(n); if (!q || q.length === undefined && !('value' in q)) return; if (q.type === 'checkbox') q.checked = v; else if (n === 'size') setSize(+v); else q.value = v; });
    Object.assign(at, was.at); place = was.place; extra = was.extra; town = was.town; wish = was.vals.over || ''; exShow();
  }
  nums(); setWay(was ? was.way : 'town'); d.showModal(); map.fit(side()); stale(); reckon(); new ResizeObserver(map.ask).observe(cv);
  await new Promise(r => { d.onclose = r; }); d.remove();
  if (ok) tab('project');
  return ok;
}
