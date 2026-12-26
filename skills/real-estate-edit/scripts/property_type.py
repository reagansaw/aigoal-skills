"""房产短片的字。一个词先排成字形，再贴到画面上：平着贴、斜着贴、贴在地面或墙面都用同一个 draw()。
画面都是 OpenCV 的 BGR uint8，遮罩是 0–1 的 float32。没有网络，不改原档。
字体放 assets/fonts/（OFL 授权，可随片使用，每一款是什么看那里的 FONTS.md）。整支片的字怎样配，看 type_styles.py。"""
import functools
import math
import os
import pathlib
import sys

import cv2 as cv
import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from property_v2 import ink  # noqa: E402

FONT_DIRS = [pathlib.Path(p).expanduser() for p in [
    *os.getenv("REAL_ESTATE_FONTS", "").split(os.pathsep), pathlib.Path(__file__).resolve().parents[1] / "assets/fonts",
    "~/Library/Fonts", "/Library/Fonts", "/System/Library/Fonts", "/System/Library/Fonts/Supplemental",
    "C:/Windows/Fonts", "~/AppData/Local/Microsoft/Windows/Fonts", "/usr/share/fonts", "~/.fonts"] if str(p)]
# 角色 → 候选字体（文件名, ttc 里第几个[, 粗细]）。写了粗细的先挑最接近的，其他照次序，前面的找不到就用后面的。
FACES = {
    "sans": [("Inter.ttf", 0)], "geo": [("Montserrat.ttf", 0)], "geo_it": [("Montserrat-Italic.ttf", 0)],                       # 最细到最粗都有：留白、换体、口播；细重
    "play": [("RESerif.ttf", 0)], "play_it": [("RESerif-Italic.ttf", 0)],                                                       # 粗细对比大的衬线，斜的那款最优雅
    "book": [("EBGaramond.ttf", 0, 400), ("EBGaramond-Bold.ttf", 0, 700)], "narrow": [("Oswald.ttf", 0), ("Anton.ttf", 0)],     # 海报；窄高的细字
    "zh_sans": [("NotoSansSC-100.woff2", 0, 100), ("NotoSansSC-300.woff2", 0, 300), ("NotoSansSC-500.woff2", 0, 500), ("NotoSansSC-900.woff2", 0, 900)],
    "zh_play": [("NotoSerifSC-300.woff2", 0, 300), ("NotoSerifSC-900.woff2", 0, 900)],
    "round": [("Outfit.ttf", 0)],                      # 圆几何：最粗做主词，最细做小字
    "cond": [("Anton.ttf", 0), ("Impact.ttf", 0)],     # 窄高：天空大字、左右对照、地名
    "serif": [("InstrumentSerif-Italic.ttf", 0)],      # 衬线斜体：地名、气质词
    "didone": [("Fraunces.ttf", 0)],                   # 粗细对比大的衬线：价钱、数字
    "zh_round": [("DouyinSansBold.ttf", 0)], "zh_cond": [("DouyinSansBold.ttf", 0)],
    "zh_serif": [("NotoSerifSC-Black.otf", 0), ("SourceHanSerifSC-Heavy.otf", 0), ("Songti.ttc", 0), ("simsunb.ttf", 0), ("SmileySans-Oblique.ttf", 0)],
    "zh_didone": [("Songti.ttc", 0), ("NotoSerifSC-Black.otf", 0), ("SmileySans-Oblique.ttf", 0)],
    "zh_smile": [("SmileySans-Oblique.ttf", 0)], "smile": [("SmileySans-Oblique.ttf", 0)],
    "script": [("SnellRoundhand.ttc", 0), ("segoesc.ttf", 0), ("RESerif-Italic.ttf", 0)],                                       # 手写体用电脑自带的，一支片最多一个词
    "zh_thin": [("Hiragino Sans GB.ttc", 0), ("PingFang.ttc", 0), ("msyhl.ttc", 0), ("NotoSansSC-Light.otf", 0), ("STHeiti Light.ttc", 0), ("DouyinSansBold.ttf", 0)],
}
FACES |= {"zh_geo": FACES["zh_sans"], "zh_narrow": FACES["zh_sans"], "zh_book": FACES["zh_play"], "zh_script": FACES["zh_smile"]}
WHITE = "#ffffff"
if hasattr(sys.stdout, "reconfigure"):                     # Windows 的黑窗口印中文和 ✓ 不会死掉
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def imread(p, flag=1):
    """中文档名也读得到（Windows 的 cv2.imread 读不到）。读不到回 None。"""
    try:
        return cv.imdecode(np.fromfile(str(p), np.uint8), flag)
    except (OSError, cv.error):
        return None


