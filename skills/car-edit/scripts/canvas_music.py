"""Read completed instrumental tracks from the user's Studio canvas. Never generate."""
import argparse,hashlib,json
from pathlib import Path
from urllib.parse import urlsplit
from score import api,download

def collect(workflow,node,folder):
    canvas=api('get_workflow',workflow_id=workflow)
    entries=[n for n in canvas['nodes'] if n['type']=='aiMusic' and n['id']==node]
    if len(entries)!=1:raise ValueError('Select one Studio AI Music node')
    cfg=entries[0]['data']['config']
    if cfg.get('status')!='completed' or not cfg.get('tracks') or not cfg.get('instrumental'):
        raise ValueError('No completed instrumental. Check the same canvas, do not regenerate.')
    rows=cfg['tracks']
    for row in rows:
        url=urlsplit(row.get('audio_url',''))
        if not row.get('id') or url.scheme!='https' or url.netloc!='aigoal.b-cdn.net':
            raise ValueError('Verify Studio track ID and delivery host before importing')
    folder.mkdir(parents=True,exist_ok=False)
    tracks=[]
    for i,row in enumerate(rows,1):
        path=folder/f'take-{i}.mp3'
        download(row['audio_url'],path)
        tracks.append(dict(file=path.name,origin='Studio AI Music',track_id=row['id'],
                           sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
    with (folder/'tracks.json').open('x') as f:json.dump(tracks,f,indent=2)
    print('Imported',len(tracks),'existing track(s)')

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('workflow');ap.add_argument('node');ap.add_argument('folder',type=Path)
    args=ap.parse_args()
    collect(args.workflow,args.node,args.folder)
