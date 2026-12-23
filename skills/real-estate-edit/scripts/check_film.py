#!/usr/bin/env python3
"""出片后自己检查一遍，不用一格一格看。
  python3 check_film.py plan.json 片.mp4 --facts 事实.md --sheet 检查图.jpg
查什么：字有没有出画、压到脸、叠到标注、被挡太多、停得太短；画面上和口播里每个数字在事实档案里找不找得到；
        哪些镜头有「效果示意」标注、哪些没有；镜头有没有踩在拍子上；头尾有没有黑格；画幅、长度、响度。
✗ 一定要修；△ 自己看一眼再决定。错别字机器看不出来，最后会把所有的字列出来给你念一遍。"""
import argparse
import concurrent.futures as cf
import difflib
import hashlib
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
    """四十六 → 46，一百二十万 → 1200000。"""
    total = part = n = 0
    for c in s:
        if c in ZH:
            n = ZH[c]
        elif c in "十百千":
            part += (n or 1) * {"十": 10, "百": 100, "千": 1000}[c]
            n = 0
        elif c in "万亿":
            total = (total + part + n) * {"万": 10 ** 4, "亿": 10 ** 8}[c]
            part = n = 0
    return total + part + n


def numbers(t):
    out = {x.replace(",", "").rstrip(".") for x in re.findall(r"\d[\d,]*(?:\.\d+)?", t)}
    for x in re.findall(r"[零〇一二两三四五六七八九十百千万亿]+", t):
        if len(x) > 1 or x in "两三四五六七八九十":              # 「一条」「一间」这种「一」不当数字查
            out.add(str(zh_num(x)))
    return out


def items(p):
    """每一个字：镜头、从第几秒到第几秒（全片时间）、字、那一项的设定。"""
    W, H = p.get("size", [1080, 1920])
    for k, s in enumerate(p["shots"]):
        t0, sec = s["_t"], s["_n"] / p["fps"]
        if any("_off" in it for x in p["shots"][k + 1:k + 2] for it in x.get("text", [])):
            sec = 1e3                                         # 跨过看不见的接点，字会留到下一个镜头：停多久照它自己的 to 算
        for it in s.get("text", []):
            if "_off" in it:                                  # 上一个镜头带过来的，前面已经算过
                continue
            for q in (film.LAYOUT[it["type"]](it, W, H) if it.get("type") in film.LAYOUT else [it]):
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
    elif "count" in q:
        yield k, t0 + q.get("at", 0), t0 + min(sec, q.get("to", sec)), q.get("fmt", "{:,}").format(q["count"][1]), q
    elif q.get("t"):
        yield k, t0 + q.get("at", 0), t0 + min(sec, q.get("to", sec)), q["t"], q


def label(p, s):
    """这个镜头的标注（效果示意）在画面里占哪一块，像素。没有标注就是 None。"""
    t = s.get("note", p.get("note") if s.get("ai") else None)
    if not t:
        return None
    W, H = p.get("size", [1080, 1920])
    y = s.get("note_y", p.get("note_y", .142))
    return round(.06 * W), round((y - .0075) * H), round(.06 * W) + film._word(t, "round", 400, False, 0., None, .0098 * H, None, .92, False).w, round((y + .0075) * H)


def look(a):
    """一个镜头里的每个字：单独画出来，量它占哪里、压到脸没有、被挡掉多少、有没有叠到标注。"""
    path, k, todo = a
    cv.setNumThreads(1)
    p = film.load(path)
    s, out, tag = p["shots"][k], [], label(p, p["shots"][k])
    man = s.get("person", any(x.get("behind") or x.get("follow") or any(w.get("behind") for w in x.get("words", [])) for x in s.get("text", [])))
    p["shots"] = [dict(x, text=[], note=None, ai=False, cut="cut") if i == k else x for i, x in enumerate(p["shots"])]
    S = film.Shot(p, k)
    if man and S.rd.kind == "vid":
        S.mats = film.mattes(S.rd.path, S.rd.start, S.count, p["_cache"])
    head0 = film.head(S.base(0)[1]) if S.mats and any(q.get("follow") for *_, q in todo) else None
    nth = lambda t: min(max(round((t - s["_t"]) * p["fps"]), 0), s["_n"] - 1)
    for t, word, q in sorted(todo, key=lambda x: nth(x[0])):
        j = nth(t)
        im, person, C, idx = S.picture(j)
        hd, face = film.head(person) if person is not None else None, None
        if man and hd:                                        # 从抠出来的人估脸在哪里：眉毛到下巴
            face = (hd[0] - .34 * hd[2], hd[1] + .30 * hd[2], hd[0] + .34 * hd[2], hd[1] + 1.02 * hd[2])
        still = {"at": -5, "to": 999, "push": 0}              # 量的时候当它已经站稳了
        q = {**q, **still, **({"words": [{**w, **still} for w in q["words"]]} if "words" in q else {})}
        if (q.get("type") == "plane" or q.get("track")) and S.rd.kind == "vid" and q.get("track", True):
            q["_H"] = S._track(q)
        if q.get("follow") and head0:
            q["_h0"] = head0
        keep = film.pt.sky(im) if q.get("hide") else None
        ims = [im]
        for it in [q] + ([{**q, "behind": False, "hide": None}] if q.get("behind") or q.get("hide") else []):
            x = im.copy()
            S.write(x, it, j / p["fps"], C, idx, hd, person, keep)
            ims.append(x)
        out.append((k, t, word, *judge(ims, q, face, tag)))
    S.rd.close()
    return out


