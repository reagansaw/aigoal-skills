#!/usr/bin/env python3
"""镜头动得顺不顺，用量的，不用猜。
  python3 motion.py 素材/*.mp4              每支素材走了多远、多快、往哪边、前后有没有层次，适不适合做加速接点
  python3 motion.py --film 成片.mp4 --plan plan.json    成片每个接点：刀前几格开始加速、刀后几格停稳、离拍子多远，不顺的打 ✗
  python3 motion.py --film 别人的片.mp4       没有 plan 也可以量（刀口自己找）
单位：「画面宽 / 秒」。1 = 一秒钟画面移开整整一个画面那么宽（推近、转动也换算成同一把尺）。
film.py 也用这里的函数：照素材自己走的路来分配快慢，慢的地方补格，快的地方补糊。需要 ffmpeg、opencv-python、numpy。"""
import argparse
import concurrent.futures as cf
import functools
import json
import math
import pathlib
import subprocess
import sys

import cv2 as cv
import numpy as np

# ---------- 参考片量出来的曲线（13 支、119 次冲出去、127 次停下来的中位数，每格 1/30 秒，单位：画面宽/秒） ----------
OUT_REF = [5.5, 3.56, 2.11, 1.45, 1.04, .74, .65, .47, .41, .35]                                        # 刀前，从刀口往回数
IN_REF = [3.62, 2.62, 1.79, 1.28, 1.16, .91, .77, .59, .56, .43, .48, .44, .40, .38, .32]                # 刀后
MID = .28                                                                                                # 中间不会停死
T_OUT, T_IN = .070, .110                                                                                 # 上面两条曲线其实就是：每 0.07 秒快 2.7 倍；每 0.11 秒慢 2.7 倍
FAR_OUT, FAR_IN = .54, .55                                                                               # 冲出去、停下来各走几个画面宽


def size_of(p):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,r_frame_rate:format=duration", "-of", "json", str(p)], capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f"{'这段影片打不开' if pathlib.Path(p).exists() else '找不到这段影片'}：{p}")
    d = json.loads(r.stdout)
    a, b = map(int, d["streams"][0]["r_frame_rate"].split("/"))
    return d["streams"][0]["width"], d["streams"][0]["height"], a / b, float(d["format"].get("duration") or 0)


def grays(p, w=270, fps=None, a=0., sec=None):
    """一格一格读成小的灰阶图。"""
    W, H, f, _ = size_of(p)
    h = round(w * H / W / 2) * 2
    ff = subprocess.Popen(["ffmpeg", "-v", "error"] + (["-ss", f"{a:.4f}"] if a else []) + ["-i", str(p)] + (["-t", f"{sec:.4f}"] if sec else []) + ["-an", "-vf", (f"fps={fps}," if fps else "") + f"scale={w}:{h}:flags=area", "-f", "rawvideo", "-pix_fmt", "gray", "-"], stdout=subprocess.PIPE)
    while True:
        b = ff.stdout.read(w * h)
        if len(b) < w * h:
            break
        yield np.frombuffer(b, np.uint8).reshape(h, w)
    ff.stdout.close()
    ff.wait()


LK = dict(winSize=(21, 21), maxLevel=4, criteria=(3, 30, .01))


