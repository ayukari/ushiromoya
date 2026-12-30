"""A5: もやの下の文字が読めるか。入っている部品(Pillow, OpenCV, NumPy)だけで測る。
すりガラスは近似: 画面 → ガウスぼかし(標準偏差 σ 画素) → mist.py が渡す色と濃さを重ねる → 8ビットに丸める。
(本物はWindowsが描く。σは公開資料のアクリルの30を基準に、弱い場合も試す。ざらつきの模様は、足すと読みにくくなるだけなので省いた)"""
import os,sys,random
os.environ["QT_QPA_PLATFORM"]="offscreen"
sys.path.insert(0,"..")
import numpy as np, cv2
cv2.setNumThreads(1)
from PIL import Image,ImageDraw,ImageFont
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QRect
from PySide6.QtGui import QImage
import mist,look
q=QApplication([]); assert q.platformName()=="offscreen"
mist.Keys.hold=lambda s:[1,2]; mist.Keys.drop=lambda s:None
got=[]; mist.accent=lambda h,s,c:(got.append(c),True)[1]
def tint(kind):
    """mist.py が本当にWindowsへ渡す色と濃さ。"""
    look.C.KIND=kind; got.clear(); mist.frost(0); c=got[-1]
    return np.array([c&255,c>>8&255,c>>16&255],float),(c>>24)/255
def sheet(kind,blurred,veil=None):
    """mist.py が本当に描いた絵(色と、透け具合)。"""
    look.C.KIND=kind; mist.glass=lambda:blurred
    s=mist.Sheet(QRect(0,0,900,600),mist.Mist(),True); s.veil=veil; s.bar.hide(); s.show(); q.processEvents()
    i=QImage(900,600,QImage.Format_ARGB32); i.fill(0); s.render(i); 
    a=np.frombuffer(i.constBits(),np.uint8).reshape(600,900,4).astype(float).copy(); s.close(); return a[:,:,2::-1],a[:,:,3:]/255
PAINT={(k,b):sheet(k,b) for k in("","_dark") for b in(True,False)}
def fog(img,kind,sigma):
    """sigma: None=もやなし、'塗り'=すりガラスなし、0=ぼけずに色だけ残った場合"""
    if sigma is None: return img
    x=img.astype(float); h,w=x.shape[:2]
    if sigma!="塗り":
        rgb,a=tint(kind); x=cv2.GaussianBlur(x,(0,0),sigma,borderType=cv2.BORDER_REPLICATE) if sigma else x
        x=x*(1-a)+rgb*a
    c,a=PAINT[kind,sigma!="塗り"]; c,a=c[:1,:1],a[:1,:1]                  # もやの塗りは一様(下で確かめる)
    return np.rint(x*(1-a)+c*a).clip(0,255).astype(np.uint8)
