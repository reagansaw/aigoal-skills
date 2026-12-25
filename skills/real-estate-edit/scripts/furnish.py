#!/usr/bin/env python3
"""空的房子，镜头一路往里面走，家具一边走一边一件一件进来：沙发滑进来、吊灯掉下来、地毯摊开、植物长出来。近的动得快、远的动得慢，跟真的走进去一样。给 film.py 用（镜头写 "furnish"）。
要三张同一个角度的图：装修好的照片、清空的（studio "stage": "bare"）、分件图（studio "stage": "parts"，一件家具涂一个颜色）。真的是空房，就叫它放家具（"stage": "furnished"），再出分件图。
先看它分成哪几件、房间的线对不对、走起来怎样：
  python3 furnish.py 空.jpg 装修好.jpg --parts 分件图.png --look 分件.jpg --try 试走.jpg      # 标号码、画线、印出可以贴进镜头的那一段，再试走一次印八格
pieces：["名字", "颜色", 从哪里来]，两样要一起来就写 "颜色+颜色"；同一个颜色有两样东西，后面加一个框 [左, 上, 右, 下] 指定是哪一样。没有分件图也可以自己圈：["名字", 左, 上, 右, 下, 从哪里来] 或 ["名字", [[x, y], …], 从哪里来]，坐标是占画面几成。
从哪里来：l 左边滑进来、r 右边滑进来、u 从上面掉下来、d 从地上长起来、roll 地毯摊开、pop 原地弹出来。
room：房间的线（eye 地平线、floor 墙脚、ceil 天花跟墙的交界、beam 矮天花在哪里结束），不写就自己猜。walk：镜头怎样走。leave：不是家具、不要一起动的地方。ready：一开始就装修好，只走进去。"""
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
import walk as wk  # noqa: E402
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


def real(empty, full, h):
    """真的多了一样东西的地方。只是亮了、暗了、有影子的不算：影子是整块一起变暗，颜色不会变；灯光是慢慢变的，东西的边是一下子变的。"""
    a, b = (cv.resize(x, (SW, h), interpolation=cv.INTER_AREA).astype(np.float32) + 6 for x in (empty, full))
    g = b.mean(-1, keepdims=True) / a.mean(-1, keepdims=True)
    tint = np.abs(b - a * g).max(-1)
    d = b - a
    return (np.abs(d - cv.GaussianBlur(d, (0, 0), 7)).max(-1) > 15) & ((tint > 11) | (g[..., 0] < .42) | (g[..., 0] > 1.35))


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


def base_of(k):
    """最下面那条边：回传 (哪几栏, 每一栏最低在哪里, 把脚连起来的线, 踩着那条线的地方)。"""
    xs = np.flatnonzero(k.any(0))
    yb = (k.shape[0] - 1 - np.argmax(k[::-1][:, xs], 0)).astype(np.float64)
    hull, env = cv.convexHull(np.stack([xs, yb], 1).astype(np.int32).reshape(-1, 1, 2))[:, 0], yb.copy()
    for p, q in zip(hull, np.roll(hull, -1, 0)):
        if p[0] != q[0]:
            i = (xs >= min(p[0], q[0])) & (xs <= max(p[0], q[0]))
            env[i] = np.maximum(env[i], np.interp(xs[i], *zip(*sorted([tuple(p), tuple(q)]))))
    return xs, yb, env, env - yb < .012 * k.shape[0]


def tidy(got, fixed, joined=None):
    """躺在别的东西上面的（枕头在床上）跟着一起来。大件先来，前面的小件后来：沙发给桌子挡住的那一块会补好。
    只有「后面那件是有脚的」补不好（餐桌给椅子挡住）：椅子先来。"""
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
            if "roll" not in (a[2], b[2]) and base_of(a[1])[3].mean() <= .45 and foot(b[1]) > foot(a[1]) + .015 and (ring(b[1]) & a[1]).sum() > .08 * ring(b[1]).sum():
                if fixed:
                    print(f"△ 「{b[0]}」站在「{a[0]}」前面，应该先来；现在「{a[0]}」会先空一块。把它们两个对调")
                else:
                    out.insert(j, out.pop(i))
                break
    return [tuple(q) for q in out]


def above(k, sure):
    """吊灯上面那几条线：也要跟着灯走。只收细细长长、接得到灯的。"""
    ys, xs = np.nonzero(k)
    o, top = np.zeros_like(k), {c: ys[xs == c].min() for c in np.unique(xs)}
    n, lab, st, _ = cv.connectedComponentsWithStats(cv.dilate(sure.astype(np.uint8), np.ones((9, 2), np.uint8)))
    for i in range(1, n):
        x, y, w, h = st[i, :4]
        t = [top[c] for c in range(x, x + w) if c in top]
        if t and w < 12 and h > 2.5 * w and y < min(t) and y + h > min(t) - 16:
            o |= sure & (lab == i)
    return o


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
            k = (cv.dilate(np.any([paint[c] for c in cs], 0).astype(np.uint8), disk(3)) > 0) & ~used
            for x0, y0, x1, y1 in (x for x in q[2:] if isinstance(x, (list, tuple))):      # 两样东西同一个颜色：加一个框，只拿框里面的
                lim = np.zeros_like(k)
                lim[round(y0 * h):round(y1 * h), round(x0 * w):round(x1 * w)] = True
                k &= lim
            if k.sum() < 60:
                print(f"△ 家具「{q[0]}」写的颜色 {q[1]}，剩下的没有了，跳过")
                continue
            way = next((x for x in q[2:] if x in DUR), None) if any(isinstance(x, str) for x in q[2:]) else None
            way = way or way_of(k)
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


