#!/usr/bin/env python3
"""tour.py：总入口。只有这个档用电脑自己的 Python 就能跑，其他步骤它会自动换成装好的环境。
  python3 tour.py doctor                                   电脑缺什么、怎么补
  python3 tour.py setup                                    第一次装环境（要下载约 500 MB，先问过用户）
  python3 tour.py new    项目 户型图.png --sqft 872 [--crop x0,y0,x1,y1]    放大、自动量墙门窗 → unit.json 草稿
  python3 tour.py grid   项目 [--at x0,y0,x1,y1]            画格线，读座标用
  python3 tour.py check  项目                               座标叠回户型图 + 每站 3D 小图 + 俯视图
  python3 tour.py base   项目 [站位..]                       每站一张整圈 3D 底图
  python3 tour.py photo  pack|quote|run|get 项目 [站位..]    底图 → 真照片（studio.aigoal.ai，run 会扣点）
  python3 tour.py skin   项目 [--again]                     一套画面：3D 壳 → 算光 → 对准照片 → 每点认定一张（--again＝改了清理规则，再做一次）
  python3 tour.py views  项目                               每站 8 个方向长什么样，排路线用
  python3 tour.py route  项目                               路线 → 俯视检查图 + 全程小图 + 哪里没照片
  python3 tour.py film   项目 [--title 字] [--sub 字] [--map]  正式拍 + 量忽有忽无 + 调色出片（--map＝右上角会跟着走的小地图）
  python3 tour.py make   项目 [--title 字] [--sub 字] [--map]  已经拍好了，只重新出片：改字、加小地图
  python3 tour.py page   项目 [--contact 名字 --phone 电话]   走动版网页
  python3 tour.py online 项目 --slug 页名 --key 钥匙档        放上网 → https://页名.aigoal.ai（先问过用户）
  python3 tour.py top    项目                               3D 户型图（从上面看）
  python3 tour.py status 项目                               做到哪一步、下一步是什么"""
import sys, os, json, glob, time, shutil, hashlib, subprocess, platform
HERE = os.path.dirname(os.path.abspath(__file__)); WIN = os.name == 'nt'; HOME = os.path.join(os.path.expanduser('~'), '.cache', 'floorplan-tour'); VENV = os.path.join(HOME, 'venv'); PY = os.environ.get('FLOORPLAN_PY') or os.path.join(VENV, 'Scripts' if WIN else 'bin', 'python.exe' if WIN else 'python'); NEED = ['bpy==4.5.*', 'numpy<2', 'opencv-python-headless<5', 'pillow']
if hasattr(sys.stdout, 'reconfigure'): sys.stdout.reconfigure(encoding='utf-8', errors='replace')
def sh(*a, **k): return subprocess.run([str(x) for x in a], **k)
def run(script, *a, stop=True):
    if not os.path.exists(PY): sys.exit('还没装环境：先跑 python3 tour.py doctor 看缺什么，再跑 python3 tour.py setup')
    import ease; ease.wait(); i = 0
    while True:      # 内存紧的时候 Blender 偶尔会无声断掉（被系统关掉）→ 等一下自动再跑，不是程序写错
        r = sh(*([] if WIN else ['nice', '-n', '5']), PY, os.path.join(HERE, script), *a, env={**os.environ, 'PYTHONIOENCODING': 'utf-8', 'PYTHONUTF8': '1', 'PYTHONDONTWRITEBYTECODE': '1'})
        if r.returncode == 75: ease.wait(3600); continue      # 自己让路的
        if 0 <= r.returncode < 128 or i == 2: break
        i += 1; print(f'{script} 中途被系统关掉（多数是内存不够），15 秒后自动再跑一次', flush=True); time.sleep(15)
    if r.returncode and stop: sys.exit(r.returncode)
    return r.returncode
def out(*a):
    try: r = sh(*a, capture_output=True, text=True, timeout=120); return r.returncode, (r.stdout+r.stderr).strip()
    except (OSError, subprocess.TimeoutExpired) as e: return 1, str(e)