def imwrite(p, im, q=90):
    e = pathlib.Path(p).suffix.lower() or ".jpg"
    cv.imencode(e, im, [1, q] if e in (".jpg", ".jpeg") else [])[1].tofile(str(p))


def _find(name):
    for d in FONT_DIRS:
        p = d / name
        if p.is_file():
            return str(p)


def is_cjk(ch):
    o = ord(ch)
    return 0x2E80 <= o <= 0x9FFF or 0xF900 <= o <= 0xFAFF or 0xFF00 <= o <= 0xFFEF or 0x3000 <= o <= 0x303F


def has_ink(ch):
    """这个字符会不会画出东西（空格不会）。"""
    f = face("round", is_cjk(ch), 700, 100)
    l, t, r, b = f.getbbox(ch, anchor="ls")
    return r > l and b > t


@functools.lru_cache(maxsize=256)
def face(role, cjk, wght, px):
    if cjk:
        role = "zh_thin" if wght < 500 and role in ("round", "cond") else "zh_" + role if "zh_" + role in FACES else "zh_round"
    for name, i, *_ in sorted(FACES.get(role) or [(role, 0)], key=lambda x: abs(x[2] - wght) if len(x) > 2 else 0):                   # 不在上面那张表 = 自己的字体档（品牌字体）
        p = name if pathlib.Path(name).is_file() else _find(name)
        if not p:
            continue
        try:
            f = ImageFont.truetype(p, px, index=i)
        except OSError:                                              # 只在云端、还没下载的档，或者太旧的 Pillow 读不到 woff2：换下一个
            continue
        try:
            want = {"weight": wght, "optical size": 144, "softness": 0, "wonky": 0, "width": 100}
            ax = f.get_variation_axes()
            f.set_variation_by_axes([min(max(want.get((a["name"].decode() if isinstance(a["name"], bytes) else a["name"]).lower(), a["default"]), a["minimum"]), a["maximum"]) for a in ax])
        except (OSError, AttributeError, KeyError):
            pass
        return f
    raise FileNotFoundError(f"找不到字体：{role}（{FACES.get(role)}）。把字体放进 assets/fonts/，或写完整的档案位置")


