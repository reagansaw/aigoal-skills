"""bake.py：整间屋每个点固定认一张照片（跟镜头、跟时间无关，所以拍起来不会忽有忽无）→ work/bake.npz、work/floor.png
  python bake.py 项目
规矩：①离得近、看得正的那一站赢；隔着门看过去的压低；同一件家私尽量整件认同一张。unit.json 那件家私写 "photo":"站位"，就整件认那一站的照片
②没有照片看得到的地方：向同一件、同材质最近的地方借颜色 × 3D 算出来的光
③椅子、饭桌脚、门把手、细条、灯：不印照片，用固定颜色 × 3D 的光，从哪边看都一样
④地板：照片只给「很缓慢变化的颜色」，砖缝、反光、影子都是 3D 的"""
import sys, os, json, time
import numpy as np, cv2
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from photos import rim
rd = lambda p: cv2.imdecode(np.fromfile(p, np.uint8), 1); lin = lambda c: (c/255.)**2.2
LUMA = np.float32([.07, .72, .21])      # 程序里颜色是 BGR
# 细条在照片里太细，会沾到后面的颜色 → 直接给颜色（线性 RGB）
RODS = dict(black=(.007, .0067, .0064), blackgloss=(.007, .0067, .0064), dgrey=(.06, .055, .05), gold=(.33, .22, .1), chrome=(.33, .33, .33), steel=(.3, .3, .3), bronze=(.1, .085, .07))
SOFT = ('sage', 'cream', 'linen', 'camel', 'taupe', 'teal', 'headb', 'ceramic', 'white')

def sample(I, V, l, it=cv2.INTER_LINEAR):
    """从整圈图取色：V＝从站位看过去的向量，l＝长度"""
    h, w = I.shape[:2]; x = (np.arctan2(V[..., 0], V[..., 1])/(2*np.pi)+.5)*w-.5; y = (.5-np.arcsin(np.clip(V[..., 2]/l, -1, 1))/np.pi)*h-.5; s = x.shape; n = x.size; c = int(np.ceil(n/16384)); X = np.zeros(c*16384, np.float32); Y = X.copy(); X[:n] = x.ravel()+2; Y[:n] = y.ravel()
    o = cv2.remap(np.concatenate([I[:, -2:], I, I[:, :2]], 1), X.reshape(c, 16384), Y.reshape(c, 16384), it, borderMode=cv2.BORDER_REPLICATE); return o.reshape((c*16384,)+o.shape[2:])[:n].reshape(s+o.shape[2:])
def through(s, p, doors):
    """站位到这点，中间有没有穿过门洞"""
    r = np.zeros(len(p), bool)
    for d in doors:
        L = [np.linalg.norm(d[(i+1) % 4]-d[i]) for i in range(4)]; i = 0 if L[0] > L[1] else 1; a, b = (d[i]+d[(i+3) % 4])/2, (d[(i+1) % 4]+d[(i+2) % 4])/2; x = p[:, :2]-s[:2]; e = b-a; den = x[:, 0]*e[1]-x[:, 1]*e[0]; den = np.where(abs(den) < 1e-9, 1e-9, den); w = a-s[:2]
        t = (w[0]*e[1]-w[1]*e[0])/den; q = (w[0]*x[:, 1]-w[1]*x[:, 0])/den; r |= (t > .02)&(t < .985)&(q > 0)&(q < 1)
    return r
def groups(n, e):
    """用线连在一起的点 → 同一个编号"""
    lb = np.arange(n)
    while len(e):
        q = np.minimum(lb[e[:, 0]], lb[e[:, 1]]); x = lb.copy(); np.minimum.at(x, e[:, 0], q); np.minimum.at(x, e[:, 1], q); x = x[x]
        if (x == lb).all(): break
        lb = x
    return lb
def knn(src, dst, k): return cv2.flann_Index(src.astype(np.float32), dict(algorithm=1, trees=2)).knnSearch(dst.astype(np.float32), min(k, len(src)), params=dict(checks=48))

