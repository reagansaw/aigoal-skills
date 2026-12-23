#!/usr/bin/env python3
"""Print presentation timestamps and export a numbered strip of original decoded frames around a cut. Requires FFmpeg and Pillow."""

import argparse
import json
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

p = argparse.ArgumentParser(description=__doc__)
p.add_argument("video", type=Path)
p.add_argument(
    "seconds", type=float, help="Cut position relative to the first video frame"
)
p.add_argument("out", type=Path)
p.add_argument("--each", type=int, default=8, help="Frames on each side, 1 to 60")
a = p.parse_args()
if not 1 <= a.each <= 60 or a.seconds < 0:
    p.error("Check --each and seconds")
if not a.video.exists():
    p.error(f"找不到这段影片：{a.video}")
if a.out.exists():
    p.error("输出的图已经有了，换一个档名")
data = json.loads(
    subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "frame=best_effort_timestamp_time",
            "-of",
            "json",
            str(a.video.resolve()),
        ]
    )
)
frames = data["frames"]
if not frames or any("best_effort_timestamp_time" not in f for f in frames):
    p.error("Missing video timestamps")
times = [float(f["best_effort_timestamp_time"]) for f in frames]
times = [t - times[0] for t in times]
if not 0 <= a.seconds <= times[-1]:
    p.error("Outside video timestamps")
center = min(range(len(times)), key=lambda i: abs(times[i] - a.seconds))
start = max(0, center - a.each)
stop = min(len(times), center + a.each + 1)
with tempfile.TemporaryDirectory() as tmp:
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            str(a.video.resolve()),
            "-vf",
            f"trim=start_frame={start}:end_frame={stop},scale=180:-2",
            "-fps_mode",
            "passthrough",
            "-frames:v",
            str(stop - start),
            "-start_number",
            "0",
            tmp + "/%03d.png",
        ],
        check=True,
    )
    for j, k in enumerate(range(start, stop)):
        with Image.open(tmp + f"/{j:03d}.png") as im:
            w, h = im.size
            if j == 0:
                n = min(6, stop - start)
                sheet = Image.new(
                    "RGB",
                    (n * (w + 2), ((stop - start + n - 1) // n) * (h + 24)),
                    "#141719",
                )
                draw = ImageDraw.Draw(sheet)
            x = (j % n) * (w + 2)
            y = (j // n) * (h + 24)
            sheet.paste(im, (x, y))
            draw.text(
                (x + 4, y + h + 4),
                f"F{k:05d}   {times[k]:.3f}s",
                fill="#ffb069" if k == center else "white",
            )
    a.out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(a.out)
    print(
        f"F{start}-F{stop - 1}, nearest F{center} at {times[center]:.4f}s. Zero-based frames."
    )