class Word:
    """一行字。width = 占画面宽多少像素；cap = 大写字母（或汉字）有多高；px = 直接给字号。三选一。
    it = 斜体：那款字有真的斜体就用真的，没有就推斜 11 度。hollow = 空心，写线有多粗（字号的几分之几，0.02 左右）；写负数就是实心、胖一圈（刚好盖满同样粗的空心字，中间不会有一条缝）。
    part = (从, 到)：只留这个词左右哪一截（0–1），用来做一半实心、一半空心。"""

    def __init__(self, text, font="round", wght=900, it=False, track=0., width=None, cap=None, px=None, zh=.92, tab=False, hollow=0., part=None, room=0.):
        if it is True and font + "_it" in FACES and not any(map(is_cjk, text)):
            font, it = font + "_it", 0
        self.text, self.slant = text, math.tan(math.radians(11)) if it is True else math.tan(math.radians(it or 0))
        self.hollow = hollow
        if px is None:
            w, _, _, c = self._shape(text, font, wght, 200, track, zh, tab)[1:5]
            px = 200 * (width / w if width else cap / c)
        px = max(8, round(px))
        g, w, asc, desc, c = self._shape(text, font, wght, px, track, zh, tab, hollow)
        self.pad = p = max(4, round(px * (.10 + room)))          # room：四边多留几个字号，字母自己滑进来才不会被切掉
        self.px, self.cap, self.base = px, c, p + asc
        self.w, self.h = math.ceil(w) + 2 * p, asc + desc + 2 * p
        if part:                                                 # 只留左右哪一截：切口是直的一刀
            a, b = part[0] * w, part[1] * w
            g = [(m * ((np.arange(m.shape[1]) + x >= a) & (np.arange(m.shape[1]) + x < b)).astype(np.float32), x, y) for m, x, y in g]
        self.glyphs = [(m, x + p, y + p + asc) for m, x, y in g]
        self.full = self.alpha([(1, 0, 0, 1)] * len(self.glyphs))
        self.ink_w = w

    @staticmethod
    def _shape(text, font, wght, px, track, zh, tab, hollow=0.):
        out, x, asc, desc, cap = [], 0., 1, 1, 0
        prev = ""
        for ch in text:
            cj = is_cjk(ch)
            f = face(font, cj, wght, max(8, round(px * (zh if cj else 1))))
            adv = f.getlength(prev + ch) - f.getlength(prev) if prev and is_cjk(prev) == cj and not tab else f.getlength(ch)
            if tab and ch.isdigit():
                full = max(f.getlength(d) for d in "0123456789")
                off, adv = (full - f.getlength(ch)) / 2, full
            else:
                off = 0
            l, t, r, b = f.getbbox(ch, anchor="ls")
            if r > l and b > t:
                k = max(1, round(abs(hollow) * px)) if hollow else 0  # 空心：外面那一圈描边，减掉里面
                im = [Image.new("L", (r - l + 2 + 2 * k, b - t + 2 + 2 * k), 0) for _ in range(2 if k else 1)]
                ImageDraw.Draw(im[0]).text((1 + k - l, 1 + k - t), ch, fill=255, font=f, anchor="ls")
                m = np.asarray(im[0], np.float32) / 255
                if k:
                    ImageDraw.Draw(im[1]).text((1 + k - l, 1 + k - t), ch, fill=255, font=f, anchor="ls", stroke_width=k)
                    m = np.clip(np.asarray(im[1], np.float32) / 255 - (m if hollow > 0 else 0), 0, 1)
                out.append((m, round(x + off) + l - 1 - k, t - 1 - k))
                asc, desc = max(asc, -t + 2), max(desc, b + 2)
            cap = max(cap, -f.getbbox("国" if cj else "H", anchor="ls")[1])
            x += adv + track * px
            prev = ch
        return out, max(1, x - track * px), asc, desc, cap

    def alpha(self, state):
        """state：每个字母一组 (透明度, 横移em, 直移em, 大小)。给好几组就平均起来，变成会糊的动作。"""
        if state and isinstance(state[0], list):
            return np.mean([self.alpha(s) for s in state], 0)
        a = np.zeros((self.h, self.w), np.float32)
        for (m, x, y), (op, dx, dy, sc) in zip(self.glyphs, state):
            if op <= .004 or sc <= .02:
                continue
            if abs(sc - 1) > .004:
                h, w = m.shape
                m = cv.resize(m, (max(1, round(w * sc)), max(1, round(h * sc))), interpolation=cv.INTER_LINEAR)
                x, y = x + (w - m.shape[1]) / 2, y + (h - m.shape[0]) / 2
            x, y = round(x + dx * self.px), round(y + dy * self.px)
            l, t, r, b = max(x, 0), max(y, 0), min(x + m.shape[1], self.w), min(y + m.shape[0], self.h)
            if r > l and b > t:
                q = a[t:b, l:r]
                np.maximum(q, m[t - y:b - y, l - x:r - x] * op, out=q)
        return a


def hexbgr(c):
    return np.array(list(bytes.fromhex(c.lstrip("#")))[::-1], np.float32) if isinstance(c, str) else np.array(c[::-1], np.float32)


def _local_fill(word, fill):
    h, w = word.h, word.w
    if fill[0] == "grad":
        c = np.stack([hexbgr(x) for x in fill[1:]])
        u = np.clip((np.linspace(0, 1, h)[:, None] * .75 + np.linspace(0, 1, w)[None] * .25 - .12) / .76, 0, 1) * (len(c) - 1)
        return np.stack([np.interp(u, np.arange(len(c)), c[:, k]) for k in range(3)], -1).astype(np.float32)
    if fill[0] == "tex":                                 # 拿画面里的一块当字的花纹（树、水、砖）
        t = fill[1]
        s = max(w / t.shape[1], h / t.shape[0])
        t = cv.resize(t, None, fx=s, fy=s, interpolation=cv.INTER_AREA if s < 1 else cv.INTER_LINEAR)[:h, :w].astype(np.float32)
        return np.clip((t - 110) * 1.25 + (fill[2] if len(fill) > 2 else 118), 0, 255)


