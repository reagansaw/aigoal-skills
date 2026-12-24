"""弹指转场：主持人打一下响指，世界换掉。出一段影片，当一个镜头放进 plan.json。不用抠人，不用点数。
  fall  连人带背景往上甩走，沿着外墙一路掉到底，穿过一层雾，落在空地。人在楼上、下一段讲「还没建好」用这个
  burn  从手指那一点烧开，一圈火边扫过去，后面就是另一个世界（夜景的楼、片尾）
同一支片两次弹指，两次用不同的做法。怎样挑、怎样接看 references/cuts.md「弹指转场」。

  python3 snap.py fall --from 走路.mp4 --at 5.68 --finger .28 .48 --wall 外墙.jpg --to 空地起楼.mp4 --bpm 126 --beats 8 --out 素材/弹指_掉下.mp4
  python3 snap.py burn --from 结尾.mp4 --at 9.24 --finger .31 .53 --to 夜景.mp4 --bpm 126 --beats 9 --color "#ff7a3c" --out 素材/弹指_烧开.mp4

--at     手指弹开那一刻，是素材第几秒。看声音波形最尖那一下，或者一格一格看；要在手变成别的手势之前
--finger 手指在画面哪里，左上角是 0 0，右下角是 1 1。用 film.py --grid 量
--wall   外墙的正面照片，或者影片加 --wall-at 秒。只要窗和墙那一块，用 --wall-box 左 上 右 下 裁出来，不要拍到天空和地
--draft  一半大小，先看"""
import argparse
import json
import pathlib
import subprocess

import cv2 as cv
import numpy as np

FPS, TAIL = 30, 3                                              # 多出 3 格：film.py 接镜头的时候不会读到尽头
MIST = np.float32([.93, .90, .86])
sm = lambda a: np.clip(a, 0, 1) ** 2 * (3 - 2 * np.clip(a, 0, 1))


class Clip:
    """照时间拿画面。只往前走，看过的就放掉：8GB 的电脑也够用。照片会一直停着。"""

    def __init__(s, path, w, h):
        s.size, s.keep, s.still = (w, h), {}, None
        if not pathlib.Path(path).exists():
            raise SystemExit(f"找不到 {path}")
        if pathlib.Path(path).suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"):
            s.still, s.fps, s.n = s.fit(cv.imdecode(np.fromfile(path, np.uint8), cv.IMREAD_COLOR)), 25., 10 ** 6
            return
        s.cap, s.next = cv.VideoCapture(str(path)), 0
        s.fps, s.n = s.cap.get(cv.CAP_PROP_FPS) or 25., int(s.cap.get(cv.CAP_PROP_FRAME_COUNT))
        if s.n < 2:
            raise SystemExit(f"读不到 {path}")

    def fit(s, im):
        w, h = s.size
        k = max(w / im.shape[1], h / im.shape[0])
        im = cv.resize(im, (max(w, round(im.shape[1] * k)), max(h, round(im.shape[0] * k))), interpolation=cv.INTER_AREA if k < 1 else cv.INTER_CUBIC)
        y, x = (im.shape[0] - h) // 2, (im.shape[1] - w) // 2
        return im[y:y + h, x:x + w]

    def go(s, t):
        """先跳到第几秒，前面的不用读。"""
        if s.still is None:
            s.next = min(s.n - 1, max(0, round(t * s.fps)))
            s.cap.set(cv.CAP_PROP_POS_FRAMES, s.next)
        return s

    def frame(s, i):
        if s.still is not None:
            return s.still
        i = min(max(0, i), s.n - 1)
        while s.next <= i:
            ok, im = s.cap.read()
            if not ok:
                s.n = s.next                                   # 档案讲的格数有时多一两格
                i = max(s.keep)
                break
            s.keep[s.next] = s.fit(im)
            s.next += 1
        for k in [k for k in s.keep if k < i - 12]:
            del s.keep[k]
        return s.keep[max((k for k in s.keep if k <= i), default=min(s.keep))]

    def at(s, a, b=None):
        """第 a 秒的画面；给了 b 就是 a 到 b 这一小段平均起来，走得快自然会糊。"""
        n = 5 if b is not None and (b - a) * s.fps > .8 else 1
        out = 0
        for t in np.linspace(a, b, n) if n > 1 else [a]:
            p = t * s.fps
            i, f = int(p), p - int(p)
            x = s.frame(i).astype(np.float32)
            out = out + (x if f < .02 or n > 1 else x * (1 - f) + s.frame(i + 1).astype(np.float32) * f)
        return out / n / 255


