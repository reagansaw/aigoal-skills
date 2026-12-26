"""film.py：整条一镜到底。
  python film.py shoot 项目 [--spp 8] [--w 1080]        照 work/route.json 一格一格拍 → work/frames/（分段跑，断了再跑一次会接着拍）
  python film.py make  项目 [--title "Type A"] [--sub "872 sqft"] [--label 左下角小字，不写就不印] [--map]   调色、印字、出片 → out/名字.mp4 和手机版
       --map 在右上角放会跟着走的小地图（圆点＝人在哪，扇形＝看哪边）；--map top3d 换成 3D 俯视图，--map dark / light 是简化的线条图
  python film.py side  左.mp4 右.mp4 输出.mp4 [--names 旧,新]    左右对比"""
import sys, os, json, subprocess, shutil, argparse, time, glob
import numpy as np, cv2
import ease
HERE = os.path.dirname(os.path.abspath(__file__))
rd = lambda p: cv2.imdecode(np.fromfile(p, np.uint8), 1)
def ffmpeg():
    f = shutil.which('ffmpeg')
    if f: return f
    try: import imageio_ffmpeg; return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError: sys.exit('电脑里没有 ffmpeg：pip install imageio-ffmpeg 就可以')
def font(size, bold=False):
    from PIL import ImageFont
    L = ['/System/Library/Fonts/PingFang.ttc', '/System/Library/Fonts/Hiragino Sans GB.ttc', '/System/Library/Fonts/STHeiti Medium.ttc', 'C:/Windows/Fonts/msyhbd.ttc' if bold else 'C:/Windows/Fonts/msyh.ttc', 'C:/Windows/Fonts/msyh.ttc', 'C:/Windows/Fonts/simhei.ttf']+glob.glob('/usr/share/fonts/**/NotoSansCJK*.ttc', recursive=True)+glob.glob('/usr/share/fonts/**/*wqy*.ttc', recursive=True)
    for p in L:
        if os.path.exists(p):
            try: return ImageFont.truetype(p, size)
            except OSError: continue
    return ImageFont.load_default(size)
def text(w, h, items):
    """[(字, 大小, 粗, 离左边, 离上面)] → 一层透明的字（白字、淡淡的影子）"""
    from PIL import Image, ImageDraw, ImageFilter
    a = Image.new('L', (w, h), 0); d = ImageDraw.Draw(a)
    for t, sz, b, x, y in items: d.text((x, y), t, font=font(sz, b), fill=255, stroke_width=1 if b else 0, stroke_fill=255)
    m = np.asarray(a, np.float32)/255; s = cv2.GaussianBlur(np.asarray(a.filter(ImageFilter.MaxFilter(5)), np.float32)/255, (0, 0), 6)*.55; return m, s
def lay(im, L, k=1.):
    m, s = L; ys = np.flatnonzero((m+s).max(1) > .004)
    if not len(ys) or k <= 0: return im
    a, b = ys[0], ys[-1]+1; r = im[a:b].astype(np.float32)*(1-s[a:b, :, None]*k); r = r*(1-m[a:b, :, None]*k*.95)+250*m[a:b, :, None]*k*.95; im = im.copy(); im[a:b] = r.clip(0, 255).astype(np.uint8); return im

