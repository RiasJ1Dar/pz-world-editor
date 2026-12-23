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
    const s = o.side * metre();
    c.save(); c.translate(w / 2, h / 2); c.rotate(-(o.turn || 0) * Math.PI / 180);
    c.lineWidth = 5; c.strokeStyle = '#000a'; c.strokeRect(-s / 2, -s / 2, s, s); c.lineWidth = 2.5; c.strokeStyle = '#ffb02e'; c.strokeRect(-s / 2, -s / 2, s, s); c.restore();
  };
  const ask = () => { if (!queued) { queued = true; requestAnimationFrame(draw); } };
  const zoom = d => { at.z = Math.max(2, Math.min(18, at.z + d)); ask(); };
  cv.onpointerdown = e => { cv.setPointerCapture(e.pointerId); drag = [e.clientX, e.clientY, ...px()]; };
  cv.onpointermove = e => { if (!drag) return; put(drag[2] - e.clientX + drag[0], drag[3] - e.clientY + drag[1]); cv.dispatchEvent(new Event('moved')); ask(); };
  cv.onpointerup = cv.onpointercancel = () => { drag = null; };
  cv.onwheel = e => { e.preventDefault(); zoom(e.deltaY < 0 ? 1 : -1); };
  cv.onkeydown = e => {
    const d = {ArrowLeft: [-40, 0], ArrowRight: [40, 0], ArrowUp: [0, -40], ArrowDown: [0, 40]}[e.key];
    if (d) { const [x, y] = px(); put(x + d[0], y + d[1]); cv.dispatchEvent(new Event('moved')); ask(); } else if (e.key === '+' || e.key === '=') zoom(1); else if (e.key === '-') zoom(-1); else return;
    e.preventDefault();
  };
  const fit = side => { at.z = 18; while (at.z > 2 && side * metre() > Math.min(cv.clientWidth, cv.clientHeight) * .7) at.z--; ask(); };
  return {ask, zoom, fit};
}

async function placeDialog() {
  const c = await mapCat(), d = document.createElement('dialog'); d.id = 'ask'; d.className = 'wide place';
  d.innerHTML = t('place.form', c.looks.map(q => `<option value="${q.id}">${esc(nm(q))}</option>`).join(''), OSM_CREDIT); document.body.append(d);
  const f = d.querySelector('form'), el = n => f.elements[n], out = d.querySelector('.msg'), say = d.querySelector('.where'), pic = d.querySelector('img'), go = d.querySelector('.primary');
  const cv = d.querySelector('canvas'), list = d.querySelector('.found'), at = {lat: 37.9369, lon: -85.9918, z: 14}; // Muldraugh itself
  let turn = null, file = null, place = 'Muldraugh', busy = false, ok = false, seen = '';
  el('agree').checked = localStorage.getItem('we.osm') === '1';
  const side = () => +el('size').value * +el('scale').value;
  const map = placeMap(cv, at, () => ({net: el('agree').checked, side: side(), turn}));
  const nums = () => { el('lat').value = at.lat.toFixed(5); el('lon').value = at.lon.toFixed(5); };
  const body = () => ({lat: at.lat, lon: at.lon, size: +el('size').value, scale: +el('scale').value, look: el('look').value, zombies: +el('zombies').value, houses: el('houses').checked,
    paths: el('paths').checked, fences: el('fences').checked, alone: el('alone').value === '1', turn: el('straight').checked ? null : 0, agree: el('agree').checked, place, ...(file ? {file: file.id} : {})});
  const stale = () => { // what the picture shows is no longer what would be made
    const now = JSON.stringify(body()) !== seen; pic.classList.toggle('stale', now && !!seen); go.disabled = busy || now;
    d.querySelectorAll('[data-net]').forEach(q => { q.disabled = busy || !el('agree').checked; }); d.querySelector('[data-look]').disabled = busy || !(el('agree').checked || file);
    d.querySelectorAll('[data-of]').forEach(o => { o.textContent = el(o.dataset.of).value; }); d.querySelector('.side').textContent = t('place.side', Math.round(side()));
  };
  const move = (lat, lon, name) => { at.lat = lat; at.lon = lon; place = name; turn = null; nums(); map.fit(side()); stale(); };
  const work = async (text, fn) => {
    if (busy) return; busy = true; out.textContent = ''; say.innerHTML = text; stale(); d.querySelectorAll('button').forEach(q => { q.disabled = true; });
    try { await fn(); } catch (e) { out.textContent = e.message; say.textContent = ''; }
    busy = false; d.querySelectorAll('button').forEach(q => { q.disabled = false; }); stale();
  };
  const find = () => work(t('place.finding'), async () => {
    const r = await api('place_search', {text: el('text').value, agree: el('agree').checked});
    list.innerHTML = r.places.map((q, i) => `<button type="button" data-i="${i}">${esc(q.name)}</button>`).join(''); say.textContent = r.places.length ? '' : t('place.none');
    list.querySelectorAll('button').forEach(b => b.onclick = () => { const q = r.places[+b.dataset.i]; list.innerHTML = ''; move(q.lat, q.lon, q.name.split(',').slice(0, 2).join(',')); });
  });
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
    if (['size', 'scale'].includes(e.target.name)) map.fit(side());
    stale(); map.ask();
  };
  d.querySelector('[data-look]').onclick = () => work(t('place.looking'), async () => {
    const b = body(), r = await api('place_preview', b);
    pic.src = 'data:image/png;base64,' + r.png; pic.hidden = false; turn = r.turn; seen = JSON.stringify(b); map.ask();
    say.innerHTML = [t('place.count', r.count.streets, r.count.houses, r.count.buildings), r.turn ? t('place.turned', Math.abs(r.turn)) : '', ...r.notes].filter(Boolean).map(esc).join('<br>');
  });
  d.querySelector('[data-no]').onclick = () => d.close();
  d.oncancel = e => { if (busy) e.preventDefault(); };
  f.onsubmit = e => {
    e.preventDefault(); if (go.disabled) return;
    work(t('place.making'), async () => { setProject((await api('place_new', {mod_id: S.project.mod_id, ...body()})).project); ok = true; d.close(); });
  };
  nums(); d.showModal(); map.fit(side()); stale(); new ResizeObserver(map.ask).observe(cv);
  await new Promise(r => { d.onclose = r; }); d.remove();
  if (ok) { tab('project'); mapGo(); gone(t('nmap.made')); }
  return ok;
}