def spark(out, dist, S, t, sec, size, grow):
    """手指弹开那一点光。"""
    return out + (np.exp(-(dist / (size * S * (1 + grow * t))) ** 2) * (1 - t / sec))[..., None] * np.float32([.65, .88, 1]) * .95 if t < sec else out


def fall(a, w, h, S, B, N, dist):
    me, land = Clip(a.src, w, h).go(a.at - .1), Clip(a.to, w, h).go(a.start)
    if a.wall_at is not None:
        c = cv.VideoCapture(a.wall)
        c.set(cv.CAP_PROP_POS_MSEC, a.wall_at * 1000)
        f = c.read()[1]
    else:
        f = cv.imdecode(np.fromfile(a.wall, np.uint8), cv.IMREAD_COLOR) if pathlib.Path(a.wall).exists() else None
    if f is None:
        raise SystemExit(f"读不到外墙 {a.wall}。影片要加 --wall-at 秒")
    if a.wall_box:
        x0, y0, x1, y1 = (round(v * k) for v, k in zip(a.wall_box, (f.shape[1], f.shape[0]) * 2))
        f = f[y0:y1, x0:x1]
    f = cv.resize(f, (w, round(w * f.shape[0] / f.shape[1])), interpolation=cv.INTER_CUBIC).astype(np.float32) / 255
    f = np.clip(cv.addWeighted(f, 1.5, cv.GaussianBlur(f, (0, 0), 3 * S), -.5, 0), 0, 1)
    k = max(2, round(a.screens * h / len(f)))
    wall = np.concatenate([f if i % 2 == 0 else f[::-1] for i in range(k)], 0)           # 一正一反接起来，楼层线对得上
    n, D0, D1 = len(wall), .10, (a.land - .05) * B             # 开始掉、落到地（早拍子一格多一点）
    total = h + n                                              # 一条长画：人、墙、空地
    T = a.beats * B
    end = land.n / land.fps - .05 if land.still is None else a.start + T
    keys = json.loads(a.map) if a.map else None
    if keys:
        kt, kv = [x * B for x, _ in keys], [v for _, v in keys]
    elif end - a.start > 3 and T > D1 + 1.4:                   # 落地那一刻慢，然后一下子走起来
        kt, kv = [0, D1 - .25, D1, D1 + .5, T * .91, T], [a.start + v for v in (.1, .34, .55, 1.75)] + [a.start + .86 * (end - a.start), end]
    else:
        kt, kv = [0, D1, T], [a.start, a.start + .1 * (end - a.start), end]
    when = lambda t: float(np.interp(t, kt, kv))

    def pos(t):
        u = float(np.clip((t - D0) / (D1 - D0), 0, 1))
        return total * (u if u in (0, 1) else .18 * u ** 2 + .82 * u ** 2.4 / (u ** 2.4 + (1 - u) ** 1.7))
    Y = np.arange(h, dtype=np.float32)

    def strip(at, top, low):
        o = np.zeros((h, w, 3), np.float32)
        for src, y in ((top, 0), (wall, h), (low, h + n)):
            y = int(y - at)
            y0, y1 = max(0, y), min(h, y + len(src))
            if y1 > y0:
                o[y0:y1] = src[y0 - y:y1 - y]
        g = Y + at
        e = np.exp(-((g - (h + n)) / (.187 * h)) ** 2)[:, None, None]          # 墙尾淡进雾里，再出来就是空地
        o = o * (1 - e) + MIST * e
        return o * (1 - .75 * np.exp(-((g - h) / (.10 * h)) ** 2)[:, None, None])         # 她脚下那块楼板，一道暗
    for i in range(N):
        t = i / FPS
        low = land.at(when(t), when(t + .6 / FPS))
        if t >= D1:
            yield low
            continue
        top, p0, p1 = me.at(a.at + min(t, .28)), pos(t), pos(t + .26 / FPS)
        J = int(np.clip((p1 - p0) / (9 * S), 1, 60))
        out = sum(strip(p0 + (p1 - p0) * j / J, top, low) for j in range(J)) / J
        u = np.sin(np.pi * np.clip((t - D0) / (D1 - D0), 0, 1))
        M = cv.getRotationMatrix2D((w / 2, h / 2), 3.2 * u, 1 + .07 * np.sin(np.pi * np.clip(t / .2, 0, 1)) + .10 * u)
        yield spark(cv.warpAffine(out.astype(np.float32), M, (w, h), borderMode=cv.BORDER_REFLECT), dist, S, t, .1, 70, 5)


