"""接点和重击：上一个镜头加速冲出去、下一个镜头顺着同一个方向慢慢停稳；跟着鼓点震一下，带一点 glitch。给 film.py 用。
数字全部是参考片一格一格量出来的（references/cuts.md）。画面都是 OpenCV 的 BGR uint8。
「走多远」用同一把尺：1 = 一个画面宽。推近、转动除以 K 就换成大小和弧度。"""
import functools
import math

import cv2 as cv
import numpy as np

from motion import FAR_IN, FAR_OUT, T_IN, T_OUT

K = math.sqrt((9 ** 2 + 16 ** 2) / 12) / 9                 # 竖屏：放大 e 倍 = 走 0.59 个画面宽
MIRROR = dict(flags=cv.INTER_LINEAR, borderMode=cv.BORDER_REFLECT_101)
# 画面往哪里动：(放大, 转, 右, 下)。两个镜头用同一个方向，看起来就是同一支镜头走过去。
WAY = {"push": (1, 0, 0, 0), "pull": (-1, 0, 0, 0), "whip_l": (.12, 0, -1, 0), "whip_r": (.12, 0, 1, 0), "whip_u": (.12, 0, 0, -1), "whip_d": (.12, 0, 0, 1),
       "roll": (.45, .8, 0, 0), "roll_l": (.45, -.8, 0, 0), "bank_l": (.35, -.35, -.75, 0), "bank_r": (.35, .35, .75, 0)}
ALIAS = {"dive": "push", "spin": "roll", "bulge": "push", "smash": "slam"}
STILL = ("cut", "flash", "wipe", "join", "slam", "appear", "vanish", "swap", "pillar")            # 这几种没有「冲出去」：硬切、过亮、直边扫过、看不见的接、重击、人闪现、人闪走、人不动换地方、柱子扫过
SLAM = np.cumsum([0, .023, .054, .093, .104, .073, .035, .007, 0]) / .389             # 重击前的推近：先慢、中间快、再收
# 重击之后画面上下怎么晃（每 1/30 秒，单位：画面宽）
SHAKE = np.array([0, -.030, .060, .085, .110, .118, .111, .087, .058, .033, .015, .002, -.003, -.004, .001, .004, 0])


def name_of(kind):
    return ALIAS.get(kind, kind)


def far(side, t, amp=1.):
    """离刀口 t 秒的时候，还差多少路。side = out：刀前；in：刀后。"""
    return amp * (FAR_OUT * math.exp(-t / T_OUT) if side == "out" else FAR_IN * math.exp(-t / T_IN))


def sim(v, W, H, at=(.5, .5)):
    """(放大, 转, 右, 下) → 3×3。"""
    z, r = math.exp(v[0] / K), v[1] / K
    c, s, x, y = math.cos(r) * z, math.sin(r) * z, at[0] * W, at[1] * H
    return np.array([[c, -s, x + v[2] * W - c * x + s * y], [s, c, y + v[3] * W - s * x - c * y], [0, 0, 1]], np.float64)


def _part(R, f):
    """只走 R 这一步的 f 倍（f = 0.5 就是走一半）。"""
    a, b = complex(R[0, 0], R[1, 0]), complex(R[0, 2], R[1, 2])
    p = complex(math.exp(f * math.log(abs(a))) * math.cos(f * math.atan2(a.imag, a.real)), math.exp(f * math.log(abs(a))) * math.sin(f * math.atan2(a.imag, a.real)))
    q = b * f if abs(a - 1) < 1e-6 else b * (p - 1) / (a - 1)
    return np.array([[p.real, -p.imag, q.real], [p.imag, p.real, q.imag], [0, 0, 1]], np.float64)


