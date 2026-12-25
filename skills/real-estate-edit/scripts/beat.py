#!/usr/bin/env python3
"""量一首歌：一分钟几拍、第一拍在第几秒、哪几小节重、鼓在哪里停、在哪里「掉下来」（drop）。运镜、转场、大字踩拍都靠这张表。
  python3 beat.py 歌.mp3                 自己量
  python3 beat.py 歌.mp3 --bpm 120       叫 AI 做 120 拍的歌：在 120 附近找它真正几拍（通常差一两拍，差四拍也有）
  python3 beat.py 歌.mp3 --beats 8 24    把第 8 到第 24 秒每一拍的轻重列出来
  python3 beat.py 歌.mp3 --plan plan.json --drop 名字     让鼓刚好在「名字」那个镜头打下来，印出可以直接贴的 arrange
  python3 beat.py 歌.mp3 --drop 8.5 --len 21.5          还没有剪辑单，就写名字在第几秒、全片几秒
量出来的数字填进 plan.json：bpm，还有 sound.music.arrange（每一段的头尾都落在小节线上，头放在小节线前 0.03 秒：刀比鼓早一格，落地那一刻刚好踩到）。需要 ffmpeg、numpy。"""
import argparse
import json
import pathlib
import subprocess
import sys

import numpy as np

R, HOP, N = 22050, 256, 1024


def load(song):
    return np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-i", str(song), "-ac", "1", "-ar", str(R), "-f", "f32le", "-"], capture_output=True, check=True).stdout, np.float32)


def onsets(x):
    """每一刻「有没有东西打下来」：低音和全部频率各算一半。"""
    F = np.abs(np.fft.rfft(np.lib.stride_tricks.sliding_window_view(x, N)[::HOP] * np.hanning(N), axis=1))
    rise = lambda m: np.maximum(np.diff(np.log1p(m * 20), axis=0), 0).sum(1)
    low, full = rise(F[:, 1:8]), rise(F)
    e = low / low.max() + full / full.max()
    return e - e.mean()


def hits(x):
    """只看大鼓和小鼓打下去的那一刻，不看镲：镲常常打在半拍上，又很大声，会把人骗去半拍。回传 (第几秒, 打多重)。"""
    n, h, both = 512, 64, 0.
    F = np.abs(np.fft.rfft(np.lib.stride_tricks.sliding_window_view(x, n)[::h] * np.hanning(n), axis=1))
    fr = np.fft.rfftfreq(n, 1 / R)
    for a, b in ((35, 130), (200, 2500)):
        e = np.sqrt((F[:, (fr >= a) & (fr < b)] ** 2).sum(1))
        d = np.maximum(e[4:] - e[:-4], 0)
        both = both + d / (np.percentile(d, 99) + 1e-9)
    t = (np.arange(len(both)) + 2) * h / R + n / 2 / R
    return t, np.minimum(both, 2.)


def on_drum(t, e, b, p):
    """照这个拍速、这个第一拍数下去，每一拍前后 0.045 秒里鼓打多重，减掉平常那么重。"""
    ph = ((t - p) * b / 60 + .5) % 1 - .5
    near = np.abs(ph) * 60 / b < .045
    return float(e[near].mean() - e[~near].mean())


def strength(x, bpms):
    """照这个拍速数下去，每一拍有多少东西刚好打在上面。写错拍速的歌，这个数字会掉到零附近。"""
    e = onsets(x)
    fr, idx = R / HOP, np.arange(len(e))
    return [max(np.interp(np.arange(p, len(e), 60 / b * fr), idx, e).mean() for p in np.arange(0, 60 / b * fr, 1)) for b in bpms]


def off_beat(song, cuts, bpm, arrange=None, speed=1.):
    """剪辑单写的拍速对不对、每一刀离真正的鼓差几秒。回传 (歌真正几拍, 写的那个对不对, [每一刀差几秒])。"""
    x = load(song)
    real, t0, _ = measure(x)
    near = min((bpm / speed * k for k in (.5, 1, 2)), key=lambda b: abs(b - real))
    a, b = strength(x, [real, near])
    right = abs(near - real) < .12 or b > .72 * a                            # 差 0.12 拍，一分钟才歪掉 0.05 秒
    beat, out = 60 / real, []
    segs, t = [], 0.
    for u, v in arrange or [[0, len(x) / R]]:
        segs.append((t, t + (v - u) / speed, u))
        t = segs[-1][1]
    for c in cuts:
        for u, v, a in segs:
            if u <= c < v + .001:
                k = (a + (c - u) * speed - t0) / beat
                out.append((k - round(k)) * beat / speed)
                break
    return real * speed, right, out