def seam(got, full):
    """分件图是图片模型画的，两件贴在一起的边会差几点（椅背的边算到桌子去了）。贴着的那一条，照照片里真的边线重新分。"""
    h, w = got[0][1].shape
    lab, wide_ = np.ones((h, w), np.int32), [cv.dilate(k.astype(np.uint8), disk(13)) > 0 for _, k, _ in got]
    for i, (_, k, _) in enumerate(got):
        lab[k] = i + 2
    both = np.sum(wide_, 0) > 1
    if not both.any():
        return got
    was, im = lab.copy(), cv.GaussianBlur(cv.resize(full, (w, h), interpolation=cv.INTER_AREA), (0, 0), .8)
    lab[both] = 0
    lab = cv.watershed(im, lab)
    for _ in range(3):                                                       # 分水岭留下的那条线，给旁边的
        lab = np.where(lab < 1, cv.dilate(np.maximum(lab, 0).astype(np.float32), np.ones((3, 3), np.uint8)).astype(np.int32), lab)
    tone = np.stack([np.linalg.norm(im - wk.spread(im.astype(np.float32), (c if (c := cv.erode(k.astype(np.uint8), disk(7))).any() else k).astype(np.float32)), axis=-1) for _, k, _ in got])
    like = lambda q: np.take_along_axis(tone, np.clip(q - 2, 0, len(got) - 1)[None], 0)[0]
    lab = np.where(both & (was > 1) & (lab > 1) & (like(lab) < like(was) - 6), lab, was)      # 只在两件之间换，而且颜色真的比较像新的那一件；本来是地板的不动
    return [(n, lab == i + 2, w) for i, (n, _, w) in enumerate(got)]


def leftover(got, rest, empty, full):
    """没有框到的零碎，都要有主人，不然它会黏在墙上。贴着前面那件的一小圈归前面那件（椅背的边）；其余一块一块看，跟谁的边界最长就归谁（桌上的碟子、杯子、摆设归桌子）。
    门边、墙角对不准的那一点点，还有影子，不算。"""
    h, w = rest.shape
    sure, out = real(empty, full, h) & rest, [k.copy() for _, k, _ in got]
    for i, (_, k, way) in enumerate(got):
        if way == "u":
            out[i] |= above(k, sure)
    stay = [i for i, (_, _, way) in enumerate(got) if way not in ("u", "roll")]
    low = lambda i: -int(np.nonzero(got[i][1].any(1))[0].max())
    taken = np.any(out, 0)
    thing = (cv.morphologyEx((sure | taken).astype(np.uint8), cv.MORPH_CLOSE, disk(9)) > 0) & rest & ~taken
    for i in sorted(stay, key=low):                                          # 站得最前面的先拿
        near = [j for j in stay if j != i and (ring(got[i][1], 11) & got[j][1]).any()]
        k = thing & (cv.dilate(got[i][1].astype(np.uint8), disk(9 if near else 15)) > 0) & ~np.any(out, 0)
        out[i] |= k
    n, lab, st, _ = cv.connectedComponentsWithStats((thing & ~np.any(out, 0)).astype(np.uint8))
    for i in range(1, n):
        k = lab == i
        if st[i, 4] < 16 or cv.distanceTransform(k.astype(np.uint8), cv.DIST_L2, 3).max() < 2:
            continue
        r = ring(k, 5)
        j = max(range(len(got)), key=lambda j: (r & out[j]).sum() if got[j][2] != "u" else 0)
        if (r & out[j]).sum() > .12 * r.sum() and st[i, 4] < .6 * got[j][1].sum():
            out[j] |= k
    for j in stay:                                                           # 中间漏掉的一条细缝补起来
        out[j] |= (cv.morphologyEx(out[j].astype(np.uint8), cv.MORPH_CLOSE, disk(9)) > 0) & rest & ~np.any(out, 0)
    return [(n, k, w) for (n, _, w), k in zip(got, out)]


def find(empty, full, pieces=None, parts=None, names=None, joined=None, leave=()):
    """回传 [(名字, 遮罩, 从哪里来), …]，照先后排好。names = {颜色: 名字}，只是叫起来方便；joined 会填上哪一件带着哪几件一起来；leave = 不是家具的地方，框 [左, 上, 右, 下] 或多边形 [[x, y], …]（柜底的灯、镜子里的倒影）。"""
    m, fixed = differ(empty, full), bool(pieces)
    keep = np.ones(m.shape, np.uint8)
    for q in leave:
        q = q if isinstance(q[0], (list, tuple)) else [[q[0], q[1]], [q[2], q[1]], [q[2], q[3]], [q[0], q[3]]]
        cv.fillPoly(keep, [np.int32(np.round(np.float64(q) * [m.shape[1], m.shape[0]]))], 0)
    m, keep = m * keep, keep > 0
    if parts is not None and not pieces:
        ks = sorted(((n, k, way_of(k)) for n, k in colours(parts, *m.shape).items()), key=lambda q: rank(q[1], q[2]))
        flat = [q for q in ks if q[2] == "roll"]                              # 地毯只有一张：最靠近镜头、又被别的东西压着的那张
        rug = max(flat, key=lambda q: (np.nonzero(q[1].any(1))[0].max(), sum((ring(q[1]) & x[1]).sum() for x in ks if x[0] != q[0])), default=None)
        side = lambda k: "l" if np.nonzero(k.any(0))[0].mean() < k.shape[1] / 2 else "r"
        ks = sorted(((n, k, side(k) if w == "roll" and n != rug[0] else w) for n, k, w in ks), key=lambda q: rank(q[1], q[2]))
        pieces = [[(names or {}).get(n, n), n, w] for n, _, w in ks]
    if pieces:
        got, used = cut(full, m, pieces, parts)
        got = [q for q in fresh([(n, k & keep, w) for n, k, w in got], empty, full) if q[1].any()]
        if got:
            got = leftover(seam(got, full), (m > 0) & ~used, empty, full)
        return tidy(got, fixed, joined)
    ks = [(k, way_of(k)) for k in split(full, m)]
    ks.sort(key=lambda q: rank(*q))
    return tidy(fresh([(str(i + 1), k, w) for i, (k, w) in enumerate(ks)], empty, full), False)


