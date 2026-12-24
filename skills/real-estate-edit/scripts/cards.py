"""位置卡、配套卡：几张圆角小照片飞进来，围着主持人；讲到哪一个，那一张的名字就出来、上面插一支针。
剪辑单写法（一个镜头里的 text）：
  {"type": "cards", "at": 0.4, "items": [
     {"img": "素材/mall.jpg", "t": "Paradigm Mall", "n": "8 min", "at": 0.9},     ← at：从这一组开始算，讲到它是第几秒
     {"t": "CIQ", "n": "15 min", "at": 1.6},                                       ← 没有照片就用数字卡
     {"img": "素材/school.jpg", "t": "International|School", "at": 2.3}],          ← | 是换行
   "pins": true, "road": "PERSIARAN X", "roadsub": "highway"}
1 到 5 张。两边的在人后面，中间那张在人前面，位置照头和下巴自己排。设施卡写 "pins": false。
照片一定要是真的那个地方；没有照片就用数字卡，不要拿别的地方的照片，也不要用 AI 生成一个假的。"""
import functools
import math
import re

import cv2 as cv
import numpy as np

import type_styles as ts
from property_type import back, clamp, hexbgr, is_cjk, out3, smooth

BASE = [None]                                                                  # film.py 读剪辑单的时候填：照片从哪个文件夹找
CYAN = "#35e4ff"
# 参考片 22.5 秒那一格量的（画面宽高的几分之几）：卡片中心 x、上边 y、宽、在人前面吗
SPOTS = {1: [(.50, .545, .56, True)],
         2: [(.225, .520, .235, False), (.762, .520, .235, False)],
         3: [(.205, .520, .195, False), (.50, .575, .215, True), (.782, .520, .195, False)],
         4: [(.165, .200, .185, False), (.835, .200, .185, False), (.165, .375, .185, False), (.835, .375, .185, False)],
         5: [(.165, .200, .185, False), (.835, .200, .185, False), (.165, .375, .185, False), (.835, .375, .185, False), (.50, .590, .205, True)]}
RAIL = .885, .535                                                              # 画面右边、这个高度以下是点赞留言那排按钮，卡片不过去
TALL = 1.44                                                                    # 直的卡：高 ÷ 宽
INTO = .42                                                                     # 飞进来几秒


def beside(n, W, H, who):
    """两边的卡会不会被肩膀盖住：一边一边往外、往上挪，盖得最少就停。回传 [左边的 (dx, dy), 右边的 (dx, dy)]。"""
    out = []
    for left in (True, False):
        mine = [q for q in SPOTS[n] if not q[3] and (q[0] < .5) == left]
        best = (9., 0., 0.)
        for dy in np.arange(0, -.181, -.02):
            for dx in np.arange(0, .101, .02):
                cov = 0.
                for x, top, w, _ in mine:
                    x += -dx if left else dx
                    if min(x - w / 2, 1 - x - w / 2) < .035 or top + dy < .165 or x + w / 2 > RAIL[0] and top + dy + w * W * TALL / H > RAIL[1]:
                        cov += 9
                        continue
                    a = who[round((top + dy) * H):round((top + dy + w * W * TALL / H) * H), round((x - w / 2) * W):round((x + w / 2) * W)]
                    cov += float(a.mean()) if a.size else 0.
                best = min(best, (cov + 1.1 * abs(dy) + .5 * dx, -dx if left else dx, dy))
        out.append([float(best[1]), float(best[2])] if best[0] < 9 else [0., 0.])
    return out


def fit(name, W, H, wide, zh, big=1.):
    """名字最多两行，不能比卡片宽太多；太长就缩小。回传 (每一行, 大写字高)。"""
    ls = [x.strip() for x in name.split("|")]
    if len(ls) == 1 and (len(name) > 5 if zh else len(name) > 9):
        if zh:
            k = (len(name) + 1) // 2
            ls = [name[:k], name[k:]]
        elif " " in name:
            k = min((i for i, c in enumerate(name) if c == " "), key=lambda i: abs(i - len(name) / 2))
            ls = [name[:k], name[k + 1:]]
    cap = (.0225 if zh else .0190) * H * big
    w = max(ts._w(x, "geo", 900, False, -.02, .92, False, 0., cap).ink_w for x in ls)
    return ls, cap * min(1., wide / w)


def split_n(n):
    """"8 min" → ("", "8", "min")；"约 15 分钟" → ("约", "15", "分钟")：数字很大，前后的字小小的。"""
    g = re.match(r"\s*(\D*?)\s*([+~≈]?\d[\d.,/–-]*\+?)\s*(.*)$", str(n))
    return (g[1], g[2], g[3].strip()) if g else ("", str(n), "")


