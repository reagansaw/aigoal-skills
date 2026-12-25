"""光字和它的几种排版：字会亮、会闪、会把旁边的墙染到一点颜色。照参考片一格一格量的，为什么这样写看 references/glow.md。
film.py 看到这几种 type 就来这里，拆成一个个摆好位置的词：
  giant    一个很大的字（或数字）在头后面亮起来，胸前一个小白字跟着讲的话一直换
  zigzag   一句话拆开，左一个右一个往下排，每个词的样子都不一样，只有一个会亮
  pillars  两边直直各一排字，把人夹在中间
  fillup   空心的数字，一个一个灌满
  pair     一项设施一组：粗字在上，胶囊框里的小字在下，每一项都放在同一个位置
所有 hero 都可以写 "neon": "#颜色"，重点那一行就会发光。一组字只准一个词亮，一支片只用两个亮的颜色，其他都是白的。"""
import functools
import math

import cv2 as cv
import numpy as np

import type_styles as ts
import zh_type as zt
from property_type import T2, Word, clamp, hexbgr, is_cjk, out5

RED, CYAN = "#ff4326", "#35e4ff"                                               # 参考片只用这两个亮的颜色，加白色
SAY = {"font": "geo", "wght": 800, "spacing": -.03}                            # 胸前那个小白字
zh_ = lambda *t: any(is_cjk(c) for x in t for c in str(x))


@functools.lru_cache(512)
def capsule(cw, ch, line, p, solid):
    """胶囊框：cw × ch 像素，p = 从一颗小圆长开到几成。回传一张遮罩（四边多留 4 像素）。"""
    m = 4
    a = np.zeros((ch + 2 * m, cw + 2 * m), np.float32)
    w = ch + (cw - ch) * p
    x0, x1, r = m + (cw - w) / 2, m + (cw + w) / 2, ch / 2
    x, y = np.meshgrid(np.arange(cw + 2 * m) + .5, np.arange(ch + 2 * m) + .5)
    d = np.hypot(np.maximum(np.maximum(x0 + r - x, x - (x1 - r)), 0), y - m - r) - r
    a = np.clip(.5 - d, 0, 1)
    if not solid:
        a = a * np.clip(d + line + .5, 0, 1)
    return a.astype(np.float32)


class Box:
    """胶囊框用起来跟一个 Word 一样，draw 和 bloom 才画得到。"""

    def __init__(s, w, p, solid=False):
        c = w.cap
        ch, cw = round(c * (2.05 if zh_(w.text) else 2.25)), round(w.ink_w + c * 1.9)
        s.full = capsule(cw, ch, max(1.6, c * .115), round(clamp(p) * 24) / 24, solid)
        s.h, s.w = s.full.shape
        s.px, s.cap, s.ink_w, s.text = w.px, c, cw, w.text
        s.at = T2(w.pad + w.ink_w / 2 - s.w / 2, w.base - c / 2 - s.h / 2)      # 框的左上角在字的坐标哪里


def _base(it, s, style, role="key"):
    return {"style": style, "role": role, "out": it.get("out", "cut"), "push": it.get("push", .012), "shadow": it.get("shadow", s.get("shadow", .3)), **({"to": it["to"]} if "to" in it else {}), **{k: it[k] for k in ("stick", "track", "region", "ref", "hide", "_off", "follow") if k in it}}


def _colour(it, s):
    c = it["neon"] if isinstance(it.get("neon"), str) else it.get("tint") or s.get("tint", RED)
    return ts.readable(c, it["_under"], c) if "_under" in it else c             # 红字碰到红墙：自己推亮一点


def _lit(it, s, style, how):
    """亮的那个词要带的几样东西。拼字那一款不发光，颜色跟着后面的画面走。"""
    c = _colour(it, s)
    if style == "mix" and not it.get("neon"):
        return {"fill": it.get("fill", "ink:" + c), "in": it.get("in", "fall" if len(str(it.get("t", "字字"))) == 1 else "ghosts"), "kick": .34 * it.get("shake", 1.), "sfx": None if it.get("mute") else it.get("sfx", "hit")}
    return {"fill": it.get("fill", c), "bloom": [c, float(it.get("bloom", 1.))], "in": it.get("in", how), "streak": float(it.get("streak", .0)), **({"blow": it["blow"]} if it.get("blow") else {}), **({"flare": it["flare"]} if "flare" in it else {}),
            "kick": .3 * it.get("shake", 1.), "sfx": None if it.get("mute") else it.get("sfx", "glow" if it.get("in", how) != "flicker" else "zap")}


