/* The people of the streets: rigged, motion-captured 3D humans (Microsoft Rocketbox, MIT licence) dressed for each place.
   tools/people/build_people.py writes one small data file per body, face and child into people/; a street loads only
   the ones it needs. Every scene asks for a person with actor(group, spec, where); nothing else has to know. */
import * as THREE from 'three';

const TAU = Math.PI * 2;
const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
const wrap = a => Math.atan2(Math.sin(a), Math.cos(a));
const ease = t => t * t * (3 - 2 * t);
const bytes = s => { const b = atob(s), u = new Uint8Array(b.length); for (let i = 0; i < b.length; i++) u[i] = b.charCodeAt(i); return u.buffer; };
const LEGS = ['Bip01_L_Thigh', 'Bip01_R_Thigh', 'Bip01_L_Calf', 'Bip01_R_Calf', 'Bip01_L_Foot', 'Bip01_R_Foot'];
const UP = new THREE.Vector3(0, 1, 0);

/* who lives where: faces that suit each street */
const FACES = {
  egypt: {m: ['12', '07', '02', '10', '04'], f: ['05', 'b1', '11', '07']},
  meso: {m: ['04', '07', '12', '02'], f: ['07', '05', '11', '12']},
  indus: {m: ['12', '04', '07'], f: ['b1', '11', '07', '05']},
  china: {m: ['09', '10', 'b2'], f: ['03', 's2', '11']},
  greece: {m: ['04', '02', '07', '21'], f: ['07', '12', '05', '08']},
  rome: {m: ['07', '02', '21', '04', '12'], f: ['12', '07', '05', '08']},
  maya: {m: ['12', '10', '09', '07', 'b2'], f: ['11', 's2', '03', '08']},
  inca: {m: ['10', '09', '12', 'b2', '07'], f: ['11', '08', 's2', '03']},
};
const ELDERS = ['g1', '05', '13'], BEARDED = ['04', 'g1', '04'], KIDS = ['male1', 'female1', 'male2'];

/* ---------------------------------------------------------------- reading the data files */
const scripts = {};
function fetchPack(name) {
  return scripts[name] ||= new Promise((ok, no) => {
    if (window.PEOPLE_DATA?.[name]) return ok(window.PEOPLE_DATA[name]);
    const s = document.createElement('script'); s.src = `people/${name}.js`;
    s.onload = () => ok(window.PEOPLE_DATA[name]);
    s.onerror = () => { delete scripts[name]; s.remove(); no(new Error('could not load ' + name)); };
    document.head.appendChild(s);
  });
}

const packs = {};
function pack(name) {
  return packs[name] ||= fetchPack(name).then(async data => {
    const textures = {};
    await Promise.all(Object.entries(data.tex || {}).map(async ([k, uri]) => {
      const img = new Image(); img.src = uri; await img.decode();
      const t = new THREE.Texture(img);
      t.flipY = false; t.anisotropy = 4; t.needsUpdate = true;
      if (!/(N|A|weave)$/.test(k)) t.colorSpace = THREE.SRGBColorSpace;
      t.wrapS = t.wrapT = THREE.RepeatWrapping;
      textures[k] = t;
    }));
    const bin = data.bin ? bytes(data.bin) : null;
    const meshes = {};
    for (const m of data.meshes || []) meshes[m.name] = {...m, bin, near: null, far: null};
    const clips = {};
    for (const [n, c] of Object.entries(data.clips || {})) {
      const rot = {};
      for (const [bone, [at, len]] of Object.entries(c.rot)) rot[bone] = Float32Array.from(new Int16Array(bin, at, len * 4), v => v / 32767);
      clips[n] = {...c, pos: new Float32Array(bin, c.pos, c.times.length * 3), rot, duration: c.times[c.times.length - 1] / c.fps};
    }
    return {textures, meshes, clips, rig: data.rig, fit: data.fit};
  }).catch(e => { delete packs[name]; throw e; });
}

function geometry(m) {
  const {bin, n} = m, g = new THREE.BufferGeometry();
  const attr = (name, arr, size) => g.setAttribute(name, new THREE.BufferAttribute(arr, size));
  attr('position', Float32Array.from(new Int16Array(bin, m.pos, n * 3), v => v / 8000), 3);
  attr('normal', Float32Array.from(new Int8Array(bin, m.nor, n * 3), v => v / 127), 3);
  attr('uv', Float32Array.from(new Int16Array(bin, m.uv, n * 2), v => v / 4096), 2);
  attr('skinIndex', Uint16Array.from(new Uint8Array(bin, m.j, n * 4)), 4);
  attr('skinWeight', Float32Array.from(new Uint8Array(bin, m.w, n * 4), v => v / 255), 4);
  if (m.col !== undefined) attr('color', Float32Array.from(new Uint8Array(bin, m.col, n * 3), v => v / 160), 3);
  g.setIndex(new THREE.BufferAttribute(new Uint16Array(bin, m.idx, m.t * 3).slice(), 1));
  const names = Object.keys(m.morph);
  if (names.length) {
    g.morphTargetsRelative = true;
    g.morphAttributes.position = names.map(name => {
      const [k, iAt, dAt] = m.morph[name], idx = new Uint16Array(bin, iAt, k), d = new Int16Array(bin, dAt, k * 3), full = new Float32Array(n * 3);
      for (let i = 0; i < k; i++) for (let c = 0; c < 3; c++) full[idx[i] * 3 + c] = d[i * 3 + c] / 20000;
      const a = new THREE.BufferAttribute(full, 3); a.name = name; return a;
    });
  }
  return g;
}

/* pieces that share a material are drawn in one go (fewer draw calls is what keeps a phone smooth) */
const unions = new Map();
function union(srcs) {
  if (srcs.length === 1) return srcs[0];
  const key = srcs.map(x => x.uid ||= ++union.n).join('+');
  let u = unions.get(key);
  if (!u) {
    const gs = srcs.map(x => x.far ||= geometry(x)), g = new THREE.BufferGeometry();
    for (const name of Object.keys(gs[0].attributes)) {
      const a = gs[0].attributes[name], out = new a.array.constructor(gs.reduce((n, x) => n + x.attributes[name].array.length, 0));
      let at = 0; for (const x of gs) { out.set(x.attributes[name].array, at); at += x.attributes[name].array.length; }
      g.setAttribute(name, new THREE.BufferAttribute(out, a.itemSize));
    }
    const idx = new Uint16Array(gs.reduce((n, x) => n + x.index.count, 0));
    let at = 0, base = 0;
    for (const x of gs) { for (const i of x.index.array) idx[at++] = i + base; base += x.attributes.position.count; }
    g.setIndex(new THREE.BufferAttribute(idx, 1));
    unions.set(key, u = {far: g, smooth: srcs[0].smooth, name: srcs[0].name});
  }
  return u;
}
union.n = 0;