def cards(it, W, H):
    its = it["items"][:5]
    n, T = len(its), float(it.get("at", 0))
    zh = any(is_cjk(c) for q in its for c in q.get("t", ""))
    style, s = ts.look({**it, "style": it.get("style", "glow")}, zh)
    lit = s.get("bloom")                                                       # 光字的名字：亮色 + 白边；其他字款：白字
    c = it.get("tint") or s.get("tint", "#ff4326")
    keep = {k: it[k] for k in ("to", "out", "stick", "_off") if k in it}
    if keep.get("stick") is True:                                              # 跟着镜头走：整组照同一刻的镜头算，名字才不会跟卡片越走越开
        keep["_at"] = T + .35
    chin = it.get("_chin", 0.)
    pin = it.get("pins", True)
    order = sorted(range(n), key=lambda i: (SPOTS[n][i][3], i))                # 两边先到，中间慢 0.1 秒
    floor = 0.
    if it.get("road"):                                                         # 路名放哪里、多大（下面才画）；两边卡片的名字不可以碰到它
        f = s["key"]
        ry = max(.115, it["_hy"] - .012) if "_hy" in it else .20
        rw = ts._w(it["road"], f["font"], 900, False, f["spacing"], .92, False, 0., .058 * H)
        rcap = rw.cap * min(1., .74 * W / rw.ink_w)
        floor = ry + rcap / 2 / H + .016
    for i, q in enumerate(its):
        x, top, w, front = SPOTS[n][i]
        big = {1: 1.5, 2: 1.3}.get(n, 1.)
        ls, cap = fit(q["t"], W, H, w * W * (1.0 if n == 1 else 1.6), zh, big) if q.get("t") else ([], 0)
        tall = w * W * (.58 if n == 1 else TALL) / H
        room = (len(ls) * cap * 1.42 + .012 * H) / H                           # 名字占多高
        if front and chin:                                                     # 中间那张和它的名字都不可以盖到下巴：放低，放不下就把卡片变矮
            top = max(top, chin + room + .006)
            tall = max(tall * .55, min(tall, .775 - top))
        elif not front and "_shift" in it:
            dx, dy = it["_shift"][x > .5]
            x, top = x + dx, top + dy
        top += float(it.get("dy", 0))
        if not front:
            top = max(top, floor + room)
        a = T + order.index(i) * .045
        say = T + float(q["at"]) if "at" in q else a + INTO + .10 + i * .28
        o = {**keep, "style": style, "role": "card", "x": x + float(q.get("dx", 0)), "y": top + tall / 2 + float(q.get("dy", 0)), "behind": it.get("behind", not front and "_hy" in it)}
        yield {**o, "type": "cardpic", "at": a, "land": a + .24, "wh": [w, tall], "img": q.get("img"), "n": split_n(q["n"]) if q.get("n") else None, "side": 0 if front else -1 if x < .5 else 1, "turn": i, "tint": it.get("card_fill", "#1b1f27"), "ink": it.get("card_ink", "#ffffff"), "unit": c,
               "needle": say if pin else None, "pin_tint": it.get("pin_tint", "#d3202c"), "sfx": None if it.get("mute") or order.index(i) else "card"}
        for k, t in enumerate(ls):
            half = ts._w(t, "geo", 900, False, -.02 if not zh else 0., .92, False, 0., cap).ink_w / W / 2 + .036
            o["x"] = min(max(o["x"], half), 1 - half)                          # 名字比卡片宽：不要出画
            y = o["y"] - tall / 2 - (.012 * H + cap / 2 + (len(ls) - 1 - k) * cap * 1.42) / H
            d = {**o, "t": t, "font": "geo", "wght": 900, "spacing": -.02 if not zh else 0., "cap": cap / H, "y": y, "at": say + k * .05, "in": "focus", "push": 0, "halo": .32, "shadow": .72, "behind": False}
            yield {**d, "fill": c if lit else it.get("ink", "#ffffff"), **({"rim": ["#ffffff", .10]} if lit else {}), **({"land": say + .04, "sfx": None if it.get("mute") else "knock" if pin else "blip"} if k == 0 else {})}
    if it.get("road"):                                                         # 路名：很粗，在头后面；两边青色箭头跑进来
        e = {**keep, "style": style, "role": "key", **({"out": it.get("road_out", "fade")} if {"road_out", "road_to", "to"} & set(it) else {}), **({"to": T + float(it["road_to"])} if "road_to" in it else {}), "behind": "_hy" in it, "halo": .14, "shadow": .35, "push": .012}
        w, y, cap = rw, ry, rcap
        yield {**e, "t": it["road"], "font": f["font"], "wght": 900, "spacing": f["spacing"], "cap": cap / H, "x": .5, "y": y, "at": T, "in": "slam", "land": T + .09, "fill": "#ffffff", "sfx": None if it.get("mute") else "land"}
        if it.get("roadsub"):
            yield {**e, "t": it["roadsub"], "font": "geo", "wght": 650, "cap": .022, "x": .5, "y": y - cap / 2 / H - .030, "at": T + .10, "in": "up", "fill": "#ffffff", "role": "small", "halo": .34, "shadow": .6}
        half = w.ink_w * cap / w.cap / 2 / W
        for g, a in ((-1, .13), (1, .38)):
            yield {**e, "t": "»" if g < 0 else "«", "font": "geo", "wght": 700, "cap": cap / H * .72, "x": min(max(.5 + g * (half + .065), .055), .945), "y": y, "at": T + a, "in": "slide_l" if g < 0 else "slide_r", "fill": it.get("arrow", CYAN), "behind": False}


