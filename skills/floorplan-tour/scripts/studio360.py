"""studio360.py：把 3D 底图变成真照片（整圈 360）。用 studio.aigoal.ai 的 Nano Banana 3，4K，一个站位一张。
  python studio360.py pack  项目 [站位..]              只把底图缩好、写好提示词 → photo/upload/（没有钥匙、想自己在网页上传的用这个）
  python studio360.py quote 项目 [站位..] [--res 4K]    免费：上传底图、搭好画布、试算一次，讲会跑哪几张、大概几点。不会跑
  python studio360.py run   项目 站位.. --go            真的跑，会扣用户的点。用户看过 quote、说好了才可以用
  python studio360.py get   项目                       看进度，跑好的下载到 photo/
先跑客厅那一张，看过颜色喜欢，再跑其他的：其他站位会拿它当光色参考，整间屋才会一致。
钥匙：环境变量 AIGOAL_API_KEY 或 AIGOAL_STUDIO_KEY，或个人文件夹的 .aigoal/studio-key。不会印出来，也不会写进项目。"""
import sys, os, re, glob, json, time, hashlib, argparse, pathlib, urllib.request, urllib.error, io
from PIL import Image
URL = 'https://lqcgpujpfdnrxtpuvyfq.supabase.co/functions/v1/aigoal-api'; COST = {'1K': .13, '2K': .19, '4K': .28}      # 2026-12 量到的点数；8K 比 4K 贵，先看 studio 画面上的价钱
PROMPT = """@image1 is a full 360-degree equirectangular panorama of a 3D interior render, squeezed to 16:9. Turn it into a real 360-degree photograph of the same room, taken on a tripod inside a finished {place} at {time}.
Keep the panorama projection and every curved line exactly as it is: every wall, door frame, door leaf, window, curtain, light, cabinet, piece of furniture, cushion, plant and picture stays in the same place with the same size, shape and colour. The left edge and the right edge must still join into one continuous wall. Do not add or remove any object.
Only the realism changes: real porcelain tiles with faint reflections and thin grout, painted plaster with slight unevenness, woven fabric with soft creases and seams, linen curtains with natural folds, timber grain, real glass, natural soft light falloff and real contact shadows. Through any window: {outside}. Mirrors reflect only the empty room, no camera and no person."""
REF = "\n@image2 is a real photograph of the same home. Match its wall colour, floor tiles, light and white balance; copy none of its layout."
END = " No text, no logo, no people."

def key():
    k = (os.getenv('AIGOAL_API_KEY') or os.getenv('AIGOAL_STUDIO_KEY') or '').strip(); h = pathlib.Path.home()
    if not k and (h/'.aigoal/studio-key').exists(): k = (h/'.aigoal/studio-key').read_text().strip()
    for f in ('.zshrc', '.zprofile', '.bashrc', '.bash_profile'):
        if not k and (h/f).exists(): m = re.search(r"AIGOAL_(?:STUDIO|API)_KEY=[\"']?(aig_sk_[\w-]+)", (h/f).read_text(encoding='utf-8', errors='ignore')); k = m.group(1) if m else ''
    if not k: sys.exit('找不到 studio 钥匙。去 studio.aigoal.ai → Billing → API Keys 建一把，放进环境变量 AIGOAL_API_KEY；没有钥匙就用 pack，自己在网页上传')
    return k
def api(action, **kw):
    real = action == 'run_nodes' and not kw.get('dry_run'); body = json.dumps({'action': action, **kw}).encode()      # 真的跑只送一次，不自动重试，免得扣两次
    for n in range(1 if real else 5):
        try:
            with urllib.request.urlopen(urllib.request.Request(URL, body, {'authorization': 'Bearer '+key(), 'content-type': 'application/json'}), timeout=170) as r: d = json.loads(r.read())
            break
        except urllib.error.HTTPError as e:
            t = e.read().decode('utf-8', 'ignore')[:300]
            if e.code == 429 and 'upload' in action: sys.exit('今天用程序上传的图到上限了（平台一天 200 个）。明天再跑同一句，传过的不会重传；急的话用 photo pack，图和提示词都在 photo/upload/，自己在 studio 网页上放')
            if e.code < 500 or real: sys.exit(f'studio 回了错误（{action}，{e.code}）：{t}')
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            if real: sys.exit(f'送出去以后断线了（{e}）。可能已经在跑，不要再跑一次，用 get 看进度')
            t = str(e)
        time.sleep(3+n*3)
    else: sys.exit(f'连不上 studio（{action}）：{t}')
    if d.get('error'): sys.exit(f"studio 回了错误（{action}）：{str(d['error'])[:400]}")
    return d