# ---------- 每一件站在哪里 ----------
def feet(k, sp):
    """它踩在地上哪里：每一栏最低的那一点。回传 (脚的折线, 最近那只脚多远, 是不是实心的)。
    实心的（沙发、床、柜）沿着底边走；有脚的（椅子、桌子）当作一片直的板，立在最前面那两只脚上：圆桌走近了还是圆的。"""
    h, w = k.shape
    xs, yb, env, on = base_of(k)
    solid, i0 = bool(on.mean() > .45), int(yb.argmax())
    lo = hi = i0
    if solid:                                                                # 从最低那一点往两边走，底边突然跳上去就停
        while lo > 0 and yb[max(0, lo - 4)] > yb[lo] - 26:
            lo = max(0, lo - 4)
        while hi < len(xs) - 1 and yb[min(len(xs) - 1, hi + 4)] > yb[hi] - 26:
            hi = min(len(xs) - 1, hi + 4)
    else:
        side = [int(max(q, key=lambda j: (yb[j] - yb[i0]) / abs(j - i0))) for q in (range(0, i0 - 8), range(i0 + 9, len(xs))) if len(q)]
        j = max(side, key=lambda j: abs(j - i0), default=i0)
        slope = (yb[j] - yb[i0]) / (j - i0) if abs(j - i0) > .16 * w and len(xs) > .3 * w else 0.
        e = np.array([0, len(xs) - 1])
        u, y = (xs[e] + .5) / w - .5, yb[i0] + slope * (xs[e] - xs[i0])
        near = sp.low / max(.03, float(sp.v((yb[i0] + 1) / h)))
        z = np.clip(sp.low / np.maximum(sp.v((y + 1) / h), .03), .8 * near, 1.35 * near)
        z = np.minimum(z, wk.upright(sp.wall, 0., 0., u) * .985)
        return np.stack([u * z, z], 1), float(min(near, wk.upright(sp.wall, 0., 0., np.array([(xs[i0] + .5) / w - .5]))[0] * .985)), solid
    i = np.unique(np.linspace(lo, hi, min(14, hi - lo + 1)).round().astype(int))
    u = (xs[i] + .5) / w - .5
    z = sp.low / np.maximum(sp.v((env[i] + 1) / h), .03)
    z = np.minimum(np.minimum(z, z.min() * 3.), wk.upright(sp.wall, 0., 0., u) * .985)
    return np.stack([u * z, z], 1), float(z.min()), solid


def stand(comps, sp):
    """每一块家具在房间里哪里。comps = [(第几件, 遮罩, 从哪里来), …]。回传一样多的 dict：flat = 贴在地上或墙上，跟着房间走；不然有 foot、top、z。"""
    out, todo = [None] * len(comps), []
    for i, (_, k, way) in enumerate(comps):
        ys, xs = np.nonzero(k)
        todo.append((-ys.max(), i))
    for _, i in sorted(todo):                                                # 站得近的先算
        _, k, way = comps[i]
        h, w = k.shape
        ys, xs = np.nonzero(k)
        y0, y1, xc = ys.min() / h, (ys.max() + 1) / h, (xs.min() + xs.max() + 1) / 2 / w
        at = lambda z: dict(flat=False, foot=np.array([[(xc - .5) * z, z]]), top=0, z=float(z))
        wall = float(wk.upright(sp.wall, 0., 0., np.array([xc - .5]))[0])
        if way == "roll":
            out[i] = dict(flat=True, z=9.)
            continue
        if way == "u" and y0 < sp.eye - .02 and y1 < sp.foot_at(xc) - .012:
            low = max(((comps[j][1][:, xs.min():xs.max() + 1].sum(), o["z"]) for j, o in enumerate(out) if o and not o["flat"] and o["z"] > .4 * wall), default=(0, 0))
            z = low[1] if low[0] else sp.high / max(.05, -float(sp.v(y0))) if sp.high and y0 > .01 else .62 * wall       # 挂在餐桌上面的，就跟餐桌一样远
            out[i] = at(float(np.clip(z, .3 * wall, .95 * wall)))
            continue
        xb = xs[ys > ys.max() - max(4, .006 * h)]                            # 最底下那几点：下面是谁
        under = np.zeros(len(comps))
        for j, o in enumerate(out):
            if o and not o["flat"]:
                under[j] = comps[j][1][min(h - 1, ys.max() + 1):ys.max() + 10, xb.min():xb.max() + 1].sum()
        j = int(under.argmax()) if under.max() > .35 * 8 * (np.ptp(xb) + 1) and ys.max() < h - 12 else -1
        if j >= 0:
            q = comps[j][1]
            side = [c for c in (*range(xb.min() - 26, xb.min() - 5), *range(xb.max() + 6, xb.max() + 27)) if 0 <= c < w and q[:, c].any()]
            rim = float(np.median([np.argmax(q[:, c]) for c in side])) if side else h
            v = np.array([float(sp.v(y1))])
            if ys.max() > rim + .008 * h and v[0] > .02:                       # 站在它上面（花瓶在桌上）：跟桌面那一点一样远
                out[i] = at(float(sp.body(out[j], np.array([xc - .5]), v, (0, 0, 0))[0]) * .995)
                out[i]["on"] = j                                             # 画的时候，跟在它放着的那一件后面
            else:                                                              # 站在它后面，脚给挡住了
                z = sp.low / max(.03, v[0]) if y1 > sp.foot_at(xc) else wall
                out[i] = at(float(max(min(z, wall * .97), out[j]["z"] * 1.05)))
            continue
        if y1 < sp.foot_at(xc) - .012:                                       # 没有踩到地：挂在墙上、放在墙边的柜上
            out[i] = dict(flat=True, z=9.)
            continue
        foot, z, solid = feet(k, sp)
        tall = (ys < sp.eye * h).mean() > .25                                # 高过眼睛的（衣柜、灯）看不到上面，当作一片直的
        out[i] = dict(flat=False, foot=foot, top=.36 if solid and not tall else 0, z=z, solid=solid)
    for i, a in enumerate(out):                                              # 椅子塞在桌边：两个当作差不多远。错开太多，桌子给椅子挡住的那一截会露馅
        for j, b in enumerate(out):
            if not (a["flat"] or b["flat"]) and b.get("solid") is False and .5 * b["z"] < a["z"] < .93 * b["z"] and (ring(comps[i][1], 9) & comps[j][1]).sum() > .08 * ring(comps[i][1], 9).sum():
                s = min(1.3, .93 * b["z"] / a["z"])
                a["foot"], a["z"] = a["foot"] * s, a["z"] * s
                for c in out:
                    if c.get("on") == i:
                        c["foot"], c["z"] = c["foot"] * s, c["z"] * s
    return out