def judge(ims, q, face, tag=None):
    H, W = ims[0].shape[:2]
    m = (np.abs(ims[1].astype(np.int16) - ims[0]).max(2) > 46).astype(np.uint8)
    m = cv.morphologyEx(m, cv.MORPH_OPEN, np.ones((3, 3), np.uint8))
    ys, xs = np.nonzero(m)
    bad = []
    if len(xs) < 40:
        return None, [("△", "量不到这个字（太淡或全被挡住），自己看一眼")]
    box = [xs.min() / W, ys.min() / H, xs.max() / W, ys.max() / H]
    if (box[0] <= .002 or box[2] >= .998) and not q.get("bleed"):
        bad.append(("✗", "字出画了"))
    elif box[2] - box[0] < .6 and (box[0] < .03 or box[2] > .97) and not q.get("bleed"):
        bad.append(("△", "小字太靠边，往中间收"))
    if box[1] < .07:
        bad.append(("△", "太靠上，会给手机顶栏盖住"))
    if box[3] > .80:
        bad.append(("△", "太靠下，会给文案和账号名盖住"))
    if m[round(.52 * H):, round(.88 * W):].any():
        bad.append(("△", "右下角是点赞那排按钮，字往左挪"))
    if tag and m[tag[1]:tag[3], tag[0]:tag[2]].any():
        bad.append(("✗", "跟标注叠在一起，把字放低，或者用 note_y 把标注放高"))
    if face:
        x0, y0, x1, y1 = (max(0, round(v)) for v in face)
        f = m[y0:y1, x0:x1]
        if f.size and f.mean() > .02:
            bad.append(("✗", "字压到脸"))
    if len(ims) == 3:
        full = (np.abs(ims[2].astype(np.int16) - ims[0]).max(2) > 46).sum()
        if full and m.sum() / full < .58:
            bad.append(("✗", f"被挡掉 {100 - 100 * m.sum() / full:.0f}%，看不出是什么字"))
    return box, bad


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


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r.stdout + r.stderr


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
    I, P = float(re.findall(r"I:\s+(-?[\d.]+) LUFS", o)[-1]), float(re.findall(r"Peak:\s+(-?[\d.]+) dBFS", o)[-1])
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
    say("△" if off else "✓", f"{len(p['shots'])} 个镜头，" + (f"没踩在拍子上的：{'、'.join(f'{n} {t:.2f}s' for n, t in off)}" if off else f"每一刀都踩在拍子上（一拍 {beat:.2f} 秒）"))

    # 3 标注
    ai = [s.get("id", str(i)) for i, s in enumerate(p["shots"]) if s.get("ai") and not (s.get("note") or p.get("note"))]
    no = [s.get("id", str(i)) for i, s in enumerate(p["shots"]) if not s.get("ai") and not s.get("note")]
    say("✗" if ai else "✓", "生成的画面都有标注" if not ai else f"这几个镜头写了 ai 却没有标注文字：{'、'.join(ai)}")
    say("△" if no else "✓", "没有标注的镜头（一定要是真的拍到的，不是效果图、不是 AI）：" + ("、".join(no) if no else "没有"))

    # 4 每个字
    L = list(items(p))
    jobs = {}
    for k, x, y, t, q in L:
        if q is not None and y > x:
            jobs.setdefault(k, []).append((x + (.02 if q.get("stick") is True else min(.5, (y - x) * .6)), t, q))        # 粘在画面上会被带走的字，看它一开始在哪里
    with cf.ProcessPoolExecutor(film.workers()) as ex:
        seen = sorted((x for r in ex.map(look, [(a.plan, k, v) for k, v in jobs.items()]) for x in r), key=lambda x: x[1])
    n = 0
    for k, t, word, box, bad in seen:
        for ok, why in bad:
            n += 1
            say(ok, f"{t:5.2f}s「{word}」{why}" + (f"（左 {box[0]:.2f} 上 {box[1]:.2f} 右 {box[2]:.2f} 下 {box[3]:.2f}）" if box else ""))
    if not n:
        say("✓", f"{len(seen)} 个字：没有出画、没有压到脸、没有叠到标注、没有被挡到看不出")
    fast = [(x, t, y - x) for k, x, y, t, q in L if y - x < max(.32, .055 * len(t)) and not (q and q.get("stick") is True)]
    say("△" if fast else "✓", "停得太短的字：" + ("、".join(f"{x:.2f}s「{t}」只有 {d:.2f} 秒" for x, t, d in fast) if fast else "没有"))

    # 5 数字对资料
    said = [v["say"] for v in p.get("sound", {}).get("voice", []) if v.get("say")]
    if a.facts:
        have = numbers(pathlib.Path(a.facts).read_text(encoding="utf-8"))
        mid = {id(q) for q in (q for *_, q in L if q and "count" in q) for r in (r for *_, r in L if r and "count" in r) if 0 <= r["count"][0] - q["count"][1] <= 1 and r is not q}
        miss = {(x, t) for t in [t for *_, t, q in L if id(q) not in mid] + said for x in numbers(t) if x not in have and x != "0"}      # 跑到一半的数字、开头的 0 不算
        say("✗" if miss else "✓", "资料里找不到的数字：" + ("、".join(f"{x}（{t}）" for x, t in sorted(miss)) if miss else "没有，画面和口播的数字都对得到"))
    else:
        say("△", "没有给 --facts，数字没有对过资料")
    ban = [w for w in p.get("ban", []) if w.strip()]
    hit = sorted({(w, t) for w in ban for t in [t for *_, t, _ in L] + said + [str(s.get("note", "")) for s in p["shots"]] if w.lower() in t.lower()})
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
