"""shell.py：整间屋合成一个 3D 壳，给「一套画面」用。
  python shell.py mesh  项目     形状 → work/shell.npz；每站整圈的远近、每点是哪件东西 → work/view-站.npz
  python shell.py light 项目     用 3D 的灯算每个点多亮（照片看不到的地方靠它补）→ work/light.npz。形状只改一点点会沿用旧的
窗怎么处理：unit.json 里 "view":"open" 的窗会真的看出去（用窗边那站的照片当远景）；"card" 的窗连窗帘变成一面平的画，
因为 AI 画的窗帘褶子跟 3D 对不上，平的就不会错位。"""
import sys, os, json, time
import numpy as np, bpy, cv2
from mathutils import Vector
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import house
from house import pi, pano, camera, setup, spots
W = 4096      # 整圈图多宽

def bbox(o): v = [o.matrix_world@x.co for x in o.data.vertices]; return np.array([[min(p[i] for p in v) for i in range(3)], [max(p[i] for p in v) for i in range(3)]])
def windows(log=True):
    """窗、窗帘、玻璃变成「一套画面」要的样子"""
    glass, drapes, n = [], {}, []
    for o in list(bpy.data.objects):
        if o.type != 'MESH': continue
        ms = [m.name for m in o.data.materials if m]
        if o.get('hint'): o.hide_render = True; continue
        if 'winglass' in ms: glass.append((o, bbox(o)))
        if o.get('item') == 'drapes': drapes.setdefault(o['grp'], []).append(o)
        if o.get('item') in ('shower', 'screen') and any(m in ('chrome', 'glass') for m in ms): o.hide_render = True; continue      # 花洒、玻璃隔间：AI 画的样子跟 3D 不一样，只留照片的
        if o.get('tag') == 'city' or any(m in ('smoke', 'sheer') for m in ms) or ('glass' in ms and max(o.dimensions) >= .5): o.hide_render = True      # 桌上的酒杯、瓶子留着当真玻璃
    for o, b in glass:
        o.hide_render = True
        if o.get('view') == 'open': n.append('看出去'); continue
        c = b.mean(0); ax = 0 if b[1][0]-b[0][0] > b[1][1]-b[0][1] else 1; ot = 1-ax; best = None      # ax＝窗的方向
        for g, L in drapes.items():
            q = np.array([bbox(x) for x in L if x.data.materials[0].name in ('drape', 'sheer', 'led')]); lo, hi = q[:, 0].min(0), q[:, 1].max(0); m = (lo+hi)/2
            if abs(m[ot]-c[ot]) < .8 and abs(m[ax]-c[ax]) < .8 and (hi[ax]-lo[ax] > hi[ot]-lo[ot]) and (best is None or abs(m-c).sum() < best[0]): best = (abs(m-c).sum(), g, lo, hi)
        if best is None: u0, u1, z0, z1, y = b[0][ax], b[1][ax], b[0][2], b[1][2], c[ot]      # 没有窗帘的小窗：玻璃那一面
        else:
            _, g, lo, hi = best; q = np.array([bbox(x) for x in drapes[g] if x.data.materials[0].name == 'drape']); y = (q[:, 0, ot].min()+q[:, 1, ot].max())/2; u0, u1, z0, z1 = lo[ax]-.01, hi[ax]+.01, 0, kit_ceil()-.025
            for x in drapes[g]:
                if x.data.materials[0].name in ('drape', 'sheer'): x.hide_render = True
        p = []
        for u, z in ((u0, z0), (u1, z0), (u1, z1), (u0, z1)): q = [0, 0, z]; q[ax] = u; q[ot] = y; p.append(tuple(map(float, q)))
        me = bpy.data.meshes.new('card'); me.from_pydata(p, [], [(0, 1, 2, 3)]); me.materials.append(bpy.data.materials['wall']); w = bpy.data.objects.new('card', me); bpy.context.scene.collection.objects.link(w); w['tag'] = 'card'; w['grp'] = 9000+len(n); n.append('平面')
    for o in bpy.data.objects:      # 看得出去的窗：窗帘顶藏进天花，不留波浪边
        if o.type == 'MESH' and not o.hide_render and len(o.data.materials) and o.data.materials[0] and o.data.materials[0].name == 'drape' and len(o.data.vertices) > 500:
            for v in o.data.vertices:
                if v.co.z > 2.5: v.co.z = 2.5+(v.co.z-2.5)*2.45
    if log: print('窗：', '、'.join(n), flush=True)