def measure(x, bpm=None):
    """回传 bpm、第一拍、每一拍 [秒, 低音打多重, 中高音打多重, 有多响]（重的程度：1 = 全曲最重那几下）。"""
    F = np.abs(np.fft.rfft(np.lib.stride_tricks.sliding_window_view(x, N)[::HOP] * np.hanning(N), axis=1))
    rise = lambda m: np.maximum(np.diff(np.log1p(m * 20), axis=0), 0).sum(1)
    low, full = rise(F[:, 1:8]), rise(F)
    e = low / low.max() + full / full.max()                             # 每一刻「有没有东西打下来」
    e -= e.mean()
    fr, idx = R / HOP, np.arange(len(e))
    score = lambda b, p: np.interp(np.arange(p, len(e), 60 / b * fr), idx, e).mean()
    tempi = np.arange(bpm * .95, bpm * 1.05, .1) if bpm else np.arange(84, 150, .1)       # 写了 bpm 也只是附近找：AI 出的歌不会刚好照你叫的拍子
    _, b, ph = max((score(b, p), b, p) for b in tempi for p in np.arange(0, 60 / b * fr, 2))
    fine = lambda b: max((score(q, p), q, p) for q in np.arange(b - .15, b + .16, .02) for p in np.arange(0, 60 / q * fr, 1))
    ways, (T, E) = [], hits(x)
    for c in (b,) if bpm else [c for c in (b, b * 1.5, b / 1.5) if 84 <= c < 150]:                                # 三拍当两拍数，也会数得很顺：看哪一种每一拍都真的有鼓
        _, c, ph = fine(c)
        first = ph / fr + N / 2 / R * .35                                # 一格分析窗有 46 毫秒宽，打下去那一刻在窗的后面一点
        a, z = on_drum(T, E, c, first), on_drum(T, E, c, first + 30 / c)
        ways.append((max(a, z), c, (first + 30 / c) % (60 / c) if z > 1.15 * max(a, 0) + .01 else first))        # 数到半拍上去了：鼓在两格中间，就移过去
    _, b, t0 = max(ways, key=lambda w: w[0] * (1 if w[1] == ways[0][1] else .87))
    beat = 60 / b
    P = F ** 2
    env = {k: np.sqrt(P[:, i:j].sum(1)) for k, (i, j) in {"low": (1, 7), "mid": (24, 200), "all": (1, 400)}.items()}
    jump = {k: np.maximum(v[4:] - np.minimum(v[:-4], v[2:-2]), 0) for k, v in env.items()}
    out = []
    for t in np.arange(t0, len(x) / R - .05, beat):
        i = int((t - .035) * fr)
        w = slice(max(0, i - 4), max(1, i + 7))
        out.append([t, float(jump["low"][w].max(initial=0)), float(jump["mid"][w].max(initial=0)), float(env["all"][max(0, int(t * fr)):int((t + beat) * fr)].mean() if int(t * fr) < len(P) else 0)])
    q = np.array(out)
    for c in (1, 2, 3):
        q[:, c] /= np.percentile(q[:, c], 96) + 1e-9
    return b, t0, np.minimum(q, [1e9, 1, 1, 1])


def turns(q):
    """鼓停下来的拍子（一段一段）、和重新打下来的那一拍。"""
    quiet = q[:, 1] < .30
    out, i = [], 0
    while i < len(q):
        if not quiet[i]:
            i += 1
            continue
        j = i
        while j < len(q) and quiet[j]:
            j += 1
        if j - i >= 2:
            out.append((q[i, 0], q[j, 0] if j < len(q) else None, j - i))
        i = j
    return out


def bar_of(q):
    """每小节的第一拍是四拍里的哪一拍（0–3）：鼓停、鼓打回来，几乎都在小节线上。"""
    w = np.zeros(4)
    for s, e, n in turns(q):
        for t in (s, e):
            if t is not None:
                w[int(np.abs(q[:, 0] - t).argmin()) % 4] += 1 + (t == e)
    lone = [i for i in range(2, len(q) - 2) if q[i, 1] > .3 and q[i - 2:i, 1].max() < .25]         # 前面停过、忽然一下
    for i in lone:
        w[i % 4] += 1
    if w.max() < 2:                                                     # 从头到尾一样的歌：看哪一拍的低音最重
        w = np.array([q[k::4, 1].mean() for k in range(4)])
    return int(w.argmax())


