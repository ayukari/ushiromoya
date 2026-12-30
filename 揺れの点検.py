"""顔に見える小さい物が揺れるとき、窓の表示が何度替わるかを数える。画面は作り物、時計も作り物。配布には入れない。
使い方: python 揺れの点検.py 調べる版のフォルダ 組|ほか 分 何番目 いくつに分けるか(または、番号,番号) / 調べる版のフォルダ 場面 [壊す]"""
import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"                 # 本物の画面には何も出さない
import random
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path


def load(folder):
    """その版の部品を読む。保存先は、どの部品よりも先に一時フォルダへ替える。"""
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(folder))
    spare = Path(tempfile.mkdtemp())
    os.environ["MPLCONFIGDIR"] = str(spare / "mpl")
    import owner
    import store
    owner.SAVE, store.DATA = spare / "本人.dat", spare
    for work in (owner.Owner.save, owner.Owner.wipe, owner.Owner.load.__func__):
        work.__defaults__ = (owner.SAVE,)
    from 読み上げの点検 import Stage
    return Stage


class Thing:
    """揺れる物。wide 幅の平均、sway 揺れ(幅の何倍動くか)、share 出る割合、run 続く秒数(0なら1コマずつ)、read 特徴を読める割合、like 本人との似方の平均。"""
    def __init__(self, wide=55, sway=1.0, share=0.2, run=0.0, read=0.02, like=0.05, spread=4.0, x=384, y=648, seed=1, dt=0.1):
        import numpy as np
        self.__dict__.update(np=np, wide=wide, sway=sway, share=share, run=run, read=read, like=like, spread=spread, x=x, y=y, dt=dt)
        self.r, self.on = random.Random(seed), False
        self.g = np.random.default_rng(seed)
        self.base = self.g.normal(size=512)

    def mark(self):
        """同じ物でも、読むたびに少し違う特徴。0番が本人の向き。"""
        v = self.base + 0.8 * self.g.normal(size=512)
        v[0] = 0
        v /= self.np.linalg.norm(v)
        k = min(0.95, max(-0.2, self.r.gauss(self.like, 0.08)))
        v *= (1 - k * k) ** 0.5
        v[0] = k
        return v.astype(self.np.float32)

    def __call__(self):
        from gaze import Face
        r = self.r
        if self.run:
            leave = self.dt / self.run
            self.on = r.random() >= leave if self.on else r.random() < leave * self.share / (1 - self.share)
        else:
            self.on = r.random() < self.share
        if not self.on:
            return []
        read, move = r.random() < self.read, self.sway * self.wide
        return [Face(self.x + r.uniform(-move, move), self.y + r.uniform(-move, move) / 2, max(40.0, r.gauss(self.wide, self.spread)), head_yaw=r.uniform(-35, 35) if read else None,
                     head_pitch=r.uniform(-20, 20) if read else None, blink=0.05, feature=self.mark() if read else None)]


class Watch:
    """窓を動かして、替わった回数と、出た文を控える。"""
    def __init__(self, Stage, hidden=True, live=True):
        self.s = s = Stage(1)
        s.w.clock.stop()
        s.w.scout.stop()
        if hidden:                                       # ほかの窓の後ろ。Windowsの知らせが出る場面
            s.w.isActiveWindow = lambda: False
        s.start()
        s.w.prefs.need_live = live                       # ふだんと同じく、本物の人だけに反応する
        s.w.apply()
        self.log, self.last, self.ticked = [], None, 0.0
        self.green = 0.0

    def note(self):
        if self.s.w.shown_state != self.last:
            self.last = self.s.w.shown_state
            self.log.append((self.s.now, *self.last))

    def feed(self, faces, seconds, dt=0.1, dark="", moved=True, until=None):
        s, w, start = self.s, self.s.w, self.s.now
        lapse = sys.modules["app"].LAPSE
        while s.now - start < seconds - 1e-6:
            s.now += dt
            fs = [f for g in faces for f in g()]
            if dark is not None:
                w.on_frame(w.camera.run_id, s.now, fs, None, (1920, 1080, dark, moved))
                self.note()
            if s.now - self.ticked >= 0.499 or s.now - w.proof_at > lapse and w.shown_state[0] == "on":
                self.ticked = s.now
                w.refresh()
                self.note()
            s.turn(1)
            self.green += dt * (w.shown_state[0] == "on")
            if until and w.shown_state[0] == until:
                break
        return s.now - start

    def count(self, since):
        log = [e for e in self.log if e[0] > since]
        return len(log), Counter(e[2] for e in log), [t[1] for t in self.s.toasts if t[0] > since], [h[2].split("。")[0] for h in self.s.ear.heard if h[0] > since]