def step(a, b):
    """两格之间画面怎么动：回传 (放大, 转, 右, 下, 前后层次, 看得准不准)。放大和转已经换算成「画面宽」。"""
    h, w = a.shape
    p = cv.goodFeaturesToTrack(a, 420, .006, 6, blockSize=5)
    if p is None or len(p) < 24:
        return 0., 0., 0., 0., None, 0.
    q, s1, _ = cv.calcOpticalFlowPyrLK(a, b, p, None, **LK)
    r, s2, _ = cv.calcOpticalFlowPyrLK(b, a, q, None, **LK)
    ok = (s1[:, 0] == 1) & (s2[:, 0] == 1) & (np.linalg.norm(r - p, axis=2)[:, 0] < .8)
    if ok.sum() < max(16, .18 * len(p)):
        return 0., 0., 0., 0., None, 0.
    p, q = p[ok][:, 0], q[ok][:, 0]
    M, inl = cv.estimateAffinePartial2D(p, q, None, cv.RANSAC, 1.2, 800, .995, 12)
    if M is None:
        return 0., 0., 0., 0., None, 0.
    k = math.sqrt((w * w + h * h) / 12) / w
    s, t = math.hypot(M[0, 0], M[1, 0]), math.atan2(M[1, 0], M[0, 0])
    c = M @ np.array([w / 2, h / 2, 1.]) - [w / 2, h / 2]
    d = np.linalg.norm(q - p, axis=1)
    e = np.linalg.norm(q - (p @ M[:, :2].T + M[:, 2]), axis=1)
    return math.log(max(s, 1e-3)) * k, t * k, c[0] / w, c[1] / w, float(np.median(e) / np.median(d)) if np.median(d) > .8 else None, float(ok.mean() * inl.mean())


def busy(g):
    """每一格画面里的东西实际跑多快（画面宽 / 格）。前景飞过去、背景不动的时候，看整体会量少，要一点一点量。云、白墙没有东西可以看，算慢。"""
    dis = cv.DISOpticalFlow_create(cv.DISOPTICAL_FLOW_PRESET_FAST)
    edge, far = [], []
    for a, b in zip(g, g[1:]):
        s = cv.GaussianBlur(a, (0, 0), 1.2).astype(np.float32)
        e = cv.magnitude(cv.Sobel(s, cv.CV_32F, 1, 0), cv.Sobel(s, cv.CV_32F, 0, 1))
        f = dis.calc(a, b, None)
        edge.append(float(e.mean()))
        far.append(float((np.minimum((f ** 2).sum(2), (.35 * a.shape[1]) ** 2) * e).mean() / (e.mean() + 1e-6)))
    edge, w = np.array(edge), g[0].shape[1]
    return np.sqrt(far) / w * np.minimum(1, edge / (.8 * np.median(edge) + 1e-6)) ** 1.6


@functools.lru_cache(64)
def path_of(p, a=0., sec=None):
    """一支素材每一格的走法：n×5（放大、转、右、下，最后一栏是画面里的东西实际跑多快），一秒几格，前后层次。"""
    fps = size_of(p)[2]
    g = list(grays(p, 270, None, a, sec))
    m, deep = [], []
    for i in range(len(g) - 1):
        *v, _, sure = step(g[i], g[i + 1])
        m.append(v if sure > .12 else [np.nan] * 4)
    m = np.array(m, np.float64).reshape(-1, 4)
    for c in range(4):                                            # 看不准的那几格用旁边的补
        bad = np.isnan(m[:, c])
        if bad.all():
            m[:, c] = 0
        elif bad.any():
            m[bad, c] = np.interp(np.flatnonzero(bad), np.flatnonzero(~bad), m[~bad, c])
    for u in np.linspace(.12, .82, 6):                            # 隔几格比一次，路够长才看得出前后层次
        i = int(u * len(g))
        for j in range(i + 2, min(len(g), i + 22), 2):
            r = step(g[i], g[j])
            if r[4] is not None and math.hypot(*r[:4]) > .05:
                deep.append(r[4])
                break
    m = np.concatenate([m, busy(g)[:, None] if len(g) > 1 else np.zeros((len(m), 1))], 1)
    return m * fps, fps, float(np.median(deep)) if deep else 0.


def speed(m):
    """画面走多快：整体移动、一点一点量，两个里面拿大的。"""
    m = np.asarray(m)
    v = np.sqrt((m[:, :4] ** 2).sum(1))
    return np.maximum(v, m[:, 4]) if m.shape[1] > 4 else v


NAMES = {(0, 1): "往前推", (0, -1): "往后拉", (1, 1): "顺时针转", (1, -1): "逆时针转", (2, 1): "往左移", (2, -1): "往右移", (3, 1): "往上升", (3, -1): "往下降"}