def draw(frame, word, M, fill=("solid", WHITE), *, state=None, op=1., person=None, keep=None, thick=0, side=None, shadow=.35, glow=None, wipe=None, lift=None, sheen=None, soft=0., offset=0, under=None):
    """把一个词画上去（直接改 frame）。
    M：字的像素 → 画面像素的 3×3；给一串 M 就平均成动态模糊。person：人的遮罩，字躲到人后面。keep：只在这块遮罩里画（天空，字躲到楼后面）。
    thick：字的厚度（像素，向下）。glow：(颜色, 强度)。wipe：0–1 从左揭开。lift：0–1 从自己脚下升上来（下面的看不到）。sheen：0–1 一道光扫过。
    under：颜色跟着画面走的字，要看哪一张画面（先描了边的字，要看描边以前的）。"""
    if op <= .004:
        return frame
    Ms = [np.asarray(m, np.float64) for m in (M if isinstance(M, (list, tuple)) else [M])]
    A = word.full if state is None else word.alpha(state)
    if wipe is not None:
        A = A * np.clip((wipe * (word.w + .3 * word.h) - np.arange(word.w)) / (.3 * word.h), 0, 1)[None].astype(np.float32)
    if lift is not None and lift < 1:
        k = round((1 - max(0., lift)) * word.h)
        A = np.concatenate([np.zeros((k, word.w), np.float32), A[:word.h - k]]) if k else A
    box = np.array([[[0, 0]], [[word.w, 0]], [[word.w, word.h]], [[0, word.h]]], np.float64)
    pts = np.concatenate([cv.perspectiveTransform(box, m)[:, 0] for m in Ms])
    H, W = frame.shape[:2]
    if not np.isfinite(pts).all() or np.abs(pts).max() > 60000:
        return frame
    e = math.ceil(max(thick, 6 if shadow else 0, (word.px * .5 if glow else 0), word.px * .12 if shadow else 0) + soft * 3 + 3)
    x0, y0 = np.maximum(np.floor(pts.min(0)).astype(int) - e, 0)
    x1, y1 = np.minimum(np.ceil(pts.max(0)).astype(int) + e, [W, H])
    if x1 - x0 < 2 or y1 - y0 < 2:
        return frame
    T = np.array([[1, 0, -x0], [0, 1, -y0], [0, 0, 1]], np.float64)
    size = (int(x1 - x0), int(y1 - y0))
    a = np.zeros(size[::-1], np.float32)
    for m in Ms:
        a += cv.warpPerspective(A, T @ m, size, flags=cv.INTER_LINEAR)
    a /= len(Ms)
    if soft > .3:
        a = cv.GaussianBlur(a, (0, 0), soft)
    roi = frame[y0:y1, x0:x1].astype(np.float32)
    vis = np.ones_like(a)
    if person is not None:
        vis = vis * (1 - person[y0:y1, x0:x1])
    if keep is not None:
        vis = vis * keep[y0:y1, x0:x1]
    if shadow:
        r = max(2., word.px * .035)
        s = cv.GaussianBlur(np.roll(a, (round(r * .8) + thick, 0), (0, 1)), (0, 0), r) * shadow * op * vis
        roi *= (1 - s)[..., None]
    if glow:
        c, g = hexbgr(glow[0]), 0
        for r, k in ((word.px * .05, .75), (word.px * .16, .55)):
            g = g + cv.GaussianBlur(a, (0, 0), max(1.5, r)) * k
        g = np.clip(g * glow[1] * op, 0, 1)[..., None] * vis[..., None]
        roi += (255 - roi) * (c / 255) * g
    if fill[0] == "solid":
        F = hexbgr(fill[1])
    elif fill[0] == "neg":                               # 反相：底下的颜色整个反过来，亮的地方字变深、暗的地方字变亮。中灰反了还是灰，看不到，所以推开到差 95 以上
        b = cv.GaussianBlur(frame[y0:y1, x0:x1], (0, 0), max(1., word.px * .012)).astype(np.float32)
        far = cv.GaussianBlur(cv.resize(b.mean(-1), None, fx=.25, fy=.25, interpolation=cv.INTER_AREA), (0, 0), max(1., word.px * .03))
        up = np.tanh((127 - cv.resize(far, (b.shape[1], b.shape[0]), interpolation=cv.INTER_LINEAR)) / 10)[..., None]
        d = (255 - 2 * b).mean(-1, keepdims=True)
        F = np.clip(255 - b + up * np.maximum(0, 95 - np.sign(up) * d), 0, 255)
    elif fill[0] == "map":                               # 颜色从底下的画面来：亮暗映射到一条色带
        F = ink((frame if under is None else under)[y0:y1, x0:x1], fill[1], offset).astype(np.float32)
        if len(fill) > 2:                                # 再往一个颜色靠，画面太花时更好读
            F += (hexbgr(fill[2]) - F) * .45
    else:
        F = cv.warpPerspective(_local_fill(word, fill), T @ Ms[-1], size, flags=cv.INTER_LINEAR, borderMode=cv.BORDER_REPLICATE)
    if sheen is not None:
        X = np.arange(word.w)[None] + np.arange(word.h)[:, None] * .55
        band = np.exp(-(((X - (sheen * 1.5 - .2) * (word.w + word.h * .55)) / (word.h * .22)) ** 2)).astype(np.float32)
        b = cv.warpPerspective(band, T @ Ms[-1], size, flags=cv.INTER_LINEAR)[..., None]
        F = F + (255 - F) * b * .85
    if thick:
        d = hexbgr(side) if side else (F * .42 if F.ndim == 3 else F * .42)
        k = a.copy()
        for i in range(1, thick + 1):
            np.maximum(k[i:], a[:-i], out=k[i:])
        ka = (k * op * vis)[..., None]
        roi += (d - roi) * ka
    al = (a * op * vis)[..., None]
    roi += (F - roi) * al
    frame[y0:y1, x0:x1] = np.clip(roi, 0, 255).astype(np.uint8)
    return frame