# ---------- 画 ----------
@functools.lru_cache(32)
def _photo(path, w, h):
    im = cv.imdecode(np.fromfile(path, np.uint8), 1)
    if im is None:
        raise SystemExit(f"卡片的照片打不开：{path}")
    z = max(w / im.shape[1], h / im.shape[0])
    im = cv.resize(im, (max(w, round(im.shape[1] * z)), max(h, round(im.shape[0] * z))), interpolation=cv.INTER_AREA if z < 1 else cv.INTER_CUBIC)
    y, x = (im.shape[0] - h) // 2, (im.shape[1] - w) // 2
    return im[y:y + h, x:x + w]


def _round(w, h, r, e=0.):
    """圆角长方形的遮罩，四边往里缩 e 像素。"""
    x, y = np.meshgrid(np.arange(w) + .5, np.arange(h) + .5)
    r = max(1., r - e)
    dx, dy = np.maximum(np.abs(x - w / 2) - (w / 2 - e - r), 0), np.maximum(np.abs(y - h / 2) - (h / 2 - e - r), 0)
    return np.clip(r - np.hypot(dx, dy) + .5, 0, 1).astype(np.float32)


def _type(im, w, x, y, fill, op=1.):
    """把一个词印在卡片上。x、y 是中心。"""
    from property_type import draw, place
    draw(im, w, place(w, x, y), ("solid", fill), op=op, shadow=0)