def heading(m):
    """这一小段主要往哪个方向走。m 的四栏：放大、转、右、下（画面往右跑 = 镜头往左）。"""
    v = np.asarray(m)[:, :4].mean(0)
    k = int(np.argmax(np.abs(v)))
    return NAMES[k, 1 if v[k] > 0 else -1], v


def smooth1(x, s):
    r = int(3 * s + 1)
    k = np.exp(-.5 * (np.arange(-r, r + 1) / s) ** 2)
    return np.convolve(np.pad(x, r, "edge"), k / k.sum(), "valid")


# ---------- 照「路」分配快慢 ----------
def curve(n, fps, inn=1., out=1.):
    """一个镜头每一格该走多快（只管形状）。inn / out = 头、尾要不要加速（1 = 照参考片，0 = 不加速）。"""
    t = (np.arange(n * 8) + .5) / (fps * 8)
    T = n / fps
    v = 1 + inn * FAR_IN / T_IN / MID * np.exp(-t / T_IN) + out * FAR_OUT / T_OUT / MID * np.exp(-(T - t) / T_OUT)
    return np.concatenate([[0], np.cumsum(v)])[::8] / v.sum()          # n+1 个点，0 → 1


def _wrong(m, src_fps):
    """素材头几格往反方向动了一点点（先退一下才往前冲）：回传要跳过几格。走超过 0.03 个画面宽就是真的动作，不跳。"""
    v = np.asarray(m)[:, :4]
    s = np.concatenate([[0], np.cumsum(speed(m))]) / src_fps
    main = v[(s[:-1] >= .02) & (s[:-1] <= .14)]
    if not len(main):
        return 0
    main = main.mean(0) / (np.linalg.norm(main.mean(0)) + 1e-9)
    back = [i for i in range(len(v)) if s[i + 1] <= .03 and v[i] @ main < -.02]
    return max(back) + 1 if back else 0


def flight(m, src_fps, n, fps, peak=.36, v0=.28, v1=.28):
    """一支从 A 飞到 B 的素材，每一格拿素材的第几格。头用 v0 的速度起飞（= 上一个镜头最后的速度），越来越快，peak 那一刻最快，再慢慢收到 v1（= 下一个镜头一开始的速度）。
    素材头尾常常有一小段几乎不动（模型怕对不准，会先停一停），那几格直接跳过去，不然落地会先停死一下。隔壁本来就慢，就少跳一点：跳得越少，两边越像同一个画面。"""
    v = smooth1(speed(m), 1.2) / src_fps
    s = np.concatenate([[0], np.cumsum(v)])
    a, b = int(np.searchsorted(s, min(.012, v0 * .04))) - 1, int(np.searchsorted(s, s[-1] - min(.012, v1 * .04)))
    a, b = max(0, a, _wrong(m, src_fps)), min(len(s) - 1, len(s) - 1 - _wrong(np.asarray(m)[::-1], src_fps), b)
    b = min(len(s) - 1, max(b, a + 4))
    v = np.maximum(v[a:b], .06 * np.median(v[a:b]) + 1e-4)
    s = np.concatenate([[0], np.cumsum(v)])
    x, T = (np.arange(n * 8) + .5) / (n * 8), n / fps
    rise = 2.2
    g = (x / peak) ** rise * ((1 - x) / (1 - peak)) ** (rise * (1 - peak) / peak)
    base = v0 + (v1 - v0) * x * x * (3 - 2 * x)
    y = base * min(1., .8 * s[-1] / (base.mean() * T))
    y = y + (s[-1] - y.mean() * T) / (g.mean() * T) * g
    c = np.concatenate([[0], np.cumsum(y)])[::8]
    return a + np.interp(c / c[-1] * s[-1], s, np.arange(len(s)))


def travel(m, floor=.35):
    """素材自己走到第几格走了多少路（0 → 总长）。几乎没动的那几格也算一点路，不然会一下子跳过去。"""
    v = smooth1(speed(m), 1.6)
    v = np.maximum(v, floor * np.median(v) + .01)
    return np.concatenate([[0], np.cumsum(v)])