def under(m, others, r):
    """地毯给沙发压住的那一截有多大：看得到的那几条边直直接下去，里面才算。m、others 是小图（SW 宽）的遮罩。"""
    h, w = m.shape
    P = cv.approxPolyDP(cv.convexHull(cv.findNonZero(m.astype(np.uint8))), .012 * w, True)[:, 0].astype(np.float64)
    far = lambda k: cv.distanceTransform((~k).astype(np.uint8), cv.DIST_L2, 3)
    o = others & (cv.dilate(m.astype(np.uint8), disk(r)) > 0) & ~m & (far(m) < far(~m & ~others) + 1)      # 离看得到的地板比较近的，当地板
    c, (y, x) = P.mean(0), np.mgrid[0:h, 0:w]
    for p, q in zip(P, np.roll(P, -1, 0)):
        d = q - p
        n = np.array([d[1], -d[0]]) / (np.linalg.norm(d) + 1e-9)
        n = n if n @ (p - c) > 0 else -n
        s = np.rint(p + d * np.linspace(.1, .9, 24)[:, None] + n * 7).astype(int)
        if ((s < 0) | (s >= [w, h])).any(1).mean() > .3:
            continue
        s = np.clip(s, 0, [w - 1, h - 1])
        if others[s[:, 1], s[:, 0]].mean() < .4:                             # 这条边外面是地板：地毯到这里为止
            o &= (x - p[0]) * n[0] + (y - p[1]) * n[1] < 1
    return o


def behind(k, front, solid):
    """站着的家具，给前面那件挡住的那一截：实心的（沙发、床）照外形补完整；有脚的只补「旁边看得到的是它，不是地板」的地方。"""
    if not front.any():
        return front
    hull, far = np.zeros(k.shape, np.uint8), lambda m: cv.distanceTransform((~m).astype(np.uint8), cv.DIST_L2, 3)
    cv.fillConvexPoly(hull, cv.convexHull(cv.findNonZero(k.astype(np.uint8))), 1)
    r = int(min(35, .45 * math.sqrt(k.sum()))) | 1
    return front & (hull > 0) & (True if solid else (far(k) < far(~k & ~front)) & (cv.dilate(k.astype(np.uint8), disk(r)) > 0))


def pieces_of(k):
    """同一件里面分开的几块（两张椅子、花瓶和公仔）：各站各的。小碎片跟着最近那一块。"""
    n, lab, st, _ = cv.connectedComponentsWithStats(cv.morphologyEx(k.astype(np.uint8), cv.MORPH_CLOSE, disk(5)))
    big = [i for i in range(1, n) if st[i, 4] >= max(k.size * .0007, k.sum() * .07)]
    if len(big) < 2:
        return [k]
    far = np.stack([cv.distanceTransform((lab != i).astype(np.uint8), cv.DIST_L2, 3) for i in big]).argmin(0)
    return [k & (far == a) for a in range(len(big))]


