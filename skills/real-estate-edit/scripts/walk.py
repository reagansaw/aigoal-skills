"""走进照片里。一张平的房间照片，照地平线、墙脚线、天花线搭回一个盒子，镜头就真的可以往里面走：近的地砖、沙发动得快，远的墙动得慢。给 furnish.py、film.py 用。
单位：镜头到最远那个墙脚 = 1。u、v 是画面上的位置（画面宽的几分之几，从中线、地平线算起，往右往下是正）。镜头在哪里 = (往右, 往下, 往前, 镜头放大)。"""
import functools
import math

import cv2 as cv
import numpy as np

smooth = lambda x: np.clip(x, 0, 1) ** 2 * (3 - 2 * np.clip(x, 0, 1))
disk = lambda n: cv.getStructuringElement(cv.MORPH_ELLIPSE, (n, n))
STEP = 4                                                                     # 每隔几点算一条视线，中间的拉直线


# ---------- 房间的形状 ----------
class Space:
    """room = {"eye": 地平线在画面多高, "floor": [[x, y], …] 墙脚线从左到右, "ceil": 天花跟墙接的那条线, "beam": 低天花走到哪里就没有了}。都是占画面几成；后面两样可以不写。"""

    def __init__(s, W, H, room):
        s.W, s.H, s.eye = W, H, float(room.get("eye", .5))
        P = np.array(sorted(map(list, room["floor"])), np.float64)
        v = np.maximum(s.v(P[:, 1]), .03)
        s.low, s.floor = float(v.min()), P                                   # low = 镜头离地多高
        z = s.low / v
        s.wall = np.stack([(P[:, 0] - .5) * z, z], 1)                         # 从上面往下看，墙脚在哪里
        s.high = s.beam = None
        if room.get("ceil"):
            C = np.array(room["ceil"], np.float64)
            s.high = max(.03, float(np.median(-s.v(C[:, 1]) * upright(s.wall, 0., 0., C[:, 0] - .5))))
        if room.get("beam") and s.high:
            B = np.array(sorted(map(list, room["beam"])), np.float64)
            z = s.high / np.maximum(-s.v(B[:, 1]), .03)
            s.beam = np.stack([(B[:, 0] - .5) * z, z], 1)

    def v(s, y):
        return (np.asarray(y, np.float64) - s.eye) * s.H / s.W

    def foot_at(s, x):
        """这一栏的墙脚在画面多高。"""
        return np.interp(x, s.floor[:, 0], s.floor[:, 1])

    def rays(s, c):
        """画面上每隔几点一条视线。"""
        x, y = np.meshgrid(np.arange(0, s.W + STEP, STEP, dtype=np.float64), np.arange(0, s.H + STEP, STEP, dtype=np.float64))
        z = c[3] if len(c) > 3 else 1.
        return (x - s.W / 2) / z / s.W, ((y - s.H / 2) / z + s.H / 2 - s.eye * s.H) / s.W

    def shell(s, u, v, c):
        """空的房间：几远碰到地、墙、天花。"""
        a, b, d = c[:3]
        t = upright(s.wall, a, d, u)
        t = np.minimum(t, level(s.low - b, v))
        if s.high:
            up = level(s.high + b, -v)
            if s.beam is None:
                return np.minimum(t, up)
            q = upright(s.beam, a, d, u, True, 0.)                              # 低天花只到横梁那里；横梁以上当作一面直的
            on = a + u * q <= s.beam[-1, 0]
            t = np.where(on, np.where(-(b + v * q) >= s.high, q, np.minimum(t, up)), t)
        return t

    def body(s, q, u, v, c):
        """一件站着的家具：正面是直的，上面是平的（top = 有多高 ÷ 镜头离地多高），再后面最多到墙。"""
        a, b, d = c[:3]
        t = upright(q["foot"], a, d, u, True, .02 if q.get("top") else 1.)        # 镜头已经过了它前面那条边：人在它上面飞，只看到它的顶
        if q.get("top"):
            Y = s.low * (1 - q["top"])
            wall = np.maximum(upright(s.wall, a, d, u) * .985, t)
            t = np.where(b + v * t >= Y, t, np.clip(level(Y - b, v), t, wall))
        return t

    def back(s, t, u, v, c):
        """碰到的那一点，在原来那张照片的哪里（像素）。"""
        a, b, d = c[:3]
        z = d + t
        return (((a + u * t) / z + .5) * s.W).astype(np.float32), ((b + v * t) / z * s.W + s.eye * s.H).astype(np.float32)


