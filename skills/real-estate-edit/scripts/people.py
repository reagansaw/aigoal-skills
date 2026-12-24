#!/usr/bin/env python3
"""人物闪现、闪走：同一个地方，前一格没有人，下一格人就站在那里；讲完，人和字同一格不见，空的房间留半秒，镜头才冲去下一个地方。
给 film.py 用（剪辑单写 "cut": "appear" / "vanish"）。自己跑，就是从一段影片里做一张「没有人的画面」：
  python3 people.py 主持人.mp4 --at 3.8 --out 空镜.jpg      # 用同一段影片别的时间，把人后面的背景拼回来，不用点数
拼不满（人从头到尾站着没有动）就会讲还缺几成，那就用 studio 拿掉人：素材单 images 写 "stage": "nobody"，0.13 点。
时间照参考片一格一格量，看 references/people.md。"""
import argparse
import math
import pathlib
import sys

import cv2 as cv
import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import effects as fx  # noqa: E402

smooth = lambda x: np.clip(x, 0, 1) ** 2 * (3 - 2 * np.clip(x, 0, 1))


# ---------- 没有人的画面 ----------
def hole(person, a=None, b=None):
    """要挖掉多大一块：人，外面多留一圈，再加上他的影子和倒影（跟空镜比，差很多又连着人的地方）。"""
    H, W = person.shape
    w, h = 270, round(270 * H / W)
    p = (cv.resize(person, (w, h), interpolation=cv.INTER_AREA) > .12).astype(np.uint8)
    p = cv.dilate(p, cv.getStructuringElement(cv.MORPH_ELLIPSE, (9, 9)))
    if a is not None:
        x, y = (cv.GaussianBlur(cv.resize(i, (w, h), interpolation=cv.INTER_AREA), (0, 0), 2).astype(np.float32) for i in (a, b))
        near = cv.dilate(p, cv.getStructuringElement(cv.MORPH_ELLIPSE, (45, 45)))
        d = ((np.abs(x - y).max(-1) > 26) | (p > 0)).astype(np.uint8) & near
        n, lab = cv.connectedComponents(cv.morphologyEx(d, cv.MORPH_OPEN, np.ones((3, 3), np.uint8)) | p)
        for i in np.unique(lab[p > 0]):
            if i:
                p |= (lab == i).astype(np.uint8)
        p = cv.dilate(p, cv.getStructuringElement(cv.MORPH_ELLIPSE, (5, 5)))
    return cv.resize(cv.GaussianBlur(p.astype(np.float32), (0, 0), 2.2), (W, H), interpolation=cv.INTER_CUBIC).clip(0, 1)


def empty_of(shot, plate, person):
    """shot = 有人的那一格，plate = 同一个地方没有人（已经对好位置）。只把人那一块换掉，其他还是原来那一格，所以接过去看不到跳。"""
    m = hole(person, shot, plate)
    a, b, k = shot.astype(np.float32), plate.astype(np.float32), (1 - m)[..., None]
    s = shot.shape[1] / 8 * .07                                               # 旁边的颜色差多少，里面就跟着调多少
    small = lambda x: cv.GaussianBlur(cv.resize(x, None, fx=1 / 8, fy=1 / 8, interpolation=cv.INTER_AREA), (0, 0), s)
    g = np.clip((small(a * k) + 2) / (small(b * k) + 2), .72, 1.38)
    g = cv.resize(g, (shot.shape[1], shot.shape[0]), interpolation=cv.INTER_LINEAR)
    return np.clip(a * k + b * g * m[..., None] + .5, 0, 255).astype(np.uint8)


# ---------- 人不见那一下 ----------
def gone(im, t, one, at=(.5, .6), r=.30, lens=1.):
    """人不见以后第 t 秒：第一格整个画面往前糊一下，人原来站的地方鼓一个圆圆的镜片，之后整个房间像水面一样晃半秒，停稳。"""
    if t > .75:
        return im
    if lens:                                                                  # 先变形再糊，糊才会盖住变形的边
        q = .85 * lens * math.sin(math.pi * min(1., max(0., (t + one * .6) / .18)))
        if q > .02:
            im = fx.bubble(im, at, r, q)
        im = fx.wobble(im, .30 * lens * math.exp(-t / .21) * math.cos(2 * math.pi * (t + .02) / .40))
    p = .12 * math.exp(-t / .036)
    return fx.move(im, (p, 0, 0, 0), (p * .2, 0, 0, 0), at, 1.) if p > .01 else im


