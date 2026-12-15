"""只给 Windows 用的帮手：Mac 用 Mac 的做法（setup.sh / master.sh），这里对 Mac 不做任何事。
Windows 上：找虚拟环境里的 python.exe / 程序，自动换过去跑，并强制 UTF-8（不然印中文、写中文 JSON 会出错）。"""
import os, subprocess, sys

BASE = os.path.join(os.path.expanduser("~"), ".cache", "video-craft")
WIN = os.name == "nt"

def venv_dir(name): return os.path.join(BASE, name)
def venv_py(name): return os.path.join(BASE, name, "Scripts", "python.exe") if WIN else os.path.join(BASE, name, "bin", "python")
def venv_exe(name, exe): return os.path.join(BASE, name, "Scripts", exe + ".exe") if WIN else os.path.join(BASE, name, "bin", exe)

def _same(a, b): return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))

def use(name=None):
    """脚本一开头叫：use("main") = 这支脚本要在 main 虚拟环境里跑；use() = 只确保 Windows 用 UTF-8。
    不在对的环境里（或 Windows 没开 UTF-8）就用对的 python 重新跑一次自己，然后结束。"""
    if not WIN: return          # Mac / Linux：照原来的做法，什么都不改
    for s in (sys.stdout, sys.stderr):
        try: s.reconfigure(encoding="utf-8", errors="replace")
        except Exception: pass
    if os.environ.get("VC_REEXEC"): return
    py = sys.executable
    if name and os.path.exists(venv_py(name)) and not _same(sys.prefix, venv_dir(name)): py = venv_py(name)
    need_utf8 = WIN and not sys.flags.utf8_mode
    if py is sys.executable and not need_utf8: return
    env = dict(os.environ, VC_REEXEC="1", PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
    sys.exit(subprocess.call([py] + sys.argv, env=env))