def kit_ceil(): import kit; return kit.CEIL

def cut(V, T, A, L):
    """边长过 L 的对半切，相邻两块一起切，不留缝。A＝每块的标签"""
    while True:
        e = np.sort(T[:, [[0, 1], [1, 2], [2, 0]]].reshape(-1, 2), 1); u, inv = np.unique(e, axis=0, return_inverse=True); inv = inv.ravel(); m = np.linalg.norm(V[u[:, 0]]-V[u[:, 1]], axis=1) > L
        if not m.any(): return V, T, A
        nid = np.full(len(u), -1); nid[m] = len(V)+np.arange(m.sum()); V = np.vstack([V, (V[u[m, 0]]+V[u[m, 1]])/2]); M = nid[inv].reshape(-1, 3); c = (M >= 0).sum(1); out = [T[c == 0]]; oa = [A[c == 0]]
        def roll(i, first): r = (first[:, None]+np.arange(3)) % 3; return np.take_along_axis(T[i], r, 1), np.take_along_axis(M[i], r, 1)
        i = np.where(c == 1)[0]
        if len(i): t, q = roll(i, (M[i] >= 0).argmax(1)); a, b, d = t.T; x = q[:, 0]; out += [np.c_[a, x, d], np.c_[x, b, d]]; oa += [A[i]]*2
        i = np.where(c == 2)[0]
        if len(i): t, q = roll(i, ((M[i] < 0).argmax(1)+1) % 3); a, b, d = t.T; x, y = q[:, 0], q[:, 1]; out += [np.c_[x, b, y], np.c_[a, x, y], np.c_[a, y, d]]; oa += [A[i]]*3
        i = np.where(c == 3)[0]
        if len(i): a, b, d = T[i].T; x, y, z = M[i].T; out += [np.c_[a, x, z], np.c_[x, b, y], np.c_[z, y, d], np.c_[x, y, z]]; oa += [A[i]]*4
        T = np.vstack(out); A = np.concatenate(oa)
def pieces(v, t):
    """一件里面分开的每一小块（桌脚、框、把手）各自编号，顺便认出又细又长的条"""
    lb = np.arange(len(v)); e = np.vstack([t[:, [0, 1]], t[:, [1, 2]]])
    while True:
        q = np.minimum(lb[e[:, 0]], lb[e[:, 1]]); n = lb.copy(); np.minimum.at(n, e[:, 0], q); np.minimum.at(n, e[:, 1], q); n = n[n]
        if (n == lb).all(): break
        lb = n
    u, pc = np.unique(lb[t[:, 0]], return_inverse=True); pc = pc.ravel(); nc = len(u); q = v.astype(np.float64)-v.mean(0); a, b, c = q[t[:, 0]], q[t[:, 1]], q[t[:, 2]]
    ar = np.bincount(pc, np.linalg.norm(np.cross(b-a, c-a), axis=1)/2, nc); vo = np.abs(np.bincount(pc, (a*np.cross(b, c)).sum(1)/6, nc)); lo, hi = np.full((nc, 3), 9e9), np.full((nc, 3), -9e9)
    for x in (a, b, c): np.minimum.at(lo, pc, x); np.maximum.at(hi, pc, x)
    Lg = np.linalg.norm(hi-lo, axis=1); return pc, nc, (4*vo/np.maximum(ar, 1e-9) < .055)&(ar/np.maximum(Lg, 1e-6)**2 < .3)&(vo > 1e-9)

