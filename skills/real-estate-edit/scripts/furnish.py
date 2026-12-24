#!/usr/bin/env python3
"""空的房子，家具一件一件进来：沙发滑进来、吊灯掉下来、地毯摊开、植物长出来，最后跟装修好的照片一模一样。给 film.py 用（镜头写 "furnish"）。
要三张同一个角度的图：装修好的照片、清空的（studio "stage": "bare"）、分件图（studio "stage": "parts"，一件家具涂一个颜色）。真的是空房，就叫它放家具（"stage": "furnished"），再出分件图。
先看它分成哪几件、照什么次序进来：
  python3 furnish.py 空.jpg 装修好.jpg --parts 分件图.png --look 分件.jpg      # 每一件标号码，印出可以贴进镜头的那一段
次序、方向不满意就改 pieces：["名字", "颜色", 从哪里来]，两样要一起来就写 "颜色+颜色"。没有分件图，也可以自己圈：["名字", 左, 上, 右, 下, 从哪里来] 或 ["名字", [[x, y], …], 从哪里来]，坐标是占画面几成。
从哪里来：l 左边滑进来、r 右边滑进来、u 从上面掉下来、d 从地上长起来、roll 地毯摊开、pop 原地弹出来。"""
import argparse
import functools
import hashlib
import json
import math
import os
import pathlib
import sys

import cv2 as cv
import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
SW = 540                                                                     # 分件的时候用小一点的图
DUR = {"l": .20, "r": .20, "u": .20, "d": .20, "roll": .24, "pop": .15}      # 一件走多久才到位（秒）
out5 = lambda p: 1 - (1 - min(1., max(0., p))) ** 5
smooth = lambda p: min(1., max(0., p)) ** 2 * (3 - 2 * min(1., max(0., p)))


def back(p, s=1.3):
    p = min(1., max(0., p)) - 1
    return 1 + p * p * ((s + 1) * p + s)


# ---------- 哪里不一样、分成几件 ----------
disk = lambda n: cv.getStructuringElement(cv.MORPH_ELLIPSE, (n, n))


def holes(m, big):
    """里面的小洞补起来。"""
    n, lab, st, _ = cv.connectedComponentsWithStats(1 - m)
    for i in range(1, n):
        if st[i, 4] < big:
            m[lab == i] = 1
    return m


def differ(empty, full):
    """两张图不一样的地方（小图上的遮罩）。看颜色，也看纹理：米色沙发放在米色地板上，颜色差不多，可是皱褶不一样。整个房间一起变亮变暗的不算。"""
    w, h = SW, round(SW * full.shape[0] / full.shape[1])
    a, b = (cv.cvtColor(cv.GaussianBlur(cv.resize(x, (w, h), interpolation=cv.INTER_AREA), (0, 0), 1.1).astype(np.float32) / 255, cv.COLOR_BGR2LAB) for x in (empty, full))
    d = np.abs(a - b)
    d = np.sqrt((.55 * d[..., 0]) ** 2 + (1.1 * d[..., 1]) ** 2 + (1.1 * d[..., 2]) ** 2)
    g = lambda x: cv.GaussianBlur(x, (0, 0), 3.2)
    x, y = a[..., 0], b[..., 0]                                              # 纹理像不像：两边都素的地方不算
    mx, my = g(x), g(y)
    vx, vy, vxy = g(x * x) - mx * mx, g(y * y) - my * my, g(x * y) - mx * my
    t = (1 - (2 * vxy + 9) / (vx + vy + 9)) * np.clip(np.sqrt(np.maximum(np.maximum(vx, vy), 0)) / 4, 0, 1)
    sure, maybe = ((d > 8.5) | (t > .62)).astype(np.uint8), ((d > 4) | (t > .38)).astype(np.uint8)
    sure, maybe = cv.morphologyEx(sure, cv.MORPH_OPEN, disk(3)), cv.morphologyEx(maybe, cv.MORPH_OPEN, disk(3))
    m = cv.morphologyEx(sure | (maybe & cv.dilate(sure, disk(9))), cv.MORPH_CLOSE, disk(9))      # 有一点像、又贴着很确定的地方，也算
    n, lab, st, _ = cv.connectedComponentsWithStats(m)
    for i in range(1, n):
        if st[i, 4] < w * h * .0012:
            m[lab == i] = 0
    return holes(m, w * h * .004)