# ---------- 人出现那一下 ----------
def fuzz(im, person):
    """人站过的那一块跟旁边比有多清楚：1 = 一样清楚，0.6 以下 = 糊（从影片拼不回来、用猜的）。"""
    w, h = 540, round(540 * im.shape[0] / im.shape[1])
    u = cv.cvtColor(cv.resize(im, (w, h), interpolation=cv.INTER_AREA), cv.COLOR_BGR2GRAY).astype(np.float32)
    m = (cv.resize(person, (w, h), interpolation=cv.INTER_AREA) > .5).astype(np.uint8)
    f = cv.GaussianBlur(np.abs(u - cv.GaussianBlur(u, (0, 0), 1.6)), (0, 0), 6)
    far = cv.distanceTransform(1 - m, cv.DIST_L2, 5)
    a, b = f[cv.erode(m, np.ones((15, 15), np.uint8)) > 0], f[(far > 12) & (far < 90)]
    if min(len(a), len(b)) < 500:
        return 1.
    return float(max(np.median(a) / max(.3, np.median(b)), np.percentile(a, 70) / max(.3, np.percentile(b, 70))))


def hands(im, p, keep):
    """手腕很细，手会被当成别的东西拿掉。跟脸同一个肤色的那几块放回来，椅子、桌角不会。im、p、keep 都是小图。"""
    ys = np.flatnonzero(keep.sum(1) > keep.shape[1] * .02)
    if len(ys) < 40:
        return keep
    xs = np.flatnonzero(keep[ys[0]:ys[0] + max(4, int((ys[-1] - ys[0]) * .10))].max(0))
    x, y, s = (xs[0] + xs[-1]) / 2, ys[0], (xs[-1] - xs[0]) * 1.35            # 头：中间、头顶、多高
    lab = cv.cvtColor(im.astype(np.float32) / 255, cv.COLOR_BGR2LAB)
    face = lab[int(y + .48 * s):int(y + .80 * s), max(0, int(x - .16 * s)):int(x + .16 * s)].reshape(-1, 3)
    if len(face) < 30:
        return keep
    c = np.median(face, 0)
    skin = (np.hypot(lab[..., 1] - c[1], lab[..., 2] - c[2]) < 13) & (np.abs(lab[..., 0] - c[0]) < 32)
    n, part, st, _ = cv.connectedComponentsWithStats(p & (1 - keep))
    for i in range(1, n):
        k = part == i
        if 10 < st[i, 4] < p.size * .022 and skin[k].mean() > .30:
            keep = keep | k.astype(np.uint8)
    return keep


def steady(im, person, firm):
    """firm = 前后几格都有的地方。只有这一格才有的东西（椅子、桌角）不算人；手挥得快，前后几格也没有，跟脸同一个肤色的就留着。"""
    H, W = person.shape
    w, h = 360, round(360 * H / W)
    small = lambda x: cv.resize(x, (w, h), interpolation=cv.INTER_AREA)
    p = (small(person) > .28).astype(np.uint8)
    keep = p & (small(firm) > .5).astype(np.uint8)
    more = hands(small(im), p, keep) & (1 - keep)
    more = cv.resize(cv.dilate(more, np.ones((7, 7), np.uint8)).astype(np.float32), (W, H), interpolation=cv.INTER_LINEAR)
    return person * np.maximum(firm, more)


