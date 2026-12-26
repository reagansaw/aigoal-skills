"""camera.py：在「一套画面」的屋里，用真的 3D 相机去拍。每个点认哪张照片已经固定好（bake.py），这里只管拍；地板、镜子、金属是真的反光。
  python camera.py shoot 项目 输出夹 [--w 1080] [--spp 12] [--frames 0:300 或 0,30,60] [--blur 0.5] [--holes] [--route 路线.json]
  python camera.py pano  项目 输出夹 [--w 4096] [--at 站位,站位]        每站一张整圈图（走动版网页用）
  python camera.py top   项目 输出夹 [--w 2000]                          天花拿掉从上面看：top.jpg（正上方）、3d-plan.jpg（3D 户型图）
  python camera.py depth 项目 输出夹 --frames 0,12,24 [--w 540]          每格的远近（check.py 查「忽有忽无」用）
--frames 0:300 是一段一段拍，已经有的会跳过，中途断了再跑一次就接着拍；--holes 把没有照片、靠补的地方涂成粉红色。"""
import sys, os, json, math, time, argparse
import numpy as np, bpy
from mathutils import Matrix, Vector
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
pi = math.pi

class Nodes:
    """少打一点字的材质节点小工具"""
    def __init__(s, t): s.n = t.nodes; s.l = t.links; s.n.clear()
    def new(s, t, **k):
        o = s.n.new(t)
        for a, b in k.items(): setattr(o, a, b)
        return o
    def put(s, i, v):
        if v is None: return
        if hasattr(v, 'is_output'): s.l.new(v, i)
        else: i.default_value = v
    def m(s, op, a, b=None, c=None, clamp=False):
        o = s.new('ShaderNodeMath', operation=op, use_clamp=clamp)
        for i, v in enumerate((a, b, c)): s.put(o.inputs[i], v)
        return o.outputs[0]
    def v(s, op, a, b=None, sc=None, val=False): o = s.new('ShaderNodeVectorMath', operation=op); s.put(o.inputs[0], a); s.put(o.inputs[1], b); s.put(o.inputs[3], sc); return o.outputs[1] if val else o.outputs[0]
    def sep(s, v): o = s.new('ShaderNodeSeparateXYZ'); s.l.new(v, o.inputs[0]); return o.outputs
    def com(s, x, y, z=0.):
        o = s.new('ShaderNodeCombineXYZ')
        for i, q in enumerate((x, y, z)): s.put(o.inputs[i], q)
        return o.outputs[0]
    def mix(s, f, a, b): o = s.new('ShaderNodeMix', data_type='RGBA'); s.put(o.inputs[0], f); s.put(o.inputs[6], a); s.put(o.inputs[7], b); return o.outputs[2]
    def att(s, n): return s.new('ShaderNodeAttribute', attribute_name=n)
    def pos(s): return s.new('ShaderNodeNewGeometry').outputs['Position']
    def rot(s, d): x = s.sep(d); return s.com(x[1], s.m('MULTIPLY', x[0], -1), x[2])      # 整圈图正中间朝 +y，Blender 的朝 +x
    def emit(s, c, k=1.): e = s.new('ShaderNodeEmission'); s.put(e.inputs[0], c); s.put(e.inputs[1], k); return e.outputs[0]
    def noise(s, sc, dt, dis=0.): n = s.new('ShaderNodeTexNoise'); n.inputs['Scale'].default_value = sc; n.inputs['Detail'].default_value = dt; n.inputs['Distortion'].default_value = dis; s.l.new(s.pos(), n.inputs['Vector']); return n.outputs[0]
    def glossy(s, rough, c=(1, 1, 1, 1)): g = s.new('ShaderNodeBsdfGlossy'); g.inputs['Roughness'].default_value = rough; s.put(g.inputs['Color'], c); return g.outputs[0]
    def shine(s, base, rough, ior, amt=1.):
        """照片颜色上面加一层真的反光（越斜看越亮）"""
        f = s.new('ShaderNodeFresnel'); f.inputs[0].default_value = ior; x = s.new('ShaderNodeMixShader'); s.put(x.inputs[0], s.m('MULTIPLY', f.outputs[0], amt)); s.l.new(base, x.inputs[1]); s.l.new(s.glossy(rough), x.inputs[2]); return x.outputs[0]
def material(n, f): m = bpy.data.materials.new(n); m.use_nodes = True; t = Nodes(m.node_tree); o = t.new('ShaderNodeOutputMaterial'); t.l.new(f(t), o.inputs[0]); return m