def retime(m, n, fps, inn=1., out=1., by="path"):
    """输出每一格要拿素材的第几格（小数）。by = "path" 照走过的路分配；"time" 照时间分配。"""
    s = travel(m) if len(m) >= 4 else np.arange(len(m) + 1.)
    c = curve(n, fps, inn, out)
    if by == "time" or len(m) < 4:
        return c * len(m)
    return np.interp(c * s[-1], s, np.arange(len(s)))


# ---------- 补格和补糊 ----------
class Flow:
    """两格之间每一点往哪里动。慢的地方拿来生出中间那一格，快的地方拿来把空档抹成糊。"""

    def __init__(s, scale=.5):
        s.k = scale
        s.dis = cv.DISOpticalFlow_create(cv.DISOPTICAL_FLOW_PRESET_MEDIUM if scale >= .5 else cv.DISOPTICAL_FLOW_PRESET_FAST)
        s.mem = {}

    def pair(s, i, a, j, b):
        if (i, j) not in s.mem:
            ga, gb = (cv.cvtColor(cv.resize(x, None, fx=s.k, fy=s.k, interpolation=cv.INTER_AREA), cv.COLOR_BGR2GRAY) for x in (a, b))
            s.mem[i, j] = [s.dis.calc(x, y, None) for x, y in ((ga, gb), (gb, ga))]
            for q in [q for q in s.mem if q[0] < i - 2]:
                del s.mem[q]
        return s.mem[i, j]

    def between(s, i, a, j, b, f):
        """a、b 中间 f（0–1）那一刻的画面。"""
        f = float(f)
        if f <= .04:
            return a
        if f >= .96:
            return b
        ab, ba = s.pair(i, a, j, b)
        if float(np.percentile(np.abs(ab), 90)) < .22 * s.k:          # 几乎没动：拿近的那一格就好
            return b if f > .5 else a
        h, w = a.shape[:2]
        t0 = -(1 - f) * f * ab + f * f * ba                          # 中间那一刻 → a
        t1 = (1 - f) * (1 - f) * ab - f * (1 - f) * ba               # 中间那一刻 → b
        gx, gy = _xy(w, h)
        out = []
        for im, t in ((a, t0), (b, t1)):
            u = cv.resize(cv.GaussianBlur(t, (0, 0), 1.2), (w, h), interpolation=cv.INTER_LINEAR) / s.k
            out.append(cv.remap(im, gx + u[..., 0], gy + u[..., 1], cv.INTER_LINEAR, borderMode=cv.BORDER_REPLICATE))
        A, B = out
        d = cv.GaussianBlur(cv.cvtColor(cv.absdiff(A, B), cv.COLOR_BGR2GRAY), (0, 0), 3).astype(np.float32)       # 两边对不上的地方（被挡住又露出来的）只拿近的那一格，不会有两个影子
        near = 1. if f > .5 else 0.
        g = np.clip((d - 14) / 14, 0, 1)
        m = (f * (1 - g) + near * g)[..., None]
        return np.rint(A * (1 - m) + B * m).astype(np.uint8)


@functools.lru_cache(4)
def _xy(w, h):
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    return x, y


# ---------- 量成片 ----------
def film_curve(p):
    """成片每两格之间画面走多快（画面宽 / 秒），和两格差多少，往哪里走（放大, 转, 右, 下）。看不准的用前后补。"""
    fps = size_of(p)[2]
    g = list(grays(p, 216))
    way, sure = [], []
    for a, b in zip(g, g[1:]):
        *v, _, s = step(a, b)
        way.append(v)
        sure.append(s)
    way, sure = np.array(way, np.float64), np.array(sure)
    m = np.linalg.norm(way, axis=1)
    soft = [cv.GaussianBlur(cv.resize(x, (54, 96), interpolation=cv.INTER_AREA), (0, 0), 1.2).astype(np.float32) for x in g]
    dif = np.array([float(np.abs(a - b).mean()) for a, b in zip(soft, soft[1:])])
    ok = sure > .12
    v = np.maximum(np.where(ok, m, 0), busy(g)) * fps
    for i in np.flatnonzero(~ok):                                        # 量不准的那一格（黑边、两张画面各一半）：画面换得跟旁边一样多，就不是停住，照旁边的速度算
        j = next((j for j in (i + 1, i - 1) if 0 <= j < len(v) and ok[j] and dif[i] > .6 * dif[j]), None)
        v[i] = v[i] if j is None else max(v[i], v[j])
    far = np.minimum(v, .30 * fps)
    way[~ok] = np.nan
    return far, dif, fps, way * fps


