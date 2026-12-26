"""字款：一支片只挑一款。字型、粗细、大小、字距、怎样叠、放哪里、怎样进场、落地抖多少、配什么音效，一款一套。
数字是照参考片一格一格量的，为什么这样写看 references/type-styles.md。film.py 看到这三种 type 就来这里，拆成一个个摆好位置的词：
  hero    几行字排成紧紧一块。重点那一行前后加 *，一行里只有一个词要变粗就写 **这样**，很小的附注前面加 ~
          ["you could **own** this", "*show home*", "~Johor Bahru"]
  poster  一整张电影海报：细线、小字、斜体引子、满版大名
  talk    讲到哪个词，画面中间就换成哪个词
  around  讲到哪个词，哪个细字就出现在头的左边、右边"""
import functools
import math
import pathlib
import re

import cv2 as cv
import numpy as np

from property_type import Word, hexbgr, is_cjk

# small = 陪衬的字，key = 重点那一行，tiny = 附注，bold = 陪衬里面变粗的那个词。ratio = 重点是陪衬的几倍高。
# w、cap = 重点最宽占画面宽多少、最高占画面高多少。gap = 两行最靠近的地方空多少（陪衬字高的几分之几，负数就是叠上去）。
# zoom = 从几倍大缩到位。kick = 落地那一下整个画面抖多少（1 = 最重）。bob = 字自己上下弹多少（画面高的几分之几）。halo = 字后面静一点、暗多少。
STYLES = {
    "air": {"name": "留白", "small": {"font": "sans", "wght": 700, "spacing": -.045}, "bold": {"wght": 900}, "key": {"font": "sans", "wght": 170, "spacing": -.055}, "tiny": {"font": "sans", "wght": 430, "it": True, "spacing": -.025},
            "ratio": 2.0, "w": .61, "cap": .072, "gap": .32, "align": "stagger", "y": .30, "in": "land", "in_small": "up", "zoom": 1.18, "step": .12, "kick": 0.4, "bob": 0.0045, "out": "cut", "halo": .22, "shadow": .24,
            "fill": "#ffffff", "sfx": ("land", "air", None)},
    "swap": {"name": "换体", "small": {"font": "sans", "wght": 320, "spacing": -.055}, "bold": {"wght": 800}, "key": {"font": "play", "wght": 760, "it": True, "spacing": -.045}, "tiny": {"font": "sans", "wght": 400, "spacing": -.02},
             "ratio": 1.95, "w": .70, "cap": .060, "gap": -.16, "align": "stagger", "y": .30, "in": "land", "in_small": "up", "zoom": 1.12, "step": .11, "kick": 0.24, "bob": 0.0035, "out": "fade", "halo": .20, "shadow": .28,
             "fill": "tint", "tint": "#ecd9bd", "sfx": ("land", "air", None)},
    "poster": {"name": "海报", "small": {"font": "play", "wght": 420, "it": True, "spacing": -.01}, "bold": {"wght": 700}, "key": {"font": "book", "wght": 700, "spacing": -.01}, "tiny": {"font": "sans", "wght": 500, "spacing": .22},
               "ratio": 1.9, "w": .83, "cap": .105, "gap": -.12, "align": "left", "y": .20, "in": "mask", "in_small": "fade", "zoom": 1.03, "step": .18, "kick": .12, "bob": 0, "out": "fade", "halo": .10, "shadow": .14,
               "fill": "tint", "tint": "#f1e7d2", "sfx": ("deep", None, None)},
    "cinema": {"name": "老电影", "small": {"font": "play", "wght": 700, "spacing": -.005}, "bold": {"wght": 900}, "key": {"font": "play", "wght": 700, "spacing": -.005}, "tiny": {"font": "sans", "wght": 500, "spacing": 0.},
               "ratio": 1., "w": .54, "cap": .034, "gap": .62, "align": "center", "y": .48, "in": "fade", "in_small": "fade", "zoom": 1., "step": 0., "kick": 0., "bob": 0, "out": "cut", "halo": .34, "shadow": .24,
               "fill": "tint", "tint": "#f3e6c8", "same": True, "fixed": True, "sfx": ("deep", None, None)},
    "contrast": {"name": "细重", "small": {"font": "geo", "wght": 300, "spacing": -.045}, "bold": {"wght": 800}, "key": {"font": "geo", "wght": 800, "it": True, "spacing": -.055}, "tiny": {"font": "geo", "wght": 400, "spacing": -.02},
                 "ratio": 1.7, "w": .72, "cap": .062, "gap": .0, "align": "stagger", "y": .29, "in": "land", "in_small": "up", "zoom": 1.24, "step": .09, "kick": 0.5, "bob": 0.006, "out": "cut", "halo": .20, "shadow": .30,
                 "fill": "tint", "tint": "#ff7a33", "grow": 1.28, "sfx": ("punch", "air", None)},
    "invert": {"name": "细反", "small": {"font": "geo", "wght": 380, "spacing": -.045}, "bold": {"wght": 800}, "key": {"font": "geo", "wght": 800, "it": True, "spacing": -.055}, "tiny": {"font": "geo", "wght": 450, "spacing": -.02},
               "ratio": 1.7, "w": .72, "cap": .062, "gap": .2, "align": "stagger", "y": .27, "in": "land", "in_small": "up", "zoom": 1.24, "step": .09, "kick": 0.5, "bob": 0.006, "out": "cut", "halo": .20, "shadow": .30,
               "fill": "neg", "tint": "#ffffff", "grow": 1.28, "sfx": ("punch", "air", None)},
    "tall": {"name": "窄高", "small": {"font": "narrow", "wght": 200, "spacing": -.012}, "bold": {"wght": 700}, "key": {"font": "cond", "wght": 400, "spacing": -.012}, "tiny": {"font": "sans", "wght": 500, "spacing": -.01},
             "ratio": 1., "w": .40, "cap": .080, "gap": .10, "align": "flush", "y": .28, "in": "land", "in_small": "land", "zoom": 1.2, "step": .12, "kick": 0.46, "bob": 0.005, "out": "cut", "halo": .16, "shadow": .24,
             "fill": "tint", "tint": "#ff4a1c", "sfx": ("punch", "air", "tap")},
    "outline": {"name": "空心", "small": {"font": "geo", "wght": 700, "it": True, "spacing": -.035}, "bold": {"wght": 900}, "key": {"font": "geo", "wght": 800, "it": True, "spacing": .0, "hollow": .022}, "tiny": {"font": "geo", "wght": 500, "spacing": -.01},
                "ratio": 2.2, "w": .72, "cap": .074, "gap": -.10, "align": "stagger", "y": .29, "in": "neon", "in_small": "up", "zoom": 1.1, "step": .12, "kick": 0.36, "bob": 0.005, "out": "cut", "halo": .14, "shadow": .30,
                "fill": "#ffffff", "sfx": ("neon", None, "tap")},
    "talk": {"name": "口播", "small": {"font": "sans", "wght": 750, "spacing": -.06}, "bold": {"wght": 900}, "key": {"font": "sans", "wght": 800, "spacing": -.06}, "tiny": {"font": "sans", "wght": 450, "spacing": -.03},
             "ratio": 1.9, "w": .62, "cap": .055, "gap": .04, "align": "stagger", "y": .30, "in": "rush", "in_small": "rush", "zoom": 1., "step": .12, "kick": 0., "bob": 0, "out": "fling", "halo": .14, "shadow": .36,
             "fill": "tint", "tint": "#ffb04a", "grow": 1.25, "sfx": ("swish", None, "swish")},
    "glow": {"name": "光字", "small": {"font": "geo", "wght": 750, "spacing": -.035}, "bold": {"wght": 900}, "key": {"font": "geo", "wght": 900, "spacing": -.035}, "tiny": {"font": "geo", "wght": 500, "spacing": 0.},
             "ratio": 2.0, "w": .74, "cap": .070, "gap": .20, "align": "stagger", "y": .30, "in": "ignite", "in_small": "focus", "zoom": 1.05, "step": .10, "kick": .26, "bob": 0, "out": "cut", "halo": .14, "shadow": .30,
             "fill": "tint", "tint": "#ff4326", "bloom": 1., "sfx": ("glow", None, "blip")},
    "mix": {"name": "拼字", "small": {"font": "geo", "wght": 800, "spacing": -.03}, "bold": {"wght": 900}, "key": {"font": "geo", "wght": 900, "spacing": -.035}, "tiny": {"font": "geo", "wght": 500, "spacing": 0.},
            "ratio": 2.1, "w": .76, "cap": .092, "gap": .06, "align": "stagger", "y": .30, "in": "ghosts", "in_small": "ghosts", "zoom": 1.06, "step": .12, "kick": .34, "bob": 0, "out": "cut", "halo": .12, "shadow": .34,
            "fill": "ink", "tint": "#ff5a26", "sfx": ("hit", None, "blip")},
}
STYLES["silk"] = {"name": "丝滑", "small": {"font": "sans", "wght": 270, "it": True, "spacing": -.055}, "bold": {"wght": 760}, "key": {"font": "sans", "wght": 760, "it": True, "spacing": -.062}, "tiny": {"font": "sans", "wght": 400, "it": True, "spacing": -.03},
                  "ratio": 1.22, "w": .80, "cap": .070, "gap": -.30, "align": "stagger", "y": .24, "in": "glide", "in_small": "glide", "zoom": 1., "step": .22, "kick": .40, "bob": 0, "out": "glide", "halo": .16, "shadow": .24,
                  "fill": "tint", "tint": "#ffffff", "sfx": (None, None, None)}          # 照 IG 上那种走着讲的房产片：细斜体一行、粗斜体一行，叠三成；滑进来、滑走；字自己没有音效
