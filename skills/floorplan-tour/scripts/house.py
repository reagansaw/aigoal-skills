"""house.py：unit.json（户型图量出来的座标）→ Blender 里的整间屋。
  python house.py look 项目 [站位..]    每个站位一张小的整圈图 look/站.jpg，加一张俯视图 look/top.jpg，看墙、门、家私对不对
  python house.py base 项目 [站位..]    每个站位一张整圈 3D 底图 base/站.jpg，拿去给 AI 变成真照片
座标规矩：unit.json 全部用户型图的像素（x 向右、y 向下）；程序里用米（x 向右、y＝图纸上方、z 向上）。
朝向（heading）：0＝图纸上方，90＝右边，180＝下方，270＝左边。"""
import bpy, sys, os, json, math, time, random
import numpy as np
from mathutils import Matrix, Vector
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kit
from kit import M, G, ITEMS, CEIL, lin, mat, obj, link, materials
pi = math.pi
DOOR_H = 2.15

def load(proj): return json.load(open(os.path.join(proj, 'unit.json'), encoding='utf-8'))
def area(p): return abs(sum(a[0]*b[1]-b[0]*a[1] for a, b in zip(p, p[1:]+p[:1])))/2
def scale(u):
    """一个像素是几米。最准：图上有标尺寸就写 "ruler":{"a":[x,y],"b":[x,y],"m":3.6}；没有就用总面积（sqft）推。"""
    if u.get('ruler'): r = u['ruler']; return r['m']/math.dist(r['a'], r['b'])
    return math.sqrt(u['sqft']*.092903/area(u['outline']))
def origin(u): xs, ys = zip(*u['outline']); return (min(xs)+max(xs))/2, (min(ys)+max(ys))/2
def to_m(u):
    """像素 → 米"""
    s = scale(u); cx, cy = origin(u); return lambda p: ((p[0]-cx)*s, -(p[1]-cy)*s)

def loop(p):
    """一圈的角，逆时针。四个角没照顺序写（会变成蝴蝶结）就绕着中心排好"""
    p = [tuple(map(float, q)) for q in p]; ar = lambda p: sum(a[0]*b[1]-b[0]*a[1] for a, b in zip(p, p[1:]+p[:1]))/2
    if len(p) == 4: c = np.mean(p, 0); r = sorted(p, key=lambda q: math.atan2(q[1]-c[1], q[0]-c[0])); p = r if ar(r) > abs(ar(p))*1.02 else p
    return p if ar(p) > 0 else p[::-1]
def grow(p, d):
    """每条边往外推 d 米"""
    p = [np.array(q) for q in loop(p)]; out = []
    for i, b in enumerate(p): u, v = b-p[i-1], p[(i+1) % len(p)]-b; u, v = u/max(np.linalg.norm(u), 1e-9), v/max(np.linalg.norm(v), 1e-9); out.append(tuple(b+np.array([u[1]+v[1], -u[0]-v[0]])*d/max(1+u@v, .3)))
    return out
def wide(g):
    """门洞四个角 → 沿着门宽的那条边（长的那条）。先写墙厚还是先写门宽都可以"""
    a, b = np.array(g[3], float)-np.array(g[0], float), np.array(g[1], float)-np.array(g[0], float); return a if np.linalg.norm(a) >= np.linalg.norm(b) else b