/* close up, each triangle is split in four and the new points follow the curve of the surface (PN triangles) */
function rounded(g) {
  const P = g.attributes.position.array, N = g.attributes.normal.array, U = g.attributes.uv.array, J = g.attributes.skinIndex.array, W = g.attributes.skinWeight.array, C = g.attributes.color?.array;
  const I = g.index.array, n = P.length / 3, mids = new Map(), edges = [], tris = [];
  const mid = (a, b) => { const k = a < b ? a * 65536 + b : b * 65536 + a; let v = mids.get(k); if (v === undefined) { v = n + edges.length; mids.set(k, v); edges.push([a, b]); } return v; };
  for (let i = 0; i < I.length; i += 3) {
    const a = I[i], b = I[i + 1], c = I[i + 2], ab = mid(a, b), bc = mid(b, c), ca = mid(c, a);
    tris.push(a, ab, ca, ab, b, bc, ca, bc, c, ab, bc, ca);
  }
  const total = n + edges.length;
  const grow = (src, size, Type) => { const out = new Type(total * size); out.set(src); return out; };
  const p = grow(P, 3, Float32Array), no = grow(N, 3, Float32Array), u = grow(U, 2, Float32Array), j = grow(J, 4, Uint16Array), w = grow(W, 4, Float32Array), col = C && grow(C, 3, Float32Array);
  edges.forEach(([a, b], e) => {
    const v = n + e;
    let da = 0, db = 0;
    for (let c = 0; c < 3; c++) { const d = P[b * 3 + c] - P[a * 3 + c]; da += d * N[a * 3 + c]; db += d * N[b * 3 + c]; }
    const push = [0, 1, 2].map(c => -(N[a * 3 + c] * da - N[b * 3 + c] * db) / 8);
    const len = Math.hypot(...push), k = len > .004 ? .004 / len : 1;
    let l = 0;
    for (let c = 0; c < 3; c++) { p[v * 3 + c] = (P[a * 3 + c] + P[b * 3 + c]) / 2 + push[c] * k; no[v * 3 + c] = N[a * 3 + c] + N[b * 3 + c]; l += no[v * 3 + c] ** 2; }
    l = Math.sqrt(l) || 1; for (let c = 0; c < 3; c++) no[v * 3 + c] /= l;
    for (let c = 0; c < 2; c++) u[v * 2 + c] = (U[a * 2 + c] + U[b * 2 + c]) / 2;
    if (C) for (let c = 0; c < 3; c++) col[v * 3 + c] = (C[a * 3 + c] + C[b * 3 + c]) / 2;
    const acc = new Map();
    for (const q of [a, b]) for (let c = 0; c < 4; c++) if (W[q * 4 + c]) acc.set(J[q * 4 + c], (acc.get(J[q * 4 + c]) || 0) + W[q * 4 + c] / 2);
    const best = [...acc].sort((x, y) => y[1] - x[1]).slice(0, 4), sum = best.reduce((s, x) => s + x[1], 0) || 1;
    best.forEach(([bone, x], c) => { j[v * 4 + c] = bone; w[v * 4 + c] = x / sum; });
  });
  const out = new THREE.BufferGeometry();
  const attr = (name, arr, size) => out.setAttribute(name, new THREE.BufferAttribute(arr, size));
  attr('position', p, 3); attr('normal', no, 3); attr('uv', u, 2); attr('skinIndex', j, 4); attr('skinWeight', w, 4); if (C) attr('color', col, 3);
  out.setIndex(new THREE.BufferAttribute(total > 65535 ? new Uint32Array(tris) : new Uint16Array(tris), 1));
  if (g.morphAttributes.position) {
    out.morphTargetsRelative = true;
    out.morphAttributes.position = g.morphAttributes.position.map(m => {
      const full = grow(m.array, 3, Float32Array);
      edges.forEach(([a, b], e) => { for (let c = 0; c < 3; c++) full[(n + e) * 3 + c] = (m.array[a * 3 + c] + m.array[b * 3 + c]) / 2; });
      const a2 = new THREE.BufferAttribute(full, 3); a2.name = m.name; return a2;
    });
  }
  return out;
}

/* ---------------------------------------------------------------- materials */
const REF = new THREE.Color().setRGB(172 / 255, 122 / 255, 94 / 255, THREE.SRGBColorSpace);
function skinTint(hex) {
  const c = new THREE.Color(hex), grey = c.r * .3 + c.g * .59 + c.b * .11;
  c.lerp(new THREE.Color(grey, grey, grey), .14);
  return new THREE.Color(c.r / REF.r, c.g / REF.g, c.b / REF.b);
}
const mats = new Map();
function material(key, make) {
  let m = mats.get(key);
  if (!m) mats.set(key, m = make());
  return m;
}
/* the meshes carry no tangents, so the green channel of the normal maps is flipped, as three.js does for glTF */
const std = (o, k = 1) => new THREE.MeshStandardMaterial({metalness: 0, ...o, ...(o.normalMap ? {normalScale: new THREE.Vector2(k, -k)} : {})});

function ponchoTexture(base) {
  return material('ponchoTex' + base, () => {
    const c = document.createElement('canvas'); c.width = 128; c.height = 256;
    const g = c.getContext('2d');
    g.fillStyle = base; g.fillRect(0, 0, 128, 256);
    const band = (y, h, col) => { g.fillStyle = col; g.fillRect(0, y, 128, h); };
    for (const [y, h, col] of [[96, 5, '#e8d9b0'], [106, 14, '#d9a23c'], [124, 4, '#2b1a14'], [186, 26, '#2b1a14'], [192, 5, '#e8d9b0'], [200, 7, '#d9a23c'], [236, 10, '#e8d9b0']]) band(y, h, col);
    g.fillStyle = '#e8d9b0';
    for (let x = 0; x < 128; x += 16) { g.beginPath(); g.moveTo(x, 232); g.lineTo(x + 8, 220); g.lineTo(x + 16, 232); g.fill(); }
    for (let i = 0; i < 5200; i++) { g.fillStyle = `rgba(${Math.random() < .5 ? '0,0,0' : '255,255,255'},.09)`; g.fillRect(Math.random() * 128, Math.random() * 256, 3, 1); }
    const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.wrapS = THREE.RepeatWrapping; t.flipY = false;
    return t;
  });
}

/* ---------------------------------------------------------------- objects people wear and carry */
const geos = {};
const geo = (k, make) => geos[k] ||= make();
const flat = (color, o = {}) => material('flat' + color + JSON.stringify(o), () => new THREE.MeshStandardMaterial({color, roughness: .85, ...o}));
function piece(parent, g, m, x = 0, y = 0, z = 0) { const o = new THREE.Mesh(g, m); o.position.set(x, y, z); o.castShadow = true; parent.add(o); return o; }