# ---------- 动起来 ----------
def fly(o, F, A, box, way, p0, p1, span=None):
    """把一件还在路上的家具画到 o 上面。F、A = 它到位的样子（box 那一块），p0、p1 = 快门开、关的时候走到几成。span = 整件的框（分成几块的，要一起走）。"""
    H, W = o.shape[:2]
    x0, y0, x1, y1 = box
    if way == "roll":                                                        # 从一边摊到另一边，前面那一道卷起来的边比较亮
        u = np.linspace(0, 1, x1 - x0, dtype=np.float32)[None, :, None]
        u = u if (x0 + x1) / 2 < W / 2 else 1 - u
        e = out5(p0 * .8) * 1.12
        k, lip, z = A * np.clip((e - u) / .05, 0, 1), A * np.exp(-((u - e) / .035) ** 2), o[y0:y1, x0:x1]
        z[:] = np.clip(z * (1 - k) + F * k + lip * 46, 0, 255)
        return
    if way in ("d", "pop"):
        v, (h, w) = back(p0, 1.6), F.shape[:2]
        sx, sy = (1., max(.02, v)) if way == "d" else (.70 + .30 * v,) * 2
        cx, cy = w / 2, h if way == "d" else h / 2
        M = np.float32([[sx, 0, cx - cx * sx], [0, sy, cy - cy * sy]])
        k = cv.warpAffine(A[..., 0], M, (w, h), flags=cv.INTER_LINEAR)[..., None] * min(1., p0 * 4 + .2)
        f, z = cv.warpAffine(F, M, (w, h), flags=cv.INTER_LINEAR, borderMode=cv.BORDER_REPLICATE), o[y0:y1, x0:x1]
        z[:] = z * (1 - k) + f * k
        return
    # 滑进来、掉下来：开头最快，最后过头一点点再回来
    go = lambda p: 1 - out5(p) + .012 * math.sin(math.pi * min(1., max(0., (p - .55) / .45)))
    a0, b0, a1, b1 = span or box
    far = {"l": -(a1 + .06 * W), "r": W - a0 + .06 * W, "u": -(b1 + .04 * H)}[way]
    a, b = go(p0) * far, go(p1) * far
    L, v, dx = max(1, round(abs(a - b))), (a + b) / 2, way != "u"            # 快门开着的时候走了多远，就沿着那个方向抹多长
    r = L // 2 + 2
    X0, X1 = (max(0, math.floor(x0 + v) - r), min(W, math.ceil(x1 + v) + r)) if dx else (x0, x1)
    Y0, Y1 = (y0, y1) if dx else (max(0, math.floor(y0 + v) - r), min(H, math.ceil(y1 + v) + r))
    if X1 - X0 < 2 or Y1 - Y0 < 2:
        return
    P, edge = np.dstack([F * A, A]), [0, 0, 0, 0]
    if dx and x0 < 4 or not dx and y0 < 4 or dx and x1 > W - 4:              # 贴着画面边的东西，外面那一半是看不到的，抹的时候不要变透明
        edge[2 if dx and x0 < 4 else 3 if dx else 0] = r + 4
        P = cv.copyMakeBorder(P, *edge, cv.BORDER_REPLICATE)
    q = cv.warpAffine(P, np.float32([[1, 0, x0 - edge[2] + (v if dx else 0) - X0 + r * dx], [0, 1, y0 - edge[0] + (0 if dx else v) - Y0 + r * (not dx)]]), (X1 - X0 + 2 * r * dx, Y1 - Y0 + 2 * r * (not dx)), flags=cv.INTER_LINEAR)
    if L > 1:
        q = cv.blur(q, (L, 1) if dx else (1, L), borderType=cv.BORDER_REPLICATE)
    q, z = q[r * (not dx):r * (not dx) + Y1 - Y0, r * dx:r * dx + X1 - X0], o[Y0:Y1, X0:X1]
    z[:] = z * (1 - q[..., 3:]) + q[..., :3]


def path_of(shot):
    """这个镜头怎样走进去。shot["_sec"] = 几秒，shot["_rush"] = 头尾要不要冲。walk = false 就站着不动（检查会打 ✗）。"""
    w = shot["furnish"].get("walk", "in")
    w = w if isinstance(w, dict) else {"to": w} if isinstance(w, str) else {"power": 0. if w in (False, 0) else 1.}
    if w.get("to", "in") not in wk.WAYS:
        raise SystemExit(f"walk 写的「{w['to']}」没有这种走法。可以用：{'、'.join(wk.WAYS)}")
    return wk.Path(shot.get("_sec", 4.), w.get("to", "in"), float(w.get("power", shot["furnish"].get("power", 1.))), shot.get("_rush", (0, 0)))          # power 写在 walk 里面、外面都可以


