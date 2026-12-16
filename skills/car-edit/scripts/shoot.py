"""Agent-side photo upload, graph creation, staged runs and recovery. No Run All."""
import argparse,hashlib,json,time,urllib.request
from pathlib import Path
from score import api,connection,download
from graph import build
from check_inputs import reviewed

def read(path):return json.loads(path.read_text(encoding='utf8'))
def save(path,data):
    with path.open('x',encoding='utf8') as f:json.dump(data,f,ensure_ascii=False,indent=2)
def upload(path):
    slot=api('create_upload',filename=path.name,size_bytes=path.stat().st_size)
    if slot['method']!='PUT' or not slot['upload_url'].startswith('https://'):raise ValueError('Invalid upload slot')
    req=urllib.request.Request(slot['upload_url'],method='PUT',data=path.read_bytes(),headers=slot['headers'])
    with connection().open(req,timeout=120) as response:response.read()
    return api('finish_upload',path=slot['path'],file_name=path.name)['node_config']

def prepare(root):
    brief=read(root/'brief.json')
    for shot in brief['shots']:
        if 'photo' in shot:
            path=root/shot['photo']
            stored=root/(hashlib.sha256(path.read_bytes()).hexdigest()+'.upload.json')
            if not stored.exists():save(stored,upload(path))
            shot['source']=read(stored)
    graph=build(brief)
    canvas=root/'canvas.json'
    if not canvas.exists():save(canvas,api('save_workflow',**graph))
    wid=read(canvas)['workflow_id']
    result=api('validate_workflow',workflow_id=wid)
    if not result['validation']['ok'] or any(result.get(k) for k in ['empty_uploads','empty_prompts','broken_edges']):
        raise ValueError('Canvas not ready. Inspect validation first.')
    print(read(canvas)['edit_url'])

def stage(root,ids,execute=False):
    wid=read(root/'canvas.json')['workflow_id']
    if not ids or len(set(ids))!=len(ids):raise ValueError('Specify unique node IDs')
    video=all(i.startswith('video') for i in ids)
    if not video and not all(i.startswith('image') for i in ids):raise ValueError('Separate images and motion')
    if len(ids)>(3 if video else 20):raise ValueError('Split this batch')
    wf=api('get_workflow',workflow_id=wid)
    nodes={n['id']:n for n in wf['nodes']}
    status=api('run_status',workflow_id=wid)
    prior={n['node_id']:n for n in status['nodes']}
    todo=[]
    for uid in ids:
        if not uid.isalnum() or nodes[uid]['type']!=('aiVideo' if video else 'aiImage'):raise ValueError('Incorrect node')
        cfg=nodes[uid]['data']['config']
        if (root/(uid+'.submitted')).exists() or uid in prior or cfg.get('resultUrl') or cfg.get('historyId') or cfg.get('allHistoryIds'):continue
        if cfg.get('status','idle')!='idle':raise ValueError('Check existing run before submitting')
        if video and (cfg.get('model')!='happywan' or cfg.get('resolution')!='480p' or str(cfg.get('duration'))!='4' or cfg.get('generateAudio')!=False):
            raise ValueError('Only silent HappyWan 480p 4s supported here')
        todo.append(uid)
    if todo:
        dry=api('run_nodes',workflow_id=wid,node_ids=todo,dry_run=True)
        if not dry.get('dry_run') or dry.get('blocked') or dry.get('started') or {i['node_id'] for i in dry['ready']}!=set(todo):raise ValueError('Blocked preflight')
        for row in dry['ready']:
            if row['runs']!=1 or len(row['image_inputs'])!=1 or row['model'] not in (['happywan'] if video else ['seedream-5.5','nano-banana-3']):
                raise ValueError('Unexpected inputs, model or run count')
            print(row['node_id'],row['title'],row['model'],row['runs'])
        if video:
            approved=read(root/'approved.json')
            reviewed(wf,status,dry,{i:approved[i] for i in todo})
        # Pin all quoted inputs before execution. A changed wire, prompt or model requires fresh review.
        snap=root/('preflight-'+'-'.join(sorted(todo))+'.json')
        config={i:nodes[i]['data']['config'] for i in todo}
        compare=dict(workflow_id=wid,ready=sorted(dry['ready'],key=lambda r:r['node_id']),config=config)
        if not execute:
            snap.write_text(json.dumps(compare,ensure_ascii=False),encoding='utf8');return
        if not snap.exists() or read(snap)!=compare:raise ValueError('Run and inspect the latest preflight before authorizing')
        for i in todo:save(root/(i+'.submitted'),{'workflow_id':wid,'batch':todo})
        started=api('run_nodes',workflow_id=wid,node_ids=todo)
        if started.get('failed') or any(j.get('not_on_canvas') for j in started['started']):
            save(root/('inspect-'+todo[0]+'.json'),started)
            raise RuntimeError('Inspect history. Do not resubmit.')
    if not execute:return
    for attempt in range(45):
        result=api('run_status',workflow_id=wid)
        rows={n['node_id']:n for n in result['nodes']}
        for uid in ids:
            row=rows.get(uid,{})
            if row.get('status')=='failed':raise RuntimeError('Check failed node '+uid)
            if row.get('status')!='completed' or not row.get('result_url'):continue
            path=root/(uid+('.mp4' if video else '.jpg'))
            receipt=root/(uid+'.result.json')
            if receipt.exists() and read(receipt)['result_url']!=row['result_url']:raise RuntimeError('Run version changed')
            if not path.exists() or not receipt.exists():download(row['result_url'],path)
            if not receipt.exists():save(receipt,dict(row,sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
        if all((root/(i+'.result.json')).exists() for i in ids):return
        time.sleep(60 if video else 20)
    raise TimeoutError('Resume this batch in the same folder. No new submission.')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('folder',type=Path)
    p.add_argument('action',choices=['prepare','preflight','run']);p.add_argument('nodes',nargs='*')
    a=p.parse_args()
    if a.action=='prepare':prepare(a.folder)
    else:stage(a.folder,a.nodes,a.action=='run')
