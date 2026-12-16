"""Render reviewed motion clips to measured music markers. No paid operations."""
import argparse, json, subprocess, tempfile, math, hashlib
from pathlib import Path
import cv2 as cv
import numpy as np
from PIL import ImageFont, ImageDraw, Image
from flow import Take,bridge,SWEEPS,contour,sweep
from motion import ramp,transition,hero,MOVES

def digest(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def check(path,item):
    if not path.is_file() or item.get('sha256')!=digest(path):
        raise ValueError('Missing or unverified file: '+str(path))

def glyph(font,text,width):
    face=ImageFont.truetype(str(font),210)
    x,y,r,b=face.getbbox(text)
    canvas=Image.new('L',(r-x+6,b-y+6))
    ImageDraw.Draw(canvas).text((3-x,3-y),text,font=face,fill=255)
    return cv.resize(np.asarray(canvas),(width,round(width*canvas.height/canvas.width)),interpolation=cv.INTER_AREA)

def audio_filter(plan,start,length):
    # Fade only after loudness processing so the compressor cannot lift the intro.
    bpm=float(plan.get('timing',{}).get('bpm') or 128)
    if not math.isfinite(bpm) or bpm<=0:raise ValueError('Invalid BPM')
    fade=float(plan.get('fade_in_seconds',min(.60,max(.32,60/bpm))))
    if not math.isfinite(fade) or fade<0:raise ValueError('Invalid fade_in_seconds')
    fade=min(fade,length/2)
    intro=f'afade=t=in:d={fade:.7f}:curve=hsin,' if fade else ''
    outro=min(.1,length/4)
    return (f'atrim=start={start}:duration={length},asetpts=PTS-STARTPTS,'
            'loudnorm=I=-14:TP=-1.8:LRA=7,aresample=48000,apad,'
            f'atrim=end_sample={round(length*48000)},asetpts=PTS-STARTPTS,'
            f'{intro}afade=t=out:st={length-outro}:d={outro}')

def render(plan,out,preview=False):
    p=json.loads(plan.read_text(encoding='utf8'));root=plan.resolve().parent
    if out.exists():raise FileExistsError('Choose a new output file')
    w,h,fps=720,1280,int(p.get('fps',60))
    if fps not in (24,30,60):raise ValueError('Choose 24, 30 or 60 fps')
    parts=p['cuts']
    if preview:
        if not out.name.endswith('-silent-review.mp4'):
            raise ValueError('Name the offline picture check *-silent-review.mp4')
        start=0
    else:
        score=p['music'];music=root/score['file'];check(music,score)
        if score.get('origin')!='Studio AI Music' or not score.get('track_id'):
            raise ValueError('Missing Studio music provenance')
        start=float(score['start'])
    marks=[0]+[round(float(x['end'])*fps) for x in parts]
    if not parts or start<0 or any(b-a<3 for a,b in zip(marks,marks[1:])):raise ValueError('Check cut times')
    length=marks[-1]/fps
    if not preview:
        af=audio_filter(p,start,length)
        duration=float(subprocess.check_output(['ffprobe','-v','error','-show_entries','format=duration','-of','csv=p=0',str(music)]))
        if duration+.005<start+length:raise ValueError('Selected music section is too short')
    assets=p['assets']
    for key in {row['id'] for row in parts}:
        a=assets[key];path=root/a['file'];check(path,a)
        if not a.get('approved') or not a.get('image_node') or not a.get('video_node') or a['image_node']==a['video_node']:
            raise ValueError('Missing visual review or node pair: '+key)
        v=cv.VideoCapture(str(path));f=v.get(5);count=int(v.get(7))
        if not v.isOpened() or f<=0 or count<3 or abs(v.get(3)/max(v.get(4),1)-9/16)>.015:raise ValueError('Expected portrait footage: '+key)
        v.release()
        for row in (r for r in parts if r['id']==key):
            if not 0<=row['src'][0]<row['src'][1]<=count/f+.001:raise ValueError('Source time outside clip: '+key)
            if row.get('join','cut') not in [*MOVES,*SWEEPS,'cut','iris','match','wipe']:raise ValueError('Unknown join')
    for i,c in enumerate(parts):
        if c.get('join') in SWEEPS:
            if not i:raise ValueError('A sweep needs a previous shot')
            contour(c.get('edge',[]))
            if 'edge_end' in c:contour(c['edge_end'])
    titles=[]
    for t in p.get('titles',[]):
        mask=glyph(root/t['font'],t['text'],round(w*t.get('width',.8)))
        titles.append((t,mask))
    yy,xx=np.ogrid[:h,:w];cv.setNumThreads(3)
    with tempfile.TemporaryDirectory() as temp:
        raw=Path(temp)/'video.mp4'
        cmd=['ffmpeg','-v','error','-f','rawvideo','-pix_fmt','bgr24','-s',f'{w}x{h}','-r',str(fps),'-i','-','-vf','scale=in_range=full:out_range=tv:out_color_matrix=bt709,format=yuv420p','-colorspace','bt709','-color_primaries','bt709','-color_trc','bt709','-c:v','libx264','-crf','15','-preset','veryfast',str(raw)]
        proc=subprocess.Popen(cmd,stdin=subprocess.PIPE)
        overlaps={**dict.fromkeys(SWEEPS,.145),**dict.fromkeys(MOVES,.063),'iris':.095,'match':.045,'wipe':.115}
        pads=[0]+[min(round(overlaps.get(parts[i].get('join'),0)*fps),
             (marks[i]-marks[i-1])//3,(marks[i+1]-marks[i])//3) for i in range(1,len(parts))]+[0]
        # The specified beat is the first clear frame, not the midpoint of a swipe.
        for i,c in enumerate(parts):
            if c.get('join') in SWEEPS:marks[i]-=pads[i]
        tail=[]
        try:
            for j,c in enumerate(parts):
                v=cv.VideoCapture(str(root/assets[c['id']]['file']))
                take=Take(v,*c['src'],reverse=c.get('reverse',False));v.release()
                first,lastout=marks[j:j+2];incoming=c.get('join','cut')
                outgoing=parts[j+1].get('join','cut') if j+1<len(parts) else 'cut'
                old,tail=tail,[];before,after=pads[j:j+2]
                rad=None
                if incoming=='iris':
                    if not old:raise ValueError('Iris requires an outgoing shot')
                    cx,cy=c['center'];rad=np.hypot(xx-cx*w,yy-cy*h).astype('float32')
                for n in range(first-before,lastout+after):
                    k=n-first;u=(k+before)/(lastout-first+before+after-1);t=ramp(u,c.get('curve','race'))
                    im=cv.resize(take.sample(t),(w,h),interpolation=cv.INTER_LINEAR)
                    if 'crop' in c:
                        a,b=np.asarray(c['crop'],float);x,y,z=a+(b-a)*t
                        if z<1 or min(x,1-x,y,1-y)<.5/z-1e-6:raise ValueError('Crop outside image')
                        im=cv.warpAffine(im,np.float32([[z,0,w*(.5-z*x)],[0,z,h*(.5-z*y)]]),(w,h),borderMode=cv.BORDER_REPLICATE)
                    if incoming in MOVES and u<.5:im=transition(im,incoming,k+before,fps,strength=.53,light=.25)
                    if outgoing in MOVES and u>=.5:im=transition(im,outgoing,n-lastout-after,fps,strength=.53,light=.25)
                    if k<before:
                        phase=(k+before+.5)/(2*before)
                        if incoming in SWEEPS:
                            im=sweep(old[k+before],im,c,phase)
                        else:
                            im=bridge(old[k+before],im,incoming,phase,rad)
                    if n>=lastout-after:
                        tail.append(im);continue
                    for title,mask in titles:
                        t0,t1=[round(q*fps) for q in title['time']]
                        if t0<=n<t1:
                            frac=min(1,(n-t0+1)/(.135*fps),(t1-n)/(.10*fps))
                            x,y=round((w-mask.shape[1])/2),round(title['y']*h+32*(1-frac)**2)
                            if title.get('tone')=='white' and 0<=x and x+mask.shape[1]<=w and 0<=y and y+mask.shape[0]<=h:
                                drop=np.zeros((h,w),np.uint8)
                                drop[y:y+mask.shape[0],x:x+mask.shape[1]]=mask
                                drop=cv.GaussianBlur(cv.dilate(drop,np.ones((5,5),np.uint8)),(13,13),3)
                                im=cv.subtract(im,cv.cvtColor(cv.convertScaleAbs(drop,alpha=.56*frac),cv.COLOR_GRAY2BGR))
                            im=hero(im,mask,x,y,title.get('tone','fire'),opacity=frac)
                    proc.stdin.write(im.tobytes())
                del take,old
        finally:
            proc.stdin.close();status=proc.wait()
        if status:raise RuntimeError('Video encoding failed')
        if preview:
            subprocess.run(['ffmpeg','-v','error','-n','-i',str(raw),'-an','-c:v','copy','-movflags','+faststart',str(out)],check=True)
            return
        subprocess.run(['ffmpeg','-v','error','-n','-i',str(raw),'-i',str(music),'-map','0:v:0','-map','1:a:0','-c:v','copy','-af',af,'-c:a','aac','-b:a','224k','-t',str(length),'-movflags','+faststart',str(out)],check=True)
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('plan',type=Path);ap.add_argument('output',type=Path)
    ap.add_argument('--silent-review',action='store_true',help='Only inspect timing and motion, never a final export')
    a=ap.parse_args();render(a.plan,a.output,a.silent_review)