class House:
    def __init__(s, u): s.u = u; s.S = scale(u); s.P = to_m(u); s.n = 0
    # ---- 墙、地、门、窗 ----
    def prism(s, pts, z0, z1, m, tag, cap=None):
        q = [s.P(p) for p in pts]; a = sum(q[i][0]*q[(i+1) % len(q)][1]-q[(i+1) % len(q)][0]*q[i][1] for i in range(len(q)))
        if a < 0: q = q[::-1]
        n = len(q); o = obj(tag, [(x, y, z0) for x, y in q]+[(x, y, z1) for x, y in q], [tuple(range(n))[::-1], tuple(range(n, 2*n))]+[(i, (i+1) % n, (i+1) % n+n, i+n) for i in range(n)], m, tag=tag)
        if cap: o.data.materials.append(M[cap]); o.data.polygons[1].material_index = 1
        return o
    def slab(s, polys, z0, z1, m, cap, gaps=(), zg=0):
        """几块平面合成一整块再拉高。转角、相接的地方没有缝，也没有两片叠在一起（叠着会黑一条，AI 就照着画一条黑缝）。gaps＝门洞，zg 米以上才是墙"""
        from mathutils.geometry import delaunay_2d_cdt
        V, F = [], []
        for p in [*polys, *gaps]: p = loop(p); F.append(list(range(len(V), len(V)+len(p)))); V += [Vector(q) for q in p]
        v, _, f, _, _, own = delaunay_2d_cdt(V, [], F, 0, 1e-4); n = len(v); cr = lambda t: (v[t[1]]-v[t[0]]).cross(v[t[2]]-v[t[0]]); f = [tuple(t) if cr(t) > 0 else tuple(t)[::-1] for t in f]; A = [t for t, o in zip(f, own) if len(o)]; W = [t for t, o in zip(f, own) if any(i < len(polys) for i in o)]
        def rim(T): e = {(a, b) for t in T for a, b in zip(t, t[1:]+t[:1])}; return [(a, b) for a, b in e if (b, a) not in e]
        up = lambda T, k: [(a+k*n, b+k*n, b+(k+1)*n, a+(k+1)*n) for a, b in rim(T)]; Z = [z0, zg, z1] if len(gaps) else [z0, z1]; q = up(W, 0)
        if len(gaps): w = set(W); q += up(A, 1)+[tuple(i+n for i in t[::-1]) for t in A if t not in w]
        c = [tuple(i+n*(len(Z)-1) for i in t) for t in A]; o = obj('wall', [(p[0], p[1], z) for z in Z for p in v], q+c, m, tag='wall'); o.data.materials.append(M[cap])
        for i in range(len(q), len(q)+len(c)): o.data.polygons[i].material_index = 1
        return o
    def tiles(s, a, b):
        """贴墙砖，有门、有窗的地方自动让开"""
        A, B = np.array(s.P(a)), np.array(s.P(b)); L = np.linalg.norm(B-A); u = (B-A)/L; nr = np.array([-u[1], u[0]]); H = [(w['a'], w['b'], w.get('sill', 0), w.get('top', 2.6)) for w in s.u['windows']]; cut = []
        for d in s.u['doors']: c, al = np.mean(d['gap'], 0), wide(d['gap']); H.append((c-al/2, c+al/2, 0, DOOR_H))
        for p, q, z0, z1 in H:
            e = [np.array(s.P(x))-A for x in (p, q)]; t = sorted(float(x@u) for x in e)
            if max(abs(x@nr) for x in e) < .3 and min(L, t[1])-max(0, t[0]) > .02: cut.append((max(0., t[0]), min(L, t[1]), z0, z1))
        x = sorted({0., float(L), *[c[0] for c in cut], *[c[1] for c in cut]})
        for l, r in zip(x, x[1:]):
            z = 0.
            for c in sorted([c for c in cut if c[0] < (l+r)/2 < c[1]], key=lambda c: c[2])+[(0, 0, CEIL, CEIL)]:
                if c[2]-z > .005 and r-l > .005: g = G('wall'); g.box(r-l, .014, c[2]-z, 'bathwall', 0, 0, z)['tag'] = 'wall'; s.place(g, *(A+u*(l+r)/2), math.atan2(u[1], u[0]))
                z = max(z, c[3])
    def bar(s, a, b, th, z0, z1, m, tag, off=0):
        """两点之间一条，厚 th 米"""
        (ax, ay), (bx, by) = s.P(a), s.P(b); L = math.hypot(bx-ax, by-ay); g = G(tag); o = g.box(L, th, z1-z0, m, 0, off, z0); o['tag'] = tag; s.place(g, (ax+bx)/2, (ay+by)/2, math.atan2(by-ay, bx-ax)); return o
    def place(s, g, x, y, rot=0, z=0):
        g.place(x, y, rot, z); s.n += 1
        for o in g.o: o['grp'] = s.n      # 同一件家私的零件记同一个号
        return g
    def shell(s):
        u = s.u; s.prism(u['outline'], -.12, 0, 'floor', 'floor'); s.prism(u['outline'], CEIL, CEIL+.1, 'ceiling', 'ceil')
        W = [[s.P(p) for p in w] for w in u['walls']]; gaps = [loop([s.P(p) for p in d['gap']]) for d in u['doors']]
        for g in gaps:      # 门洞跟墙差一两个像素会露出一条缝 → 两头各垫一小块，藏在墙里面
            g = np.array(g); al = wide(g); L = np.linalg.norm(al); al = al/L; c = g.mean(0); nr = np.array([-al[1], al[0]]); h = np.abs((g-c)@nr).mean()-.005
            for q in (-1, 1): e = c+al*q*L/2; W.append([tuple(e-al*q*.01-nr*h), tuple(e-al*q*.01+nr*h), tuple(e+al*q*.03+nr*h), tuple(e+al*q*.03-nr*h)])
        s.slab(W, 0, CEIL, 'wall', 'cut', gaps, DOOR_H); s.slab([grow(w, .012) for w in W], 0, .09, 'white', 'white')      # 墙；踢脚线
        for w in u.get('wet', []): s.prism(w['poly'], .0, .006, 'bathfloor', 'floor')
        for a, b in u.get('wet_walls', []): s.tiles(a, b)
        for d in u['doors']: s.door(d)
        for w in u['windows']: s.window(w)
        for L in u.get('louvres', []):      # 冷气机台的百叶
            s.bar(L['a'], L['b'], .03, 0, .06, 'black', 'wall'); s.bar(L['a'], L['b'], .1, 2.6, CEIL, 'wall', 'wall')
            for k in range(24): s.bar(L['a'], L['b'], .05, .1+k*.105, .13+k*.105, 'dgrey', 'wall')
        for a in u.get('ledge_doors', []):  # 通到冷气机台的小白门，一直关着
            s.bar(a['a'], a['b'], .05, 0, 2.3, 'white', 'wall'); s.bar(a['a'], a['b'], .08, 2.3, CEIL, 'wall', 'wall')
            m = np.array(a['b'], float)*.88+np.array(a['a'], float)*.12; s.bar(m-[0, 8], m+[0, 8], .09, 1.0, 1.03, 'black', 'wall')['hint'] = True      # 只是告诉 AI 这里有把手；合成的时候用照片里的
    def door(s, d):
        """gap＝门洞四个角（长的那边就是门宽）；hinge＝铰链；tip＝门打开后门板的另一头；main＝大门（关着）"""
        g = d['gap']; c = np.mean(g, axis=0); al = wide(g)
        L = np.linalg.norm(al)*s.S; t = math.atan2(-al[1], al[0]); nrm = np.array([-al[1], al[0]])/np.linalg.norm(al); th = max(abs(np.dot(np.array(p)-c, nrm)) for p in g)*2*s.S+.03
        f = G('frame')
        for q in (-1, 1): f.box(.045, th, DOOR_H, 'frame', q*(L/2-.0225), 0, 0, .004)
        f.box(L, th, .045, 'frame', 0, 0, DOOR_H-.045, .004)
        for o in f.o: o['tag'] = 'wall'
        s.place(f, *s.P(c), t); hx, tp = np.array(s.P(d['hinge'])), np.array(s.P(d['tip'])); v = tp-hx; v /= np.linalg.norm(v); W = L-.1; g2 = G('leaf'); g2.box(W, .042, DOOR_H-.06, 'door', W/2, 0, .008, .002)
        for q in (-1, 1): g2.box(.13, .018, .018, 'black', W-.11, q*.05, 1.0, .004); g2.box(.02, .05, .02, 'black', W-.055, q*.03, 1.0); [g2.box(.05, .008, .05, 'black', W-.055, q*.025, z, .003) for z in (.985, .885)]
        for o in g2.o: o['tag'] = 'leafmain' if d.get('main') else 'leaf'
        ang = math.atan2(v[1], v[0])
        if d.get('main') or d.get('closed'): m = np.array(s.P(c))-hx; ang = round(math.atan2(m[1], m[0])/(pi/2))*(pi/2)
        s.place(g2, hx[0], hx[1], ang)
    def window(s, w):
        sill, top, n = w.get('sill', 0), w.get('top', 2.6), w.get('panes', 2); a, b = np.array(w['a'], float), np.array(w['b'], float)
        if sill > .02: s.bar(a, b, .15, 0, sill, 'wall', 'wall')
        s.bar(a, b, .15, top, CEIL, 'wall', 'wall'); s.bar(a, b, .07, sill, sill+.05, 'black', 'wall'); s.bar(a, b, .07, top-.05, top, 'black', 'wall'); o = s.bar(a, b, .008, sill, top, 'winglass', 'glass'); o['view'] = w.get('view', 'card')
        for i in range(n+1): p = a+(b-a)*i/n; e = (b-a)/np.linalg.norm(b-a)*.025/s.S; s.bar(p-e, p+e, .07, sill, top, 'black', 'wall')
        if sill < .1: s.bar(a, b, .05, 1.05, 1.09, 'black', 'wall')
    # ---- 家私 ----
    def tag(s, g, tag):
        for o in g.o: o['tag'] = 'light' if o.type == 'LIGHT' else tag
        return g
    def sill(s, r, back):
        """厨柜后面那道墙有窗的话，挡板最高只能到窗台"""
        k = 0 if back in 'NS' else 1; e = {'N': min(r[1], r[3]), 'S': max(r[1], r[3]), 'W': min(r[0], r[2]), 'E': max(r[0], r[2])}[back]; lo, hi = sorted((r[k], r[k+2])); h = .6
        for w in s.u['windows']:
            a, b = w['a'], w['b']
            if abs((a[1-k]+b[1-k])/2-e)*s.S < .5 and min(max(a[k], b[k]), hi)-max(min(a[k], b[k]), lo) > 0: h = min(h, w.get('sill', 0)-.9)
        return max(0, h)
    def furnish(s):
        BACK = {'N': 0, 'W': pi/2, 'S': pi, 'E': -pi/2}; AL = s.u.get('align', 'back')
        for i, o in enumerate(s.u.get('furniture', [])):
            if o.get('item') not in ITEMS: sys.exit(f"unit.json 第 {i+1} 件家私「{o.get('item')}」没有这一种。可以用：{'、'.join(ITEMS)}")
            how, fn = ITEMS[o['item']]; turn = math.radians(o.get('turn', 0))
            try:
                if how == 'rect':
                    r = o['rect']; w, h = abs(r[2]-r[0])*s.S, abs(r[3]-r[1])*s.S; back = o.get('back', 'N'); w, d = (w, h) if back in 'NS' else (h, w)
                    if o['item'] == 'counter' and 'splash' not in o: o = {**o, 'splash': s.sill(r, back)}
                    g = fn(w, d, o); dy = 0
                    if o.get('align', AL) == 'back' and o['item'] not in ('rug', 'dining', 'coffee'):      # 背面贴到长方形的背边
                        bpy.context.view_layer.update(); ym = max((q.matrix_world@Vector(v)).y for q in g.o if q.type == 'MESH' for v in q.bound_box); dy = min(max(d/2-ym, 0), .6)
                    x, y = s.P(((r[0]+r[2])/2, (r[1]+r[3])/2)); a = BACK[back]+turn; s.place(g, x-math.sin(a)*dy, y+math.cos(a)*dy, a, o.get('z', 0))
                elif how == 'wall':
                    (ax, ay), (bx, by), (ix, iy) = s.P(o['wall'][0]), s.P(o['wall'][1]), s.P(o['room']); L = math.hypot(bx-ax, by-ay); t = math.atan2(by-ay, bx-ax); nx, ny = -math.sin(t), math.cos(t)
                    if (ix-ax)*nx+(iy-ay)*ny > 0: t += pi        # 背面（+Y）背着房间
                    g = fn(L, 0, o); s.place(g, (ax+bx)/2, (ay+by)/2, t, o.get('z', 0))
                else: g = fn(0, 0, o); s.place(g, *s.P(o['at']), BACK[o.get('back', 'N')]+turn, o.get('z', 0))
            except KeyError as e: sys.exit(f"unit.json 第 {i+1} 件家私「{o['item']}」少写了 {e}（这一种要用 {how} 摆）")
            s.tag(g, 'furn')
            for q in g.o: q['item'] = o['item']
    def lights(s):
        for L in s.u.get('downlights', []):
            for p in L['at']:
                X, Y = s.P(p); g = G('dl'); o = g.cyl(.036, .004, 'ledwhite', X, Y, CEIL-.009); o['tag'] = 'ceil'; o = g.lathe([(.037, 0), (.052, .0), (.052, .006), (.037, .006)], 'white', X, Y, CEIL-.0065); o['tag'] = 'ceil'
                l = bpy.data.lights.new('dl', 'SPOT'); l.energy = L.get('power', 13)*2.2; l.color = lin('#fff1df')[:3]; l.spot_size = 1.9; l.spot_blend = .8; l.shadow_soft_size = .05; q = link(bpy.data.objects.new('dl', l), 'light'); q.location = (X, Y, CEIL-.03); q.visible_glossy = False
        for L in s.u.get('slots', []):      # 天花上的冷气口（ac）、黑色轨道灯（led）
            X, Y = s.P(L['at']); g = G('slot'); n = L.get('length', 1.1); ac = L.get('kind', 'ac') == 'ac'
            if ac: g.many([(n, .02, .006, 0, k*.032, 0) for k in (-1, 0, 1)], 'black')
            else: g.box(n, .035, .02, 'black', 0, 0, 0); g.box(n-.02, .022, .004, 'ledwhite', 0, 0, -.003)
            for o in g.o: o['tag'] = 'ceil'
            s.place(g, X, Y, math.radians(L.get('turn', 0)), CEIL-(.007 if ac else .02))
    def advice(s):
        """自动挑毛病：门被挡住、窗边有缝、窗被家私挡住、站位太挤。挑不到的还是要自己看图"""
        sc = bpy.context.scene; bpy.context.view_layer.update(); dg = bpy.context.evaluated_depsgraph_get(); u = s.u; out = []; sp = spots(u); ZH = {'wall': '墙', 'leaf': '门板', 'leafmain': '大门', 'furn': '家私'}
        near = lambda p: min(sp, key=lambda a: math.dist(sp[a][:2], p)) if sp else ''; O = [np.array(q) for q in loop([s.P(p) for p in u['outline']])]
        def inside(p, L): return sum((a[1] > p[1]) != (b[1] > p[1]) and p[0] < (b[0]-a[0])*(p[1]-a[1])/(b[1]-a[1])+a[0] for a, b in zip(L, L[1:]+L[:1])) % 2 == 1
        def gap(p, L): return 0 if inside(p, L) else min(np.linalg.norm(p-a-(b-a)*np.clip((p-a)@(b-a)/max((b-a)@(b-a), 1e-9), 0, 1)) for a, b in zip(L, L[1:]+L[:1]))
        def hit(x, y, z, v, far, skip=()):
            o, v, d = Vector((x, y, z)), Vector((v[0], v[1], 0)).normalized(), 0
            for _ in range(12):
                ok, q, _, _, b, _ = sc.ray_cast(dg, o, v, distance=max(far-d, .001))
                if not ok or d > far: break
                d += (q-o).length+.003; o = q+v*.003; t = b.get('item') or b.get('tag') or b.name
                if t not in skip and not b.get('hint'): return ZH.get(t, t), d
            return None, far
        most = lambda L: max(set(L), key=L.count)
        for i, d in enumerate(u['doors']):
            g = np.array([s.P(p) for p in d['gap']]); c = g.mean(0); al = wide(g); L = np.linalg.norm(al); al = al/L; nr = np.array([-al[1], al[0]]); who = f'第 {i+1} 扇门（{near(c)} 旁边）'
            if L < .6 or L > 1.6: out.append(f'{who}宽 {L:.2f} 米，正常 .75–1.0：gap 的四个角再看一次')
            if d.get('main') or d.get('closed'): continue
            for q in (-1, 1):
                R = [hit(*(c+al*k*L), z, nr*q, .7) for k in (-.25, 0, .25) for z in (.3, 1., 1.7)]; R = [r for r in R if r[0]]
                if len(R) >= 3: t = most([r[0] for r in R]); r = min(r[1] for r in R); out.append(f'{who}被「{t}」封住了' if r < .12 else f'{who}一出门 {r:.1f} 米就碰到「{t}」，人走不过去'); break
            h, tp = np.array(s.P(d['hinge'])), np.array(s.P(d['tip'])); e = al*np.sign((c-h)@al); a0 = math.atan2(e[1], e[0]); df = (math.atan2(*(tp-h)[::-1])-a0+pi) % (2*pi)-pi; R = []
            for k in np.linspace(.1, 1, 9): v = np.array([math.cos(a0+df*k), math.sin(a0+df*k)]); R += [hit(*(h+v*.05), z, v, L*.88, ('wall', 'leaf', 'leafmain', 'ceil', 'floor', 'glass'))[0] for z in (.25, .6, 1.2)]
            R = [r for r in R if r]
            if R: out.append(f'{who}打开的时候会撞到「{most(R)}」')
        W = [[np.array(q) for q in loop([s.P(p) for p in w])] for w in u['walls']]
        B = [[np.array(s.P(w['a'])), np.array(s.P(w['b']))] for w in [*u['windows'], *u.get('louvres', []), *u.get('ledge_doors', [])]]
        for i, w in enumerate(u['windows']):
            a, b = B[i]; c = (a+b)/2; v = (b-a)/np.linalg.norm(b-a); nr = np.array([-v[1], v[0]]); nr = nr if inside(c+nr*.6, O) else -nr; z = (w.get('sill', 0)+w.get('top', 2.6))/2; who = f'第 {i+1} 扇窗（{near(c)} 旁边）'
            for k, p in (('a', a), ('b', b)):
                r = min([gap(p, x) for x in W]+[gap(p, x) for j, x in enumerate(B) if j != i])      # 顶到墙，或接着另一扇窗、百叶
                if r > (.03 if min(gap(p, x) for x in W) < .3 else .12): out.append(f'{who}的 {k} 那一头离墙 {r*100:.0f} 厘米，会露一条缝：把 {k} 拉到墙边')
            R = [hit(*(c+(b-a)*k+nr*.12), z, nr, .6, ('drapes', 'glass', 'plant', 'shower', 'screen', 'wc', 'vanity'))[0] for k in (-.35, -.2, 0, .2, .35)]; R = [r for r in R if r]
            if len(R) >= 3: out.append(f'{who}被「{most(R)}」挡住了')
        for a, p in sp.items():
            if not inside(np.array(p[:2]), O): out.append(f'站位 {a} 在屋子外面'); continue
            t, r = min((hit(p[0], p[1], z, (math.cos(k*pi/12), math.sin(k*pi/12)), .3) for k in range(24) for z in (.6, 1.1, 1.5)), key=lambda x: x[1])
            if t: out.append(f'站位 {a} 离「{t}」只有 {r*100:.0f} 厘米，移到半米以外')
            q = sorted(math.dist(p, x) for b, x in sp.items() if b != a)
            if q and q[0] > 4: out.append(f'站位 {a} 离最近的一站 {q[0]:.1f} 米，中间多放一站')
        print('自动检查，要改的：\n'+'\n'.join('  ⚠ '+x for x in out) if out else '自动检查：门、窗、站位没有挑到毛病（图还是要自己看一遍）', flush=True)
