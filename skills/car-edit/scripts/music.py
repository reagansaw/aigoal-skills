"""Build the standalone Studio AI Music canvas. Does not submit or run jobs."""
import argparse,json
from pathlib import Path

def music(title,style,version='V6_1'):
    title,style=title.strip(),style.strip()
    if not 1<=len(title)<=80 or not 1<=len(style)<=1000:
        raise ValueError('Use a short title and a 1-1000 character instrumental style brief')
    def n(uid,t,x,label,**cfg):
        return dict(id=uid,type=t,position=dict(x=x,y=0),
                    data=dict(label=label,config=dict(label=label,**cfg)))
    return dict(name=title+' · Studio AI Music',nodes=[
        n('scorebrief','textInput',0,title+' · 曲风',text=style),
        n('hype','aiMusic',455,title+' · AI Music',model='suno',sunoModel=version,
          mode='instrumental',instrumental=True,customMode=True,prompt='',style=style,
          title=title,voiceId='',uploadUrl='',tracks=[],selectedTrackIndex=0,
          status='idle',negativeTags='vocals, voice tags, crowd noise, long intro',
          styleWeight=.78,weirdnessConstraint=.42,ownVoiceConfirmed=False)],
        edges=[dict(id='score-feed',type='deletable',source='scorebrief',sourceHandle=None,
                    target='hype',targetHandle='prompt')])

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('title');p.add_argument('style',type=Path);p.add_argument('output',type=Path)
    p.add_argument('--version',default='V6_1')
    args=p.parse_args()
    spec=music(args.title,args.style.read_text(encoding='utf8'),args.version)
    with args.output.open('x',encoding='utf8') as f:json.dump(spec,f,indent=2,ensure_ascii=False)