def photo(t, ctx, use, hole=None, leaf=False):
    """这一小面的颜色：从固定认好的那几张照片投过来；照片看不到的用补的颜色。hole＝没有一站看得到的地方涂这个颜色（门框、把手这些故意不用照片的不算，不然学生会白白多出照片）"""
    F = t.att('F').outputs['Color']; N, ST, CO, DI = ctx
    if not use and not hole: return F
    P = t.pos(); NR = t.new('ShaderNodeNewGeometry').outputs['True Normal']; ch = []; C = Wt = S = None
    def see(i):      # 站位看不看得到这一点
        V = t.v('SUBTRACT', P, ST[i]); L = t.v('LENGTH', V, val=True); r = t.rot(t.v('NORMALIZE', V)); q = t.new('ShaderNodeTexEnvironment', image=DI[i], interpolation='Linear'); t.l.new(r, q.inputs[0])
        k = t.m('MAXIMUM', t.m('ABSOLUTE', t.m('DIVIDE', t.v('DOT_PRODUCT', NR, V, val=True), L)), .06); tan = t.m('DIVIDE', t.m('SQRT', t.m('SUBTRACT', 1.0001, t.m('MULTIPLY', k, k))), k); tol = t.m('MULTIPLY_ADD', L, t.m('MULTIPLY_ADD', tan, NEAR[2], NEAR[1]), NEAR[0]); return r, t.m('MULTIPLY', t.m('SUBTRACT', t.m('ADD', t.m('MULTIPLY', q.outputs[0], FAR), tol), L), 80, clamp=True)
    if hole:
        a = see(0)[1]
        for i in range(1, len(N)): a = t.m('MAXIMUM', a, see(i)[1])
        F = t.mix(a, hole, F)
    if not use: return F
    for j in range((len(N)+3)//4): a = t.att(f'W{j}'); x = t.sep(a.outputs['Color']); ch += [x[0], x[1], x[2], a.outputs['Alpha']]
    for i in use:
        r, vis = see(i); e = t.new('ShaderNodeTexEnvironment', image=CO[i], interpolation='Linear'); t.l.new(r, e.inputs[0]); w = t.m('MULTIPLY', vis, ch[i]); s = t.m('MULTIPLY', vis, t.m('GREATER_THAN', ch[i], 1e-8)); c = t.v('SCALE', e.outputs[0], sc=w)
        C = c if C is None else t.v('ADD', C, c); Wt = w if Wt is None else t.m('ADD', Wt, w); S = s if S is None else t.m('ADD', S, s)
    col = t.v('SCALE', C, sc=t.m('DIVIDE', 1, t.m('MAXIMUM', Wt, 1e-20))); ok = t.m('MULTIPLY', t.m('MULTIPLY', S, 1.6, clamp=True), t.att('F').outputs['Alpha'])
    if leaf: x = t.sep(col); g = t.m('DIVIDE', x[1], t.m('MAXIMUM', t.m('MAXIMUM', x[0], x[2]), 1e-3)); ok = t.m('MULTIPLY', ok, t.m('MULTIPLY', t.m('SUBTRACT', g, .98), 10, clamp=True))      # 叶子只收绿色的
    return t.mix(ok, F, col)

def eyes(z, R, L, w=66, h=117, vfov=88):
    """每格撒一把线，看镜头真的看到哪些面（玻璃后面、镜子里、地板倒影也算）→ 每格一串面的编号；-1 是什么都打不到。R 每个只有位置、没有方向＝整圈都看"""
    P, T = z['P'], z['T']; me = bpy.data.meshes.new('probe'); me.vertices.add(len(P)); me.vertices.foreach_set('co', P.astype(np.float32).ravel()); me.loops.add(len(T)*3); me.loops.foreach_set('vertex_index', T.astype(np.int32).ravel()); me.polygons.add(len(T)); me.polygons.foreach_set('loop_start', np.arange(0, len(T)*3, 3, dtype=np.int32)); me.update(); o = bpy.data.objects.new('probe', me); bpy.context.scene.collection.objects.link(o); bpy.context.view_layer.update(); dg = bpy.context.evaluated_depsgraph_get(); e = o.evaluated_get(dg)
    mats = [str(x) for x in z['mats']]; cl = z['cl'][T[:, 0]]; is_ = lambda n: cl == (mats.index(n) if n in mats else -1); gl, mr, fl = is_('glass'), is_('mirror'), is_('floor'); f = .5*h/math.tan(math.radians(vfov)/2);  many = 240000; ball = lambda: (Vector((math.cos(b)*math.sqrt(1-c*c), math.sin(b)*math.sqrt(1-c*c), c)) for c, b in ((1-2*(j+.5)/many, pi*(1+5**.5)*j) for j in range(many))); out = {}      # 整圈图撒 24 万条线：门缝很窄，撒得疏就会漏掉，露出一条天空
    for i in L:
        p = Vector(R[i][:3]); S = []; jx, jy = i*.754877666 % 1, i*.569840291 % 1; D = ball() if len(R[i]) == 3 else [turn(R[i]).to_3x3()@Vector(((x+jx-w/2)/f, (h/2-y-jy)/f, -1)).normalized() for y in range(h) for x in range(w)]      # 每格的线错开一点，窄缝也扫得到
        for d in D:
            a, v = p, d
            for _ in range(4):
                ok, c, n, k = e.ray_cast(a, v)
                if not ok: S.append(-1); break
                S.append(k)
                if gl[k]: a = c+v*.002
                elif mr[k] or fl[k]: v = v-2*v.dot(n)*n; a = c+v*.002
                else: break
        out[i] = np.array(S)
    bpy.data.objects.remove(o); bpy.data.meshes.remove(me); return out

def visible(z, at, see=None):
    """镜头站过的地方，四面八方看得到哪里（墙、天花、门会挡，家私不挡）→ 每个面要不要载入。只载入看得到的几间房，8GB 内存的电脑也跑得动。
    see＝eyes() 真的看到的面，用来核对：漏掉的连同旁边一起补回来，不然会有破洞，看到外面的天"""
    P, T = z['P'], z['T']; tg = [str(x) for x in z['tags']]; k = z['kd'][T[:, 0]]; v = .06; lo = P.min(0)-.12; n = np.ceil((P.max(0)+.12-lo)/v).astype(int); ix = lambda p: tuple(((p-lo)/v).astype(np.int32).clip(0, n-1).T); C = P[T].mean(1); hard = np.isin(k, [tg.index(x) for x in ('wall', 'ceil', 'leaf', 'leafmain', 'card') if x in tg]); wall = np.zeros(n, bool); t = P[T[hard]]
    for q in (t[:, 0], t[:, 1], t[:, 2], t.mean(1), (t[:, 0]+t[:, 1])/2, (t[:, 1]+t[:, 2])/2, (t[:, 0]+t[:, 2])/2): wall[ix(q)] = True
    i = np.arange(20000)+.5; a = np.arccos(1-2*i/len(i)); b = pi*(1+5**.5)*i; D = np.stack([np.cos(b)*np.sin(a), np.sin(b)*np.sin(a), np.cos(a)], 1).astype(np.float32); st = np.arange(.05, 15, .05, dtype=np.float32); vis = np.zeros(n, bool); mats = [str(x) for x in z['mats']]; mr = z['cl'][T[:, 0]] == (mats.index('mirror') if 'mirror' in mats else -1); todo = [np.array(p, np.float32) for p in at]; mc = [P[T[mr&(z['gr'][T[:, 0]] == g)]].reshape(-1, 3).mean(0) for g in np.unique(z['gr'][T[mr][:, 0]])] if mr.any() else []; done = 0; nr = np.cross(P[T[:, 1]]-P[T[:, 0]], P[T[:, 2]]-P[T[:, 0]]); thin = np.isin(k, [tg.index(x) for x in ('wall', 'ceil', 'floor') if x in tg])&~np.isin(z['cl'][T[:, 0]], [i for i, x in enumerate(mats) if x == 'frame'])
    while done < len(todo):
        for o in todo[done:]:
            for c in range(0, len(D), 5000):
                q = o+D[c:c+5000, None]*st[None, :, None]; out = ((q < lo)|(q > lo+n*v)).any(2); g = ((q-lo)/v).astype(np.int32).clip(0, n-1); h = wall[g[..., 0], g[..., 1], g[..., 2]]|out; f = np.where(h.any(1), h.argmax(1), len(st)); m = np.arange(len(st))[None] <= f[:, None]+1; g = g[m&~out]; vis[g[:, 0], g[:, 1], g[:, 2]] = True
        done = len(todo)
        for m in list(mc):      # 看得到镜子 → 镜子里看得到的也要载入
            if vis[ix(m[None])].any() or any(vis[ix(m[None]+d)].any() for d in np.eye(3)*.12) or any(vis[ix(m[None]-d)].any() for d in np.eye(3)*.12): todo.append(m); mc = [x for x in mc if x is not m]
    def fat(b, r=2):
        for _ in range(r):
            for ax in range(3): e = b.copy(); s0 = [slice(None)]*3; s1 = [slice(None)]*3; s0[ax] = slice(1, None); s1[ax] = slice(None, -1); e[tuple(s0)] |= b[tuple(s1)]; e[tuple(s1)] |= b[tuple(s0)]; b = e
        return b
    front = np.zeros(len(T), bool)
    for o in todo: front |= ((o-C)*nr).sum(1) > 0
    vis = fat(vis); pick = lambda b: b[ix(C)]|b[ix(P)][T].any(1); m = pick(vis)&(front|~thin)      # 墙的背面（隔壁房那一面）看不到，不载入
    if see is not None:
        s = see[see >= 0]; bad = np.unique(s[~m[s]])
        if len(bad): b = np.zeros(n, bool); b[ix(C[bad])] = True; m |= pick(fat(b, 5))
        print(f'核对：漏掉 {len(bad)} 个面' + ('，已经补回来' if len(bad) else ''), flush=True)
    return m, todo
def sizes(z, T, B, at):
    """每张照片在这一段最近会被看多近 → 1 原尺寸、2 一半、4 四分之一。远远看到的用小张，看起来一样，省很多内存"""
    P = z['P']; C = P[T].mean(1); dc = np.min([np.linalg.norm(C-o, axis=1) for o in at], 0); best = z['W'][T].sum(1).argmax(1); w = np.linalg.norm(np.cross(P[T[:, 1]]-P[T[:, 0]], P[T[:, 2]]-P[T[:, 0]]), axis=1)/dc**2; out = []
    for i in range(len(z['names'])):
        q = (B >> i&1).astype(bool)&(best == i)
        if q.sum() < 50: out.append(4); continue
        r = np.linalg.norm(C[q]-z['st'][i], axis=1)/dc[q]; o = np.argsort(r); c = np.cumsum(w[q][o]); x = r[o][np.searchsorted(c, c[-1]*.985)]; out.append(4 if x < .22 else 2 if x < .5 else 1)
    return out
def small(w, a, k):
    """缩小版的照片，用到才做"""
    if k == 1: return f'{w}/p-{a}.jpg'
    import cv2; f = f'{w}/p-{a}@{k}.jpg'; s = f'{w}/p-{a}.jpg'
    if not os.path.exists(f) or os.path.getmtime(f) < os.path.getmtime(s): im = cv2.imdecode(np.fromfile(s, np.uint8), 1); cv2.imencode('.jpg', cv2.resize(im, None, fx=1/k, fy=1/k, interpolation=cv2.INTER_AREA), [1, 95])[1].tofile(f)
    return f
def far_png(w, a):
    """每站的远近存成 16 位灰阶图（最远 26 米），显卡直接读，省内存"""
    import cv2; f = f'{w}/far-{a}.png'; s = f'{w}/view-{a}.npz'
    if not os.path.exists(f) or os.path.getmtime(f) < os.path.getmtime(s): cv2.imencode('.png', np.round(np.load(s)['d'].astype(np.float32).clip(0, FAR)/FAR*65535).astype(np.uint16))[1].tofile(f)
    return f
FAR = 26.; NEAR = .012, .003, .0026      # 站位到这点中间差多少就算被挡住：1.2 公分＋远近的 0.3%＋斜面再放一点（bake.py 用同一组）
def scene(proj, holes=False, at=None, drop=(), sky=None, look=None, trim=None):
    bpy.ops.wm.read_factory_settings(use_empty=True); w = os.path.abspath(f'{proj}/work'); z = np.load(f'{w}/bake.npz'); z = {k: z[k] for k in z.files}; N = [str(a) for a in z['names']]; mats = [str(x) for x in z['mats']]; T, B = z['T'], z['B'].astype(np.int64); fx = z['fixed'][T].all(1); img = lambda p: bpy.data.images.load(p, check_existing=True)
    cup = np.zeros(len(z['P']), bool); gi = mats.index('glass') if 'glass' in mats else -1; q = T[z['cl'][T[:, 0]] == gi]
    if len(q) and os.path.exists(f'{w}/shell.npz'):      # 酒杯、玻璃瓶（弯的、面朝很多方向）跟平的玻璃门分开：弯的小玻璃照真的反光去算，每格的亮点都不一样，影片里会一直闪
        cp = np.load(f'{w}/shell.npz')['comp']
        if len(cp) == len(cup): n = np.cross(z['P'][q[:, 1]]-z['P'][q[:, 0]], z['P'][q[:, 2]]-z['P'][q[:, 0]]); n = n/np.maximum(np.linalg.norm(n, axis=1), 1e-12)[:, None]; e = np.unique(np.c_[cp[q[:, 0]], (np.round(n*5).astype(int)+5)@[121, 11, 1]], axis=0); cup = (np.bincount(e[:, 0], minlength=cp.max()+1) > 14)[cp]&(z['cl'] == gi)
    sz = [1]*len(N)
    if trim is not None:      # 从上面看：外墙一律素色（没有照片拍得到），天花高的灯槽、窗帘盒、窗帘头不要，墙顶全部同一个颜色
        def own(m):      # 这些面用自己的角，换了颜色才不会染到隔壁的面（不然边上一排锯齿）
            nonlocal cup; n = len(z['P']); q = T[m].ravel(); cup = np.concatenate([cup, cup[q]])
            for k in list(z):
                if z[k].ndim and len(z[k]) == n: z[k] = np.concatenate([z[k], z[k][q]])
            T[m] = np.arange(n, n+len(q)).reshape(-1, 3); return slice(n, None)
        c = z['P'][T].mean(1); wl = np.isin(z['kd'][T[:, 0]], [i for i, x in enumerate(z['tags']) if str(x) == 'wall']); up = np.cross(z['P'][T[:, 1]]-z['P'][T[:, 0]], z['P'][T[:, 2]]-z['P'][T[:, 0]]); up = wl&(c[:, 2] > c[wl, 2].max()-.05)&(up[:, 2] > .9*np.linalg.norm(up, axis=1)); is_ = lambda *n: np.isin(z['cl'][T[:, 0]], [i for i, x in enumerate(mats) if x in n]); m = ~(is_('led', 'ledwhite', 'ledpink')&(c[:, 2] > 2.55))&~(is_('drape')&(c[:, 2] > 2.68))&~(is_('ceiling')&(c[:, 2] > 2.5)); d = np.full(len(T), 9.)
        for a, b in zip(trim, trim[1:]+trim[:1]): a, b = np.array(a), np.array(b); q = np.clip(((c[:, :2]-a)@(b-a))/((b-a)@(b-a)), 0, 1)[:, None]; d = np.minimum(d, np.linalg.norm(c[:, :2]-a-q*(b-a), axis=1))
        o = (d < .03)&is_('wall', 'white')&wl&~up; B[o] = 0; fx[o] = True; nw = own(o); z['F'][nw] = (.36, .335, .30)      # own 会换掉 z 里的整份资料，一定要先跑完它，再写颜色
        if 'cut' in mats: nw = own(up); z['cl'][nw] = mats.index('cut')
        T, B, fx = T[m], B[m], fx[m]
    if drop: m = ~np.isin(z['kd'][T[:, 0]], [i for i, x in enumerate(z['tags']) if str(x) in drop]); T, B, fx = T[m], B[m], fx[m]
    if at is not None: m, at = visible(z, at, np.concatenate(list(eyes(z, *look).values())) if look else None); T, B, fx = T[m], B[m], fx[m]; sz = sizes(z, T, B, at)
    use = np.unique(T); T = np.searchsorted(use, T).astype(np.int32); P, W, F, cl, al = z['P'][use], z['W'][use], z['F'][use], z['cl'][use].astype(int), z['A'][use]; al = np.asarray(al); cup = cup[use]; nu = [i for i in range(len(N)) if (B >> i&1).any()] or [0]; B = sum((B >> i&1) << j for j, i in enumerate(nu)); W = W[:, nu]; N = [N[i] for i in nu]; ST = [tuple(map(float, z['st'][i])) for i in nu]; del use      # 用不到的照片也不载入
    CO = [img(small(w, a, sz[i])) for a, i in zip(N, nu)]; DI = [img(far_png(w, a)) for a in N]
    for i in DI: i.colorspace_settings.name = 'Non-Color'
    print(f'载入 {len(T)/1e6:.2f} 百万个面、{len(N)} 张照片：'+'、'.join(a+{1: '', 2: '(半)', 4: '(小)'}[sz[i]] for a, i in zip(N, nu)), flush=True)
    ctx = (N, ST, CO, DI); H = (1, 0, 1, 1) if holes else None; pic = lambda t, u: photo(t, ctx, u, H); col = lambda t: t.att('F').outputs['Color']
    def lamp(t, u): lp = t.new('ShaderNodeLightPath'); return t.emit(pic(t, u), t.m('ADD', 1, t.m('MULTIPLY', lp.outputs['Is Glossy Ray'], 2.5)))      # 灯在反光里要更亮
    def sheen(t): f = t.new('ShaderNodeFresnel'); f.inputs[0].default_value = 1.5; return t.emit(t.mix(t.m('MULTIPLY', f.outputs[0], .5), col(t), (.36, .33, .30, 1)))      # 黑铁：越斜越亮一点就够，不真的算反光（粗糙的反光一定有杂点）
    def metal(t, u): a = t.new('ShaderNodeAddShader'); t.l.new(t.glossy(.08, t.v('SCALE', col(t), sc=2.3)), a.inputs[0]); t.l.new(t.emit(col(t), .3), a.inputs[1]); return a.outputs[0]
    def glass(t):
        a = t.new('ShaderNodeBsdfTransparent'); a.inputs[0].default_value = (.985, .985, .985, 1); f = t.new('ShaderNodeLayerWeight'); x = t.new('ShaderNodeMixShader'); t.put(x.inputs[0], t.m('MULTIPLY_ADD', t.m('POWER', f.outputs['Facing'], 3.), .45, .03)); t.l.new(a.outputs[0], x.inputs[1]); t.l.new(t.glossy(.02), x.inputs[2]); return x.outputs[0]
    def cups(t):      # 小玻璃：透明＋边上淡淡的亮＋一粒小高光，算出来每格都一样顺，不会有杂点
        a = t.new('ShaderNodeBsdfTransparent'); a.inputs[0].default_value = (.965, .97, .97, 1); f = t.new('ShaderNodeLayerWeight'); x = t.new('ShaderNodeMixShader'); t.put(x.inputs[0], t.m('MULTIPLY_ADD', t.m('POWER', f.outputs['Facing'], 2.4), .36, .02)); t.l.new(a.outputs[0], x.inputs[1]); t.l.new(t.emit((.50, .47, .43, 1)), x.inputs[2])
        g = t.m('MULTIPLY', t.m('POWER', t.m('MAXIMUM', t.v('DOT_PRODUCT', t.new('ShaderNodeTexCoord').outputs['Reflection'], (.33, -.27, .904), val=True), 0.), 260.), 1.5); q = t.new('ShaderNodeAddShader'); t.l.new(x.outputs[0], q.inputs[0]); t.l.new(t.emit((1, .95, .88, 1), g), q.inputs[1]); return q.outputs[0]
    fj = json.load(open(f'{w}/floor.json'))
    def floor(t):
        x = t.sep(t.pos()); fw, fh = fj['nx']*fj['R'], fj['ny']*fj['R']; im = t.new('ShaderNodeTexImage', image=img(f'{w}/floor.png'), interpolation='Cubic', extension='EXTEND'); t.l.new(t.com(t.m('DIVIDE', t.m('SUBTRACT', x[0], fj['x0']), fw), t.m('DIVIDE', t.m('SUBTRACT', x[1], fj['y1']-fh), fh)), im.inputs[0])
        b = t.new('ShaderNodeTexBrick', offset=0); tw, th = fj.get('tile', (.6, 1.2))
        for n, v in (('Scale', 1.), ('Brick Width', tw), ('Row Height', th), ('Mortar Size', .0026), ('Mortar Smooth', .3), ('Color1', (1, 1, 1, 1)), ('Color2', (1, 1, 1, 1)), ('Mortar', (.6, .58, .55, 1))): t.put(b.inputs[n], v)
        t.l.new(t.com(x[0], x[1]), b.inputs['Vector']); c = t.v('SCALE', t.v('MULTIPLY', im.outputs[0], b.outputs['Color']), sc=t.m('MULTIPLY_ADD', t.noise(1.6, 8, 1.2), .12, .94)); return t.shine(t.emit(c), .03, 1.5, .9)
    one = dict(cut=material('cut', lambda t: t.emit((.30, .27, .24, 1))), glass=material('glass', glass), cups=material('cups', cups), mirror=material('mirror', lambda t: t.glossy(0., (.93, .94, .94, 1))), floor=material('floor', floor))
    make = dict(photo=lambda t, u: t.emit(pic(t, u)), lamp=lamp, leaf=lambda t, u: t.emit(photo(t, ctx, u, None, True)), wet=lambda t, u: t.shine(t.emit(pic(t, u)), .06, 1.35, .7), cloth=lambda t, u: t.emit(t.v('SCALE', col(t), sc=t.m('MULTIPLY', t.m('MULTIPLY_ADD', t.noise(120, 2), .3, .85), t.m('MULTIPLY_ADD', t.noise(420, 2), .8, .6)))), metal=metal, black=lambda t, u: sheen(t))
    kind = [dict(cut='cut', floor='floor', bathfloor='wet', mirror='mirror', leaf='leaf', led='lamp', ledpink='lamp', ledwhite='lamp', lamp='lamp', sage='cloth', glass='glass').get(n, 'photo') for n in mats]; kn = sorted(set(kind)|{'metal', 'black', 'cups'}); kt = np.array([kn.index(x) for x in kind], np.int64)[cl[T[:, 0]]]; kt[cup[T[:, 0]]] = kn.index('cups')
    dark = np.isin(cl[T[:, 0]], [i for i, n in enumerate(mats) if n in ('black', 'blackgloss', 'dgrey', 'gap')]); kt[fx&dark] = kn.index('black'); kt[fx&~dark] = kn.index('metal'); B[np.isin(kt, [kn.index(x) for x in ('cut', 'floor', 'mirror', 'cloth', 'glass', 'cups', 'metal', 'black') if x in kn])] = 0; uq, mi = np.unique(kt*(1 << 20)+B, return_inverse=True); order = []
    for q in uq: x, b = kn[int(q >> 20)], int(q&((1 << 20)-1)); order.append(one[x] if x in one else material(f'{x}{b}', lambda t, x=x, u=[i for i in range(len(N)) if b >> i&1]: make[x](t, u)))      # 一种「用哪几张照片」一个材质
    me = bpy.data.meshes.new('home'); nt = len(T); me.vertices.add(len(P)); me.vertices.foreach_set('co', P.astype(np.float32).ravel()); me.loops.add(nt*3); me.loops.foreach_set('vertex_index', T.astype(np.int32).ravel()); me.polygons.add(nt); me.polygons.foreach_set('loop_start', np.arange(0, nt*3, 3, dtype=np.int32)); me.polygons.foreach_set('material_index', mi.ravel().astype(np.int32)); me.polygons.foreach_set('use_smooth', np.zeros(nt, bool))
    for n in order: me.materials.append(n)
    W4 = np.zeros((len(P), (len(N)+3)//4*4), np.float32); W4[:, :len(N)] = W
    for j in range(W4.shape[1]//4): a = me.attributes.new(f'W{j}', 'FLOAT_COLOR', 'POINT'); a.data.foreach_set('color', W4[:, j*4:j*4+4].ravel())
    a = me.attributes.new('F', 'FLOAT_COLOR', 'POINT'); a.data.foreach_set('color', np.c_[F, al].astype(np.float32).ravel()); me.update(); me.validate(); o = bpy.data.objects.new('home', me); bpy.context.scene.collection.objects.link(o)
    wd = bpy.data.worlds.new('outside'); bpy.context.scene.world = wd; wd.use_nodes = True; t = Nodes(wd.node_tree); tc = t.new('ShaderNodeTexCoord'); e = t.new('ShaderNodeTexEnvironment', image=img(f'{w}/outside.jpg'), interpolation='Cubic'); t.l.new(t.rot(tc.outputs['Generated']), e.inputs[0]); b = t.new('ShaderNodeBackground'); t.l.new(e.outputs[0], b.inputs[0])
    if sky: b.inputs[0].default_value = (*sky, 1); [t.l.remove(l) for l in list(b.inputs[0].links)]
    t.l.new(b.outputs[0], t.new('ShaderNodeOutputWorld').inputs[0]); return N, ST

def setup(w, h, spp, vfov=88):
    from house import gpu
    c = bpy.context.scene; c.render.engine = 'CYCLES'; gpu(c); y = c.cycles; y.samples = spp; y.use_adaptive_sampling = False; y.use_denoising = False; y.max_bounces = 3; y.diffuse_bounces = 0; y.glossy_bounces = 3; y.transparent_max_bounces = 16; y.min_light_bounces = 3; y.min_transparent_bounces = 16;      # 反光的光线不要半路丢掉，丢了就是一粒一粒的白点，走动时会闪
    y.sample_clamp_indirect = 4; y.use_light_tree = False; y.pixel_filter_type = 'BLACKMAN_HARRIS'; y.filter_width = 1.4; y.seed = 0
    r = c.render; r.resolution_x = w; r.resolution_y = h; r.resolution_percentage = 100; r.use_persistent_data = True; v = c.view_settings; v.view_transform = 'Standard'; v.look = 'None'; v.exposure = 0; v.gamma = 1; r.image_settings.file_format = 'JPEG'; r.image_settings.quality = 97
    d = bpy.data.cameras.new('cam'); d.sensor_fit = 'VERTICAL'; d.angle = math.radians(vfov); d.clip_start = .03; d.clip_end = 4000; o = bpy.data.objects.new('cam', d); c.collection.objects.link(o); c.camera = o; return c, o
def render(write=True):
    from house import render as r; r(write_still=write)
def turn(p): return Matrix.Rotation(-math.radians(p[3]), 4, 'Z')@Matrix.Rotation(pi/2+math.radians(p[4]), 4, 'X')@Matrix.Rotation(-math.radians(p[5]), 4, 'Z')
def pose(o, p): o.matrix_world = Matrix.Translation(p[:3])@turn(p)
def bare(proj):
    """只有形状，没有颜色（算远近用）"""
    bpy.ops.wm.read_factory_settings(use_empty=True); z = np.load(f'{proj}/work/shell.npz'); T = z['T']; T = T[~np.isin(z['cl'][T[:, 0]], [i for i, n in enumerate(z['mats']) if str(n) == 'glass'])]; me = bpy.data.meshes.new('home'); nt = len(T); me.vertices.add(len(z['P'])); me.vertices.foreach_set('co', z['P'].ravel()); me.loops.add(nt*3); me.loops.foreach_set('vertex_index', T.astype(np.int32).ravel()); me.polygons.add(nt); me.polygons.foreach_set('loop_start', np.arange(0, nt*3, 3, dtype=np.int32)); me.update(); bpy.context.scene.collection.objects.link(bpy.data.objects.new('home', me)); bpy.context.scene.world = bpy.data.worlds.new('w')
def far(c, out, w, h, f):
    """目前相机看到的远近（米）→ .npy"""
    if not c.use_nodes:
        c.cycles.samples = 1; c.cycles.max_bounces = 0; c.cycles.pixel_filter_type = 'BOX'; c.cycles.filter_width = .01; c.render.use_motion_blur = False; v = c.view_layers[0]; v.use_pass_z = True; v.pass_alpha_threshold = 0; c.use_nodes = True; n = c.node_tree; n.nodes.clear(); r = n.nodes.new('CompositorNodeRLayers'); o = n.nodes.new('CompositorNodeOutputFile'); o.base_path = out; o.format.file_format = 'OPEN_EXR'; o.format.color_depth = '32'; o.file_slots[0].path = '_z'; n.links.new(r.outputs['Depth'], o.inputs[0]); n.links.new(r.outputs['Image'], n.nodes.new('CompositorNodeComposite').inputs[0])
    render(False); p = f'{out}/_z{c.frame_current:04d}.exr'; im = bpy.data.images.load(p); a = np.empty(len(im.pixels), np.float32); im.pixels.foreach_get(a); a = a.reshape(h, w, -1)[::-1, :, 0].clip(0, 500); bpy.data.images.remove(im); os.remove(p); np.save(f, a)

def frames(s, n):
    if not s: return list(range(n))
    if ':' in s: a, b = s.split(':'); return list(range(int(a or 0), min(n, int(b or n))))
    return [int(x) for x in s.split(',')]
def shoot(proj, out, route, w, spp, fr, blur, holes, h=0):
    t0 = time.time(); R = json.load(open(route))['R']; L = frames(fr, len(R)); f = lambda i: f'{out}/{i:05d}.jpg'; L = [i for i in L if ':' not in fr and fr or not (os.path.exists(f(i)) and os.path.getsize(f(i)) > 9000)]
    if not L: return print('这一段已经拍好了')
    at = [R[L[0]][:3]]
    for i in range(L[0], L[-1]+1) if ':' in fr or not fr else L:
        if np.linalg.norm(np.subtract(R[i][:3], at[-1])) > .12: at.append(R[i][:3])
    scene(proj, holes, at, look=(R, L if ':' not in fr and fr else L[::2]+L[-1:])); c, cam = setup(w, h or w*16//9//2*2, spp); print('备好', round(time.time()-t0, 1), '秒，要拍', len(L), '格', flush=True)
    if blur:      # 相机整条路先放好，转得快的时候才有真相机的动感模糊
        cam.rotation_mode = 'XYZ'; pe = None; r = c.render; r.use_motion_blur = True; r.motion_blur_shutter = blur; r.motion_blur_position = 'CENTER'; lo, hi = max(0, min(L)-2), min(len(R), max(L)+3); c.frame_start, c.frame_end = lo, hi
        for i in range(lo, hi):
            pose(cam, R[i]); m = cam.matrix_world.copy(); q = m.to_euler('XYZ', pe) if pe else m.to_euler('XYZ'); pe = q; cam.location = m.to_translation(); cam.rotation_euler = q; cam.keyframe_insert('location', frame=i); cam.keyframe_insert('rotation_euler', frame=i)
        for fc in cam.animation_data.action.fcurves:
            for kp in fc.keyframe_points: kp.interpolation = 'LINEAR'
    t1 = time.time(); import ease; pc = ease.Pace()
    for k, i in enumerate(L):
        if blur: c.frame_set(i)
        else: pose(cam, R[i])
        c.render.filepath = os.path.abspath(f(i)); render(); pc.step()
        if k % 25 == 24 or k == len(L)-1: e = (time.time()-t1)/(k+1); print(f'{k+1}/{len(L)} 格，每格 {e:.1f} 秒，还要 {e*(len(L)-k-1)/60:.0f} 分钟', flush=True)
def pano(proj, out, w, spp, names, holes):
    u = json.load(open(f'{proj}/unit.json', encoding='utf-8')); from house import spots
    for a, p in spots(u).items():      # 一站一站载入，省内存
        if names and a not in names or not names and os.path.exists(f'{out}/{a}.jpg'): continue
        import ease; ease.wait(); t = time.time(); scene(proj, holes, [p], look=([list(p)], [0])); c, cam = setup(w, w//2, spp); cam.data.type = 'PANO'; cam.data.panorama_type = 'EQUIRECTANGULAR'; cam.rotation_mode = 'XYZ'; cam.rotation_euler = (pi/2, 0, 0); cam.data.clip_start = .02; cam.location = p; c.render.filepath = os.path.abspath(f'{out}/{a}.jpg'); render(); print('整圈图', a, round(time.time()-t, 1), '秒', flush=True)
def top(proj, out, w, spp):
    """天花拿掉，从上面看：top.jpg 正上方（跟户型图一样大小比例，走动版的小地图用），3d-plan.jpg 有立体感的 3D 户型图"""
    u = json.load(open(f'{proj}/unit.json', encoding='utf-8')); from house import to_m
    P = [to_m(u)(p) for p in u['outline']]; scene(proj, drop=('ceil',), sky=(.84, .81, .76), trim=P); c, cam = setup(w, w, spp); xs, ys = zip(*P); g = .25; x0, x1, y0, y1 = min(xs)-g, max(xs)+g, min(ys)-g, max(ys)+g; W, H = x1-x0, y1-y0; r = c.render; r.resolution_y = int(w*H/W); r.image_settings.quality = 94; cam.rotation_mode = 'XYZ'
    cam.data.type = 'ORTHO'; cam.data.sensor_fit = 'HORIZONTAL'; cam.data.ortho_scale = W; cam.location = ((x0+x1)/2, (y0+y1)/2, 30); cam.rotation_euler = (0, 0, 0); r.filepath = os.path.abspath(f'{out}/top.jpg'); render(); json.dump(dict(x0=x0, z0=-y1, w=W, h=H), open(f'{out}/top.json', 'w'))
    f = math.radians(30); cam.data.type = 'PERSP'; cam.data.sensor_fit = 'VERTICAL'; cam.data.angle = f; el = math.radians(68); L = max(H*1.12, W*1.12*r.resolution_y/r.resolution_x)/2/math.tan(f/2)+2.8; cam.location = ((x0+x1)/2, (y0+y1)/2-L*math.cos(el), L*math.sin(el)); cam.rotation_euler = (pi/2-el, 0, 0); r.filepath = os.path.abspath(f'{out}/3d-plan.jpg'); render(); print('俯视图 top.jpg、3D 户型图 3d-plan.jpg', flush=True)

if __name__ == '__main__':
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); a.add_argument('cmd', choices=['shoot', 'pano', 'top', 'depth']); a.add_argument('proj'); a.add_argument('out'); a.add_argument('--w', type=int, default=0); a.add_argument('--h', type=int, default=0); a.add_argument('--spp', type=int, default=12); a.add_argument('--frames', default=''); a.add_argument('--blur', type=float, default=0.); a.add_argument('--holes', action='store_true'); a.add_argument('--route', default=''); a.add_argument('--at', default=''); a = a.parse_args()
    a.proj = os.path.abspath(a.proj); a.out = os.path.abspath(a.out); os.makedirs(a.out, exist_ok=True); rt = a.route or f'{a.proj}/work/route.json'
    if a.cmd == 'shoot': shoot(a.proj, a.out, rt, a.w or 1080, a.spp, a.frames, a.blur, a.holes, a.h)
    elif a.cmd == 'pano': pano(a.proj, a.out, a.w or 4096, max(a.spp, 16), [x for x in a.at.split(',') if x], a.holes)
    elif a.cmd == 'top': top(a.proj, a.out, a.w or 2000, max(a.spp, 24))
    else:
        w = a.w or 540; h = a.h or w*16//9//2*2; bare(a.proj); c, cam = setup(w, h, 1); R = json.load(open(rt))['R']; L = frames(a.frames, len(R))
        for i in L: pose(cam, R[i]); far(c, a.out, w, h, f'{a.out}/{i:05d}.npy')
        print('远近', len(L), '格', flush=True)
