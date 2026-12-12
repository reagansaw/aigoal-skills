#!/usr/bin/env python3
"""把 drama-edit 的剪辑表（edl.json）写成一个剪映草稿：每一小段照格放在主轨，旁白、音乐各一条音轨。
用法：uv run --with pyJianYingDraft python 写剪映草稿.py <edl.json> <T.json> <草稿名>
注意：写完要重开剪映才会出现在「本地草稿」；不要覆盖一个正在剪映里开着的草稿。"""
import sys as _sys
for _f in (_sys.stdout, _sys.stderr):   # Windows 的终端预设不是 UTF-8，印中文会出错
    try: _f.reconfigure(encoding="utf-8")
    except Exception: pass
import sys, json, os, subprocess
import pyJianYingDraft as d
from pyJianYingDraft import Timerange
edl, tjson, name = sys.argv[1:4]
E=json.load(open(edl, encoding="utf-8")); T=json.load(open(tjson, encoding="utf-8")); US=1_000_000
def _jianying_folder():
    """剪映草稿夹。先看环境变量 JIANYING_DRAFTS；没有就用预设位置。不对的话到剪映「设置 → 草稿位置」看。"""
    if os.environ.get("JIANYING_DRAFTS"): return os.environ["JIANYING_DRAFTS"]
    if sys.platform == "win32":
        return os.path.join(os.environ.get("LOCALAPPDATA", ""), "JianyingPro", "User Data", "Projects", "com.lveditor.draft")
    return os.path.expanduser("~/Movies/JianyingPro/User Data/Projects/com.lveditor.draft")
FOLDER=_jianying_folder()
R="/换成你的项目文件夹/素材/"; J=R+"剪映用-第1集/"; X=J+"4-做好的小段/"; MU=J+"3-音乐/"; VO=J+"2-旁白/"
READY={"两张嘴":X+"两张嘴-并排.mp4","预告卡":X+"预告卡.mp4","讯息卡":X+"讯息卡.mp4","下集片名":X+"下集片名.mp4"}   # 并排和字卡用已经做好的小段
def probe(f,what): return subprocess.run(["ffprobe","-v","error"]+what+["-of","csv=p=0",f],capture_output=True,text=True).stdout.strip()
def fps_of(f): a,b=probe(f,["-select_streams","v","-show_entries","stream=r_frame_rate"]).split("/"); return float(a)/float(b)
def dur_of(f): return float(probe(f,["-show_entries","format=duration"]))
s=d.DraftFolder(FOLDER).create_draft(name,1920,1080,fps=24,allow_replace=True)
for tt,nm in ((d.TrackType.video,"画面"),(d.TrackType.audio,"旁白"),(d.TrackType.audio,"音乐"),(d.TrackType.audio,"补的声音")): s.append_track(d.TrackSpec(tt,nm))
cur=0; start={}; extra=[]
for p in E["pieces"]:
    vol=1.0
    if "src" in p:
        f0=fps_of(p["src"]); src0=int(round(p["in"]/f0*US)); dur=int(round((p["out"]-p["in"])/f0*US)); path=p["src"]
        if "asrc" in p:      # 画面和声音来自不同的片：画面静音，声音另外抽出来放在「补的声音」轨
            fa=fps_of(p["asrc"]); w=X+f"声音-{p['name']}.wav"
            subprocess.run(["ffmpeg","-v","error","-y","-ss",f"{p['ain']/fa:.4f}","-t",f"{dur/US:.4f}","-i",p["asrc"],"-vn","-ar","48000","-ac","2",w],check=True)
            extra.append((w,cur/US)); vol=0.0
    else:
        path=READY[p["name"]]; src0=0; dur=d.VideoMaterial(path).duration-45000
    start[p["name"]]=cur/US
    s.add_segment(d.VideoSegment(path,Timerange(cur,dur),source_timerange=Timerange(src0,dur),volume=vol),"画面"); cur+=dur
def au(track,path,at,ss=0.0,length=None,vol=1.0):
    L=int(((length if length else dur_of(path)-ss)-0.06)*US)
    s.add_segment(d.AudioSegment(path,Timerange(int(at*US),L),source_timerange=Timerange(int(ss*US),L),volume=vol),track)
S=start
for f,nm,off in (("1-电台下一句-A.wav","车里",1.7),("3-三百一十二个理由-A.wav","镜墙",0.15),("8-他签我才出得去-A.wav","镜墙",3.15),("4-今天我猜-A.wav","镜墙",6.2),("5-MrWong每一次都准时-A.wav","进门",2.3),("6-他没有拿过笔-A.wav","拿笔",3.1)):
    au("旁白",VO+f,S[nm]+off)
for w,at in extra: au("补的声音",w,at)
au("补的声音",X+"对白B-声音尾巴.wav",S["对白B3"])
m0=S["抽信封开洞"]+(210-139)/24
for f,ss,at,L,vol in (("BGM1-悬念-v1.mp3",0,S["车里"],S["三二一"]-S["车里"]-0.2,0.14),("BGM3-高潮-v1.mp3",0,S["进门"],6.0,0.4),("BGM3-高潮-v1.mp3",10,S["拿笔"],S["两张嘴"]-S["拿笔"],0.4),
                      ("BGM3-高潮-v1.mp3",8,m0,S["落回床上"]+0.42-m0,0.45),("BGM3-高潮-v1.mp3",25,S["预告卡"],S["讯息卡"]-S["预告卡"],0.32),("BGM3-高潮-v1.mp3",40,S["下集片名"],3.0,0.32)):
    au("音乐",MU+f,at,ss,L,vol)
s.save(); D=os.path.join(FOLDER,name)
import shutil; shutil.copy(os.path.join(D,"draft_content.json"),os.path.join(D,"draft_info.json"))   # Mac 版剪映读的是这个档名
print("写好了：",len(E["pieces"]),"段画面，总长",round(cur/US,1),"秒；草稿：",name)
