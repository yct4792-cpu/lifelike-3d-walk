"""Make the lifelike people for every street from the Microsoft Rocketbox library (MIT).
  pip install bpy pillow numpy
  python3 tools/people/build_people.py RB_DIR ANIM_DIR data/people [only]
RB_DIR: the avatars' *_facial.fbx and textures; ANIM_DIR: the f_*/m_* .max.fbx motions
(github.com/microsoft/Microsoft-Rocketbox, Assets/Avatars and Assets/Animations).

Written out, one small script per part, each setting window.PEOPLE_DATA[name]:
  cloth.js            woven textures shared by everyone
  body_m.js body_f.js skeleton, motions, bare body and the clothes cut to fit it
  head_<id>.js        one face (with its own hair and expressions)
  child_<id>.js       one child, kept fully dressed, with motions fitted to its size"""
import base64, io, json, math, os, sys
import numpy as np
from PIL import Image, ImageFilter, ImageDraw
import bpy
from mathutils import Vector, Matrix, Quaternion
from mathutils.bvhtree import BVHTree

RB, ANIM, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
ONLY = sys.argv[4].split(',') if len(sys.argv) > 4 else None
os.makedirs(OUT, exist_ok=True)
rng = np.random.default_rng(5)
C = Matrix.Rotation(-math.pi / 2, 4, 'X')                       # Blender Z-up to the page's Y-up
C3 = np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0]], float)
KEEP = ['AK_09_EyeBlinkLeft', 'AK_10_EyeBlinkRight', 'AK_25_JawOpen', 'AA_VI_01_PP', 'AA_VI_02_FF', 'AA_VI_10_aa',
        'AA_VI_11_E', 'AA_VI_13_O', 'AA_VI_14_U', 'AK_44_MouthSmileLeft', 'AK_45_MouthSmileRight', 'AK_03_BrowInnerUp']
FACE = ('Eye', 'Jaw', 'Lip', 'Tongue', 'Mouth', 'Masseter', 'Caninus', 'Cheek', 'Brow', 'Nose', 'Nub')
REF = np.array([172., 122., 94.])                               # the skin tone every texture is brought to; the page tints from it
# short id -> avatar whose face and hair are used
HEADS_M = {'21': 'Sports_Male_01', '02': 'Male_Adult_02', '04': 'Male_Adult_04', '05': 'Male_Adult_05', '07': 'Male_Adult_07',
           '09': 'Male_Adult_09', '10': 'Male_Adult_10', '12': 'Male_Adult_12', '13': 'Male_Adult_13', '15': 'Male_Adult_15',
           'b2': 'Business_Male_02', 'g1': 'Gardener_Male_01'}
HEADS_F = {'03': 'Female_Adult_03', '05': 'Female_Adult_05', '07': 'Female_Adult_07', '08': 'Female_Adult_08', '11': 'Female_Adult_11',
           '12': 'Female_Adult_12', 's2': 'Sports_Female_02', 'b1': 'Business_Female_01'}
OLD = ('05', '13', 'g1')                                        # these keep their grey
CHILDREN = ['Male_Child_01', 'Male_Child_02', 'Female_Child_01']
ADULT_CLIPS = {'idle': ('idle_neutral_01', 'loop', 360), 'breathe': ('idle_breathe_01', 'loop', 0), 'look': ('idle_look_around_01', 'once', 0),
               'walk': ('walk_neutral_01', 'walk', 0), 'start': ('walk_start', 'move', 0), 'stop': ('walk_stop', 'move', 0),
               'turnL': ('turn_left_180', 'turn', 0), 'turnL90': ('turn_left_90', 'turn', 0), 'turnR90': ('turn_right_90', 'turn', 0),
               'talk': ('gestic_talk_relaxed_01', 'once', 360), 'talk2': ('gestic_talk_neutral_01', 'once', 360),
               'listen': ('gestic_listen_neutral_01', 'once', 300), 'wave': ('wave_01', 'once', 0),
               'sit': ('sit_chair_idle_neutral_01', 'loop', 300), 'work': ('work_table', 'loop', 300), 'hammer': ('work_mid', 'loop', 300),
               'crouch': ('crouch_idle', 'loop', 240), 'run': ('run_neutral', 'walk', 0)}
CHILD_CLIPS = ['idle', 'breathe', 'walk', 'run', 'start', 'stop', 'turnL', 'turnL90', 'turnR90', 'wave', 'talk']

def smooth(a, b, x):
    t = min(1.0, max(0.0, (x - a) / (b - a)))
    return t * t * (3 - 2 * t)

# ================================================================ meshes held as plain data
class Mesh:
    def __init__(self):
        self.V, self.F, self.M, self.UV, self.W, self.S = [], [], [], [], [], {}

    def add_vert(self, co, w, shapes=None):
        self.V.append(Vector(co)); self.W.append(w)
        for n in self.S: self.S[n].append(Vector((0, 0, 0)) if shapes is None else shapes.get(n, Vector((0, 0, 0))))
        return len(self.V) - 1

    def select(self, keep):
        out, idx = Mesh(), {}
        out.S = {n: [] for n in self.S}
        for fi, f in enumerate(self.F):
            if not keep(fi): continue
            tri = []
            for v in f:
                if v not in idx:
                    idx[v] = len(out.V); out.V.append(self.V[v].copy()); out.W.append(dict(self.W[v]))
                    for n in self.S: out.S[n].append(self.S[n][v].copy())
                tri.append(idx[v])
            out.F.append(tri); out.M.append(self.M[fi]); out.UV.append(list(self.UV[fi]))
        return out

    def clip(self, point, normal, where=None):
        """cut along a plane and drop what lies on the far side of the normal (only for faces that 'where' picks)"""
        p0, n = Vector(point), Vector(normal).normalized()
        d = [(v - p0).dot(n) for v in self.V]
        cuts, F, M, UV = {}, [], [], []
        def cut(a, b):
            key = (min(a, b), max(a, b))
            if key not in cuts:
                i, j = key; t = d[i] / (d[i] - d[j])
                w = {g: self.W[i].get(g, 0) * (1 - t) + self.W[j].get(g, 0) * t for g in set(self.W[i]) | set(self.W[j])}
                sh = {s: self.S[s][i].lerp(self.S[s][j], t) for s in self.S}
                cuts[key] = self.add_vert(self.V[i].lerp(self.V[j], t), w, sh)
                d.append(0.0)
            return cuts[key]
        for fi, f in enumerate(self.F):
            if (where and not where(fi)) or all(d[v] <= 1e-7 for v in f):
                F.append(f); M.append(self.M[fi]); UV.append(self.UV[fi]); continue
            if all(d[v] >= -1e-7 for v in f): continue
            poly = []
            for k in range(3):
                a, b = f[k], f[(k + 1) % 3]
                ua, ub = self.UV[fi][k], self.UV[fi][(k + 1) % 3]
                if d[a] <= 1e-7: poly.append((a, ua))
                if (d[a] < -1e-7 and d[b] > 1e-7) or (d[a] > 1e-7 and d[b] < -1e-7):
                    t = d[a] / (d[a] - d[b])
                    poly.append((cut(a, b), ua.lerp(ub, t)))
            for k in range(1, len(poly) - 1):
                F.append([poly[0][0], poly[k][0], poly[k + 1][0]]); M.append(self.M[fi]); UV.append([poly[0][1], poly[k][1], poly[k + 1][1]])
        self.F, self.M, self.UV = F, M, UV
        return self.select(lambda fi: True)

    def normals(self):
        acc = {}
        key = lambda c: (round(c.x, 4), round(c.y, 4), round(c.z, 4))
        for f in self.F:
            a, b, c = (self.V[i] for i in f)
            n = (b - a).cross(c - a)
            for i in f:
                k = key(self.V[i]); acc[k] = acc.get(k, Vector()) + n
        return [acc.get(key(v), Vector((0, 0, 1))).normalized() for v in self.V]

    def centre(self, fi):
        a, b, c = (self.V[i] for i in self.F[fi])
        return (a + b + c) / 3

    def top_bone(self, fi):
        acc = {}
        for i in self.F[fi]:
            for g, w in self.W[i].items(): acc[g] = acc.get(g, 0) + w
        return max(acc, key=acc.get) if acc else ''

# ================================================================ reading an avatar
def apply_world(arm, meshes):
    mw_arm = arm.matrix_world.copy()
    mws = [m.matrix_world.copy() for m in meshes]
    arm.animation_data_clear()
    for pb in arm.pose.bones: pb.matrix_basis = Matrix()
    arm.data.transform(mw_arm); arm.matrix_world = Matrix()
    for m, mw in zip(meshes, mws):
        m.parent = None
        m.data.transform(mw, shape_keys=True); m.matrix_world = Matrix()

def read_avatar(name):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.fbx(filepath=f'{RB}/{name}_facial.fbx')
    arm = next(o for o in bpy.data.objects if o.type == 'ARMATURE')
    ob = max((o for o in bpy.data.objects if o.type == 'MESH'), key=lambda o: len(o.data.vertices))
    apply_world(arm, [ob])
    me = ob.data
    m = Mesh()
    basis = me.shape_keys.key_blocks['Basis'] if me.shape_keys else None
    groups = [g.name for g in ob.vertex_groups]
    for v in me.vertices:
        co = basis.data[v.index].co.copy() if basis else v.co.copy()
        m.V.append(co); m.W.append({groups[g.group]: g.weight for g in v.groups if g.weight > 1e-4})
    if basis:
        for kn in KEEP:
            k = me.shape_keys.key_blocks.get(kn)
            if k: m.S[kn] = [k.data[i].co - basis.data[i].co for i in range(len(me.vertices))]
    uvl = me.uv_layers.active.data
    mats = [x.name.split('_')[-1].split('.')[0] for x in me.materials]   # head / body / opacity
    for p in me.polygons:
        loops = list(p.loop_indices)
        for k in range(1, len(loops) - 1):
            tri = [loops[0], loops[k], loops[k + 1]]
            m.F.append([me.loops[i].vertex_index for i in tri]); m.UV.append([uvl[i].uv.copy() for i in tri]); m.M.append(mats[p.material_index])
    bones = [(b.name, b.parent.name if b.parent else None, b.matrix_local.copy()) for b in arm.data.bones]
    return m, bones

