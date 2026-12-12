#!/usr/bin/env python3
"""照「格」把片段接起来，并出一张每段头尾三格的检查图。
用法：assemble.py edl.json
edl.json：{"out": "成片.mp4", "work": "暂存夹", "size": "1920:1080", "fps": 24,
  "pieces": [{"name": "进门", "src": "a.mp4", "in": 109, "out": 258,            # out 不含；格数照 src 自己的帧率
              "asrc": "b.mp4", "ain": 149}                                      # 可选：声音用另一段（照 asrc 的格数），长度跟画面一样
             {"name": "卡", "still": "card.png", "dur": 1.5},                    # 静态卡
             {"name": "并排", "split": ["l.mp4", "r.mp4"], "in": 5, "out": 86}]} # 左右并排，各取中间一半
每段都重新编码，画面照格、声音照采样点切，头尾各加 30 毫秒淡入淡出。输出：成片（只有原声）、T.json（每段在成片的起点秒数）、check.jpg。
2026-12-02 改：小段的声音用不压缩的 PCM，并且切到刚好等于画面的长度（一格 = 2000 个采样点）。之前小段用 AAC，每段声音会多垫 20–40 毫秒，
三十几段接起来声音晚了 0.6 秒（Reagan：「很多声音都对不上」）。T.json 也改成用格数算，不用 ffprobe 量。接完用 check_sync.py 量一次。"""
import sys as _sys
for _f in (_sys.stdout, _sys.stderr):   # Windows 的终端预设不是 UTF-8，印中文会出错
    try: _f.reconfigure(encoding="utf-8")
    except Exception: pass
import subprocess, sys, os, json
from PIL import Image
def run(a): subprocess.run(["ffmpeg","-v","error","-y"]+a,check=True)
def dur(p): return float(subprocess.run(["ffprobe","-v","error","-show_entries","format=duration","-of","csv=p=0",p],capture_output=True,text=True).stdout)
def fps_of(f):
    a,b=subprocess.run(["ffprobe","-v","error","-select_streams","v","-show_entries","stream=r_frame_rate","-of","csv=p=0",f],capture_output=True,text=True).stdout.strip().split("/"); return float(a)/float(b)
def main(edl_path):
    E=json.load(open(edl_path, encoding="utf-8")); W=E["work"]; os.makedirs(W,exist_ok=True); FPS=E.get("fps",24); size=E.get("size","1920:1080"); w,h=size.split(":")
    N=f"scale={w}:{h}:force_original_aspect_ratio=decrease:flags=lanczos,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,fps={FPS},format=yuv420p,tpad=stop_mode=clone:stop_duration=3"   # 原片格数不够时重复最后一格，保证每段刚好 nf 格
    ENC=["-c:v","libx264","-crf",str(E.get("crf",17)),"-preset","medium","-video_track_timescale","24000","-c:a","pcm_s16le","-ar","48000","-ac","2"]
    SPF=48000//FPS   # 一格有几个采样点
    parts=[]; T={}; t=0.0
    for i,p in enumerate(E["pieces"]):
        o=f"{W}/{i:02d}-{p['name']}.mov"
        if "still" in p:
            nf=int(round(p["dur"]*FPS)); d=nf/FPS; run(["-loop","1","-framerate",str(FPS),"-i",p["still"],"-f","lavfi","-i","anullsrc=r=48000:cl=stereo","-vf",N+",fade=t=in:d=0.25","-frames:v",str(nf),"-af",f"atrim=end_sample={nf*SPF}"]+ENC+[o])
        else:
            srcs=p.get("split") or [p["src"]]; f0=fps_of(srcs[0]); a,b=p["in"],p["out"]; n=b-a; d=n/f0; nf=int(round(d*FPS))
            af=f"aresample=48000,apad,atrim=end_sample={nf*SPF},afade=t=in:d=0.03,afade=t=out:st={max(0,nf/FPS-0.03):.3f}:d=0.03"
            if "split" in p:
                fc=(f"[0:v]trim=start_frame={a}:end_frame={b},setpts=PTS-STARTPTS,crop=iw/2:ih:iw/4:0[l];[1:v]trim=start_frame={a}:end_frame={b},setpts=PTS-STARTPTS,crop=iw/2:ih:iw/4:0[r];[l][r]hstack,{N}[v];"
                    f"[0:a]atrim=start={a/f0:.4f}:end={b/f0:.4f},asetpts=PTS-STARTPTS[x];[1:a]atrim=start={a/f0:.4f}:end={b/f0:.4f},asetpts=PTS-STARTPTS[y];[x][y]amix=inputs=2:normalize=0,{af}[au]")
                run(["-i",srcs[0],"-i",srcs[1],"-filter_complex",fc,"-map","[v]","-map","[au]","-frames:v",str(nf)]+ENC+[o])
            else:
                asrc=p.get("asrc",p["src"]); fa=fps_of(asrc) if "asrc" in p else f0; a0=p.get("ain",a)/fa
                fc=(f"[0:v]trim=start_frame={a}:end_frame={b},setpts=PTS-STARTPTS,{N}[v];[1:a]atrim=start={a0:.4f}:end={a0+d:.4f},asetpts=PTS-STARTPTS,{af}[au]")
                run(["-i",p["src"],"-i",asrc,"-filter_complex",fc,"-map","[v]","-map","[au]","-frames:v",str(nf)]+ENC+[o])
        parts.append((p["name"],o,nf)); T[p["name"]]=t; t+=nf/FPS
    for name,o,nf in parts:
        r=subprocess.run(["ffprobe","-v","error","-count_frames","-select_streams","v","-show_entries","stream=nb_read_frames","-of","csv=p=0",o],capture_output=True,text=True).stdout.strip()
        if int(r)!=nf: print(f"!! {name} 应该 {nf} 格，实际 {r} 格"); sys.exit(1)
    open(W+"/list.txt","w", encoding="utf-8").write("".join(f"file '{o}'\n" for _,o,_n in parts))
    run(["-f","concat","-safe","0","-i",W+"/list.txt","-c:v","copy","-c:a","aac","-b:a","256k",E["out"]]); T["_total"]=t   # 声音只在最后压一次
    json.dump(T,open(W+"/T.json","w", encoding="utf-8"),ensure_ascii=False,indent=1)
    # 检查图：每段头 3 格 + 尾 3 格
    rows=[]
    for name,o,n in parts:
        pics=[]
        for k in (0,1,2,n-3,n-2,n-1):
            f=f"{W}/_c.png"; run(["-i",o,"-vf",f"select=eq(n\\,{max(0,k)}),scale=240:135","-frames:v","1",f]); pics.append(Image.open(f).copy())
        row=Image.new("RGB",(240*6+20,135),(255,0,0)); [row.paste(im,(240*j+(20 if j>=3 else 0),0)) for j,im in enumerate(pics)]; rows.append(row)
    per=12
    for s in range(0,len(rows),per):
        chunk=rows[s:s+per]; sheet=Image.new("RGB",(chunk[0].width,137*len(chunk)),(0,0,0)); [sheet.paste(r,(0,137*j)) for j,r in enumerate(chunk)]; sheet.save(f"{W}/check-{s//per+1}.jpg",quality=85)
    for name,o,_n in parts: print(f"{name:<12}{int(T[name]//60)}:{T[name]%60:05.2f}")
    print("总长",round(t,2))
if __name__=="__main__": main(sys.argv[1])
