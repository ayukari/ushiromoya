"""A5の厳しい読み手: 44個の候補(4字)のどれが書いてあるかを、ぼけ方も書体も場所も知っている人が当てる。まぐれは2.3%。
見る側の限界は、ぼけの細かさ(σの半分)ごとに、明るさの差1%(2.5段階)のゆれを足してまねる。使い方: line.py σ[,σ] 明の濃さ[,濃さ] 暗の濃さ[,濃さ] (濃さ 0 = mist.py の値)"""
import sys
from read import *
def lines(jp,h,bold):
    rng=np.random.default_rng(3); C=list(JP if jp else EN); return ["".join(rng.choice(C,4)) for _ in range(44)]
def draw(t,jp,h,name,m,bg=None):
    f=font(jp,name=="太い見出し",h); b,fg=LOOK[name]; W,H=int(h*(4.1 if jp else 3.2))+2*m,int(h*1.4)+2*m
    i=Image.fromarray(bg[:H,:W]) if bg is not None else Image.new("RGB",(W,H),b or (95,)*3)
    ImageDraw.Draw(i).text((m,m),t,font=f,fill=fg); return np.array(i).astype(np.float32)@np.array([.2126,.7152,.0722],np.float32)
def through(g,sigma,rgb,a):
    x=cv2.GaussianBlur(g,(0,0),sigma,borderType=cv2.BORDER_REPLICATE) if sigma else g
    return np.rint(x*(1-a)+float(rgb@[.2126,.7152,.0722])*a)
def tell(name,jp,h,sigma,rgb,a,eye=2.5):
    T=lines(jp,h,name); m=int(1.5*sigma)+4; k=max(1,int(sigma/2)); rng=np.random.default_rng(5)
    small=lambda x:cv2.resize(x.astype(np.float32),(max(2,x.shape[1]//k),max(2,x.shape[0]//k)),interpolation=cv2.INTER_AREA).ravel()
    n=lambda v:(v-v.mean(-1,keepdims=True))/(v.std(-1,keepdims=True)+1e-9)
    flat=[through(draw(t,jp,h,name,m),sigma,rgb,a) for t in T]
    tm=n(np.array([small(x) for x in flat])); swing=np.median([np.ptp(x) for x in flat])
    if name.startswith("写真"):
        P=photo(rng,int(h*1.4)+2*m+300,int(h*4.1)+2*m+300); flat=[through(draw(t,jp,h,name,m,P[o:,o:]),sigma,rgb,a) for t,o in((t,int(rng.integers(300))) for t in T)]
    hit=0
    for _ in range(3):
        ob=np.array([small(x) for x in flat]); ob=n(ob+rng.normal(0,eye,ob.shape)); hit+=(np.argmax(ob@tm.T,1)==np.arange(44)).sum()
    return 100*hit/132,swing
ONLY=[k for k in LOOK if len(sys.argv)<5 or k[:2] in sys.argv[4]]
if __name__=="__main__":
    S=[float(v) for v in sys.argv[1].split(",")]
    for sigma in S:
        for kind,col in(("",2),("_dark",3)):
            rgb,a0=tint(kind)
            for a in[float(v) or a0 for v in sys.argv[col].split(",")]:
                for name in ONLY:
                    print(f"σ{sigma:g} {'暗' if kind else '明'}{a*100:.0f}% {name}: "+" | ".join(f"{h}{'日' if jp else '英'} {r:.0f}% 差{s:.0f}" for h in(12,24,48,96,192) for jp in(1,0) for r,s in[tell(name,jp,h,sigma,rgb,a)]),flush=True)