def giant(it, W, H):
    """t = 头后面的大字；say = [[第几秒, "小字"], …] 胸前一直换的小白字（讲到哪个就换哪个）；under = 大字下面一行小字，不换。"""
    zh = zh_(it["t"])
    style, s = ts.look({**it, "style": it.get("style", "glow")}, zh)
    f, T = s["key"], float(it.get("at", 0))
    hx, hy, hh = it.get("_hx", .5), it.get("_hy", .32), it.get("_hh", .16)
    w = ts._w(it["t"], f["font"], f["wght"], f.get("it", False), f["spacing"], .92, False, 0., it.get("cap", .205 if zh else .19 if len(it["t"]) < 4 else .15) * H)
    if w.ink_w > it.get("w", .90) * W:
        w = ts._w(it["t"], f["font"], f["wght"], f.get("it", False), f["spacing"], .92, False, 0., w.cap * it.get("w", .90) * W / w.ink_w)
    cap = w.cap / H
    y = it.get("y", max(.088 + cap / 2, hy + (.30 if len(it["t"]) < 3 else .12) * cap - cap / 2))         # 头挡到下面三成；数字多的只碰一点点，不然读错
    lit = _lit(it, s, style, "ignite")
    yield {**_base(it, s, style), "t": it["t"], "font": f["font"], "wght": f["wght"], "it": f.get("it", False), "spacing": f["spacing"], "cap": cap, "x": it.get("x", min(max(hx, w.ink_w / W / 2 + .04), .96 - w.ink_w / W / 2)), "y": y, "at": T, "land": T + .08, "behind": it.get("behind", "_hx" in it), "halo": .12, **lit}
    if it.get("under"):
        yield {**_base(it, s, style, "small"), **s["small"], "t": it["under"], "cap": .021, "x": .5, "y": y - cap / 2 - .030 if y - cap / 2 > .13 else y + cap / 2 + .028, "at": T + .12, "in": "up", "halo": .2, "fill": "#ffffff"}
    ws = it.get("say", [])
    for i, (a, x) in enumerate(ws):
        key = x[:1] == "*"
        end = ws[i + 1][0] + T if i + 1 < len(ws) else it.get("to")
        yield {**_base(it, s, style, "talk"), **SAY, "t": x.strip("*"), "cap": it.get("say_cap", .0235 if zh_(x) else .021), "x": it.get("say_x", .5), "y": it.get("say_y", it.get("_chest", min(.60, hy + 1.62 * hh))), "at": T + a, "in": "ghost", "push": 0, "stick": False,
               "fill": _colour(it, s) if key else it.get("say_ink", "#ffffff"), "halo": -.10 if it.get("say_ink") else .22, "shadow": 0 if it.get("say_ink") else .4, "land": T + a, "sfx": None if it.get("mute") else "blip", **({"to": end} if end is not None else {})}


LOOKS = {"solid": {"wght": 900}, "line": {"wght": 800, "hollow": .020}, "small": {"wght": 600}, "neon": {"wght": 900}, "thin": {"wght": 250}}


