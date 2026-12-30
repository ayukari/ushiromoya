"""edge.py アプリのフォルダ 部品のフォルダ 1コマ.npy : 画面の端で、顔の何割が切れたら見つからなくなるか(本物の検出)。元の顔は中央寄りの公開動画の1コマ(ここには入れていない)"""
import sys; sys.path.insert(0,sys.argv[1])
import numpy as np,cv2,vision; from pathlib import Path
vision.MODELS=Path(sys.argv[2]); F=np.load(sys.argv[3]); r=vision.Reader(); f0=max(r.read(F),key=lambda f:f.w); x,y,w=int(f0.x),int(f0.y),int(f0.w)
B=np.full((1080,1920,3),120,np.uint8)+np.random.default_rng(0).integers(0,20,(1080,1920,3),np.uint8)
for s in(80,130,200,300):
    z=s/w; G=cv2.resize(F,None,fx=z,fy=z); fx,fy=x*z,y*z; o={}
    for side in('左','右','上','下'):
        res=[]
        for cut in(0,.1,.2,.3,.4,.5):
            tx,ty=960,540
            if side=='左': tx=s*(.5-cut)
            if side=='右': tx=1920-s*(.5-cut)
            if side=='上': ty=s*1.3*(.5-cut)
            if side=='下': ty=1080-s*1.3*(.5-cut)
            C=cv2.warpAffine(F,np.float32([[z,0,tx-fx],[0,z,ty-fy]]),(1920,1080),dst=B.copy(),borderMode=cv2.BORDER_TRANSPARENT); n=[len([1 for f in r.read(C) if abs(f.x-tx)<s and f.w>40]) for _ in range(9)]; res.append(f'{int(cut*100)}%:{sum(v>0 for v in n)}/9')
        o[side]=' '.join(res)
    print('幅',s,o)
