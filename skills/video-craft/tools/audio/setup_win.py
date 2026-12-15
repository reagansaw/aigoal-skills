#!/usr/bin/env python3
"""Windows 专用：一键装声音流水线的依赖。Mac 用 setup.sh，不要用这支。
两个独立的虚拟环境，装在 ~/.cache/video-craft/（Windows：C:\\Users\\你\\.cache\\video-craft\\），不动系统的 Python。
  df/    降噪：DeepFilterNet3。版本要钉死：deepfilternet 0.5.6 要 torchaudio 2.0.x，更新的会坏。Windows 实测约 935MB。
  main/  对齐 + 去 BGM + 转写：torch / torchaudio / numpy / scipy / pypinyin / jieba / demucs（Apple 芯片：mlx-whisper；其它：faster-whisper）。Windows 实测约 915MB。
用法：python tools\\audio\\setup_win.py [df|main|all] [--dry-run]
没有 uv 会先用 pip 装一个（不用自己装）。要先有 ffmpeg。
实测（2026-12-15，Windows 10，商店版 Claude）：两个环境都装得上（合计约 1.9GB，约 3–4 分钟），整条声音流水线用一条真口播跑通。
第一次用还会另外下载模型：转写 3GB、对齐 1.2GB，全部加起来约 6.2GB。没验证：全新电脑从零一次装到好。
"""
import os, platform, shutil, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _env
_env.use()

def find_uv():
    if shutil.which("uv"): return ["uv"]
    if subprocess.run([sys.executable, "-m", "uv", "--version"], capture_output=True).returncode == 0: return [sys.executable, "-m", "uv"]
    print("没有 uv，先用 pip 装一个…")
    r = subprocess.run([sys.executable, "-m", "pip", "install", "--user", "uv"])
    if r.returncode: r = subprocess.run([sys.executable, "-m", "pip", "install", "--user", "--break-system-packages", "uv"])
    if r.returncode: sys.exit("uv 装不上。试 winget install astral-sh.uv，装好把 Claude 关掉重开再跑一次。")
    return [sys.executable, "-m", "uv"]

def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]; dry = ["--dry-run"] if "--dry-run" in sys.argv else []
    what = args[0] if args else "all"
    if what not in ("df", "main", "all"): sys.exit("用法：setup_win.py [df|main|all] [--dry-run]")
    if not shutil.which("ffmpeg"): sys.exit("先装 ffmpeg（winget install Gyan.FFmpeg，装完把 Claude 关掉重开）")
    uv = find_uv(); os.makedirs(_env.BASE, exist_ok=True)
    # 商店版的 Claude 会把写进 AppData 的东西转到它自己的私有文件夹，uv 下载的 Python 放在那里会找不到。
    # 所以叫 uv 把 Python 放在 AppData 外面（实测 2026-12-15，Windows 10 + 商店版 Claude）。
    os.environ.setdefault("UV_PYTHON_INSTALL_DIR", os.path.join(_env.BASE, "python"))
    def env(name, pkgs):
        if not os.path.exists(_env.venv_py(name)):
            subprocess.run(uv + ["venv", "--python", "3.11", _env.venv_dir(name)], check=True)
        subprocess.run(uv + ["pip", "install"] + dry + ["--python", _env.venv_py(name)] + pkgs, check=True)
    if what in ("df", "all"): env("df", ["torch==2.0.1", "torchaudio==2.0.2", "deepfilternet==0.5.6", "numpy<2", "soundfile"])      # soundfile：Windows 的 torchaudio 没有 sox，要靠它读写 wav
    if what in ("main", "all"):
        extra = "mlx-whisper" if (platform.system() == "Darwin" and platform.machine() == "arm64") else "faster-whisper"
        env("main", ["torch", "torchaudio", "numpy", "scipy", "pypinyin", "jieba", "demucs", "soundfile", extra])
    print("完成。" if not dry else "只解析了依赖，没有下载。")

if __name__ == "__main__": main()