NAMES = {v["name"]: k for k, v in STYLES.items()}
# 中文没有斜体、没有大小写，方块字也不可以收太紧：每一款另外写
ZH = {"air": {"small": {"wght": 900, "spacing": 0.}, "key": {"wght": 100, "spacing": .03}, "tiny": {"it": False}, "gap": .30, "ratio": 2.1},
      "swap": {"small": {"wght": 500, "spacing": 0.}, "key": {"wght": 900, "it": False, "spacing": 0.}, "gap": .12, "ratio": 1.9},
      "poster": {"small": {"wght": 300, "it": False, "spacing": .06}, "key": {"wght": 900, "spacing": .02}, "gap": .30},
      "cinema": {"small": {"wght": 900, "spacing": .10}, "key": {"wght": 900, "spacing": .10}, "gap": .55},
      "contrast": {"small": {"wght": 300, "spacing": .02}, "key": {"wght": 900, "spacing": -.01, "it": False}, "gap": .22},
      "invert": {"small": {"wght": 300, "spacing": .02}, "key": {"wght": 900, "spacing": -.01, "it": False}, "gap": .30},
      "tall": {"small": {"wght": 100, "spacing": 0.}, "key": {"wght": 900, "spacing": 0.}, "gap": .20},
      "outline": {"small": {"wght": 900, "it": False, "spacing": 0.}, "key": {"wght": 900, "it": False, "spacing": .02}, "gap": .10},
      "talk": {"small": {"wght": 900, "spacing": -.01}, "key": {"wght": 900, "spacing": -.01}, "gap": .28},
      "glow": {"small": {"wght": 900, "spacing": 0.}, "key": {"wght": 900, "spacing": 0.}, "gap": .30},
      "silk": {"small": {"wght": 300, "it": False, "spacing": 0.}, "key": {"wght": 900, "it": False, "spacing": -.01}, "gap": .16, "ratio": 1.5},
      "mix": {"small": {"wght": 900, "spacing": 0.}, "key": {"wght": 900, "spacing": -.01, "hollow": -.010}, "gap": .10, "ratio": 2.1}}
SPOT = {"sky": (.5, .285), "top": (.5, .19), "mid": (.5, .46), "chest": (.5, .555), "low": (.5, .585), "left": (.09, .30), "right": (.91, .30), "left_low": (.09, .62), "right_low": (.86, .62)}
LOW = .64                                                                      # 大字的底不可以低过这里：再下去就是文案和账号名
LEAD = {"land": .08, "up": .10, "mask": .24, "rush": .10, "fade": .08, "neon": .06, "slam": .09, "cut": 0., "pop": .06, "ignite": .08, "flicker": .0, "focus": .10, "ghost": 0., "tumble": .42, "fall": .12, "ghosts": .03, "glide": .07, "sink": .07, "slip": .05}          # 动作开始以后多久，眼睛才觉得「到了」
KEEP = ("out", "hide", "follow", "stick", "track", "region", "ref", "rot", "pin", "stem", "op", "glow", "sheen", "note", "_off", "streak", "blow", "flare", "hold", "early", "spread", "says")


def pick(name):
    """留白、air 都可以。写错就讲有哪几款。"""
    k = NAMES.get(name, name)
    if k not in STYLES:
        raise SystemExit(f"没有「{name}」这一款字。有：{'、'.join(f'{v}（{k}）' for v, k in NAMES.items())}")
    return k


def look(it, zh):
    """这一组字用的整套设定：先拿那一款，中文改掉几样，再给这一组自己写的盖过去。"""
    k = pick(it.get("style", "air"))
    s = {**STYLES[k]}
    z = ZH[k] if zh else {}
    for r in ("small", "key", "tiny", "bold"):
        s[r] = {**s[r], **z.get(r, {}), **it.get(r, {})}
    s |= {a: b for a, b in z.items() if a in ("gap", "ratio")}
    s |= {a: it[a] for a in ("ratio", "w", "cap", "gap", "align", "zoom", "step", "bob", "halo", "shadow", "grow", "same") if a in it}
    if it.get("_busy", 0) > .30 and s["key"].get("wght", 900) < 300:           # 底下花，太细的字会断掉：粗一点、后面静一点
        s["key"] = {**s["key"], "wght": 500 if zh else 320}
    if it.get("_busy", 0) > .30:
        s["halo"] = min(.42, s["halo"] * 1.8)
        if s["small"].get("wght", 900) < 500:
            s["small"] = {**s["small"], "wght": 440 if k == "invert" and not zh else 380 if k == "silk" and not zh else 560}       # 细反就是要细，只加一点点
    if it.get("place") == "head":                                              # 字在头后面：要够宽，两边才读得到
        s["w"], s["cap"] = max(s["w"], it.get("w", .82)), max(s["cap"], it.get("cap", .10))
    s["tint"] = it.get("tint") or s.get("tint", "#ffffff")
    return k, s


