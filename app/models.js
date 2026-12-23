// 3D models of the game and of mods (pzwe/models.py): choosing one, turning it, the squares it takes; and how light falls
// on a part of the map (pzwe/light.py). Shares the globals of app.js.
const FLOOR_UP = 2.44949;   // units of a floor's height; one square is one unit
const LOOK0 = () => ({rot: 0, scale: 1, dx: 0, dy: 0, dz: 0});
const modelUrl = (what, q, more) => `${what}?id=${encodeURIComponent(q.id || q.model)}&mod=${encodeURIComponent(q.mod || '')}${more || ''}`;

// ------------------------------------------------------------------ the viewer: the game's own angle, the floor under it
const m3 = (a, b) => a.map((_, i) => [0, 1, 2].reduce((s, k) => s + a[i - i % 3 + k] * b[k * 3 + i % 3], 0));
const turnX = d => { const c = Math.cos(d * Math.PI / 180), s = Math.sin(d * Math.PI / 180); return [1, 0, 0, 0, c, -s, 0, s, c]; };
const turnY = d => { const c = Math.cos(d * Math.PI / 180), s = Math.sin(d * Math.PI / 180); return [c, 0, s, 0, 1, 0, -s, 0, c]; };
class ModelView {
  constructor(canvas) {
    this.cv = canvas; this.tilt = 30; this.n = 0; this.look = LOOK0(); this.cells = [];
    const gl = this.gl = canvas.getContext('webgl', {alpha: true, antialias: true, preserveDrawingBuffer: true});
    if (!gl) return;
    gl.getExtension('OES_element_index_uint'); gl.getExtension('OES_standard_derivatives');
    const part = (type, src) => { const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s); return s; };
    const p = this.p = gl.createProgram();
    gl.attachShader(p, part(gl.VERTEX_SHADER, `attribute vec3 a; attribute vec2 b; uniform mat3 m; uniform vec3 at; uniform vec3 k; varying vec2 uv; varying vec3 q;
      void main() { vec3 v = m * a + at; uv = b; q = v; gl_Position = vec4(v.x * k.x, (v.y - k.z) * k.y, -v.z * .02, 1.); }`));
    gl.attachShader(p, part(gl.FRAGMENT_SHADER, `#extension GL_OES_standard_derivatives : enable
      precision mediump float; varying vec2 uv; varying vec3 q; uniform sampler2D s; uniform vec4 plain;
      void main() { if (plain.a > 0.) { gl_FragColor = vec4(plain.rgb * plain.a, plain.a); return; }
        vec4 c = texture2D(s, uv); if (c.a < .4) discard; vec3 n = normalize(cross(dFdx(q), dFdy(q)));
        gl_FragColor = vec4(c.rgb * (.66 + .34 * max(0., dot(n, normalize(vec3(-.35, .8, .49))))), 1.); }`));
    gl.linkProgram(p); gl.useProgram(p);
    this.u = Object.fromEntries(['m', 'at', 'k', 'plain'].map(n => [n, gl.getUniformLocation(p, n)]));
    this.a = gl.getAttribLocation(p, 'a'); this.b = gl.getAttribLocation(p, 'b');
    this.points = gl.createBuffer(); this.faces = gl.createBuffer(); this.lines = gl.createBuffer(); this.tex = gl.createTexture();
    gl.enable(gl.DEPTH_TEST); gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
  }
  async load(q) {
    const gl = this.gl, run = this.run = (this.run || 0) + 1;
    this.n = 0; if (!gl) return;
    const r = await fetch(modelUrl('model_mesh', q)); if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || r.statusText);
    const d = await r.arrayBuffer(), im = new Image(); im.src = modelUrl('model_texture', q); await im.decode().catch(() => 0);
    if (run !== this.run) return;
    const n = new DataView(d).getInt32(0, true), f = new DataView(d).getInt32(4, true);
    this.xyz = new Float32Array(d, 8, n * 5);
    gl.bindBuffer(gl.ARRAY_BUFFER, this.points); gl.bufferData(gl.ARRAY_BUFFER, this.xyz, gl.STATIC_DRAW);
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, this.faces); gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, new Uint32Array(d, 8 + n * 20, f * 3), gl.STATIC_DRAW);
    const c = document.createElement('canvas'); c.width = c.height = 512; c.getContext('2d').drawImage(im, 0, 0, 512, 512);   // a square power of two repeats
    gl.bindTexture(gl.TEXTURE_2D, this.tex); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, c); gl.generateMipmap(gl.TEXTURE_2D);
    this.own = q.scale || 1; this.n = f * 3; this.draw();
  }
  stand() {   // the same steps as models.py: points of the model -> [turn, move]; east is -x, up y, south -z
    const lie = this.item && this.lying, k = this.own * this.look.scale, a = m3([1.5, 0, 0, 0, 1.5, 0, 0, 0, -1.5], turnY(-this.look.rot));
    return [(lie ? m3(a, lie.turn) : a).map(v => v * k), lie ? [0, 3, 6].map(r => a[r] * lie.move[0] + a[r + 1] * lie.move[1] + a[r + 2] * lie.move[2]) : [0, 0, 0]];
  }
  reach() {   // the least and the most of it: east, south, up
    const [m, d] = this.stand(), lo = [9e9, 9e9, 9e9], hi = [-9e9, -9e9, -9e9];
    for (let i = 0; i < this.n && i < this.xyz.length; i += 5) [[0, -1], [6, -1], [3, 1]].forEach(([r, s], j) => {
      const v = s * (m[r] * this.xyz[i] + m[r + 1] * this.xyz[i + 1] + m[r + 2] * this.xyz[i + 2] + d[r / 3]);
      if (v < lo[j]) lo[j] = v; if (v > hi[j]) hi[j] = v;
    });
    return [lo, hi];
  }
  draw() {
    const gl = this.gl, cv = this.cv; if (!gl) return;
    const w = cv.width = cv.clientWidth * devicePixelRatio, h = cv.height = cv.clientHeight * devicePixelRatio;
    gl.viewport(0, 0, w, h); gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    const eye = m3(turnX(this.tilt), turnY(135)), put = (x, y, z) => [0, 3, 6].map(i => -eye[i] * x + eye[i + 1] * z * FLOOR_UP - eye[i + 2] * y);
    const at = put(this.look.dx, this.look.dy, this.look.dz), [own, move] = this.stand(), m = this.n ? m3(eye, own) : null;
    at.forEach((_, i) => { at[i] += eye[i * 3] * move[0] + eye[i * 3 + 1] * move[1] + eye[i * 3 + 2] * move[2]; });
    const floor = [[0, 0], ...this.cells], far = floor.flatMap(([a, b]) => [[-.5, -.5], [.5, .5], [-.5, .5], [.5, -.5]].map(([c, d]) => put(a + c, b + d, 0)));
    let x = Math.max(...far.map(p => Math.abs(p[0]))), y0 = Math.min(...far.map(p => p[1])), y1 = Math.max(...far.map(p => p[1]));
    if (m) for (let i = 0; i < this.xyz.length; i += 5) {
      const p = r => m[r] * this.xyz[i] + m[r + 1] * this.xyz[i + 1] + m[r + 2] * this.xyz[i + 2], u = p(3) + at[1];
      x = Math.max(x, Math.abs(p(0) + at[0])); y0 = Math.min(y0, u); y1 = Math.max(y1, u);
    }
    const k = Math.min(.92 / x, 1.84 / (y1 - y0) * h / w), column = a => [a[0], a[3], a[6], a[1], a[4], a[7], a[2], a[5], a[8]];
    gl.uniform3f(this.u.k, k, k * w / h, (y0 + y1) / 2);
    gl.disableVertexAttribArray(this.b); gl.enableVertexAttribArray(this.a);
    gl.bindBuffer(gl.ARRAY_BUFFER, this.lines); gl.uniformMatrix3fv(this.u.m, false, [1, 0, 0, 0, 1, 0, 0, 0, 1]); gl.uniform3f(this.u.at, 0, 0, 0);
    floor.forEach(([a, b], i) => {
      const c = [[-.5, -.5], [.5, -.5], [.5, .5], [-.5, .5]].map(([c, d]) => put(a + c, b + d, 0));
      gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(c.flat()), gl.DYNAMIC_DRAW); gl.vertexAttribPointer(this.a, 3, gl.FLOAT, false, 0, 0);
      gl.uniform4f(this.u.plain, .5, .6, .75, i ? .16 : .3); gl.drawArrays(gl.TRIANGLE_FAN, 0, 4);
      gl.uniform4f(this.u.plain, .55, .65, .8, .9); gl.drawArrays(gl.LINE_LOOP, 0, 4);
    });
    if (!m) return;
    gl.uniform4f(this.u.plain, 0, 0, 0, 0); gl.uniformMatrix3fv(this.u.m, false, column(m)); gl.uniform3f(this.u.at, ...at);
    gl.bindBuffer(gl.ARRAY_BUFFER, this.points); gl.enableVertexAttribArray(this.b);
    gl.vertexAttribPointer(this.a, 3, gl.FLOAT, false, 20, 0); gl.vertexAttribPointer(this.b, 2, gl.FLOAT, false, 20, 12);
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, this.faces); gl.bindTexture(gl.TEXTURE_2D, this.tex);
    gl.drawElements(gl.TRIANGLES, this.n, gl.UNSIGNED_INT, 0);
  }
}

