import sys as _sys
for _f in (_sys.stdout, _sys.stderr):   # Windows 的终端预设不是 UTF-8，印中文会出错
    try: _f.reconfigure(encoding="utf-8")
    except Exception: pass
import json,sys,os
d=json.load(open(sys.argv[1], encoding="utf-8"));x=d['materials']['drafts'][0]['draft'];m=x['materials']
print('keys',[k for k,v in m.items() if v]);print('fps',x.get('fps'),'dur',x['duration']/1e6)
idx={}
for k,v in m.items():
    if isinstance(v,list):
        for it in v:
            if isinstance(it,dict) and 'id' in it: idx[it['id']]=(k,it)
f=lambda u:round(u/1e6*24,2)
for ti,t in enumerate(x['tracks']):
    print('== track',ti,t['type'],t.get('name'),'mute',t.get('attribute'))
    for s in t['segments']:
        k,mat=idx.get(s['material_id'],('?',{}))
        name=os.path.basename(mat.get('path') or mat.get('name') or '')[:38]
        tt=s['target_timerange'];st=s.get('source_timerange') or {}
        ex=[]
        for r in s.get('extra_material_refs',[]):
            kk,mm=idx.get(r,('?',{}))
            if kk in('transitions','audio_fades','material_animations','video_effects','effects','speeds'):
                if kk=='speeds':
                    if mm.get('speed',1)!=1 or mm.get('curve_speed'): ex.append('speed=%s%s'%(mm.get('speed'),' curve' if mm.get('curve_speed') else ''))
                elif kk=='audio_fades': ex.append('fade in%.2f out%.2f'%(mm.get('fade_in_duration',0)/1e6,mm.get('fade_out_duration',0)/1e6))
                elif kk=='transitions': ex.append('TR:%s %.2fs ov=%s'%(mm.get('name'),mm.get('duration',0)/1e6,mm.get('is_overlap')))
                elif kk=='material_animations': ex.append('ANIM:'+','.join('%s/%s %.2fs'%(a.get('type'),a.get('name'),a.get('duration',0)/1e6) for a in mm.get('animations',[])))
                else: ex.append(kk+':'+str(mm.get('name')))
        kf=[c.get('property_type') for c in s.get('common_keyframes',[])]
        print('  %7.2f +%7.2f | src %8.2f +%7.2f | vol %.2f | %s:%s %s %s'%(f(tt['start']),f(tt['duration']),f(st.get('start',0)),f(st.get('duration',0)),s.get('volume',1),k,name,' '.join(ex),('KF'+str(kf)) if kf else ''))