def split(full, m, most=9):
    """没有人告诉它有哪几件：照颜色和形状自己分。一块一块像，就合起来，最后剩几件大的。"""
    h, w = m.shape
    im = cv.pyrMeanShiftFiltering(cv.resize(full, (w, h), interpolation=cv.INTER_AREA), 9, 22)
    d = cv.distanceTransform(m, cv.DIST_L2, 5)
    pk = ((d >= cv.dilate(d, np.ones((19, 19), np.uint8)) - 1e-3) & (d > 3.5)).astype(np.uint8)
    n, mark = cv.connectedComponents(cv.dilate(pk, np.ones((3, 3), np.uint8)))
    mark = mark + 1
    mark[m == 0] = 1
    mark[(m > 0) & (mark == 1)] = 0
    lab = cv.watershed(im, mark.astype(np.int32))
    lab[(m == 0) | (lab <= 1)] = 0
    for _ in range(12):                                                      # 分水岭的那条线给旁边的
        z = cv.dilate(lab.astype(np.float32), np.ones((3, 3), np.uint8)).astype(np.int32)
        gap = (lab == 0) & (m > 0)
        if not gap.any():
            break
        lab[gap] = z[gap]
    tone = cv.cvtColor(im.astype(np.float32) / 255, cv.COLOR_BGR2LAB)
    while True:
        ids = [i for i in np.unique(lab) if i]
        if len(ids) < 2:
            break
        area = {i: int((lab == i).sum()) for i in ids}
        mean = {i: tone[lab == i].mean(0) for i in ids}
        edge = {}
        for a, b in ((lab[:, 1:], lab[:, :-1]), (lab[1:], lab[:-1])):
            k = (a != b) & (a > 0) & (b > 0)
            for x, y in zip(a[k], b[k]):
                q = (min(x, y), max(x, y))
                edge[q] = edge.get(q, 0) + 1
        if not edge:
            break
        cost = lambda q: np.linalg.norm(mean[q[0]] - mean[q[1]]) - 26 * edge[q] / math.sqrt(min(area[q[0]], area[q[1]])) + 9 * min(1., min(area[q[0]], area[q[1]]) / (w * h * .012))
        q = min(edge, key=cost)
        if cost(q) > 8 and len(ids) <= most:
            break
        lab[lab == q[1]] = q[0]
    return [lab == i for i in np.unique(lab) if i and (lab == i).sum() > w * h * .0015]


RGB = {"red": (255, 0, 0), "green": (0, 255, 0), "blue": (0, 0, 255), "yellow": (255, 255, 0), "magenta": (255, 0, 255), "cyan": (0, 255, 255), "orange": (255, 128, 0), "purple": (128, 0, 255), "white": (255, 255, 255), "grey": (128, 128, 128)}


def colours(parts, h, w):
    """分件图 → {颜色: 遮罩}。只认最接近的那个颜色，边上混在一起的归给旁边那件。"""
    im = cv.resize(parts, (w, h), interpolation=cv.INTER_AREA)[..., ::-1].astype(np.float32)
    names = ["black", *RGB]
    d = np.stack([np.linalg.norm(im - np.float32(RGB.get(n, (0, 0, 0))), axis=-1) for n in names])
    near, far = d.argmin(0), d.min(0)
    out = {}
    for i, n in enumerate(names[1:], 1):
        k = cv.morphologyEx(((near == i) & (far < 90)).astype(np.uint8), cv.MORPH_OPEN, np.ones((2, 2), np.uint8))
        c, lab, st, _ = cv.connectedComponentsWithStats(cv.dilate(k, np.ones((7, 7), np.uint8)))
        most = max([st[i, 4] for i in range(1, c)], default=0)
        for i in range(1, c):                                                # 别的颜色边上混出来的一点点，不算
            if st[i, 4] < max(w * h * .0009, most * .05):
                k[lab == i] = 0
        if k.sum() > w * h * .0006:
            out[n] = k > 0
    return out