@functools.lru_cache(2048)
def _w(t, font, wght, it, track, zh, tab, hollow, cap):
    return Word(t, font, wght, it, track, zh=zh, tab=tab, hollow=hollow, cap=cap)


INLINE = re.compile(r"(\*\*[^*]+\*\*|\*[^*]+\*)")


class Row:
    """一行字，可以有几截粗细不同的（you could **own** this 只变粗；you could *own* this 变粗又上色）。用起来跟一个 Word 一样：cap、ink_w、pad、base、full。"""

    def __init__(s, r, base, bold, cap=None, width=None):
        q = {**base, **{k: v for k, v in r.items() if k in ("font", "wght", "it", "spacing", "hollow", "zh")}}
        t = str(r["t"]) if "t" in r else r.get("fmt", "{:,}").format(r["count"][1])
        parts = [(x.strip("* "), {**q, **bold, "hot": True, "dye": x[1] != "*"} if x[0] == "*" else q) for x in INLINE.split(t) if x.strip("* ")]
        if width:
            cap = 200 * width / Row(r, base, bold, cap=200).ink_w
        s.parts, s.cap = [], cap
        x = 0.
        for x_, f in parts:
            w = _w(x_, f["font"], f["wght"], f.get("it", False), f.get("spacing", 0.), f.get("zh", .92), "count" in r, f.get("hollow", 0.), cap)
            s.parts.append((x, w, f))
            x += w.ink_w + (max(.10, .26 + 1.6 * f.get("spacing", 0.)) * w.px if not is_cjk(x_[-1]) else .06 * w.px)
        s.ink_w = s.parts[-1][0] + s.parts[-1][1].ink_w
        s.pad, s.base = max(w.pad for _, w, _ in s.parts), max(w.base for _, w, _ in s.parts)
        s.cap = max(w.cap for _, w, _ in s.parts)
        low = max(w.h - w.base for _, w, _ in s.parts)
        s.full = np.zeros((s.base + low, math.ceil(s.ink_w) + 2 * s.pad + 2), np.float32)
        for x, w, _ in s.parts:
            a, b = round(x) + s.pad - w.pad, s.base - w.base
            m = s.full[b:b + w.h, a:a + w.w]
            np.maximum(m, w.full[:m.shape[0], :m.shape[1]], out=m)


def rows(it):
    """["the most", "*impressive*", "~JB"] → 每行一份设定。没有写 * 就当最后一行（不算附注）是重点。"""
    out = []
    for r in it["lines"]:
        r = {"t": r} if isinstance(r, str) else dict(r)
        t = str(r.get("t", ""))
        if re.fullmatch(r"\*[^*].*[^*]\*|\*[^*]\*", t):
            r |= {"t": t[1:-1], "role": "key"}
        elif t[:1] == "~":
            r |= {"t": t[1:], "role": "tiny"}
        elif re.fullmatch(r"\[.+\]", t):                                       # [小字] 放在胶囊框里
            r |= {"t": t[1:-1], "role": "small", "pill": True}
        elif re.fullmatch(r"_.+_", t):                                         # _词_ 只有一圈线
            r |= {"t": t[1:-1], "role": "small", "hollow": .022, "wght": 800}
        out.append(r)
    if not any(r.get("role") == "key" for r in out):
        for r in reversed(out):
            if r.get("role") != "tiny":
                r["role"] = "key"
                break
    for r in out:
        r.setdefault("role", "small")
    return out


def solo(rs):
    m = [r for r in rs if r["role"] != "tiny"]
    return len(m) == 1 and bool(INLINE.search(str(m[0].get("t", ""))))


def _edge(w, step=2):
    """每一栏最上面、最下面有墨的地方（离底线多少像素）。没有墨：上 = 很大，下 = 很小。"""
    a = w.full[::step, ::step] > .3
    n = a.shape[0]
    any_ = a.any(0)
    top = np.where(any_, a.argmax(0), 1e6) * step - w.base
    bot = np.where(any_, n - 1 - a[::-1].argmax(0), -1e6) * step - w.base
    return top, bot


def _clash(u, l, dx, dy, step=2):
    """上下两行真的叠在一起的墨，占小的那一行几成。"""
    a, b = u.full[::step, ::step] > .3, l.full[::step, ::step] > .3
    x, y = round((dx + u.pad - l.pad) / step), round((dy + u.base - l.base) / step)
    y0, y1, x0, x1 = max(0, y), min(a.shape[0], y + b.shape[0]), max(0, x), min(a.shape[1], x + b.shape[1])
    return 0. if y1 <= y0 or x1 <= x0 else float((a[y0:y1, x0:x1] & b[y0 - y:y1 - y, x0 - x:x1 - x]).sum() / max(1, min(a.sum(), b.sum())))


def _stack(ws, xs, gap, step=2):
    """一行一行往下放，放到两行的墨最近只剩 gap 才停：上一行的尾巴和下一行的头会自己错开咬住。
    负的 gap 会叠上去，可是最多盖住 1%：zones、near 这种没有高个子字母的词，叠太多就读不到。回传每行的底线。"""
    ys = [0.]
    for i in range(1, len(ws)):
        u, l, g = ws[i - 1], ws[i], gap[i - 1]
        a, b = _edge(u, step)[1], _edge(l, step)[0]
        r = max(1, round(.13 * min(u.cap, l.cap) / step))
        k = np.ones((1, 2 * r + 1), np.uint8)
        a = cv.dilate(a[None].astype(np.float32), k)[0]
        b = cv.erode(b[None].astype(np.float32), k)[0]
        d = round((xs[i] - xs[i - 1] + u.pad - l.pad) / step)                  # 下一行比上一行往右多少
        x0, x1 = max(0, d), min(len(a), len(b) + d)
        need = float((a[x0:x1] - b[x0 - d:x1 - d]).max()) if x1 > x0 else -1e6
        lo, hi = (.62 if g < 0 else .92) * l.cap, l.cap + 1.15 * u.cap        # 再咬也不会并排，再松也不会散掉
        y = min(hi, max(lo, need + g))
        while g < 0 and y < hi and _clash(u, l, xs[i] - xs[i - 1], y) > .01:
            y += .02 * l.cap
        ys.append(ys[-1] + y)
    return ys


