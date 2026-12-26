"""kit.py：材质、家私、窗帘、灯。单位米；每件家私自己的座标：背面朝 +Y，正面朝 -Y，原点在地上正中。
unit.json 里 "item" 能写哪些、每件收什么参数，看最下面的 ITEMS。"""
import bpy, math, random, os
import numpy as np
from mathutils import Vector, Matrix
CACHE=os.path.join(os.path.expanduser('~'),'.cache','floorplan-tour'); CEIL=2.8      # 被子的布料模拟只算一次，存在 CACHE
M={}; TAGS={}
def lin(h):
    h=h.lstrip('#'); c=[int(h[i:i+2],16)/255 for i in (0,2,4)]
    return tuple(x/12.92 if x<=.04045 else ((x+.055)/1.055)**2.4 for x in c)+(1,)
def mat(name,col,rough=.6,metal=0,var=None,bump=0,scale=(8,8,8),emit=0,trans=0,coat=0,sheen=0,alpha=1,detail=4,ior=1.45):
    m=bpy.data.materials.new(name); m.use_nodes=True; n=m.node_tree.nodes; l=m.node_tree.links; b=n['Principled BSDF']
    b.inputs['Base Color'].default_value=lin(col); b.inputs['Roughness'].default_value=rough; b.inputs['Metallic'].default_value=metal
    b.inputs['Transmission Weight'].default_value=trans; b.inputs['Coat Weight'].default_value=coat; b.inputs['Sheen Weight'].default_value=sheen; b.inputs['Alpha'].default_value=alpha; b.inputs['IOR'].default_value=ior
    if emit: b.inputs['Emission Color'].default_value=lin(col); b.inputs['Emission Strength'].default_value=emit
    if var or bump:
        g=n.new('ShaderNodeNewGeometry'); mp=n.new('ShaderNodeMapping'); mp.inputs['Scale'].default_value=scale; l.new(g.outputs['Position'],mp.inputs['Vector'])
        t=n.new('ShaderNodeTexNoise'); t.inputs['Detail'].default_value=detail; t.inputs['Scale'].default_value=1; l.new(mp.outputs[0],t.inputs['Vector'])
        if var:
            r=n.new('ShaderNodeValToRGB'); r.color_ramp.elements[0].position=.3; r.color_ramp.elements[1].position=.7
            r.color_ramp.elements[0].color=lin(col); r.color_ramp.elements[1].color=lin(var); l.new(t.outputs['Fac'],r.inputs[0]); l.new(r.outputs[0],b.inputs['Base Color'])
        if bump:
            u=n.new('ShaderNodeBump'); u.inputs['Strength'].default_value=bump; u.inputs['Distance'].default_value=.004; l.new(t.outputs['Fac'],u.inputs['Height']); l.new(u.outputs[0],b.inputs['Normal'])
    M[name]=m; return m
def tile(name,col,var,grout,w,h,rough,axes='xy',gap=.0025,coat=0):
    """大板砖。axes='xy' 地砖；'wall' 墙砖，横向用 x+y。"""
    m=mat(name,col,rough,coat=coat); n=m.node_tree.nodes; l=m.node_tree.links; b=n['Principled BSDF']
    g=n.new('ShaderNodeNewGeometry'); s=n.new('ShaderNodeSeparateXYZ'); l.new(g.outputs['Position'],s.inputs[0]); c=n.new('ShaderNodeCombineXYZ')
    if axes=='xy': l.new(s.outputs[0],c.inputs[0]); l.new(s.outputs[1],c.inputs[1])
    else:
        a=n.new('ShaderNodeMath'); l.new(s.outputs[0],a.inputs[0]); l.new(s.outputs[1],a.inputs[1]); l.new(a.outputs[0],c.inputs[0]); l.new(s.outputs[2],c.inputs[1])
    k=n.new('ShaderNodeTexBrick'); k.offset=0; k.inputs['Scale'].default_value=1; k.inputs['Brick Width'].default_value=w; k.inputs['Row Height'].default_value=h; k.inputs['Mortar Size'].default_value=gap; k.inputs['Mortar Smooth'].default_value=.1
    k.inputs['Mortar'].default_value=lin(grout); l.new(c.outputs[0],k.inputs['Vector'])
    t=n.new('ShaderNodeTexNoise'); t.inputs['Scale'].default_value=1.6; t.inputs['Detail'].default_value=8; t.inputs['Distortion'].default_value=1.2; l.new(g.outputs['Position'],t.inputs['Vector'])
    r=n.new('ShaderNodeValToRGB'); r.color_ramp.elements[0].position=.35; r.color_ramp.elements[1].position=.7; r.color_ramp.elements[0].color=lin(col); r.color_ramp.elements[1].color=lin(var); l.new(t.outputs['Fac'],r.inputs[0])
    l.new(r.outputs[0],k.inputs['Color1']); l.new(r.outputs[0],k.inputs['Color2']); l.new(k.outputs['Color'],b.inputs['Base Color'])
def materials():
    M.clear()
    mat('wall','#c4c0ba',.85); mat('ceiling','#efebe4',.9); mat('white','#f1efeb',.35); mat('frame','#eeece8',.3)
    mat('door','#5b5d59',.45); mat('cut','#3b3836',.8); mat('black','#17171a',.35); mat('blackgloss','#08080a',.08); mat('screen','#050507',.06)
    tile('floor','#d9cebf','#cfc3b2','#bcb1a1',.6,1.2,.22); tile('bathfloor','#4f5551','#5b615c','#8a8d88',.3,.6,.35); tile('bathwall','#c9c7bf','#bdbbb2','#aeaca4',.6,1.2,.28,'wall')
    mat('wood','#7d6555',.42,var='#8f7665',bump=.08,scale=(9,9,.7)); mat('woodh','#7d6555',.42,var='#8f7665',bump=.08,scale=(.8,.8,14)); mat('oak','#a08c76',.45,var='#8d7a65',scale=(1,12,12))
    mat('flute','#5d534c',.5); mat('panel','#8b8680',.5,var='#99948d',scale=(1.2,1.2,9),bump=.05); mat('cab','#7f766c',.42); mat('cabup','#9a958e',.45,var='#a5a099',scale=(1,1,10))
    mat('stone','#eeebe5',.12,var='#d9d5cf',scale=(1.8,1.8,1.8),detail=9); mat('darkstone','#3c3836',.12,var='#57514c',scale=(3,3,3),detail=9)
    mat('bronze','#6d6259',.07,metal=1); mat('mirror','#f2f2f2',.01,metal=1); mat('gold','#c4a062',.22,metal=1); mat('steel','#a9a9a8',.28,metal=1); mat('chrome','#d8d8d8',.08,metal=1); mat('dgrey','#55514f',.4); mat('gap','#1a1715',.6)
    mat('ceramic','#f7f6f3',.08,coat=.5)
    f=dict(rough=.95,sheen=.25)
    mat('cream','#e6ddd0',var='#ddd3c4',bump=.35,scale=(140,140,140),**f); mat('linen','#f3f0ea',bump=.12,scale=(200,200,200),var='#efebe4',**f); mat('blue','#5c628c',var='#656b96',scale=(6,6,6),**f); mat('mauve','#7f5a63',var='#8a646d',scale=(6,6,6),**f); mat('taupe','#8b7d70',var='#94867a',scale=(6,6,6),**f)
    mat('teal','#0f6a72',**f); mat('sage','#8d9285',var='#969b8e',bump=.2,scale=(120,120,120),**f); mat('headb','#a6a7ab',var='#adaeb2',bump=.2,scale=(150,150,150),**f); mat('camel','#b79f80',var='#c2ab8d',bump=.4,scale=(70,70,70),**f)
    mat('rug','#b7aa99',var='#94887a',scale=(2.6,2.6,2.6),bump=.8,detail=10,**f); mat('drape','#9c8a76',var='#a6947f',scale=(60,60,2),**f); mat('runner','#a89c90',**f)
    mat('sheer','#f4f0e8',.9,alpha=.5); mat('basket','#a08660',.8,var='#7d6747',scale=(60,60,90),bump=1); mat('leaf','#33582f',.4,var='#48713d',scale=(9,9,9)); mat('book','#e7e2d8',.6); mat('bookr','#8c3b2b',.6); mat('soil','#3a2c22',.9)
    mat('glass','#ffffff',.0,alpha=.1,ior=1.45); mat('winglass','#dfe8ee',.0,alpha=.06); mat('smoke','#3a3330',.03,alpha=.16)
    mat('led','#ffdba6',emit=7); mat('ledpink','#ffc7ae',emit=4); mat('ledwhite','#fff4e2',emit=12); mat('lamp','#ffe2b8',emit=4)
