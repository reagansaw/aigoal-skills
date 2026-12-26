"""plan.py：户型图 → 座标。先让电脑量墙，再由你（AI）看图补门、窗、家私、站位。
  python plan.py new   项目 户型图.png [--crop x0,y0,x1,y1]     建项目夹，裁出那一间（整页 brochure 会自己找）、放大到约 2200 像素 → plan.png
  python plan.py trace 项目 --sqft 872                          自动找外框、墙、开口（门洞和窗）→ work/trace.jpg、work/trace.json；还没有 unit.json 就写一份草稿
  python plan.py grid  项目 [--at x0,y0,x1,y1]                  画上格线和座标数字，方便读座标 → work/grid.jpg（--at 只放大那一块）
trace 认的是「实心填色的墙」。墙只有两条线、没有填色的图，用 --hollow；还是认不到就用 grid 自己读座标。"""
import sys, os, json, math, time, argparse
import numpy as np, cv2
rd = lambda p: cv2.imdecode(np.fromfile(p, np.uint8), 1)
def wr(p, im, *q): cv2.imencode(os.path.splitext(p)[1], im, *q)[1].tofile(p); print('→', p, f'{im.shape[1]}×{im.shape[0]}')

def new(proj, src, crop):
    im = cv2.imdecode(np.fromfile(src, np.uint8), cv2.IMREAD_UNCHANGED)
    if im is None: sys.exit(f'打不开这张图：{src}（要 JPG 或 PNG；PDF 先截图）')
    if im.ndim == 2: im = cv2.cvtColor(im, cv2.COLOR_GRAY2BGR)
    if im.shape[2] == 4: a = im[..., 3:]/255.; im = (im[..., :3]*a+255*(1-a)).astype(np.uint8)      # 透明底 → 白底
    os.makedirs(f'{proj}/work', exist_ok=True); full = im
    def save(c):
        x0, y0, x1, y1 = c or (0, 0, full.shape[1], full.shape[0]); i = full[max(0, y0):y1, max(0, x0):x1]; k = 2200/max(i.shape[:2]); k = max(1, round(k)) if k > 1 else k; cv2.imencode('.png', cv2.resize(i, None, fx=k, fy=k, interpolation=cv2.INTER_CUBIC if k > 1 else cv2.INTER_AREA))[1].tofile(f'{proj}/plan.png'); return k
    k = save(crop)
    if not crop:      # 整页 brochure：自己找出那一间屋，裁出来再放大
        try: x, y, w, h = trace(proj, None, False, None, True)
        except SystemExit: x = y = 0; h, w = (int(q*k) for q in full.shape[:2])
        if w*h < .5*full.shape[0]*full.shape[1]*k*k: m = int(max(w, h)*.05); c = [int(q/k) for q in (max(0, x-m), max(0, y-m), x+w+m, y+h+m)]; k = save(c); print('整页里面只有一块是这间屋，自动裁出来了：--crop '+','.join(map(str, c))+'（裁错就自己给 --crop）')
    print('→', f'{proj}/plan.png，放大 {k:g} 倍。以后所有座标都用 plan.png 的像素'); u = f'{proj}/unit.json'
    if os.path.exists(u): o = f'{proj}/unit-旧{time.strftime("%H%M%S")}.json'; os.rename(u, o); print(f'这个项目本来有 unit.json，座标是照旧的图量的，跟新的 plan.png 对不上 → 改名成 {os.path.basename(o)}，等下写一份新的')

def ink(im):
    """比旁边深的东西（线、字、墙）。跟附近的底色比，所以房间有上色也不怕；深底白线的图先反过来"""
    if np.median(im) < 90: im = 255-im
    b = cv2.GaussianBlur(im, (0, 0), 1.2); k = int(max(im.shape[:2])*.045)|1; d = cv2.subtract(cv2.morphologyEx(b, cv2.MORPH_CLOSE, np.ones((k, k), np.uint8)), b).max(-1); t, _ = cv2.threshold(d, 0, 255, cv2.THRESH_BINARY+cv2.THRESH_OTSU); return d.astype(np.float32), max(28, min(t, 110))
