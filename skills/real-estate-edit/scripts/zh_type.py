"""拼字：华语大字的七种拼法。一组字里有很大的、很小的、空心的、一半空心的、英文的，咬成一块；颜色跟着后面的画面变深变浅。
照参考片一格一格量的，为什么这样写看 references/zh-type.md。film.py 看到这几种 type 就来这里，拆成一个个摆好位置的词：
  stamp    一个很大的字，下半截压一行空心字，再一行英文：大 / 户型 / LAYOUT
  nest     四种大小咬在一起：感觉 / 像住 / 酒店 / 一样
  figure   小、很大、小：只需 10 分钟；0% 头期；3房 4房 5房；高达 RM 70,000
  step     一大一小往下掉：项 目；下面可以再来一行空心的，胸前可以再来一个词
  scatter  一句话绕着人放，讲到哪个词哪个词才出来
  sides    人的两边直直各一排，有大有小：心 动 | 不如 行 动
  grid     四个很大的字排成一块，人站在中间；有英文就自己占一行：留言 List
每个词前后可以加记号，不加就用那个位置原本的样子：
  *大*  重点颜色    +大+  第二个颜色    _大_  空心    *_大_*  一半实心一半空心    _*大*_  有颜色的空心    ~大~  白色实心"""
import re

import numpy as np

import type_styles as ts
from property_type import is_cjk

CYAN = "#1fdcf2"                                                               # 第二个颜色没有写的时候用这个青
TOP, WIDE = .088, .88                                                          # 再高会给手机顶栏盖住；一组最多占画面这么宽
zh_ = lambda *t: any(is_cjk(c) for x in t for c in str(x))
bare = lambda t: re.sub(r"[*+_~]", "", str(t))


def mark(t, tone, form):
    """拆记号：回传 (字, 颜色 0 白 / 1 重点 / 2 第二个, 样子 solid / line / half)。颜色在外面、空心在里面 = 一半一半；空心在外面 = 整个空心。"""
    t, seen = str(t).strip(), []
    while len(t) > 2 and t[0] == t[-1] and t[0] in "*+_~":
        seen.append(t[0])
        t = t[1:-1]
    if not seen:
        return t, tone, form
    c = 1 if "*" in seen else 2 if "+" in seen else 0
    return t, c, ("line" if seen[0] == "_" or not c else "half") if "_" in seen else "solid"


def ink_box(w):
    """这个词真的有墨的地方：离字的起点、离底线多少像素（左、上、右、下）。"""
    if not hasattr(w, "_ink"):
        a = w.full > .3
        r, c = np.flatnonzero(a.any(1)), np.flatnonzero(a.any(0))
        w._ink = (c[0] - w.pad, r[0] - w.base, c[-1] + 1 - w.pad, r[-1] + 1 - w.base)
    return w._ink