def ram():
    try:
        if sys.platform == 'darwin': return int(out('sysctl', '-n', 'hw.memsize')[1])/2**30
        if WIN: import ctypes; class_ = type('M', (ctypes.Structure,), {'_fields_': [('l', ctypes.c_ulong), ('p', ctypes.c_ulong)]+[(f'a{i}', ctypes.c_ulonglong) for i in range(7)]}); m = class_(); m.l = ctypes.sizeof(m); ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)); return m.a0/2**30
        return os.sysconf('SC_PAGE_SIZE')*os.sysconf('SC_PHYS_PAGES')/2**30
    except Exception: return 0
def doctor():
    ok = True; say = lambda g, t: print(('✅ ' if g else '❌ ')+t); print('电脑：', platform.system(), platform.machine(), f'，内存 {ram():.0f} GB')
    if not os.path.exists(PY): ok = False; say(0, '还没装 3D 环境 → python3 tour.py setup（下载约 500 MB，装好占约 1.5 GB）')
    else:
        c, t = out(PY, '-c', 'import bpy,numpy,cv2,PIL;print("OK",bpy.app.version_string,numpy.__version__,cv2.__version__)'); g = c == 0 and 'OK' in t; ok &= g; say(g, '3D 环境 '+(t[t.index('OK')+3:] if g else '坏了 → python3 tour.py setup 再装一次\n   '+t[-400:]))
        if g: c, t = out(PY, '-c', f'import sys;sys.path.insert(0,{HERE!r});import bpy,house;print("GPU="+house.gpu(bpy.context.scene))'); k = t.split('GPU=')[-1].split()[0] if 'GPU=' in t else '?'; say(k not in ('CPU', '?'), {'METAL': '显卡：Mac 显卡可以用', 'CPU': '没有可以用的显卡，只能用 CPU：每一格会慢 10 倍以上，整条片不建议在这台做'}.get(k, f'显卡：{k} 可以用'))
    f = shutil.which('ffmpeg'); g = bool(f) or (os.path.exists(PY) and out(PY, '-c', 'import imageio_ffmpeg')[0] == 0); ok &= g; say(g, 'ffmpeg（出片用）'+('' if g else ' → python3 tour.py setup 会一起装')); d = shutil.disk_usage(os.path.expanduser('~')).free/2**30; say(d > 8, f'硬盘还有 {d:.0f} GB（一个单位要约 3 GB）'); m = ram()
    if 0 < m < 7: say(0, '内存不到 8 GB，会很慢')
    print('可以开始' if ok else '照上面的箭头补好再来'); return ok
def setup():
    os.makedirs(HOME, exist_ok=True); uv = shutil.which('uv'); pk = NEED+([] if shutil.which('ffmpeg') else ['imageio-ffmpeg'])
    if uv: a = sh(uv, 'venv', '--python', '3.11', '--allow-existing', VENV); b = a.returncode or sh(uv, 'pip', 'install', '--python', PY, *pk).returncode
    else:
        c = next((x for x in (['py', '-3.11'], ['python3.11'], ['/opt/homebrew/bin/python3.11'], ['/usr/local/bin/python3.11']) if out(*x, '--version')[0] == 0), None)
        if not c: sys.exit('要有 uv 或 Python 3.11（Blender 4.5 只认 3.11）。最简单是装 uv：看 https://docs.astral.sh/uv/getting-started/installation/ ，装好再跑一次')
        sh(*c, '-m', 'venv', VENV, check=True); b = sh(PY, '-m', 'pip', 'install', '--upgrade', 'pip', *pk).returncode
    if b: sys.exit('装不成功，看上面的讯息（常见：网络断了，再跑一次就会接着装）')
    doctor()

