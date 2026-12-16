"""Verify a Studio video preflight against the exact generated image versions approved by a reviewer."""
import sys,json
from pathlib import Path

def reviewed(workflow, status, dry, pairs):
    ids=[d.get('workflow_id') for d in (workflow,status,dry)]
    if not ids[0] or len(set(ids))!=1: raise ValueError('Mixed or missing workflow IDs')
    if not dry.get('dry_run') or dry.get('started') or dry.get('blocked'):
        raise ValueError('Require a clean no-charge video preflight')
    if not pairs or len(pairs)>3 or len(dry['ready'])!=len(pairs) or set(pairs)!={n['node_id'] for n in dry['ready']}:
        raise ValueError('Request one reviewed batch of up to three videos')
    nodes={n['id']:n for n in workflow['nodes']}
    results={n['node_id']:n for n in status['nodes']}
    for job in dry['ready']:
        v=job['node_id'];r=pairs[v];i=r['image_node']
        if not r.get('reviewed_url') or job['runs']!=1:
            raise ValueError('Need exact reviewed result and one run per clip')
        if nodes[i]['type']!='aiImage' or nodes[v]['type']!='aiVideo':
            raise ValueError('Select generated image and video nodes')
        vc=nodes[v]['data']['config']
        if vc['generationType']!='image-to-video' or vc.get('refImageCount') or job['model']!=vc['model']:
            raise ValueError('Incorrect model or generation mode')
        incoming=[(x['source'],x['sourceHandle'],x['targetHandle']) for x in workflow['edges'] if x['target']==v and x['targetHandle']!='prompt']
        if incoming!=[(i,'result','first-frame')]:
            raise ValueError('Expected exactly one generated first-frame for '+v)
        photos=[x for x in workflow['edges'] if x['target']==i and x['targetHandle'].startswith('image-')]
        if not photos or not all(nodes[e['source']]['type']=='fileUpload' and nodes[e['source']]['data']['config']['fileType']=='image' for e in photos):
            raise ValueError('First frame has no source photo')
        if results[i]['status']!='completed' or results[i]['result_url']!=r['reviewed_url'] or job['image_inputs']!=[r['reviewed_url']]:
            raise ValueError('Wrong or stale first-frame for '+v)
    return sorted(pairs)

if __name__=='__main__':
    if len(sys.argv)!=5:raise SystemExit('check_inputs.py workflow.json status.json dry.json approved.json')
    print('Matched',reviewed(*(json.loads(Path(f).read_text(encoding='utf8')) for f in sys.argv[1:])))