function hat(kind, fit, spec, textures) {
  const g = new THREE.Group(), {y, z, rx, ry, rz} = fit;
  const cloth = color => material('hatcloth' + color, () => std({map: textures.linen, color, roughness: .9, side: THREE.DoubleSide}));
  const dome = (k, theta, color, grow, tilt = -.18) => {
    const o = piece(g, geo('dome' + theta, () => new THREE.SphereGeometry(1, 20, 10, 0, TAU, 0, Math.PI * theta)), cloth(color), 0, y, z - .004);
    o.scale.set(rx * grow, ry * (grow + .02), rz * grow); o.rotation.x = tilt; return o;
  };
  if (kind === 'bun') { const o = piece(g, geo('bun', () => new THREE.SphereGeometry(.052, 16, 12)), material('bunhair', () => new THREE.MeshStandardMaterial({color: '#140d09', roughness: .55})), 0, y + ry * .5, z - rz * .82); o.scale.set(1.15, .95, .9); }
  if (kind === 'cap') dome('cap', .4, spec.hatColor || '#2b2b33', 1.07);
  if (kind === 'chullo') {
    const color = spec.hatColor || '#b23b2d';
    dome('ch', .44, color, 1.09);
    for (const s of [-1, 1]) { const f = piece(g, geo('flap', () => new THREE.ConeGeometry(.04, .11, 8, 1, true).rotateX(Math.PI).scale(.35, 1, 1)), cloth(color), s * rx * 1.04, y - .06, z - .01); f.rotation.z = -s * .06; }
    piece(g, geo('tip', () => new THREE.ConeGeometry(.035, .07, 10)), cloth('#e6dcc2'), 0, y + ry * 1.12, z - .02);
  }
  if (kind === 'veil') {
    const color = spec.hatColor || '#e8dfcb';
    dome('veil', .36, color, 1.13);
    const side = piece(g, geo('veilside', () => new THREE.SphereGeometry(1, 20, 10, Math.PI / 2 + 1.05, TAU - 2.1, Math.PI * .3, Math.PI * .42)), cloth(color), 0, y, z - .006);
    side.scale.set(rx * 1.15, ry * 1.16, rz * 1.17);
    piece(g, geo('veilfall', () => new THREE.CylinderGeometry(.092, .15, .27, 20, 3, true, Math.PI * .55, Math.PI * .9)), cloth(color), 0, y - .17, z - .012);
  }
  if (kind === 'straw') piece(g, geo('straw', () => new THREE.ConeGeometry(.27, .12, 28, 1, true)), material('straw', () => std({map: textures.linen, color: '#d9b86a', roughness: .8, side: THREE.DoubleSide})), 0, y + ry * .95, z);
  if (kind === 'feather') {
    const band = piece(g, geo('band', () => new THREE.TorusGeometry(1, .14, 8, 28).rotateX(Math.PI / 2)), flat('#c9a23f', {metalness: .35, roughness: .4}), 0, y + ry * .42, z - .004);
    band.scale.set(rx * 1.02, .09, rz * 1.02);
    for (let i = -3; i <= 3; i++) {
      const f = piece(g, geo('feather', () => new THREE.SphereGeometry(.5, 10, 8).scale(.055, .34, .012).translate(0, .17, 0)), flat(i % 2 ? '#1f8a62' : '#c23b2e', {roughness: .6, side: THREE.DoubleSide}), i * .025, y + ry * .45, z - rz * .55 + Math.abs(i) * .006);
      f.rotation.set(-.35, 0, -i * .2);
    }
  }
  return g;
}

/* ---------------------------------------------------------------- what each person puts on */
function outfit(spec, female) {
  const d = spec.dress || 'tunic', top = spec.top, bottom = spec.bottom || '#efe9da';
  const wear = [], hide = new Set();
  const put = (mesh, mat, color) => wear.push([mesh, mat, color]);
  const cover = (...r) => r.forEach(x => hide.add(x));
  /* a belt is leather or dyed cloth, never a greyed copy of white linen */
  const shade = c => { const k = new THREE.Color(c), l = {}; k.getHSL(l); return l.l > .5 ? '#9c6b3f' : '#' + k.multiplyScalar(.55).getHexString(); };
  if (!female) {
    if (d === 'kilt') { put('kilt', 'pleats', bottom); if (spec.tab) { put('tab', 'trim', '#ffffff'); put('sash', 'sash', spec.sash || '#a8432b'); } else put('belt', 'sash', spec.sash || shade(bottom)); }
    else if (d === 'robe') { put('robe', 'linen', top || bottom); put('robeSkirt', 'linen', bottom); put('belt', 'sash', spec.sash || shade(bottom)); cover('torso', 'upperarms', 'forearms', 'thighs', 'shins'); }
    else if (d === 'toga') { put('tunic', 'linen', top || bottom); put('robeSkirt', 'linen', bottom); put('drape', 'linen', spec.drape || bottom); cover('torso', 'thighs', 'shins'); }
    else {
      put('tunicSkirt', 'linen', bottom);
      if (top) { put('tunic', 'linen', top); cover('torso'); }
      if (d === 'poncho') put('poncho', 'poncho', spec.poncho || '#a8392f');
      put('belt', 'sash', spec.sash || shade(bottom));
    }
  } else {
    if (d === 'sheath') { put('gown', 'linen', top || bottom); put('sheathSkirt', 'linen', bottom); }
    else { put('gown', 'linen', top || bottom); put('gownSkirt', 'linen', bottom); }
    cover('torso', 'thighs', 'shins');
    if (spec.sash) put('sash', 'sash', spec.sash); else if (d !== 'sheath') put('belt', 'sash', shade(bottom));
  }
  if (spec.collar) { put('collar', 'collar', '#ffffff'); put('bands', 'collar', '#ffffff'); }
  return {wear, hide};
}

/* ---------------------------------------------------------------- one person */
const qa = new THREE.Quaternion(), qb = new THREE.Quaternion(), qc = new THREE.Quaternion();
const v1 = new THREE.Vector3(), v2 = new THREE.Vector3(), v3 = new THREE.Vector3(), v4 = new THREE.Vector3(), v5 = new THREE.Vector3();

let blobMat;
function contactShadow() {
  if (!blobMat) {
    const c = document.createElement('canvas'); c.width = c.height = 64;
    const g = c.getContext('2d'), gr = g.createRadialGradient(32, 32, 2, 32, 32, 31);
    gr.addColorStop(0, '#fff'); gr.addColorStop(.55, '#999'); gr.addColorStop(1, '#000');
    g.fillStyle = gr; g.fillRect(0, 0, 64, 64);
    blobMat = new THREE.MeshBasicMaterial({color: '#2a1c0c', transparent: true, opacity: .3, depthWrite: false, alphaMap: new THREE.CanvasTexture(c)});
  }
  return new THREE.Mesh(geo('blob', () => new THREE.PlaneGeometry(.95, .95).rotateX(-Math.PI / 2)), blobMat);
}

