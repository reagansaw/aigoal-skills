#!/usr/bin/env python3
"""横的影片（发展商动画、横拍的航拍）→ 竖的镜头。
  python3 wide.py shots 动画.mp4 --out 看片/            找出每个镜头从几秒到几秒，每个镜头排 5 格，画上「中间 / 左 / 右」三个竖框
  python3 wide.py cut   剪单.json                       照剪单裁出竖的镜头（可以一边播一边把框移过去）
  python3 wide.py cut   剪单.json --sheet 看.jpg --dry   只看每段的头、中、尾裁得好不好，不出影片
剪单.json：
  {"src": "官方动画.mp4", "out": "素材", "cuts": [
    {"id": "泳池", "in": 83.7, "to": 85.9, "keys": [[0, 0.2], [1, 0.5]]},
    {"id": "地图", "in": 146, "to": 155, "keys": [[0, 0.45, 0.5, 1.3], [0.5, 0.6, 0.55, 1.3], [1, 0.78, 0.6, 1.3]]}]}
keys：[走到几成, 框中心 x, 框中心 y（默认 .5）, 放大（默认 1 = 框跟画面一样高）]。第一个数写 0–1 是走到几成，也可以直接写原片第几秒。只写一个就不动。
画面角落印着的项目名、标签、logo：把框移开，或放大一点把那个角裁掉；裁不掉的那几秒不要用。
要 4K 才经得起裁：1080p 的横片裁成竖的只剩 607 像素宽，会糊。需要 ffmpeg、opencv-python、numpy。"""
import argparse
import concurrent.futures as cf
import json
import os
import pathlib
import subprocess
import sys

import cv2 as cv
import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from property_type import imwrite  # noqa: E402

W, H = 1080, 1920
X264 = ["-c:v", "libx264", "-preset", "fast", "-crf", "14", "-pix_fmt", "yuv420p", "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709"]


def probe(p):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,r_frame_rate:format=duration", "-of", "json", str(p)], capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f"{'这段影片打不开' if pathlib.Path(p).exists() else '找不到这段影片'}：{p}")
    r = json.loads(r.stdout)
    a, b = map(int, r["streams"][0]["r_frame_rate"].split("/"))
    return r["streams"][0]["width"], r["streams"][0]["height"], a / b, float(r["format"]["duration"])


