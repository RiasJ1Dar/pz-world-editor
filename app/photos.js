// Photos to look at while drawing: a window that stays over the map and over the building editor. The photos are kept on this
// computer (pzwe/photos.py) and never get into the mod.
const PH = {items: [], mod: '', on: false, sel: '', at: null, plan: '', found: null, run: 0};
const phUrl = q => `photo?mod_id=${encodeURIComponent(PH.mod)}&id=${q.id}`;
const phPlan = id => (S.project.plans || []).find(q => q.id === id);

async function phLoad() {   // the project may have changed
  const mod = S.project.mod_id || '', run = ++PH.run;
  if (mod !== PH.mod) Object.assign(PH, {mod, items: [], sel: '', at: null, plan: '', found: null, where: null});
  const r = mod ? await api('photos?mod_id=' + encodeURIComponent(mod)).catch(() => null) : null;
  if (run !== PH.run) return;
  PH.items = r ? r.items : []; PH.mapillary = !!(r && r.mapillary); PH.key = r ? r.key : '';
  phSection(); if (PH.on) phShow(); redraw();
}
function phSection() {
  $('#projPhotos').innerHTML = `<h4>${esc(t('ph.title'))} <span class="muted">(${PH.items.length})</span></h4>
    <div class="row"><button data-open="1">${esc(t('ph.open'))}</button><button data-add="1">${esc(t('ph.add'))}</button></div>
    ${PH.items.length ? `<div class="phstrip">${PH.items.slice(0, 12).map(q => phThumb(q)).join('')}</div>` : ''}<p class="muted">${esc(t('ph.private'))}</p>`;
  $('#projPhotos [data-open]').onclick = () => phOpen({});
  $('#projPhotos [data-add]').onclick = () => phForm(null, {at: null, plan: ''}).catch(e => msg(esc(e.message), 'bad'));
  $$('#projPhotos [data-ph]').forEach(b => b.onclick = () => phOpen({sel: b.dataset.ph}));
}
const phThumb = q => `<button data-ph="${q.id}" class="${q.id === PH.sel ? 'on' : ''}" aria-label="${esc(phName(q))}" title="${esc(phName(q))}"><img loading="lazy" alt="" src="${esc(phUrl(q))}"></button>`;
const phName = q => q.note || (q.plan && phPlan(q.plan) ? phPlan(q.plan).name : '') || (q.at ? q.at.join(', ') : '') || t('ph.one');