def apart(k, least=.0022):
    """同一个颜色里面有几个分开的（三盏吊灯、四张椅子）：一个一个来。太小的跟着旁边那个。"""
    n, lab, st, mid = cv.connectedComponentsWithStats(k.astype(np.uint8))
    big = [i for i in range(1, n) if st[i, 4] >= k.size * least]
    if len(big) < 2:
        return [k]
    far = np.stack([cv.distanceTransform((lab != i).astype(np.uint8), cv.DIST_L2, 3) for i in big]).argmin(0)
    return [k & (far == a) for a in sorted(range(len(big)), key=lambda a: -st[big[a], 4])]


def way_of(k):
    """这一件从哪里来：贴着天花板的掉下来，矮而宽、在地上的摊开，高而窄的长起来，挂在墙上的弹出来，其他从近的那一边滑进来。"""
    h, w = k.shape
    ys, xs = np.nonzero(k)
    x0, x1, y0, y1 = xs.min() / w, xs.max() / w, ys.min() / h, ys.max() / h
    bw, bh, fill = (x1 - x0), (y1 - y0) * h / w, k.sum() / max(1, (np.ptp(xs) + 1) * (np.ptp(ys) + 1))
    if y1 < .46 and y0 < .12:
        return "u"
    if y1 > .8 and y0 > .5 and (bw > 2.4 * bh or fill < .55 and bw > .35):
        return "roll"
    if y1 < .66 and bh < .30 and bw < .5:
        return "pop"
    if bh > 1.7 * bw:
        return "d"
    return "l" if (x0 + x1) / 2 < .5 else "r"


def rank(k, way):
    """先后：大件先，灯和墙上的在中间，地毯和植物最后。地毯在别的东西底下，它先来的话，桌子那一块会空一个洞。"""
    return ({"l": 0, "r": 0, "u": 1, "pop": 1, "d": 2, "roll": 3}[way], -int(k.sum()))


def ring(k, r=7):
    return (cv.dilate(k.astype(np.uint8), disk(r)) > 0) & ~k


def there(k, empty, full):
    """这一件在空的那张里本来就在（图片模型没有拿掉）：沿着它的边走一圈，两张都看得到边。"""
    h, w = k.shape
    edge = cv.morphologyEx(k.astype(np.uint8), cv.MORPH_GRADIENT, disk(7)) > 0
    edge[:3], edge[-3:], edge[:, :3], edge[:, -3:] = 0, 0, 0, 0
    if edge.sum() < 40:
        return False
    g = [cv.GaussianBlur(cv.cvtColor(cv.resize(x, (w, h), interpolation=cv.INTER_AREA), cv.COLOR_BGR2GRAY).astype(np.float32), (0, 0), 1.2) for x in (empty, full)]
    gx, gy = ([cv.Sobel(x, cv.CV_32F, *d)[edge] for x in g] for d in ((1, 0), (0, 1)))
    top = float((gx[0] * gx[1] + gy[0] * gy[1]).sum())
    return top / max(1e-6, math.sqrt(float((gx[0] ** 2 + gy[0] ** 2).sum()) * float((gx[1] ** 2 + gy[1] ** 2).sum()))) > .62


def fresh(got, empty, full):
    """本来就在的不要再来一次。"""
    out = []
    for q in got:
        if there(q[1], empty, full):
            print(f"△ 家具「{q[0]}」在空的那张里本来就有，不会再进来一次")
        else:
            out.append(q)
    return out


def holder(k, others):
    """它放在哪一件上面：只看最下面那两成，旁边和底下是谁。盆栽的叶子挡着沙发，可是盆子站在桌上，要跟桌子一起来。没有就回 None。"""
    n, lab, st, _ = cv.connectedComponentsWithStats(k.astype(np.uint8))
    got, whole = np.zeros(len(others)), 0
    for i in range(1, n):
        if st[i, 4] >= k.sum() * .12:
            r = ring(lab == i)
            r[:int(st[i, 1] + st[i, 3] * .8)] = False
            whole += r.sum()
            got += [(r & x).sum() for x in others]
    return int(got.argmax()) if len(others) and got.max() > .7 * max(1, whole) else None