def swerve(way, c):
    """看不见的接点，镜头有没有一格之内硬转弯、或一接上去就停住。没事回空字串。"""
    if not 3 < c < len(way) - 3:
        return ""
    a, b = way[c - 3:c - 1].mean(0), way[c:c + 2].mean(0)                 # 刀前两格、刀后两格（刚好跨过刀口那一格不算）
    if np.isnan(a).any() or np.isnan(b).any():
        return ""
    na, nb = np.linalg.norm(a), np.linalg.norm(b)
    if na > .2 and a @ b / na ** 2 < .3 and nb < .5 * na:
        return "一接上去就停住：下一段的头剪掉几格，或者让它也往同一个方向走"
    if np.linalg.norm(a - b) > .35 and (a @ b < .7 * na * nb):
        return f"一格之内硬转弯（前面{heading(a[None])[0]}，后面{heading(b[None])[0]}）：换一个同方向的落地画面，或者两边都收慢一点"
    return ""


def find_cuts(dif):
    """没有给 plan 的时候，自己找刀口：跟前后几格比，忽然整张不一样。"""
    out = []
    for i in range(1, len(dif) - 1):
        near = np.median(np.concatenate([dif[max(0, i - 9):i], dif[i + 1:i + 10]]))
        if dif[i] > max(9, 2.6 * near) and dif[i] >= dif[max(0, i - 4):i + 5].max():
            out.append(i + 1)
    return out


PEOPLE = {"vanish": "闪走", "appear": "闪现", "swap": "换地方", "pillar": "柱子擦过"}          # 人的把戏：地方没有换，本来就不用冲


def judge(v, c, fps, kind=None, hit=False):
    """第 c 格是刀后第一格。回传 (这是哪一种接法, ✓ / ✗ / 空, 一句话, 刀前 6 格, 刀后 8 格)。"""
    k = fps / 30
    at = lambda i: float(np.median(v[max(0, min(len(v) - 1, round(i))):max(0, min(len(v) - 1, round(i))) + 1])) if 0 <= round(i) < len(v) else 0.
    pre, post = [at(c - 2 - i * k) for i in range(12)], [at(c + i * k) for i in range(16)]         # pre[0] = 刀前最后一格
    a, b = max(pre[:2]), max(post[:2])
    if kind == "join" and not hit:                                        # 接点上写了重击的，那一格本来就要跳一下，往下算重击
        r = (a + .15) / (b + .15)
        ok = .33 < r < 3 or max(a, b) < .4                                # 两边都慢到 0.4 以下：从停住变成慢慢走，眼睛看不出
        return "看不见的接", "✓" if ok else "✗", "" if ok else f"接的那一刻速度从 {a:.1f} 变成 {b:.1f}：两边的头尾留一样的速度（ramp fly 的 peak 移一点，或改 map）", pre, post
    if kind in PEOPLE and not hit:
        return PEOPLE[kind], "", "", pre, post
    if hit or kind in ("slam", "flash"):
        return "重击", "", "", pre, post
    if a < 1.1 and b < 1.1:
        return "硬切", "", "", pre, post
    if kind == "cut":                                                     # 剪辑单写明直接切：两边差不多快就好，不用加速
        r = (a + .15) / (b + .15)
        return "硬切", "" if .33 < r < 3 else "✗", "" if .33 < r < 3 else f"直接切，可是速度从 {a:.1f} 变成 {b:.1f}：这一刀写 push、roll 这种会冲的接法，或者冲的那一边改成 ramp flat", pre, post
    if a < .7 or b < .7:
        return "只有一边冲", "✗", "刀前冲了、刀后却马上停（或者反过来）：两边用同一种 cut，或整刀改成硬切", pre, post
    calm = lambda x: next((i for i, q in enumerate(x) if q < max(.55, .22 * max(x[:3]))), len(x))
    up, down = calm(pre), calm(post)
    if up < 3:
        return "加速接", "✗", f"刀前只有 {up} 格在加速，像被扯一下：素材给长一点，或把 cut_power 调小", pre, post
    if down < (4 if str(kind).startswith("whip") else 5):                 # 甩镜是 film.py 自己画的，一定慢慢停；格子墙纸、直条纹会让量出来的数字小一点
        return "加速接", "✗", f"刀后 {down} 格就停死，像急刹车：素材后面留多一点会动的，或把 ramp 改成 fs", pre, post
    return "加速接", "✓", "", pre, post


