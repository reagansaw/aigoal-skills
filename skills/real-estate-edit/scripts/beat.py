#!/usr/bin/env python3
"""量一首歌：一分钟几拍、第一拍在第几秒、每一小节鼓重不重。剪片踩拍、把歌按小节接成你要的长度，都靠这张表。
  python3 beat.py 歌.mp3                 自己量
  python3 beat.py 歌.mp3 --bpm 120       已经知道几拍，只量第一拍
量出来的数字填进 plan.json：bpm，还有 sound.music.arrange（每一段的头尾都落在小节线上）。需要 ffmpeg、numpy。"""
import argparse
import subprocess
import sys

import numpy as np

R, HOP, N = 22050, 256, 1024


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("song")
    ap.add_argument("--bpm", type=float)
    a = ap.parse_args()
    x = np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-i", a.song, "-ac", "1", "-ar", str(R), "-f", "f32le", "-"], capture_output=True, check=True).stdout, np.float32)
    F = np.abs(np.fft.rfft(np.lib.stride_tricks.sliding_window_view(x, N)[::HOP] * np.hanning(N), axis=1))
    rise = lambda m: np.maximum(np.diff(np.log1p(m * 20), axis=0), 0).sum(1)
    low, full = rise(F[:, 1:8]), rise(F)
    e = low / low.max() + full / full.max()                             # 每一刻「有没有东西打下来」
    e -= e.mean()
    fr, idx = R / HOP, np.arange(len(e))
    score = lambda b, p: np.interp(np.arange(p, len(e), 60 / b * fr), idx, e).mean()
    tempi = [a.bpm] if a.bpm else np.arange(84, 150, .1)
    _, bpm, ph = max((score(b, p), b, p) for b in tempi for p in np.arange(0, 60 / b * fr, 2))
    if not a.bpm:
        _, bpm, ph = max((score(b, p), b, p) for b in np.arange(bpm - .15, bpm + .16, .02) for p in np.arange(0, 60 / b * fr, 1))
    t0, beat = ph / fr, 60 / bpm
    bars = [(t0 + k * 4 * beat, t0 + (k + 1) * 4 * beat) for k in range(int((len(x) / R - t0) / beat / 4 + .05))]

    def band(s, t):
        y = x[int(s * R):int(t * R)]
        X, f = np.abs(np.fft.rfft(y * np.hanning(len(y)))) / len(y) * 1e3, np.fft.rfftfreq(len(y), 1 / R)
        return [float(np.sqrt((X[(f >= p) & (f < q)] ** 2).sum())) for p, q in ((30, 140), (140, 2000), (2000, 9000))]
    B = [band(*b) for b in bars]
    top = max(b[0] for b in B) or 1
    print(f"{a.song}：{len(x) / R:.1f} 秒，一分钟 {bpm:.2f} 拍（一拍 {beat:.3f} 秒，3 拍 {3 * beat:.2f} 秒，一小节 {4 * beat:.2f} 秒），第一拍在 {t0:.2f} 秒")
    print("小节  从–到（秒）      鼓（低音）   中    高")
    for i, ((s, t), (l, m, h)) in enumerate(zip(bars, B), 1):
        print(f"{i:3d}  {s:6.2f}–{t:6.2f}   {l:6.1f} {m:6.1f} {h:5.1f}  {'█' * round(l / top * 24)}")
    print("鼓重的小节放 hype 段，鼓轻的放开场和片尾。arrange 写法：[[从, 到], …]，头尾都用上面的小节线。")


if __name__ == "__main__":
    main()