# ---- 窗外：只是给 AI 看「这里有天空和楼」的示意 ----
def outside(u):
    mat('cityground', '#2a2f3a', .9); w = bpy.data.worlds.new('w'); bpy.context.scene.world = w; w.use_nodes = True; b = w.node_tree.nodes['Background']; b.inputs[0].default_value = lin('#8fa3cc'); b.inputs[1].default_value = .35
    m = bpy.data.materials.new('sky'); m.use_nodes = True; n = m.node_tree.nodes; l = m.node_tree.links; n.clear(); g = n.new('ShaderNodeNewGeometry'); x = n.new('ShaderNodeSeparateXYZ'); l.new(g.outputs['Position'], x.inputs[0]); mr = n.new('ShaderNodeMapRange'); mr.inputs[1].default_value = -90; mr.inputs[2].default_value = 420; l.new(x.outputs[2], mr.inputs[0])
    r = n.new('ShaderNodeValToRGB'); e = r.color_ramp.elements; e[0].position = 0; e[0].color = lin('#d98f6a'); e[1].position = 1; e[1].color = lin('#1f3a74'); q = e.new(.22); q.color = lin('#c79a92'); q = e.new(.45); q.color = lin('#6f86b5'); l.new(mr.outputs[0], r.inputs[0])
    em = n.new('ShaderNodeEmission'); em.inputs[1].default_value = 1.1; l.new(r.outputs[0], em.inputs[0]); ot = n.new('ShaderNodeOutputMaterial'); l.new(em.outputs[0], ot.inputs[0]); M['sky'] = m
    N = 64; R = 1500; obj('sky', [(R*math.cos(2*pi*i/N), R*math.sin(2*pi*i/N), z) for z in (-300, 900) for i in range(N)], [(i, i+N, (i+1) % N+N, (i+1) % N) for i in range(N)], 'sky', tag='city')
    m = bpy.data.materials.new('tower'); m.use_nodes = True; n = m.node_tree.nodes; l = m.node_tree.links; b = n['Principled BSDF']; b.inputs['Base Color'].default_value = lin('#4a5470'); b.inputs['Roughness'].default_value = .5
    g = n.new('ShaderNodeNewGeometry'); mp = n.new('ShaderNodeVectorMath'); mp.operation = 'SCALE'; mp.inputs[3].default_value = .8; l.new(g.outputs['Position'], mp.inputs[0]); fl = n.new('ShaderNodeVectorMath'); fl.operation = 'FLOOR'; l.new(mp.outputs[0], fl.inputs[0]); wn = n.new('ShaderNodeTexWhiteNoise'); l.new(fl.outputs[0], wn.inputs[0]); gt = n.new('ShaderNodeMath'); gt.operation = 'GREATER_THAN'; gt.inputs[1].default_value = .88; l.new(wn.outputs[0], gt.inputs[0]); mu = n.new('ShaderNodeMath'); mu.operation = 'MULTIPLY'; mu.inputs[1].default_value = .38; l.new(gt.outputs[0], mu.inputs[0]); l.new(mu.outputs[0], b.inputs['Emission Strength']); b.inputs['Emission Color'].default_value = lin('#ffd9a0'); M['tower'] = m
    rnd = random.Random(5); g = G('city'); it = []; g.box(3200, 3200, 1, 'cityground', 0, 0, -111)
    for i in range(420): a = rnd.random()*2*pi; r = 420+900*rnd.random()**.7; h = 45+105*rnd.random()**2.6; it.append((18+26*rnd.random(), 18+26*rnd.random(), h, r*math.cos(a), r*math.sin(a), -110))
    g.many(it, 'tower')
    if u.get('twin_towers') is not None:      # 看得到双峰塔的楼：写朝向（度）
        a = pi/2-math.radians(u['twin_towers'])
        for k in (-1, 1): g.lathe([(23, 0), (23, 190), (21, 190), (21, 225), (18, 225), (18, 250), (14, 250), (14, 270), (9, 270), (9, 285), (3, 300), (1.2, 302), (.6, 345)], 'tower', 620*math.cos(a)-k*29*math.sin(a), 620*math.sin(a)+k*29*math.cos(a), -110, 24)
        o = g.box(8, 40, 8, 'tower', 0, 0, 0); o.matrix_world = Matrix.Translation((620*math.cos(a), 620*math.sin(a), 45))@Matrix.Rotation(a, 4, 'Z')
    for o in g.o: o['tag'] = 'city'