def cut_song(q, k0, beat, song, drop, length, at=None):
    """片子第 drop 秒鼓要整个打下来，全片 length 秒：歌从哪里剪到哪里。回传 arrange、歌的那一下在第几秒、提醒。"""
    i_of = lambda t: int(np.abs(q[:, 0] - t).argmin())
    N, tail, warn = round(drop / beat), length - drop, []
    if abs(drop - N * beat) > .03:
        warn.append(f"第 {drop:.2f} 秒不在拍子上，最近的是 {N * beat:.2f} 秒。先把前面的镜头改成整拍，再跑一次")
    c = [(s, e, n) for s, e, n in turns(q) if e and n >= 2]
    full = lambda i: float(np.minimum(q[i:i + 4, 1], 1).mean() + np.minimum(q[i:i + 4, 3] / (np.percentile(q[:, 3], 95) + 1e-9), 1).mean()) / 2 if i + 4 <= len(q) else 0.        # 打下来以后四拍有多满：1 = 全曲最满
    if at is not None:
        e = q[i_of(at), 0]
        c = [x for x in c if abs(x[1] - e) < beat / 2] or [(e, e, 0)]
    if not c:
        warn.append("这首歌一开始就有鼓，名字前面没有东西可以停，砸下来不明显。换一首，或者把前面镜头的 hype 写低")
        e = next((q[i, 0] for i in range(k0, len(q), 4) if i >= N), q[k0, 0])
        c = [(e, e, 0)]
    best = None
    for s, e, m in c:                                                   # 每一次「打下来」试两种接法，挑最不勉强的
        i, B = i_of(e), m // 4
        src = 4 * max(1, B - 1)                                         # 不够长就把前面几小节再放一次。最后一小节多半在往上爬，不重复，不然像打了两次
        weak = 4 * (1 - full(i)) + (1. if song - e < tail else 0)        # 打下来不够满的、后面歌不够长的，都往后排
        k = max(0, -(-(N - 4 * B) // src))
        ways = [(1.3 * max(0, 1 - m / max(1, N)) + weak, "直放")] if i >= N else []
        ways += [(k * (.35 if B > 2 else .95) + weak, "重复")] if B and k else []
        best = min([best or (99, "", c[0], 0)] + [(w, how, (s, e, m), i) for w, how in ways], key=lambda x: x[0])
    how, (s, e, m) = best[1], best[2]
    i, segs = i_of(e), []
    if how == "重复":
        B = m // 4
        lead, need = 4 * B, N - 4 * B
        lo, hi = i - 4 * B, i - 4 * B + 4 * max(1, B - 1)
        while need > 0:
            k = min(need, hi - lo)
            segs.insert(0, [q[hi - k, 0], q[hi, 0]])
            need -= k
        if len(segs) > 3:
            warn.append(f"前面同一段要重复 {len(segs)} 次，会闷：名字早一点出来，或者换一首前奏长一点的歌")
    else:
        lead = min(N, i)
        if N > lead:
            warn.append(f"歌在那一下前面只有 {i * beat:.1f} 秒，不够用：名字早 {(N - lead) * beat:.1f} 秒出来，或者换一下重击（--at）、换一首歌")
    end = e + tail
    if end > song - .05:                                                # 歌不够长：在小节线剪断，回到打下来那一刻再放
        last = e + int((song - .3 - e) / (4 * beat)) * 4 * beat
        segs.append([q[i - lead, 0], last])
        left = tail - (last - e)
        while left > .01 and last > e:
            k = min(left, last - e)
            segs.append([e, e + k])
            left -= k
        warn.append(f"歌不够长，第 {drop + last - e:.1f} 秒起会再放一次鼓最满那一段")
    else:
        segs.append([q[i - lead, 0], end])
    segs[-1][1] += .15                                                  # 尾巴留一点给淡出
    return [[round(max(0, a - .03), 2), round(b - .03, 2)] for a, b in segs], e, warn


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("song")
    ap.add_argument("--bpm", type=float)
    ap.add_argument("--beats", nargs=2, type=float, metavar=("从", "到"))
    ap.add_argument("--plan", help="plan.json：镜头长度从这里拿")
    ap.add_argument("--drop", help="鼓要在哪里打下来：镜头的 id，或者片子第几秒")
    ap.add_argument("--len", type=float, help="全片几秒（有 --plan 就不用写）")
    ap.add_argument("--at", type=float, help="指定用歌里第几秒那一下（不写就自己挑）")
    a = ap.parse_args()
    if not pathlib.Path(a.song).exists():
        ap.error(f"找不到这首歌：{a.song}")
    x = load(a.song)
    bpm, t0, q = measure(x, a.bpm)
    beat = 60 / bpm
    k0 = bar_of(q)
    if a.bpm and abs(bpm - a.bpm) > .3:
        print(f"△ 你写 {a.bpm:g} 拍，这首歌真正是 {bpm:.2f} 拍。plan.json 的 bpm 要写 {bpm:.2f}，照 {a.bpm:g} 排，一分钟以后会歪掉 {abs(60 - 60 * a.bpm / bpm):.1f} 秒")
    if a.drop:
        ids, t = {}, 0.
        if a.plan:
            p = json.loads(pathlib.Path(a.plan).read_text(encoding="utf-8"))
            for s in p["shots"]:
                ids[s["id"]] = t
                t += s["sec"] if "sec" in s else s["beats"] * 60 / p.get("bpm", 120)
            if abs(p.get("bpm", 120) - bpm) > .3:
                print(f"△ 剪辑单写 {p.get('bpm', 120)} 拍，歌量到 {bpm:.2f} 拍。先把 bpm 改对，镜头长度会跟着变")
        try:
            drop = ids[a.drop] if a.drop in ids else float(a.drop)
        except ValueError:
            ap.error(f"剪辑单里没有「{a.drop}」这个镜头。有：{'、'.join(ids) or '（要加 --plan plan.json）'}")
        length = a.len or t
        if length <= drop:
            ap.error("要知道全片几秒：加 --plan plan.json，或者 --len 秒数")
        segs, e, warn = cut_song(q, k0, beat, len(x) / R, drop, length, a.at)
        print(f"片子第 {drop:.2f} 秒（第 {drop / beat:.0f} 拍）＝ 歌的第 {e:.2f} 秒，鼓整个打下来。全片 {length:.1f} 秒。")
        for w in warn:
            print("△ " + w)
        print("贴进 plan.json 的 sound.music：")
        print(f'  "arrange": {json.dumps(segs)}, "fade": 0.6' + (', "fade_in": 1' if q[int(np.abs(q[:, 0] - segs[0][0] - .03).argmin()), 3] > .35 else ""))
        return
    print(f"{a.song}：{len(x) / R:.1f} 秒，一分钟 {bpm:.2f} 拍（一拍 {beat:.3f} 秒，一小节 {4 * beat:.2f} 秒），第一拍在 {t0:.2f} 秒，小节线在 {q[k0, 0]:.2f} 秒、{q[k0 + 4, 0]:.2f} 秒……")
    if a.beats:
        print("  秒     低音鼓                 拍手 / 小鼓            响度      （┃ = 小节线）")
        for i, (t, l, m, v) in enumerate(q):
            if a.beats[0] <= t < a.beats[1]:
                print(f"{'┃' if i % 4 == k0 else ' '}{t:6.2f}   {'█' * round(l * 18):18s}   {'▒' * round(m * 18):18s}   {'·' * round(v * 12)}")
        return
    print("小节  从–到（秒）      鼓            响度")
    for i in range(k0, len(q) - 3, 4):
        l, v = q[i:i + 4, 1].mean(), q[i:i + 4, 3].mean()
        print(f"{i // 4 + 1:3d}  {q[i, 0]:6.2f}–{q[i, 0] + 4 * beat:6.2f}   {'█' * round(l * 14):14s}{'·' * round(v * 14)}")
    for s, e, n in turns(q):
        print(f"鼓停：{s:.2f} 秒起停 {n} 拍" + (f"，{e:.2f} 秒打回来（drop：最重要的画面放这一拍）" if e else "，到完"))
    best = sorted(q, key=lambda r: -(r[1] + .5 * r[2]))[:10]
    print("最重的几下（shake、大字放这里）：" + "、".join(f"{r[0]:.2f}" for r in sorted(best, key=lambda r: r[0])))
    print("鼓重的小节放 hype，鼓轻的放讲话。arrange 写法：[[从, 到], …]，头尾都用上面的小节线减 0.03。")


if __name__ == "__main__":
    main()
