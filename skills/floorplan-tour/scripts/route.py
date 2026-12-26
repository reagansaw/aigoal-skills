"""route.py：route.json（先去哪间、看哪边）→ 每一格相机的位置 work/route.json，加一张俯视检查图 work/route.jpg
  python route.py 项目
route.json 的写法：
  {"start":{"at":"entry","look":0}, "steps":[ {"go":"master","look":12}, {"look":155,"dir":"right"}, {"go":"kitchen","look":280}, {"hold":0.6} ]}
    go＝走去哪个站位，自动找路、不撞墙；look＝到的时候镜头朝哪边（度，0＝户型图上方，90＝右，180＝下，270＝左），不写就朝着走的方向
    只写 look＝站着转身；dir 写 left / right 指定往哪边转，不写就转近的那边；hold＝停几秒
    可以调："speed"（走多快，米/秒，预设 0.95）、"turn"（转多快，度/秒，预设 48）、"quick"（空墙快转几倍，预设 1.7，1＝不要）
自动做的事：走和转叠在一起（不会走一步停一步）、镜头对着空墙时走快一点、一点点手持的晃、撞墙检查。"""
import sys, os, json, math, heapq
import numpy as np, cv2
FPS = 30; R = .04
sm = lambda u: u*u*u*(u*(u*6-15)+10)
def ease(u, r=.22): m = 1/(1-r); return np.where(u < r, u*u/(2*r)*m, np.where(u < 1-r, (u-r/2)*m, 1-(1-u)**2/(2*r)*m))
wrap = lambda a: (a+180) % 360-180
head = lambda d: math.degrees(math.atan2(d[0], d[1])) % 360      # 走的方向 → 朝向

def ground(proj):
    """哪里能走：每一格离最近的墙、家私多远（米）；第二张只算到镜头高度的东西"""
    z = np.load(f'{proj}/work/shell.npz'); P, T = z['P'], z['T']; tg = [str(x) for x in z['tags']]; k = z['kd'][T[:, 0]]; is_ = lambda *n: np.isin(k, [tg.index(x) for x in n if x in tg]); zz = P[T][..., 2]; ob = (zz.max(1) > .12)&(zz.min(1) < 1.85)&~is_('floor', 'ceil', 'city', 'light'); hi = ob&(zz.max(1) > 1.15); fl = is_('floor')&(zz.max(1) > -.02); x0, y1 = P[:, 0].min()-.2, P[:, 1].max()+.2; nx, ny = int((P[:, 0].max()+.2-x0)/R)+1, int((y1-P[:, 1].min()+.2)/R)+1; b = [(i/4, j/4) for i in range(5) for j in range(5-i)]
    def draw(s):
        g = np.zeros((ny, nx), np.uint8)
        for c in range(0, s.sum(), 200000):
            a, q, r = (P[T[s][c:c+200000, i], :2] for i in range(3))
            for u, v in b: p = a+(q-a)*u+(r-a)*v; g[((y1-p[:, 1])/R).astype(int), ((p[:, 0]-x0)/R).astype(int)] = 1
        return g
    far = lambda g: cv2.distanceTransform(np.pad(g.astype(np.uint8), 1), cv2.DIST_L2, 5)[1:-1, 1:-1]*R-R/2; o = draw(ob); f = cv2.morphologyEx(draw(fl), cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8)); return far((o == 0)&(f > 0)), far((draw(hi) == 0)&(f > 0)), o, f, (x0, y1)