def lamp(c, ev):
    """灯亮过头是什么颜色：像相机曝光加 ev 级。红会变橙、再变黄，不会变粉红；蓝会变浅青。"""
    v = (np.maximum(hexbgr(c)[::-1], 10) / 255.) ** 2.2 * 2. ** ev
    over = np.maximum(v - 1, 0).sum()                            # 爆掉的那一份漏到旁边的颜色
    v = np.clip(v + over * np.array([.05, .10, .035]), 0, 1) ** (1 / 2.2)
    return "#%02x%02x%02x" % tuple(int(round(x * 255)) for x in v)


def bloom(frame, word, M, colour, power=1., *, state=None, person=None, keep=None, streak=0.):
    """字会发光：贴着字一圈亮的，再散开一大片，把旁边的墙和天空也染到一点点颜色。power 1 = 平时，2.5 以上 = 刚点亮那一下。
    person：字在人后面，人身上只沾到一点光。streak：0–1，点亮那一下左右拉出去的一条光。"""
    if power <= .02:
        return frame
    H, W = frame.shape[:2]
    z = 6
    w, h = W // z, H // z
    S_ = np.diag([1 / z, 1 / z, 1.])
    A, Ms = word.full if state is None else word.alpha(state), M if isinstance(M, (list, tuple)) else [M]
    Ms = Ms[::max(1, len(Ms) // 4)]
    k = float(np.sqrt(abs(np.linalg.det(np.asarray(Ms[0], np.float64)[:2, :2]))))
    if k < z:                                                    # 缩这么多会漏掉细的笔画，先糊一下再缩
        A = cv.GaussianBlur(A, (0, 0), max(.6, z / max(.2, k) * .35))
    a = sum(cv.warpPerspective(A, S_ @ np.asarray(m, np.float64), (w, h), flags=cv.INTER_LINEAR) for m in Ms) / len(Ms)
    if a.max() < .01:
        return frame
    near, mid, far = (cv.GaussianBlur(a, (0, 0), W / z * r) for r in (.010, .034, .105))
    g = near * .80 + mid * .85 + far * .95
    if streak:
        g = g + cv.GaussianBlur(cv.GaussianBlur(a, (0, 0), 1.2), (0, 0), sigmaX=W / z * .16, sigmaY=.8) * 1.6 * streak
    c, hot = hexbgr(colour) / 255, hexbgr(lamp(colour, 1.1)) / 255
    k = np.clip(near * .8 * power / 2.4, 0, 1)[..., None]        # 贴着字的那一圈最亮，颜色跟着往上走
    L = np.clip(g[..., None] * power * .46, 0, 1.2) * (c + (hot - c) * k)
    tint = np.clip((mid * .8 + far) * power * .30, 0, .55)[..., None] * (1 - c / max(.01, float(c.max())))        # 白墙再加光也看不出，要减掉别的颜色才会染到
    L, tint = (cv.resize(v, (W, H), interpolation=cv.INTER_LINEAR) for v in (L, tint))
    if person is not None:
        v = (1 - .72 * person)[..., None]
        L, tint = L * v, tint * v
    if keep is not None:
        v = (.35 + .65 * keep)[..., None]
        L, tint = L * v, tint * v
    f = frame.astype(np.float32) * (1 - tint)
    frame[:] = np.clip(255 - (255 - f) * (1 - np.clip(L, 0, 1)) + .5, 0, 255).astype(np.uint8)
    return frame


def tip(word, p):
    """字往后倒下去：底边不动，上面越走越远。p 0 = 站着，1 = 躺平。回传一个 3×3，乘在字自己的坐标上。"""
    a = clamp(p) * math.pi / 2
    y0, h = float(word.base), max(1., float(word.cap))
    cx = word.pad + word.ink_w / 2
    d = 2.2 * h                                                  # 眼睛离字多远
    P = np.array([[1, 0, 0], [0, math.cos(a), 0], [0, -math.sin(a) / d, 1]], np.float64)
    return T2(cx, y0) @ P @ T2(-cx, -y0)


def hush(frame, parts, wide=.10):
    """一组字后面一大片很软的暗：看不出边，只觉得那里静一点，细字才读得到。要在画字以前先做，不然会把旁边的字弄灰。
    parts = [(字, 3×3, 多暗), …]，多暗写负数就是变亮（给深色字用）。"""
    H, W = frame.shape[:2]
    w, h = W // 8, H // 8
    S = np.diag([1 / 8, 1 / 8, 1.])
    dark, light = np.zeros((h, w), np.float32), np.zeros((h, w), np.float32)
    for word, M, v in parts:
        if abs(v) < .004:
            continue
        a = cv.warpPerspective(word.full, S @ np.asarray(M, np.float64), (w, h), flags=cv.INTER_AREA)
        k = max(3, round(word.cap / 8 * .9)) | 1                     # 先把字的位置涂成一片，再糊得很开
        a = np.clip(cv.dilate(a, np.ones((k, k), np.uint8)) * 5, 0, 1) * abs(v)
        np.maximum(dark if v > 0 else light, a, out=dark if v > 0 else light)
    for m, to in ((dark, 0), (light, 255)):
        if m.max() < .004:
            continue
        m = cv.GaussianBlur(m, (0, 0), w * wide)
        r, c = np.flatnonzero(m.max(1) > .003), np.flatnonzero(m.max(0) > .003)
        if not len(r) or not len(c):                                 # 字很小、很淡，糊开以后等于没有
            continue
        y0, y1, x0, x1 = r[0] * 8, min(H, (r[-1] + 1) * 8), c[0] * 8, min(W, (c[-1] + 1) * 8)
        m = cv.resize(m, (W, H), interpolation=cv.INTER_CUBIC)[y0:y1, x0:x1, None].clip(0, 1)
        q = frame[y0:y1, x0:x1].astype(np.float32)
        frame[y0:y1, x0:x1] = np.clip(q + (to - q) * m + .5, 0, 255).astype(np.uint8)
    return frame


# ---------- 位置 ----------
def T2(x, y):
    return np.array([[1, 0, x], [0, 1, y], [0, 0, 1]], np.float64)


def place(word, x, y, *, anchor="c", scale=1., rot=0.):
    """平着贴。(x, y) 是大写字母那一块的中心（anchor=c）、左边（l）或右边（r）。"""
    ax = {"c": word.pad + word.ink_w / 2, "l": word.pad, "r": word.pad + word.ink_w}[anchor]
    ay = word.base - word.cap / 2
    c, s = math.cos(math.radians(rot)) * scale, math.sin(math.radians(rot)) * scale
    sh = np.array([[1, -word.slant, word.slant * ay], [0, 1, 0], [0, 0, 1]], np.float64)
    return T2(x, y) @ np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]], np.float64) @ T2(-ax, -ay) @ sh


