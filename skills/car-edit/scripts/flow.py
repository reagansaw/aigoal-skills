"""Subframe sampling inside one continuous take. Never interpolate across a cut."""
import cv2 as cv
import numpy as np

class Take:
    def __init__(self,cap,lo,hi,reverse=False):
        hz=cap.get(cv.CAP_PROP_FPS)
        start=int(np.ceil(lo*hz-1.e-5));stop=int(np.ceil(hi*hz-1.e-5))
        if not 2<=stop-start<=240:raise ValueError('Use 2–240 continuous source frames per shot')
        self.frames=[];self.gray=[]
        cap.set(cv.CAP_PROP_POS_FRAMES,start)
        for i in range(start,stop):
            ok,frame=cap.read()
            if not ok:raise ValueError('Missing frame in motion clip')
            if frame.shape[1]>720:frame=cv.resize(frame,(720,1280),interpolation=cv.INTER_AREA)
            self.frames.append(frame)
        if reverse:self.frames.reverse()
        h,w=self.frames[0].shape[:2]
        self.grid=np.indices((h,w),np.float32)[::-1].transpose(1,2,0).copy()
        self.flow=cv.DISOpticalFlow_create(cv.DISOPTICAL_FLOW_PRESET_FAST)
        self.flow.setFinestScale(1)
        self.pair=None
        # Measure actual motion, smoothing the time map so a static lead-in cannot eat the shot.
        for frame in self.frames:
            self.gray.append(cv.cvtColor(frame,cv.COLOR_BGR2GRAY))
        tiny=[cv.resize(x,(120,214),interpolation=cv.INTER_AREA) for x in self.gray]
        speed=np.array([cv.absdiff(a,b).mean() for a,b in zip(tiny,tiny[1:])])
        speed=np.convolve(np.pad(speed,3,mode='edge'),np.ones(7)/7,'valid')
        speed=np.clip(speed/max(.1,np.median(speed)),.3,2.5)
        self.times=np.r_[0,np.cumsum(.42+.58*speed)]
        self.times/=self.times[-1]

    def sample(self,t):
        q=np.interp(t,self.times,np.arange(len(self.frames)))
        i=int(q);d=float(q-i)
        if d<.001:return self.frames[i]
        if d>.999:return self.frames[i+1]
        a,b=self.frames[i:i+2]
        if i!=self.pair:
            x,y=self.gray[i:i+2]
            self.forward=self.flow.calc(x,y,None)
            self.back=self.flow.calc(y,x,None)
            self.pair=i
        def warp(frame,field,part):
            return cv.remap(frame,self.grid-field*part,None,cv.INTER_LINEAR,borderMode=cv.BORDER_REPLICATE)
        left=warp(a,self.forward,d);right=warp(b,self.back,1-d)
        # Bias occlusions to the closer exposure, keeping the derivative continuous.
        mix=d*d*(3-2*d)
        return cv.addWeighted(left,1-mix,right,mix,0)

def bridge(a,b,mode,t,rad=None):
    h,w=a.shape[:2]
    s=t*t*(3-2*t)
    if mode=='iris':
        alpha=np.clip((s*(rad.max()+.22*w)-rad)/(.22*w),0,1)[...,None]
        return (a+(b.astype(np.float32)-a)*alpha).astype(np.uint8)
    if mode in ('pull','slide','whip','launch','orbit','roll','insideL','pillar'):
        # The two cameras cross under a moving shutter. A narrow exposure overlap
        # avoids a hard change of texture at peak velocity.
        amount=np.sin(t*np.pi)**2
        mix=s*s/(s*s+(1-s)**2)
        im=cv.addWeighted(a,1-mix,b,mix,0)
        width=round(1+amount*(.085 if mode in ('slide','whip') else .029)*w)
        return cv.blur(im,(width,1+round(amount*7)))
    if mode=='match':
        return cv.addWeighted(a,1-s,b,s,0)
    # A passing dark foreground edge hides the cut. It never freezes the outgoing camera.
    x=np.linspace(0,1,w,dtype=np.float32)[None,:,None]
    dist=x-(1.32-1.64*s)
    alpha=np.clip(.5+dist/.30,0,1)
    k=1+2*round(14*np.sin(np.pi*t)**2)
    im=cv.blur((a*(1-alpha)+b*alpha).astype(np.uint8),(k,1))
    return (im*(1-.91*np.exp(-dist**2/.032))).astype(np.uint8)

SWEEPS=('sweep_left','sweep_right')

def contour(points):
    """Normalized [height, horizontal position] on the incoming, cropped frame."""
    p=np.asarray(points,dtype=np.float32)
    if (p.ndim!=2 or p.shape[1]!=2 or len(p)<2 or not np.isfinite(p).all()
            or p.min()<0 or p.max()>1 or np.any(np.diff(p[:,0])<=0)):
        raise ValueError('Use two or more [y,x] points in 0..1 with increasing y')
    return p

def sweep(a,b,cut,t):
    """Bring the moving foreground on before the beat, then reveal its background."""
    if t<=0:return a
    if t>=1:return b
    h,w=a.shape[:2]
    left=cut['join']=='sweep_left'
    sign=1 if left else -1
    s=t*t*(3-2*t)
    shift=sign*(1-s)*w
    def move(im,dx):
        return cv.warpAffine(im,np.float32([[1,0,dx],[0,1,0]]),(w,h),
                             borderMode=cv.BORDER_REPLICATE)
    # Only the newly exposed edge of the departing frame is stretched, behind the cover.
    back=move(a,-sign*s*w*.12)
    front=move(b,shift)
    x=np.arange(w,dtype=np.float32)[None,:]-shift
    y=np.linspace(0,1,h,dtype=np.float32)
    def trace(p):
        return np.interp(y,p[:,0],p[:,1]).astype(np.float32)[:,None]*(w-1)
    edge=trace(contour(cut['edge']))
    if 'edge_end' in cut:
        edge=edge*(1-t)+trace(contour(cut['edge_end']))*t
    # Retreat from the traced panel to the source border while the camera settles.
    r=np.clip((t-.48)/.47,0,1)
    edge=edge*(1-r*r*(3-2*r))+(0 if left else w-1)*r*r*(3-2*r)
    alpha=np.clip(.5+sign*(x-edge)/max(2,.007*w),0,1)
    alpha*=((x>=0)&(x<w))
    width=1+2*round(.035*w*np.sin(np.pi*t)**2)
    matte=cv.blur(alpha,(width,1))[...,None]
    fg=cv.blur(front*alpha[...,None],(width,1))
    bg=cv.blur(back,(1+2*(width//6),1))
    return np.clip(fg+bg*(1-matte),0,255).astype(np.uint8)