def zigzag(it, W, H):
    """words = ["词", "*会亮的那个词*", [第几秒, "词"], …]：一个词一行，左右错开，样子轮着来。没写 * 就让最后一个亮。"""
    ws = [(q if isinstance(q, (list, tuple)) else [i * float(it.get("step", .16)), q]) for i, q in enumerate(it["words"])]
    zh = zh_(*[x for _, x in ws])
    style, s = ts.look({**it, "style": it.get("style", "glow")}, zh)
    T, f = float(it.get("at", 0)), s["key"]
    hot = next((i for i, (_, x) in enumerate(ws) if x[:1] == "*"), len(ws) - 1)
    turn = iter(["solid", "line", "small", "solid", "thin", "line"] * 4)
    kind = ["neon" if i == hot else next(turn) for i in range(len(ws))]
    size = {"neon": .074, "solid": .050, "line": .056, "small": .030, "thin": .050}
    rows = []
    for (a, x), k in zip(ws, kind):
        x = x.strip("*")
        q = LOOKS[k]
        w = ts._w(x, f["font"], q["wght"], False, f["spacing"], .92, False, q.get("hollow", 0.), size[k] * it.get("size", 1.) * H)
        most = (.80 if k == "neon" else .62) * W
        rows.append(w if w.ink_w <= most else ts._w(x, f["font"], q["wght"], False, f["spacing"], .92, False, q.get("hollow", 0.), w.cap * most / w.ink_w))
    side, xs = -1, []
    for w, k in zip(rows, kind):                                               # 左、右、左、右：越短的词错开越多
        xs.append((.5 + side * (.045 if k == "neon" else max(.03, .30 - .5 * w.ink_w / W))) * W - w.ink_w / 2)
        side = -side
    ys = ts._stack(rows, xs, [.26 * min(a.cap, b.cap) for a, b in zip(rows, rows[1:])])
    top, bot = min(y - w.cap for y, w in zip(ys, rows)), max(ys)
    mid = it.get("y", it.get("_y", .34)) * H - (top + bot) / 2
    if "_hx" in it and "y" not in it:                                          # 有人：整块放头上面（字缩到七成以内都值得，衣服上面白字读不清）；真的放不下才放下巴下面
        up, down = (it["_hy"] - .012 - .088) * H, (ts.LOW - it.get("_chin", 1.) - .03) * H
        above = up >= .70 * (bot - top) or up >= down
        k = min(1., (up if above else down) / (bot - top))
        if k < .985:
            yield from zigzag({**it, "size": it.get("size", 1.) * k * .985}, W, H)
            return
        mid = (it["_hy"] - .012) * H - bot if above else (it["_chin"] + .03) * H - top
    mid += max(0, .088 * H - top - mid) - max(0, bot + mid - ts.LOW * H)
    for i, ((a, x), w, k, x0, y0) in enumerate(zip(ws, rows, kind, xs, ys)):
        q = LOOKS[k]
        o = {**_base(it, s, style, "key" if k == "neon" else "small"), "t": x.strip("*"), "font": f["font"], "wght": q["wght"], "spacing": f["spacing"], "hollow": q.get("hollow", 0.), "cap": w.cap / H, "x": (x0 + w.ink_w / 2) / W, "y": (y0 + mid - w.cap / 2) / H,
             "at": T + a, "land": T + a + .06, "in": ("pop", "focus", "up")[i % 3], "halo": .34 if it.get("_hard") else .16, **({"shadow": it.get("shadow", .6)} if it.get("_hard") else {}), "fill": "#ffffff", "behind": it.get("behind", False), "sfx": None if it.get("mute") else "blip"}
        yield {**o, **_lit(it, s, style, "ignite")} if k == "neon" else o


def pillars(it, W, H):
    """left / right = 一边一串：中文写一句就一个字一个字往下；英文写几个短词。人站在中间。"""
    L, R = ([c for c in x] if isinstance(x, str) and zh_(x) else [x] if isinstance(x, str) else list(x) for x in (it.get("left", []), it.get("right", [])))
    zh = zh_(*L, *R)
    style, s = ts.look({**it, "style": it.get("style", "glow")}, zh)
    T, f, c = float(it.get("at", 0)), s["key"], _colour(it, s)
    n = max(len(L), len(R))
    y0, y1 = it.get("top", .15), it.get("bottom", .515)                         # 再下去，右边那一排会撞到点赞的按钮
    pitch = min((y1 - y0) / max(1, n), .105)
    cap, wide = min(it.get("cap", .066), pitch * .80), min(.36, max(.225, it.get("_side", .26) - .045))
    long_ = max(ts._w(t, f["font"], 900, False, f["spacing"], .92, False, 0., cap * H).ink_w for t in L + R) / W
    cap, long_ = cap * min(1., wide / long_), min(wide, long_)                  # 两边一样大：照最长那个词，人旁边有多宽就写多大
    edge = max(.145, .04 + long_ / 2)
    if not zh:                                                                 # 英文一行一个词：行和行靠近一点，整块跟脸一样高
        pitch = min(pitch, cap * 1.62)
        mid = float(np.clip((it.get("_hy", .30) + it.get("_chin", .44)) / 2, y0 + pitch * n / 2, max(y0 + pitch * n / 2, y1 - pitch * n / 2)))
        y0 = it.get("top", mid - pitch * n / 2)
    for col, x in ((L, it.get("x_l", edge)), (R, it.get("x_r", 1 - edge))):
        for i, t in enumerate(col):
            o = {**_base(it, s, style, "key"), "t": t, "font": f["font"], "wght": 900, "spacing": f["spacing"], "cap": cap, "x": x, "y": y0 + pitch * (i + .5), "at": T + (i + (.5 if x > .5 else 0)) * float(it.get("step", .07)), "in": "slam", "halo": .10, "behind": it.get("behind", "_hx" in it), "kick": 0.}
            o["land"] = o["at"] + .09
            yield {**o, **({"fill": "ink:" + c} if style == "mix" else {"fill": c, "bloom": [c, .55]}), "rim": ["#ffffff", .034], "shadow": .35, "sfx": None if it.get("mute") or x > .5 and L else "tap"}


