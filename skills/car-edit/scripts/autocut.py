"""Choose one continuous passage, fit cuts to accents, then render approved video."""
import argparse,json,os,subprocess
from pathlib import Path
import numpy as np
from beats import measure
from edit import render,check

def choose(pulse,duration,marks):
    step=60/pulse['bpm']
    times,levels=np.array(pulse['accents']).T
    total=marks[-1]
    if len(times)<6 or total<2:raise ValueError('Insufficient musical landmarks')
    best=None
    for start in times[times+step*total+.07<=duration]:
        # Score an entire phrase, including transients between cuts. No splicing different takes.
        grid=start+step*np.arange(0,total+.01)
        targets=start+step*np.asarray([0]+marks)
        def nearest(seq):
            d=np.abs(seq[:,None]-times)
            fit=levels*np.exp(-.5*(d/.034)**2)
            pos=fit.argmax(axis=1)
            return fit.max(axis=1),np.where(d[np.arange(len(seq)),pos]<.048,times[pos],seq)
        beat,_=nearest(grid)
        weight,snap=nearest(targets)
        quality=float(.45*beat.mean()+.4*weight.mean()+.1*weight[0]+.05*weight[-1])
        if best is None or quality>best[0]:
            # Start a few milliseconds before attack, keep a short tail on the final accent.
            begin=max(0,float(snap[0])-.023)
            cuts=np.round(snap[1:]-begin,5)
            cuts[-1]=min(duration-begin-.025,cuts[-1]+.12)
            best=quality,begin,cuts.tolist(),weight[1:-1].round(3).tolist()
    if best is None:raise ValueError('No take long enough for this arrangement')
    return best

def arrange(template,manifest):
    plan=json.loads(template.read_text(encoding='utf8'))
    marks=[float(c['beat']) for c in plan['cuts']]
    if not marks or np.min(np.diff([0]+marks))<.5:raise ValueError('Use increasing cumulative beats')
    winner=None
    for track in json.loads(manifest.read_text()):
        path=manifest.resolve().parent/track['file'];check(path,track)
        if track.get('origin')!='Studio AI Music' or not track.get('track_id'):raise ValueError('Unverified soundtrack')
        length=float(subprocess.check_output(['ffprobe','-v','error','-show_entries','format=duration','-of','csv=p=0',str(path)]))
        try:
            pulse=measure(str(path))
            quality,start,ends,weights=choose(pulse,length,marks)
        except ValueError:continue
        if winner is None or winner[0]<quality:
            winner=quality,start,ends,weights,pulse,dict(track,file=os.path.relpath(path,template.resolve().parent))
    if not winner:raise ValueError('No continuous rhythmic take. Review the tracks without regenerating.')
    quality,start,ends,weights,pulse,track=winner
    if quality<.12:raise ValueError('Weak beat alignment. Inspect waveform and mark cuts locally.')
    for clip,end in zip(plan['cuts'],ends):clip['end']=end
    for t in plan.get('titles',[]):
        t['time']=np.interp(t['beats'],[0]+marks,[0]+ends).round(5).tolist()
    plan['music']=dict(track,start=round(start,5))
    plan['timing']=dict(bpm=pulse['bpm'],confidence=pulse['confidence'],alignment=round(quality,3),cut_strength=weights)
    return plan

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('template',type=Path);ap.add_argument('manifest',type=Path);ap.add_argument('output',type=Path)
    ap.add_argument('--plan-only',action='store_true')
    a=ap.parse_args()
    result=arrange(a.template,a.manifest)
    path=a.template.with_name(a.output.stem+'-edit.json')
    with path.open('x',encoding='utf8') as f:json.dump(result,f,indent=2,ensure_ascii=False)
    print(path,result['timing'],flush=True)
    if not a.plan_only:render(path,a.output)