def plane(quad, ratio=1.):
    """真实世界里一块长方形（一块地砖、一段墙）在画面上的四个角：左上、右上、右下、左下。ratio = 它真正的宽 ÷ 高。
    回传「面上的坐标 → 画面」：面上宽 1，高 1/ratio。"""
    src = np.array([[0, 0], [1, 0], [1, 1 / ratio], [0, 1 / ratio]], np.float32)
    return cv.getPerspectiveTransform(src, np.asarray(quad, np.float32))


def on_plane(word, P, u, v, w, *, rot=0., scale=1.):
    """把词放到面上：中心在 (u, v)，宽 w（面宽 = 1）。远小近大由面自己算。"""
    k = w / word.ink_w
    return P @ T2(u, v) @ np.diag([k, k, 1]) @ place(word, 0, 0, scale=scale, rot=rot)


# ---------- 时间 ----------
clamp = lambda p: 0. if p < 0 else 1. if p > 1 else p
out3 = lambda p: 1 - (1 - clamp(p)) ** 3
in3 = lambda p: clamp(p) ** 3
out5 = lambda p: 1 - (1 - clamp(p)) ** 5
smooth = lambda p: clamp(p) ** 2 * (3 - 2 * clamp(p))


def back(p, s=1.5):
    p = clamp(p) - 1
    return 1 + p * p * ((s + 1) * p + s)