@functools.lru_cache(32)
def sprite(img, w, h, n, tint, ink, unit, dot):
    """一张做好的卡（已经乘好透明度的 4 层），四边多留 m 像素给影子。"""
    m = round(w * .22)
    r = w * .20 if h > w else h * .16
    if img:
        c = _photo(img, w, h).copy()
        if n:                                                                  # 照片上要放数字：下面暗下去
            c = np.rint(c * (1 - .72 * np.clip((np.arange(h) / h - .52) / .40, 0, 1) ** 1.3)[:, None, None]).astype(np.uint8)
    else:
        g = np.linspace(1.55, .60, h)[:, None, None] * hexbgr(tint)                # 上面亮一点、下面暗：像一块玻璃
        x, y = np.meshgrid(np.linspace(-1, 1, w), np.linspace(-1, 1, h))
        g = g + 26 * np.exp(-((x + .35) ** 2 / .8 + (y + .95) ** 2 / .10))[..., None]
        c = np.clip(np.broadcast_to(g, (h, w, 3)), 0, 255).astype(np.uint8)
    if n:
        pre, a, u = n
        one = lambda t, wght, cap, wide: (q := ts._w(t, "geo", wght, False, -.03 if wght > 800 else 0., .92, False, 0., cap)) if q_w(t, wght, cap) <= wide else ts._w(t, "geo", wght, False, -.03 if wght > 800 else 0., .92, False, 0., cap * wide / q_w(t, wght, cap))
        q_w = lambda t, wght, cap: ts._w(t, "geo", wght, False, -.03 if wght > 800 else 0., .92, False, 0., cap).ink_w
        if img:                                                                # 照片卡：前后的小字跟数字排同一行，贴着底
            big = one(a, 900, h * .20, w * (.78 - .20 * bool(u) - .16 * bool(pre)))
            row = [(one(t, 700, max(big.cap * .42, h * .062), w * .30) if t != a else big) for t in (pre, a, u) if t]
            x = w / 2 - (sum(q.ink_w for q in row) + w * .04 * (len(row) - 1)) / 2
            for q in row:
                _type(c, q, x + q.ink_w / 2, h * .82 + (big.cap - q.cap) / 2, "#ffffff")
                x += q.ink_w + w * .04
        else:                                                                  # 数字卡：一行一样，数字最大
            big = one(a, 900, h * .30, w * .74)
            row = [(one(t, 700, h * .082, w * .78), unit if t == u else ink) if t != a else (big, ink) for t in (pre, a, u) if t]
            gap = h * .050
            y = h * ((.655 if h > w else .66) if dot else .5) - (sum(q.cap for q, _ in row) + gap * (len(row) - 1)) / 2
            for q, k in row:
                _type(c, q, w / 2, y + q.cap / 2, k)
                y += q.cap + gap
    if dot:                                                                    # 针插在哪里：一个小白点
        cv.ellipse(c, (round(w / 2 * 8), round((h * .30 if h > w else h * .34) * 8)), (round(min(w, h) * .085 * 8), round(min(w, h) * .036 * 8)), 0, 0, 360, (255, 255, 255), -1, cv.LINE_AA, 3)
    e = max(1.4, w * .016)
    a, b = _round(w, h, r), _round(w, h, r, e)
    rgb = c * b[..., None] + 255. * (a - b)[..., None]
    out = np.zeros((h + 2 * m, w + 2 * m, 4), np.float32)
    out[m:m + h, m:m + w, :3], out[m:m + h, m:m + w, 3] = rgb, a
    sh = cv.GaussianBlur(np.pad(a, m), (0, 0), w * .055)
    sh = np.roll(sh, round(w * .05), 0) * .42 * (1 - out[..., 3])
    out[..., 3] += sh
    return out, m