def tidy(got, fixed, joined=None):
    """躺在别的东西上面的（枕头在床上）跟着一起来；挡在前面的先来，后面那件才不会空一个洞。"""
    out, i = [list(q) for q in got], 0
    while i < len(out):
        r = ring(out[i][1])
        near = [j for j in range(i) if "roll" not in (out[i][2], out[j][2])]
        on = next((j for j in near if (r & out[j][1]).sum() > .5 * r.sum()), None)
        if on is not None:
            h = holder(out[i][1], [out[j][1] for j in near])
            on = on if h is None else near[h]
            print(f"・「{out[i][0]}」在「{out[on][0]}」上面，一起进来")
            if joined is not None:
                joined.setdefault(out[on][0], []).append(out[i][0])
            out[on][1] = out[on][1] | out[i][1]
            del out[i]
        else:
            i += 1
    foot = lambda k: float(np.nonzero(k.any(1))[0].max()) / k.shape[0]
    for i in range(len(out)):
        for j in range(i):
            a, b = out[j], out[i]                                            # a 先来，b 后来，可是 b 站在前面
            if "roll" not in (a[2], b[2]) and foot(b[1]) > foot(a[1]) + .015 and (ring(b[1]) & a[1]).sum() > .08 * ring(b[1]).sum():
                if fixed:
                    print(f"△ 「{b[0]}」站在「{a[0]}」前面，应该先来；现在「{a[0]}」会先空一块。把它们两个对调")
                else:
                    out.insert(j, out.pop(i))
                break
    return [tuple(q) for q in out]


def cut(full, m, pieces, parts=None):
    """照写好的颜色、框或多边形分件。前面的先拿，后面的拿剩下的。"""
    h, w = m.shape
    got, used = [], np.zeros_like(m, bool)
    paint = colours(parts, h, w) if parts is not None else {}
    for q in pieces:
        if isinstance(q[1], str) and set(q[1].split("+")) <= set(RGB):         # "blue+yellow"：桌子连上面的花瓶，当一件
            cs = [c for c in q[1].split("+") if c in paint]
            if len(cs) <= q[1].count("+"):
                print(f"△ 家具「{q[0]}」写的颜色 {q[1]}，分件图里面没有全部找到{'' if cs else '，跳过'}")
            if not cs:
                continue
            k = cv.dilate(np.any([paint[c] for c in cs], 0).astype(np.uint8), disk(3)) > 0
            way = q[2] if len(q) > 2 else way_of(k)
            ks = apart(k) if way == "u" or "each" in q[3:] else [k]            # 吊灯一盏一盏掉；其他要一个一个来就在后面写 "each"
            got += [(str(q[0]) + (str(i + 1) if len(ks) > 1 else ""), x & ~used, way) for i, x in enumerate(ks)]
            used |= k
            continue
        k = np.zeros((h, w), np.uint8)
        way = q[-1] if isinstance(q[-1], str) and q[-1] in DUR else None
        if isinstance(q[1], (list, tuple)):
            cv.fillPoly(k, [np.int32(np.round(np.float64(q[1]) * [w, h]))], 1)
        else:
            x0, y0, x1, y1 = q[1:5]
            k[round(y0 * h):round(y1 * h), round(x0 * w):round(x1 * w)] = 1
        whole = k.copy()
        k = holes(cv.morphologyEx(((k > 0) & (m > 0)).astype(np.uint8), cv.MORPH_CLOSE, disk(15)) & whole, int(whole.sum() * .3))      # 圈了就当它是一整件：中间跟地板像的地方也要跟着走
        k = (k > 0) & ~used
        if k.sum() < 60:
            print(f"△ 家具「{q[0]}」框的地方，两张图没有不一样，跳过")
            continue
        used |= k
        got.append((str(q[0]), k, way or way_of(k)))
    return got, used