# ================================================================ packing
class Blob:
    def __init__(self): self.b = bytearray()
    def add(self, arr):
        while len(self.b) % 4: self.b.append(0)
        at = len(self.b); self.b += arr.tobytes(); return at

def pack_mesh(blob, m, bone_index, name, mat, normals=None, **extra):
    N = normals or m.normals()
    verts, index, tris = [], {}, []
    for fi, f in enumerate(m.F):
        tri = []
        for k, v in enumerate(f):
            uv = m.UV[fi][k]
            key = (v, round(uv.x, 4), round(uv.y, 4))
            if key not in index: index[key] = len(verts); verts.append((v, uv))
            tri.append(index[key])
        tris.append(tri)
    assert len(verts) < 65536
    P = np.array([C3 @ np.array(m.V[v]) for v, _ in verts])
    Nn = np.array([C3 @ np.array(N[v]) for v, _ in verts])
    UV = np.array([[uv.x, 1 - uv.y] for _, uv in verts])
    J = np.zeros((len(verts), 4), np.uint8); Wt = np.zeros((len(verts), 4), np.uint8)
    for i, (v, _) in enumerate(verts):
        best = sorted(m.W[v].items(), key=lambda kv: -kv[1])[:4] or [('Bip01 Pelvis', 1)]
        tot = sum(x for _, x in best)
        q = [round(x / tot * 255) for _, x in best]; q[0] += 255 - sum(q)
        for k, ((g, _), w) in enumerate(zip(best, q)): J[i, k] = bone_index[g]; Wt[i, k] = w
    if getattr(m, 'tint', None):
        extra['col'] = blob.add(np.array([np.clip(np.array(m.tint[v]) * 160, 0, 255) for v, _ in verts], np.uint8))
    out = {'name': name, 'mat': mat, 'n': len(verts), 't': len(tris),
           'pos': blob.add(np.round(P * 8000).astype('<i2')), 'nor': blob.add(np.round(Nn * 127).astype('i1')),
           'uv': blob.add(np.round(UV * 4096).astype('<i2')), 'j': blob.add(J), 'w': blob.add(Wt),
           'idx': blob.add(np.array(tris, '<u2')), 'morph': {}, **extra}
    for s, deltas in m.S.items():
        D = np.array([C3 @ np.array(deltas[v]) for v, _ in verts])
        hit = np.nonzero(np.abs(D).max(1) > 2e-4)[0]
        if len(hit): out['morph'][s] = [len(hit), blob.add(hit.astype('<u2')), blob.add(np.round(D[hit] * 20000).astype('<i2'))]
    return out

def rig_data(bones):
    rest = {n: M for n, _, M in bones}
    index = {n: i for i, (n, _, _) in enumerate(bones)}
    out = []
    for n, p, M in bones:
        local = (rest[p].inverted() @ M) if p else (C @ M)
        q = local.to_quaternion(); t = local.to_translation()
        W = C @ M
        out.append({'n': n.replace(' ', '_'), 'p': index[p] if p else -1, 'q': [round(q.x, 6), round(q.y, 6), round(q.z, 6), round(q.w, 6)],
                    't': [round(x, 5) for x in t], 'inv': [round(x, 6) for col in W.inverted().transposed() for x in col]})
    return out, index

# ================================================================ motions, re-posed onto a skeleton
def read_motion(fname, bones, keep_names):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.fbx(filepath=f'{ANIM}/{fname}.max.fbx')
    new = [o for o in bpy.data.objects if o not in before]
    src = next(o for o in new if o.type == 'ARMATURE')
    act = src.animation_data.action
    f0, f1 = (int(round(x)) for x in act.frame_range)
    rest = {n: M for n, _, M in bones}
    scale = rest['Bip01 Pelvis'].to_translation().z / (src.matrix_world @ src.data.bones['Bip01 Pelvis'].head_local).z
    frames = []
    for f in range(f0, f1 + 1):
        bpy.context.scene.frame_set(f)
        W = src.matrix_world.copy()
        rot, pos = {}, {}
        for n in keep_names:
            pb = src.pose.bones.get(n)
            if pb is None: continue
            M = W @ pb.matrix
            rot[n] = M.to_quaternion().normalized(); pos[n] = M.to_translation() * scale
        frames.append((rot, pos))
    for o in new: bpy.data.objects.remove(o)
    for a in list(bpy.data.actions): bpy.data.actions.remove(a)
    return frames

def heading(fr):
    lr = fr[1]['Bip01 L Thigh'] - fr[1]['Bip01 R Thigh']
    fwd = Vector((lr.y, -lr.x))
    return math.atan2(fwd.x, -fwd.y)

def bake(fname, kind, limit, bones):
    rest = {n: M for n, _, M in bones}
    parent = {n: p for n, p, _ in bones}
    order = [n for n, _, _ in bones]
    BONES = [n for n in order if not any(k in n for k in FACE)]
    fr = read_motion(fname, bones, BONES)
    if limit and len(fr) > limit: fr = fr[:limit]
    p = [f[1]['Bip01 Pelvis'].copy() for f in fr]
    n = len(fr)
    yaw0 = heading(fr[0])
    vel = Vector((0, 0, 0))
    if kind == 'walk':
        d = p[-1] - p[0]; d.z = 0
        yaw0 = math.atan2(d.x, -d.y)
        vel = d / (n - 1)
    Q = Quaternion((0, 0, 1), -yaw0)
    origin = Vector((p[0].x, p[0].y, 0))
    rest_p = rest['Bip01 Pelvis'].to_translation()
    rest_min = min(rest['Bip01 L Toe0'].to_translation().z, rest['Bip01 R Toe0'].to_translation().z)
    if kind == 'walk':
        mean = Vector((sum((q - origin - vel * k).x for k, q in enumerate(p[:-1])) / (n - 1),
                       sum((q - origin - vel * k).y for k, q in enumerate(p[:-1])) / (n - 1), 0))
    out_rot, out_pos, feet = {b: [] for b in BONES}, [], []
    for k, (rot, pos) in enumerate(fr):
        pp = pos['Bip01 Pelvis'] - origin - vel * k
        if kind == 'walk': pp = Q @ (pp - mean)
        else:
            if kind in ('loop', 'once'): pp.x -= (p[0] - origin).x; pp.y -= (p[0] - origin).y
            pp = Q @ pp + Vector((rest_p.x, rest_p.y, 0))
        pose = {}
        for b in order:
            par = parent[b]
            pre = (pose[par] @ (rest[par].inverted() @ rest[b])) if par else rest[b]
            if b in out_rot and b in rot:
                pose[b] = Matrix.LocRotScale(pp if b == 'Bip01 Pelvis' else pre.to_translation(), Q @ rot[b], None)
            else:
                pose[b] = pre
        feet.append(min(pose[t].to_translation().z for t in ('Bip01 L Toe0', 'Bip01 R Toe0', 'Bip01 L Foot', 'Bip01 R Foot')))
        for b in BONES:
            par = parent[b]
            local = (pose[par].inverted() @ pose[b]) if par else (C @ pose[b])
            q = local.to_quaternion().normalized()
            if out_rot[b] and q.dot(out_rot[b][-1]) < 0: q.negate()
            out_rot[b].append(q)
        out_pos.append(C @ pose['Bip01 Pelvis'].to_translation())
    lift = rest_min - float(np.percentile(feet, 15))
    for q in out_pos: q.y += lift
    meta = {'frames': n, 'fps': 30, 'kind': kind}
    if kind == 'walk': meta['speed'] = round(vel.length * 30, 4)
    if kind in ('move', 'turn'):
        d = out_pos[-1] - out_pos[0]; meta['move'] = [round(d.x, 4), round(d.z, 4)]
    if kind == 'turn':
        total, prev = 0.0, heading(fr[0])
        for f in fr[1:]:
            h = heading(f); total += math.atan2(math.sin(h - prev), math.cos(h - prev)); prev = h
        meta['yaw'] = round(total, 4)
    return meta, out_rot, out_pos

def motions(blob, bones, sex, names):
    clips = {}
    for name in names:
        fname, kind, limit = ADULT_CLIPS[name]
        meta, rots, poss = bake(f'{sex}_{fname}', kind, limit, bones)
        step = 1 if meta['frames'] < 100 else 2
        idx = list(range(0, meta['frames'], step))
        if idx[-1] != meta['frames'] - 1: idx.append(meta['frames'] - 1)
        meta['times'] = idx
        meta['pos'] = blob.add(np.array([[*poss[k]] for k in idx], '<f4'))
        meta['rot'] = {}
        for b, qs in rots.items():
            a = np.array([[qs[k].x, qs[k].y, qs[k].z, qs[k].w] for k in idx])
            if np.abs(a - a[0]).max() < .002: a = a[:1]
            meta['rot'][b.replace(' ', '_')] = [blob.add(np.round(a * 32767).astype('<i2')), len(a)]
        clips[name] = meta
        print('  motion', sex, name, meta['frames'], meta.get('speed', ''), meta.get('yaw', ''))
    return clips

# ================================================================ textures
def b64(im, q=84):
    b = io.BytesIO(); im.save(b, 'JPEG', quality=q, optimize=True)
    return 'data:image/jpeg;base64,' + base64.b64encode(b.getvalue()).decode()

def tga(n): return Image.open(f'{RB}/{n}.tga').convert('RGB')
def blur(a, r): return np.asarray(Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(r)), float)
LUM = np.array([.3, .59, .11])