# ---------- 网格 ----------
def link(o,tag=None):
    bpy.context.scene.collection.objects.link(o)
    if tag: o['tag']=tag
    return o
def obj(name,v,f,m,smooth=False,tag=None):
    me=bpy.data.meshes.new(name); me.from_pydata([tuple(map(float,a)) for a in v],[],[list(map(int,a)) for a in f]); me.update()
    me.materials.append(M[m]); o=link(bpy.data.objects.new(name,me),tag)
    if smooth: me.shade_smooth()
    return o
def bevel(o,r,seg=3):
    if r>0:
        b=o.modifiers.new('b','BEVEL'); b.width=r; b.segments=seg; b.limit_method='ANGLE'; b.harden_normals=False
        o.data.shade_smooth()
        w=o.modifiers.new('w','WEIGHTED_NORMAL'); w.keep_sharp=True
    return o
BF=[(0,3,2,1),(4,5,6,7),(0,1,5,4),(1,2,6,5),(2,3,7,6),(3,0,4,7)]
class G:
    """一件家私 = 一组零件，最后一起放到位置。"""
    def __init__(s,name='g'): s.name=name; s.o=[]; s.l=[]
    def add(s,o): s.o.append(o); return o
    def box(s,w,d,h,m,x=0,y=0,z=0,r=0,seg=3,rot=None):
        v=[(sx*w/2,sy*d/2,k*h) for k in (0,1) for sx,sy in ((-1,-1),(1,-1),(1,1),(-1,1))]
        o=obj(s.name,v,BF,m); bevel(o,min(r,w/2.05,d/2.05,h/2.05),seg); o.matrix_world=Matrix.Translation((x,y,z))@(Matrix.Rotation(rot[1],4,rot[0]) if rot else Matrix()); return s.add(o)
    def many(s,items,m,r=0):
        """一次很多盒子：(w,d,h,x,y,z)"""
        v,f=[],[]
        for w,d,h,x,y,z in items:
            n=len(v); v+=[(x+sx*w/2,y+sy*d/2,z+k*h) for k in (0,1) for sx,sy in ((-1,-1),(1,-1),(1,1),(-1,1))]; f+=[tuple(i+n for i in q) for q in BF]
        o=obj(s.name,v,f,m); bevel(o,r,1); return s.add(o)
    def lathe(s,prof,m,x=0,y=0,z=0,n=32,sx=1,sy=1):
        v=[(r*math.cos(a)*sx,r*math.sin(a)*sy,h) for r,h in prof for a in [2*math.pi*i/n for i in range(n)]]
        f=[(j*n+i,j*n+(i+1)%n,(j+1)*n+(i+1)%n,(j+1)*n+i) for j in range(len(prof)-1) for i in range(n)]
        f+=[tuple(range(n))[::-1],tuple(range((len(prof)-1)*n,len(prof)*n))]
        o=obj(s.name,v,f,m,True); o.modifiers.new('e','EDGE_SPLIT').split_angle=math.radians(40); o.matrix_world=Matrix.Translation((x,y,z)); return s.add(o)
    def cyl(s,r,h,m,x=0,y=0,z=0,r2=None,n=28): return s.lathe([(r,0),(r2 or r,h)],m,x,y,z,n)
    def tube(s,pts,r,m,n=10):
        cu=bpy.data.curves.new(s.name,'CURVE'); cu.dimensions='3D'; cu.bevel_depth=r; cu.bevel_resolution=3; sp=cu.splines.new('POLY'); sp.points.add(len(pts)-1)
        for p,q in zip(sp.points,pts): p.co=(*q,1)
        cu.materials.append(M[m]); cu.use_fill_caps=True; t=bpy.data.objects.new(s.name,cu); bpy.context.scene.collection.objects.link(t)
        me=bpy.data.meshes.new_from_object(t); bpy.data.objects.remove(t); o=link(bpy.data.objects.new(s.name,me)); me.shade_smooth(); return s.add(o)
    def pillow(s,w,h,t,m,x,y,z,tilt=-1.1,turn=0,n=22,roll=0,cut=None):
        """软的布。cut＝剪裁：给「离顶多少米」，回「这里有多宽」（1＝全宽）。衣柜里的衣服用它做出肩膀"""
        v,f=[],[]; rnd=random.Random(int((x*31+y*17+w*7)*1000))
        ph=rnd.random()*6
        for side in (1,-1):
            for j in range(n+1):
                for i in range(n+1):
                    a,b=i/n*2-1,j/n*2-1; k=(max(0,1-a**4)*max(0,1-b**4))**.45; pin=1-.07*(b*b)*(1-abs(a))*1.2; pin2=1-.07*(a*a)*(1-abs(b))*1.2
                    wr=.005*math.sin(a*4+b*3+ph)*k+.002*math.sin(a*9-b*7+ph)*k
                    c=cut((1-b)/2*h) if cut else 1; v.append((a*w/2*pin2*c,b*h/2*pin,side*(t/2*k+wr*(k>.05))))
        N=(n+1)**2
        for q in (0,1):
            for j in range(n):
                for i in range(n):
                    a=q*N+j*(n+1)+i; F=(a,a+1,a+n+2,a+n+1); f.append(F if q==0 else F[::-1])
        o=obj(s.name,v,f,m,True); bm=o.modifiers.new('w','WELD'); bm.merge_threshold=.002
        o.matrix_world=Matrix.Translation((x,y,z))@Matrix.Rotation(turn,4,'Z')@Matrix.Rotation(-tilt,4,'X')@Matrix.Rotation(roll,4,'Z'); return s.add(o)
    def leaves(s,x,y,z,n,size,m='leaf',spread=.9,seed=1):
        rnd=random.Random(seed); v,f=[],[]
        for i in range(n):
            a=i*2.399+rnd.random()*.4; tilt=.15+spread*(i/n)**.8; L=size*(.7+.45*rnd.random()); wd=L*.13; base=len(v); K=9
            for k in range(K+1):
                t=k/K; bend=tilt+t*t*1.0; r=L*t*math.sin(bend*.9+.05); hh=L*t*math.cos(bend*.75); ww=wd*math.sin(math.pi*min(1,t*.92+.08))**.8
                for q in (-1,0,1): v.append((x+r*math.cos(a)-q*ww*math.sin(a),y+r*math.sin(a)+q*ww*math.cos(a),z+hh+abs(q)*ww*.35))
            for k in range(K):
                for q in (0,1): b=base+k*3+q; f.append((b,b+1,b+4,b+3))
        return s.add(obj(s.name,v,f,m,True))
    def light(s,w,d,col,power,x,y,z,rot=(0,0,0),kind='AREA'):
        L=bpy.data.lights.new(s.name,kind); L.color=lin(col)[:3]; L.energy=power
        if kind=='AREA': L.shape='RECTANGLE'; L.size=w; L.size_y=d
        o=link(bpy.data.objects.new(s.name,L),'light'); o.matrix_world=Matrix.Translation((x,y,z))@Matrix.Rotation(rot[2],4,'Z')@Matrix.Rotation(rot[1],4,'Y')@Matrix.Rotation(rot[0],4,'X'); o.visible_camera=False; o.visible_glossy=False; s.o.append(o); return o
    def place(s,x,y,rot=0,z=0):
        T=Matrix.Translation((x,y,z))@Matrix.Rotation(rot,4,'Z')
        for o in s.o: o.matrix_world=T@o.matrix_world
        return s