def find(empty, full, pieces=None, parts=None, names=None, joined=None):
    """回传 [(名字, 遮罩, 从哪里来), …]，照先后排好。names = {颜色: 名字}，只是叫起来方便；joined 会填上哪一件带着哪几件一起来。"""
    m, fixed = differ(empty, full), bool(pieces)
    if parts is not None and not pieces:
        ks = sorted(((n, k, way_of(k)) for n, k in colours(parts, *m.shape).items()), key=lambda q: rank(q[1], q[2]))
        flat = [q for q in ks if q[2] == "roll"]                              # 地毯只有一张：最靠近镜头、又被别的东西压着的那张
        rug = max(flat, key=lambda q: (np.nonzero(q[1].any(1))[0].max(), sum((ring(q[1]) & x[1]).sum() for x in ks if x[0] != q[0])), default=None)
        side = lambda k: "l" if np.nonzero(k.any(0))[0].mean() < k.shape[1] / 2 else "r"
        ks = sorted(((n, k, side(k) if w == "roll" and n != rug[0] else w) for n, k, w in ks), key=lambda q: rank(q[1], q[2]))
        pieces = [[(names or {}).get(n, n), n, w] for n, _, w in ks]
    if pieces:
        got, used = cut(full, m, pieces, parts)
        got = fresh(got, empty, full)
        rest = (m > 0) & ~used                                               # 没有框到的零碎：跟着最近那一件一起来
        if rest.any() and got:
            far = np.stack([cv.distanceTransform((~k).astype(np.uint8), cv.DIST_L2, 3) for _, k, _ in got])
            near, dist = far.argmin(0), far.min(0)
            got = [(n, k | (rest & (near == i) & (dist < .035 * SW)), w) for i, (n, k, w) in enumerate(got)]
        return tidy(got, fixed, joined)
    ks = [(k, way_of(k)) for k in split(full, m)]
    ks.sort(key=lambda q: rank(*q))
    return tidy(fresh([(str(i + 1), k, w) for i, (k, w) in enumerate(ks)], empty, full), False)


