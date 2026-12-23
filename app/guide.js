// The first start: a few short hints, each beside the thing it speaks of. Shown once; the «?» button shows them again.
const GUIDE = [
  {key: 'town', on: '#towns'},
  {key: 'tabs', on: '.tabs'},
  {key: 'bunker', on: '#catKind', tab: 'catalog'},
  {key: 'house', on: '#startHere [data-start="house"]', tab: 'object'},
  {key: 'place', on: '#nmPlace, #projNew', tab: 'project'},
  {key: 'done', on: '#helpBtn'},
];
function guide() {
  const old = $('#guide'); if (old) old.close();
  let n = 0; const from = document.activeElement, was = ($('.tabs .on') || {dataset: {}}).dataset.tab;
  const box = document.createElement('div'), ring = document.createElement('div');
  box.id = 'guide'; ring.id = 'guideRing'; box.setAttribute('role', 'dialog'); box.setAttribute('aria-labelledby', 'guideName'); box.tabIndex = -1;
  document.body.append(ring, box);
  const target = () => GUIDE[n].on.split(', ').map(q => $(q)).find(e => e && e.getClientRects().length) || (GUIDE[n].tab ? $(`.tabs [data-tab="${GUIDE[n].tab}"]`) : null);
  const lay = () => {
    const e = target(), W = innerWidth, H = innerHeight, b = box.getBoundingClientRect();
    ring.hidden = !e;
    if (!e) { box.style.left = (W - b.width) / 2 + 'px'; box.style.top = (H - b.height) / 2 + 'px'; return; }
    const r = e.getBoundingClientRect(), pad = 5;
    Object.assign(ring.style, {left: r.left - pad + 'px', top: r.top - pad + 'px', width: r.width + 2 * pad + 'px', height: r.height + 2 * pad + 'px'});
    const top = r.bottom + 14 + b.height < H ? r.bottom + 14 : Math.max(8, r.top - 14 - b.height);
    box.style.left = Math.max(8, Math.min(W - b.width - 8, r.left + r.width / 2 - b.width / 2)) + 'px'; box.style.top = top + 'px';
  };
  const show = () => {
    const s = GUIDE[n], last = n === GUIDE.length - 1;
    if (s.tab) tab(s.tab);
    box.innerHTML = `<b id="guideName">${esc(t('guide.' + s.key))}</b><p>${esc(t('guide.' + s.key + 'Text'))}</p>
      <div class="row"><small class="muted">${esc(t('guide.count', n + 1, GUIDE.length))}</small><span class="g2"></span>
      ${last ? `<button data-g="more">${esc(t('guide.more'))}</button>` : `<button data-g="skip">${esc(t('guide.skip'))}</button>`}
      ${n ? `<button data-g="back">${esc(t('guide.back'))}</button>` : ''}<button class="primary" data-g="next">${esc(t(last ? 'guide.end' : 'guide.next'))}</button></div>`;
    const e = target(); if (e) e.scrollIntoView({block: 'nearest'});
    lay(); box.querySelector('[data-g=next]').focus({preventScroll: true});
  };
  const close = box.close = () => {
    try { localStorage.setItem('pzwe_guide', '1'); } catch { /* no storage: it will come again */ }
    removeEventListener('resize', lay); removeEventListener('keydown', key, true); box.remove(); ring.remove();
    if (was) tab(was);
    if (from && from.isConnected && from !== document.body) from.focus({preventScroll: true});
  };
  const key = e => { if (e.key === 'Escape' && !modalOn()) { e.stopPropagation(); close(); } };
  box.onclick = e => {
    const g = (e.target.closest('[data-g]') || {dataset: {}}).dataset.g;
    if (g === 'skip') close();
    if (g === 'more') { close(); modal(t('tour.body')); }
    if (g === 'back') { n--; show(); }
    if (g === 'next') { if (++n < GUIDE.length) show(); else close(); }
  };
  addEventListener('resize', lay); addEventListener('keydown', key, true);
  show();
}
