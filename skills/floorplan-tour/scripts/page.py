"""page.py：走动版网页（像 Matterport 那样一站一站走）→ out/项目-走进去看.html。一个档案，双击就开，不用上网。
  python page.py 项目 [--title 标题] [--sub 副题] [--label 底下小字，不写就没有] [--mb 15]
            [--contact Jason --phone 012-3456789]  底下多两个按钮：WhatsApp、打电话
先要跑完 bake.py。整圈图、俯视图还没有会自动先拍（每站约 30–60 秒）；已经有就沿用，贴图重做过（又跑了 skin）会自动重拍。
站和站怎么连、怎么走、到了看哪边，都自动算。想改就写在 unit.json：
  "names":{"bed2":"睡房 2"}  每站的名字      "face":{"bed2":315}  走到那一站镜头朝哪边（0＝户型图上方，90＝右）
  "link":[["living","dining"]]  一定要相连   "unlink":[["living","bed2"]]  不要相连"""
import sys, os, io, re, json, math, base64, argparse, subprocess, heapq
from urllib.parse import quote
import numpy as np, cv2
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
NAMES = dict(entry='大门', foyer='玄关', hall='走廊', living='客厅', dining='饭厅', kitchen='厨房', wetkitchen='湿厨房', window='窗边', balcony='阳台', master='主人房', mbath='主人厕所', wardrobe='衣柜', study='书房', yard='洗衣间', store='储物间', powder='客用厕所', stairs='楼梯')
def name(a, u): b = a.rstrip('0123456789'); n = a[len(b):]; return u.get('names', {}).get(a) or NAMES.get(a) or {'bed': '睡房', 'bath': '厕所', 'balcony': '阳台'}.get(b, NAMES.get(b, a))+(' '+n if n else '')

