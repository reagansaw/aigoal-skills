"""heal.py：补图。窗框、窗帘挡住的窗外，照旁边看得到的景一小块一小块接过去（从小图补到大图），不是把旁边整条镜射过来。
只给 photos.py 用，不用自己跑。"""
import math
import numpy as np, cv2
R = 3; OFF = [(y, x) for y in range(-R, R+1) for x in range(-R, R+1)]

def small(I, ok):
    """缩一半，坏点不算进去"""
    w = ok.astype(np.float32); h, W = I.shape[0]//2, I.shape[1]//2; f = lambda z: cv2.resize(z[:h*2, :W*2], (W, h), interpolation=cv2.INTER_AREA); a = f(w); return f(I*w[..., None])/np.maximum(a, 1e-3)[..., None], a > .6
def smooth(I, ok):
    """先随便垫一层：离好点越近越像它"""
    F, w = I*ok[..., None], ok.astype(np.float32); out, got = I.copy(), ok.copy(); s = 1.5
    while not got.all() and s < max(I.shape[:2]):
        b = cv2.GaussianBlur(w, (0, 0), s); q = ~got&(b > .02)
        if q.any(): out[q] = (cv2.GaussianBlur(F, (0, 0), s)[q]/b[q][:, None])
        got |= q; s *= 1.7
    return out
def cost(P, I, ty, tx, sy, sx):
    """每个点周围 7×7 一小块，跟来源那一块差多少"""
    H, W = I.shape[:2]; o = np.empty(len(ty), np.float32); of = np.array([y*W+x for y, x in OFF], np.int64); J = I.reshape(-1, 3)
    for a in range(0, len(ty), 60000):
        t = ty[a:a+60000].astype(np.int64)*W+tx[a:a+60000]; s = sy[a:a+60000].astype(np.int64)*W+sx[a:a+60000]; d = np.zeros(len(t), np.float32)
        for k in of: e = J[t+k]-J[s+k]; d += np.einsum('ij,ij->i', e, e)
        o[a:a+60000] = d
    return o

