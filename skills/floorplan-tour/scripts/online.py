"""online.py：把走动版网页放上 app.aigoal.ai → https://页名.aigoal.ai
  python online.py 项目 --slug myhome-a1 [--title 标题] [--desc 一句简介] [--view 站,朝向]
第一次＝新开一页；同一个页名再跑一次＝内容换新，网址不变。放之前要用户点头。
钥匙：app.aigoal.ai 里复制「API access」那一段（BASE、TOKEN、TENANT），存在项目夹以外的一个档，用 --key 档案 指给它；约 60 分钟过期。
--slow：慢慢传，不抢网络（用户正在开 Zoom 时加）。
--view：分享到 WhatsApp、FB 时的预览图看哪里（走动版的站位＋朝向），不写就用客厅。"""
import sys, os, re, json, base64, argparse, tempfile, subprocess
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
IMG = r'data:image/(?:png|jpeg|jpg|webp|gif);base64,[A-Za-z0-9+/=]{512,}'
RATE = []
def curl(*a, cfg='', t=240): r = subprocess.run(['curl', '-sS', *RATE, '--compressed', '--connect-timeout', '20', '--max-time', str(t), '-w', '\n%{http_code}', *(['-K', '-'] if cfg else []), *a], input=cfg.encode(), capture_output=True); o, _, k = r.stdout.decode(errors='replace').rpartition('\n'); return k, o, r.stderr.decode(errors='replace').strip()
class App:
    """app.aigoal.ai。钥匙走标准输入给 curl，不出现在程序清单、不写进项目"""
    def __init__(s, key):
        t = open(key, encoding='utf-8').read() if key else '\n'.join(f'{k}={os.environ.get(k, "")}' for k in ('TOKEN', 'TENANT', 'BASE')); g = lambda k: (re.findall(rf'^\s*(?:export\s+)?{k}=(\S+)', t, re.M) or [''])[0]
        s.b = g('BASE') or 'https://app.aigoal.ai'; s.t = g('TOKEN'); s.n = g('TENANT')
        if not s.t or not s.n: sys.exit('没有钥匙：在 app.aigoal.ai 复制 API access 那一段，存成档，用 --key 指给我')
    def __call__(s, m, p, b=None):
        f = ''
        if b is not None: q = tempfile.NamedTemporaryFile('w', suffix='.json', delete=False, encoding='utf-8'); json.dump(b, q); q.close(); f = q.name
        try: k, o, e = curl(cfg=f'url = "{s.b+p}"\nrequest = "{m}"\nheader = "Authorization: Bearer {s.t}"\nheader = "x-impersonate-tenant: {s.n}"\nheader = "content-type: application/json"\n'+(f'data-binary = "@{f}"\n'.replace('\\', '/') if f else ''))
        finally: f and os.remove(f)
        if k == '401': sys.exit('钥匙过期了（约 60 分钟就会过期）：回 app.aigoal.ai 按 refresh，复制新的那一段')
        if k == '403': sys.exit('这个账户还不能放「带程式的网页」：请你的 AIGOAL 顾问替这个账户打开（raw import），再跑一次')
        if k == '409': sys.exit('这个页名已经有人用了，换一个 --slug')
        if not k.startswith('2'): sys.exit(f'平台没有收下（{k}）{o[:200]} {e[:200]}\n5xx 多数是平台正在更新，等两分钟再跑一次就好，不会重复开页')
        return json.loads(o or '{}')