def build(u):
    bpy.ops.wm.read_factory_settings(use_empty=True); materials()
    for n, c in u.get('colors', {}).items():      # 换颜色："colors":{"sage":"#7d8a78"}
        if n in M: mat(n, c, **{k: v for k, v in dict(rough=M[n].node_tree.nodes['Principled BSDF'].inputs['Roughness'].default_value).items()})
    s = House(u); s.shell(); s.furnish(); s.lights(); outside(u); return s

# ---- 渲染 ----
class quiet:
    """Blender 每格会吐一大堆讯息，收起来"""
    def __enter__(s): sys.stdout.flush(); s.o = os.dup(1); s.n = os.open(os.devnull, os.O_WRONLY); os.dup2(s.n, 1)
    def __exit__(s, *a): sys.stdout.flush(); os.dup2(s.o, 1); os.close(s.n); os.close(s.o)
def render(**k):
    with quiet(): bpy.ops.render.render(**k)
LEAN = []
def lean():
    """内存小的 Mac：Blender 只在第一次渲染时决定要开多大的工作区。先占一个空位、渲染一张极小的空图，它就会开小的那种：省约 1.3GB，画面和速度一样"""
    if LEAN or sys.platform != 'darwin': return
    LEAN.append(1)
    try:
        import ctypes as C; o = C.cdll.LoadLibrary('/usr/lib/libobjc.A.dylib'); m = C.cdll.LoadLibrary('/System/Library/Frameworks/Metal.framework/Metal'); m.MTLCreateSystemDefaultDevice.restype = C.c_void_p; o.sel_registerName.restype = C.c_void_p; o.sel_registerName.argtypes = [C.c_char_p]; d = m.MTLCreateSystemDefaultDevice()
        send = lambda x, n, *a, at=(), rt=C.c_void_p: C.cast(o.objc_msgSend, C.CFUNCTYPE(rt, C.c_void_p, C.c_void_p, *at))(x, o.sel_registerName(n), *a); top = send(d, b'recommendedMaxWorkingSetSize', rt=C.c_uint64)
        if top > 11e9: return
        b = send(d, b'newBufferWithLength:options:', int(top-3.63e9), 32, at=(C.c_ulong, C.c_ulong)); s = bpy.data.scenes.new('tiny'); s.render.engine = 'CYCLES'; s.cycles.device = 'GPU'; s.cycles.samples = 1; s.cycles.use_denoising = False; s.render.resolution_x = s.render.resolution_y = 32; k = bpy.data.cameras.new('tiny'); e = bpy.data.objects.new('tiny', k); s.collection.objects.link(e); s.camera = e; s.world = bpy.data.worlds.new('tiny')
        render(scene='tiny')
        bpy.data.scenes.remove(s); bpy.data.objects.remove(e); bpy.data.cameras.remove(k)
        if b: send(b, b'release')
    except Exception as e: print('（省内存那步没成功，不影响画面）', e)
