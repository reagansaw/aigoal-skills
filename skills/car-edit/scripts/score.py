"""Quote or start ONE Studio instrumental. Resume using the same private job directory."""
import argparse, hashlib, json, os, ssl, time, uuid, urllib.request, urllib.error
from pathlib import Path

URL='https://lqcgpujpfdnrxtpuvyfq.supabase.co/functions/v1/aigoal-api'
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args):return None

def connection():
    try:
        import certifi
        context=ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        context=ssl.create_default_context()
    return urllib.request.build_opener(urllib.request.HTTPSHandler(context=context),NoRedirect())

def api(action,**args):
    key=os.getenv('AIGOAL_STUDIO_KEY') or os.getenv('AIGOAL_API_KEY')
    if not key:key=(Path.home()/'.aigoal/studio-key').read_text().strip()
    req=urllib.request.Request(URL,data=json.dumps(dict(action=action,**args)).encode(),
          headers={'Authorization':'Bearer '+key.strip(),'Content-Type':'application/json'})
    try:
        with connection().open(req,timeout=100) as r:reply=json.load(r)
    except urllib.error.HTTPError as err:
        raise RuntimeError(f'{action} returned HTTP {err.code}. Check status before any new charge.') from None
    if reply.get('error'):raise RuntimeError(action+' failed. Do not submit a replacement job.')
    return reply

def download(url,path):
    if not url.startswith('https://'):raise ValueError('Expected a secure Studio result URL')
    tmp=path.with_suffix('.partial')
    with connection().open(url,timeout=100) as r,tmp.open('wb') as f:
        while block:=r.read(1024*128):
            if f.tell()+len(block)>128*1024**2:raise ValueError('Media too large')
            f.write(block)
    if not tmp.stat().st_size:raise ValueError('Empty result')
    tmp.replace(path)

def run(root,brief,limit=None):
    root.mkdir(parents=True,exist_ok=True)
    job=root/'music-job.json'
    if not job.exists():
        if 'music' not in api('get_schema',sections=['music']):
            raise RuntimeError('This Studio endpoint has no direct music API yet. No job was started. See references/auto.md for the Studio canvas fallback.')
        quote=api('music_quote',**brief)['credits']
        if not (0<quote<1e6):raise ValueError('Invalid quote')
        print('Studio AI Music quote',quote,flush=True)
        if limit is None:return
        if not quote<=limit:raise ValueError('Over the approved music budget')
        state=dict(request_id=str(uuid.uuid4()),expected_credits=quote,brief=brief)
        with job.open('x') as f:json.dump(state,f)
        # A lost response still leaves the request ID on disk. Never retry a paid POST.
        api('generate_music',request_id=state['request_id'],expected_credits=quote,**brief)
    state=json.loads(job.read_text())
    if state['brief']!=brief:raise ValueError('This folder is already bound to another composition')
    uid=state['request_id']
    for _ in range(60):
        result=api('music_status',request_id=uid)
        status=result['status']
        if status=='failed':raise RuntimeError('Music failed. Check refund status before any new request.')
        if status=='completed':
            tracks=[]
            for i,row in enumerate(result['tracks'],1):
                path=root/f'take-{i}.mp3'
                download(row['audio_url'],path)
                tracks.append(dict(file=path.name,origin='Studio AI Music',request_id=uid,
                   track_id=row.get('id') or f'{uid}-{i}',sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
            if not tracks:raise ValueError('Missing track')
            (root/'tracks.json').write_text(json.dumps(tracks,indent=2))
            print('Saved',len(tracks),'take(s). Credits:',result.get('credits_used'));return tracks
        time.sleep(20)
    raise TimeoutError('Run the same command with the same folder to resume polling')
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('folder',type=Path);p.add_argument('title');p.add_argument('style',type=Path)
    p.add_argument('--max-credits',type=float,help='Only pass within a confirmed budget. Otherwise quote only.')
    p.add_argument('--duration',type=int)
    a=p.parse_args()
    brief=dict(title=a.title,style=a.style.read_text(encoding='utf8').strip())
    if a.duration is not None:brief['duration']=a.duration
    run(a.folder,brief,a.max_credits)