# ---------- 动起来 ----------
class Room:
    """empty、full 都已经裁成画面大小。spec = 镜头里 furnish 那一栏。"""

    def __init__(s, empty, full, spec, beat=.5, also=(), parts=None):
        s.empty, s.full, s.also = empty, full, list(also)
        s.H, s.W = full.shape[:2]
        s.got = find(empty, full, spec.get("pieces"), parts)
        s.when = when(spec, len(s.got), beat)
        s.p, z = [], s.W / SW
        for (name, k, way), a in zip(s.got, s.when):
            y, x = np.nonzero(k)
            r = 6
            x0, x1, y0, y1 = max(0, int((x.min() - r) * z)), min(s.W, int((x.max() + r + 1) * z)), max(0, int((y.min() - r) * z)), min(s.H, int((y.max() + r + 1) * z))
            soft = cv.GaussianBlur(cv.dilate(k.astype(np.float32), np.ones((3, 3), np.uint8)), (0, 0), .9)
            A = cv.resize(soft, (s.W, s.H), interpolation=cv.INTER_LINEAR)[y0:y1, x0:x1]
            s.p.append(dict(name=name, way=way, a=a, d=float(spec.get("dur", DUR[way])), box=(x0, y0, x1, y1), A=np.clip(A, 0, 1)[..., None].copy()))
        s.done = max([q["a"] + q["d"] for q in s.p], default=0.)
        s.diff = full.astype(np.float32) - empty

    def rest(s, t):
        """家具以外，整个房间的光一起慢慢变过去。"""
        return smooth((t - (s.p[0]["a"] if s.p else 0)) / max(.2, s.done - (s.p[0]["a"] if s.p else 0) + .1))

    def frame(s, t, one=1 / 30):
        for im, a in reversed(s.also):                                       # 装修好以后天黑：先过一下亮，再暗下来
            if t >= a:
                q = smooth((t - a) / .34)
                was = s.full if im is s.also[0][0] else s.also[[x[0] is im for x in s.also].index(True) - 1][0]
                return im.copy() if q >= 1 else np.clip((was * (1 - q) + im * q) * (1 + .30 * math.sin(math.pi * q)), 0, 255).astype(np.uint8)
        if t >= s.done + .12:
            return s.full.copy()
        if not s.p or t <= s.p[0]["a"]:
            return s.empty.copy()
        K = np.full((s.H, s.W, 1), s.rest(t), np.float32)                    # 到位的家具那一块 = 完整的图；其他地方只慢慢调光
        near = np.zeros((s.H, s.W, 1), np.float32)
        for q in s.p:
            x0, y0, x1, y1 = q["box"]
            np.maximum(near[y0:y1, x0:x1], q["A"], out=near[y0:y1, x0:x1])
        K *= 1 - near
        fly = []
        for q in s.p:
            x0, y0, x1, y1 = q["box"]
            if t >= q["a"] + q["d"]:
                np.maximum(K[y0:y1, x0:x1], q["A"], out=K[y0:y1, x0:x1])
            elif t > q["a"]:
                fly.append(q)
        o = s.empty + s.diff * K
        front = np.zeros((s.H, s.W, 1), np.float32)                          # 先到的站在前面：后面那件从它们背后滑进来，不会盖过去
        for q in s.p:
            if t >= q["a"] + q["d"] and q["way"] != "roll" and fly:
                x0, y0, x1, y1 = q["box"]
                np.maximum(front[y0:y1, x0:x1], q["A"], out=front[y0:y1, x0:x1])
        for q in reversed(fly):
            s.fly(o, q, t, one, front if q["way"] != "u" else None)
        return np.clip(o + .5, 0, 255).astype(np.uint8)

    def fly(s, o, q, t, one, front=None):
        x0, y0, x1, y1 = q["box"]
        F, A, way = s.full[y0:y1, x0:x1].astype(np.float32), q["A"], q["way"]
        p = lambda e: min(1., max(0., (t + e - q["a"]) / q["d"]))
        if way == "roll":                                                    # 从一边摊到另一边，前面那一道卷起来的边比较亮
            left = (x0 + x1) / 2 < s.W / 2
            u = np.linspace(0, 1, x1 - x0, dtype=np.float32)[None, :, None]
            u = u if left else 1 - u
            e = out5(p(0) * .8) * 1.12
            k = A * np.clip((e - u) / .05, 0, 1)
            lip = A * np.exp(-((u - e) / .035) ** 2)
            z = o[y0:y1, x0:x1]
            z[:] = np.clip(z * (1 - k) + F * k + lip * 46, 0, 255)
            return
        if way in ("d", "pop"):
            v = back(p(0), 1.6)
            h, w = F.shape[:2]
            sx, sy = (1., max(.02, v)) if way == "d" else (.70 + .30 * v,) * 2
            cx, cy = w / 2, h if way == "d" else h / 2
            M = np.float32([[sx, 0, cx - cx * sx], [0, sy, cy - cy * sy]])
            k = cv.warpAffine(A[..., 0], M, (w, h), flags=cv.INTER_LINEAR)[..., None] * min(1., p(0) * 4 + .2)
            f = cv.warpAffine(F, M, (w, h), flags=cv.INTER_LINEAR, borderMode=cv.BORDER_REPLICATE)
            k = k * (1 - front[y0:y1, x0:x1]) if front is not None else k
            z = o[y0:y1, x0:x1]
            z[:] = z * (1 - k) + f * k
            return
        # 滑进来、掉下来：开头最快，最后过头一点点再回来
        go = lambda e: 1 - out5(p(e)) + .012 * math.sin(math.pi * min(1., max(0., (p(e) - .55) / .45)))
        far = {"l": -(x1 + .06 * s.W), "r": s.W - x0 + .06 * s.W, "u": -(y1 + .04 * s.H)}[way]
        a, b = go(0) * far, go(one * .6) * far
        L, v, dx = max(1, round(abs(a - b))), (a + b) / 2, way != "u"        # 快门开着的时候走了多远，就沿着那个方向抹多长
        r = L // 2 + 2
        X0, X1 = (max(0, math.floor(x0 + v) - r), min(s.W, math.ceil(x1 + v) + r)) if dx else (x0, x1)
        Y0, Y1 = (y0, y1) if dx else (max(0, math.floor(y0 + v) - r), min(s.H, math.ceil(y1 + v) + r))
        if X1 - X0 < 2 or Y1 - Y0 < 2:
            return
        P = np.dstack([F * A, A])
        if dx and x0 < 4 or not dx and y0 < 4 or dx and x1 > s.W - 4:         # 贴着画面边的东西，外面那一半是看不到的，抹的时候不要变透明
            edge = [0, 0, 0, 0]
            edge[2 if dx and x0 < 4 else 3 if dx else 0] = r + 4
            P = cv.copyMakeBorder(P, *edge, cv.BORDER_REPLICATE)
        else:
            edge = [0, 0, 0, 0]
        q4 = cv.warpAffine(P, np.float32([[1, 0, x0 - edge[2] + (v if dx else 0) - X0 + r * dx], [0, 1, y0 - edge[0] + (0 if dx else v) - Y0 + r * (not dx)]]), (X1 - X0 + 2 * r * dx, Y1 - Y0 + 2 * r * (not dx)), flags=cv.INTER_LINEAR)
        if L > 1:
            q4 = cv.blur(q4, (L, 1) if dx else (1, L), borderType=cv.BORDER_REPLICATE)
        q4 = q4[r * (not dx):r * (not dx) + Y1 - Y0, r * dx:r * dx + X1 - X0]
        q4 = q4 * (1 - front[Y0:Y1, X0:X1]) if front is not None else q4
        z = o[Y0:Y1, X0:X1]
        z[:] = z * (1 - q4[..., 3:]) + q4[..., :3]