def fillup(it, W, H):
    """t = 数字：先是一圈空心的线，跟着一个一个灌满，最后一道光扫过去。unit = 后面的单位，小一点。"""
    zh = zh_(it["t"], it.get("unit", ""))
    style, s = ts.look({**it, "style": it.get("style", "glow")}, zh)
    T, f, t = float(it.get("at", 0)), s["key"], str(it["t"])
    hy = it.get("_hy")
    w = ts._w(t, f["font"], 900, False, f["spacing"], .92, True, 0., it.get("cap", .118) * H)
    full = w.ink_w + (ts._w(it["unit"], f["font"], 800, False, f["spacing"], .92, False, 0., w.cap * .42).ink_w + .10 * w.cap if it.get("unit") else 0)
    cap = w.cap * min(1., it.get("w", .84) * W / full) / H
    w = ts._w(t, f["font"], 900, False, f["spacing"], .92, True, 0., cap * H)
    y = it.get("y", max(.095 + cap / 2, hy - .42 * cap) if hy else .26)
    u = ts._w(it["unit"], f["font"], 800, False, f["spacing"], .92, False, 0., cap * .42 * H) if it.get("unit") else None
    full = w.ink_w + (u.ink_w + .10 * w.cap if u else 0)
    x0 = it.get("x", .5) * W - full / 2
    o = {**_base(it, s, style), "t": t, "font": f["font"], "wght": 900, "spacing": f["spacing"], "tab": True, "cap": cap, "x": (x0 + w.ink_w / 2) / W, "y": y, "behind": it.get("behind", bool(hy)), "halo": .27 if it.get("_hard") else .16}
    dim = .62 if it.get("_hard") else None                                      # 底很亮：影子加重
    gap, fill0 = float(it.get("gap", .09)), T + float(it.get("wait", .28))
    c = it.get("fill", "#ffffff")
    yield {**o, "hollow": .018, "fill": "#ffffff", "at": T, "in": "focus", "shadow": dim or .3, "land": T + .1, "sfx": None if it.get("mute") else "swish"}
    n = sum(ch != " " for ch in t)
    yield {**o, "hollow": -.018, "fill": c, "at": fill0, "in": "type", "gap": gap, "dur": .02, "shadow": dim or .1, "sheen": gap * n + .12, "land": fill0 + gap * (n - 1), "kick": .3 * it.get("shake", 1.), "sfx": None if it.get("mute") else "hit", **({"bloom": [_colour(it, s), .8], "fill": _colour(it, s), "flare": gap * n} if it.get("neon") else {})}
    if u:
        yield {**o, **({"shadow": dim} if dim else {}), "tab": False, "wght": 800, "t": it["unit"], "cap": u.cap / H, "x": (x0 + w.ink_w + .10 * w.cap + u.ink_w / 2) / W, "y": y + (w.cap - u.cap) / 2 / H, "fill": "#ffffff", "at": fill0 + gap * n, "in": "pop", "land": fill0 + gap * n + .06, "sfx": None}