def _lay(it, W, H):
    """量好每一行多大、左右怎样错开、上下叠多紧。"""
    rs = rows(it)
    zh = sum(is_cjk(c) for r in rs for c in str(r.get("t", ""))) > 1
    style, s = look(it, zh)
    size, room = float(it.get("size", 1.)), .86 * W
    ki = next(i for i, r in enumerate(rs) if r["role"] == "key")
    if solo(rs):                                                               # 整组只有一行、一个词变粗：用陪衬那款细字，粗的那个词就是重点
        s |= {"key": s["small"], "cap": min(s["cap"], .034), "w": max(s["w"], .66)}
    row = lambda r, **k: Row(r, s[r["role"]], s["bold"], **k)
    if s["align"] == "stagger" and not zh and "cap" not in it and len(re.sub(r"[^0-9A-Za-z]", "", str(rs[ki].get("t", "0" * 2)))) <= 4:          # near、yet、50 这种短词：窄，可以高一点
        s["cap"] *= 1.22
    # 1 多大：重点先定，陪衬照倍数，附注最小
    kw = row(rs[ki], width=min(room, s["w"] * size * W))
    if kw.cap > s["cap"] * size * H:
        kw = row(rs[ki], cap=s["cap"] * size * H)
    ws, seen, nb = [], 0, sum(r["role"] == "small" for r in rs[:ki])
    for i, r in enumerate(rs):
        if r["role"] == "key":
            c = kw.cap
        elif r["role"] == "tiny":
            c = max(.0132 * H, min(.016 * H, kw.cap * .30)) * size ** .5
        else:
            c = kw.cap / s["ratio"]
            if s.get("grow") and i < ki:                                       # 越靠近重点越大
                c *= s["grow"] ** (seen - nb + 1)
            seen += i < ki
            c = c if s.get("same") else min((.050 if style == "silk" else .036) * H, max(.0175 * H, c))
            if it.get("place") == "split" and i < ki:                          # 一行在头后面、一行在胸前：两行差不多大，头后面那行要够宽
                c = min(kw.cap * 1.15, 200 * .84 * W / row(r, cap=200).ink_w)
        w = row(r, cap=c * float(r.get("size", 1.)))
        far = room if r["role"] != "small" or it.get("place") == "split" and i < ki else min(room, max(kw.ink_w * (1.0 if s["align"] == "flush" else 1.18), .5 * W))
        ws.append(w if w.ink_w <= far else row(r, width=far))
    if s.get("same"):                                                          # 老电影：每一行一样高，照最长那行
        m = [i for i, r in enumerate(rs) if r["role"] != "tiny"]
        c = min(min(ws[i].cap for i in m), min(ws[i].cap * s["w"] * size * W / ws[i].ink_w for i in m))
        for i in m:
            ws[i] = row(rs[i], cap=c)
        kw = ws[ki]
    if s["align"] == "flush":                                                  # 窄高：两行一样宽
        for i, r in enumerate(rs):
            if r["role"] == "small":
                w = row(r, width=kw.ink_w)
                ws[i] = w if w.cap < kw.cap * 1.25 else row(r, cap=kw.cap * 1.25)
    # 2 左右怎样错开
    L, xs, a, b = kw.ink_w, [], 0, 0
    for i, (r, w) in enumerate(zip(rs, ws)):
        if i == ki or s["align"] == "left":
            x = 0.
        elif s["align"] == "right":
            x = L - w.ink_w
        elif s["align"] in ("center", "flush") or w.ink_w > .86 * L:
            x = (L - w.ink_w) / 2
        elif i < ki:                                                           # 前面的靠左、后面的靠右，像楼梯
            x = (.05, .20)[a % 2] * L if w.ink_w < .7 * L else .04 * L
            a += 1
        else:
            x = L - w.ink_w - (.07, .20)[b % 2] * L
            b += 1
        xs.append(x + float(r.get("dx", 0)) * W)
    # 3 上下叠多紧
    g = [s["gap"] * min(min(ws[i].cap, ws[i + 1].cap), kw.cap / max(1., s["ratio"])) if "tiny" not in (rs[i]["role"], rs[i + 1]["role"]) else .85 * min(ws[i].cap, ws[i + 1].cap) for i in range(len(ws) - 1)]
    if style == "silk":                                                        # 细的叠在粗的上面才好看；粗的在上、细的在下，叠了会读不到，留一点空
        g = [.24 * ws[i + 1].cap if rs[i]["role"] == "key" and v < 0 else v for i, v in enumerate(g)]
    g = [v + sum(.75 * ws[j].cap for j in (i, i + 1) if rs[j].get("pill")) for i, v in enumerate(g)]                    # 胶囊框要多留一点
    ys = _stack(ws, xs, g)
    if "ys" in it:                                                             # 每一行自己多高（一行在头后面、一行在胸前）
        ys = [y * H + w.cap / 2 for y, w in zip(it["ys"], ws)]
    return rs, ws, xs, ys, style, s, ki, (min(xs), max(v + w.ink_w for v, w in zip(xs, ws)), min(v - w.cap for v, w in zip(ys, ws)), max(ys))


def block(it, W, H):
    """这一块字多宽、多高（占画面几成）。"""
    l, r, t, b = _lay(it, W, H)[-1]
    return (r - l) / W, (b - t) / H


def hero(it, W, H):
    """几行字排成紧紧一块，回传一个个摆好位置的词。at / on = 重点落地那一刻；ats = 每一行几秒落地。
    quad = 地面、屋顶、墙面的四个角（跟 plane 一样写）：整块字躺上去，跟着那个面走。"""
    if "quad" in it:
        yield from _lying(it, W, H)
        return
    rs, ws, xs, ys, style, s, ki, (l, rr, t, bt) = _lay(it, W, H)
    # 4 整块放哪里
    x, y = SPOT.get(it.get("place"), (.5 if s["align"] != "left" else .085, s["y"]))
    x, y = it.get("x", x), it.get("y", y)
    side = it.get("anchor") or ("l" if x < .3 else "r" if x > .7 else "c")
    ox = x * W - {"l": l, "c": (l + rr) / 2, "r": rr}[side]
    ox += max(0, .07 * W - (l + ox)) - max(0, rr + ox - .93 * W)               # 两边至少留 7%
    oy = 0 if "ys" in it else it["bottom"] * H - bt if "bottom" in it else it["top"] * H - t if "top" in it else y * H - (t + bt) / 2
    # 5 几时进来
    T, ink = float(it.get("at", 0)), it.get("ink", "#ffffff")
    lands = it.get("ats") or [T + (i - ki) * s["step"] for i in range(len(rs))]
    dark, one = hexbgr(ink).mean() < 128, solo(rs)
    neon = it.get("neon", s.get("bloom") and not dark)                         # 重点那一行会不会发光：光字预设会，其他写 "neon": "#颜色" 或 true
    for i, (r, w, x, y) in enumerate(zip(rs, ws, xs, ys)):
        key = r["role"] == "key"
        how = r.get("in") or (it.get("in", s["in"]) if key else it.get("in_small", s["in_small"]))
        a = max(0., lands[i] - LEAD.get(how, .06))
        f = r.get("fill") or (it.get("fill", s["fill"] if s["fill"] in ("tint", "neg") else "ink:" + s["tint"] if s["fill"] == "ink" else ink) if key or s.get("same") and r["role"] != "tiny" else ink)
        o = {k: v for k, v in it.items() if k in KEEP} | {k: v for k, v in r.items() if k in KEEP or k in ("count", "sec", "fmt")}
        if "to" in it:
            o["to"] = it["to"]
        bh = it.get("behind")
        if it.get("place") == "split" and i < ki and "ys" in it or bh and (bh is True or bh == "key" and key or bh == "small" and not key or isinstance(bh, list) and bh[i]):
            o["behind"] = True
        shine = r.get("neon", neon if key else None)
        shine = shine if isinstance(shine, str) else (s["tint"] if shine else None)
        for n, (dx, p, q) in enumerate(w.parts):
            thin = f == "neg" and one and not q.get("hot")                     # 一行里只有一个词反相，其他照旧白色
            yield {**({"t": p.text} if "count" not in r else {}), "font": q["font"], "wght": q["wght"], "it": q.get("it", False), "spacing": q.get("spacing", 0.), "hollow": q.get("hollow", 0.), "cap": p.cap / H,
                   "x": (x + ox + dx + p.ink_w / 2) / W, "y": (y + oy - p.cap / 2) / H, "at": a, "in": how, "out": it.get("out", "cut" if s["out"] == "glide" and "to" not in it else s["out"]), "zoom": s["zoom"] if key else 1 + (s["zoom"] - 1) * .5, "bob": s["bob"] * (1 if key else .6) * it.get("shake", 1.),
                   "fill": s["tint"] if q.get("dye") and "fill" not in r else (s["tint"] if q.get("hot") or not one else ink) if f == "tint" else ink if thin else f, "shadow": 0 if dark else s["shadow"], "halo": s["halo"] * (1 if key else .7) * (-1 if dark else 1), "push": it.get("push", .012),
                   "land": lands[i] if lands[i] > 0 else a, "kick": s["kick"] * it.get("shake", 1.) if key and not n else 0., "role": r["role"], "style": style,
                   **({"fill": "neg", "halo": 0, "shadow": .16} if it.get("_neg") and i >= it["_neg"] - 1 and "fill" not in r and not shine else {}),
                   **({"bloom": [shine, float(it.get("bloom", s.get("bloom", 1.)))], "fill": r.get("fill", shine)} if shine and (not one or q.get("hot")) else {}), **({"pill": [ink, False]} if r.get("pill") else {}),
                   "sfx": None if it.get("mute") or n else r.get("sfx", it.get("sfx", s["sfx"][0]) if key else s["sfx"][2] if r["role"] == "small" else None), "lead": None if it.get("mute") or n or not key else s["sfx"][1], **o}