def smp(d, o, p): x = np.float32((p[:, 0]-o[0])/R-.5)[None]; y = np.float32((o[1]-p[:, 1])/R-.5)[None]; return cv2.remap(d.astype(np.float32), x, y, 1, borderValue=0)[0]
def path(d, o, a, b, keep=.26):
    """最顺的路：不靠墙，转角是弯的"""
    H, W = d.shape; c = lambda p: (min(max(int((o[1]-p[1])/R), 0), H-1), min(max(int((p[0]-o[0])/R), 0), W-1)); s, e = c(a), c(b); cost = 1+4*np.clip(.62-d, 0, 1)**2/.15; cost[d < keep] = 60; cost[d <= .05] = 1e6; best = np.full((H, W), 1e18); best[s] = 0; prev = {}; q = [(0, s)]; nb = [(i, j, math.hypot(i, j)) for i in range(-2, 3) for j in range(-2, 3) if math.gcd(i, j) == 1]
    while q:
        g, u = heapq.heappop(q)
        if u == e: break
        if g > best[u]: continue
        for i, j, l in nb:
            v = (u[0]+i, u[1]+j)
            if 0 <= v[0] < H and 0 <= v[1] < W:
                n = g+l*max(cost[v], cost[u])
                if n < best[v]: best[v] = n; prev[v] = u; heapq.heappush(q, (n, v))
    L = [e]
    while L[-1] != s: L.append(prev[L[-1]])
    p = np.array([[o[0]+(x+.5)*R, o[1]-(y+.5)*R] for y, x in L[::-1]]); p[0], p[-1] = a, b; p = even(p, .05); gy, gx = np.gradient(cv2.GaussianBlur(d.astype(np.float32), (0, 0), 2))
    for it in range(400):      # 像橡皮筋一样拉顺，太靠墙就推开
        n = p.copy(); n[1:-1] += .45*((p[:-2]+p[2:])/2-p[1:-1]); c_ = smp(d, o, p); f = np.clip(.42-c_, 0, .2)*.12; n[:, 0] += smp(gx, o, p)/R*f; n[:, 1] -= smp(gy, o, p)/R*f; n[0], n[-1] = a, b; p = n if it % 20 else even(n, .05); p[0], p[-1] = a, b
    return even(p, .02)
def even(p, s): L = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]; n = max(2, int(L[-1]/s)+1); t = np.linspace(0, L[-1], n); return np.stack([np.interp(t, L, p[:, i]) for i in (0, 1)], 1)
def blank(proj, S):
    """每站朝每个方向看出去，画面里有多少是家私、窗、远处（不是空墙）"""
    V = json.load(open(f'{proj}/work/views.json', encoding='utf-8')); ob = V['objects']; good = np.array([False]+[t in ('furn', 'city', 'glass', 'card') for _, t, _ in ob]+[False]*2); out = {}
    for a in S:
        z = np.load(f'{proj}/work/view-{a}.npz'); H, W = z['d'].shape; i = z['i'][int(H*.38):int(H*.75):8, ::8, 0].clip(0, len(good)-1); d = z['d'][int(H*.38):int(H*.75):8, ::8]; m = (good[i]|(d > 3.8)).mean(0); n = len(m); k = int(n*50/360)|1; out[a] = np.convolve(np.r_[m, m, m], np.ones(k)/k, 'same')[n:2*n]
    return out