def gpu(c):
    """有显卡就用显卡：Mac＝METAL，NVIDIA＝OPTIX/CUDA，AMD＝HIP，Intel＝ONEAPI；都没有就用 CPU（慢很多）"""
    p = bpy.context.preferences.addons['cycles'].preferences
    for kd in ('METAL', 'OPTIX', 'CUDA', 'HIP', 'ONEAPI'):
        try: p.compute_device_type = kd; p.get_devices()
        except Exception: continue
        g = [d for d in p.devices if d.type == kd]
        if g:
            for d in p.devices: d.use = d.type == kd
            c.cycles.device = 'GPU'
            if kd == 'METAL': lean()
            return kd
    c.cycles.device = 'CPU'; return 'CPU'
def setup(w, h, spp):
    c = bpy.context.scene; c.render.engine = 'CYCLES'; kd = gpu(c); y = c.cycles; y.samples = spp; y.use_adaptive_sampling = True; y.adaptive_threshold = .05; y.use_denoising = True; y.denoiser = 'OPENIMAGEDENOISE'; y.denoising_use_gpu = kd != 'CPU'; y.denoising_input_passes = 'RGB_ALBEDO_NORMAL'
    y.max_bounces = 7; y.diffuse_bounces = 4; y.glossy_bounces = 4; y.transmission_bounces = 4; y.transparent_max_bounces = 12; y.caustics_reflective = False; y.caustics_refractive = False; y.sample_clamp_indirect = 3; y.use_light_tree = True
    r = c.render; r.resolution_x = w; r.resolution_y = h; r.resolution_percentage = 100; r.use_persistent_data = True; r.image_settings.file_format = 'JPEG'; r.image_settings.quality = 95; v = c.view_settings; v.view_transform = 'AgX'; v.look = 'AgX - Medium High Contrast'; v.exposure = .95; v.use_white_balance = True; v.white_balance_temperature = 4700; v.white_balance_tint = 6; return c
