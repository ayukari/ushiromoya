"""kawari.py アプリのフォルダ 測定のフォルダ : 登録の途中で別の人に替わる場面。公開動画の人の、実際の顔の数値を、本物の Enroll に流す。
正面の6枚のあと、1つの向き(左、右、下)の顔だけを、毎秒6コマで10秒まで流す(足りなければくり返す)。BACK は、疑ったあと戻ったと見るまでに足す分。
そのあと、流し始める顔を1枚ずつずらした9通りと、疑ったあとに使える顔が映らない時間をはさんだ場面も数える"""
import sys, collections
from pathlib import Path
import numpy as np
APP, M = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
sys.path[:0] = [str(APP), str(M)]
import owner
sys.argv = ["b7.py", str(APP)]
import b7
from gaze import Face
assert Path(owner.__file__).parent == APP
K = b7.load()
_, near, _, state = b7.group(K)                          # near = 2人の、平均の似方の最大。state 2 = 同じ人かもしれない
P = collections.defaultdict(list)
for k in K:
    P[(k["who"], k["v"])] += [r[2] for r in k["rows"] if r[2]["feature"] is not None and r[2]["head_yaw"] is not None and r[2]["head_pitch"] is not None and r[2]["w"] >= 60]
P = {k: v for k, v in P.items() if len(v) >= 12}
keys = list(P)


def face(f):
    g = Face(**{a: b for a, b in f.items() if a not in ("sf", "mir")})
    g.feature, z = f["feature"].copy(), max(1.0, 200 / f["w"])
    g.x, g.y, g.w = g.x * z, g.y * z, g.w * z
    return g


def front(key, seed):
    R, rng = P[key], np.random.default_rng([seed, keys.index(key)])
    ok = [i for i, f in enumerate(R) if abs(f["head_yaw"]) < 12 and abs(f["head_pitch"]) < 25]
    if len(ok) < 6:
        return None
    s = int(rng.integers(len(ok) - 5))
    e = owner.Enroll()
    for n, i in enumerate(ok[s:s + 6]):
        e.add([face(R[i])], n / 6)
    return (e, set(ok[s:s + 6])) if e.step == 1 else None


def flow(key, seed, other, step, shift=0, away=0.0):
    """(登録に入った数, 終わった秒, 疑いの文が出たか)。向きが3枚もなければ None。away は、疑いの文が出たあと、だれも映らない秒数"""
    got = front(key, seed)
    if got is None:
        return None
    e, used = got
    (y0, p0), R = e.front, P[other]
    fits = {1: lambda y, p: 12 <= y <= 35, 2: lambda y, p: -35 <= y <= -12, 3: lambda y, p: p <= -10 and abs(y) < 15}[step]
    x = [i for i, f in enumerate(R) if fits(f["head_yaw"] - y0, f["head_pitch"] - p0) and not (other == key and i in used)]
    if len(x) < 3:
        return None
    e.step, e.got, told, late = step, 0, False, 0.0
    for n in range(60):
        done = e.add([face(R[x[(n + shift + seed * 3) % len(x)]])], late + 1 + (n + 1) / 6) is None or e.step != step
        if away and not told and e.said in e.DOUBTS:
            for m in range(1, int(away * 6) + 1):
                e.add([], late + 1 + (n + 1 + m) / 6)
            late += away
        told |= e.said in e.DOUBTS
        if done:
            return len(e.features) - 6, (n + 1) / 6, told
    return len(e.features) - 6, None, told


by = collections.defaultdict(list)
for k in keys:
    by[k[0]].append(k)
pairs = sorted(((float(near[a, b]), a, b) for a in by for b in by if a != b and state[a, b] != 2), reverse=True)
like, rng = pairs[:120], np.random.default_rng(0)
some = [pairs[i] for i in rng.permutation(len(pairs))[:900]]
for back in (0.0, owner.Enroll.BACK):
    owner.Enroll.BACK = back
    print(f"■ 足す分 {back}")
    for name, L, times in ((f"似た別人(平均の似方が高い順に120組。{like[-1][0]:.2f}以上)", like, 4), ("でたらめに選んだ別人(900組)", some, 1)):
        T = [((a, b), r) for _, a, b in L for s in range(times) for ka in by[a] for kb in by[b] for d in (1, 2, 3) if (r := flow(ka, s, kb, d))]
        print(f"  {name}: 測れた組 {len({p for p, _ in T})}(登録する人 {len({p[0] for p, _ in T})}、替わる人 {len({p[1] for p, _ in T})}、合わせて {len({x for p, _ in T for x in p})}人)、{len(T)}回。別人の顔が登録に入った {sum(r[0] > 0 for _, r in T)}回({len({p for p, r in T if r[0]})}組)。疑いの文が出た {sum(r[2] for _, r in T)}回")
    T = [((k, d), r) for s in range(30) for k in keys for d in (1, 2, 3) if (r := flow(k, s, k, d))]
    print(f"  本人のまま: {len({p[0][0] for p, _ in T})}人、{len(T)}回。10秒で終わらない {sum(r[1] is None for _, r in T)}回({len({p for p, r in T if r[1] is None})}組)。疑いの文が出た {sum(r[2] for _, r in T)}回")
print("■ 似た別人の、ほかの流し方(いまの決まり)")
every = lambda **k: [((a, b), r) for _, a, b in like for s in range(4) for ka in by[a] for kb in by[b] for d in (1, 2, 3) if (r := flow(ka, s, kb, d, **k))]
T = [every(shift=n) for n in range(9)]
got = [sum(r[0] > 0 for _, r in t) for t in T]
print(f"  流し始める顔を0〜8枚ずらした9通り: 別人の顔が登録に入った {got} 回(どれも{len(T[0])}回中、平均 {sum(got) / 9:.1f})。入ったことのある組 {len({p for t in T for p, r in t if r[0]})}")
print("  疑いの文が出たあと、だれも映らない時間をはさんで、同じ別人が戻る: " + "、".join(f"{g}秒 {sum(r[0] > 0 for _, r in every(away=g))}回" for g in (2.0, 3.5, 6.0, 30.0)))