def level(h, v):
    """平的面（地、天花、桌面）：几远碰到。"""
    return np.where(v > 1e-6, h / np.maximum(v, 1e-6), np.inf)


def upright(L, a, d, u, flat=False, miss=1.):
    """直立的折线（墙、家具的正面）：从 (a, d) 往 u 看过去，几远碰到，碰不到就是 miss。两头接出去：墙照原来的方向，家具（flat）平着接。"""
    u = np.asarray(u, np.float64)
    if flat or len(L) < 2:
        L = np.concatenate([[[L[0][0] - 40, L[0][1]]], L, [[L[-1][0] + 40, L[-1][1]]]])
    best, n = np.full(u.shape, np.inf), len(L) - 1
    for i in range(n):
        (xa, za), (xb, zb) = L[i], L[i + 1]
        q = u * (zb - za) - (xb - xa)
        k = (xa - a - u * (za - d)) / np.where(np.abs(q) < 1e-9, 1e-9, q)
        t = za - d + k * (zb - za)
        ok = (t > 1e-3) & ((k >= -1e-6) | (i == 0 and not flat)) & ((k <= 1 + 1e-6) | (i == n - 1 and not flat))
        best = np.where(ok & (t < best), t, best)
    return np.where(np.isfinite(best), best, miss)


def wide(x, y, box):
    """小格的位置表 → box 里面每一点。"""
    x0, y0, x1, y1 = box
    M = np.float32([[STEP, 0, -x0], [0, STEP, -y0]])
    return [cv.warpAffine(q, M, (x1 - x0, y1 - y0), flags=cv.INTER_LINEAR, borderMode=cv.BORDER_REPLICATE) for q in (x, y)]


# ---------- 镜头怎样走 ----------
WAYS = {"in": (.16, 0, 1), "right": (.46, 0, .9), "left": (-.46, 0, .9), "up": (.10, -.34, .9), "down": (.10, .22, .9), "out": (.16, 0, -1)}      # (往右, 往下, 往前)，照往前的几成


