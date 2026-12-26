"""radar.py：影片角落的小地图。户型图＋「你在这里」的蓝点＋会转的扇形（镜头看到哪边就亮哪边，遇到墙会停）。
  film.py make 项目 --map            右上角放小地图（不用重拍，只是叠上去）
  python radar.py 项目 格 [格 …]      先看几格的样子 → work/map-test.jpg"""
import sys, os, json, math
import numpy as np, cv2
rd = lambda p: cv2.imdecode(np.fromfile(p, np.uint8), 1)
SS = 2
def geo(u):
    """米 → 图纸像素（跟 house.py 的 scale / origin 同一个算法，这里不想为了它载入 Blender）"""
    o = u['outline']; ar = abs(sum(a[0]*b[1]-b[0]*a[1] for a, b in zip(o, o[1:]+o[:1])))/2; r = u.get('ruler'); s = r['m']/math.dist(r['a'], r['b']) if r else math.sqrt(u['sqft']*.092903/ar)
    xs, ys = zip(*o); cx, cy = (min(xs)+max(xs))/2, (min(ys)+max(ys))/2; xs, ys = zip(*o, *[p for w in u['walls'] for p in w]); return s, cx, cy, (min(xs), min(ys), max(xs), max(ys))
class Radar:
    def __init__(s, proj, w, h, style='plan', size=.33, right=.042, top=.128):
        u = json.load(open(f'{proj}/unit.json', encoding='utf-8')); s.R = json.load(open(f'{proj}/work/route.json'))['R']; m, cx, cy, (x0, y0, x1, y1) = geo(u); W, H = x1-x0, y1-y0; pad = .045*max(W, H)
        bw = w*size; k = min(bw/(W+2*pad), bw*1.24/(H+2*pad)); s.k = k*SS; s.o = (x0-pad, y0-pad); s.m = m; s.c = (cx, cy); bw, bh = int(round(k*(W+2*pad))), int(round(k*(H+2*pad))); g = int(round(w*.022)); s.g = g; s.bw, s.bh = bw, bh; s.X, s.Y = int(w-w*right-bw), int(h*top); s.u1 = w/1080*SS
        n = (bh*SS, bw*SS); q = lambda p: np.round((np.float32(p)-s.o)*s.k*16).astype(np.int32)
        wall = np.zeros(n, np.uint8); [cv2.fillPoly(wall, [q(p)], 255, cv2.LINE_AA, 4) for p in u['walls']]; stop = wall.copy(); [cv2.fillPoly(stop, [q(d['gap'])], 255, cv2.LINE_AA, 4) for d in u['doors'] if d.get('main')]; s.wall = stop > 127      # 大门是关着的，扇形不可以漏出去
        fl = np.zeros(n, np.uint8); cv2.fillPoly(fl, [q(u['outline'])], 255, cv2.LINE_AA, 4)
        s.card = getattr(s, style)(u, proj, n, q, wall, fl)
        r = int(bw*SS*.055); c = np.zeros(n, np.uint8); cv2.rectangle(c, (r, 0), (n[1]-r, n[0]), 255, -1); cv2.rectangle(c, (0, r), (n[1], n[0]-r), 255, -1); [cv2.circle(c, z, r, 255, -1, cv2.LINE_AA) for z in ((r, r), (n[1]-r, r), (r, n[0]-r), (n[1]-r, n[0]-r))]
        s.a = cv2.resize(c, (bw, bh), interpolation=cv2.INTER_AREA).astype(np.float32)/255*s.op; f = np.pad(cv2.resize(c, (bw, bh), interpolation=cv2.INTER_AREA).astype(np.float32)/255, g); s.sh = cv2.GaussianBlur(f, (0, 0), g*.42)*.34
        s.card = s.card.astype(np.float32); s.base = cv2.resize(s.card, (bw, bh), interpolation=cv2.INTER_AREA); s.gx, s.gy = np.meshgrid(np.arange(n[1], dtype=np.float32)+.5, np.arange(n[0], dtype=np.float32)+.5)
    def lines(s, u, q, img, wall, line, win, t):
        """照 unit.json 画：家私淡淡的线、窗、门、墙"""
        T = lambda v: max(1, int(round(v*s.u1))); from_r = lambda r: [[r[0], r[1]], [r[2], r[1]], [r[2], r[3]], [r[0], r[3]]]
        for f in u['furniture']:
            if f['item'] in ('rug', 'drapes', 'art', 'feature', 'screen', 'woodback', 'tvpanel', 'tvwall'): continue
            if 'rect' in f: cv2.polylines(img, [q(from_r(f['rect']))], True, line, T(1), cv2.LINE_AA, 4)
            elif 'at' in f: cv2.circle(img, tuple(int(v) for v in q(f['at'])), int(.24/s.m*s.k*16), line, T(1), cv2.LINE_AA, 4)
        for d in u['doors']:
            a, b = np.float32(d['hinge']), np.float32(d['tip']); cv2.polylines(img, [q([a, b])], False, t, T(1.6), cv2.LINE_AA, 4)
        for e in u['windows']+u.get('louvres', []): cv2.polylines(img, [q([e['a'], e['b']])], False, win, T(3), cv2.LINE_AA, 4)
        z = (wall.astype(np.float32)/255)[..., None]; return (img*(1-z)+np.float32(t)*z)
    def dark(s, u, proj, n, q, wall, fl):
        s.op = .86; im = np.zeros((*n, 3), np.uint8); im[:] = (34, 29, 26); z = (fl/255.)[..., None]; im = (im*(1-z)+np.float32((62, 54, 48))*z).astype(np.uint8); return s.lines(u, q, im, wall, (128, 118, 110), (235, 190, 120), (246, 246, 246))
    def light(s, u, proj, n, q, wall, fl):
        s.op = .95; im = np.zeros((*n, 3), np.uint8); im[:] = (240, 245, 247); z = (fl/255.)[..., None]; im = (im*(1-z)+np.float32((252, 253, 254))*z).astype(np.uint8); return s.lines(u, q, im, wall, (178, 188, 200), (215, 170, 110), (62, 66, 74))
    def plan(s, u, proj, n, q, wall, fl):
        s.op = .95; p = rd(os.path.join(proj, u.get('plan', 'plan.png'))); A = np.float32([[1/s.k, 0, s.o[0]], [0, 1/s.k, s.o[1]]]); t = max(1, 1/s.k); p = cv2.GaussianBlur(p, (0, 0), .5*t) if t > 1 else p; return cv2.warpAffine(p, A, n[::-1], flags=cv2.INTER_LINEAR|cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE).astype(np.float32)
    def top3d(s, u, proj, n, q, wall, fl):
        s.op = .97; p = rd(f'{proj}/work/top.jpg'); j = json.load(open(f'{proj}/work/top.json')); a = p.shape[1]/j['w']; b = p.shape[0]/j['h']; X = lambda x: ((x-s.c[0])*s.m-j['x0'])*a; Y = lambda y: ((y-s.c[1])*s.m-j['z0'])*b
        A = np.float32([[s.m*a/s.k, 0, X(s.o[0])], [0, s.m*b/s.k, Y(s.o[1])]]); return cv2.warpAffine(p, A, n[::-1], flags=cv2.INTER_AREA|cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE).astype(np.float32)
    def at(s, i): x, y, _, yaw = s.R[min(i, len(s.R)-1)][:4]; return (x/s.m+s.c[0]-s.o[0])*s.k, (-y/s.m+s.c[1]-s.o[1])*s.k, math.radians(yaw)
    def draw(s, i, clip=True, fov=57.2, reach=3.3, col=(255, 126, 16)):
        """第 i 格的小地图。扇形的宽度＝镜头真的看到的宽度。只重画扇形旁边那一块，快很多"""
        x, y, a = s.at(i); R = reach/s.m*s.k; hf = math.radians(fov/2); n = s.wall.shape; e = int(max(R, 34*s.u1))+4; B = [max(0, int(y)-e)//SS*SS, min(n[0], (int(y)+e)//SS*SS), max(0, int(x)-e)//SS*SS, min(n[1], (int(x)+e)//SS*SS)]; bx = np.s_[B[0]:B[1], B[2]:B[3]]
        dx, dy = s.gx[bx]-x, s.gy[bx]-y; r = np.hypot(dx, dy); t = (np.arctan2(dx, -dy)-a+np.pi)%(2*np.pi)-np.pi; far = R
        if clip:
            th = np.linspace(-hf, hf, 121); st = np.arange(0, R, 1.); px = (x+np.sin(a+th)[:, None]*st).astype(int).clip(0, n[1]-1); py = (y-np.cos(a+th)[:, None]*st).astype(int).clip(0, n[0]-1); hit = s.wall[py, px]; d = np.where(hit.any(1), hit.argmax(1), len(st)).astype(np.float32); far = np.interp(t, th, d)
        al = np.clip((hf-np.abs(t))*np.maximum(r, 1)/SS+.5, 0, 1)*np.clip((far-r)/SS+.5, 0, 1)*(.82-.56*np.clip(r/R, 0, 1)); im = s.card[bx]*(1-al[..., None])+np.float32(col)*al[..., None]
        ph = (i%54)/54; ring = np.clip(1.3*s.u1-np.abs(r-s.u1*(10+22*ph)), 0, 1)*.7*(1-ph); im = im*(1-ring[..., None])+np.float32(col)*ring[..., None]
        for rr, c in ((11.5*s.u1, (255, 255, 255)), (8*s.u1, col)): z = np.clip(rr-r+.5, 0, 1)[..., None]; im = im*(1-z)+np.float32(c)*z
        o = s.base.copy(); o[B[0]//SS:B[1]//SS, B[2]//SS:B[3]//SS] = cv2.resize(im, None, fx=1/SS, fy=1/SS, interpolation=cv2.INTER_AREA); return o
    def lay(s, im, i, op=1., **k):
        """叠到一格画面上（右上角、圆角、淡淡的影子）"""
        if op <= 0: return im
        g = s.g; Y, X = s.Y-g+int(g*.3), s.X-g; q = im[Y:Y+s.bh+2*g, X:X+s.bw+2*g]; q[:] = (q*(1-s.sh[:q.shape[0], :q.shape[1], None]*op)).astype(np.uint8); q = im[s.Y:s.Y+s.bh, s.X:s.X+s.bw]; a = (s.a*op)[..., None]; q[:] = (q*(1-a)+s.draw(i, **k)*a+.5).clip(0, 255).astype(np.uint8); return im
if __name__ == '__main__':
    P = sys.argv[1]; L = [int(v) for v in sys.argv[2:]] or [300]; o = []
    for i in L: im = rd(f'{P}/work/frames/{i:05d}.jpg'); m = Radar(P, im.shape[1], im.shape[0]); o.append(cv2.resize(m.lay(im, i), None, fx=.6, fy=.6, interpolation=cv2.INTER_AREA))
    cv2.imencode('.jpg', np.hstack(o), [1, 92])[1].tofile(f'{P}/work/map-test.jpg'); print('→', f'{P}/work/map-test.jpg')
