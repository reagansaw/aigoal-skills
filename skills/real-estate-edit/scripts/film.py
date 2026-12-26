#!/usr/bin/env python3
"""照一张 plan.json 出一支竖屏房产片：镜头、快慢、转场、大字、资料卡、路线、声音，一次出完。
  python3 film.py plan.json --out 片.mp4            出整支（加 --no-music 多出一版没有音乐的）
  python3 film.py plan.json --still 3.2 a.jpg       看第 3.2 秒那一格
  python3 film.py plan.json --sheet s.jpg           每个镜头的头、中、尾排成一张
  python3 film.py plan.json --grid 开场 0.8 g.jpg    印上格线，量地面 / 墙面的四个角（可以一次给几组：开场 0.8 结尾 1.2 g.jpg）
plan.json 每一栏怎么写：references/type-styles.md（整支片用哪一款字）、references/hero-layouts.md（字）、references/camera-moves.md（镜头）。
需要 ffmpeg、opencv-python、numpy、Pillow。人后字要抠人：用同一套帮手里的 video-craft。"""
import argparse
import concurrent.futures as cf
import functools
import hashlib
import json
import math
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

import cv2 as cv
import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import effects as fx  # noqa: E402
import motion as mo  # noqa: E402
import people as pp  # noqa: E402
import property_type as pt  # noqa: E402
import type_styles as ts  # noqa: E402
import glow_type as gt  # noqa: E402
import cards as cd  # noqa: E402
from film_sound import away  # noqa: E402
from property_type import T2, Word, back, clamp, draw, imread, imwrite, out3, out5, place, plane, smooth  # noqa: E402

X264 = ["-c:v", "libx264", "-preset", "faster", "-crf", "15", "-threads", "2", "-x264-params", "rc-lookahead=8:ref=1", "-pix_fmt", "yuv420p", "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709"]
TO709 = "scale=in_range=full:out_range=limited:out_color_matrix=bt709,format=yuv420p"


# ---------- 读素材 ----------
def probe(p):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,r_frame_rate:format=duration", "-of", "json", str(p)], capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f"{'这段影片打不开' if pathlib.Path(p).exists() else '找不到这段影片'}：{p}{cloud(p)}")
    d = json.loads(r.stdout)
    a, b = map(int, d["streams"][0]["r_frame_rate"].split("/"))
    return d["streams"][0]["width"], d["streams"][0]["height"], a / b, float(d["format"].get("duration") or 0)


def cover(im, W, H, crop=None):
    h, w = im.shape[:2]
    cx, cy, z = crop or (.5, .5, 1.)
    s = max(W / w, H / h) * z
    M = np.array([[s, 0, W / 2 - cx * w * s], [0, s, H / 2 - cy * h * s]], np.float64)
    M[0, 2], M[1, 2] = min(0, max(W - w * s, M[0, 2])), min(0, max(H - h * s, M[1, 2]))
    if s < .8:
        im = cv.GaussianBlur(im, (0, 0), .35 / s)
    return cv.warpAffine(im, M, (W, H), flags=cv.INTER_CUBIC if s > 1 else cv.INTER_AREA, borderMode=cv.BORDER_REPLICATE)


def cloud(p):
    """档案还在云端没有下载，就补一句怎样救。"""
    return "\n它还在云端，没有下载到这台电脑。对它按右键选「立即下载」，再跑一次。" if pathlib.Path(p).exists() and away(p) else ""


def need(p):
    im = imread(p)
    if im is None:
        raise SystemExit(f"{'打不开' if pathlib.Path(p).exists() else '找不到'}这张图：{p}{cloud(p)}")
    return im


STILLS = (".jpg", ".jpeg", ".png", ".webp")


