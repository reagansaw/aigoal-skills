#!/usr/bin/env python3
"""把一条参考视频拆成「镜头条」，给 AI 自己看图反推。

只用 Python 标准库 + ffmpeg/ffprobe，不需要任何 API key。

用法:
    python3 analyze_video.py <视频路径> [--out 输出目录] [--scene 0.18] [--min-shot 0.5] [--step 0.25]
    python3 analyze_video.py <视频路径> --out 输出目录 --slow 31.5 36 [--fps 8]   慢拉片: 逐帧看一小段

输出 (在输出目录里):
    storyboard.json          每个镜头的起止时间、镜头条路径、每一格对应的秒数
    shots/shot_01.jpg ...    每个镜头一张「镜头条」: 同一镜头里按时间顺序排开的几格画面
    audio.wav                16k 单声道音轨 (有声音才有)
    transcript.txt           口播逐字稿 (本机装了 whisper 才有, 没有就跳过)
    storyboard.jpg           一张图看全片: 每个镜头一格 (取中间那一帧), 标镜头号和秒数
    lines.tsv                一句一行: 起止秒数、字数、字/秒, 「谁」那一栏留给你填
    report.md                数字页: 镜头数、平均几秒一刀、前 15 秒几刀、语速, 填了「谁」再加各人讲几成

    python3 analyze_video.py --measure 输出目录      填好 lines.tsv 的「谁」之后重算各人讲几成、各人语速
"""
import sys as _sys
for _f in (_sys.stdout, _sys.stderr):   # Windows 的终端预设不是 UTF-8，印中文会出错
    try: _f.reconfigure(encoding="utf-8")
    except Exception: pass
import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys

COLS = 6          # 镜头条每行几格
TILE_W = 300      # 每格宽度 (px)
MAX_TILES = 24    # 一个镜头最多几格 (4 行)
STEP = 0.25       # 镜头条每隔几秒拉一格 (默认每秒 4 格，看得出慢慢移动的运镜)


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True, errors="replace")


def need(tool):
    if not shutil.which(tool):
        sys.exit(
            f"找不到 {tool}。请先安装 ffmpeg:\n"
            "  Mac:     brew install ffmpeg\n"
            "  Windows: winget install ffmpeg\n"
            "装好后重开终端再试。"
        )


def probe(video):
    r = run(["ffprobe", "-v", "error", "-print_format", "json",
             "-show_format", "-show_streams", video])
    if r.returncode != 0:
        sys.exit(f"读不到这个视频: {video}\n{r.stderr.strip()}")
    info = json.loads(r.stdout)
    v = next((s for s in info["streams"] if s["codec_type"] == "video"), None)
    if not v:
        sys.exit("这个文件里没有视频画面。")
    a = next((s for s in info["streams"] if s["codec_type"] == "audio"), None)
    num, den = (v.get("r_frame_rate") or "30/1").split("/")
    fps = float(num) / float(den) if float(den) else 30.0
    w, h = int(v["width"]), int(v["height"])
    # 手机视频常带旋转标记
    rot = 0
    for sd in v.get("side_data_list", []) or []:
        if "rotation" in sd:
            rot = abs(int(sd["rotation"]))
    if rot in (90, 270):
        w, h = h, w
    return {
        "duration": float(info["format"]["duration"]),
        "width": w, "height": h, "fps": round(fps, 2),
        "has_audio": a is not None,
    }


def ratio_name(w, h):
    r = w / h
    table = {"9:16": 9 / 16, "16:9": 16 / 9, "1:1": 1.0, "3:4": 3 / 4,
             "4:3": 4 / 3, "21:9": 21 / 9}
    return min(table, key=lambda k: abs(table[k] - r))


def detect_cuts(video, threshold):
    r = run(["ffmpeg", "-hide_banner", "-i", video, "-an",
             "-vf", f"select='gt(scene,{threshold})',showinfo",
             "-f", "null", "-"])
    return [float(x) for x in re.findall(r"pts_time:([0-9.]+)", r.stderr)]