def between(thin, W):
    """空心的墙：两条线中间那一长条"""
    f = (thin == 0).astype(np.uint8); dt = cv2.distanceTransform(f, cv2.DIST_L2, 5); n, lb, st, _ = cv2.connectedComponentsWithStats(f, connectivity=4); w = np.zeros(n); np.maximum.at(w, lb.ravel(), dt.ravel()); w = 2*w; ar = st[:, 4].astype(float); L = ar/np.maximum(w, 1); ok = (w > W*.004)&(w < W*.04)&(L > 3.2*w); ok[0] = False
    if not ok.any(): sys.exit('找不到空心的墙，用 grid 自己读座标')
    i = np.flatnonzero(ok); o = i[np.argsort(-L[i])]; c = np.cumsum(L[o]); big = o[:max(1, np.searchsorted(c, c[-1]*.5))]; lo, hi = w[big].min()*.6, w[big].max()*1.4; ok &= (w > lo)&(w < hi)&(L > 5*w); return cv2.morphologyEx(np.isin(lb, np.flatnonzero(ok)).astype(np.uint8), cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
def line(x, y):
    """一条边：直线，挑掉不合群的点"""
    x, y = np.asarray(x, float), np.asarray(y, float); k = np.ones(len(x), bool)
    for _ in range(4):
        if k.sum() < 3: break
        a, b = np.polyfit(x[k], y[k], 1); r = np.abs(y-a*x-b); k = r < max(1.5, 2*np.median(r))
    return lambda t: a*t+b
def runs(m):
    """每个点所在的那一条横线有多长"""
    H, W = m.shape; x = np.arange(W); z = np.where(m > 0, -1, x[None]); l = np.maximum.accumulate(z, 1); r = np.where(m > 0, W, x[None]); r = np.minimum.accumulate(r[:, ::-1], 1)[:, ::-1]; return np.where(m > 0, r-l-1, 0)
def bars(m, L, th):
    """横的墙：每一段一个四边形（会跟着图歪一点点）。厚薄突然变了就切开"""
    h, v = runs(m), runs(m.T).T; o = ((h >= L)&(h > v)).astype(np.uint8); n, lb, st, _ = cv2.connectedComponentsWithStats(o, connectivity=4); out = []
    for i in range(1, n):
        x, y, w, hh, ar = st[i]
        if w < th*.9 or ar < th*th*.6: continue
        s = lb[y:y+hh, x:x+w] == i; t = s.argmax(0).astype(np.float32); b = hh-s[::-1].argmax(0).astype(np.float32); k = min(w//2*2-1, int(th*.5)|1)
        if k >= 3: t, b = (cv2.blur(cv2.medianBlur(q[None], 5) if w > 5 else q[None], (1, 1))[0] for q in (t, b))
        j = np.flatnonzero((np.abs(np.diff(t)) > th*.3)|(np.abs(np.diff(b)) > th*.3))+1; e = [0, *j, w]
        for x0, x1 in zip(e[:-1], e[1:]):
            if x1-x0 < th*.8 or np.median(b[x0:x1]-t[x0:x1]) < th*.45: continue
            q = np.arange(x0, x1); f, g = line(q, t[x0:x1]), line(q, b[x0:x1]); out.append([[x+x0, y+f(x0)], [x+x1, y+f(x1)], [x+x1, y+g(x1)], [x+x0, y+g(x0)]])
    return out
def trace(proj, sqft, hollow, thick, box=False):
    im = rd(f'{proj}/plan.png'); H, W = im.shape[:2]; d, t = ink(im); m = (d > t).astype(np.uint8); thin = (d > t*.42).astype(np.uint8)
    if hollow: m = between(thin, W)
    dt = cv2.distanceTransform(m, cv2.DIST_L2, 5); pk = dt[(dt >= cv2.dilate(dt, np.ones((5, 5))))&(dt > W*.003)]      # 每条墙中心线到边的距离
    if len(pk) < 20: sys.exit('找不到实心的墙。墙是两条线、中间空的话加 --hollow；不然用 grid 自己读座标')
    th = thick or 2*float(np.percentile(pk[pk > .38*np.percentile(pk, 94)], 20)); k = max(3, int(th*.55)); core = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((k, k), np.uint8)); n, lb, st, _ = cv2.connectedComponentsWithStats(core); core = (core*np.isin(lb, [i for i in range(1, n) if max(st[i, 2:4]) > th*2.2 or st[i, 4] > th*th*1.6])).astype(np.uint8); L = int(th*1.9); A = bars(core, L, th); B = [[[q[1], q[0]] for q in [r[0], r[3], r[2], r[1]]] for r in bars(core.T.copy(), L, th)]
    pf = lambda q: np.array(q, np.float32); area = lambda q: cv2.contourArea(pf(q)); both = lambda a, b: cv2.intersectConvexConvex(pf(a), pf(b))[0]; R = []
    for q in sorted(A+B, key=area, reverse=True):      # 粗的一整块会同时被当成横的和直的，留一个
        if all(both(q, r) < .8*area(q) for r in R): R.append(q)
    R0 = list(R); lf = core.copy(); [cv2.fillPoly(lf, [np.int32(np.round(q))], 0) for q in R]; n, lb, st, _ = cv2.connectedComponentsWithStats(cv2.morphologyEx(lf, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8)))      # 转角、门边剩下的小块补上，墙才不会有洞
    for i in range(1, n):
        if st[i, 4] > th*th*.12: R.append(cv2.boxPoints(cv2.minAreaRect(np.argwhere(lb == i)[:, ::-1].astype(np.float32))).tolist())
    # 外框：墙和窗线围起来的里面。屋子外面的字不算（字里面没有长的直线）；门洞先补上，不然大门那里会凹进去一块
    ln = (np.maximum(runs(thin), runs(thin.T).T) > th*2.5)|(core > 0); _, _, st, _ = cv2.connectedComponentsWithStats(core); w_ = st[1:][st[1:, 2:4].max(1) > th*5]; w_ = w_ if len(w_) else st[1:]; wb = (w_[:, 0].min(), w_[:, 1].min(), (w_[:, 0]+w_[:, 2]).max(), (w_[:, 1]+w_[:, 3]).max())      # 墙占的范围
    def outer(fill=()):
        a = cv2.bitwise_or(core, thin); [cv2.fillPoly(a, [np.int32(np.round(q))], 1) for q in fill]; n, lb, st, _ = cv2.connectedComponentsWithStats(cv2.dilate(a, np.ones((3, 3), np.uint8))); ok = np.zeros(n, bool); ok[np.unique(lb[ln])] = True; ok |= (st[:, 0] < wb[2])&(st[:, 0]+st[:, 2] > wb[0])&(st[:, 1] < wb[3])&(st[:, 1]+st[:, 3] > wb[1]); ok[0] = False; a = (a*ok[lb]).astype(np.uint8)
        c = int(th*6.2)|1; g = np.pad(a, c+4); g = cv2.morphologyEx(g, cv2.MORPH_CLOSE, np.ones((c, c), np.uint8)); f = g.copy(); mk = np.zeros((f.shape[0]+2, f.shape[1]+2), np.uint8); cv2.floodFill(f, mk, (0, 0), 1); inside = (mk[1:-1, 1:-1] == 0).astype(np.uint8)[c+4:-c-4, c+4:-c-4]; k3 = int(th*1.6)|1; o = cv2.bitwise_or(cv2.morphologyEx(inside, cv2.MORPH_OPEN, np.ones((k3, k3), np.uint8)), (core*ok[lb]).astype(np.uint8)); cs, _ = cv2.findContours(o, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        if not cs: sys.exit('找不到屋子的外框，用 grid 自己读座标')
        cs = max(cs, key=cv2.contourArea); return cs, cv2.approxPolyDP(cs, th*.4, True)[:, 0].astype(float)
    cs, out = outer()
    if box: return cv2.boundingRect(cs)
    inn = lambda q: cv2.pointPolygonTest(cs, tuple(map(float, np.mean(q, 0))), True) > -th*1.5; R, R0 = [q for q in R if inn(q)], [q for q in R0 if inn(q)]      # 屋子外面的字、标志、小平面图不要
    size_ = lambda out: math.sqrt(sqft*.092903/cv2.contourArea(out.astype(np.float32))) if sqft else .13/th; S = size_(out); lo, hi = .55/S, 1.45/S; fat = cv2.dilate(thin, np.ones((7, 7), np.uint8))
    at = lambda M, p: M[np.clip(np.round(p[..., 1]).astype(int), 0, H-1), np.clip(np.round(p[..., 0]).astype(int), 0, W-1)]
    def arc(a, b, w0):
        """a→b 是门洞中线。找门的弧线：铰链在哪一头、往哪边开 → (分数, 铰链, 门板另一头)"""
        v = b-a; w = np.linalg.norm(v); v = v/w; nr = np.array([-v[1], v[0]]); best = (0, None, None); ph = np.radians(np.linspace(8, 80, 25))[:, None]
        for e in (0, 1):
            for sd in (1, -1):
                for q in np.linspace(.76, 1.02, 9):
                    for off in (-.1, .15, .5, .8): r = q*w; u = v if e == 0 else -v; h = (a if e == 0 else b)+u*(w-r)/2+nr*sd*w0*off; sc = at(fat, h+r*(np.cos(ph)*u+np.sin(ph)*nr*sd)).mean()+.25*at(fat, h+r*np.linspace(.15, .95, 15)[:, None]*nr*sd).mean(); best = max(best, (sc, tuple(h), tuple(h+r*nr*sd)), key=lambda x: x[0])
        return best
    def edge(x, y, hv, far):
        """从图上数出来的墙边会差一两个像素 → 对到量好的那片墙真的边"""
        L = []
        for q in R:
            v = np.array(q, float); v = v if hv == 0 else v[:, ::-1]
            for a, b in zip(v, np.roll(v, -1, 0)):
                if (a[1] <= y) != (b[1] <= y): L.append(a[0]+(b[0]-a[0])*(y-a[1])/(b[1]-a[1]))
        L = [l for l in L if abs(l-x) < far]; return min(L, key=lambda l: abs(l-x)) if L else x
    # 开口：墙头顺着墙的方向走，走到下一道墙
    ops = []
    for hv in (0, 1):
        M_ = core if hv == 0 else core.T
        for q in R0:
            v = np.array(q, float); v = v if hv == 0 else v[:, ::-1]
            if np.ptp(v[:, 0]) < np.ptp(v[:, 1])*.8: continue
            for sg in (1, -1):
                e = v[np.argsort(-sg*v[:, 0])[:2]]; y0, y1 = np.sort(e[:, 1]); xs = e[:, 0].mean(); a_, b_ = int(y0+(y1-y0)*.25), int(y0+(y1-y0)*.75)+1; row = M_[a_:b_]; j = int(xs)+sg*4
                while 0 <= j < row.shape[1] and row[:, j].mean() < .5: j += sg
                j = edge(j, (y0+y1)/2, hv, th*.4); w = abs(j-xs)
                if 0 <= j < row.shape[1] and lo < w < hi: x0, x1 = sorted((xs, j)); p = [[x0, y0], [x0, y1], [x1, y1], [x1, y0]]; ops.append((w, p if hv == 0 else [[b, a] for a, b in p]))
    if ops: cs, out = outer([p for _, p in ops]); S = size_(out); R, R0 = [q for q in R if inn(q)], [q for q in R0 if inn(q)]
    DR = []; WN = []; ot = out.astype(np.float32)
    for w, p in sorted(ops, key=lambda x: x[0]):
        if any(both(p, r['gap']) > .3*min(area(p), area(r['gap'])) for r in DR): continue
        q = np.array(p); i = 0 if np.linalg.norm(q[1]-q[0]) > np.linalg.norm(q[2]-q[1]) else 1; a, b = (q[i]+q[(i+3) % 4])/2, (q[(i+1) % 4]+q[(i+2) % 4])/2; w0 = np.linalg.norm(q[(i+3) % 4]-q[i]); u = (b-a)/w; nr = np.array([-u[1], u[0]]); cv = np.array([at(cv2.dilate(thin, np.ones((3, 3), np.uint8)), a+(b-a)*np.linspace(.08, .92, 50)[:, None]+nr*z).mean() for z in np.arange(-w0*.7, w0*.7)]) > .75
        if abs(cv2.pointPolygonTest(ot, tuple(map(float, (a+b)/2)), True)) < max(w0, th)*2 and ((np.diff(np.r_[0, cv.astype(int)]) == 1).sum() >= 2 or w*S < .66):      # 在外墙上、中间有两条以上平行线＝窗
            if not any(np.linalg.norm((x['a']+x['b']-a-b)/2) < w*.5 for x in WN): WN.append(dict(a=a, b=b, m=w*S))
            continue
        sc, h, tp = arc(a, b, w0)
        DR.append(dict(gap=p, w=w, sc=sc, hinge=h, tip=tp))
    # 窗：外框上没有墙的那几段
    dn = cv2.dilate(core, np.ones((int(th*.8)|1,)*2, np.uint8)); e = np.roll(out, -1, 0)-out
    for i in range(len(out)):
        a, v = out[i], e[i]; l = np.linalg.norm(v)
        if l < lo*.6: continue
        u = v/l; nr = np.array([u[1], -u[0]]); nr = nr if cv2.pointPolygonTest(out.astype(np.float32), tuple((a+v/2+nr*th).astype(float)), False) > 0 else -nr; x = np.arange(0, l, 2.); free = np.min([at(dn, a+x[:, None]*u+nr*z) == 0 for z in (th*.2, th*.5)], 0); j = np.flatnonzero(np.diff(np.r_[0, free.astype(int), 0])); pr = np.arange(-th*.5, th*2.2, 1.)
        for s0, s1 in zip(j[::2], j[1::2]):
            p, q = a+u*x[s0], a+u*x[min(s1, len(x)-1)]; w = np.linalg.norm(q-p)
            if w < .4/S or any(np.linalg.norm(np.mean(r['gap'], 0)-(p+q)/2) < max(w, r['w'])*.5 for r in DR) or any(np.linalg.norm((r['a']+r['b']-p-q)/2) < w*.5 for r in WN): continue
            hz = 0 if abs(u[0]) > abs(u[1]) else 1; e1, e2 = (p+nr*th*.5), (q+nr*th*.5); e1[hz], e2[hz] = edge(e1[hz], e1[1-hz], hz, th*1.2), edge(e2[hz], e2[1-hz], hz, th*1.2); p, q = e1-nr*th*.5, e2-nr*th*.5; w = np.linalg.norm(q-p)      # 两头顶到墙，不留缝
            cv = np.array([at(fat, p+(q-p)*np.linspace(.06, .94, 60)[:, None]+nr*z).mean() for z in pr]); ln = pr[cv > .55]; z = (ln.min()+ln.max())/2 if len(ln) else 0; WN.append(dict(a=p+nr*z, b=q+nr*z, m=w*S))
    r2 = lambda q: [int(round(float(q[0]))), int(round(float(q[1])))]; rq = lambda Q: [r2(q) for q in Q]; ok = lambda r: r['sc'] > (.62 if r['w']*S < 1.12 else .95); J = dict(px_cm=round(S*100, 3), thick=round(th, 1), outline=rq(out), walls=[rq(q) for q in R], doors=[dict(gap=rq(r['gap']), hinge=r2(r['hinge']), tip=r2(r['tip'])) for r in DR if ok(r)], openings=[dict(gap=rq(r['gap'])) for r in DR if not ok(r)], windows=[dict(a=r2(x['a']), b=r2(x['b']), sill=1.5 if x['m'] < .75 else 0, top=2.4 if x['m'] < .75 else 2.6, panes=max(1, round(x['m']/.85)), view='card') for x in WN])
    os.makedirs(f'{proj}/work', exist_ok=True); json.dump(J, open(f'{proj}/work/trace.json', 'w')); v = im.copy(); txt = lambda s, c, col: (cv2.putText(v, s, (int(c[0])-14, int(c[1])+8), 0, .7, (255, 255, 255), 5, cv2.LINE_AA), cv2.putText(v, s, (int(c[0])-14, int(c[1])+8), 0, .7, col, 2, cv2.LINE_AA)); size = lambda g: np.ptp(np.array(g), axis=0).max()*S
    for q in J['walls']: cv2.fillPoly(v, [np.int32(q)], (60, 60, 230))
    v = cv2.addWeighted(im, .5, v, .5, 0); cv2.polylines(v, [np.int32(J['outline'])], True, (200, 0, 0), 3)
    for i, q in enumerate(J['walls']): cv2.polylines(v, [np.int32(q)], True, (0, 0, 160), 2); txt(f'w{i}', np.mean(q, 0), (120, 0, 0))
    for i, q in enumerate(J['doors']): cv2.polylines(v, [np.int32(q['gap'])], True, (0, 150, 0), 3); cv2.line(v, q['hinge'], q['tip'], (0, 150, 0), 5, cv2.LINE_AA); cv2.circle(v, q['hinge'], 9, (0, 110, 0), -1); txt('d%d %.2fm' % (i, size(q['gap'])), np.mean(q['gap'], 0), (0, 110, 0))
    for i, q in enumerate(J['openings']): cv2.polylines(v, [np.int32(q['gap'])], True, (200, 0, 200), 3); txt('o%d %.2fm' % (i, size(q['gap'])), np.mean(q['gap'], 0), (160, 0, 160))
    for i, q in enumerate(J['windows']): cv2.line(v, q['a'], q['b'], (230, 140, 0), 8, cv2.LINE_AA); txt('win%d %.2fm' % (i, math.dist(q['a'], q['b'])*S), np.mean([q['a'], q['b']], 0), (170, 80, 0))
    wr(f'{proj}/work/trace.jpg', v, [1, 90]); print(f"墙厚约 {th:.0f} 像素；外框 {len(out)} 个角；墙 {len(R)} 段、门 {len(J['doors'])} 扇、窗 {len(WN)} 段；没有门弧的开口 {len(J['openings'])} 个"); print(f'1 像素 = {S*100:.2f} 厘米，薄墙约 {th*S*100:.0f} 厘米厚（正常 10–20），门洞 {"、".join("%.2f" % (r["w"]*S) for r in DR)} 米（正常 .75–1.0）' if sqft else '没给 --sqft，尺寸是用墙厚 13 厘米猜的')
    u = f'{proj}/unit.json'
    if not os.path.exists(u): json.dump(dict(name=os.path.basename(os.path.abspath(proj)), sqft=sqft or round(cv2.contourArea(out.astype(np.float32))*S*S/.092903), plan='plan.png', eye=1.5, outline=J['outline'], walls=J['walls'], doors=J['doors'], windows=J['windows'], wet=[], furniture=[], downlights=[], stations={}), open(u, 'w', encoding='utf-8'), ensure_ascii=False, indent=1); print('→', u, '（草稿：墙、门、窗有了，对着 trace.jpg 检查；家私、灯、站位还要你补）')

def grid(proj, at):
    im = rd(f'{proj}/plan.png'); H, W = im.shape[:2]; x0, y0, x1, y1 = at or (0, 0, W, H); x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1); k = min(4., 1700/max(x1-x0, y1-y0)); v = cv2.resize(im[y0:y1, x0:x1], None, fx=k, fy=k, interpolation=cv2.INTER_CUBIC); s = next(s for s in (10, 20, 50, 100, 200) if s*k > 62); lay = v.copy()
    for x in range((x0+s-1)//s*s, x1, s): cv2.line(lay, (int((x-x0)*k), 0), (int((x-x0)*k), v.shape[0]), (220, 120, 0), 1)
    for y in range((y0+s-1)//s*s, y1, s): cv2.line(lay, (0, int((y-y0)*k)), (v.shape[1], int((y-y0)*k)), (220, 120, 0), 1)
    v = cv2.addWeighted(v, .55, lay, .45, 0); put = lambda t, p: (cv2.putText(v, t, p, 0, .5, (255, 255, 255), 4, cv2.LINE_AA), cv2.putText(v, t, p, 0, .5, (160, 40, 0), 1, cv2.LINE_AA))
    for x in range((x0+s-1)//s*s, x1, s):
        for q in (14, v.shape[0]//2, v.shape[0]-6): put(str(x), (int((x-x0)*k)+3, q))
    for y in range((y0+s-1)//s*s, y1, s):
        for q in (3, v.shape[1]//2, v.shape[1]-46): put(str(y), (q, int((y-y0)*k)-4))
    os.makedirs(f'{proj}/work', exist_ok=True); wr(f'{proj}/work/grid.jpg', v, [1, 90]); print(f'每格 {s} 像素')

if __name__ == '__main__':
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); a.add_argument('cmd', choices=['new', 'trace', 'grid']); a.add_argument('proj'); a.add_argument('src', nargs='?'); a.add_argument('--crop'); a.add_argument('--at'); a.add_argument('--sqft', type=float); a.add_argument('--hollow', action='store_true'); a.add_argument('--thick', type=float); a = a.parse_args(); four = lambda s: [int(float(x)) for x in s.split(',')] if s else None
    if a.cmd == 'new': new(a.proj, a.src or sys.exit('要给户型图的路径'), four(a.crop))
    elif a.cmd == 'trace': trace(a.proj, a.sqft, a.hollow, a.thick)
    else: grid(a.proj, four(a.at))