/* pick who plays this part: faces take turns so neighbours never match */
function cast(spec, civ, seat) {
  if (spec.child) { const id = KIDS[seat.kid++ % KIDS.length]; return {child: id, female: id.startsWith('female')}; }
  const female = spec.female ?? (spec.dress === 'sheath' || spec.dress === 'long');
  const pools = FACES[civ] || FACES.egypt;
  let head = spec.head;
  if (!head && !female) {
    const grey = (spec.hair && /^#[89ab]/i.test(spec.hair)) || (spec.beard && /^#[89ab]/i.test(spec.beard)) || spec.hair === null;
    if (grey) head = spec.beard ? 'g1' : ELDERS[seat.old++ % ELDERS.length];
    else if (spec.beard) head = BEARDED[seat.beard++ % BEARDED.length];
  }
  head ||= pools[female ? 'f' : 'm'][(female ? seat.f++ : seat.m++) % pools[female ? 'f' : 'm'].length];
  return {head, female};
}

class Person {
  constructor(spec, role, who, body, head, cloth) {
    this.spec = spec; this.role = role; this.who = who;
    const rig = (body.rig), clips = body.clips;
    this.clips = clips;
    const root = this.root = new THREE.Group(); root.name = 'person';
    const model = this.model = new THREE.Group(); root.add(model);
    const height = who.child ? 1 : (who.female ? .955 : .945) * (spec.size || 1) * (1 + (role.vary || 0));
    this.scale = height; model.scale.setScalar(height);
    const bones = rig.map(b => { const o = new THREE.Bone(); o.name = b.n; o.quaternion.fromArray(b.q); o.position.fromArray(b.t); return o; });
    rig.forEach((b, i) => (b.p < 0 ? model : bones[b.p]).add(bones[i]));
    const skeleton = this.skeleton = new THREE.Skeleton(bones, rig.map(b => new THREE.Matrix4().fromArray(b.inv)));
    this.bones = Object.fromEntries(bones.map(b => [b.name, b]));
    this.rest = bones.map(b => [b, b.quaternion.clone(), b.position.clone()]);
    this.parts = []; this.faces = []; this.near = false;
    const identity = new THREE.Matrix4();
    const queue = [];
    const add = (src, m) => { if (src) queue.push([src, m]); };
    const place = (src, m) => {
      src.far ||= geometry(src);
      const mesh = new THREE.SkinnedMesh(src.far, m);
      mesh.bind(skeleton, identity); mesh.boundingSphere = new THREE.Sphere(new THREE.Vector3(0, .9, 0), 1.5); mesh.receiveShadow = true;
      if (src.far.morphAttributes.position) { mesh.morphTargetDictionary = {}; mesh.morphTargetInfluences = src.far.morphAttributes.position.map((a, i) => { mesh.morphTargetDictionary[a.name] = i; return 0; }); this.faces.push(mesh); }
      model.add(mesh); this.parts.push({mesh, src});
      return mesh;
    };

    const skin = spec.skin || '#a9693f', tint = skinTint(skin), tk = tint.getHexString() + tint.r.toFixed(2);
    const skinMat = (owner, name, t, extra = {}) => material(owner + name + tk + (extra.vertexColors ? 'v' : ''), () => { const m = std({map: t[name], ...(t[name + 'N'] ? {normalMap: t[name + 'N']} : {}), roughness: .62, ...extra}); m.color.copy(tint); return m; });
    const hairMat = (owner, t) => material(owner + 'hair', () => std({map: t.hair, alphaMap: t.hairA, alphaTest: .42, side: THREE.DoubleSide, roughness: .7}));
    const C = cloth.textures;
    const clothMat = (kind, color) => material(kind + color, () => {
      if (kind === 'collar') return std({map: C.collar, roughness: .42, metalness: .18, side: THREE.DoubleSide});
      if (kind === 'poncho') return std({map: ponchoTexture(color), normalMap: C.weave, roughness: .95, side: THREE.DoubleSide}, .7);
      const map = kind === 'pleats' ? C.pleats : kind === 'trim' ? C.trim : C.linen;
      return std({map, color, normalMap: C.weave, roughness: .9, side: THREE.DoubleSide}, .45);
    });

    if (who.child) {
      const t = body.textures, meshes = body.meshes, own = 'child' + who.child;
      const m = n => meshes[n];
      add(m('skin'), skinMat(own, 'body', t));
      add(m('head'), skinMat(own, 'head', t));
      /* what the child already wears stays on, dyed as a darker under-layer beneath the tunic */
      add(m('clothes'), material(own + 'clothes' + spec.bottom, () => std({map: t.clothes, color: new THREE.Color(spec.bottom || '#e6dcc2').multiply(new THREE.Color('#b08d68')), roughness: .92, side: THREE.DoubleSide})));
      add(m('shoes'), flat(spec.shoe || '#7a5334'));
      if (m('hair')) add(m('hair'), hairMat(own, t));
      add(m('tunic'), clothMat('linen', spec.top || spec.bottom || '#e6dcc2'));
      add(m('tunicSkirt'), clothMat('linen', spec.bottom || '#e6dcc2'));
      add(m('belt'), clothMat('sash', spec.sash || '#8a4a2f'));
      this.fit = null;
    } else {
      const sex = who.female ? 'f' : 'm', t = body.textures, {wear, hide} = outfit(spec, who.female);
      for (const [name, src] of Object.entries(body.meshes)) if (name.startsWith('skin_') && !hide.has(name.slice(5))) add(src, skinMat('body' + sex, 'body', t));
      if (body.meshes.chest) add(body.meshes.chest, skinMat('body' + sex, 'chest', t, {vertexColors: true}));
      const hid = who.head, ht = head.textures;
      for (const [name, src] of Object.entries(head.meshes)) add(src, name === 'hair' ? hairMat('h' + sex + hid, ht) : skinMat('h' + sex + hid, 'head', ht, {vertexColors: src.col !== undefined}));
      for (const [mesh, kind, color] of wear) add(body.meshes[mesh], clothMat(kind, color));
      this.fit = head.fit;
      /* headwear sits on the head bone, placed in the body's own measurements */
      const hb = bones.findIndex(b => b.name === 'Bip01_Head');
      if (spec.hat && this.fit) { const h = hat(spec.hat, this.fit, spec, C); h.matrixAutoUpdate = false; h.matrix.copy(skeleton.boneInverses[hb]); bones[hb].add(h); }
    }
    const groups = new Map();
    for (const [src, m] of queue) {
      src.far ||= geometry(src);
      const alone = src.far.morphAttributes.position, key = alone ? src : [m.uuid, !!src.smooth, !!src.far.attributes.color].join();
      if (!groups.has(key)) groups.set(key, {m, srcs: []});
      groups.get(key).srcs.push(src);
    }
    for (const {m, srcs} of groups.values()) place(union(srcs), m);
    const blob = contactShadow(); blob.position.y = .012; root.add(blob); this.blob = blob;
    this.setup();
  }

  setup() {
    const {spec, role} = this, r = this.root;
    this.phase = role.phase || 0;
    this.time = 0; this.clip = null; this.from = null; this.t0 = Math.random() * 10;
    this.blink = {next: .5 + Math.random() * 3, t: -1}; this.mouth = {next: 0, shape: null, w: 0, cur: {}};
    this.look = {yaw: 0, pitch: 0, w: 0}; this.cool = 0; this.wait = 0; this.greeted = false; this.smile = 0;
    this.eyes = ['Bip01_REye', 'Bip01_LEye'].filter(n => this.bones[n]).map(n => [this.bones[n], this.bones[n].quaternion.clone()]);
    this.props = {};
    const y = role.y || 0;
    if (role.path) {
      const P = role.path, segs = []; let len = 0;
      for (let i = 0; i + 1 < P.length; i++) { const d = Math.hypot(P[i + 1][0] - P[i][0], P[i + 1][1] - P[i][1]); segs.push([i, len, d]); len += d; }
      let dist = (this.phase * len * 2) % (len * 2); const back = dist > len; if (back) dist = len * 2 - dist;
      const [i, at, d] = segs.find(s => dist <= s[1] + s[2]) || segs[segs.length - 1], k = (dist - at) / d;
      this.goal = back ? i : i + 1; this.dir = back ? -1 : 1;
      const x = role.at ? role.at[0] : P[i][0] + (P[i + 1][0] - P[i][0]) * k, z = role.at ? role.at[1] : P[i][1] + (P[i + 1][1] - P[i][1]) * k;
      r.position.set(x, y, z);
      const g = P[this.goal];
      this.heading = role.at ? role.face : Math.atan2(g[0] - x, g[1] - z);
      const fast = (role.speed || .85) > 1.5;
      this.gait = fast && this.clips.run ? 'run' : 'walk';
      this.rate = clamp((role.speed || .85) / (this.clips[this.gait].speed * this.scale), .62, 1.25);
      this.play(this.gait, {time: this.phase * this.clips[this.gait].duration});
    } else {
      r.position.set(role.at[0], y, role.at[1]);
      this.heading = role.face || 0;
      const work = role.work || 'hands', pose = role.pose || 'stand';
      const name = pose === 'sit' ? 'sit' : pose === 'kneel' ? 'crouch' : work === 'knead' ? 'work' : work === 'hammer' ? 'hammer' : work === 'talk' ? (this.phase > .25 ? 'listen' : 'talk') : work === 'wave' ? 'wave' : (this.phase > .5 ? 'breathe' : 'idle');
      this.base = this.clips[name] ? name : 'idle';
      this.play(this.base, {time: (this.phase % 1) * this.clips[this.base].duration});
    }
    this.root.rotation.y = this.heading;
    this.carry();
    this.sample();
    if (role.pose === 'sit') {                                  // a low stool under anyone who sits
      this.root.updateMatrixWorld(true);
      const p = this.bones.Bip01_Pelvis.getWorldPosition(v1), h = Math.max(.12, p.y - y - .11);
      const s = new THREE.Group(); s.position.copy(this.root.worldToLocal(p.clone())); s.position.y = 0; this.root.add(s);
      piece(s, geo('seat', () => new THREE.CylinderGeometry(.2, .2, .06, 16)), flat('#7d5a36'), 0, h - .03, -.02);
      for (const [x, z] of [[-.12, -.1], [.12, -.1], [0, .1]]) piece(s, geo('leg', () => new THREE.CylinderGeometry(.022, .03, 1, 8)), flat('#6a4a2c'), x, h / 2 - .03, z - .02).scale.y = h - .04;
    }
  }

  /* things held: they are placed from the bones every time he moves, and the arms reach for them */
  carry() {
    const c = this.spec.carry, work = this.role.work, r = this.root, add = () => { const g = new THREE.Group(); r.add(g); return g; };
    if (c === 'jar') {
      const g = this.props.jar = add();
      piece(g, geo('jar', () => new THREE.LatheGeometry([[0, 0], [.07, .005], [.14, .08], [.16, .17], [.14, .25], [.07, .31], [.062, .36], [.085, .375], [.07, .39]].map(a => new THREE.Vector2(...a)), 24)), flat('#b5653a', {roughness: .7, side: THREE.DoubleSide}));
    }
    if (c === 'basket') {
      const g = this.props.basket = add();
      piece(g, geo('basket', () => new THREE.CylinderGeometry(.2, .14, .14, 20, 3, true)), flat('#b98a48', {side: THREE.DoubleSide}));
      piece(g, geo('rim', () => new THREE.TorusGeometry(.2, .014, 8, 28).rotateX(Math.PI / 2)), flat('#8a6434'), 0, .07, 0);
      piece(g, geo('bottom', () => new THREE.CircleGeometry(.14, 20).rotateX(-Math.PI / 2)), flat('#8a6434'), 0, -.068, 0);
      for (let i = 0; i < 11; i++) piece(g, geo('fruit', () => new THREE.SphereGeometry(.05, 12, 10)), flat(this.spec.goods || '#d9a53c', {roughness: .55}), Math.cos(i * 2.4) * .026 * Math.sqrt(i) * 1.6, .045 + (i < 4 ? .035 : 0), Math.sin(i * 2.4) * .026 * Math.sqrt(i) * 1.6);
    }
    if (c === 'sack') {
      const g = this.props.sack = add();
      const s = piece(g, geo('sack', () => { const s = new THREE.SphereGeometry(.17, 20, 16), p = s.attributes.position; for (let i = 0; i < p.count; i++) { const x = p.getX(i), y = p.getY(i), z = p.getZ(i), k = 1 + .07 * Math.sin(x * 41) * Math.sin(y * 37) * Math.sin(z * 43 + 1); p.setXYZ(i, x * k, (y < 0 ? y * .8 : y) * k, z * k * .8); } s.computeVertexNormals(); return s; }), flat('#b39b6e', {roughness: .95}));
      s.rotation.z = -.35;
      piece(g, geo('neck', () => new THREE.CylinderGeometry(.03, .05, .08, 10)), flat('#a58c60'), .07, .17, 0).rotation.z = -.5;
    }
    if (c === 'bales') {
      const g = this.props.yoke = add();
      piece(g, geo('yoke', () => new THREE.CylinderGeometry(.022, .022, 1.42, 10).rotateZ(Math.PI / 2)), flat('#8a6238'));
      this.props.loads = [-.64, .64].map(x => {
        const h = add();
        for (const a of [0, 2.1, 4.2]) { const s = piece(h, geo('cord', () => new THREE.CylinderGeometry(.005, .005, .47, 5)), flat('#5a4326'), Math.cos(a) * .065, -.21, Math.sin(a) * .065); s.rotation.set(-Math.sin(a) * .28, 0, Math.cos(a) * .28); }
        piece(h, geo('load', () => new THREE.CylinderGeometry(.15, .11, .17, 18)), flat('#b98a48'), 0, -.5, 0);
        piece(h, geo('loadtop', () => new THREE.SphereGeometry(.14, 16, 10, 0, TAU, 0, Math.PI / 2)), flat('#cdb27a'), 0, -.43, 0).scale.y = .5;
        return {h, x};
      });
    }
    if (c === 'staff') { const g = this.props.staff = add(); piece(g, geo('staff', () => new THREE.CylinderGeometry(.018, .023, 1.62, 10).translate(0, .81, 0)), flat('#7a5a38')); }
    if (work === 'hammer') {
      const g = this.props.mallet = add();
      piece(g, geo('handle', () => new THREE.CylinderGeometry(.018, .018, .28, 8)), flat('#7a5a38'), 0, .08, 0);
      piece(g, geo('mhead', () => new THREE.CylinderGeometry(.045, .045, .13, 14).rotateX(Math.PI / 2)), flat('#8d8578'), 0, .22, 0);
    }
    if (work === 'write') { const g = this.props.tablet = add(); piece(g, geo('tablet', () => new THREE.BoxGeometry(.24, .016, .18)), flat('#d8c59a')); const s = this.props.stylus = add(); piece(s, geo('stylus', () => new THREE.CylinderGeometry(.005, .004, .17, 8).translate(0, .07, 0)), flat('#8a6a3a')).rotation.set(.5, 0, -.4); }
  }
  /* a bone's place measured from his own feet, before scaling */
  local(name, out) { return this.root.worldToLocal(this.bones[name].getWorldPosition(out)); }
  /* two-bone reach: bend the elbow so the hand lands on a point given in the figure's own space */
  reach(side, x, y, z, poleX = 0, poleY = -1, poleZ = -.3) {
    const up = this.bones[`Bip01_${side}_UpperArm`], fore = this.bones[`Bip01_${side}_Forearm`], hand = this.bones[`Bip01_${side}_Hand`];
    const S = up.getWorldPosition(new THREE.Vector3()), E = fore.getWorldPosition(new THREE.Vector3()), H = hand.getWorldPosition(new THREE.Vector3());
    const T = this.root.localToWorld(new THREE.Vector3(x, y, z));
    const a = S.distanceTo(E), b = E.distanceTo(H), to = T.clone().sub(S), d = clamp(to.length(), Math.abs(a - b) + .01, a + b - .004);
    to.normalize();
    const pole = new THREE.Vector3(poleX, poleY, poleZ).applyQuaternion(this.root.quaternion);
    pole.addScaledVector(to, -pole.dot(to)).normalize();
    const cos = clamp((a * a + d * d - b * b) / (2 * a * d), -1, 1);
    const elbow = S.clone().addScaledVector(to, a * cos).addScaledVector(pole, a * Math.sqrt(1 - cos * cos));
    const aim = (bone, from, want) => {
      qa.setFromUnitVectors(v4.copy(from).normalize(), v5.copy(want).normalize());
      bone.parent.getWorldQuaternion(qb);
      bone.quaternion.premultiply(qc.copy(qb).invert().multiply(qa).multiply(qb));
      bone.updateWorldMatrix(false, true);
    };
    aim(up, E.sub(S), elbow.clone().sub(S));
    const E2 = fore.getWorldPosition(new THREE.Vector3()), H2 = hand.getWorldPosition(new THREE.Vector3());
    aim(fore, H2.sub(E2), T.sub(E2));
  }
  holdings() {
    const P = this.props, s = this.scale, fit = this.fit;
    if (!Object.keys(P).length) return;
    this.root.updateMatrixWorld(true);
    const sh = this.local('Bip01_Neck', new THREE.Vector3()), hip = this.local('Bip01_Pelvis', new THREE.Vector3());
    const walking = this.name === 'walk' || this.name === 'run' || this.name === 'start' || this.name === 'stop';
    if (P.jar) {
      const head = this.local('Bip01_Head', v1), top = head.y + (fit ? (fit.y + fit.ry - fit.eye + .075) * s : .17);
      P.jar.position.set(head.x, top - .012, head.z); P.jar.scale.setScalar(s);
      this.reach('R', head.x - .145 * s, top + .17 * s, head.z + .01, -1, -.2, .1);
    }
    if (P.basket) {
      P.basket.position.set(hip.x, hip.y + .16 * s, hip.z + .27 * s); P.basket.scale.setScalar(s);
      for (const [side, k] of [['L', 1], ['R', -1]]) this.reach(side, hip.x + k * .2 * s, hip.y + .12 * s, hip.z + .25 * s, k, -.6, -.6);
    }
    if (P.sack) {
      P.sack.position.set(sh.x + .19 * s, sh.y + .11 * s, sh.z - .06 * s); P.sack.scale.setScalar(s);
      this.reach('L', sh.x + .27 * s, sh.y + .2 * s, sh.z + .06 * s, .8, -1, .5);
    }
    if (P.yoke) {
      const y = sh.y - .015 * s; P.yoke.position.set(sh.x, y, sh.z - .085 * s); P.yoke.scale.setScalar(s);
      for (const {h, x} of P.loads) { h.position.set(sh.x + x * s, y, sh.z - .085 * s); h.scale.setScalar(s); h.rotation.z = walking ? Math.sin(this.time * 6 + x) * .05 : 0; }
      for (const [side, k] of [['L', 1], ['R', -1]]) this.reach(side, sh.x + k * .43 * s, y + .01, sh.z - .05 * s, k * .2, -1, .2);
    }
    if (P.staff) {
      const swing = walking ? Math.sin(this.time / this.clip.duration * TAU) * .13 : 0;
      const x = -.3 * s, z = hip.z + .2 * s + swing;
      this.reach('R', x, hip.y + .2 * s, z, -.7, -1, -.5);
      const hand = this.local('Bip01_R_Finger1', v1);
      P.staff.position.set(hand.x, 0, hand.z); P.staff.rotation.x = -swing * .7; P.staff.scale.setScalar(s);
    }
    if (P.mallet) { const hand = this.local('Bip01_R_Finger1', v1); P.mallet.position.copy(hand); const e = this.local('Bip01_R_Forearm', v2); P.mallet.quaternion.setFromUnitVectors(UP, v3.copy(hand).sub(e).normalize().add(v4.set(0, .9, .2)).normalize()); }
    if (P.tablet) {
      const t = this.t0 + this.time, y = hip.y + .16 * s, z = hip.z + .27 * s;
      P.tablet.position.set(hip.x + .03, y, z); P.tablet.rotation.x = .25;
      this.reach('L', hip.x + .15 * s, y - .02, z - .04, 1, -.5, -.4);
      this.reach('R', hip.x - .05 * s + Math.sin(t * 7) * .012 + Math.sin(t * .9) * .03, y + .05, z + Math.cos(t * 9) * .008, -1, -.6, -.4);
      P.stylus.position.copy(this.local('Bip01_R_Finger1', v1));
    }
  }

  /* switch motions; the old pose is kept and faded out so nothing pops */
  play(name, {time = 0, blend = .32, then} = {}) {
    if (this.clip) {
      const p = this.bones.Bip01_Pelvis;
      this.from = {q: {}, pos: p.position.clone()};
      for (const n in this.clip.rot) if (this.bones[n]) this.from.q[n] = (this.pose?.[n] || this.bones[n].quaternion).clone();
    }
    this.name = name; this.clip = this.clips[name]; this.time = time; this.fade = 0; this.blendFor = this.from ? blend : 0; this.then = then;
    this.pose = null;
  }
  /* a motion that carries him somewhere has ended: move the whole figure there */
  commit() {
    const c = this.clip, p = this.bones.Bip01_Pelvis;
    this.root.updateMatrixWorld(true);
    const world = p.getWorldPosition(v1), wq = p.getWorldQuaternion(qa);
    if (c.move) {
      const [dx, dz] = c.move, h = this.heading, s = this.scale;
      this.root.position.x += (dx * Math.cos(h) + dz * Math.sin(h)) * s;
      this.root.position.z += (-dx * Math.sin(h) + dz * Math.cos(h)) * s;
    }
    if (c.yaw) this.heading = wrap(this.heading + c.yaw);
    this.root.rotation.y = this.heading; this.root.updateMatrixWorld(true);
    p.parent.worldToLocal(world); p.position.copy(world);
    p.parent.getWorldQuaternion(qb).invert(); p.quaternion.copy(qb.multiply(wq));
  }
  sample() {
    const c = this.clip, T = c.times, f = clamp(this.time * c.fps, 0, T[T.length - 1]);
    let lo = 0, hi = T.length - 1; while (hi - lo > 1) { const m = (lo + hi) >> 1; if (T[m] <= f) lo = m; else hi = m; }
    const i = lo, j = Math.min(i + 1, T.length - 1), k = j > i ? clamp((f - T[i]) / (T[j] - T[i]), 0, 1) : 0;
    for (const n in c.rot) {
      const a = c.rot[n], b = this.bones[n]; if (!b) continue;
      if (a.length === 4) b.quaternion.fromArray(a);
      else b.quaternion.fromArray(a, i * 4).slerp(qc.fromArray(a, j * 4), k);
    }
    const p = this.bones.Bip01_Pelvis, P = c.pos;
    p.position.set(P[i * 3], P[i * 3 + 1], P[i * 3 + 2]).lerp(v3.set(P[j * 3], P[j * 3 + 1], P[j * 3 + 2]), k);
    if (this.fade < this.blendFor) {
      const w = 1 - ease(this.fade / this.blendFor);
      for (const n in this.from.q) this.bones[n].quaternion.slerp(this.from.q[n], w);
      p.position.lerp(this.from.pos, w);
    }
    this.pose = null;
  }
  /* the walk frame whose legs look most like a given pose, so steps join up */
  phaseLike(clipName, frame) {
    const w = this.clips.walk, o = this.clips[clipName], at = frame < 0 ? o.times.length - 1 : 0;
    let best = 0, bd = -1;
    for (let i = 0; i < w.times.length - 1; i++) {
      let d = 0;
      for (const n of LEGS) {
        const A = w.rot[n], B = o.rot[n]; qa.fromArray(A, A.length === 4 ? 0 : i * 4); qb.fromArray(B, B.length === 4 ? 0 : at * 4);
        d += Math.abs(qa.dot(qb));
      }
      if (d > bd) { bd = d; best = i; }
    }
    return w.times[best] / w.fps;
  }
  turnTo(want, then) {
    let d = wrap(want - this.heading);
    if (Math.abs(d) < .6) return false;
    let name;
    if (Math.abs(d) > 2.35) { name = 'turnL'; if (d < 0) d += TAU; }
    else name = d > 0 ? 'turnL90' : 'turnR90';
    if (!this.clips[name]) name = 'turnL';
    this.residual = wrap(d - this.clips[name].yaw);
    this.play(name, {then});
    return true;
  }

  bearing() { const g = this.role.path[this.goal], p = this.root.position; return {want: Math.atan2(g[0] - p.x, g[1] - p.z), left: Math.hypot(g[0] - p.x, g[1] - p.z)}; }
  nextGoal() {
    const n = this.role.path.length;
    if (this.goal + this.dir < 0 || this.goal + this.dir >= n) { this.dir *= -1; this.goal += this.dir; return true; }
    this.goal += this.dir; return false;
  }

  move(dt, dist, toViewer, camera) {
    const r = this.root, greet = this.spec.greet, off = wrap(toViewer - this.heading);
    this.cool -= dt;
    const engaged = greet && dist < (this.greeted ? 5.2 : Math.abs(off) < 1.2 ? 4.2 : 2.2);
    const inWay = !greet && !!camera && dist < 1.05 && Math.abs(off) < .8;
    const c = this.clip;
    this.fade += dt;
    if (this.name === 'walk' || this.name === 'run') {
      this.time = (this.time + dt * this.rate) % c.duration;
      const {want, left} = this.bearing(), turn = wrap(want - this.heading);
      const v = c.speed * this.scale * this.rate * dt * (Math.abs(turn) > 1.3 ? .25 : 1);
      this.heading += clamp(turn, -dt * (this.name === 'run' ? 5 : 2.6), dt * (this.name === 'run' ? 5 : 2.6));
      r.position.x += Math.sin(this.heading) * v; r.position.z += Math.cos(this.heading) * v; r.rotation.y = this.heading;
      const isEnd = this.goal + this.dir < 0 || this.goal + this.dir >= this.role.path.length;
      if (this.name === 'run') { if (left < .7) this.nextGoal(); return; }
      const stopLen = this.clips.stop.move[1] * this.scale, meet = engaged && this.cool <= 0;
      if (!isEnd && left < .45) this.nextGoal();
      else if (inWay) { this.play('idle', {blend: .4}); this.waiting = true; }
      else if ((isEnd && left < stopLen + .1) || meet) {
        const phase = this.phaseLike('stop', 0), gap = Math.abs(this.time - phase);
        if (Math.min(gap, c.duration - gap) <= dt * 1.2 || isEnd && left < stopLen) { this.atEnd = !meet; this.play('stop', {blend: .2, then: 'arrived'}); }
      }
      return;
    }
    this.time += dt;
    if (this.time >= c.duration) {
      if (c.kind === 'loop') this.time %= c.duration;
      else {
        const then = this.then, was = this.name;
        if (c.move) this.commit();
        if (was === 'start') this.play('walk', {time: this.phaseLike('start', -1), blend: .22});
        else { this.play('idle', {blend: .35}); this.wait = 0; this.after = then; }
      }
    } else if (c.yaw && this.residual) { this.heading += this.residual * dt / c.duration; r.rotation.y = this.heading; }
    if (this.name === 'idle') {
      this.wait += dt;
      if (this.waiting) { if (!inWay && this.wait > .6) { this.waiting = false; this.play(this.gait, {blend: .4}); } return; }
      if (engaged) {
        if (Math.abs(off) > .6) { if (this.wait > .2) this.turnTo(toViewer, this.greeted ? 'chat' : 'greet'); }
        else if (!this.greeted && this.wait > .35) { this.greeted = true; this.play('wave', {then: 'chat'}); this.smile = 2.6; }
        else if (this.after === 'chat') { this.after = null; this.play('talk', {time: .8, blend: .5, then: 'rest'}); }
        else if (this.after === 'rest' && this.wait > 5) { this.after = null; this.play('look', {then: 'chat'}); }
        else if (!this.after && this.wait > 6) this.after = 'chat';
      } else {
        this.greeted = false;
        if (this.atEnd) { this.nextGoal(); this.atEnd = false; }
        if (this.wait > 1.4) { const {want} = this.bearing(); if (!this.turnTo(want, 'go')) { this.heading = want; r.rotation.y = want; this.play('start', {blend: .25}); } }
      }
    } else if ((!engaged || Math.abs(off) > 1.45) && (this.name === 'talk' || this.name === 'wave')) { if (!engaged) this.cool = 4; else this.after = 'chat'; this.play('idle', {blend: .5}); this.wait = 0; }
  }
  /* someone who stays put: keeps at the task, or takes turns speaking and listening */
  stay(dt) {
    const c = this.clip, work = this.role.work, sitting = this.role.pose === 'sit';
    this.time += dt * (this.name === 'work' || this.name === 'hammer' ? .9 + this.phase * .2 : 1); this.fade += dt;
    if (this.time < c.duration) return;
    if (work === 'talk' && !sitting && this.role.pose !== 'kneel') this.play(this.name === 'talk' || this.name === 'talk2' ? 'listen' : (Math.random() < .5 ? 'talk' : 'talk2'), {blend: .6, time: .3});
    else if (work === 'wave') this.play(this.name === 'wave' ? 'idle' : 'wave', {blend: .5});
    else if (this.base === 'idle' || this.base === 'breathe') { const next = this.name === this.base && Math.random() < .4 ? 'look' : this.base; this.play(next, {blend: .6}); }
    else this.time %= c.duration;                      // work loops
  }

  update(dt, camera) {
    const root = this.root, eye = camera?.position;
    const dx = eye ? eye.x - root.position.x : 0, dz = eye ? eye.z - root.position.z : 99;
    const dist = Math.hypot(dx, dz), far = eye ? eye.distanceTo(root.position) : 99;
    this.detail(far);
    root.visible = !eye || (dist > .42 && far < 120);
    /* far away, pose him only now and then */
    this.owed = (this.owed || 0) + dt; this.tick = (this.tick || 0) + 1;
    if (far > 22 && this.tick % 3) return;
    dt = Math.min(.15, this.owed); this.owed = 0;
    if (this.role.path) this.move(dt, dist, Math.atan2(dx, dz), camera); else this.stay(dt);
    this.sample();
    this.holdings();
    if (far < 14) this.face(dt, camera, dist); else if (this.look.w > .01) this.look.w = 0;
  }
  detail(far) {
    const near = this.near ? far < 6 : far < 5;
    if (near !== this.near) {
      this.near = near;
      for (const {mesh, src} of this.parts) {
        if (!src.smooth) continue;
        const g = near ? (src.near ||= rounded(src.far)) : src.far;
        if (mesh.geometry !== g) mesh.geometry = g;
      }
    }
    const casts = far < 12;
    if (casts !== this.casts) { this.casts = casts; for (const {mesh} of this.parts) mesh.castShadow = casts; }
  }
  face(dt, camera, dist) {
    const b = this.bones, watching = !!camera && dist < 6.5 && this.name !== 'look';
    this.root.updateMatrixWorld(true);
    let yaw = 0, pitch = 0, w = 0;
    if (watching) {
      b.Bip01_Head.getWorldPosition(v1); v2.copy(camera.position).sub(v1);
      const rel = wrap(Math.atan2(v2.x, v2.z) - this.heading);
      const busy = this.name === 'work' || this.name === 'hammer' || this.role.work === 'write';
      if (Math.abs(rel) < 1.7) { yaw = clamp(rel, -1.0, 1.0); pitch = clamp(Math.atan2(v2.y - .08, Math.hypot(v2.x, v2.z)), -.35, .35); w = busy ? (dist < 3 ? .8 : .25) : this.role.path && !this.spec.greet ? .6 : this.name === 'walk' ? .75 : 1; }
    }
    const L = this.look, k = Math.min(1, dt * 3.2);
    L.yaw += (yaw - L.yaw) * k; L.pitch += (pitch - L.pitch) * k; L.w += (w - L.w) * k;
    /* neck then head turn toward the viewer, in world space so bone axes don't matter */
    const right = v3.set(Math.cos(this.heading), 0, -Math.sin(this.heading)).clone();
    this.pose = {Bip01_Neck: b.Bip01_Neck.quaternion.clone(), Bip01_Head: b.Bip01_Head.quaternion.clone()};
    const turn = (bone, ay, ap) => {
      qa.setFromAxisAngle(UP, ay); qb.setFromAxisAngle(right, -ap);
      const delta = qa.multiply(qb);
      bone.parent.getWorldQuaternion(qc); const pw = qc.clone();
      bone.quaternion.premultiply(pw.clone().invert().multiply(delta).multiply(pw));
      bone.updateMatrixWorld(true);
    };
    turn(b.Bip01_Neck, L.yaw * .35 * L.w, L.pitch * .35 * L.w); turn(b.Bip01_Head, L.yaw * .45 * L.w, L.pitch * .45 * L.w);
    /* eyes make up the rest of the way, with small flicks */
    this.flick = (this.flick || 0) - dt;
    if (this.flick <= 0) { this.flick = .5 + Math.random() * 1.6; this.jx = (Math.random() - .5) * .07; this.jy = (Math.random() - .5) * .04; }
    for (const [bone, restQ] of this.eyes) {
      bone.quaternion.copy(restQ); bone.parent.updateMatrixWorld(true);
      turn(bone, clamp((L.yaw - L.yaw * .8 * L.w) * L.w + (this.jx || 0), -.3, .3), clamp(L.pitch * .2 * L.w + (this.jy || 0), -.15, .15));
    }
    /* blink */
    const B = this.blink; B.next -= dt;
    if (B.next <= 0 && B.t < 0) B.t = 0;
    let lid = 0;
    if (B.t >= 0) {
      B.t += dt; lid = B.t < .07 ? B.t / .07 : Math.max(0, 1 - (B.t - .07) / .11);
      if (B.t > .18) { B.t = -1; B.next = Math.random() < .15 ? .2 : 2 + Math.random() * 3.5; }
    }
    /* the mouth moves while speaking */
    const m = this.mouth, speaking = this.name === 'talk' || this.name === 'talk2' || (this.role.work === 'talk' && this.role.pose === 'sit' && Math.sin((this.t0 + this.time) * .8) > 0);
    const SHAPES = ['AA_VI_10_aa', 'AA_VI_11_E', 'AA_VI_13_O', 'AA_VI_14_U', 'AA_VI_01_PP', 'AA_VI_02_FF'];
    m.next -= dt;
    if (speaking && m.next <= 0) {
      m.shape = Math.random() < .14 ? null : SHAPES[Math.random() * SHAPES.length | 0]; m.w = .22 + Math.random() * .33; m.next = .09 + Math.random() * .1;
      if (Math.random() < .04) { m.shape = null; m.next = .5 + Math.random() * .5; }
    }
    if (!speaking) m.shape = null;
    this.smile = Math.max(0, this.smile - dt);
    const relaxed = .1 + lid * .9, soft = clamp(this.smile, 0, 1) * .55 + (watching && this.name !== 'walk' ? .14 : 0);
    const want = {AK_09_EyeBlinkLeft: relaxed, AK_10_EyeBlinkRight: relaxed, AK_44_MouthSmileLeft: soft, AK_45_MouthSmileRight: soft, AK_03_BrowInnerUp: clamp(this.smile, 0, 1) * .35, AK_25_JawOpen: 0};
    for (const s of SHAPES) { m.cur[s] = (m.cur[s] || 0) + ((m.shape === s ? m.w : 0) - (m.cur[s] || 0)) * Math.min(1, dt * 22); want[s] = m.cur[s]; }
    for (const mesh of this.faces) for (const name in want) { const i = mesh.morphTargetDictionary[name]; if (i !== undefined) mesh.morphTargetInfluences[i] = want[name]; }
  }
}

/* ---------------------------------------------------------------- asking for people */
const seats = new WeakMap();
const seatOf = group => { let s = seats.get(group); if (!s) seats.set(group, s = {m: 0, f: 0, old: 0, beard: 0, kid: 0, n: 0}); return s; };

async function assemble(who) {
  const cloth = pack('cloth');
  if (who.child) return Promise.all([pack('child_' + who.child), null, cloth]);
  const sex = who.female ? 'f' : 'm';
  return Promise.all([pack('body_' + sex), pack(`head_${sex}${who.head}`), cloth]);
}
function later(group, promise) { (group.userData.pending ||= []).push(promise); }

/* a person with something to do; returns an update(t, dt, camera) function */
export function actor(group, spec, {at, path, pose = 'stand', face = 0, speed = .85, phase = 0, y = 0, work = 'hands'} = {}) {
  const seat = seatOf(group), n = seat.n++, who = cast(spec, group.userData.civ, seat);
  const role = {at, path, pose, face, speed, phase, y, work, vary: ((n * 37) % 11 - 5) / 170};
  let person = null;
  later(group, assemble(who).then(([body, head, cloth]) => {
    person = new Person(spec, role, who, body, head, cloth);
    person.root.userData.person = person;
    group.add(person.root); group.userData.ready?.();
  }).catch(e => console.warn('person', e.message)));
  return (t, dt, camera) => {
    if (!person || !(dt > 0)) return;
    person.update(dt, camera);
    /* the sun's shadows are otherwise still: refresh them while someone is near */
    if (camera && person.casts) group.userData.shadowDirty = true;
  };
}

/* a figure that never moves: a statue, a head on a pillar or a carving, cast from the same bodies */
export function statue(group, {spec = {}, at, face = 0, scale = 1, pose = 'idle', color = '#cdbc98', metal = 0, rough = .85, headOnly = false, flat: relief, raise} = {}) {
  const seat = seatOf(group), who = cast(spec, group.userData.civ, seat);
  later(group, assemble(who).then(([body, head, cloth]) => {
    const person = new Person({...spec, carry: undefined}, {at: [at[0], at[2]], y: at[1], face, pose: pose === 'sit' ? 'sit' : 'stand', phase: 0, work: 'hands'}, who, body, head, cloth);
    person.name = person.base = pose === 'sit' ? 'sit' : 'idle'; person.clip = person.clips[person.name]; person.time = 0; person.from = null; person.blendFor = 0;
    person.sample();
    if (raise) { person.root.updateMatrixWorld(true); person.reach('R', -.36, 1.72, .2, -1, -.3, -.2); person.holdRaised = piece(person.root, geo('spear', () => new THREE.CylinderGeometry(.018, .018, 2.5, 8)), flat('#c9a23f', {metalness: .5, roughness: .35}), -.37, 1.45, .24); }
    const stone = material('statue' + color + metal + rough, () => new THREE.MeshStandardMaterial({color, metalness: metal, roughness: rough, side: THREE.DoubleSide}));
    person.root.remove(person.blob);
    person.parts.forEach(({mesh, src}) => {
      /* hair keeps its cut-out shape, or carved curls turn into solid spikes */
      mesh.material = src.name === 'hair' ? material('statuehair' + stone.uuid + mesh.material.uuid, () => Object.assign(stone.clone(), {alphaMap: mesh.material.alphaMap, alphaTest: .42})) : stone;
      mesh.castShadow = false; mesh.frustumCulled = false;
      if (headOnly && src.name !== 'head' && src.name !== 'hair') mesh.visible = false;
      else if (src.smooth && !relief) mesh.geometry = src.near ||= rounded(src.far);
    });
    person.root.traverse(o => { if (o.isMesh && !o.isSkinnedMesh) o.material = o.material === flat('#7d5a36') || o.material === flat('#6a4a2c') ? stone : o.material; });
    person.model.scale.multiplyScalar(scale);
    if (relief) person.root.scale.z = relief;
    group.add(person.root); group.userData.ready?.();
  }).catch(e => console.warn('statue', e.message)));
}
