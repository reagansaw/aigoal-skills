#!/usr/bin/env python3
"""把原片和你的版本左右并排，出一支对比片，再比一比节奏数字。

用法:
    python3 compare.py <原片> <我的版本> [--out 对比.mp4] [--audio mine|orig|both] [--height 720]

    --audio mine  只放你的声音 (默认)
    --audio orig  只放原片的声音
    --audio both  两边一起放, 原片小声垫底 (听得出台词有没有对上)

输出:
    对比片 (默认放在你的版本旁边: <文件名>-对比.mp4)，左边原片、右边你的，上面标「原片」「我的」。
    短的那边播完停在黑画面，直到长的那边播完。
    终端和 <文件名>-对比.md 里有节奏对照: 片长、镜头数、平均几秒一刀、前 15 秒几刀。

只用 Python 标准库 + ffmpeg。装了 Pillow 才会标「原片」「我的」两个字，没装就不标 (左边一定是原片)。
"""
import sys as _sys
for _f in (_sys.stdout, _sys.stderr):   # Windows 的终端预设不是 UTF-8，印中文会出错
    try: _f.reconfigure(encoding="utf-8")
    except Exception: pass
import argparse
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from analyze_video import build_shots, detect_cuts, need, probe, run  # noqa: E402

FONTS = [
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/STHeiti Medium.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "C:/Windows/Fonts/msyh.ttc",
    "C:/Windows/Fonts/simhei.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
]


def even(x):
    return int(x) // 2 * 2


def label_png(text, width, path):
    """做一条半透明黑底白字的标签。没有 Pillow 或没有中文字体就回传 False。"""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        return False
    font_path = next((f for f in FONTS if os.path.exists(f)), None)
    if not font_path:
        return False
    h = 44
    font = ImageFont.truetype(font_path, 28)
    im = Image.new("RGBA", (width, h), (0, 0, 0, 150))
    d = ImageDraw.Draw(im)
    tw = d.textlength(text, font=font)
    d.text(((width - tw) / 2, 6), text, font=font, fill="white")
    im.save(path)
    return True


def rhythm(video, meta, scene):
    shots = build_shots(detect_cuts(video, scene), meta["duration"], 0.5)
    n = len(shots)
    return {
        "duration": meta["duration"],
        "shots": n,
        "avg": meta["duration"] / max(n, 1),
        "first15": sum(1 for s, _ in shots[1:] if s < 15),
        "longest": max(e - s for s, e in shots),
    }