def main(proj):
    J = json.load(open(f'{proj}/route.json', encoding='utf-8')); V = json.load(open(f'{proj}/work/views.json', encoding='utf-8')); S = {a: np.array(p[:2]) for a, p in V['spots'].items()}; eye = list(V['spots'].values())[0][2]; d, de, ob, fl, o = ground(proj); sp, tr = J.get('speed', .95), J.get('turn', 48); st = J['start']; at, yaw = st['at'], float(st.get('look', 0)); ov = J.get('overlap', .9); t = 0.; mv, yw, mk, warn, ways = [], [], [(at, 0.)], [], []
    def turn(dy, T=None):
        nonlocal t, yaw
        if abs(dy) < 1: return
        T = T or max(1.7, abs(dy)/tr+.9); s = max(0, t-ov) if t else 0; yw.append((s, T, dy)); t = s+T; yaw += dy
    for n, x in enumerate(J['steps'], 1):
        if 'go' in x:
            b = x['go']
            if b not in S: sys.exit(f'route.json 第 {n} 步：没有「{b}」这个站位。有：{"、".join(S)}')
            p = path(d, o, S[at], S[b]); L = np.linalg.norm(np.diff(p, axis=0), axis=1).sum(); k = min(len(p)-1, 40); h0, h1 = head(p[k]-p[0]), head(p[-1]-p[-1-k]); dv = wrap(h0-yaw)
            if abs(dv) > 80: turn(dv); print(f'第 {n} 步去 {b} 之前自动加了转身 {dv:.0f} 度')
            lk = x.get('look', h1); T = max(2.2, L/sp+.9); s = max(0, t-ov) if t else 0; dy = wrap(lk-yaw); dy = dy if 'dir' not in x or abs(dy) < 1 else (dy % 360 if x['dir'] == 'right' else dy % 360-360); mv.append((s, T, p)); ways.append(p)
            q = np.linspace(0, 1, 120); e = ease(q); i = (e*(len(p)-1)).astype(int); a_ = p[np.minimum(i+45, len(p)-1)]-p[np.maximum(np.minimum(i, len(p)-46), 0)]; tg = np.unwrap(np.radians([head(v) if np.hypot(*v) > .05 else h1 for v in a_])); tg = np.degrees(tg); li = yaw+dy*sm(np.clip((q-.1)/.82, 0, 1)); tg += round((li[60]-tg[60])/360)*360; g = np.exp(-np.linspace(-2, 2, 31)**2); df = np.clip(tg-li, -50, 50)*x.get('follow', J.get('follow', .5))*sm(np.clip(q/.3, 0, 1))*sm(np.clip((1-q)/.35, 0, 1)); df = np.convolve(np.pad(df, 15, 'edge'), g/g.sum(), 'valid'); yw.append((s, T, li+df-yaw)); yaw += dy; c, ce = smp(d, o, p), smp(de, o, p); bad = np.abs(wrap(li+df-tg))[(q > .2)&(q < .8)].max()
            if ce.min() < .22 or c.min() < .03: warn.append(f'第 {n} 步 {at}→{b}：最窄的地方离墙或门只有 {ce.min()*100:.0f} 厘米、离家私 {c.min()*100:.0f} 厘米')
            if bad > 75: warn.append(f'第 {n} 步 {at}→{b}：有一段镜头跟走的方向差 {bad:.0f} 度，会像横着走')
            mk.append((f'{at}→{b}', s)); at = b; t = s+T
        elif 'look' in x: dy = wrap(x['look']-yaw); dy = dy if 'dir' not in x else (dy % 360 if x['dir'] == 'right' else dy % 360-360); mk.append((f'转到 {x["look"]}', max(0, t-ov))); turn(dy, x.get('sec'))
        elif 'hold' in x: t += x['hold']
        else: sys.exit(f'route.json 第 {n} 步看不懂：{x}')
    end = t+J.get('tail', .9); N = int(end*FPS*2); tt = np.arange(N)/FPS/2; P = np.tile(S[st['at']].astype(float), (N, 1)); Y = np.full(N, float(st.get('look', 0)))
    for s, T, p in mv: e = ease(np.clip((tt-s)/T, 0, 1)); P += np.stack([np.interp(e, np.linspace(0, 1, len(p)), p[:, i]) for i in (0, 1)], 1)-p[0]
    for s, T, dy in yw: u = np.clip((tt-s)/T, 0, 1); Y += dy*sm(u) if np.isscalar(dy) else np.interp(u, np.linspace(0, 1, len(dy)), dy)
    # 空墙快走：画面里没什么可看，就快一点（最快转 115 度/秒、走 1.5 米/秒）
    qk = J.get('quick', 1.7)
    if qk > 1:
        I = blank(proj, S); a = list(S); w = 1/np.stack([np.linalg.norm(P-S[x], axis=1)**2+.15 for x in a], 1); w /= w.sum(1, keepdims=True); sc = np.stack([np.interp((Y+180) % 360, np.arange(len(I[x]))*360/len(I[x]), I[x]) for x in a], 1); sc = (sc*w).sum(1); m = 1+(qk-1)*sm(np.clip((.3-sc)/.22, 0, 1)); vy = np.abs(np.gradient(Y, tt)); vp = np.linalg.norm(np.gradient(P, tt, axis=0), axis=1); m = np.minimum(m, np.minimum(np.maximum(115/np.maximum(vy, 1), 1), np.maximum(1.5/np.maximum(vp, .1), 1))); g = np.exp(-np.linspace(-2.2, 2.2, 61)**2); m = np.convolve(np.pad(m, 30, 'edge'), g/g.sum(), 'valid'); nt = np.r_[0, np.cumsum((1/m[1:]+1/m[:-1])/2*np.diff(tt))]; M = int(nt[-1]*FPS); q = np.arange(M)/FPS; P = np.stack([np.interp(q, nt, P[:, i]) for i in (0, 1)], 1); Y = np.interp(q, nt, Y); mk = [(a_, float(np.interp(s, tt, nt))) for a_, s in mk]; print(f'空墙快走：{tt[-1]:.0f} 秒 → {q[-1]:.0f} 秒'); tt = q
    else: P, Y, tt = P[::2], Y[::2], tt[::2]
    v = np.linalg.norm(np.gradient(P, tt, axis=0), axis=1); w = np.clip(np.convolve(np.pad(v, 15, 'edge'), np.ones(31)/31, 'valid')/.9, 0, 1); ph = np.cumsum(w*1.75/FPS); wb = np.minimum(1, np.minimum(tt, tt[-1]-tt)); hh = J.get('handheld', 1.); pt = J.get('pitch', -6)      # 走路的轻微上下、左右
    Q = np.c_[P, eye+hh*.011*w*np.sin(2*np.pi*ph), Y+hh*(.3*wb*np.sin(tt*.9)+.18*w*np.sin(np.pi*ph)), pt+hh*(.35*wb*np.sin(tt*.7+.4)+.12*w*np.sin(2*np.pi*ph+1)), hh*(.28*wb*np.sin(tt*.55)+.15*w*np.sin(np.pi*ph))]
    json.dump(dict(fps=FPS, R=[[round(float(a), 5) for a in r] for r in Q], marks=[(a, int(s*FPS)) for a, s in mk]), open(f'{proj}/work/route.json', 'w', encoding='utf-8'), ensure_ascii=False)
    c = smp(de, o, P); print(f'{len(Q)} 格，{len(Q)/FPS:.0f} 秒；最快走 {v.max():.2f} 米/秒，最快转 {np.abs(np.gradient(Y, tt)).max():.0f} 度/秒；镜头离墙最近 {c.min()*100:.0f} 厘米'); [print('⚠️', x) for x in warn]
    k = 3; im = np.full(d.shape+(3,), 255, np.uint8); im[fl == 0] = (225, 225, 225); im[ob > 0] = (120, 110, 100); im = cv2.resize(im, None, fx=k, fy=k, interpolation=0); px = lambda p: (int((p[0]-o[0])/R*k), int((o[1]-p[1])/R*k))
    for i in range(len(P)-1): cv2.line(im, px(P[i]), px(P[i+1]), tuple(int(x) for x in cv2.applyColorMap(np.uint8([[i*255//len(P)]]), cv2.COLORMAP_TURBO)[0, 0]), 2, cv2.LINE_AA)
    for i in range(0, len(P), 15): a = np.radians(Y[i]); q = P[i]+np.array([np.sin(a), np.cos(a)])*.28; cv2.line(im, px(P[i]), px(q), (60, 60, 230), 1, cv2.LINE_AA)
    for a, p in S.items(): cv2.circle(im, px(p), 5, (0, 140, 0), -1); cv2.putText(im, a, (px(p)[0]+7, px(p)[1]-5), 0, .5, (0, 90, 0), 1, cv2.LINE_AA)
    cv2.imencode('.jpg', im, [1, 92])[1].tofile(f'{proj}/work/route.jpg')
if __name__ == '__main__':
    if len(sys.argv) < 2: sys.exit(__doc__)
    main(sys.argv[1])