def read(p, t, n, w, h, extra=()):
    """从第 t 秒开始读 n 格，回传一格一格的 BGR。"""
    vf = ",".join([*extra, f"scale={w}:{h}:flags=area:in_color_matrix=bt709:out_range=full"])
    q = subprocess.Popen(["ffmpeg", "-v", "fatal", "-ss", f"{t:.4f}", "-i", str(p), "-an", "-vf", vf, *(["-frames:v", str(n)] if n else []), "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], stdout=subprocess.PIPE)
    while True:
        b = q.stdout.read(w * h * 3)
        if len(b) < w * h * 3:
            break
        yield np.frombuffer(b, np.uint8).reshape(h, w, 3)
    q.stdout.close()
    q.wait()


def shots(p, out):
    w, h, fps, dur = probe(p)
    out.mkdir(parents=True, exist_ok=True)
    tw, th = 384, round(384 * h / w)
    d, pic, last = [], [], None                                 # 整支只读一次：一边读一边找切点，一边留小图。三分钟的 4K 约一分钟
    for f in read(p, 0, 0, tw, th, ("fps=12.5",)):
        s = cv.resize(f, (160, 90), interpolation=cv.INTER_AREA).astype(np.int16)
        if last is not None:
            d.append(np.abs(s - last).mean())
        last = s
        pic.append(cv.imencode(".jpg", f, [cv.IMWRITE_JPEG_QUALITY, 92])[1])
    d = np.array(d)
    med = np.array([np.median(d[max(0, i - 12):i + 13]) for i in range(len(d))])
    c = []
    for i in np.where(d > np.maximum(9, med * 3.2))[0] + 1:
        if not c or i - c[-1] > 6:
            c.append(int(i))
    S = [x / 12.5 for x in [0, *c, len(pic)]]
    rows = [(i, S[i], S[i + 1]) for i in range(len(S) - 1) if S[i + 1] - S[i] > .4]
    print(f"{w}×{h}，{fps:g} 格，{dur:.1f} 秒，{len(rows)} 个镜头（慢慢溶过去的接点抓不到，看图时留意两个画面叠在一起的那几格）")
    if h * 9 / 16 < 900:
        print(f"△ 裁成竖的只有 {h * 9 / 16:.0f} 像素宽，会糊：跟发展商拿 4K 版")

    def one(q):
        i, x, y = q
        r = []
        for t in np.linspace(x + .12, max(x + .12, y - .2), 5):
            f = cv.imdecode(pic[min(len(pic) - 1, round(t * 12.5))], 1)
            bw = round(th * 9 / 16)
            for c0, col in ((.5, (0, 255, 255)), (.25, (255, 160, 0)), (.75, (0, 140, 255))):
                l = round(c0 * tw - bw / 2)
                cv.rectangle(f, (l, 1), (l + bw, th - 2), col, 1)
            cv.putText(f, f"{i}  {t:.1f}s", (5, 16), 0, .5, (0, 0, 0), 3, cv.LINE_AA)
            cv.putText(f, f"{i}  {t:.1f}s", (5, 16), 0, .5, (0, 255, 255), 1, cv.LINE_AA)
            r.append(f)
        return np.hstack(r)
    im = [one(q) for q in rows]
    for k in range(0, len(im), 9):
        f = out / f"镜头-{k // 9 + 1}.jpg"
        imwrite(f, np.vstack(im[k:k + 9]), 84)
        print("看一眼：", f)
    (out / "镜头.json").write_text(json.dumps([{"n": i, "in": round(x, 2), "to": round(y, 2)} for i, x, y in rows], ensure_ascii=False, indent=1), encoding="utf-8")
    for i, x, y in rows:
        print(f"  {i:>2}  {x:7.2f} – {y:7.2f}  （{y - x:.1f} 秒）")


def path(keys, n, x=0., y=1.):
    """框每一格在哪里：先直线连，再顺一下转角，移动才不会一顿一顿。"""
    K = np.array([[*k, *[.5, .5, 1.][len(k) - 1:]] for k in keys], np.float64)
    if K[:, 0].max() > 1.0001:                                  # 写的是原片第几秒
        K[:, 0] = (K[:, 0] - x) / (y - x)
    if len(K) == 1:
        return np.repeat(K[:, 1:], n, 0)
    u = np.linspace(0, 1, n)
    q = np.stack([np.interp(u, K[:, 0], K[:, i]) for i in (1, 2, 3)], 1)
    if len(K) > 2:
        s = max(2., n * .06)
        r = int(s * 3)
        g = np.exp(-.5 * (np.arange(-r, r + 1) / s) ** 2)
        e = np.concatenate([2 * q[:1] - q[r:0:-1], q, 2 * q[-1:] - q[-2:-r - 2:-1]]) if n > r + 1 else np.pad(q, ((r, r), (0, 0)), "edge")
        q = np.stack([np.convolve(e[:, i], g / g.sum(), "valid") for i in range(3)], 1)
    return q


def tall(f, cx, cy, z):
    h, w = f.shape[:2]
    ch = min(h, w * 16 / 9) / z
    cw = ch * 9 / 16
    x, y = min(max(cx * w - cw / 2, 0), w - cw), min(max(cy * h - ch / 2, 0), h - ch)
    s = H / ch
    return cv.warpAffine(f, np.array([[s, 0, -x * s], [0, s, -y * s]]), (W, H), flags=cv.INTER_LANCZOS4 if s > 1 else cv.INTER_CUBIC, borderMode=cv.BORDER_REPLICATE)


def cut(a):
    base, d, c, dry = a
    cv.setNumThreads(2)
    src = base / c.get("src", d.get("src", ""))
    w, h, fps, dur = probe(src)
    x, y = float(c["in"]), min(float(c["to"]), dur)
    n = max(1, round((y - x) * fps))
    K = path(c.get("keys") or [[0, .5]], n, x, y)
    if dry:
        r = [cv.resize(tall(next(read(src, x + i / fps, 1, w, h)), *K[i]), (270, 480), interpolation=cv.INTER_AREA) for i in (0, n // 2, n - 1)]
        return c["id"], r, w, h, y - x
    out = base / d.get("out", "素材") / f"{c['id']}.mp4"
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".part.mp4")
    ff = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", f"{fps:g}", "-i", "-", "-an", "-vf", "scale=in_range=full:out_range=limited:out_color_matrix=bt709,format=yuv420p", *X264, "-g", "25", "-movflags", "+faststart", str(tmp)], stdin=subprocess.PIPE)
    keep = {}
    for i, f in enumerate(read(src, x, n, w, h)):
        o = tall(f, *K[i])
        if i in (0, n // 2, n - 1):
            keep[i] = cv.resize(o, (270, 480), interpolation=cv.INTER_AREA)
        ff.stdin.write(o.tobytes())
    ff.stdin.close()
    if ff.wait():
        raise RuntimeError(f"{c['id']} 编码失败")
    os.replace(tmp, out)
    return c["id"], [keep[k] for k in sorted(keep)], w, h, y - x


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("do", choices=["shots", "cut"])
    ap.add_argument("file")
    ap.add_argument("ids", nargs="*", help="只裁这几段")
    ap.add_argument("--out", default="看片")
    ap.add_argument("--sheet")
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args()
    if not pathlib.Path(a.file).exists():
        ap.error(f"找不到这个档案：{a.file}")
    if a.do == "shots":
        return shots(pathlib.Path(a.file), pathlib.Path(a.out))
    p = pathlib.Path(a.file).resolve()
    d = json.loads(p.read_text(encoding="utf-8"))
    todo = [(p.parent, d, c, a.dry) for c in d["cuts"] if not a.ids or c["id"] in a.ids]
    rows = []
    with cf.ProcessPoolExecutor(min(3, len(todo) or 1)) as ex:                # 4K 解码吃内存，一次最多三段
        for i, r, w, h, sec in ex.map(cut, todo):
            z = min(h, w * 16 / 9) * 9 / 16
            print(("看" if a.dry else "✓"), i, f"{sec:.1f} 秒", flush=True)
            if z < 900:
                print(f"  △ 原片裁成竖的只有 {z:.0f} 像素宽，会糊")
            r = np.hstack((r * 3)[:3] + [np.zeros((480, 10, 3), np.uint8)])
            cv.putText(r, str(len(rows) + 1), (8, 34), 0, 1.1, (0, 0, 255), 3, cv.LINE_AA)
            rows.append(r)
    if a.sheet and rows:
        rows += [np.zeros_like(rows[0])] * (-len(rows) % 3)
        imwrite(a.sheet, np.vstack([np.hstack(rows[k:k + 3]) for k in range(0, len(rows), 3)]), 86)
        print("看一眼：", a.sheet, "（一格一个编号，左中右 = 头中尾）")
        for n, (_, _, c, _) in enumerate(todo, 1):
            print(f"  {n} {c['id']}")


if __name__ == "__main__":
    main()
