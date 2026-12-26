"""photos.py：AI 变出来的整圈照片 → 能贴回 3D 的干净照片。
  python photos.py 项目 [--force]      （--force＝连对准、颜色、窗外都从头算；平常只改了清理规则不用加）
做四件事：①照 3D 底图对准 ②同一个地方在几张照片里颜色调到一样 ③清理轮廓（前面东西的颜色沾到后面）④窗外的景，窗框挡住的补齐
→ work/p-站.jpg、work/outside.jpg，检查图 work/align.jpg（3D 的边线画在照片上）
会报每张照片跟 3D 对得准不准；「对得上」低过 45% 的，多数是 AI 自己改了布局，要重出那一张。"""
import sys, os, json, glob, time
import numpy as np, cv2
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ease
from heal import heal, lamps, smooth, eaves
rd = lambda p: cv2.imdecode(np.fromfile(p, np.uint8), 1)      # 路径有中文也读得到
def wr(p, im, q=96): cv2.imencode(os.path.splitext(p)[1], im, [1, q])[1].tofile(p)
def photo_file(proj, a):
    f = [p for e in ('png', 'jpg', 'jpeg', 'webp') for p in glob.glob(f'{proj}/photo/{a}.{e}')]; return f[0] if f else None
GREY = lambda i: cv2.GaussianBlur(cv2.cvtColor(i, 6), (0, 0), 2)
def edges(i): g = GREY(i); return cv2.magnitude(cv2.Sobel(g, 5, 1, 0), cv2.Sobel(g, 5, 0, 1)).clip(0, 60)

