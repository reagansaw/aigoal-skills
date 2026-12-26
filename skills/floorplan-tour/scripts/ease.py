"""ease.py：让路。这套东西很吃内存和显卡，电脑同时开着别的程序会卡死 → 一紧就自己停下来，松了再接着做。
只给其他程序用，不用自己跑。"""
import sys, os, time, subprocess, ctypes
def tight():
    """0 宽松、1 有点紧、2 很紧（再挤下去整台电脑会卡住）"""
    try:
        if sys.platform == 'darwin':
            v, n = ctypes.c_int(0), ctypes.c_size_t(4)
            if ctypes.CDLL(None).sysctlbyname(b'kern.memorystatus_vm_pressure_level', ctypes.byref(v), ctypes.byref(n), None, ctypes.c_size_t(0)): return 0
            return {2: 1, 4: 2}.get(v.value, 0)
        if os.name == 'nt':
            class M(ctypes.Structure): _fields_ = [('l', ctypes.c_ulong), ('p', ctypes.c_ulong)]+[(f'a{i}', ctypes.c_ulonglong) for i in range(7)]
            m = M(); m.l = ctypes.sizeof(m); ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)); return 2 if m.p > 95 else 1 if m.p > 88 else 0
        q = {l.split(':')[0]: int(l.split()[1]) for l in open('/proc/meminfo')}; r = q['MemAvailable']/q['MemTotal']; return 2 if r < .05 else 1 if r < .12 else 0
    except Exception: return 0
def wait(most=600, say='电脑内存很紧，先停着让你用'):
    """等到不紧才走（紧过的话要连续 3 次都松）；等太久回传 False"""
    t = time.time(); ok, told = 0, False
    while time.time()-t < most:
        if tight() < 2:
            ok += 1
            if not told or ok >= 3: return True
        else:
            ok = 0
            if not told: print(say+'（松了会自己接着做。想快一点：关掉 Chrome 多余的分页、剪片软件）', flush=True); told = True
        time.sleep(5)
    return False
class Pace:
    """一格一格拍的时候看着电脑：忽然慢了几倍＝别人要用显卡，停一停让它；内存真的不够 → 先退出（代号 75），film.py、tour.py 会等松了从断的地方接着拍"""
    def __init__(s): s.t = time.time(); s.L = []; s.bad = 0; s.lost = 0.
    def step(s):
        d = time.time()-s.t; s.L.append(d); m = sorted(s.L[-80:]); q = m[len(m)//4]; z = 0
        if tight() == 2:
            s.bad += 1; z = 5*s.bad
            if s.bad > 4: print('内存不够了，先收起来，等松一点再接着拍', flush=True); sys.stdout.flush(); os._exit(75)
        else:
            s.bad = 0
            if len(s.L) > 8 and d > 3*q: z = min(10, d)
        if z: time.sleep(z); s.lost += z
        s.t = time.time()
def hands():
    """照片一次处理几张：内存 12GB 以下一张一张来（两张一起会把内存挤爆，反而慢好几倍）"""
    try:
        if sys.platform == 'darwin': g = int(subprocess.run(['sysctl', '-n', 'hw.memsize'], capture_output=True, text=True).stdout)
        elif os.name == 'nt':
            class M(ctypes.Structure): _fields_ = [('l', ctypes.c_ulong), ('p', ctypes.c_ulong)]+[(f'a{i}', ctypes.c_ulonglong) for i in range(7)]
            m = M(); m.l = ctypes.sizeof(m); ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)); g = m.a0
        else: g = os.sysconf('SC_PAGE_SIZE')*os.sysconf('SC_PHYS_PAGES')
        return 2 if g > 12*2**30 else 1
    except Exception: return 1
def awake():
    """做的时候不要让电脑自己睡着（做完就恢复）"""
    try:
        if sys.platform == 'darwin': subprocess.Popen(['caffeinate', '-i', '-w', str(os.getpid())], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        elif os.name == 'nt': ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)
    except Exception: pass
