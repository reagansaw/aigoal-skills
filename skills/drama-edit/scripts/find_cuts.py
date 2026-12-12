#!/usr/bin/env python3
"""逐格找出一段片里真正换镜头的那一格。用法：find_cuts.py 片1.mp4 [片2.mp4 …] [--out cuts.json] [--th 16]
输出每段：总格数、帧率、换镜头的格（新镜头的第一格，从 0 数）。连着几格都被判成切点的，多半是闪光或白场，会并成一组。"""
import sys as _sys
for _f in (_sys.stdout, _sys.stderr):   # Windows 的终端预设不是 UTF-8，印中文会出错
    try: _f.reconfigure(encoding="utf-8")
    except Exception: pass
import subprocess, sys, os, json, glob, shutil, tempfile
from PIL import Image, ImageChops, ImageStat
def probe(f):
    r = subprocess.run(["ffprobe","-v","error","-select_streams","v","-show_entries","stream=r_frame_rate,nb_frames","-of","csv=p=0",f],capture_output=True,text=True).stdout.strip().split(",")
    a,b = r[0].split("/"); return float(a)/float(b)
def find_cuts(f, th=16):
    d = tempfile.mkdtemp()
    try:
        subprocess.run(["ffmpeg","-v","error","-y","-i",f,"-vf","scale=96:54","-vsync","0",d+"/%05d.png"],check=True)
        fs = sorted(glob.glob(d+"/*.png")); prev=None; raw=[]
        for i,p in enumerate(fs):
            im = Image.open(p).convert("L")
            if prev is not None and ImageStat.Stat(ImageChops.difference(im,prev)).mean[0] > th: raw.append(i)
            prev = im
        groups=[]
        for c in raw:
            if groups and c-groups[-1][-1] <= 3: groups[-1].append(c)
            else: groups.append([c])
        return {"frames":len(fs),"fps":probe(f),"cuts":[g[0] for g in groups if len(g)==1],"flashes":[[g[0],g[-1]] for g in groups if len(g)>1]}
    finally: shutil.rmtree(d,ignore_errors=True)
if __name__=="__main__":
    a=sys.argv[1:]; out=None; th=16
    if "--out" in a: i=a.index("--out"); out=a[i+1]; del a[i:i+2]
    if "--th" in a: i=a.index("--th"); th=float(a[i+1]); del a[i:i+2]
    res={}
    for f in a:
        r=find_cuts(f,th); res[os.path.basename(f)]=r
        print(f"{os.path.basename(f)}  {r['frames']} 格 @ {r['fps']:.0f}  换镜头: {r['cuts']}  闪白/闪光: {r['flashes']}")
    if out: json.dump(res,open(out,"w", encoding="utf-8"),ensure_ascii=False,indent=1)