def upload(p, book):
    b = pathlib.Path(p).read_bytes(); m = hashlib.md5(b).hexdigest()
    if m not in book:
        n = m[:12]+('.jpg' if b[:3] == b'\xff\xd8\xff' else '.png'); a = api('create_upload', filename=n, size_bytes=len(b))
        with urllib.request.urlopen(urllib.request.Request(a['upload_url'], b, {'Content-Type': a.get('headers', {}).get('Content-Type', 'image/jpeg')}, method='PUT'), timeout=300): pass
        book[m] = {k: v for k, v in api('finish_upload', path=a['path'], file_name=n)['node_config'].items() if k != 'label'}
    return book[m]
def squeeze(proj, a):
    """2:1 的整圈图压成 16:9（出图模型没有 2:1）；贴回来的时候程序会自己拉回去"""
    o = f'{proj}/photo/upload/{a}.jpg'; os.makedirs(os.path.dirname(o), exist_ok=True); b = f'{proj}/base/{a}.jpg'
    if not os.path.exists(b): sys.exit(f'还没有 base/{a}.jpg，先跑 house.py base')
    if not os.path.exists(o) or os.path.getmtime(o) < os.path.getmtime(b): Image.open(b).convert('RGB').resize((3840, 2160), Image.LANCZOS).save(o, quality=93)
    return o
def words(proj, u, a, ref):
    """这一站的提示词。看不到窗的房间会讲明没有窗，不然模型爱自己加一扇"""
    t = PROMPT.format(place=u.get('place', 'Malaysian condo show unit'), time=u.get('time', 'dusk'), outside=u.get('outside', 'a real hazy city skyline of ordinary office and condo towers at blue hour, exactly where @image1 shows buildings' + ('' if u.get('twin_towers') is not None else '; famous landmark towers are NOT visible anywhere'))); f = f'{proj}/work/view-{a}.npz'
    if os.path.exists(f):
        import numpy as np; O = json.load(open(f'{proj}/work/views.json', encoding='utf-8'))['objects']; z = np.load(f); i = z['i'][::8, ::8, 0]; sky = z['d'][::8, ::8] > 60; win = np.array([False]+[t_ in ('card', 'city') for _, t_, _ in O])      # 睡房的窗是一片画；客厅的大窗是真的看出去（很远），两种都要算
        if np.array([False]+[n_ == 'wardrobe' for n_, _, _ in O]+[False])[i.clip(0, len(O)+1)].mean() > .004: t += ' Everything hanging in the open wardrobe is real clothing on hangers (shirts, dresses, folded trousers), never cushions; keep the same places and colours.'
        if (win[i.clip(0, len(win)-1)]|sky).mean() < .0004: t += ' This room has NO window anywhere: do not add any window or curtain.'
    return t+(' '+u['photo_notes'][a] if a in u.get('photo_notes', {}) else '')+(REF if ref else '')+END