class Reader:
    """顺着时间读影片，只留几格在内存；照片就一直是同一格；grow = 几张同机位的图从下往上长。"""

    def __init__(s, shot, base, W, H):
        s.W, s.H, s.shot, s.pipe, s.buf, s.i, s.low = W, H, shot, None, {}, -1, 0
        s.start = float(shot.get("in", 0))
        s.smooth, s.slow, s.fast = shot.get("smooth", True), mo.Flow(.5), mo.Flow(.25)
        if "grow" in shot:
            s.kind = "grow"
            s.st = [(cover(need(base / p), W, H, shot.get("crop")), t) for p, t in shot["grow"]]
            s.edge = cv.GaussianBlur(np.random.default_rng(3).normal(0, 1, (1, W)).astype(np.float32), (0, 0), 26)[0] * 260
            return
        if "furnish" in shot:                                          # 空的房子，家具一件一件进来
            import furnish as fu
            q = shot["furnish"]
            a, b = (cover(need(base / q[k]), W, H, shot.get("crop")) for k in ("empty", "full"))
            s.kind, s.path, s.room = "room", base / q["full"], fu.Room(fu.aligned(a, b), b, q, shot["_beat"], [(cover(need(base / f), W, H, shot.get("crop")), t) for f, t in q.get("then", [])], cover(need(base / q["parts"]), W, H, shot.get("crop")) if q.get("parts") else None, fu.path_of(shot))
            return
        s.path = base / shot["src"]
        if s.path.suffix.lower() in STILLS:
            s.kind, s.im = "img", cover(need(s.path), W, H, shot.get("crop"))
        else:
            s.kind = "vid"
            s.w, s.h, s.fps, s.dur = probe(s.path)

    def _next(s):
        if s.pipe is None:
            cx, cy, z = s.shot.get("crop") or (.5, .5, 1.)
            k = max(s.W / s.w, s.H / s.h) * z
            sw, sh = max(s.W, round(s.w * k / 2) * 2), max(s.H, round(s.h * k / 2) * 2)
            x, y = min(max(round(cx * sw - s.W / 2), 0), sw - s.W), min(max(round(cy * sh - s.H / 2), 0), sh - s.H)
            s.pipe = subprocess.Popen(["ffmpeg", "-v", "fatal", "-ss", f"{s.start:.4f}", "-i", str(s.path), "-an", "-vf", f"scale={sw}:{sh}:flags=lanczos:in_color_matrix=bt709:out_range=full,crop={s.W}:{s.H}:{x}:{y}",
                                       "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], stdout=subprocess.PIPE)
        b = s.pipe.stdout.read(s.W * s.H * 3)
        if len(b) < s.W * s.H * 3:
            return False
        s.i += 1
        s.buf[s.i] = np.frombuffer(b, np.uint8).reshape(s.H, s.W, 3)
        for k in [k for k in s.buf if k < min(s.low, s.i)]:               # 用过的马上放掉，一格就 6MB
            del s.buf[k]
        return True

    def frames(s, a, b):
        """第 a 格的原图（整数格，跟踪用）。"""
        i = s.low = max(int(math.floor(a + .5)), 0)
        while s.i < i and s._next():
            pass
        i = min(max(i, min(s.buf)), s.i)
        return s.buf[i].copy(), [i]

    def at(s, a, b, go=0.):
        """快门从素材第 a 格开到第 b 格（小数）。慢：生出中间那一格，不会一顿一顿。快：把一路上的每一格沿着动的方向抹开。go = 这段路每格大约走几个画面宽。"""
        s.low = int(a)
        while s.i < math.ceil(b) and s._next():
            pass
        lo, hi = min(s.buf), s.i
        a, b = min(max(a, lo), hi), min(max(b, lo), hi)
        m = (a + b) / 2
        if b - a < 1.15:
            i = min(int(m), hi)
            if not s.smooth:                                          # 用真的那一格：脸、手的边上不会被拉歪，也比较利。遮罩也只拿这一格的
                return s.buf[i].copy(), float(i)
            im = s.buf[i] if i >= hi else s.slow.between(i, s.buf[i], i + 1, s.buf[i + 1], m - i)
            return (im if im.flags.writeable else im.copy()), m       # 几乎没动的时候拿到的就是原来那一格，后面还要在上面画字，一定要另存一份
        per = min(6, max(1, math.ceil(go * s.W / 5)))                 # 每两格之间补几张
        n = min(34, max(3, math.ceil((b - a) * per)))
        z = 2 if go * s.W * (b - a) > 110 else 1                      # 糊得很长的那几格，用一半大小去抹：看不出分别，快四倍
        w, h = s.W // z, s.H // z
        gx, gy = mo._xy(w, h)
        o, last = np.zeros((h, w, 3), np.float32), (None, None, None)
        for q in np.linspace(a, b, n):
            i = min(int(q), hi)
            f = float(q - i)
            if last[0] != i:
                last = i, s.buf[i] if z == 1 else cv.resize(s.buf[i], (w, h), interpolation=cv.INTER_AREA), None
            im = last[1]
            if f > .06 and i < hi:
                if last[2] is None:
                    last = i, im, cv.resize(s.fast.pair(i, s.buf[i], i + 1, s.buf[i + 1])[0], (w, h), interpolation=cv.INTER_LINEAR) / (s.fast.k * z)
                im = cv.remap(im, gx - f * last[2][..., 0], gy - f * last[2][..., 1], cv.INTER_LINEAR, borderMode=cv.BORDER_REFLECT_101)
            cv.accumulate(im, o)
        o = np.rint(o / n).astype(np.uint8)
        return (o if z == 1 else cv.resize(o, (s.W, s.H), interpolation=cv.INTER_CUBIC)), m

    def grow(s, t):
        k = max(i for i, (_, a) in enumerate(s.st) if t >= a or i == 0)
        im, a = s.st[k]
        d = s.shot.get("grow_sec", .32)                                 # 0 = 直接换（一拍一张，跟着鼓点跳）
        if k == 0 or t >= a + d:
            return im.copy()
        y = np.arange(s.H, dtype=np.float32)[:, None]
        p = smooth((t - a) / d)
        if s.shot.get("reveal") == "fade":                              # 白天慢慢变晚上：先过一下亮，再暗下来
            o = s.st[k - 1][0].astype(np.float32) * (1 - p) + im * p
            return np.clip(o * (1 + .28 * math.sin(math.pi * p)), 0, 255).astype(np.uint8)
        m = np.clip((y - (s.H * (1.06 - 1.16 * p) + s.edge[None])) / 60 + .5, 0, 1)
        o = s.st[k - 1][0] * (1 - m[..., None]) + im * m[..., None]
        glow = np.exp(-((m - .5) / .28) ** 2)[..., None] * 46 * (1 - abs(2 * p - 1) ** 3)     # 交界处的灰尘
        return np.clip(o + glow, 0, 255).astype(np.uint8)

    def close(s):
        if s.pipe:
            s.pipe.kill()
            s.pipe.stdout.close()
            s.pipe.wait()


# ---------- 快慢 ----------
def follow(M, n, fps):
    """map = [[镜头第几秒, 素材第几秒], …]：讲到哪里，画面就走到哪里。中间直线连，转角顺一下，忽快忽慢才不会一顿一顿。"""
    M, k = np.asarray(M, np.float64), 8
    r = round(.13 * fps * k)
    t = np.arange(-r, (n + 1) * k + r + 1) / (fps * k)
    y = np.interp(t, M[:, 0], M[:, 1])
    for side, (a, b) in ((t < M[0, 0], M[:2]), (t > M[-1, 0], M[-2:])):          # 头尾照原来的速度延长
        y[side] = (a if a[0] == M[0, 0] else b)[1] + (t[side] - (a if a[0] == M[0, 0] else b)[0]) * (b[1] - a[1]) / (b[0] - a[0])
    w = np.hanning(2 * r + 3)[1:-1]
    return np.convolve(y, w / w.sum(), "valid")[::k][:n + 2]


# ---------- 接点 ----------
CUTS = ["cut", "go", *fx.STILL[1:], *fx.WAY, *fx.ALIAS]
SOUND_OF = {"go": "whoosh", "flash": "flash", "slam": "boom", "push": "zoom", "pull": "zoom", "whip_l": "whoosh", "whip_r": "whoosh2", "whip_u": "whoosh", "whip_d": "whoosh2", "roll": "spin", "roll_l": "spin", "bank_l": "whoosh", "bank_r": "whoosh2", "wipe": "swipe", "vanish": "suck", "appear": "zap", "swap": "zap", "pillar": "whoosh"}
RAMP = {"flat": (0, 0), "u": (1, 1), "fsf": (1, 1), "fs": (1, 0), "sf": (0, 1)}                   # 头、尾要不要加速


@functools.lru_cache(64)
def _own(f, crop, size, cache):
    q = pathlib.Path(cache) / f"path5-{hashlib.md5(f'{f}|{os.path.getsize(f)}|{os.stat(f).st_mtime_ns}'.encode()).hexdigest()[:12]}.npz"
    if not q.exists():
        m, fps, deep = mo.path_of(f)
        t = q.with_name(f"{q.stem}-{os.getpid()}.npz")
        np.savez(t, m=m, fps=fps, deep=deep, wh=mo.size_of(f)[:2])
        os.replace(t, q)
    z = np.load(q)
    m, (w, h), (W, H) = z["m"].copy(), z["wh"], size
    m[:, :2] *= fx.K * w / math.sqrt((w * w + h * h) / 12)              # 素材自己的宽高 → 成片的「画面宽」
    m[:, 2:] *= max(W / w, H / h) * crop * w / W
    return m, float(z["fps"]), len(m) / float(z["fps"])


def own(p, d):
    """这支素材自己怎么走（每一格：放大、转、右、下，画面宽/秒），一秒几格，一共几秒。照片没有。"""
    if "src" not in d or pathlib.Path(d["src"]).suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"):
        return None
    return _own(str((p["_base"] / d["src"]).resolve()), float((d.get("crop") or (.5, .5, 1.))[2]), tuple(p.get("size", [1080, 1920])), str(p["_cache"]))


def walked(p, k, side, sec):
    """空屋变装修的镜头，镜头自己走进去：头 / 尾那几格，画面往哪里走、走了多远（放大, 转, 右, 下）。"""
    import furnish as fu
    d = p["shots"][k]
    w, T = fu.path_of(d), d["_n"] / p["fps"]
    a, b = (w.seen(x) for x in ((0, min(sec, T)) if side == "in" else (max(0, T - sec), T)))
    return np.array([math.log(b[0] / a[0]) * fx.K, 0., b[1] - a[1], b[2] - a[2]])


def is_go(kind):
    return kind == "go" or fx.name_of(kind) in fx.WAY


def times(p, k, raw=False):
    """第 k 个镜头每一格要拿素材的第几格（从 in 算起，小数；多一个头一个尾）。照片回 None，第二个是「走到第几成」。
    看不见的接点两边方向不一样（往前飞，接上往旁边走），接的那一刻先收慢，再走起来，不会一格之内硬转弯。头尾两格不变，隔壁才对得上。raw = 还没有收的。"""
    pos, prog = _times(p, k, raw)
    d, S, n, fps = p["shots"][k], p["shots"], p["shots"][k]["_n"], p["fps"]
    if raw or pos is None or d.get("ramp") == "fly" or d.get("_lips"):
        return pos, prog
    t, te, w = (np.arange(n) + .5) / fps, min(.3, .45 * n / fps), np.ones(n)
    ease = lambda x: np.clip(x, 0, 1) ** 2 * (3 - 2 * np.clip(x, 0, 1))
    if k and d.get("cut") == "join":
        c = turn(p, k)
        w *= c + (1 - c) * ease(t / te)
    if k + 1 < len(S) and S[k + 1].get("cut") == "join":
        c = turn(p, k + 1)
        w *= c + (1 - c) * ease((n / fps - t) / te)
    v = np.diff(pos) * w
    if w.min() < .97 and v.sum() > 1e-6:
        pos = pos[0] + np.concatenate([[0], np.cumsum(v * (pos[-1] - pos[0]) / v.sum())])
    return pos, prog


def turn(p, k):
    """第 k 刀是看不见的接：前后两个镜头是不是往同一个方向走。1 = 同方向，不用慢；0.2 = 刚好相反，要收到几乎停才掉头。"""
    a, b = tail(p, k - 1, "out", raw=True) + push_of(p, k - 1, "out"), tail(p, k, "in", raw=True) + push_of(p, k, "in")
    na, nb = np.linalg.norm(a), np.linalg.norm(b)
    return 1. if min(na, nb) < .02 else float(np.clip((1 + a @ b / (na * nb)) / 2, .2, 1))


def push_of(p, k, side, sec=.30):
    """cam 写的那一份：头 / 尾那几格后期自己加了多少运镜（放大, 转, 右, 下）。"""
    d, n, fps = p["shots"][k], p["shots"][k]["_n"], p["fps"]
    c = d.get("cam") or {}
    if not c or d.get("ramp") == "fly":
        return np.zeros(4)
    r = min(n, round(sec * fps)) / n
    g = lambda q, x, v: float(np.interp(x, np.linspace(0, 1, len(c[q])), c[q])) if q in c else v
    at = lambda x: np.array([math.log(g("z", x, 1.)) * fx.K, math.radians(g("r", x, 0.)) * fx.K, g("x", x, 0.), g("y", x, 0.)])
    return at(r) - at(0) if side == "in" else at(1) - at(1 - r)


def _times(p, k, raw=False):
    d, fps, n = p["shots"][k], p["fps"], p["shots"][k]["_n"]
    T, S = n / fps, p["shots"]
    lips = d.get("_lips")
    inn, out = RAMP.get(d.get("ramp"), (int(k > 0 and is_go(d.get("cut", "cut"))), int(k + 1 < len(S) and is_go(S[k + 1].get("cut", "cut")))))
    if lips:
        inn = out = 0
    pw = d.get("power", 1.)
    prog = mo.curve(n, fps, inn * pw, out * pw)
    q = own(p, d)
    if q is None:
        return None, prog
    m, f, whole = q
    if d.get("ramp") == "fly" and "map" not in d:                              # 从 A 飞到 B：两头跟隔壁镜头一样快，不会起飞时扯一下、落地时先停死再动
        i0 = int(round(float(d.get("in", 0)) * f))
        c = m[i0:i0 + int(round(float(d["span"]) * f))] if "span" in d else m[i0:]
        ends = (.28, .28) if raw else [pace(p, k - 1, "out") if k else .28, pace(p, k + 1, "in") if k + 1 < len(S) else .28]
        return mo.flight(c, f, n, fps, float(d.get("peak", .36)), *ends), prog
    if "map" in d:
        t = np.maximum(follow(d["map"], n, fps) - float(d.get("in", max(0, d["map"][0][1] - .08))), 0) * f
        return t[:n + 1], np.linspace(0, 1, n + 1)
    i0 = int(round(float(d.get("in", 0)) * f))
    left = max(.04, whole - i0 / f)
    v = mo.speed(m[i0:])
    if "span" in d:
        span = min(float(d["span"]), left)
    elif lips:
        span = T
    elif inn or out:
        span = min(left, 2.5 * (T + 1.96 * inn + 1.93 * out))
    else:                                                               # 没有加速的镜头：素材走得太慢就放快一点，最多 2.2 倍，画面才不会像照片
        span = min(left, T * min(2.2, max(1., .15 / max(.01, float(np.median(v[:max(4, int(T * f))]))))))
    c = m[i0:i0 + max(2, int(round(span * f)))]
    if not (inn or out):
        return np.linspace(0, 1, n + 1) * span * f, prog
    return mo.retime(c, n, fps, inn * pw, out * pw, d.get("by", "path" if float(np.median(mo.speed(c))) > .015 else "time")), prog


def pace(p, k, side):
    """这个镜头头 / 尾那 0.1 秒，画面走多快（画面宽 / 秒）。"""
    d = p["shots"][k]
    if d.get("ramp") == "fly" and "map" not in d:
        return .28
    q, (pos, _) = own(p, d), times(p, k)
    cam = np.linalg.norm(push_of(p, k, side, .12) + (walked(p, k, side, .12) if "furnish" in d else 0)) / .12
    if q is None or pos is None:
        return float(np.clip(max(.10, cam), .05, .7))
    i0 = float(d.get("in", max(0, d["map"][0][1] - .08) if "map" in d else 0)) * q[1]
    r = max(2, min(len(pos) - 1, round(.12 * p["fps"])))
    a, b = (pos[0], pos[r]) if side == "in" else (pos[-1 - r], pos[-1])
    c = np.concatenate([[0], np.cumsum(mo.speed(q[0]))]) / q[1]
    go = np.interp([i0 + a, i0 + b], np.arange(len(c)), c)
    c = turn(p, k if side == "in" else k + 1) if p["shots"][k if side == "in" else k + 1].get("cut") == "join" else 1.        # 要转弯的，接的那一刻收得比这 0.1 秒的平均还慢
    return float(np.clip(max(cam, (go[1] - go[0]) / (r / p["fps"])) * (.6 + .4 * c), .05, .7))


def tail(p, k, side, sec=.30, raw=False):
    """这个镜头头 / 尾那 0.3 秒，画面自己往哪里走、走了多远：(放大, 转, 右, 下)。"""
    d = p["shots"][k]
    q, (pos, _) = own(p, d), times(p, k, raw)
    if q is None or pos is None:
        return walked(p, k, side, sec) if "furnish" in d else np.zeros(4)
    m, f, _ = q
    i0 = float(d.get("in", max(0, d["map"][0][1] - .08) if "map" in d else 0)) * f
    r = max(1, min(len(pos) - 1, round(sec * p["fps"])))
    a, b = (pos[0], pos[r]) if side == "in" else (pos[-1 - r], pos[-1])
    c = np.concatenate([[[0] * 4], np.cumsum(m[:, :4], 0)]) / f
    at = lambda x: np.array([np.interp(i0 + x, np.arange(len(c)), c[:, j]) for j in range(4)])
    return at(b) - at(a)


@functools.lru_cache(None)
def _joint(key, k):
    p = PLANS[key]
    d = p["shots"][k]
    kind = fx.name_of(d.get("cut", "cut"))
    if not is_go(kind):
        return kind, np.zeros(4), 0., 0., (.5, .5), (.5, .5)
    a, b = tail(p, k - 1, "out"), tail(p, k, "in")
    if kind == "go":                                                    # 照上一个镜头自己走的方向冲出去；它几乎没动，就照下一个镜头的；都没动就往前推
        v = a if np.linalg.norm(a) > .05 else b if np.linalg.norm(b) > .05 else np.array([1., 0, 0, 0])
        v = np.where(np.abs(v) < .35 * np.abs(v).max(), 0, v)
        way = v / np.linalg.norm(v)
        if np.abs(way[2:]).max() > .8:                                  # 素材自己是横着 / 直着扫的：照甩镜的方法接
            kind = ("whip_l" if way[2] < 0 else "whip_r") if abs(way[2]) > abs(way[3]) else "whip_u" if way[3] < 0 else "whip_d"
    else:
        way = np.array(fx.WAY[kind], np.float64)
    if kind.startswith("whip"):
        return kind, np.array(fx.WAY[kind], np.float64), 1., 1., (.5, .5), (.5, .5)
    pw = d.get("cut_power", 1.)                                          # 一个数字，或 [刀前, 刀后]
    pa, pb = pw if isinstance(pw, list) else (pw, pw)
    more = lambda own_far, full, pw: pw * min(1., max(0., 1 - max(0., float(own_far @ way) / np.linalg.norm(way)) / full))          # 素材自己走掉的不用再补
    aim = lambda v: (float(np.clip(.5 - v[2] * fx.K / v[0], .25, .75)), float(np.clip(.5 - v[3] * 9 / 16 * fx.K / v[0], .3, .7))) if abs(v[0]) > .04 else (.5, .5)
    return kind, way, more(a, mo.FAR_OUT, pa), more(b, mo.FAR_IN, pb), tuple(p["shots"][k - 1].get("out_at", aim(a))), tuple(d.get("cut_at", aim(b)))


PLANS = {}


def joint(p, k):
    """第 k 个镜头前面那一刀：(种类, 方向, 刀前还要补几成, 刀后还要补几成, 刀前对准哪里, 刀后对准哪里)。"""
    if not 0 < k < len(p["shots"]):
        return "cut", np.zeros(4), 0., 0., (.5, .5), (.5, .5)
    PLANS[id(p)] = p
    return _joint(id(p), k)


def line_up(a, b):
    """把 a 对到 b 上面（同一个画面，差一点点）：回传 (3×3, 三个颜色各乘多少, 每一点还差多少)。对不上就不动。
    近的东西和远的东西差得不一样多（平台动了，楼下的城市没动），一个 3×3 对不完，剩下的一点一点对。"""
    H, gain = _whole(a, b)
    x = np.clip(cv.warpPerspective(a, H, (a.shape[1], a.shape[0]), **fx.MIRROR) * gain, 0, 255).astype(np.uint8)
    D, left = field(b, x, .05)
    return H, gain, D if left < .95 else None


def alike(a, b, H, gain):
    """接点两边是不是同一个画面：回传 (整张对好以后还差多少颜色, 局部还要推多远，画面宽的几分之几)。真的接得上的差 6 以下、推 2.4% 以下；不同机位的差 20 以上、推 5% 以上，硬扭的话楼会弯。"""
    x = np.clip(cv.warpPerspective(a, H, (a.shape[1], a.shape[0]), **fx.MIRROR) * gain, 0, 255).astype(np.uint8)
    D, _ = field(b, x, .05)
    k = a.shape[1] / 180
    soft = lambda u: cv.GaussianBlur(u, (0, 0), k).astype(np.float32)
    return float(np.abs(soft(x) - soft(b)).mean()), float(np.percentile(np.hypot(D[..., 0], D[..., 1]), 95))


def plate_up(a, b, who):
    """没有人的那张（a）对到有人的那一格（b）上面，只看人以外的地方：回传 (摆好的图, 房间还差多少颜色, 放大几倍)。
    同一个取景的几乎不用动；拿整间房的照片去配近镜，对不上就不硬扭，照实讲差多少（检查的时候会叫你重做一张）。"""
    m = pp.hole(who)
    keep, k3 = m < .02, m[..., None]
    if keep.mean() < .03:
        return a, 99., 1.
    ref = cv.GaussianBlur(b, (0, 0), b.shape[1] / 180).astype(np.float32)
    off = lambda x: float(np.median(np.abs(cv.GaussianBlur(x, (0, 0), b.shape[1] / 180).astype(np.float32) - ref).mean(-1)[keep]))
    def tone(x):
        g = np.clip((b[keep].astype(np.float32).mean(0) + 1) / (x[keep].astype(np.float32).mean(0) + 1), .72, 1.38)
        return np.clip(x * g, 0, 255).astype(np.uint8)
    got = []
    for H in (np.eye(3), _whole(a, b, 1.6)[0]):
        x = tone(cv.warpPerspective(a, H, (b.shape[1], b.shape[0]), **{**fx.MIRROR, "flags": cv.INTER_CUBIC}))
        got.append((off(x), float(np.linalg.svd(H[:2, :2])[1].max()), x))
    o, z, x = min(got, key=lambda v: v[0])
    D, _ = field(b, np.rint(x * (1 - k3) + b * k3).astype(np.uint8), .05)       # 人那一块先当作一样，不然边上会给人拉歪
    far = np.percentile(cv.resize(np.hypot(D[..., 0], D[..., 1]), (b.shape[1], b.shape[0]))[keep], 95)
    if far < .016:
        y = tone(nudge(x, D))
        if off(y) < o - .15:
            o, x = off(y), y
    return x, o, z


def field(a, b, soft=.02):
    """a 的每一点，要去 b 的哪里找同一点：回传 (位移，画面宽的几分之几；对过去以后还差多少 ÷ 原本差多少)。抹平过，画面不会扭。"""
    h = round(270 * a.shape[0] / a.shape[1])
    ga, gb = (cv.cvtColor(cv.resize(x, (270, h), interpolation=cv.INTER_AREA), cv.COLOR_BGR2GRAY) for x in (a, b))
    f = cv.DISOpticalFlow_create(cv.DISOPTICAL_FLOW_PRESET_MEDIUM).calc(ga, gb, None)
    g = cv.GaussianBlur(ga, (0, 0), 1).astype(np.float32)
    e = cv.magnitude(cv.Sobel(g, cv.CV_32F, 1, 0), cv.Sobel(g, cv.CV_32F, 0, 1)) + .5                 # 墙、天空看不出动多少，照旁边有花纹的地方
    D = np.clip(cv.GaussianBlur(f * e[..., None], (0, 0), 270 * soft) / cv.GaussianBlur(e, (0, 0), 270 * soft)[..., None], -12, 12) / 270
    off = lambda x: float(np.abs(x.astype(np.float32) - ga).mean())
    return D, off(nudge(gb, D)) / (off(gb) + .05)


def nudge(im, D):
    """照 field 量出来的位移，把 im 推过去。"""
    h, w = im.shape[:2]
    d = cv.resize(D, (w, h), interpolation=cv.INTER_LINEAR) * w
    x, y = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    return cv.remap(im, x + d[..., 0], y + d[..., 1], cv.INTER_LINEAR if w < 400 else cv.INTER_CUBIC, borderMode=cv.BORDER_REFLECT_101)


def _whole(a, b, far=.35):
    g = [cv.cvtColor(cv.resize(x, None, fx=.5, fy=.5, interpolation=cv.INTER_AREA), cv.COLOR_BGR2GRAY) for x in (a, b)]
    f = cv.SIFT_create(2500)
    (k1, d1), (k2, d2) = (f.detectAndCompute(x, None) for x in g)
    H, gain = np.eye(3), np.clip((b.reshape(-1, 3).mean(0) + 1) / (a.reshape(-1, 3).mean(0) + 1), .8, 1.25)
    if d1 is None or d2 is None or len(k1) < 12 or len(k2) < 12:
        return H, gain
    ok = [q for q, r in (x for x in cv.BFMatcher().knnMatch(d1, d2, k=2) if len(x) == 2) if q.distance < .75 * r.distance]
    if len(ok) < 24:
        return H, gain
    room, few = {}, []                                               # 每一小块最多五个点，不然只对到花纹最多的那一角
    for x in sorted(ok, key=lambda x: x.distance):
        c = tuple(int(v * 2 / a.shape[1] * 9) for v in k1[x.queryIdx].pt)
        room[c] = room.get(c, 0) + 1
        if room[c] <= 5:
            few.append(x)
    for few in (few, ok):                                            # 平均挑的那批对不上，再用全部试一次
        if len(few) < 24:
            continue
        p, q = np.float32([k1[x.queryIdx].pt for x in few]) * 2, np.float32([k2[x.trainIdx].pt for x in few]) * 2
        M, inl = cv.estimateAffine2D(p, q, None, cv.RANSAC, 4.)
        if M is not None and inl.sum() >= 20 and np.all(np.abs(np.linalg.svd(M[:, :2])[1] - 1) < far):   # 隔壁镜头自己推近过，大小会差一截
            H[:2] = M
            break
    return H, gain


# ---------- 抠人、跟踪 ----------
def _here(f):
    """档案真的在这台电脑里（不是只剩云端的空壳）。"""
    return f.exists() and not away(f)


def _craft():
    """抠人的小工具在哪里。用过一次就在这台电脑留一份：帮手放在云端硬盘，档案变回「只在云端」的时候也照样能用。"""
    names, mine = ("vision_fallback.py", "personmatte"), pathlib.Path.home() / ".cache/video-craft/tools"
    ds = [d for d in (HERE.parents[1] / "video-craft/tools", pathlib.Path.home() / ".claude/skills/video-craft/tools", mine) if (d / names[0]).exists()]
    for d in ds:
        if all(_here(d / f) for f in names if (d / f).exists()):
            if d != mine:
                mine.mkdir(parents=True, exist_ok=True)
                for f in names:
                    if (d / f).exists() and (not (mine / f).exists() or (mine / f).stat().st_size != (d / f).stat().st_size):
                        shutil.copyfile(d / f, mine / f)
            return d
    if not ds:
        raise SystemExit("人后字要抠人，请先装 video-craft 帮手。")
    try:                                                             # 帮手放在云端硬盘：读一次就会下载回来
        for f in ("vision_fallback.py", "personmatte"):
            if (ds[0] / f).exists():
                (ds[0] / f).read_bytes()
        return ds[0]
    except OSError:
        raise SystemExit(f"抠人工具还在云端，没有下载到这台电脑：{ds[0]}\n请在 Finder 对 video-craft 这个文件夹按右键，选「立即下载 / 可离线使用」，再跑一次。")


def mattes(src, start, count, cache):
    """抠人遮罩（540 宽的灰阶图，存在 plan 旁边的 .cache）。"""
    key = hashlib.md5(f"{src}|{os.path.getsize(src)}|{start:.3f}|{count}".encode()).hexdigest()[:12]
    d = cache / f"matte-{key}"
    if d.exists() and len(list(d.glob("*.png"))) >= max(1, count - 2):
        return d
    d.mkdir(parents=True, exist_ok=True)
    tools = _craft()
    sys.path.insert(0, str(tools))
    from vision_fallback import mask, use_native
    with tempfile.TemporaryDirectory() as t:
        os.makedirs(t + "/i")
        os.makedirs(t + "/o")
        if pathlib.Path(src).suffix.lower() in STILLS:             # 照片只有一格
            q = need(pathlib.Path(src))
            imwrite(pathlib.Path(t + "/i/00000.jpg"), cv.resize(q, (720, round(720 * q.shape[0] / q.shape[1])), interpolation=cv.INTER_AREA))
        else:
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{start:.4f}", "-i", str(src), "-frames:v", str(count), "-vf", "scale=720:-2", "-start_number", "0", "-q:v", "3", t + "/i/%05d.jpg"], check=True)
        b = tools / "personmatte"
        if use_native(str(b)):
            if not os.access(b, os.X_OK):                        # 装 skill 时常会掉了可执行权限：复制一份到缓存再开
                c = pathlib.Path.home() / ".cache/video-craft/personmatte"
                c.parent.mkdir(parents=True, exist_ok=True)
                if not c.exists() or c.stat().st_size != b.stat().st_size:
                    shutil.copyfile(b, c)
                c.chmod(0o755)
                b = c
            subprocess.run([str(b), t + "/i", t + "/o"], check=True, stdout=subprocess.DEVNULL)
        else:
            for f in sorted(os.listdir(t + "/i")):
                mask(f"{t}/i/{f}", "person").save(f"{t}/o/{f[:-4]}.png")
        for f in sorted(os.listdir(t + "/o")):
            m = imread(f"{t}/o/{f}", 0)
            m = cv.resize(m, (540, round(540 * m.shape[0] / m.shape[1])), interpolation=cv.INTER_AREA)
            imwrite(d / f, cv.GaussianBlur(cv.erode(m, np.ones((2, 2), np.uint8)), (0, 0), .7))
    return d


def fronts(src, start, count, cache):
    """从镜头前面扫过去的东西（叶子、柱子、门框）：颜色暗，又比后面的天空、墙、水跑得快。存成遮罩，字会躲到它后面。镜头写 front = true 才会算。"""
    key = hashlib.md5(f"front1|{src}|{os.path.getsize(src)}|{start:.3f}|{count}".encode()).hexdigest()[:12]
    d, w = cache / f"front-{key}", 360
    if d.exists() and len(list(d.glob("*.png"))) >= max(1, count - 2):
        return d
    d.mkdir(parents=True, exist_ok=True)
    c = cv.VideoCapture(str(src))
    h = round(w * c.get(cv.CAP_PROP_FRAME_HEIGHT) / c.get(cv.CAP_PROP_FRAME_WIDTH) / 2) * 2
    c.release()
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{start:.4f}", "-i", str(src), "-frames:v", str(count), "-vf", f"scale={w}:{h}:flags=area", "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True, check=True).stdout
    g = np.frombuffer(raw, np.uint8).reshape(-1, h, w)
    n, dis, ss = len(g), cv.DISOpticalFlow_create(cv.DISOPTICAL_FLOW_PRESET_MEDIUM), lambda x, a, b: smooth_((x - a) / (b - a))
    none = np.zeros((h, w), np.float32)

    def like(i, j):                                                  # 每一点是不是跟扫过去那样东西走同一个方向、一样快
        v, lit, dark = dis.calc(g[i], g[j], None) / w, g[i] > 97, g[i] < 77
        v = v - (np.median(v[lit], 0) if lit.mean() > .08 else 0)
        hot = dark & (np.linalg.norm(v, axis=2) > .03)
        q = np.median(v[hot], 0) if hot.mean() >= .012 else np.zeros(2)
        m = float(np.hypot(*q))
        return none if m < .025 else (ss(v @ q / m ** 2, .30, .65) * (1 - ss(np.abs(v[..., 0] * q[1] - v[..., 1] * q[0]) / m ** 2, .5, .9))).astype(np.float32)
    a = [np.rint(255 * cv.blur(np.mean([like(i, j) for j in (i + 1, i - 1) if 0 <= j < n] or [none], 0), (9, 9))).astype(np.uint8) for i in range(n)]
    box = lambda x: cv.blur(x, (21, 21))
    for i in range(n):
        lum = g[i].astype(np.float32) / 255
        m = ss((np.mean(a[max(0, i - 1):i + 2], 0) + a[i]) / 510, .22, .50) * (1 - ss(lum, .24, .40))
        m = cv.morphologyEx(m.astype(np.float32), cv.MORPH_CLOSE, np.ones((5, 5), np.uint8))
        u, v = box(lum), box(m)                                       # 照着原图的边把遮罩修准
        k = (box(lum * m) - u * v) / (box(lum * lum) - u * u + 2e-3)
        imwrite(d / f"{i:05d}.png", np.rint(255 * np.clip((box(k) * lum + box(v - k * u)) * 1.15 - .06, 0, 1)).astype(np.uint8))
    return d


def track(rd, count, region, ref, mats, W, H):
    """跟住一个平面（地面 / 墙面 / 模型）。回传每一格的 3×3：ref 那一格的位置 → 这一格的位置。"""
    fr, k = [], .5
    for i in range(count):
        f, _ = rd.frames(i, i)
        fr.append(cv.cvtColor(cv.resize(f, None, fx=k, fy=k, interpolation=cv.INTER_AREA), cv.COLOR_BGR2GRAY))
    ref = min(max(ref, 0), count - 1)
    R = np.int32(np.asarray(region, np.float64) * [W * k, H * k])
    base = np.zeros(fr[0].shape, np.uint8)
    cv.fillPoly(base, [R], 255)

    def ok(i):
        m = base.copy()
        if mats:
            q = imread(mats / f"{i:05d}.png", 0)
            if q is not None:
                m[cv.dilate(cv.resize(q, m.shape[::-1]), np.ones((15, 15), np.uint8)) > 20] = 0
        return m
    lk = dict(winSize=(25, 25), maxLevel=4, criteria=(3, 40, .005))
    S = np.diag([k, k, 1])

    def go(order):
        out, M = {order[0]: np.eye(3)}, np.eye(3)
        for a, b in zip(order, order[1:]):
            p = cv.goodFeaturesToTrack(fr[a], 700, .008, 8, mask=ok(a), blockSize=7)
            if p is not None and len(p) > 20:
                q, s1, _ = cv.calcOpticalFlowPyrLK(fr[a], fr[b], p, None, **lk)
                r, s2, _ = cv.calcOpticalFlowPyrLK(fr[b], fr[a], q, None, **lk)
                g = (s1[:, 0] == 1) & (s2[:, 0] == 1) & (np.linalg.norm(r - p, axis=2)[:, 0] < .5)
                if g.sum() > 16:
                    h, _ = cv.findHomography(p[g], q[g], cv.RANSAC, 1.2)
                    if h is not None:
                        M = h @ M
            out[b] = M.copy()
        return out
    d = go(list(range(ref, count)))
    d.update(go(list(range(ref, -1, -1))))
    Hs = np.stack([np.linalg.inv(S) @ d[i] @ S for i in range(count)])
    Hs /= Hs[:, 2:, 2:]
    pad = np.concatenate([Hs[:1]] * 3 + [Hs] + [Hs[-1:]] * 3)                       # 轻轻顺一下，去掉一两格的抖
    w = np.exp(-.5 * (np.arange(-3, 4) / 1.1) ** 2)
    w /= w.sum()
    return np.stack([(pad[i:i + 7] * w[:, None, None]).sum(0) for i in range(count)])


# ---------- 字的进出 ----------
def life(it, t, end):
    """这个字在 t 秒的样子：透明、大小、位移（em）、字母状态、揭开。还没出现或已经走了就回 None。"""
    a, b = float(it.get("at", 0)), float(it.get("to", end))
    if t < a - 1e-6 or t >= b - 1e-6:
        return None
    q, r = t - a + float(it.get("early", 0)), b - t           # early：第一格就要看到字，当它早几格已经开始
    how, bye = it.get("in", "pop"), it.get("out", "cut" if b >= end - 1e-6 else "fade")
    o = dict(op=1., sc=1., dx=0., dy=0., q=q, letters=None, wipe=None, slide=0., lift=None, bob=0., rot=0., soft=0., tip=0., lit=0., burst=0., glide=None, calm=1.)
    if how in pt.GLIDE or bye in pt.GLIDE:                # 丝滑：一个一个字母滑，在 put 里面画
        o.update(glide=(r, how, bye), calm=smooth(q / .16) * (clamp(r / .12) if bye in pt.GLIDE else 1.))
    if how in pt.GLIDE:
        pass
    elif how == "pop":
        o.update(op=clamp(q / .06 + .35), sc=.62 + .38 * back(q / .17))
    elif how == "grow":
        o.update(op=clamp(q / .05 + .5), sc=.55 + .45 * out3(q / .14))
    elif how == "shrink":
        o.update(op=clamp(q / .06 + .3), sc=1 + .5 * (1 - out3(q / .24)))
    elif how == "rise":
        o.update(op=clamp(q / .12), dy=.35 * (1 - out3(q / .24)))
    elif how == "fade":
        o.update(op=clamp(q / .12))
    elif how == "wipe":
        o.update(wipe=clamp(q / it.get("sec", .30)))
    elif how == "slam":                                   # 从大到小砸下来，落地那一刻最快
        p = clamp(q / .10)
        o.update(op=clamp(p * 2.6), sc=1 + .95 * (1 - p * p))
    elif how == "smear":                                  # 从下面拖着残影冲上来
        o.update(op=clamp(q / .05), dy=1.5 * (1 - out5(q / .22)))
    elif how in ("slide", "slide_l", "slide_r"):
        o.update(slide=(1 - out5(q / .20)) * (-1 if how == "slide_l" else 1))
    elif how == "land":                                   # 从大一点点缩到位，缩过头一点点再回来：zoom 完有一点弹
        o.update(op=clamp(q / .07 + .25), sc=1 + (float(it.get("zoom", 1.12)) - 1) * math.exp(-q / .085) * math.cos(2 * math.pi * q / .46))
    elif how == "up":                                     # 陪衬的字：淡进来，同时升一点点
        o.update(op=smooth(q / .18), dy=.42 * (1 - out3(q / .34)))
    elif how == "mask":                                   # 从一条看不见的线下面升上来
        o.update(lift=out3(q / it.get("sec", .55)))
    elif how == "rush":                                   # 从旁边拖着残影冲进来，0.17 秒站稳
        o.update(op=clamp(q / .04 + .3), slide=-.42 * (1 - out5(q / .17)))
    elif how == "neon":                                   # 灯管亮起来：闪两下才稳
        o.update(op=float(np.interp(q, [0, .04, .07, .12, .15, .22, .26, .40], [.55, .7, .12, .12, .85, .35, .8, 1.])))
    elif how == "ignite":                                 # 灯点亮：先半透明，跟着亮过头，再收成一块实的颜色
        o.update(op=float(np.interp(q, [0, .034, .07], [.38, .55, 1.])), sc=1 + .05 * (1 - out3(q / .2)))
    elif how == "flicker":                                # 灯管接触不好：亮、灭、亮、灭、半亮，才稳
        o.update(op=(1., 0., 1., 0., 0., .5, .5, .5)[int(q * 30 + 1e-3)] if q < .266 else 1.)
    elif how == "ghost":                                  # 先半透明一格多，再变实
        o.update(op=.42 if q < .045 else 1.)
    elif how == "focus":                                  # 很糊、大一点，0.13 秒对到焦
        o.update(op=clamp(q / .05 + .35), sc=1 + .30 * (1 - out3(q / .15)), soft=.42 * (1 - out3(q / .14)))
    elif how == "tumble":                                 # 从脚边翻着跟斗上来，越来越大，落在位置上
        p = out3(q / it.get("sec", .5))
        o.update(op=clamp(q / .06 + .3), sc=.30 + .70 * back(p, .8), rot=-400 * (1 - p), dx=-.9 * math.sin(math.pi * p), dy=it.get("from_y", 2.6) * (1 - p))
    elif how == "fall":                                   # 一个很大的字从上面掉下来：先半透明，带残影，落地歪一点点就正回来
        p = out3(q / .17)
        o.update(op=.45 if q < .05 else 1., dy=-1.25 * (1 - p), sc=1 + .10 * (1 - p), rot=-5. * (1 - p) if q < .2 else 0.)
    elif how in ("drop", "letters", "type", "pop_l", "ghosts"):
        o.update(letters={"letters": "rise", "pop_l": "pop"}.get(how, how))
    if bye == "fade" and r < .12:
        o["op"] *= r / .12
    elif bye == "up" and r < .20:
        o["op"] *= r / .20
        o["dy"] -= .5 * (1 - r / .20) ** 2
    elif bye == "through" and r < .20:                    # 镜头从字中间穿过去
        p = 1 - r / .20
        o["sc"] *= 1 + 2.6 * p * p
        o["op"] *= 1 - p ** 3
    elif bye == "fling" and r < .13:                      # 往右边甩出去
        p = 1 - r / .13
        o["slide"] += .75 * p ** 3
        o["op"] *= 1 - .65 * p
    elif bye == "tip" and r < .20:                        # 往后倒下去
        o["tip"] = (1 - r / .20) ** 1.6
        o["op"] *= min(1., r / .05)
    if it.get("bloom"):                                   # 会发光的字：平时一点光，点亮那一下亮过头（flare = 开始以后第几秒，hold = 亮多久）
        f = float(it.get("flare", {"ignite": .10, "focus": .06, "flicker": .27, "type": .045 * len(str(it.get("t", ""))) + .06, "pop_l": .3}.get(how, .05)))
        x, hold = q - f, float(it.get("hold", .30 if how == "ignite" else .10))
        burst = 0. if x < 0 else smooth(x / .05) if x < hold else math.exp(-(x - hold) / .12)
        o["lit"] = (1. if q > f else .45) * o["op"] + burst * float(it.get("flare_power", 2.9))
        o["burst"] = burst
        if r < .06 and b < end - 1e-6:
            o["lit"] *= r / .06
    if it.get("bob"):                                     # 落地以后自己上下弹一下（画面高的几分之几）
        o["bob"] = float(it["bob"]) * ts.bounce(t - float(it.get("land", a)))
    o["sc"] *= 1 + float(it.get("push", .012)) * q        # 停着也慢慢变大一点点，不死板
    return o


BASE = pathlib.Path(".")


@functools.lru_cache(8)
def _texture(path):
    return need(path)


def fill_of(it, frame=None, dflt="#ffffff"):
    f = it.get("fill", dflt)
    if isinstance(f, str):
        if f.startswith("#"):
            return ("solid", f)
        return ("neg",) if f in ("neg", "difference") else ("map", *f.split("+"))      # 反相；"sea" 或 "sea+#1c49c9"
    if f[0] == "img":                                     # ["img", "水面.jpg", 亮度]：拿一张照片当花纹（河、树、砖）
        return ("tex", _texture(str(BASE / f[1])), f[2] if len(f) > 2 else 118)
    if f[0] == "tex" and frame is not None:               # ["tex", x, y, w, h, 亮度]：拿这一格画面的一块当花纹
        H, W = frame.shape[:2]
        x, y, w, h = (round(v * s) for v, s in zip(f[1:5], (W, H, W, H)))
        return ("tex", frame[y:y + h, x:x + w].copy(), f[5] if len(f) > 5 else 118)
    return ("grad", *f)


@functools.lru_cache(maxsize=512)
def _word(t, font, wght, it, track, width, cap, px, zh, tab, hollow=0., part=None, room=0.):
    return Word(t, font, wght, it, track, width, cap, px, zh, tab, hollow, part, room)


def word_of(it, W, H):
    k = {}
    if "w" in it:
        k["width"] = it["w"] * W
    elif "cap" in it:
        k["cap"] = it["cap"] * H
    else:
        k["cap"] = .05 * H
    return _word(it["t"], it.get("font", "round"), it.get("wght", 900), it.get("it", False), it.get("spacing", 0.), k.get("width"), k.get("cap"), None, it.get("zh", .92), it.get("tab", False), it.get("hollow", 0.), tuple(it["part"]) if it.get("part") else None,
                 max([{"slip": 2.4}.get(k, .75) for k in (it.get("in"), it.get("out")) if k in pt.GLIDE], default=0.))


def put(frame, it, t, end, M, W, H, person=None, keep=None, fps=25, moves=None, quiet=None):
    """M(sc, dx, dy, slide) → 3×3。处理进出场、动态模糊、遮挡。写了 count 就是会跑的数字：字号照最后那个数定，跑的时候不会忽大忽小。
    moves：画面自己带着字走（几个 3×3，平均起来就是糊）。quiet：给一个 list，就不画字，只记下字后面哪里要静一点（halo）。"""
    L = life(it, t, end)
    if L is None or quiet is not None and not it.get("halo"):
        return
    if "count" in it:
        a, b, fmt = *it["count"], it.get("fmt", "{:,}")
        it = {"font": "didone", "wght": 800, "tab": True, **it}
        px = word_of({**it, "t": fmt.format(b)}, W, H).px
        it = {**it, "t": pt.count((t - it.get("at", 0)) / it.get("sec", 1.), a, b, fmt)}
        w = _word(it["t"], it["font"], it["wght"], it.get("it", False), it.get("spacing", 0.), None, None, px, it.get("zh", .92), it["tab"], it.get("hollow", 0.))
    else:
        w = word_of(it, W, H)
    if keep is not None and isinstance(it.get("hide"), list):          # hide = [左, 上, 右, 下]：只有这一框里的楼可以挡字，云就挡不到
        x0, y0, x1, y1 = (round(v * k) for v, k in zip(it["hide"], (W, H, W, H)))
        box = np.ones_like(keep)
        box[y0:y1, x0:x1] = keep[y0:y1, x0:x1]
        keep = box
    st = pt.spoken(L["q"], it["when"]) if "when" in it else pt.letters(L["q"], len(w.glyphs), L["letters"], it.get("gap", .045), it.get("dur", .16)) if L["letters"] else None
    if L["glide"] and (L["q"] < .6 + max(float(it.get("spread", 0)), *it.get("says", [0.])) or L["glide"][0] < .2):
        r, how, bye = L["glide"]
        late = pt.said(it["t"], it["says"]) if it.get("says") else None
        late = late if late and len(late) == len(w.glyphs) else None
        c = 18 if "slip" in (how, bye) else 9             # 一格里面走过的地方平均起来，就是糊
        st = [pt.glide(len(w.glyphs), L["q"] + .6 * k / c / fps, r - .6 * k / c / fps, how, bye, it.get("spread"), late) for k in range(c)]
    bob = L["bob"] * H
    Ms = M(w, L["sc"], L["dx"] * w.px, L["dy"] * w.px + bob, L["slide"])
    if quiet is not None:
        q = moves[0] @ Ms if moves else Ms
        quiet.append((w, q, it["halo"] * min(1., L["op"]) * L["calm"] * it.get("op", 1.) * (L["lift"] if L["lift"] is not None else 1.)))
        return
    if L["slide"] > .02 or L["slide"] < -.02:
        P = life(it, max(float(it.get("at", 0)), t - 1 / fps), end)
        c = max(6, min(24, math.ceil(abs(P["slide"] - L["slide"]) * .7 * W / 9)))
        Ms = [M(w, L["sc"], L["dx"] * w.px, L["dy"] * w.px + bob, L["slide"] + (P["slide"] - L["slide"]) * k / c * .7) for k in range(c + 1)]
    else:                                                 # 字自己动得快的时候（砸下来、冲上来）也要糊
        N = life(it, min(t + .5 / fps, end - 1e-4), end) or L
        far = max(abs(N["sc"] - L["sc"]) * w.ink_w / 2, abs(N["dy"] - L["dy"]) * w.px)
        if far > 5:
            c = min(12, math.ceil(far / 5)) + 1
            Ms = [M(w, L["sc"] + (N["sc"] - L["sc"]) * k / c, L["dx"] * w.px, (L["dy"] + (N["dy"] - L["dy"]) * k / c) * w.px + bob, 0.) for k in range(c + 1)]
    if L["rot"] or L["tip"]:                              # 翻跟斗、往后倒：转在字自己身上
        def own_(o):
            cx, cy, a = w.pad + w.ink_w / 2, w.base - w.cap / 2, math.radians(o["rot"])
            R = T2(cx, cy) @ np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]]) @ T2(-cx, -cy)
            return pt.tip(w, o["tip"]) @ R
        N = life(it, min(t + .5 / fps, end - 1e-4), end) or L
        Ms = [M(w, L["sc"] + (N["sc"] - L["sc"]) * k, (L["dx"] + (N["dx"] - L["dx"]) * k) * w.px, (L["dy"] + (N["dy"] - L["dy"]) * k) * w.px + bob, 0.) @ own_({a: L[a] + (N[a] - L[a]) * k for a in ("rot", "tip")}) for k in np.linspace(0, 1, 7)]
    if moves:
        Ms = [S @ m for S in moves for m in (Ms if isinstance(Ms, list) else [Ms])][:40]
    sheen = None
    if "sheen" in it:
        s = (L["q"] - it["sheen"]) / .38
        sheen = s if 0 < s < 1 else None
    fill = fill_of(it, frame)
    if it.get("bloom"):
        c, v = it["bloom"]
        pt.bloom(frame, w, Ms, c, v * L["lit"], state=st, person=person if it.get("behind") else None, keep=keep if it.get("hide") else None, streak=L["burst"] * float(it.get("streak", 0.)))
        if fill[0] == "solid" and L["burst"] > .02:                       # 后面已经很亮的地方，字再亮就看不到了，颜色留着
            x, y = cv.perspectiveTransform(np.array([[[w.pad + w.ink_w / 2, w.base - w.cap / 2]]], np.float64), Ms[0] if isinstance(Ms, list) else Ms)[0, 0]
            a, b = max(8, round(w.ink_w * .3)), max(8, round(w.cap * .5))
            z = frame[max(0, int(y) - b):int(y) + b, max(0, int(x) - a):int(x) + a]
            fill = ("solid", pt.lamp(fill[1], 1.7 * L["burst"] * (1 - smooth((float(z.mean()) - 165) / 70 if z.size else 0))))
    under = frame.copy() if it.get("rim") and fill[0] == "map" else None
    if it.get("rim"):                                     # 描一圈边：rim = [颜色, 粗细（字号的几分之几）]。先画胖一圈的，字再盖上去，中间没有缝
        put(frame, {**{k: v for k, v in it.items() if k not in ("rim", "bloom", "pill", "halo", "sheen", "thick", "offset")}, "fill": it["rim"][0], "hollow": -it["rim"][1]}, t, end, M, W, H, person, keep, fps, moves)
    if it.get("pill"):                                    # 胶囊框：从一颗小圆往两边长开，字跟着露出来
        c, solid = it["pill"]
        p = out5((t - float(it.get("at", 0))) / .24)
        box = gt.Box(w, p, solid)
        at = [m @ box.at for m in (Ms if isinstance(Ms, list) else [Ms])]
        if it.get("bloom"):
            pt.bloom(frame, box, at, it["bloom"][0], it["bloom"][1] * L["lit"] * .8, person=person if it.get("behind") else None)
        draw(frame, box, at, ("solid", c), op=L["op"] * it.get("op", 1.), person=person if it.get("behind") else None, shadow=it.get("shadow", .38) * .8)
        if solid:
            fill = ("solid", it.get("on_pill", "#15181d"))
        k = w.pad + w.ink_w / 2
        st = [(clamp((p * (box.ink_w / 2 - .5 * w.cap) - abs(x + g.shape[1] / 2 - k)) / (.4 * w.cap) + .5), 0, 0, 1) for g, x, y in w.glyphs] if p < .995 and st is None else st
    draw(frame, w, Ms, fill, state=st, op=L["op"] * it.get("op", 1.), person=person if it.get("behind") else None, keep=keep if it.get("hide") else None,
         thick=round(it.get("thick", 0) * w.px), side=it.get("side"), shadow=0 if it.get("rim") else it.get("shadow", .38), glow=it.get("glow"), wipe=L["wipe"], lift=L["lift"], sheen=sheen, soft=L["soft"] * w.px * .5, offset=it.get("offset", 0), under=under)


