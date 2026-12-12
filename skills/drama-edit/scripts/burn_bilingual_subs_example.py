import sys as _sys
for _f in (_sys.stdout, _sys.stderr):   # Windows 的终端预设不是 UTF-8，印中文会出错
    try: _f.reconfigure(encoding="utf-8")
    except Exception: pass
import re,sys,os
from PIL import Image,ImageDraw,ImageFont,ImageFilter
def _cjk_font():
    for p in ("/System/Library/Fonts/Hiragino Sans GB.ttc", "/System/Library/Fonts/PingFang.ttc",
              "C:/Windows/Fonts/msyhbd.ttc", "C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/simhei.ttf",
              "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"):
        if os.path.exists(p): return p
    sys.exit("找不到中文字体，请把 HEI 改成你电脑上一个中文字体档的路径")
SZ=(1920,1080); HEI=_cjk_font(); WHITE=(255,255,255)
def F(p,s,i=0):
    try: return ImageFont.truetype(p,s,index=i)
    except Exception: return ImageFont.truetype(p,s,index=0)
def width(d,s,font,sp): return sum(d.textlength(c,font=font)+sp for c in s)-sp
def put(d,y,s,font,fill,sp,stroke,sfill):
    x=960-width(d,s,font,sp)/2
    for c in s:
        d.text((x,y),c,font=font,fill=fill,anchor="ls",stroke_width=stroke,stroke_fill=sfill); x+=d.textlength(c,font=font)+sp
def layer(zh,ms):
    s=Image.new("RGBA",SZ,(0,0,0,0)); d=ImageDraw.Draw(s)
    put(d,968+3,zh,ZF,(0,0,0,200),3,3,(0,0,0,200)); put(d,1022+3,ms,MF,(0,0,0,200),1,3,(0,0,0,200)); s=s.filter(ImageFilter.GaussianBlur(7))
    t=Image.new("RGBA",SZ,(0,0,0,0)); d=ImageDraw.Draw(t)
    put(d,968,zh,ZF,WHITE+(255,),3,2,(0,0,0,150)); put(d,1022,ms,MF,(245,242,236,255),1,2,(0,0,0,150))
    return Image.alpha_composite(s,t)
ZF=F(HEI,54,2); MF=F(HEI,36,2)
D="/换成你的项目文件夹/素材/剪映用-第1集/7-分轨草稿-v8/"
def rd(p):
    o=[]
    for b in open(p,encoding="utf-8").read().strip().split("\n\n"):
        l=b.split("\n"); m=re.findall(r"(\d+):(\d+):(\d+),(\d+)",l[1]); t=[round((int(h)*3600+int(mi)*60+int(s)+int(ms)/1000)*24) for h,mi,s,ms in m]; o.append((t[0],t[1]," ".join(l[2:])))
    return o
Z=rd(D+"字幕-中文.srt"); M=rd(D+"字幕-马来文.srt"); N=int(sys.argv[1])
FIX={54:(3876,3902),55:(4237,4317),58:(5383,5405),59:(5407,5479),60:(5481,5521),61:(5522,5575)}
Z=[(FIX.get(i+1,(a,b))[0],FIX.get(i+1,(a,b))[1],z) for i,(a,b,z) in enumerate(Z)]
if len(sys.argv)>2 and sys.argv[2]=="srt":
    tc=lambda f:(lambda ms:"%02d:%02d:%02d,%03d"%(ms//3600000,ms%3600000//60000,ms%60000//1000,ms%1000))(round(f*1000/24))
    open(sys.argv[3],"w",encoding="utf-8").write("".join(f"{i+1}\n{tc(a)} --> {tc(b)}\n{z}\n{M[i][2]}\n\n" for i,(a,b,z) in enumerate(Z))); sys.exit()
ev=[(a,b,layer(z,M[i][2])) for i,(a,b,z) in enumerate(Z)]
if len(sys.argv)>2:
    d=ImageDraw.Draw(Image.new("RGBA",SZ))
    print(max(width(d,z,ZF,3) for _,_,z in Z), max(width(d,m,MF,1) for _,_,m in M)); sys.exit()
EMPTY=bytes(1920*1080*4); out=sys.stdout.buffer
for n in range(N):
    im=None
    for a,b,l in ev:
        if a<=n<b:
            x=1.0
            if n-a<2: x=(n-a+1)/3
            if b-n<=2: x=min(x,(b-n)/3)
            im=l
            if x<1: im=l.copy(); im.putalpha(l.getchannel("A").point(lambda v:int(v*x)))
    out.write(EMPTY if im is None else im.tobytes())
