"""jit.py アプリのフォルダ 秒数 : 見ている人が少しそらして戻す。コマの間を±10%か±25%ばらつかせる。戻したのに晴れた回数と、そのあとやめて晴れるまで"""
import sys; sys.path.insert(0,sys.argv[1])
import numpy as np
from gaze import *
hold=float(sys.argv[2]); R={}
def one(fps,away,seed,jit,feat,quit):
    r=np.random.default_rng(seed); j=Judge(Settings(need_live=False,hold=hold)); v=r.normal(size=512).astype(np.float32); v/=np.linalg.norm(v)
    a=hold*2+4+r.random(); b=a+away; c=b+(.4 if quit else hold*2+5); t=0; n=0; off=0; clear=None; was=False
    while t<c+8:
        look=t<a or b<=t<c
        f=Face(1300,300,120,0. if look else 45.,0.,0.,0.)
        if feat and n%3==0: f.who=0.; f.feature=v.copy()
        m=j.update([Face(700,700,300,0.,0.,0.,0.,who=.8),f],t)
        if not quit and b+.3<t<c and not m: off+=1/fps
        if t>=c and not m and clear is None: clear=t-c
        t+=(1+r.uniform(-jit,jit))/fps; n+=1
    return off,clear if clear is not None else 9
if __name__=="__main__":
    for jit in (0,.1,.25):
        for feat in (0,1):
            X=[(aw,*one(fps,aw,s,jit,feat,False)) for aw in np.arange(.2,1.7,.1) for fps in (5,6,8,10,11,12,12.5) for s in range(6)]
            Q=[one(fps,aw,s,jit,feat,True)[1] for aw in (.8,1.2,1.6,2.5,3.5) for fps in (5,8,12) for s in range(6)]
            bad=[x for x in X if x[1]>0]
            print(f"{hold}秒 ばらつき{jit:.0%} 特徴{feat}: 戻したのに晴れた {len(bad)}/{len(X)} 最長{max(x[1] for x in X):.1f}秒 そらした秒 {sorted({round(float(x[0]),1) for x in bad})} | やめて晴れるまで 真ん中{np.median([x[2] for x in X]):.2f} 最長{max(x[2] for x in X):.2f} | 0.4秒だけ見て晴れるまで 真ん中{np.median(Q):.2f} 最長{max(Q):.2f}",flush=True)