class Path:
    """镜头第几秒在哪里。way = in 往里走、left / right 一边走一边往左 / 右、up 一边走一边升高、down 一边走一边放低、out 从里面退出来。
    power：走多远，1 = 平常。sec = 这个镜头几秒。rush = (头, 尾) 要不要冲：接推进来、飞出去的转场，头尾就走快一点。
    往旁边走多远，一定比往前走的少一半：这样怎样走都不会走出照片的边。"""

    def __init__(s, sec, way="in", power=1., rush=(0, 0)):
        x, y, z = WAYS[way]
        s.sec, s.go = sec, min(.38, .115 * (sec + .11 + .38 * rush[0] + .40 * rush[1])) * power        # 参考片中间最慢的时候，一秒也走掉画面宽的 .15–.30。走少过这样，看起来就是停住
        s.d = np.array([x, y, abs(z)], np.float64) * s.go
        s.back, s.rush = z < 0, rush
        t = np.linspace(0, sec, 241)
        v = np.ones(241) + 2.6 * rush[0] * np.exp(-(t / .16) ** 1.3) + 3.4 * rush[1] * np.exp(-((sec - t) / .13) ** 1.3)
        v += .25 * np.exp(-(t / .5) ** 2)                                      # 一开始快一点点，后面一直一样快，不会越走越慢
        k = np.concatenate([[0], np.cumsum((v[1:] + v[:-1]) / 2)])
        s.t, s.k = t, k / k[-1]

    def near(s, things):
        """会撞到东西就走少一点。things = [(中间在左右哪里, 半边多宽, 多远, 矮不矮), …]，左右和宽是占画面几成（中线 = 0）。
        矮的（沙发、茶几、床）从它上面飞过去；别的，要嘛还没有变得太大，要嘛已经从旁边出了画面。"""
        def ok(k):
            for x, w, z, low in things:
                for j in range(1, 25):
                    a, _, d = s.d * k * j / 24
                    left = z - d
                    if low or left > .03 * z and abs(x * z - a) / left - w * z / left > .5:
                        break                                                # 飞过去，或者已经出了画面：后面不用管
                    if left < z / 2.7:
                        return False
            return True
        k = next((k for k in np.linspace(1, .1, 46) if ok(k)), .1)
        s.go, s.d = s.go * k, s.d * k

    def at(s, t):
        k = float(np.interp(t, s.t, s.k))
        return np.array([*(s.d * (1 - k if s.back else k)), 1.])

    def seen(s, t, z=.62, room=None):
        """站在 z 那么远的东西，这一刻比一开始大多少、往旁边挪了多少：给字跟着走用（3×3，像素要自己乘）。"""
        a, b, d, _ = s.at(t)
        return z / max(.05, z - d), -a / max(.05, z - d), -b / max(.05, z - d)


# ---------- 把看不到的地方补起来 ----------
def spread(im, m):
    """m 以外的地方，用 m 里面的颜色一层一层铺出去：近的清楚，远的糊。"""
    P, Q = [im.astype(np.float32) * m[..., None]], [m.astype(np.float32)]
    while min(Q[-1].shape) > 3 and len(P) < 11:
        P.append(cv.pyrDown(P[-1]))
        Q.append(cv.pyrDown(Q[-1]))
    o = P[-1] / np.maximum(Q[-1], 1e-4)[..., None]
    for p, q in zip(P[-2::-1], Q[-2::-1]):
        o = p + cv.pyrUp(o, dstsize=q.shape[::-1]) * (1 - np.clip(q, 0, 1)[..., None])
    return o