def _lying(it, W, H):
    """整块字躺在一个面上：先平着排好，再照样搬到面上的坐标。fill_w = 字占那个面多宽。"""
    flat = {k: v for k, v in it.items() if k not in ("quad", "ratio", "track", "region", "ref", "u", "v", "fill_w", "place")} | {"x": .5, "y": .5}
    l, r, t, b = _lay(flat, W, H)[-1]
    k, ratio = float(it.get("fill_w", .84)) / (r - l), float(it.get("ratio", 1.))
    u, v = float(it.get("u", .5)), float(it.get("v", .5)) / ratio
    ws = [{**w, "u": u + (w["x"] - .5) * W * k, "v": v + (w["y"] - .5) * H * k, "w": _w(w["t"], w["font"], w["wght"], w["it"], w["spacing"], .92, False, w["hollow"], w["cap"] * H).ink_w * k, "thick": 0, "halo": 0, "bob": 0, "shadow": w["shadow"] * .8} for w in hero(flat, W, H)]
    yield {"type": "plane", "words": ws, "style": ws[0]["style"], **{a: it[a] for a in ("quad", "ratio", "track", "region", "ref", "to", "out", "behind", "hide", "_off") if a in it}}


def poster(it, W, H):
    """一整张电影海报，放片头或片尾，站着不动 3 秒以上。
    top = 顶上一行小字（左、中、右）；pre = 名字上面的斜体；title = 满版大名；post = 名字下面靠右的斜体；left = [小标, 句子, 句子]；right = [大数字, 小标]；foot = 最下面一行小字。"""
    zh = any(is_cjk(c) for c in str(it.get("title", "")))
    style, s = look({**it, "style": it.get("style", "poster")}, zh)
    ink, tint = it.get("ink", "#f7f1e4"), s["tint"]
    m, r_ = .085, it.get("right_edge", .915)
    a, still = float(it.get("at", 0)), it.get("still")
    base = {"push": 0, "shadow": s["shadow"], "style": style, "role": "tiny", "out": it.get("out", "fade"), **({"to": it["to"]} if "to" in it else {}), **{k: it[k] for k in ("stick", "track", "region", "ref", "_off") if k in it}}
    t = lambda d: 0. if still else a + d
    low = {"halo": it.get("halo", .40), "shadow": .30}                          # 下半部的小字压在画面上，后面要静一点
    tiny = lambda txt, x, y, anc, d, **k: {**base, "halo": .18, **s["tiny"], "t": txt, **({"cap": .0108, "spacing": .10} if any(map(is_cjk, txt)) else {"cap": .0072}), "x": x, "y": y, "anchor": anc, "fill": ink, "at": t(d), "in": "cut" if still else "fade", **k}
    line = lambda y, d, x1=r_: {**base, "type": "rule", "x": [m, x1], "y": y, "at": t(d), "sec": 0 if still else .7, "fill": ink, "op": .75}
    W_ = lambda x, f, **k: _w(x, f["font"], f["wght"], f.get("it", False), f["spacing"], .92, False, 0., **k)
    y0 = it.get("y_top", .088)
    top = it.get("top", [])
    for txt, (x, anc) in zip(top, [(m, "l"), (r_, "r")] if len(top) == 2 else [(m, "l"), ((m + r_) / 2, "c"), (r_, "r")]):
        if txt:
            yield tiny(txt, x, y0, anc, .15)
    if top:
        yield line(y0 + .0125, 0.)
    # 大名：满版宽；引子叠上去一点
    tl = [it["title"]] if isinstance(it["title"], str) else it["title"]
    wide = [Word(x, s["key"]["font"], s["key"]["wght"], s["key"].get("it", False), s["key"]["spacing"], width=(r_ - m) * W) for x in tl]
    c = min([s["cap"] * H] + [k.cap for k in wide])
    kw = [W_(x, s["key"], cap=c) for x in tl]
    y = it.get("y", y0 + .034)
    if it.get("pre"):
        p = W_(it["pre"], s["small"], cap=c / s["ratio"])
        yield {**base, **s["small"], "t": it["pre"], "cap": p.cap / H, "x": m + .004, "anchor": "l", "y": y + p.cap / 2 / H, "fill": it.get("pre_fill", tint), "at": t(.25), "in": "cut" if still else "up", "role": "small", "behind": bool(it.get("behind"))}
        y += (p.cap * (1.28 if zh else 1.05)) / H
    for i, w in enumerate(kw):
        full = w.ink_w > .7 * (r_ - m) * W or it.get("align") != "center"
        yield {**base, **s["key"], "t": tl[i], "cap": w.cap / H, "x": m if full else (m + r_) / 2, "anchor": "l" if full else "c", "y": y + w.cap / 2 / H, "halo": s["halo"],
               "fill": it.get("fill", tint), "at": t(.35 + i * .15), "in": "cut" if still else "mask", "role": "key", "land": t(.35) + (0 if still else .3), "kick": s["kick"] * it.get("shake", 1.) if i == 0 and not still else 0., "sfx": None if it.get("mute") or i else s["sfx"][0],
               "behind": bool(it.get("behind")), "hide": it.get("hide")}
        y += w.cap * (1.22 if zh else 1.16) / H
    if it.get("post"):
        yield {**base, **s["small"], "t": it["post"], "cap": c / s["ratio"] / H * .86, "x": r_ - .004, "anchor": "r", "y": y + c / s["ratio"] * .55 / H, "fill": it.get("post_fill", it.get("pre_fill", tint)), "at": t(.75), "in": "cut" if still else "up", "role": "small", "behind": bool(it.get("behind"))}
    # 下半：左边一句话，右边一个数字，一条线，一行小字。右下角是点赞那排按钮，所以只到 86%
    yb, xr = it.get("y_low", .668), min(r_, .86)
    left, right, foot = it.get("left", []), it.get("right", []), it.get("foot", [])
    if left:
        yield tiny(left[0], m, yb, "l", .9, **low)
        for i, x in enumerate(left[1:]):
            yield {**base, **s["small"], "t": x, "cap": .0150 if zh else .0135, "x": m, "anchor": "l", "y": yb + .0245 + i * .0245, "fill": ink, "at": t(1.0 + i * .12), "in": "cut" if still else "up", "role": "small", **low}
    if right:
        yield {**base, **s["key"], **({"count": right[0]} if isinstance(right[0], list) else {"t": str(right[0])}), "cap": .031, "x": xr, "anchor": "r", "y": yb + .019, "fill": ink, "at": t(1.1), "in": "cut" if still else "up", "role": "small", **low}
        if len(right) > 1:
            yield tiny(right[1], xr, yb + .0505, "r", 1.25, **low)
    if foot:
        yield line(yb + .0715, .8, xr)
        for txt, (x, anc) in zip(foot, [(m, "l"), (xr, "r")]):
            if txt:
                yield tiny(txt, x, yb + .0845, anc, 1.3, **low)