# ---------- 版式：把好写的几行变成一个个词 ----------
def _stair(it, W, H):
    """一组 2–5 行的词，行和行叠一点（overlap），大小、粗细、直斜混着来。y = 整组的中心；写 top 就是最上面那条边。
    gap = 行和行之间留多少空（画面高的几分之几）；上一行有 g、p、y 这种往下伸的字母，会自动多留一点。"""
    rows = it["lines"]
    ws = [word_of({**it.get("all", {}), **r}, W, H) for r in rows]
    ov = it.get("overlap", .16)
    hs = [w.cap for w in ws]
    ys, y = [], 0.
    for i, h in enumerate(hs):
        if i:
            tail = hs[i - 1] * .32 if re.search("[gjpqy,]", rows[i - 1]["t"]) else 0
            y += hs[i - 1] / 2 + h / 2 + (it["gap"] * H + tail if "gap" in it else -ov * min(h, hs[i - 1])) + rows[i].get("dy", 0) * H
        ys.append(y)
    mid = (ys[0] - hs[0] / 2 + ys[-1] + hs[-1] / 2) / 2
    y0 = it["top"] + (mid - ys[0] + hs[0] / 2) / H if "top" in it else it.get("y", .5)
    for r, yy in zip(rows, ys):
        q = {**{k: it[k] for k in ("at", "to", "out", "behind", "hide", "follow", "rot") if k in it}, **it.get("all", {}), **r}
        yield {**q, "x": it.get("x", .5) + r.get("dx", 0), "y": y0 + (yy - mid) / H}