def main():
    ap = argparse.ArgumentParser(description="原片和你的版本左右并排对比")
    ap.add_argument("original")
    ap.add_argument("mine")
    ap.add_argument("--out", default=None)
    ap.add_argument("--audio", choices=["mine", "orig", "both"], default="mine")
    ap.add_argument("--height", type=int, default=720, help="对比片的高度 (默认 720)")
    ap.add_argument("--scene", type=float, default=0.18, help="算镜头数用的切镜灵敏度 (跟 analyze_video 一样)")
    args = ap.parse_args()

    need("ffmpeg")
    need("ffprobe")
    orig = os.path.abspath(os.path.expanduser(args.original))
    mine = os.path.abspath(os.path.expanduser(args.mine))
    for p in (orig, mine):
        if not os.path.isfile(p):
            sys.exit(f"找不到视频文件: {p}")
    out = os.path.abspath(args.out or os.path.splitext(mine)[0] + "-对比.mp4")

    mo, mm = probe(orig), probe(mine)
    H = even(args.height)
    wo = even(mo["width"] * H / mo["height"])
    wm = even(mm["width"] * H / mm["height"])
    total = max(mo["duration"], mm["duration"])
    pad_o = total - mo["duration"]
    pad_m = total - mm["duration"]

    tmp = tempfile.mkdtemp(prefix="compare_")
    try:
        la, lb = os.path.join(tmp, "a.png"), os.path.join(tmp, "b.png")
        labels = label_png("原片", wo, la) and label_png("我的", wm, lb)

        cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", orig, "-i", mine]
        if labels:
            cmd += ["-i", la, "-i", lb]
        f = [
            f"[0:v]scale={wo}:{H},setsar=1,fps=30,tpad=stop_mode=add:stop_duration={pad_o:.3f}:color=black[v0]",
            f"[1:v]scale={wm}:{H},setsar=1,fps=30,tpad=stop_mode=add:stop_duration={pad_m:.3f}:color=black[v1]",
        ]
        if labels:
            f += ["[v0][2:v]overlay=0:0[l0]", "[v1][3:v]overlay=0:0[l1]", "[l0][l1]hstack=inputs=2[v]"]
        else:
            f += ["[v0][v1]hstack=inputs=2[v]"]

        amap = []
        if args.audio == "mine" and mm["has_audio"]:
            amap = ["-map", "1:a:0"]
        elif args.audio == "orig" and mo["has_audio"]:
            amap = ["-map", "0:a:0"]
        elif args.audio == "both" and mo["has_audio"] and mm["has_audio"]:
            f += ["[0:a]volume=0.35[a0]", "[a0][1:a]amix=inputs=2:duration=longest:normalize=0[a]"]
            amap = ["-map", "[a]"]
        elif mm["has_audio"]:
            amap = ["-map", "1:a:0"]

        cmd += ["-filter_complex", ";".join(f), "-map", "[v]"] + amap + [
            "-t", f"{total:.3f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", out]
        r = run(cmd)
        if r.returncode != 0 or not os.path.exists(out):
            sys.exit("出对比片失败:\n" + r.stderr[-1500:])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    a, b = rhythm(orig, mo, args.scene), rhythm(mine, mm, args.scene)
    rows = [
        ("片长", f"{a['duration']:.1f} 秒", f"{b['duration']:.1f} 秒"),
        ("镜头数", str(a["shots"]), str(b["shots"])),
        ("平均几秒一刀", f"{a['avg']:.1f}", f"{b['avg']:.1f}"),
        ("前 15 秒切几刀", str(a["first15"]), str(b["first15"])),
        ("最长一镜", f"{a['longest']:.1f} 秒", f"{b['longest']:.1f} 秒"),
    ]
    tips = []
    if b["duration"] > a["duration"] * 1.15:
        tips.append(f"你的版本长了 {b['duration'] - a['duration']:.0f} 秒：看对比片哪里开始落后，那一段剪短或删一句。")
    if b["avg"] > a["avg"] * 1.3:
        tips.append("你的镜头换得比原片慢：反应、特写、插入镜头不够，或一段拍太长没剪开。")
    if b["first15"] < a["first15"] - 2:
        tips.append("开头 15 秒你切得比原片少：开头最怕慢，先补开头。")
    if not tips:
        tips.append("节奏数字跟原片接近。接着看对比片：表情、动作、字卡出现的时间有没有对上。")

    md = ["# 对比：原片 vs 我的\n", f"- 原片：`{orig}`", f"- 我的：`{mine}`", f"- 对比片：`{out}`\n",
          "| | 原片 | 我的 |", "|---|---|---|"]
    md += [f"| {k} | {x} | {y} |" for k, x, y in rows]
    md += ["", "镜头数是脚本自动切的，两边用同一个灵敏度，拿来比快慢就好，不当准确数字。\n", "**先看哪里**\n"]
    md += [f"- {t}" for t in tips]
    md += ["- 音效：两边各听前 30 秒，数字卡出现时各有几声。"]
    md_path = os.path.splitext(out)[0] + ".md"
    open(md_path, "w", encoding="utf-8").write("\n".join(md) + "\n")

    print(f"对比片: {out}")
    print(f"{'':14}{'原片':>10}{'我的':>10}")
    for k, x, y in rows:
        print(f"{k:14}{x:>10}{y:>10}")
    for t in tips:
        print("· " + t)
    print(f"对照表: {md_path}")
    if not labels:
        print("(没装 Pillow 或找不到中文字体，画面上没标字：左边是原片，右边是你的)")


if __name__ == "__main__":
    main()
