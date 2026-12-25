// Balloon hints: beside a control when the pointer rests on it, when the keyboard gets to it, and on a long touch. A click on a control
// that is switched off shows its hint too; that one and the one of a long touch stay, with a cross. The look is that of PZ Server Studio. The words: tip.<key> and tip.<key>Text in the texts; anything else with a title gets it alone.
const TIPS = {
  views: '#views', towns: '#towns', goto: '#goto', undo: '#projUndo', redo: '#projRedo', help: '#helpBtn', lang: '#langBtn',
  tabObject: '.tabs [data-tab="object"]', tabCatalog: '.tabs [data-tab="catalog"]', tabProject: '.tabs [data-tab="project"]',
  kindBasements: '#catKind [data-k="basements"]', kindHouses: '#catKind [data-k="houses"]', kindKits: '#catKind [data-k="kits"]', kindMods: '#catKind [data-k="mods"]',
  projSelect: '#projSelect', projNew: '#projNew', projName: '#projName', projId: '#projId',
  parts: '#projParts', newHouse: '#projPlans [data-new="house"]', newBasement: '#projPlans [data-new="basement"]', ready: '#plansReady', file: '#plansFile', lib: '#plansLib',
  zones: '#projZones [data-draw]', ground: '#ldStart', items: '#dcStart', road: '#lnRoad', fence: '#lnFence', preset: '#lnSet',
  crowd: '#projDensity [data-draw]', rooms: '#projRooms [data-draw]', spawns: '#projSpawns [data-new]', tiles: '#projTiles [data-new]', photos: '#projPhotos [data-open]',
  door: '#projObjects [data-obj="door"]', container: '#projObjects [data-obj="container"]', light: '#projObjects [data-obj="light"]', obstacle: '#projObjects [data-obj="obstacle"]', model: '#projObjects [data-obj="model"]',
  projSave: '#projSave', projDoctor: '#projDoctor', projTest: '#projTest', projGame: '#projGame',
};
const tips = (() => {
  const WAIT = 450, HOLD = 550, GAP = 10, EDGE = 8;
  let box, on, name, wait, gone, press, held = false;
  const find = e => {
    if (!(e instanceof Element)) return null;
    for (let q = e; q && q !== document.body; q = q.parentElement) {
      const key = Object.keys(TIPS).find(k => q.matches(TIPS[k]) && TEXTS[`tip.${k}Text`] !== undefined);
      if (key || q.title || q.dataset.said) return {e: q, key};
    }
    return null;
  };
  const NOW = ['undo', 'redo'];  // their own title tells what will be undone
  const words = ({e, key}) => key ? [t('tip.' + key), NOW.includes(key) && !e.disabled && e.title || t(`tip.${key}Text`)] : ['', e.title || e.dataset.said];
  const lay = () => {
    const r = on.getBoundingClientRect(), b = box.getBoundingClientRect(), W = innerWidth;
    const up = r.top - GAP - b.height >= EDGE, mid = r.left + r.width / 2;
    const x = Math.max(EDGE, Math.min(W - b.width - EDGE, mid - b.width / 2));
    box.classList.toggle('up', up);
    box.style.left = x + 'px'; box.style.top = (up ? r.top - GAP - b.height : r.bottom + GAP) + 'px';
    box.style.setProperty('--tail', Math.max(14, Math.min(b.width - 14, mid - x)) + 'px');
  };
  const hide = () => {
    clearTimeout(wait); clearTimeout(gone);
    if (!on) return;
    if (on.dataset.said !== undefined) { if (!on.title) on.title = on.dataset.said; delete on.dataset.said; }
    if (name === null) on.removeAttribute('aria-describedby'); else on.setAttribute('aria-describedby', name);
    on = null; box.remove();
  };
  const show = (q, stay) => {
    if (!q.e.isConnected || !q.e.getClientRects().length || on === q.e) return;
    hide();
    const [head, text] = words(q);
    if (!text) return;
    if (!box) {
      box = document.createElement('div'); box.id = 'tip'; box.setAttribute('role', 'tooltip'); box.popover = 'manual';
      box.addEventListener('click', e => { if (e.target.closest('button')) hide(); });
    }
    on = q.e; name = on.getAttribute('aria-describedby');
    if (on.title) { on.dataset.said = on.title; on.removeAttribute('title'); }  // or the browser shows its own beside ours
    box.className = stay ? 'stay' : '';
    box.innerHTML = (head ? `<b>${esc(head)}</b>` : '') + `<span>${esc(text)}</span>` + (stay ? `<button type="button" tabindex="-1" aria-label="${esc(t('html.close'))}">×</button>` : '');
    (on.closest('dialog') || document.body).append(box); box.showPopover();  // above an open window, and alive in it
    on.setAttribute('aria-describedby', 'tip'); lay();
  };
  document.addEventListener('pointerover', e => {
    if (e.pointerType === 'touch' || box && box.contains(e.target)) return;
    const q = find(e.target);
    if (q && q.e === on) { clearTimeout(gone); return; }
    clearTimeout(wait); clearTimeout(gone);
    if (on && !box.classList.contains('stay')) gone = setTimeout(hide, 100);
    if (q && !e.buttons) wait = setTimeout(show, on ? 220 : WAIT, q);
  });
  document.documentElement.addEventListener('pointerleave', hide);
  document.addEventListener('focusin', e => { const q = e.target.matches(':focus-visible') && !e.target.matches('input,textarea,canvas') && find(e.target); if (q) show(q); else hide(); });
  document.addEventListener('focusout', hide);
  document.addEventListener('keydown', e => { if (e.key === 'Escape') hide(); }, true);
  document.addEventListener('pointerdown', e => {
    if (box && box.contains(e.target)) return;
    const q = find(e.target);
    hide(); clearTimeout(press);
    if (q && (q.e.disabled || q.e.getAttribute('aria-disabled') === 'true')) show(q, true);
    else if (q && e.pointerType === 'touch') press = setTimeout(() => { show(q, true); held = true; }, HOLD);
  }, true);
  document.addEventListener('click', e => { if (held) { e.preventDefault(); e.stopPropagation(); } }, true);  // a long touch asks, it does not press
  document.addEventListener('pointerup', () => setTimeout(() => { held = false; }, 60), true);
  for (const k of ['pointerup', 'pointercancel', 'pointermove']) document.addEventListener(k, e => { if (k !== 'pointermove' || Math.abs(e.movementX) + Math.abs(e.movementY) > 6) clearTimeout(press); }, true);
  addEventListener('scroll', hide, true); addEventListener('resize', hide); addEventListener('blur', hide);
  return {hide, find};
})();