def solid(person, im=None):
    """剪影要干净：耳环、纽扣那种小洞补起来，连着手的椅子、桌角那种小块拿掉；手和飘起来的头发要留着。"""
    H, W = person.shape
    w, h = 360, round(360 * H / W)
    small = lambda x: cv.copyMakeBorder(cv.resize(x, (w, h), interpolation=cv.INTER_AREA), 12, 12, 12, 12, cv.BORDER_REPLICATE)
    p = (small(person) > .28).astype(np.uint8)
    disk = lambda n: cv.getStructuringElement(cv.MORPH_ELLIPSE, (n, n))
    core = cv.morphologyEx(p, cv.MORPH_OPEN, disk(11))
    n, lab, st, _ = cv.connectedComponentsWithStats(core)
    if n > 1:
        keep = cv.dilate((lab == 1 + int(np.argmax(st[1:, 4]))).astype(np.uint8), disk(17)) & p
        if im is not None:
            keep = hands(small(im), p, keep)
        n, lab, st, _ = cv.connectedComponentsWithStats(1 - keep)
        for i in range(1, n):                                                 # 里面的小洞
            if st[i, 4] < w * h * .004:
                keep[lab == i] = 1
        p = cv.morphologyEx(keep, cv.MORPH_CLOSE, disk(5))
    p = cv.dilate(p, disk(3))                                                 # 大一圈，盖住头发边那一条深色
    k = cv.resize(cv.GaussianBlur(p[12:-12, 12:-12].astype(np.float32), (0, 0), .8), (W, H), interpolation=cv.INTER_LINEAR)
    return np.clip((k - .3) / .4, 0, 1).astype(np.float32)