def build_shots(cuts, duration, min_shot):
    edges = [0.0]
    for c in sorted(cuts):
        if c - edges[-1] >= min_shot and duration - c >= min_shot:
            edges.append(c)
    edges.append(duration)
    return [(edges[i], edges[i + 1]) for i in range(len(edges) - 1)]


def tile_times(start, end, step=STEP):
    dur = end - start
    n = max(3, min(MAX_TILES, math.ceil(dur / step) + 1))
    pad = min(0.08, dur / 10)          # 避开剪辑点上的混帧
    a, b = start + pad, end - pad
    return [round(a + (b - a) * i / (n - 1), 2) for i in range(n)]


def make_strip(video, times, out_path, tmp_dir):
    frames = []
    for i, t in enumerate(times):
        f = os.path.join(tmp_dir, f"f_{i:02d}.jpg")
        run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
             "-ss", f"{t:.2f}", "-i", video, "-frames:v", "1",
             "-vf", f"scale={TILE_W}:-2", "-q:v", "3", f])
        if os.path.exists(f):
            frames.append(f)
    if not frames:
        return False
    rows = math.ceil(len(frames) / COLS)
    cols = min(COLS, len(frames))
    r = run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
             "-framerate", "1", "-i", os.path.join(tmp_dir, "f_%02d.jpg"),
             "-vf", f"tile={cols}x{rows}:padding=6:color=white",
             "-frames:v", "1", "-q:v", "3", out_path])
    for f in frames:
        os.remove(f)
    return r.returncode == 0 and os.path.exists(out_path)


def slow(video, out, tmp_dir, start, end, fps):
    """慢拉片: 把一小段逐帧拉出来, 每张最多 24 格, 每格标的秒数印在终端上。"""
    if end <= start:
        sys.exit("--slow 的止要比起大")
    n = int((end - start) * fps) + 1
    times = [round(start + i / fps, 2) for i in range(n)]
    os.makedirs(os.path.join(out, "slow"), exist_ok=True)
    for k in range(0, len(times), MAX_TILES):
        chunk = times[k:k + MAX_TILES]
        path = os.path.join(out, "slow", f"slow_{chunk[0]:.2f}-{chunk[-1]:.2f}.jpg")
        make_strip(video, chunk, path, tmp_dir)
        print(f"{os.path.relpath(path, out)}  每格秒数 (左到右、上到下，每行 {COLS} 格):")
        for r in range(0, len(chunk), COLS):
            print("   " + "  ".join(f"{x:.2f}" for x in chunk[r:r + COLS]))
    shutil.rmtree(tmp_dir, ignore_errors=True)


def transcribe(wav, out_dir):
    """本机有 whisper 就转写, 没有就返回 None (不算失败)。"""
    txt = os.path.join(out_dir, "transcript.txt")
    if shutil.which("whisper-cli"):
        models = []
        for d in (os.environ.get("WHISPER_MODEL_DIR", ""),
                  os.path.expanduser("~/.cache/whisper"),
                  os.path.expanduser("~/whisper-models"),
                  "/opt/homebrew/share/whisper-cpp",
                  "/usr/local/share/whisper-cpp"):
            if d and os.path.isdir(d):
                # for-tests-ggml-*.bin 是 brew 附带的测试模型, 转出来是乱码, 不能用
                models += [os.path.join(d, f) for f in sorted(os.listdir(d))
                           if f.startswith("ggml-") and f.endswith(".bin")]
        if models:
            base = os.path.join(out_dir, "transcript")
            r = run(["whisper-cli", "-m", models[-1], "-f", wav,
                     "-l", "auto", "-otxt", "-osrt", "-of", base])
            if r.returncode == 0 and os.path.exists(txt):
                return txt
    if shutil.which("whisper"):
        r = run(["whisper", wav, "--model", "small", "--output_format", "all",
                 "--output_dir", out_dir])
        cand = os.path.join(out_dir, "audio.txt")
        if r.returncode == 0 and os.path.exists(cand):
            os.replace(cand, txt)
            if os.path.exists(os.path.join(out_dir, "audio.srt")):
                os.replace(os.path.join(out_dir, "audio.srt"),
                           os.path.join(out_dir, "transcript.srt"))
            for ext in ("json", "tsv", "vtt"):
                junk = os.path.join(out_dir, "audio." + ext)
                if os.path.exists(junk):
                    os.remove(junk)
            return txt
    return None