def shoot(proj, spp, w, keep=False, chunk=120):
    R = json.load(open(f'{proj}/work/route.json'))['R']; out = f'{proj}/work/frames'; os.makedirs(out, exist_ok=True); sig = f'{proj}/work/frames/route.json'; now = open(f'{proj}/work/route.json').read()
    if os.path.exists(sig) and open(sig).read() != now: sys.exit('work/frames 里面是另一条路线拍的。确定不要了就把 work/frames 删掉再跑')
    sk = f'{out}/skin.txt'; b = os.stat(f'{proj}/work/bake.npz'); b = f'{b.st_size} {int(b.st_mtime)} {w}'; old = len(glob.glob(f'{out}/*.jpg'))      # 贴图重做过，旧的格跟新的格颜色、细节会不一样，不可以接在一起
    if old and os.path.exists(sk) and open(sk).read() != b and not keep: sys.exit(f'work/frames 里有 {old} 格是贴图（或大小）改过之前拍的，混在一起中间会跳一下。把 work/frames 删掉再跑；真的要接着用，加 --keep')
    open(sk, 'w').write(b); open(sig, 'w').write(now); t0 = time.time(); n = len(R); ease.awake()
    for a in range(0, n, chunk):
        b = min(n, a+chunk); miss = [i for i in range(a, b) if not os.path.exists(f'{out}/{i:05d}.jpg') or os.path.getsize(f'{out}/{i:05d}.jpg') < 9000]
        if not miss: continue
        k = -1
        while k < 3:      # 内存紧的时候偶尔会断，等一下自己再拍，拍好的不会重来
            ease.wait(); r = subprocess.run([sys.executable, f'{HERE}/camera.py', 'shoot', proj, out, '--w', str(w), '--spp', str(spp), '--blur', '0.5', '--frames', f'{a}:{b}'])
            if not r.returncode: break
            if r.returncode == 75: time.sleep(20); continue      # 自己让路的，不算出错
            k += 1
            if k < 3: print(f'第 {a}–{b} 格断了一次，{20*(k+1)} 秒后自己接着拍', flush=True); time.sleep(20*(k+1))
        else: sys.exit(f'第 {a}–{b} 格一直出错，看上面的讯息。先关掉 Chrome、剪片软件再跑一次，会接着拍')
        print(f'== 拍到第 {b}/{n} 格，已经 {(time.time()-t0)/60:.0f} 分钟', flush=True)
    print('全部拍好')