@functools.lru_cache(64)
def pin_sprite(h, k, tint):
    """一支立体的针，转到第 k 格（一圈 24 格）。h = 高几像素。"""
    z = 3
    H, W = h * z, round(h * 1.1) * z
    r = H * .30
    cx, cy, a = W / 2, r + z, 2 * math.pi * k / 24
    sq = abs(math.cos(a)) * .92 + .08
    th = r * .34 * math.sin(a)                                                 # 侧面多厚
    al = math.acos(r / (H - z - cy))
    u = np.linspace(math.pi / 2 + al, math.pi / 2 - al + 2 * math.pi, 60)
    P = np.concatenate([np.stack([np.cos(u), np.sin(u)], 1) * r, [[0, H - z - cy]]])
    out = np.zeros((H, W, 4), np.float32)

    def put(p, col, dx):
        q = np.stack([cx + p[:, 0] * sq + dx, cy + p[:, 1]], 1)
        m = np.zeros((H, W), np.uint8)
        cv.fillPoly(m, [np.int32(np.round(q * 8))], 255, cv.LINE_AA, 3)
        m = m[..., None] / 255.
        out[:] = out * (1 - m) + np.concatenate([col * m, m], 2)
    c = hexbgr(tint)
    m = max(7, math.ceil(2 * abs(th) / 1.5) | 1)                               # 侧面一层一层叠，密到看不出一条一条
    for j in range(m):
        put(P, np.broadcast_to(c * .42, (H, W, 3)), th * (2 * j / (m - 1) - 1) * (1 if math.cos(a) >= 0 else -1))
    y = np.linspace(0, 1, H)[:, None, None]
    x = np.linspace(-1, 1, W)[None, :, None]
    face = np.clip(c * (1.22 - .55 * y - .16 * x), 0, 255)
    side = th * (1 if math.cos(a) >= 0 else -1)
    put(P, np.broadcast_to(face, (H, W, 3)), side)
    v = np.linspace(0, 2 * math.pi, 40)
    put(np.stack([np.cos(v), np.sin(v)], 1) * r * .42, np.full((H, W, 3), 250.), side)
    return cv.resize(out, (W // z, H // z), interpolation=cv.INTER_AREA)


def paste(im, sp, Ms, op=1., person=None, soft=0.):
    """把 4 层的小图贴上去；Ms 有几个就平均（动得快会糊），soft = 隔几像素一张：先糊一点，不会看到一条一条。只算碰得到的那一块。"""
    H, W = im.shape[:2]
    h, w = sp.shape[:2]
    P = np.concatenate([(M @ np.array([[0, w, w, 0], [0, 0, h, h], [1, 1, 1, 1.]])).T for M in Ms])
    x0, y0 = max(0, int(P[:, 0].min()) - 1), max(0, int(P[:, 1].min()) - 1)
    x1, y1 = min(W, int(P[:, 0].max()) + 2), min(H, int(P[:, 1].max()) + 2)
    if x1 - x0 < 2 or y1 - y0 < 2:
        return
    z = min(np.hypot(*M[:2, 0]) for M in Ms)
    k = max(.42 / z if z < .7 else 0., soft / z)
    src = cv.GaussianBlur(sp, (0, 0), k) if k else sp
    a = sum(cv.warpAffine(src, M - np.array([[0, 0, x0], [0, 0, y0]]), (x1 - x0, y1 - y0), flags=cv.INTER_LINEAR) for M in Ms) / len(Ms) * op
    if person is not None:
        a = a * (1 - person[y0:y1, x0:x1, None])
    b = im[y0:y1, x0:x1]
    b[:] = np.clip(b * (1 - a[..., 3:]) + a[..., :3] + .5, 0, 255).astype(np.uint8)


def draw(im, q, t, end, person=None, fps=30, moves=None):
    H, W = im.shape[:2]
    x, r = t - q["at"], q.get("to", end) - t
    if x < 0 or r <= 0:
        return
    w, h = round(q["wh"][0] * W), round(q["wh"][1] * H)
    img = str(BASE[0] / q["img"]) if q.get("img") else None
    sp, m = sprite(img, w, h, tuple(q["n"]) if q.get("n") else None, q["tint"], q["ink"], q["unit"], q["needle"] is not None)

    def at(x):
        """第 x 秒在哪里、多大。从很大、画面外面飞进来，落定以后慢慢浮着。"""
        p = 1 - (1 - clamp(x / INTO)) ** 4
        z = (1 + 1.5 * (1 - p)) * (1 + .010 * max(0., x - INTO))
        cx = (q["x"] + q["side"] * .42 * (1 - p)) * W
        cy = (q["y"] + (.36 if q["side"] == 0 else .10) * (1 - p) + .0024 * smooth((x - INTO) / .4) * math.sin(2 * math.pi * (x / 3.1 + q["turn"] * .37))) * H
        if q.get("out") != "cut" and "to" in q and r < .16:                    # 走的时候缩回去
            z *= .55 + .45 * r / .16
        return z, cx, cy

    def M(v, w_, h_, ox=0., oy=0., k=1.):
        z, cx, cy = v
        A = np.array([[z * k, 0, cx + z * ox - z * k * w_ / 2], [0, z * k, cy + z * oy - z * k * h_ / 2]])
        return (np.asarray(moves[0]) @ np.vstack([A, [0, 0, 1]]))[:2] if moves else A
    a, b = at(x), at(x + .55 / fps)
    far = max(abs(b[1] - a[1]), abs(b[2] - a[2]), abs(b[0] - a[0]) * w / 2)
    c = min(18, 1 + math.ceil(far / 3.5))
    who = person if q.get("behind") else None
    op = min(1., x / .10 + .10) * (min(1., r / .10) if q.get("out") != "cut" and "to" in q else 1.)
    paste(im, sp, [M([u + (v - u) * k / c for u, v in zip(a, b)], sp.shape[1], sp.shape[0]) for k in range(c)], op, who, .55 * far / c if far > 6 else 0.)
    if q["needle"] is not None and t >= q["needle"] - .16:                     # 针从上面掉下来，插好再转一圈半，慢慢停
        y = t - q["needle"]
        k = round(.041 * H)
        fall = clamp(-y / .16) ** 2 * .10 * H if y < 0 else .010 * H * math.exp(-y / .09) * abs(math.sin(2 * math.pi * y / .26))
        turn = int(round(24 * 1.5 * (1 - math.exp(-max(0., y) / .55)))) % 24
        s = pin_sprite(k, turn, q["pin_tint"])
        paste(im, s, [M(a, s.shape[1], s.shape[0], 0, -h / 2 + h * (.30 if h > w else .34) - s.shape[0] / 2 - fall)], op * clamp((y + .16) / .06), who)


def photos(p):
    """剪辑单里卡片要用的照片。"""
    return [(s.get("id", str(i)), c["img"]) for i, s in enumerate(p["shots"]) for q in s.get("text", []) if q.get("type") == "cards" for c in q["items"] if c.get("img")]


LAYOUT = {"cards": cards}