// ------------------------------------------------------------------ choosing a model inside the dialog of an object
const BOX = [-3, -2, -1, 0, 1, 2, 3, 4];   // the 8 x 8 squares offered around its own one
function modelPicker(box, look, cells, withCells, changed) {
  const S1 = {keepUp: !!look, q: null, look: {...LOOK0(), ...(look || {})}, cells: (cells || []).map(c => [...c]), items: [], total: 0, run: 0, timer: 0};
  const num = (id, lo, hi, step, v, label) => `<label>${esc(label)}<div class="row"><input type="range" data-r="${id}" min="${lo}" max="${hi}" step="${step}" value="${v}" aria-label="${esc(label)}"><input type="number" data-n="${id}" min="${lo}" max="${id === 'scale' ? 20 : hi}" step="${step}" value="${v}" aria-label="${esc(label)}"></div></label>`;
  box.innerHTML = `<div class="mdl"><div><div class="row"><input type="search" data-q="1" style="flex:1.6" placeholder="${esc(t('mdl.search'))}"><select data-src="1" aria-label="${esc(t('own.from'))}"><option value="">${esc(t('mdl.game'))}</option></select></div>
    <div class="tilepick" data-list="1"></div><p class="muted" data-count="1"></p></div>
    <div><canvas class="mdlview" title="${esc(t('mdl.drag'))}"></canvas><p class="mdlname"></p>
    ${num('rot', 0, 359, 1, S1.look.rot, t('mdl.rot'))}${num('scale', 0.1, 5, 0.05, S1.look.scale, t('mdl.scale'))}
    <details><summary>${esc(t('mdl.shift'))}</summary>${num('dx', -1, 1, 0.05, S1.look.dx, t('mdl.dx'))}${num('dy', -1, 1, 0.05, S1.look.dy, t('mdl.dy'))}${num('dz', 0, 1, 0.05, S1.look.dz, t('mdl.dz'))}</details>
    <div data-cells="1"></div></div></div>`;
  const $1 = s => box.querySelector(s), view = new ModelView($1('.mdlview')), alive = () => box.isConnected;
  const tell = () => changed(S1.q || look ? {model: S1.q ? S1.q.id : look.model, ...((S1.q ? S1.q.mod : look.mod) ? {mod: S1.q ? S1.q.mod : look.mod} : {}), ...S1.look} : null, withCells ? S1.cells : []);
  const show = () => { view.look = S1.look; view.cells = withCells ? S1.cells : []; view.draw(); };
  const drawCells = () => {
    if (!withCells) return;
    const on = (a, b) => !a && !b || S1.cells.some(c => c[0] === a && c[1] === b);
    $1('[data-cells]').innerHTML = `<p>${esc(t('mdl.cells', S1.cells.length + 1))}</p><div class="cells8" role="group" aria-label="${esc(t('mdl.cellsHint'))}">${BOX.map(b => BOX.map(a => `<button data-c="${a},${b}" class="${on(a, b) ? 'on' : ''}" aria-pressed="${on(a, b)}" ${!a && !b ? 'disabled' : ''} aria-label="${a}, ${b}"></button>`).join('')).join('')}</div><button data-fit="1">${esc(t('mdl.fit'))}</button>`;
    box.querySelectorAll('[data-c]').forEach(e => e.onclick = () => {
      const [a, b] = e.dataset.c.split(',').map(Number), i = S1.cells.findIndex(c => c[0] === a && c[1] === b);
      if (i < 0) S1.cells.push([a, b]); else S1.cells.splice(i, 1);
      drawCells(); show(); tell(); const again = $1(`[data-c="${a},${b}"]`); if (again) again.focus();
    });
    $1('[data-fit]').onclick = () => { fit(); drawCells(); show(); tell(); };
  };
  const fit = () => {   // the squares under the model as it stands now
    if (!view.n) return;
    const [lo, hi] = view.reach(), span = (a, b) => [Math.max(-3, Math.round(a + .15)), Math.min(4, Math.round(b - .15))];
    const [x0, x1] = span(lo[0] + S1.look.dx, hi[0] + S1.look.dx), [y0, y1] = span(lo[1] + S1.look.dy, hi[1] + S1.look.dy); S1.cells = [];
    for (let b = Math.min(0, y0); b <= Math.max(0, y1); b++) for (let a = Math.min(0, x0); a <= Math.max(0, x1); a++) if (a || b) S1.cells.push([a, b]);
  };
  const ground = () => {   // the game hides what is under the floor: a model that would sink is lifted
    if (!S1.keepUp && view.n) put('dz', Math.min(1, Math.max(0, Math.round(-view.reach()[0][2] / FLOOR_UP * 1000) / 1000)));
  };
  const pick = async q => {
    S1.q = q; list(); $1('.mdlname').innerHTML = `<b>${esc(nm(q))}</b> <small class="muted">${esc(q.id)}</small>`;
    try { view.lying = q.lying !== undefined ? q.lying : (await api(modelUrl('model_info', q))).lying; await view.load(q); } catch (e) { $1('.mdlname').innerHTML += `<br><span class="msg bad">${esc(e.message)}</span>`; }
    if (alive() && S1.q === q) { ground(); show(); tell(); }
  };
  const list = () => {
    const cur = S1.q ? S1.q.id : look ? look.model : '';
    $1('[data-list]').innerHTML = S1.items.map((q, i) => `<button data-i="${i}" class="${q.id === cur ? 'on' : ''}" aria-pressed="${q.id === cur}" ${q.error ? 'disabled' : ''} title="${esc(q.id + (q.error ? ' — ' + t('mdl.broken') : ''))}">${q.error ? '<i class="noimg">×</i>' : `<img loading="lazy" alt="" src="${modelUrl('model_thumb', q)}">`}<small>${esc(nm(q))}</small></button>`).join('')
      + (S1.items.length < S1.total ? `<button data-more="1"><small>${esc(t('mdl.more', S1.total - S1.items.length))}</small></button>` : '');
    $1('[data-count]').textContent = t('mdl.found', S1.total);
    box.querySelectorAll('[data-i]').forEach(b => b.onclick = () => pick(S1.items[+b.dataset.i]));
    const more = $1('[data-more]'); if (more) more.onclick = () => load(true);
  };
  const load = async more => {
    const run = ++S1.run, src = $1('[data-src]');
    if (!more) $1('[data-count]').textContent = t('common.reading').replace(/<[^>]*>/g, '');
    try {
      const r = await api(`models?search=${encodeURIComponent($1('[data-q]').value.trim())}&source=${encodeURIComponent(src.value)}&offset=${more ? S1.items.length : 0}`);
      if (run !== S1.run || !alive()) return;
      S1.items = more ? S1.items.concat(r.items) : r.items; S1.total = r.total;
      if (src.options.length === 1) {
        src.innerHTML += r.sources.map(m => `<option value="${esc(m.id)}">${esc(m.name)}</option>`).join('');
        if (look && look.mod) { src.value = look.mod; if (src.value) return load(); }
      }
      const at = $1('[data-list]').scrollTop; list(); $1('[data-list]').scrollTop = more ? at : 0;
    } catch (e) { if (run === S1.run && alive()) $1('[data-count]').innerHTML = `<span class="msg bad">${esc(e.message)}</span>`; }
  };
  $1('[data-q]').oninput = e => { e.stopPropagation(); clearTimeout(S1.timer); S1.timer = setTimeout(() => load(), 250); };
  $1('[data-src]').onchange = e => { e.stopPropagation(); load(); };
  const put = (k, v, from) => {
    S1.look[k] = k === 'rot' ? (Math.round(v) % 360 + 360) % 360 : v;
    for (const a of ['r', 'n']) { const e = $1(`[data-${a}="${k}"]`); if (e !== from) e.value = S1.look[k]; }
  };
  const set = (k, v, from) => {
    if (!isFinite(v)) return;
    if (k === 'dz') S1.keepUp = true;
    put(k, v, from); if (k === 'scale') ground();
    show(); tell();
  };
  box.querySelectorAll('[data-r],[data-n]').forEach(e => e.oninput = () => set(e.dataset.r || e.dataset.n, e.value === '' ? NaN : +e.value, e));
  const cvs = $1('.mdlview'); let from = null;
  cvs.onpointerdown = e => { from = [e.clientX, e.clientY, S1.look.rot, view.tilt]; cvs.setPointerCapture(e.pointerId); };
  cvs.onpointermove = e => { if (!from) return; view.tilt = Math.max(5, Math.min(85, from[3] + (e.clientY - from[1]) / 2)); set('rot', from[2] - (e.clientX - from[0])); };
  cvs.onpointerup = cvs.onpointercancel = () => { from = null; view.tilt = 30; show(); };   // back to the game's angle
  drawCells(); show(); load();
  if (look) api(`model_info?id=${encodeURIComponent(look.model)}&mod=${encodeURIComponent(look.mod || '')}`).then(pick, e => { $1('.mdlname').innerHTML = `<span class="msg bad">${esc(e.message)}</span>`; });
  return {item: on => { view.item = on; ground(); show(); }};
}