def pair(it, W, H):
    """lines = ["粗的那行", "胶囊里的小字"]。一项设施一组，每一项都在同一个高度，观众的眼睛不用找。"""
    a, b = (it["lines"] + [None])[:2]
    zh = zh_(a)
    style, s = ts.look({**it, "style": it.get("style", "glow")}, zh)
    T, f = float(it.get("at", 0)), s["key"]
    w = ts._w(a, f["font"], 900, False, f["spacing"], .92, False, 0., it.get("cap", .050 if zh else .046) * H)
    y = it.get("y", .545)
    cap = min(w.cap, w.cap * (.75 if y > .47 else .80) * W / w.ink_w) / H         # 画面下半边，右边留给点赞那排
    ink, hard = it.get("ink", "#ffffff"), it.get("_hard", False)
    lit = {"fill": _colour(it, s), "bloom": [_colour(it, s), .9]} if it.get("neon") else {"fill": it.get("fill", ink)}
    lit |= {"shadow": it.get("shadow", .75)} if hard else {}
    yield {**_base(it, s, style), "t": a, "font": f["font"], "wght": 900, "spacing": f["spacing"], "cap": cap, "x": it.get("x", .5), "y": y, "at": max(0., T - .06), "land": max(T, .001), "in": it.get("in", "focus"), "halo": (.46 if hard else .22) if ink == "#ffffff" else -.2, "behind": it.get("behind", False), "kick": .14 * it.get("shake", 1.), "sfx": None if it.get("mute") else it.get("sfx", "tap"), **lit}
    if b:
        k, solid = .0165 if zh_(b) else .0150, it.get("solid", True)               # 实心的在什么画面上都读得到；一支片从头到尾一样
        yield {**_base(it, s, style, "small"), "t": b, "font": "geo", "wght": 700, "spacing": .01 if not zh_(b) else .04, "cap": k, "x": it.get("x", .5), "y": y + cap / 2 + k * 1.95, "at": T + .05, "land": T + .12, "in": "cut", "pill": [ink, solid], "halo": .20 if ink == "#ffffff" else -.2, "fill": ink if not solid else "#15181d" if ink == "#ffffff" else "#ffffff", "sfx": None, **({"shadow": 0} if solid else {})}


MAN = ("giant", "pillars", "fillup", "zigzag", "pair", "cards", *zt.LAYOUT)                         # 这几种要先看画面：人站在哪里、底下是什么颜色


def where(it, W, H, who, hd, ims, chin=None):
    """量头的位置、下巴、胸口的高度。没有人就照预设放。"""
    ty = it["type"]
    if ty in zt.LAYOUT:
        return zt.where(it, W, H, who, hd, ims, chin)
    if ty == "pair":
        g = ts.ground(ims, it.get("x", .5), it.get("y", .545) + .01, .60, .09)
        dark = g["lum"] > 182 and g["lo"] > 120
        return {"_under": g, **({"ink": "#15181d"} if dark else {}), **({"_hard": True} if not dark and (g["hi"] > 165 or g["busy"] > .60 and g["hi"] > 105) else {})}         # 底下又亮又花：影子加重
    if ty == "fillup":
        g = ts.ground(ims, it.get("x", .5), it.get("y", .26), .70, .10)
        o = {"_hard": True} if g["hi"] > 165 or g["busy"] > .60 and g["hi"] > 105 else {}
        return o if hd is None else {**o, "_hx": hd[0] / W, "_hy": hd[1] / H, "_hh": hd[2] / H, "_chin": chin / H}
    if hd is None:
        return {"_under": ts.ground(ims, .5, it.get("y", .30), .6, .12)} if ty in ("giant", "zigzag") else {}
    o = {"_hx": hd[0] / W, "_hy": hd[1] / H, "_hh": hd[2] / H, "_chin": chin / H}
    if ty == "cards":
        import cards
        return {**o, "_shift": cards.beside(len(it["items"][:5]), W, H, who)}
    if ty == "zigzag":
        g = ts.ground(ims, .5, (.09 + o["_hy"]) / 2, .62, max(.06, o["_hy"] - .09))
        return {**o, **({"_hard": True} if g["hi"] > 165 or g["busy"] > .60 and g["hi"] > 105 else {})}
    if ty == "pillars":                                                        # 头的左边、右边还有多宽
        x = np.flatnonzero((who[int(hd[1]):int(hd[1]) + max(8, int(.8 * (chin - hd[1])))] > .5).any(0))
        return {**o, "_side": float(min(x[0], W - 1 - x[-1])) / W if len(x) else .26}
    c = float(np.clip(o["_chin"] + .055, .30, .64))                             # 胸口：下巴下面一点点
    g = ts.ground(ims, .5, c, .20, .03)
    return {**o, "_chest": c, **({"say_ink": "#15181d"} if g["lum"] > 150 else {})}         # 衣服是浅色的：白字看不到，换深色


LAYOUT = {"giant": giant, "zigzag": zigzag, "pillars": pillars, "fillup": fillup, "pair": pair}
