/* A look inside a building of the catalogue: floors, walls whole, low or hidden, zoom and drag. Pictures: pzwe/inside.py */
'use strict';
const INSIDE = {walls: 'low'};
async function insideView(title, sources, lines) {   // sources: [{kind, id, slug, z}]; a house and its bunker are two of them
  modal(`<div class="inside"><h3>${esc(title)}</h3><div class="ibar"><div class="seg" id="inFloors"></div><div class="seg" id="inWalls"></div>
    <span class="grow"></span><div class="seg" id="inZoom"><button data-z="0.8" title="${esc(t('html.zoomOut'))}" aria-label="${esc(t('html.zoomOut'))}">−</button><button data-z="0" title="${esc(t('html.zoomAll'))}" aria-label="${esc(t('html.zoomAll'))}">⛶</button><button data-z="1.25" title="${esc(t('html.zoomIn'))}" aria-label="${esc(t('html.zoomIn'))}">+</button></div></div>
    <div class="ipane" tabindex="0"><img alt="" draggable="false"><p class="wait"><span class="spin"></span>${esc(t('inside.wait'))}</p></div>
    <p class="note">${esc(t('inside.hint'))}</p>${lines && lines.length ? `<ul class="infolist">${lines.map(l => `<li>${esc(l)}</li>`).join('')}</ul>` : ''}</div>`);
  const box = $('#modal .inside'), pane = box.querySelector('.ipane'), im = pane.querySelector('img'), wait = pane.querySelector('.wait');
  const v = {k: 1, x: 0, y: 0, fit: 1, no: 0, size: ''};
  const put = () => { im.style.transform = `translate(${v.x}px,${v.y}px) scale(${v.k})`; };
  const fit = () => { const r = pane.getBoundingClientRect(); v.k = v.fit = Math.min(r.width / im.naturalWidth, r.height / im.naturalHeight, 1.5); v.x = (r.width - im.naturalWidth * v.k) / 2; v.y = (r.height - im.naturalHeight * v.k) / 2; put(); };
  const zoom = (f, x, y) => { const k = Math.max(v.fit * 0.8, Math.min(4, v.k * f)); v.x = x - (x - v.x) * k / v.k; v.y = y - (y - v.y) * k / v.k; v.k = k; put(); };
  let floors;
  try {
    const got = await Promise.all(sources.map(s => api('inside?' + new URLSearchParams({kind: s.kind, id: s.id, slug: s.slug || ''}))));
    floors = got.flatMap((g, i) => g.levels.map(z => ({...sources[i], z, shaft: g.shafts.includes(z)})));
    if (got[0].outside) floors.unshift({...sources[0], z: 0, out: true});
  } catch (e) { if (box.isConnected) { wait.className = 'wait msg bad'; wait.textContent = e.message; } return; }
  if (!box.isConnected) return;
  let cur = floors.find(f => !f.out && f.z === 0) || floors.find(f => !f.out && !f.shaft) || floors.find(f => !f.out) || floors[0];
  const name = f => f.out ? t('inside.outside') : f.z < 0 ? t('bld.under', -f.z) + (f.shaft ? t('inside.shaft') : '') : t('bld.floor', f.z + 1);
  const show = () => {
    const no = ++v.no, src = 'inside_picture?' + new URLSearchParams({kind: cur.kind, id: cur.id, slug: cur.slug || '', z: cur.z, walls: cur.out ? 'outside' : INSIDE.walls});
    if (floors.length > 7) {   // a deep bunker: a list instead of a row of buttons
      if (!box.querySelector('select')) {
        box.querySelector('#inFloors').outerHTML = `<select id="inFloors" aria-label="${esc(t('inside.floor'))}">${floors.map((f, i) => `<option value="${i}">${esc(name(f))}</option>`).join('')}</select>`;
        box.querySelector('select').onchange = e => { cur = floors[+e.target.value]; show(); };
      }
      box.querySelector('select').value = floors.indexOf(cur);
    } else box.querySelector('#inFloors').innerHTML = floors.map((f, i) => `<button data-f="${i}" class="${f === cur ? 'on' : ''}" aria-pressed="${f === cur}">${esc(name(f))}</button>`).join('');
    box.querySelector('#inWalls').innerHTML = ['low', 'none', 'near', 'all'].map(w => `<button data-w="${w}" class="${!cur.out && w === INSIDE.walls ? 'on' : ''}" aria-pressed="${w === INSIDE.walls}" ${cur.out ? 'disabled' : ''}>${esc(t(`inside.w.${w}`))}</button>`).join('');
    wait.className = 'wait'; wait.innerHTML = `<span class="spin"></span>${esc(t('inside.wait'))}`; im.style.opacity = 0.4;
    const next = new Image();
    next.onload = () => { if (no !== v.no || !box.isConnected) return; const size = `${next.naturalWidth}x${next.naturalHeight}`; im.onload = () => { if (size !== v.size) { v.size = size; fit(); } im.style.opacity = 1; }; im.src = src; wait.className = 'wait hidden'; };
    next.onerror = () => { if (no === v.no) { wait.className = 'wait msg bad'; wait.textContent = t('inside.fail'); } };
    next.src = src;
  };
  box.querySelector('.ibar').onclick = e => {
    const b = e.target.closest('button'); if (!b) return;
    if (b.dataset.z !== undefined) { const r = pane.getBoundingClientRect(); return +b.dataset.z ? zoom(+b.dataset.z, r.width / 2, r.height / 2) : fit(); }
    const at = b.dataset.f !== undefined ? `[data-f="${b.dataset.f}"]` : `[data-w="${b.dataset.w}"]`;
    if (b.dataset.f !== undefined) cur = floors[+b.dataset.f]; else INSIDE.walls = b.dataset.w;
    show(); box.querySelector(`.ibar ${at}`).focus();
  };
  pane.addEventListener('wheel', e => { e.preventDefault(); const r = pane.getBoundingClientRect(); zoom(e.deltaY < 0 ? 1.15 : 1 / 1.15, e.clientX - r.left, e.clientY - r.top); }, {passive: false});
  let from = null;
  pane.onpointerdown = e => { from = [e.clientX - v.x, e.clientY - v.y]; pane.setPointerCapture(e.pointerId); };
  pane.onpointermove = e => { if (from) { v.x = e.clientX - from[0]; v.y = e.clientY - from[1]; put(); } };
  pane.onpointerup = pane.onpointercancel = () => { from = null; };
  pane.onkeydown = e => {
    const d = {ArrowLeft: [60, 0], ArrowRight: [-60, 0], ArrowUp: [0, 60], ArrowDown: [0, -60]}[e.key], r = pane.getBoundingClientRect();
    if (d) { v.x += d[0]; v.y += d[1]; put(); } else if ('+=-'.includes(e.key)) zoom(e.key === '-' ? 0.8 : 1.25, r.width / 2, r.height / 2); else return;
    e.preventDefault();
  };
  show();
}