def seam(w):
    """从哪里分成左右两半。两个字以上：切在字和字中间；一个字：中间那一段里墨最少的地方，多数刚好是部首和另一半中间。"""
    if not hasattr(w, "_seam") and len(w.glyphs) > 1:
        m, x, _ = w.glyphs[(len(w.glyphs) + 1) // 2 - 1]
        w._seam = float((x + m.shape[1] + w.glyphs[(len(w.glyphs) + 1) // 2][1]) / 2 - w.pad) / w.ink_w
    if not hasattr(w, "_seam"):
        a = w.full.sum(0)
        l, _, r, _ = ink_box(w)
        x0, x1 = w.pad + l + round(.30 * (r - l)), w.pad + l + round(.64 * (r - l))
        c = np.convolve(a, np.ones(3) / 3, "same")[x0:x1] + .05 * w.cap * np.abs(np.linspace(-1, 1, x1 - x0))
        w._seam = float(x0 + int(np.argmin(c)) - w.pad) / w.ink_w
    return w._seam


class P:
    """一个词：字、样子、多大、放哪里（起点 x、底线 y，都是像素，还没有整块搬到画面上）。"""

    def __init__(s, st, t, cap, tone=0, form="solid", **k):
        s.t, s.tone, s.form = mark(t, tone, form)
        s.k, s.cap = k, cap
        s.font = k.get("font", st["key"]["font"])
        s.wght = k.get("wght", 900)
        s.track = k.get("track", -.01 if zh_(s.t) else st["key"].get("spacing", -.03))
        s.st = st
        s.size(cap)
        s.x = s.y = 0.

    def size(s, cap):
        s.cap = cap
        s.hollow = max(.0125, min(.022, 2.7 / (cap / .74))) if s.form != "solid" else (-s.st.get("fat", .010) if s.tone and zh_(s.t) else 0.)       # 空心的线大约三四个像素粗，字再大也不会变成一条粗边
        s.w = ts._w(s.t, s.font, s.wght, False, s.track, .92, False, s.hollow, cap)
        return s

    def wide(s, w, most=1e9):
        """改成这么宽，可是不可以高过 most。"""
        l, _, r, _ = ink_box(s.w)
        return s.size(min(most, s.cap * w / (r - l)))

    # 照墨的边来放
    def put(s, l=None, r=None, cx=None, t=None, b=None, cy=None):
        a, u, c, d = ink_box(s.w)
        s.x = l - a if l is not None else r - c if r is not None else cx - (a + c) / 2 if cx is not None else s.x
        s.y = t - u if t is not None else b - d if b is not None else cy - (u + d) / 2 if cy is not None else s.y
        return s

    @property
    def box(s):
        a, u, c, d = ink_box(s.w)
        return s.x + a, s.y + u, s.x + c, s.y + d


def around(ps):
    b = np.array([p.box for p in ps])
    return b[:, 0].min(), b[:, 1].min(), b[:, 2].max(), b[:, 3].max()


def fit(make, W, H, size, wide, tall):
    """太宽太高就整组缩小，再排一次。"""
    for _ in range(4):
        ps = make(size)
        a, u, c, d = around(ps)
        k = min(1., wide * W / (c - a), tall * H / (d - u))
        if k > .995:
            break
        size *= k * .995
    return ps, size


# ---------- 七种拼法：每一种回传一串 P，次序就是念出来的次序 ----------
def stamp(it, st, W, H, size):
    """大字；空心那行跟大字一样宽，压在它的脚上；英文再宽一点，放最下面。"""
    n = len(bare(it["t"]))
    K = {1: .142, 2: .118, 3: .092}.get(n, .074) * H * size
    big = P(st, it["t"], K, 1, "solid", key=True).put(cx=0, t=0)
    ps, (a, _, c, d) = [big], big.box
    w = c - a
    if it.get("line"):
        l = P(st, it["line"], .45 * K, 0, "line", over=True)
        l.wide(max(.98 * w, .62 * K * len(l.t) if n == 1 else 0), .56 * K if n == 1 else .74 * K).put(cx=0)
        h = ink_box(l.w)[3] - ink_box(l.w)[1]
        l.put(t=d - (.52 if n == 1 else .34) * h)
        ps.append(l)
        d = l.box[3]
    if it.get("foot"):
        f = P(st, it["foot"], .34 * K, 1, "solid", wght=700, track=-.02 if not zh_(it["foot"]) else .04, foot=True)
        f.wide((1.72 if n == 1 else 1.0) * w, (.40 if n == 1 else .34) * K).put(cx=0, t=d + .13 * K)
        ps.append(f)
    return ps


def nest(it, st, W, H, size):
    """big 最大、空心；top 贴着它的左上；side 很小、有颜色，直直贴着它的左边；tail 贴着它的右下。"""
    one = len(bare(it["big"])) == 1                                            # 只有一个字（家）：要大很多，才是主角
    B = (.178 if one else .128 if len(bare(it["big"])) <= 2 else .098) * H * size
    big = P(st, it["big"], B, 0, "line", key=True).put(l=0, t=0)
    ps, (a, u, c, d) = [], big.box
    side = []
    if it.get("side"):
        t, tone, form = mark(it["side"], 2, "solid")
        y = u + .03 * B
        for ch in t:
            q = P(st, ch, (.30 if one else .36) * B, tone, form).put(r=a - .07 * B, t=y)
            side.append(q)
            y = q.box[3] + .035 * B
    if it.get("top"):
        q = P(st, it["top"], (.40 if one else .54) * B, 0, "solid")
        ps.append(q.put(l=a + .01 * B, b=u - .045 * B))
    ps += side + [big]
    if it.get("tail"):
        q = P(st, it["tail"], (.40 if one else .54) * B, 0, "solid")
        ps.append(q.put(r=c - .01 * B, t=d + .045 * B))
    return ps


def tokens(t):
    """「只需 *10* 分钟」拆成 [(字, 是不是很大那个), …]。很大那个写 *…* 或 +…+，后面的单位要空心就写 _分钟_。"""
    out = []
    for x in re.findall(r"\*_[^*]+_\*|\+_[^+]+_\+|\*[^*]+\*|\+[^+]+\+|_[^_]+_|[^*+_\s]+", str(t)):
        out.append((x, x[0] in "*+"))
    return out


def figure(it, st, W, H, size):
    """很大的数字，旁边的字小很多：前面那个放在数字中间偏上，后面那个靠着脚；后面有两个就一上一下。"""
    tk = tokens(it["t"])
    n = sum(len(bare(x)) for x, big in tk if big)
    D = (.158 if n <= 2 else .142 if n == 3 else .118 if n <= 5 else .098) * H * size
    if sum(big for _, big in tk) > 1:                                          # 3房 4房 5房：几个数字并排
        D = .112 * H * size
    font = {"font": "cond", "wght": 400, "track": .0} if it.get("tall") else {}
    ps, x, i, many = [], 0., 0, sum(big for _, big in tk) > 1
    while i < len(tk):
        t, big = tk[i]
        if big:
            q = P(st, t, D * (1.12 if it.get("tall") else 1.), 1, "solid", key=True, **font).put(l=x, b=0)
            ps.append(q)
            _, u, x, _ = q.box
            h = -u
            tail = []
            while i + 1 < len(tk) and not tk[i + 1][1]:
                tail.append(tk[i + 1][0])
                i += 1
            nxt = i + 1 < len(tk)
            x += .035 * D
            if len(tail) >= 2:                                                 # 一上一下：% / 头期
                a = P(st, tail[0], .30 * D).put(l=x, t=u + .03 * D)
                b = P(st, "".join(map(bare, tail[1:])) if len(tail) > 2 else tail[1], .36 * D, 0, "line").put(l=x + .01 * D, b=-.06 * D)
                ps += [a, b]
                x = max(a.box[2], b.box[2])
            elif tail:
                cj = zh_(tail[0])
                q = P(st, tail[0], (.40 if many or not cj else .43) * D)
                ps.append(q.put(l=x - (.01 if cj else -.02) * D, b=-.0 if many or not cj else -.10 * h))
                x = q.box[2]
            x += .11 * D if nxt else 0
        else:
            cj = zh_(t)
            q = P(st, t, (.32 if cj else .56) * D)
            q.put(l=x, b=0) if not cj else q.put(l=x, cy=-.55 * D)
            ps.append(q)
            x = q.box[2] + (.035 if cj else .05) * D
        i += 1
    a, u, c, d = around(ps)
    mid = (a + c) / 2 if it.get("center") else None                            # 上下两行都对中：墙窄，字要贴在墙上的时候用
    if it.get("up"):
        ps.insert(0, P(st, it["up"], .33 * D).put(l=None if mid else a + .02 * D, cx=mid, b=u - .10 * D))
    if it.get("down"):
        q = P(st, it["down"], (.32 if zh_(it["down"]) else .27) * D, 0, "solid", wght=800)
        ps.append(q.put(r=None if mid else c - .01 * D, cx=mid, t=d + .10 * D))
    return ps


def step(it, st, W, H, size):
    """第一个字最大，后面的小一截、低一截；line 是下面一行很大的空心字；chest 是另外一个词，放在胸前。"""
    t, tone, form = mark(it["t"], 1, "solid")
    K, ps, x, y = .150 * H * size, [], 0., 0.
    for i, ch in enumerate(t):
        q = P(st, ch, K * (1., .66, .60, .60)[min(i, 3)], tone, form, key=not i)
        q.put(l=x, t=0) if not i else q.put(l=x, b=y)
        ps.append(q)
        a, u, c, d = q.box
        x, y = c + .03 * K, (d + .20 * K if not i else d + .06 * K)
    if it.get("line"):
        a, u, c, d = around(ps)
        q = P(st, it["line"], .72 * K, 0, "line")
        q.wide(1.22 * (c - a), .86 * K)
        ps.append(q.put(cx=(a + c) / 2 + .10 * K, t=d - .02 * K))
    return ps


def rows_of(st, ws, wide, tall, tone):
    """一排直的字：每一行都撑到一样宽（两个小字刚好跟一个大字一样宽）。"""
    ps, y = [], 0.
    for i, x in enumerate(ws):
        q = P(st, x, 100., 0, "solid")
        q.k["key"] = bool(q.tone)
        q.wide(wide, wide * 1.04 if q.tone else wide * .62).put(cx=0, t=y)
        ps.append(q)
        y = q.box[3] + .045 * wide
    h = around(ps)[3]
    if h > tall:
        return rows_of(st, ws, wide * tall / h * .995, tall, tone)
    return ps


MARKED = r"\*_[^*]+_\*|\+_[^+]+_\+|_\*[^*]+\*_|_\+[^+]+\+_|\*[^*]+\*|\+[^+]+\+|_[^_]+_|~[^~]+~|[^*+_~\s]+"        # 一个词连它的记号
SPLIT = lambda x: list(x) if isinstance(x, (list, tuple)) else re.findall(MARKED, str(x))               # ["讲的", "*近*"] 或直接写 "讲的*近*" 都可以


def block(it, W, H, size=1.):
    """排好的一组（还没有搬到画面上）：回传 (一串 P, 真正用的大小)。"""
    st = look(it)
    make = {"stamp": stamp, "nest": nest, "figure": figure, "step": step}[it["type"]]
    return fit(lambda k: make(it, st, W, H, k), W, H, size * float(it.get("size", 1.)), float(it.get("w", .80 if it["type"] != "figure" else WIDE)), .46)


def look(it):
    k, s = ts.look({**it, "style": it.get("style", "mix")}, True)
    return {**s, "_k": k, "tint2": it.get("tint2", CYAN), "fat": .010}


# ---------- 放到画面上 ----------
def paint(p, it, st):
    """这个词用什么颜色、影子多重。"""
    white, dark = it.get("_white", "#ffffff"), it.get("_white", "#ffffff") != "#ffffff"
    lit = it.get("fill")
    c = lit if lit and p.tone else ("ink:" + (st["tint"] if p.tone == 1 else st["tint2"])) if p.tone and not (p.form == "line" and it.get("_mid_wall")) else white          # 后面不深不浅：有颜色的细线读不到，改白线
    o = {"fill": c}
    if p.tone:
        o |= {"shadow": .30, "halo": 0}
    elif p.form == "solid":
        o |= {"shadow": 0 if dark else .55 if it.get("_hard") else .38, "halo": -.12 if dark else .26 if it.get("_hard") else .12}
    else:                                                                      # 空心字：线很细，后面要静一点才读得到
        o |= {"shadow": 0 if dark else .80 if it.get("_hard") else .55, "halo": -.16 if dark else .34 if it.get("_hard") else .20}
    return o


def words(it, ps, W, H, ox, oy, st, order=None):
    """一串 P → film.py 画得到的词。ox、oy = 整块搬多少像素。"""
    T, gap = float(it.get("at", 0)), float(it.get("step", .11))
    ats = it.get("ats")
    base = {"style": st["_k"], "out": it.get("out", "cut"), "push": it.get("push", .010), **({"to": it["to"]} if "to" in it else {}), **({"_t0": T} if it.get("stick") else {}), **{k: it[k] for k in ("stick", "far", "track", "region", "ref", "hide", "_off", "follow") if k in it}}
    hit = next((i for i, p in enumerate(ps) if p.k.get("key")), 0)
    for i, p in enumerate(ps):
        a = T + (ats[min(i, len(ats) - 1)] if ats else (order[i] if order else i) * gap)
        big, w = bool(p.k.get("key")), p.w
        how = it.get("in") or p.k.get("in") or ("fall" if big and len(p.t) == 1 and p.form != "line" else "ghosts" if len(p.t) > 1 else "ghost")
        o = {**base, "t": p.t, "font": p.font, "wght": p.wght, "spacing": p.track, "hollow": p.hollow if p.form != "half" else abs(p.hollow), "cap": p.cap / H, "x": (p.x + ox + w.ink_w / 2) / W, "y": (p.y + oy - w.cap / 2) / H,
             "at": a, "in": how, "gap": .040, "dur": .10, "land": a + ts.LEAD.get(how, .05), "role": "key" if big else "small", "behind": bool(p.k.get("behind", it.get("behind", it.get("_behind", False)))), **paint(p, it, st), **({"rot": p.k["rot"]} if p.k.get("rot") else {}),
             "kick": .34 * float(it.get("shake", 1.)) if i == hit else 0., "sfx": None if it.get("mute") else it.get("sfx", "hit") if i == hit else "blip" if p.tone or i % 2 == 0 else None}
        if p.form == "half":                                                   # 一半实心：空心那圈照画，实心的只画一边
            m, right = seam(w), p.k.get("half", it.get("half", "r")) == "r"
            yield {**o, "hollow": -.004, "part": [m, 1.2] if right else [-.2, m]}
            yield {**o, "fill": it.get("edge", it.get("_white", "#ffffff") if it.get("_mid_wall") else o["fill"]), "shadow": 0, "kick": 0., "sfx": None}
        elif p.k.get("rim"):
            yield {**o, "rim": ["#ffffff", p.k["rim"]]}
        else:
            yield o


def lay(it, W, H):
    """stamp、nest、figure、step：一整块。"""
    st = look(it)
    ps, _ = block(it, W, H)
    a, u, c, d = around(ps)
    x, y = float(it.get("x", it.get("_x", .5))) * W, float(it.get("y", it.get("_y", .33))) * H
    yield from words(it, ps, W, H, x - (a + c) / 2, y - (u + d) / 2, st)
    if it.get("chest"):                                                        # 胸前那个词：空心，在人前面。先讲它就先出
        q = P(st, it["chest"], .092 * H, 0, "line")
        l, _, r, _ = ink_box(q.w)
        q.wide(min(.62 * W, r - l), .092 * H).put(cx=0, cy=0)
        t = float(it.get("chest_at", -.22))
        yield from words({**it, "behind": False, "_behind": False, "at": max(0., float(it.get("at", 0)) + t), "ats": None, "mute": True, "stick": False, "_white": it.get("_chest_ink", "#ffffff"), "_hard": True}, [q], W, H, float(it.get("chest_x", it.get("_hx", .5))) * W, float(it.get("chest_y", it.get("_chest", .56))) * H, st)


def scatter(it, W, H):
    """words = [[第几秒, "但"], [第几秒, "我"], "/", [第几秒, "觉"], …]：照念的次序，先放人的左边（上到下），再放右边。"/" = 前面的收掉，重新来一句。
    一两个字一个词最好看；一句最多六个词。"""
    st = look(it)
    T, cur, out = float(it.get("at", 0)), [], []
    for i, q in enumerate(it["words"] + ["/"]):
        if q == "/":
            if cur:
                out.append(cur)
            cur = []
        else:
            cur.append(q if isinstance(q, (list, tuple)) else [sum(map(len, out + [cur])) * float(it.get("step", .16)), q])
    L, R = it.get("_l", .34) * W, it.get("_r", .66) * W                         # 人的左边、右边在哪里
    hy, ch = it.get("_hy", .26) * H, it.get("_chin", .42) * H
    for g, ws in enumerate(out):
        end = T + out[g + 1][0][0] if g + 1 < len(out) else it.get("to")
        duo = len(ws) <= 2                                                     # 只有一两个词（但、我）：很大、白色，一左一右
        k = 1 if duo else max(1, len(ws) // 2)
        for side, part in ((0, ws[:k]), (1, ws[k:])):
            if not part:
                continue
            room = (min(L + .10 * W, .50 * W) - .05 * W) if not side else (.95 * W - max(R - .10 * W, .50 * W))
            hot = 0 if len(part) == 1 else 1                                   # 右边：小、大、小，大的那个是重点
            ps, y = [], 0.
            for i, (_, x) in enumerate(part):
                n = len(bare(x))
                tone, form, big = (0, "solid", True) if duo else (2, ("line", "half")[i % 2], True) if not side else (1, "half", True) if i == hot else (0, "solid", False)
                q = P(st, x, 100., tone, form, half="l" if not side else "r")
                q.k["key"] = big and (duo or bool(side))
                q.wide(room * (1. if big else .44 if n == 1 else .62), ((.150 if n == 1 else .085) if big else .062) * H * float(it.get("size", 1.)))
                cx = (.05 * W + room / 2 if not side else .95 * W - room / 2) + (0 if duo else (-.04, .05)[i % 2] * room * (1 if not side else -1))
                q.put(cx=cx, t=y)
                ps.append(q)
                y = q.box[3] + .10 * min(q.cap, .10 * H)
            a, u, c, d = around(ps)
            top = (ch + (.015 if not side else .085) * H) if duo else hy + .02 * H if not side else ch - .01 * H
            top = max(TOP * H, min(top, (.60 if side else .62) * H - (d - u)))
            ox = min(0., .87 * W - c) if side and top + d - u > .515 * H else 0.          # 右下角是点赞那排，低过一半就往左收
            yield from words({**it, "at": T, "ats": [x[0] for x in part], **({"to": end} if end is not None else {})}, ps, W, H, ox, top - u, st)


def sides(it, W, H):
    """left / right = 一边一排。加 * 的字最大、有颜色、描白边；没有加的白色，两个字刚好跟一个大字一样宽。"""
    st = look(it)
    L, R = SPLIT(it.get("left", [])), SPLIT(it.get("right", []))
    y0, y1 = float(it.get("top", .135)), float(it.get("bottom", .575))
    room = float(it.get("w", min(.33, max(.23, it.get("_side", .30) - .055)))) * W
    cols = [rows_of(st, c, room, (y1 - y0) * H, 1) if c else [] for c in (L, R)]
    tall = max(around(c)[3] - around(c)[1] for c in cols if c)
    mid = float(it["y"]) * H if "y" in it else min(max(it.get("_mid", .36) * H, y0 * H + tall / 2), y1 * H - tall / 2)
    n = 0
    for c, x in zip(cols, (it.get("x_l", .045 + room / W / 2), it.get("x_r", .955 - room / W / 2))):
        if not c:
            continue
        a, u, r, d = around(c)
        for i, p in enumerate(c):
            if p.tone:
                p.k |= {"rim": .020}
        if c[0].tone and len(c) > 1:                                           # 最上面那个字歪一点点，才不会像一根柱子
            c[0].k["rot"] = -7. if x < .5 else 6.
        yield from words({"behind": it.get("behind", "_hx" in it), **it}, c, W, H, x * W, mid - (u + d) / 2, st, order=range(n, n + len(c)))
        n += len(c)


def grid(it, W, H):
    """t = 四个字（或两个字）：两个一行，排成一块，人站在中间。有英文就自己占一行，放在人前面、胸口那里：「留言 *List*」。"""
    st, man = look({**it}), "_hx" in it
    ws = [mark(x, 2, "solid") for x in SPLIT(it["t"])]
    zh, en = [(ch, c, f) for t, c, f in ws if zh_(t) for ch in t], [w for w in ws if not zh_(w[0])]
    cell = float(it.get("w", .74)) * W / 2
    gap = float(it.get("_gap", 0.)) * W                                        # 人站的地方留多宽
    size = min(cell - gap / 2, .165 * H) * float(it.get("size", 1.))
    ps, y = [], 0.
    for r in range(0, len(zh), 2):
        row = []
        for j, (ch, tone, form) in enumerate(zh[r:r + 2]):
            q = P(st, ch, size * .9, tone, form, key=not r and not j and not en)
            q.wide(size * (.97, 1.03, 1.03, .98)[(r + j) % 4], size * 1.06)
            row.append(q.put(cx=(j - .5) * (size + gap + .02 * W), t=y))
        ps += row
        y = max(q.box[3] for q in row) + .03 * size
    a, u, c, d = around(ps) if ps else (0., 0., 0., 0.)
    x, yy = float(it.get("x", it.get("_hx", .5))) * W, float(it.get("y", it["_mid"] if man and en and len(zh) < 3 else it.get("_y", .36))) * H
    x = min(max(x, (c - a) / 2 + .04 * W), W - (c - a) / 2 - .04 * W)
    ox, oy = x - (a + c) / 2, yy - (u + d) / 2
    for t, tone, form in en:                                                   # 英文那一行：下巴下面，不可以低过大字的底线
        q = P(st, t, size * .9, tone, form, key=True, **({"behind": False} if man else {}))
        top = max(y + oy, (it["_chin"] + .025) * H if man else 0.)
        q.wide(min(.80 * W, 2 * size + gap + .02 * W), min(size * 1.06, max(.05 * H, ts.LOW * H - top))).put(cx=.5 * W - ox if man else (a + c) / 2, t=top - oy)
        ps.append(q)
        y = q.box[3] + .03 * size
    yield from words({"behind": it.get("behind", man), **it}, ps, W, H, ox, oy, st)


BLOCK = ("stamp", "nest", "figure", "step")
LAYOUT = {**{k: lay for k in BLOCK}, "scatter": scatter, "sides": sides, "grid": grid}


def reading(q):
    """这一组连起来念是什么（检查错别字、对资料里的数字用）。"""
    ty = q["type"]
    if ty == "scatter":
        ls = [x[1] if isinstance(x, (list, tuple)) else x for x in q["words"] if x != "/"]
    elif ty == "sides":
        ls = [*SPLIT(q.get("left", [])), *SPLIT(q.get("right", []))]
    else:
        ls = [q.get(k) for k in {"stamp": ("t", "line", "foot"), "nest": ("top", "side", "big", "tail"), "figure": ("up", "t", "down"), "step": ("chest", "t", "line"), "grid": ("t",)}[ty]]
    ls = [bare(x) for x in ls if x]
    out = ""
    for x in ls:                                                               # 中文接着念，英文、数字中间空一格
        out += (" " if out and not (is_cjk(out[-1]) and is_cjk(x[0])) else "") + x
    return out


# ---------- 看画面决定放哪里 ----------
def where(it, W, H, who, hd, ims, chin=None):
    """位置照 spot 找。ink 写了 "white" / "dark"，没有颜色的字就照写的，不看后面亮不亮。"""
    o = spot(it, W, H, who, hd, ims, chin)
    if "ink" in it:
        o = {k: v for k, v in o.items() if k != "_white"} | ({"_white": "#15181d"} if it["ink"] == "dark" else {"_hard": True})
    return o


def spot(it, W, H, who, hd, ims, chin=None):
    """有人：整块放头后面，一个字一个字算被头挡掉多少，挡太多就往上、再缩小；没有人：找画面最空的地方。底太亮，白字换深色。"""
    ty, o = it["type"], {}
    if hd is not None:
        o = {"_hx": hd[0] / W, "_hy": hd[1] / H, "_hh": hd[2] / H, "_chin": chin / H}
        x = np.flatnonzero((who[int(hd[1]):int(hd[1]) + max(8, int(.8 * (chin - hd[1])))] > .5).any(0))
        low = np.flatnonzero((who[int(chin):int(min(H, chin + .14 * H))] > .5).any(0))
        o["_side"] = float(min(x[0], W - 1 - x[-1])) / W if len(x) else .30
        if len(low):
            o |= {"_l": float(low[0]) / W, "_r": float(low[-1]) / W}
        o["_mid"] = float((hd[1] + chin) / 2 / H + .03)
        o["_chest"] = float(np.clip(chin / H + .085, .34, .60))
        if ts.ground(ims, o["_hx"], o["_chest"], .40, .08)["lum"] > 150:
            o["_chest_ink"] = "#15181d"
    if ty == "scatter":
        g = [ts.ground(ims, x, y, .28, .30) for x, y in ((.17, .38), (.83, .48))]
        return {**o, "_mid_wall": max(v["lum"] for v in g) > 62, **shade(max(g, key=lambda v: v["hi"]))}
    if ty == "sides":
        g = [ts.ground(ims, x, o.get("_mid", .36), .26, .36) for x in (.17, .83)]
        return {**o, **shade(max(g, key=lambda v: v["hi"]))}
    if ty == "grid":
        if hd is not None:                                                     # 四个字围着人：中间空多宽，才没有一个字给挡掉两成以上
            for gap in np.arange(0, .34, .03):
                ws = list(grid({**it, **o, "_gap": float(gap), "_y": it.get("y", float(np.clip(o["_chin"] + .02, .30, .42)))}, W, H))
                if max(hidden(ws, who, W, H)) <= .24:
                    o |= {"_gap": float(gap), "_y": float(np.clip(o["_chin"] + .02, .30, .42))}
                    break
            else:                                                              # 人太近，围不住：缩小，放在胸前
                h = .30 * float(it.get("size", 1.)) * .66
                o |= {"size": float(it.get("size", 1.)) * .66, "_y": float(min(o["_chin"] + .02 + h / 2, .62 - h / 2)), "behind": False}
        g = ts.ground(ims, .5, o.get("_y", .36), .74, .3)
        return {**o, **shade(g)}
    ps, k0 = block(it, W, H)
    a, u, c, d = around(ps)
    bw, bh = (c - a) / W, (d - u) / H
    fixed = "y" in it
    if hd is None:
        x, y = (it.get("x", .5), it["y"]) if fixed else ts.calm(ims, min(.94, bw), bh, (it.get("x", .5), .33))
        return {**({} if fixed else {"_x": x, "_y": y}), **(plain(ps, x * W - (a + c) / 2, y * H - (u + d) / 2, ims, W, H) or shade(ts.ground(ims, x, y, bw, bh)))}
    sat = np.pad(who, ((1, 0), (1, 0))).cumsum(0).cumsum(1)
    size0, put_ = float(it.get("size", 1.)), None
    for k in (1., .92, .84, .76, .68, .6):                                     # 一直缩，缩到六成还放不下才放到人前面
        ps, _ = block({**it, "size": size0 * k}, W, H)
        a, u, c, d = around(ps)
        x = min(max(hd[0], (c - a) / 2 + .045 * W), W - (c - a) / 2 - .045 * W) if "x" not in it else it["x"] * W
        for low in np.arange(hd[1] + .80 * hd[2], hd[1] - .02 * H, -.02 * hd[2]):
            if low - (d - u) < TOP * H:
                continue
            h = cover(ps, x - (a + c) / 2, low - d, sat, W, H)
            if all(v <= (.13 if num else .24 if key else .10) for v, num, key in h):          # 大字可以给头挡一点，小字、空心字一挡就读不到
                put_ = (k, x, low - (d - u) / 2)
                break
        if put_:
            break
    if put_:
        k, x, y = put_
        o |= {"_x": x / W, "_y": y / H, "_behind": True, **({"size": size0 * k} if k < 1 else {})}
    else:                                                                      # 头上面没有位：放下巴下面，在人前面
        ps, _ = block({**it, "size": size0 * .72}, W, H)
        a, u, c, d = around(ps)
        y0, y1 = chin + .02 * H + (d - u) / 2, ts.LOW * H - (d - u) / 2
        ys = np.arange(y0, y1 + 1, .015 * H) if y1 > y0 else [min(y0, y1)]     # 脖子、项链、领口很花：往下找最干净的那一段
        y = float(min(ys, key=lambda v: ts.ground(ims, .5, v / H, (c - a) / W, (d - u) / H)["busy"]))
        o |= {"_x": .5, "_y": y / H, "_behind": False, "size": size0 * .72, "_chest": min(.60, (y + (d - u) / 2) / H + .055)}          # 胸前那个词让到下面去
    ps, _ = block({**it, **({"size": o["size"]} if "size" in o else {})}, W, H)
    a, u, c, d = around(ps)
    x, y = it.get("x", o["_x"]), it.get("y", o["_y"])
    return {**o, **(plain(ps, x * W - (a + c) / 2, y * H - (u + d) / 2, ims, W, H) or shade(ts.ground(ims, x, y, bw, bh)))}


def plain(ps, ox, oy, ims, W, H):
    """白色的词一个一个看它自己后面那一块：有一个站在白墙上，而且整组换深色每一个都读得到，就换深色。"""
    lum = []
    for p in ps:
        if p.tone:
            continue
        l, u, r, d = p.box
        lum.append(ts.ground(ims, (ox + (l + r) / 2) / W, (oy + (u + d) / 2) / H, (r - l) / W, (d - u) / H)["lum"])
    return {"_white": "#15181d"} if lum and max(lum) > 182 and min(lum) > 118 else {}


def cover(ps, ox, oy, sat, W, H):
    """每一个字给人挡掉几成：[(几成, 是不是数字, 是不是最大那个), …]。"""
    c = lambda v, z: int(min(max(round(v), 0), z))
    out = []
    for p in ps:
        for ch, (g, gx, gy) in zip([q for q in p.t if q != " "], p.w.glyphs):
            x0, y0 = p.x + ox + gx - p.w.pad, p.y + oy + gy - p.w.base
            a, b, r, s = c(x0, W), c(y0, H), c(x0 + g.shape[1], W), c(y0 + g.shape[0], H)
            out.append((float(sat[s, r] - sat[b, r] - sat[s, a] + sat[b, a]) / max(1, (r - a) * (s - b)), ch.isdigit(), bool(p.k.get("key"))))
    return out


def hidden(ws, who, W, H):
    """已经摆好的词，各给人挡掉几成（照有墨的地方算）。"""
    out = []
    for w in ws:
        if not w["behind"]:                                                    # 站在人前面的字，挡不到
            continue
        g = ts._w(w["t"], w["font"], w["wght"], False, w["spacing"], .92, False, 0., w["cap"] * H)
        x, y = round(w["x"] * W - g.ink_w / 2 - g.pad), round(w["y"] * H + g.cap / 2 - g.base)
        x0, y0, x1, y1 = max(0, x), max(0, y), min(W, x + g.w), min(H, y + g.h)
        m = g.full[y0 - y:y1 - y, x0 - x:x1 - x]
        out.append(float((m * who[y0:y1, x0:x1]).sum() / max(1, g.full.sum())))
    return out or [0.]


def shade(g):
    """底很亮：白字换成接近黑的。底又花又亮：影子加重。"""
    if g["lum"] > 190 and g["lo"] > 130:
        return {"_white": "#15181d"}
    return {"_hard": True} if g["hi"] > 160 or g["busy"] > .55 and g["hi"] > 100 else {}