# ---------- 布 ----------
def cloth(w,l,top,drop,foot,seed,res=74):
    """被子真的掉在床上：布料模拟，结果存档。"""
    os.makedirs(CACHE,exist_ok=True); fn=f'{CACHE}/cloth-{w:.2f}-{l:.2f}-{top:.2f}-{drop:.2f}-{seed}.npz'
    if os.path.exists(fn): z=np.load(fn); return z['v'],z['f']
    sc=bpy.context.scene; rnd=random.Random(seed)
    W=w+2*drop; L=l+foot; nx=res; ny=int(res*L/W)
    v=[((i/nx-.5)*W+.012*math.sin(j*.35+seed),(j/ny)*L-foot,top+.10+.03*math.sin(i*.42+seed)*math.sin(j*.31+1)+.02*rnd.random()) for j in range(ny+1) for i in range(nx+1)]
    f=[(j*(nx+1)+i,j*(nx+1)+i+1,(j+1)*(nx+1)+i+1,(j+1)*(nx+1)+i) for j in range(ny) for i in range(nx)]
    o=obj('cloth',v,f,'linen'); bed=G('c'); b=bed.box(w,l+.3,top,'linen',0,(l+.3)/2,0,.05); fl=bed.box(6,6,.05,'linen',0,0,-.05)
    for q in (b,fl): c=q.modifiers.new('c','COLLISION'); q.collision.thickness_outer=.012; q.collision.cloth_friction=25
    c=o.modifiers.new('cl','CLOTH'); st=c.settings; st.quality=6; st.mass=.35; st.tension_stiffness=12; st.compression_stiffness=12; st.shear_stiffness=5; st.bending_stiffness=.6; st.shrink_min=-.05; st.air_damping=2
    c.collision_settings.use_self_collision=True; c.collision_settings.self_distance_min=.008; c.collision_settings.distance_min=.01
    c.point_cache.frame_start=1; c.point_cache.frame_end=46
    for fr in range(1,47): sc.frame_set(fr)
    e=o.evaluated_get(bpy.context.evaluated_depsgraph_get()); me=e.to_mesh(); V=np.array([p.co[:] for p in me.vertices]); F=np.array([p.vertices[:] for p in me.polygons])
    for q in [o]+bed.o: bpy.data.objects.remove(q)
    sc.frame_set(1); np.savez(fn,v=V,f=F); return V,F
def bed(w,d,duvet='blue',cushion='teal',seed=1,tray=True):
    g=G('bed'); head=.1; L=d-head; y0=d/2-head; top=.5
    g.box(w-.04,L-.02,.24,'headb',0,y0-L/2,.05,.03); g.box(w-.02,L-.02,.24,'linen',0,y0-L/2,.27,.06)
    n=max(3,round(w/.45)); cw=(w+.06)/n
    for i in range(n): g.box(cw-.004,head,1.02,'headb',-(w+.06)/2+cw*(i+.5),d/2-head/2,.08,.035)
    V,F=cloth(w,L*.70,top,.26,.34,seed); V=V.copy(); V[:,1]+=-d/2+.01
    o=g.add(obj('duvet',V,F,duvet,True)); s=o.modifiers.new('s','SOLIDIFY'); s.thickness=.028; s.offset=1; u=o.modifiers.new('u','SUBSURF'); u.levels=u.render_levels=1
    # 翻开的白色被口
    V2,F2=cloth(w,.34,top+.03,.24,0,seed+50,60); V2=V2.copy(); V2[:,0]*=1.035; V2[:,2]+=.022; V2[:,1]+=-d/2+L*.70-.27
    o=g.add(obj('fold',V2,F2,'linen',True)); s=o.modifiers.new('s','SOLIDIFY'); s.thickness=.03; s.offset=1; u=o.modifiers.new('u','SUBSURF'); u.levels=u.render_levels=1
    k=2 if w>1.25 else 1; pw=min(.7,(w-.08)/k)
    for i in range(k):
        x=(i-(k-1)/2)*(pw+.01); g.pillow(pw,.48,.2,'linen',x,d/2-head-.13,top+.24,-1.05,.03*(i-.5)); g.pillow(pw*.95,.45,.18,'linen',x+.02,d/2-head-.28,top+.2,-.85,-.05*(i-.5))
    g.pillow(.44,.44,.16,cushion,-.18 if k>1 else 0,d/2-head-.46,top+.21,-.95,.12)
    if k>1: g.pillow(.42,.42,.15,'headb',.26,d/2-head-.44,top+.2,-.95,-.18)
    if tray:
        tx,ty=w*.16,-d/2+L*.36; z=top+.05; g.lathe([(.15,0),(.17,.006),(.175,.03),(.168,.03),(.16,.012),(.0,.012)],'gold',tx,ty,z); g.lathe([(.03,0),(.045,.05),(.03,.1),(.022,.1)],'ceramic',tx-.03,ty+.02,z+.012); g.leaves(tx-.03,ty+.02,z+.1,16,.13,seed=seed); g.lathe([(.03,0),(.036,.05),(.032,.05)],'gold',tx+.07,ty-.04,z+.012)
    return g
def bedside(w,d,lamp=True,seed=1):
    g=G('bedside'); w=min(w,.52); d=min(d,.46); t=.012
    for sx in (-1,1):
        for sy in (-1,1): g.box(t,t,.5,'gold',sx*(w/2-t/2),sy*(d/2-t/2),0)
        g.box(t,d,t,'gold',sx*(w/2-t/2),0,.02); g.box(w,t,t,'gold',0,sx*(d/2-t/2),.02)
    g.box(w-.004,d-.004,.2,'dgrey',0,0,.3,.004); g.box(w-.03,.01,.17,'black',0,-d/2,.315,.002)
    g.box(.2,.15,.025,'book',-.07,-.03,.5,.003); g.box(.18,.14,.022,'bookr',-.065,-.03,.525,.003,rot=('Z',.2)); g.lathe([(.028,0),(.04,.03),(.025,.07),(.03,.09)],'ceramic',.13,-.05,.5)
    if lamp:
        g.cyl(.004,CEIL-1.42,'black',.05,.06,1.42); g.lathe([(.0,0),(.05,.006),(.075,.035),(.08,.07),(.06,.12),(.02,.15)],'lamp',.05,.06,1.27); q=g.o[-1].modifiers.new('round','SUBSURF'); q.levels=q.render_levels=2; g.cyl(.022,.05,'gold',.05,.06,1.41)
        g.light(.1,.1,'#ffd9a0',5,.05,.0,1.2)
    return g