def away(Stage, minutes=90, extra=(), hidden=True, seed=1, **k):
    """本人が30秒いてから席を外し、揺れる物だけが残る。"""
    w = Watch(Stage, hidden)
    thing = Thing(seed=seed, **k)
    w.feed([lambda: [w.s.face()], thing], 30)
    at = w.s.now
    w.feed([thing, *extra], minutes * 60)
    out = w.count(at)
    back = w.feed([lambda: [w.s.face()], thing], 60, until="on")
    w.s.close()
    return (*out, back)


GRID = [dict(wide=w, sway=m, share=p, run=r, read=q) for w in (45, 50, 55, 60, 65) for m in (0.2, 1.0, 2.0) for p in (0.1, 0.2, 0.3) for r in (0.0, 3.0) for q in (0.0, 0.05, 1.0)]


MORE = [dict(wide=w, sway=m, share=p, run=r, read=q, like=l, spread=d) for w, d in ((55, 10), (65, 10), (75, 4)) for m in (0.2, 1.0) for p, r in ((0.2, 0.0), (0.3, 3.0), (0.5, 10.0)) for q, l in ((0.05, 0.05), (1.0, 0.05), (1.0, 0.3))]


def person(w, x=1400, wide=90, who=1, yaw=30, gap=0.0, every=20.0, seed=5):
    """本物の人。同じ人の特徴がいつも読める。gap は、every 秒ごとに映らなくなる秒数。"""
    r = random.Random(seed)
    def f():
        if gap and w.s.now % every < gap:
            return []
        return [w.s.face(yaw + r.uniform(-3, 3), x + r.uniform(-4, 4), wide + r.uniform(-2, 2), who)]
    return f