def _stack(it, W, H):
    """窄高大字一行一行出：靠左或靠右。hot = 第几行上色。"""
    ls, r = it["lines"], it.get("align", "l") == "r"
    cap, pitch, mx = it.get("cap", .100), it.get("pitch", 1.18), it.get("margin", .085)
    t0, step = it.get("at", 0), it.get("step", .32)
    for i, s in enumerate(ls):
        hot = i in (it["hot"] if isinstance(it.get("hot"), list) else [it.get("hot", -1)])
        q = {"t": s, "font": it.get("font", "cond"), "cap": cap, "x": 1 - mx if r else mx, "anchor": "r" if r else "l", "y": it.get("y", .4) + (i - (len(ls) - 1) / 2) * cap * pitch,
             "at": t0 + i * step, "in": it.get("in", "wipe"), "fill": it.get("hotfill", "sea+#1f7bff") if hot else it.get("fill", "#ffffff"), "shadow": it.get("shadow", .45)}
        yield {**{k: it[k] for k in ("to", "out", "behind", "hide") if k in it}, **q}


def _when(s, a, ts, end):
    """这一行每个字母几秒出现（从这一行开始算）。ts = 每个词几秒讲到；没有写就照字数分。中文一个字算一个词。"""
    ws = re.findall(r"[\u2e80-\u9fff\uf900-\ufaff]|[^\s\u2e80-\u9fff\uf900-\ufaff]+", s)
    if not ts:
        n = np.cumsum([0] + [max(1, len(w)) for w in ws])
        ts = [a + (end - a) * .82 * k / n[-1] for k in n[:-1]]
    if len(ts) != len(ws):
        raise SystemExit(f"字幕「{s}」有 {len(ws)} 个词，时间却写了 {len(ts)} 个")
    return [max(0., t - a) for w, t in zip(ws, ts) for ch in w if pt.has_ink(ch)]


def _cap(it, W, H):
    """小字：放中间，一次一小句，换字不换位置。word = true 或每行多写一串秒数：讲到哪个字才出哪个字。"""
    ls = it["lines"]
    for i, (a, s, *ts) in enumerate(ls):
        end = ls[i + 1][0] if i + 1 < len(ls) else it.get("to")
        say = {"when": _when(s, a, ts[0] if ts else None, end if end is not None else a + .09 * len(s)), "in": "cut"} if ts or it.get("word") else {}
        q = {"t": s, "cap": it.get("cap", .0215), "wght": it.get("wght", 300), "it": it.get("it", False), "x": it.get("x", .5), "y": it.get("y", .5), "at": a, "in": it.get("in", "fade"), "out": "cut", "shadow": .75, "push": 0, "fill": it.get("fill", "#ffffff"), "font": it.get("font", "round"), **say}
        yield {**q, **({"to": end} if end is not None else {}), **({"behind": True} if it.get("behind") else {})}


def _card(it, W, H):
    """资料卡：固定在中间，底下的房间一直换。rows = [数字, 单位]。"""
    rows, y0, p = it["rows"], it.get("y", .5), it.get("pitch", .082)
    for i, r in enumerate(rows):
        y = y0 + (i - (len(rows) - 1) / 2) * p
        a = {"at": it.get("at", 0) + i * it.get("step", .28), "in": "rise", "push": 0, "shadow": .55, **{k: it[k] for k in ("to", "out") if k in it}}
        yield {**a, "t": str(r[0]), "font": it.get("numfont", "round"), "wght": 800, "cap": .036, "x": it.get("x", .5) - .012, "anchor": "r", "y": y}
        yield {**a, "t": r[1], "font": "round", "wght": 700, "cap": .030, "x": it.get("x", .5) + .022, "anchor": "l", "y": y, "fill": it.get("fill", ["#c9fff2", "#27c7b0"])}


def _end(it, W, H):
    ys = it.get("ys") or {3: (.40, .485, .545), 4: (.37, .455, .515, .565)}.get(len(it["lines"]), [.4 + .07 * i for i in range(len(it["lines"]))])
    for i, (s, y) in enumerate(zip(it["lines"], ys)):
        yield {"t": s, "font": it.get("font", "cond") if i == 0 else "round", "wght": 900 if i == 0 else 400, **({"w": it.get("w", .72)} if i == 0 else {"cap": .021}), "x": .5, "y": y, "at": it.get("at", 0) + i * .22, "in": "rise", "shadow": .5, "push": 0,
               "fill": it.get("fill", "#ffffff") if i == 0 else "#ffffff"}


LAYOUT = {"stair": _stair, "stack": _stack, "cap": _cap, "card": _card, "end": _end, **ts.more()}


def rule(frame, it, t, end, W, H):
    """一条很细的线，从左画到右（海报用）。x = [左, 右]，y = 多高。"""
    q, r = t - it.get("at", 0), it.get("to", end) - t
    if q < 0 or r <= 0:
        return
    p, op = out5(q / it["sec"]) if it.get("sec") else 1., it.get("op", .8) * (min(1., r / .12) if it.get("out") == "fade" and "to" in it else 1.)
    x0, x1, y, k = it["x"][0] * W, it["x"][1] * W, round(it["y"] * H), max(1, round(W * .0016))
    z = frame[y:y + k, round(x0):round(x0 + (x1 - x0) * p)]
    z[:] = np.rint(z + (pt.hexbgr(it.get("fill", "#ffffff")) - z) * op).astype(np.uint8)


