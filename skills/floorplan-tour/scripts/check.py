"""check.py：自己先检查，不要只靠感觉。
  python check.py plan    项目                 unit.json 画的墙、门、家私叠在户型图上 → work/check-plan.jpg
  python check.py views   项目                 每站朝 8 个方向看出去的样子 → work/check-views.jpg（排路线、选镜头朝向用）
  python check.py sheet   项目 图片夹 [--n 每行] [--w 每张多宽] [--range 起:止]     一堆格拼成一张大图 → work/check-sheet.jpg
  python check.py holes   项目                 整条路线有多少画面没有照片、要靠补（粉红色）→ work/check-holes.jpg，并说哪里要多放一站
  python check.py flicker 项目 [--at 0:300]    量「忽有忽无」：同一个 3D 点，0.4 秒前后颜色差多少 → work/check-flicker.jpg
flicker 看的是 work/frames/ 里拍好的格（没拍完也可以，有多少查多少）。平均 1% 以下、最糟 5% 以下算好。"""
import sys, os, json, glob, argparse, subprocess
import numpy as np, cv2
HERE = os.path.dirname(os.path.abspath(__file__)); rd = lambda p: cv2.imdecode(np.fromfile(p, np.uint8), 1)
def wr(p, im): cv2.imencode('.jpg', im, [1, 90])[1].tofile(p); print('→', p)
def cam(*a):
    r = subprocess.run([sys.executable, f'{HERE}/camera.py', *a], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace')
    if r.returncode: sys.exit('\n'.join(r.stdout.splitlines()[-12:]))

def plan(proj):
    u = json.load(open(f'{proj}/unit.json', encoding='utf-8')); im = rd(f"{proj}/{u.get('plan', 'plan.png')}"); lay = im.copy(); P = lambda p: tuple(int(round(v)) for v in p)
    for w in u['walls']: cv2.fillPoly(lay, [np.int32(w)], (60, 60, 230))
    for d in u['doors']: cv2.fillPoly(lay, [np.int32(d['gap'])], (80, 200, 80))
    im = cv2.addWeighted(im, .45, lay, .55, 0); cv2.polylines(im, [np.int32(u['outline'])], True, (0, 0, 200), 2)
    for d in u['doors']: cv2.line(im, P(d['hinge']), P(d['tip']), (0, 150, 0), 4, cv2.LINE_AA); cv2.circle(im, P(d['hinge']), 7, (0, 120, 0), -1)
    for w in u['windows']: cv2.line(im, P(w['a']), P(w['b']), (230, 140, 0), 6, cv2.LINE_AA)
    for f in u.get('furniture', []):
        c = (200, 60, 160)
        if 'rect' in f: a, b = P(f['rect'][:2]), P(f['rect'][2:]); cv2.rectangle(im, a, b, c, 2); q = {'N': ((a[0], a[1]), (b[0], a[1])), 'S': ((a[0], b[1]), (b[0], b[1])), 'W': ((a[0], a[1]), (a[0], b[1])), 'E': ((b[0], a[1]), (b[0], b[1]))}[f.get('back', 'N')]; cv2.line(im, *q, c, 6); t = (a[0]+4, a[1]+18)
        elif 'wall' in f: a, b = P(f['wall'][0]), P(f['wall'][1]); cv2.line(im, a, b, c, 4); t = ((a[0]+b[0])//2, (a[1]+b[1])//2)
        else: a = P(f['at']); cv2.circle(im, a, 9, c, 2); t = (a[0]+10, a[1])
        cv2.putText(im, f['item'], t, 0, .5, (120, 0, 90), 1, cv2.LINE_AA)
    for a, p in u['stations'].items(): cv2.circle(im, P(p), 11, (0, 170, 255), -1); cv2.putText(im, a, (P(p)[0]+13, P(p)[1]+6), 0, .8, (0, 90, 220), 2, cv2.LINE_AA)
    wr(f'{proj}/work/check-plan.jpg', im)
def views(proj, w=170, step=45):
    """整圈照片裁成一张张竖的画面，跟影片里看到的一样宽"""
    u = json.load(open(f'{proj}/unit.json', encoding='utf-8')); h = w*16//9; f = h/2/np.tan(np.radians(44)); X, Y = np.meshgrid(np.arange(w)-w/2+.5, np.arange(h)-h/2+.5); pt = np.radians(-6); x, y, z = X/f, -Y/f*np.cos(pt)+np.sin(pt), np.cos(pt)+Y/f*np.sin(pt); lon, lat = np.arctan2(x, z), np.arctan2(y, np.hypot(x, z)); R = []
    for a in u['stations']:
        c = [q for q in (f'{proj}/work/p-{a}.jpg', *glob.glob(f'{proj}/photo/{a}.*'), f'{proj}/base/{a}.jpg', f'{proj}/look/{a}.jpg') if os.path.exists(q)]
        if not c: continue
        im = rd(c[0]); H, W = im.shape[:2]; im = cv2.resize(im, (2048, 1024), interpolation=cv2.INTER_AREA); row = []      # 出图可能是 16:9，拉回 2:1
        for d in range(0, 360, step): i = cv2.remap(im, (((np.degrees(lon)+d+180) % 360)/360*2048-.5).astype(np.float32), ((90-np.degrees(lat))/180*1024-.5).astype(np.float32), 1, borderMode=cv2.BORDER_WRAP); t = f'{a} {d}'; cv2.putText(i, t, (5, 18), 0, .5, (0, 0, 0), 3, cv2.LINE_AA); cv2.putText(i, t, (5, 18), 0, .5, (80, 255, 255), 1, cv2.LINE_AA); row.append(cv2.copyMakeBorder(i, 0, 4, 0, 4, cv2.BORDER_CONSTANT, value=(255, 255, 255)))
        R.append(np.hstack(row))
    if not R: sys.exit('还没有底图或照片')
    wr(f'{proj}/work/check-views.jpg', np.vstack(R))
def sheet(proj, d, n, w, rng, out=None):
    F = sorted(f for f in glob.glob(f'{d}/*.jpg') if os.path.basename(f)[0].isdigit()); a, b = (rng.split(':')+[''])[:2] if rng else ('', ''); F = [f for f in F if int(a or 0) <= int(os.path.basename(f)[:5]) < int(b or 1e9)]; R = []
    for f in F: i = rd(f); i = cv2.resize(i, (w, w*i.shape[0]//i.shape[1]), interpolation=cv2.INTER_AREA); s = str(int(os.path.basename(f)[:5])); cv2.putText(i, s, (4, 14), 0, .42, (0, 0, 0), 3); cv2.putText(i, s, (4, 14), 0, .42, (80, 255, 255), 1); R.append(cv2.copyMakeBorder(i, 0, 4, 0, 4, cv2.BORDER_CONSTANT, value=(255, 255, 255)))
    if not R: sys.exit('这个夹里没有图')
    while len(R) % n: R.append(np.zeros_like(R[0]))
    wr(out or f'{proj}/work/check-sheet.jpg', np.vstack([np.hstack(R[i:i+n]) for i in range(0, len(R), n)]))
def holes(proj):
    J = json.load(open(f'{proj}/work/route.json')); R = J['R']; L = list(range(0, len(R), 20)); d = f'{proj}/work/holes'; os.makedirs(d, exist_ok=True); [os.remove(f) for f in glob.glob(f'{d}/*.jpg')]; cam('shoot', proj, d, '--w', '216', '--spp', '2', '--holes', '--frames', ','.join(map(str, L))); S = json.load(open(f'{proj}/work/views.json', encoding='utf-8'))['spots']; q = []
    for i in L: im = rd(f'{d}/{i:05d}.jpg').astype(int); q.append(((im[..., 2] > 170)&(im[..., 0] > 170)&(im[..., 1] < 110)).mean()*100)
    print('没有照片、要靠补的画面：平均 %.1f%%，最多 %.1f%%' % (np.mean(q), max(q)))
    for i, v in sorted(zip(L, q), key=lambda x: -x[1])[:6]: p = np.array(R[i][:2]); a = min(S, key=lambda a: np.linalg.norm(p-S[a][:2])); print(f'  第 {i} 格 {v:.0f}%（{a} 附近，离它 {np.linalg.norm(p-S[a][:2]):.1f} 米，镜头朝 {R[i][3] % 360:.0f} 度）')
    if max(q) > 18: print('  超过 18% 的地方：先打开图看。换个方向看不到它，就不用理；真的是一大片墙、家私，才在那附近多放一个站位（多一张照片的点数）')
    sheet(proj, d, 14, 110, '', f'{proj}/work/check-holes.jpg')
def rot(p):
    y, t, r = [np.radians(v) for v in p[3:6]]; Z = lambda a: np.array([[np.cos(a), -np.sin(a), 0], [np.sin(a), np.cos(a), 0], [0, 0, 1]]); X = lambda a: np.array([[1, 0, 0], [0, np.cos(a), -np.sin(a)], [0, np.sin(a), np.cos(a)]]); return Z(-y)@X(np.pi/2+t)@Z(-r)
def mirrors(proj):
    """镜子里是真的倒影，人一走它本来就会变，不算忽有忽无 → 回一个函数：这些 3D 点是不是在镜子上"""
    z = np.load(f'{proj}/work/bake.npz'); M = [str(x) for x in z['mats']]; T = z['T']; t = T[z['cl'][T[:, 0]] == M.index('mirror')] if 'mirror' in M else T[:0]
    if not len(t): return lambda P: np.zeros(P.shape[:-1], bool)
    g = np.arange(-1, 2); k = lambda q: (q+4096)@np.array([1 << 26, 1 << 13, 1]); c = np.unique(np.floor(z['P'][t.ravel()]/.08).astype(np.int64), axis=0); s = np.unique(k((c[:, None]+np.stack(np.meshgrid(g, g, g), -1).reshape(-1, 3)).reshape(-1, 3))); return lambda P: np.isin(k(np.floor(P/.08).astype(np.int64).clip(-4000, 4000)), s)
def flicker(proj, rng, frames=None, W=360, gap=12, step=24):
    H = W*16//9; f = H/2/np.tan(np.radians(44)); X, Y = np.meshgrid(np.arange(W)-W/2+.5, np.arange(H)-H/2+.5); D0 = np.stack([X/f, -Y/f, -np.ones_like(X)], -1); R = json.load(open(f'{proj}/work/route.json'))['R']; fr = frames or f'{proj}/work/frames'; a, b = (rng.split(':')+[''])[:2] if rng else ('', ''); L = [t for t in range(int(a or 0), min(len(R), int(b or 1e9))-gap, step) if all(os.path.exists(f'{fr}/{x:05d}.jpg') for x in (t, t+gap))]
    if not L: sys.exit('work/frames 里还没有够的格')
    d = f'{proj}/work/far'; os.makedirs(d, exist_ok=True); new = max(os.path.getmtime(f'{proj}/work/{x}') for x in ('route.json', 'bake.npz')); ok = lambda x: os.path.exists(f'{d}/{x:05d}.npy') and os.path.getmtime(f'{d}/{x:05d}.npy') > new; mir = mirrors(proj)
    if not all(ok(x) for t in L for x in (t, t+gap)): [os.remove(x) for x in glob.glob(f'{d}/*.npy')]; cam('depth', proj, d, '--w', str(W), '--h', str(H), '--frames', ','.join(str(x) for t in L for x in (t, t+gap)))
    B = lambda i: cv2.GaussianBlur(cv2.resize(rd(f'{fr}/{i:05d}.jpg'), (W, H), interpolation=cv2.INTER_AREA).astype(np.float32), (0, 0), 1.8); out = []
    for t in L:
        A, C = R[t], R[t+gap]; d1, d2 = np.load(f'{d}/{t:05d}.npy'), np.load(f'{d}/{t+gap:05d}.npy'); P = (D0*d1[..., None])@rot(A).T+np.array(A[:3]); q = (P-np.array(C[:3]))@rot(C); z = -q[..., 2]; u = (q[..., 0]/np.maximum(z, .01)*f+W/2-.5).astype(np.float32); v = (-q[..., 1]/np.maximum(z, .01)*f+H/2-.5).astype(np.float32); e = cv2.dilate(d1, np.ones((7, 7)))-cv2.erode(d1, np.ones((7, 7))) < .12*d1
        m = (z > .1)&(np.abs(cv2.remap(d2, u, v, 0, borderValue=0)-z) < .03*z+.02)&e&(P[..., 2] > .03)&(d1 < 30)&~mir(P); m = cv2.erode(m.astype(np.uint8), np.ones((5, 5))) > 0      # 两格都看得到的同一个 3D 点（地板会反光、镜子有倒影，不算）
        if m.mean() < .05: continue
        df = cv2.blur(np.abs(B(t)-cv2.remap(B(t+gap), u, v, 1)).max(-1), (7, 7)); bad = (df > 12)&m; out.append((bad.sum()/m.sum()*100, t, bad))
    x = [o[0] for o in out]; print('忽有忽无的画面：平均 %.2f%%，最糟 %.1f%%（查了 %d 对）' % (np.mean(x), max(x), len(x))); out.sort(key=lambda o: -o[0]); im = []
    for v, t, bad in out[:7]: i = cv2.resize(rd(f'{fr}/{t:05d}.jpg'), (W, H), interpolation=cv2.INTER_AREA); i[bad] = (i[bad]*.4+np.array([60, 60, 255])*.6).astype(np.uint8); cv2.putText(i, f'{t}  {v:.1f}%', (6, 22), 0, .6, (0, 255, 255), 2); im.append(i)
    print('最糟的几格：', '，'.join(f'{t}（{v:.1f}%）' for v, t, _ in out[:7])); wr(f'{proj}/work/check-flicker.jpg', np.hstack(im)); return np.mean(x), max(x)
if __name__ == '__main__':
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); a.add_argument('cmd', choices=['plan', 'views', 'sheet', 'holes', 'flicker']); a.add_argument('proj'); a.add_argument('dir', nargs='?'); a.add_argument('--n', type=int, default=14); a.add_argument('--w', type=int, default=150); a.add_argument('--range', default=''); a.add_argument('--at', default=''); a.add_argument('--out'); a = a.parse_args(); os.makedirs(f'{a.proj}/work', exist_ok=True)
    if a.cmd == 'plan': plan(a.proj)
    elif a.cmd == 'views': views(a.proj)
    elif a.cmd == 'sheet': sheet(a.proj, a.dir or f'{a.proj}/work/look', a.n, a.w, a.range, a.out)
    elif a.cmd == 'holes': holes(a.proj)
    else: flicker(a.proj, a.at, a.dir)