def scenes(S):
    """本人がいる時、遠くに本物の人がいる時、戻った時、知らない人が来た時、見張れない時。"""
    def show(name, *a):
        print(name, *a, flush=True)
    me = lambda w: lambda: [w.s.face()]
    for k in (dict(wide=55), dict(wide=62, share=0.3, run=3.0), dict(wide=65, sway=2.0, share=0.3, run=3.0, read=1.0)):
        w = Watch(S)
        w.feed([me(w), Thing(**k)], 30)
        at = w.s.now
        w.feed([me(w), Thing(seed=2, **k)], 1200)
        show("本人がいる20分", k, *w.count(at))
        w.s.close()
    for wide in (62, 70, 90):
        for gap in (0.0, 1.0, 3.5):
            w = Watch(S)
            w.feed([me(w), person(w, wide=wide, gap=gap)], 30)
            at = w.s.now
            w.feed([person(w, wide=wide, gap=gap)], 1200)
            many = w.count(at)
            show("遠くの人だけ20分 幅", wide, "抜け", gap, "替わった", many[0], dict(many[1]))
            w.s.close()
    for wide in (70, 90, 200):
        for k in (dict(wide=55, share=0.3, run=3.0), dict(wide=62, share=0.3, run=3.0), dict(wide=65, sway=0.2, share=0.5, run=10.0)):
            w = Watch(S)
            w.feed([me(w), person(w, wide=wide), Thing(**k)], 30)
            at = w.s.now
            w.feed([person(w, wide=wide), Thing(seed=3, **k)], 1200)
            many = w.count(at)
            show("人と毛布20分 幅", wide, k, "替わった", many[0], dict(many[1]))
            w.s.close()
    for k in (None, dict(wide=55), dict(wide=62, share=0.3, run=3.0), dict(wide=65, share=0.3, run=3.0, read=1.0), dict(wide=65, sway=0.2, share=0.5, run=10.0)):
        for wide in (300, 90, 70):
            took = []
            w = Watch(S)
            thing = Thing(seed=7, **k) if k else lambda: []
            home = lambda: [w.s.face(wide=wide)]
            w.feed([home, thing], 40)
            for turn in range(6):
                w.feed([thing], 45 + 3.7 * turn)
                took.append(round(w.feed([home, thing], 60, until="on"), 1))
                w.feed([home, thing], 40)
            show("本人が戻る 幅", wide, k, "緑までの秒", took)
            w.s.close()
    for k in (None, dict(wide=62, share=0.3, run=3.0)):
        for wide in (70, 80, 85, 100, 300):
            took = []
            for turn in range(6):
                w = Watch(S)
                thing = Thing(seed=turn, **k) if k else lambda: []
                w.feed([me(w), thing], 30)
                w.feed([thing], 60 + 0.1 * turn)
                at, n = w.s.now, len(w.log)
                w.feed([thing, person(w, wide=wide, x=960, yaw=0)], 15)
                took.append([(round(e[0] - at, 1), e[2]) for e in w.log[n:]][:2])
                w.s.close()
            show("知らない人が来る 幅", wide, k, took)
    for k in (dict(wide=55), dict(wide=65, share=0.3, run=3.0, read=1.0)):
        for name, act in (("不在", dict(faces=0)), ("真っ暗", dict(faces=0, dark="dark")), ("暗い", dict(faces=1, dark="dim")), ("途切れ", dict(faces=1, dark=None)), ("遅い", dict(faces=1, dt=1.0)), ("同じ絵", dict(faces=1, moved=False))):
            left, told = [], []
            for turn in range(10):
                w = Watch(S, live=False)
                thing = Thing(seed=turn, dt=0.1, **k)
                w.feed([me(w), thing], 30 + 0.1 * turn)
                w.green, n, at = 0.0, len(w.log), w.s.now
                kw = dict(act)
                near = [thing] + [me(w)] * kw.pop("faces")
                w.feed(near, 12, **kw)
                left.append(round(w.green, 1))
                told.append(next((round(e[0] - at, 1) for e in w.log[n:] if e[1] in ("warn", "weak", "alert")), None))
                w.s.close()
            show("見張れない", name, k, "緑が残った秒", min(left), max(left), "黄の文までの秒", min(t for t in told if t is not None) if any(t is not None for t in told) else None, max((t for t in told if t is not None), default=None))
    for k in (None, dict(wide=62, share=0.3, run=3.0)):
        took = []
        for turn in range(10):
            w = Watch(S, live=False)
            thing = Thing(seed=turn, **k) if k else lambda: []
            w.feed([me(w), thing], 30)
            at, n, heard = w.s.now, len(w.log), len(w.s.ear.heard)
            w.feed([me(w), thing, person(w, x=1500, wide=150, yaw=0)], 5)
            took.append((next((round(e[0] - at, 1) for e in w.log[n:] if e[1] == "mist"), None), next((round(h[0] - at, 1) for h in w.s.ear.heard[heard:] if h[2].startswith("見られています")), None)))
            w.s.close()
        show("見られています", k, "窓と読み上げの秒", took)
    for k in (dict(wide=55, sway=1.0), dict(wide=62, sway=1.0, share=0.3, run=3.0)):       # 「まちがい」で、毛布の場所を無視したあと
        w = Watch(S)
        thing = Thing(**k)
        w.feed([me(w), thing], 30)
        w.s.w.judge.ignore(w.s.face(None, thing.x, k["wide"], None).__class__(thing.x, thing.y, k["wide"]))
        at = w.s.now
        w.feed([thing], 1800)
        many = w.count(at)
        show("毛布を無視したあと30分", k, "替わった", many[0], dict(many[1]))
        w.s.close()


if __name__ == "__main__":
    S = load(sys.argv[1])
    if "壊す" in sys.argv:                                # 点検が、長く残る緑を見つけられるかを確かめる
        import app
        app.LAPSE = 2.0
        app.LARGE, app.LASTING = 1e9, 1e9
    if sys.argv[2] == "場面":
        scenes(S)
    else:
        what, part, parts = {"組": GRID, "ほか": MORE}[sys.argv[2]], sys.argv[4], sys.argv[5:]
        for n, k in enumerate(what):
            if n % int(parts[0]) == int(part) if parts else str(n) in part.split(","):
                many, words, toasts, said, back = away(S, float(sys.argv[3]), seed=n, **k)
                print(n, *k.values(), "替わった", many, dict(words), "通知", len(toasts), "読み上げ", len(said), "戻り", round(back, 1), flush=True)