def clone(ims, have, want):
    """给东西挡住的那一块（want），拿旁边看得到的（have）花纹整块搬过来，一次搬不完就搬几次：地毯的线、布的纹才接得下去。
    ims = 同一个地方的几张（白天、天黑），从第一张找搬哪里，全部照搬。回传补好的图（float）。"""
    z, (h, w), dice = 4, have.shape, np.random.default_rng(1)
    hh, ww = h // z, w // z
    small = lambda x: cv.resize(x.astype(np.float32), (ww, hh), interpolation=cv.INTER_AREA)
    some = lambda m, n: (lambda y, x: (y, x) if len(y) <= n else (lambda i: (y[i], x[i]))(np.sort(dice.choice(len(y), n, False))))(*np.nonzero(m))
    have, want = have.astype(np.uint8), want.astype(np.uint8)
    o = [spread(im, have.astype(np.float32)) for im in ims]
    D = np.array([(0, x) for x in range(-150, 151, 3) if abs(x) > 6] + [(round(r * math.sin(a)), round(r * math.cos(a))) for r in (8, 14, 22, 32, 44, 60) for a in np.radians(range(0, 360, 20))])        # 横着搬最常对（沙发、地毯的线多半是横的），其余四面八方
    for _ in range(7):
        V, N, I = small(have) > .95, small(want) > .05, small(o[0])
        R = (cv.dilate(N.astype(np.uint8), disk(9)) > 0) & V                   # 洞边上看得到的那一圈：搬过来以后，这一圈要对得上
        if N.sum() < 8 or R.sum() < 12:
            break
        (ry, rx), (ny, nx) = some(R, 1200), some(N, 600)
        def at(y, x):
            Y, X = y[None] + D[:, :1], x[None] + D[:, 1:]
            ok = (Y >= 0) & (Y < hh) & (X >= 0) & (X < ww)
            Y, X = Y.clip(0, hh - 1), X.clip(0, ww - 1)
            return Y, X, ok & V[Y, X]
        Y, X, ok = at(ry, rx)
        n, q = np.maximum(ok.sum(1), 1), (I[Y, X] - I[ry, rx][None]) * ok[..., None]
        off, full = q.sum(1) / n[:, None], at(ny, nx)[2].mean(1)              # off = 整块亮一点、暗一点：没关系，下面会调
        e = (np.abs(q - off[:, None]) * ok[..., None]).sum((1, 2)) / n / 3 + .3 * np.abs(off).mean(-1) + 45 * (1 - full) + .05 * np.hypot(*D.T)
        e[(full < .12) | (n < 12)] = 1e9
        if e.min() > 1e8:
            break
        sy, sx = (int(q) * z for q in D[e.argmin()])
        ys, xs = some((cv.dilate(want, disk(25)) > 0) & (have > 0), 6000)         # 再一点一点对准：沙发的那条线不能错开
        best = 1e9, 0, 0
        for ay in range(-3, 4):
            for ax in range(-3, 4):
                Y, X = ys + sy + ay, xs + sx + ax
                ok = (Y >= 0) & (Y < h) & (X >= 0) & (X < w)
                ok[ok] = have[Y[ok], X[ok]] > 0
                if ok.sum() > 40:
                    q = o[0][Y[ok], X[ok]] - o[0][ys[ok], xs[ok]]
                    best = min(best, (float(np.abs(q - q.mean(0)).mean()), ax, ay))
        M = np.float32([[1, 0, -sx - best[1]], [0, 1, -sy - best[2]]])
        there = cv.warpAffine(have, M, (w, h))
        got = there & cv.dilate(want, disk(3))
        if not got.any():
            break
        edge = there & have & cv.dilate(got, disk(13))                       # 接口两边都看得到的那一圈：差多少颜色，慢慢铺进去，就看不到边
        k = (cv.GaussianBlur((got | want).astype(np.float32), (0, 0), 1.5) * got)[..., None]        # 跟真的那边接的地方柔一点；跟还没补的那边不要混，下一次才搬得干净
        for q in range(len(o)):
            move = cv.warpAffine(o[q], M, (w, h), borderMode=cv.BORDER_REFLECT_101)
            if edge.sum() > 60:
                move = move + spread(o[q] - move, edge.astype(np.float32))
            o[q] = o[q] * (1 - k) + move * k
        have, want = have | got, want & (1 - got)
    return o


def crisp(m, full, plate, r=9):
    """分件图的边会差几个像素，细的椅脚会断。贴着边的那一圈，照「像家具，还是像后面的墙和地」重新算透明度；颜色太像就照分件图。m 0/1。"""
    k, x = m.astype(np.uint8), full.astype(np.float32) - plate
    d = np.sqrt((x * x).sum(-1))
    near = cv.dilate(np.where(k > 0, d, 0).astype(np.float32), disk(2 * r + 1))
    thin = (k > 0) & (near > 60) & (d > .72 * near)                          # 椅脚、灯杆：旁边最不像地板的那几点，一定是它
    core = cv.erode(k, disk(2 * r + 1), borderValue=1)
    core = core if core.sum() > .25 * k.sum() else cv.erode(k, disk(3), borderValue=1)
    core = (core if core.sum() > .12 * k.sum() else k) | thin.astype(np.uint8)
    fg = spread(full, core.astype(np.float32))
    q = fg - plate
    n = (q * q).sum(-1)
    sure = np.clip((np.sqrt(n) - 22) / 34, 0, 1)
    a = np.clip((x * q).sum(-1) / np.maximum(n, 1), 0, 1)
    a = np.clip((a - .16) / .68, 0, 1)                                       # 淡淡的影子不算家具
    a = cv.GaussianBlur(a * sure + cv.GaussianBlur(k.astype(np.float32), (0, 0), 1.6) * np.clip((d - 3) / 12, 0, 1) * (1 - sure), (0, 0), .7)      # 跟后面一模一样的那几点，当作后面的
    a[(core > 0) & ~thin] = 1
    a[cv.dilate(k, disk(r)) == 0] = 0
    return a