LU = np.float32([.07, .72, .21])
def tone(F, light=.56, contrast=.24):
    """抽 60 格，决定一个固定的调色（整条一样，不会忽明忽暗）：墙面调回干净的暖白、整体亮一点、加一点对比 → 三个通道的对照表"""
    p = np.concatenate([cv2.resize(rd(f), (90, 160), interpolation=cv2.INTER_AREA).reshape(-1, 3) for f in F[::max(1, len(F)//60)]]).astype(np.float32)/255; l = p@LU; c = (p.max(1)-p.min(1))/np.maximum(p.max(1), .02); m = (l > .35)&(l < .93)&(c < .22); q = np.median(p[m], 0) if m.sum() > 500 else np.float32([.95, 1, 1.02]); want = np.float32([.955, .99, 1.035]); g = ((want/(want@LU))/(q/(q@LU)))**.8; md = float(np.clip(np.median(l), .2, .8)); ga = float(np.clip(np.log(light)/np.log(md), .72, 1.05)); x = np.arange(256)/255; out = []
    for i in range(3): y = x*g[i]; y = np.where(y > .9, .9+.1*np.tanh((y-.9)/.1), y)**ga; out.append(np.clip((y+contrast*2*y*(1-y)*(2*y-1))*255, 0, 255))
    print('调色：蓝、绿、红 ×', np.round(g, 3), '，亮度', round(ga, 2)); return np.stack(out, 1).round().astype(np.uint8)[None]
def look(im, lut, noise, i):
    im = cv2.LUT(im, lut); b = cv2.GaussianBlur(im, (0, 0), 1.3); im = cv2.addWeighted(im, 1.42, b, -.42, 0); h, w = im.shape[:2]; r = np.random.default_rng(i); y, x = r.integers(0, noise.shape[0]-h), r.integers(0, noise.shape[1]-w); return cv2.add(im, noise[y:y+h, x:x+w], dtype=cv2.CV_8U)
def grain(w, h, s=1.5): r = np.random.default_rng(3); n = cv2.GaussianBlur(r.normal(0, 1, (h+97, w+97)).astype(np.float32), (0, 0), .7); n = n/n.std()*s; return np.repeat(n[..., None], 3, 2).astype(np.float32).round().astype(np.int16)
def pipe(out, w, h, fps, crf, extra=()): return subprocess.Popen([ffmpeg(), '-y', '-loglevel', 'error', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-s', f'{w}x{h}', '-r', str(fps), '-i', '-', *extra, '-vf', 'scale=out_color_matrix=bt709:out_range=tv,format=yuv420p', '-c:v', 'libx264', '-preset', 'medium', '-crf', str(crf), '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-movflags', '+faststart', out], stdin=subprocess.PIPE)
def make(proj, label, title, sub, name=None, mp=None):
    u = json.load(open(f'{proj}/unit.json', encoding='utf-8')); F = sorted(glob.glob(f'{proj}/work/frames/*.jpg')); n = len(json.load(open(f'{proj}/work/route.json'))['R'])
    if len(F) < n: print(f'⚠️ 只有 {len(F)}/{n} 格，先把有的接起来看')
    h, w = rd(F[0]).shape[:2]; k = w/1080; title = title if title is not None else u.get('name', ''); sub = sub if sub is not None else (f"{u['sqft']} sqft" if u.get('sqft') else ''); lut = tone(F); nz = grain(w, h, 1.5); L1 = text(w, h, [(label, int(30*k), False, int(64*k), int(h*.803))]) if label else None; L2 = text(w, h, [(title, int(76*k), True, int(62*k), int(h*.17)), (sub, int(42*k), False, int(66*k), int(h*.17+100*k))]) if title else None; os.makedirs(f'{proj}/out', exist_ok=True); name = name or os.path.basename(os.path.abspath(proj)); o = f'{proj}/out/{name}.mp4'; p = pipe(o, w, h, 30, 17); t0 = time.time()
    if mp: import radar; mp = radar.Radar(proj, w, h, mp)
    for i, f in enumerate(F):
        im = look(rd(f), lut, nz, i); t = i/30
        if mp: im = mp.lay(im, int(os.path.basename(f)[:5]), min(1, max(0, (t-.35)/.5)))
        if L2 and t < 3.6: im = lay(im, L2, min(1, max(0, (t-.35)/.5), max(0, (3.6-t)/.6)))
        if L1: im = lay(im, L1, .8)
        p.stdin.write(im.tobytes())
        if i % 600 == 599: print(i+1, '/', len(F), '格', round(time.time()-t0), '秒', flush=True)
    p.stdin.close(); p.wait(); s = f'{proj}/out/{name}-phone.mp4'; subprocess.run([ffmpeg(), '-y', '-loglevel', 'error', '-i', o, '-vf', 'scale=720:-2:flags=lanczos', '-c:v', 'libx264', '-preset', 'slow', '-crf', '23', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', s], check=True); print('好了：', o, round(os.path.getsize(o)/1e6), 'MB；', s, round(os.path.getsize(s)/1e6), 'MB', flush=True)
def side(a, b, out, names):
    A, B = cv2.VideoCapture(a), cv2.VideoCapture(b); w, h = 540, 960; L = [text(w, h, [(t, 34, True, 24, 26)]) for t in names]; p = pipe(out, w*2+4, h, 30, 19); n = 0
    while True:
        o1, x = A.read(); o2, y = B.read()
        if not (o1 and o2): break
        q = [lay(cv2.resize(i, (w, h), interpolation=cv2.INTER_AREA), l) for i, l in zip((x, y), L)]; p.stdin.write(np.hstack([q[0], np.full((h, 4, 3), 255, np.uint8), q[1]]).tobytes()); n += 1
    p.stdin.close(); p.wait(); print('对比片', n, '格 →', out)
if __name__ == '__main__':
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); a.add_argument('cmd', choices=['shoot', 'make', 'side']); a.add_argument('args', nargs='+'); a.add_argument('--spp', type=int, default=8); a.add_argument('--w', type=int, default=1080); a.add_argument('--map', nargs='?', const='plan', choices=['plan', 'top3d', 'dark', 'light']); a.add_argument('--keep', action='store_true', help='贴图改过也接着旧的格拍'); a.add_argument('--label', default=''); a.add_argument('--title'); a.add_argument('--sub'); a.add_argument('--name'); a.add_argument('--names', default='旧,新'); a = a.parse_args()
    if a.cmd == 'shoot': shoot(a.args[0], a.spp, a.w, a.keep)
    elif a.cmd == 'make': make(a.args[0], a.label, a.title, a.sub, a.name, a.map)
    else: side(*a.args[:3], a.names.split(','))