def talk(it, W, H):
    """讲到哪个词，画面中间就换成哪个词。words = [[第几秒, "词"], …]；一次一两个词，位置、大小永远一样。写 *词* 的上色、大一号；**这样** 只变粗。"""
    zh = any(is_cjk(c) for _, x in it["words"] for c in x)
    style, s = look({**it, "style": it.get("style", "talk")}, zh)
    silk = style == "silk"                                                     # 丝滑：细斜体，从左边横着滑进来，往右边滑走
    old = style == "cinema"                                                    # 老电影的字幕：黄色细斜体
    cap, ws = it.get("cap", .0145 if old else .0185 if not zh else .0205), it["words"]
    base = {"font": "play", "wght": 420, "it": not zh, "spacing": 0.} if old else {"font": "sans", "wght": it.get("wght", 400 if silk else 480), "it": silk and not zh, "spacing": -.045 if not zh else 0.}
    for i, (a, x) in enumerate(ws):
        key = bool(re.fullmatch(r"\*[^*].*[^*]\*", x))
        end = ws[i + 1][0] if i + 1 < len(ws) else it.get("to")
        row = Row({"t": x[1:-1] if key else x}, {**base, **({"wght": 800} if key else {})}, {"wght": 850}, cap=cap * (1.35 if key else 1.) * H)
        for dx, p, q in row.parts:
            yield {**q, "t": p.text, "cap": p.cap / H, "x": it.get("x", .5) + (dx + p.ink_w / 2 - row.ink_w / 2) / W, "y": it.get("y", .52), "at": max(0., a + it.get("at", 0) - (LEAD["slip"] if silk else 0)), "in": it.get("in", "slip" if silk else "cut"), "out": it.get("out", "slip" if silk else "cut"), "push": 0, "shadow": .32, "halo": .20,
                   "fill": it.get("fill", "#f6ec6a") if old else s["tint"] if key else it.get("ink", "#ffffff"), "role": "talk", "style": style, **({"to": end + it.get("at", 0) * (i + 1 < len(ws))} if end is not None else {}), **({"behind": True} if it.get("behind") else {}), **({"_off": it["_off"]} if "_off" in it else {})}


def talk_wide(it, W, H):
    """小字最宽那一句占画面多宽：量底色的时候照这个宽度，不要量到旁边去。"""
    zh = any(is_cjk(c) for _, x in it["words"] for c in x)
    base = {"font": "sans", "wght": 480, "spacing": 0. if zh else -.045}
    return max(Row({"t": x.strip("*")}, base, {"wght": 850}, cap=it.get("cap", .0205 if zh else .0185) * H).ink_w for _, x in it["words"] if x.strip("* ")) / W


def around(it, W, H):
    """跟着人讲：讲到哪个词，哪个细字就出现在头的左边、右边，轮流来，一点点躲在头发后面。words = [[第几秒, "词"], [第几秒, "词", "r"], …]；同一边的下一个词到了、或者新的一句开始，前一个就走。
    _l、_r = 头的左右边（画面几成），由 film.settle 量；没有人就照左右两边放。"""
    zh = any(is_cjk(c) for q in it["words"] for c in q[1])
    style, s = look({**it, "style": it.get("style", "invert")}, zh)
    f = {"font": s["small"]["font"], "wght": it.get("wght", 420 if not zh else 300), "spacing": -.04 if not zh else .02}
    L, R, ws, t0 = it.get("_l", .30), it.get("_r", .70), it["words"], it.get("at", 0)
    side, new, n = [], [], 0
    for i, q in enumerate(ws):                                                 # 停了超过 0.8 秒就是新的一句：从左边重新开始，不然会读成「built not」
        new.append(i > 0 and q[0] - ws[i - 1][0] > .8)
        n = 0 if new[i] else n
        side.append(q[2] if len(q) > 2 else "lr"[n % 2])
        n += 1
    word = lambda t, c: _w(t, f["font"], f["wght"], False, f["spacing"], .92, False, 0., c * H)
    want = it.get("cap", .034)
    fit = [want * min(1., max(.10, (L - .06 if d == "l" else .94 - R)) / .88 * W / word(q[1], want).ink_w) for q, d in zip(ws, side)]      # 最多一成躲在头后面，再长就缩小
    line = np.cumsum(new)
    for i, q in enumerate(ws):
        cap = max(.021, min(c for c, n in zip(fit, line) if n == line[i]))     # 同一句的词一样大；再小就读不到
        w = word(q[1], cap)
        k = w.ink_w / W / 2
        x = max(.06 + k, min(L / 2 + .03, L + .4 * k - k)) if side[i] == "l" else min(.94 - k, max((1 + R) / 2 - .03, R - .4 * k + k))
        end = next((ws[j][0] + t0 for j in range(i + 1, len(ws)) if side[j] == side[i] or new[j]), it.get("to"))
        yield {**f, "t": q[1], "cap": cap, "x": x, "y": it.get("y", .20), "at": max(0., q[0] + t0 - .04), "in": "up", "out": "cut", "push": 0, "shadow": .40, "halo": .14, "fill": it.get("ink", "#ffffff"), "role": "talk", "style": style,
               "behind": it.get("behind", "_l" in it), **({"to": end} if end is not None else {}), **({"_off": it["_off"]} if "_off" in it else {})}