def feature(w,wood=True,fl=(-1,1)):
    """床头墙：下面木板，上面深色格栅，顶上灯槽。背面贴墙。"""
    g=G('feature'); z1=1.2; top=2.62
    n=max(2,round(w/.6)); g.many([(w/n-.005,.03,z1-.03,-w/2+w/n*(i+.5),-.015,0) for i in range(n)],'wood',.002)
    g.box(w,.03,.012,'led',0,-.02,z1-.022); g.box(w,.012,top-z1,'dgrey',0,-.006,z1); g.light(w,.03,'#ffe6cc',2.0*w,0,-.05,z1+.0,(math.pi,0,0))
    m=int(w/.042); g.many([(.026,.03,top-z1-.02,-w/2+(i+.5)*w/m,-.025,z1+.01) for i in range(m)],'flute')
    g.box(w,.17,CEIL-top-.07,'ceiling',0,-.085,top+.07); g.box(w,.012,.012,'led',0,-.055,top+.055)
    g.light(w,.05,'#ffdcaf',11*w,0,-.085,top+.06,(-.12,0,0)); return g
def drapes(w,h=2.62,sheer=True,open_=.3,tie=True,sides=(-1,1)):
    """两层窗帘，深色的扎在两边。"""
    g=G('drapes')
    def sheet(x0,x1,y,m,amp,waves,shape=None,nz=34):
        nx=int(waves*10); v,f=[],[]
        for j in range(nz+1):
            z=j/nz*h
            for i in range(nx+1):
                u=i/nx; a,b=(x0,x1) if not shape else shape(z/h,x0,x1); x=a+(b-a)*u; k=abs(b-a)/abs(x1-x0); q=u*waves*2*math.pi
                v.append((x,y+amp*(1.15-.35*k)*math.sin(q+.35*math.sin(q*.37+z*.8))+.012*math.sin(z*2.2+u*9),z+.01))
        f=[(j*(nx+1)+i,j*(nx+1)+i+1,(j+1)*(nx+1)+i+1,(j+1)*(nx+1)+i) for j in range(nz) for i in range(nx)]; f=f if x1>x0 else [q[::-1] for q in f]; return g.add(obj('drape',v,f,m,True))
    if sheer: sheet(-w/2,w/2,.0,'sheer',.022,w/.11)
    cw=w*open_
    for s in sides:
        def shape(t,a,b,s=s):
            tz=.42; e=min(1,abs(t-tz)/(1-tz)) if t>tz else min(1,(tz-t)/tz)*.42; k=.36+.64*e**1.25 if tie else 1; return a,a+(b-a)*k
        sheet(s*w/2,s*(w/2-cw),-.11,'drape',.036,cw/.095,shape)
        if tie: g.box(cw*.42,.14,.045,'drape',s*(w/2-cw*.19),-.11,h*.42,.015)
    g.box(w,.26,.03,'ceiling',0,-.05,CEIL-.03)                                  # 窗帘槽
    g.box(w,.02,.012,'led',0,-.2,h+.14); g.light(w,.05,'#ffd9a4',13*w,0,-.17,h+.15,(-.1,0,0)); return g
def chair():
    g=G('chair'); n=28; prof=[]; v,f=[],[]
    for j in range(9):
        t=j/8
        for i in range(n+1):
            e=min(1,min(i,n-i)/n*236/62); e=e*e*(3-2*e); a=math.radians(-28+i/n*236); hh=.44+t*(.015+.175*e+.25*max(0,math.sin(a))**.9); r=.255+.035*t; v.append((r*math.cos(a)*1.02,r*math.sin(a)*.98,hh))
    f=[(j*(n+1)+i,j*(n+1)+i+1,(j+1)*(n+1)+i+1,(j+1)*(n+1)+i) for j in range(8) for i in range(n)]
    o=g.add(obj('chair',v,f,'sage',True)); s=o.modifiers.new('s','SOLIDIFY'); s.thickness=.045; s.offset=-1; b=o.modifiers.new('b','SUBSURF'); b.levels=b.render_levels=1
    g.lathe([(.18,.36),(.25,.4),(.262,.45),(.25,.485),(.2,.5),(.0,.505)],'sage')
    for sx in (-1,1):
        for sy in (-1,1): g.tube([(sx*.15,sy*.15,.4),(sx*.23,sy*.22,0)],.011,'black')
    return g
def dining(w,d,seats=2):
    """d 是长边。椅子在两边（x 正负）。"""
    g=G('dining'); h=.75; g.box(w,d,.022,'stone',0,0,h-.022,.004); g.box(w-.03,d-.03,.02,'black',0,0,h-.042)
    for s in (-1,1):
        for q in (-1,1): g.box(.05,.09,.86,'black',q*.13,s*d*.22,-.02,.006,rot=('Y',q*-.42))
        g.box(w*.62,.12,.02,'black',0,s*d*.22,0,.004)
    g.box(.34,d+.004,.004,'runner',0,0,h,.001)
    for s in (-1,1): g.box(.34,.005,.24,'runner',0,s*(d/2+.004),h-.236,.001)
    for i in range(seats):
        y=(i-(seats-1)/2)*(d/seats)
        for s in (-1,1):
            x=s*(w/2-.17); g.lathe([(.0,0),(.09,.0),(.135,.012),(.13,.014),(.085,.005),(0,.005)],'ceramic',x,y,h+.002); g.lathe([(.0,0),(.07,.0),(.1,.012),(.096,.014),(.066,.005),(0,.005)],'ceramic',x,y,h+.015); g.pillow(.1,.1,.025,'linen',x,y,h+.045,0,.5,8)
            for k in (-1,1): g.box(.18,.009,.003,'gold',x,y+k*.16,h+.001,.001)
            g.lathe([(.03,0),(.03,.004),(.004,.008),(.004,.08),(.03,.11),(.036,.16),(.03,.2),(.028,.2),(.033,.16),(.0,.105)],'glass',s*(w/2-.33),y+.17,h,20)
    g.lathe([(.05,0),(.075,.05),(.06,.12),(.04,.14)],'gold',0,0,h+.004); g.leaves(0,0,h+.13,22,.2,spread=1.1,seed=4)
    return g
def turned(g):      # 桌子横着写也一样：餐具永远在长的那两边
    g.place(0,0,math.pi/2); return g