class Room:
    """empty、full 都已经裁成画面大小。spec = 镜头里 furnish 那一栏，path = 镜头怎样走。房间（地、墙、天花）一层，家具一件一层，各走各的。"""

    def __init__(s, empty, full, spec, beat=.5, also=(), parts=None, path=None):
        s.H, s.W = H, W = full.shape[:2]
        s.path, s.sp, s.looks, s.cover = path or wk.Path(4.), wk.Space(W, H, spec.get("room") or wk.guess(empty)), [(full, -9.), *also], None
        s.got = spec.get("_got") or find(empty, full, spec.get("pieces"), parts, leave=spec.get("leave", ()))
        s.when = [-9.] * len(s.got) if spec.get("ready") else when(spec, len(s.got), beat)
        s.sec = [float(spec.get("dur", DUR[w])) for _, _, w in s.got]
        s.first, s.done = min(s.when, default=0.), max([a + d for a, d in zip(s.when, s.sec)], default=0.)
        comps = [(i, k, w) for i, (_, ks, w) in enumerate(s.got) for k in pieces_of(ks) if k.any()]
        for i, (own, k, way) in enumerate(comps):                            # 脚给后来那一件挡住的（餐桌后面那张椅子）：等它一起来，不然会浮在半空
            ys, xs = np.nonzero(k)
            if way in ("roll", "u") or ys.max() > k.shape[0] - 12:
                continue
            xb = xs[ys > ys.max() - 5]
            low = [c[1][ys.max() + 1:ys.max() + 10, xb.min():xb.max() + 1].sum() if c[2] != "roll" else 0 for c in comps]
            j = int(np.argmax(low))
            if low[j] > .35 * 8 * (np.ptp(xb) + 1) and s.when[comps[j][0]] > s.when[own]:
                comps[i] = comps[j][0], k, comps[j][2]
        where, z = stand(comps, s.sp), W / 1080
        wide_ = lambda k: (lambda c: ((c[0] + c[-1] + 1) / 2 / k.shape[1] - .5, (c[-1] + 1 - c[0]) / 2 / k.shape[1]))(np.flatnonzero(k.any(0)))
        s.path.near([(*wide_(k), q["z"], bool(q.get("top"))) for (_, k, _), q in zip(comps, where) if not q["flat"] and k.mean() > .006])          # 走到哪里为止
        px = lambda n: max(1, round(n * z)) | 1
        up = lambda k: cv.resize(k.astype(np.float32), (W, H), interpolation=cv.INTER_LINEAR) > .5
        big = [up(k) for _, k, _ in comps]
        all_ = np.any(big, 0) if big else np.zeros((H, W), bool)
        out = 1 - cv.dilate(all_.astype(np.uint8), disk(px(15))).astype(np.float32)
        s.empty = empty.astype(np.float32)
        s.light = [wk.spread(f.astype(np.float32) - empty, out) for f, _ in s.looks]       # 家具以外的光和影子；家具底下照旁边的铺过去
        plate = np.clip(s.empty + s.light[0], 0, 255)
        behind_ = plate.copy()                                               # 一件一件叠上去：后面是沙发，就照沙发来抠，不是照墙
        s.leaf, order = [], sorted(range(len(comps)), key=lambda i: (-where[where[i].get("on", i)]["z"], "on" in where[i]))        # 远的先画
        for n, i in enumerate(order):
            (own, k, way), q, m = comps[i], where[i], big[i]
            front = np.any([comps[j][1] for j in order[n + 1:]] or [np.zeros_like(k)], 0) & ~k      # 站在它前面的东西挡住的那一截，要先补起来，镜头一走就看得到
            hide = under(k, front, 121) if way == "roll" else behind(k, front, q.get("solid"))
            if q.get("solid"):                                               # 桌脚之间看得到的那一小块沙发，也是沙发
                gap = (holes((k | hide).astype(np.uint8), k.sum() * .06) > 0) & ~k & ~hide & ~front
                k, m = k | gap, m | up(gap)
            hide = up(hide) & ~m
            A = wk.crisp(m, full, behind_, px(8)) if way != "roll" else np.clip((cv.GaussianBlur(cv.resize(k.astype(np.float32), (W, H), interpolation=cv.INTER_LINEAR), (0, 0), 3.2 * z) - .3) / .4, 0, 1)
            hide = cv.dilate(hide.astype(np.uint8), disk(3)) & ~m > 0
            lip = cv.dilate(up(front).astype(np.uint8), disk(px(15))) > 0         # 贴着前面那件的那一圈，常常沾到前面那件的颜色：不要用
            ys, xs = np.nonzero(cv.dilate((m | hide).astype(np.uint8), disk(px(19))))
            box = x0, y0, x1, y1 = xs.min(), ys.min(), xs.max() + 1, ys.max() + 1
            c, core = (slice(y0, y1), slice(x0, x1)), cv.erode(m.astype(np.uint8), disk(px(7)), borderValue=1)
            core = (core if core.sum() > .3 * m.sum() else m.astype(np.uint8)) & ~lip
            core = core if core.any() else m.astype(np.uint8)
            n_, lab, st, _ = cv.connectedComponentsWithStats(core[c])        # 桌脚中间看得到的那几小块沙发，沾到桌子的影子：桌子还没来的时候也一起补，桌子来了才放回去
            isle = np.isin(lab, [i for i in range(1, n_) if st[i, 4] < .06 * core.sum()]) if q.get("solid") else np.zeros(lab.shape, bool)
            isle &= cv.dilate((front_ := up(front)[c]).astype(np.uint8), disk(px(61))) > 0
            have, isle = core[c] & ~isle, (cv.dilate(isle.astype(np.uint8), disk(px(9))) > 0) & m[c]
            f0, want = [f[c] for f, _ in s.looks], (hide | lip & m)[c] | isle
            rough = np.median(np.abs(f0[0] - cv.GaussianBlur(f0[0].astype(np.float32), (0, 0), 3 * z)).mean(-1)[have > 0])      # 有花纹的（地毯、布沙发）搬花纹过来补；素的（云石桌面）铺颜色就好
            new = wk.clone(f0, have, want) if want.sum() > 900 * z * z and (way == "roll" or q.get("solid") and rough > 2.2) else [wk.spread(f, have.astype(np.float32)) for f in f0]
            F = [np.clip(np.where((lip | hide)[c][..., None] | isle[..., None], g, f), 0, 255).astype(np.uint8) for f, g in zip(f0, new)]
            real_ = cv.GaussianBlur((isle & ~hide[c] & ~front_).astype(np.float32), (0, 0), 2 * z)[..., None] if isle.any() else None
            soft = np.clip((cv.GaussianBlur((hide | m).astype(np.float32), (0, 0), 2.6 * z)[c] - .3) / .4, 0, 1) * (cv.dilate(hide.astype(np.uint8), disk(px(25)))[c] > 0)
            A = np.maximum(A[c], soft)
            behind_[c] = behind_[c] * (1 - A[..., None]) + F[0] * A[..., None]
            s.leaf.append(dict(q, own=own, way=way, box=box, F=F, A=A, small=None, real=None if real_ is None else [np.rint(g * (1 - real_) + f * real_).astype(np.uint8) for f, g in zip(f0, F)]))
        for q in s.leaf:
            q["small"] = cv.resize(cv.dilate(q["A"], np.ones((3, 3), np.uint8)), None, fx=1 / wk.STEP, fy=1 / wk.STEP, interpolation=cv.INTER_AREA)
        s._near(comps, where)
        s.still = {}

    def _near(s, comps, where):
        """影子跟着自己那一件来：每一点最靠近哪一件、有多近。"""
        got = [(i, k) for (i, k, w), q in zip(comps, where) if not q["flat"] or w == "roll"]
        if not got:
            s.mine = s.close = None
            return
        d = np.stack([cv.resize(cv.distanceTransform((~k).astype(np.uint8), cv.DIST_L2, 3), (270, round(270 * s.H / s.W)), interpolation=cv.INTER_AREA) for _, k in got])
        s.mine, s.close = np.array([i for i, _ in got])[d.argmin(0)], np.exp(-(d.min(0) / 26) ** 2).astype(np.float32)

    def prog(s, i, t):
        return min(1., max(0., (t - s.when[i]) / s.sec[i]))

    def look(s, t):
        """这一刻是哪一张（白天、天黑）：回传 (前一张, 后一张, 变到几成)。"""
        j = max(i for i, (_, a) in enumerate(s.looks) if t >= a)
        return max(j - 1, 0), j, smooth((t - s.looks[j][1]) / .34) if j else 1.

    def plate(s, t, one):
        """空的房间：光慢慢变过去，地毯、挂墙的东西直接贴在上面。"""
        i, j, q = s.look(t)
        if t >= s.done + .25 and q >= 1 and j in s.still:
            return s.still[j]
        K = smooth((t - s.first) / max(.2, s.done - s.first + .1))
        if s.mine is not None:
            on = np.array([smooth((t - a - d * .5) / .14) for a, d in zip(s.when, s.sec)], np.float32)[s.mine]
            K = (K * (1 - s.close) + on * s.close).astype(np.float32)
            K = cv.resize(cv.GaussianBlur(K, (0, 0), 7) if t < s.done + .25 else K, (s.W, s.H), interpolation=cv.INTER_LINEAR)[..., None]      # 两件中间的影子慢慢过去，地上不会有一块一块的边
        L = s.light[j] if q >= 1 else s.light[i] * (1 - q) + s.light[j] * q
        o = s.empty + L * K
        for x in s.leaf:
            p = s.prog(x["own"], t)
            if x["flat"] and p > 0:
                F, A = x["F"][j].astype(np.float32) if q >= 1 else x["F"][i] * (1 - q) + x["F"][j] * np.float32(q), x["A"][..., None]
                if p >= 1:
                    x0, y0, x1, y1 = x["box"]
                    z = o[y0:y1, x0:x1]
                    z[:] = z * (1 - A) + F * A
                else:
                    fly(o, F, A, x["box"], x["way"], p, s.prog(x["own"], t + one * .6), s.span(x))
        o = np.clip(o + .5, 0, 255).astype(np.uint8)
        if t >= s.done + .25 and q >= 1:
            s.still[j] = o
        return o

    def span(s, x):
        b = np.array([q["box"] for q in s.leaf if q["own"] == x["own"]])
        return b[:, 0].min(), b[:, 1].min(), b[:, 2].max(), b[:, 3].max()

    def draw(s, t, one, c, base):
        """镜头在 c 那里看到什么。"""
        W, H, sp = s.W, s.H, s.sp
        u, v = sp.rays(c)
        x, y = wk.wide(*sp.back(sp.shell(u, v, c), u, v, c), (0, 0, W, H))
        o = cv.remap(base, x, y, cv.INTER_CUBIC, borderMode=cv.BORDER_REFLECT_101).astype(np.float32)
        cover, (i, j, q) = np.zeros((H, W), np.float32), s.look(t)
        for f in s.leaf:
            p = s.prog(f["own"], t)
            if f["flat"] or p <= 0 or not f.get("top") and f["foot"][:, 1].min() < c[2] + .02:       # 还没来，或者镜头已经走过它了
                continue
            X, Y = sp.back(sp.body(f, u, v, c), u, v, c)
            x0, y0, *_ = f["box"]
            X, Y = X - np.float32(x0), Y - np.float32(y0)
            a = cv.remap(f["small"], (X + .5) / wk.STEP - .5, (Y + .5) / wk.STEP - .5, cv.INTER_LINEAR, borderMode=cv.BORDER_REPLICATE)
            ys, xs = np.nonzero(a > .004)
            if not len(ys):
                continue
            box = max(0, (xs.min() - 1) * wk.STEP), max(0, (ys.min() - 1) * wk.STEP), min(W, (xs.max() + 2) * wk.STEP), min(H, (ys.max() + 2) * wk.STEP)
            if box[2] - box[0] < 2 or box[3] - box[1] < 2:
                continue
            X, Y = wk.wide(X, Y, box)
            A = cv.remap(f["A"], X, Y, cv.INTER_LINEAR, borderMode=cv.BORDER_REPLICATE)[..., None]
            F = cv.remap(s.skin(f, j, t), X, Y, cv.INTER_CUBIC, borderMode=cv.BORDER_REPLICATE).astype(np.float32)
            if q < 1:
                F = F * np.float32(q) + cv.remap(s.skin(f, i, t), X, Y, cv.INTER_CUBIC, borderMode=cv.BORDER_REPLICATE) * np.float32(1 - q)
            z = np.s_[box[1]:box[3], box[0]:box[2]]
            if p >= 1:
                o[z] = o[z] * (1 - A) + F * A
                cover[z] = 1 - (1 - cover[z]) * (1 - A[..., 0])
            else:
                fly(o, F, A, box, f["way"], p, s.prog(f["own"], t + one * .6), None if len([1 for k in s.leaf if k["own"] == f["own"]]) < 2 else s.reach(f, box, c))
        return o, cover

    def skin(s, f, i, t):
        """前面那件还没来：补好的样子；都来齐了：照片里真的样子（桌子底下的影子）。"""
        k = smooth((t - s.done) / .3)
        return f["F"][i] if f["real"] is None or k <= 0 else f["real"][i] if k >= 1 else cv.addWeighted(f["F"][i], 1 - k, f["real"][i], k, 0)

    def reach(s, f, box, c):
        """分成几块的那一件（两张椅子），要一起走：整件在这一刻的框，用这一块的放大倍数估。"""
        a, b = f["box"], s.span(f)
        k = (box[2] - box[0]) / max(1, a[2] - a[0])
        return box[0] + (b[0] - a[0]) * k, box[1] + (b[1] - a[1]) * k, box[2] + (b[2] - a[2]) * k, box[3] + (b[3] - a[3]) * k

    def frame(s, t, one=1 / 30):
        """第 t 秒的画面。镜头走得快的那几格（冲进来、冲出去）会糊。s.cover = 家具盖住哪里（字躲在家具后面用）。"""
        base, a, b = s.plate(t, one), s.path.at(t), s.path.at(t + .55 * one)
        far = .5 * s.W * abs(b[2] - a[2]) / .30 + s.W * float(np.abs(b[:2] - a[:2]).max()) / .35
        n = min(7, max(1, math.ceil(far / (5 * s.W / 1080))))
        got = [s.draw(t, one, a + (b - a) * (k + .5) / n, base) for k in range(n)]
        s.cover = np.mean([g[1] for g in got], 0) if n > 1 else got[0][1]
        o = sum(g[0] for g in got) / n if n > 1 else got[0][0]
        i, j, q = s.look(t)
        if q < 1:                                                            # 天黑那一下：先过一下亮，再暗下来
            o = o * (1 + .30 * math.sin(math.pi * q))
        return np.clip(o + .5, 0, 255).astype(np.uint8)


