import sys as _sys
for _f in (_sys.stdout, _sys.stderr):   # Windows 的终端预设不是 UTF-8，印中文会出错
    try: _f.reconfigure(encoding="utf-8")
    except Exception: pass
import json,wave,numpy as np,subprocess,sys
W=sys.argv[1]
def rd(p):
    w=wave.open(p); return np.frombuffer(w.readframes(w.getnframes()),dtype=np.int16).astype(float)
T=json.load(open(W+"/p/T.json", encoding="utf-8")); E=json.load(open(W+"/edl.json", encoding="utf-8"))["pieces"]; fin=rd("fin.wav"); sr=8000
pts=[float(x) for x in subprocess.run(["ffprobe","-v","error","-select_streams","v","-show_entries","frame=pts_time","-of","csv=p=0",sys.argv[2]],capture_output=True,text=True).stdout.replace(","," ").split()]
n=0
for p in E:
    if "still" in p: n+=int(round(p["dur"]*24)); continue
    L=p["out"]-p["in"]; name=p["name"]; src=p["src"].split("/")[-1][:-4]
    vt=pts[n] if n<len(pts) else -1; n+=L
    if src in("fan","watch"): continue
    x=rd(f"x_{src}.wav"); a=int(p["in"]/24*sr); seg=x[a:a+int(L/24*sr)]
    if np.abs(seg).mean()<30: print(f"{name:6} 原声太小，量不到"); continue
    lo=max(0,int((vt-0.6)*sr)); win=fin[lo:lo+len(seg)+int(1.2*sr)]
    c=np.correlate(win-win.mean(),seg-seg.mean(),"valid"); k=int(np.argmax(c)); at=(lo+k)/sr
    print(f"{name:6} 画面在 {vt:7.3f}  声音在 {at:7.3f}  声音晚 {1000*(at-vt):6.0f} 毫秒  (第 {n-L} 格)")