def sofa(w,d,L=None):
    """w 长、d 深。L=(哪边 -1/1, 伸出多长, 多宽)。"""
    g=G('sofa'); s=.4; b=.24
    g.box(w,d,s-.16,'cream',0,0,.05,.09,6); n=max(2,round((w-.1)/.8)); cw=(w-.06)/n
    for i in range(n):
        x=-w/2+.03+cw*(i+.5); g.box(cw-.006,d-b+.02,.19,'cream',x,-b/2-.0,s-.16,.075,6); o=g.box(cw-.02,.2,.42,'cream',x,d/2-b+.0,s-.0,.09,6,rot=('X',.14))
    g.box(w,.16,.58,'cream',0,d/2-.08,.05,.075,6)
    if L:
        sd,ex,wd=L; x=sd*(w/2-wd/2); g.box(wd,ex+.1,s-.16,'cream',x,-d/2-ex/2+.05,.05,.09,6); g.box(wd-.02,ex+.12,.19,'cream',x,-d/2-ex/2+.06,s-.16,.075,6)
        yy=-d/2-ex/2+d/2; g.box(.16,ex+d,.58,'cream',sd*(w/2-.08),-ex/2,.05,.075,6)
        g.box(.2,ex*.9,.42,'cream',sd*(w/2-b),-d/2-ex*.42,s,.09,6,rot=('Y',sd*.14))
        g.pillow(.46,.46,.17,'camel',sd*(w/2-.42),-d/2-ex+.45,s+.27,-1.0,-sd*1.3)
    else:
        for sd in (-1,1): g.box(.18,d-.02,.5,'cream',sd*(w/2-.09),0,.05,.085,6)
    g.pillow(.48,.48,.18,'linen',-w/2+.42,d/2-.42,s+.27,-1.05,.25); g.pillow(.44,.44,.17,'camel',-w/2+.78,d/2-.47,s+.25,-.95,-.12); g.pillow(.46,.46,.17,'linen',w/2-.5,d/2-.44,s+.26,-1.05,-.3)
    return g
def armchair(w,d):
    g=G('arm'); C='sage'; g.box(w,d,.22,C,0,0,.12,.1,6); g.box(w-.26,d-.18,.18,C,0,-.07,.3,.08,6); g.box(w,.18,.62,C,0,d/2-.09,.12,.085,6)
    for s in (-1,1): g.box(.16,d,.42,C,s*(w/2-.08),0,.12,.075,6)
    for a in (-1,1):
        for b in (-1,1): g.cyl(.014,.13,'gold',a*(w/2-.1),b*(d/2-.1),0)
    g.pillow(.42,.42,.15,'linen',0,d/2-.32,.68,-1.05,.1); return g
def coffee(w,d):
    g=G('coffee'); g.box(w,d,.07,'darkstone',0,0,.31,.006); g.box(w*.45,d*.16,.31,'darkstone',0,d*.3,0,.004); g.box(w*.45,d*.16,.31,'darkstone',0,-d*.3,0,.004)
    g.box(.24,.32,.03,'book',-.03,-.12,.38,.003,rot=('Z',.2)); g.box(.2,.27,.025,'headb',-.02,-.12,.41,.003,rot=('Z',-.1)); g.lathe([(.05,0),(.06,.05),(.04,.1),(.045,.12)],'ceramic',.05,d*.22,.38); g.leaves(.05,d*.22,.49,18,.17,spread=1.2,seed=9)
    g.lathe([(.04,0),(.04,.008),(.006,.012),(.006,.17),(.025,.18),(.025,.19)],'gold',-.09,d*.12,.38); g.cyl(.018,.08,'linen',-.09,d*.12,.57); return g
def tvwall(w,shelf=.55,d=.34,side=1):
    """电视墙：灰木板、古铜镜灯带、黑电视、发光地台、饰品架。side＝饰品架在哪一边。"""
    g=G('tv'); z0,z1=.34,2.36
    g.box(w,.05,CEIL-z1,'bronze',0,-.025,z1); g.box(w,.1,.012,'led',0,-.02,z1-.012); g.light(w,.05,'#ffdfb4',10*w,0,-.1,z1-.03,(-.35,0,0))
    mw=w-shelf; mx=-side*shelf/2; n=max(2,round(mw/.8))
    g.many([(mw/n-.004,.14,z1-1.72,mx-mw/2+mw/n*(i+.5),-.07,1.70) for i in range(n)],'panel',.002)
    g.box(mw,.04,1.70-z0,'black',mx,-.02,z0,.0); tw=min(1.45,mw-.12); th=tw*.5625; g.box(tw,.045,th,'black',mx,-.085,.66,.006); g.box(tw-.02,.004,th-.02,'screen',mx,-.109,.67)
    for s in (-1,1): g.box(.03,.14,1.72-z0,'panel',mx+s*(mw/2-.015),-.07,z0)
    sx=side*(w/2-shelf/2); g.box(shelf,.012,z1-z0,'bronze',sx,-.006,z0)
    for k in range(5): z=z0+.0+(z1-z0-.03)*k/4; g.box(shelf,.22,.02,'panel',sx,-.11,z,.002); (k<4) and g.box(shelf-.04,.008,.008,'led',sx,-.03,z+(z1-z0)/4-.012)
    g.light(shelf*.8,.1,'#ffcf9a',5,sx,-.2,1.5,(math.pi/2*-1,0,0)); g.box(.02,.22,z1-z0,'panel',side*(w/2-.01),-.11,z0); g.box(.02,.22,z1-z0,'panel',sx-side*shelf/2,-.11,z0)
    dz=(z1-z0-.03)/4
    for k in range(4):
        z=z0+.02+dz*k; x=sx-.1 if k%2 else sx+.09; K=k%3
        if K==0: g.lathe([(.035,0),(.075,.06),(.08,.1),(.04,.17),(.025,.2),(.035,.21)],'gold',x,-.12,z); g.lathe([(.03,0),(.05,.05),(.02,.09)],'ceramic',2*sx-x,-.12,z)
        elif K==1: g.many([(.022+.006*(i%3),.13,.19+.02*(i%4),sx-.17+.034*i,-.12,z) for i in range(6)],'book',.001); g.lathe([(.05,0),(.052,.04),(.05,.05),(.0,.05)],'gold',sx+.13,-.12,z)
        else: g.tube([(sx+.08*math.cos(t/16*2*math.pi),-.12,z+.11+.08*math.sin(t/16*2*math.pi)) for t in range(17)],.014,'gold'); g.box(.12,.08,.015,'black',sx,-.12,z)
    # 地台
    g.box(w,d,.05,'stone',0,-d/2,.29,.003); g.box(w,d-.1,.17,'panel',0,-(d-.1)/2,.05,.002); g.box(w,.01,.014,'ledpink',0,-d+.12,.272); g.box(w,d-.08,.05,'black',0,-(d-.08)/2,0)
    g.light(w,.04,'#ffc0a6',5*w,0,-d+.05,.275,(0,0,0))
    g.box(mw,.012,.012,'ledpink',mx,-.05,.345); g.light(mw,.05,'#ffc0a6',4*w,mx,-.16,.60,(-.0,0,0)); return g