def when(spec, n, beat):
    """每一件第几秒开始进来。写 on = 第几拍落地（一件一个数），不写就在 sec 秒里平均来，越后面越密一点。"""
    if spec.get("on"):
        on = [float(x) * beat for x in spec["on"]]
        on += [on[-1] + (on[-1] - on[-2] if len(on) > 1 else beat) * (i + 1) for i in range(n - len(on))]
        return [max(0., x - .10) for x in on[:n]]                            # 动作要早一点开始，落地那一下才在拍子上
    a, sec = float(spec.get("at", .15)), float(spec.get("sec", 1.1))
    return [a + sec * (i / max(1, n - 1)) ** .92 for i in range(n)]


@functools.lru_cache(8)
def _count(key, a, b, parts, pieces, leave, W, H, cache):
    """这一段一共几件、每一件多大、从哪里来（给音效用）。算一次就存起来。"""
    f = pathlib.Path(cache) / f"rooms-{key}.json"
    if not f.exists():
        import film as F
        x, y = F.cover(F.need(pathlib.Path(a)), W, H), F.cover(F.need(pathlib.Path(b)), W, H)
        x = aligned(x, y)
        got = find(x, y, json.loads(pieces), F.cover(F.need(pathlib.Path(parts)), W, H) if parts else None, leave=json.loads(leave))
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
    key = hashlib.md5(json.dumps([[str(f), os.path.getsize(f)] for f in (a, b, c) if f] + [q.get("pieces"), q.get("leave"), W, H, "f4"], default=str).encode()).hexdigest()[:12]
    got = _count(key, str(a), str(b), str(c) if c else None, json.dumps(q.get("pieces")), json.dumps(q.get("leave") or []), W, H, str(p["_cache"]))
    return [(t + float(q.get("dur", DUR[w])) * .55, w, size) for t, (_, w, size) in zip(when(q, len(got), p["_beat"]), got)]