def film_report(film, plan=None, song=None):
    v, dif, fps, way = film_curve(film)
    kinds, hits, shook, p = {}, [], [], None
    if plan:
        import film as fm
        import effects as fx
        p = fm.load(plan)
        cs = [round(s["_t"] * p["fps"]) for s in p["shots"][1:]]
        kinds = {c: fx.name_of(s.get("cut", "cut")) for c, s in zip(cs, p["shots"][1:])}
        names = {c: s.get("id", "") for c, s in zip(cs, p["shots"][1:])}
        hits = [h["t"] for h in p["_hits"]]
        shook = hits + [h["t"] for h in p.get("_kicks", [])]              # 重击、大字落地以后画面会上下荡，那不是镜头转弯
    else:
        cs, names = find_cuts(dif), {}
    beats = strong = None
    if song or p:
        import beat as bt
        if song:
            _, _, q = bt.measure(bt.load(song))
            beats, strong = q[:, 0], q[q[:, 1] > .55][:, 0]
        else:
            beats = np.arange(0, len(v) / fps + 1, p["_beat"])
    near = lambda t, B: float(B[np.abs(B - t).argmin()] - t) if B is not None and len(B) else 9.
    rows, n = [], {"加速接": 0, "硬切": 0, "看不见的接": 0, "只有一边冲": 0, "重击": 0}
    print("  秒    接法        刀前（越右越靠近刀口）              刀后                                        离拍子")
    for c in cs:
        if not 3 < c < len(v) - 3:
            continue
        kind, ok, why, a, b = judge(v, c, fps, kinds.get(c), any(abs(h - c / fps) < .05 for h in hits))
        if kind == "看不见的接" and swerve(way, c) and not any(-.1 < c / fps - h < .7 for h in shook):
            ok, why = "✗", swerve(way, c)
        n[kind] = n.get(kind, 0) + 1
        d = near(c / fps, beats)
        rows.append((ok, d, kind))
        print(f"{ok or ' '} {c / fps:5.2f}  {kind:5s} {names.get(c, ''):8s} " + " ".join(f"{x:4.1f}" for x in a[5::-1]) + "  |  " + " ".join(f"{x:4.1f}" for x in b[:9]) + (f"   {d * 1000:+4.0f} 毫秒" if beats is not None else "") + (f"\n      ↳ {why}" if why else ""))
    L = np.diff([0, *[c / fps for c in cs], len(v) / fps])
    inside = np.concatenate([v[a + round(.35 * fps):b - round(.35 * fps)] for a, b in zip([0, *cs], [*cs, len(v)]) if b - a > .9 * fps] or [np.zeros(1)])
    print(f"\n{len(cs) + 1} 个镜头，中间那个长 {np.median(L):.2f} 秒；加速接 {n['加速接']}、硬切 {n['硬切']}、重击 {n['重击']}、看不见的接 {n['看不见的接']}（参考片：加速和硬切大概一半一半，全部都冲会晕）")
    print(f"镜头中间平常每秒走 {np.median(inside):.2f} 个画面宽（参考片 0.15–0.3；低过 0.08 像照片，高过 0.6 看不清）")
    if np.median(inside) < .075:
        print("△ 接点再顺，镜头中间还是像照片：素材走得不够远。房间先退到门外再推进来（door + push），站和站用 fly 飞过去；手上的影片把 span 加长，多走一点路。")
    who = {0: p["shots"][0].get("id", "") if p else "", **names}
    slow = [] if p and p.get("style") in ("口播", "talk") else [(who.get(a) or f"{a / fps:.1f} 秒那个", float(np.median(q))) for a, b in zip([0, *cs], [*cs, len(v)]) if b - a > 1.4 * fps and np.median(q := v[a + round(.3 * fps):b - round(.3 * fps)]) < .06]
    if slow:
        print("△ 慢得像停住的镜头：" + "、".join(f"「{x}」一秒走 {y:.2f}" for x, y in slow) + "。片尾、项目名常常犯：换一段绕楼的（同一段加 back 倒过来放也可以），或者 cam 推多一点")
    dead = [(a, b) for a, b in _still(v, fps)]
    if dead:
        print("△ 画面几乎停住的地方：" + "、".join(f"{a:.1f}–{b:.1f} 秒" for a, b in dead))
    if beats is not None:
        on = [abs(d) < .075 for _, d, _ in rows]
        print(f"{sum(on)}/{len(on)} 刀踩在拍子上（前后 0.07 秒内）" + (f"；重击离最重的鼓：" + "、".join(f"{t:.2f} 秒 {near(t, strong) * 1000:+.0f} 毫秒" for t in hits) if hits and strong is not None else ""))
    bad = sum(r[0] == "✗" for r in rows)
    print(f"✗ {bad} 个接点要改。" if bad else "✓ 每个接点都顺。")
    return bad