def mask_of(m, faces, size, grow=0):
    """the parts of the texture that these faces use"""
    im = Image.new('L', (size, size), 0); d = ImageDraw.Draw(im)
    for fi in faces: d.polygon([(u.x * size, (1 - u.y) * size) for u in m.UV[fi]], fill=255, outline=255)
    if grow: im = im.filter(ImageFilter.MaxFilter(grow * 2 + 1))
    return np.asarray(im, float) / 255

def skin_gain(img, m, faces):
    size = img.shape[0]
    pts = []
    for fi in faces:
        for u in m.UV[fi]:
            x, y = min(size - 1, max(0, int(u.x * size))), min(size - 1, max(0, int((1 - u.y) * size)))
            pts.append(img[y, x])
    return REF / np.median(np.array(pts), axis=0)

def head_texture(prefix, m, sex, black_hair=True, shave=False):
    size = 2048
    img = np.asarray(tga(f'{prefix}_head_color'), float)
    head = [i for i in range(len(m.F)) if m.M[i] == 'head']
    eyes = [i for i in head if m.top_bone(i) in ('Bip01 REye', 'Bip01 LEye')]
    eye_z = float(np.mean([m.centre(i).z for i in eyes]))
    eye_y = float(np.mean([m.centre(i).y for i in eyes]))
    cheeks = [i for i in head if .028 < abs(m.centre(i).x) < .062 and eye_z - .075 < m.centre(i).z < eye_z - .018 and m.centre(i).y < eye_y + .03 and i not in eyes]
    gain = skin_gain(img, m, cheeks)
    lum = img @ LUM
    skin_l = float(np.median(lum[mask_of(m, cheeks, size) > .5]))
    yy, xx = np.mgrid[0:size, 0:size] / size * 900
    patches = ((xx < 215) & (yy > 565)) | ((xx >= 180) & (xx < 325) & (yy > 755))      # mouth and eyeball patches of the layout
    interior = patches | (mask_of(m, eyes, size) > .5)
    out = img * gain
    scalp = [i for i in head if (m.centre(i).z > eye_z + .055) or (m.centre(i).y > eye_y + .075 and m.centre(i).z > eye_z - .08)]
    hm = blur(mask_of(m, scalp, size, 3) * 255, 6) / 255
    brows = [i for i in head if eye_z + .008 < m.centre(i).z < eye_z + .042 and m.centre(i).y < eye_y + .025 and abs(m.centre(i).x) < .065]
    bm_ = blur(mask_of(m, brows, size, 2) * 255, 4) / 255
    if shave:                                                    # fade a modern goatee into the surrounding skin
        d = lambda cx, cy, rx, ry: np.clip((1.35 - np.sqrt(((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2)) / .7, 0, 1)
        ok = ((lum > 128) & (img[..., 0] > img[..., 2] + 30)).astype(float)
        ref = blur(out * ok[..., None], 28) / np.clip(blur(ok * 255, 28)[..., None] / 255, .05, 1)
        beard = np.clip(d(450, 392, 118, 78) - d(450, 366, 56, 20) - d(450, 316, 36, 20), 0, 1)[..., None]
        out = out * (1 - beard * .8) + ref * beard * .8
    if black_hair:
        dark = np.clip((skin_l * .8 - lum) / 35, 0, 1)
        hair = np.clip(dark * np.maximum(hm, .0) + hm * np.clip((skin_l * 1.02 - lum) / 45, 0, 1) * .6, 0, 1) * (~interior)
        hair = blur(hair * 255, 2) / 255
        black = np.stack([lum * .25, lum * .21, lum * .19], -1) + 6
        out = out * (1 - hair[..., None]) + black * hair[..., None]
        out *= 1 - (bm_ * np.clip((skin_l - lum) / 60, 0, 1) * .45)[..., None]
    out[interior] = img[interior]
    eye_patch = (xx >= 180) & (xx < 325) & (yy > 755)
    out[eye_patch] *= .84
    iris_d = np.clip((1.5 - np.sqrt((xx - 237) ** 2 + (yy - 840) ** 2) / 19) / .4, 0, 1) * np.clip((195 - lum) / 40, 0, 1)
    out = out * (1 - iris_d[..., None]) + np.stack([lum * .52, lum * .31, lum * .19], -1) * iris_d[..., None]
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8))

def body_texture(prefix, m, faces):
    img = np.asarray(tga(f'{prefix}_body_color'), float)
    arms = [i for i in faces if 'Forearm' in m.top_bone(i)]
    return Image.fromarray(np.clip(img * skin_gain(img, m, arms), 0, 255).astype(np.uint8))

def linen(tint):
    n = 512
    warp = blur(rng.normal(128, 60, (n, 1)).repeat(n, 1)[..., None].repeat(3, 2), .8)[..., 0] - 128
    weft = blur(rng.normal(128, 60, (1, n)).repeat(n, 0)[..., None].repeat(3, 2), .8)[..., 0] - 128
    weave = np.sin(np.arange(n) * math.pi / 2)
    mottle = blur(rng.normal(128, 90, (n, n, 1)).repeat(3, 2), 14)[..., 0] - 128
    h = warp * .5 + weft * .5 + (weave[None, :] * weave[:, None]) * 14 + rng.normal(0, 7, (n, n))
    col = np.array(tint, float)[None, None, :] + h[..., None] * .10 + mottle[..., None] * .8
    gx, gy = np.roll(h, -1, 1) - np.roll(h, 1, 1), np.roll(h, -1, 0) - np.roll(h, 1, 0)
    nrm = np.stack([-gx / 90, gy / 90, np.ones_like(h)], -1); nrm /= np.linalg.norm(nrm, axis=-1, keepdims=True)
    return Image.fromarray(np.clip(col, 0, 255).astype(np.uint8)), Image.fromarray(((nrm * .5 + .5) * 255).astype(np.uint8))