// ------------------------------------------------------------------ how light falls
const SKY_TIMES = ['day', 'evening', 'night', 'own'];
function lightPanel(X, Y, Z) {
  stopPlacing(); if (S.view === '3d') setView('terrain');
  S.lightAt = {size: 32, time: 'night', sky: '#5a6a90', power: true, ...(S.lightAt || {}), x: X, y: Y, z: Z || 0};
  let box = $('#lightBox');
  if (!box) { box = document.createElement('section'); box.id = 'lightBox'; $('#mapwrap').appendChild(box); }
  const a = S.lightAt, sel = (id, rows, v, label) => `<label>${esc(label)}<select data-k="${id}">${rows.map(([k, s]) => `<option value="${k}" ${String(k) === String(v) ? 'selected' : ''}>${esc(s)}</option>`).join('')}</select></label>`;
  box.setAttribute('aria-label', t('light.title'));
  box.innerHTML = `<div class="row"><b>${esc(t('light.title'))}</b><button data-x="1" aria-label="${esc(t('light.close'))}">×</button></div>
    <div class="row">${sel('time', SKY_TIMES.map(k => [k, t(`light.time.${k}`)]), a.time, t('light.time'))}${sel('size', [16, 32, 64].map(n => [n, `${n}×${n}`]), a.size, t('light.size'))}
    <label>${esc(t('obj.level'))}<input type="number" data-k="z" min="-32" max="31" value="${a.z}"></label></div>
    <label data-sky="1" class="${a.time === 'own' ? '' : 'hidden'}">${esc(t('light.sky'))}<input type="color" data-k="sky" value="${a.sky}"></label>
    <label class="chk"><input type="checkbox" data-k="power" ${a.power ? 'checked' : ''}><span>${esc(t('light.power'))}</span></label>
    <p class="muted" data-say="1" role="status"></p>`;
  box.classList.remove('hidden');
  box.querySelector('[data-x]').onclick = lightOff;
  box.querySelectorAll('[data-k]').forEach(e => e.onchange = () => {
    const k = e.dataset.k; a[k] = k === 'power' ? e.checked : k === 'size' || k === 'z' ? +e.value : e.value;
    box.querySelector('[data-sky]').classList.toggle('hidden', a.time !== 'own'); lightCount();
  });
  lightCount();
}
function lightOff() { S.light = null; S.lightRun = (S.lightRun || 0) + 1; const b = $('#lightBox'); if (b) b.classList.add('hidden'); redraw(); }
function lightStale() {   // the map is another one now
  if (!S.light && !($('#lightBox') && !$('#lightBox').classList.contains('hidden'))) return;
  S.light = null; S.lightRun = (S.lightRun || 0) + 1; lightSay('', t('light.stale'), true);
}
function lightSay(cls, s, again) {
  const p = $('#lightBox [data-say]'); if (!p) return;
  p.className = cls ? 'msg ' + cls : 'muted'; p.innerHTML = esc(s) + (again ? ` <button>${esc(t('light.again'))}</button>` : '');
  if (again) p.querySelector('button').onclick = lightCount;
}
async function lightCount() {
  const a = S.lightAt, run = S.lightRun = (S.lightRun || 0) + 1; S.light = null; redraw(); lightSay('', t('light.wait'));
  try {
    const r = await api(`light?x=${a.x}&y=${a.y}&z=${a.z}&size=${a.size}&time=${a.time === 'own' ? 'night' : a.time}&power=${a.power}&mod_id=${encodeURIComponent(S.project.mod_id || '')}` + (a.time === 'own' ? '&sky=' + encodeURIComponent(a.sky) : ''));
    if (run !== S.lightRun) return;
    const c = document.createElement('canvas'), n = r.size; c.width = c.height = n;
    const g = c.getContext('2d'), d = g.createImageData(n, n);
    r.colors.forEach((row, j) => row.forEach((q, i) => { for (let k = 0; k < 3; k++) d.data[(j * n + i) * 4 + k] = q ? 255 * (.1 + .9 * q[k]) : 60; d.data[(j * n + i) * 4 + 3] = 255; }));
    g.putImageData(d, 0, 0); S.light = {...r, img: c};
    lightSay('', t('light.done', r.lamps, r.rooms, Math.round(r.dark * 100)) + (r.unseen ? ' ' + t('light.unseen', r.unseen) : '')); redraw();
  } catch (e) { if (run === S.lightRun) lightSay('bad', e.message, true); }
}
function drawLight() {
  const l = S.light; if (!l) return;
  const [x, y] = toScreen(l.x, l.y), w = l.size * S.s;
  ctx.save(); ctx.imageSmoothingEnabled = false; ctx.globalCompositeOperation = 'multiply'; ctx.drawImage(l.img, x, y, w, w); ctx.restore();
  ctx.save(); ctx.setLineDash([6, 4]); ctx.strokeStyle = '#ffd76e'; ctx.lineWidth = 1.5; ctx.strokeRect(x, y, w, w); ctx.restore();
}
function lightHere(X, Y) {   // for the line with coordinates
  const l = S.light, q = l && l.colors[Y - l.y] && l.colors[Y - l.y][X - l.x];
  return q ? ' · ' + t('light.here', q.map(v => Math.round(v * 100)).join(' / ')) : '';
}
