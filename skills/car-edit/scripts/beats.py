"""Give beat candidates and accents for the selected AI Music track."""
import sys,subprocess,json
import numpy as np
from scipy.signal import find_peaks,correlate

def measure(path):
    sr=24000
    data=subprocess.check_output(['ffmpeg','-v','error','-i',path,'-vn','-f','f32le','-ar',str(sr),'-ac','1','-'])
    x=np.frombuffer(data,dtype='<f4')
    if len(x)<sr*4: raise ValueError('Need at least four seconds of music')
    frames=np.lib.stride_tricks.sliding_window_view(x,1024)[::240]
    bands=np.abs(np.fft.rfft(frames*np.hanning(1024),axis=1))[:,:360]
    z=np.log1p(10*bands)
    flux=np.maximum(0,np.diff(z,axis=0))
    onsets=flux.mean(1)+.55*flux[:,:9].mean(1)
    signal=onsets-onsets.mean()
    if signal.std()<1e-5: raise ValueError('No usable pulse')
    ac=correlate(signal,signal,mode='full',method='fft')[len(signal)-1:]/np.dot(signal,signal)
    lags=np.arange(33,76)
    scores=ac[lags]+.32*ac[lags*2]
    k=int(lags[scores.argmax()])
    candidates,_=find_peaks(onsets,distance=13,prominence=signal.std()*.9)
    if len(candidates)<5:raise ValueError('Sparse rhythm, mark downbeats manually')
    # Refine the integer lag over the full track; this is still only a pulse estimate.
    grid=np.arange(k-1.6,k+1.61,.025)
    phase=(candidates[:,None]+1+512/240)*2*np.pi/grid
    cyc=(np.exp(1j*phase)*onsets[candidates,None]).sum(axis=0)
    i=int(abs(cyc).argmax());step=grid[i]
    return dict(bpm=round(6000/step,2),pulse_offset=round(float(np.angle(cyc[i])%(2*np.pi)*step/200/np.pi),3),
                confidence=round(float(abs(cyc[i])/onsets[candidates].sum()),3),
                accents=[[round(float((t+1)*.01+512/sr),3),round(float(onsets[t]/onsets.max()),2)] for t in candidates])
if __name__=='__main__':print(json.dumps(measure(sys.argv[1]),indent=2))