def counter(w,d,sink=None,hob=None,hood=True,upper=(0,1),splash=True,base=(0,1)):
    """一字型厨房。sink/hob/upper/base 是沿着宽度的 0..1 位置（左到右，从正面看）。正面看左=+x? 用局部 x 由 -w/2 到 w/2。"""
    g=G('counter'); X=lambda t:-w/2+w*t; h=.86; b0,b1=X(base[0]),X(base[1]); bw=b1-b0; bx=(b0+b1)/2
    g.box(bw,d-.08,.1,'black',bx,.03,0); n=max(1,round(bw/.45)); g.box(bw,d-.03,h-.1,'cab',bx,.015,.1)
    g.many([(bw/n-.004,.02,h-.135,b0+bw/n*(i+.5),-d/2+.01,.1) for i in range(n)],'cab',.0015); g.box(bw-.006,.004,.036,'gap',bx,-d/2+.028,h-.036,0)      # 台面下的手抠缝：黑的
    if sink is None: g.box(bw,d+.01,.03,'stone',bx,0,h,.003)
    else:
        sx=X(sink); sw=.62; sd=.38; tz=h
        for a,b_,c,e in ((b0,sx-sw/2,-d/2-.005,d/2),(sx+sw/2,b1,-d/2-.005,d/2),(sx-sw/2,sx+sw/2,-d/2-.005,-sd/2),(sx-sw/2,sx+sw/2,sd/2,d/2)):
            if b_-a>.005 and e-c>.005: g.box(b_-a,e-c,.03,'stone',(a+b_)/2,(c+e)/2,tz)
        g.box(sw,sd,.008,'steel',sx,0,h-.19)
        for q in (-1,1): g.box(.006,sd,.19,'steel',sx+q*sw/2,0,h-.185); g.box(sw,.006,.19,'steel',sx,q*sd/2,h-.185)
        g.box(.012,sd,.17,'steel',sx+.06,0,h-.185)
        g.tube([(sx,sd/2+.05,h+.03),(sx,sd/2+.05,h+.3)]+[(sx,sd/2+.05-.09+.09*math.cos(a),h+.3+.09*math.sin(a)) for a in np.linspace(0,math.pi,9)]+[(sx,sd/2-.13,h+.24)],.012,'gold')
    sh=.6 if splash is True else float(splash or 0)      # 灶台后面的挡板多高
    if sh>.03: g.box(bw,.008,sh,'bronze',bx,d/2-.004,h+.03)
    if upper:
        u0,u1=X(upper[0]),X(upper[1]); uw=u1-u0; ux=(u0+u1)/2; ud=.34; zt=2.35; m=max(1,round(uw/.5)); g.box(uw,ud-.02,zt-1.5,'cabup',ux,d/2-ud/2+.01,1.5)
        g.many([(uw/m-.004,.02,zt-1.5,u0+uw/m*(i+.5),d/2-ud+.01,1.5) for i in range(m)],'cabup',.0015)
        g.box(uw,ud+.02,CEIL-zt-.05,'bronze',ux,d/2-ud/2,zt+.05); g.box(uw,.012,.02,'led',ux,d/2-ud-.0,zt+.02); g.light(uw,.03,'#ffdfb4',5*uw,ux,d/2-ud-.05,zt+.04,(-.2,0,0))
        g.box(uw,.012,.01,'led',ux,d/2-.06,1.488); g.light(uw,.05,'#ffe6c8',7*uw,ux,d/2-.12,1.48,(0,0,0))
    if hob is not None:
        hx=X(hob); g.box(.58,.48,.008,'blackgloss',hx,-.01,h+.03,.003)
        for q in (-1,1): g.add(ring(hx+q*.14,0,h+.039,.085))
        if hood and upper: g.box(.72,.44,.05,'black',hx,d/2-.24,1.44,.004)
        g.cyl(.045,.2,'dgrey',hx+.42,.12,h+.03); g.box(.012,.012,.12,'gold',hx+.42,.12,h+.2); g.lathe([(.03,0),(.03,.14),(.012,.18),(.012,.22)],'glass',hx+.52,.15,h+.03)
    return g
def ring(x,y,z,r):
    n=32; v=[((r+k*.003)*math.cos(2*math.pi*i/n)+x,(r+k*.003)*math.sin(2*math.pi*i/n)+y,z) for k in (0,1) for i in range(n)]; return obj('ring',v,[(i,(i+1)%n,(i+1)%n+n,i+n) for i in range(n)],'headb')
def fridge(w,d,h=1.85,infill=True):
    g=G('fridge'); g.box(w-.02,d-.05,h,'dgrey',0,.02,.02,.005)
    for z,k in ((.04,h*.36),(.05+h*.36,h*.62)): g.box(w-.024,.05,k,'steel',0,-d/2+.025,z,.008); g.box(.018,.03,k*.6,'chrome',-w/2+.07,-d/2-.02,z+k*.2,.005)
    if infill: g.box(w,d-.08,CEIL-h-.04,'cabup',0,.04,h+.04)
    return g