def flow(proj, a):
    """照片要怎样微微拉一拉，才跟 3D 底图对准"""
    W, H = 4096, 2048; b = cv2.resize(rd(f'{proj}/base/{a}.jpg'), (W, H), interpolation=cv2.INTER_AREA); p = cv2.resize(rd(photo_file(proj, a)), (W, H), interpolation=cv2.INTER_AREA); P, Q = edges(p), edges(b); S = 256; win = cv2.createHanningWindow((S, S), 5); pts, tot = [], 0
    for y in range(256, H-256, S//2):
        for x in range(0, W-S+1, S//2):
            u, v = P[y:y+S, x:x+S], Q[y:y+S, x:x+S]
            if v.mean() < 2.: continue
            tot += 1; (dx, dy), r = cv2.phaseCorrelate(np.float32(v), np.float32(u), win)
            if r > .15 and np.hypot(dx, dy) < 7: pts.append((x+S/2, y+S/2, dx, dy, r))
    g = 32; X, Y = np.meshgrid(np.arange(g//2, W, g), np.arange(g//2, H, g)); A = np.zeros(X.shape+(2,)); w = np.full(X.shape, .05)
    for x, y, dx, dy, r in pts: d = np.abs(X-x); d = np.minimum(d, W-d); q = r*np.exp(-(d**2+(Y-y)**2)/2/130**2); A += q[..., None]*[dx, dy]; w += q
    return (A/w[..., None]).astype(np.float32), len(pts)/max(tot, 1), float(np.median([np.hypot(q[2], q[3]) for q in pts])) if pts else 9.
def warp(proj, a, f):
    p = rd(photo_file(proj, a)); W = p.shape[1]; H = W//2; f = cv2.resize(f, (W, H), interpolation=cv2.INTER_LINEAR); x, y = np.meshgrid(np.arange(W, dtype=np.float32), np.arange(H, dtype=np.float32)); pad = 64; q = np.hstack([p[:, -pad:], p, p[:, :pad]])
    return cv2.remap(q, x+f[..., 0]*(W/4096)+pad, (y+.5)*p.shape[0]/H-.5+f[..., 1]*(p.shape[0]/2048), cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)

def match(N, S, small, D):
    """同一个地方在几张照片里颜色要一样。只调大面积的明暗和色温，不动细节 → 每站一张 768×384 的调整量"""
    W, H = 768, 384; lo, la = np.meshgrid(((np.arange(W)+.5)/W-.5)*2*np.pi, (.5-(np.arange(H)+.5)/H)*np.pi); DIR = np.stack([np.cos(la)*np.sin(lo), np.cos(la)*np.cos(lo), np.sin(la)], -1).astype(np.float32)
    I = {a: np.log(v.astype(np.float32)+4) for a, v in small.items()}; I = {a: cv2.GaussianBlur(np.hstack([v[:, -32:], v, v[:, :32]]), (0, 0), 1.2)[:, 32:-32] for a, v in I.items()}; d = {a: cv2.resize(v, (W, H), interpolation=0) for a, v in D.items()}
    def smp(M, V, l, it=1): h, w = M.shape[:2]; x = (np.arctan2(V[..., 0], V[..., 1])/(2*np.pi)+.5)*w-.5; y = (.5-np.arcsin(np.clip(V[..., 2]/l, -1, 1))/np.pi)*h-.5; return cv2.remap(np.concatenate([M[:, -2:], M, M[:, :2]], 1), (x+2).astype(np.float32), y.astype(np.float32), it, borderMode=cv2.BORDER_REPLICATE)
    def nrm(a): P = DIR*d[a][..., None]; n = np.cross(np.roll(P, -1, 1)-np.roll(P, 1, 1), np.roll(P, -1, 0)-np.roll(P, 1, 0)); return n/np.maximum(np.linalg.norm(n, axis=-1, keepdims=True), 1e-9)
    L = {}
    for a in N:
        P = S[a]+DIR*d[a][..., None]; n = nrm(a); L[a] = (np.abs((n*DIR).sum(-1))/np.maximum(d[a], .3)**2, [])
        for b in N:
            if a == b: continue
            V = P-S[b]; l = np.linalg.norm(V, axis=-1); f = np.abs((n*V).sum(-1))/l; ok = (l < smp(D[b], V, l, 0)*1.02+.04)&(d[a] < 30)&(f > .12)
            if ok.mean() > .004: L[a][1].append((b, V, l, ok*f/np.maximum(l, .3)**2))
    C = {a: np.zeros((H, W, 3), np.float32) for a in N}
    def spread(E, w, sg, da):      # 只在同一片远近里抹开，不越过边
        pad = 96; q = np.log(np.maximum(da, .2)); out = np.zeros_like(E); ws = np.zeros(w.shape, np.float32)
        for c in np.arange(q.min(), q.max()+.35, .35): m = np.exp(-((q-c)/.25)**2).astype(np.float32); f = lambda z: cv2.GaussianBlur(np.concatenate([z[:, -pad:], z, z[:, :pad]], 1), (0, 0), sg)[:, pad:-pad]; ww = f(w*m); ee = f(E*(w*m)[..., None]); out += (ee/(ww[..., None]+.02*w.mean()+1e-9))*m[..., None]; ws += m
        return out/ws[..., None]
    def err():
        e = [np.abs((smp(I[b]+C[b], V, l)-I[a]-C[a])[w > 0]).mean(-1) for a in N for b, V, l, w in L[a][1]]; return float(np.median(np.concatenate(e)))*100 if e else 0.
    e0 = err()
    for sg in (40, 40, 30, 30, 22, 22, 16, 16):
        New = {}
        for a in N:
            q0, LL = L[a]; w0 = q0**.5; num = np.zeros_like(C[a]); den = w0.copy()
            for b, V, l, w in LL: df = smp(I[b]+C[b], V, l)-I[a]-C[a]; ww = w**.5/(1+(np.abs(df).max(-1)/.25)**4); num += df*ww[..., None]; den += ww
            New[a] = C[a]+np.clip(spread(num/den[..., None], np.minimum(den, 20).astype(np.float32), sg, d[a]), -.25, .25)*.9
        m = sum(c.mean((0, 1)) for c in New.values())/len(N); C = {a: c-m*.5 for a, c in New.items()}
    print('颜色：同一个地方的色差 %.1f%% → %.1f%%' % (e0, err()), flush=True); return C

# ---- 清理轮廓 ----
K = lambda r: cv2.getStructuringElement(cv2.MORPH_RECT, (2*r+1, 2*r+1))
def near(bad, ok, lab, far=1e9, dense=0):
    """每个坏点 → 同一件东西里最近的好点；没有、比 far 点还远、旁边好的地方不够多（dense），就不动，留着原照片"""
    out = np.full(bad.shape, -1, np.int64); H, W = bad.shape; ys, xs = np.nonzero(bad); L = lab[ys, xs]; od = np.argsort(L, kind='stable'); b = np.flatnonzero(np.r_[True, np.diff(L[od]) != 0, True])
    for s, e in zip(b[:-1], b[1:]):
        q = od[s:e]
        if not len(q): continue
        y, x = ys[q], xs[q]; m = 90; y0, y1, x0, x1 = max(0, y.min()-m), min(H, y.max()+m+1), max(0, x.min()-m), min(W, x.max()+m+1); g = ok[y0:y1, x0:x1]&(lab[y0:y1, x0:x1] == L[q[0]])
        if g.sum() < 25: continue
        _, lb = cv2.distanceTransformWithLabels((~g).astype(np.uint8), cv2.DIST_L2, 3, labelType=cv2.DIST_LABEL_PIXEL); gi = np.flatnonzero(g.ravel()); lut = np.zeros(lb.max()+1, np.int64); lut[lb.ravel()[gi]] = gi; r = lut[lb[y-y0, x-x0]]; w = x1-x0; ry, rx = r//w+y0, r % w+x0; q = (ry-y)**2+(rx-x)**2 <= far*far
        if dense: k = 2*int(min(far, m))+1; q &= cv2.boxFilter(g.astype(np.float32), -1, (k, k), borderType=cv2.BORDER_CONSTANT)[y-y0, x-x0] > dense
        out[y, x] = np.where(q, ry*W+rx, -1)
    return out
def paint(J, I, ix, sg):
    m = ix >= 0; F = J.astype(np.float32); F[m] = I.reshape(-1, 3)[ix[m]]; w = m.astype(np.float32); B = cv2.GaussianBlur(F*w[..., None], (0, 0), sg)/np.maximum(cv2.GaussianBlur(w, (0, 0), sg), 1e-3)[..., None]; J[m] = np.clip(B[m], 0, 255).astype(np.uint8)
def rim(d, r):
    """后面的东西：旁边 r 点以内有东西挡在它前面，凸出来超过约 1.2 公分。斜面自己的远近变化不算"""
    m = cv2.medianBlur(d, 3); s = 0
    for ax in (0, 1): a = np.abs(m-np.roll(m, 1, ax)); a[a > .006*d+.004] = 0; s = s+np.maximum(a, np.roll(a, -1, ax))
    return d-cv2.erode(d, K(r)) > .012+.006*d+1.3*r*s
PLAIN = ('wall', 'ceiling', 'door', 'wood', 'woodh', 'oak', 'panel', 'cab', 'cabup', 'stone', 'darkstone', 'white', 'dgrey', 'frame', 'steel', 'ceramic')      # 表面平滑的
TOP = ('darkstone', 'stone', 'oak', 'panel', 'wood', 'woodh', 'white', 'black'); TABLE = ('coffee', 'dining', 'desk', 'bedside')
CLOTH = ('sage', 'cream', 'linen', 'camel', 'taupe', 'teal', 'headb', 'blue', 'mauve'); SEAT = ('sofa', 'sofa_l', 'armchair', 'bed', 'chair')
disc = lambda k: cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2*k+1, 2*k+1))      # 要用圆的：方的在斜边上会变一格一格的锯齿
def melt(I, w):
    """洞里的颜色从四周慢慢接过去（先缩小再放大），不会一块一块。w＝可以用的点"""
    L = [(I*w[..., None], w.astype(np.float32))]
    while min(L[-1][1].shape) > 2: L.append((cv2.pyrDown(L[-1][0]), cv2.pyrDown(L[-1][1])))
    up = None
    for c, q in L[::-1]:
        a = np.clip(q*4, 0, 1)[..., None]; v = c/np.maximum(q, 1e-4)[..., None]; up = v if up is None else v*a+cv2.pyrUp(up, dstsize=(c.shape[1], c.shape[0]))*(1-a)
    return up
def fade(q, t, sg):
    """换颜色的地方，边上慢慢过渡。t＝这件东西整块：碰到别的东西的边时，不可以只换一半（会剩一截影子）"""
    g = lambda m: cv2.GaussianBlur(m.astype(np.float32), (0, 0), sg); return np.clip(g(q)/np.maximum(g(t), .02), 0, 1)[..., None]*t[..., None]
def clean(I, d, ids, V, at=None):
    """每一条都要有根据才动手，改的范围越小越好（AI 的照片本来就干净，乱补会变一团一团）：
    ①前面东西的边外一圈，照片里常沾到前面的颜色 → 向紧邻的同一件东西借颜色；边内几个点也一样。盆栽、细条放宽
    ②AI 画的门把手跟 3D 的位置不会一样，会印到门板和后面的墙 → 照 3D 把手的位置，那一小块从四周接过去（把手本身用 3D 的）
    ③布沙发、床上不该有的黑线、边上印到的窗外蓝色 → 补掉（衣柜里的黑衣服不算）
    ④桌面上，小摆设（盆栽、烛台、书）旁边 28 公分内，跟桌面本来的颜色差很远的小点：AI 画的摆设比 3D 大，露出来的叶尖、金色 → 换成桌面的颜色"""
    pad = 60; wrap = lambda z: np.concatenate([z[:, -pad:], z, z[:, :pad]], 1); h, w = I.shape[:2]; u = w/5440; ob = V['objects']; mi = {x: i+1 for i, x in enumerate(V['materials'])}; n = len(ob)+2; same = np.arange(n); has = lambda L: np.isin(MI, [mi[x] for x in L if x in mi])
    for i, (_, t, m) in enumerate(ob):      # 墙、天花、地各自当一件
        if t in ('wall', 'ceil', 'floor') and m: same[i+1] = n+['wall', 'ceil', 'floor'].index(t)*200+mi[m[0]]
    pick = lambda f: np.r_[False, [bool(f(*o)) for o in ob], False]; r = lambda z: wrap(cv2.resize(z, (w, h), interpolation=0)); D = r(d); MI = r(ids[..., 1]); ID = r(ids[..., 0]).clip(0, n-1); OB = same[ID]; I = wrap(I); pl = has(PLAIN)
    # 只向同一面墙、同一层天花借颜色：转角两边、门里门外的墙，光不一样，混在一起会变一团
    q = d[::2, ::2]; a = ((np.arange(q.shape[1])+.5)/q.shape[1]-.5)*6.28319; b = (.5-(np.arange(q.shape[0])+.5)/q.shape[0])*np.pi; z = q*np.cos(b)[:, None]; X, Y = z*np.sin(a), z*np.cos(a); t = lambda A: np.roll(A, -2, 1)-np.roll(A, 2, 1); k = np.round(np.arctan2(t(Y), t(X))/(np.pi/4)) % 4; z = np.round(np.abs(X*np.sin(k*np.pi/4)-Y*np.cos(k*np.pi/4))/.3).clip(0, 90); io = ids[::2, ::2, 0].clip(0, n-1); mt = ids[::2, ::2, 1]; jump = (np.maximum(np.abs(np.roll(q, -2, 1)-q), np.abs(np.roll(q, 2, 1)-q)) > .04*q+.03)|(np.roll(mt, -4, 1) != mt)|(np.roll(mt, -2, 1) != mt)|(np.roll(mt, 2, 1) != mt)|(np.roll(mt, 4, 1) != mt)|(mt == mi.get('frame', -1))      # 门框上的线条、紧贴门框的墙也算不准
    def near_lab(lab, m):
        """东西的轮廓边上几个点，左右的远近一下子差很多，算不准是哪一面墙 → 跟最近的、算得准的那一点一样"""
        if not m.any(): return lab
        _, lb = cv2.distanceTransformWithLabels((~m).astype(np.uint8), cv2.DIST_L2, 3, labelType=cv2.DIST_LABEL_PIXEL); gi = np.flatnonzero(m.ravel()); lut = np.zeros(lb.max()+1, np.int64); lut[lb.ravel()[gi]] = gi; sr = lut[lb]; return np.where((np.abs(q.ravel()[sr]-q) < .12*q+.05)|~pick(lambda a, t, m: t in ('wall', 'ceil'))[io], lab.ravel()[sr], lab)
    OB = OB+r(near_lab((k*100+z+1).astype(np.int32), pick(lambda a, t, m: t == 'wall')[io]&~jump))*1000*pick(lambda a, t, m: t == 'wall')[ID]; z = np.round((q*np.sin(b)[:, None]+5)/.1).clip(0, 200); OB = OB+r(near_lab(z.astype(np.int32), pick(lambda a, t, m: t == 'ceil')[io]))*1000*pick(lambda a, t, m: t == 'ceil')[ID]; del q, z, X, Y, t, k, jump, io, mt
    pd = 32; wd = np.concatenate([d[:, -pd:], d, d[:, :pd]], 1); up = lambda z: r(z[:, pd:-pd].astype(np.uint8)) > 0; c = d.shape[1]/w
    thin = up(cv2.morphologyEx((cv2.morphologyEx(wd, cv2.MORPH_CLOSE, disc(5)) > wd*1.05+.03).astype(np.uint8), cv2.MORPH_OPEN, disc(1)))
    E = D > cv2.erode(D, disc(6))*1.08+.03; NB = D*1.08+.03 < cv2.dilate(D, disc(3)); lf = MI == mi.get('leaf', -1)
    for m, k in ((lf, 18), (thin, 10)):
        if m.any(): q = cv2.erode(np.where(m, D, 1e4).astype(np.float32), disc(k)); E |= (D > q+.06)&~lf
    E |= up(rim(wd, round(6*u*c)))&pl; door = pick(lambda a, t, m: t in ('leaf', 'leafmain'))[ID]
    if door.any(): q = cv2.erode(np.where(door, D, 1e4).astype(np.float32), disc(round(15*u))); E |= (D > q+.03)&has(('wall', 'ceiling'))      # AI 的照片在黑门旁边会多一圈亮边
    if lf.any():      # AI 画的叶子比 3D 伸得远：盆栽旁边、别的东西上面的绿点
        g = cv2.GaussianBlur(I, (0, 0), 1).astype(np.int16); g = (g[..., 1]-np.maximum(g[..., 0], g[..., 2]) > 5)&~lf&(cv2.distanceTransform((~lf).astype(np.uint8), cv2.DIST_L2, 5) < 130*u)&~has(('sage', 'teal')); E |= cv2.dilate(g.astype(np.uint8), disc(round(6*u))) > 0; E &= ~lf
    slot = pick(lambda a, t, m: a == 'slot')[ID]&(MI == mi.get('ledwhite', -1))
    if slot.any():      # 天花上的长灯条：AI 画的比 3D 宽一点，白边、光晕会印到天花 → 灯条旁边约 5 公分照外面的天花接过来
        q = cv2.erode(np.where(slot, D, 1e4).astype(np.float32), disc(round(40*u))); g = cv2.distanceTransform((~slot).astype(np.uint8), cv2.DIST_L2, 5); E |= (g < np.minimum(.055/np.maximum(q, .3)*w/6.283, 40*u))&(q < 1e3)&has(('ceiling',))
    lp = MI == mi.get('lamp', -1)
    if lp.any():      # 吊灯：AI 画的灯泡比 3D 大一点，白边会印到后面的木格栅、窗帘，变成一圈虚线 → 灯外面 3 公分向旁边借
        q = cv2.erode(np.where(lp, D, 1e4).astype(np.float32), disc(round(40*u))); g = cv2.distanceTransform((~lp).astype(np.uint8), cv2.DIST_L2, 5); E |= (g < np.clip(.03/np.maximum(q, .3)*w/6.283, 8*u, 40*u))&(q < 1e3)&(D > q+.05)
    fr = MI == mi.get('frame', -1); flat = has(('wall', 'ceiling', 'bathwall', 'frame'))
    if fr.any():      # 白门框旁边的墙：后面的墙会印到一条淡淡的白线；同一面墙紧贴着门框的地方，AI 会画一条细细的黑影，断断续续很碍眼
        q = cv2.erode(np.where(fr, D, 1e4).astype(np.float32), disc(round(11*u))); E |= (D > q+.03)&has(('wall', 'ceiling')); q = cv2.dilate(np.where(fr, D, 0).astype(np.float32), K(round(13*u))); E |= (q > 0)&(np.abs(D-q) < .05+.04*D)&has(('wall', 'bathwall'))
    wl = pick(lambda a, t, m: t == 'wall')[ID]&has(('wall', 'white', 'bathwall'))
    if wl.any():      # 墙上从上到下一条黑缝：3D 两片墙叠着的地方参考图会黑一条，AI 就照着画一条缝 → 向两边的墙借颜色
        k = round(240*u)|1; g = I.max(-1).astype(np.float32); av = lambda m: cv2.blur(g*m, (k, 1))/np.maximum(cv2.blur(m, (k, 1)), .02); b = av(wl.astype(np.float32)); b = av((wl&(g > .7*b)).astype(np.float32)); q = cv2.morphologyEx((wl&(g < .5*b)).astype(np.uint8), cv2.MORPH_CLOSE, np.ones((round(60*u)|1, 3), np.uint8)); nc, lb, st, _ = cv2.connectedComponentsWithStats(q); hit = (st[:, 3] > np.where(np.bincount(lb.ravel(), has(('bathwall',)).ravel(), nc) > .5*st[:, 4], 700, 260)*u)&(st[:, 4] < 45*u*st[:, 3])&(st[:, 2] < .3*st[:, 3])&(st[:, 4] > .4*st[:, 2]*st[:, 3]); hit[0] = False      # 真的黑缝是笔直一条；黑色花洒的杆子有弯头、有转角，不可以当成缝擦掉
        if hit.any(): q = (cv2.dilate(hit[lb].astype(np.uint8), disc(round(5*u))) > 0)&wl; E |= q; flat |= q; k = round(45*u); q = (cv2.dilate(hit[lb].astype(np.uint8), np.ones((k, 1), np.uint8), anchor=(0, k-1)) > 0)&has(('floor',))&(g < .5*b); E |= (cv2.dilate(q.astype(np.uint8), disc(round(4*u))) > 0)&has(('floor',))      # 踢脚线、地板上那一小截也算进去，不然墙补好了，墙脚还留一点黑
        del g, b, q, lb
    cs = pick(lambda a, t, m: a == 'wardrobe')[ID]; back = np.zeros_like(cs)
    if cs.any():      # 开着的衣柜：AI 画的衣服、叠好的布跟 3D 的形状不会一样，照轮廓去清只会把衣服切成一块一块 → 里面照片原样留着，只清最外圈、旁边有别的东西挡着的地方
        dt = lambda m: cv2.distanceTransform(m.astype(np.uint8), cv2.DIST_L2, 5); tw = pick(lambda a, t, m: t == 'wall')[ID]; q = dt(dt(~cs) <= 60*u) > 70*u; q &= dt(cs|tw) > 14*u; E &= ~q; NB &= ~q; back = q&~cs
    J = I.copy(); ok = ~(E|NB|lf|thin|back); q = near(E&flat&~thin, ok, OB, 40*u, .06); left = E&flat&~thin&(q < 0); paint(J, I, q, 1.6); paint(J, I, near(E&~flat&~thin, ok, OB, 40*u, .3), 1.6)      # 家私旁边东西多，要够干净才补；墙和天花简单，放宽
    if left.any():      # 夹在门板和门框中间的一小截墙，同一面借不到 → 向旁边同一种墙借，只换亮暗差很远的（多数是 AI 把门画高了，门边的黑色印上去）
        q = near(left, ok, MI, 60*u); m = q >= 0; g = I.max(-1).astype(np.float32); v = np.ones_like(g); v[m] = g.ravel()[q[m]]; z = np.zeros_like(g); z[m] = D.ravel()[q[m]]; m &= (g < .55*v)|(g > 1.8*v)|((np.abs(D-z) < .03*D+.02)&((g < .8*v)|(g > 1.25*v))); m = (cv2.dilate(m.astype(np.uint8), disc(round(3*u))) > 0)&(q >= 0); paint(J, I, np.where(m, q, -1), 1.6); del g, v, z
    paint(J, J.copy(), near(NB&~thin&~lf, ok, OB, 24*u), 1.)      # 前面那件东西自己的边
    tb = has(TOP+('runner',))&pick(lambda a, t, m: a in TABLE)[ID]
    if tb.any():      # 桌子远的那条边：AI 画的桌边比 3D 低几个点，后面的窗、地板沾到桌边，变成一排虚线 → 边上几个点跟桌面差很远的，换成桌面的颜色
        k = round(12*u); q = (~tb)&(D > 1.25*cv2.erode(np.where(tb, D, 1e4).astype(np.float32), disc(3))); q = (cv2.dilate(q.astype(np.uint8), np.ones((k, 1), np.uint8), anchor=(0, k-1)) > 0)&tb; i = near(q, ok&~q, OB.astype(np.int64)*64+MI, 40*u); m = i >= 0; j = near(q&~m, tb&ok&~q, np.zeros_like(OB), 40*u)      # j：只露出一丝的那一小件（桌旗垂下来的边），没有同样的可以借 → 跟旁边的桌面借
        if m.any(): a = cv2.GaussianBlur(J, (0, 0), 1).astype(np.float32); b = J.reshape(-1, 3)[i[m]].astype(np.float32); a = a[m]; z = np.zeros_like(tb); z[m] = (np.abs(np.log((a.max(-1)+4)/(b.max(-1)+4))) > .12)|((a[:, 0]-a[:, 2])-(b[:, 0]-b[:, 2]) > 9); z = (cv2.dilate(z.astype(np.uint8), disc(round(3*u))) > 0)&m; j = np.where(z, i, j)
        if (j >= 0).any(): paint(J, J.copy(), j, 1.2)
    fr |= door&(MI == mi.get('black', -1))
    if fr.any():      # 门框、把手不用照片的颜色，它们那几个点让给旁边的东西：3D 和照片差半个点的时候，才不会露出一小截一小截的黑线
        g = cv2.dilate(fr.astype(np.uint8), disc(max(1, round(2*u)))); q, lb = cv2.distanceTransformWithLabels(g, cv2.DIST_L2, 3, labelType=cv2.DIST_LABEL_PIXEL); gi = np.flatnonzero(g.ravel() == 0); lut = np.zeros(lb.max()+1, np.int64); lut[lb.ravel()[gi]] = gi; m = (q > 0)&(q < 9*u); J[m] = J.reshape(-1, 3)[lut[lb[m]]]; del lb, lut, gi, q, g
    top = has(TOP)&pick(lambda a, t, m: a in TABLE)[ID]; deco = has(('leaf', 'gold', 'ceramic', 'book', 'bookr', 'linen', 'headb', 'candle'))&pick(lambda a, t, m: a in TABLE)[ID]
    for top, deco, gap in ((top, deco, .28), (has(('rug',)), pick(lambda a, t, m: a in SEAT)[ID], .15)):      # 第二组：AI 画的沙发脚、椅脚跟 3D 的位置不一样，会印到地毯上变成一条红褐色
        if not (top.any() and deco.any()): continue
        far = cv2.distanceTransform((~deco).astype(np.uint8), cv2.DIST_L2, 5) < gap/np.maximum(D, .3)*w/6.283; use = top&ok
        for v in np.unique(OB[top&far]):
            t = OB[:, :]*top == v; yy, xx = np.nonzero(t); s = np.s_[yy.min():yy.max()+1, xx.min():xx.max()+1]; t = t[s]; f = t&far[s]
            if f.sum() < 60 or (t&use[s]).sum() < 400: continue
            A = J[s].astype(np.float32); q = 8; z = (max(3, t.shape[1]//q), max(3, t.shape[0]//q)); b = cv2.medianBlur(np.clip(cv2.resize(melt(A, t&use[s]), z, interpolation=cv2.INTER_AREA), 0, 255).astype(np.uint8), 31 if min(z) > 40 else 9); b = cv2.resize(b, (t.shape[1], t.shape[0]), interpolation=cv2.INTER_LINEAR).astype(np.float32); a = cv2.GaussianBlur(A, (0, 0), 1); lum = b.max(-1)
            gr = lambda z: z[..., 1]-(z[..., 0]+z[..., 2])/2; og = lambda z: z[..., 2]-z[..., 0]; odd = og(a)-og(b) > 12+.12*lum; odd |= (gap > .2)&((gr(a)-gr(b) > 3.5+.05*lum)|((lum < 75)&(a.max(-1) > 1.35*lum+13))); odd = (cv2.dilate((odd&f).astype(np.uint8), disc(round(6*u))) > 0)&t
            g2 = t&use[s]&~odd
            if not odd.any() or g2.sum() < .5*odd.sum(): continue
            e = fade(odd, t, 1.5); J[s] = np.clip(A*(1-e)+melt(A, g2)*e, 0, 255).astype(np.uint8)
    seat = pick(lambda a, t, m: 'sage' in (m or []))[ID]&has(('sage',))
    if seat.any():      # AI 画的椅子扶手、椅背常比 3D 高一截，多出来的会印到后面的墙、桌板、地（像一粒白蛋）→ 椅子外面 16 公分内，跟椅子连着、颜色比较像椅子而不像那块东西的，换成那块东西自己的颜色
        zs = cv2.erode(np.where(seat, D, 1e4).astype(np.float32), disc(round(150*u))); far = cv2.distanceTransform((~seat).astype(np.uint8), cv2.DIST_L2, 5); far = (far < np.minimum(.16/np.maximum(zs, .3)*w/6.283, 150*u))&(D > zs+.03)&~seat&~has(('leaf', 'leafmain', 'glass', 'gold')); gr = lambda z: z[..., 1]-(z[..., 0]+z[..., 2])/2; ds = lambda x, y: np.abs(x-y).sum(-1)
        bad = np.zeros_like(seat); box = {}
        for v in np.unique(OB[far]):      # 先每件东西各自找，再整片看有没有跟椅子连着（一截扶手常常跨在踢脚线、墙、桌板上）
            yy, xx = np.nonzero(far&(OB == v)); m = round(60*u); s = np.s_[max(0, yy.min()-m):yy.max()+m, max(0, xx.min()-m):xx.max()+m]; t = OB[s] == v; f = t&far[s]; g2 = t&~f&ok[s]
            if f.sum() < 60: continue
            A = J[s].astype(np.float32); a = cv2.GaussianBlur(A, (0, 0), 1); b = melt(A, g2) if g2.sum() > 3*f.sum() else np.broadcast_to(np.median(A[t], 0), A.shape); c = melt(A, seat[s]); la, lb = a.max(-1), b.max(-1); fl = has(('floor',))[s][t].mean() > .5; box[v] = s; z = ((la > (1.1*lb+8 if fl else 1.3*lb+12))|(gr(a)-gr(b) > 3.5+.04*lb))&(ds(a, c) < .9*ds(a, b))&f
            if has(('rug',))[s][t].mean() > .5: z &= gr(a)-gr(b) > .35*(gr(c)-gr(b))      # 地毯被灯带照亮的一片，也是「比较亮、颜色比较像椅子」→ 地毯上要真的偏绿才算椅子
            bad[s] |= z
        nc, cc, st, _ = cv2.connectedComponentsWithStats(cv2.morphologyEx(bad.astype(np.uint8), cv2.MORPH_CLOSE, disc(round(4*u)))); hit = np.zeros(nc, bool); hit[np.unique(cc[cv2.dilate(seat.astype(np.uint8), disc(round(9*u))) > 0])] = True; hit &= st[:, 4] >= 40*u*u; hit[0] = False; bad = (cv2.dilate(hit[cc].astype(np.uint8), disc(round(8*u))) > 0)&~seat
        for v, s in box.items() if hit.any() else ():
            t = OB[s] == v; odd = bad[s]&t; g2 = t&~odd&ok[s]
            if odd.sum() < 6 or g2.sum() < .3*odd.sum(): continue
            A = J[s].astype(np.float32); e = fade(odd, t, 1.5); J[s] = np.clip(A*(1-e)+melt(A, g2)*e, 0, 255).astype(np.uint8); done = np.zeros_like(bad); done[s] = odd; bad &= ~done
        if hit.any() and bad.any():      # 两件东西交界剩下的一两排点：直接接旁边已经干净的
            yy, xx = np.nonzero(bad); s = np.s_[max(0, yy.min()-30):yy.max()+30, max(0, xx.min()-30):xx.max()+30]; J[s] = np.where(bad[s][..., None], np.clip(melt(J[s].astype(np.float32), ~bad[s]&~seat[s]), 0, 255).astype(np.uint8), J[s])
    cup = (MI == mi.get('glass', -1))&pick(lambda a, t, m: a not in ('shower', 'screen'))[ID]
    for hd, size in ((door&(MI == mi.get('black', -1)), .07), (cup, .03)):      # 门把手；桌上的酒杯、玻璃瓶（透明的，轮廓会印到后面的墙，变成淡淡的杯子影）
        nc, lb, st, _ = cv2.connectedComponentsWithStats(hd.astype(np.uint8))
        for i in range(1, nc):
            x, y, bw, bh, a = st[i]
            if a < 6: continue
            z0 = float(np.median(D[y:y+bh, x:x+bw][lb[y:y+bh, x:x+bw] == i])); k = int(np.clip(size/max(z0, .2)*w/6.283, 14*u, 110*u))      # 照把手真的大小（约 14 公分）放宽，不看露出来多少：门背后常常只露一个尖
            m = 2*k+20; y0, y1, x0, x1 = max(0, y-m), min(D.shape[0], y+bh+m), max(0, x-m), min(D.shape[1], x+bw+m); s = np.s_[y0:y1, x0:x1]; g = (lb[s] == i).astype(np.uint8); z = (cv2.dilate(g, disc(k)) > 0)&(D[s] > z0+.05)&has(('wall', 'ceiling', 'bathwall', 'frame', 'cab', 'cabup', 'white')+(('panel', 'wood', 'stone', 'runner') if hd is cup else ()))[s]
            for v in np.unique(OB[s][z]):
                t = OB[s] == v; q = z&t; g2 = t&~z&ok[s]
                if q.sum() < 8 or g2.sum() < .5*q.sum(): continue
                B = melt(J[s].astype(np.float32), g2); e = fade(q, t, 2); J[s] = np.clip(J[s]*(1-e)+B*e, 0, 255).astype(np.uint8)
    for i, cx, cy, cz, nx, ny, nz, th, ax, ay, az, ln, H in V.get('leaves', []):      # 把手整支用 3D 的，门板上照片画的把手、锁头清掉（把手 17 公分内）。只动门板那一大面，不碰窄边
        if not H or at is None: continue
        c = np.mean(H, 0)-at; l = np.linalg.norm(c); R = int(min(.85/l, 1.2)*w/6.283)+16; yc = int((.5-np.arcsin(c[2]/l)/np.pi)*h)
        for off in (-w, 0, w):
            xc = int((np.arctan2(c[0], c[1])/6.28319+.5)*w)+pad+off; x0, x1, y0, y1 = max(0, xc-R), min(D.shape[1], xc+R), max(0, yc-R), min(h, yc+R)
            if x1-x0 < 8 or y1-y0 < 8: continue
            s = np.s_[y0:y1, x0:x1]; t = ID[s] == i
            if t.sum() < 60: continue
            lon = ((np.arange(x0, x1)+.5-pad)/w-.5)*6.28319; lat = (.5-(np.arange(y0, y1)+.5)/h)*np.pi; r2 = D[s]*np.cos(lat)[:, None]; X, Y, Z = at[0]+r2*np.sin(lon), at[1]+r2*np.cos(lon), at[2]+D[s]*np.sin(lat)[:, None]; t &= (np.abs(np.abs((X-cx)*nx+(Y-cy)*ny+(Z-cz)*nz)-th) < .006+.002*D[s])&(np.abs((X-cx)*ax+(Y-cy)*ay+(Z-cz)*az) < ln-.004)
            z = np.zeros(t.shape, bool); nv = np.array([nx, ny, nz]); d0 = (at-[cx, cy, cz])@nv
            for p in [p+k*.08*np.array([ax, ay, az])+.5*((p-[cx, cy, cz])@nv)*nv for p in np.array(H, float) for k in (-1, 0, 1)]:      # 把手凸出来，从斜的角度看，印在门板上的影子会拉长 → 从把手一路清到影子的尽头。AI 画的把手常比 3D 的长、比 3D 的凸，放宽一点
                hn = (p-[cx, cy, cz])@nv; f = np.sign(d0)*th; k = (d0-f)/(d0-hn) if abs(hn) > th and hn*d0 > 0 and abs(d0-hn) > .02 else 1.; b = (p-at)*(np.clip(k, 1, 1+.7/max(np.linalg.norm(p-at), .1))-1); t0 = np.clip(((X-p[0])*b[0]+(Y-p[1])*b[1]+(Z-p[2])*b[2])/max(b@b, 1e-9), 0, 1); z |= (X-p[0]-t0*b[0])**2+(Y-p[1]-t0*b[1])**2+(Z-p[2]-t0*b[2])**2 < .17**2
            q = z&t; g2 = t&~z&ok[s]
            if q.sum() < 8 or g2.sum() < .3*q.sum(): continue
            A = J[s].astype(np.float32); e = fade(q, t, 3); J[s] = np.clip(A*(1-e)+melt(A, g2)*e, 0, 255).astype(np.uint8)
    nm = np.zeros(n, np.int64); nm[1:len(ob)+1] = np.unique([o[0] for o in ob], return_inverse=True)[1]; LC = nm[ID]*64+MI.clip(0, 63); top = cv2.GaussianBlur(J, (0, 0), 1); blue = top[..., 0].astype(np.int16)-top[..., 2]; top = top.max(-1); line = cv2.morphologyEx(top, cv2.MORPH_CLOSE, disc(round(9*u))); bl = np.zeros(LC.shape, bool); rm = cv2.distanceTransform((~(NB|E)).astype(np.uint8), cv2.DIST_L2, 5) < 45*u; soft = has(CLOTH)&pick(lambda a, t, m: a in SEAT)[ID]; q = np.flatnonzero(soft.ravel()); od = np.argsort(LC.ravel()[q], kind='stable'); q = q[od]; L = LC.ravel()[q]; bk = np.zeros(LC.shape, bool); c = np.flatnonzero(np.r_[True, np.diff(L) != 0, True])
    for a, b in zip(c[:-1], c[1:]):
        i = q[a:b]; v = top.ravel()[i]
        if len(i) > 800 and np.median(v) > 60: k = np.median(v); q2 = blue.ravel()[i]; bk.ravel()[i[(v < .33*k)&(line.ravel()[i] > .55*k)]] = True; bl.ravel()[i[rm.ravel()[i]&(q2 > np.median(q2)+34)]] = True      # 黑线＝又黑又细（影子是一大片，不算）；边上比布本身蓝很多＝后面窗外的颜色印过来
    for m, k, sg in ((bk, 7, 2.5), (bl, 5, 7*u)):
        if m.any(): m = (cv2.dilate(cv2.morphologyEx(m.astype(np.uint8), cv2.MORPH_OPEN, K(1)), disc(round(k*u))) > 0)&soft; paint(J, J.copy(), near(m, ok&~m, LC, 60*u), sg)
    far = D > 30
    if far.any():      # 背后就是窗外的东西（饭桌、沙发、盆栽）：照片跟 3D 差一两个点，边上就会沾到窗外的蓝色，变成一排虚线 → 东西的颜色往窗外多涂几点。窗外的景另外用一张图（outside.jpg），不看这里
        q, lb = cv2.distanceTransformWithLabels(far.astype(np.uint8), cv2.DIST_L2, 3, labelType=cv2.DIST_LABEL_PIXEL); gi = np.flatnonzero(~far.ravel()); lut = np.zeros(lb.max()+1, np.int64); lut[lb.ravel()[gi]] = gi; m = far&(q < 5*u); i = np.zeros(far.shape, np.int64); i[m] = lut[lb[m]]; L = LC.copy(); L[m] = L.ravel()[i[m]]
        j = near(m, cv2.erode((~far).astype(np.uint8), disc(round(4*u))) > 0, L, 14*u); i = np.where(j >= 0, j, i); J[m] = J.reshape(-1, 3)[i[m]]      # 向里面 4 点的地方借（最边上那一排自己也可能沾到），太细的东西才用最边上的
    return J[:, pad:-pad]

def outside(M, d, ids, V):
    """窗外只用一张照片（看到最多外面的那一站）。拿掉玻璃上灯的倒影；窗框、窗帘挡住的地方，照旁边的景补过去"""
    H, W = M.shape[:2]; m = cv2.resize(cv2.erode((d > 60).astype(np.uint8), np.ones((17, 17))), (W, H), interpolation=0) > 0
    if m.mean() < .002: g = np.linspace(0, 1, H)[:, None, None]; return np.tile((np.float32([150, 110, 80])*(1-g)+np.float32([60, 55, 60])*g), (1, W, 1)).astype(np.uint8)
    t = 2*np.pi*np.arange(W)/W; c = m.sum(0); mid = int(np.arctan2((c*np.sin(t)).sum(), (c*np.cos(t)).sum())/2/np.pi*W); sh = W//2-mid; roll = lambda z: np.roll(z, sh, 1); I, m = roll(M), roll(m)      # 转到窗在正中
    n = len(V['objects'])+2; cu = np.zeros(n, bool); cu[[i+1 for i, (a, _, t) in enumerate(V['objects']) if a in ('drapes', 'plant')]] = True; near = cv2.dilate(cu[ids[::4, ::4, 0].clip(0, n-1)].astype(np.uint8), np.ones((23, 23))); near = roll(cv2.resize(near, (W, H), interpolation=0) > 0)      # 只在 3D 的窗帘、盆栽旁边找混进来的布，别处暖色的是夕阳、树、街灯
    f = cv2.GaussianBlur(I.astype(np.float32), (0, 0), 2); warm = (m&near&(f[..., 2]-f[..., 0] > -6)).astype(np.uint8); rim = cv2.dilate((~m).astype(np.uint8), np.ones((9, 9))) > 0; _, lb, st, _ = cv2.connectedComponentsWithStats(warm); i = np.unique(lb[rim&(lb > 0)]); i = i[st[i, 3] > 10]; m &= ~(cv2.dilate(np.isin(lb, i).astype(np.uint8), np.ones((17, 17))) > 0); m = cv2.morphologyEx(m.astype(np.uint8), cv2.MORPH_OPEN, np.ones((9, 41), np.uint8)) > 0
    x = np.flatnonzero(m.any(0)); y = np.flatnonzero(m.any(1)); x0, x1, y0, y1 = max(0, x[0]-200), min(W, x[-1]+200), max(0, y[0]-60), min(H, y[-1]+60); J, ok = I[y0:y1, x0:x1].copy(), m[y0:y1, x0:x1].copy(); sky = np.arange(y0, y1)[:, None] < H//2-20; lp = lamps(J, ok&sky)&ok; ok &= ~lp; J, ok = eaves(J.astype(np.float32), ok, y0, H, W); src = ok&~(cv2.dilate((J.min(-1) > 205).astype(np.uint8), np.ones((9, 9))) > 0); full = heal(J, ~ok, src if src.mean() > .05 else ok); e = cv2.GaussianBlur(cv2.erode(ok.astype(np.float32), np.ones((3, 3))), (0, 0), 1.2)[..., None]; J = J*e+full*(1-e)
    del full, e; F = np.zeros((H, W, 3), np.float32); g = np.zeros((H, W), bool); F[y0:y1, x0:x1] = J; g[y0:y1, x0:x1] = True; del J; s = 8; q = smooth(cv2.resize(F, (W//s, H//s), interpolation=cv2.INTER_AREA), cv2.erode(cv2.resize(g.astype(np.uint8), (W//s, H//s), interpolation=0), np.ones((3, 3))) > 0); B = cv2.resize(q, (W, H), interpolation=1); e = cv2.GaussianBlur(cv2.erode(g.astype(np.float32), np.ones((41, 41)), borderValue=1), (0, 0), 12)[..., None]
    return np.clip(np.roll(F*e+B*(1-e), -sh, 1), 0, 255).astype(np.uint8)

def main(proj):
    t0 = time.time(); V = json.load(open(f'{proj}/work/views.json', encoding='utf-8')); S = {a: np.float32(p) for a, p in V['spots'].items()}; N = [a for a in S if photo_file(proj, a)]; miss = [a for a in S if a not in N]
    if miss: print('没有照片的站位（会跳过，那一带会比较多地方要补）：', '、'.join(miss))
    if not N: sys.exit('photo/ 里面没有照片')
    D = {a: np.load(f'{proj}/work/view-{a}.npz')['d'].astype(np.float32) for a in N}; F, small, rep = {}, {}, {}
    cf = f'{proj}/work/photos-fit.npz'; kept = '--force' not in sys.argv and os.path.exists(cf) and os.path.getmtime(cf) > max(map(os.path.getmtime, [f'{proj}/work/views.json']+[photo_file(proj, a) for a in N])); Zc = np.load(cf) if kept else {}; kept = kept and all('F_'+a in Zc.files for a in N)
    def one(a): f, cov, sh = flow(proj, a); w = warp(proj, a, f); return a, f, cov, sh, cv2.resize(w, (768, 384), interpolation=cv2.INTER_AREA), w.shape
    if kept: F = {a: Zc['F_'+a] for a in N}; C = {a: Zc['C_'+a].astype(np.float32) for a in N}; rep = {a: float(Zc['r_'+a]) for a in N}; print('对准和颜色用上次算好的（照片换过会自动重算；要从头算加 --force）', flush=True)
    with ThreadPoolExecutor(ease.hands()) as ex:
        for a, f, cov, sh, sm, wh in ex.map(one, [] if kept else N): F[a] = f; small[a] = sm; rep[a] = cov; print(f'{a}：照片 {wh[1]}×{wh[0]}，跟 3D 对得上 {cov*100:.0f}%，拉了约 {sh:.1f} 点', '  ← 偏低，看一下 align.jpg，可能要重出' if cov < .45 else '', flush=True)
    if not kept: C = match(N, S, small, D); np.savez(cf, **{'F_'+a: F[a] for a in N}, **{'C_'+a: C[a].astype(np.float16) for a in N}, **{'r_'+a: rep[a] for a in N})
    far = max(N, key=lambda a: (D[a] > 60).mean())
    def two(a):
        im = warp(proj, a, F[a]); h, w = im.shape[:2]
        if a == far and not (kept and os.path.exists(f'{proj}/work/outside.jpg')): wr(f'{proj}/work/outside.jpg', outside(im, D[a], np.load(f'{proj}/work/view-{a}.npz')['i'], V), 95)
        g = np.clip(C[a], -.5, .5); g = cv2.resize(np.concatenate([g[:, -4:], g, g[:, :4]], 1), None, fx=w/768, fy=h/384, interpolation=cv2.INTER_CUBIC); x0 = int(4*w/768); o = np.clip((im.astype(np.float32)+4)*np.exp(g[:h, x0:x0+w])-4, 0, 255).astype(np.uint8); del g, im
        p = clean(o, D[a], np.load(f'{proj}/work/view-{a}.npz')['i'], V, np.array(V['spots'][a])); wr(f'{proj}/work/p-{a}.jpg', p); q = cv2.resize(p, (1024, 512), interpolation=cv2.INTER_AREA); z = cv2.resize(D[a], (2048, 1024), interpolation=0); e = cv2.resize(((cv2.dilate(z, K(1)) > cv2.erode(z, K(1))*1.06+.02)*255).astype(np.uint8), (1024, 512), interpolation=cv2.INTER_AREA); q[e > 110] = (60, 60, 255); cv2.putText(q, a, (12, 34), 0, 1, (0, 255, 255), 2); print('清理', a, flush=True); return q
    with ThreadPoolExecutor(ease.hands()) as ex: Q = list(ex.map(two, N))
    if len(Q) % 2: Q.append(np.zeros_like(Q[0]))
    wr(f'{proj}/work/align.jpg', np.vstack([np.hstack(Q[i:i+2]) for i in range(0, len(Q), 2)]), 88); json.dump(dict(names=N, align=rep, outside=far), open(f'{proj}/work/photos.json', 'w')); print('照片好了', round(time.time()-t0), '秒，窗外用', far, flush=True)
if __name__ == '__main__':
    if len(sys.argv) < 2: sys.exit(__doc__)
    main(sys.argv[1])