def flank(it, W, H, person, hd, ims):
    """头的左右边在哪里、字放多高：放在额头那么高，太靠上就压低。"""
    y = float(it.get("y", min(.56, max(.145, (hd[1] + .34 * hd[2]) / H))))
    a, b = round((y - .02) * H), round((y + .02) * H)
    c = np.flatnonzero((person[a:b] > .5).any(0))
    if not len(c):
        return {"y": y}
    o = {"y": y, "_l": float(c[0]) / W, "_r": float(c[-1]) / W}
    g = [ground(ims, x, y, .2, .05) for x in (max(.12, o["_l"] / 2), min(.88, (1 + o["_r"]) / 2))]
    return {**o, **({"ink": "#15181d"} if min(v["lum"] for v in g) > 205 else {})}


LAYOUT = {"hero": hero, "poster": poster, "talk": talk, "around": around}


def more():
    """其他几个档案里的排版也放进同一张表：光字（glow_type）、卡片（cards）。"""
    import glow_type
    import zh_type
    LAYOUT.update({**glow_type.LAYOUT, **zh_type.LAYOUT})
    try:
        import cards
        LAYOUT.update(cards.LAYOUT)
    except ImportError:
        pass
    return LAYOUT


# ---------- 自己找空的地方、自己挑看得到的颜色 ----------
def calm(ims, bw, bh, want=(.5, .30), person=None, tag=None, far=.48, near=None):
    """画面哪里最空？ims = 这组字在的那段时间的几格。回传 (x, y)。x 只挑左、中、右，字才不会乱放。tag = 标注那一块 (左, 上, 右, 下)，不去撞它。
    near = 已经讲好放哪里（天空、上面……），只准上下挪这么多，避开屋顶。"""
    w, h = 108, 192
    cost = np.zeros((h, w), np.float32)
    for im in ims:
        b = cv.GaussianBlur(cv.cvtColor(cv.resize(im, (w, h), interpolation=cv.INTER_AREA), cv.COLOR_BGR2GRAY).astype(np.float32), (0, 0), .7)
        e = cv.magnitude(cv.Sobel(b, cv.CV_32F, 1, 0), cv.Sobel(b, cv.CV_32F, 0, 1)) / 8
        cost = np.maximum(cost, e / (e + 9))
    if person is not None:
        cost = cost + 3 * cv.resize(person, (w, h), interpolation=cv.INTER_AREA)
    k = (max(3, round(bw * w)) | 1, max(3, round(bh * h)) | 1)
    avg = lambda z: cv.blur(z, k, borderType=cv.BORDER_REPLICATE)
    c = .5 * avg(cost) + .5 * np.sqrt(avg(cost ** 2))
    best = None
    for x in [want[0]] if near else sorted({.5, .07 + bw / 2, .93 - bw / 2}, key=lambda v: abs(v - want[0])):
        for y in np.arange(.100 + bh / 2, LOW - bh / 2, .01) if not near else np.arange(max(.100 + bh / 2, want[1] - near), max(.101 + bh / 2, want[1] + near + .001), .01):
            v = c[min(h - 1, round(y * h)), min(w - 1, round(x * w))] + far * abs(y - want[1]) + (.045 if abs(x - want[0]) > .02 else 0)
            if tag and x - bw / 2 < tag[2] + .01 and x + bw / 2 > tag[0] and y - bh / 2 < tag[3] + .008 and y + bh / 2 > tag[1] - .008:
                v += .6
            if best is None or v < best[0]:
                best = v, x, float(y)
    return want if best is None else best[1:]


def ground(ims, x, y, bw, bh):
    """字底下那一块：平均颜色、多花（0–1）、最暗和最亮那一成多亮。"""
    H, W = ims[0].shape[:2]
    y0, y1, x0, x1 = round(max(0, y - bh / 2) * H), round(min(1, y + bh / 2) * H), round(max(0, x - bw / 2) * W), round(min(1, x + bw / 2) * W)
    z = [cv.resize(i[y0:max(y1, y0 + 8), x0:max(x1, x0 + 8)], (max(4, round(bw * 108)), max(4, round(bh * 192))), interpolation=cv.INTER_AREA) for i in ims]
    g = [cv.cvtColor(v, cv.COLOR_BGR2GRAY).astype(np.float32) for v in z]
    e = [cv.magnitude(cv.Sobel(v, cv.CV_32F, 1, 0), cv.Sobel(v, cv.CV_32F, 0, 1)) / 8 for v in g]
    c = np.mean([v.reshape(-1, 3).mean(0) for v in z], 0)
    return {"rgb": [round(float(v)) for v in c[::-1]], "busy": float(np.mean([np.sqrt(((v / (v + 9)) ** 2).mean()) for v in e])),
            "lum": float(np.mean([v.mean() for v in g])), "lo": float(np.percentile(np.stack(g), 10)), "hi": float(np.percentile(np.stack(g), 90))}


def _lab(rgb):
    return cv.cvtColor(np.float32([[[v / 255 for v in rgb[::-1]]]]), cv.COLOR_BGR2LAB)[0, 0]


def readable(c, o, ink="#ffffff"):
    """重点那一行的颜色跟底下太像就看不到：推亮一点或推深一点，色相不换。差得够远就不动它。要推很多才看得到，颜色已经变脏了，就跟旁边的字同一个颜色。"""
    rgb = [float(v) for v in hexbgr(c)[::-1]]
    a, b = _lab(rgb), _lab(o["rgb"])
    def ok(v):
        a = _lab(v)
        far = np.linalg.norm(a - b)
        return far >= 62 or far >= 46 and abs(a[0] - b[0]) >= 12
    if ok(rgb):
        return c
    for k in np.arange(.05, .36, .05):                                         # 往亮、往暗一起试，改得少的那边先到
        for to in ((255., 0.) if o["lum"] < 150 else (0., 255.)):
            q = [v + (to - v) * k * (1. if to else .8) for v in rgb]
            if ok(q):
                return "#%02x%02x%02x" % tuple(int(round(v)) for v in q)
    return ink