JP="あいうえおかきくけこさしすせそ日月火水木金土年会社員名前住所電話番号売上契約秘密資料予定"
EN="ABCDEFGHJKLMNPQRSTUVWXYZ23456789abdefghmnqrt"
F={"細":("YuGothM.ttc","segoeui.ttf"),"太":("meiryob.ttc","segoeuib.ttf")}
def font(jp,bold,h): return ImageFont.truetype("C:/Windows/Fonts/"+F["太" if bold else "細"][0 if jp else 1],h)
LOOK={"白地に黒":((255,)*3,(0,)*3),"黒地に白":((0,)*3,(255,)*3),"色つき(黄に赤)":((255,240,150),(200,20,20)),"写真の上(白字)":(None,(255,)*3),"太い見出し":((255,)*3,(0,)*3)}
def photo(rng,h,w):
    """写真のまね: いろいろな細かさのむらを重ねる(実際の写真ではない)。"""
    out=np.zeros((h,w,3))
    for k in(256,96,32,8):
        n=rng.normal(size=(h//k+3,w//k+3,3)); out+=cv2.resize(n,(w,h),interpolation=cv2.INTER_CUBIC)*k**.5
    out=(out-out.mean())/out.std()*32+95
    return out.clip(0,255).astype(np.uint8)
def page(rng,name,jp,h,sigma,text=None,head=None):
    """文字の並び。見出しは1行だけ、ほかは行と行の間が詰まった文章。(絵, 真ん中の字の四角) を返す。"""
    bold=name=="太い見出し"; bg,fg=LOOK[name]; f=font(jp,bold,h); chars=JP if jp else EN
    m=int(3*(sigma if isinstance(sigma,(int,float)) and sigma else 0))+8
    lines=1 if bold or h>=96 else 3; pitch=int(h*1.6); W,H=int(h*(5.4 if jp else 3.6))+2*m,pitch*lines+2*m
    img=Image.fromarray(photo(rng,H,W) if bg is None else np.full((H,W,3),bg,np.uint8)); d=ImageDraw.Draw(img)
    pick=text or rng.choice(list(chars)); box=None
    for r in range(lines):
        t="".join(rng.choice(list(chars),5)); mid=r==lines//2
        if mid: t=t[:2]+pick+t[3:]
        y=m+r*pitch; x=m
        if mid: box=(int(x+f.getlength(t[:2])),y,int(np.ceil(f.getlength(pick))),int(h*1.3))
        d.text((x,y),t,font=f,fill=fg)
    return np.array(img),box,pick
def templates(jp,bold,name,h,kind,sigma):
    """正解の候補の絵。sigma が None なら、くっきりした字。"""
    bg,fg=LOOK[name]; bg=bg or (95,)*3; f=font(jp,bold,h); out={}
    m=int(3*sigma)+2 if sigma else 2
    for c in(JP if jp else EN):
        w=int(np.ceil(f.getlength(c))); i=Image.new("RGB",(w+2*m,int(h*1.3)+2*m),bg); ImageDraw.Draw(i).text((m,m),c,font=f,fill=fg)
        a=fog(np.array(i),kind,sigma); a=a[m:-m,m:-m]
        out[c]=a.astype(np.float32).mean(2)
    return out
def guess(crop,box,tm):
    """置き場所は教えてある。前後2画素ずらして、いちばん似ている字を答える。"""
    x,y,w,h=box; g=crop.astype(np.float32).mean(2); best=(-9,"")
    for c,t in tm.items():
        area=g[max(0,y-2):y+h+2,max(0,x-2):x+t.shape[1]+2]
        if area.std()<1e-6 or t.std()<1e-6 or area.shape[0]<t.shape[0] or area.shape[1]<t.shape[1]: continue
        s=cv2.matchTemplate(area,t,cv2.TM_CCOEFF_NORMED); s=float(np.nan_to_num(s,posinf=-1,neginf=-1).max())
        best=max(best,(s,c))
    return best[1]
WHICH=sys.argv[3] if len(sys.argv)>3 else ""
def score(name,jp,h,kind,sigma,n,noise=0,hole=False):
    rng=np.random.default_rng(7); bold=name=="太い見出し"
    clear=templates(jp,bold,name,h,kind,None); blur=templates(jp,bold,name,h,kind,sigma) if isinstance(sigma,(int,float)) else None
    a=b=0; swing=[]
    for _ in range(n):
        img,box,c=page(rng,name,jp,h,sigma); x=fog(img,kind,sigma)
        if hole: bx,by,bw,bh=box; x=x.copy(); x[by:by+bh,bx:bx+bw]=img[by:by+bh,bx:bx+bw]
        X,Y,W,H=box; g=x[Y:Y+H,X:X+W].astype(float)@[.2126,.7152,.0722]; swing.append(np.ptp(g))
        if noise: x=x+rng.normal(0,noise,x.shape)
        a+=guess(x,box,clear)==c
        if blur: b+=guess(x,box,blur)==c
    return 100*a/n,100*b/n if blur else None,float(np.median(swing))
if __name__=="__main__":
    n=int(sys.argv[2]) if len(sys.argv)>2 else 60; what=sys.argv[1]
    print("濃さ 明",tint(""),"暗",tint("_dark"))
    for k,(c,a) in PAINT.items(): assert np.ptp(c)<=(255 if k[1] else 8) and np.ptp(a)==0; print("塗り",k,c[0,0],round(float(a[0,0,0]),4))
    if what=="base":
        print("もやなし。まぐれ: 日本語",round(100/len(JP),1),"英数字",round(100/len(EN),1))
        for name in LOOK:
            print(name,[(h,"日" if jp else "英",round(score(name,jp,h,"",None,n)[0])) for h in(12,24,48,96) for jp in(1,0)],flush=True)
        print("塗りに、わざと1字分の穴:",[(h,round(score("白地に黒",1,h,"","塗り",n,hole=True)[0])) for h in(12,24,48,96)])
        for kind in("","_dark"):
            print("塗り",kind or "明",[(name,h,round(score(name,jp,h,kind,"塗り",n)[0]),score(name,jp,h,kind,"塗り",4)[2]) for name in LOOK for h in(12,24,48,96) for jp in(1,0) if True and (h in(12,96))],flush=True)
    else:
        for kind in("","_dark"):
            for sigma in([float(v) for v in what.split(",")]):
                for name in [k for k in LOOK if not WHICH or k[:2] in WHICH]:
                    row=[]
                    for h in(12,24,48,96):
                        for jp in(1,0):
                            a,b,s=score(name,jp,h,kind,sigma,n,noise=1.0); row.append(f"{h}{'日' if jp else '英'} {a:.0f}/{b:.0f}/{s:.1f}")
                    print(kind or "明",f"σ{sigma:g}",name,"|".join(row),flush=True)