age = lambda *p: max([os.path.getmtime(f) for q in p for f in glob.glob(q)] or [0])
def old(o, *src): return not glob.glob(o) or min(os.path.getmtime(f) for f in glob.glob(o)) < age(*src)
SOFT = {'name', 'names', 'title', 'sub', 'face', 'link', 'unlink', 'photo_notes', 'place', 'time', 'outside', 'first', 'plan'}      # 改这些不用重做 3D
def unit(p): return json.load(open(f'{p}/unit.json', encoding='utf-8'))
def sig(p): u = {k: v for k, v in unit(p).items() if k not in SOFT}; u['furniture'] = [{k: v for k, v in f.items() if k != 'photo'} for f in u.get('furniture', [])]; return hashlib.md5(json.dumps(u, sort_keys=True).encode()).hexdigest()
def picks(p): return json.dumps([[i, f['photo']] for i, f in enumerate(unit(p).get('furniture', [])) if f.get('photo')])      # 哪件家私指定认哪张照片
def picked(p): f = f'{p}/work/picks.txt'; return (open(f).read() if os.path.exists(f) else '[]') == picks(p)
def moved(p):
    """3D 壳做好以后，unit.json 的墙、家私有没有再改过"""
    f = f'{p}/work/shell.sig'; return open(f).read() != sig(p) if os.path.exists(f) else old(f'{p}/work/shell.npz', f'{p}/unit.json')
def steps(p):
    """每一步：名字、做好了没、指令"""
    w = f'{p}/work'; u = json.load(open(f'{p}/unit.json', encoding='utf-8')) if os.path.exists(f'{p}/unit.json') else {}; S = u.get('stations') or {}; ex = lambda f: os.path.exists(f); has = lambda d: bool(S) and all(glob.glob(f'{p}/{d}/{a}.*') for a in S)
    return [('户型图量好座标（unit.json：墙、门、窗、家私、站位）', bool(S) and bool(u.get('furniture')), 'new，再补 unit.json'), ('叠图和 3D 小图检查过', ex(f'{w}/check.sig') and open(f'{w}/check.sig').read() == sig(p), 'check'), ('每站 3D 底图', has('base'), 'base'), ('每站真照片（会扣点）', has('photo'), 'photo quote → 用户点头 → photo run'), ('一套画面', ex(f'{w}/bake.npz') and not moved(p) and picked(p) and not old(f'{w}/bake.npz', f'{w}/shell.npz', f'{w}/light.npz', f'{w}/photos.json'), 'skin'), ('路线 route.json', ex(f'{p}/route.json') and ex(f'{w}/route.json') and not old(f'{w}/route.json', f'{p}/route.json'), 'views 看每站方向 → 写 route.json → route'), ('影片', bool(glob.glob(f'{p}/out/*.mp4')), 'film'), ('走动版网页', bool(glob.glob(f'{p}/out/*.html')), 'page'), ('3D 户型图', bool(glob.glob(f'{p}/out/*户型图.jpg')), 'top')]
def status(p):
    L = steps(p); n = next((x for x in L if not x[1]), None)
    for t, g, c in L: print('✅' if g else '⬜', t)
    f = len(glob.glob(f'{p}/work/frames/0*.jpg'))
    if f and os.path.exists(f'{p}/work/route.json'): print(f'   影片已经拍了 {f}/{len(json.load(open(f"{p}/work/route.json"))["R"])} 格')
    print('下一步：'+n[2] if n else '全部做好了')