PLEATS = 34
def pleated(W, H, phase, plain, band=False, depth=1.0):
    """white linen with pressed pleats painted on, to be dyed by the page"""
    weave = np.asarray(linen((238, 236, 230))[0], float)
    img = np.tile(weave, (H // 512 + 1, W // 512 + 1, 1))[:H, :W]
    u, v = np.meshgrid((np.arange(W) + .5) / W, (np.arange(H) + .5) / H)
    ph = phase(u) % 1.0
    groove = np.clip(1 - np.abs(ph - .5) * 2, 0, 1)
    line = np.exp(-((ph - .64) / .035) ** 2)
    shade = 1.04 - (.20 * groove ** 2 + .10 * line) * depth
    shade = 1 + (shade - 1) * (1 - plain(u))
    shade *= 1 - .28 * np.exp(-v / .07)
    shade *= 1 - .10 * np.exp(-((v - .965) / .006) ** 2) - .08 * np.exp(-((v - .94) / .005) ** 2)
    img = img * shade[..., None]
    if band:
        for lo, hi, colour in ((.83, .855, (190, 146, 60)), (.855, .915, (46, 130, 134)), (.915, .94, (190, 146, 60))):
            m = (v >= lo) & (v < hi); bead = .82 + .3 * np.abs(np.sin(u * math.pi * 17))
            img[m] = (np.array(colour, float)[None, :] * bead[m][:, None])
    return Image.fromarray(np.clip(img, 0, 255).astype(np.uint8))

def kilt_phase(u):
    a = u * 2 * math.pi
    return a * PLEATS / (2 * math.pi) + .25 * np.sin(a * 3)

def kilt_plain(u):
    a = u * 2 * math.pi
    d = np.abs(np.arctan2(np.sin(a - .12), np.cos(a - .12)))
    return np.clip((.55 - d) / .15, 0, 1) * .85

def collar_tex():
    W, H = 1024, 128
    img = np.zeros((H, W, 3)); img[:] = (92, 70, 40)
    x, y = np.meshgrid(np.arange(W), np.arange(H))
    gold, turq, lapis, carn, green = map(np.array, [(196, 150, 62), (48, 148, 146), (38, 62, 128), (164, 70, 44), (74, 138, 92)])
    def beads(y0, y1, colour, period, gap=.8, alt=None):
        k = (x // period).astype(int)
        u = (x % period - period / 2) / (period / 2 - gap / 2)
        v = (y - (y0 + y1) / 2) / ((y1 - y0) / 2 - .5)
        d = np.abs(u) ** 2.4 + np.abs(v) ** 4
        inside = (y >= y0) & (y < y1) & (d < 1)
        light = 1.12 - .42 * np.clip(d, 0, 1) - .10 * v + rng.normal(0, .035, (H, W))
        c = np.broadcast_to(colour, (H, W, 3)).astype(float).copy()
        if alt is not None: c[(k % 4) == 0] = alt
        img[inside] = (c * light[..., None])[inside]
    beads(0, 10, gold, 12); beads(11, 36, turq, 9, alt=(38, 62, 128)); beads(37, 46, gold, 10)
    beads(47, 72, lapis, 9, alt=(164, 70, 44)); beads(73, 82, gold, 10)
    beads(83, 106, green, 9, alt=(48, 148, 146)); beads(107, 115, gold, 9); beads(115, 128, carn, 12, gap=3, alt=gold)
    return Image.fromarray(np.clip(img, 0, 255).astype(np.uint8))

def write(name, data):
    with open(f'{OUT}/{name}.js', 'w') as f:
        f.write('(window.PEOPLE_DATA||(window.PEOPLE_DATA={}))[%s]=' % json.dumps(name)); json.dump(data, f, separators=(',', ':')); f.write(';\n')
    print('wrote', name, round(os.path.getsize(f'{OUT}/{name}.js') / 1e6, 2), 'MB')

def wanted(n): return ONLY is None or n in ONLY

# ================================================================ clothes cut to a body
class Fitter:
    def __init__(self, body, bones, hip_low=.62):
        self.body = body
        self.z = {n: M.to_translation().z for n, _, M in bones}
        self.bone = {n: M.to_translation() for n, _, M in bones}
        V = body.V
        self.tree = BVHTree.FromPolygons(V, body.F)
        surf = []
        for f in body.F:
            vs = [V[i] for i in f]
            if max(abs(v.x) for v in vs) > .3: continue
            for _ in range(10):
                w = rng.dirichlet([1] * 3)
                surf.append(sum((v * float(k) for v, k in zip(vs, w)), Vector()))
            surf += vs
        self.S = np.array([(p.x, p.y, p.z) for p in surf])
        hips = self.S[np.abs(self.S[:, 2] - self.z['Bip01 Pelvis']) < .05]
        self.centre = Vector((0.0, float(hips[:, 1].mean())))

    def section(self, z, dz=.018):
        m = np.abs(self.S[:, 2] - z) < dz
        pts = sorted(set((round(p[0], 5), round(p[1], 5)) for p in self.S[m][:, :2]))
        def half(ps):
            h = []
            for p in ps:
                while len(h) > 1 and (h[-1][0] - h[-2][0]) * (p[1] - h[-2][1]) - (h[-1][1] - h[-2][1]) * (p[0] - h[-2][0]) <= 0: h.pop()
                h.append(p)
            return h[:-1]
        return half(pts) + half(pts[::-1])

    def radii(self, top, hem, na):
        """how far the body reaches in each direction, level by level; cloth never narrows going down"""
        zs = np.linspace(top + .05, hem, 30)
        hips_z = self.z['Bip01 Pelvis'] - .04
        R = np.zeros((na, len(zs)))
        secs = [self.section(float(z)) for z in zs]
        for i in range(na):
            a = 2 * math.pi * i / na; d = Vector((math.sin(a), -math.cos(a)))
            run = 0.0
            for j, z in enumerate(zs):
                r = 0.0
                poly = secs[j]
                for k in range(len(poly)):
                    p, q = Vector(poly[k]) - self.centre, Vector(poly[(k + 1) % len(poly)]) - self.centre
                    e = q - p; den = d.x * e.y - d.y * e.x
                    if abs(den) < 1e-9: continue
                    t = (p.x * e.y - p.y * e.x) / den; s = (p.x * d.y - p.y * d.x) / den
                    if t > 0 and -1e-6 <= s <= 1 + 1e-6: r = max(r, t)
                run = max(run, r)
                R[i, j] = run if z < hips_z else r
        for _ in range(3): R = (np.roll(R, 1, 0) + R * 2 + np.roll(R, -1, 0)) / 4
        return zs, R

    def at_radius(self, zs, R, a, z):
        na = R.shape[0]
        return float(np.interp(-z, -zs, R[int(round(a / (2 * math.pi) * na)) % na]))

    def grid(self, pt, na, nz, uv, closed=True, flip=False, weights=None):
        m = Mesh()
        m.V = [pt(i, j) for j in range(nz) for i in range(na)]
        m.W = [weights(v) for v in m.V]
        for j in range(nz - 1):
            for i in range(na if closed else na - 1):
                q = [(i, j), (i, j + 1), (i + 1, j + 1), (i + 1, j)]
                if flip: q = q[::-1]
                for tri in ((0, 1, 2), (0, 2, 3)):
                    m.F.append([q[k][1] * na + (q[k][0] % na) for k in tri]); m.UV.append([Vector(uv(*q[k])) for k in tri]); m.M.append('cloth')
        return m

    def skin_weights(self, co):
        hit, _, face, _ = self.tree.find_nearest(co)
        f = self.body.F[face]
        acc = {}
        for i in f:
            k = 1 / ((self.body.V[i] - hit).length + 1e-4)
            for n, x in self.body.W[i].items(): acc[n] = acc.get(n, 0) + x * k
        tot = sum(acc.values())
        return {n: x / tot for n, x in acc.items()}

    def skirt_weights(self, hem):
        waist, knee = self.z['Bip01 Pelvis'] + .155, self.z['Bip01 L Calf']
        def fn(co):
            t = min(1, max(0, (waist - co.z) / (waist - max(hem, knee))))
            leg = smooth(.08, .9, t) * .94
            left = smooth(-.085, .085, co.x)
            shin = smooth(knee + .09, knee - .16, co.z) * .9
            w = {}
            for side, share in (('L', left), ('R', 1 - left)):
                w[f'Bip01 {side} Thigh'] = leg * share * (1 - shin)
                w[f'Bip01 {side} Calf'] = leg * share * shin
            hips = 1 - leg
            up = smooth(waist - .06, waist + .03, co.z) * .6
            w['Bip01 Spine'] = hips * up; w['Bip01 Pelvis'] = hips * (1 - up)
            return w
        return fn

    def skirt(self, hem, top=None, na=136, nz=16, pleat=1.0, flare=.046, fold=1.0, lift=0.0, flap=True):
        waist = self.z['Bip01 Pelvis']
        top = top or waist + .15
        zs, R = self.radii(top, hem, na)
        def pt(i, j):
            a = 2 * math.pi * (i % na) / na; t = j / (nz - 1)
            tz = top + .02 * (1 - math.cos(a)) / 2 - .02
            z = tz + (hem - tz) * t + (.006 * math.sin(a * 5 + 1.3) + .004 * math.sin(a * 13)) * t
            r = self.at_radius(zs, R, a, z)
            fl = smooth(.55, .40, abs(math.atan2(math.sin(a - .12), math.cos(a - .12)))) if flap else 0
            ph = (a * PLEATS / (2 * math.pi) + .25 * math.sin(a * 3)) % 1.0
            pl = (abs(ph - .5) * 2 - .5) * (.0035 + .010 * t) * (1 - fl * .85) * pleat
            fd = (.017 * math.sin(a * 7 + 2.0 * t) + .009 * math.sin(a * 11 - 3 * t + 1) + .004 * math.sin(a * 19 + 7 * t)) * t ** 1.3 * fold
            under = smooth(0, .16, t)
            r += .012 + lift + flare * t ** 1.3 - .004 * (1 - under) + (pl + fd + fl * (.010 + .004 * t)) * under
            p = self.centre + Vector((math.sin(a), -math.cos(a))) * r
            return Vector((p.x, p.y, z))
        return self.grid(pt, na, nz, lambda i, j: (i / na, 1 - j / (nz - 1)), weights=self.skirt_weights(hem))

    def kilt_extras(self):
        """the hanging front panel, and the sash with its knot and ends"""
        waist = self.z['Bip01 Pelvis']
        hem = self.z['Bip01 L Calf'] + .058
        top = waist + .15
        zs, R = self.radii(top + .03, hem, 120)
        w = self.skirt_weights(hem)
        rad = lambda a, z: self.at_radius(zs, R, a, z)
        def at(a, r, z):
            p = self.centre + Vector((math.sin(a), -math.cos(a))) * r
            return Vector((p.x, p.y, z))
        def tab_point(i, j):
            u, t = i / 8 - .5, j / 10
            z = top - .03 - t * .40
            a = .06 + u * (.085 + .075 * t) / .17
            s = max(0, (top - .02 - z) / (top - .02 - hem))
            return at(a, rad(a, z) + .012 + .046 * s ** 1.3 + .009 + .015 * smooth(0, .25, t), z)
        tab = self.grid(tab_point, 9, 11, lambda i, j: (i / 8, 1 - j / 10), closed=False, weights=w)
        return tab

    def sash(self, na=72, ends=True, out=0.0):
        waist = self.z['Bip01 Pelvis']
        top = waist + .15
        hem = self.z['Bip01 L Calf'] + .058
        zs, R = self.radii(top + .03, hem, 120)
        w = self.skirt_weights(hem)
        rad = lambda a, z: self.at_radius(zs, R, a, z)
        def at(a, r, z):
            p = self.centre + Vector((math.sin(a), -math.cos(a))) * r
            return Vector((p.x, p.y, z))
        def belt_point(i, j):
            a = 2 * math.pi * (i % na) / na
            prof = [(-.026, .007), (-.021, .012), (-.008, .0095), (.003, .0125), (.015, .0095), (.021, .006), (.022, -.016)][j]
            tz = top + .02 * (1 - math.cos(a)) / 2 - .02
            z = tz - .006 + prof[0] + .0022 * math.sin(a * 9 + j * 1.7)
            return at(a, rad(a, min(top + .02, max(top - .04, z))) + .015 + out + prof[1], z)
        m = self.grid(belt_point, na, 7, lambda i, j: (i / na * 7.9, j / 6), flip=True, weights=w)
        if ends:
            for side in (-1, 1):
                def tail(i, j, side=side):
                    t = j / 8
                    a = .42 + side * (.05 + .10 * t) + (i / 2 - .5) * (.17 + .04 * t)
                    z = top - .025 - t * (.30 if side > 0 else .23)
                    s = max(0, (top - .02 - z) / (top - .02 - hem))
                    return at(a, rad(a, z) + .012 + .046 * s ** 1.3 + .045, z)
                join(m, self.grid(tail, 3, 9, lambda i, j: (i / 2, j / 8 * 3), closed=False, weights=w))
            a = .42; z0 = top - .02; c = at(a, rad(a, z0) + .044, z0)
            def knot(i, j):
                th, ph = 2 * math.pi * i / 10, math.pi * j / 6
                return Vector((c.x + .034 * math.sin(ph) * math.cos(th), c.y + .022 * math.sin(ph) * math.sin(th), z0 + .027 * math.cos(ph)))
            join(m, self.grid(knot, 10, 7, lambda i, j: (i / 10, j / 6), flip=True, weights=w))
        return m

    def collar(self):
        neck = self.bone['Bip01 Neck']
        P = Vector((0.0, neck.y + .01, neck.z - .19))
        def pt(i, j):
            th = 2 * math.pi * i / 64
            front, side = max(0, math.cos(th)), abs(math.sin(th))
            s = j / 7
            inner = Vector((math.sin(th) * .070, neck.y - math.cos(th) * .072, neck.z + .001 - .030 * front))
            outer = Vector((math.sin(th) * .170, neck.y + .01 - math.cos(th) * .130, neck.z - .076 - .085 * front ** 1.5 + .030 * side ** 2))
            target = inner.lerp(outer, s)
            d = (target - P).normalized()
            hit, nor, _, _ = self.tree.ray_cast(P, d, 1.0)
            if hit is None: hit = target
            return hit + d * (.006 + .002 * math.sin(math.pi * s))
        return self.grid(pt, 64, 8, lambda i, j: (i / 64, 1 - j / 7), flip=True, weights=self.skin_weights)

    def bands(self):
        m = Mesh()
        for sd in ('L', 'R'):
            a0, a1 = self.bone[f'Bip01 {sd} UpperArm'], self.bone[f'Bip01 {sd} Forearm']
            axis = (a1 - a0).normalized(); e1 = axis.orthogonal().normalized(); e2 = axis.cross(e1)
            def pt(i, j, a0=a0, a1=a1, axis=axis, e1=e1, e2=e2):
                th = 2 * math.pi * (i % 16) / 16
                c = a0.lerp(a1, .56) + axis * (j - 1.5) * .014
                d = e1 * math.cos(th) + e2 * math.sin(th)
                hit, _, _, dist = self.tree.ray_cast(c, d, .2)
                return c + d * ((dist if hit is not None else .045) + (.006 if j in (1, 2) else .002))
            join(m, self.grid(pt, 16, 4, lambda i, j: (i / 16, .9 - j / 3 * .15), weights=self.skin_weights))
        return m

    # ---- close-fitting clothes are lifted off the body surface itself, so they move exactly with it
    def shell(self, keep, offset, clips=(), fold=.0035, tile=.24, drape=0):
        m = self.body.select(keep)
        for point, normal, where in clips:
            w = None if where is None else (lambda fi, m=m, where=where: where(m.centre(fi)))
            m = m.clip(point, normal, w)
        N = m.normals()
        if drape:                                   # even out the surface under the cloth, never pulling inward
            near = {}
            for f in m.F:
                for k in range(3): near.setdefault(f[k], set()).update((f[(k + 1) % 3], f[(k + 2) % 3]))
            src = [v.copy() for v in m.V]
            for _ in range(drape):
                src2 = list(src)
                for i, nb in near.items():
                    v = m.V[i]
                    if not (abs(v.x) < .17 and 1.08 < v.z < 1.34): continue
                    mean = sum((src[j] for j in nb), Vector()) / len(nb)
                    if v.y < self.centre.y: mean.y = min(mean.y, src[i].y)      # front only ever comes forward
                    src2[i] = src[i].lerp(mean, .6)
                src = src2
            m.V = src
            N = m.normals()
        for i, v in enumerate(m.V):
            off = offset(v) if callable(offset) else offset
            wr = fold * (math.sin(v.z * 71 + v.x * 23) + math.sin(v.z * 37 - v.y * 41 + v.x * 17)) * .5
            m.V[i] = v + N[i] * max(.004, off + wr)
        m.S = {}
        for fi, f in enumerate(m.F):
            uvs = []
            for i in f:
                v = m.V[i]
                a = math.atan2(v.x, -(v.y - self.centre.y))
                uvs.append(Vector((a * .18 / tile, v.z / tile)))
            if max(u.x for u in uvs) - min(u.x for u in uvs) > math.pi * .18 / tile:
                for u in uvs:
                    if u.x < 0: u.x += 2 * math.pi * .18 / tile
            m.UV[fi] = uvs; m.M[fi] = 'cloth'
        return m

    # ---- a tunic, robe or gown does not copy the body: it bridges hollows, falls from the chest and gathers at the belt
    def garment(self, keep, ease, clips=(), fold=.004, smoothing=40):
        m = self.body.select(keep)
        for point, normal, where in clips:
            w = None if where is None else (lambda fi, m=m, where=where: where(m.centre(fi)))
            m = m.clip(point, normal, w)
        m = welded(m)                                   # the body is in pieces: unjoined, smoothing would open cracks
        m = self.outermost(m)                           # skin under swimwear would fight with it once both are cloth
        body = [not any(k in max(w, key=w.get) for k in ('UpperArm', 'Forearm', 'Hand', 'Finger')) if w else True for w in m.W]
        near = {}
        for f in m.F:
            for k in range(3): near.setdefault(f[k], set()).update((f[(k + 1) % 3], f[(k + 2) % 3]))
        chest, belt = self.z['Bip01 Spine2'] - .005, self.z['Bip01 Pelvis'] + .135
        N = m.normals()
        src = [v.copy() for v in m.V]
        for _ in range(smoothing):                      # fill the hollows; the surface only ever moves outward
            new = list(src)
            for i, nb in near.items():
                if not body[i] or src[i].z > self.z['Bip01 Neck'] - .07: continue
                mean = sum((src[j] for j in nb), Vector()) / len(nb)
                if (mean - src[i]).dot(N[i]) > 0: new[i] = src[i].lerp(mean, .7)
            src = new
        m.V = src
        N = m.normals()
        for i, v in enumerate(m.V):
            off = ease(v) if callable(ease) else ease
            m.V[i] = v + N[i] * max(.004, off)
        # fall straight from the chest, then draw in under the belt
        zs, R = self.radii(belt + .06, self.z['Bip01 L Calf'] + .058, 120)
        polar = lambda v: (math.atan2(v.x, -(v.y - self.centre.y)) % (2 * math.pi), math.hypot(v.x, v.y - self.centre.y))
        widest = np.zeros(48)
        for i, v in enumerate(m.V):
            if body[i] and chest - .05 < v.z < chest + .07:
                a, r = polar(v); k = int(a / (2 * math.pi) * 48) % 48
                if abs(v.x) < .2: widest[k] = max(widest[k], r)
        have = [k for k in range(48) if widest[k] > 0]
        if have:
            widest = np.interp(np.arange(48), have, widest[have], period=48)
            for _ in range(3): widest = (np.roll(widest, 1) + widest * 2 + np.roll(widest, -1)) / 4
        hips = self.skirt_weights(self.z['Bip01 L Calf'])
        for i, v in enumerate(m.V):
            if not body[i] or not have: continue
            a, r = polar(v)
            if v.z >= chest: 
                wr = fold * (math.sin(v.z * 71 + v.x * 23) + math.sin(v.z * 37 - v.y * 41 + v.x * 17)) * .35
                r += wr
            else:
                t = min(1.0, (chest - v.z) / max(.05, chest - belt))
                hang = float(np.interp(a / (2 * math.pi) * 48, np.arange(48), widest, period=48)) * (1 - .07 * t)
                r = max(r, hang)
                r += (.0075 * math.sin(a * 11 + 2.5 * t) + .0045 * math.sin(a * 23 - 4 * t)) * smooth(0, .5, t) + .004 * math.sin(v.z * 120 + a * 3) * smooth(.55, 1, t)
                cinch = 1 - smooth(belt + .002, belt + .06, v.z)
                tight = self.at_radius(zs, R, a, min(v.z, belt + .05)) + .022 + .003 * math.sin(a * 17)
                r = r * (1 - cinch) + tight * cinch
                if cinch > 0:                       # moves with the skirt it is tucked over
                    under, own = hips(v), m.W[i]
                    m.W[i] = {n: own.get(n, 0) * (1 - cinch) + under.get(n, 0) * cinch for n in set(own) | set(under)}
            m.V[i] = Vector((math.sin(a) * r, self.centre.y - math.cos(a) * r, v.z))
        self.map_cloth(m)
        return m

    def outermost(self, m):
        tree = BVHTree.FromPolygons(m.V, m.F)
        def shown(fi):
            c = m.centre(fi)
            if abs(c.x) > .15 or c.z > self.z['Bip01 Neck'] - .12: return True
            # only drop a face that is covered all over, never one that is merely overlapped at a corner
            for p in [c] + [m.V[i].lerp(c, .12) for i in m.F[fi]]:
                d = Vector((p.x, p.y - self.centre.y, 0)).normalized()
                if tree.ray_cast(p + d * .0008, d, .014)[0] is None: return True
            return False
        return m.select(shown)

    def map_cloth(self, m, tile=.24):
        m.S = {}
        for fi, f in enumerate(m.F):
            uvs = []
            for i in f:
                v = m.V[i]
                a = math.atan2(v.x, -(v.y - self.centre.y))
                uvs.append(Vector((a * .18 / tile, v.z / tile)))
            if max(u.x for u in uvs) - min(u.x for u in uvs) > math.pi * .18 / tile:
                for u in uvs:
                    if u.x < 0: u.x += 2 * math.pi * .18 / tile
            m.UV[fi] = uvs; m.M[fi] = 'cloth'

    def arm_cut(self, side, along):
        """a plane across the arm, 0 = shoulder, 1 = elbow, 2 = wrist"""
        sh, el, wr = (self.bone[f'Bip01 {side} {n}'] for n in ('UpperArm', 'Forearm', 'Hand'))
        a, b, t = (sh, el, along) if along <= 1 else (el, wr, along - 1)
        return (a.lerp(b, t), (b - a).normalized())

def welded(m):
    out, at, to = Mesh(), {}, []
    out.S = {}
    for v, w in zip(m.V, m.W):
        k = (round(v.x * 1500), round(v.y * 1500), round(v.z * 1500))
        if k not in at: at[k] = len(out.V); out.V.append(v); out.W.append(w)
        to.append(at[k])
    for fi, f in enumerate(m.F):
        tri = [to[i] for i in f]
        if len(set(tri)) == 3: out.F.append(tri); out.M.append(m.M[fi]); out.UV.append(m.UV[fi])
    return out

def join(a, b):
    n = len(a.V)
    a.V += b.V; a.W += b.W; a.F += [[i + n for i in f] for f in b.F]; a.M += b.M; a.UV += b.UV
    return a

def is_arm(bone): return any(k in bone for k in ('UpperArm', 'Forearm', 'Hand', 'Finger'))

def region(m, fi):
    b, zs = m.top_bone(fi), [m.V[i].z for i in m.F[fi]]
    if 'Hand' in b or 'Finger' in b: return 'hands'
    if 'Forearm' in b: return 'forearms'
    if 'UpperArm' in b: return 'upperarms'
    if max(zs) < .17: return 'feet'
    if max(zs) < .47: return 'shins'
    if max(zs) < .66 or 'Thigh' in b or 'Calf' in b: return 'thighs'
    return 'torso'

# ================================================================ where each neck is cut
def neck_seam(m):
    mats = {}
    for fi, f in enumerate(m.F):
        for v in f: mats.setdefault(v, set()).add(m.M[fi])
    return [m.V[v] for v, s in mats.items() if 'head' in s and 'body' in s]

SLOPE = .5
def plane_height(seam, y_axis):
    return max(p.z - SLOPE * (p.y - y_axis) for p in seam if abs(p.x) < .09) + .003

def boundary_on_plane(m, faces_mat, z0, y_axis):
    """edges of the open rim that lies along the neck cut"""
    count = {}
    for fi, f in enumerate(m.F):
        if m.M[fi] != faces_mat: continue
        for k in range(3):
            a, b = f[k], f[(k + 1) % 3]
            count[(min(a, b), max(a, b))] = count.get((min(a, b), max(a, b)), 0) + 1
    on = lambda i: abs(m.V[i].z - (z0 + SLOPE * (m.V[i].y - y_axis))) < .002 and math.hypot(m.V[i].x, m.V[i].y - y_axis) < .12
    return [(a, b) for (a, b) in count if on(a) and on(b)]

def zip_neck(head, base, z0, y_axis):
    """pull the rim of a head onto the rim of the body it sits on, easing out upward"""
    edges = boundary_on_plane(base, 'chest', z0, y_axis)
    def nearest(p):
        best = None
        for a, b in edges:
            A, B = base.V[a], base.V[b]; e = B - A
            t = max(0, min(1, (p - A).dot(e) / max(e.length_squared, 1e-12)))
            q = A + e * t
            if best is None or (q - p).length < best[0]: best = ((q - p).length, q, a, b, t)
        return best
    rim = [i for i, v in enumerate(head.V) if abs(v.z - (z0 + SLOPE * (v.y - y_axis))) < .002 and math.hypot(v.x, v.y - y_axis) < .12]
    moves = {}
    for i in rim:
        _, q, a, b, t = nearest(head.V[i])
        moves[i] = (q - head.V[i], {g: base.W[a].get(g, 0) * (1 - t) + base.W[b].get(g, 0) * t for g in set(base.W[a]) | set(base.W[b])})
    pts = [(head.V[i].copy(), moves[i][0]) for i in rim]
    gap = max((d.length for _, d in pts), default=0)
    for i, v in enumerate(head.V):
        if i in moves: head.V[i] = v + moves[i][0]; head.W[i] = moves[i][1]; continue
        height = v.z - (z0 + SLOPE * (v.y - y_axis))
        if height < .05 and math.hypot(v.x, v.y - y_axis) < .11 and pts:
            _, d = min(pts, key=lambda pd: (pd[0] - v).length_squared)
            head.V[i] = v + d * (1 - smooth(0, .05, height))
    return len(rim), gap

def texel(img, uv):
    size = img.shape[0]
    return img[min(size - 1, max(0, int((1 - uv.y) * size))), min(size - 1, max(0, int(uv.x * size)))]

def colour_at(m, img, v, cache):
    if 'uv' not in cache:
        cache['uv'] = {}
        for fi, f in enumerate(m.F):
            for k, i in enumerate(f): cache['uv'].setdefault(i, m.UV[fi][k])
    return texel(img, cache['uv'][v])

def seam_tint(m, img, rim, target_of, reach=.06):
    """tint the vertices near a rim so their skin colour arrives at the neighbour's, easing out over a few cm"""
    cache, at_rim = {}, []
    for i in rim:
        c = colour_at(m, img, i, cache); t = target_of(m.V[i])
        at_rim.append((m.V[i].copy(), np.clip(t / np.maximum(c, 1), .65, 1.45)))
    if not at_rim: return
    m.tint = []
    for v in m.V:
        d, r = min((((p - v).length, r) for p, r in at_rim), key=lambda x: x[0])
        w = 1 - smooth(0, reach, d)
        m.tint.append(1 + (r - 1) * w)

def seam_edges(m, a='head', b='body'):
    """edges where two materials of one avatar meet"""
    side = {}
    for fi, f in enumerate(m.F):
        for k in range(3):
            e = tuple(sorted((f[k], f[(k + 1) % 3])))
            side.setdefault(e, set()).add(m.M[fi])
    both = [e for e, s in side.items() if a in s and b in s]
    if both: return both
    pos = lambda i: tuple(round(x, 4) for x in m.V[i])              # split vertices: match by position
    at = {}
    for e, s in side.items(): at.setdefault(tuple(sorted((pos(e[0]), pos(e[1])))), [set(), e])[0].update(s)
    return [e for s, e in at.values() if a in s and b in s]

def open_rim(m, below=1.5):
    count = {}
    for f in m.F:
        for k in range(3):
            e = tuple(sorted((f[k], f[(k + 1) % 3]))); count[e] = count.get(e, 0) + 1
    return sorted({i for e, c in count.items() if c == 1 for i in e if m.V[i].z < below and abs(m.V[i].x) < .15})

def nearest_on(m, edges, p):
    best = None
    for a, b in edges:
        A, B = m.V[a], m.V[b]; e = B - A
        t = max(0, min(1, (p - A).dot(e) / max(e.length_squared, 1e-12)))
        q = A + e * t
        if best is None or (q - p).length < best[0]: best = ((q - p).length, q, a, b, t)
    return best

def snap(head, rim, base, edges):
    """pull the open rim of a head onto the rim of the body it sits on"""
    moves = {}
    for i in rim:
        d, q, a, b, t = nearest_on(base, edges, head.V[i])
        if d > .03: continue
        moves[i] = (q - head.V[i], {g: base.W[a].get(g, 0) * (1 - t) + base.W[b].get(g, 0) * t for g in set(base.W[a]) | set(base.W[b])})
    pts = [(head.V[i].copy(), d) for i, (d, _) in moves.items()]
    gap = max((d.length for _, d in pts), default=0)
    for i, v in enumerate(head.V):
        if i in moves: head.V[i] = v + moves[i][0]; head.W[i] = moves[i][1]; continue
        if not pts: break
        near, d = min(((( q - v).length, d) for q, d in pts), key=lambda x: x[0])
        if near < .03: head.V[i] = v + d * (1 - smooth(0, .03, near))
    return len(moves), gap

# ================================================================ adults
def cut_head(m, z0, y_axis):
    skin = m.select(lambda fi: m.M[fi] == 'head')
    skin = skin.clip((0, y_axis, z0), (0, SLOPE, -1))                          # keep what is above the sloping plane
    hair = m.select(lambda fi: m.M[fi] == 'opacity')
    return skin, hair

def chest_patch(m, z0, y_axis):
    p = m.select(lambda fi: m.M[fi] == 'head')
    p = p.clip((0, y_axis, z0), (0, -SLOPE, 1))
    p.M = ['chest'] * len(p.F); p.S = {}
    return p

def all_seams(sex, ids):
    out = []
    for h, av in ids.items():
        if h == '21': continue
        m, _ = read_avatar(av); out += neck_seam(m)
    return out

PLANE = {}
def plane(sex):
    assert sex == 'm'
    if sex not in PLANE:
        PLANE[sex] = (plane_height(all_seams(sex, HEADS_M), 0.0), 0.0)
        print('neck plane', sex, PLANE[sex])
    return PLANE[sex]

def adult_base(sex):
    """bare body split into regions the clothes can hide; the swimwear and what lies under it is left out"""
    z0, y_axis = plane(sex) if sex == 'm' else (9.0, 0.0)
    m, bones = read_avatar('Sports_Male_01' if sex == 'm' else 'Sports_Female_01')
    body = m.select(lambda fi: m.M[fi] == 'body')
    if sex == 'm':
        body = body.select(lambda fi: not all(abs(body.V[i].x) < .3 and .655 < body.V[i].z < 1.02 for i in body.F[fi]))
    else:
        body = body.select(lambda fi: is_arm(body.top_bone(fi)) or not all(.62 < body.V[i].z < 1.355 for i in body.F[fi]))
    body.S = {}
    full = m.select(lambda fi: m.M[fi] == 'body'); full.S = {}
    if sex == 'm':
        chest = chest_patch(m, z0, y_axis)
        join(full, chest_patch(m, z0, y_axis))
    else:
        chest = None
        top = m.select(lambda fi: m.M[fi] == 'head'); top.S = {}
        join(full, top.clip((0, 0, 1.47), (0, 0, 1)))
    return m, bones, body, chest, full, z0, y_axis

def build_body(sex):
    name = f'body_{sex}'
    if not wanted(name): return
    m, bones, body, chest, full, z0, y_axis = adult_base(sex)
    rig, bidx = rig_data(bones)
    blob = Blob()
    fit = Fitter(full, bones)
    meshes = []
    regions = {}
    for fi in range(len(body.F)): regions.setdefault(region(body, fi), []).append(fi)
    for r, fs in regions.items():
        s = set(fs)
        sub = body.select(lambda fi: fi in s)
        meshes.append(pack_mesh(blob, sub, bidx, 'skin_' + r, 'skin', smooth=True))
    prefix = 'm021' if sex == 'm' else 'f021'
    body_tex = body_texture(prefix, m, [i for i in range(len(m.F)) if m.M[i] == 'body'])
    chest_tex = None
    if chest:
        chest_tex = head_texture(prefix, m, sex, shave=True)
        ct, bt = np.asarray(chest_tex, float), np.asarray(body_tex, float)
        whole = m.select(lambda fi: m.M[fi] == 'body')
        edges = seam_edges(m)
        cache = {}
        uv_of = {}
        for fi, f in enumerate(m.F):
            if m.M[fi] == 'body':
                for k, i in enumerate(f): uv_of.setdefault(tuple(round(x, 3) for x in m.V[i]), m.UV[fi][k])
        rim_pts = [(m.V[i].copy(), texel(bt, uv_of[tuple(round(x, 3) for x in m.V[i])])) for e in edges for i in e if tuple(round(x, 3) for x in m.V[i]) in uv_of]
        rim = [i for i, v in enumerate(chest.V) if min((p - v).length for p, _ in rim_pts) < .006]
        seam_tint(chest, ct, rim, lambda v: min(((( p - v).length, c) for p, c in rim_pts), key=lambda x: x[0])[1])
        meshes.append(pack_mesh(blob, chest, bidx, 'chest', 'chest', smooth=True))

    add = lambda n, mesh, mat, **kw: meshes.append(pack_mesh(blob, mesh, bidx, n, mat, **kw))
    B = fit.body
    knee, ankle = fit.z['Bip01 L Calf'], fit.z['Bip01 L Foot']
    neck = fit.bone['Bip01 Neck']
    waist = fit.z['Bip01 Pelvis']
    torso = lambda fi: not is_arm(B.top_bone(fi)) and 'Head' not in B.top_bone(fi) and B.centre(fi).z > waist - .02
    upper = lambda fi: ('UpperArm' in B.top_bone(fi)) or torso(fi)
    arms = lambda fi: ('UpperArm' in B.top_bone(fi)) or ('Forearm' in B.top_bone(fi)) or torso(fi)
    neckline = lambda depth: ((0, neck.y - .075, neck.z - depth), (0, -.55, 1), lambda c: abs(c.x) < .13)   # lower in front than behind
    belt_low = ((0, 0, waist + .085), (0, 0, -1), lambda c: abs(c.x) < .3)
    tucked = ((0, 0, waist + .105), (0, 0, -1), lambda c: abs(c.x) < .3)
    sleeves = lambda along: [(*fit.arm_cut(s, along), (lambda c, s=s: (c.x > .225) if s == 'L' else (c.x < -.225))) for s in ('L', 'R')]
    wide = lambda v: .017 + .030 * smooth(.3, .55, abs(v.x))

    if sex == 'm':
        add('kilt', fit.skirt(knee + .058), 'pleats')
        add('tab', fit.kilt_extras(), 'trim')
        add('sash', fit.sash(), 'sash')
        add('belt', fit.sash(ends=False), 'sash')
        add('collar', fit.collar(), 'collar')
        add('bands', fit.bands(), 'collar')
        tunic = fit.garment(upper, .019, [neckline(.035), tucked] + sleeves(.62))
        add('tunic', tunic, 'linen', smooth=True)
        add('tunicSkirt', fit.skirt(knee + .03, na=80, nz=12, pleat=.25, flare=.055, flap=False), 'linen')
        add('robe', fit.garment(arms, wide, [neckline(.022), tucked] + sleeves(1.86), fold=.006), 'linen', smooth=True)
        add('robeSkirt', fit.skirt(ankle + .03, na=90, nz=18, pleat=.3, flare=.075, fold=1.5, flap=False), 'linen')
    else:
        add('sheathSkirt', fit.skirt(ankle + .06, na=102, nz=18, pleat=.4, flare=.034, fold=.8, flap=False), 'linen')
        tunic = fit.garment(upper, .020, [neckline(.045), tucked] + sleeves(.5), fold=.005, smoothing=60)
        add('gown', tunic, 'linen', smooth=True)
        add('gownSkirt', fit.skirt(ankle + .035, na=90, nz=18, pleat=.3, flare=.085, fold=1.6, flap=False), 'linen')
        add('robe', fit.garment(arms, wide, [neckline(.025), tucked] + sleeves(1.86), fold=.006, smoothing=60), 'linen', smooth=True)
        add('belt', fit.sash(ends=False, out=.006), 'sash')       # a little fuller, to sit over the gathered gown
        add('sash', fit.sash(out=.006), 'sash')
        add('collar', fit.collar(), 'collar')
        add('bands', fit.bands(), 'collar')

    # a band of cloth from one shoulder to the other hip (toga, himation), and a woven poncho
    diag = Vector((-.8, 0, -.6)).normalized()
    centre = Vector((0, 0, fit.z['Bip01 Spine2'] - .10))
    # it lies on the tunic underneath, so it is cut from that cloth and raised a little, with folds along its length
    drape = tunic.select(lambda fi: True)
    for point, normal in ((centre + diag * .10, diag), (centre - diag * .12, -diag)):
        drape = drape.clip(point, normal, None)
    N = drape.normals()
    for i, v in enumerate(drape.V):
        across = (v - centre).dot(diag)
        drape.V[i] = v + N[i] * (.011 + .007 * math.sin(across * 120 + 1.5) * (1 - min(1, abs(across + .01) / .11) ** 3))
    fit.map_cloth(drape)
    add('drape', drape, 'linen', smooth=True)
    cloth_tree = BVHTree.FromPolygons(tunic.V, tunic.F)      # it is worn over the tunic
    def poncho_point(i, j):
        th = 2 * math.pi * (i % 48) / 48
        s = j / 9
        sx, sy = math.sin(th), -math.cos(th)
        edge = 1 / max(abs(sx) / .36, abs(sy) / .25)                     # a rectangle seen from above
        z = neck.z - .012
        for k in range(1, j + 1):
            r = .075 + (edge - .075) * k / 9
            p = Vector((sx * r, neck.y + sy * r, 0))
            hit, _, _, _ = fit.tree.ray_cast(Vector((p.x, p.y, 1.95)), Vector((0, 0, -1)), 1.6)
            want = (hit.z + .030) if hit is not None else 0
            over, _, _, _ = cloth_tree.ray_cast(Vector((p.x, p.y, 1.95)), Vector((0, 0, -1)), 1.6)
            if over is not None and over.z > neck.z - .25: want = max(want, over.z + .026)
            z = max(min(z, max(want, z - (edge - .075) / 9 * 1.7)), min(z, want) if want else 0)
            z = max(z, want)
        r = .075 + (edge - .075) * s
        drop = max(0, s - .55) * .38
        return Vector((sx * r, neck.y + sy * r, z - drop + .006 * math.sin(th * 9) * s))
    def poncho_weights(co):
        w = fit.skin_weights(co)
        w = {k: v * .5 for k, v in w.items()}
        w['Bip01 Spine2'] = w.get('Bip01 Spine2', 0) + .5
        return w
    add('poncho', fit.grid(poncho_point, 48, 10, lambda i, j: (i / 48 * 5, j / 9 * 1.6), flip=True, weights=poncho_weights), 'poncho')

    tex = {'body': b64(body_tex.resize((1024, 1024), Image.LANCZOS)), 'bodyN': b64(tga(prefix + '_body_normal').resize((512, 512), Image.LANCZOS), 86)}
    if chest_tex:
        tex['chest'] = b64(chest_tex.resize((1024, 1024), Image.LANCZOS)); tex['chestN'] = b64(tga(prefix + '_head_normal').resize((512, 512), Image.LANCZOS), 86)
    print(name, 'clips')
    clips = motions(blob, bones, sex, list(ADULT_CLIPS))
    write(name, {'rig': rig, 'meshes': meshes, 'tex': tex, 'clips': clips, 'bin': base64.b64encode(bytes(blob.b)).decode()})

def build_head(sex, hid):
    name = f'head_{sex}{hid}'
    if not wanted(name): return
    z0, y_axis = plane(sex) if sex == 'm' else (9.0, 0.0)
    base, _ = read_avatar('Sports_Male_01' if sex == 'm' else 'Sports_Female_01')
    bprefix = 'm021' if sex == 'm' else 'f021'
    if sex == 'm':
        under = chest_patch(base, z0, y_axis)
        under_tex = np.asarray(head_texture(bprefix, base, sex, shave=True), float)
    else:
        under = base.select(lambda fi: base.M[fi] == 'body')
        under_tex = np.asarray(body_texture(bprefix, base, [i for i in range(len(base.F)) if base.M[i] == 'body']), float)
        neck_edges = seam_edges(base)
    av = (HEADS_M if sex == 'm' else HEADS_F)[hid]                 # '21' is the man perfected first
    prefix = find_prefix(av)
    m, bones = read_avatar(av)
    rig, bidx = rig_data(bones)
    old = hid in OLD and sex == 'm'
    col = head_texture(prefix, m, sex, black_hair=not old, shave=(hid == '21'))
    img = np.asarray(col, float)
    under_uv = {}
    for fi, f in enumerate(under.F):
        for k, i in enumerate(f): under_uv.setdefault(i, under.UV[fi][k])
    if sex == 'm':
        skin, hair = cut_head(m, z0, y_axis)
        n_rim, gap = zip_neck(skin, under, z0, y_axis)
        rim = [i for i, v in enumerate(skin.V) if abs(v.z - (z0 + SLOPE * (v.y - y_axis))) < .012 and math.hypot(v.x, v.y - y_axis) < .12]
        targets = [(under.V[i], texel(under_tex, under_uv[i])) for e in boundary_on_plane(under, 'chest', z0, y_axis) for i in e]
    else:
        skin = m.select(lambda fi: m.M[fi] == 'head'); hair = m.select(lambda fi: m.M[fi] == 'opacity')
        rim = open_rim(skin)
        n_rim, gap = snap(skin, rim, base, neck_edges)
        uv_of = {}
        for fi, f in enumerate(under.F):
            for k, i in enumerate(f): uv_of.setdefault(tuple(round(x, 3) for x in under.V[i]), under.UV[fi][k])
        targets = [(under.V[i], texel(under_tex, under_uv[i])) for i in range(len(under.V)) if 1.34 < under.V[i].z < 1.5 and abs(under.V[i].x) < .14 and i in under_uv]
    seam_tint(skin, img, rim, lambda v: min((((p - v).length, c) for p, c in targets), key=lambda x: x[0])[1])
    print(name, 'rim', n_rim, 'gap mm', round(gap * 1000, 1))
    blob = Blob()
    normals = skin.normals()
    meshes = [pack_mesh(blob, skin, bidx, 'head', 'head', normals=normals, smooth=True)]
    if hair.F: meshes.append(pack_mesh(blob, hair, bidx, 'hair', 'hair'))
    tex = {'head': b64(col.resize((1024, 1024), Image.LANCZOS), 86), 'headN': b64(tga(prefix + '_head_normal').resize((512, 512), Image.LANCZOS), 86)}
    if hair.F:
        op = Image.open(f'{RB}/{prefix}_opacity_color.tga').convert('RGBA')
        a = np.asarray(op, float)
        rgb = a[..., :3]
        if not old: rgb = np.stack([rgb @ LUM * .25, rgb @ LUM * .21, rgb @ LUM * .19], -1) + 6
        tex['hair'] = b64(Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8)).resize((512, 512), Image.LANCZOS), 82)
        tex['hairA'] = b64(Image.fromarray(a[..., 3].astype(np.uint8)).convert('RGB').resize((512, 512), Image.LANCZOS), 82)
    # how big the skull and hair are, so hats and veils fit this head
    pts = skin.V + hair.V
    eye = [skin.centre(i) for i in range(len(skin.F)) if skin.top_bone(i) in ('Bip01 REye', 'Bip01 LEye')]
    ez = sum(p.z for p in eye) / len(eye)
    top = [p for p in pts if p.z > ez - .01]
    xs, ys, zs = [p.x for p in top], [p.y for p in top], [p.z for p in top]
    cy = (min(ys) + max(ys)) / 2
    fit_box = {'y': round(ez + (max(zs) - ez) * .25, 4), 'z': round(-cy, 4), 'rx': round((max(xs) - min(xs)) / 2, 4),
               'ry': round(max(zs) - (ez + (max(zs) - ez) * .25), 4), 'rz': round((max(ys) - min(ys)) / 2, 4), 'eye': round(ez, 4)}
    write(name, {'meshes': meshes, 'tex': tex, 'fit': fit_box, 'bin': base64.b64encode(bytes(blob.b)).decode()})

def find_prefix(av):
    import glob
    kind, num = av.rsplit('_', 1)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.fbx(filepath=f'{RB}/{av}_facial.fbx')
    mats = [m.name for m in bpy.data.materials]
    return next(m for m in mats if '_head' in m).split('_head')[0]

# ================================================================ children: their own bodies, always dressed
def build_child(av):
    name = 'child_' + av.lower().replace('_child_0', '')
    if not wanted(name): return
    prefix = find_prefix(av)
    m, bones = read_avatar(av)
    rig, bidx = rig_data(bones)
    blob = Blob()
    z = {n: M.to_translation().z for n, _, M in bones}
    body_faces = [i for i in range(len(m.F)) if m.M[i] == 'body']
    tex_img = np.asarray(tga(prefix + '_body_color'), float)
    size = tex_img.shape[0]
    hands = [i for i in body_faces if 'Hand' in m.top_bone(i) or 'Finger' in m.top_bone(i)]
    ref = np.median(tex_img[mask_of(m, hands, size) > .5], axis=0)
    def is_skin(fi):
        hit = 0
        for w in ((.34, .33, .33), (.7, .15, .15), (.15, .7, .15), (.15, .15, .7)):
            u = m.UV[fi][0] * w[0] + m.UV[fi][1] * w[1] + m.UV[fi][2] * w[2]
            c = tex_img[min(size - 1, max(0, int((1 - u.y) * size))), min(size - 1, max(0, int(u.x * size)))]
            chroma = lambda x: x[:2] / max(x.sum(), 1)
            hit += np.abs(chroma(c) - chroma(ref)).sum() < .06 and .6 < (c @ LUM) / (ref @ LUM) < 1.45
        return hit >= 3
    kinds = {}
    for fi in body_faces:
        b = m.top_bone(fi)
        if 'Hand' in b or 'Finger' in b: k = 'skin'
        elif max(m.V[i].z for i in m.F[fi]) < z['Bip01 L Foot'] + .03: k = 'shoes'
        else: k = 'skin' if is_skin(fi) else 'clothes'
        kinds[fi] = k
    meshes = []
    for k in ('skin', 'clothes', 'shoes'):
        s = {fi for fi, v in kinds.items() if v == k}
        if not s: continue
        sub = m.select(lambda fi: fi in s); sub.S = {}
        meshes.append(pack_mesh(blob, sub, bidx, k, k, normals=None, smooth=True))
    head = m.select(lambda fi: m.M[fi] == 'head')
    meshes.append(pack_mesh(blob, head, bidx, 'head', 'head', smooth=True))
    hair = m.select(lambda fi: m.M[fi] == 'opacity')
    if hair.F: meshes.append(pack_mesh(blob, hair, bidx, 'hair', 'hair'))
    # a tunic over the top of what the child already wears
    full = m.select(lambda fi: m.M[fi] in ('body', 'head')); full.S = {}
    fit = Fitter(full, bones)
    neck, waist, knee = fit.bone['Bip01 Neck'], fit.z['Bip01 Pelvis'], fit.z['Bip01 L Calf']
    B = fit.body
    scale = waist / .895
    torso = lambda fi: not is_arm(B.top_bone(fi)) and 'Head' not in B.top_bone(fi) and B.centre(fi).z > waist - .03 * scale
    upper = lambda fi: ('UpperArm' in B.top_bone(fi)) or torso(fi)
    clips_ = [((0, neck.y - .05, neck.z - .025 * scale), (0, -.55, 1), lambda c: abs(c.x) < .11), ((0, 0, waist + .09 * scale), (0, 0, -1), lambda c: abs(c.x) < .25)]
    clips_ += [(*fit.arm_cut(s, .6), (lambda c, s=s, k=scale: (c.x > .19 * k) if s == 'L' else (c.x < -.19 * k))) for s in ('L', 'R')]
    add = lambda n, mesh, mat, **kw: meshes.append(pack_mesh(blob, mesh, bidx, n, mat, **kw))
    add('tunic', fit.shell(upper, .018, clips_), 'linen', smooth=True)
    add('tunicSkirt', fit.skirt(knee + .0, top=waist + .12 * scale, na=102, nz=14, pleat=.2, flare=.05, lift=.008, flap=False), 'linen')
    add('belt', fit.sash(na=56, ends=False), 'sash')
    col = head_texture(prefix, m, 'm' if av.startswith('Male') else 'f')
    body_img = np.clip(tex_img * skin_gain(tex_img, m, hands), 0, 255)
    lum = blur(np.repeat((tex_img @ LUM)[..., None], 3, 2), 3)[..., 0]
    cm = mask_of(m, [fi for fi, k in kinds.items() if k == 'clothes'], size) > .5
    mean = np.median(lum[cm]) if cm.any() else 128
    cloth = np.clip(225 + (lum - mean) * .22, 150, 255)
    tex = {'head': b64(col.resize((1024, 1024), Image.LANCZOS), 86), 'headN': b64(tga(prefix + '_head_normal').resize((512, 512), Image.LANCZOS), 86),
           'body': b64(Image.fromarray(body_img.astype(np.uint8)).resize((512, 512), Image.LANCZOS)),
           'clothes': b64(Image.fromarray(np.repeat(cloth[..., None], 3, 2).astype(np.uint8)).resize((512, 512), Image.LANCZOS), 80)}
    if hair.F:
        op = np.asarray(Image.open(f'{RB}/{prefix}_opacity_color.tga').convert('RGBA'), float)
        rgb = np.stack([op[..., :3] @ LUM * .25, op[..., :3] @ LUM * .21, op[..., :3] @ LUM * .19], -1) + 6
        tex['hair'] = b64(Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8)).resize((512, 512), Image.LANCZOS), 82)
        tex['hairA'] = b64(Image.fromarray(op[..., 3].astype(np.uint8)).convert('RGB').resize((512, 512), Image.LANCZOS), 82)
    clips = motions(blob, bones, 'm' if av.startswith('Male') else 'f', CHILD_CLIPS)
    write(name, {'rig': rig, 'meshes': meshes, 'tex': tex, 'clips': clips, 'bin': base64.b64encode(bytes(blob.b)).decode()})

def build_cloth():
    if not wanted('cloth'): return
    lin_c, lin_n = linen((236, 234, 228))
    write('cloth', {'tex': {'linen': b64(lin_c, 82), 'weave': b64(lin_n, 80),
                            'pleats': b64(pleated(2048, 512, kilt_phase, kilt_plain), 84),
                            'trim': b64(pleated(256, 512, lambda u: u * 9, lambda u: u * 0, band=True), 86),
                            'collar': b64(collar_tex(), 88)}})

build_cloth()
build_body('m'); build_body('f')
for h in HEADS_M: build_head('m', h)
for h in HEADS_F: build_head('f', h)
for c in CHILDREN: build_child(c)
