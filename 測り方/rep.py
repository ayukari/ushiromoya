"""rep.py アプリのフォルダ : 見てはそらすのをくり返す作り物の人。点滅、やめてから晴れるまで、去ってから晴れるまで"""
import sys; sys.path.insert(0,sys.argv[1])
import numpy as np
from gaze import *
def one(look,away,fps,w,then):
    j=Judge(Settings(need_live=False)); v=np.random.default_rng(4).normal(size=512).astype(np.float32); end=int(60*fps); last=0; was=0; off=-99; blink=fogs=0; left=0
    for n in range(end+12*fps):
        t=n/fps; a=n<end
        f=Face(1300,300,w,0. if a and t%(look+away)<look else 45.,0.,0.,0.)
        if w>=60 and n%3==0: f.who=0.; f.feature=v.copy()
        if f.head_yaw==0: last=t; mid=was
        m=j.update([Face(700,700,300,0.,0.,0.,0.,who=.8)]+([f] if a or then else []),t)
        if a:
            if m and not was: fogs+=1; blink+=t-off<5
            if was and not m: off=t
        elif m: left=t-(last if then else end/fps)
        was=m
    return blink,fogs,left
R=[]
for look in (.5,1,1.5,2,3,4,6):
    for away in (.5,1,2,3,4,6,8):
        for fps in (4,8,12):
            for w in (50,120): R.append((look,away,*one(look,away,fps,w,True),one(look,away,fps,w,False)[2]))
print(f"{len(R)}通り、各60秒: 点滅(晴れて5秒以内にまたかかる)の平均 {np.mean([r[2] for r in R]):.2f}回 / 見るのをやめて晴れるまで 最大{max(r[4] for r in R):.1f}秒 / 去ってから晴れるまで 最大{max(r[5] for r in R):.1f}秒")
for k in ((3,2),(2,3),(3,4),(1,2)): print(f"  {k[0]}秒見て{k[1]}秒そらす: 60秒にもやがかかった回数 {sorted({r[3] for r in R if r[:2]==k})}")