def skin(p, again=False):
    w = f'{p}/work'; again and os.path.exists(f'{w}/photos.json') and os.remove(f'{w}/photos.json'); S = json.load(open(f'{p}/unit.json', encoding='utf-8'))['stations']; miss = [a for a in S if not glob.glob(f'{p}/photo/{a}.*')]
    if miss: sys.exit(f'还没有照片：{"、".join(miss)}（先跑 photo，或把整圈照片放进 {p}/photo/站位名.png）')
    if moved(p) or not os.path.exists(f'{w}/views.json') or not os.path.exists(f'{w}/shell.npz'): print('— 3D 壳（约 3 分钟）', flush=True); run('shell.py', 'mesh', p); open(f'{w}/shell.sig', 'w').write(sig(p))
    if old(f'{w}/light.npz', f'{w}/shell.npz'): print('— 算光（约 1–4 分钟）', flush=True); run('shell.py', 'light', p)
    if old(f'{w}/photos.json', f'{p}/photo/*', f'{w}/views.json'): print('— 对准照片、统一颜色（约 2 分钟）', flush=True); run('photos.py', p)
    if old(f'{w}/bake.npz', f'{w}/light.npz', f'{w}/photos.json') or not picked(p):
        print('— 每个点认定一张照片（约 1 分钟）', flush=True); run('bake.py', p); open(f'{w}/picks.txt', 'w').write(picks(p))
        for f in glob.glob(f'{w}/pano/*.jpg')+glob.glob(f'{w}/top.jpg'): os.remove(f)      # 旧画面拍的，下次重拍
    print(f'一套画面好了。先看 {w}/align.jpg：红线（3D 的边）要贴着照片里的家私、门框')

def main():
    a = sys.argv[1:]
    if not a or a[0] in ('-h', '--help'): return print(__doc__)
    c, r = a[0], a[1:]
    if c == 'doctor': sys.exit(0 if doctor() else 1)
    if c == 'setup': return setup()
    if c == 'photo': return run('studio360.py', *r)
    if not r: sys.exit(__doc__)
    p = os.path.abspath(r[0]); x = r[1:]; w = f'{p}/work'
    if c == 'new':
        i = x.index('--sqft') if '--sqft' in x else None; q = x[i:i+2] if i is not None else []; y = x[:i]+x[i+2:] if i is not None else x; run('plan.py', 'new', p, *y); run('plan.py', 'trace', p, *q); print('打开 work/trace.jpg 对一对，错的在 unit.json 改；然后照 references/floorplan.md 补家私、灯、站位')
    elif c in ('trace', 'grid'): run('plan.py', c, p, *x)
    elif c == 'check': run('check.py', 'plan', p); run('house.py', 'look', p, *x); x or open(f'{w}/check.sig', 'w').write(sig(p)); print('看三样：work/check-plan.jpg（叠图）、look/top.jpg（俯视）、look/站位.jpg（每站一张）')
    elif c == 'base': run('house.py', 'base', p, *x)
    elif c == 'skin': skin(p, '--again' in x)
    elif c == 'views': run('check.py', 'views', p)
    elif c == 'route':
        run('route.py', p); L = len(json.load(open(f'{w}/route.json'))['R']); d = f'{w}/look'; shutil.rmtree(d, ignore_errors=True); run('camera.py', 'shoot', p, d, '--w', '360', '--spp', '4', '--frames', ','.join(map(str, range(0, L, 12)))); run('check.py', 'sheet', p, d); run('check.py', 'holes', p); print('看 work/route.jpg（路线）、work/check-sheet.jpg（全程小图）、work/check-holes.jpg（粉红＝没照片）')
    elif c == 'film':
        i = x.index('--spp') if '--spp' in x else None; q = x[i:i+2] if i is not None else []; y = x[:i]+x[i+2:] if i is not None else x; q = q+(['--keep'] if '--keep' in y else []); y = [v for v in y if v != '--keep']; run('film.py', 'shoot', p, *q); run('check.py', 'flicker', p, stop=False); run('film.py', 'make', p, *y)
    elif c == 'make': run('film.py', 'make', p, *x)
    elif c in ('page', 'online'): run(c+'.py', p, *x)
    elif c == 'top': run('camera.py', 'top', p, w); os.makedirs(f'{p}/out', exist_ok=True); o = f'{p}/out/{os.path.basename(p)}-3D户型图.jpg'; shutil.copy(f'{w}/3d-plan.jpg', o); print('→', o)
    elif c == 'status': status(p)
    else: sys.exit(__doc__)
if __name__ == '__main__': main()