def look(a, b, out, pieces=None, parts=None, names=(), room=None, leave=(), walk="in", sec=2.6, tried=None):
    import film as F
    y = F.need(pathlib.Path(b))
    y = F.cover(y, 1080, 1920)
    x = aligned(F.cover(F.need(pathlib.Path(a)), 1080, 1920), y)
    P = F.cover(F.need(pathlib.Path(parts)), 1080, 1920) if parts else None
    names = dict(zip(RGB, names or ()))
    dye = {v: k for k, v in names.items()}
    joined = {}
    got = find(x, y, pieces, P, names, joined, leave)
    room = room or wk.guess(x)
    if tried:                                                                # 先试走一次：八格，看镜头走进去的样子
        spec = dict(_got=got, room=room, at=.35, sec=.45 * sec, walk=walk)
        s = Room(x, y, spec, .5, (), P, path_of({"furnish": spec, "_sec": sec, "_rush": (0, 0)}))
        im = [cv.resize(s.frame(sec * (i + .5) / 8), (432, 768), interpolation=cv.INTER_AREA) for i in range(8)]
        F.imwrite(tried, np.vstack([np.hstack(im[:4]), np.hstack(im[4:])]), 88)
        far = {}
        for q in s.leaf:
            far.setdefault("贴着房间" if q["flat"] else f"{q['z']:.2f}", []).append(s.got[q["own"]][0])
        print(f"试走图：{tried}（{sec} 秒，walk = {walk}）。谁站得多远（1 = 最远的墙脚）：" + "；".join(f"{k} {'、'.join(dict.fromkeys(v))}" for k, v in sorted(far.items())))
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
    F.imwrite(out, wk.draw(o, room), 88)
    print(f"分成 {len(got)} 件，照这个次序进来。看一眼 {out}；要合并、要改方向，就改下面这份贴进镜头的 furnish：")
    print("房间的线（图上蓝色 eye = 地平线、绿色 floor = 墙脚）。绿线没有贴着墙脚，就照格子自己改点：" + '"room": ' + json.dumps(room, ensure_ascii=False))
    if pieces and all(isinstance(q[1], str) for q in pieces):                   # 已经写好颜色的：照原来那几行，只是排成进来的次序
        at = lambda q: next((i for i, g in enumerate(got) if g[0].startswith(str(q[0]))), 99)
        print(f'"parts": "{pathlib.Path(parts).name}", "pieces": ' + json.dumps(sorted(pieces, key=at), ensure_ascii=False))
        return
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
    ap.add_argument("--pieces", help="写好的 pieces（一串 JSON，或一个档案；整段 furnish 也可以，room、leave、walk 会一起拿）")
    ap.add_argument("--room", help='房间的线：{"eye": .55, "floor": [[0, .70], [.3, .66], [1, .83]]}')
    ap.add_argument("--walk", help="镜头怎样走：" + "、".join(wk.WAYS))
    ap.add_argument("--sec", type=float, default=2.6, help="试走几秒")
    ap.add_argument("--try", dest="tried", metavar="图", help="试走一次，印八格")
    a = ap.parse_args()
    read = lambda q: q and json.loads(pathlib.Path(q).read_text(encoding="utf-8") if len(q) < 200 and pathlib.Path(q).exists() else q)
    ps, room = read(a.pieces), read(a.room)
    q = ps if isinstance(ps, dict) else {}
    look(a.empty, a.full, a.look, q.get("pieces") if q else ps, a.parts, a.names, room or q.get("room"), q.get("leave", ()), a.walk or q.get("walk", "in"), a.sec, a.tried)