def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); p.add_argument('cmd', choices=['pack', 'quote', 'run', 'get']); p.add_argument('proj'); p.add_argument('at', nargs='*'); p.add_argument('--res', default='4K', choices=['2K', '4K', '8K']); p.add_argument('--go', action='store_true'); p.add_argument('--first', help='哪一站先出（预设 living，没有就第一站）'); a = p.parse_args(); proj = a.proj; u = json.load(open(f'{proj}/unit.json', encoding='utf-8')); S = list(u['stations']); first = a.first or u.get('first') or ('living' if 'living' in S else S[0]); at = a.at or S; bad = [x for x in at if x not in S]; nm = u.get('names', {})
    if bad: sys.exit(f'没有这个站位：{"、".join(bad)}。有：{"、".join(S)}')
    sty = next((f'{proj}/style.{e}' for e in ('jpg', 'jpeg', 'png') if os.path.exists(f'{proj}/style.{e}')), None); os.makedirs(f'{proj}/work', exist_ok=True); os.makedirs(f'{proj}/photo', exist_ok=True); bf = f'{proj}/work/studio.json'; B = json.load(open(bf)) if os.path.exists(bf) else {'up': {}, 'got': {}}; save = lambda: json.dump(B, open(bf, 'w'), ensure_ascii=False, indent=1)
    if a.cmd == 'pack':
        for x in at: squeeze(proj, x)
        with open(f'{proj}/photo/upload/prompt.txt', 'w', encoding='utf-8') as f:
            for x in at: f.write(f'===== {x} =====（第 1 张图：{x}.jpg'+('' if x == first and not sty else '；第 2 张图：'+('你的风格参考照' if x == first else f'出好的 {first} 那张'))+f'；16:9，4K）\n{words(proj, u, x, x != first or sty)}\n\n')
        return print(f'→ {proj}/photo/upload/ 里面有图和 prompt.txt。先出 {first}，出好的图存成 photo/站位名.png')
    if a.cmd == 'quote':
        N, E = [], []; im = dict(model='nano-banana-3', resolution=a.res, aspectRatio='16:9', runs=1, status='idle')
        def add(i, t, x, y, l, **g): N.append({'id': i, 'type': t, 'position': {'x': x, 'y': y}, 'data': {'label': l, 'config': {**g, 'label': l}}})
        def edge(s, sh, t, th): E.append({'id': f'e-{s}-{t}-{th}', 'source': s, 'sourceHandle': sh, 'target': t, 'targetHandle': th, 'type': 'deletable'})
        for j, x in enumerate(sorted(S, key=lambda x: x != first)):
            y = j*460; ref = x != first or sty; l = nm.get(x, x); add('t_'+x, 'textInput', -420, y, f'提示词 · {l}', text=words(proj, u, x, ref)); add('b_'+x, 'fileUpload', 0, y, f'3D 底图 · {l}', **upload(squeeze(proj, x), B['up'])); add('w_'+x, 'aiImage', 720, y, f'整圈照片 · {l}', imageInputCount=2 if ref else 1, **im); edge('t_'+x, None, 'w_'+x, 'prompt'); edge('b_'+x, 'output', 'w_'+x, 'image-0'); save()
            if x == first and sty: add('sty', 'fileUpload', 360, y, '光色参考', **upload(sty, B['up'])); edge('sty', 'output', 'w_'+x, 'image-1')
            elif ref: edge('w_'+first, 'result', 'w_'+x, 'image-1')
        r = api('save_workflow', name=f"{u.get('name', os.path.basename(os.path.abspath(proj)))} · 360 照片", nodes=N, edges=E, **({'workflow_id': B['wf']} if B.get('wf') else {})); B['wf'] = r.get('workflow_id') or B.get('wf'); B['res'] = a.res; save(); d = api('run_nodes', workflow_id=B['wf'], node_ids=['w_'+x for x in at], dry_run=True); rd = [n['node_id'][2:] for n in d.get('ready', [])]; c = COST.get(a.res)
        print('可以跑：', '、'.join(rd) or '没有'); bl = [(b.get('node_id', '')[2:], str(b.get('reason') or b)) for b in d.get('blocked', [])]; wt = [x for x, t in bl if 'waiting for' in t]; wt and print(f'要等 {nm.get(first, first)} 那张出好才能跑：', '、'.join(wt)); [print('还不能跑：', x, '—', t[:160]) for x, t in bl if x not in wt]; print(f'要出 {len(at)} 张 {a.res}，'+(f'一张约 {c} 点，一共约 {len(at)*c:.1f} 点' if c else '这个尺寸的点数请在 studio 画面上看')+'。还没有跑，没有扣点。'); print('画布：', r.get('edit_url') or f"https://studio.aigoal.ai/workflow?id={B['wf']}"); return print(f'用户说好以后：先跑 {first}，看过再跑其他')
    if not B.get('wf'): sys.exit('还没有画布，先跑 quote')
    if a.cmd == 'run':
        if not a.go: sys.exit('这一步会扣用户的点。先给用户看 quote 的张数和点数，他说好了再加 --go')
        if not a.at: sys.exit(f'写清楚要跑哪几站，例如：run {proj} {first} --go')
        d = api('run_nodes', workflow_id=B['wf'], node_ids=['w_'+x for x in at]); print('开始跑：', '、'.join((n if isinstance(n, str) else n.get('node_id', ''))[2:] for n in d.get('started', [])) or '没有'); [print('没有跑：', str(b)[:200]) for b in d.get('blocked', [])]; return print('过一两分钟用 get 看进度。看到 still_confirming 不要再跑一次')
    d = api('run_status', workflow_id=B['wf']); wait = 0
    for n in d['nodes']:
        x = n['node_id'][2:]; r = n.get('result_url')
        if not n['node_id'].startswith('w_'): continue
        if r and B['got'].get(x) != r:
            o = f'{proj}/photo/{x}.png'
            if os.path.exists(o): os.makedirs(f'{proj}/photo/old', exist_ok=True); os.replace(o, f'{proj}/photo/old/{x}-{int(time.time())}.png')
            with urllib.request.urlopen(r, timeout=300) as q: open(o, 'wb').write(q.read())
            B['got'][x] = r; save(); print('下载好', x, Image.open(o).size)
        elif r: print('已经有', x)
        else: wait += n.get('status') in ('running', 'processing', 'queued', 'pending'); print(x, n.get('status'), str(n.get('error') or '')[:160])
    miss = [x for x in S if not glob.glob(f'{proj}/photo/{x}.*')]; print('还在跑', wait, '张，过一两分钟再看') if wait else print('没有在跑的。还没有照片：'+'、'.join(miss) if miss else '全部有了。每一张打开看过，再跑 tour.py skin')
if __name__ == '__main__': main()
