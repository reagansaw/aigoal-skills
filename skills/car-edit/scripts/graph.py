"""Build an AIGOAL graph offline. Never calls the network or spends credits."""
import argparse, json, re
from pathlib import Path

def build(brief):
    name = brief['name'].strip()
    model = brief.get('model', 'seedream-5.5')
    if model not in ('seedream-5.5', 'nano-banana-3'):
        raise ValueError('Select Seedream 5.5 or Nano Banana 3')
    if not name or not brief['shots']:
        raise ValueError('Need a new project name and at least one shot')
    nodes, edges = [], []
    def node(uid, kind, x, y, label, hint, **cfg):
        cfg['label'] = label
        nodes.append(dict(id=uid, type=kind, position=dict(x=x, y=y),
                          data=dict(label=label, description=hint, config=cfg)))
    def wire(src, dst, port, output=None):
        edges.append(dict(id=src+'-'+dst+'-'+port, type='deletable', source=src,
                          sourceHandle=output, target=dst, targetHandle=port))
    for i, shot in enumerate(brief['shots'], 1):
        n = f'{i:02d}'
        label = n+' · '+shot['title']
        y = (i-1)*740
        pic, film = 'image'+n, 'video'+n
        cfg = dict(shot['source'])
        cfg.pop('label',None)
        if cfg.get('fileType') != 'image' or not cfg.get('fileUrl','').startswith('https://'):
            raise ValueError(label+' requires a user photo uploaded to Studio')
        cfg['resultUrl']=cfg['fileUrl']
        if not all(shot[k].strip() for k in ('still','motion','edit','title')):
            raise ValueError(label+' needs framing, camera move and edit notes')
        if re.search(r'@image\s*\d+',shot['motion'],re.I):
            raise ValueError('First-frame mode does not use @image tags')
        node('photo'+n,'fileUpload',0,y,label+' · 原照','只供核对这台车的真实结构',**cfg)
        node('look'+n,'textInput',410,y,label+' · 新构图',shot['edit'],text=shot['still'])
        flags = {'seedreamMode':'i2i','seedreamBackground':'opaque'} if model=='seedream-5.5' else {'nb3Background':'opaque'}
        node(pic,'aiImage',845,y,label+' · 新图','确认车型、舵位和环境后再生成视频',model=model,
             aspectRatio='9:16',resolution='1K',imageInputCount=1,runs=1,status='idle',**flags)
        node('move'+n,'textInput',1290,y,label+' · 运镜',shot['edit'],text=shot['motion'])
        node(film,'aiVideo',1715,y,label+' · 动态',shot['edit'],model='happywan',
             generationType='image-to-video',aspectRatio='9:16',
             resolution='480p',duration='4',refImageCount=0,referenceVideoCount=0,
             referenceAudioCount=0,generateAudio=False,runs=1,status='idle')
        wire('photo'+n,pic,'image-0','output')
        wire('look'+n,pic,'prompt')
        wire(pic,film,'first-frame','result')
        wire('move'+n,film,'prompt')
    return dict(name=name,nodes=nodes,edges=edges)

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('brief',type=Path)
    ap.add_argument('output',type=Path)
    args=ap.parse_args()
    with args.output.open('x',encoding='utf8') as f:
        json.dump(build(json.loads(args.brief.read_text(encoding='utf8'))),f,ensure_ascii=False,indent=2)
