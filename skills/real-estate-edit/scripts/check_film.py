#!/usr/bin/env python3
"""出片后自己检查一遍，不用一格一格看。
  python3 check_film.py plan.json 片.mp4 --facts 事实.md --sheet 检查图.jpg
查什么：字有没有出画、压到脸、叠到标注、被挡太多、跟底下太像读不到、停得太短；大字会不会太多太满、字款有没有混用、有没有配音效；
        位置卡有没有盖到脸、撞到点赞那排、名字太小；光字亮的颜色会不会太多；人闪走用的空镜对不对得准；装修有没有装完；
        画面震太多次、人还没讲完就冲走、响指没有跟上手指；
        画面上和口播里每个数字在事实档案里找不找得到；
        哪些镜头有「效果示意」标注、哪些没有；镜头有没有踩在拍子上；头尾有没有黑格；画幅、长度、响度。
✗ 一定要修；△ 自己看一眼再决定。错别字机器看不出来，最后会把所有的字列出来给你念一遍。"""
import argparse
import concurrent.futures as cf
import difflib
import hashlib
import math
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

import cv2 as cv
import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import film  # noqa: E402

ZH = {c: i for i, c in enumerate("零一二三四五六七八九")} | {"两": 2, "〇": 0}


def zh_num(s):
    """四十六 → 46，一百二十万 → 1200000，两百六 → 260，五百零八千 → 508000（大马讲法）。"""
    if len(s) > 1 and not set(s) & set("十百千万亿"):           # 一个一个数字念：二零二九 = 2029
        return int("".join(str(ZH[c]) for c in s))
    total = part = n = unit = 0                                # unit = 刚念过的单位，后面直接跟一个数字就是它的十分之一
    for c in s:
        if c in ZH:
            n, unit = ZH[c], unit if ZH[c] else 0              # 念了「零」：两百零六 = 206
        elif c == "千" and part:                               # 前面已经有几十、几百：整个乘一千
            part, n, unit = (part + n) * 1000, 0, 1000
        elif c in "十百千":
            unit = {"十": 10, "百": 100, "千": 1000}[c]
            part, n = part + (n or 1) * unit, 0
        elif c in "万亿":
            unit = {"万": 10 ** 4, "亿": 10 ** 8}[c]
            total, part, n = (total + part + n) * unit, 0, 0
    return total + part + n * (unit // 10 if unit > 10 and s[-1] in ZH else 1)


def numbers(t):
    out = {x.replace(",", "").rstrip(".") for x in re.findall(r"\d[\d,]*(?:\.\d+)?", t)}
    for x in re.findall(r"[零〇一二两三四五六七八九十百千万亿]+", t):
        if len(x) > 1 or x in "两三四五六七八九十":              # 「一条」「一间」这种「一」不当数字查
            out.add(str(zh_num(x)))
    return out


def items(p):
    """每一个字：镜头、从第几秒到第几秒（全片时间）、字、那一项的设定。"""
    for k, s in enumerate(p["shots"]):
        t0, sec = s["_t"], s["_n"] / p["fps"]
        if any("_off" in it for x in p["shots"][k + 1:k + 2] for it in x.get("text", [])):
            sec = 1e3                                         # 跨过看不见的接点，字会留到下一个镜头：停多久照它自己的 to 算
        for it in s.get("text", []):
            if "_off" in it:                                  # 上一个镜头带过来的，前面已经算过
                continue
            for q in film.words_of(p, k, it):
                yield from one(q, k, t0, sec)
    for o in p["_over"]:
        for q in o["_items"]:
            k = film.at_time(p, (max(o["_a"] + q.get("at", 0), 0) + min(o["_b"], o["_a"] + q.get("to", 1e9))) / 2)[0]
            yield from one(q, k, o["_a"], o["_b"] - o["_a"])


def one(q, k, t0, sec):
    if q.get("type") == "plane":
        for w in q["words"]:
            yield k, t0 + w.get("at", q.get("at", 0)), t0 + min(sec, w.get("to", q.get("to", sec))), w["t"], {**q, "words": [w]}
    elif q.get("type") == "route":
        for x in q.get("pins", []):
            if x.get("t"):
                yield k, t0 + q.get("at", 0) + x.get("at", 0), t0 + min(sec, q.get("to", sec)), x["t"], None
    elif q.get("type") == "cardpic":                          # 位置卡：数字也是字，照片只查位置
        yield k, t0 + q["at"], t0 + min(sec, q.get("to", sec)), " ".join(x for x in q["n"] or () if x) or "〔照片卡〕", q
    elif "count" in q:
        yield k, t0 + q.get("at", 0), t0 + min(sec, q.get("to", sec)), q.get("fmt", "{:,}").format(q["count"][1]), q
    elif q.get("t") and not q.get("part"):                    # 一半实心的字：空心那圈已经量过整个字
        yield k, t0 + q.get("at", 0), t0 + min(sec, q.get("to", sec)), q["t"], q


def look(a):
    """一个镜头里的每个字：单独画出来，量它占哪里、压到脸没有、被挡掉多少、有没有叠到标注。"""
    path, k, todo = a
    cv.setNumThreads(1)
    p = film.load(path)
    s, out, tag = p["shots"][k], [], film.label(p, p["shots"][k])
    man = s.get("person", any(x.get("behind") or x.get("follow") or x.get("type") == "around" or x.get("type") in film.gt.MAN and x["type"] != "pair" or x.get("place") in ("head", "chest", "split") or any(isinstance(w, dict) and w.get("behind") for w in x.get("words", [])) for x in s.get("text", [])))
    p["shots"] = [dict(x, text=[], note=None, ai=False, cut="cut") if i == k else x for i, x in enumerate(p["shots"])]
    S = film.Shot(p, k)
    if man and S.rd.kind not in ("grow", "room"):
        S.mats = film.mattes(S.rd.path, S.rd.start, S.count, p["_cache"])
    head0 = film.head(S.base(0)[1]) if S.mats and any(q.get("follow") for *_, q in todo) else None
    nth = lambda t: min(max(round((t - s["_t"]) * p["fps"]), 0), s["_n"] - 1)
    for t, word, q in sorted(todo, key=lambda x: nth(x[0])):
        j = nth(t)
        im, person, C, idx = S.picture(j)
        hd, face = film.head(person) if person is not None else None, None
        if man and hd:                                        # 从抠出来的人估脸在哪里：眉毛到下巴
            c = film.chin(person, hd)
            face = (hd[0] - .34 * hd[2], hd[1] + .34 * (c - hd[1]), hd[0] + .34 * hd[2], c - .012 * im.shape[0])
        now, still = j / p["fps"], {"at": -5, "to": 999, "push": 0, "glow": None, "bloom": None, "blow": 0}      # 量的时候当它已经站稳了；光晕不是字，算进去会说读不清
        stand = lambda q: {**q, **still, "_at": q.get("_at", q.get("at", 0)), **({"words": [{**w, **still} for w in q["words"]]} if "words" in q else {})}
        mates = [stand(x) for *_, x in todo if x is not q and x.get("halo") and x.get("at", 0) <= now < x.get("to", 999)]      # 同一刻在画面上的其他字
        q = stand(q)
        if (q.get("type") == "plane" or q.get("track")) and S.rd.kind == "vid" and q.get("track", True):
            q["_H"] = S._track(q)
        if q.get("follow") and head0:
            q["_h0"] = head0
        keep = film.pt.sky(im) if q.get("hide") else None
        calm, was = [], im.copy()                             # 字后面静一点的那一片，出片时整组字一起算，量的时候也一样
        for x in [q] + mates:
            S.write(im, x, now, C, idx, hd, person, keep, calm)
        film.pt.hush(im, calm)
        if person is not None and any(x.get("behind") for x in [q] + mates):      # 字在人后面：人不会跟着变暗
            im[:] = np.rint(im * (1 - person[..., None]) + was * person[..., None]).astype(np.uint8)
        ims = [im]
        for it in [q] + ([{**q, "behind": False, "hide": None}] if q.get("behind") or q.get("hide") else []):
            x = im.copy()
            S.write(x, it, j / p["fps"], C, idx, hd, person, keep)
            ims.append(x)
        front = person if q.get("behind") else None
        out.append((k, t, word, *(card(ims, q, face, tag, front, S.carried(q, now)) if q.get("type") == "cardpic" else judge(ims, q, face, tag, front))))
    S.rd.close()
    return out


def card(ims, q, face, tag=None, front=None, moves=None):
    """一张位置卡：盖到脸没有、给人挡掉多少、撞到点赞那排没有。"""
    H, W = ims[0].shape[:2]
    w, h, bad = q["wh"][0], q["wh"][1], []
    box = [q["x"] - w / 2, q["y"] - h / 2, q["x"] + w / 2, q["y"] + h / 2]
    if moves:                                                 # 跟着镜头走的卡片：量它真正画在哪里
        c = cv.perspectiveTransform(np.float64([[[box[0] * W, box[1] * H], [box[2] * W, box[3] * H]]]), np.asarray(moves[0], np.float64))[0]
        box = [float(c[0][0] / W), float(c[0][1] / H), float(c[1][0] / W), float(c[1][1] / H)]
    x0, y0, x1, y1 = (max(0, round(v * k)) for v, k in zip(box, (W, H, W, H)))
    if box[0] < .01 or box[2] > .99:
        bad.append(("✗", "卡片出画了"))
    if front is None and face and min(x1, face[2]) - max(x0, face[0]) > .02 * W and min(y1, face[3]) - max(y0, face[1]) > .006 * H:
        bad.append(("✗", "卡片盖到脸：人太近，换远一点的镜头，或者改成两张、四张（放两边）"))
    if front is not None and (front[y0:y1, x0:x1] > .5).mean() > .30:
        bad.append(("△", f"卡片给人挡掉 {(front[y0:y1, x0:x1] > .5).mean() * 100:.0f}%：换远一点的镜头，或者少放两张"))
    if box[2] > film.cd.RAIL[0] + .012 and box[3] > film.cd.RAIL[1] + .01:
        bad.append(("△", "卡片撞到右边点赞那排"))
    if tag and min(x1, tag[2]) - max(x0, tag[0]) > 0 and min(y1, tag[3]) - max(y0, tag[1]) > 0:
        bad.append(("✗", "卡片盖到标注"))
    return box, bad


def judge(ims, q, face, tag=None, front=None):
    H, W = ims[0].shape[:2]
    m = (np.abs(ims[1].astype(np.int16) - ims[0]).max(2) > 46).astype(np.uint8)
    if not (q.get("hollow", 0) > 0 or q.get("wght", 900) < 350 or q.get("wght", 900) <= 500 and q.get("cap", 1) * H < 60 or q.get("cap", 1) < .02):                      # 很细、空心、很小的字一收就没了
        m = cv.morphologyEx(m, cv.MORPH_OPEN, np.ones((3, 3), np.uint8))
    ys, xs = np.nonzero(m)
    bad = []
    if q.get("role") == "card" and q.get("cap", 1) < .0118:
        bad.append(("△", "卡片的名字太长，缩得太小：写短一点，或者用 | 换行"))
    if len(xs) < 40:
        return None, [("△", "量不到这个字（颜色跟底下一样，或全被挡住），自己看一眼")]
    dim = faint(ims[0], ims[1], m, [xs.min(), ys.min(), xs.max(), ys.max()], q.get("rim") and (q.get("fill", "#ffffff"), q["rim"][0]))
    if dim >= .30:
        bad.append(("△", f"有 {dim * 100:.0f}% 跟底下太像，读不清：换位置（place）、换颜色（tint），或换一个干净的画面"))
    box = [xs.min() / W, ys.min() / H, xs.max() / W, ys.max() / H]
    if (box[0] <= .002 or box[2] >= .998) and not q.get("bleed"):
        bad.append(("✗", "字出画了"))
    elif box[2] - box[0] < .6 and (box[0] < .03 or box[2] > .97) and not q.get("bleed"):
        bad.append(("△", "小字太靠边，往中间收"))
    if box[1] < .07:
        bad.append(("△", "太靠上，会给手机顶栏盖住"))
    if box[3] > .80:
        bad.append(("△", "太靠下，会给文案和账号名盖住"))
    elif box[3] > film.ts.LOW + .025 and q.get("role") == "key" and q.get("style") not in (None, "poster"):
        bad.append(("△", f"大字太低，底收到画面 {film.ts.LOW * 100:.0f}% 以上：下面是文案、账号名和点赞那排"))
    if m[round(.52 * H):, round(.88 * W):].any():
        bad.append(("△", "右下角是点赞那排按钮，字往左挪"))
    if tag and m[tag[1]:tag[3], tag[0]:tag[2]].any():
        bad.append(("✗", "跟标注叠在一起，把字放低，或者用 note_y 把标注放高"))
    if face:
        x0, y0, x1, y1 = (max(0, round(v)) for v in face)
        f = m[y0:y1, x0:x1]
        if front is not None:                                 # 字在人后面：只有人那一块真的被字盖到才算，脸旁边的字不算
            f = f * (front[y0:y1, x0:x1] > .5)
        if f.size and f.mean() > .02:
            bad.append(("✗", "字压到脸"))
    if len(ims) == 3:
        whole, seen = (np.abs(ims[i].astype(np.int16) - ims[0]).max(2) > 46 for i in (2, 1))
        full, t = whole.sum(), str(q.get("t", "")).replace(" ", "")
        if full and m.sum() / full < .58:
            bad.append(("✗", f"被挡掉 {100 - 100 * m.sum() / full:.0f}%，看不出是什么字。人很近、头上面没有空位的话，前面那行改用 around（一个词放头左边、一个词放右边）"))
        elif full and t and all(map(film.ts.is_cjk, t)):          # 方块字一个一个看：两个字里有一个只剩半边，整个词算起来还有七成多，可是已经认不出
            x = np.nonzero(whole.any(0))[0]
            cut = np.linspace(x[0], x[-1] + 1, len(t) + 1).round().astype(int)
            lost = [(1 - seen[:, a:b].sum() / max(1, whole[:, a:b].sum()), c) for c, a, b in zip(t, cut, cut[1:])]
            if max(lost)[0] > .36:
                bad.append(("✗", f"「{max(lost)[1]}」被挡掉 {100 * max(lost)[0]:.0f}%，认不出：把字往上放、排成一行，或者让人站低一点"))
    return box, bad


def faint(was, now, m, box, two=None):
    """字和它旁边的画面差多少（眼睛看到的颜色差，Lab）。一小格一小格算，回传读不清的占几成。two = (字的颜色, 描边的颜色)：有描边的字只看里面那个颜色；字跟旁边像、可是描边跟旁边差很多，一样分得开。"""
    x0, y0, x1, y1 = box
    ink, rim = m, None
    if two and all(isinstance(c, str) for c in two):
        far = lambda c: np.abs(now.astype(np.float32) - np.float32(film.pt.hexbgr(c))).sum(2)
        b = far(two[1])
        if two[0].startswith("ink:"):                                         # 颜色跟着画面变深变浅的字：离描边够远的就是字
            ink = m & (b > .4 * np.abs(film.pt.hexbgr(two[0][4:]) - film.pt.hexbgr(two[1])).sum()).astype(np.uint8)
        else:
            ink = m & (far(two[0]) < b).astype(np.uint8)
        rim = cv.cvtColor(np.float32([[film.pt.hexbgr(two[1])]]) / 255, cv.COLOR_BGR2LAB)[0, 0]
    k = max(6, (y1 - y0) // 2)
    y0, y1, x0, x1 = max(0, y0 - k // 2), min(m.shape[0], y1 + k // 2), max(0, x0 - k // 2), min(m.shape[1], x1 + k // 2)
    m, ink, a, b = m[y0:y1, x0:x1], ink[y0:y1, x0:x1], *(cv.cvtColor(i[y0:y1, x0:x1].astype(np.float32) / 255, cv.COLOR_BGR2LAB) for i in (now, was))
    ring = cv.dilate(m, np.ones((k | 1, k | 1), np.uint8)) & (1 - cv.dilate(m, np.ones((3, 3), np.uint8)))
    n = low = 0
    for y in range(0, m.shape[0], k):
        for x in range(0, m.shape[1], k):
            i, o = ink[y:y + k, x:x + k] > 0, ring[y:y + k, x:x + k] > 0
            if i.sum() < .04 * k * k or o.sum() < .04 * k * k:
                continue
            c, g = np.median(a[y:y + k, x:x + k][i], 0), np.median(b[y:y + k, x:x + k][o], 0)
            apart = lambda u, v: math.sqrt((u[0] - v[0]) ** 2 + .5 * ((u[1] - v[1]) ** 2 + (u[2] - v[2]) ** 2)) >= 24
            n, low = n + 1, low + (not apart(c, g) and (rim is None or not apart(rim, g) or not apart(rim, c)))
    return low / n if n else 0.


def wording(q):
    """一组大字连起来念是什么。"""
    if q.get("type") in film.gt.zt.LAYOUT:
        return film.gt.zt.reading(q)
    ls = q.get("lines") or q.get("words") or ([*q.get("left", []), *q.get("right", [])] if q.get("type") == "pillars" else [q.get("title", q.get("t", "")), q.get("unit", ""), q.get("under", ""), *q.get("say", [])])
    t = " ".join(str(x.get("t", "") if isinstance(x, dict) else x[-1] if isinstance(x, (list, tuple)) else x) for x in ls if x)
    return re.sub(r"[*~\[\]]|(?<!\w)_|_(?!\w)", "", t).strip()


def titles(p):
    """每一组大字：(第几秒到第几秒, 字, 设定)。标注、逐字小字、字幕、地图不算。"""
    W, H = p.get("size", [1080, 1920])
    for k, s in enumerate(p["shots"]):
        t0, sec = s["_t"], s["_n"] / p["fps"]
        for q in s.get("text", []):
            if "_off" in q or q.get("type") in ("cap", "talk", "around", "route", "card", "cards") or q.get("type") is None and "w" not in q and q.get("cap", .05) < .024:
                continue
            ws = list(film.LAYOUT[q["type"]](q, W, H)) if q.get("type") in film.LAYOUT else [q]
            at = [w.get("at", q.get("at", 0)) for x in ws for w in x.get("words", [x])]
            yield t0 + min(at), t0 + float(q.get("to", sec)), wording(q), q, ws
    for o in p["_over"]:
        if len(o["_items"]) and any("w" in w or w.get("cap", .05) >= .024 for w in o["_items"]):
            yield o["_a"], o["_b"], "".join(str(w.get("t", "")) for w in o["_items"]), {}, o["_items"]


def loud_look(q, ws):
    """像不像大减价海报：渐变、发光、又斜又粗、又大又满、立体边，占了几样。"""
    ws = [w for x in ws for w in x.get("words", [x])]
    f = [w.get("fill", "#ffffff") for w in ws]
    return sum([any(isinstance(x, list) and x[0] not in ("img", "tex") or isinstance(x, str) and x[:1] != "#" and x != "neg" for x in f), any(w.get("glow") for w in ws),
                any(w.get("it") and w.get("wght", 900) >= 800 for w in ws), any(w.get("w", 0) >= .56 and w.get("wght", 900) >= 800 for w in ws), any(w.get("thick") for w in ws)])


def flashes(video, fps):
    """整个画面忽亮忽暗，任何一秒里最多几次（亮起来再暗下去算一次）。一秒超过三次，对光敏感的人看了会不舒服。"""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(video), "-an", "-vf", "scale=27:48:flags=area,format=gray", "-f", "rawvideo", "-"], capture_output=True).stdout
    L = ((np.frombuffer(raw, np.uint8).reshape(-1, 27 * 48) / 255.) ** 2.2).mean(1)
    ev, way, top, bot = [], 0, L[0], L[0]
    for i, v in enumerate(L):
        top, bot = max(top, v), min(bot, v)
        if way != 1 and v - bot >= .1:
            ev, way, top = ev + [i], 1, v
        elif way != -1 and top - v >= .1:
            ev, way, bot = ev + [i], -1, v
    best = max(((sum(i <= x < i + fps for x in ev) // 2, i) for i in ev), default=(0, 0))
    return best[0], best[1] / fps


def printed(video, zh):
    """画面里原本印着的字（招牌、地图、楼顶）：每 0.2 秒读一格，回传 [(第几秒, 字)]。只有 Mac、又装了 Xcode 命令行工具才读得到，不然回 None。"""
    src = pathlib.Path(__file__).with_name("read_text.swift")
    if sys.platform != "darwin" or subprocess.run(["xcode-select", "-p"], capture_output=True).returncode or not shutil.which("swiftc"):
        return None
    exe = pathlib.Path(tempfile.gettempdir()) / f"read_text-{hashlib.md5(src.read_bytes()).hexdigest()[:10]}"
    if not exe.exists() and subprocess.run(["swiftc", "-O", str(src), "-o", str(exe)], capture_output=True).returncode:
        return None
    with tempfile.TemporaryDirectory() as t:
        subprocess.run(["ffmpeg", "-v", "error", "-i", str(video), "-an", "-vf", "fps=5", "-q:v", "3", t + "/%05d.jpg"], check=True)
        f = sorted(map(str, pathlib.Path(t).glob("*.jpg")))
        with cf.ThreadPoolExecutor(3) as ex:
            out = "".join(ex.map(lambda x: subprocess.run([str(exe), "zh" if zh else "en", *x], capture_output=True).stdout.decode("utf8", "ignore"), [f[i::3] for i in range(3)]))
    return sorted(((int(n) - 1) / 5, x) for n, x in (l.split("\t", 1) for l in out.splitlines() if "\t" in l))


def like(w, t):
    """认字会认错一两个字母，长一点的名字差一点点也算。"""
    w, t = (re.sub(r"[\W_]+", "", x).lower() for x in (w, t))
    return w in t or len(w) > 4 and any(difflib.SequenceMatcher(None, w, t[i:i + len(w)]).ratio() >= .8 for i in range(max(1, len(t) - len(w) + 1)))


def pace(video, a, b):
    """第 a 到 b 秒，镜头一秒走几个画面宽（只算镜头，飞进来的家具不算）。看不准就是 None。"""
    import motion
    fps, g, v = motion.size_of(video)[2], list(motion.grays(video, 216, None, a, max(.3, b - a))), []
    for x, y in zip(g, g[1:]):
        *way, _, sure = motion.step(x, y)
        if sure > .12:
            v.append(float(np.linalg.norm(way)) * fps)
    return float(np.median(v)) if len(v) > 6 else None


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r.stdout + r.stderr


def slowmo(p):
    """慢动作（播放速度不到原来的 0.7 倍）连着超过一秒的地方：(镜头, 从第几秒, 多久)。看的人会觉得卡住了。"""
    out, t0 = [], 0.
    for i, s in enumerate(p["shots"]):
        run, at = 0., 0.
        for (a, x), (b, y) in zip(s.get("map") or [], (s.get("map") or [])[1:]):
            if b > a and (y - x) / (b - a) < .7:
                at, run = (at if run else a), run + b - a
                if run > 1.001 and (not out or out[-1][:2] != (s.get("id", i), round(t0 + at, 2))): out.append((s.get("id", i), round(t0 + at, 2), run))
                elif run > 1.001: out[-1] = (*out[-1][:2], run)
            else:
                run = 0.
        t0 += s.get("sec", 0) or s.get("_n", 0) / p["fps"]
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("plan")
    ap.add_argument("film")
    ap.add_argument("--facts", help="事实档案（官方 brochure 抄下来的 .md / .txt）")
    ap.add_argument("--sheet", help="头尾和每个镜头中间排成一张图")
    a = ap.parse_args()
    for f in (a.plan, a.film, a.facts):
        if f and not pathlib.Path(f).exists():
            ap.error(f"找不到这个档案：{f}")
    p, res = film.load(a.plan), []
    say = lambda ok, *x: (res.append(ok), print(ok, *x))
    W, H = p.get("size", [1080, 1920])

    # 1 档案本身
    w, h, fps, dur = film.probe(a.film)
    want = p["_total"] / p["fps"]
    say("✓" if (w, h) == (W, H) and abs(fps - p["fps"]) < .01 and abs(dur - want) < .08 else "✗", f"{w}×{h}，每秒 {fps:g} 格，{dur:.2f} 秒（计划 {want:.2f} 秒）")
    o = run(["ffmpeg", "-hide_banner", "-nostats", "-i", a.film, "-af", "ebur128=peak=true", "-vf", "scale=270:-2,blackdetect=d=0.08:pix_th=0.08,freezedetect=n=0.0006:d=1.2", "-f", "null", "-"])
    I, P = (re.findall(x, o) for x in (r"I:\s+(-?[\d.]+) LUFS", r"Peak:\s+(-?[\d.]+) dBFS"))
    if not I or not P or float(I[-1]) < -60:
        say("△", "这支片没有声音")
    else:
        I, P = float(I[-1]), float(P[-1])
        say("✓" if -16 <= I <= -13 and P <= -.8 else "△", f"响度 {I} LUFS，最高 {P} dBFS（目标 −14.5 左右，最高不超过 −1）")
    blk = re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", o)
    say("✗" if blk else "✓", "黑画面：" + ("、".join(f"{x}–{y} 秒" for x, y in blk) if blk else "没有"))
    fr = re.findall(r"freeze_start: ([\d.]+)", o)
    say("△" if fr else "✓", "画面停住不动超过 1.2 秒：" + ("、".join(f"{float(x):.1f} 秒起" for x in fr) if fr else "没有"))

    nf, tf = flashes(a.film, p["fps"])
    say("✗" if nf > 3 else "✓", f"忽亮忽暗：最密的一秒里 {nf} 次" + (f"（{tf:.1f} 秒起）。一秒不可以超过三次，把 light 或 hit 的 power 减小" if nf > 3 else ""))

    # 2 镜头踩拍
    beat = 60 / p.get("bpm", 125)
    off = [(s.get("id", i), s["_t"]) for i, s in enumerate(p["shots"]) if abs(s["_t"] / beat - round(s["_t"] / beat)) * beat > 1.05 / p["fps"]]
    chat, song = p.get("style") in ("口播", "talk"), bool(p.get("sound", {}).get("music"))          # 讲话片：没有歌就不用踩拍，字比较密
    say("△" if off and song else "✓", f"{len(p['shots'])} 个镜头，" + ("没有歌，不用踩拍子" if off and not song else f"没踩在拍子上的：{'、'.join(f'{n} {t:.2f}s' for n, t in off)}" if off else f"每一刀都踩在拍子上（一拍 {beat:.2f} 秒）"))

    if song:                                                   # 歌真正的鼓在哪里：剪辑单的 bpm 写错，照拍子剪也是歪的
        import beat as bt
        m = p["sound"]["music"]
        real, right, d = bt.off_beat(p["_base"] / m["src"], [s["_t"] for s in p["shots"][1:]], p.get("bpm", 125), m.get("arrange") or [[m.get("in", 0), 1e6]], m.get("speed", 1.))
        far = [f"{s.get('id')} {v * 1000:+.0f}" for s, v in zip(p["shots"][1:], d) if abs(v) > .07]
        mean = float(np.mean(np.abs(d))) * 1000 if d else 0.
        z = np.mean(np.exp(2j * np.pi * np.array(d) * real / 60)) if d else 0.         # 每一刀都歪同样那么多 = 整首歌接早了、接晚了
        same = float(np.angle(z)) / 2 / np.pi * 60 / real if abs(z) > .8 else 0.
        if not right:
            say("✗", f"拍速写错了：歌量到 {real:.2f} 拍，剪辑单写 {p.get('bpm', 125):g}。每一刀平均离鼓 {mean:.0f} 毫秒，越剪越歪。bpm 改成 {real:.2f}，arrange 用 beat.py 重新排")
        elif abs(same) > .06:
            say("✗", f"整支片跟鼓错开了 {abs(same) * 1000:.0f} 毫秒（差不多 {abs(same) * real / 60:.1f} 拍），每一刀都歪同样那么多。arrange 每一段的头、尾都{'减' if same > 0 else '加'} {abs(same):.2f} 秒")
        else:
            say("△" if mean > 35 or len(far) > len(d) * .2 else "✓", f"跟歌里真正的鼓比：每一刀平均差 {mean:.0f} 毫秒" + (f"。差超过 70 毫秒的：{'、'.join(far[:8])}" if far else ""))

    # 3 标注
    ai = [s.get("id", str(i)) for i, s in enumerate(p["shots"]) if s.get("ai") and not (s.get("note") or p.get("note"))]
    no = [s.get("id", str(i)) for i, s in enumerate(p["shots"]) if not s.get("ai") and not s.get("note")]
    say("✗" if ai else "✓", "生成的画面都有标注" if not ai else f"这几个镜头写了 ai 却没有标注文字：{'、'.join(ai)}")
    say("△" if no else "✓", "画面上没有标注。真人拍的不用理；AI 数字人的话，发布时要自己打开平台的「AI 生成内容」" if no and chat else "没有标注的镜头（一定要是真的拍到的，不是效果图、不是 AI）：" + ("、".join(no) if no else "没有"))

    # 4 每个字
    L = list(items(p))
    jobs = {}
    for k, x, y, t, q in L:
        if q is not None and y > x:
            jobs.setdefault(k, []).append((max(x + .02, p["shots"][k]["_t"] + q.get("_at", -9) + .15) if q.get("stick") is True else x + min(.5, (y - x) * .6), t, q))        # 粘在画面上会被带走的字，看它一开始在哪里
            if q.get("stick") and (p["shots"][k].get("cam") or p["shots"][k].get("furnish")) and y - x > .5:
                jobs[k].append((y - (8 if p["shots"][k].get("furnish") else 3) / p["fps"], t + "（镜头推近以后）", q))        # 镜头一推近，靠边的字会被推出画
    with cf.ProcessPoolExecutor(film.workers()) as ex:
        seen = sorted((x for r in ex.map(look, [(a.plan, k, v) for k, v in jobs.items()]) for x in r), key=lambda x: x[1])
    n = 0
    when = {(k, t, w): (x, y, q) for k, x, y, w, q in L if q is not None for t, w_, q_ in jobs.get(k, []) if q_ is q and w_ == w}
    for k, t, word, box, bad in seen:                         # 卡片的名字叠到别的大字（同一刻都在画面上）
        x, y, q = when.get((k, t, word), (0, 0, {}))
        if box and q.get("role") == "card" and q.get("type") != "cardpic":
            for k_, t_, w_, b, _ in seen:
                x_, y_, q_ = when.get((k_, t_, w_), (0, 0, {}))
                if k_ == k and b and q_.get("role") not in (None, "card") and x < y_ and x_ < y and min(box[2], b[2]) - max(box[0], b[0]) > .008 and min(box[3], b[3]) - max(box[1], b[1]) > .003:
                    bad.append(("✗", f"叠到「{w_}」：名字写短一点，或者整组往下放（dy）"))
    for k, t, word, box, bad in seen:
        for ok, why in bad:
            n += 1
            say(ok, f"{t:5.2f}s「{word}」{why}" + (f"（左 {box[0]:.2f} 上 {box[1]:.2f} 右 {box[2]:.2f} 下 {box[3]:.2f}）" if box else ""))
    if not n:
        say("✓", f"{sum(map(len, jobs.values())) - sum('（镜头推近以后）' in x[1] for v in jobs.values() for x in v)} 个字：没有出画、没有压到脸、没有叠到标注、没有被挡到看不出")
    fast = [(x, t, y - x) for k, x, y, t, q in L if y - x < (.16 if q and q.get("role") == "talk" else max(.32, .055 * len(t))) and not (q and q.get("stick") is True)]
    say("△" if fast else "✓", "停得太短的字：" + ("、".join(f"{x:.2f}s「{t}」只有 {d:.2f} 秒" for x, t, d in fast) if fast else "没有"))

    # 4.5 人闪走的空镜、空屋变装修
    for i, s in enumerate(p["shots"]):
        name = s.get("id", str(i))
        if s.get("cut") == "vanish" or i + 1 < len(p["shots"]) and p["shots"][i + 1].get("cut") == "appear":
            S = film.Shot(p, i, bare=True)
            S.picture(0)
            left = 0.
            for still in S.pose[:1]:
                f = p["_cache"] / f"look-{hashlib.md5(still.tobytes()).hexdigest()[:12]}.png"
                if not f.exists():
                    film.imwrite(f, still)
                left = max((float((film.imread(m, 0) > 127).mean()) for m in film.mattes(f, 0, 1, p["_cache"]).glob("*.png")), default=0.)
            S.rd.close()
            big = getattr(S, "big", 1.)
            fuzz = getattr(S, "fuzz", 1.) < .62
            say("✗" if S.off > film.FAR else "△" if S.off > 12 or left > .02 or big > 1.5 or fuzz else "✓", f"「{name}」空镜：" + ("跟有人的那一镜对不上（换了地方，或者取景远近不一样），看起来只是普通切一刀，不像人不见、人出现。用 studio 的 nobody，从有人的那一格做" if S.off > 12 else "里面还看得到人，重新做" if left > .02 else f"要放大 {big:.1f} 倍才对得上，会糊。用 studio 的 nobody 从那一格做" if big > 1.5 else "人站过的那一块比旁边糊很多，是猜出来的。用 studio 的 nobody 重做一张（一张图的点数）" if fuzz else "对得准，人也真的不见了"))
        if s.get("cut") == "join" and i:                          # 接点两边要是同一个画面
            bad = 0.
            for k, j in ((i, 0), (i - 1, p["shots"][i - 1]["_n"] - 1)):
                S = film.Shot(p, k)
                S.picture(j)
                S.rd.close()
                bad = max(bad, getattr(S, "apart", 0.))
            say("✗" if bad else "✓", f"「{name}」前面写了 join：" + ("两边不是同一个画面，会当硬切处理。要接得顺，前一段要走到素材最后一格、这一段从那一格开始生成；不然换一种转场（push、slam、甩镜）" if bad else "两边是同一个画面，接得上"))
        if s.get("furnish"):
            from furnish import landings, path_of, same_room
            q, size = s["furnish"], p.get("size", [1080, 1920])
            line, new = same_room(*(film.cover(film.need(p["_base"] / q[x]), *size, s.get("crop")) for x in ("empty", "full")))
            if line < .55 or new > .80:
                say("✗", f"「{name}」空屋和装修好的不是同一个角度（空屋里的墙角、天花线只剩 {line * 100:.0f}% 还在），会看到整间房换掉，不像装修。空屋要从装修好那张做（studio 的 bare），或者反过来（furnished）")
                continue
            if path_of(s).go < .06:
                say("✗", f"「{name}」装修的时候镜头站着不动，看起来像投影片。拿掉 walk 那一栏（预设就会往里走），或者写 in、right、left、out")
            slow = pace(a.film, s["_t"] + .30, s["_t"] + s["_n"] / p["fps"] - .30) if path_of(s).go >= .06 else None
            if slow is not None and slow < .13:
                say("△", f"「{name}」装修的时候镜头走得太慢（中间一秒只走画面宽的 {slow:.2f}，参考片是 0.15–0.30），看起来像停住。镜头缩短到 1.9–2.4 秒，或者 walk 换成 left、right、up，或者 power 写 1.2")
            got = landings(p, s)
            end = max((x[0] for x in got), default=0.)
            say("△" if len(got) < 3 or end > s["_n"] / p["fps"] - .15 else "✓", f"「{name}」装修：{len(got)} 件家具，{end:.2f} 秒装完" + ("。镜头太短，还没装完就切走了：sec 加长" if end > s["_n"] / p["fps"] - .15 else "。太少件，看不出在装修：加一张分件图（parts）" if len(got) < 3 else ""))

    # 4.6 震几下、话有没有讲完才走、响指有没有跟上
    shook = sorted([(k["t"], k["power"]) for k in p["_kicks"] if k["power"] >= .12] + [(h["t"], h.get("power", 1.)) for h in p["_hits"]])
    shook = [x for i, x in enumerate(shook) if not i or x[0] - shook[i - 1][0] > .5]
    shook = [x for x in shook if x[0] >= 12]                                   # 开头十来秒是要抓人的，震几下没关系
    most = max(3, round(p["_total"] / p["fps"] / 30))
    say("△" if len(shook) > most else "✓", f"开头 12 秒以后，画面震 {len(shook)} 下" + (f"（{'、'.join(f'{t:.1f}s' for t, _ in shook[:12])}）。太多，看了会头晕：参考片 65–89 秒只有 1–4 下。只留最重的两三个证据" if len(shook) > most else "（参考片 65–89 秒 1–4 下）"))
    lag = slowmo(p)
    say("✗" if lag else "✓", "慢动作超过 1 秒：" + "、".join(f"「{n}」{t:.1f}s 起 {d:.2f} 秒" for n, t, d in lag) + "。看起来像卡住：讲完先照原速走，慢的那一下缩到 1 秒以内，或者整个镜头剪短" if lag else "没有慢动作超过 1 秒")
    import film_sound as fs
    ends = []
    for v in p.get("sound", {}).get("voice", []):
        x = fs.read(p["_base"] / v["src"], v.get("in", 0), v["to"] - v.get("in", 0) if "to" in v else None, af=v.get("af"))
        ends.append(fs.placed(p, v, x) + fs.closes(x))
    rush = [f"{s.get('id', '')} {s['_t']:.1f}s（只留 {s['_t'] - e:.2f} 秒）" for q, s in zip(p["shots"], p["shots"][1:]) if q["_lips"] and film.is_go(s.get("cut", "cut")) for e in [max((e for e in ends if e <= s["_t"] + .25), default=-9)] if s["_t"] - e < .20]
    if any(s["_lips"] for s in p["shots"]):                                    # 只看人对着镜头讲的；旁白盖过接点是正常的
        say("△" if rush else "✓", "人讲完才走：" + ("、".join(rush) + "。最后一个字还没落地，画面就开始冲。镜头加长，讲完再站 0.3–0.5 秒" if rush else "对着镜头讲的，每一句都讲完了才冲去下一个画面"))
    for i, s in enumerate(p["shots"]):
        want = fs.snapped(p, i) if s.get("snap", True) else None
        if want:
            head = max(0., want[2] - .30)
            got = fs.crack(fs.read(a.film, head, .75))
            late = None if got is None else head + got - want[2]
            ok = late is not None and abs(late) <= .06
            say("✓" if ok else "✗", f"「{s.get('id', '')}」弹指 {want[2]:.2f}s：" + ("响指跟手指同一刻" if ok else "听不到响指。素材里有真的一声，用新版 film.py 重出就会放回来" if late is None else f"响指{'慢' if late > 0 else '快'}了 {abs(late):.2f} 秒"))

    # 5 大字整体：留白、一款字、有声音
    T, total = sorted(titles(p), key=lambda x: x[0]), p["_total"] / p["fps"]
    if T:
        on = np.zeros(p["_total"] + 1, bool)
        for x, y, *_ in [t for t in T if t[0] < p["shots"][-1]["_t"]]:         # 片尾本来就是一张卡，不算
            on[round(x * p["fps"]):round(min(y, total) * p["fps"])] = True
        share, each = on.mean(), total / len(T)
        off_ = np.flatnonzero(np.diff(np.concatenate([[1], on.astype(int), [1]])))
        rest = max([(b - a) / p["fps"] for a, b in zip(off_[::2], off_[1::2])], default=0)
        lit = p.get("style") in ("光字", "glow", "拼字", "mix")                # 光字、拼字那一路本来就是讲到哪里字到哪里，密很多
        full, tight = (.6, 3) if chat else (.92, 1.1) if lit else (.5, 4)
        say("△" if share > full or each < tight else "✓", f"大字 {len(T)} 组，平均 {each:.1f} 秒一组，占全片 {share * 100:.0f}%，最长 {rest:.1f} 秒没有大字" + ("。太满：参考片六成以上的时间没有大字，每 5 秒左右才一组。讲过就放掉，画面自己会讲" if share > full or each < tight else ""))
        kind = sorted({w["style"] for *_, ws in T for x in ws for w in x.get("words", [x]) if w.get("style")} - (set() if chat else {"talk"}))
        old = [t for _, _, t, q, ws in T if not any(w.get("style") for x in ws for w in x.get("words", [x]))]
        mixed = [x for x in kind if x != "poster"]
        say("△" if len(mixed) > 1 else "✓", "字款：" + ("、".join(film.ts.STYLES[x]["name"] for x in kind) or "没有套，全部自己排") + (f"，另外 {len(old)} 组是自己排的" if old and kind else "") + ("。一支片只挑一款，海报（片头片尾）不算" if len(mixed) > 1 else ""))
        sale = [t for _, _, t, q, ws in T if loud_look(q, ws) >= 3]
        if len(sale) >= 3:
            say("△", f"{len(sale)} 组大字看起来像大减价海报（渐变、发光、又斜又粗、又大又满占了三样以上）：{'、'.join(sale[:4])}…。住宅片改用字款：留白、换体、海报")
        glow = [(x + min(w.get("at", 0) for w in ws), y, t, {w["bloom"][0].lower() for w in ws if w.get("bloom")}) for x, y, t, q, ws in T if any(w.get("bloom") for w in ws)]
        if glow:
            tints = sorted(set().union(*(g[3] for g in glow)))
            both = [f"{a[2]} ＋ {b[2]}" for a, b in zip(glow, glow[1:]) if b[0] < a[1] - .15 and a[2] != b[2]]
            say("△" if len(tints) > 2 or both else "✓", f"会发光的大字 {len(glow)} 组，亮的颜色 {len(tints)} 种" + ("。最多两种，再多就像夜市" if len(tints) > 2 else "") + (f"。同一刻有两组在亮：{'、'.join(both[:3])}，留一组就好" if both else ""))
        if p.get("sound", {}).get("auto", True):
            from film_sound import events
            ev = [e[0] for e in events(p)] + [film.when(p, e["at"]) for e in p.get("sound", {}).get("sfx", [])]
            hit = lambda x, ws: x + next((w["land"] - min(v.get("at", 0) for g in ws for v in g.get("words", [g])) for g in ws for w in g.get("words", [g]) if w.get("role") == "key"), 0.)          # 重点落地那一刻
            dumb = [t for x, _, t, q, ws in T if q.get("type") != "end" and not any(-.1 <= e - hit(x, ws) <= .6 for e in ev)]
            if kind == ["silk"]:                                      # 「丝滑」的字本来就没有音效，声音只给东西出现、换段落、手的动作
                say("✓", f"「丝滑」的字不配音效：{len(T) - len(dumb)} 组刚好有声音在旁边，其余安静")
            else:
                say("△" if dumb else "✓", "没有音效的大字：" + ("、".join(dumb) if dumb else "没有，每一组都有"))

    # 6 数字对资料
    said = [v["say"] for v in p.get("sound", {}).get("voice", []) if v.get("say")]
    if a.facts:
        have = numbers(pathlib.Path(a.facts).read_text(encoding="utf-8"))
        mid = {id(q) for q in (q for *_, q in L if q and "count" in q) for r in (r for *_, r in L if r and "count" in r) if 0 <= r["count"][0] - q["count"][1] <= 1 and r is not q}
        miss = {(x, t) for t in [t for *_, t, q in L if id(q) not in mid] + said for x in numbers(t) if x not in have and x != "0"}      # 跑到一半的数字、开头的 0 不算
        say("✗" if miss else "✓", "资料里找不到的数字：" + ("、".join(f"{x}（{t}）" for x, t in sorted(miss)) if miss else "没有，画面和口播的数字都对得到"))
    else:
        say("△", "没有给 --facts，数字没有对过资料")
    ban = [w for w in p.get("ban", []) if w.strip()]
    whole = [wording(q) for s in p["shots"] for q in s.get("text", []) if q.get("type") in ("hero", *film.gt.LAYOUT, *film.gt.zt.LAYOUT)]          # 分成几行、几种粗细的，也要连起来看
    hit = sorted({(w, t) for w in ban for t in [t for *_, t, _ in L] + whole + said + [str(s.get("note", "")) for s in p["shots"]] if w.lower() in t.lower()})
    if ban:
        say("✗" if hit else "✓", "不可以出现的字：" + ("、".join(f"{w}（{t}）" for w, t in hit) if hit else f"大字、口播、标注都没有（查了 {'、'.join(ban)}）"))
        got = printed(a.film, any(film.pt.is_cjk(c) for w in ban for c in w))
        if got is None:
            say("△", "画面里原本印着的字没有查到（要 Mac 加 Xcode 命令行工具）：招牌、地图、模型底座、楼顶，自己看一遍")
        else:
            bad = {}
            for t, x in got:
                for w in ban:
                    if like(w, x):
                        bad.setdefault((w, x), t)
            say("✗" if bad else "✓", "画面里原本印着的字：" + ("、".join(f"{t:.1f} 秒「{x}」像 {w}" for (w, x), t in bad.items()) if bad else f"每 0.2 秒读一次，读到 {len(got)} 处，没有不可以出现的。只有图案的 logo 机器认不出，自己看一遍"))
    left = sorted({t for t in [t for *_, t, _ in L] + said if "【" in t})
    say("△" if left else "✓", "还有【】没填：" + ("、".join(left) if left else "没有"))
    odd = [t for *_, t, q in L if q and q.get("font") == "didone" and "4" in t] + [t for *_, t, q in L if q and "count" in q and q.get("font", "didone") == "didone" and "4" in t]
    say("△" if odd else "✓", "衬线数字里有 4（那款字的 4 很怪，改用 round）：" + ("、".join(odd) if odd else "没有"))

    print("\n画面上所有的字，念一遍查错别字：")
    for k, x, y, t, q in sorted(L, key=lambda v: v[1]):
        print(f"  {x:5.2f}–{y:5.2f}  {t}")
    if said:
        print("口播：\n  " + "\n  ".join(said))
    if a.sheet:
        F, N = [], p["_total"]
        want = sorted({0, 1, 2, N - 3, N - 2, N - 1} | {round(s["_t"] * p["fps"]) + s["_n"] // 2 for s in p["shots"]})
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", a.film, "-an", "-vf", "select='" + "+".join(f"eq(n\\,{i})" for i in want) + "',scale=216:384:flags=area", "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], capture_output=True).stdout
        got = np.frombuffer(raw, np.uint8).reshape(-1, 384, 216, 3)
        for i, x in zip(want, got):
            x = x.copy()
            cv.putText(x, f"{i / p['fps']:.2f}", (4, 16), 0, .5, (0, 255, 255), 1, cv.LINE_AA)
            F.append(x)
        F += [np.zeros_like(F[0])] * (-len(F) % 9)
        film.imwrite(a.sheet, np.vstack([np.hstack(F[i:i + 9]) for i in range(0, len(F), 9)]), 88)
        print("→", a.sheet)
    print(f"\n✗ {res.count('✗')} 个一定要修，△ {res.count('△')} 个自己看一眼。")
    sys.exit(1 if "✗" in res else 0)


if __name__ == "__main__":
    main()