def burn(a, w, h, S, B, N, dist):
    me, new = Clip(a.src, w, h).go(a.at - .1), Clip(a.to, w, h).go(a.start)
    c = a.color.lstrip("#")
    col = np.float32([int(c[i:i + 2], 16) for i in (4, 2, 0)]) / 255
    rng = np.random.default_rng(4)
    fog = lambda k: cv.resize(rng.random((int(h // k) + 2, int(w // k) + 2)).astype(np.float32), (w, h), interpolation=cv.INTER_CUBIC) - .5
    nz = (fog(150 * S) * 170 + fog(46 * S) * 90 + fog(12 * S) * 34) * S         # 烧开的边不是圆的
    fx, fy = a.finger[0] * w, a.finger[1] * h
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    ux, uy = (xx - fx) / dist, (yy - fy) / dist
    far = 2250 * S
    R = lambda t: far * (1 - (1 - np.clip(t / .62, 0, 1)) ** 2.2)
    K = 900                                                    # 火星：边烧到哪里，哪里才飞起来
    ang, r0, sp = rng.uniform(0, 2 * np.pi, K), rng.uniform(.02, 1, K) ** .7 * 2000 * S, rng.uniform(120, 620, K) * S
    life, sz = rng.uniform(.35, 1.1, K), rng.uniform(1, 3.6, K) * S
    born = .62 * (1 - (1 - np.clip(r0 / far, 0, 1)) ** (1 / 2.2))
    end = new.n / new.fps - .1 if new.still is None else 1e6
    pace = min(.72, max(.05, (end - a.start) / (a.beats * B + .15)))
    for i in range(N):
        t = i / FPS
        T = a.start + t * pace
        z = 1.2 - .2 * sm(t / (a.beats * B))                   # 新的世界慢慢退开，落定还在动
        out = cv.warpAffine(new.at(T), np.float32([[z, 0, (1 - z) * w / 2], [0, z, (1 - z) * h * .6]]), (w, h))
        if t < 1.7:
            r, d = R(t + .012), dist + nz
            if r < far:
                gone = sm((r - d) / (26 * S))[..., None]
                out = me.at(min(a.at + t, a.at + a.hold)) * (1 - gone) + out * gone
                e, e2 = np.exp(-((r - d) / (15 * S)) ** 2)[..., None], np.exp(-((r - d) / (85 * S)) ** 2)[..., None]
                out = out + e * (col * .95 + .22) + e2 * col * .3
                amp = 46 * S * np.exp(-((dist - r - 20 * S) / (95 * S)) ** 2) * max(0, 1 - t / .8)      # 边上的空气扭一下，红蓝分开一点
                out = np.dstack([cv.remap(out[..., c].astype(np.float32), (xx - ux * amp * f).astype(np.float32), (yy - uy * amp * f).astype(np.float32), cv.INTER_LINEAR, borderMode=cv.BORDER_REFLECT) for c, f in ((0, .75), (1, 1), (2, 1.25))])
            fire = np.zeros((h, w, 3), np.float32)
            for j in range(K):
                s = t - born[j]
                if 0 < s < life[j]:
                    rr, v = r0[j] + sp[j] * (1 - np.exp(-2.2 * s)) / 2.2, sp[j] * np.exp(-2.2 * s) * .035
                    x, y, f = fx + np.cos(ang[j]) * rr, fy + np.sin(ang[j]) * rr - 60 * S * s * s, (1 - s / life[j]) ** 1.2
                    cv.line(fire, (int(x), int(y)), (int(x + np.cos(ang[j]) * v), int(y + np.sin(ang[j]) * v)), tuple(float(q) for q in (col + .25) * f * 1.3), max(1, round(sz[j])), cv.LINE_AA)
            out = spark(out + fire + cv.GaussianBlur(fire, (0, 0), 7 * S) * 1.1, dist, S, t, .12, 95, 4)
        yield out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("how", choices=["fall", "burn"])
    ap.add_argument("--from", dest="src", required=True, help="主持人弹指那段影片")
    ap.add_argument("--at", type=float, required=True, help="弹开那一刻，素材第几秒")
    ap.add_argument("--finger", type=float, nargs=2, required=True, metavar=("X", "Y"))
    ap.add_argument("--to", required=True, help="换到哪里：影片或照片")
    ap.add_argument("--start", type=float, default=0., help="新画面从素材第几秒开始")
    ap.add_argument("--bpm", type=float, required=True)
    ap.add_argument("--beats", type=float, default=8)
    ap.add_argument("--out", required=True)
    ap.add_argument("--draft", action="store_true")
    ap.add_argument("--wall", help="fall：外墙")
    ap.add_argument("--wall-at", type=float)
    ap.add_argument("--wall-box", type=float, nargs=4, metavar=("左", "上", "右", "下"))
    ap.add_argument("--screens", type=float, default=7.2, help="fall：外墙有几个画面那么高，越多掉得越快")
    ap.add_argument("--land", type=float, default=2, help="fall：第几拍落地")
    ap.add_argument("--map", help='fall：空地那段自己排快慢，[[第几拍, 素材第几秒], …]')
    ap.add_argument("--color", default="#ff7a3c", help="burn：火边的颜色，跟 plan 的 tint 一样")
    ap.add_argument("--hold", type=float, default=.12, help="burn：弹开以后，人还动几秒就停住。手马上变别的手势就写小一点")
    a = ap.parse_args()
    if a.how == "fall" and not a.wall:
        ap.error("fall 要给 --wall 外墙")
    if a.how == "fall" and a.beats <= a.land:
        ap.error("--beats 要比 --land 多，落地以后才有画面")
    if not all(0 <= v <= 1 for v in a.finger):
        ap.error("--finger 是 0 到 1，不是像素")
    S, B = .5 if a.draft else 1., 60 / a.bpm
    w, h = int(1080 * S), int(1920 * S)
    N = round(a.beats * B * FPS) + TAIL
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    dist = np.hypot(xx - a.finger[0] * w, yy - a.finger[1] * h) + 1e-3
    pathlib.Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{w}x{h}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-crf", "12", "-preset", "fast", "-pix_fmt", "yuv420p", a.out], stdin=subprocess.PIPE)
    for im in (fall if a.how == "fall" else burn)(a, w, h, S, B, N, dist):
        p.stdin.write((np.clip(im, 0, 1) * 255).astype(np.uint8).tobytes())
    p.stdin.close()
    if p.wait():
        raise SystemExit("ffmpeg 写不出影片")
    sec = round(a.beats * B, 3)
    shot = {"id": "弹指", "src": pathlib.Path(a.out).name, "map": [[0, 0], [sec, sec]], "beats": a.beats, "cut": "cut", "ai": True, "hype": 1,
            "hit": [{"on": 0, "power": .35 if a.how == "fall" else .5, "glitch": 0, "light": 0}] + ([{"on": a.land, "power": .7, "glitch": 0, "light": .2}] if a.how == "fall" else [])}
    k = max(1, min(7, int(a.at / B)))                          # 上一个镜头：照原速、不加运镜，最后一格刚好是弹开那一格，人才不会跳一下
    before = {"id": "弹指前", "src": pathlib.Path(a.src).name, "map": [[0, round(a.at - k * B, 3)], [round(k * B, 3), a.at]], "beats": k, "drift": 0, "ai": True}
    print(f"{a.out}  {N / FPS:.2f} 秒\n上一个镜头要用原速，刚好停在素材第 {a.at:.2f} 秒，不加 cam。两个一起贴进 plan.json（beats 可以改，map 要跟着改）：\n" + "\n".join(json.dumps(x, ensure_ascii=False) for x in (before, shot)))


if __name__ == "__main__":
    main()