def mesh(proj, s, L=.1):
    """→ work/shell.npz：P 点、T 面、cl 材质、gr 哪一件、kd 种类、rod 细条、comp 小块、nn 法线、va 面积"""
    t0 = time.time(); bpy.context.view_layer.update(); dg = bpy.context.evaluated_depsgraph_get(); mats, tags, VV, TT, AA, name, n, CN = [], [], [], [], [], {}, 0, 0
    for o in bpy.data.objects:
        if o.type != 'MESH' or o.hide_render: continue
        e = o.evaluated_get(dg); me = e.to_mesh(); me.calc_loop_triangles(); nt = len(me.loop_triangles)
        if not nt: continue
        v = np.empty(len(me.vertices)*3, np.float32); me.vertices.foreach_get('co', v); m4 = np.array(o.matrix_world); v = v.reshape(-1, 3)@m4[:3, :3].T+m4[:3, 3]
        t = np.empty(nt*3, np.int32); me.loop_triangles.foreach_get('vertices', t); t = t.reshape(-1, 3); mi = np.empty(nt, np.int32); me.loop_triangles.foreach_get('material_index', mi)
        if np.linalg.det(m4[:3, :3]) < 0: t = t[:, ::-1]
        pc, nc, rod = pieces(v, t); ids = []
        for x in (m.name for m in o.data.materials):
            if x not in mats: mats.append(x)
            ids.append(mats.index(x))
        tg = o.get('tag') or 'furn'; g = 0 if tg in ('wall', 'ceil', 'floor') else o.get('grp', 0)
        if tg not in tags: tags.append(tg)
        name.setdefault(int(g), o.get('item') or o.name.split('.')[0]); a = np.stack([np.array(ids)[mi], pc+CN, rod[pc], np.full(nt, g), np.full(nt, tags.index(tg))], 1); CN += nc
        v, t, a = cut(v.astype(np.float64), t, a, L); VV.append(v); TT.append(t+n); AA.append(a); n += len(v); e.to_mesh_clear()
    V, T, A = np.vstack(VV), np.vstack(TT), np.vstack(AA); del VV, TT, AA
    # 同位置、同方向、同材质的角并成一点
    fn = np.cross(V[T[:, 1]]-V[T[:, 0]], V[T[:, 2]]-V[T[:, 0]]); ar = np.linalg.norm(fn, axis=1); ok = ar > 1e-10; T, A, fn, ar = T[ok], A[ok], fn[ok], ar[ok]; fn /= ar[:, None]; ar /= 2
    qn = np.round(fn*2.5).astype(np.int64)+3; key = ((T.astype(np.int64)*512+(qn[:, 0]*64+qn[:, 1]*8+qn[:, 2])[:, None])*64+A[:, :1]).ravel(); u, first, inv = np.unique(key, return_index=True, return_inverse=True); inv = inv.ravel(); nv = len(u); f = first//3
    P = V[T.ravel()[first]]; nn = np.stack([np.bincount(inv, np.repeat(fn[:, i]*ar, 3), nv) for i in range(3)], 1); nn /= np.maximum(np.linalg.norm(nn, axis=1, keepdims=True), 1e-12)
    doors = np.array([[s.P(p) for p in d['gap']] for d in s.u['doors']], np.float32)
    np.savez(f'{proj}/work/shell.npz', P=P.astype(np.float32), T=inv.reshape(-1, 3).astype(np.int32), cl=A[f, 0].astype(np.int16), comp=A[f, 1].astype(np.int32), rod=A[f, 2].astype(bool), gr=A[f, 3].astype(np.int32), kd=A[f, 4].astype(np.int8), nn=nn.astype(np.float32), va=np.bincount(inv, np.repeat(ar/3, 3), nv).astype(np.float32), mats=np.array(mats), tags=np.array(tags), doors=doors, names=np.array([f'{a}:{b}' for a, b in name.items()]))
    print('形状：点', nv, '面', len(T), '件', len(name), '门', len(doors), round(time.time()-t0, 1), '秒', flush=True)