def rays(im, A):
    """把画面照 A 放好；缩小了露出来的那一圈，从边上往外拉成一条条光，像真的往前冲。用镜像补的话，会看到万花筒。"""
    H, W = im.shape[:2]
    I = np.linalg.inv(A).astype(np.float32)
    q = cv.perspectiveTransform(np.array([[[0, 0]], [[W, 0]], [[W, H]], [[0, H]]], np.float32), I)[:, 0]
    if q.min() >= -1 and q[:, 0].max() <= W + 1 and q[:, 1].max() <= H + 1:
        return cv.warpPerspective(im, A, (W, H), **MIRROR)
    x, y = np.arange(W, dtype=np.float32)[None], np.arange(H, dtype=np.float32)[:, None]
    u, v = (I[0, 0] * x + I[0, 1] * y + I[0, 2]) / W - .5, (I[1, 0] * x + I[1, 1] * y + I[1, 2]) / H - .5
    r = np.maximum(np.maximum(np.abs(u), np.abs(v)), 1e-3) / .4975
    k = np.minimum(1, 1 / r)
    X, Y = (u * k + .5) * W, (v * k + .5) * H
    out = cv.remap(im, X, Y, cv.INTER_LINEAR, borderMode=cv.BORDER_REPLICATE)
    far = cv.GaussianBlur(cv.resize(im, (W // 8, H // 8), interpolation=cv.INTER_AREA), (0, 0), W / 8 * .04)     # 越外面越糊：不然窗框、墙线在边上会折一下
    far = cv.remap(far, X / 8 - .5, Y / 8 - .5, cv.INTER_LINEAR, borderMode=cv.BORDER_REPLICATE)
    w = np.clip((r - 1) / .09, 0, 1)
    w = (w * w * (3 - 2 * w)).astype(np.float32)[..., None]
    y = out.astype(np.float32)
    y += (far.astype(np.float32) - y) * w
    return y if im.dtype == np.float32 else np.clip(y + .5, 0, 255).astype(im.dtype)


def move(im, v0, v1, at=(.5, .5), shutter=.55, ray=False):
    """快门打开时在 v0、下一格在 v1：把这段路连续地抹开。画面外面用镜像补，没有黑边；ray = True 改成往外拉的光。"""
    H, W = im.shape[:2]
    v0, v1 = np.asarray(v0, np.float64), np.asarray(v1, np.float64)
    v1 = v0 + (v1 - v0) * shutter
    A, B = sim(v0, W, H, at), sim(v1, W, H, at)
    q = np.array([[[0, 0]], [[W, 0]], [[W, H]], [[0, H]]], np.float64)
    d = float(np.linalg.norm(cv.perspectiveTransform(q, A) - cv.perspectiveTransform(q, B), axis=2).max())
    acc = rays(im, A) if ray else cv.warpPerspective(im, A, (W, H), **MIRROR)
    if d < 2:
        return acc
    R = B @ np.linalg.inv(A)
    k = min(7, max(1, math.ceil(math.log2(d / 2.5))))
    for i in range(k):                                    # 每次对折一半：7 次等于 128 张叠起来，是糊，不是影子
        acc = cv.addWeighted(acc, .5, cv.warpPerspective(acc, _part(R, 2. ** (i - k)), (W, H), **MIRROR), .5, 0)
    return acc


LAP, SPARE = .12, .10                                       # 甩镜：两张画面叠这么多，看不到接缝；画面先放大一点（每边多 0.1），旧的那张才走得干净


def _spare(d):
    return SPARE * (1 - math.exp(-1.6 * d / SPARE))


def swing(side, t, tall=1.):
    """甩镜：离刀口 t 秒的时候，这张画面还差多少才到位（1 = 自己的长度）。上下甩路比较长，时间也放长一点。"""
    return ((1 - LAP) / 2 + SPARE) * math.exp(-t / ((T_OUT if side == "out" else T_IN) * (1 + .32 * (tall - 1))))


def strip(im, other, way, side, a, b, shutter=.55):
    """甩镜真正的样子：旧画面和新画面并排，镜头从旧的扫到新的。以前拿镜像补空位，人会变三个头。
    im 是现在这个镜头，other 是隔壁那张；a、b = 这一格开头、下一格开头，im 还差多少路。"""
    H, W = im.shape[:2]
    ax = int(abs(way[2]) > abs(way[3]))                                      # 1 = 左右甩
    first = (side == "in") == ((way[2] if ax else way[3]) > 0)              # 画面往右跑：新的在左边
    L, X = (W, H) if ax else (H, W)
    b = a + (b - a) * shutter
    mid = (a + b) / 2
    m = _spare(mid)
    z, lap = 1 + 2 * m, max(2, round(min(LAP, .6 * max(0., mid - m)) * L))
    Z, dx = round(L * z), -m * X
    big = [cv.warpAffine(q, np.float32([[z, 0, 0 if ax else dx], [0, z, dx if ax else 0]]), (Z, X) if ax else (X, Z), flags=cv.INTER_LINEAR, borderMode=cv.BORDER_REPLICATE) for q in ((im, other) if first else (other, im))]
    w = (np.arange(lap, dtype=np.float32) + .5) / lap
    w = (w * w * (3 - 2 * w)).reshape((1, -1, 1) if ax else (-1, 1, 1))
    cut = lambda q, i, j: q[:, i:j] if ax else q[i:j]
    seam = np.rint(cut(big[0], Z - lap, Z) * (1 - w) + cut(big[1], 0, lap) * w).astype(np.uint8)
    wide = np.concatenate([cut(big[0], 0, Z - lap), seam, cut(big[1], lap, Z)], ax)
    f = min(1., max(0., (.80 - mid / ((1 - LAP) / 2 + SPARE)) / .36)) if side == "in" else 0
    if f:                                                                    # 落地以后，拖在后面的旧画面三格之内换成新画面自己；不然它（还有它上面的字）会在边上赖 0.2 秒
        f = f * f * (3 - 2 * f)
        E, gap = round(.30 * Z), max(1., (a - m) * L)                         # 新画面靠边那三成慢慢拉长，刚好盖满空出来的那一截。用镜像补的话，边上会多一座一样的楼
        s = np.arange(int(E + gap) + 1, dtype=np.float32)
        u = s - gap * (s / (E + gap)) ** max(1.01, min(2., .85 * (E + gap) / gap))
        u = np.clip(Z - E + u if first else E - u[::-1], 0, Z - 1)
        i = np.minimum(u.astype(int), Z - 2)
        r = (u - i).reshape((1, -1, 1) if ax else (-1, 1, 1)).astype(np.float32)
        mine = big[0] if first else big[1]
        far = np.take(mine, i, ax) * (1 - r) + np.take(mine, i + 1, ax) * r
        k = Z - E if first else Z - lap + E - len(s) + 1                      # 这一截从长条的哪里开始
        q = slice(max(0, k), min(wide.shape[ax], k + len(s)))
        q = (slice(None), q) if ax else (q,)
        far = cut(far, max(0, -k), max(0, -k) + wide[q].shape[ax])
        wide[q] = np.rint(wide[q] * (1 - f) + far * f).astype(np.uint8)
    at = lambda d: (m + d) * L if first else Z - lap + (m - d) * L          # 窗口现在开在长条的哪里
    n = min(28, max(1, math.ceil(abs(b - a) * L / 5)))
    acc = np.zeros((H, W, 3), np.float32)
    for k in range(n):
        x = at(a + (b - a) * (k + .5) / n if n > 1 else a)
        cv.accumulate(cv.warpAffine(wide, np.float32([[1, 0, x * ax], [0, 1, x * (1 - ax)]]), (W, H), flags=cv.INTER_LINEAR | cv.WARP_INVERSE_MAP, borderMode=cv.BORDER_REPLICATE), acc)
    return np.rint(acc / n).astype(np.uint8)


NEAR = .46                                                   # 往前冲、往后退：变小的那一张只退这么多，边上才不会露出一大圈


def through(im, other, way, side, t, one, amps, at, shutter=.55):
    """往前冲、往后退：旧画面越冲越糊，最糊那一格整张换掉，新画面从糊慢慢停稳。
    以前新画面从旧画面中间一个洞长出来，要七八格才盖满：讲话的人脸会被撑开，字被拉成白线。参考片全部是整张换（2026-12-26 逐格量）。
    打转、斜着甩（way 里有转、有左右）还是用两张套在一起，不然边上要拿镜像补，人会多一个头。
    side = in：刀后第 t 秒，other 是旧画面，只有换的那一格用得到；side = out：离刀口还有 t 秒。"""
    if any(way[1:]):
        return nested(im, other, way, side, t, one, amps, at, shutter)
    w = np.asarray(way, np.float64)
    if side == "out":
        r = lambda q: w * far("out", max(0., q), amps[0] * (1 if w[0] > 0 else NEAR))
        return move(im, r(t), r(t - one), at[0], shutter, True)
    r = lambda q: -w * far("in", q, amps[1] * (NEAR if w[0] > 0 else 1))
    new = move(im, r(t), r(t + one), at[1], .75, True)
    if t < .5 * one and other is not None:                                   # 换的那一格叠一点旧的，两边都最糊，眼睛看不到换
        a = w * far("out", 0., amps[0] * (1 if w[0] > 0 else NEAR))
        new = cv.addWeighted(new, .62, move(other, a, a * 1.35, at[0], .9, True), .38, 0)
    return new


def nested(im, other, way, side, t, one, amps, at, shutter=.55):
    """打转、斜着甩真正的样子：一张画面装在另一张里面，镜头从里面穿过去。
    以前新画面只能从 0.8 倍开始（再小就露边），刀后那几格其实没有动，只有糊，看起来像撞墙。
    side = in：刀后第 t 秒，other 是旧画面；side = out：离刀口还有 t 秒，other 是新画面（可以是 None：还用不到）。"""
    H, W = im.shape[:2]
    ao, ai = amps
    way = np.asarray(way, np.float64)

    def where(q):                                                             # 离刀口 q 秒：旧的、新的各在哪里
        q = max(0., q)
        if side == "in":
            r = far("in", q, ai)
            return way * (ao * FAR_OUT + ai * FAR_IN - r), -way * r
        r = far("out", q, ao)
        return way * r, -way * (ai * FAR_IN + ao * FAR_OUT - r)
    now, nxt = where(t), where(t + one if side == "in" else t - one)
    old, new = (other, im) if side == "in" else (im, other)
    zoom_in = way[0] >= 0                                                     # 往前冲：新的在里面；往后退：旧的在里面
    k_in = 1 if zoom_in else 0
    small, large = (new, old) if zoom_in else (old, new)
    rel = (t if side == "in" else -t) / one                                   # 刀后第几格
    s = lambda x: (lambda q: q * q * (3 - 2 * q))(min(1., max(0., x)))
    show = s((rel + 2.6) / 3.2) if zoom_in else 1 - s((rel + .6) / 3.2)      # 里面那张在刀口前后两三格慢慢出来 / 不见
    if small is None or show <= .01:
        return move(large, now[1 - k_in], nxt[1 - k_in], at[1 - k_in], shutter, True)
    a = move(small, now[k_in], nxt[k_in], at[k_in], shutter, True)
    if large is None:
        return a
    q = max(0., rel if zoom_in else -rel) * one                               # 里面那张的边很软；头 0.1 秒边外面是另一张，等它快要盖满画面了，软边才往外长
    edge, soft = .5 + 1.8 * max(0., q - .10) + 10 * max(0., q - .24), .20
    w, h = W // 8, H // 8
    gx, gy = np.meshgrid((np.arange(w) + .5) * 8, (np.arange(h) + .5) * 8)
    m = np.zeros((h, w), np.float32)
    for f in (.0, .5, 1.):
        I = np.linalg.inv(sim(now[k_in] + (nxt[k_in] - now[k_in]) * f * shutter, W, H, at[k_in]))
        u = np.abs((I[0, 0] * gx + I[0, 1] * gy + I[0, 2]) / W - .5)
        v = np.abs((I[1, 0] * gx + I[1, 1] * gy + I[1, 2]) / H - .5)
        d = np.clip((edge - np.maximum(u, v)) / soft, 0, 1)
        m += (d * d * (3 - 2 * d) / 3).astype(np.float32)
    if m.min() * show > .995:
        return a
    b = move(large, now[1 - k_in], nxt[1 - k_in], at[1 - k_in], shutter, True)
    m = cv.resize(m * show, (W, H), interpolation=cv.INTER_LINEAR)[..., None]
    return np.rint(a * m + b * (1 - m)).astype(np.uint8)


@functools.lru_cache(256)
def _lut(g):
    x = np.linspace(0, 1, 256)
    return np.clip(255 * (1 - (1 - x) ** (1 + g)), 0, 255).astype(np.uint8)


def bright(im, p, how="white"):
    """过亮：亮的先爆掉，最暗的还看得到形状（不是盖一层白）。p = 1 最亮。how = burn：再加一道橙色漏光。"""
    if p < .015:
        return im
    o = _lut(round(5.5 * p, 2))[im]
    if how == "burn":
        H, W = im.shape[:2]
        x = np.linspace(-1, 1, W, dtype=np.float32)[None] + np.linspace(-.5, .5, H, dtype=np.float32)[:, None]
        k = np.clip(1.15 * p * np.exp(-((x + 1.5 - 1.6 * p) / 1.1) ** 2) + .55 * p, 0, 1)[..., None]
        o = np.clip(o + (np.array([20, 110, 255], np.float32) - o * .35) * k, 0, 255).astype(np.uint8)
    return o


def split(im, d, dy=0):
    """红往右、蓝往左错开 d 像素。"""
    d, dy = round(d), round(dy)
    if not d and not dy:
        return im
    H, W = im.shape[:2]
    o = im.copy()
    for c, k in ((2, 1), (0, -1)):
        o[..., c] = cv.warpAffine(im[..., c], np.float32([[1, 0, k * d], [0, 1, k * dy]]), (W, H), borderMode=cv.BORDER_REFLECT_101)
    return o


def slices(im, power, seed, bands=8):
    """横条错位：画面切成几条，左右乱跳，颜色也跟着错。"""
    H, W = im.shape[:2]
    g = np.random.default_rng(seed)
    y = np.sort(g.choice(np.arange(1, 24), bands - 1, replace=False)) * H // 24
    o = im.copy()
    for a, b in zip([0, *y], [*y, H]):
        if g.random() < .38:
            continue
        d = int(g.normal(0, .055) * W * power)
        o[a:b] = np.roll(im[a:b], d, 1)
        e = int(g.uniform(.008, .022) * W * power)
        o[a:b, :, 2] = np.roll(o[a:b, :, 2], e, 1)
        o[a:b, :, 0] = np.roll(o[a:b, :, 0], -e, 1)
    for _ in range(3):                                    # 两三条细的亮线
        a = int(g.integers(0, H - 8))
        o[a:a + int(g.integers(2, 6))] = 255 - o[a:a + 1]
    return o


def hit(im, t, fps, power=1., glitch=1., light=1., seed=0):
    """重击之后第 t 秒的样子：亮一下、上下晃、红蓝错开、有两格横条错位，0.5 秒内停稳。"""
    if t < -1e-6 or t > .56:
        return im
    H, W = im.shape[:2]
    y = lambda q: float(np.interp(q * 30, np.arange(len(SHAKE)), SHAKE)) * power
    g = np.random.default_rng(seed)
    r = g.choice([-1, 1]) * .009 * K * power
    ex = lambda q: math.exp(-q / .10)
    v0 = (.02 * power * ex(t), r * ex(t) * math.cos(t * 40), .012 * power * ex(t) * math.sin(t * 55), y(t))
    q = t + 1 / fps
    v1 = (.02 * power * ex(q), r * ex(q) * math.cos(q * 40), .012 * power * ex(q) * math.sin(q * 55), y(q))
    im = move(im, v0, v1, shutter=.8)
    if glitch:
        if .02 < t < .098 or .19 < t < .225:              # 刀后第 2、3 格撕一下，过一阵再轻轻撕一次
            im = slices(im, glitch * (1 if t < .1 else .45), seed + round(t * 90))
        e = .017 * W * glitch * math.exp(-t / .055)
        if e > 1:
            im = split(im, e, e * .25)
    return bright(im, .42 * light * math.exp(-t / .075))


def nod(im, now, nxt):
    """大字落地，整个画面往下沉一点点再弹回来。now、nxt = 这一格、下一格的 (放大几成, 往下几个画面高)。只有上下，不左右乱抖。"""
    H, W = im.shape[:2]
    if abs(now[1]) * H < .25 and now[0] < 2e-4:
        return im
    if abs(nxt[1] - now[1]) * H > 3:                      # 走得快才糊
        return move(im, (math.log1p(now[0]) * K, 0, 0, now[1] * H / W), (math.log1p(nxt[0]) * K, 0, 0, nxt[1] * H / W), shutter=.6)
    z = 1 + now[0]
    return cv.warpAffine(im, np.float64([[z, 0, W / 2 * (1 - z)], [0, z, H / 2 * (1 - z) + now[1] * H]]), (W, H), flags=cv.INTER_CUBIC, borderMode=cv.BORDER_REFLECT_101)


def slam_out(t):
    """重击之前 t 秒推近了多少（放大那一栏）。"""
    return .225 * float(np.interp(1 - t / .30, np.linspace(0, 1, len(SLAM)), SLAM)) if t < .30 else 0.


def beat_bump(t, size=.028):
    """跟着鼓点轻轻顶一下：放大那一栏。"""
    return size * (1 - math.exp(-t / .012)) * math.exp(-t / .095) if t >= 0 else 0.


def snap(t, keys, sec=.26):
    """讲到重点那个字，整个画面一下子推近（或退回）：keys = [[第几秒, 放大几倍], …]。先慢、中间快、再收。"""
    z = keys[0][1] if keys and keys[0][0] <= 0 else 1.
    for a, b in keys:
        if a <= 0:
            continue
        p = min(1, max(0, (t - a + sec / 2) / sec))
        p = p * p * p * (p * (6 * p - 15) + 10)
        z = math.exp(math.log(z) * (1 - p) + math.log(b) * p)
    return z


def surge(t, keys):
    """开头那一下「震」：不是抖，是镜头一口气推近（或退回）。两头慢、中间最快，每一格的快慢照参考片量的。keys = [[最快那一刻在第几秒, 推近几成（负数 = 退回来）], …]。"""
    z = 0.
    for a, k, *w in keys:
        w = float(w[0]) if w else .115
        z += math.log(1 + k) * (.5 * math.exp((t - a) / w) if t < a else 1 - .5 * math.exp((a - t) / w))
    return math.exp(z)


def frame_in(im, k, back=None, radius=.026):
    """小画框：画面缩到 k，外面放糊掉、压暗的大画面。"""
    H, W = im.shape[:2]
    b = im if back is None else back
    b = cv.resize(cv.GaussianBlur(cv.resize(b, (W // 8, H // 8), interpolation=cv.INTER_AREA), (0, 0), 5), (W, H), interpolation=cv.INTER_LINEAR)
    b = (b * .50).astype(np.uint8)
    w, h = round(W * k / 2) * 2, round(H * k / 2) * 2
    x, y, r = (W - w) // 2, (H - h) // 2, round(radius * W)
    s = cv.resize(im, (w, h), interpolation=cv.INTER_AREA)
    m = np.zeros((h, w), np.uint8)
    cv.rectangle(m, (r, 0), (w - r, h), 255, -1)
    cv.rectangle(m, (0, r), (w, h - r), 255, -1)
    for c in ((r, r), (w - r - 1, r), (r, h - r - 1), (w - r - 1, h - r - 1)):
        cv.circle(m, c, r, 255, -1, cv.LINE_AA)
    a = m[..., None].astype(np.float32) / 255
    b[y:y + h, x:x + w] = np.rint(b[y:y + h, x:x + w] * (1 - a) + s * a).astype(np.uint8)
    return b


@functools.lru_cache(8)
def _grid(W, H):
    y, x = np.mgrid[0:H:8, 0:W:8].astype(np.float32)
    return (x - W / 2) / (H / 2), (y - H / 2) / (H / 2)


def lens(im, p):
    """广角变形：四角往外拉。p = 0–1。"""
    if p < .02:
        return im
    H, W = im.shape[:2]
    gx, gy = _grid(W, H)
    k = 1 - .55 * p * (gx * gx + gy * gy) / 1.3
    return cv.remap(im, cv.resize(gx * k * H / 2 + W / 2, (W, H)), cv.resize(gy * k * H / 2 + H / 2, (W, H)), cv.INTER_LINEAR, borderMode=cv.BORDER_REFLECT_101)


def bubble(im, at, r, p):
    """画面里有一个圆的地方鼓起来，像隔着一颗水珠看。at = 中心，r = 半径（画面宽的几成），p = 鼓多少 0–1。"""
    H, W = im.shape[:2]
    cx, cy, R = at[0] * W, at[1] * H, r * W
    x0, x1, y0, y1 = max(0, int(cx - R)), min(W, int(cx + R) + 1), max(0, int(cy - R)), min(H, int(cy + R) + 1)
    if x1 - x0 < 8 or y1 - y0 < 8:
        return im
    x, y = np.meshgrid(np.arange(x0, x1, dtype=np.float32), np.arange(y0, y1, dtype=np.float32))
    d = np.clip(((x - cx) ** 2 + (y - cy) ** 2) / R ** 2, 0, 1)
    k = 1 - p * (1 - d) ** 2 * .8
    im = im.copy()
    z = cv.remap(im, cx + (x - cx) * k, cy + (y - cy) * k, cv.INTER_LINEAR, borderMode=cv.BORDER_REFLECT_101)
    rim = np.exp(-((np.sqrt(d) - .93) / .05) ** 2)[..., None] * (d < 1)[..., None] * p * 34                  # 边上一圈很淡的亮
    im[y0:y1, x0:x1] = np.clip(z + rim, 0, 255).astype(np.uint8)
    return im


def wobble(im, p):
    """整个画面鼓一下、缩一下：p > 0 中间鼓出来，p < 0 中间凹进去。四角不会露边。"""
    if abs(p) < .004:
        return im
    H, W = im.shape[:2]
    gx, gy = _grid(W, H)
    d = np.minimum(1, (gx * gx + gy * gy) / 1.32)
    k = 1 - max(0, -p) * .5 - p * (1 - d) * .55
    return cv.remap(im, cv.resize(gx * k * H / 2 + W / 2, (W, H)), cv.resize(gy * k * H / 2 + H / 2, (W, H)), cv.INTER_LINEAR, borderMode=cv.BORDER_REFLECT_101)


def pillar(im, u, one, dark=(38, 46, 58), way=1):
    """一根很近的柱子（或一面暗的墙边）从镜头前面扫过去。u = 离刀口几成：−1 还没进来，0 刚好盖满，1 走光了。one = 一格走多少。way = 1 从左到右。"""
    H, W = im.shape[:2]
    x = np.arange(W, dtype=np.float32) / W
    x = x if way > 0 else 1 - x
    m = np.zeros(W, np.float32)
    for k in range(9):                                                        # 快门开着的时候它一直在走，边是糊的
        c = .5 + (u + one * .7 * k / 8) * 1.45
        m += np.clip((.70 - np.abs(x - c)) / .15, 0, 1) / 9
    m = (m * m * (3 - 2 * m))[None, :, None]
    if m.max() < .004:
        return im
    stripe = 1 + .42 * np.sin(np.arange(W, dtype=np.float32) / W * 26 - u * 1.45 * 26 * way)[None, :, None]                 # 一条一条的木板，跟着它一起走
    lit = np.linspace(1.25, .75, H, dtype=np.float32)[:, None, None]
    return np.clip(im * (1 - m) + np.array(dark, np.float32) * stripe * lit * m + .5, 0, 255).astype(np.uint8)