def heal(I, bad, src, up=48, passes=(4, 3, 2, 1, 1, 1), seed=1, say=False):
    """I＝图（float32 BGR）；bad＝要补的；src＝可以拿来补的；up＝上下最多借多远（点）"""
    I = np.pad(I.astype(np.float32), ((8, 8), (8, 8), (0, 0)), 'edge'); bad = np.pad(bad, 8); src = np.pad(src, 8)&~bad; width = cv2.distanceTransform(bad.astype(np.uint8), cv2.DIST_L2, 3); n = int(np.clip(np.ceil(np.log2(max(np.percentile(width[bad], 90)*2, 2)/3)), 1, 6)); L = [(I, ~bad, src)]; rng = np.random.default_rng(seed); bar = bad&~(cv2.morphologyEx(bad.astype(np.uint8), cv2.MORPH_OPEN, np.ones((127, 127), np.uint8)) > 0); lb = min(n, 4)      # bar＝窗框那种又长又窄的缺口：从两边直接接过去，不从最小的图开始猜
    for _ in range(n): i, ok, s = L[-1]; j, o = small(i, ok); _, s2 = small(i, s); L.append((j, o, s2))
    nn = None
    for lv in range(n, -1, -1):
        J, ok, s = L[lv]; J = J.copy(); H, W = ok.shape; b = ~ok; good = cv2.erode(s.astype(np.uint8), np.ones((2*R+1, 2*R+1), np.uint8), borderValue=0) > 0; good[:R+1] = good[-R-1:] = False; good[:, :R+1] = good[:, -R-1:] = False; gy, gx = np.nonzero(good)
        if len(gy) < 50:
            if lv: continue
            return smooth(L[0][0], L[0][1])[8:-8, 8:-8]
        T = cv2.dilate(b.astype(np.uint8), np.ones((2*R+1, 2*R+1), np.uint8)) > 0; far = np.zeros_like(b)
        if nn is not None and lv < 2: far = b&(cv2.distanceTransform(b.astype(np.uint8), cv2.DIST_L2, 3) > (44, 100)[lv]); T &= ~far; J[far] = cv2.resize(last, (W, H), interpolation=cv2.INTER_CUBIC)[far]      # 深处很少拍得到，用放大的就好
        T[:R+1] = T[-R-1:] = False; T[:, :R+1] = T[:, -R-1:] = False; ty, tx = np.nonzero(T); id_ = np.full((H, W), -1, np.int32); id_[ty, tx] = np.arange(len(ty)); lim = max(3, up >> lv); od = np.argsort(gy, kind='stable'); gy, gx = gy[od], gx[od]; row = np.searchsorted(gy, np.arange(H+1))
        def rand(y):      # 差不多高的地方随便挑一点
            a, c = row[np.clip(y-lim, 0, H)], row[np.clip(y+lim+1, 0, H)]; z = c <= a; k = np.where(z, 0, a+(rng.random(len(y))*np.maximum(c-a, 1)).astype(np.int64)); q = np.searchsorted(row, 0); k = np.minimum(k, len(gy)-1); r = np.where(z, np.clip(np.searchsorted(gy, y), 0, len(gy)-1), k); return gy[r], gx[r]
        ry, rx = rand(ty)
        if nn is None: J[b] = smooth(J, ok)[b]; sy, sx = ry, rx
        else:
            py, px = np.minimum(ty//2, nn.shape[0]-1), np.minimum(tx//2, nn.shape[1]-1); q = nn[py, px]; sy, sx = q[:, 0]*2+ty % 2, q[:, 1]*2+tx % 2; k = (q[:, 0] >= 0)&(sy < H)&(sx < W); k[k] &= good[sy[k], sx[k]]; sy, sx = np.where(k, sy, ry), np.where(k, sx, rx); z = b[ty, tx]; J[ty[z], tx[z]] = J[sy[z], sx[z]] if k.mean() > .5 else smooth(J, ok)[ty[z], tx[z]]
        P = passes[min(n-lv, len(passes)-1)]
        if lv == lb and bar.any():
            q = cv2.resize(bar.astype(np.uint8), (W, H), interpolation=0) > 0; z = q&b; J[z] = smooth(L[lv][0], ok)[z]; _, lab = cv2.distanceTransformWithLabels((~good).astype(np.uint8), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL); at = np.zeros(lab.max()+1, np.int64); g = np.flatnonzero(good.ravel()); at[lab.ravel()[g]] = g; r = at[lab[ty, tx]]; k = q[ty, tx]&(r > 0); sy, sx = np.where(k, r//W, sy), np.where(k, r % W, sx); P = max(P, 4)
        for em in range(P):
            c = cost(None, J, ty, tx, sy, sx)
            def tryit(ny, nx, ok_):
                i = np.flatnonzero(ok_)
                if not len(i): return
                y, x = ny[i], nx[i]; m = (y >= 0)&(y < H)&(x >= 0)&(x < W)&(np.abs(y-ty[i]) <= lim); i, y, x = i[m], y[m], x[m]; m = good[y, x]&((y != sy[i])|(x != sx[i])); i, y, x = i[m], y[m], x[m]
                if not len(i): return
                e = cost(None, J, ty[i], tx[i], y, x); m = e < c[i]; i = i[m]; sy[i], sx[i], c[i] = y[m], x[m], e[m]
            for step in (8, 4, 2, 1):
                for dy, dx in ((0, -step), (0, step), (-step, 0), (step, 0)): y, x = np.clip(ty+dy, 0, H-1), np.clip(tx+dx, 0, W-1); k = id_[y, x]; o = k >= 0; k = np.where(o, k, 0); tryit(sy[k]-(y-ty), sx[k]-(x-tx), o)
            for r in (rand(ty) for _ in range(2 if lv else 1)): tryit(*r, np.ones(len(ty), bool))
            rad = max(8, W//6)
            while rad >= 1 and (lv or rad <= 16): tryit(sy+rng.integers(-min(rad, lim), min(rad, lim)+1, len(sy)), sx+rng.integers(-rad, rad+1, len(sx)), np.ones(len(ty), bool)); rad //= 3
            if lv or em < P-1:      # 大家投票：每一点由盖到它的小块一起决定
                A = np.zeros((H*W, 3), np.float64); B = np.zeros(H*W); wt = np.exp(-c/(np.percentile(c, 60)+1e-3)/1.2)+1e-6; F = J.reshape(-1, 3); t0, s0 = ty.astype(np.int64)*W+tx, sy.astype(np.int64)*W+sx
                for y, x in OFF:
                    k = y*W+x; m = b.reshape(-1)[t0+k]; t = (t0+k)[m]; w = wt[m]; v = F[(s0+k)[m]]; B += np.bincount(t, w, H*W)
                    for h in range(3): A[:, h] += np.bincount(t, w*v[:, h], H*W)
                z = B > 0; F2 = J.reshape(-1, 3); F2[z] = (A[z]/B[z][:, None]).astype(np.float32); J = F2.reshape(H, W, 3)
            else: z = b[ty, tx]; J[ty[z], tx[z]] = J[sy[z], sx[z]]      # 最后一次直接拿真的那一点，才不会糊
        nn = np.full((H, W, 2), -1, np.int32); nn[ty, tx, 0], nn[ty, tx, 1] = sy, sx; last = J
        if say: print('  补图', J.shape[:2], len(ty), '点', round(float(np.sqrt(np.median(c)/147)), 1), flush=True)
    return J[8:-8, 8:-8]

def lamps(I, ok, sky=6.):
    """天空里亮亮的点和线＝屋里的灯倒映在玻璃上。暖色的灯在蓝天上，看红色最明显 → 两种都找"""
    return spots(I.max(-1).astype(np.float32), ok, sky)|spots(I[..., 2].astype(np.float32), ok, sky)
def spots(V, ok, sky):
    """天空里亮亮的点和线＝屋里的灯倒映在玻璃上。只认「四周都是平滑天空」的，楼的灯不会被抓"""
    g = cv2.GaussianBlur(V, (0, 0), .8); K = lambda r: cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2*r+1, 2*r+1)); t = g-cv2.morphologyEx(g, cv2.MORPH_OPEN, K(17)); n, lb, st, _ = cv2.connectedComponentsWithStats(cv2.dilate(((t > 7)&ok).astype(np.uint8), K(3))); out = np.zeros(V.shape, bool); H, W = V.shape
    for i in range(1, n):
        x, y, w, h, a = st[i]
        if a > 40000: continue
        p = 22; y0, y1, x0, x1 = max(0, y-p), min(H, y+h+p), max(0, x-p), min(W, x+w+p); c = (lb[y0:y1, x0:x1] == i).astype(np.uint8); ring = (cv2.dilate(c, K(13)) > 0)&(cv2.dilate(c, K(4)) == 0)&ok[y0:y1, x0:x1]; v = V[y0:y1, x0:x1]
        if ring.sum() < 60: continue
        yy, xx = np.nonzero(ring); A = np.c_[yy, xx, np.ones(len(yy))]; r = v[ring]; q = np.linalg.lstsq(A, r, rcond=None)[0]; e = np.abs(r-A@q)
        yy, xx = np.nonzero(lb[y0:y1, x0:x1] == i); ev = np.linalg.eigvalsh(np.cov(np.c_[yy, xx].T.astype(float))+np.eye(2)*.1) if len(yy) > 8 else np.ones(2); line = ev[1] > 12*ev[0] and a < 16*max(w, h)      # 又直又细的一条＝灯槽的倒影，云不会这样
        if np.percentile(e, 90) < (sky*2.4 if line else sky): out[y0:y1, x0:x1] |= cv2.dilate(c, K(4)) > 0
    return out

def eaves(J, ok, y0, H, W):
    """窗外上面有阳台天花的话：窗帘、窗框后面那一段照同一条直线接下去，不然天花会缺一角"""
    h, w = ok.shape; az = (np.arange(w)-w/2+.5)*2*np.pi/W; el = (H/2-(np.arange(h)+y0)-.5)/H*np.pi; V = cv2.GaussianBlur(J, (0, 0), 1.5).max(-1); k = 14; lim = int(np.clip((el > math.radians(2)).sum(), 0, h)); X, Y = [], []
    if lim < 3*k: return J, ok
    cs = np.cumsum(np.vstack([np.zeros((1, w), np.float32), V[:lim]]), 0); cn = np.cumsum(np.vstack([np.zeros((1, w), np.float32), ok[:lim].astype(np.float32)]), 0); i = np.arange(k, lim-k); up, dn = (cs[i]-cs[i-k])/k, (cs[i+k]-cs[i])/k; full = (cn[i+k]-cn[i-k]) >= 2*k-1; d = np.where(full, dn-up, -1); j = d.argmax(0); x = np.flatnonzero(d.max(0) > 38)      # 上暗下亮的一条边
    if len(x) < .12*max(ok[:lim].any(0).sum(), 1) or len(x) < 60: return J, ok
    t = np.tan(el[i[j[x]]]); q = np.ones(len(x), bool); A = np.c_[np.cos(az[x]), np.sin(az[x])]
    for _ in range(8): c = np.linalg.lstsq(A[q], t[q], rcond=None)[0]; r = np.abs(A@c-t); q = r < max(.012, 2.5*np.median(r[q]))
    if q.mean() < .5: return J, ok
    e = np.arctan(np.clip(np.cos(az)*c[0]+np.sin(az)*c[1], 0, None)); a = np.clip((el[:, None]-e[None])/(np.pi/H)+.5, 0, 1); a[:, e < math.radians(2)] = 0; top = a >= .5; s = 4; sm = lambda z, i=cv2.INTER_AREA: cv2.resize(z, (w//s, h//s), interpolation=i); g = sm((ok&top&(cv2.erode(top.astype(np.uint8), np.ones((9, 9))) > 0)).astype(np.float32)) > .9
    if g.sum() < 200: return J, ok
    f = cv2.resize(cv2.GaussianBlur(smooth(sm(J), g), (0, 0), 6), (w, h), interpolation=cv2.INTER_CUBIC); f += cv2.GaussianBlur(np.random.default_rng(2).normal(0, 1, (h, w)).astype(np.float32), (0, 0), .8)[..., None]*2.2; n = ~ok; J = J.copy(); b = smooth(sm(J), sm((ok&~top).astype(np.float32)) > .9); b = cv2.resize(b, (w, h), interpolation=cv2.INTER_CUBIC); z = n&(a > 0)&(a < 1); J[n&top] = f[n&top]; J[z] = f[z]*a[z][:, None]+b[z]*(1-a[z][:, None]); print('窗外的阳台天花照直线接好了', flush=True); return J, ok|top