# ---------- 一张图看全片 ----------

def make_storyboard(video, board, out_path, tmp_dir, portrait):
    """每个镜头取中间一帧排成一张图。有 Pillow 就在每格标镜头号和秒数, 没有就不标 (按顺序读)。"""
    w = 200 if portrait else 260
    cols = 8 if portrait else 6
    frames = []
    for b in board:
        f = os.path.join(tmp_dir, f"sb_{b['shot']:03d}.jpg")
        mid = (b["start"] + b["end"]) / 2
        run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
             "-ss", f"{mid:.2f}", "-i", video, "-frames:v", "1",
             "-vf", f"scale={w}:-2", "-q:v", "3", f])
        if os.path.exists(f):
            frames.append((b, f))
    if not frames:
        return False
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        Image = None
    if Image is None:
        for i, (_, f) in enumerate(frames):
            os.replace(f, os.path.join(tmp_dir, f"sbn_{i:03d}.jpg"))
        rows = math.ceil(len(frames) / cols)
        r = run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                 "-framerate", "1", "-i", os.path.join(tmp_dir, "sbn_%03d.jpg"),
                 "-vf", f"tile={min(cols, len(frames))}x{rows}:padding=4:color=white",
                 "-frames:v", "1", "-q:v", "3", out_path])
        return r.returncode == 0
    ims = [(b, Image.open(f).convert("RGB")) for b, f in frames]
    tw, th = ims[0][1].size
    label_h, pad = 22, 4
    rows = math.ceil(len(ims) / cols)
    sheet = Image.new("RGB", (cols * (tw + pad) + pad, rows * (th + label_h + pad) + pad), "white")
    d = ImageDraw.Draw(sheet)
    for i, (b, im) in enumerate(ims):
        x = pad + (i % cols) * (tw + pad)
        y = pad + (i // cols) * (th + label_h + pad)
        sheet.paste(im.resize((tw, th)), (x, y))
        d.rectangle([x, y + th, x + tw, y + th + label_h], fill=(30, 30, 30))
        d.text((x + 6, y + th + 5), f"#{b['shot']}  {b['start']:.1f}-{b['end']:.1f}s  ({b['duration']:.1f}s)",
               fill="white")
    sheet.save(out_path, quality=88)
    return True


# ---------- 台词: 一句一行, 量语速 ----------

def parse_srt(path):
    def sec(t):
        h, m, rest = t.strip().replace(",", ".").split(":")
        return int(h) * 3600 + int(m) * 60 + float(rest)
    lines = []
    for block in re.split(r"\n\s*\n", open(path, encoding="utf-8", errors="replace").read().strip()):
        rows = [x for x in block.splitlines() if x.strip()]
        tline = next((x for x in rows if "-->" in x), None)
        if not tline:
            continue
        a, b = tline.split("-->")
        text = " ".join(rows[rows.index(tline) + 1:]).strip()
        if text:
            lines.append((sec(a), sec(b), text))
    return lines


def count_units(text):
    """中文一个字算 1; 英文 / 马来文一个词算 1; 数字一串算 1 (念出来不止, 但先这样算)。"""
    cjk = len(re.findall(r"[一-鿿]", text))
    words = len(re.findall(r"[A-Za-z]+(?:'[A-Za-z]+)?", text))
    nums = len(re.findall(r"\d+(?:\.\d+)?", text))
    return cjk + words + nums


def write_lines_tsv(srt, out):
    rows = parse_srt(srt)
    path = os.path.join(out, "lines.tsv")
    with open(path, "w", encoding="utf-8") as f:
        f.write("序\t起\t止\t秒\t字数\t字每秒\t谁\t台词\n")
        for i, (a, b, t) in enumerate(rows, 1):
            dur = max(b - a, 0.01)
            n = count_units(t)
            f.write(f"{i}\t{a:.2f}\t{b:.2f}\t{dur:.2f}\t{n}\t{n / dur:.1f}\t\t{t}\n")
    return path, rows


def read_lines_tsv(path):
    out = []
    with open(path, encoding="utf-8") as f:
        head = f.readline().rstrip("\n").split("\t")
        for line in f:
            cells = line.rstrip("\n").split("\t")
            if len(cells) < len(head):
                cells += [""] * (len(head) - len(cells))
            out.append(dict(zip(head, cells)))
    return out


def speech_numbers(rows):
    """rows: dict 列表 (起、止、字数、谁)。回传总语速和各人讲几成。"""
    total_units = sum(int(r["字数"] or 0) for r in rows)
    total_sec = sum(float(r["止"]) - float(r["起"]) for r in rows)
    who = {}
    for r in rows:
        k = r.get("谁", "").strip() or "（没填）"
        u, s = who.get(k, (0, 0.0))
        who[k] = (u + int(r["字数"] or 0), s + float(r["止"]) - float(r["起"]))
    return total_units, total_sec, who


# ---------- 数字页 ----------

def pacing(board, duration):
    lens = [b["duration"] for b in board]
    cuts_15 = sum(1 for b in board[1:] if b["start"] < 15)
    return {
        "shots": len(board),
        "avg": duration / max(len(board), 1),
        "per_min": (len(board) - 1) / duration * 60 if duration else 0,
        "first_cut": board[1]["start"] if len(board) > 1 else None,
        "cuts_first15": cuts_15,
        "longest": max(board, key=lambda b: b["duration"]),
        "shortest": min(board, key=lambda b: b["duration"]),
        "under2": sum(1 for x in lens if x < 2),
    }


def write_report(out, result, lines_rows):
    p = pacing(result["shots"], result["duration"])
    L = []
    L.append(f"# 数字页：{os.path.basename(result['source'])}\n")
    L.append("「量到的」是脚本量的，可以直接用；「看到的」要你看图确认；「推断」写在镜头表里并打 `~`。\n")
    L.append("## 节奏（量到的，以你看图修正后的镜头数为准）\n")
    L.append(f"- 总长 {result['duration']:.1f} 秒 · {result['aspect_ratio']} · {p['shots']} 个镜头")
    L.append(f"- 平均 **{p['avg']:.1f} 秒一刀**，每分钟 {p['per_min']:.0f} 刀；短过 2 秒的镜头 {p['under2']} 个")
    if p["first_cut"] is not None:
        L.append(f"- 第一刀在 {p['first_cut']:.1f} 秒；前 15 秒切了 {p['cuts_first15']} 刀")
    L.append(f"- 最长一镜 #{p['longest']['shot']}（{p['longest']['duration']:.1f} 秒），最短一镜 #{p['shortest']['shot']}（{p['shortest']['duration']:.1f} 秒）")
    L.append("- 全片一张图：`storyboard.jpg`\n")
    L.append("## 台词和语速（量到的，时间是语音识别给的，会把句尾停顿算进去，语速偏慢一点）\n")
    if lines_rows:
        units, secs, who = speech_numbers(lines_rows)
        L.append(f"- {len(lines_rows)} 句，{units} 个字（英文一个词算一个字）")
        L.append(f"- 有人讲话的时间 {secs:.0f} 秒，占全片 {secs / result['duration'] * 100:.0f}%")
        L.append(f"- 平均语速 **{units / max(secs, 0.01):.1f} 字/秒**（参考：口播 4–5 字/秒算慢，6 字/秒算快，向导科普爆款约 5–6）")
        fast = [r for r in lines_rows if float(r["字每秒"] or 0) >= 7]
        if fast:
            L.append(f"- 特别快的句子（7 字/秒以上）{len(fast)} 句：" + "；".join(r["台词"][:14] for r in fast[:5]))
        if any(r.get("谁", "").strip() for r in lines_rows):
            L.append("\n**各人讲几成**（按字数）\n")
            L.append("| 谁 | 字数 | 占几成 | 讲了几秒 | 语速 |")
            L.append("|---|---|---|---|---|")
            for k, (u, s) in sorted(who.items(), key=lambda kv: -kv[1][0]):
                L.append(f"| {k} | {u} | {u / max(units, 1) * 100:.0f}% | {s:.0f} | {u / max(s, 0.01):.1f} 字/秒 |")
        else:
            L.append("- **还没分谁讲**：打开 `lines.tsv`，照画面在「谁」那一栏填（例如 向导 / 人 / 旁白），再跑 `--measure` 算各人讲几成。")
        L.append("- 语音识别有同音错字，引用台词前对着画面字幕改。")
    else:
        L.append("- 没有逐字稿（没声音，或本机没装 whisper），语速量不了。")
    L.append("\n## 音效（要你自己听，脚本量不准）\n")
    L.append("- 每出一个字卡、花字、贴纸，有没有配一声（啵、叮、咻）？数一数前 30 秒有几声，写成「约 N 秒一声」。")
    L.append("- 有没有配乐？节奏快还是慢？片尾是收掉还是一直到底？")
    open(os.path.join(out, "report.md"), "w", encoding="utf-8").write("\n".join(L) + "\n")


def measure(out):
    tsv = os.path.join(out, "lines.tsv")
    sb = os.path.join(out, "storyboard.json")
    if not (os.path.exists(tsv) and os.path.exists(sb)):
        sys.exit(f"{out} 里没有 lines.tsv 或 storyboard.json，先正常跑一次。")
    result = json.load(open(sb, encoding="utf-8"))
    rows = read_lines_tsv(tsv)
    write_report(out, result, rows)
    units, secs, who = speech_numbers(rows)
    print(f"已更新 {os.path.join(out, 'report.md')}")
    for k, (u, s) in sorted(who.items(), key=lambda kv: -kv[1][0]):
        print(f"  {k}: {u} 字 ({u / max(units, 1) * 100:.0f}%), {u / max(s, 0.01):.1f} 字/秒")


def main():
    ap = argparse.ArgumentParser(description="把参考视频拆成镜头条")
    ap.add_argument("video", nargs="?")
    ap.add_argument("--measure", metavar="输出目录",
                    help="填好 lines.tsv 的「谁」之后, 重算各人讲几成和语速, 更新 report.md")
    ap.add_argument("--out", default=None, help="输出目录 (默认: 视频旁边的 <文件名>_反推/)")
    ap.add_argument("--scene", type=float, default=0.18,
                    help="切镜灵敏度 0-1, 越小切得越细 (默认 0.18)")
    ap.add_argument("--min-shot", type=float, default=0.5,
                    help="最短镜头秒数, 比这短的并进前一个镜头 (默认 0.5)")
    ap.add_argument("--step", type=float, default=STEP,
                    help=f"镜头条每隔几秒拉一格 (默认 {STEP}，越小越细)")
    ap.add_argument("--slow", nargs=2, type=float, metavar=("起", "止"),
                    help="慢拉片: 只把这一段秒数逐帧拉出来 (例: --slow 31.5 36)，看清楚运镜怎么走、是切还是一镜到底")
    ap.add_argument("--fps", type=float, default=8, help="--slow 时每秒拉几格 (默认 8)")
    args = ap.parse_args()

    if args.measure:
        measure(os.path.abspath(os.path.expanduser(args.measure)))
        return
    if not args.video:
        ap.error("要给视频路径")
    need("ffmpeg")
    need("ffprobe")
    video = os.path.abspath(os.path.expanduser(args.video))
    if not os.path.isfile(video):
        sys.exit(f"找不到视频文件: {video}")

    stem = os.path.splitext(os.path.basename(video))[0]
    out = os.path.abspath(args.out or os.path.join(os.path.dirname(video), stem + "_反推"))
    shots_dir = os.path.join(out, "shots")
    tmp_dir = os.path.join(out, ".tmp")
    os.makedirs(shots_dir, exist_ok=True)
    os.makedirs(tmp_dir, exist_ok=True)

    meta = probe(video)
    if args.slow:
        slow(video, out, tmp_dir, args.slow[0], min(args.slow[1], meta["duration"]), args.fps)
        return
    cuts = detect_cuts(video, args.scene)
    shots = build_shots(cuts, meta["duration"], args.min_shot)

    board = []
    for i, (s, e) in enumerate(shots, 1):
        times = tile_times(s, e, args.step)
        strip = os.path.join(shots_dir, f"shot_{i:02d}.jpg")
        ok = make_strip(video, times, strip, tmp_dir)
        board.append({
            "shot": i,
            "start": round(s, 2), "end": round(e, 2), "duration": round(e - s, 2),
            "strip": os.path.relpath(strip, out) if ok else None,
            "tile_times": times,   # 镜头条从左到右、从上到下, 每一格对应的秒数
        })
    sb_ok = make_storyboard(video, board, os.path.join(out, "storyboard.jpg"), tmp_dir,
                            meta["height"] > meta["width"])
    shutil.rmtree(tmp_dir, ignore_errors=True)

    transcript = None
    if meta["has_audio"]:
        wav = os.path.join(out, "audio.wav")
        run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", video,
             "-vn", "-ac", "1", "-ar", "16000", wav])
        if os.path.exists(wav):
            transcript = transcribe(wav, out)

    result = {
        "source": video,
        "duration": round(meta["duration"], 2),
        "width": meta["width"], "height": meta["height"],
        "aspect_ratio": ratio_name(meta["width"], meta["height"]),
        "fps": meta["fps"],
        "has_audio": meta["has_audio"],
        "transcript": os.path.relpath(transcript, out) if transcript else None,
        "shot_count": len(board),
        "shots": board,
    }
    with open(os.path.join(out, "storyboard.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    lines_rows = []
    srt = os.path.join(out, "transcript.srt")
    if transcript and os.path.exists(srt):
        tsv, _ = write_lines_tsv(srt, out)
        lines_rows = read_lines_tsv(tsv)
    write_report(out, result, lines_rows)

    print(f"输出目录: {out}")
    print(f"总长 {result['duration']}s · {result['aspect_ratio']} · {len(board)} 个镜头 · "
          f"平均 {result['duration'] / max(len(board), 1):.1f} 秒一刀")
    if sb_ok:
        print("全片一张图: storyboard.jpg")
    print("数字页: report.md" + (" · 台词一句一行: lines.tsv (「谁」那栏要你填)" if lines_rows else ""))
    for b in board:
        print(f"  镜头{b['shot']:02d}  {b['start']:>6.2f}s - {b['end']:>6.2f}s  "
              f"({b['duration']}s, {len(b['tile_times'])} 格)  {b['strip']}")
    if not meta["has_audio"]:
        print("这条视频没有声音。")
    elif transcript:
        print(f"逐字稿: {transcript}")
    else:
        print("没有逐字稿 (本机没装 whisper)。台词请看画面字幕, 或请用户贴出来。")


if __name__ == "__main__":
    main()