def lite(proj, n=110000):
    """网页用的轻量 3D 屋：同一间屋，面数减到约 11 万，手机也跑得动 → work/lite.npz"""
    f = f'{proj}/work/lite.npz'; s = f'{proj}/work/shell.npz'
    if os.path.exists(f) and os.path.getmtime(f) > os.path.getmtime(s): return np.load(f)
    import bpy, house, shell; house.build(house.load(proj)); shell.windows(False); bpy.context.view_layer.update(); dg = bpy.context.evaluated_depsgraph_get(); V, T, k = [], [], 0
    for o in bpy.data.objects:
        if o.type != 'MESH' or o.hide_render: continue
        me = o.evaluated_get(dg).to_mesh(); me.calc_loop_triangles(); m = len(me.loop_triangles)
        if not m: continue
        v = np.empty(len(me.vertices)*3, np.float32); me.vertices.foreach_get('co', v); m4 = np.array(o.matrix_world); v = v.reshape(-1, 3)@m4[:3, :3].T+m4[:3, 3]; t = np.empty(m*3, np.int32); me.loop_triangles.foreach_get('vertices', t); V.append(v); T.append(t.reshape(-1, 3)+k); k += len(v)
    V, T = np.vstack(V).astype(np.float32), np.vstack(T); me = bpy.data.meshes.new('lite'); me.vertices.add(len(V)); me.vertices.foreach_set('co', V.ravel()); me.loops.add(len(T)*3); me.loops.foreach_set('vertex_index', T.astype(np.int32).ravel()); me.polygons.add(len(T)); me.polygons.foreach_set('loop_start', np.arange(0, len(T)*3, 3, dtype=np.int32)); me.update(); me.validate(); o = bpy.data.objects.new('lite', me); bpy.context.scene.collection.objects.link(o)
    if len(T) > n: d = o.modifiers.new('d', 'DECIMATE'); d.ratio = n/len(T)
    bpy.context.view_layer.update(); e = o.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh(); e.calc_loop_triangles(); v = np.empty(len(e.vertices)*3, np.float32); e.vertices.foreach_get('co', v); t = np.empty(len(e.loop_triangles)*3, np.int32); e.loop_triangles.foreach_get('vertices', t); print('网页用的 3D：', len(T), '面 →', len(t)//3, flush=True); np.savez(f, v=v.reshape(-1, 3), f=t.reshape(-1, 3).astype(np.uint32)); return np.load(f)

def links(proj, S, u):
    """哪些站相连、中间怎么走。不穿墙、不穿家私；中间夹着另一站的就不直接连"""
    import route; d, _, _, _, o = route.ground(proj); A = list(S); q = cv2.resize(d.astype(np.float32), None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA); H, W = q.shape; c = 1+4*np.clip(.5-q, 0, .5)**2/.1; c[q < .2] = 40; c[q <= .04] = np.inf; r = route.R*2; cell = {a: (min(max(int((o[1]-p[1])/r), 0), H-1), min(max(int((p[0]-o[0])/r), 0), W-1)) for a, p in S.items()}; nb = [(i, j, math.hypot(i, j)) for i in (-1, 0, 1) for j in (-1, 0, 1) if i or j]; D = {}
    for a in A:
        b = np.full((H, W), np.inf); b[cell[a]] = 0; h = [(0., cell[a])]
        while h:
            g, x = heapq.heappop(h)
            if g > b[x]: continue
            for i, j, l in nb:
                y = (x[0]+i, x[1]+j)
                if 0 <= y[0] < H and 0 <= y[1] < W and np.isfinite(c[y]) and g+l*c[y]*r < b[y]: b[y] = g+l*c[y]*r; heapq.heappush(h, (b[y], y))
        for e in A: D[a, e] = b[cell[e]]
    E = {(a, b) for i, a in enumerate(A) for b in A[i+1:] if D[a, b] < 9 and not any(D[a, x]+D[x, b] < 1.13*D[a, b] for x in A if x not in (a, b))}; grp = {a: a for a in A}
    def top(a):
        while grp[a] != a: a = grp[a]
        return a
    for a, b in E: grp[top(a)] = top(b)
    for _, a, b in sorted((D[a, b], a, b) for i, a in enumerate(A) for b in A[i+1:]):      # 一定要走得到每一站
        if top(a) != top(b): grp[top(a)] = top(b); E.add((a, b))
    has = lambda e: e if e in E else e[::-1]
    for e in map(tuple, u.get('link', [])): E.discard(e[::-1]); E.add(e)
    for e in map(tuple, u.get('unlink', [])): E.discard(has(e))
    L = {a: [] for a in A}; P = {}
    for a, b in sorted(E): p = route.path(d, o, np.array(S[a][:2], float), np.array(S[b][:2], float)); L[a].append(b); L[b].append(a); q = cv2.approxPolyDP(p.astype(np.float32)[:, None], .03, False)[:, 0]; P[f'{a}>{b}'] = [[round(float(x), 3), round(-float(y), 3)] for x, y in q]
    print('相连：', '，'.join(f'{a}-{b}' for a, b in sorted(E)), flush=True); return L, P

WANT = dict(kitchen=('counter', 'fridge'), wetkitchen=('counter', 'fridge'), dining=('dining', 'chair'), living=('sofa', 'sofa_l', 'coffee'), master=('bed', 'bedside'), bed=('bed', 'bedside'), study=('desk', 'chair'), wardrobe=('wardrobe',), mbath=('vanity', 'wc'), bath=('vanity', 'wc'), window=('out',), balcony=('out',))
LESS = dict(drapes=.4, rug=.3, screen=.2, feature=.4, woodback=.3, art=.7)
def faces(proj, S, u, fov=44):
    """每站一到朝哪边：自己这间房的家私最多、最完整的那一边。门外的不算，空墙没有分"""
    from radar import geo; m, cx, cy, _ = geo(u); O = [n if t in ('furn', 'card') else '' for n, t, _ in json.load(open(f'{proj}/work/views.json', encoding='utf-8'))['objects']]; K = sorted({*O, 'out'}-{''}); no = np.array([-1]+[K.index(n) if n else -1 for n in O]); g = .05; q = lambda p: np.round((np.float32(p)-(cx, cy))*m/g+400).astype(np.int32); ok = np.zeros((800, 800), np.uint8); gap = ok.copy(); cv2.fillPoly(ok, [q(u['outline'])], 1); [cv2.fillPoly(gap, [q(d['gap'])], 1) for d in u['doors']]; [cv2.fillPoly(ok, [q(w)], 0) for w in u['walls']]; ok[gap > 0] = 0; lab = cv2.connectedComponents(ok, connectivity=4)[1]; out = {}
    for a, p in S.items():
        z = np.load(f'{proj}/work/view-{a}.npz'); H, W = z['d'].shape; e = np.s_[4::8, 4::8]; d = z['d'][e].astype(np.float32); i = z['i'][e][..., 0]; n = d.shape[1]; el = np.radians(90-(np.arange(H)[e[0]]+.5)/H*180)[:, None]; see = np.abs(np.degrees(el)+4) < 38; y = np.radians((np.arange(n)+.5)/n*360-180); c = lambda D: (np.clip(400-(p[1]+D*np.cos(y))/g, 0, 799).astype(int), np.clip((p[0]+D*np.sin(y))/g+400, 0, 799).astype(int))
        r = lab == lab[c(np.zeros(1))][0]; t = np.arange(0, 16, g/2)[:, None]; k = (~r[c(t)]).argmax(0); door = gap[c(k*g/2+g)] > 0; near = cv2.dilate(r.astype(np.uint8), np.ones((7, 7))) > 0; o = np.where(d > 60, K.index('out'), no[np.minimum(i, len(no)-1)]); o[np.where(d > 60, door, ~near[c(d*np.cos(el))])] = -1
        A = (np.pi/H*8)**2; C = np.stack([((o == j)*np.cos(el)*see).sum(0) for j in range(len(K))])*A; T = np.array([((o == j)*np.cos(el)).sum() for j in range(len(K))])*A; x = (np.arange(n)+n//2)%n-n//2; w = np.clip(1-.6*(x/n*360/(fov/2))**2, 0, 1)*(np.abs(x/n*360) <= fov/2); F = np.fft.irfft(np.fft.rfft(C, axis=1)*np.fft.rfft(w), n, axis=1); b = a.rstrip('0123456789'); F = F/np.maximum(T, 1e-6)[:, None]*np.minimum(1, np.sqrt(T/.12))[:, None]; w = np.array([k in WANT.get(b, ()) for k in K]); s = F[w].sum(0); oth = (F*np.array([LESS.get(k, 1.) for k in K])[:, None])[~w].sum(0); s = s/max(s.max(), .2)+.4*oth/max(oth.max(), .3)      # 先看这间房该有的（厨房看厨柜、睡房看床），再看旁边
        if s.max() > .3: out[a] = int(round(s.argmax()*360/n-180))
    return out
def order(L, start, first):
    """一直按「往前走」的次序：照影片的路线；影片没去的站，走到隔壁时顺路去"""
    o = list(dict.fromkeys([start]+[a for a in first if a in L]))
    for _ in L:
        for a in [a for a in L if a not in o]:
            n = [o.index(b) for b in L[a] if b in o]
            if n: o.insert((min if len(L[a]) > 1 else max)(n)+1, a)
    return o+[a for a in L if a not in o]
def call(who, phone, title):
    """联络按钮。019… 这种马来西亚号码会自动加 6；别国的请写 +65…"""
    if not phone: return ''
    d = re.sub(r'\D', '', phone); d = '6'+d if d.startswith('0') else d; e = lambda x: x.replace('&', '&amp;').replace('<', '&lt;').replace('"', '&quot;')
    t = quote(f'你好{" "+who if who else ""}，我看了 {title} 的 3D，想了解多一点。')
    return f'<div class="call"><a class="wa" href="https://wa.me/{d}?text={t}" target="_blank" rel="noopener">WhatsApp {e(who)}</a><a href="tel:+{d}">打电话 {e(phone)}</a></div>'

def main(proj, title, sub, label, mb, who='', phone=''):
    u = json.load(open(f'{proj}/unit.json', encoding='utf-8')); w = f'{proj}/work'; S = json.load(open(f'{w}/views.json', encoding='utf-8'))['spots']; run = lambda *a: subprocess.run([sys.executable, f'{HERE}/camera.py', *a], check=True)
    if os.path.exists(f'{w}/bake.npz'):      # 贴图重做过，旧的整圈图、俯视图就不对了
        bk = os.path.getmtime(f'{w}/bake.npz'); bad = [f for f in [f'{w}/pano/{a}.jpg' for a in S]+[f'{w}/top.jpg'] if os.path.exists(f) and os.path.getmtime(f) < bk]
        for f in bad: os.remove(f)
        if bad: print(f'贴图改过，{len(bad)} 张旧图重拍，约 {max(1, len(bad)*.8):.0f} 分钟', flush=True)
    if any(not os.path.exists(f'{w}/pano/{a}.jpg') for a in S): run('pano', proj, f'{w}/pano')
    if not os.path.exists(f'{w}/top.jpg'): run('top', proj, w)
    z = lite(proj); L, P = links(proj, S, u); v = z['v'][:, [0, 2, 1]]*[1, 1, -1]; unit = float(np.abs(v).max()/32000); b64 = lambda x: base64.b64encode(x).decode(); r = json.load(open(f'{proj}/route.json', encoding='utf-8')) if os.path.exists(f'{proj}/route.json') else {}; st = r.get('start', dict(at=list(S)[0], look=0)); face = {**{x['go']: x['look'] for x in r.get('steps', [])[::-1] if 'go' in x and 'look' in x}, **faces(proj, S, u), st['at']: st.get('look', 0), **u.get('face', {})}
    if any(a not in face for a in S): import route; I = route.blank(proj, S); face = {**{a: int(I[a].argmax()*360/len(I[a])-180) for a in S}, **face}      # 没指定就看最丰富的那一边
    from house import origin, scale; m = json.load(open(f'{w}/top.json')); rd = lambda f: cv2.imdecode(np.fromfile(f, np.uint8), 1); tp = rd(f'{w}/top.jpg'); tp = cv2.resize(tp, (900, 900*tp.shape[0]//tp.shape[1]), interpolation=cv2.INTER_AREA); pts = b64(np.round(v/unit).astype('<i2').tobytes()); idx = b64(z['f'].astype('<u4').tobytes()); js = open(f'{HERE}/../assets/viewer.js', encoding='utf-8').read().replace('</script', '<\\/script'); room = mb*1e6-len(pts)-len(idx)-len(js)-4e5
    from film import tone; lut = tone([f'{w}/pano/{a}.jpg' for a in S])      # 跟影片同一套调色，两边看起来才一样
    def pic(a): i = cv2.LUT(rd(f'{w}/pano/{a}.jpg'), lut); return cv2.addWeighted(i, 1.3, cv2.GaussianBlur(i, (0, 0), 1.2), -.3, 0)
    for q in (93, 90, 86, 82, 78, 72, 66):      # 照片在大小限制内尽量清楚
        F = {a: cv2.imencode('.webp', pic(a), [cv2.IMWRITE_WEBP_QUALITY, q])[1].tobytes() for a in S}
        if sum(map(len, F.values()))*4/3 < room: break
    D = dict(stations=[dict(id=a, name=name(a, u), x=round(p[0], 4), z=round(-p[1], 4), face=face[a]) for a, p in S.items()], eye=u.get('eye', 1.5), start=st['at'], yaw=st.get('look', 0), links=L, tour=order(L, st['at'], [x['go'] for x in r.get('steps', []) if 'go' in x]), paths=P, unit=unit, pts=pts, idx=idx, photos={a: 'data:image/webp;base64,'+b64(x) for a, x in F.items()}, map=m, top='data:image/jpeg;base64,'+b64(cv2.imencode('.jpg', tp, [1, 88])[1].tobytes()))
    esc = lambda s: s.replace('&', '&amp;').replace('<', '&lt;').replace('"', '&quot;'); h = open(f'{HERE}/../assets/page.html', encoding='utf-8').read()
    for k, x in (('__TITLE__', esc(title or u.get('title') or u.get('name', os.path.basename(proj)))), ('__SUB__', esc(sub or u.get('sub') or (f"{u['sqft']} sqft" if u.get('sqft') else ''))), ('__LABEL__', esc(label)), ('__SHARE__', ''), ('__CALL__', call(who, phone, title or u.get('title') or u.get('name', os.path.basename(proj)))), ('__RATIO__', f"{m['w']/m['h']:.3f}"), ('__DATA__', json.dumps(D, ensure_ascii=False).replace('</', '<\\/')), ('__JS__', js)): h = h.replace(k, x)
    os.makedirs(f'{proj}/out', exist_ok=True); o = f'{proj}/out/{os.path.basename(proj)}-走进去看.html'; open(o, 'w', encoding='utf-8').write(h); print(f'→ {o}  {len(h.encode())/1e6:.1f} MB（照片质量 {q}）')

if __name__ == '__main__':
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); a.add_argument('proj'); a.add_argument('--title'); a.add_argument('--sub'); a.add_argument('--label', default=''); a.add_argument('--contact', default=''); a.add_argument('--phone', default=''); a.add_argument('--mb', type=float, default=15.); a = a.parse_args(); main(os.path.abspath(a.proj), a.title, a.sub, a.label, a.mb, a.contact, a.phone)