def spoken(t, when):
    """讲到哪个字，哪个字才出来：when = 每个字母几秒出现。整行位置一早排好，不会跳。"""
    return [(clamp((t - w) / .07), 0, (1 - out3((t - w) / .13)) * .16, 1) for w in when]


def letters(t, n, how="drop", gap=.045, dur=.16):
    """一个字母接一个字母进来。t = 这个词出现了几秒。"""
    o = []
    for i in range(n):
        p = (t - i * gap) / dur
        q = out3(p)
        o.append({"drop": (clamp(p * 2), 0, -(1 - q) * .55, 1), "rise": (clamp(p * 2), 0, (1 - q) * .4, 1),
                  "pop": (clamp(p * 3), 0, 0, .45 + .55 * back(p)), "type": (1. if p > 0 else 0., 0, 0, 1),
                  "ghosts": (0. if p <= 0 else .40 if t - i * gap < .058 else 1., 0, -.10 * (1 - q), 1 + .12 * (1 - q))}[how])          # 一个字一个字来：先半透明一格多，再变实
    return o


# 丝滑：横、直（从哪一边来）、多远（字号的几倍）、多快站稳（秒）、头一个字母和最后一个差几秒
GLIDE = {"glide": (0, 1, .66, .070, .07), "sink": (0, -1, .66, .070, .07), "slip": (-1, 0, 2.3, .038, .02)}


def glide(n, q, r, how=None, bye=None, spread=None, late=None):
    """照参考片逐格量的：一出现就在动，每一格走剩下的四成，0.25 秒慢慢停，没有回弹；字母左到右差一两格。走的时候接着往同一边加速，3 格不见，右边的字母先走。
    q = 出来几秒，r = 还有几秒走。glide 从下面滑上来，sink 从上面滑下来，slip 从左边横着滑进来。spread = 字母左到右一共差几秒（一个字母一个字母念的，像 C-T-C，就写长一点）。late = 每个字母自己晚几秒（一个词一个词跟着讲，看 said）。"""
    a, b, o = GLIDE.get(how), GLIDE.get(bye), []
    for i in range(n):
        u, op, dx, dy = i / max(1, n - 1), 1., 0., 0.
        if a:
            e = q - (late[i] if late else (a[4] if spread is None else spread) * u)
            p, v = a[2] * math.exp(-max(0., e) / a[3]), clamp((e + .03) / (.07 if a[0] else .10))
            op, dx, dy = v * v * (3 - 2 * v), a[0] * p, a[1] * p
        if b:
            p = clamp(1 - (r - .045 * u) / .13)
            op, dx, dy = op * (1 - p ** 1.6), dx - b[0] * 1.3 * p ** 2.2, dy - b[1] * .55 * p ** 2.2
        o.append((op, dx, dy, 1.))
    return o