def wardrobe(w,d,h=2.45):
    """黑框玻璃衣柜，里面打粉色灯。"""
    g=G('wardrobe'); n=max(2,round(w/.75)); t=.025; g.box(w,.012,h,'woodh',0,d/2-.006,.0); g.box(w,d,.08,'black',0,0,0); g.box(w,d,.03,'black',0,0,h)
    g.box(w,d,CEIL-h-.03,'bronze',0,0,h+.03)
    for i in range(n+1): g.box(t,d-.02,h,'woodh',-w/2+t/2+(w-t)*i/n,.0,0)
    cw=(w-t)/n; rnd=random.Random(int(w*100))
    for i in range(n):
        x=-w/2+t/2+cw*(i+.5); lv=(1.95,1.0) if i%2==0 else (1.95,1.35,.42)
        for z in lv: g.box(cw-t,d-.05,.022,'woodh',x,.01,z); g.box(cw-t-.02,.01,.01,'ledpink',x,-d/2+.06,z-.012)
        g.box(cw-t,.01,.01,'ledpink',x,-d/2+.06,h-.012)
        for z,ln in (((1.88,.75),(.93,.62)) if i%2==0 else ((1.28,.7),)):
            g.tube([(x-cw/2+t,0,z),(x+cw/2-t,0,z)],.01,'gold'); k=int(cw/.085)
            for q in range(k):
                hx=x-cw/2+.07+q*(cw-.14)/max(1,k-1); c=rnd.choice(['linen','linen','cream','dgrey','headb','taupe']); L=ln*(.8+.2*rnd.random()); shirt=(q//3)%2==0      # 三件衬衫、三条对折的裤子轮着挂。以前是一块块扁布，AI 就照着画成一排枕头
                g.pillow(d*(.74 if shirt else .5),L*(1 if shirt else .82),.05,c,hx,.0,z-.05-L*(1 if shirt else .82)/2,-math.pi/2,math.pi/2,14,cut=(lambda e: min(1,.2+.8*(max(0,e)/.1)**.7)*(1 if e<.3 else .72)) if shirt else (lambda e: 1-.12*min(1,e/.5))); g.tube([(hx,0,z),(hx,0,z-.05)],.003,'gold')
        for q in range(2): g.box(cw*.42,d*.6,.12,('basket','linen')[q],x+(q-.5)*cw*.46,0,1.975,.02)
        if i%2:
            for q in range(3): g.box(cw*.6,d*.55,.035,('linen','taupe','headb')[q],x,0,.445+.036*q,.012)
        g.light(cw*.8,d*.5,'#ffd3bd',9,x,-.05,h-.03); g.light(cw*.8,d*.4,'#ffd3bd',6,x,-.05,(1.0 if i%2==0 else 1.33)-.03)
        fx=[(t*.8,.02,h-.08,x+s*(cw/2-t*.4),-d/2,.08) for s in (-1,1)]+[(cw,.02,t*.8,x,-d/2,z) for z in (.08,h-t*.8)]; g.many(fx,'black'); g.box(cw-t,.004,h-.1,'smoke',x,-d/2,.09)
    return g
def cabinet(w,d,h=1.0):
    """矮柜：鞋柜、边柜、斗柜"""
    g=G('cabinet'); n=max(1,round(w/.45)); g.box(w-.02,d-.06,.08,'black',0,.02,0); g.box(w,d-.03,h-.11,'cab',0,.015,.08); g.many([(w/n-.004,.02,h-.12,-w/2+w/n*(i+.5),-d/2+.012,.085) for i in range(n)],'cab',.0015); g.box(w+.01,d+.01,.03,'stone',0,0,h-.03,.003)
    if h<1.4 and w>.6: g.lathe([(.04,0),(.055,.07),(.02,.15)],'ceramic',-w*.3,.02,h); g.box(.22,.16,.03,'book',w*.24,0,h,.002); g.box(.2,.15,.025,'taupe',w*.24,0,h+.03,.002)
    return g
def desk(w,d,chair_=True,shelf=True,cx=0):
    g=G('desk'); g.box(w,d,.035,'panel',0,0,.72,.004); g.box(.04,d,.72,'panel',-w/2+.02,0,0); g.box(.04,d,.72,'panel',w/2-.02,0,0); g.box(w-.08,d*.8,.1,'dgrey',0,.03,.62)
    g.box(.33,.23,.012,'steel',cx,-.02,.756,.003); g.box(.33,.006,.21,'black',cx,.12,.765,.002,rot=('X',-.22)); g.box(.2,.15,.03,'book',w/2-.25,0,.756,.002); g.lathe([(.035,0),(.045,.06),(.04,.1)],'ceramic',-w/2+.2,.05,.756); g.leaves(-w/2+.2,.05,.85,12,.12,seed=3)
    if shelf:
        for z in (1.35,1.7): g.box(w*.8,.2,.03,'panel',0,d/2-.1,z,.003); g.box(w*.78,.01,.008,'led',0,d/2-.03,z-.01)
        g.light(w*.7,.08,'#ffd6a4',4.5*w,0,d/2-.12,1.33); g.many([(.024+.006*(i%3),.13,.18+.025*(i%4),-w*.3+.036*i,d/2-.1,1.38) for i in range(8)],'book',.001); g.lathe([(.03,0),(.06,.05),(.03,.13),(.035,.14)],'gold',w*.2,d/2-.1,1.38); g.lathe([(.04,0),(.055,.07),(.02,.15)],'ceramic',-w*.15,d/2-.1,1.73); g.many([(.026,.13,.2+.02*(i%3),w*.12+.034*i,d/2-.1,1.73) for i in range(5)],'bookr',.001)
    return g
def wc(w,d):
    g=G('wc'); g.box(.38,.17,.4,'ceramic',0,d/2-.085,.4,.03,5); g.box(.39,.18,.03,'ceramic',0,d/2-.09,.8,.012); L=d-.17; yc=d/2-.17-L/2
    P=lambda k,z,o=0:(k,z)
    k=L/.38*.98; v,f=[],[]; n=40; lev=[(0,.62,.80,.10),(.06,.60,.78,.10),(.2,.66,.80,.08),(.31,.88,.92,.03),(.39,1,1,0),(.405,.99,.99,0)]
    for z,a_,b_,sh in lev:
        for i in range(n):
            q=2*math.pi*i/n; c_,s_=math.cos(q),math.sin(q); e=.72; v.append((.185*a_*math.copysign(abs(c_)**e,c_),yc+.02+sh*L*.5+(.185*k*b_)*math.copysign(abs(s_)**(e if s_>0 else .95),s_),z))
    f=[(j*n+i,j*n+(i+1)%n,(j+1)*n+(i+1)%n,(j+1)*n+i) for j in range(len(lev)-1) for i in range(n)]+[tuple(range((len(lev)-1)*n,len(lev)*n))]; o=g.add(obj('bowl',v,f,'ceramic',True)); o.modifiers.new('e','EDGE_SPLIT').split_angle=math.radians(50)
    v2=[(x*1.03,(y-yc-.02)*1.02+yc+.02,z) for z in (.407,.428,.436) for x,y,_ in v[4*n:5*n]]; v2=v2[:2*n]+[(x*.94,(y-yc-.02)*.95+yc+.02,z) for x,y,z in v2[2*n:]]
    g.add(obj('lid',v2,[(j*n+i,j*n+(i+1)%n,(j+1)*n+(i+1)%n,(j+1)*n+i) for j in range(2) for i in range(n)]+[tuple(range(2*n,3*n))],'ceramic',True)).modifiers.new('e','EDGE_SPLIT').split_angle=math.radians(50)
    g.box(.2,L*.3,.38,'ceramic',0,yc+L*.42,0,.03,4); g.cyl(.018,.006,'chrome',0,d/2-.09,.83); g.box(.012,.02,.2,'black',.27,d/2-.02,.45); g.tube([(.27,d/2-.03,.63),(.27,d/2-.09,.6),(.27,d/2-.1,.35),(.27,d/2-.03,.3)],.007,'black')
    return g
def vanity(w,d,mirror=.32):
    g=G('vanity'); d=min(d,.5); y=0; g.box(w,d,.045,'white',0,y,.74,.004); g.box(w,d,.02,'oak',0,y,.42,.002)
    for s in (-1,1): g.box(.02,d,.31,'oak',s*(w/2-.01),y,.43)
    g.box(w,.02,.32,'oak',0,d/2-.01,.42); g.box(w*.62,d*.62,.17,'basket',0,-.03,.44,.02); bw=min(.46,w-.06); bd=min(.36,d-.08)
    g.box(bw,bd,.13,'ceramic',0,-.02,.785,.018,4); g.box(bw-.045,bd-.045,.004,'headb',0,-.02,.9135,.012); g.box(bw-.05,bd-.05,.003,'ceramic',0,-.02,.9165,.012)
    g.tube([(0,d/2-.05,.785),(0,d/2-.05,1.06),(0,d/2-.17,1.06),(0,d/2-.17,1.03)],.012,'black'); g.lathe([(.03,0),(.03,.13),(.01,.15),(.01,.18)],'dgrey',w/2-.07,.1,.785)
    if mirror:
        r=mirror; o=g.lathe([(r,0),(r,.02),(r-.018,.022),(r-.018,.012),(0,.012)],'black',0,0,0,56); o.matrix_world=Matrix.Translation((0,d/2,1.55))@Matrix.Rotation(math.pi/2,4,'X')
        o=g.lathe([(r-.018,.0),(r-.018,.0135),(0,.0135)],'mirror',0,0,0,56); o.matrix_world=Matrix.Translation((0,d/2,1.55))@Matrix.Rotation(math.pi/2,4,'X')
    return g
def shower(w,d,screen=None):
    """花洒在背墙。screen='l'/'r' 玻璃隔在哪边，长度就是 d。"""
    g=G('shower'); g.tube([(0,d/2-.01,1.02),(0,d/2-.05,1.02),(0,d/2-.05,2.12),(0,d/2-.36,2.12),(0,d/2-.36,2.06)],.01,'chrome'); g.cyl(.12,.012,'chrome',0,d/2-.36,2.05,n=40); g.box(.12,.05,.12,'chrome',0,d/2-.03,1.0,.01)
    g.tube([(.09,d/2-.03,1.04),(.09,d/2-.08,.7),(.16,d/2-.07,.75),(.18,d/2-.05,1.3)],.006,'chrome'); g.box(w*.94,.07,.008,'steel',0,-d/2+.12,.012)
    g.box(w,.012,.012,'led',0,d/2-.1,CEIL-.09); g.light(w*.9,.05,'#ffe9c4',14,0,d/2-.08,CEIL-.09,(-.1,0,0))
    if screen:
        x=(w/2)*(1 if screen=='r' else -1); g.box(.01,d*.98,2.1,'glass',x,0,.02); g.box(.02,.03,.05,'chrome',x,d/2-.03,.3); g.box(.02,.03,.05,'chrome',x,d/2-.03,1.8)
        g.box(.012,d*.98,.012,'chrome',x,0,2.12)
    return g
def plant(h=1.5):
    g=G('plant'); g.lathe([(.13,0),(.17,.3),(.165,.32),(.15,.32),(.15,.28),(0,.28)],'black'); g.leaves(0,0,.27,24,min(.62,h*.42),spread=.42,seed=2); g.leaves(0,0,.3+h*.2,16,min(.5,h*.34),spread=.55,seed=7); g.cyl(.018,h*.25,'soil',0,0,.27); return g
def rug(w,d):
    g=G('rug'); g.box(w,d,.014,'rug',0,0,.001,.005); return g
def art(w=.9,h=1.2):
    """线条画，背靠 +Y。"""
    g=G('art'); g.box(w,.03,h,'black',0,-.015,0,.003); g.box(w-.03,.004,h-.03,'book',0,-.031,.015); g.box(w*.42,.003,h*.3,'cream',-w*.12,-.034,h*.13); g.lathe([(.0,0),(w*.2,0),(w*.2,.003),(0,.003)],'headb',0,0,0,40).matrix_world=Matrix.Translation((w*.1,-.032,h*.68))@Matrix.Rotation(math.pi/2,4,'X')
    pts=[(w*.34*math.sin(t*2.1+.5)*math.cos(t*.7),-.036,h/2+h*.38*math.sin(t*1.3)) for t in np.linspace(0,8,120)]; g.tube(pts,.0025,'black'); return g
def tvpanel(w,h=1.5):
    """睡房挂墙电视 + 木板"""
    g=G('tvp'); n=max(2,round(w/.6)); g.many([(w/n-.005,.025,h,-w/2+w/n*(i+.5),-.0125,.75) for i in range(n)],'wood',.002); g.box(1.1,.04,.63,'black',0,-.06,1.12,.006); g.box(1.08,.003,.61,'screen',0,-.082,1.13)
    g.box(w,.012,.01,'led',0,-.02,.742); g.light(w,.03,'#ffd2a0',3*w,0,-.05,.74); return g
def woodback(w):
    """单人床头的矮木板 + 灯带"""
    g=G('wb'); n=max(2,round(w/.5)); g.many([(w/n-.005,.025,1.15,-w/2+w/n*(i+.5),-.0125,0) for i in range(n)],'wood',.002); g.box(w,.012,.012,'led',0,-.015,1.155); g.light(w,.03,'#ffd2a0',3*w,0,-.05,1.16,(math.pi,0,0)); return g
def screen(w):
    """淋浴的玻璃隔间"""
    g=G('screen'); g.box(w*.62,.01,2.1,'glass',-w*.19,0,.02); g.box(w*.62,.014,.014,'chrome',-w*.19,0,2.12); g.box(w,.05,.02,'bathfloor',0,0,.004); return g
def sofa_l(long,depth,extend=1.0):
    """L 型沙发。long＝靠墙那条边多长，depth＝坐多深，extend＝转角伸出来多长。伸出来的那一头在局部 -X。"""
    g=G('L'); g.o+=sofa(long,depth).o; w=extend+.02; e=G('e'); D=depth
    e.box(D-.02,w,.24,'cream',0,0,.05,.09,6); e.box(D-.2,w,.19,'cream',.08,0,.24,.075,6); e.box(.17,w,.58,'cream',-D/2+.09,0,.05,.075,6); e.place(-long/2+D/2,-D/2-w/2+.03); g.o+=e.o; return g
# ---------- unit.json 能用的家私 ----------
# 摆法：rect＝占地的长方形 [x0,y0,x1,y1] 加 back（背面朝图纸的 N/S/W/E）；wall＝贴着一段墙 [[x,y],[x,y]] 加 room（房间里随便一点）；at＝一个点 [x,y] 加 back
# 函数收到的 w,d 是米；o 是那一件在 unit.json 里写的其他参数
ITEMS={
 'bed':      ('rect',lambda w,d,o:bed(*o.get('size',(w,d)),o.get('cover','blue'),o.get('cushion','teal'),o.get('seed',1),o.get('tray',True))),
 'bedside':  ('rect',lambda w,d,o:bedside(w,d,o.get('lamp',True),o.get('seed',1))),
 'wardrobe': ('rect',lambda w,d,o:wardrobe(w,d,o.get('h',2.45))),
 'cabinet':  ('rect',lambda w,d,o:cabinet(w,d,o.get('h',1.0))),
 'desk':     ('rect',lambda w,d,o:desk(w,d,True,o.get('shelf',True),o.get('laptop',0))),
 'sofa':     ('rect',lambda w,d,o:sofa(w,d)),
 'sofa_l':   ('rect',lambda w,d,o:sofa_l(o.get('long',w),o.get('depth',min(d,.95)),o.get('extend',1.0))),
 'armchair': ('rect',lambda w,d,o:armchair(w,d)),
 'coffee':   ('rect',lambda w,d,o:coffee(w,d)),
 'dining':   ('rect',lambda w,d,o:dining(w,d,o.get('seats',2)) if w<=d else turned(dining(d,w,o.get('seats',2)))),
 'rug':      ('rect',lambda w,d,o:rug(w,d)),
 'counter':  ('rect',lambda w,d,o:counter(w,d,o.get('sink'),o.get('hob'),hood=o.get('hood',True),upper=o.get('upper',(0,1)),splash=o.get('splash',True),base=o.get('base',(0,1)))),
 'fridge':   ('rect',lambda w,d,o:fridge(w,d,o.get('h',1.85))),
 'wc':       ('rect',lambda w,d,o:wc(*o.get('size',(.4,.72)))),
 'vanity':   ('rect',lambda w,d,o:vanity(w,d,o.get('mirror',.32))),
 'shower':   ('rect',lambda w,d,o:shower(w,d,o.get('screen'))),
 'screen':   ('rect',lambda w,d,o:screen(w)),
 'feature':  ('wall',lambda w,d,o:feature(w)),
 'drapes':   ('wall',lambda w,d,o:drapes(w*o.get('wider',1),sheer=o.get('sheer',True),open_=o.get('open',.3))),
 'tvpanel':  ('wall',lambda w,d,o:tvpanel(w)),
 'tvwall':   ('wall',lambda w,d,o:tvwall(w,side=o.get('side',1))),
 'woodback': ('wall',lambda w,d,o:woodback(w)),
 'chair':    ('at',  lambda w,d,o:chair()),
 'plant':    ('at',  lambda w,d,o:plant(o.get('h',1.5))),
 'art':      ('at',  lambda w,d,o:art(*o.get('size',(.9,1.2)))),
}