def when(spec, n, beat):
    """每一件第几秒开始进来。写 on = 第几拍落地（一件一个数），不写就在 sec 秒里平均来，越后面越密一点。"""
    if spec.get("on"):
        on = [float(x) * beat for x in spec["on"]]
        on += [on[-1] + (on[-1] - on[-2] if len(on) > 1 else beat) * (i + 1) for i in range(n - len(on))]
        return [max(0., x - .10) for x in on[:n]]                            # 动作要早一点开始，落地那一下才在拍子上
    a, sec = float(spec.get("at", .15)), float(spec.get("sec", 1.1))
    return [a + sec * (i / max(1, n - 1)) ** .92 for i in range(n)]


@functools.lru_cache(8)
def _count(key, a, b, parts, pieces, W, H, cache):
    """这一段一共几件、每一件多大、从哪里来（给音效用）。算一次就存起来。"""
    f = pathlib.Path(cache) / f"rooms-{key}.json"
    if not f.exists():
        import film as F
        x, y = F.cover(F.need(pathlib.Path(a)), W, H), F.cover(F.need(pathlib.Path(b)), W, H)
        x = aligned(x, y)
        got = find(x, y, json.loads(pieces), F.cover(F.need(pathlib.Path(parts)), W, H) if parts else None)
        t = f.with_name(f"{f.stem}-{os.getpid()}.json")
        t.write_text(json.dumps([[n, w, float(k.mean())] for n, k, w in got], ensure_ascii=False), encoding="utf-8")
        os.replace(t, f)
    return json.loads(f.read_text(encoding="utf-8"))


def aligned(empty, full):
    """空的那张对到装修好那张上面（图片模型会差一两个像素）。"""
    import film as F
    H, gain = F._whole(empty, full)
    return np.clip(cv.warpPerspective(empty, H, (full.shape[1], full.shape[0]), flags=cv.INTER_CUBIC, borderMode=cv.BORDER_REPLICATE) * (1 + (gain - 1) * .5), 0, 255).astype(np.uint8)


def same_room(empty, full):
    """两张是不是同一间房、同一个角度：回传 (空屋里的线（天花、墙角、门框）有几成还在, 画面变了几成)。
    对的：八成以上还在、变了六成以内。不同房间、不同角度、左右反了：只剩两到四成、变了九成。"""
    import film as F
    h = round(540 * full.shape[0] / full.shape[1])
    a, b = (cv.resize(x, (540, h), interpolation=cv.INTER_AREA) for x in (empty, full))
    a = aligned(a, b)
    line = lambda u: np.hypot(*(cv.Sobel(cv.cvtColor(cv.GaussianBlur(u, (0, 0), 1.5), cv.COLOR_BGR2GRAY).astype(np.float32), 5, *k) for k in ((1, 0), (0, 1))))
    x, y = line(a), cv.dilate(line(b), np.ones((5, 5), np.uint8))
    k = x > np.percentile(x, 88)
    return float((y[k] > .45 * x[k]).mean()), float((differ(a, b) > 0).mean())


def landings(p, shot):
    """每一件到位那一刻：[(镜头第几秒, 从哪里来, 占画面多大), …]。"""
    q, (W, H) = shot["furnish"], p.get("size", [1080, 1920])
    a, b = p["_base"] / q["empty"], p["_base"] / q["full"]
    c = p["_base"] / q["parts"] if q.get("parts") else None
    key = hashlib.md5(json.dumps([[str(f), os.path.getsize(f)] for f in (a, b, c) if f] + [q.get("pieces"), W, H, "f2"], default=str).encode()).hexdigest()[:12]
    got = _count(key, str(a), str(b), str(c) if c else None, json.dumps(q.get("pieces")), W, H, str(p["_cache"]))
    return [(t + float(q.get("dur", DUR[w])) * .55, w, size) for t, (_, w, size) in zip(when(q, len(got), p["_beat"]), got)]