# ---------- 猜房间的形状 ----------
def lines(im):
    """照片里直的线（小图上的像素）和小图。"""
    g = cv.cvtColor(cv.resize(im, (540, round(540 * im.shape[0] / im.shape[1])), interpolation=cv.INTER_AREA), cv.COLOR_BGR2GRAY)
    q = cv.createLineSegmentDetector().detect(g)[0]
    q = np.zeros((0, 4)) if q is None else q.reshape(-1, 4).astype(np.float64)
    n = np.hypot(q[:, 2] - q[:, 0], q[:, 3] - q[:, 1])
    return np.concatenate([q, n[:, None]], 1)[n > 26], g


def eye_of(im):
    """地平线在画面多高，还有墙上的线都指向哪几点（x，画面宽的几分之几）。往里面走的线（墙脚、天花、柜子）会指向同一点，那一点就在地平线上。"""
    q, g = lines(im)
    h, w = g.shape
    a = (np.degrees(np.arctan2(q[:, 3] - q[:, 1], q[:, 2] - q[:, 0])) + 90) % 180 - 90
    q = q[(np.abs(a) > 3) & (np.abs(a) < 72)]
    if len(q) < 6:
        return .5, [.5]
    L = np.cross(np.c_[q[:, :2], np.ones(len(q))], np.c_[q[:, 2:4], np.ones(len(q))])
    mid, wt = (q[:, :2] + q[:, 2:4]) / 2, np.minimum(q[:, 4], 160)
    y, got, at = np.arange(.34, .68, .01) * h, [], []
    for yy in y:                                                             # 这一高度上，哪一点最多线指过来；找两点（两面墙）
        x = -(L[:, 1] * yy + L[:, 2]) / np.where(np.abs(L[:, 0]) < 1e-6, 1e-6, L[:, 0])
        d, ok, s, c = np.maximum(60., np.abs(x - mid[:, 0])), np.abs(x) < 6 * w, 0., []
        while ok.any() and len(c) < 3:
            v = [(wt[ok] * np.exp(-((x[ok] - z) / (.05 * d[ok])) ** 2)).sum() for z in x[ok]]
            z = x[ok][int(np.argmax(v))]
            s += max(v) if len(c) < 2 else 0
            c.append(float(z / w))
            ok &= np.abs(x - z) > .12 * d
        got.append(s)
        at.append(c)
    i = int(np.convolve(np.pad(got, 2, "edge"), [.1, .2, .4, .2, .1], "valid").argmax())
    return float(y[i] / h), at[i] or [.5]