def deepness(hid, e, P):
    """看不到的每一片，最里面离看得到的地方有多远（米）"""
    nv = len(P); x = e[hid[e[:, 0]] != hid[e[:, 1]]]; eh = e[hid[e].all(1)]; lb = groups(nv, eh); gap = np.full(nv, 9., np.float32); a, b = np.where(hid[x[:, 0]], x[:, 0], x[:, 1]), np.where(hid[x[:, 0]], x[:, 1], x[:, 0]); np.minimum.at(gap, a, np.linalg.norm(P[a]-P[b], axis=1)); le = np.linalg.norm(P[eh[:, 0]]-P[eh[:, 1]], axis=1).astype(np.float32)
    for _ in range(12): np.minimum.at(gap, eh[:, 0], gap[eh[:, 1]]+le); np.minimum.at(gap, eh[:, 1], gap[eh[:, 0]]+le)
    deep = np.zeros(nv, np.float32); np.maximum.at(deep, lb, np.where(hid, gap, 0)); return deep[lb]

def main(proj):
    t0 = time.time(); Z = np.load(f'{proj}/work/shell.npz'); P, T, cl, gr, kd, rod, comp, nn, va = [Z[k] for k in ('P', 'T', 'cl', 'gr', 'kd', 'rod', 'comp', 'nn', 'va')]; cl = cl.astype(int); mats, tags = [str(x) for x in Z['mats']], [str(x) for x in Z['tags']]; doors = Z['doors']; name = dict(str(x).split(':') for x in Z['names']); nv = len(P)
    N = json.load(open(f'{proj}/work/photos.json'))['names']; V = json.load(open(f'{proj}/work/views.json', encoding='utf-8')); S = np.array([V['spots'][a] for a in N], np.float32); D = {a: np.load(f'{proj}/work/view-{a}.npz')['d'].clip(0, 900).astype(np.float32) for a in N}; IMG = {a: cv2.GaussianBlur(cv2.resize(rd(f'{proj}/work/p-{a}.jpg'), (2720, 1360), interpolation=cv2.INTER_AREA), (0, 0), 1) for a in N}
    is_ = lambda *n: np.isin(cl, [mats.index(x) for x in n if x in mats]); two = is_('drape', 'leaf', 'blue', 'mauve', 'taupe', 'linen', 'rug')|(kd == (tags.index('card') if 'card' in tags else -1))      # 两面都看得到的
    # ---- 每站给每个点打分 ----
    Q = np.zeros((nv, len(N)), np.float32); see = np.zeros((nv, len(N)), bool); far = see.copy(); pure = see.copy()      # pure＝旁边没有东西贴着，颜色不会沾到别人
    for i, a in enumerate(N): X = P-S[i]; l = np.linalg.norm(X, axis=1); c = -(nn*X).sum(1)/l; c = np.where(two, np.abs(c), c); Q[:, i] = np.clip(c-.04, 0, None)/l**2; tan = np.sqrt(np.maximum(1-c*c, 0))/np.maximum(np.abs(c), .06); see[:, i] = (l < sample(D[a], X, l)+.007+l*(.003+.0026*tan))&(c > .05); far[:, i] = through(S[i], P, doors); pure[:, i] = sample(rim(D[a], 5).astype(np.uint8), X, l, 0) == 0
    fu = json.load(open(f'{proj}/unit.json', encoding='utf-8')).get('furniture', []); it = {f['item'] for f in fu}; gl = [g for g in sorted(map(int, name)) if 0 < g < 9000 and name[str(g)] in it]; pick = {}      # 用户指定哪件家私认哪张照片
    for i, f in enumerate(fu):
        if not f.get('photo'): continue
        if f['photo'] in N and len(gl) == len(fu) and name[str(gl[i])] == f['item']: pick[gl[i]] = N.index(f['photo'])
        else: print(f"第 {i+1} 件家私「{f['item']}」指定的照片「{f['photo']}」用不到：站位只有 {'、'.join(N)}", flush=True)
    sc = Q**4*np.where(far, 1/300, 1); own = {}; who = np.full(nv, -1); dm = mats.index('door') if 'door' in mats else -1
    for g in np.unique(gr):      # 同一件家私认同一张
        if g == 0: continue
        i = np.flatnonzero(gr == g); L = [i]
        if (cl[i] == dm).any(): w, v = np.linalg.eigh((nn[i]*va[i][:, None]).T@nn[i]); sd = nn[i]@v[:, 2] > 0; L = [i[sd], i[~sd]]      # 门板两面各自认一张
        for j, m in enumerate(L):
            if len(m): b = pick.get(int(g), int((va[m][:, None]*Q[m]*see[m]*np.where(far[m], .1, 1)).sum(0).argmax())); own[f'{name.get(str(g), "?")}{g}'+("'" if j else '')] = N[b]; sc[np.ix_(m, [b])] *= 500; who[m] = b
    # 每张 AI 照片画的同一件家私，细节都有点不同（一张是平木板，另一张是木格栅；书摆的位置也不一样）→ 认定一张之后，被挡住的一小块用它自己旁边的颜色接过去，不拿别张来凑；一大片看不到的才用别张。布的东西不算：布要有质感，颜色又都差不多，用别张比较好
    ow = (who >= 0)&(~is_('sage', 'cream', 'linen', 'camel', 'taupe', 'teal', 'headb', 'blue', 'mauve', 'drape', 'leaf')|np.isin(gr, list(pick))); mine = ow&see[np.arange(nv), who]; hid = ow&~mine; ea = np.vstack([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]]); ea = np.unique(np.sort(ea, 1), axis=0); ea = ea[(gr[ea[:, 0]] == gr[ea[:, 1]])&(cl[ea[:, 0]] == cl[ea[:, 1]])&((nn[ea[:, 0]]*nn[ea[:, 1]]).sum(1) > .8)]
    drop = mine|(hid&((deepness(hid, ea[ow[ea[:, 0]]], P) < .4)|(cl == dm))); z = np.flatnonzero(drop); keep = sc[z, who[z]]; sc[z] = 0; sc[z, who[z]] = keep; print('家私只认一张：%.0f%% 的点；挡住的小块自己补 %.1f%%' % (100*mine.sum()/max(ow.sum(), 1), 100*(drop&hid).sum()/max(ow.sum(), 1)), flush=True)
    # 墙、天花：一小块自己房间的照片都看不到，只有隔着门的远照片看得到 → 颜色对不上，会变一块灰斑；不要用，拿旁边墙的颜色接过去。整面都看不到的才用远的
    wa = np.isin(kd, [tags.index(x) for x in ('wall', 'ceil') if x in tags])&is_('wall', 'bathwall', 'ceiling', 'white'); hw = wa&~(see&~far).any(1); z = hw&(deepness(hw, ea[wa[ea[:, 0]]], P) < .7); print('墙上只有远照片看得到的小块：改用旁边的颜色 %.1f%%' % (100*z.sum()/max(wa.sum(), 1)), flush=True); z = np.flatnonzero(z|(wa&~hw)); sc[z] = np.where(far[z], 0, sc[z]); del ea      # 旁边看得到的也不带远照片，不然交界会一格一格像锯齿
    if 'rug' in mats:      # 地毯：自己那张看不到的一大片要用别张，两张的明暗不同，接口会是一条硬边 → 在看得到的这一边留 30 公分慢慢换过去
        for x in np.unique(gr[ow&(cl == mats.index('rug'))]):
            i = np.flatnonzero(ow&(cl == mats.index('rug'))&(gr == x)); b = who[i[0]]; h = i[(hid&~drop)[i]]; q = i[mine[i]&(nn[i, 2] > .8)]
            if len(h) < 4 or not len(q): continue
            d = np.sqrt(knn(P[h], P[q], 1)[1][:, 0]); o = (see&~far)[q]; o[:, b] = False; j = (Q[q]*o).argmax(1); k = o[np.arange(len(q)), j]&(d < .3); q, j, f = q[k], j[k], d[k]/.3; f = f*f*(3-2*f); y = sc[q, b].copy(); sc[q] = 0; sc[q, b] = y*np.maximum(f, .02); sc[q, j] = y*(1-f)
    mx = np.where(see, sc, 0).max(1); seen = mx > 0; W = np.clip(sc/np.maximum(np.where(seen, mx, sc.max(1)), 1e-30)[:, None], 0, 1e6).astype(np.float32); W[W < 1e-9] = 0; del sc, Q
    # ---- 颜色 ----
    col = np.zeros((nv, 3), np.float32); ws = np.zeros(nv, np.float32)
    for i, a in enumerate(N): m = see[:, i]&pure[:, i]&(W[:, i] > 1e-6); X = P[m]-S[i]; c = lin(sample(IMG[a], X, np.linalg.norm(X, axis=1)).astype(np.float32)); col[m] += c*W[m, i][:, None]; ws[m] += W[m, i]
    col /= np.maximum(ws, 1e-12)[:, None]; good = (ws > 0)&~(is_('leaf')&(col[:, 1]/np.maximum(col[:, 2], col[:, 0]).clip(1e-4) < 1.02)); fill = col.copy(); nm = np.array([name.get(str(x), '') for x in range(gr.max()+1)])[gr] if gr.max() < 20000 else np.full(nv, ''); chair = nm == 'chair'
    f = f'{proj}/work/light.npz'; g = np.ones(nv, np.float32)
    if os.path.exists(f):      # 3D 的光：磨平杂点，压一压对比（跟照片比较接近）
        L = np.load(f)['L']
        if len(L) == nv:
            E = np.vstack([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]]); L = L.astype(np.float64); wall = np.isin(kd, [tags.index(x) for x in ('wall', 'ceil', 'leaf', 'leafmain') if x in tags]); Ew, Ec = E[(chair|wall)[E[:, 0]]], E[chair[E[:, 0]]]
            for it in range(28):
                e = E if it < 6 else Ew if it < 18 else Ec
                if not len(e): break
                w = np.bincount(e[:, 0], minlength=nv)+np.bincount(e[:, 1], minlength=nv); m = w > 0
                for i in range(3): L[m, i] = .35*L[m, i]+.65*((np.bincount(e[:, 0], L[e[:, 1], i], nv)+np.bincount(e[:, 1], L[e[:, 0], i], nv))[m]/w[m])
            if chair.any():      # 弯的椅背在壳里是一小面一小面，光要跨过面的边抹顺，不然颜色一格一格
                i = np.flatnonzero(chair); f3 = np.c_[P[i], nn[i]*.07]; ind, ds = knn(f3, f3, 20); w = 1/(ds.astype(np.float64)+4e-4)
                for _ in range(4): L[i] = (L[i][ind]*w[..., None]).sum(1)/w.sum(1)[:, None]
            g = np.clip(L.astype(np.float32)@LUMA[::-1], .012, 1.5)**.45
        else: print('light.npz 跟现在的形状对不上，先跑 shell.py light')
    src = col/g[:, None]; feat = np.c_[P, nn*.35]; fixc = np.zeros((nv, 3), np.float32); hold = np.zeros(nv, bool)
    # 门框和门板的窄边：照片里只有几个像素宽，一定会沾到旁边的东西（白框沾到黑门、黑门沾到白框）→ 整条用同一个颜色 × 3D 的光
    for n in ('frame', 'door'):
        if n not in mats: continue
        m = cl == mats.index(n); edge = m.copy()
        if n == 'door':      # 门板的两大面还是用照片，除非亮得不像黑门
            for x in np.unique(gr[m]): i = np.flatnonzero(m&(gr == x)); w, v = np.linalg.eigh((nn[i]*va[i][:, None]).T@nn[i]); edge[i] = np.abs(nn[i]@v[:, 2]) < .75
        q = m&good&~(edge if n == 'door' else np.zeros(nv, bool)); q = q if q.sum() > 200 else m&good
        if q.sum() < 50: continue
        y = src[q]@LUMA; k = (y > np.percentile(y, 55))&(y < np.percentile(y, 92)) if n == 'frame' else np.abs(np.log(y/np.median(y))) < .5; base = np.median(src[q][k], 0)
        if n == 'door':      # 一整面有太多地方亮得不像黑门，就整面换掉；不要东一块西一块
            r = src@LUMA/(base@LUMA); odd = good&((r > 2.6)|(r < .25))
            for x in np.unique(gr[m]):
                i = np.flatnonzero(m&(gr == x)&~edge); w, v = np.linalg.eigh((nn[i]*va[i][:, None]).T@nn[i]); sd = nn[i]@v[:, 2] > 0
                for j in (i[sd], i[~sd]):
                    if len(j) and (va[j]*(odd[j]|~good[j])).sum() > .3*va[j].sum(): edge[j] = True
        W[edge] = 0; good &= ~edge; seen &= ~edge; fixc[edge] = base*np.clip(g[edge], np.percentile(g[m], 5), np.percentile(g[m], 82))[:, None]; hold |= edge
    left = ~good
    # 硬的家私有一整面没有照片看得到（桌脚侧面、柜背）→ 用这一件同材质的中间颜色 × 3D 的光。向最近的边借会借到边上的灯光
    e = np.vstack([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]]); lb = groups(nv, e[ow[e[:, 0]]&(gr[e[:, 0]] == gr[e[:, 1]])&(cl[e[:, 0]] == cl[e[:, 1]])&((nn[e[:, 0]]*nn[e[:, 1]]).sum(1) > .8)]); some = np.bincount(lb, good, nv) > 0; alone = np.flatnonzero(ow&left&~some[lb]); ky = gr.astype(np.int64)*1000+cl
    for x in np.unique(ky[alone]):
        q = np.flatnonzero((ky == x)&good); d = alone[ky[alone] == x]
        if len(q) < 12 or va[q].sum() < .01: continue
        fill[d] = np.median(src[q], 0)*np.clip(g[d], np.percentile(g[q], 2)*.55, np.percentile(g[q], 98))[:, None]; left[d] = False
    for lv, ky in (('同件同材质', gr.astype(np.int64)*1000+cl), ('同件', gr.astype(np.int64)), ('同材质', cl.astype(np.int64)), ('全部', np.zeros(nv, np.int64))):
        if not left.any(): break
        od = np.argsort(ky, kind='stable'); b = np.flatnonzero(np.r_[True, np.diff(ky[od]) != 0, True])
        for s, e in zip(b[:-1], b[1:]):
            ii = od[s:e]; d = ii[left[ii]]; q = ii[good[ii]]
            if not len(d) or len(q) < 4 or va[q].sum() < .002 or (lv == '同件' and ky[ii[0]] == 0): continue
            if len(q) > 60000: q = np.random.default_rng(0).choice(q, 60000, False)
            ind, ds = knn(feat[q], feat[d], 24); w = 1/(ds+.003); fill[d] = (src[q][ind]*w[..., None]).sum(1)/w.sum(1)[:, None]*np.clip(g[d], np.percentile(g[q], 2)*.55, np.percentile(g[q], 98))[:, None]; left[d] = False
    fill[hold] = fixc[hold]
    # 平的地方（墙、天花、木板、柜、桌面）补的颜色抹顺：从旁边照片的颜色慢慢接过去，不会一块一块
    flat = np.isin(kd, [tags.index(x) for x in ('wall', 'ceil') if x in tags])|is_('wood', 'woodh', 'oak', 'panel', 'cab', 'cabup', 'stone', 'darkstone', 'white', 'rug', 'door'); un = flat&~good&~hold; e = np.vstack([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]]); e = e[flat[e[:, 0]]&(cl[e[:, 0]] == cl[e[:, 1]])&(gr[e[:, 0]] == gr[e[:, 1]])&((nn[e[:, 0]]*nn[e[:, 1]]).sum(1) > .8)]; e = e[un[e[:, 0]]|un[e[:, 1]]]; x = fill.astype(np.float64)
    if len(e):
        w = np.bincount(e[:, 0], minlength=nv)+np.bincount(e[:, 1], minlength=nv); m = un&(w > 0)
        for it in range(60): y = np.stack([np.bincount(e[:, 0], x[e[:, 1], i], nv)+np.bincount(e[:, 1], x[e[:, 0], i], nv) for i in range(3)], 1); x[m] = .2*x[m]+.8*y[m]/w[m][:, None]
        fill = x.astype(np.float32)
    # ---- 固定颜色的东西 ----
    lamps = np.zeros(nv, bool); lw = is_('ledwhite')      # 天花长灯条的黑框：窄窄一条，照片贴上去边会碎
    if lw.any(): i = np.flatnonzero(is_('black')&np.isin(kd, [tags.index(x) for x in ('ceil',) if x in tags])); lamps[i] = np.isin(comp[i], np.unique(comp[i][knn(P[lw], P[i], 1)[1][:, 0] < .03**2])) if len(i) else False
    want = np.zeros((nv, 3), np.float32); hv = np.zeros(nv, bool); fixed = np.zeros(nv, bool); furn = ~np.isin(kd, [tags.index(x) for x in ('ceil',) if x in tags])
    for n, c in RODS.items():
        if n in mats: m = (cl == mats.index(n))&rod&furn; want[m] = c[::-1]; hv |= m
    bad = hv&(~seen|(col@LUMA > want@LUMA*2.2+.03)|(col@LUMA < want@LUMA*.3)); nc = comp.max()+1; bad = hv&(np.bincount(comp, va*bad, nc) > .08*np.bincount(comp, va*hv, nc))[comp]; hand = np.isin(kd, [tags.index(x) for x in ('leaf', 'leafmain') if x in tags])&is_('black')|is_('gap')|lamps; want[hand] = RODS['black'][::-1]; bad |= hand; gm = np.median(g[hv]) if hv.any() else 1; W[bad] = 0; fixed |= bad; fill[bad] = want[bad]*np.clip(g[bad]/gm, .6, 1.7)[:, None]      # 一条里有一段不对就整条换
    if 'lamp' in mats: m = cl == mats.index('lamp'); W[m] = 0; fill[m] = (.8, .94, 1.)
    for n, sel in (('sage', chair), ('black', chair|(nm == 'dining'))):
        if n not in mats: continue
        m = (cl == mats.index(n))&sel; q = m&seen
        if not m.any(): continue
        b = np.percentile(src[q], 62, axis=0) if n == 'sage' and q.sum() > 50 else np.float32(RODS['black'][::-1])/np.median(g[m]); W[m] = 0; fixed[m] |= n == 'black'; fill[m] = b*np.clip(g[m], np.percentile(g[m], 3), np.percentile(g[m], 99))[:, None]
    if 'flute' in mats:      # 木格栅缝里的底板：一格看得到、一格被木条挡住，照片和补色混着用，深浅会乱跳 → 整片用缝里的深色 × 3D 的光
        fu = is_('flute'); m = is_('dgrey')&np.isin(gr, np.unique(gr[fu])); q = m&good; fq = fu&good
        if m.any() and fq.sum() > 50: w2 = np.median(src[fq], 0); b = np.percentile(src[q], 30, axis=0) if q.sum() > 50 else w2*.4; b = w2*np.clip((b@LUMA)/(w2@LUMA), .2, .55); W[m] = 0; fill[m] = b*np.clip(g[m], np.percentile(g[m], 3), np.percentile(g[m], 90))[:, None]
    # 弯的软的从很斜的角度看到的不算数，慢慢换成补的颜色
    bc = np.where(see, np.clip(-((P[:, None]-S[None])*nn[:, None]).sum(2)/np.linalg.norm(P[:, None]-S[None], axis=2), 0, 1)*(W > 1e-3), 0).max(1); conf = np.where(is_(*SOFT)&(gr > 0), np.clip((bc-.1)/.18, 0, 1), 1).astype(np.float32)
    # 每个小面只带用得到的照片（最多 3 张），拍起来快很多，画面一样
    vb = np.where(see, W, 0); vb = np.where(vb > vb.max(1, keepdims=True)*2e-2, vb/np.maximum(vb.max(1, keepdims=True), 1e-30), 0); ts = vb[T[:, 0]]+vb[T[:, 1]]+vb[T[:, 2]]; rk = np.sort(ts, 1)[:, -min(3, len(N))][:, None]; bits = (((ts > 0)&(ts >= rk))*(1 << np.arange(len(N)))).sum(1).astype(np.int32)
    np.savez(f'{proj}/work/bake.npz', P=P, T=T, W=W, F=np.clip(fill[:, ::-1], 0, 4).astype(np.float32), B=bits, A=conf, fixed=fixed, cl=cl.astype(np.int16), kd=kd, gr=gr, seen=seen, mats=np.array(mats), tags=np.array(tags), st=S, names=np.array(N))
    sh = ~np.isin(kd, [tags.index(x) for x in ('floor',) if x in tags]); print('每件家私认哪张：', '，'.join(f'{a}→{b}' for a, b in own.items() if b), '\n分配好', round(time.time()-t0), '秒', flush=True)
    # ---- 地板：从上往下看的一张干净颜色图 ----
    R = .01; fl = is_('floor')
    if not fl.any(): return
    x0, y0 = P[fl][:, :2].min(0)-.1; x1, y1 = P[fl][:, :2].max(0)+.1; nx, ny = int((x1-x0)/R), int((y1-y0)/R); X_, Y_ = np.meshgrid(x0+(np.arange(nx)+.5)*R, y1-(np.arange(ny)+.5)*R); PP = np.stack([X_, Y_, np.zeros_like(X_)], -1).astype(np.float32); num = np.zeros((ny, nx, 3), np.float32); den = np.zeros((ny, nx), np.float32); B = lambda x, s: cv2.GaussianBlur(x, (0, 0), s); mf = V['materials'].index('floor')+1
    for i, a in enumerate(N):
        X = PP-S[i]; l = np.linalg.norm(X, axis=-1); idm = cv2.erode((np.load(f'{proj}/work/view-{a}.npz')['i'][..., 1] == mf).astype(np.uint8), np.ones((3, 3), np.uint8)); m = (l < sample(D[a], X, l, 0)*1.02+.02)&(sample(idm, X, l, 0) > 0)&(l < 6)
        if m.sum() < 200: continue
        c = lin(sample(IMG[a], X, l).astype(np.float32)); c[~m] = 0; mm = m.astype(np.float32); w = mm.copy()
        for _ in range(3): b = B(c*w[..., None], 22)/np.maximum(B(w, 22), 1e-3)[..., None]; r = c.mean(-1)/np.maximum(b.mean(-1), 1e-3); w = mm*((r < 1.05)|(c[..., 2]/np.maximum(c[..., 0], 1e-3) > 1.12*b[..., 2]/np.maximum(b[..., 0], 1e-3)))      # 灯的倒影不要
        w = cv2.erode(w, np.ones((5, 5)))*mm; q = ((S[i][2]/l)/l**2)**1.5*np.where(through(S[i], PP.reshape(-1, 3), doors).reshape(m.shape), .02, 1); num += c*(w*q)[..., None]; den += w*q
    have = den > 0; c = np.where(have[..., None], num/np.maximum(den, 1e-9)[..., None], 0)
    q = fl&(nn[:, 2] > .9)&(np.abs(P[:, 2]) < .02); ix, iy = ((P[q, 0]-x0)/R).astype(int).clip(0, nx-1), ((y1-P[q, 1])/R).astype(int).clip(0, ny-1); a_, b_ = np.zeros((ny, nx), np.float32), np.zeros((ny, nx), np.float32); np.add.at(a_, (iy, ix), g[q]); np.add.at(b_, (iy, ix), 1.); GL = np.zeros((ny, nx), np.float32); gt = GL.copy()
    for sg in (4, 8, 16, 40, 120): w = B(b_, sg); t = np.clip(w/(.25/sg**2+1e-9)/.02, 0, 1)*(1-gt); GL += B(a_, sg)/np.maximum(w, 1e-9)*t; gt += t
    GL = np.maximum(GL/np.maximum(gt, 1e-3), .05); r = c/GL[..., None]; rl = r.mean(-1); md = np.median(rl[have]) if have.any() else 1; have &= (rl > md*.55)&(rl < md*1.9); w = have.astype(np.float32)*np.clip(den/np.percentile(den[den > 0], 50), .05, 1); out = np.zeros_like(r); got = np.zeros_like(w)      # 照片 ÷ 3D 的光 ＝ 颜色；只留很缓慢的变化
    for s_ in (30, 60, 140): gg = B(w, s_); t = np.clip(gg/.1, 0, 1)*(1-got); out += B(r*w[..., None], s_)/np.maximum(gg, 1e-5)[..., None]*t[..., None]; got += t
    out = out/np.maximum(got, 1e-3)[..., None]*GL[..., None]; o8 = np.clip(np.clip(out, 0, 1)**(1/2.2)*255, 0, 255).astype(np.uint8); o8 = cv2.GaussianBlur(o8, (0, 0), 1.5); cv2.imencode('.png', o8)[1].tofile(f'{proj}/work/floor.png'); json.dump(dict(x0=float(x0), y1=float(y1), R=R, nx=nx, ny=ny), open(f'{proj}/work/floor.json', 'w')); print('地板', nx, ny, '照片看得到 %.0f%%，共' % (have.mean()*100), round(time.time()-t0), '秒', flush=True)
if __name__ == '__main__':
    if len(sys.argv) < 2: sys.exit(__doc__)
    main(sys.argv[1])
