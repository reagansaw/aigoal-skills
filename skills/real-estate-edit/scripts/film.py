#!/usr/bin/env python3
"""照一张 plan.json 出一支竖屏房产片：镜头、快慢、转场、大字、资料卡、路线、声音，一次出完。
  python3 film.py plan.json --out 片.mp4            出整支（加 --no-music 多出一版没有音乐的）
  python3 film.py plan.json --still 3.2 a.jpg       看第 3.2 秒那一格
  python3 film.py plan.json --sheet s.jpg           每个镜头的头、中、尾排成一张
  python3 film.py plan.json --grid 开场 0.8 g.jpg    印上格线，量地面 / 墙面的四个角（可以一次给几组：开场 0.8 结尾 1.2 g.jpg）
plan.json 每一栏怎么写：references/hero-layouts.md（字）、references/camera-moves.md（镜头）。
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
import property_type as pt  # noqa: E402
from property_type import T2, Word, back, clamp, draw, imread, imwrite, out3, out5, place, plane, smooth  # noqa: E402

X264 = ["-c:v", "libx264", "-preset", "fast", "-crf", "16", "-pix_fmt", "yuv420p", "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709"]
TO709 = "scale=in_range=full:out_range=limited:out_color_matrix=bt709,format=yuv420p"


# ---------- 读素材 ----------
def probe(p):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,r_frame_rate:format=duration", "-of", "json", str(p)], capture_output=True, text=True, check=True)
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


def need(p):
    im = imread(p)
    if im is None:
        raise SystemExit(f"打不开这张图：{p}")
    return im


def _moved(a, b):
    """两格之间整个画面移了多少像素。看不准就当没有移。"""
    f = [cv.cvtColor(cv.resize(x, None, fx=.125, fy=.125, interpolation=cv.INTER_AREA), cv.COLOR_BGR2GRAY).astype(np.float32) for x in (a, b)]
    (x, y), sure = cv.phaseCorrelate(f[0], f[1], cv.createHanningWindow(f[0].shape[::-1], cv.CV_32F))
    return (x * 8, y * 8) if sure > .1 else (0., 0.)


def _shutter(ims):
    """几格叠成一格，像相机的快门：两格之间的空档沿着移动的方向补满，看起来是糊，不是几个影子。"""
    dx, dy = _moved(ims[0], ims[1])
    n = min(8, math.ceil(math.hypot(dx, dy) / 6)) if math.hypot(dx, dy) > 8 else 1
    h, w = ims[0].shape[:2]
    o = np.zeros((h, w, 3), np.float32)
    for i, im in enumerate(ims):
        for k in range(n if i < len(ims) - 1 else 1):
            cv.accumulate(im if not k else cv.warpAffine(im, np.float32([[1, 0, dx * k / n], [0, 1, dy * k / n]]), (w, h), borderMode=cv.BORDER_REFLECT_101), o)
    return np.rint(o / ((len(ims) - 1) * n + 1)).astype(np.uint8)


class Reader:
    """顺着时间读影片，只留几格在内存；照片就一直是同一格；grow = 几张同机位的图从下往上长。"""

    def __init__(s, shot, base, W, H):
        s.W, s.H, s.shot, s.pipe, s.buf, s.i = W, H, shot, None, {}, -1
        s.start = float(shot.get("in", 0))
        if "grow" in shot:
            s.kind = "grow"
            s.st = [(cover(need(base / p), W, H, shot.get("crop")), t) for p, t in shot["grow"]]
            s.edge = cv.GaussianBlur(np.random.default_rng(3).normal(0, 1, (1, W)).astype(np.float32), (0, 0), 26)[0] * 260
            return
        s.path = base / shot["src"]
        if s.path.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"):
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
        for k in [k for k in s.buf if k < s.i - 14]:
            del s.buf[k]
        return True

    def frames(s, a, b):
        """第 a 到第 b 格（从 in 算起）平均成一格：快的地方自然糊，慢的地方清楚。"""
        i0, i1 = int(math.floor(a + .5)), int(math.floor(b + .5))
        idx = list(range(i0, max(i1, i0 + 1)))
        if len(idx) > 9:
            idx = [idx[round(k * (len(idx) - 1) / 8)] for k in range(9)]
        while s.i < idx[-1] and s._next():
            pass
        got = [min(max(k, min(s.buf)), s.i) for k in idx]
        if len(set(got)) == 1:
            return s.buf[got[0]].copy(), got
        return _shutter([s.buf[k] for k in dict.fromkeys(got)]), got

    def grow(s, t):
        k = max(i for i, (_, a) in enumerate(s.st) if t >= a or i == 0)
        im, a = s.st[k]
        d = s.shot.get("grow_sec", .32)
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
@functools.lru_cache(None)
def _ramp(kind, lo):
    u = np.linspace(0, 1, 2001)
    v = {"flat": np.ones_like(u), "fsf": lo + (1 - lo) * np.abs(2 * u - 1) ** 2.2, "fs": lo + (1 - lo) * (1 - u) ** 2.2, "sf": lo + (1 - lo) * u ** 2.2}[kind]
    c = np.concatenate([[0], np.cumsum((v[1:] + v[:-1]) / 2)])
    return c / c[-1]


def ramp(u, kind="flat", lo=.2):
    return float(np.interp(clamp(u), np.linspace(0, 1, 2001), _ramp(kind, lo)))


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


# ---------- 转场 ----------
CUTS = {"cut": (0, 0), "flash": (0, 5), "smash": (4, 5), "whip_l": (4, 5), "whip_r": (4, 5), "whip_u": (4, 5), "whip_d": (4, 5), "spin": (5, 6), "bulge": (3, 6), "dive": (6, 4), "wipe": (0, 6)}
SOUND_OF = {"flash": "flash", "smash": "boom", "whip_l": "whoosh", "whip_r": "whoosh2", "whip_u": "whoosh", "whip_d": "whoosh2", "spin": "spin", "bulge": "zoom", "dive": "zoom", "wipe": "swipe"}


def _zr(kind, p, out):
    """强度 p 的时候，画面放大多少、转多少弧度。"""
    z, r = {"smash": (2.4 if out else .8, 0), "dive": (5.5 if out else .5, 0), "spin": (.9, 62 if out else -52), "bulge": (1.1 if out else .55, 0)}[kind]
    return 1 + z * p, math.radians(r) * p


def _sim(z, r, cx, cy):
    c, k = math.cos(r) * z, math.sin(r) * z
    return T2(cx, cy) @ np.array([[c, -k, 0], [k, c, 0], [0, 0, 1]]) @ T2(-cx, -cy)


def _smear(im, kind, p0, p1, side, at):
    """快门打开到关上这段路，连续地糊开（不是叠几个影子）。"""
    H, W = im.shape[:2]
    out, kw = side == "out", dict(flags=cv.INTER_LINEAR, borderMode=cv.BORDER_REFLECT_101)
    if kind.startswith("whip"):                           # 甩：先移到路的中间，再顺着方向抹开
        hor, m = kind[-1] in "lr", (p0 + p1) / 2
        L = W if hor else H
        d, n = m * .95 * L * (-1 if out else 1) * (1 if kind[-1] in "lu" else -1), int(abs(p1 - p0) * .95 * L) | 1
        h, z = n // 2, 1 + .05 * m
        M = T2(d + h if hor else 0, 0 if hor else d + h) @ _sim(z, 0, W / 2, H / 2)
        big = cv.warpPerspective(im, M, (W + 2 * h, H) if hor else (W, H + 2 * h), **kw)
        if n < 3:
            return big
        return cv.blur(big, (n, 1))[:, h:h + W] if hor else cv.blur(big, (1, n))[h:h + H]
    a, b = sorted((_zr(kind, p0, out), _zr(kind, p1, out)))
    cx, cy = at[0] * W, at[1] * H
    acc = cv.warpPerspective(im, _sim(*a, cx, cy), (W, H), **kw)
    far = max(b[0] / a[0] - 1, abs(b[1] - a[1])) * math.hypot(max(cx, W - cx), max(cy, H - cy))
    k = min(7, max(0, math.ceil(math.log2(max(far, 1) / 2.5))))
    for i in range(k):                                    # 每次对折一半：7 次就等于 128 张叠起来
        f = 2. ** (i - k)
        acc = cv.addWeighted(acc, .5, cv.warpPerspective(acc, _sim((b[0] / a[0]) ** f, (b[1] - a[1]) * f, cx, cy), (W, H), **kw), .5, 0)
    return acc


@functools.lru_cache(8)
def _grid(W, H):
    y, x = np.mgrid[0:H:8, 0:W:8].astype(np.float32)
    return (x - W / 2) / (H / 2), (y - H / 2) / (H / 2)


def transition(im, kind, p0, p1, side, at=(.5, .5)):
    """p0、p1：这一格快门打开和关上时的强度（1 = 切点）。中间平均起来就是动态模糊。"""
    H, W = im.shape[:2]
    if kind == "flash":
        return np.clip(im + (255 - im.astype(np.float32)) * p0 * .92, 0, 255).astype(np.uint8)
    acc = _smear(im, kind, p0, p1, side, at)
    if kind == "bulge":                                   # 广角变形：四角往外拉
        gx, gy = _grid(W, H)
        k = 1 - .62 * p0 * (gx * gx + gy * gy) / 1.3
        mx, my = cv.resize(gx * k * H / 2 + W / 2, (W, H)), cv.resize(gy * k * H / 2 + H / 2, (W, H))
        acc = cv.remap(acc, mx, my, cv.INTER_LINEAR, borderMode=cv.BORDER_REFLECT_101)
    if kind in ("smash", "dive"):
        acc = acc.astype(np.float32) * (1 + .9 * p0) + 60 * p0 * p0
    return np.clip(acc, 0, 255).astype(np.uint8)


def strength(kind, j, n, fps):
    """这个镜头第 j 格（共 n 格）在转场里的强度：回传 (进场 p0,p1) 或 None。"""
    m = CUTS[kind][1]
    if j < m:
        f = lambda x: max(0., 1 - (x + .2) / m) ** 2.1
        return f(j), f(j + .8)


def strength_out(kind, j, n):
    m = CUTS[kind][0]
    if j >= n - m:
        k = j - (n - m)
        f = lambda x: min(1., (x + .55) / (m + .2)) ** 1.9
        return f(k), f(k + .8)


# ---------- 抠人、跟踪 ----------
def _here(f):
    """档案真的在这台电脑里（不是只剩云端的空壳）。"""
    return f.exists() and not getattr(f.stat(), "st_flags", 0) & 0x40000000


def _craft():
    ds = [d for d in (HERE.parents[1] / "video-craft/tools", pathlib.Path.home() / ".claude/skills/video-craft/tools") if (d / "vision_fallback.py").exists()]
    for d in ds:
        if all(_here(d / f) for f in ("vision_fallback.py", "personmatte") if (d / f).exists()):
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
    if d.exists() and len(list(d.glob("*.png"))) >= count - 2:
        return d
    d.mkdir(parents=True, exist_ok=True)
    tools = _craft()
    sys.path.insert(0, str(tools))
    from vision_fallback import mask, use_native
    with tempfile.TemporaryDirectory() as t:
        os.makedirs(t + "/i")
        os.makedirs(t + "/o")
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
    q, r = t - a, b - t
    how, bye = it.get("in", "pop"), it.get("out", "cut" if b >= end - 1e-6 else "fade")
    o = dict(op=1., sc=1., dx=0., dy=0., q=q, letters=None, wipe=None, slide=0.)
    if how == "pop":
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
    elif how in ("slide", "slide_l", "slide_r"):
        o.update(slide=(1 - out5(q / .20)) * (-1 if how == "slide_l" else 1))
    elif how in ("drop", "letters", "type", "pop_l"):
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
        return ("map", *f.split("+"))                     # "sea" 或 "sea+#1c49c9"
    if f[0] == "img":                                     # ["img", "水面.jpg", 亮度]：拿一张照片当花纹（河、树、砖）
        return ("tex", _texture(str(BASE / f[1])), f[2] if len(f) > 2 else 118)
    if f[0] == "tex" and frame is not None:               # ["tex", x, y, w, h, 亮度]：拿这一格画面的一块当花纹
        H, W = frame.shape[:2]
        x, y, w, h = (round(v * s) for v, s in zip(f[1:5], (W, H, W, H)))
        return ("tex", frame[y:y + h, x:x + w].copy(), f[5] if len(f) > 5 else 118)
    return ("grad", *f)


@functools.lru_cache(maxsize=512)
def _word(t, font, wght, it, track, width, cap, px, zh, tab):
    return Word(t, font, wght, it, track, width, cap, px, zh, tab)


def word_of(it, W, H):
    k = {}
    if "w" in it:
        k["width"] = it["w"] * W
    elif "cap" in it:
        k["cap"] = it["cap"] * H
    else:
        k["cap"] = .05 * H
    return _word(it["t"], it.get("font", "round"), it.get("wght", 900), it.get("it", False), it.get("spacing", 0.), k.get("width"), k.get("cap"), None, it.get("zh", .92), it.get("tab", False))


def put(frame, it, t, end, M, W, H, person=None, keep=None, fps=25):
    """M(sc, dx, dy, slide) → 3×3。处理进出场、动态模糊、遮挡。写了 count 就是会跑的数字：字号照最后那个数定，跑的时候不会忽大忽小。"""
    L = life(it, t, end)
    if L is None:
        return
    if "count" in it:
        a, b, fmt = *it["count"], it.get("fmt", "{:,}")
        it = {"font": "didone", "wght": 800, "tab": True, **it}
        px = word_of({**it, "t": fmt.format(b)}, W, H).px
        it = {**it, "t": pt.count((t - it.get("at", 0)) / it.get("sec", 1.), a, b, fmt)}
        w = _word(it["t"], it["font"], it["wght"], it.get("it", False), it.get("spacing", 0.), None, None, px, it.get("zh", .92), it["tab"])
    else:
        w = word_of(it, W, H)
    if keep is not None and isinstance(it.get("hide"), list):          # hide = [左, 上, 右, 下]：只有这一框里的楼可以挡字，云就挡不到
        x0, y0, x1, y1 = (round(v * k) for v, k in zip(it["hide"], (W, H, W, H)))
        box = np.ones_like(keep)
        box[y0:y1, x0:x1] = keep[y0:y1, x0:x1]
        keep = box
    st = pt.spoken(L["q"], it["when"]) if "when" in it else pt.letters(L["q"], len(w.glyphs), L["letters"], it.get("gap", .045), it.get("dur", .16)) if L["letters"] else None
    Ms = M(w, L["sc"], L["dx"] * w.px, L["dy"] * w.px, L["slide"])
    if L["slide"] > .02 or L["slide"] < -.02:
        P = life(it, max(float(it.get("at", 0)), t - 1 / fps), end)
        Ms = [M(w, L["sc"], L["dx"] * w.px, L["dy"] * w.px, L["slide"] + (P["slide"] - L["slide"]) * k / 6 * .7) for k in range(7)]
    sheen = None
    if "sheen" in it:
        s = (L["q"] - it["sheen"]) / .38
        sheen = s if 0 < s < 1 else None
    draw(frame, w, Ms, fill_of(it, frame), state=st, op=L["op"] * it.get("op", 1.), person=person if it.get("behind") else None, keep=keep if it.get("hide") else None,
         thick=round(it.get("thick", 0) * w.px), side=it.get("side"), shadow=it.get("shadow", .38), glow=it.get("glow"), wipe=L["wipe"], sheen=sheen, offset=it.get("offset", 0))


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


LAYOUT = {"stair": _stair, "stack": _stack, "cap": _cap, "card": _card, "end": _end}


def head(m):
    """从人的遮罩估头的位置：中心 x、头顶 y、头高（都是像素）。"""
    r = np.where((m > .5).sum(1) > m.shape[1] * .02)[0]
    if len(r) < 40:
        return None
    y0 = r[0]
    band = m[y0:y0 + max(8, int((r[-1] - y0) * .10))]
    xs = np.where(band.max(0) > .5)[0]
    return (xs[0] + xs[-1]) / 2, y0, (xs[-1] - xs[0]) * 1.35


def route(frame, it, t, end, C, W, H, Ht):
    """地图 / 沙盘上的发光路线：线先走，箭头往前跑，针弹出来，地名跟着。坐标是素材画面里的 0–1。"""
    q = t - it.get("at", 0)
    if q < 0 or t >= it.get("to", end):
        return
    P = np.asarray(it["path"], np.float64) * [W, H]
    A = np.concatenate([[2 * P[0] - P[1]], P, [2 * P[-1] - P[-2]]])
    u = np.linspace(0, 1, 26)[:, None]
    pts = np.concatenate([.5 * ((2 * b) + (c - a) * u + (2 * a - 5 * b + 4 * c - d) * u ** 2 + (-a + 3 * b - 3 * c + d) * u ** 3) for a, b, c, d in zip(A, A[1:], A[2:], A[3:])])
    pts = cv.perspectiveTransform(pts[None], C @ Ht)[0]
    s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))])
    prog = smooth(q / it.get("sec", .7)) * s[-1]
    at = lambda d: np.array([np.interp(d, s, pts[:, 0]), np.interp(d, s, pts[:, 1])])
    line = np.int32(np.round(np.concatenate([pts[s <= prog], [at(prog)]]) * 8))
    col = tuple(float(x) for x in pt.hexbgr(it.get("color", "#ff7a1a")))
    k = it.get("width", .0085) * W
    g = np.zeros((H // 4, W // 4), np.float32)
    cv.polylines(g, [line // 4], False, 1., max(1, round(k * .9 / 4 * 3)), cv.LINE_AA, 3)
    g = cv.resize(cv.GaussianBlur(g, (0, 0), k * .55), (W, H))[..., None]
    frame[:] = np.clip(frame + (255 - frame.astype(np.float32)) * g * np.array(col, np.float32) / 255 * 1.1, 0, 255).astype(np.uint8)
    cv.polylines(frame, [line], False, col, max(2, round(k)), cv.LINE_AA, 3)
    cv.polylines(frame, [line], False, (235, 245, 255), max(1, round(k * .34)), cv.LINE_AA, 3)
    gap = k * 6.5
    for d in np.arange((q * k * 26) % gap, prog - k * 2, gap):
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
class Shot:
    def __init__(s, plan, k):
        s.p, s.k, s.d = plan, k, plan["shots"][k]
        s.W, s.H = plan.get("size", [1080, 1920])
        s.fps, s.n = plan["fps"], s.d["_n"]
        s.sec = s.n / s.fps
        s.rd = Reader(s.d, plan["_base"], s.W, s.H)
        s.kind, s.lo = s.d.get("ramp", "flat"), s.d.get("lo", .2)
        s.span, s.tm = float(s.d.get("span", s.sec)), None
        if "map" in s.d:
            s.rd.start = float(s.d.get("in", max(0, s.d["map"][0][1] - .08)))
            s.tm = np.maximum((follow(s.d["map"], s.n, s.fps) - s.rd.start), 0) * s.rd.fps
            s.span = float(s.tm[-1]) / s.rd.fps
        s.nxt = plan["shots"][k + 1].get("cut", "cut") if k + 1 < len(plan["shots"]) else "cut"
        s.cut = s.d.get("cut", "cut") if k else "cut"
        s.items = [q for it in s.d.get("text", []) for q in (LAYOUT[it["type"]](it, s.W, s.H) if it.get("type") in LAYOUT else [it])]
        s.mats = s.planes = None
        if s.rd.kind == "vid":
            s.count = max(1, math.ceil(s.span * s.rd.fps) + 2)
            if any(q.get("behind") or q.get("follow") or any(w.get("behind") for w in q.get("words", [])) for q in s.items) and s.d.get("person", True):
                s.mats = mattes(s.rd.path, s.rd.start, s.count, plan["_cache"])
        else:
            s.count = 1
        for q in s.items:
            if (q.get("type") == "plane" or q.get("track")) and s.rd.kind == "vid" and q.get("track", True):
                q["_H"] = s._track(q)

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

    def cam(s, e):
        c = s.d.get("cam") or {}
        g = lambda k, d: np.interp(e, np.linspace(0, 1, len(c[k])), c[k]) if k in c else d
        z, x, y, r = g("z", 1.), g("x", 0.) * s.W, g("y", 0.) * s.H, math.radians(g("r", 0.))
        if z == 1 and not x and not y and not r:
            return None
        cx, cy = c.get("at", [.5, .5])
        cx, cy = cx * s.W, cy * s.H
        return T2(cx + x, cy + y) @ np.array([[z * math.cos(r), -z * math.sin(r), 0], [z * math.sin(r), z * math.cos(r), 0], [0, 0, 1]]) @ T2(-cx, -cy)

    def base(s, j):
        e0, e1 = ramp(j / s.n, s.kind, s.lo), ramp((j + .7) / s.n, s.kind, s.lo)
        idx = [0]
        if s.tm is not None:
            im, idx = s.rd.frames(s.tm[j], s.tm[j] + .7 * (s.tm[j + 1] - s.tm[j]))
        elif s.rd.kind == "vid":
            im, idx = s.rd.frames(e0 * s.span * s.rd.fps, e1 * s.span * s.rd.fps)
        elif s.rd.kind == "grow":
            im = s.rd.grow(j / s.fps)
        else:
            im = s.rd.im.copy()
        C, C1 = s.cam(e0), s.cam(e1)
        person = None
        if s.mats:
            m = [imread(s.mats / f"{i:05d}.png", 0) for i in idx]
            m = [x for x in m if x is not None]
            person = cover(np.mean(m, 0).astype(np.float32), s.W, s.H, s.d.get("crop")) / 255 if m else np.zeros((s.H, s.W), np.float32)
        if C is not None:
            q = np.array([[[0, 0]], [[s.W, s.H]]], np.float64)
            fast = np.abs(cv.perspectiveTransform(q, C) - cv.perspectiveTransform(q, C1)).max()
            kw = dict(flags=cv.INTER_LINEAR, borderMode=cv.BORDER_REFLECT_101)
            if fast > 7:
                im = np.rint(sum(cv.warpPerspective(im, C + (C1 - C) * k / 5, (s.W, s.H), **kw).astype(np.float32) for k in range(6)) / 6).astype(np.uint8)
            else:
                im = cv.warpPerspective(im, C, (s.W, s.H), **kw)
            if person is not None:
                person = cv.warpPerspective(person, C, (s.W, s.H), flags=cv.INTER_LINEAR)
        return im, person, C if C is not None else np.eye(3), idx[len(idx) // 2]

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
        if s.d.get("shade"):                                         # [上边, 下边, 多暗]：字后面压一条柔的暗带，不用框
            a, b, v = s.d["shade"]
            y = np.arange(s.H, dtype=np.float32) / s.H
            v = v * np.clip((y - a) / .06 + .5, 0, 1) * np.clip((b - y) / .10 + .5, 0, 1)
            im = np.rint(im * (1 - cv.GaussianBlur(v[:, None], (0, 0), s.H * .015).reshape(-1, 1, 1))).astype(np.uint8)
        return im, person, C, idx

    def frame(s, j, raw=False):
        im, person, C, idx = s.picture(j)
        if raw:
            return im
        t = j / s.fps
        keep = pt.sky(im) if any(q.get("hide") and life(q, t, s.sec) for q in s.items) else None
        hd = head(person) if person is not None and any(q.get("follow") for q in s.items) else None
        for q in s.items:
            s.write(im, q, t, C, idx, hd, person, keep)
        return im

    def write(s, im, q, t, C, idx, hd=None, person=None, keep=None):
        s._item(im, q, t, s.sec, C, q["_H"][min(idx, len(q["_H"]) - 1)] if "_H" in q else np.eye(3), hd, person, keep, s.rd.start + idx / s.rd.fps if s.rd.kind == "vid" else t)

    def _item(s, im, q, t, end, C, Ht, hd=None, person=None, keep=None, src=0.):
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
        else:
            put(im, q, t, end, s._flat(q, hd, C @ Ht if q.get("track") else None), s.W, s.H, person, keep, s.fps)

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
        return lambda o, sc, dx, dy, sl: place(o, q.get("x", .5) * s.W + ox + dx + sl * s.W, q.get("y", .5) * s.H + oy + dy, anchor=q.get("anchor", "c"), scale=sc, rot=q.get("rot", 0))

    def out(s, j):
        im = s.frame(j)
        a, b = strength(s.cut, j, s.n, s.fps), strength_out(s.nxt, j, s.n)
        if a and s.cut == "wipe":                                    # 直边扫过：左边还是上一个镜头的最后一格
            if not hasattr(s, "_prev"):
                q = Shot(s.p, s.k - 1)
                q.nxt = "cut"
                s._prev = q.out(q.n - 1)
                q.rd.close()
            x = round(s.W * (a[0] ** .5))
            im[:, :x] = s._prev[:, :x]
        elif a:
            im = transition(im, s.cut, *a, "in", s.d.get("cut_at", (.5, .5)))
        if b:
            im = transition(im, s.nxt, *b, "out", s.d.get("out_at", (.5, .5)))
        t = s.d["_t"] + j / s.fps
        for q in s.p.get("_over", []):
            if q["_a"] <= t < q["_b"]:
                for w in q["_items"]:
                    s._item(im, w, t - q["_a"], q["_b"] - q["_a"], np.eye(3), np.eye(3))
        note = s.d.get("note", s.p.get("note") if s.d.get("ai") else None)
        if note:
            w = _word(note, "round", 400, False, 0., None, .0098 * s.H, None, .92, False)
            y = round(s.d.get("note_y", s.p.get("note_y", .142)) * s.H)
            light = im[y - 14:y + 14, round(.06 * s.W):round(.06 * s.W) + w.w].mean() > 165      # 底太亮就改深色字，一定要看得到
            draw(im, w, place(w, .06 * s.W, y, anchor="l"), ("solid", "#1d2733" if light else "#ffffff"), op=.88, shadow=0 if light else .8)
        return im


LUT = np.clip(255 * (np.linspace(0, 1, 256) + .045 * np.sin(2 * np.pi * (np.linspace(0, 1, 256) - .5))), 0, 255).astype(np.uint8)


def grade(im):
    """轻轻加一点对比和颜色，让不同来源的素材靠近。"""
    im = LUT[im]
    g = cv.cvtColor(im, cv.COLOR_BGR2GRAY)[..., None].astype(np.float32)
    return np.clip(g + (im - g) * 1.07, 0, 255).astype(np.uint8)


# ---------- 整支 ----------
def load(path):
    path = pathlib.Path(path).resolve()
    p = json.loads(path.read_text(encoding="utf-8"))
    p["_base"] = (path.parent / p.get("base", ".")).resolve()
    global BASE
    BASE = p["_base"]
    p["_cache"] = path.parent / ".cache"
    p["_cache"].mkdir(exist_ok=True)
    p.setdefault("fps", 25)
    beat = 60 / p.get("bpm", 125)
    t = 0
    for s in p["shots"]:
        sec = s["sec"] if "sec" in s else s["beats"] * beat
        a = round(t * p["fps"])
        t += sec
        s["_n"], s["_t"] = max(1, round(t * p["fps"]) - a), a / p["fps"]
    p["_total"] = round(t * p["fps"])
    ids = {s.get("id", str(i)): s for i, s in enumerate(p["shots"])}
    p["_ids"] = ids
    W, H = p.get("size", [1080, 1920])
    p["_over"] = []
    for o in p.get("over", []):
        a = ids[o["from"]]["_t"] + o.get("at", 0)
        z = ids[o["until"]]
        o = {k: v for k, v in o.items() if k not in ("at", "to")}
        items = LAYOUT[o["type"]](o, W, H) if o.get("type") in LAYOUT else [o]
        p["_over"].append({"_a": a, "_b": z["_t"] + z["_n"] / p["fps"] + o.get("end", 0), "_items": list(items)})
    return p


def when(p, at):
    """[镜头, 秒] → 全片第几秒；写数字就是全片的秒数。"""
    return p["_ids"][at[0]]["_t"] + at[1] if isinstance(at, list) else float(at)


def _segment(a):
    path, k, out = a
    cv.setNumThreads(2)
    p = load(path)
    s, tmp = Shot(p, k), out[:-4] + ".part.mp4"                     # 渲完才改名，中途停掉不会留下半截的
    ff = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{s.W}x{s.H}", "-r", str(p["fps"]), "-i", "-", "-an", "-vf", TO709, *X264, "-g", "25", "-movflags", "+faststart", tmp], stdin=subprocess.PIPE)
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
    near = [clean(s), s["_n"], S[k + 1].get("cut") if k + 1 < len(S) else None, clean(S[k - 1]) if s.get("cut") == "wipe" and k else None]
    over = [[round(q["_a"] - a, 3), round(q["_b"] - a, 3), q["_items"]] for q in p["_over"] if q["_a"] < b and q["_b"] > a]
    text = json.dumps([near, over, p["fps"], p.get("size"), p.get("note"), p.get("note_y"), bool(k)], ensure_ascii=False, sort_keys=True, default=str)
    used = [p["_base"] / f for f in sorted(set(re.findall(r'"([^"]+\.(?:jpg|jpeg|png|webp|mp4|mov|m4v))"', text, re.I)))] + [HERE / "film.py", HERE / "property_type.py"]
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
    return max(2, min(8, (os.cpu_count() or 4) - 2, round(gb / 1.9)))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("plan")
    ap.add_argument("--out")
    ap.add_argument("--still", nargs="+", metavar=("秒", "图"))
    ap.add_argument("--sheet")
    ap.add_argument("--grid", nargs="+", metavar=("镜头 秒 …", "图"), help="可以一次给几组「镜头 秒」，最后是图")
    ap.add_argument("--only", nargs="+", help="这几个镜头一定重渲（平常不用写：改过的会自己重渲）")
    ap.add_argument("--no-music", action="store_true", help="多出一版没有音乐、只有人声和音效的")
    ap.add_argument("--jobs", type=int, default=workers(), help="一次渲几个镜头（预设照电脑的记忆体算）")
    a = ap.parse_args()
    p = load(a.plan)
    if a.grid:
        ids, ims = [s.get("id", str(i)) for i, s in enumerate(p["shots"])], []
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
    seg = p["_cache"] / "seg"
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
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(seg / "list.txt"), "-i", wav, "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-movflags", "+faststart", "-t", f"{p['_total'] / p['fps']:.4f}", str(out)], check=True)
        print("→", out)


if __name__ == "__main__":
    main()
