"""Frame-level review of a short edit. Candidate events are not asserted cuts."""
import argparse,csv,json,subprocess
from pathlib import Path
import numpy as np
import cv2 as cv
from scipy.signal import correlate,find_peaks

def audio(path):
    cmd=['ffmpeg','-v','error','-i',str(path),'-vn','-ac','1','-ar','24000','-f','f32le','-']
    a=np.frombuffer(subprocess.check_output(cmd),np.float32)
    if len(a)<24000:return [],[]
    frames=np.lib.stride_tricks.sliding_window_view(a,1024)[::120]
    # Five millisecond steps preserve short attacks even in fast double time.
    spec=np.abs(np.fft.rfft(frames*np.hanning(1024),axis=1)[:,:400])
    flux=np.maximum(0,np.diff(np.log1p(3*spec),axis=0)).mean(1)
    if flux.std()<1e-6:return [],[]
    peaks=find_peaks(flux,distance=16,prominence=.85*flux.std())[0]
    beats=[round(float((i+1)*.005+512/24000),4) for i in peaks]
    ac=correlate(flux-flux.mean(),flux-flux.mean(),method='fft')[len(flux)-1:]
    ac/=ac[0]
    lags=find_peaks(ac,distance=5,height=.08)[0]
    periods=sorted((k for k in lags if 30<=k<=320),key=lambda k:-ac[k])[:8]
    return beats,[dict(seconds=round(k*.005,4),bpm=round(12000/k,2),strength=round(float(ac[k]),3)) for k in periods]

def inspect(src,out):
    meta=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_entries',
        'stream=codec_type:frame=best_effort_timestamp_time,media_type','-of','json',str(src)]))
    pts=[float(f['best_effort_timestamp_time']) for f in meta['frames'] if f['media_type']=='video']
    if len(pts)<3 or pts[-1]-pts[0]>90:raise ValueError('Use a short reference excerpt up to 90 seconds')
    hits,periods=audio(src) if any(s['codec_type']=='audio' for s in meta['streams']) else ([],[])
    out.mkdir(parents=True,exist_ok=True)
    cap=cv.VideoCapture(str(src));rows=[];thumbs=[];prev=None;cv.setNumThreads(2)
    engine=cv.DISOpticalFlow_create(cv.DISOPTICAL_FLOW_PRESET_FAST)
    for i,ts in enumerate(pts):
        ok,f=cap.read()
        if not ok:raise ValueError('Could not decode timestamped frame '+str(i))
        h,w=f.shape[:2];scale=288/max(h,w)
        small=cv.resize(f,(round(w*scale),round(h*scale)),interpolation=cv.INTER_AREA)
        g=cv.cvtColor(small,cv.COLOR_BGR2GRAY)
        dx=dy=speed=diff=0.
        if prev is not None:
            field=engine.calc(prev,g,None)[::3,::3]
            dx,dy=np.median(field,axis=(0,1))
            speed=np.percentile(np.linalg.norm(field,axis=2),80)
            diff=cv.absdiff(g,prev).mean()
        prev=g
        thumbs.append(cv.imencode('.jpg',small,[1,85])[1])
        rows.append([i,ts,float(dx),float(dy),float(speed),float(diff),g.mean(),cv.Laplacian(g,cv.CV_32F).var()])
    cap.release()
    with (out/'frames.csv').open('w',newline='') as f:
        c=csv.writer(f);c.writerow(['frame','pts_s','dx_px','dy_px','speed_p80_px','mean_difference','luma','sharpness'])
        c.writerows([[r[0]]+[round(float(x),6) for x in r[1:]] for r in rows])
    data=np.array(rows)
    def scaled(x):
        return np.minimum(3,x/max(.001,np.percentile(x,90)))
    score=scaled(data[:,4])+scaled(data[:,5])+scaled(abs(np.diff(data[:,6],prepend=data[0,6])))*.38
    fps=1/max(.0001,np.median(np.diff(pts)))
    peaks=find_peaks(score,distance=max(2,round(fps*.14)),prominence=.52,height=.87)[0]
    events=[]
    for i in peaks:
        j=int(i);idx=range(max(0,j-6),min(len(rows),j+7));strip=[]
        for k in idx:
            a=cv.imdecode(thumbs[k],cv.IMREAD_COLOR)
            cv.putText(a,str(k),(3,16),0,.46,(0,207,255),1,cv.LINE_AA)
            strip.append(a)
        name=f'event-{j:05d}.jpg'
        cv.imwrite(str(out/name),np.hstack(strip))
        near=min(hits,key=lambda x:abs(x-pts[j])) if hits else None
        events.append(dict(frame=j,pts=pts[j],strip=name,nearest_onset=near,
                           onset_minus_frame_ms=round((near-pts[j])*1000) if near is not None else None))
    result=dict(frames=len(rows),analysis_width=g.shape[1],analysis_height=g.shape[0],
                audio_periods=periods,onsets=hits,events=events)
    (out/'events.json').write_text(json.dumps(result,indent=2))
    print('Review frames:',[x['frame'] for x in events])
    print('Audio periods (s):',[x['seconds'] for x in periods])

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('video',type=Path);p.add_argument('--out',type=Path,required=True)
    a=p.parse_args();inspect(a.video,a.out)