def _still(v, fps, low=.03, sec=.7):
    i = 0
    while i < len(v):
        j = i
        while j < len(v) and v[j] < low:
            j += 1
        if j - i > sec * fps:
            yield i / fps, j / fps
        i = max(j, i + 1)


def verdict(m, fps, deep):
    """这支素材拿来做运镜够不够：✓ / △ / ✗ 加一句话。"""
    v, far = speed(m), float(speed(m).sum() / fps)
    peak, end = float(np.percentile(v, 90)), float(np.median(v[-max(3, len(v) // 10):]))
    if far > 2:
        return "✓", "飞过去的素材：用 ramp fly，两头用 join 接" if end < .12 else "✓ 走得够远"
    if far > .9:
        return "✓", "够做一次加速接"
    if far > .35:
        return "△", "走得有点少：当落地后停一下的镜头，加速接交给前后那支"
    return "✗", "几乎没动：只能当一拍一张的特写，或用 fly / push 重新生成"


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="*")
    ap.add_argument("--film", help="成片")
    ap.add_argument("--plan", help="这支片的 plan.json（有给就知道刀口在哪里，不用猜）")
    ap.add_argument("--song", help="成片用的歌（已经排好的那一版），没有给就照 plan 的 bpm")
    a = ap.parse_args()
    if a.film:
        sys.exit(1 if film_report(a.film, a.plan, a.song) else 0)
    if not a.files:
        ap.error("要给几支素材，或 --film 成片")
    print("素材                 秒   一共走   平常一秒走  每一小段的速度（头 → 尾）                    方向（头 / 尾）        前后层次")
    with cf.ThreadPoolExecutor(3) as ex:
        for f, (m, fps, deep) in zip(a.files, ex.map(path_of, a.files)):
            v = speed(m)
            n = len(v)
            bins = [np.median(v[i * n // 8:(i + 1) * n // 8]) for i in range(8)] if n > 16 else [np.median(v)]
            q = max(4, n // 6)
            ok, why = verdict(m, fps, deep)
            print(f"{ok} {pathlib.Path(f).stem:18s} {n / fps:5.2f}  {v.sum() / fps:5.2f}     {np.median(v):5.2f}     " + " ".join(f"{x:4.2f}" for x in bins) + f"   {heading(m[:q])[0]} / {heading(m[-q:])[0]}   {deep:.2f}  {why}")


if __name__ == "__main__":
    main()