def _tuck(ws, xs, ys, W, H, person, hd):
    """这几行字放在头后面：最下面那行的底线放多高（像素）。一个字母一个字母算被头挡掉多少：挡得到（看得出在后面），又还认得出是什么字。
    怎样放都挡太多，就整块放到头上面。xs 是画面里的左边，ys 是底线。回传 (底线, 放得下吗)。"""
    top, end = min(y - w.cap for y, w in zip(ys, ws)), max(ys)
    m = np.pad(person, ((1, 0), (1, 0))).cumsum(0).cumsum(1)
    area = lambda x0, y0, x1, y1: float(m[y1, x1] - m[y0, x1] - m[y1, x0] + m[y0, x0]) / max(1, (x1 - x0) * (y1 - y0))
    c = lambda v, z: int(min(max(round(v), 0), z))
    zh = any(is_cjk(g) for w in ws for _, p, _ in w.parts for g in p.text)
    most, spare = .24 if zh else .56, None                                      # 方块字挡一半就认不出了
    for low in np.arange(hd[1] + .62 * hd[2], hd[1], -.02 * hd[2]):             # 从额头开始往上找
        if low - (end - top) < .10 * H:
            continue
        hidden, nums = [], [0.]
        for w, x, y in zip(ws, xs, ys):
            for dx, p, _ in w.parts:
                num = any(g.isdigit() for g in p.text)                         # 价钱、面积：每个数字都要一眼读对，只准碰到头发一点点
                for g, gx, gy in p.glyphs:
                    X, Y = x + dx + gx - p.pad, low - end + y + gy - p.base
                    hidden.append(area(c(X, W), c(Y, H), max(c(X, W) + 1, c(X + g.shape[1], W)), max(c(Y, H) + 1, c(Y + g.shape[0], H))))
                    if num:
                        nums.append(hidden[-1])
        if (0 if nums[1:] else .08) <= max(hidden) <= most and max(nums) <= .05 and np.mean(hidden) <= .30:
            if max(hidden) <= .75 * most and sum(v > .5 * most for v in hidden) <= max(1, .2 * len(hidden)):
                return low, True                                               # 只有一两个字母被头发咬到一角：一眼读得出
            spare = low if spare is None else spare                            # 读得出，但中间好几个字母都少一截：再往上找更好的，找不到才用它
    if spare is not None:
        return spare, True
    low = max(.10 * H + end - top, hd[1] - .012 * H)
    return low, low <= hd[1] + .01 * H


def behind(it, W, H, person, hd):
    """整块字都在头后面：回传 (这一块中心的 y, 缩到几成)。头上面的空位不够，就缩小一点再找；缩到六成还是没有位，回传 None = 放到头前面，不要藏到读不出来。"""
    for k in (1., .9, .8, .7, .6):
        rs, ws, xs, ys, _, _, ki, (l, r, t, b) = _lay({**it, "size": float(it.get("size", 1.)) * k}, W, H)
        low, ok = _tuck(ws, [x + W / 2 - (l + r) / 2 for x in xs], ys, W, H, person, hd)
        if ok:
            return float(low - (b - t) / 2) / H, k
    rs, ws, xs, ys, _, _, ki, (l, r, t, b) = _lay(it, W, H)
    return float(max(.10 * H + b - t, hd[1] + .02 * hd[2]) - (b - t) / 2) / H, None


def key_row(it, W, H):
    """重点那一行：第几行（从 0 算）、多宽、多高（画面几成）。"""
    rs, ws, *_, ki, _ = _lay(it, W, H)
    return ki, ws[ki].ink_w / W, ws[ki].cap / H


def split(it, W, H, person, hd):
    """重点前面那几行在头后面，重点在胸前：回传每一行中心的 y。太近、胸口太低，就全部放头上面。"""
    rs, ws, xs, ys, _, _, ki, (l, r, t, b) = _lay(it, W, H)
    if not ki:
        return None
    ox = W / 2 - (l + r) / 2
    up = _tuck(ws[:ki], [x + ox for x in xs[:ki]], ys[:ki], W, H, person, hd)[0] - ys[ki - 1]
    down = min(hd[1] + 1.42 * hd[2] + ws[ki].cap - ys[ki], LOW * H - ys[-1])       # 下巴下面一点；太低就往上收，收到贴下巴还是太低才放弃
    if down + ys[ki] - ws[ki].cap < hd[1] + 1.10 * hd[2]:
        return None
    return [(y - w.cap / 2 + (up if i < ki else down)) / H for i, (y, w) in enumerate(zip(ys, ws))]


def ready(p):
    """读剪辑单的时候：把整支片的字款、颜色填进每一组；on（第几拍）换成秒。"""
    beat = p["_beat"]
    for s in [*p["shots"], {"text": p.get("over", [])}]:
        for q in s.get("text", []):
            if q.get("type") not in LAYOUT:
                continue
            if q["type"] == "poster" and any(q.get(x) for x in ("left", "right", "foot")):
                s.setdefault("shade", [.60, 1.4, .55, .20])                    # 像电影海报：下面慢慢暗下去，小字才读得到
            q.setdefault("style", {"poster": "poster"}.get(q["type"]) or s.get("style") or p.get("style") or {"talk": "talk"}.get(q["type"], "air"))
            q["style"] = pick(q["style"])
            if p.get("tint"):
                q.setdefault("tint", p["tint"])
            if p.get("tint2"):
                q.setdefault("tint2", p["tint2"])
            if q["style"] == "mix" and ("furnish" in s or s.get("cam") and pathlib.Path(str(s.get("src", ""))).suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")):
                q.setdefault("stick", True)                                    # 拼字：字站在房间里，镜头走，字跟着变大
            if q.get("place") == "head":
                q.setdefault("behind", True)                                   # 放头后面，就要抠人
            q.setdefault("shake", 1. if "kick" in p else 0.)                   # 字出来，画面和字都不震。要震的那一组自己写 shake；整支都要震，最外层写 kick（旧片这样写就跟以前一样）
            if "on" in q:                                                      # 重点刚好踩在这一拍上
                q["at"] = q.pop("on") * beat
            if "ons" in q:
                q["ats"] = [x * beat for x in q.pop("ons")]


def landed(p):
    """这几种大字里的每一个词，全片第几秒落地：[(秒, 词的设定)]。抖动和音效都照这个。"""
    W, H = p.get("size", [1080, 1920])
    every = [(s["_t"], w) for s in p["shots"] for q in s.get("text", []) if q.get("type") in LAYOUT and "_off" not in q for w in LAYOUT[q["type"]](q, W, H)]
    every += [(o["_a"], w) for o in p.get("_over", []) for w in o["_items"] if w.get("style")]
    return [(a + x["land"], x) for a, w in every for x in w.get("words", [w]) if "land" in x]


def kicks(p):
    """画面要上下荡的那几下：[{"t": 全片第几秒, "power": 多重}]。预设一下都没有：参考片一支 65–89 秒只震 1–4 次，也不跟着字震。
    要震写在最外层 "shakes": [["镜头 id", 第几秒, 多重], …]，或者那一组字写 shake。旁边已经有 hit 就不再抖。"""
    k = float(p.get("kick", 1.))
    out = [(t, w["kick"] * k) for t, w in landed(p) if w.get("kick")]
    out += [(s["_t"] + float(q.get("at", 0)) + LEAD.get(q.get("in"), .06), float(q["kick"]) * k) for s in p["shots"] for q in s.get("text", []) if q.get("kick") and q.get("type") not in LAYOUT and "_off" not in q]
    for name, sec, *power in p.get("shakes", []):
        if name not in p["_ids"]:
            raise SystemExit(f"shakes 里的镜头「{name}」找不到。照镜头的 id 写，例如 [\"名字\", 0.5, 0.35]")
        out.append((p["_ids"][name]["_t"] + float(sec), float(power[0]) if power else .35))
    return [{"t": round(t, 4), "power": round(x, 4)} for t, x in out if x and not any(abs(h["t"] - t) < .3 for h in p["_hits"])]


def bounce(q):
    """落地以后上下弹：先往下，再往上小小一下，0.7 秒停。最大那一下是 1。照参考片量的。"""
    return 0. if q < 0 or q > 1.3 else math.exp(-q / .34) * math.sin(2 * math.pi * q / .64) / .653