def views(proj, s):
    """每站整圈：d＝多远（米，看出窗外＝500），i＝第几件东西、什么材质"""
    OB = [o for o in bpy.data.objects if o.type == 'MESH' and not o.hide_render]; MA = list(bpy.data.materials)
    for i, o in enumerate(OB): o.pass_index = i+1
    for i, m in enumerate(MA): m.pass_index = i+1
    c = setup(W, W//2, 1); y = c.cycles; y.use_denoising = False; y.use_adaptive_sampling = False; y.max_bounces = 0; y.pixel_filter_type = 'BOX'; y.filter_width = .01; cam = camera(); pano(cam); v = c.view_layers[0]; v.use_pass_z = True; v.use_pass_object_index = True; v.use_pass_material_index = True; v.pass_alpha_threshold = 0
    c.use_nodes = True; nt = c.node_tree; nt.nodes.clear(); rl = nt.nodes.new('CompositorNodeRLayers'); cb = nt.nodes.new('CompositorNodeCombineColor'); f = nt.nodes.new('CompositorNodeOutputFile'); f.base_path = os.path.abspath(f'{proj}/work'); f.format.file_format = 'OPEN_EXR'; f.format.color_depth = '32'; f.file_slots[0].path = '_v'
    for a, b in (('Depth', 0), ('IndexOB', 1), ('IndexMA', 2)): nt.links.new(rl.outputs[a], cb.inputs[b])
    nt.links.new(cb.outputs[0], f.inputs[0]); nt.links.new(rl.outputs['Image'], nt.nodes.new('CompositorNodeComposite').inputs[0]); S = spots(s.u)
    for a, p in S.items():
        t = time.time(); cam.location = p; house.render(); q = f'{proj}/work/_v{c.frame_current:04d}.exr'; im = bpy.data.images.load(os.path.abspath(q)); im.colorspace_settings.name = 'Non-Color'; x = np.empty(len(im.pixels), np.float32); im.pixels.foreach_get(x); x = x.reshape(W//2, W, -1)[::-1]; bpy.data.images.remove(im); os.remove(q)
        d = x[..., 0].clip(0, 500); np.savez(f'{proj}/work/view-{a}.npz', d=d.astype(np.float16), i=np.round(x[..., 1:3]).astype(np.uint16))
        print(a, round(time.time()-t, 1), '秒，看得到窗外 %.1f%%' % ((d > 60).mean()*100), '最近的东西 %.2f 米' % float(d[W//8:W//8*3].min()), flush=True)
    LV = []      # 每扇门板：第几件、中心、面朝哪边＋半厚、往哪边长＋半长、把手在哪里（photos.py 清把手用）
    for i, o in enumerate(OB):
        if o.get('tag') not in ('leaf', 'leafmain') or 'door' not in [m.name for m in o.data.materials if m]: continue
        b = np.array([list(o.matrix_world@Vector(x)) for x in o.bound_box]); e = b[[4, 3, 1]]-b[0]; L = np.linalg.norm(e, axis=1); k = L.argmin(); a = L.argsort()[1]; H = [bbox(x).mean(0) for x in OB if x.get('grp') == o.get('grp') and x is not o]; LV.append([i+1, *map(float, b.mean(0)), *map(float, e[k]/L[k]), float(L[k]/2), *map(float, e[a]/L[a]), float(L[a]/2), [[float(q) for q in h] for h in H]])
    json.dump(dict(spots=S, leaves=LV, objects=[(o.get('item') or o.name.split('.')[0], o.get('tag'), [m.name for m in o.data.materials if m]) for o in OB], materials=[m.name for m in MA]), open(f'{proj}/work/views.json', 'w', encoding='utf-8'), ensure_ascii=False)

def reuse(proj, z):
    """形状只改了一点点 → 旧的光对到新的点上，不用重算"""
    f = f'{proj}/work/light.npz'
    if not os.path.exists(f): return None
    a = np.load(f); v = lambda P, n: (lambda q: np.ascontiguousarray(q).view(np.dtype((np.void, q.dtype.itemsize*6))).ravel())(np.c_[np.round(P*2000), np.round(n*3)].astype(np.int32)); ka, kb = v(a['P'], a['nn']), v(z['P'], z['nn']); u, i = np.unique(ka, return_index=True); j = np.searchsorted(u, kb).clip(0, len(u)-1); hit = u[j] == kb
    if hit.mean() < .97: return None
    L = np.zeros((len(kb), 3), np.float32); L[hit] = a['L'][i[j[hit]]]; d = np.flatnonzero(~hit)
    if len(d): q, _ = cv2.flann_Index(np.c_[a['P'], a['nn']*.1].astype(np.float32), dict(algorithm=1, trees=2)).knnSearch(np.c_[z['P'][d], z['nn'][d]*.1].astype(np.float32), 3, params=dict(checks=32)); L[d] = a['L'][q].mean(1)
    print('光：沿用旧的（%.1f%% 直接对得上）' % (hit.mean()*100), flush=True); return L
def light(proj, spp=24):
    z = np.load(f'{proj}/work/shell.npz'); L = reuse(proj, z)
    if L is None:
        t0 = time.time(); P, T, mats = z['P'], z['T'], [str(x) for x in z['mats']]
        for o in bpy.data.objects:
            if o.type == 'MESH': o.hide_render = True; o.hide_viewport = True
        me = bpy.data.meshes.new('shell'); nt = len(T); me.vertices.add(len(P)); me.vertices.foreach_set('co', P.ravel()); me.loops.add(nt*3); me.loops.foreach_set('vertex_index', T.ravel()); me.polygons.add(nt); me.polygons.foreach_set('loop_start', np.arange(0, nt*3, 3, dtype=np.int32)); me.polygons.foreach_set('material_index', z['cl'][T[:, 0]].astype(np.int32)); me.polygons.foreach_set('use_smooth', np.ones(nt, bool))
        for n in mats: me.materials.append(bpy.data.materials.get(n) or bpy.data.materials['wall'])
        a = me.color_attributes.new('L', 'FLOAT_COLOR', 'POINT'); me.color_attributes.active_color = a; me.update(); o = bpy.data.objects.new('shell', me); bpy.context.scene.collection.objects.link(o); c = setup(64, 64, spp); y = c.cycles; y.use_denoising = False; y.use_adaptive_sampling = False; y.sample_clamp_indirect = 2; y.sample_clamp_direct = 6; y.max_bounces = 4; y.diffuse_bounces = 3; camera()
        bpy.ops.object.select_all(action='DESELECT'); bpy.context.view_layer.objects.active = o; o.select_set(True); b = c.render.bake; b.use_pass_direct = True; b.use_pass_indirect = True; b.use_pass_color = False; b.target = 'VERTEX_COLORS'; 
        with house.quiet(): bpy.ops.object.bake(type='DIFFUSE')
        L = np.empty(len(P)*4, np.float32); me.color_attributes['L'].data.foreach_get('color', L); L = L.reshape(-1, 4)[:, :3]
        print('光：重算', round(time.time()-t0), '秒，全黑的点 %.0f%%' % ((L.max(1) < 1e-4).mean()*100), flush=True)
    np.savez(f'{proj}/work/light.npz', P=z['P'], nn=z['nn'], L=L)

if __name__ == '__main__':
    if len(sys.argv) < 3: sys.exit(__doc__)
    cmd, proj = sys.argv[1:3]; os.makedirs(f'{proj}/work', exist_ok=True); t0 = time.time(); s = house.build(house.load(proj)); windows(cmd == 'mesh')
    if cmd == 'mesh': mesh(proj, s); views(proj, s)
    else: light(proj, int(sys.argv[3]) if len(sys.argv) > 3 else 24)
    print('共', round(time.time()-t0), '秒', flush=True)