// ---- the window
async function phOpen(o) {   // o: {sel} a photo, {at} a place of the map, {plan} a drawn building
  if (!await ensureProject()) return;
  if (PH.mod !== S.project.mod_id) await phLoad();
  PH.on = true; PH.at = o.at || null; PH.plan = o.plan || ''; PH.found = null; PH.where = null;
  const mine = phRows();
  PH.sel = o.sel || (mine.some(q => q.id === PH.sel) ? PH.sel : (mine[0] || {}).id || '');
  const b = phBox();   // beside the tools of the building editor, not over them, until the person moves it
  if (!b.dataset.moved) b.style.left = $('#bldTools') && $('#bldTools').offsetWidth && innerWidth > 700 ? $('#bldTools').offsetWidth + 14 + 'px' : '';
  phShow(); redraw();
}
function phClose() { PH.on = false; const b = $('#photoBox'); if (b) b.classList.add('hidden'); redraw(); }
function phRows() {   // those of the building or the place first
  const near = q => PH.plan ? q.plan === PH.plan : PH.at ? !!q.at && Math.hypot(q.at[0] - PH.at[0], q.at[1] - PH.at[1]) <= 40 : true;
  return [...PH.items.filter(near), ...PH.items.filter(q => !near(q))];
}
function phBox() {
  let b = $('#photoBox'); if (b) return b;
  b = document.createElement('section'); b.id = 'photoBox'; document.body.insertBefore(b, $('#modal')); BEHIND.push('#photoBox');
  b.addEventListener('keydown', e => { if (e.key === 'Escape') { e.stopPropagation(); phClose(); } });
  b.addEventListener('pointerdown', e => {   // moved by its head
    if (!e.target.closest('.phhead') || e.target.closest('button')) return;
    const r = b.getBoundingClientRect(), dx = e.clientX - r.left, dy = e.clientY - r.top;
    const go = v => { b.style.left = Math.max(0, Math.min(innerWidth - 80, v.clientX - dx)) + 'px'; b.style.top = Math.max(0, Math.min(innerHeight - 40, v.clientY - dy)) + 'px'; b.style.right = 'auto'; };
    const end = () => { b.dataset.moved = '1'; removeEventListener('pointermove', go); removeEventListener('pointerup', end); };
    addEventListener('pointermove', go); addEventListener('pointerup', end); e.preventDefault();
  });
  return b;
}
function phShow() {
  const b = phBox(), rows = phRows(), q = rows.find(r => r.id === PH.sel) || rows[0]; PH.sel = q ? q.id : '';
  const goal = PH.plan ? t('ph.forPlan', (phPlan(PH.plan) || {}).name || '') : PH.at ? t('ph.forPlace', ...PH.at) : t('ph.forAll');
  b.setAttribute('aria-label', t('ph.title')); b.classList.remove('hidden'); b.classList.toggle('none', !q);
  b.innerHTML = `<div class="phhead"><b>${esc(t('ph.title'))}</b><span class="muted">${esc(goal)}</span><button data-x="1" aria-label="${esc(t('ph.close'))}">×</button></div>
    ${q ? `<div class="phbig"><img alt="${esc(phName(q))}" src="${esc(phUrl(q))}" title="${esc(t('ph.zoom'))}"></div><div class="phinfo">${phInfo(q)}</div>` : `<div class="empty">${esc(t('ph.none'))}</div>`}
    ${rows.length > 1 ? `<div class="phstrip">${rows.map(phThumb).join('')}</div>` : ''}
    <div class="row"><button data-add="1" class="${q ? '' : 'primary'}">${esc(t('ph.add'))}</button>${q ? `<button data-edit="1">${esc(t('ph.edit'))}</button><button data-tie="1">${esc(t('ph.tie'))}</button><button data-del="1">${esc(t('ph.del'))}</button>` : ''}</div>
    <div data-links="1"></div><p class="muted" data-say="1" role="status"></p>`;
  b.querySelector('[data-x]').onclick = phClose;
  const big = b.querySelector('.phbig');
  if (big) big.onclick = e => {   // whole picture ↔ its real size around the click
    const r = big.getBoundingClientRect(), i = big.firstElementChild.getBoundingClientRect(), fx = (e.clientX - i.left) / i.width, fy = (e.clientY - i.top) / i.height;
    if (big.classList.toggle('real')) { const im = big.firstElementChild; big.scrollTo(im.offsetWidth * fx - r.width / 2, im.offsetHeight * fy - r.height / 2); }
  };
  b.querySelectorAll('[data-ph]').forEach(k => k.onclick = () => { PH.sel = k.dataset.ph; phShow(); redraw(); });
  const tie = {at: PH.at, plan: PH.plan};
  const safe = f => () => Promise.resolve(f()).catch(e => phSay(e.message, 'bad'));
  b.querySelector('[data-add]').onclick = safe(() => phForm(null, tie));
  if (q) {
    b.querySelector('[data-edit]').onclick = safe(() => phForm(q));
    b.querySelector('[data-tie]').onclick = safe(() => phTie(q));
    b.querySelector('[data-del]').onclick = safe(async () => {
      if (!confirm(t('ph.delAsk'))) return;
      await api('photo_remove', {mod_id: PH.mod, id: q.id}); await phLoad();
    });
    const go = b.querySelector('[data-go]'); if (go) go.onclick = () => { if (S.view === '3d') setView('terrain'); goTo(q.at[0], q.at[1], Math.max(S.s, 4)); };
  }
  phLinks(q);
}
function phSay(s, cls) { const p = $('#photoBox [data-say]'); if (p) { p.className = cls ? 'msg ' + cls : 'muted'; p.textContent = s; } }
function phInfo(q) {
  const plan = q.plan && phPlan(q.plan), notes = (q.notes || []).slice(-1)[0];
  const facts = [q.author, q.date, q.heading !== null && q.heading !== undefined ? t('ph.heading', Math.round(q.heading)) : '', q.license].filter(Boolean).map(esc);
  if (/^https:\/\/www\.mapillary\.com\//.test(q.page || '')) facts.push(`<a href="${esc(q.page)}" target="_blank" rel="noopener noreferrer">Mapillary</a>`, `<a href="https://creativecommons.org/licenses/by-sa/4.0/" target="_blank" rel="noopener noreferrer">CC BY-SA</a>`);
  const seen = notes ? ['floors', 'wall_material', 'roof', 'doors', 'fences', 'landscaping'].filter(k => notes[k] && notes[k].value).map(k => `<div><b>${esc(t(`ph.see.${k}`))}:</b> ${esc(notes[k].value)}</div>`).join('') : '';
  return `${q.note ? `<div>${esc(q.note)}</div>` : ''}<div class="muted">${facts.join(' · ')}</div>
    ${plan ? `<div class="muted">${esc(t('ph.forPlan', plan.name))}</div>` : ''}${q.at ? `<div class="muted">${esc(t('ph.forPlace', ...q.at))} <button class="link" data-go="1">${esc(t('ph.go'))}</button></div>` : ''}
    ${notes ? `<details><summary>${esc(t('ph.seen'))}</summary>${seen || esc(t('ph.seenNone'))}<div class="muted">${esc(t('ph.inside'))}</div></details>` : ''}`;
}
async function phLinks(q) {   // street views of the place: opened in the browser, nothing is taken from them
  const at = PH.at || (q && q.at), key = q && q.lat !== null && q.lat !== undefined ? `lat=${q.lat}&lon=${q.lon}` : at ? `x=${at[0]}&y=${at[1]}` : '';
  if (!key) return;
  const mod = PH.mod, sel = PH.sel, r = await api(`photo_where?mod_id=${encodeURIComponent(mod)}&${key}`).catch(() => ({}));
  const box = $('#photoBox [data-links]'); if (!box || !r.links || mod !== PH.mod || sel !== PH.sel) return;
  PH.where = r;
  box.innerHTML = `<div class="muted">${esc(t('ph.look'))} ${['street', 'google', 'mapillary', 'osm'].map(k => `<a href="${esc(r.links[k])}" target="_blank" rel="noopener noreferrer">${esc(t(`ph.link.${k}`))}</a>`).join(' · ')}</div>
    ${PH.mapillary ? `<div class="row"><button data-find="1">${esc(t('ph.find'))}</button></div><p class="muted">${esc(t('ph.findNote'))}</p>` : `<p class="muted">${esc(EMBEDDED ? t('ph.noKeyHost') : t('ph.noKey', PH.key))}</p>`}<div class="list" data-found="1"></div>`;
  if (PH.mapillary) box.querySelector('[data-find]').onclick = () => phFind(r);
  if (PH.found) phFound();
}
async function phFind(r) {   // the press on the button with the note under it is the yes
  phSay(t('ph.finding'));
  try { PH.found = await api('photo_search', {lat: r.lat, lon: r.lon, agree: true}); phSay(''); phFound(); } catch (e) { phSay(e.message, 'bad'); }
}
function phFound() {
  const box = $('#photoBox [data-found]'), d = PH.found; if (!box) return;
  box.innerHTML = d.items.map((q, i) => `<div class="item"><div class="s">${esc([t('ph.metres', q.metres), q.author, q.date, q.heading === null ? '' : t('ph.heading', Math.round(q.heading))].filter(Boolean).join(' · '))}</div>
    <div class="row"><a href="https://www.mapillary.com/app/?pKey=${encodeURIComponent(q.source_id)}" target="_blank" rel="noopener noreferrer">${esc(t('ph.peek'))}</a><button data-get="${i}">${esc(t('ph.get'))}</button></div></div>`).join('')
    + `<p class="muted">${esc(d.items.length ? (d.complete ? t('ph.facade') : t('ph.more')) : d.closed ? '' : t('ph.foundNone'))}</p>`
    + (d.closed ? `<p class="note">${esc(t('ph.closed', d.closed))}</p>` : '');
  box.querySelectorAll('[data-get]').forEach(b => b.onclick = async () => {
    b.disabled = true; phSay(t('ph.finding'));
    try { const r = await api('photo_import', {mod_id: PH.mod, source_id: d.items[+b.dataset.get].source_id, at: PH.at, plan: PH.plan || null, agree: true}); PH.sel = r.id; await phLoad(); }
    catch (e) { b.disabled = false; phSay(e.message, 'bad'); }
  });
}

// ---- adding and changing
async function phForm(q, tie) {
  if (!await ensureProject()) return;
  if (PH.mod !== S.project.mod_id) await phLoad();
  let who = ''; try { who = localStorage.getItem('pzwe_author') || ''; } catch { /* no storage */ }
  const v = q || {author: who, license: t('ph.mine'), note: '', date: '', heading: null, lat: null, lon: null}, own = !q || q.source === 'own';
  const f = (k, type, more = '') => `<label>${esc(t(`ph.f.${k}`))}<input data-k="${k}" type="${type}" value="${esc(String(v[k] ?? ''))}" ${more}></label>`;
  modal(`<div class="phform"><h3>${esc(t(q ? 'ph.edit' : 'ph.add').replace(/^\+ /, ''))}</h3>${q ? '' : `<label>${esc(t('ph.f.file'))}<input type="file" id="phFile" accept="image/png,image/jpeg,image/webp"></label>`}
    ${f('note', 'text', 'maxlength="1000"')}
    ${own ? `<div class="row">${f('author', 'text', 'maxlength="200"')}${f('license', 'text', 'maxlength="200"')}</div>
    <details ${q ? 'open' : ''}><summary>${esc(t('ph.shot'))}</summary><div class="row">${f('date', 'date')}${f('heading', 'number', 'min="0" max="360" step="any"')}</div>
    <div class="row">${f('lat', 'number', 'min="-90" max="90" step="any"')}${f('lon', 'number', 'min="-180" max="180" step="any"')}</div><p class="muted">${esc(t('ph.shotNote'))}</p></details>` : ''}
    <p class="muted">${esc(t('ph.private'))}</p><div class="msg" id="phMsg" role="status"></div><div class="row"><button class="primary" id="phOk">${esc(t(q ? 'ph.save' : 'ph.addOk'))}</button></div></div>`);
  $('#phOk').onclick = async () => {
    const say = (s, c = 'bad') => { $('#phMsg').className = 'msg ' + c; $('#phMsg').textContent = s; };
    const about = {}; $$('#modal [data-k]').forEach(e => about[e.dataset.k] = e.type === 'number' ? (e.value === '' ? null : +e.value) : e.value.trim());
    try {
      let r;
      if (q) r = await api('photo_edit', {mod_id: PH.mod, id: q.id, ...about});
      else {
        const file = $('#phFile').files[0];
        if (!file) return say(t('ph.noFile'));
        if (file.size > 22 * 1048576) return say(t('ph.big'));
        $('#phOk').disabled = true; say(t('ph.adding'), '');
        const url = await new Promise((ok, no) => { const w = new FileReader(); w.onload = () => ok(w.result); w.onerror = () => no(w.error); w.readAsDataURL(file); });
        r = await api('photo_add', {mod_id: PH.mod, data: url.slice(url.indexOf(',') + 1), at: tie.at, plan: tie.plan || null, ...about});
        try { localStorage.setItem('pzwe_author', about.author); } catch { /* no storage */ }
      }
      closeModal(); PH.sel = r.id; await phLoad(); if (!PH.on) phOpen({sel: r.id, at: r.at, plan: r.plan});
    } catch (e) { $('#phOk').disabled = false; say(e.message); }
  };
}
async function phTie(q) {
  const plans = S.project.plans || [];
  modal(`<div class="phform"><h3>${esc(t('ph.tie'))}</h3><label>${esc(t('ph.tiePlan'))}<select id="phPlan"><option value="">${esc(t('ph.tieNone'))}</option>${plans.map(p => `<option value="${esc(p.id)}" ${p.id === q.plan ? 'selected' : ''}>${esc(p.name)}</option>`).join('')}</select></label>
    <label>${esc(t('ph.tieAt'))}<input id="phAt" placeholder="x, y" value="${q.at ? q.at.join(', ') : ''}"></label><p class="muted">${esc(t('ph.tieNote'))}</p>
    <div class="msg" id="phMsg" role="status"></div><div class="row"><button class="primary" id="phOk">${esc(t('ph.save'))}</button></div></div>`);
  $('#phOk').onclick = async () => {
    const s = $('#phAt').value.trim(), m = s.match(/^(\d+)[\s,;]+(\d+)$/);
    try {
      if (s && !m) throw new Error(t('ph.atBad'));
      await api('photo_edit', {mod_id: PH.mod, id: q.id, tie: {at: m ? [+m[1], +m[2]] : null, plan: $('#phPlan').value || null}});
      closeModal(); await phLoad();
    } catch (e) { $('#phMsg').className = 'msg bad'; $('#phMsg').textContent = e.message; }
  };
}

// ---- on the map, while the window is open: where the photos are and which way they look
function drawPhotos() {
  if (!PH.on || PH.mod !== S.project.mod_id) return;
  const north = ((S.project.new_map || {}).real || {}).turn || 0;   // the map of a real place may be turned
  PH.items.forEach(q => {
    if (!q.at) return;
    const [x, y] = toScreen(q.at[0] + .5, q.at[1] + .5), on = q.id === PH.sel;
    if (q.heading !== null) {
      const a = (q.heading + north - 90) * Math.PI / 180; ctx.beginPath(); ctx.moveTo(x, y); ctx.arc(x, y, 34, a - .45, a + .45); ctx.closePath(); ctx.fillStyle = '#ffd36b55'; ctx.fill();
    }
    ctx.beginPath(); ctx.arc(x, y, on ? 9 : 7, 0, 7); ctx.fillStyle = on ? '#ffd36b' : '#fff'; ctx.fill(); ctx.lineWidth = 2; ctx.strokeStyle = '#000'; ctx.stroke();
    ctx.beginPath(); ctx.arc(x, y, 3, 0, 7); ctx.fillStyle = '#000'; ctx.fill();
  });
}