def look(a, b, out, pieces=None, parts=None, names=()):
    import film as F
    y = F.need(pathlib.Path(b))
    y = F.cover(y, 1080, 1920)
    x = aligned(F.cover(F.need(pathlib.Path(a)), 1080, 1920), y)
    P = F.cover(F.need(pathlib.Path(parts)), 1080, 1920) if parts else None
    names = dict(zip(RGB, names or ()))
    dye = {v: k for k, v in names.items()}
    joined = {}
    got = find(x, y, pieces, P, names, joined)
    o = y.copy()
    for i, (n, k, w) in enumerate(got):
        c = tuple(int(v) for v in cv.cvtColor(np.uint8([[[i * 47 % 180, 210, 255]]]), cv.COLOR_HSV2BGR)[0, 0])
        m = cv.resize(k.astype(np.uint8), (1080, 1920), interpolation=cv.INTER_NEAREST)
        o[m > 0] = np.rint(o[m > 0] * .55 + np.array(c) * .45)
        cs, _ = cv.findContours(m, cv.RETR_EXTERNAL, cv.CHAIN_APPROX_SIMPLE)
        cv.drawContours(o, cs, -1, c, 4)
        d = cv.distanceTransform(m, cv.DIST_L2, 5)
        cy, cx = np.unravel_index(int(d.argmax()), d.shape)
        cv.putText(o, f"{i + 1}{w}", (int(cx) - 30, int(cy) + 16), 0, 1.5, (0, 0, 0), 9, cv.LINE_AA)
        cv.putText(o, f"{i + 1}{w}", (int(cx) - 30, int(cy) + 16), 0, 1.5, (255, 255, 255), 3, cv.LINE_AA)
    for i in range(1, 10):                                                   # 印格线，要自己写框的时候看得到坐标
        cv.line(o, (108 * i, 0), (108 * i, 1920), (255, 255, 255), 1)
        cv.line(o, (0, 192 * i), (1080, 192 * i), (255, 255, 255), 1)
        cv.putText(o, f".{i}", (108 * i + 4, 30), 0, .9, (0, 0, 255), 2)
        cv.putText(o, f".{i}", (4, 192 * i - 6), 0, .9, (0, 0, 255), 2)
    F.imwrite(out, o, 88)
    print(f"分成 {len(got)} 件，照这个次序进来。看一眼 {out}；要合并、要改方向，就改下面这份贴进镜头的 furnish：")
    if parts:
        rows = {}
        for n, k, w in got:
            m = n.rstrip("0123456789") or n
            of = lambda n: dye.get(n, n) if not pieces else next(q[1] for q in pieces if n.startswith(str(q[0])))
            rows.setdefault(of(m), [m, "+".join([of(m)] + [of(x) for x in joined.get(n, [])]), w])
        print(f'"parts": "{pathlib.Path(parts).name}", "pieces": ' + json.dumps(list(rows.values()), ensure_ascii=False))
        return
    rows = []
    for n, k, w in got:
        ys, xs = np.nonzero(k)
        h_, w_ = k.shape
        rows.append([n] + [round(float(v), 3) for v in (xs.min() / w_, ys.min() / h_, (xs.max() + 1) / w_, (ys.max() + 1) / h_)] + [w])
    print('"pieces": ' + json.dumps(rows, ensure_ascii=False))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("empty")
    ap.add_argument("full")
    ap.add_argument("--look", default="分件.jpg")
    ap.add_argument("--parts", help="分件图：一件家具一个颜色")
    ap.add_argument("--names", nargs="+", help="照素材单 pieces 的次序，给每一件一个中文名：沙发 抱枕 圆桌 …")
    ap.add_argument("--pieces", help="写好的 pieces（一串 JSON，或一个档案）")
    a = ap.parse_args()
    ps = a.pieces and json.loads(pathlib.Path(a.pieces).read_text(encoding="utf-8") if pathlib.Path(a.pieces).exists() else a.pieces)
    look(a.empty, a.full, a.look, ps, a.parts, a.names)