def white_of(im, person, glow=.55):
    """人变成一块全白的剪影，边上带一点光。剪影旁边飘出来的黑头发丝也收掉，不然白影外面会挂着几条线。"""
    m = solid(person, im)
    n = round(im.shape[1] * .013)
    disk = lambda r: cv.getStructuringElement(cv.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))
    near = cv.GaussianBlur(cv.dilate(m, disk(4 * n)), (0, 0), n * .8)
    ys, least = np.flatnonzero((m > .5).sum(1) > im.shape[1] * .02), 14.
    if len(ys):                                                               # 只收头旁边那几条细的深色线，别的地方一点都不要动，不然背景会变成一块一块
        xs = np.flatnonzero((m[ys[0]:ys[0] + max(8, len(ys) // 10)] > .5).any(0))
        y, s = np.arange(im.shape[0], dtype=np.float32)[:, None], 1.35 * (xs[-1] - xs[0])
        near *= np.clip((ys[0] + 2.2 * s - y) / (.08 * im.shape[1]), 0, 1)
        least = 5 + 9 * np.clip((y - ys[0] - .15 * s) / (.3 * s), 0, 1)       # 头顶那几根最细，也要收
    line = cv.morphologyEx(cv.cvtColor(im, cv.COLOR_BGR2GRAY), cv.MORPH_BLACKHAT, disk(n)).astype(np.float32)
    near = (near * cv.GaussianBlur(np.clip((line - least) / (least * 1.5), 0, 1), (0, 0), n * .12))[..., None]
    im = im + (cv.GaussianBlur(cv.morphologyEx(im, cv.MORPH_CLOSE, disk(n)), (0, 0), n * .35).astype(np.float32) - im) * near
    g = cv.resize(cv.GaussianBlur(cv.resize(m, None, fx=.125, fy=.125, interpolation=cv.INTER_AREA), (0, 0), 5), (im.shape[1], im.shape[0]), interpolation=cv.INTER_LINEAR)
    k = np.maximum(m, np.clip(g * glow, 0, 1))[..., None]
    return np.rint(im + (255. - im) * k).astype(np.uint8)


def come(im, person, t, how="flash", before=None):
    """人出现以后第 t 秒。flash：白剪影两格 → 真人两格 → 白剪影一格 → 站好。strobe：背景先爆白、人正常 → 正常 → 换成人是白的 → 正常。
    white：整个画面过亮，人从光里面慢慢清楚。before = 没有人的那一格。"""
    f = int(t * 30 + 1e-3)
    if how == "flash":
        if f < 2 or f == 4:
            return white_of(im, person)
        return fx.bright(im, .11 * math.exp(-max(0., t - .167) / .07)) if f > 4 else im
    if how == "strobe":
        if f in (0, 1):
            k = person[..., None]
            return np.rint(255 - (255 - im.astype(np.float32)) * (.12 + .88 * k)).astype(np.uint8)
        return white_of(im, person) if f in (4, 5) else im
    a = float(smooth((t + .02) / .11))
    if before is not None and a < 1:
        s = im.shape[1] * .022 * (1 - a) + .1
        im = np.rint(before * (1 - a) + cv.GaussianBlur(im, (0, 0), s) * a).astype(np.uint8)
    return fx.bright(im, 1.05 * math.exp(-t / .17))


# ---------- 从同一段影片拼一张没有人的 ----------
def collect(path, at, out):
    import film as F
    path = pathlib.Path(path).resolve()
    w, h, fps, dur = F.probe(path)
    cache = pathlib.Path(out).resolve().parent / ".cache"
    cache.mkdir(exist_ok=True)
    n = int(dur * fps)
    d = F.mattes(path, 0., n, cache)
    c = cv.VideoCapture(str(path))
    fr = []
    while True:
        ok, im = c.read()
        if not ok:
            break
        fr.append(im)
    i0 = min(len(fr) - 1, round(at * fps))
    H, W = fr[i0].shape[:2]
    who = lambda i: cv.resize(F.imread(d / f"{min(i, len(list(d.glob('*.png'))) - 1):05d}.png", 0), (W, H)).astype(np.float32) / 255
    me = who(i0)
    need = cv.dilate((me > .10).astype(np.uint8), np.ones((25, 25), np.uint8)) > 0
    tone = lambda x, k: [x[k].reshape(-1, 3).mean(0)] if k.any() else [np.ones(3)]
    stack, seen = [], []
    for i in sorted({int(v) for v in np.linspace(0, len(fr) - 1, min(24, len(fr)))} - {i0}):
        p = who(i)
        G, gain = F._whole(fr[i], fr[i0])
        x = cv.warpPerspective(fr[i], G, (W, H), flags=cv.INTER_CUBIC, borderMode=cv.BORDER_CONSTANT, borderValue=(0, 0, 0))
        v = cv.warpPerspective(np.uint8(p < .06) * 255, G, (W, H)) > 200
        v = cv.erode(v.astype(np.uint8), np.ones((21, 21), np.uint8)) > 0
        k = v & ~need
        x = np.clip(x * (np.array(tone(fr[i0], k)[0]) + 1) / (np.array(tone(x, k)[0]) + 1), 0, 255)
        stack.append(np.where(v[..., None], x, np.nan).astype(np.float32))
        seen.append(v)
    got = np.any(seen, 0)
    full = float((got & need).sum() / max(1, need.sum()))
    with np.errstate(all="ignore"):
        import warnings
        warnings.simplefilter("ignore")
        med = np.nanmedian(np.stack([q[::2, ::2] for q in stack]), 0)
    med = cv.resize(np.nan_to_num(med), (W, H), interpolation=cv.INTER_CUBIC)
    im = np.where((need & got)[..., None], med, fr[i0]).clip(0, 255).astype(np.uint8)
    left = (need & ~got).astype(np.uint8)
    if left.any():
        small = cv.inpaint(cv.resize(im, None, fx=.25, fy=.25, interpolation=cv.INTER_AREA), cv.dilate(cv.resize(left, None, fx=.25, fy=.25, interpolation=cv.INTER_NEAREST), np.ones((5, 5), np.uint8)), 7, cv.INPAINT_TELEA)
        im = np.where(left[..., None] > 0, cv.resize(small, (W, H), interpolation=cv.INTER_CUBIC), im)
    im = empty_of(fr[i0], im, me)
    F.imwrite(out, im, 95)
    if full > .97:
        print(f"✓ 人后面的背景拼回 {full:.0%} → {out}")
    else:
        print(f"△ 只拼得回 {full:.0%}，剩下的是猜的，会糊。人从头到尾站着没有动，就拿不到他后面的画面。")
        print(f"  用 studio 拿掉人（0.13 点）：素材单 images 加 {{\"id\": \"空镜\", \"stage\": \"nobody\", \"from\": {{\"clip\": \"{path.name}\", \"at\": {at:g}}}}}")
    return full


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("clip")
    ap.add_argument("--at", type=float, required=True, help="人不见（或出现）的那一格，素材第几秒")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    collect(a.clip, a.at, a.out)