def camera(vfov=88):
    d = bpy.data.cameras.new('cam'); d.sensor_fit = 'VERTICAL'; d.angle = math.radians(vfov); d.clip_start = .03; d.clip_end = 4000; o = link(bpy.data.objects.new('cam', d)); o.rotation_mode = 'XYZ'; bpy.context.scene.camera = o; return o
def pano(cam): cam.data.type = 'PANO'; cam.data.panorama_type = 'EQUIRECTANGULAR'; cam.data.clip_start = .02; cam.rotation_euler = (pi/2, 0, 0)      # 整圈图正中间＝图纸上方
def spots(u): return {a: (*to_m(u)(p), u.get('eye', 1.5)) for a, p in u['stations'].items()}

if __name__ == '__main__':
    if len(sys.argv) < 3: sys.exit(__doc__)
    cmd, proj, names = sys.argv[1], sys.argv[2], sys.argv[3:]; u = load(proj); t0 = time.time(); s = build(u); big = cmd == 'base'; out = os.path.abspath(os.path.join(proj, 'base' if big else 'look')); os.makedirs(out, exist_ok=True)
    c = setup(2048 if big else 1024, 1024 if big else 512, 24 if big else 10); cam = camera(); pano(cam); print('建好', round(time.time()-t0, 1), '秒，1 像素 =', round(s.S*100, 2), '厘米', flush=True)
    if not big: s.advice()
    for a, p in spots(u).items():
        if names and a not in names: continue
        t = time.time(); cam.location = p; c.render.filepath = f'{out}/{a}.jpg'; render(write_still=True); print(a, round(time.time()-t, 1), '秒', flush=True)
    if not big and not names:      # 俯视图：天花拿掉
        for o in bpy.data.objects:
            if o.get('tag') in ('ceil', 'city'): o.hide_render = True
        xs, ys = zip(*[s.P(p) for p in u['outline']]); W, H = max(xs)-min(xs)+.6, max(ys)-min(ys)+.6; cam.data.type = 'ORTHO'; cam.data.sensor_fit = 'HORIZONTAL'; cam.data.ortho_scale = W; cam.location = ((max(xs)+min(xs))/2, (max(ys)+min(ys))/2, 30); cam.rotation_euler = (0, 0, 0); c.render.resolution_x = 1200; c.render.resolution_y = int(1200*H/W); c.cycles.samples = 24
        L = bpy.data.lights.new('sun', 'SUN'); L.energy = 2.2; L.angle = .3; link(bpy.data.objects.new('sun', L)).rotation_euler = (.35, .25, 0); c.render.filepath = f'{out}/top.jpg'; render(write_still=True); print('俯视图', flush=True)
