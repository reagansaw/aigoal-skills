#!/usr/bin/env python3
"""母带：响度 −15 LUFS、真峰值 −2 dB（短视频平台常见偏好；放大声会被平台压回来，所以不要超过）。视频流直接复制，只处理声音。
用法：python tools\\audio\\master_win.py in.mp4 out.mp4        （Windows 专用；Mac 用 master.sh，做的事一样）
"""
import os, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _env
_env.use()

def main():
    if len(sys.argv) < 3: sys.exit("用法：master_win.py in.mp4 out.mp4")
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", sys.argv[1], "-c:v", "copy",
                    "-af", "loudnorm=I=-15:TP=-2:LRA=11,aresample=192000,alimiter=limit=0.79:attack=3:release=60:level=false,aresample=48000",
                    "-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart", sys.argv[2]], check=True)
    print("母带完成 →", sys.argv[2])

if __name__ == "__main__": main()