def preview(proj, view):
    """分享预览图 1200×630：从走动版的整圈图裁出一张平常的照片"""
    import numpy as np, cv2
    a, _, y = view.partition(','); d = f'{proj}/work/pano'; a = a if os.path.exists(f'{d}/{a}.jpg') else sorted(os.listdir(d))[0][:-4]; from film import tone; im = cv2.LUT(cv2.imdecode(np.fromfile(f'{d}/{a}.jpg', np.uint8), 1), tone([f'{d}/{x}' for x in sorted(os.listdir(d)) if x.endswith('.jpg')])); H, W = im.shape[:2]; w, h = 1200, 630; y, p, k = np.radians(float(y or 0)), np.radians(-6), np.tan(np.radians(92)/2)
    u, v = np.meshgrid((np.arange(w)+.5)/w*2-1, 1-(np.arange(h)+.5)/h*2); F = np.array([np.sin(y)*np.cos(p), np.sin(p), -np.cos(y)*np.cos(p)]); R = np.array([np.cos(y), 0, np.sin(y)]); D = F+u[..., None]*k*R+v[..., None]*k*h/w*np.cross(R, F); D /= np.linalg.norm(D, axis=2, keepdims=True)
    return cv2.imencode('.jpg', cv2.remap(im, ((np.arctan2(D[..., 0], -D[..., 2])/(2*np.pi)+.5)*W-.5).astype(np.float32) % W, ((.5-np.arcsin(D[..., 1])/np.pi)*H-.5).astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP), [1, 86])[1].tobytes()

def main(proj, slug, title, desc, view, key):
    if not re.fullmatch(r'[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?', slug): sys.exit('页名只可以用小写英文、数字和 -，例如 myhome-a1')
    f = f'{proj}/out/{os.path.basename(proj)}-走进去看.html'; h = open(f, encoding='utf-8').read(); esc = lambda s: s.replace('&', '&amp;').replace('<', '&lt;').replace('"', '&quot;'); u = f'https://{slug}.aigoal.ai'; title = title or re.search(r'<title>([^<]*)', h)[1]; app = App(key)
    old = next((p for p in app('GET', '/api/landing')['pages'] if p.get('slug') == slug), None); m = lambda k, v: f'<meta property="{k}" content="{v}">'
    # 平台会把网页里的图存成档、原地换成 /avatars/…，所以预览图前面先写好网址，换完刚好是一条完整的链接
    h = h.replace('</title>', '</title>'+m('og:type', 'website')+m('og:title', esc(title))+m('og:description', esc(desc))+m('og:url', u+'/')+m('og:image', u+'data:image/jpeg;base64,'+base64.b64encode(preview(proj, view)).decode())+m('og:image:width', '1200')+m('og:image:height', '630')+'<meta name="twitter:card" content="summary_large_image">', 1)
    if desc: h = re.sub(r'(<meta name="description" content=")[^"]*', lambda x: x[1]+esc(desc), h, count=1)
    n = len(re.findall(IMG, h)); print(f'上传 {len(h)/1e6:.1f} MB，{n} 张图', flush=True); pg = app('POST', '/api/landing/import', dict(html=h, mode='raw', title=title))['page']; s = app('GET', f'/api/landing/{pg["id"]}/source')['html']
    if re.search(IMG, s) or len(set(re.findall(r'/avatars/[\w.-]+', s))) < n: app('DELETE', f'/api/landing/{pg["id"]}'); sys.exit('有图没存到，没有发布。再跑一次试试')
    if old: app('POST', '/api/landing/raw-replace', dict(id=old['id'], html=s)); app('DELETE', f'/api/landing/{pg["id"]}'); print('换好了，网址不变。客人那边最多 5 分钟后看到新的')      # 换完就清掉刚才暂放的那份草稿
    else: app('POST', f'/api/landing/{pg["id"]}/publish', dict(slug=slug)); print('上线了')
    k, o, e = curl(f'{u}/?v={pg["id"]}', t=60); a = sorted(set(re.findall(r'/avatars/[\w.-]+', o))); R = list(ThreadPoolExecutor(6).map(lambda x: curl('-o', os.devnull, u+x, t=60)[0], a)); print(f'检查：网页 {k}，图 {R.count("200")}/{len(a)} 张打得开'); print(u)
    if k != '200' or R.count('200') < n: sys.exit('有东西打不开，等一分钟再打开网址看；还是不行就再跑一次')

if __name__ == '__main__':
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); a.add_argument('proj'); a.add_argument('--slug', required=True); a.add_argument('--title', default=''); a.add_argument('--desc', default=''); a.add_argument('--view', default='living,0'); a.add_argument('--key', default=''); a.add_argument('--slow', action='store_true'); a = a.parse_args(); RATE[:] = ['--limit-rate', '500k'] if a.slow else []; main(os.path.abspath(a.proj), a.slug, a.title, a.desc, a.view, a.key)