def guess(im):
    """空的房间 → {"eye": …, "floor": …}。墙脚线一定指向地平线上那几点；挑「上下颜色差最多、下面又像地板」的那一条。只是猜，看一眼图上画的线再用。"""
    eye, far = eye_of(im)
    W, H = 180, round(180 * im.shape[0] / im.shape[1])
    s = cv.cvtColor(cv.GaussianBlur(cv.resize(im, (W, H), interpolation=cv.INTER_AREA), (0, 0), .8).astype(np.float32) / 255, cv.COLOR_BGR2LAB)
    k = 5
    c = np.concatenate([np.zeros((1, W, 3), np.float32), np.cumsum(s, 0)])
    row = np.arange(H)
    up, dn = (c[row] - c[np.maximum(row - k, 0)]) / k, (c[np.minimum(row + k, H)] - c[row]) / k
    base = s[round(.90 * H):].reshape(-1, 3)
    like = lambda q: np.exp(-(np.linalg.norm((q - np.median(base, 0)) * np.float32([.6, 1, 1]), axis=-1) / 22) ** 2)      # 像不像最下面那片地板
    E = np.clip(np.linalg.norm(up - dn, axis=-1) / 24, 0, 1) * (.35 + .65 * like(dn)) + .30 * (like(dn) - like(up))
    E[:round((eye + .03) * H)], E[H - k:] = -.5, -.2
    E = cv.GaussianBlur(E, (0, 0), 1.2)
    x, e, best = (np.arange(W) + .5) / W, eye * H, (-9., None)

    def score(Y):                                                            # Y：很多条线 × 每一栏在第几行
        i = np.clip(np.rint(Y), 0, H - 1).astype(int)
        return np.where((Y > e) & (Y < H + 2), E[i, np.arange(W)], -.3).mean(1)
    ys = np.arange(eye + .05, .95, .008) * H
    v = score(np.repeat(ys[:, None], W, 1)) + .02
    best = max(best, (float(v.max()), [[0, ys[v.argmax()]], [1, ys[v.argmax()]]]), key=lambda q: q[0])
    right, left = [z for z in far if z > .55] + [60.], [z for z in far if z < .45] + [-60.]
    for xc in np.arange(.02, 1., .02):                                       # 一个墙角：左边那段指向右边那一点，右边那段指向左边那一点
        for r in right:
            for l in left:
                if r > 50 and l < -50 or r < xc + .1 or l > xc - .1:
                    continue
                t = np.where(x < xc, (r - x) / (r - xc), (x - l) / (xc - l))
                v = score(e + (ys[:, None] - e) * t[None])
                if v.max() > best[0]:
                    y = ys[v.argmax()]
                    best = float(v.max()), [[0, e + (y - e) * (r / (r - xc))], [xc, y], [1, e + (y - e) * ((1 - l) / (xc - l))]]
    for z in [z for z in far if .05 < z < .95]:                              # 正面看过去：左墙、对面那道墙、右墙
        for a in np.arange(-.02, z - .06, .03):
            for b in np.arange(z + .08, 1.04, .03):
                t = np.where(x < a, (z - x) / (z - a), np.where(x > b, (x - z) / (b - z), 1.))
                v = score(e + (ys[:, None] - e) * t[None]) - .015
                if v.max() > best[0]:
                    y = ys[v.argmax()]
                    best = float(v.max()), ([[0, e + (y - e) * z / (z - a)]] if a > 0 else []) + [[max(a, 0), y], [min(b, 1), y]] + ([[1, e + (y - e) * (1 - z) / (b - z)]] if b < 1 else [])
    return {"eye": round(eye, 3), "floor": [[round(float(a), 3), round(float(min(b / H, 1.6)), 3)] for a, b in best[1]]}


def draw(im, room):
    """把猜的（或写的）线画在图上，看对不对。"""
    h, w = im.shape[:2]
    cv.line(im, (0, round(room["eye"] * h)), (w, round(room["eye"] * h)), (255, 120, 0), 3, cv.LINE_AA)
    cv.putText(im, "eye", (w - 110, round(room["eye"] * h) - 10), 0, 1.2, (255, 120, 0), 3, cv.LINE_AA)
    for k, c in (("floor", (60, 255, 60)), ("ceil", (255, 80, 255)), ("beam", (0, 220, 255))):
        if room.get(k):
            P = np.int32(np.round(np.array(sorted(map(list, room[k])), np.float64) * [w, h]))
            cv.polylines(im, [P], False, (0, 0, 0), 9, cv.LINE_AA)
            cv.polylines(im, [P], False, c, 5, cv.LINE_AA)
            cv.putText(im, k, (int(P[0][0]) + 14, int(P[0][1]) - 14), 0, 1.2, c, 3, cv.LINE_AA)
    return im