def said(text, says, step=.07):
    """says = 每个词几秒后才讲到：同一个词的字母一起来（左到右差 step 秒），下一个词等讲到才来。"""
    out = []
    for k, x in enumerate(text.split()):
        out += [says[min(k, len(says) - 1)] + step * i / max(1, len(x) - 1) for i in range(len(x))]
    return out


def count(p, a, b, fmt="{:,}"):
    """数字慢—快—慢地跑到 b。"""
    q = clamp(p)
    q = q * q * q * (q * (6 * q - 15) + 10)
    v = a + (b - a) * q
    return fmt.format(round(v) if isinstance(b, int) else v)


def sky(frame, step=4):
    """粗分出天空（1 = 天空）。字只画在天空里，看起来就在楼后面。先看一格对不对再用。
    楼 = 边缘锐利、又从地面连上来的那一片；云的边是软的、横的，又没连到地面，不算。贴着楼边的地方用颜色分，边才干净。"""
    def E(n):
        return cv.getStructuringElement(cv.MORPH_ELLIPSE, (n, n))
    s = cv.resize(frame, None, fx=1 / step, fy=1 / step, interpolation=cv.INTER_AREA)
    h, w = s.shape[:2]

    def fill(im, lo, fixed=0):                                   # 从最上面一路连下来
        m = np.zeros((h + 2, w + 2), np.uint8)
        for x in range(0, w, 4):
            if not m[1, x + 1] and (not fixed or im[0, x]):
                cv.floodFill(im, m, (x, 0), 0, lo, lo, 4 | cv.FLOODFILL_MASK_ONLY | fixed | (255 << 8))
        return m[1:-1, 1:-1]

    def ground(b, at):                                           # 只留碰得到地面的
        _, lab = cv.connectedComponents(b)
        ids = np.unique(lab[int(h * at):])
        return np.isin(lab, ids[ids > 0]).astype(np.uint8)
    # 1 颜色慢慢变的地方
    near = cv.morphologyEx(fill(cv.GaussianBlur(s, (0, 0), 1.0), (3, 3, 3)), cv.MORPH_CLOSE, E(5))
    # 2 锐利的边连成一片，而且碰到地面的才是楼
    y = cv.cvtColor(s, cv.COLOR_BGR2GRAY).astype(np.float32)
    e = np.abs(y - cv.GaussianBlur(y, (0, 0), 1.6))
    b = cv.morphologyEx((e > 5).astype(np.uint8), cv.MORPH_CLOSE, E(9))
    b = cv.morphologyEx(b, cv.MORPH_OPEN, np.ones((23, 1), np.uint8))          # 楼是直的，一条一条的云是横的：直直不够高的都剪掉
    q = cv.max(near, fill(((1 - cv.dilate(ground(b, .8), E(7))) * 255).astype(np.uint8), 0, cv.FLOODFILL_FIXED_RANGE))
    # 3 贴着楼边那一圈：跟旁边的天空同一个颜色的，还给天空
    f = s.astype(np.float32)
    for _ in range(2):
        k = (q > 0).astype(np.float32)
        c = cv.GaussianBlur(f * k[:, :, None], (0, 0), 5) / np.maximum(cv.GaussianBlur(k, (0, 0), 5), 1e-3)[:, :, None]
        like = (np.abs(f - c).max(2) < 15) & (cv.dilate(q, E(15)) > 0)
        q = fill(cv.max(q, cv.morphologyEx(like.astype(np.uint8) * 255, cv.MORPH_OPEN, E(3))), 0, cv.FLOODFILL_FIXED_RANGE)
    q = ((1 - ground((q == 0).astype(np.uint8), .8)) * 255).astype(np.uint8)          # 没有连到地面的一小块是云
    return cv.GaussianBlur(cv.resize(q, (frame.shape[1], frame.shape[0]), interpolation=cv.INTER_LINEAR), (0, 0), 1.2).astype(np.float32) / 255