def settle(p, k, it, over=None):
    """没有写放哪里的大字：看这组字在的那段时间，画面哪里最空就放哪里；底太亮改深色字，重点跟底下太像就推开。
    place = head：放在头后面（自动抠人）；chest：放在胸前；split：前面那行在头后面，重点在胸前；sky、top、mid……：放那里，上下挪一点避开屋顶。写了 x、y、top、bottom、ys 就照写的，只挑颜色。逐字的 talk 会自己避开脸。
    over = (第几秒, 到第几秒)：跨几个镜头不动的字，每个镜头都看过才决定。"""
    ty = it.get("type")
    if ty not in ("hero", "talk", "around", *gt.MAN) or it.get("track") or it.get("pin"):
        return it
    d, (W, H) = p["shots"][k], p.get("size", [1080, 1920])
    face = d.get("person") is True or d["_lips"]
    where, free = it.get("place"), not any(a in it for a in ("x", "y", "top", "bottom", "ys"))
    clean = {a: b for a, b in d.items() if not a.startswith("_") and a not in ("text", "cut", "hit", "bump", "mute", "hype")}
    key = hashlib.md5(json.dumps(["v16", [(HERE / x).stat().st_mtime_ns for x in ("glow_type.py", "cards.py", "zh_type.py")] if ty in gt.MAN else 0, clean, d["_n"], {a: b for a, b in it.items() if a not in ("_off", "_from", "mute")}, ts.STYLES[ts.pick(it["style"])], over and [[a["src"], a.get("in"), a.get("span"), a.get("map"), a["_n"]] for a in p["shots"] if a.get("src") and a["_t"] < over[1] and a["_t"] + a["_n"] / p["fps"] > over[0]], "spot10"], ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()[:12]
    f = p["_cache"] / f"spot-{key}.json"
    if not f.exists():
        s = Shot(p, k, bare=True)
        s.come = s.leave = ("cut",) + s.come[1:]
        a, z = float(it.get("at", 0)) + (it["words"][0][0] if ty == "around" else 0), min(it.get("to", s.sec), s.sec)
        if over:
            a, z = max(0., over[0] - d["_t"]), min(s.sec, over[1] - d["_t"])
        js = sorted({min(s.n - 1, max(0, round(x * s.fps))) for x in (a, (a + z) / 2, z - .1)})
        man = s.rd.kind not in ("grow", "room") and (ty == "around" or ty in gt.MAN and ty != "pair" and d.get("person", True) or where in ("head", "chest", "split") or face and (ty == "hero" or free))
        if man:
            s.mats = mattes(s.rd.path, s.rd.start, s.count, p["_cache"])
        got = [s.picture(j) for j in js]
        s.rd.close()
        for i in [i for i, d_ in enumerate(p["shots"]) if over and i != k and d_["_t"] < over[1] - .05 and d_["_t"] + d_["_n"] / p["fps"] > over[0] + .05]:
            q = Shot(p, i, bare=True)
            q.come = q.leave = ("cut",) + q.come[1:]
            if man and q.rd.kind not in ("grow", "room") and (q.d.get("person") is True or q.d["_lips"]):
                q.mats = mattes(q.rd.path, q.rd.start, q.count, p["_cache"])
            got += [q.picture(j) for j in (0, q.n // 2, max(0, q.n - 4))]
            q.rd.close()
        if man:                                                       # 跨到没有人的镜头：那边就当没有人
            got = [(g[0], np.zeros((H, W), np.float32) if g[1] is None else g[1]) for g in got]
        ims, who = [g[0] for g in got], np.max([g[1] for g in got], 0) if man else None
        hds = [h for g in got if (h := head(g[1]))] if man else []
        hd = head(got[len(js) // 2][1]) if man else None
        if hds and max(h[1] for h in hds) - min(h[1] for h in hds) > .10 * H:      # 这几秒里人忽远忽近（素材自己推近）：照最近那一格放，不然走近了字就贴到脸上
            hd = min(hds, key=lambda h: h[1])
        if ty == "around" or ty in gt.MAN:
            f.write_text(json.dumps(gt.where(it, W, H, who, hd, ims, max(chin(g[1], h) for g in got if (h := head(g[1]))) if hds else None) if ty in gt.MAN else ts.flank(it, W, H, who, hd, ims) if hd else {}))
            return {**json.loads(f.read_text()), **it}
        o, st = {}, ts.STYLES[ts.pick(it["style"])]
        bw, bh = (ts.talk_wide(it, W, H), .02) if ty == "talk" else ts.block(it, W, H)
        x, y = ts.SPOT.get(where, (.5 if st["align"] != "left" else .085 + bw / 2, st["y"]))
        if free and hd and (ty == "talk" or where == "chest"):       # 下巴下面一点；镜头太近、胸口太低，就放头上面
            c = (hd[1] + 1.42 * hd[2]) / H + bh / 2
            if ty == "talk" and c < .66:                             # 小字：从下巴下面往下找，整句落在同一种底上（一半在脖子、一半在领子，白字深字都读不到）
                mix = lambda y_: (g := ts.ground(ims, .5, y_, bw, bh))["hi"] - g["lo"] + 260 * (y_ - c)
                c = min(np.arange(c, min(c + .115, .67), .008), key=mix)
            c = min(c, ts.LOW - bh / 2) if ty == "hero" and (hd[1] + 1.10 * hd[2]) / H + bh / 2 < ts.LOW - bh / 2 else c          # 太低就往上收，不盖下巴
            o = {"x": .5, "y": float(c if c < (.67 if ty == "talk" else ts.LOW) else max(.10 + bh / 2, hd[1] / H - .03 - bh / 2))}
        elif free and hd and where == "split" and (ys := ts.split(it, W, H, who, hd)):
            o = {"x": .5, "ys": [round(float(v), 4) for v in ys]}
        elif free and hd and where in ("head", "split"):
            y_, k_ = ts.behind(it, W, H, who, hd)
            o = {"x": .5, "y": y_, **({"behind": False} if k_ is None else {**({"size": float(it.get("size", 1.)) * k_} if k_ < 1 else {}), **({"behind": True} if where == "split" else {})})}
            bw, bh = ts.block({**it, **o}, W, H)
        elif free and ty == "hero" and where in (None, "auto") and not st.get("fixed") and not it.get("behind"):
            t = label(p, d)
            o = dict(zip("xy", ts.calm(ims, bw, bh, (x, y), who, [t[0] / W, t[1] / H, t[2] / W, t[3] / H] if t else None)))
        elif free and ty == "hero" and where in ("sky", "top", "mid", "low") and not st.get("fixed") and not it.get("behind"):
            o = {"y": ts.calm(ims, bw, bh, (x, y), who, near=.075)[1]}
        X = o.get("x", it.get("x", x))
        Y = float(np.mean(o["ys"])) if "ys" in o else o.get("y", it.get("y", it["top"] + bh / 2 if "top" in it else it["bottom"] - bh / 2 if "bottom" in it else float(np.mean(it["ys"])) if "ys" in it else y))
        if "ys" in o:                                                # 一行在头后面、一行在胸前：只看重点那行底下
            ki, bw, bh = ts.key_row(it, W, H)
            Y = o["ys"][ki]
        o |= ts.ground(ims, X, Y, bw, bh)
        if ty == "hero" and hd and (where == "chest" or "ys" in o):  # 横过衣服和背景，一边亮一边暗：用反相，哪里都读得到
            o["neg"] = 1 + (ki if "ys" in o else 0)
        t = f.with_name(f"{f.stem}-{os.getpid()}.json")
        t.write_text(json.dumps(o))
        os.replace(t, f)
    o = json.loads(f.read_text())
    if ty == "around" or ty in gt.MAN:
        return {**o, **it}
    it = {**it, **{a: o[a] for a in ("x", "y", "ys", "size", "behind") if a in o}, "_busy": o["busy"]}
    if o.get("neg") and "fill" not in it and "ink" not in it:
        it["_neg"] = o["neg"]
    if o["lum"] > (165 if ty == "talk" else 205 if ts.pick(it["style"]) == "glow" else 178) and (o["lo"] > 120 or ty == "talk") and "ink" not in it and "ys" not in o:         # 底很亮：白字读不到，换成接近黑的（光字自己带暗边，亮一点的天空还是用白，全片才一致）
        it["ink"] = "#15181d"
    st = ts.STYLES[ts.pick(it["style"])]
    if "fill" not in it and st["fill"] == "tint" and ty == "hero":
        ink = it.get("ink", "#ffffff")
        it["tint"] = ts.readable(it.get("tint", st["tint"]), o, ink)
        if it["tint"] == ink and st["gap"] < 0:                      # 两行变成同一个颜色：叠在一起就分不开，拉开一点
            it.setdefault("gap", .08)
    return it


def label(p, s):
    """这个镜头的标注（效果示意）在画面里占哪一块，像素。没有标注就是 None。"""
    t = s.get("note", p.get("note") if s.get("ai") else None)
    if not t:
        return None
    W, H = p.get("size", [1080, 1920])
    y = note_y(p, s)
    return round(.06 * W), round((y - .0075) * H), round(.06 * W) + _word(t, "round", 400, False, 0., None, .0098 * H, None, .92, False).w, round((y + .0075) * H)


def note_y(p, s):
    """标注放多高。选了字款的片，大字都在上半部，标注就放左下角（账号名和文案的上面），不会撞到。"""
    return s.get("note_y", p.get("note_y", .778 if any(q.get("type") == "poster" for q in s.get("text", [])) else .748 if any(q.get("type") == "cards" for q in s.get("text", [])) else .70 if p.get("style") else .142))


def words_of(p, k, it):
    """一项大字 → 一个个摆好位置的词。"""
    if it.get("type") not in LAYOUT:
        return [it]
    q = list(LAYOUT[it["type"]](settle(p, it.get("_from", k), it) if it["type"] in ("hero", "talk", "around", *gt.MAN) else it, *p.get("size", [1080, 1920])))
    return [{**w, "_off": it["_off"]} for w in q] if "_off" in it else q


def head(m):
    """从人的遮罩估头的位置：中心 x、头顶 y、头高（都是像素）。"""
    r = np.where((m > .5).sum(1) > m.shape[1] * .02)[0]
    if len(r) < 40:
        return None
    y0 = r[0]
    band = m[y0:y0 + max(8, int((r[-1] - y0) * .10))]
    xs = np.where(band.max(0) > .5)[0]
    return (xs[0] + xs[-1]) / 2, y0, (xs[-1] - xs[0]) * 1.35


def chin(m, hd):
    """下巴在哪里（像素）：从头顶往下，先变宽（头发），再变窄（脖子）。最窄那里就是脖子，下巴在它上面一点点。"""
    H, W = m.shape
    cx, y0 = int(np.clip(hd[0], 0, W - 1)), int(hd[1])
    w = []
    for y in range(y0, min(H, y0 + round(.5 * H)), 2):                       # 只看头那一团有多宽，手举起来的不算
        r = m[y] > .5
        if not r[cx]:
            near = np.flatnonzero(r)
            if not len(near):
                break
            c = int(near[np.argmin(np.abs(near - cx))])
        else:
            c = cx
        a, b = np.flatnonzero(~r[:c][::-1]), np.flatnonzero(~r[c:])
        w.append((a[0] if len(a) else c) + (b[0] if len(b) else W - c))
    if len(w) < 12:
        return hd[1] + 1.3 * hd[2]
    w = np.convolve(np.pad(w, 4, "edge"), np.ones(9) / 9, "valid")
    top = 0
    for i, v in enumerate(w):
        if v > w[top]:
            top = i
        elif v < w[top] * .86 and i > top + 4:                                # 真的变窄了：再往下找最窄的
            k = i
            for j in range(i, min(len(w), i + round(.07 * H))):
                if w[j] < w[k]:
                    k = j
                elif w[j] > w[k] * 1.25:                                       # 到肩膀了
                    break
            return max(y0 + 2 * k - .008 * H, y0 + 1.22 * w[top])              # 头发和脖子中间有缝会量错：再拿头宽对一次
    return hd[1] + 1.3 * hd[2]


def glow_plot(frame, it, q, Q, col, k):
    """框好以后：地里面亮起来；写了 up 就从地上长出一个发光的楼，一层一层上去。q 是框好以后第几秒，Q 是四个角在画面里哪里。
    up = {"h": 楼高 ÷ 拍摄的高度, "horizon": 地平线在画面多高, "sec": 长几秒, "floors": 几条层线}。拍的人在楼顶那么高，h 就是 1。"""
    if q <= 0:
        return
    H, W = frame.shape[:2]
    a = smooth(q / .2) * it.get("fill", .26)
    lay, line = np.zeros((H, W), np.float32), np.zeros((H, W), np.float32)
    cv.fillPoly(lay, [np.int32(np.round(Q))], a, cv.LINE_AA)
    if it.get("up"):
        up = it["up"]
        hz, z = up.get("horizon", .33) * H, float(up.get("h", 1.)) * back(min(1, q / up.get("sec", .8)), .9)
        top = lambda v: np.stack([Q[:, 0], hz + (1 - v) * (Q[:, 1] - hz)], 1)                       # 站在平地上的东西：离地平线越远（越近），看起来越高
        n, th = up.get("floors", 14), max(1, round(k * .3))
        for e in range(len(Q)):
            f = (e + 1) % len(Q)
            cv.fillPoly(lay, [np.int32(np.round([Q[e], Q[f], top(z)[f], top(z)[e]]))], float(lay.max()) * .55 + .03 * e, cv.LINE_AA)
        for i in range(1, n + 1):
            v = float(up.get("h", 1.)) * i / n
            if v <= z:
                cv.polylines(line, [np.int32(np.round(top(v) * 8))], True, .5, th, cv.LINE_AA, 3)
        cv.polylines(line, [np.int32(np.round(top(z) * 8))], True, 1., max(2, round(k * .7)), cv.LINE_AA, 3)
        for e in range(len(Q)):
            cv.line(line, tuple(int(round(v * 8)) for v in Q[e]), tuple(int(round(v * 8)) for v in top(z)[e]), .9, max(2, round(k * .5)), cv.LINE_AA, 3)
    soft = cv.resize(cv.GaussianBlur(cv.resize(lay * .5 + line, (W // 4, H // 4), interpolation=cv.INTER_AREA), (0, 0), k * .5), (W, H))
    g = np.clip(lay + line + soft * .8, 0, 1)[..., None]
    frame[:] = np.clip(frame + (255 - frame.astype(np.float32)) * g * np.array(col, np.float32) / 255, 0, 255).astype(np.uint8)


def route(frame, it, t, end, C, W, H, Ht):
    """地图 / 沙盘上的发光路线：线先走，箭头往前跑，针弹出来，地名跟着。坐标是素材画面里的 0–1。
    "close": true 是框一块地：直的边，没有箭头，框好里面亮起来。"front" 是挡在它前面的东西的轮廓，线会从后面过。"up" 从这块地长出一个发光的楼。
    "gray": 0.9 是框外面全部变黑白、变暗，只有框里面有颜色；到 to 就变回来。只要黑白不要线，就写 "width": 0。"""
    q = t - it.get("at", 0)
    if q < 0 or t >= it.get("to", end):
        return
    P, box = np.asarray(it["path"], np.float64) * [W, H], it.get("close")
    P = np.concatenate([P, P[:1]]) if box else P
    G, bye = C @ Ht, smooth((it.get("to", 1e9) - t) / .22) if box else 1.                   # 框要淡出，不要一下子不见
    if it.get("gray"):
        m = np.zeros((H // 2, W // 2), np.float32)
        cv.fillPoly(m, [np.int32(np.round(cv.perspectiveTransform(P[None], G)[0] / 2))], 1., cv.LINE_AA)
        m = cv.resize(cv.GaussianBlur(m, (0, 0), W / 360), (W, H))[..., None]
        m = (1 - m) * it["gray"] * smooth(q / .25) * bye
        frame[:] = np.clip(frame * (1 - m) + cv.cvtColor(cv.cvtColor(frame, cv.COLOR_BGR2GRAY), cv.COLOR_GRAY2BGR) * .55 * m, 0, 255).astype(np.uint8)
    if it.get("width") == 0:
        return
    old = frame.copy() if box or it.get("front") else None
    A = np.concatenate([[2 * P[0] - P[1]], P, [2 * P[-1] - P[-2]]])
    u = np.linspace(0, 1, 26)[:, None]
    pts = np.concatenate([a + (b - a) * u for a, b in zip(P, P[1:])]) if box else np.concatenate([.5 * ((2 * b) + (c - a) * u + (2 * a - 5 * b + 4 * c - d) * u ** 2 + (-a + 3 * b - 3 * c + d) * u ** 3) for a, b, c, d in zip(A, A[1:], A[2:], A[3:])])
    pts = cv.perspectiveTransform(pts[None], G)[0]
    s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))])
    prog = smooth(q / it.get("sec", .7)) * s[-1]
    at = lambda d: np.array([np.interp(d, s, pts[:, 0]), np.interp(d, s, pts[:, 1])])
    line = np.int32(np.round(np.concatenate([pts[s <= prog], [at(prog)]]) * 8))
    col = tuple(float(x) for x in pt.hexbgr(it.get("color", "#38d2ff" if box else "#ff7a1a")))
    k = it.get("width", .006 if box else .0085) * W
    if box:
        glow_plot(frame, it, q - it.get("sec", .7), cv.perspectiveTransform(P[None, :-1], G)[0], col, k)
    g = np.zeros((H // 4, W // 4), np.float32)
    cv.polylines(g, [line // 4], False, 1., max(1, round(k * .9 / 4 * 3)), cv.LINE_AA, 3)
    g = cv.resize(cv.GaussianBlur(g, (0, 0), k * .55), (W, H))[..., None]
    frame[:] = np.clip(frame + (255 - frame.astype(np.float32)) * g * np.array(col, np.float32) / 255 * 1.1, 0, 255).astype(np.uint8)
    cv.polylines(frame, [line], False, col, max(2, round(k)), cv.LINE_AA, 3)
    cv.polylines(frame, [line], False, (235, 245, 255), max(1, round(k * .34)), cv.LINE_AA, 3)
    if bye < 1:
        frame[:] = cv.addWeighted(frame, bye, old, 1 - bye, 0)
    if it.get("front"):
        m = np.zeros(frame.shape[:2], np.uint8)
        for f in it["front"] if isinstance(it["front"][0][0], list) else [it["front"]]:
            cv.fillPoly(m, [np.int32(np.round(cv.perspectiveTransform((np.asarray(f, np.float64) * [W, H])[None], G)[0]))], 255, cv.LINE_AA)
        m = cv.GaussianBlur(m, (0, 0), W / 900)[..., None] / 255.
        frame[:] = np.rint(frame * (1 - m) + old * m).astype(np.uint8)
    gap = k * 6.5
    for d in () if box else np.arange((q * k * 26) % gap, prog - k * 2, gap):
        a, b = at(d), at(d + 2)
        v = (b - a) / (np.linalg.norm(b - a) + 1e-6)
        n = np.array([-v[1], v[0]])
        c = np.int32(np.round(np.stack([a - v * k * .7 + n * k * .85, a + v * k * .75, a - v * k * .7 - n * k * .85]) * 8))
        cv.polylines(frame, [c], False, (255, 255, 255), max(2, round(k * .42)), cv.LINE_AA, 3)
    for pin in it.get("pins", []):
        z = back((q - pin.get("at", 0)) / .22, 2.2) if q > pin.get("at", 0) else 0
        if z <= .02:
            continue
        x, y = cv.perspectiveTransform(np.array([[np.array(pin["p"]) * [W, H]]], np.float64), C @ Ht)[0, 0]
        r = .021 * W * z
        c = tuple(float(v) for v in pt.hexbgr(pin.get("color", "#ff4b2b")))
        cv.ellipse(frame, (round(x), round(y)), (round(r * .75), round(r * .3)), 0, 0, 360, (20, 20, 20), -1, cv.LINE_AA)
        tip = np.int32([[x, y], [x - r * .82, y - r * 1.65], [x + r * .82, y - r * 1.65]])
        cv.fillPoly(frame, [tip], c, cv.LINE_AA)
        cv.circle(frame, (round(x), round(y - r * 2.1)), round(r), c, -1, cv.LINE_AA)
        cv.circle(frame, (round(x), round(y - r * 2.1)), max(1, round(r * .42)), (255, 255, 255), -1, cv.LINE_AA)
        if pin.get("t"):
            w = _word(pin["t"], "round", 800, False, 0., None, .0155 * H, None, .92, False)
            draw(frame, w, place(w, x, y - r * 4.2, scale=min(1, z)), shadow=.8)


# ---------- 一个镜头 ----------
FAR = 18                                                                     # 空镜跟有人那一镜差这么多颜色以上，就不是同一个取景
SHUT = .55                                                                   # 快门开一半多一点：快的时候才会糊得顺


class Shot:
    def __init__(s, plan, k, bare=False):
        s.p, s.k, s.d = plan, k, plan["shots"][k]
        s.W, s.H = plan.get("size", [1080, 1920])
        s.fps, s.n = plan["fps"], s.d["_n"]
        s.sec = s.n / s.fps
        s.rd = Reader(s.d, plan["_base"], s.W, s.H)
        s.pos, s.prog = times(plan, k)
        if "map" in s.d:
            s.rd.start = float(s.d.get("in", max(0, s.d["map"][0][1] - .08)))
        q = own(plan, s.d)
        s.m = q[0][int(round(s.rd.start * q[1])):] if q and s.pos is not None else None
        s.acc = None
        if s.rd.kind == "vid" and "smooth" not in s.d:                # 对嘴的镜头、素材每秒格数跟成片一样又照原速走的，不生中间格
            step = np.diff(s.pos) * s.fps / s.rd.fps
            s.rd.smooth = not (s.d.get("_lips") or abs(s.rd.fps - s.fps) < .6 and float(np.abs(step - 1).max()) < .004)
        s.come, s.leave = joint(plan, k), joint(plan, k + 1)
        s.items = [] if bare else [q for it in s.d.get("text", []) for q in words_of(plan, k, it)]
        s.mats = s.planes = s.fore = s.near = s.who = None
        s.still = [x for x, on in (("in", s.come[0] == "vanish"), ("out", s.leave[0] == "appear")) if on]      # 这个镜头是空镜：人刚不见，或等一下才出现
        s.drift = float(s.d.get("drift", 0 if "cam" in s.d or s.d.get("_lips") or s.rd.kind in ("grow", "room") else s._drift()))
        if s.rd.kind == "vid":
            s.count = max(1, math.ceil(float(np.max(s.pos))) + 2)
        else:
            s.count = 1
        if s.rd.kind not in ("grow", "room"):
            if any(q.get("behind") or q.get("follow") or any(w.get("behind") for w in q.get("words", [])) for q in s.items) and s.d.get("person", True) or not bare and (s.come[0] in ("appear", "swap") or s.leave[0] == "swap"):
                s.mats = mattes(s.rd.path, s.rd.start, s.count, plan["_cache"])
        if s.d.get("front") and s.items and s.rd.kind == "vid":
            s.fore = fronts(s.rd.path, s.rd.start, s.count, plan["_cache"])
        for q in s.items:
            if (q.get("type") == "plane" or q.get("track")) and s.rd.kind == "vid" and q.get("track", True):
                q["_H"] = s._track(q)

    def _drift(s):
        """中间那一段画面每秒走多少？太慢就补一点点往前推，不会像照片一样停死。"""
        if s.m is None or not len(s.m):
            return .035
        a, b = s.n * 2 // 5, max(s.n * 2 // 5 + 1, s.n * 3 // 5)
        rate = (s.pos[b] - s.pos[a]) / (b - a)                       # 每一格走素材几格
        i = min(int(s.pos[a]), len(s.m) - 1)
        v = float(np.median(mo.speed(s.m[i:max(i + 1, int(s.pos[b]))]))) * rate * s.fps / s.rd.fps
        return min(.035, max(0., .10 - v))

    def _path(s, x):
        """素材第 x 格的时候，画面已经被带到哪里（3×3，从第 0 格算起）。"""
        if s.acc is None:
            s.acc = [np.eye(3)]
            for v in s.m[:s.count + 2]:
                s.acc.append(fx.sim(v / s.rd.fps, s.W, s.H) @ s.acc[-1])
        i = min(max(int(x), 0), len(s.acc) - 2)
        return fx._part(s.acc[i + 1] @ np.linalg.inv(s.acc[i]), min(1., max(0., x - i))) @ s.acc[i]

    def carried(s, q, t):
        """字跟着画面走。stick = true：一直粘在画面上；没写的话，只有最后加速冲出去那 0.34 秒跟着被甩走。"""
        walk = s.rd.room if s.rd.kind == "room" and s.rd.room.path.go else None
        still = (s.m is None or len(s.m) < 3) and not walk
        if q.get("pin") or "_H" in q or q.get("follow") or still and not (q.get("stick") is True and s.d.get("cam")):
            return None
        J, st = np.arange(s.n + 1), q.get("stick")
        if st == "next":                                              # 这个镜头里站着不动，到了下一个镜头才粘在画面上
            st = "_off" in q
        if st or ("_off" in q and s.d.get("ramp") == "fly"):           # 上一个镜头留下来的字：镜头一起飞就粘在画面上，跟着被甩走
            f = 1. if st is True or not st else float(st)
            j0 = (q.get("_t0", q.get("_at", q.get("at", 0))) - q.get("_off", 0) + (0. if q.get("in") == "cut" else .15)) * s.fps          # _at = 检查的时候把 at 改早了，这里要照原来的
        elif is_go(s.leave[0]) or s.d.get("ramp") in ("sf", "u"):     # fly 的结尾是落地，字站稳不动
            j0, f = s.n - .34 * s.fps, 1.
            if t * s.fps <= j0:
                return None
        else:
            return None
        lens = lambda j: (C if (C := s.cam(min(j, s.n))) is not None else np.eye(3)) if st is True else np.eye(3)      # 后期自己加的镜头（cam）也要跟：镜头往后退，站在房间里的字跟着变小
        def room(j):                                                  # 空屋变装修：镜头真的在走，字站在房间里那么远的地方（far：1 = 对面那道墙）
            k, x, y = walk.path.seen(min(j, s.n) / s.fps, float(q.get("far", .95 if q.get("behind") else .62)))
            return T2(s.W / 2 + x * s.W, walk.sp.eye * s.H + y * s.W) @ np.diag([k, k, 1.]) @ T2(-s.W / 2, -walk.sp.eye * s.H)
        at = lambda j: lens(j) @ (np.eye(3) if still else room(j) if walk else s._path(float(np.interp(min(j, s.n), J, s.pos))))
        A = np.linalg.inv(at(min(max(j0, 0), s.n)))
        one = lambda j: (lambda R: R if f == 1 else fx._part(R, f))(at(j) @ A)
        a, b = one(t * s.fps), one(t * s.fps + SHUT)
        c = np.array([[[q.get("x", .5) * s.W, q.get("y", .5) * s.H]]], np.float64)
        far = float(np.linalg.norm(cv.perspectiveTransform(c, a) - cv.perspectiveTransform(c, b))) + abs(a[0, 0] - b[0, 0]) * s.W * .3
        n = min(14, math.ceil(far / 6))
        return [a] if n < 2 else [one(t * s.fps + SHUT * k / n) for k in range(n + 1)]

    def _next(s, side):
        """隔壁有人的那一格（还没有放字、没有调色），和那个人的遮罩。"""
        q = Shot(s.p, s.k - 1 if side == "in" else s.k + 1, bare=True)
        q.come = q.leave = ("cut",) + q.come[1:]
        q.mats = mattes(q.rd.path, q.rd.start, q.count, s.p["_cache"]) if q.rd.kind in ("vid", "img") else None
        im, who, _, _ = q.base(q.n - 1 if side == "in" else 0, 0)
        q.rd.close()
        return im, who if who is not None else np.zeros((s.H, s.W), np.float32)

    def _empty(s):
        """空镜对到隔壁有人的那一格上面，只换掉人那一块：接过去的时候，房间一点都不会跳。做一次就存起来。"""
        s.pose, s.spot, s.glide, s.off, fit = [], (.5, .6, .3), [], 0., []
        for side in s.still:
            k = s.k - 1 if side == "in" else s.k + 1
            d = {a: b for a, b in s.p["shots"][k].items() if not a.startswith("_") and a != "text"}
            key = hashlib.md5(json.dumps(["e3", side, s.d.get("src"), s.d.get("in"), s.d.get("crop"), os.path.getsize(s.rd.path), d, s.p["shots"][k]["_n"], s.W], sort_keys=True, default=str).encode()).hexdigest()[:12]
            f, g = s.p["_cache"] / f"empty-{key}.png", s.p["_cache"] / f"empty-{key}.json"
            if not (f.exists() and g.exists()):
                im, who = s._next(side)
                mine = s.rd.im if s.rd.kind == "img" else s.rd.frames(0, 0)[0]
                x, off, big = plate_up(mine, im, who)
                ys, xs = np.nonzero(who > .5)
                spot = (float(np.median(xs)) / s.W, float(np.percentile(ys, 45)) / s.H, float(np.clip(.56 * max(np.ptp(np.percentile(xs, [4, 96])), .55 * np.ptp(np.percentile(ys, [3, 97]))) / s.W, .22, .42))) if len(xs) > 500 else (.5, .6, .3)
                t = f.with_name(f"{f.stem}-{os.getpid()}.png")
                bare = pp.empty_of(im, x, who)
                imwrite(t, bare)
                os.replace(t, f)
                g.write_text(json.dumps({"spot": spot, "off": off, "big": big, "fuzz": pp.fuzz(bare, who)}))
            v = json.loads(g.read_text())
            s.spot, s.off = v["spot"] if side == "in" or len(s.still) == 1 else s.spot, max(s.off, v["off"])         # off = 房间差多少颜色，big = 放大几倍（检查用）
            if v["off"] > FAR:                                                   # 不是同一个地方：不硬贴（会把楼贴到泳池上面），照普通的镜头播
                print(f"△ 「{s.d.get('id', s.k)}」不是「{s.p['shots'][k].get('id', k)}」那个地方的空镜，没有贴过去，看起来只是普通切一刀。要一张同一个取景、没有人的图")
                continue
            fit.append(side)
            s.big, s.fuzz = max(getattr(s, "big", 1.), v["big"]), min(getattr(s, "fuzz", 1.), v["fuzz"])
            go = (tail(s.p, k, "out" if side == "in" else "in") + push_of(s.p, k, "out" if side == "in" else "in")) / .30          # 隔壁镜头本来走多快，这里接着走
            s.pose.append(imread(f))
            s.glide.append(np.clip(go, [-.12, -.3, -.3, -.3], [1.2, .3, .3, .3]))
        s.still = fit
        if len(s.pose) == 2:
            s.turn, _, _ = line_up(s.pose[1], s.pose[0])
        if fit:
            s.rd.kind, s.rd.im = "img", s.pose[0]

    def _slide(s, j):
        """空镜接着隔壁镜头的速度走，慢慢收下来（或慢慢走起来，走到有人的那一格刚好一样快）。"""
        t, L = j / s.fps, .30
        out = np.zeros(4)
        for side, v in zip(s.still, s.glide):
            q = t if side == "in" else s.sec - t
            out = out + v * L * (1 - math.exp(-max(0., q) / L)) * (1 if side == "in" else -1)
        return fx.sim(np.clip(out, [-.035, -.06, -.03, -.03], [.6, .06, .03, .03]), s.W, s.H)

    def _same(s):
        """人不动、换地方：这个镜头的人，要搬多少才跟上一个镜头最后一格的人一样大、一样位置。"""
        if not hasattr(s, "_move"):
            a, b = s._next("in")[1], Shot(s.p, s.k, bare=True)
            b.come = b.leave = ("cut",) + b.come[1:]
            b.mats = mattes(b.rd.path, b.rd.start, b.count, s.p["_cache"])
            me = b.base(0, 0)[1]
            b.rd.close()
            a, me = head(a), head(me) if me is not None else None
            if a and me:
                z = float(np.clip(a[2] / me[2], .93, 1.6))
                s._move = T2(a[0], a[1]) @ np.diag([z, z, 1.]) @ T2(-me[0], -me[1])
            else:
                s._move = np.eye(3)
        return s._move

    def _track(s, q):
        reg = q.get("region") or q["quad"]
        ref = round(q.get("ref", 0) * s.rd.fps)
        key = hashlib.md5(json.dumps([str(s.rd.path), s.rd.start, s.count, reg, ref, s.d.get("crop"), s.W]).encode()).hexdigest()[:12]
        f = s.p["_cache"] / f"track-{key}.npy"
        if f.exists():
            return np.load(f)
        r = Reader(s.d, s.p["_base"], s.W, s.H)
        h = track(r, s.count, reg, ref, s.mats, s.W, s.H)
        r.close()
        np.save(f, h)
        return h

    def cam(s, j):
        """后期自己加的镜头：cam 写的、讲到重点推近（punch）、跟着鼓点顶一下（bump）、慢慢往前（drift）。"""
        t, e = j / s.fps, float(np.interp(j, np.arange(s.n + 1), s.prog))
        c = s.d.get("cam") or {}
        g = lambda k, d: np.interp(e, np.linspace(0, 1, len(c[k])), c[k]) if k in c else d
        z, x, y, r = g("z", 1.), g("x", 0.) * s.W, g("y", 0.) * s.H, math.radians(g("r", 0.))
        z *= math.exp(s.drift * t / fx.K)
        if s.d.get("punch"):
            z *= fx.snap(t, s.d["punch"])
        if s.d.get("surge"):
            z *= fx.surge(t, s.d["surge"])
        if s.d.get("bump"):
            z *= math.exp(sum(fx.beat_bump(t - b) for b in s.d["_bump"]) / fx.K)
        more = s._slide(j) if s.still else None
        if s.come[0] == "swap" and t < 1.2:
            w = math.exp(-max(0., t - .06) / .16)
            more = np.eye(3) + (s._same() - np.eye(3)) * w if w > .004 else None
        if abs(z - 1) < 1e-5 and not x and not y and not r:
            return more
        cx, cy = c.get("at", s.d.get("punch_at", [.5, .42] if s.d.get("_lips") else [.5, .5]))
        cx, cy = cx * s.W, cy * s.H
        C = T2(cx + x, cy + y) @ np.array([[z * math.cos(r), -z * math.sin(r), 0], [z * math.sin(r), z * math.cos(r), 0], [0, 0, 1]]) @ T2(-cx, -cy)
        return C if more is None else C @ more

    def base(s, j, shut=SHUT):
        idx = 0.
        if s.still and not hasattr(s, "pose"):
            s._empty()
        if s.rd.kind == "vid":
            a, b = np.interp([j, min(j + 1, s.n)], np.arange(s.n + 1), s.pos)
            b = a + shut * (b - a)
            i = min(int(a), len(s.m) - 1)
            im, idx = s.rd.at(a, b, float(mo.speed(s.m[i:max(i + 1, math.ceil(b))]).max()) / s.rd.fps)
        elif s.rd.kind == "grow":
            im = s.rd.grow(j / s.fps)
        elif s.rd.kind == "room":
            im = s.rd.room.frame(max(0., j) / s.fps, 1 / s.fps)
        elif s.still and len(s.pose) == 2:                            # 人不见、又在同一个地方出现：从前面那一格的角度，慢慢变成后面那一格的
            w = smooth(j / max(1, s.n - 1))
            V = np.eye(3) + (np.linalg.inv(s.turn) - np.eye(3)) * w
            im = cv.addWeighted(cv.warpPerspective(s.pose[0], V, (s.W, s.H), **fx.MIRROR), 1 - w, cv.warpPerspective(s.pose[1], V @ s.turn, (s.W, s.H), **fx.MIRROR), w, 0)
        else:
            im = s.rd.im.copy()
        C, C1 = s.cam(j), s.cam(j + shut)
        def cut(d):
            m = [x for i in {int(idx), math.ceil(idx)} if (x := imread(d / f"{i:05d}.png", 0)) is not None]
            return cover(np.mean(m, 0).astype(np.float32), s.W, s.H, s.d.get("crop")) / 255 if m else np.zeros((s.H, s.W), np.float32)
        person, s.near = cut(s.mats) if s.mats else None, cut(s.fore) if s.fore else None
        if s.rd.kind == "room" and any(q.get("behind") for q in s.items):      # 写了 behind 的字：站在墙前面、家具后面
            person = s.rd.room.cover
        if person is not None and (s.come[0] in ("appear", "swap") and j < .3 * s.fps or s.leave[0] == "swap" and j > s.n - 4):      # 要变成剪影的那几格：旁边几格都没有的东西（椅子、桌角）不算人
            m = [x for i in range(max(0, int(idx) - 3), int(idx) + 6) if (x := imread(s.mats / f"{i:05d}.png", 0)) is not None]
            r = max(3, round(.02 * m[0].shape[1])) | 1
            person = pp.steady(im, person, cover(cv.dilate((np.percentile(m, 25, 0) > 100).astype(np.uint8) * 255, np.ones((r, r), np.uint8)).astype(np.float32), s.W, s.H, s.d.get("crop")) / 255)
        if C is not None or C1 is not None:
            C, C1 = np.eye(3) if C is None else C, np.eye(3) if C1 is None else C1
            q = np.array([[[0, 0]], [[s.W, s.H]]], np.float64)
            fast = np.abs(cv.perspectiveTransform(q, C) - cv.perspectiveTransform(q, C1)).max()
            if fast > 5:
                n = min(10, math.ceil(fast / 5))
                im = np.rint(sum(cv.warpPerspective(im, C + (C1 - C) * k / n, (s.W, s.H), **fx.MIRROR).astype(np.float32) for k in range(n + 1)) / (n + 1)).astype(np.uint8)
            else:
                im = cv.warpPerspective(im, C, (s.W, s.H), **{**fx.MIRROR, "flags": cv.INTER_CUBIC})
            if person is not None:
                person = cv.warpPerspective(person, C, (s.W, s.H), **fx.MIRROR)
            if s.near is not None:
                s.near = cv.warpPerspective(s.near, C, (s.W, s.H), flags=cv.INTER_LINEAR)
        im = s.seam(im, j)
        return im, person, C if C is not None else np.eye(3), idx

    def seam(s, im, j):
        """看不见的接（cut = join）：两支素材在接的那一格是同一个画面，差一点点位置和颜色，慢慢对过去。飞过去的那支负责对。"""
        fly = s.d.get("ramp") == "fly"
        for side, kind, k in (("in", s.come[0], s.k - 1), ("out", s.leave[0], s.k + 1)):
            if kind != "join" or not (fly if side == "out" else s.p["shots"][k].get("ramp") != "fly"):      # 两边只有一边去对，不然会对过头
                continue
            far, top = (j if side == "in" else s.n - j) / s.fps, s.d.get("peak", .46)
            most = s.n / s.fps * (top if side == "in" else 1 - top)       # 最快的那一格以前要松开完
            if far > max(.36, most):
                continue
            if side not in s.__dict__.setdefault("_seam", {}):
                q = Shot(s.p, k, bare=True)
                q.come = q.leave = ("cut",) + q.come[1:]
                him = [q.base(x, 0)[0] for x in ((q.n - 3, q.n) if side == "in" else (0, 3))]
                q.rd.close()
                me = Shot(s.p, s.k, bare=True)
                me.come = me.leave = ("cut",) + me.come[1:]
                mine = [me.base(x, 0)[0] for x in ((0, 1) if side == "in" else (s.n - 1, s.n))]        # 飞的那支一格比一格快，只看紧贴着接点那一格
                me.rd.close()
                go = [mo.step(*(cv.cvtColor(cv.resize(x, (270, round(270 * s.H / s.W)), interpolation=cv.INTER_AREA), cv.COLOR_BGR2GRAY) for x in f)) for f in (him, mine)]
                V = np.array(go[0][:4]) / 3 - np.array(go[1][:4]) if min(go[0][5], go[1][5]) > .12 else np.zeros(4)
                V *= min(1., .4 / s.fps / max(1e-9, np.linalg.norm(V)))     # 隔壁镜头还在走的那一份，带过来慢慢放掉：不会一接上去就停住，或一格之内转弯
                him, mine = (him[1], mine[0]) if side == "in" else (him[0], mine[1])
                H, gain, D = line_up(mine, him)
                d, far_ = alike(mine, him, H, gain)
                bad = d > 12 or far_ > .036
                if bad and d < min(24., .6 * alike(mine, him, np.eye(3), 1.)[0]):        # 整张挪一挪就对上一大半：是同一个画面，机位偏了一点
                    bad = False
                    x = np.clip(cv.warpPerspective(mine, H, (s.W, s.H), **fx.MIRROR) * gain, 0, 255).astype(np.uint8)
                    if D is not None and alike(nudge(x, D), him, np.eye(3), 1.)[0] > .6 * d:       # 一点一点推也没有真的对得更准：那是乱推，直的东西会弯，不要
                        D = None
                s.apart = max(getattr(s, "apart", 0.), d if bad else 0.)
                s._seam[side] = (him, H, gain, D, V) if not bad else None
            if s._seam[side] is None:                                # 两边根本不是同一个画面：不硬扭，照普通硬切
                continue
            him, H, gain, D, V = s._seam[side]
            c = np.float64([[[0, 0], [s.W, 0], [s.W, s.H], [0, s.H]]])
            big = float(np.abs(cv.perspectiveTransform(c, H) - c).max()) / s.W
            w = 1 - smooth(far / min(max(.36, big * 6), max(.36, most)))     # 差得越多松得越慢，藏在加速里面，不会觉得镜头倒退一下
            x, hold = far * s.fps, min(.45, max(.36, most)) * s.fps
            V = V * x * max(0., 1 - x / hold) ** 2 * (1 if side == "in" else -1)
            im = cv.warpPerspective(im, fx.sim(V, s.W, s.H) @ (np.eye(3) + (H - np.eye(3)) * w), (s.W, s.H), **fx.MIRROR)
            if D is not None:                                        # 一点一点推的那一份退得快：镜头走开以后还在推，直的东西会弯
                im = nudge(im, D * (1 - smooth(far / .2)))
            im = np.clip(im * (1 + (gain - 1) * w), 0, 255).astype(np.uint8)
            a = max(0., .6 - far * s.fps * .2)
            if a > 0:                                                # 旧的那一格叠过去两三格；它也要跟着镜头一起动，不然会看到两个影子
                E, left = field(im, him)
                if left < .8 or far * s.fps < .5:
                    im = cv.addWeighted(im, 1 - a, nudge(him, E) if left < 1 else him, a, 0)
        return im

    def picture(s, j):
        """第 j 格还没有放字的样子（已经调色、压暗），再加抠人、镜头、素材第几格。"""
        im, person, C, idx = s.base(j)
        t = j / s.fps
        if s.d.get("blur"):
            im = cv.GaussianBlur(im, (0, 0), s.d["blur"])
        dk = s.d.get("dark", 0)
        dk = np.interp(t, [a for a, _ in dk], [b for _, b in dk]) if isinstance(dk, list) else dk
        if s.d.get("grade", True):
            im = grade(im)
        if dk:
            im = (im * (1 - dk)).astype(np.uint8)
        if s.d.get("shade"):                                         # [上边, 下边, 多暗, 上边多软]：字后面压一条柔的暗带，不用框
            a, b, v, soft = [*s.d["shade"], .06][:4]
            v = float(np.interp(t, [q for q, _ in v], [q for _, q in v])) if isinstance(v, list) else v       # 写成 [[秒, 多暗], …] 就会慢慢变
            y = np.arange(s.H, dtype=np.float32) / s.H
            v = v * smooth_((y - a) / soft + .5) * np.clip((b - y) / .10 + .5, 0, 1)
            im = np.rint(im * (1 - cv.GaussianBlur(v[:, None], (0, 0), s.H * .015).reshape(-1, 1, 1))).astype(np.uint8)
        return im, person, C, idx

    def frame(s, j, raw=False):
        im, person, C, idx = s.picture(j)
        s.who = person
        if raw:
            return im
        t = j / s.fps
        for q in s.items:                                            # 字亮起来那一下，后面的画面白掉，只有字还有颜色
            if q.get("blow") and "_off" not in q:
                x = t - float(q.get("land", q.get("at", 0)))
                v = float(q["blow"]) * (smooth((x + .05) / .05) if x < 0 else math.exp(-x / .24))
                if v > .02:
                    lit = fx.bright(im, v * 1.15, "white")
                    im = lit if person is None else np.rint(lit + (im.astype(np.float32) - lit) * .45 * person[..., None]).astype(np.uint8)
        keep = pt.sky(im) if any(q.get("hide") and life(q, t + q.get("_off", 0), s.sec + q.get("_off", 0)) for q in s.items) else None
        hd = head(person) if person is not None and any(q.get("follow") for q in s.items) else None
        quiet, bare = [], im.copy() if s.near is not None and s.near.max() > .02 else None
        for q in s.items:
            if q.get("halo"):
                s.write(im, q, t, C, idx, hd, person, keep, quiet)
        if quiet:
            was = im.copy() if person is not None and any(q.get("behind") for q in s.items) else None
            pt.hush(im, quiet)
            if was is not None:                                      # 字在人后面：人不要跟着变暗
                m = person[..., None]
                im[:] = np.rint(im * (1 - m) + was * m).astype(np.uint8)
        for q in s.items:
            s.write(im, q, t, C, idx, hd, person, keep)
        if bare is not None:                                         # 叶子、柱子在字的前面
            m = s.near[..., None]
            im[:] = np.rint(im * (1 - m) + bare * m).astype(np.uint8)
        return im

    def write(s, im, q, t, C, idx, hd=None, person=None, keep=None, quiet=None):
        G = np.eye(3)
        if "_H" in q:                                                # 素材走到小数格，面也算到小数格
            h, i = q["_H"], min(int(idx), len(q["_H"]) - 1)
            G = h[i] + (h[min(i + 1, len(h) - 1)] - h[i]) * (idx - int(idx))
        s._go = fx.surge(t, s.d["surge"]) ** .55 if s.d.get("surge") else 1.        # 镜头一口气推近，字也跟着近一点（走一半多），才像站在画面里
        off = q.get("_off", 0)                                      # 从前一个镜头带过来的字：时间接着算
        moves = None if q.get("type") in ("plane", "route") else s.carried(q, t)
        src, t = s.rd.start + idx / s.rd.fps if s.rd.kind == "vid" else t, t + off
        ty, a, b = q.get("type"), t - q.get("at", 0), q.get("to", s.sec + off) - t
        tear = quiet is None and (q.get("in") == "glitch" and 0 <= a < .17 or q.get("out") == "glitch" and 0 < b < .12)
        old = im.copy() if tear else None
        s._item(im, q, t, s.sec + off, C, G, hd, person, keep, src, moves, quiet)
        if tear:                                                     # 只撕字，不撕画面
            pw = 1 - a / .17 if 0 <= a < .17 else 1 - b / .12
            d = im.astype(np.int16) - old
            k = round(t * 90) + int(q.get("y", .5) * 997)
            e = fx.slices(np.clip(d + 128, 0, 255).astype(np.uint8), .8 * pw + .15, k, 12).astype(np.int16) - 128
            im[:] = np.clip(old + e * (1 if k % 4 else .4), 0, 255).astype(np.uint8)

    def _item(s, im, q, t, end, C, Ht, hd=None, person=None, keep=None, src=0., moves=None, quiet=None):
        if q.get("type") == "cardpic":                               # 位置卡：照片、数字、针（cards.py）
            return None if quiet is not None else cd.draw(im, q, t, end, person, s.fps, moves)
        ty = q.get("type")
        if q.get("pin"):                                             # 钉在一样会动的东西上：pin = [[素材第几秒, x, y], …]
            K = np.asarray(q["pin"], np.float64)
            a = cv.perspectiveTransform(np.array([[[np.interp(src, K[:, 0], K[:, 1]) * s.W, np.interp(src, K[:, 0], K[:, 2]) * s.H]]], np.float64), C)[0, 0]
            L, up = life(q, t, end), q.get("up", .06) * s.H
            if L is None:
                return
            if q.get("stem", True):                                  # 从字拉一条细线到那样东西，尾巴一点
                c, k = tuple(float(v) for v in pt.hexbgr(q.get("stem_color", "#ffd98a"))), clamp((t - q.get("at", 0)) / .18) * L["op"]
                o = im.copy()
                y1 = a[1] - (up - .012 * s.H) * out3(k)
                cv.line(o, (round(a[0] * 8), round(a[1] * 8)), (round(a[0] * 8), round(y1 * 8)), c, max(2, round(.0026 * s.W)), cv.LINE_AA, 3)
                cv.circle(o, (round(a[0] * 8), round(a[1] * 8)), round(.0062 * s.W * 8), c, -1, cv.LINE_AA, 3)
                im[:] = cv.addWeighted(o, k, im, 1 - k, 0)
            q = {**q, "x": a[0] / s.W + q.get("dx", 0), "y": (a[1] - up) / s.H - q.get("cap", .02) / 2}
        if ty == "plane":
            G = C @ Ht @ plane(np.asarray(q["quad"], np.float64) * [s.W, s.H], q.get("ratio", 1.))
            for w in q["words"]:
                w = {"thick": .05, **{k: q[k] for k in ("to", "out", "behind", "hide") if k in q}, **w}
                # 先排一个够大的字形，真正多大由那个面决定
                put(im, {**w, "w": min(w["w"], 1) * .9}, t, end, lambda o, sc, dx, dy, sl, w=w: G @ T2(w["u"] + sl * 1.6, w["v"]) @ np.diag([w["w"] / o.ink_w, w["w"] / o.ink_w * w.get("tall", 1), 1]) @ place(o, dx, dy, scale=sc, rot=w.get("rot", 0)), s.W, s.H, person, keep, s.fps)
        elif ty == "route":
            route(im, q, t, end, C, s.W, s.H, Ht)
        elif ty == "rule":
            rule(im, q, t, end, s.W, s.H)
        else:
            put(im, q, t, end, s._flat(q, hd, C @ Ht if q.get("track") else None), s.W, s.H, person, keep, s.fps, moves, quiet)

    def _flat(s, q, hd, G=None):
        ox = oy = 0.
        if q.get("follow") and hd is not None:                       # 字跟着人走（跟头的位置）
            if "_h0" not in q:
                q["_h0"] = hd
            f = 1. if q["follow"] is True else float(q["follow"])
            ox, oy = (hd[0] - q["_h0"][0]) * f, (hd[1] - q["_h0"][1]) * f
        if G is not None:                                            # 平着的字，可是钉在画面里某一点（楼顶、招牌旁边）
            a = np.array([[[q.get("x", .5) * s.W, q.get("y", .5) * s.H]]], np.float64)
            b = cv.perspectiveTransform(a, G)[0, 0]
            ox, oy = ox + b[0] - a[0, 0, 0], oy + b[1] - a[0, 0, 1]
        k = getattr(s, "_go", 1.)
        cx, cy = (s.d.get("cam") or {}).get("at", [.5, .5]) if k != 1. else (0., 0.)
        X, Y = cx + (q.get("x", .5) - cx) * k, cy + (q.get("y", .5) - cy) * k
        return lambda o, sc, dx, dy, sl: place(o, X * s.W + ox + dx + sl * s.W, Y * s.H + oy + dy, anchor=q.get("anchor", "c"), scale=sc * k, rot=q.get("rot", 0))

    def beside(s, step):
        """隔壁镜头挨着刀口的那一格（带字）：甩镜的时候两张并排。"""
        if step not in s.__dict__.setdefault("_side", {}):
            q = Shot(s.p, s.k + step)
            q.come = q.leave = ("cut",) + q.come[1:]
            s._side[step] = q.frame(q.n - 1 if step < 0 else 0)
            q.rd.close()
        return s._side[step]

    def out(s, j):
        im = s.frame(j)
        t, left, one = j / s.fps, (s.n - j) / s.fps, 1 / s.fps
        if s.d.get("inset"):                                         # 小画框：外面是上一个大画面，糊掉压暗
            if not hasattr(s, "_back"):
                k = s.k - 1
                while k > 0 and s.p["shots"][k].get("inset"):
                    k -= 1
                q = Shot(s.p, max(k, 0), bare=True)
                s._back = q.picture(max(0, q.n - 4))[0]
                q.rd.close()
            im = fx.frame_in(im, float(s.d["inset"]), s._back)
        kind, way, _, amp, _, at = s.come
        if kind == "wipe" and t < .24:                               # 直边扫过：左边还是上一个镜头的最后一格
            if not hasattr(s, "_prev"):
                q = Shot(s.p, s.k - 1)
                q.leave = ("cut",) + q.leave[1:]
                s._prev = q.out(q.n - 1)
                q.rd.close()
            x = round(s.W * (1 - out3(t / .24)))
            im[:, :x] = s._prev[:, :x]
        if is_go(kind):
            tall = s.H / s.W if way[3] else 1.
            if kind.startswith("whip"):
                a, b = fx.swing("in", t, tall), fx.swing("in", t + one, tall)
                if a > .002:
                    im = fx.strip(im, s.beside(-1), way, "in", a, b, SHUT)
            elif fx.far("in", t, max(amp, .1)) > .003:
                im = fx.through(im, s.beside(-1) if t < .3 else None, way, "in", t, one, (s.come[2], amp), (s.come[4], at), SHUT)
        if kind == "vanish":
            im = pp.gone(im, t, one, s.spot[:2], s.spot[2], float(s.d.get("lens", 1.)))
        elif kind == "appear" and s.who is not None:
            how = s.d.get("pop", "flash")
            im = pp.come(im, s.who, t, how, s.beside(-1) if how == "white" and t < .15 else None)
        elif kind == "swap" and s.who is not None and t < .5:
            im = pp.white_of(im, s.who) if t < 1.5 * one else fx.bright(im, .16 * math.exp(-(t - 1.5 * one) / .07))
        elif kind == "pillar" and t < .20:
            im = fx.pillar(im, t / .16, one / .16)
        if s.d.get("_was") == "bulge":
            im = fx.lens(im, math.exp(-t / .09))
        kind, way, amp, _, at, _ = s.leave
        if is_go(kind):
            tall = s.H / s.W if way[3] else 1.
            if kind.startswith("whip"):
                a, b = fx.swing("out", left, tall), fx.swing("out", max(0., left - one), tall)
                if b > .002:
                    im = fx.strip(im, s.beside(1), way, "out", a, b, SHUT)
            elif fx.far("out", max(0., left - one), amp) > .003:
                im = fx.through(im, s.beside(1) if left < (3 * one if way[0] >= 0 else .3) else None, way, "out", left, one, (amp, s.leave[3]), (at, s.leave[5]), SHUT)
        if kind == "swap" and s.who is not None and left < 1.5 * one:
            im = pp.white_of(im, s.who)
        elif kind == "pillar" and left < .21:
            im = fx.pillar(im, -left / .16, one / .16)
        if kind == "slam" and left < .32:
            im = fx.move(im, (fx.slam_out(left), 0, 0, 0), (fx.slam_out(max(0., left - one)), 0, 0, 0), at, .8)
        li = s.d.get("light", "white" if s.come[0] == "flash" else None)      # 进来的时候过亮，0.3 秒暗回正常
        if li:
            im = fx.bright(im, float(s.d.get("light_power", 1.)) * math.exp(-t / s.d.get("light_sec", .09)), li)
        g = s.d["_t"] + t
        for h in s.p["_hits"]:
            if -1e-6 <= g - h["t"] < .56:
                im = fx.hit(im, g - h["t"], s.fps, h.get("power", 1.), h.get("glitch", 1.), h.get("light", 1.), int(h["t"] * 100))
        now = [(x["power"], g - x["t"]) for x in s.p.get("_kicks", []) if -1e-6 <= g - x["t"] < 1.3]
        if now:                                                      # 大字落地，画面跟着轻轻沉一下
            sink = lambda e: (sum(.03 * v * math.exp(-(q + e) / .12) for v, q in now), sum(.038 * v * ts.bounce(q + e) for v, q in now))
            im = fx.nod(im, sink(0.), sink(one))
        if s.d.get("band"):                                          # 上下两条黑边，中间一条横的画面：[[秒, 占画面高几成], …]
            b = s.d["band"]
            b = float(b) if isinstance(b, (int, float)) else ease_keys(t, b)
            y = round(s.H * (1 - b) / 2)
            if y > 0:
                im[:y] = im[s.H - y:] = pt.hexbgr(s.d.get("band_color", "#000000")).astype(np.uint8)
        s._go = 1.                                                   # 盖在最上面的字幕不跟镜头推近
        for q in s.p.get("_over", []):
            if q["_a"] <= g < q["_b"]:
                quiet = []
                for w in q["_items"]:
                    if w.get("halo"):
                        s._item(im, w, g - q["_a"], q["_b"] - q["_a"], np.eye(3), np.eye(3), quiet=quiet)
                pt.hush(im, quiet)
                for w in q["_items"]:
                    s._item(im, w, g - q["_a"], q["_b"] - q["_a"], np.eye(3), np.eye(3))
        note = s.d.get("note", s.p.get("note") if s.d.get("ai") else None)
        if note:
            w = _word(note, "round", 400, False, 0., None, .0098 * s.H, None, .92, False)
            y = round(note_y(s.p, s.d) * s.H)
            light = im[y - 14:y + 14, round(.06 * s.W):round(.06 * s.W) + w.w].mean() > 165      # 底太亮就改深色字，一定要看得到
            draw(im, w, place(w, .06 * s.W, y, anchor="l"), ("solid", "#1d2733" if light else "#ffffff"), op=.88, shadow=0 if light else .8)
        return im


smooth_ = lambda x: np.clip(x, 0, 1) ** 2 * (3 - 2 * np.clip(x, 0, 1))


def ease_keys(t, keys):
    """[[秒, 值], …]，中间慢—快—慢。"""
    for (a, u), (b, v) in zip(keys, keys[1:]):
        if t < b:
            return u + (v - u) * smooth((t - a) / max(1e-6, b - a))
    return keys[-1][1]


LUT = np.clip(255 * (np.linspace(0, 1, 256) + .045 * np.sin(2 * np.pi * (np.linspace(0, 1, 256) - .5))), 0, 255).astype(np.uint8)


def grade(im):
    """轻轻加一点对比和颜色，让不同来源的素材靠近。"""
    im = cv.LUT(im, LUT)
    return cv.addWeighted(im, 1.07, cv.cvtColor(cv.cvtColor(im, cv.COLOR_BGR2GRAY), cv.COLOR_GRAY2BGR), -.07, 0)


# ---------- 整支 ----------
def rewound(src, cache):
    """同一段影片倒过来放（绕楼从左到右，变成从右到左）。做一次就存起来。"""
    q = src.stat()
    f = cache / f"back-{hashlib.md5(f'{src}{q.st_size}{q.st_mtime_ns}'.encode()).hexdigest()[:12]}.mp4"
    if not f.exists():
        if probe(src)[3] > 16:
            raise SystemExit(f"back 只能用在 16 秒以内的影片，先把要用的那一段剪出来：{src.name}")
        t = f.with_name(f"{f.stem}-{os.getpid()}.mp4")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-an", "-vf", "reverse", "-c:v", "libx264", "-preset", "fast", "-crf", "11", "-pix_fmt", "yuv420p", str(t)], check=True)
        os.replace(t, f)
    return f


def load(path):
    path = pathlib.Path(path).resolve()
    p = json.loads(path.read_text(encoding="utf-8"))
    if os.environ.get("FILM_DRAFT"):                                 # 小样：一半大小，只看顺不顺
        p["size"] = [round(v / 4) * 2 for v in p.get("size", [1080, 1920])]
    p["_base"] = (path.parent / p.get("base", ".")).resolve()
    global BASE
    BASE = cd.BASE[0] = p["_base"]
    p["_cache"] = path.parent / ".cache"
    p["_cache"].mkdir(exist_ok=True)
    p.setdefault("fps", 30)
    p.setdefault("note", "效果示意  Artist's impression")               # 生成的画面一定有标注，忘了写也有
    beat = p["_beat"] = 60 / p.get("bpm", 125)
    t = 0
    snd = p.setdefault("sound", {})                                     # 只写档名也收：{"music": "歌.mp3", "voice": "旁白.mp3"}
    if isinstance(snd.get("music"), str):
        snd["music"] = {"src": snd["music"]}
    said = snd.get("voice") or []
    snd["voice"] = [{"src": v, "at": 0} if isinstance(v, str) else v for v in ([said] if isinstance(said, (str, dict)) else said)]
    lips = {(v["at"][0], v["src"]) for v in p.get("sound", {}).get("voice", []) if isinstance(v.get("at"), list)}
    for s in p["shots"]:
        if s.pop("back", False) and (p["_base"] / s["src"]).exists():                   # 倒过来放：in、map 都从素材的尾巴算起
            s["src"] = str(rewound(p["_base"] / s["src"], p["_cache"]))

    def on(q):                                                          # on = 第几拍落地：字要早一点点开始，落地那一刻才会在拍子上
        if isinstance(q, dict):
            if "on" in q:
                q["at"] = max(0., q.pop("on") * beat - {"wipe": .12, "type": 0., "cut": 0., "slam": .09, "smear": .10, "glitch": .02}.get(q.get("in", "pop"), .06))
            for v in q.values():
                on(v)
        elif isinstance(q, list):
            for v in q:
                on(v)
    ts.ready(p)                                                         # 字款、颜色先填好；这几种的 on 自己算
    on([s.get("text", []) for s in p["shots"]] + [p.get("over", [])])
    p["_hits"] = []
    for i, s in enumerate(p["shots"]):
        if s.get("cut", "cut") not in CUTS:
            raise SystemExit(f"第 {i + 1} 个镜头的 cut「{s['cut']}」没有这种接法。可以用：{'、'.join(CUTS)}")
        s["_was"], s["_lips"] = s.get("cut"), (s.get("id", str(i)), s.get("src")) in lips
        sec = s["sec"] if "sec" in s else s["beats"] * beat
        a = round(t * p["fps"])
        t += sec
        s["_n"], s["_t"], s["_beat"] = max(1, round(t * p["fps"]) - a), a / p["fps"], beat
        h = s.get("hit", {"power": .85} if fx.name_of(s.get("cut", "cut")) == "slam" else None)
        for q in h if isinstance(h, list) else [h] if h else []:
            q = {} if q is True else {"power": float(q)} if isinstance(q, (int, float)) else dict(q)
            p["_hits"].append({**q, "t": s["_t"] + (q["on"] * beat if "on" in q else q.get("at", 0))})
        if s.get("bump"):
            s["_bump"] = [k * beat for k in range(int(sec / beat + .01))] if s["bump"] is True else [k * beat for k in s["bump"]]
            if s.get("cut") == "join":                                 # 看不见的接点那一下不顶，不然像镜头抖了一下
                s["_bump"] = [x for x in s["_bump"] if x > .1]
    for i, s in enumerate(p["shots"]):
        if s.get("furnish"):                                            # 走进房间的镜头：几秒、头尾要不要冲
            s["_sec"], s["_rush"] = s["_n"] / p["fps"], (int(i > 0 and is_go(s.get("cut", "cut"))), int(i + 1 < len(p["shots"]) and is_go(p["shots"][i + 1].get("cut", "cut"))))
    for i, (a, b) in enumerate(zip(p["shots"], p["shots"][1:])):        # to 写得比镜头长、后面又是看不见的接：字接着留在下一个镜头
        if fx.name_of(b.get("cut", "cut")) == "join":
            sec = a["_n"] / p["fps"]
            b["text"] = [{**q, "_off": q.get("_off", 0) + sec, "_from": q.get("_from", i)} for q in a.get("text", []) if float(q.get("to", 0)) - q.get("_off", 0) > sec + .01] + b.get("text", [])
    p["_total"] = round(t * p["fps"])
    ids = {s.get("id", str(i)): s for i, s in enumerate(p["shots"])}
    p["_ids"] = ids
    W, H = p.get("size", [1080, 1920])
    p["_over"] = []
    for o in p.get("over", []):
        a = ids[o["from"]]["_t"] + o.get("at", 0)
        z = ids[o["until"]]
        o, b = {k: v for k, v in o.items() if k not in ("at", "to")}, z["_t"] + z["_n"] / p["fps"] + o.get("end", 0)
        if o.get("type") == "hero" and o.get("place") not in ("head", "chest", "split"):
            o = settle(p, [s.get("id", str(i)) for i, s in enumerate(p["shots"])].index(o["from"]), o, (a, b))
        items = LAYOUT[o["type"]](o, W, H) if o.get("type") in LAYOUT else [o]
        p["_over"].append({"_a": a, "_b": b, "_items": list(items)})
    p["_kicks"] = ts.kicks(p)
    return p


def missing(p):
    """剪辑单里写了、可是文件夹里没有的档案，一次过讲完。"""
    snd, out = p.get("sound", {}), []
    for who, src in [(f"镜头「{s.get('id', i)}」", x) for i, s in enumerate(p["shots"]) for x in ([s["src"]] if s.get("src") else [s["furnish"][k] for k in ("empty", "full", "parts") if k in s["furnish"]] + [g[0] for g in s["furnish"].get("then", [])] if s.get("furnish") else [g[0] for g in s.get("grow", [])])] \
            + [(f"镜头「{a}」的卡片", b) for a, b in cd.photos(p)] + [("声音", v["src"]) for v in snd.get("voice", [])] + ([("音乐", snd["music"]["src"])] if snd.get("music") else []) + [("音效", v["src"]) for v in snd.get("sfx", []) if "src" in v]:
        line = f"{who}要的 {src}"
        if not (p["_base"] / src).exists() and line not in out:
            out.append(line)
    return out


def when(p, at):
    """[镜头, 秒] → 全片第几秒；写数字就是全片的秒数。"""
    return p["_ids"][at[0]]["_t"] + at[1] if isinstance(at, list) else float(at)


def _segment(a):
    path, k, out = a
    cv.setNumThreads(2)
    p = load(path)
    s, tmp = Shot(p, k), f"{out[:-4]}.{os.getpid()}.part.mp4"                     # 渲完才改名，中途停掉不会留下半截的
    ff = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{s.W}x{s.H}", "-r", str(p["fps"]), "-i", "-", "-an", "-vf", TO709, *X264, "-g", str(round(p["fps"])), "-movflags", "+faststart", tmp], stdin=subprocess.PIPE)
    for j in range(s.n):
        ff.stdin.write(s.out(j).tobytes())
    ff.stdin.close()
    s.rd.close()
    if ff.wait():
        raise RuntimeError(f"镜头 {k} 编码失败")
    os.replace(tmp, out)
    return k


def seg_key(p, k):
    """这个镜头画面会受什么影响，全部算进去；一样就直接用上次渲好的。"""
    clean = lambda d: {a: b for a, b in d.items() if not a.startswith("_")}
    s, S = p["shots"][k], p["shots"]
    a, b = s["_t"], s["_t"] + s["_n"] / p["fps"]
    wide = any(str(q.get("cut", "")).startswith(("wipe", "whip", "go")) for q in S[k:k + 2])                                # 这几种接法会看到隔壁镜头的字
    side = lambda i: {**{x: y for x, y in clean(S[i]).items() if x != "text" or wide}, "n": S[i]["_n"]} if 0 <= i < len(S) else None       # 接点要看前后两个镜头自己怎么走
    near = [clean(s), s["_n"], s["_beat"] if s.get("furnish") else 0, s["_lips"], side(k - 1), side(k + 1), [round(h["t"] - a, 3) for h in p["_hits"] if a - .6 < h["t"] < b],
            [[round(h["t"] - a, 3), h["power"]] for h in p["_kicks"] if a - 1.3 < h["t"] < b]]
    over = [[round(q["_a"] - a, 3), round(q["_b"] - a, 3), q["_items"]] for q in p["_over"] if q["_a"] < b and q["_b"] > a]
    text = json.dumps([near, over, p["fps"], p.get("size"), p.get("note"), p.get("note_y"), bool(k)], ensure_ascii=False, sort_keys=True, default=str)
    used = [p["_base"] / f for f in sorted(set(re.findall(r'"([^"]+\.(?:jpg|jpeg|png|webp|mp4|mov|m4v))"', text, re.I)))] + [HERE / n for n in ("film.py", "property_type.py", "type_styles.py", "effects.py", "motion.py", "people.py", "furnish.py", "walk.py", "glow_type.py", "cards.py")]
    return hashlib.md5((text + "".join(f"{f.name}{f.stat().st_size}{f.stat().st_mtime_ns}" for f in used if f.exists())).encode()).hexdigest()[:14]


def at_time(p, t):
    j = min(max(round(t * p["fps"]), 0), p["_total"] - 1)
    for k, s in enumerate(p["shots"]):
        a = round(s["_t"] * p["fps"])
        if a <= j < a + s["_n"]:
            return k, j - a
    raise ValueError(t)


def workers():
    """一次开几个：照处理器和记忆体算。一个连 ffmpeg 大约吃 1.5GB，开太多电脑会一直换来换去，反而慢。"""
    try:
        gb = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2 ** 30
    except (AttributeError, ValueError, OSError):
        gb = 8
    return max(2, min(8, (os.cpu_count() or 4) - 2, round(gb / 2.6)))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("plan")
    ap.add_argument("--out")
    ap.add_argument("--still", nargs="+", metavar=("秒", "图"))
    ap.add_argument("--sheet")
    ap.add_argument("--grid", nargs="+", metavar=("镜头 秒 …", "图"), help="可以一次给几组「镜头 秒」，最后是图")
    ap.add_argument("--only", nargs="+", help="这几个镜头一定重渲（平常不用写：改过的会自己重渲）")
    ap.add_argument("--no-music", action="store_true", help="多出一版没有音乐、只有人声和音效的")
    ap.add_argument("--draft", action="store_true", help="先渲一半大小的小样，看运镜顺不顺、字对不对，快四倍；定了才渲全尺寸")
    ap.add_argument("--jobs", type=int, default=workers(), help="一次渲几个镜头（预设照电脑的记忆体算）")
    a = ap.parse_args()
    if a.draft:
        os.environ["FILM_DRAFT"] = "1"
    if not pathlib.Path(a.plan).exists():
        ap.error(f"找不到这份剪辑单：{a.plan}")
    p = load(a.plan)
    if lost := missing(p):
        print(f"{'✗' if a.out or a.sheet else '△'} 找不到 {len(lost)} 个档案（从这里开始找：{p['_base']}）：\n  " + "\n  ".join(lost))
        if a.out or a.sheet:
            sys.exit(1)
    if a.grid:
        ids, ims = [s.get("id", str(i)) for i, s in enumerate(p["shots"])], []
        if bad := [x for x in a.grid[0:-1:2] if x not in ids]:
            ap.error(f"没有「{bad[0]}」这个镜头。有：{'、'.join(ids)}")
        q = {**p, "_over": [], "shots": [dict(x, text=[]) for x in p["shots"]]}
        for name, sec in zip(a.grid[0:-1:2], a.grid[1:-1:2]):
            s = Shot(q, ids.index(name))
            im = s.frame(min(round(float(sec) * p["fps"]), s.n - 1), raw=True)
            s.rd.close()
            for i in range(1, 20):
                x, y, c = round(s.W * i / 20), round(s.H * i / 20), (0, 255, 255) if i % 2 == 0 else (120, 120, 120)
                cv.line(im, (x, 0), (x, s.H), c, 2 if i % 2 == 0 else 1)
                cv.line(im, (0, y), (s.W, y), c, 2 if i % 2 == 0 else 1)
                if i % 2 == 0:
                    cv.putText(im, f".{i * 5:02d}", (x + 3, 34), 0, 1.1, (0, 0, 255), 3)
                    cv.putText(im, f".{i * 5:02d}", (3, y - 6), 0, 1.1, (0, 0, 255), 3)
            cv.putText(im, f"{name} {sec}s", (90, 90), 0, 1.6, (255, 255, 0), 4)
            ims.append(im)
        if len(ims) > 1:
            n = min(6, len(ims))
            ims = [cv.resize(x, None, fx=.32, fy=.32, interpolation=cv.INTER_AREA) for x in ims]
            ims += [np.zeros_like(ims[0])] * (-len(ims) % n)
            ims = [np.vstack([np.hstack(ims[i:i + n]) for i in range(0, len(ims), n)])]
        imwrite(a.grid[-1], ims[0])
        return
    if a.still:
        ims = []
        for t in a.still[:-1]:
            k, j = at_time(p, float(t))
            s = Shot(p, k)
            for i in range(0, j):                               # 跟踪和跟头要从头算，画面不用
                if any(q.get("follow") for q in s.items) and i % 5 == 0:
                    s.frame(i)
            ims.append(s.out(j))
            s.rd.close()
        if len(ims) > 1:
            ims = [cv.resize(x, None, fx=.42, fy=.42, interpolation=cv.INTER_AREA) for x in ims]
        imwrite(a.still[-1], np.hstack(ims))
        return
    if a.sheet:
        rows = []
        for k in range(len(p["shots"])):
            s, r = Shot(p, k), []
            for j in sorted({0, 1, s.n // 4, s.n // 2, s.n * 3 // 4, s.n - 2, s.n - 1}):
                r.append(cv.resize(s.out(max(j, 0)), (135, 240), interpolation=cv.INTER_AREA))
            s.rd.close()
            r = np.hstack(r + [np.zeros((240, 135, 3), np.uint8)] * (7 - len(r)))
            cv.putText(r, f"{k} {s.d['_t']:.2f}s", (4, 16), 0, .5, (0, 255, 255), 1, cv.LINE_AA)
            rows.append(r)
        rows += [np.zeros_like(rows[0])] * (-len(rows) % 2)
        imwrite(a.sheet, np.vstack([np.hstack(rows[i:i + 2]) for i in range(0, len(rows), 2)]), 86)
        return
    if not a.out:
        ap.error("要给 --out、--still、--sheet 或 --grid")
    seg = p["_cache"] / ("seg-draft" if a.draft else "seg")
    seg.mkdir(exist_ok=True)
    name = [f"{seg_key(p, k)}.mp4" for k in range(len(p["shots"]))]
    todo = [(a.plan, k, str(seg / name[k])) for k, s in enumerate(p["shots"]) if s.get("id", str(k)) in (a.only or []) or not (seg / name[k]).exists()]
    print(f"{len(name)} 个镜头，要渲 {len(todo)} 个，其余沿用上次", flush=True)
    todo.sort(key=lambda x: -p["shots"][x[1]]["_n"])                # 长的先渲，最后不会只等一个
    with cf.ProcessPoolExecutor(a.jobs) as ex:
        for x in cf.as_completed([ex.submit(_segment, t) for t in todo]):
            print(f"✓ {x.result()} {p['shots'][x.result()].get('id', '')}", flush=True)
    for f in seg.glob("*.mp4"):                                     # 自己渲的旧段落，没用到的清掉，省空间
        if f.name not in name:
            f.unlink()
    (seg / "list.txt").write_text("".join(f"file '{n}'\n" for n in name))
    from film_sound import mix
    for music in ([True, False] if a.no_music else [True]):
        out = pathlib.Path(a.out)
        out = out if music else out.with_name(out.stem + "-没有音乐" + out.suffix)
        wav = str(p["_cache"] / f"mix{int(music)}.wav")
        mix(p, wav, music)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(seg / "list.txt"), "-i", wav, "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-aac_pns", "0", "-aac_is", "0", "-b:a", "256k", "-ar", "48000", "-movflags", "+faststart", "-t", f"{p['_total'] / p['fps']:.4f}", str(out)], check=True)
        print("→", out)


if __name__ == "__main__":
    main()
