"""カフェで起きそうな場面を、数値で再現して判定を確かめる。"""
import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"                 # 本物の画面には何も出さない
import itertools
import random
import tempfile
import unittest
from pathlib import Path
import numpy as np
SPARE = Path(tempfile.mkdtemp())                            # 試験は、本物の data に触らない。どの部品よりも先に替え、最後まで戻さない
os.environ["MPLCONFIGDIR"] = str(SPARE / "mpl")
import owner
import store
owner.SAVE, store.DATA = SPARE / "本人.dat", SPARE
for work in (owner.Owner.save, owner.Owner.wipe, owner.Owner.load.__func__):
    work.__defaults__ = (owner.SAVE,)
from owner import Enroll, Owner
from gaze import Face, Judge, Settings, Track, is_looking

FPS = 8


def me(t):
    return Face(640 + random.uniform(-6, 6), 420, 260, 2, -8, who=0.8)


def run(others, seconds=8, owner=me, settings=None):
    """others(t) -> 顔のリスト。靄がかかっていた時刻のリストを返す。"""
    random.seed(1)
    j, on = Judge(settings or Settings(need_live=False)), []
    for i in range(int(seconds * FPS)):
        t = i / FPS
        faces = ([owner(t)] if owner and owner(t) else []) + others(t)
        random.shuffle(faces)
        if j.update(faces, t):
            on.append(t)
    return on


def person(start, end, **kw):
    def f(t):
        if not start <= t < end:
            return []
        a = dict(x=1000, y=250, w=130, head_yaw=random.uniform(-6, 6), head_pitch=-6, who=0.05)
        a.update({k: v(t) if callable(v) else v for k, v in kw.items()})
        return [Face(**a)]
    return f


class Cafe(unittest.TestCase):
    def test_alone(self):
        self.assertEqual(run(lambda t: []), [])

    def test_walks_past_in_profile(self):
        self.assertEqual(run(person(2, 5, x=lambda t: 200 + 350 * (t - 2), head_yaw=75)), [])

    def test_glance_while_passing(self):
        p = person(2, 5, x=lambda t: 200 + 350 * (t - 2), head_yaw=lambda t: 5 if 3 <= t < 3.8 else 70)
        self.assertEqual(run(p), [])

    def test_sits_behind_looking_elsewhere(self):
        self.assertEqual(run(person(1, 8, head_yaw=40)), [])

    def test_reads_own_phone(self):
        self.assertEqual(run(person(1, 8, head_pitch=-45)), [])

    def test_face_toward_us_but_eyes_away(self):
        self.assertEqual(run(person(1, 8, head_yaw=10, eye_yaw=28)), [])

    def test_stare_triggers_in_time_and_clears(self):
        on = run(person(2, 5))
        self.assertTrue(3.3 <= on[0] <= 3.9, on[:1])
        self.assertTrue(5.5 <= on[-1] <= 6.8, on[-1:])

    def test_head_turned_but_eyes_on_screen(self):
        self.assertTrue(run(person(2, 6, head_yaw=30, eye_yaw=-25)))

    def test_stare_with_missed_frames(self):
        base = person(2, 6)
        self.assertTrue(run(lambda t: base(t) if int(t * FPS) % 4 else []))

    def test_unreadable_face_does_not_trigger(self):
        self.assertEqual(run(person(1, 8, head_yaw=None)), [])

    def test_owner_leaves_and_stranger_looks(self):
        self.assertTrue(run(person(2, 8), owner=lambda t: me(t) if t < 4 else None))

    def test_owner_returns_without_mist(self):
        on = run(lambda t: [], 14, owner=lambda t: me(t) if t < 3 else (Face(820, 430, 240, 0, -8, who=0.8) if t > 7 else None))
        self.assertEqual(on, [])

    def test_bigger_face_does_not_become_owner(self):
        self.assertTrue(run(person(2, 7, w=300, x=1050)))

    def test_far_small_face_by_head_only(self):
        self.assertTrue(run(person(2, 6, w=60)))
        self.assertEqual(run(person(2, 6, w=60, head_yaw=30)), [])

    def test_jitter_near_limit_does_not_flicker(self):
        on = run(person(1, 8, head_yaw=lambda t: 19 + 5 * (-1) ** int(t * FPS)))
        gaps = [b - a for a, b in zip(on, on[1:]) if b - a > 1.5 / FPS]
        self.assertEqual(gaps, [])

    def test_ignored_spot(self):
        def scene(ignore, x):
            j, on = Judge(Settings(need_live=False)), False
            if ignore:
                j.ignore(Face(1443, 530, 163))
            for i in range(40):
                on |= j.update([me(i / FPS), Face(x, 531, 166, 4, 5, -2, -20, who=0.0)], i / FPS)
            return on
        self.assertTrue(scene(False, 1445))
        self.assertFalse(scene(True, 1445))
        self.assertTrue(scene(True, 1100))          # 別の場所の人には反応する

    def live_scene(self, blink):
        j, on = Judge(), []
        pts = np.random.default_rng(0).uniform(0, 130, (36, 2)).astype(np.float32)
        for i in range(12 * 8):
            t = i / 12
            f = Face(1000, 250, 130, 3, -5, who=0.05, blink=blink if i == 48 else 0.03, points=pts)
            if j.update([me(t), f], t):
                on.append(t)
        return on

    def test_photo_never_triggers(self):
        self.assertEqual(self.live_scene(0.03), [])

    def test_real_person_triggers_right_after_blink(self):
        on = self.live_scene(0.6)
        self.assertTrue(4.0 <= on[0] <= 4.3, on[:1])

    def test_owner_moves_leaves_and_leans_in(self):
        def owner(t):
            if 3 < t < 5:
                return None
            x, w = (300, 170) if t < 3 else (1100, 420)
            return Face(x, 430, w, 0, -8, who=random.uniform(0.36, 0.8))
        self.assertEqual(run(lambda t: [], 9, owner=owner), [])

    def test_stranger_takes_the_seat(self):
        on = run(lambda t: [], 8, owner=lambda t: Face(640, 420, 260, 0, -8, who=0.8 if t < 3 else 0.05))
        self.assertTrue(on and on[0] > 3)

    def test_unsure_face(self):
        blur = lambda t: [Face(1000, 250, 50, 3, -6, who=0.2)]
        self.assertEqual(run(blur, owner=None), [])     # 本人が遠くにいるだけかもしれない
        self.assertTrue(run(blur))                      # 本人は別に映っている

    def test_small_face_uses_eyes_only_outward(self):
        s = Settings()
        self.assertTrue(is_looking(Face(0, 0, 70, 5, -5, eye_yaw=-30), s))       # 粗い目の値で、見ている人を外さない
        self.assertFalse(is_looking(Face(0, 0, 70, 12, -5, eye_yaw=14), s))      # 頭も目も同じ外側なら、よそ見
        self.assertFalse(is_looking(Face(0, 0, 40, 18, -5), s))

    def test_looks_away_after_long_stare(self):
        """長く見た人がよそ見に変わったら3秒以内に晴れ、ときどき1コマだけ見えても、つき直さない。"""
        def scene(t):
            n = round(t * FPS)
            return person(0, 40, head_yaw=2 if t < 20 or n % 8 == 0 else 33)(t)
        on = run(scene, 35)
        self.assertTrue(on and on[-1] < 23, on[-1:])

    def test_head_far_aside_with_vague_eyes(self):
        self.assertEqual(run(person(1, 20, head_yaw=-32, eye_yaw=lambda t: 9 + 4 * (int(t * 3) % 2))), [])


class Hard(unittest.TestCase):
    """実物に近い条件: 照合は同じ人に0.3秒おき、写真を無視する設定のまま、毎秒4〜12コマ。"""
    def play(self, scene, seconds, fps=12, judge=None, **kw):
        random.seed(2)
        noise = np.random.default_rng(2)
        shape = noise.uniform(-0.5, 0.5, (36, 2))
        j, on, asked = judge or Judge(Settings(**kw)), [], {}
        for i in range(int(seconds * fps)):
            t = i / fps
            faces = scene(t)
            for f in faces:
                spot = round(f.x / 200)
                if t - asked.get(spot, -9) < 0.299:
                    f.who = None
                else:
                    asked[spot] = t
                f.points = (shape * f.w + (f.x, f.y) + noise.normal(0, 0.3, (36, 2))).astype(np.float32)
            if j.update(faces, t):
                on.append(t)
        return on

    @staticmethod
    def other(t, sway=0.0, blink_at=(), **kw):
        x = 1000 + sway * kw.get("w", 130) * float(np.sin(t * 0.8))
        shut = any(b <= t < b + 0.3 for b in blink_at)
        return Face(**{**dict(x=x, y=250, w=130, head_yaw=random.uniform(-3, 3), head_pitch=-6, who=0.05, blink=0.7 if shut else 0.03), **kw})

    def test_far_or_glasses_person_who_never_blinks(self):
        for w in (70, 130):
            on = self.play(lambda t: [me(t), self.other(t, 0.08, w=w)], 25)
            self.assertTrue(on and on[0] < 12, (w, on[:1]))

    def test_things_on_the_wall(self):
        self.assertEqual(self.play(lambda t: [me(t), self.other(t)], 60), [])
        nudge = lambda t: [me(t), self.other(t, x=1000 if t < 20 else 1060)]      # PCを一度動かした
        self.assertEqual(self.play(nudge, 60), [])
        noisy = lambda t: [me(t), self.other(t, x=1000 + random.gauss(0, 3), w=130 + random.gauss(0, 3))]
        self.assertEqual(self.play(noisy, 60), [])

    def test_owner_leaves_while_unclear_stranger_keeps_looking(self):
        for kw in (dict(w=55), dict(who=0.30), dict(head_yaw=42, eye_yaw=-30)):
            on = self.play(lambda t: ([me(t)] if t < 10 else []) + [self.other(t, **kw)], 30, need_live=False)
            self.assertGreater(on[-1], 29, kw)

    def test_owner_alone_in_bad_light_is_not_a_stranger(self):
        dip = lambda t: [Face(640, 420, 260, 2, -8, who=0.20 if 5 <= t < 6 else 0.8)]
        self.assertEqual(self.play(dip, 12, need_live=False), [])
        self.assertEqual(self.play(lambda t: [Face(640, 420, 260, 2, -8, who=0.30)], 12, need_live=False), [])

    def test_side_screen(self):
        side = lambda yaw: self.play(lambda t: [me(t), self.other(t, head_yaw=yaw)], 6, need_live=False, left=15.0)
        self.assertTrue(side(30))            # 左の画面をのぞく人は、映像の右(プラス)を向く
        self.assertFalse(side(-30))
        self.assertFalse(self.play(lambda t: [me(t), self.other(t, head_yaw=30)], 6, need_live=False))

    def test_across_the_table_on_own_laptop(self):
        for kw in (dict(head_pitch=-14, eye_pitch=-8), dict(head_pitch=-23, eye_pitch=-10, w=90)):
            self.assertEqual(self.play(lambda t: [me(t), self.other(t, **kw)], 20, need_live=False), [], kw)

    def test_peeks_again_and_again(self):
        self.assertTrue(self.play(lambda t: [me(t), self.other(t, head_yaw=3 if t % 1.6 < 1 else 45)], 15, need_live=False))
        self.assertEqual(self.play(lambda t: [me(t), self.other(t, head_yaw=3 if t % 4 < 1 else 45)], 60, need_live=False), [])

    def test_slow_pc_still_sees_a_blink(self):
        for fps in (4, 6, 12):
            on = self.play(lambda t: [me(t), self.other(t, blink_at=(3, 5))], 10, fps)
            self.assertTrue(on and on[0] < 6, (fps, on[:1]))

    def test_lost_for_a_second(self):
        on = self.play(lambda t: [me(t)] + ([] if 8 <= t < 9.2 else [self.other(t, blink_at=(3, 13))]), 20)
        self.assertGreater(on[-1], 19)

    def test_poster_behind_a_person_who_left(self):
        def scene(t):
            if t < 5:
                return [me(t), self.other(t, blink_at=(2,), head_yaw=60, x=1040)]
            return [me(t), self.other(t)]
        self.assertEqual(self.play(scene, 40), [])

    def test_ignored_place(self):
        j = Judge(Settings(need_live=False))
        j.ignore(Face(1000, 250, 130))
        self.assertEqual(self.play(lambda t: [me(t), self.other(t)], 20, judge=j), [])
        self.assertTrue(j.ignored)
        j = Judge(Settings(need_live=False))
        j.ignore(Face(640, 420, 260))         # 自分の場所を無視しても、ほかの人は見張る
        self.assertTrue(self.play(lambda t: [me(t), self.other(t, w=55)], 10, judge=j))
        j = Judge(Settings(need_live=False))
        j.ignore(Face(1000, 250, 130))
        on = self.play(lambda t: [me(t)] + ([self.other(t)] if t > 65 else []), 72, judge=j)
        self.assertTrue(on and not j.ignored)      # 席があいて1分たったら、次に座った人は見張る

    def test_shaking_pc_does_not_bring_a_poster_to_life(self):
        def lap(measured):
            def scene(t):
                k = 12 * float(np.sin(t * 1.2)) + 7 * float(np.sin(t * 2.0))
                fs = [me(t), self.other(t, y=250 + k)]
                for f in fs:
                    f.drift = (0.0, k) if measured else None
                return fs
            return scene
        self.assertEqual(self.play(lap(True), 60), [])
        self.assertEqual(self.play(lap(False), 60), [])      # 揺れを測れないときは、体の揺れを証拠にしない

    def test_poster_nearer_than_the_wall(self):
        """PCが横に動くと、手前のポスターは壁より大きくずれる。差し引いた残りを、人の揺れとみない。"""
        for near in (1.5, 2.7):
            def scene(t):
                k = 6 * float(np.sin(t))
                f = self.other(t, x=1000 + near * k)
                f.drift = (k, 0.0)
                return [me(t), f]
            self.assertEqual(self.play(scene, 60), [], near)

    def covered(self, sway=0.0, blink=None, eye=False, hidden=False, seconds=40):
        """平らな顔に、2〜10秒だけ立体のような形の狂い(eye なら目の向きの狂い)が出る。sway は、生きた人の小さな揺れ(顔の幅との比)。
        hidden なら、初めから10秒まで狂ったまま。"""
        from live import Liveness
        rng, out, L = np.random.default_rng(7), [], Liveness()
        base = np.random.default_rng(5).normal(size=(36, 2)) * [22, 28]
        bent = base + np.random.default_rng(8).normal(size=(36, 2)) * 9
        for n in range(seconds * 8):
            t = n / 8
            k = (0.5 - 0.5 * np.cos((t - 2) * 1.6)) if 2 <= t < 10 else 0.0
            k = max(k, 0.25) if hidden and t < 10 else k
            p = base if eye else base * (1 - k) + bent * k
            p = p + [500 + sway * 130 * np.sin(t * 0.9), 400 + sway * 90 * np.sin(t * 1.3)] + rng.normal(size=(36, 2)) * 0.6
            shut = blink and t > 5 and t % blink < 0.12
            L.add(t, Face(500, 400, 130, 0.0 if eye else 18 * k, 0.0, 15.0 if eye and 4 <= t < 10 else 0.0, 0.0, blink=0.7 if shut else 0.05, points=p.astype(np.float32)), True)
            out.append(L.proof)
        return out

    def test_photo_loses_a_wrong_proof(self):
        """写真の前に頭が重なって付いた印は、頭がどけば消える。形が戻ったときも、初めから隠れていたときも、目の動きのときも。"""
        for kw, name in (({}, "立体感"), (dict(hidden=True), "立体感"), (dict(eye=True), "目の動き")):
            got = self.covered(**kw)
            self.assertIn(name, got[:80], kw)
            self.assertFalse(any(got[20 * 8:]), kw)

    def test_living_person_keeps_the_proof(self):
        self.assertTrue(all(self.covered(sway=0.04, eye=True, seconds=120)[14 * 8:]))        # 少し揺れている人。立体感は、寸分たがわず同じ形に戻る作り物では写真と区別できないので、目の動きで見る
        self.assertTrue(all(self.covered(blink=6, seconds=120)[14 * 8:]))          # 動かないが、まばたきする人
        got = self.covered(blink=25, seconds=120)
        self.assertFalse(all(got[14 * 8:]))
        self.assertEqual(got[101 * 8], "まばたき")                                       # 取り消したあとも、まばたきで認める

    def test_shake_is_measured_from_the_picture(self):
        import cv2
        from steady import Steady, drift
        rng = np.random.default_rng(3)
        wall = cv2.GaussianBlur(rng.normal(0, 1, (640, 1060)).astype(np.float32), (0, 0), 5)
        wall = np.clip(128 + 40 * wall / wall.std(), 0, 255)
        def run(back, k, part=None, turn=0.0):
            st, out = Steady(), None
            for i in range(20):
                im = back[50:590, 50:1010].copy()
                spin = cv2.getRotationMatrix2D((530, 320), turn * i / 19, 1)
                spin[:, 2] += (-50, -50 + k * i / 19)
                here = cv2.warpAffine(wall, spin, (960, 540))
                im[:, :part] = here[:, :part]
                out = st.move(cv2.cvtColor(np.clip(im + rng.normal(0, 3, im.shape), 0, 255).astype(np.uint8), cv2.COLOR_GRAY2BGR))
            return out
        self.assertAlmostEqual(drift(run(wall, 14), 480, 270)[1], 14, delta=1)
        for turn in (0.3, -0.5, 3):                 # 傾き。端ほど大きくずれる
            way = run(wall, 0, None, turn)
            for x, y in ((90, 80), (870, 460), (480, 270)):
                m = cv2.getRotationMatrix2D((480, 270), turn, 1)
                dx, dy = drift(way, *(m @ (x, y, 1)))
                self.assertLess(np.hypot(*(m @ (x, y, 1) - (x + dx, y + dy))), 1.2, (turn, x, y))
        self.assertIsNone(run(np.full_like(wall, 150), 14, 300))      # 無地の壁で、窓の外だけが動く

    def test_base_picture_holds_no_faces(self):
        """揺れを測る基準に持つ、縮めた絵。見つけた顔の所は塗りつぶし、取り替えるときと手放すときは、0で上書きする。"""
        from steady import Steady
        rng, st = np.random.default_rng(4), Steady()
        a, b = (rng.integers(60, 200, (540, 960, 3), np.uint8) for _ in "ab")
        st.move(a, [(400, 200, 120, 150)])               # 縮めると、左200〜260、上100〜175
        first = st.key
        self.assertFalse(first[100:175, 200:260].any())
        self.assertTrue(first[:60].all() and first[:, :150].all())
        st.move(b)                                       # まるでちがう絵。基準を取り替える
        self.assertIsNot(st.key, first)
        self.assertFalse(first.any())
        second = st.key
        self.assertTrue(second.all())
        st.drop()
        self.assertFalse(second.any())
        self.assertIsNone(st.key)

    def test_wrong_button_remembers_the_person(self):
        rng = np.random.default_rng(5)
        a, b = rng.normal(size=512), rng.normal(size=512)
        def person(base, x):
            return lambda t: self.other(t, x=x(t), feature=(base + rng.normal(size=512) * 0.5).astype(np.float32))
        j = Judge(Settings(need_live=False))
        still, walk = person(a, lambda t: 1000), person(a, lambda t: 1000 + 60 * t)
        self.assertTrue(self.play(lambda t: [me(t), still(t)], 4, judge=j))
        j.ignore(j.tracks[-1].face)
        j.mist = False
        later = lambda scene: (lambda t: scene(t + 4))
        run = lambda scene, sec, t0: [t for t in (i / 12 + t0 for i in range(int(sec * 12))) if j.update(scene(t), t)]
        self.assertEqual(run(lambda t: [me(t), person(a, lambda u: 1000 + 25 * (u - 4))(t)], 20, 4), [])      # 押された人が席を動く
        self.assertEqual(run(lambda t: [me(t)], 70, 24), [])
        back = [t for t in run(lambda t: [me(t), person(a, lambda u: 1300)(t)], 20, 94)]
        self.assertLess(len(back) / 12, 1.0)                                                                   # 1分たって戻っても同じ人
        run(lambda t: [me(t)], 3, 114)
        self.assertTrue(run(lambda t: [me(t), person(b, lambda u: 1000)(t)], 8, 117))                          # 同じ席に別の人

    def test_waits_from_when_they_start_looking(self):
        """よそ見で映っていた人が見始めたら、そこから数えて待つ。"""
        for hold in (1.5, 4.0):
            on = self.play(lambda t: [me(t), self.other(t, head_yaw=60 if t < 5 else 0)], 14, judge=Judge(Settings(need_live=False, hold=hold)))
            self.assertTrue(on)
            self.assertGreaterEqual(on[0], 5 + hold - 0.1)
            self.assertLess(on[0], 5 + hold + 0.5)

    def test_history_does_not_grow(self):
        j = Judge(Settings())
        for i in range(12 * 600):
            j.update([me(i / 12)], i / 12)
        self.assertLess(len(j.tracks[0].looks), 200)

    def test_blanket_whose_place_jumps(self):
        hops = [random.Random(4).gauss(0, 8) for _ in range(70)]
        self.assertEqual(self.play(lambda t: [me(t), self.other(t, x=1000 + hops[int(t)])], 60), [])
        self.assertEqual(self.play(lambda t: [me(t), self.other(t, x=1000 + random.gauss(0, 7))], 60, fps=5), [])

    def test_calm_on_the_frame_the_mist_clears(self):
        """晴れたコマで calm() を呼んでも、例外にならない。数値も渡さない。"""
        j, seen, mist = Judge(Settings(need_live=False)), [], []
        for i in range(200):
            t = i / 10
            f = self.other(t, head_yaw=3 if t < 6 else 60)
            f.feature = np.ones(4)
            mist.append(j.update([me(t), f], t))
            for x in j.tracks:
                x.live.proof = x.live.proof or "まばたき"
            seen += j.calm(t)
        self.assertTrue(any(mist) and not mist[-1] and seen)
        self.assertTrue(all(f.feature is None for f in seen))

    def test_clears_soon_after_a_long_look(self):
        on = self.play(lambda t: [me(t), self.other(t, head_yaw=3 if t < 20 else 60)], 30, need_live=False)
        self.assertLess(on[-1], 22)

    def test_owner_jumps_or_dims_alone(self):
        jump = lambda t: [Face(640 if t < 5 else 1000, 420, 260, 2, -8, who=0.8 if t < 5 else 0.30)]
        self.assertEqual(self.play(jump, 30, need_live=False), [])
        dim = lambda t: [Face(640, 420, 260, 2, -8, who=0.05 if 5 <= t < 6.5 else 0.8)]
        self.assertEqual(self.play(dim, 15, need_live=False), [])

    def test_across_the_table_with_small_nods(self):
        nod = lambda t: [me(t), self.other(t, head_pitch=-24 + random.gauss(0, 3))]
        self.assertEqual(self.play(nod, 60, need_live=False), [])


class Turns(unittest.TestCase):
    """首を回す、体を寄せる、映像が空く。目鼻の真ん中は首の軸より前にあるので、首を回すだけで、顔の幅の0.3倍ほど横へ動く。"""
    def setUp(self):
        self.rng = np.random.default_rng(3)
        self.people = {k: self.rng.normal(size=512) for k in "ab"}
        self.shape = self.rng.uniform(-0.5, 0.5, (36, 2))
        self.asked = -9.0

    def other(self, t, who="a", x=1300, w=150, yaw=0.0, blink=()):
        """who は、顔の特徴の元。None なら、照合できない顔。照合は、本物と同じく0.3秒おき。"""
        f = Face(x, 300, w, yaw, -5, 0.0, 0.0, blink=0.7 if any(b <= t < b + 0.25 for b in blink) else 0.03)
        f.points = (self.shape * w + (x, 300) + self.rng.normal(0, 0.3, (36, 2))).astype(np.float32)
        if who and abs(yaw) <= 60 and t - self.asked >= 0.299:
            self.asked, f.who = t, 0.05
            f.feature = (self.people[who] + 0.5 * self.rng.normal(size=512)).astype(np.float32)
        return f

    def go(self, j, scene, end, fps, start=0.0):
        """もやがかかっていた時刻の一覧。"""
        self.asked = -9.0
        return [t for t in (start + i / fps for i in range(int((end - start) * fps))) if j.update(scene(t), t)]

    def test_owner_facing_a_side_screen_stays_the_owner(self):
        """本人が横の画面へ顔ごと向いても、「自分」のまま。横顔は、本人でも似た数値にならない。"""
        for fps, side in ((5, None), (8, None), (12, None), (5, 0.1), (12, 0.1)):
            for shift in (0.22, 0.29, -0.29):
                j, seen = Judge(Settings(need_live=False)), []
                def scene(t):
                    if t > 3:
                        seen.append(any(k.who == "me" for k in j.tracks))
                    away = t >= 5
                    return [Face(640 + shift * 260 * away, 420, 260, np.copysign(55, shift) if away else 2, -8, who=side if away else 0.8)]
                self.go(j, scene, 20, fps)
                self.assertTrue(all(seen), (fps, shift, side))

    def test_owner_lost_while_turning_quickly_stays_the_owner(self):
        """本人が横の画面へすばやく向くと、顔が流れて、1〜3コマ見つからないことがある。前を向くまで「自分」が消えたままにならない。戻るときも同じ。"""
        for fps, lost in ((5, 1), (5, 2), (8, 3), (12, 5)):
            for shift in (0.42, -0.42):
                j, seen = Judge(Settings(need_live=False)), []
                def scene(t):
                    away = 5 <= t < 12
                    if any(-0.01 < t - turn < lost / fps - 0.01 for turn in (5, 12)):
                        return []
                    if t > 3 and j.tracks and j.tracks[0].seen == j.at:
                        seen.append(any(k.who == "me" for k in j.tracks))
                    return [Face(640 + shift * 260 * away, 420, 260, np.copysign(55, shift) if away else 2, -8, who=None if away else 0.8)]
                self.go(j, scene, 20, fps)
                self.assertTrue(all(seen), (fps, lost, shift))

    def test_faces_to_be_sure_of_are_read_in_a_hurry(self):
        """照合は、同じ人が続くと3秒に1回に減る。だれなのか分からなくなった顔は、待たずに読んでもらう。"""
        def hurried(scene):
            j, out, self.asked = Judge(Settings(need_live=False)), [], -9.0
            for i in range(120):
                j.update([scene(i / 10)], i / 10)
                out.append(bool(j.wary(i / 10)))
            return out
        new = hurried(self.other)
        self.assertTrue(all(new[:12]))                   # 初めて見る顔
        self.assertFalse(any(new[25:]))                  # 同じ人が続いた
        moved = hurried(lambda t: self.other(t, x=1300 + 60 * (t >= 8)))
        self.assertTrue(moved[80])                       # 大きく動いた
        self.assertFalse(any(moved[90:]))
        turned = hurried(lambda t: Face(640, 420, 260, 2, -8, who=0.8) if t < 8 else Face(700, 420, 240, 55 if t < 8.3 else 0, -8))
        self.assertFalse(any(turned[25:80]))
        self.assertTrue(turned[84])                      # 本人の所に、横を向いた人が映り、前を向いた

    def test_owner_facing_a_side_screen_is_not_read_in_a_hurry(self):
        """横顔では、本人かどうかを確かめられない。横の画面を見ている間、照合を急がない。前を向いたら、急いで確かめる。細かく読むのは3コマに1回。"""
        for shift in (0.22, 0.28):
            j, hurry = Judge(Settings(need_live=False)), []
            for n in range(140):
                away, read = 40 <= n < 120, n % 3 == 0 or 40 <= n < 42 or 120 <= n < 122
                j.update([Face(640 + shift * 260 * away, 420, 260, (55 if away else 2) if read else None, -8, who=0.8 if read and n < 40 else None)], n / 10)
                hurry.append(bool(j.wary(n / 10)))
            self.assertFalse(any(hurry[25:120]), shift)
            self.assertTrue(all(hurry[121:]), shift)
        j, hurry = Judge(Settings(need_live=False)), []             # ゆっくり向いて、ゆっくり戻るときは、一度も急がない
        for n in range(200):
            turn, read = min(1.0, max(0.0, (n - 40) / 15)) - min(1.0, max(0.0, (n - 120) / 15)), n % 3 == 0 or 40 <= n < 56 or 120 <= n < 136
            j.update([Face(640 + 73 * turn, 420, 260, 2 + 53 * turn if read else None, -8, who=0.8 if read and turn < 0.3 else None)], n / 10)
            hurry.append(bool(j.wary(n / 10)))
        self.assertFalse(any(hurry[25:]))

    def test_face_shifted_against_its_turn_is_not_the_owner(self):
        """首を回すと、顔の真ん中は、向いたほうへずれる。逆へずれた顔は、本人の所に映った別の人。"""
        for fps in (5, 8, 12):
            for side in (1, -1):
                j, named = Judge(Settings(need_live=False)), []
                def scene(t):
                    if t > 5.05:
                        named.append(any(k.who == "me" and k.seen == j.at for k in j.tracks))
                    return [Face(640, 300, 260, 2, -8, who=0.8)] if t < 5 else [self.other(t, x=640 - side * 0.28 * 260, w=250, yaw=55 * side)]
                self.go(j, scene, 8, fps)
                self.assertFalse(any(named), (fps, side))

    def test_someone_in_the_owners_place_is_counted_from_the_start(self):
        """本人の所に、よく似た大きさで映った別の人。別の人と分かるまでの間も、見ていた時間に数える。本人が見ていた分は数えない。"""
        for fps in (5, 8, 12):
            for x in (640 + 0.35 * 260, 640 - 0.5 * 260):
                j = Judge(Settings(need_live=False))
                on = self.go(j, lambda t: [Face(640, 300, 260, 2, -8, who=0.8)] if t < 5 else [self.other(t, x=x, w=250)], 12, fps)
                self.assertTrue(on and 6.45 < on[0] < 6.9, (fps, x, on[:1]))

    def test_someone_turned_away_in_the_owners_very_place_is_noticed(self):
        """本人と同じ場所、同じ大きさで、横を向いて映った別の人。画面へ向いてから、3秒以内に反応する。"""
        for fps in (5, 8, 12):
            j = Judge(Settings(need_live=False))
            on = self.go(j, lambda t: [Face(640, 300, 260, 2, -8, who=0.8)] if t < 5 else [self.other(t, x=640, w=250, yaw=50 if t < 6 else 0)], 14, fps)
            self.assertTrue(on and on[0] < 9, (fps, on[:1]))

    def test_owner_lost_for_a_moment_while_turning_far_to_a_side_screen(self):
        """本人が横の画面へ大きく向く間、0.5秒ほど映らず、映り直しても顔の向きを読めない。「自分」のまま追う。別の人なら、読めた時に分かる。"""
        for fps in (5, 8, 12):
            j, who, n = Judge(Settings(need_live=False)), [], [0]
            def scene(t):
                n[0] += 1
                if 4 <= t < 4.5:
                    return []
                far = 4.5 <= t < 10
                return [Face(640 + 120 * far, 300, 260, None if far else 2, None if far else -8, who=0.8 if not far and n[0] % 4 == 0 else None)]
            for step in range(12 * fps):
                t = step / fps
                j.update(scene(t), t)
                who += [k.who for k in j.tracks if k.seen == t and t > 4.5]
            self.assertEqual(set(who), {"me"}, fps)

    def test_owner_leaning_while_facing_a_side_screen_is_not_doubted(self):
        """横の画面へ48度向いた本人が、向きを読まないコマの間に少し体をずらす。正面へ急に向いたと取り違えて、確かめ直さない。"""
        j = Judge(Settings(need_live=False))
        for step in range(80):
            t = step / 8
            side, lean = min(48, max(0, (t - 2) * 40)), t > 6
            read = step % 3 == 0 and not 6 < t < 6.3
            j.update([Face(640 + side / 2 + 62 * lean, 420, 260, 2 + side if read else None, -8 if read else None, who=0.8 if read and side < 10 else None)], t)
            self.assertEqual([(k.who, k.jump) for k in j.tracks], [("me" if t > 1 else j.tracks[0].who, None)], t)

    def test_owner_back_from_a_side_screen_with_a_hand_on_the_mouth(self):
        """横の画面からすばやく向き直った本人が、2秒ほど手で口元を隠している。似方が落ちただけで、別の人とみない。"""
        for fps in (5, 8, 12):
            j, n = Judge(Settings(need_live=False)), [0]
            def scene(t):
                n[0] += 1
                side, hand = 3 <= t < 8, 8 <= t < 10
                read = not side and n[0] % max(2, round(0.35 * fps)) == 0        # 照合は、0.3秒より短い間では来ない
                return [Face(640 + 30 * side, 420, 260, 55 if side else 2, -8, who=(0.18 if hand else 0.8) if read else None)]
            self.assertEqual(self.go(j, scene, 14, fps), [], fps)

    def test_someone_else_where_the_owner_sat_is_noticed(self):
        """本人を追い続ける決まりが、入れ替わった別の人には及ばない。"""
        for fps in (5, 8, 12):
            j = Judge(Settings(need_live=False))
            on = self.go(j, lambda t: [Face(640, 420, 260, 2 if t < 3 else 55, -8, who=0.8 if t < 3 else None)] if t < 5 else [self.other(t, x=700, w=240)], 14, fps)
            self.assertTrue(on and on[0] < 9, (fps, on[:1]))

    def test_far_person_who_moved_once_is_held_through_a_short_look_away(self):
        """遠くて照合できない人が一度動いたあとも、1秒そらして戻しただけでは晴れない。"""
        for fps in (8, 12):
            for hop in (0.35, 0.6):
                j = Judge(Settings(need_live=False))
                scene = lambda t: [me(t), self.other(t, None, 1300 + 55 * hop * (t >= 3), 55, 45 if t > 12 and (t - 12) % 5 >= 4 else 0)]
                on = self.go(j, scene, 32, fps)
                gaps = [round(a, 1) for a, b in zip(on, on[1:]) if b - a > 1.5 / fps]
                self.assertEqual(gaps, [], (fps, hop))

    def test_features_come_back_after_one_odd_reading(self):
        """1回だけ似ていない数値(前を通った手など)が出たあと、長く横を向いた人。向き直ったら、また特徴を覚える。"""
        j = Judge(Settings(need_live=False))
        odd = []
        def scene(t):
            f = self.other(t, yaw=55 if odd and t > odd[0] + 0.15 and t < 17 else 0)
            if t >= 5 and not odd and f.feature is not None:
                odd.append(t)
                f.feature = self.people["b"].astype(np.float32)
            elif abs(f.head_yaw) > 40:
                f.feature = f.who = None
            return [me(t), f]
        self.go(j, scene, 22, 10)
        t = next(t for t in j.tracks if t.who != "me")
        self.assertGreaterEqual(len(t.marks), 3)

    def test_ignored_place_survives_a_pause_of_the_camera(self):
        """場所だけの無視は、休みや登録し直しで映像が来なかった間には、終わらない。戻った最初のコマで見つからなくても。"""
        for missed in (False, True):
            j = Judge(Settings(need_live=False))
            j.ignore(Face(1300, 300, 55))
            scene = lambda t: [me(t), self.other(t, None, w=55)]
            self.assertEqual(self.go(j, scene, 5, 10), [])
            if missed:
                j.update([me(0)], 95.0)
            self.assertEqual(self.go(j, scene, 107, 10, 95.1), [], missed)

    def test_ignored_place_is_not_kept_long_after_a_pause(self):
        """無視した遠い相手が、スリープや休みの間にいなくなった。戻って5秒より後に、同じ所へ来た別の人は見張る。"""
        for pause in (70, 3600):
            j, back = Judge(Settings(need_live=False)), 5 + pause
            j.ignore(Face(1300, 300, 55))
            self.assertEqual(self.go(j, lambda t: [me(t), self.other(t, None, w=55)], 5, 10), [])
            self.assertEqual(self.go(j, lambda t: [me(t)], back + 6, 10, back), [])
            on = self.go(j, lambda t: [me(t), self.other(t, None, w=55)], back + 12, 10, back + 6)
            self.assertTrue(on and on[0] < back + 9, (pause, on[:1]))

    def test_ignored_place_ends_on_a_very_slow_pc_too(self):
        """1コマに1秒より長くかかるPCでも、席があいたままなら、場所だけの無視はやがて終わる。"""
        for step in (0.5, 1.2, 1.5, 3.0):
            j = Judge(Settings(need_live=False))
            j.ignore(Face(1300, 300, 55))
            for n in range(int(400 / step)):
                j.update([me(0)], n * step)
                if not j.ignored:
                    break
            self.assertFalse(j.ignored, step)
            self.assertGreater(n * step, 59, step)

    def test_nobody_inherits_the_owner_after_a_long_gap(self):
        """本人が去ったあと映像が長く空いた。戻ったとき同じ所にいる人を、本人かもしれないとは見ない。"""
        j = Judge(Settings(need_live=False))
        self.go(j, lambda t: [Face(640, 420, 260, 2, -8, who=0.8)] if t < 4 else [], 5, 10)
        self.assertTrue(j.gone)
        j.update([Face(642, 420, 255, 0, -5)], 60.0)
        self.assertFalse(j.tracks[-1].maybe)

    def test_proof_goes_back_only_to_the_same_person(self):
        """急に向き直った人は、別の人とみて数え直す。顔の特徴で同じ人と分かれば、本物の人だという証拠を返す。後ろのポスターには渡さない。"""
        for who in "ab":
            for fps in (5, 8):
                j = Judge(Settings())
                def scene(t):
                    turned = min(1.0, max(0.0, (t - 4) / 0.8))           # よそ見は、ゆっくり。向き直りは、1コマのうちに
                    if t < 8:
                        return [me(t), self.other(t, yaw=55 * turned, x=1300 + 38 * turned, blink=(2,))]
                    return [me(t), self.other(t, who, x=1300)]
                on = [t for t in self.go(j, scene, 30, fps) if t > 8.5]
                self.assertTrue(on and on[0] < 11 if who == "a" else not on, (who, fps, on[:1]))

    def test_proof_survives_a_glance(self):
        """こちらを1秒見て、また横を向いた人。次に急に向き直ったときも、本物の人だという証拠を返せる。"""
        for fps in (5, 12):
            j = Judge(Settings())
            def scene(t):
                turned = min(1.0, max(0.0, (t - 4) / 0.8)) * (not 8 <= t < 9 and t < 13.5)
                return [me(t), self.other(t, yaw=55 * turned, x=1300 + 38 * turned, blink=(2,))]
            on = [t for t in self.go(j, scene, 22, fps) if t > 13.5]
            self.assertTrue(on and on[0] < 16.5, (fps, on[:1]))

    def test_shortcut_ends_when_the_box_moves(self):
        """首を回し始めた人を、前に読んだ向きのままにしない。枠が動いたら、近道をやめて細かく読む。"""
        import vision
        for kind in ("mine", "calm"):
            r = vision.Reader.__new__(vision.Reader)
            r.heavy, r.sheets, r.used, r.dirty, r.named = 0, {}, None, False, []
            r.fresh()
            box, read = [900.0], []
            def find(frame):
                r.turn += 1
                return [(box[0], 300.0, 200.0, 248.0, 0.9)]
            def look(frame, x, y, w, h, score):
                read.append(r.turn)
                return Face(x + w / 2 + 8, y + h / 2, w, 0.0, 0.0), None
            r._find, r._face, r.steady = find, look, type("Still", (), {"move": lambda s, frame, boxes: None})()
            for n in range(24):
                f = r.read(None)[0]
                r.mine, r.calm = ((f.x, f.y, f.w), []) if kind == "mine" else (None, [f])
            self.assertLess(len(read), 14, kind)                     # 動かない間は、2〜3コマに1回
            for n in range(8):
                r.read(None)
                n = r.turn
                box[0] += 0.13 * 200 * (-1) ** n                     # どのコマで動いても、次に読む
                f = r.read(None)[0]
                r.mine, r.calm = ((f.x, f.y, f.w), []) if kind == "mine" else (None, [f])
                self.assertEqual(read[-1], r.turn, (kind, n))

    def bare(self):
        """部品を読み込まない、読み取りの作り物。"""
        import vision
        r = vision.Reader.__new__(vision.Reader)
        r.heavy, r.sheets, r.used, r.dirty, r.named = 0, {}, None, False, []
        r.fresh()
        return r

    def test_every_face_found_is_painted_out_of_the_kept_picture(self):
        """人が多いとき、細かく読むのは大きい8人まで。揺れを測る絵では、見つけた顔を全部塗りつぶす。"""
        from types import SimpleNamespace as Box
        r, sent = self.bare(), []
        faces = [Box(bounding_box=Box(origin_x=20 + 150 * n, origin_y=300, width=100 - n, height=100 - n), categories=[Box(score=0.9)]) for n in range(12)]
        r.finder = Box(detect=lambda image: Box(detections=faces if image.width == 1920 else []))
        r._face = lambda frame, x, y, w, h, score: (Face(x + w / 2, y + h / 2, w, 0.0, 0.0), None)
        r.steady = Box(move=lambda frame, boxes: sent.append(len(boxes)))
        self.assertEqual((len(r.read(np.zeros((1080, 1920, 3), np.uint8))), sent), (8, [12]))

    def test_dark_owner_stays_dark_between_readings(self):
        """本人の顔だけが暗すぎるとき。細かく読まないコマでも「暗い」のまま。コマごとに変わると、「暗くて見分けられません」が出ない。"""
        import vision
        r, got = self.bare(), []
        def find(frame):
            r.turn += 1
            return [(900.0, 300.0, 200.0, 248.0, 0.9)]
        five = np.float32(vision.PLACE) * 2 + (900, 300)
        r._find, r._face = find, lambda frame, x, y, w, h, score: (Face(x + w / 2, y + h / 2, w, 0.0, 0.0), five)
        for _ in range(9):
            f = r.read(np.full((1080, 1920, 3), 6, np.uint8))[0]
            r.mine = f.x, f.y, f.w
            got.append((f.dim, f.head_yaw is None))
        self.assertEqual({dim for dim, _ in got}, {True})
        self.assertEqual(sum(light for _, light in got), 5)          # 3コマに2回は、細かく読んでいない(初めのコマは別)

    def test_neighbour_is_not_read_instead(self):
        """切り出した四角には、すぐ横の人の顔も入る。部品がどの順に返しても、枠に合う顔を読む。横の人しか読めないときは、枠だけを返す。"""
        import vision
        from types import SimpleNamespace as Thing
        dots = self.rng.uniform(-0.5, 0.5, (478, 2))
        dots -= dots[vision.RIGID].mean(0)
        dots /= vision.SPREAD * np.sqrt((dots[vision.RIGID] ** 2).sum(1).mean())
        x, y, w, h = 900.0, 400.0, 200.0, 248.0
        def person(aside, size, yaw):
            """枠の真ん中から、枠の幅の aside 倍だけ横にいる、size 倍の大きさの顔。"""
            turn = np.eye(4)
            turn[:3, 2] = np.sin(np.radians(yaw)), 0, np.cos(np.radians(yaw))
            spots = (dots * size * w + (aside * w, 0)) / (2 * h) + 0.5
            return [Thing(x=a, y=b) for a, b in spots], turn, [Thing(category_name=n, score=0.0) for n in ("eyeBlinkLeft", "eyeBlinkRight")]
        r, own = self.bare(), person(0.03, 1.0, 10)
        for him in (person(0.75, 0.45, -50), person(-0.45, 0.4, -50), person(0.8, 1.1, -50)):
            for found in ((own,), (own, him), (him, own), (him,)):
                got = Thing(**dict(zip(("face_landmarks", "facial_transformation_matrixes", "face_blendshapes"), map(list, zip(*found)))))
                r.marker = Thing(detect=lambda _: got)
                f, five = r._face(np.zeros((1080, 1920, 3), np.uint8), x, y, w, h)
                if found[0] is own or found[-1] is own:
                    self.assertAlmostEqual(f.head_yaw, 10, delta=0.1)
                    self.assertAlmostEqual(f.x, x + 0.53 * w, delta=1)
                    self.assertAlmostEqual(f.w, w, delta=1)
                    self.assertLess(abs(float(five[:, 0].mean()) - f.x), 0.4 * w)
        self.assertEqual((f.x, f.y, f.w, f.head_yaw, five), (x + w / 2, y + h / 2, w, None, None))        # 最後は、同じ大きさの人が、すぐ隣にいるだけ


class Register(unittest.TestCase):
    def setUp(self):
        self.rng = np.random.default_rng(0)
        self.base = self.rng.normal(size=512)

    def face(self, yaw=0, pitch=-8, base=None, w=300):
        v = (self.base if base is None else base) + self.rng.normal(size=512) * 0.5
        return Face(900, 500, w, yaw, pitch, feature=v.astype(np.float32))

    def test_full_flow_and_encrypted_save(self):
        e, poses = Enroll(), [(0, -8), (20, -8), (-20, -8), (0, -25)]
        for i, (y, p) in enumerate(poses):
            for n in range(6):
                text = e.add([self.face(y, p)])
        self.assertIsNone(text)
        self.assertEqual(len(e.features), 24)
        path = Path(tempfile.mkdtemp()) / "a.dat"
        me = Owner(e.features)
        me.save(path)
        self.assertNotIn(me.features.tobytes()[:16], path.read_bytes())
        back = Owner.load(path)
        self.assertGreater(back.match(self.face().feature), 0.35)
        self.assertLess(back.match(self.rng.normal(size=512)), 0.25)
        from owner import _dpapi
        path.write_bytes(_dpapi("CryptProtectData", np.ones((3, 128), np.float32).tobytes()))
        self.assertIsNone(Owner.load(path))      # 前の部品での登録は使わない
        path.write_bytes(b"broken")
        self.assertIsNone(Owner.load(path))

    def test_face_numbers_are_wiped_after_saving_and_loading(self):
        """顔の数値を暗号化する前と、戻したあとの控えを、0で上書きしてから手放す。"""
        import ctypes, owner
        path, me = Path(tempfile.mkdtemp()) / "a.dat", Owner([[1.0] + [0.0] * 511] * 4)
        free, real, seal, seen, left, given = ctypes.windll.kernel32.LocalFree, owner._dpapi, ctypes.windll.crypt32.CryptProtectData, [], [], []
        def protect(src, *rest):
            given.append(src._obj)
            return seal(src, *rest)
        def look(p):
            left.extend((ctypes.string_at(p, 64), ctypes.string_at(given[0].data, 64) if len(left) < 2 else b""))
            return free(p)
        def keep(name, raw):
            out = real(name, raw)
            seen.append(raw if name == "CryptProtectData" else out)
            return out
        ctypes.windll.kernel32.LocalFree, owner._dpapi, ctypes.windll.crypt32.CryptProtectData = look, keep, protect
        try:
            me.save(path)
            back = Owner.load(path)
        finally:
            ctypes.windll.kernel32.LocalFree, owner._dpapi, ctypes.windll.crypt32.CryptProtectData = free, real, seal
        self.assertEqual(back.features.tobytes(), me.features.tobytes())
        self.assertEqual([(len(b), any(b)) for b in seen], [(len(owner.KIND) + 4 * 2048, False)] * 2)
        self.assertEqual([any(b) for b in left], [False] * 4)

    def test_registration_with_added_or_broken_numbers_is_not_used(self):
        """登録で作る数(24)より多い物と、数でない物が混ざった物は、書き替えられた物として読まない。"""
        path = Path(tempfile.mkdtemp()) / "a.dat"
        for n, first, fine in ((24, 1.0, True), (25, 1.0, False), (24, float("nan"), False), (24, float("inf"), False)):
            me = Owner([[1.0] + [0.0] * 511] * n)
            me.features[0, 0] = first
            me.save(path)
            self.assertEqual(Owner.load(path) is not None, fine, (n, first))

    def test_someone_small_behind_is_fine(self):
        e = Enroll()
        e.add([self.face(), self.face(w=100)])
        self.assertEqual(e.got, 1)

    def test_refuses_two_people_or_a_swap(self):
        e = Enroll()
        self.assertIn("後ろの人も", e.add([self.face(), self.face(w=200)], 100))
        e.add([self.face()], 101)
        stranger = self.face(base=self.rng.normal(size=512))
        self.assertNotIn("別の人", e.add([stranger], 101.1))    # 1コマだけでは言わない
        self.assertIn("別の人", [e.add([stranger], 101.2 + n / 10) for n in range(6)][-1])
        self.assertFalse(e.stuck())
        self.assertIn("もう一度", [e.add([stranger], 102.5 + n / 2) for n in range(17)][-1])      # コマ数でなく、秒で数える
        self.assertTrue(e.stuck())
        self.assertEqual(len(e.features), 1)

    def test_doubt_is_kept_while_the_seat_is_empty(self):
        """別の人ではと疑ったあと、席が何秒あいても、少し似た別の人を、初めの人として採らない。初めの人が戻れば続く。"""
        me, far = (v / np.linalg.norm(v) for v in self.rng.normal(size=(2, 512)))
        far -= (far @ me) * me
        far /= np.linalg.norm(far)
        def face(like, yaw):
            return Face(900, 500, 300, yaw, -8, feature=(like * me + (1 - like * like) ** 0.5 * far).astype(np.float32))
        for away in (0.0, 1.0, 4.0, 60.0):
            e, t = Enroll(), 0.0
            for n in range(6):
                t += 0.3
                e.add([face(1.0, 0)], t)
            for n in range(5):
                t += 0.3
                e.add([face(0.1, 20)], t)
            self.assertIn(e.said, e.DOUBTS)
            for n in range(int(away * 10)):
                t += 0.1
                e.add([], t)
            for n in range(10):
                t += 0.3
                e.add([face(0.40, 20)], t)
            self.assertEqual((e.step, e.got), (1, 0), away)
            for n in range(6):
                t += 0.3
                e.add([face(0.6, 20)], t)
            self.assertEqual(e.step, 2, away)

    def test_someone_at_the_edge_of_the_angle_is_told_what_to_do(self):
        """向きが、合う所の境目で揺れていて、なかなか進まない人。進まないまま案内もない時間が、10秒を超えない。"""
        for seed in range(12):
            self.rng = np.random.default_rng(seed)
            e, last, got = Enroll(), 2.0, 0
            for n in range(6):
                e.add([self.face()], n * 0.3)
            for n in range(1, 300):
                f = self.face(10 + self.rng.normal(0, 1.5))
                f.feature = None if n % 10 else f.feature                    # 遅いPC。照合は1秒に1回
                said = e.add([f], 2 + n / 10)
                if "もう少し左へ" in said or e.step > 1:
                    break
                last, got = (2 + n / 10, e.got) if e.got != got else (last, got)
                self.assertLess(2 + n / 10 - last, 10, seed)

    def test_retry_appears_even_if_faces_drop_out(self):
        """初めの正面に家族などが映ったあと、本人が座った。ときどき顔が抜けても、10秒たつまでに「もう一度」が文と一緒に出る。"""
        for drop in (100, 10, 4):
            e, me = Enroll(), self.rng.normal(size=512)
            for n in range(130):
                text = e.add([] if n % drop == drop - 1 else [self.face(base=me if n > 2 else None)], n / 10)
                self.assertEqual("もう一度" in text, e.stuck(), (drop, n))
            self.assertTrue(e.stuck(), drop)
            self.assertNotIn("もう一度", [e.add([], 13 + n / 10) for n in range(8)][-1])      # いなくなったら、ボタンも消える
            self.assertFalse(e.stuck())
            for n in range(6):                           # 初めの人が戻れば、そのまま続く
                e.add([self.face()], 15 + n / 10)
            self.assertEqual(e.step, 1)

    def test_retry_appears_when_doubts_come_and_go(self):
        """初めの人と似ていて、途中で一度だけ同じ人に見える。2回目に疑ったら、文と一緒に「もう一度」を出す。1コマずつの読みちがいでは、文もボタンも出さない。"""
        other = self.rng.normal(size=512)
        e, first = Enroll(), None
        for n in range(60):
            text = e.add([self.face(base=None if n < 3 or n == 25 else other)], n / 10)
            first = first or e.stuck() and (n, text)
        self.assertGreater(first[0], 25)
        self.assertIn("同じ人が映って", first[1])
        e = Enroll()
        for n in range(60):
            odd = n > 5 and n % 4 == 0
            self.assertNotIn("人", e.add([self.face(15 if odd else 0, base=other if odd else None)], n / 10))
            self.assertFalse(e.stuck())

    def test_a_new_step_speaks_at_once(self):
        """段が進んだコマで、次の段の指示に替わる。右の番のあとは横を向いているので、先に正面へ戻してもらう。"""
        e, said = Enroll(), []
        for i, y in enumerate((0, 20, -20)):
            for n in range(6):
                said.append(e.add([self.face(y)], i + n / 10))
        self.assertEqual([said[n][:8] for n in (4, 5, 10, 11, 16, 17)], ["カメラを見てくだ", "顔を少し左へ向け", "顔を少し左へ向け", "顔を少し右へ向け", "顔を少し右へ向け", "顔を正面に戻して"])

    OFF = {"暗い": lambda s, e, t: e.trouble("暗くて顔を読み取れません", t), "いない": lambda s, e, t: e.add([], t),       # 顔を使えないコマ
           "小さい": lambda s, e, t: e.add(s.like(1, 18, -15, 120), t), "後ろの人": lambda s, e, t: e.add(s.like(1, 0) + s.like(1, 0, 0, 200), t)}

    def like(self, near, yaw, pitch=0.0, wide=300):
        """初めの人との似方が、ちょうど near の顔。"""
        a, b = np.eye(512, dtype=np.float32)[:2]
        return [Face(900, 300, wide, float(yaw), float(pitch), 0., 0., feature=near * a + (1 - near ** 2) ** 0.5 * b)]

    def test_after_a_doubt_the_first_person_must_be_clearly_back(self):
        """横を向いて似方が0.4に落ちても、同じ人なら進む。ただし、別の人かと疑ったあとは、0.4では戻ったと見ない。"""
        for doubt in (False, True):
            e = Enroll()
            for n in range(6):
                e.add(self.like(1, 0), n / 10)
            if doubt:
                e.add(self.like(0.3, 20), 0.6)
            text = [e.add(self.like(0.4, 20), 0.7 + n / 10) for n in range(8)][4]
            self.assertEqual(e.step, 1 if doubt else 2)
            self.assertEqual("同じ人か" in text, doubt)
            if doubt:                                    # 初めの人が戻れば、すぐ進む
                self.assertNotIn("同じ人か", e.add(self.like(1, 20), 1.6))
                self.assertEqual(e.got, 1)

    def test_a_doubt_is_forgotten_after_the_person_leaves(self):
        """別の人が映ったあと、使えない間が3秒より長く続いたら、疑った時間は初めから数える。2.5秒なら、続きから数える。使えない間は数えない。"""
        for name, lose in self.OFF.items():
            for away, first in ((4, 8.5), (2.5, 3.1)):
                e, back = Enroll(), 6 + away
                for n in range(6):
                    e.add(self.like(1, 0), n / 10)
                for n in range(50):
                    e.add(self.like(0, 20), 1 + n / 10)
                for n in range(int(away * 10)):
                    lose(self, e, 6 + n / 10)
                told = next(n / 10 for n in range(120) if "もう一度" in e.add(self.like(0, 20), back + n / 10))
                self.assertAlmostEqual(told, first, delta=0.3, msg=(name, away))

    def test_first_person_is_not_doubted_right_after_coming_back(self):
        """1コマの読みちがいのあと、使えない間が続いた。戻ったとき、顔を見比べる前に「別の人」と言わない。本当に別の人なら、見比べてから言う。"""
        for name, lose in self.OFF.items():
            for away, before in itertools.product((0.7, 2, 5, 12), (1, 2)):          # 離れる前に、似ていない顔が1回、または2回届いていた
                for near in (1, 0):
                    e, said = Enroll(), []
                    for n in range(6):
                        e.add(self.like(1, 0), n / 10)
                    for n in range(before):
                        e.add(self.like(0, 20), 0.6 - (before - 1 - n) / 20)
                    for n in range(1, int(away * 10)):
                        lose(self, e, 0.6 + n / 10)
                    for n in range(12):                  # 顔の数値は、3コマに1回だけ届く
                        f = self.like(near, 20)
                        if n % 3 < 2:
                            f[0].feature = None
                        said.append(e.add(f, 0.6 + away + n / 10))
                    doubts = [text in Enroll.DOUBTS for text in said]
                    self.assertFalse(any(doubts[:2]), (name, away, near, said))
                    if near:                             # 戻って初めの1コマだけの読みちがいでも、言わない
                        for n in range(int(away * 10)):
                            lose(self, e, 2 + away + n / 10)
                        self.assertNotIn(e.add(self.like(0, 20), 2 + 2 * away), Enroll.DOUBTS)
                    self.assertEqual(any(doubts), near == 0, (name, away, near, said))

    def test_doubt_is_told_through_short_dropouts(self):
        """別の人に替わったまま、顔がときどき抜ける。映り直すたびに、向きの文と「別の人」を行き来させない。"""
        for off in (6, 8, 20):
            e, t, said = Enroll(), 0.0, []
            for n in range(6):
                t += 0.1
                e.add(self.like(1, 0), t)
            for n in range(5 * (20 + off)):
                t += 0.1
                f = self.like(0, 20) if n % (20 + off) < 20 else []
                if f and n % (20 + off) % 3 < 2:             # 顔の数値は、3コマに1回だけ届く
                    f[0].feature = None
                said.append(e.add(f, t))
            first = next(i for i, s in enumerate(said) if s in Enroll.DOUBTS)
            self.assertNotIn(Enroll.STEPS[1][0], said[first:], off)

    def test_someone_who_keeps_dropping_out_is_told(self):
        """別の人が、0.7秒映っては、それより長く抜けるのをくり返す。数え直してばかりで、何も言わないままにしない。"""
        for fps in (8, 12):
            for off in (0.6, 0.8, 1.2):
                e, t, told, again = Enroll(), 0.0, None, None
                for _ in range(6):
                    t += 0.1
                    e.add(self.like(1, 0), t)
                for n in range(20 * fps):
                    t += 1 / fps
                    f = self.like(0, 20) if n / fps % (0.7 + off) < 0.7 else []
                    if f and n % 3:                      # 顔の数値は、3コマに1回だけ届く
                        f[0].feature = None
                    said = e.add(f, t)
                    told = told if told is not None or said not in Enroll.DOUBTS else n / fps
                    again = again if again is not None or not e.stuck() else n / fps
                self.assertTrue(told is not None and told < 6.5, (fps, off, told))
                self.assertTrue(again is not None and again < 10, (fps, off, again))

    def test_swap_is_told_on_a_very_slow_pc(self):
        """1コマに1秒前後かかるPC。別の人に替わったら、3コマ目までに伝える。向きの直し方も同じ。コマの間が長いことを、席を立ったと取り違えない。"""
        for step in (0.3, 0.6, 0.8, 1.0, 1.5, 3.2):
            for face, words in ((self.like(0, 20), Enroll.DOUBTS), (self.like(1, 50), ("向けすぎです。少し戻してください",))):
                e, t = Enroll(), step
                e.add([], t)                                 # 初めは、まだ映っていない
                for n in range(6):
                    t += step
                    e.add(self.like(1, 0), t)
                self.assertEqual(e.step, 1)
                for n in range(3):
                    t += step
                    said = e.add(face, t)
                self.assertIn(said, words, step)

    def test_one_odd_frame_after_a_gap_changes_nothing(self):
        """手が顔の前を通るなどして、戻った初めの1コマだけ読みちがえた。「別の人」とも「向けすぎ」とも言わない。続くなら、長くても1秒で言う。"""
        for name, lose in self.OFF.items():
            for fps in (12, 10, 5):
                for gap in (0.2, 0.3, 0.4, 0.5, 0.6, 0.8, 1.1):
                    for odd in (self.like(0, 20), self.like(1, 40)):
                        for once in (True, False):
                            e, t, said = Enroll(), 0.0, []
                            def go(seconds, act):
                                nonlocal t
                                for _ in range(max(1, round(seconds * fps))):
                                    t += 1 / fps
                                    act(t)
                            go(6 / fps, lambda t: e.add(self.like(1, 0), t))
                            go(0.8, lambda t: lose(self, e, t))              # 直す文が出て、消えたばかり。1.5秒は出し直さない
                            go(0.2, lambda t: e.add(self.like(1, 5), t))
                            go(gap, lambda t: lose(self, e, t))
                            self.assertEqual(e.said, Enroll.STEPS[1][0], (name, fps, gap))
                            said.append(e.add(odd, t + 1 / fps))
                            t += 1 / fps
                            go(1, lambda t: said.append(e.add(self.like(1, 5) if once else odd, t)))
                            self.assertEqual([s[:6] for s in said[:-1] if s != Enroll.STEPS[1][0]] if once else said[0], [] if once else Enroll.STEPS[1][0], (name, fps, gap, said))
                            if not once:
                                self.assertIn(said[-1], Enroll.DOUBTS + ("向けすぎです。少し戻してください",), (name, fps, gap))

    def test_words_change_even_if_every_other_frame_is_lost(self):
        """1コマおきに顔を使えないときも、遅いカメラでも、直す文は1.5秒ほどで出る。"""
        for fps, every in ((12, 2), (10, 2), (10, 3), (5, 2), (5, 1), (1.7, 1)):
            e = Enroll()
            for n in range(6):
                e.add(self.like(1, 0), n / 10)
            for n in range(1, round(2 * fps) + 1):
                e.add(self.like(1, 40) if n % every == 0 else [], 0.6 + n / fps)
            self.assertIn("向けすぎ", e.said, (fps, every))

    def test_waiting_counts_only_while_a_face_is_usable(self):
        """正面へ戻しても18度残る人が、下を向く番。使えないコマがくり返し挟まっても終わる。使えなかった間は、待った時間に数えない。"""
        for name, lose in self.OFF.items():
            for lit, gone, first, last in ((3, 0.6, 4, 6), (3, 10, 14, 15)):
                e, t, ends = Enroll(), 0.0, None
                for y, n in ((0, 6), (20, 6), (-20, 6)):
                    for _ in range(n):
                        t += 0.1
                        e.add(self.like(1, y), t)
                self.assertEqual(e.step, 3)
                for n in range(300):
                    t += 0.1
                    if n / 10 % (lit + gone) >= lit:
                        lose(self, e, t)
                    elif e.add(self.like(1, 18, -15), t) is None:
                        ends = n / 10
                        break
                self.assertTrue(ends and first < ends < last, (name, lit, gone, ends))

    def test_words_come_back_at_once_when_the_face_is_usable(self):
        """「近づいて」は、近づいたらすぐ消える。いつもの指示は、消してから1.5秒たっていなくても出せる。"""
        e = Enroll()
        for n in range(6):
            e.add(self.like(1, 0), n / 10)
        self.assertIn("近づいて", [e.add(self.like(1, 0, 0, 120), 1 + n / 10) for n in range(8)][-1])
        self.assertIn("向けすぎ", e.add(self.like(1, 45), 1.8))          # 向きがまだ合わなくても、残さない
        e = Enroll()
        for n in range(6):
            e.add(self.like(1, 0), n / 10)
        self.assertIn([e.add(self.like(0, 20), 0.6 + n / 10) for n in range(8)][-1], Enroll.DOUBTS)
        self.assertIn("近づいて", [e.add(self.like(0, 20, 0, 120), 1.4 + n / 10) for n in range(8)][-1])
        self.assertIn(e.add(self.like(0, 20), 2.2), Enroll.DOUBTS)       # 別の人のままなら、その文にすぐ戻る
        e = Enroll()
        for n in range(6):
            e.add(self.like(1, 0), n / 10)
        e.add(self.like(1, 5), 0.6)
        self.assertIn("向けすぎ", [e.add(self.like(1, 45), 0.7 + n / 10) for n in range(6)][-1])
        self.assertEqual([e.add(self.like(1, 5), 1.3 + n / 10) for n in range(6)][-1], Enroll.STEPS[1][0])


class Angles(unittest.TestCase):
    def test_near_person_may_look_lower(self):
        s = Settings(tall=30)
        self.assertTrue(is_looking(Face(0, 0, 340, 0, -20), s))       # すぐ後ろから見下ろす
        self.assertTrue(is_looking(Face(0, 0, 250, 0, -17), s))       # 80cmから、画面の下の端。読み取りは揺れる
        self.assertFalse(is_looking(Face(0, 0, 340, 0, -29), s))      # 手元のスマホ
        self.assertFalse(is_looking(Face(0, 0, 150, 0, -20), s))      # 離れた人は、いつもの角度のまま
        self.assertTrue(is_looking(Face(0, 0, 227, 0, -20), Settings(tall=30, wide=1280)))      # 映像が小さいカメラでも、距離は同じ

    def test_camera_sits_on_built_in_screen(self):
        import devices
        from PySide6.QtCore import QRect
        make = lambda k, main, inside: devices.Monitor(k, k, QRect(), QRect(), main, inside=inside)
        both = [make("内蔵", False, True), make("外", True, False)]
        self.assertEqual(devices.home(both, "Integrated Webcam").key, "内蔵")
        self.assertEqual(devices.home(both, "Logicool C920").key, "外")
        self.assertEqual(devices.home(both[1:], "Integrated Webcam").key, "外")
        self.assertEqual(devices.home(both, "USB Camera", "外").key, "外")              # 本人が選んだ画面
        self.assertEqual(devices.home(both, "USB Camera", "外した画面").key, "内蔵")
        self.assertEqual([devices.unsure(both, n) for n in ("USB Camera", "Integrated Webcam", "Logicool C920", "")], [True, False, False, False])
        self.assertFalse(devices.unsure(both[1:], "USB Camera"))


class GlanceAway(unittest.TestCase):
    def test_enroll_words_do_not_flicker_at_the_edge(self):
        """登録で、顔の向きが境目(35度)でゆれても、指示が細かく入れ替わらない。向けすぎが続けば、知らせる。"""
        import numpy as np
        e, now, v = Enroll(), 0.0, np.ones(512, np.float32)
        def go(yaws):
            nonlocal now
            said = []
            for yaw in yaws:
                now += 0.1
                said.append(e.add([Face(900, 300, 200, float(yaw), 0., 0., 0., feature=None if e.step else v.copy())], now))
            return said
        go([0] * 6)
        self.assertEqual(e.step, 1)
        self.assertIn("向けすぎ", go([45] * 7)[-1])
        self.assertNotIn("向けすぎ", go([20])[-1])                 # 合ったら、すぐ替える
        said = go([34, 36] * 20)
        self.assertLessEqual(sum(a != b for a, b in zip(said, said[1:])), 1)
        now += 2
        self.assertIn("向けすぎ", go([45] * 7)[-1])
        self.assertNotIn("向けすぎ", go([25] * 7)[-1])
        now += 2
        said = go(([45] * 6 + [30]) * 20)                          # 大きく行き来しても、消したばかりの文を出し直さない
        turned = [n for n in range(1, len(said)) if said[n] != said[n - 1]]
        self.assertGreater(len(turned), 5)
        self.assertGreater(min(b - a for a, b in zip(turned, turned[3:])), 15)

    def test_enroll_words_do_not_flicker_at_the_size_edge(self):
        """顔の幅が境目(150画素)でゆれても、後ろの人の大きさが境目でゆれても、文が細かく入れ替わらない。足りないコマは使わない。"""
        for faces in (lambda n: [Face(900, 300, 149 + n % 2 * 2, 0., 0., 0., 0.)],
                      lambda n: [Face(900, 300, 200, 0., 0., 0., 0.), Face(300, 300, 110 + n % 2 * 3, 0., 0., 0., 0.)],
                      lambda n: [Face(900, 300, 200, 0., 0., 0., 0.)] if n % 4 else []):
            e = Enroll()
            said = [e.add(faces(n), n / 10) for n in range(60)]
            self.assertLessEqual(sum(a != b for a, b in zip(said, said[1:])), 1)
        e = Enroll()
        said = [e.add([Face(900, 300, 160 if n < 5 else 140, 0., 0., 0., 0., feature=np.ones(512, np.float32))], n / 10) for n in range(20)]
        self.assertIn("近づいて", said[-1])
        self.assertEqual(e.got, 5)
        self.assertIn("顔を映して", [e.add([], 2 + n / 10) for n in range(7)][-1])
        e = Enroll()                                               # 文が合わないまま待っている間に、1コマ抜けただけでは言わない
        for n, yaw in enumerate([0.] * 6 + [45.] * 8 + [30.] + [45.] * 9):
            text = e.add([Face(900, 300, 200, yaw, 0., 0., 0., feature=np.ones(512, np.float32) if n < 6 else None)], n / 10)
        self.assertNotIn("向けすぎ", text)
        self.assertEqual(e.add([], (n + 1) / 10), text)

    def test_enroll_does_not_stall_when_the_front_was_off(self):
        """初めの正面がずれていて、正面へ戻しても16度残る人でも、下を向く番が終わる。25度ずれた顔では、終わらない。"""
        import numpy as np
        for yaw, done in ((16, True), (25, False)):
            e, now, ends = Enroll(), 0.0, False
            for y, p, n in ((0, 0, 6), (20, 0, 6), (-20, 0, 6), (yaw, -15, 100)):
                for _ in range(n):
                    now += 0.1
                    ends = ends or e.add([Face(900, 300, 200, float(y), float(p), 0., 0., feature=np.ones(512, np.float32))], now) is None
                    if ends:
                        break
            self.assertEqual(ends, done, yaw)

    def test_enroll_allows_a_wider_angle_only_after_a_wait(self):
        """下を向く番で、左右のずれを22度まで許すのは、4秒たってから。初めからは許さない。"""
        import numpy as np
        e, now = Enroll(), 0.0
        face = lambda y, p: [Face(900, 300, 200, float(y), float(p), 0., 0., feature=np.ones(512, np.float32))]
        for y, p, n in ((0, 0, 6), (20, 0, 6), (-20, 0, 6), (18, -15, 30)):
            for _ in range(n):
                now += 0.1
                e.add(face(y, p), now)
        self.assertEqual((e.step, e.got), (3, 0))
        for _ in range(12):
            now += 0.1
            e.add(face(18, -15), now)
        self.assertGreater(e.got, 0)

    def test_repeated_watcher_coming_back_during_the_wait(self):
        """見てはそらすのをくり返す人が、待っている間に目を戻して見続けたら、もやを晴らさない(コマの間はばらつく)。"""
        import numpy as np
        for hold in (0.5, 1.5, 3):
            for back in (2.5, 2.7, 2.9):
                for fps in (8, 10, 12):
                    for seed in range(4):
                        r, j, t = np.random.default_rng(seed), Judge(Settings(need_live=False, hold=hold)), 0.0
                        for look, long in [(1, hold * 2 + 4)] + [(0, 2.6), (1, hold * 2 + 1.5)] * 3 + [(0, back), (1, hold * 2 + 2)]:
                            end, last = t + long, long == hold * 2 + 2
                            while t < end:
                                m = j.update([Face(700, 700, 300, 0., 0., 0., 0., who=.8), Face(1300, 300, 120, 0. if look else 45., 0., 0., 0.)], t)
                                if last:
                                    self.assertTrue(m, (hold, back, fps, seed))
                                t += (1 + r.uniform(-0.1, 0.1)) / fps

    def test_uneven_frames_do_not_clear_while_watched(self):
        """見ている人が少し目をそらして戻したら、コマの間がばらついても、もやを晴らさない。見るのをやめたら晴れる。"""
        import numpy as np
        for hold, longest in ((0.5, 1.0), (1.5, 1.4), (3, 1.4)):
            for fps in (8, 11, 12.5):
                for seed in range(12):
                    r = np.random.default_rng(seed)
                    j = Judge(Settings(need_live=False, hold=hold))
                    away = r.uniform(0.2, longest)
                    a = hold * 2 + 4 + r.random()
                    b, t = a + away, 0.0
                    c = b + hold * 2 + 2
                    while t < c + 3:
                        look = t < a or b <= t < c
                        m = j.update([Face(700, 700, 300, 0., 0., 0., 0., who=.8), Face(1300, 300, 120, 0. if look else 45., 0., 0., 0.)], t)
                        if a <= t < c:
                            self.assertTrue(m, (hold, fps, seed, round(away, 2), round(t - b, 2)))
                        t += (1 + r.uniform(-0.1, 0.1)) / fps
                    self.assertFalse(m)


class MotionTest(unittest.TestCase):
    """Windowsの動きの効果を切っていても、頼んだ最後の形になる。もやが残らないための試験。"""
    def test_no_motion_still_reaches_the_end(self):
        from PySide6.QtWidgets import QApplication, QWidget
        import look
        self.app = QApplication.instance() or QApplication([])
        real, look.moves = look.moves, lambda: False
        try:
            seen = []
            def step(v):
                seen.append(v)
            look.glide(QWidget(), 1, 0, step, 180)
            self.assertEqual(seen, [0.0])
        finally:
            look.moves = real


class SafeTest(unittest.TestCase):
    """外から来る名前や、置かれた物を、うのみにしない。"""

    def test_marks_in_a_name_are_shown_as_they_are(self):
        """カメラやモニターの名前に書かれた記号を、文字の飾りや、読みに行く絵の場所として扱わない。"""
        from types import SimpleNamespace
        import app, mist
        from PySide6.QtCore import QRect, Qt
        from PySide6.QtWidgets import QApplication, QLabel
        self.app = QApplication.instance() or QApplication([])
        name = '<img src="//example.invalid/a.png">'
        self.assertEqual(app.label(name, "", False).textFormat(), Qt.PlainText)
        self.assertNotIn("<img", QLabel.text(app.label(name)))
        sign = mist.Sign(SimpleNamespace(name=name, area=QRect(0, 0, 800, 600)), True)
        found = [w for w in sign.findChildren(QLabel) if w.text() == name]
        self.assertEqual([w.textFormat() for w in found], [Qt.PlainText])

    def test_parts_outside_the_folder_are_not_loaded(self):
        """PATHのフォルダに置かれた物や、環境変数が指す別のQtの部品を読まない。絵(SVG)は、いつもどおり描ける。"""
        import shutil
        import subprocess
        import sys
        away = tempfile.mkdtemp()
        shutil.copy(Path(os.environ["SystemRoot"], "System32", "version.dll"), Path(away, "moya_outside.dll"))
        code = ("import ctypes, os, sys\n"
                "find = lambda: ctypes.WinDLL('moya_outside.dll', winmode=0)\n"
                "import app\n"
                "from PySide6.QtGui import QGuiApplication, QImage\n"
                "a = QGuiApplication(sys.argv)\n"
                "assert not QImage('art/check.svg').isNull(), 'svg'\n"
                "assert a.libraryPaths() and not [p for p in a.libraryPaths() if 'moya_away' in p], a.libraryPaths()\n"
                "try: find()\n"
                "except OSError: pass\n"
                "else: raise SystemExit('PATHの物を読んだ')")
        env = {**os.environ, "PATH": away + os.pathsep + os.environ["PATH"], "QT_PLUGIN_PATH": tempfile.mkdtemp(prefix="moya_away")}
        done = subprocess.run([sys.executable, "-B", "-X", "utf8", "-c", code], cwd=Path(__file__).parent, env=env, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(done.returncode, 0, done.stderr[-600:])


class PartsTest(unittest.TestCase):
    """本物の読み取りの部品と作り物のカメラで、止めたあとに何も残らないことを確かめる。"""
    @classmethod
    def setUpClass(cls):
        if not (Path(__file__).parent / "models" / "glintr100.onnx").exists():
            raise unittest.SkipTest("部品がない")

    def setUp(self):
        import threading
        import camera
        import vision
        from PySide6.QtWidgets import QApplication
        self.qt = QApplication.instance() or QApplication([])
        self.kit, self.open, self.parts, self.hung = camera, camera.open_camera, [], threading.Event()
        self.hang, self.stuck, rng, me = False, False, np.random.default_rng(1), self
        chip = rng.integers(0, 255, (112, 112, 3), np.uint8)
        class Reader(vision.Reader):
            def __init__(self):
                super().__init__()
                me.parts.append(self)
            def read(self, frame):
                faces = super().read(frame)
                self._name([(Face(500, 500, 200), chip)], __import__("time").monotonic())      # 毎コマ、同じ人を照合する
                return faces
        class Cam:
            def read(self):
                if me.hang:
                    me.stuck = True
                    me.hung.wait(20)
                return True, rng.integers(60, 200, (360, 640, 3), np.uint8)
            def release(self):
                pass
        self.real, vision.Reader, camera.open_camera = vision.Reader, Reader, lambda key: Cam()
        self.addCleanup(lambda: (setattr(vision, "Reader", self.real), setattr(camera, "open_camera", self.open), self.hung.set()))
        self.cam = camera.Camera()
        self.cam.frame.connect(lambda *_: self.cam.taken.set())

    def inside(self, part):
        """照合の部品の中に残っている数値。"""
        return part.namer.forward().ravel().copy()

    def until(self, what, seconds=15):
        import time
        end = time.monotonic() + seconds
        while not what() and time.monotonic() < end:
            self.qt.processEvents()
            time.sleep(0.02)
        self.assertTrue(what())

    def gone(self, part):
        with self.cam.lock:                              # 片付けが終わるのを待つ
            now = self.inside(part)
        part.namer.setInput(np.zeros((1, 3, 112, 112), np.float32))
        self.assertTrue(np.allclose(now, self.inside(part)))      # 空の絵の答えと同じ = だれの数値でもない
        self.assertEqual(part.named, [])

    def test_nothing_left_after_stop_and_rest(self):
        self.cam.start("x")
        self.until(lambda: self.parts and self.parts[-1].used)
        self.cam.idle = True                             # 休み
        self.until(lambda: len(self.parts) == 2)         # 戻るときに待たせないよう、休みの間に作っておく
        self.gone(self.parts[0])
        self.assertFalse(self.parts[1].dirty)
        self.cam.idle = False
        self.until(lambda: self.parts[-1].used)
        self.assertEqual(len(self.parts), 2)
        self.cam.stop()
        self.until(lambda: self.cam.reader is None, 2.5)      # 3秒後の予備の片付けより前に
        self.gone(self.parts[-1])

    def test_only_one_set_of_parts_is_held_while_resting(self):
        """休みに入るとき、前の部品を手放してから、次の部品を作る。両方持つと、メモリの山が2つ分になる。"""
        import vision
        import weakref
        made, left = [], []
        class Reader(self.real):
            def __init__(self):
                left.append(sum(r() is not None for r in made))
                super().__init__()
                made.append(weakref.ref(self))
        vision.Reader = Reader
        self.cam.start("x")
        self.until(lambda: made and self.cam.reader and self.cam.reader.dirty)
        self.cam.idle = True
        self.until(lambda: len(made) == 2)
        self.assertEqual(left, [0, 0])

    def test_nothing_left_when_the_camera_hangs(self):
        self.cam.start("x")
        self.until(lambda: self.parts and self.parts[-1].used)
        self.hang = True
        self.until(lambda: self.stuck)                   # 裏方は、もう映像を待ったまま戻らない
        self.cam.stop()
        self.assertEqual(self.parts[-1].named, [])       # 覚えた数値は、すぐ捨てる
        self.assertTrue(self.cam.works[-1].is_alive())
        self.until(lambda: self.cam.reader is None)
        self.gone(self.parts[-1])
        self.assertTrue(self.cam.works[-1].is_alive())

    def turns(self, faces, seconds=8.0, wary=False):
        """faces(t) の顔を毎秒8コマで照合に渡し、何番目の顔がいつ照合されたかを返す。"""
        part, rng, out = self.real(), np.random.default_rng(2), []
        chip = rng.integers(0, 255, (112, 112, 3), np.uint8)
        for n in range(int(seconds * 8)):
            fs = faces(n / 8)
            part.wary = [(f.x, f.y, f.w) for f in fs] if wary else []
            part._name([(f, chip) for f in fs], 100 + n / 8)
            out += [(n / 8, i) for i, f in enumerate(fs) if f.feature is not None]
        return out

    def test_two_people_side_by_side_are_both_read(self):
        got = self.turns(lambda t: [Face(500, 400, 160, 0.0), Face(612, 395, 145, 0.0)], 4)
        self.assertGreaterEqual(sum(i == 1 for _, i in got), 3)

    def test_walkers_do_not_take_every_turn(self):
        """毎コマ新顔になる歩く人がいても、座っている人を照合する。"""
        for yaw in (70.0, 20.0):
            got = self.turns(lambda t: [Face(100 + (t * 900) % 1700, 150, 130, yaw), Face(1300, 480, 120, 0.0)], 6)
            mine = [t for t, i in got if i == 1]
            self.assertLess(mine[0], 0.5, yaw)
            self.assertGreaterEqual(len(mine), 7, yaw)
            if yaw > 40:                             # 本人かどうかを決められない顔は、いつも後
                alone = self.turns(lambda t: [Face(1300, 480, 120, 0.0)], 6)
                self.assertEqual(mine, [t for t, _ in alone])

    def test_turning_to_the_screen_is_read_soon(self):
        for side, w in ((45.0, 130), (0.0, 50)):             # 横顔から正面へ、小さい顔から大きい顔へ
            got = self.turns(lambda t: [Face(500, 400, w if t < 6.1 else 65 if w == 50 else w, side if t < 6.1 else 0.0)])
            after = [t for t, _ in got if t >= 6.1]
            self.assertLess(after[0], 6.4)
            self.assertGreaterEqual(len([t for t in after if t < 7.6]), 3, (side, w))

    def test_doubtful_self_is_read_often(self):
        face = lambda t: [Face(500, 400, 200, 0.0)]
        self.assertLess(len(self.turns(face, 12)), 12)
        self.assertGreater(len(self.turns(face, 12, True)), 25)

    def test_last_person_is_wiped_after_leaving(self):
        import time
        import vision
        part = self.real()
        part._name([(Face(500, 500, 200), np.random.default_rng(2).integers(0, 255, (112, 112, 3), np.uint8))], time.monotonic())
        self.assertIsNotNone(part.used)
        part.used -= 6
        part.read(np.zeros((360, 640, 3), np.uint8))
        self.assertIsNone(part.used)

    def test_numbers_are_overwritten_after_use(self):
        """手放すだけでなく、0で上書きする。どちらが先に終わっても。"""
        from gaze import finish, Track, Spot
        for order in ((True, False), (False, True)):
            f = Face(500, 500, 200, feature=np.ones(512, np.float32))
            finish([f], order[0])
            self.assertTrue(f.feature.all())             # まだ使っている側がある
            finish([f], order[1])
            self.assertFalse(f.feature.any())
        part, rng = self.real(), np.random.default_rng(2)
        chip = rng.integers(0, 255, (112, 112, 3), np.uint8)
        part._name([(Face(500, 500, 200), chip)], 100.0)
        v = part.named[0][4]
        part._name([(Face(500, 500, 200), chip)], 101.0)      # 同じ人の、次の数値に替わる
        self.assertFalse(v.any())
        v = part.named[0][4]
        part.forget()
        self.assertFalse(v.any())
        t = Track(Face(500, 500, 200, 0.0, 0.0, feature=np.ones(512), who=0.1), 0.0)
        t.identify()
        v, s = t.marks[0], Spot(t.face, looks=[t.marks[0].copy()])
        w = s.looks[0]
        del t, s
        self.assertFalse(v.any() or w.any())

    def test_restart_waits_for_a_part_being_made(self):
        """休みの間の部品作りが5秒より長いPCで、止めて始め直しても、カメラの故障と言わない。"""
        import time
        said = []
        self.cam.failed.connect(lambda _, text: said.append(text))
        self.cam.start("x")
        self.until(lambda: self.parts and self.parts[-1].used)
        make = self.cam._make
        def late():
            if self.cam.reader is None:
                time.sleep(6.5)
            return make()
        self.cam._make = late
        self.cam.idle = True
        self.until(lambda: self.cam.works[-1].building)
        self.cam.stop()
        self.cam.idle = False
        self.cam.start("x")
        self.until(lambda: said or len(self.parts) > 1 and self.parts[-1].used, 45)
        self.assertEqual(said, [])

    def test_early_stop_does_not_drop_a_new_part(self):
        """準備が3秒より長いPCで、止めてすぐ始めても、使う前の部品を捨てない。"""
        self.cam.start("x")
        self.until(lambda: self.cam.reader)
        self.cam.stop()
        self.until(lambda: not self.cam.works[-1].is_alive())
        fresh = self.cam.reader = self.real()
        self.hang = True
        self.cam.start("x")
        self.until(lambda: self.stuck)
        self.cam.stop()
        import time
        end = time.monotonic() + 3.5
        self.until(lambda: time.monotonic() > end)
        self.assertIs(self.cam.reader, fresh)

    def test_frozen_picture_is_noticed(self):
        said, still = [], np.random.default_rng(3).integers(60, 200, (360, 640, 3), np.uint8)
        was, self.kit.FROZEN = self.kit.FROZEN, 1
        self.addCleanup(lambda: setattr(self.kit, "FROZEN", was))
        self.kit.open_camera = lambda key: type("Cam", (), {"read": lambda s: (True, still), "release": lambda s: None})()
        self.cam.failed.connect(lambda run, text: said.append(text))
        self.cam.start("x")
        self.until(lambda: said)
        self.assertIn("止まっています", said[0])

    def test_working_sheets_are_wiped_even_when_reading_fails(self):
        """色を直した映像と区画は使い回すが、読み終えるたびに0に戻す。途中で失敗しても。"""
        part, frame = self.real(), np.random.default_rng(4).integers(1, 255, (1080, 1920, 3), np.uint8)
        before = frame.copy()
        part.read(frame)
        self.assertTrue((frame == before).all())             # 元の映像は変えない
        self.assertGreaterEqual(len(part.sheets), 2)
        self.assertFalse(any(a.any() for a in part.sheets.values()))
        class Broken:
            def detect(self, _):
                raise RuntimeError("だめ")
            def close(self):
                pass
        part.finder.close()
        part.finder = Broken()
        with self.assertRaises(RuntimeError):
            part.read(frame)
        self.assertFalse(any(a.any() for a in part.sheets.values()))

    def test_same_numbers_with_one_or_two_threads(self):
        """遅いPCで糸の数を替えても、照合の答えは1桁も変わらない。3回続けて遅いときだけ替え、消したあとも元の数に戻る。"""
        import cv2
        import vision
        self.addCleanup(cv2.setNumThreads, cv2.getNumThreads())
        chip, got = np.random.default_rng(6).integers(0, 255, (112, 112, 3), np.uint8), []
        was = vision.HEAVY
        self.addCleanup(lambda: setattr(vision, "HEAVY", was))
        for limit, threads in ((1e9, 1), (0, 2)):
            cv2.setNumThreads(1)
            vision.HEAVY = limit
            part = self.real()
            for n in range(4):
                f = Face(500, 500, 200, 0.0)
                part._name([(f, chip)], 100.0 + n)
                got.append(f.feature.tobytes())
                self.assertEqual(cv2.getNumThreads(), threads if n >= 2 else 1)
            part.blank()
            self.assertEqual(cv2.getNumThreads(), threads)
        self.assertEqual(len(set(got)), 1)

    def test_stop_and_quit_while_preloading(self):
        """先に読んでいる途中で、始める、止める、始め直す、をしても固まらない。"""
        import time
        t = self.cam.preload()
        self.cam.start("x")
        self.cam.stop()
        self.cam.start("x")
        self.until(lambda: self.parts and self.parts[-1].used)
        self.cam.stop()
        begin = time.monotonic()
        for w in self.cam.works:
            w.join(5)
        t.join(5)
        self.assertLess(time.monotonic() - begin, 5)
        self.assertFalse(t.is_alive() or any(w.is_alive() for w in self.cam.works))

    def test_unused_parts_are_not_loaded(self):
        """グラフと録音の部品は読まず、代わりに置いた空の物も残さない。先に読むだけでは、通信する部品はまだ動かさない。"""
        import subprocess
        import sys
        code = ("import sys, app, camera; camera.Camera.preload().join()\n"
                "assert 'vision' in sys.modules and not [m for m in sys.modules if m.split('.')[0] in ('matplotlib', 'sounddevice')]\n"
                "import vision, os; assert os.environ['OPENBLAS_NUM_THREADS'] == '1'\n"
                "import ctypes; k = ctypes.windll.kernel32; k.GetModuleHandleW.restype = ctypes.c_void_p; assert not k.GetModuleHandleW('libmediapipe.dll')")
        env = {k: v for k, v in os.environ.items() if k != "OPENBLAS_NUM_THREADS"}
        done = subprocess.run([sys.executable, "-B", "-X", "utf8", "-c", code], cwd=Path(__file__).parent, env=env, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(done.returncode, 0, done.stderr[-600:])

    def test_long_frame_is_made_up(self):
        """照合で1コマが長くなっても、平均のコマ数は決めたとおり。いつも間に合わないPCでも、遅れをため込まない。"""
        from camera import following
        def run(works, pace=0.2):
            """各コマを始めた時刻。"""
            now, due, out = 0.0, 0.0, []
            for spent in works:
                out.append(now)
                now += spent
                due = following(due, pace, now)
                now = max(now, due)
            return out + [now]
        got = run([0.35] + [0.08] * 5)
        self.assertAlmostEqual(got[-1], 1.2)
        self.assertAlmostEqual(run([0.08] * 5)[-1], 1.0)
        late = np.diff(run([0.5] * 50 + [0.08] * 9))         # ずっと遅れたあと。急いで取り戻すのは1コマ分だけ
        self.assertLessEqual((late[50:] < 0.199).sum(), 3)
        self.assertAlmostEqual(late[-1], 0.2)

    def test_sending_is_blocked(self):
        import quiet
        import vision
        done, was = [], quiet.hush
        quiet.hush = lambda dll: (done.append(dll._name), was(dll))
        self.addCleanup(lambda: setattr(quiet, "hush", was))
        self.real()
        self.assertTrue(done and "mediapipe" in done[0])


class WindowTest(unittest.TestCase):
    """窓の部品を、本当に押してみる。読み上げソフトに渡る中身も確かめる。"""
    def test_erase_buttons_ask_and_erase(self):
        from PySide6.QtWidgets import QApplication, QPushButton
        import app
        import store
        self.app = QApplication.instance() or QApplication([])
        here = Path(tempfile.mkdtemp())
        asked, old = [], (app.SAVE, app.DATA, store.DATA, app.Window.ask, app.Owner.__dict__["load"], app.Window.look_around)
        app.SAVE, app.DATA, store.DATA = here / "me.dat", here, here
        app.Owner.load = classmethod(lambda c, p=None: None)
        real = app.QMessageBox.exec
        app.QMessageBox.exec = lambda box: asked.append(box.text())
        app.QMessageBox.clickedButton = lambda box: box.buttons()[0] if box.buttons()[0].text() == "消す" else box.buttons()[1]
        try:
            w = app.Window(600)
            app.SAVE.write_bytes(b"x")
            app.SAVE.with_suffix(".new").write_bytes(b"x")
            (here / "不具合.txt").write_text("a", encoding="utf-8")
            w.log.path.write_text("a", encoding="utf-8")
            for b in [b for b in w.options.findChildren(QPushButton) if b.text() == "消す"]:
                b.click()
            self.assertEqual(len(asked), 2)
            self.assertFalse(app.SAVE.exists())
            self.assertEqual(sorted(p.name for p in here.iterdir() if p.is_file()), [])      # 書きかけや不具合の記録も残さない
            w.tray.hide()
            w.clock.stop()
            w.scout.stop()
        finally:
            app.QMessageBox.exec = real
            del app.QMessageBox.clickedButton
            app.SAVE, app.DATA, store.DATA, app.Window.ask, app.Owner.load, app.Window.look_around = old

    def stage(self, count=2, **k):
        """読み上げに出した文を控える、作り物の窓。"""
        from 読み上げの点検 import Stage
        s = Stage(count, **k)
        self.addCleanup(s.close)
        return s

    @staticmethod
    def texts(s, since=0):
        return [h[2] for h in s.ear.heard[since:]]

    def test_buttons_stay_whole_when_a_camera_comes_during_a_failed_enrolment(self):
        """登録の失敗の画面で2台目をつなぐと、ボタンが1つ増える。下が切れない。"""
        import app
        from PySide6.QtWidgets import QScrollArea
        for high in (480, 600, 720):
            for why in ("BUSY", "NONE", "FULL"):
                s = self.stage(1, owner=False, high=high, cams=[] if why == "NONE" else [("a", "Integrated Webcam")])
                w = s.w
                w.start_enroll()
                w.on_prepared(w.camera.run_id)
                w.on_fail(w.camera.run_id, getattr(app, why))
                s.turn(6)
                bar = w.enrolling.findChildren(QScrollArea)[0].verticalScrollBar()
                self.assertEqual(bar.maximum(), 0)
                s.cams = [("a", "Integrated Webcam"), ("b", "USB Cam")]
                w.look_around(), w.refresh(), s.turn(8)
                self.assertFalse(w.swap.isHidden())
                self.assertEqual(bar.maximum(), 0, (high, why))
                self.doCleanups()

    def test_picture_is_refitted_when_the_window_is_widened(self):
        """登録の途中で窓を広げると、文の行が減る。空いた分だけ、映像を大きくし直す。"""
        s = self.stage(1, owner=False, high=480)
        w = s.w
        w.start_enroll()
        w.on_prepared(w.camera.run_id)
        w.resize(420, 480), s.turn(2)
        w.enroll_text.setText("カメラを見てください。" * 12)
        w.fit_enroll(), s.turn(2)
        narrow = w.enroll_view.height()
        w.resize(900, 480), s.turn(3)
        self.assertGreater(w.enroll_view.height(), narrow + 20)

    def test_words_are_whole_in_a_very_low_window(self):
        """とても低い窓。登録の指示が2行になっても、送らずに全部見える。映像のほうを小さくする。"""
        from PySide6.QtWidgets import QScrollArea
        for high in (310, 330, 350):
            s = self.stage(1, owner=False, high=high)
            w = s.w
            w.start_enroll()
            w.on_prepared(w.camera.run_id)
            w.resize(420, high), s.turn(4)
            for words in ("カメラを見てください", "顔がカメラのほうを向いていません。画面ではなく、カメラを見てください"):
                w.enroll_text.setText(words)
                w.fit_enroll(), s.turn(6)
                self.assertGreaterEqual(w.enroll_text.height(), w.enroll_text.heightForWidth(w.enroll_text.width()), (high, words[:12]))
                self.assertEqual(w.enrolling.findChildren(QScrollArea)[0].verticalScrollBar().maximum(), 0, (high, words[:12]))
            self.doCleanups()

    def test_open_list_is_not_rebuilt_under_the_pointer(self):
        """カメラの欄を開いている間に、つながっている物が替わった。押そうとした行に別のカメラが来ない。閉じたら、新しい一覧になる。"""
        a, b, c = ("a", "Integrated Webcam"), ("b", "USB Cam"), ("c", "Aux Cam")
        for after in ([c, a, b], [a, b, c], [a]):
            s = self.stage(1, cams=[a, b])
            w = s.w
            w.go(w.options), s.turn()
            rows = lambda: [w.cams.itemData(i) for i in range(w.cams.count())]
            w.cams.showPopup(), s.turn(6)
            self.assertTrue(w.cams.view().isVisible())
            s.cams = after
            w.look_around(), w.refresh(), s.turn(6)
            self.assertEqual(rows(), ["a", "b"])
            w.cams.hidePopup(), w.refresh(), s.turn()
            self.assertEqual(rows(), [k for k, _ in after])
            self.assertEqual(w.cams.isHidden(), len(after) < 2)
            self.doCleanups()
        s = self.stage(2)                                # 画面の欄でも同じ
        w, mons = s.w, list(s.mons)
        w.go(w.options), s.turn()
        w.spots.showPopup(), s.turn(6)
        s.mons = [mons[1], mons[0]]
        w.look_around(), w.refresh(), s.turn(6)
        self.assertEqual([w.spots.itemData(i) for i in range(3)], ["", "m", "r"])
        w.spots.hidePopup(), w.refresh(), s.turn()
        self.assertEqual([w.spots.itemData(i) for i in range(3)], ["", "r", "m"])

    def test_row_of_an_unplugged_camera_keeps_the_choice(self):
        """欄を開いている間に抜けたカメラの行を選んだ。選んだことは残り、名前も控えて、別の差し口に戻ったときに使える。"""
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        a, b = ("a", "Integrated Webcam"), ("b", "USB Cam")
        s = self.stage(1, cams=[a, b])
        w = s.w
        w.prefs.camera = "a"
        s.start(), s.see([s.face()], 2)
        w.go(w.options), w.look_around(), s.turn()
        asked, was = [], w.change_camera
        w.cams.setFocus(), w.cams.showPopup(), s.turn(6)
        s.cams = [a]
        w.look_around(), w.refresh(), s.turn(6)
        QTest.keyClick(w.cams.view(), Qt.Key_Down)
        QTest.keyClick(w.cams.view(), Qt.Key_Return)
        s.turn(6)
        self.assertEqual((w.prefs.camera, w.prefs.camera_name), ("b", "USB Cam"))
        s.cams = [a, ("b2", "USB Cam")]
        w.look_around(), s.turn()
        self.assertEqual(w.prefs.camera, "b2")

    def test_place_answer_belongs_to_the_camera_that_was_asked(self):
        """「カメラが付いている画面」の欄を開いている間に、使うカメラが替わった。答えは、聞いたときのカメラの物。"""
        s = self.stage(2, cams=[("a", "Integrated Webcam"), ("b", "USB Cam")])
        w = s.w
        w.prefs.camera = "b"
        w.go(w.options), w.look_around(), w.show_cameras(), s.turn()
        w.spots.showPopup(), s.turn(6)
        w.prefs.camera = "a"
        w.show_cameras()
        w.spots.setCurrentIndex(w.spots.findData("r"))
        self.assertEqual(w.prefs.spots, {"b": "r"})

    def test_settings_never_open_with_the_focus_on_something_gone(self):
        """設定で選んでいた欄が、閉じている間に消えた。また開いたとき、見えない物にキーが渡らない。"""
        a, b = ("a", "Integrated Webcam"), ("b", "USB Cam")
        for pick, mons in ((lambda w: w.cams, 1), (lambda w: w.spots, 2)):
            s = self.stage(mons, cams=[a, b])
            w = s.w
            w.gear.click(), s.turn()
            s.now += 2
            pick(w).setFocus(), s.turn()
            self.assertIs(w.focusWidget(), pick(w))
            w.home_button.click(), s.turn()
            s.cams, s.mons = [a], s.mons[:1]
            w.look_around(), w.refresh(), s.turn()
            s.now += 2
            w.gear.click(), s.turn()
            self.assertTrue(w.pages.currentWidget() is w.options and w.focusWidget().isVisibleTo(w))
            self.doCleanups()

    def test_list_under_the_fog_is_closed(self):
        """開いたままの一覧の上に、もやがかかった。残すと、「開ける」の1回目が、一覧を閉じるだけになる。"""
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QApplication, QPushButton
        s = self.stage(1)
        w = s.w
        s.start()
        s.see([s.face()], 2)
        w.go(w.options), s.turn()
        w.cams.showPopup(), s.turn(6)
        self.assertTrue(QApplication.activePopupWidget())
        s.see([s.face(), s.face(x=400, wide=150, who=1)], 4)
        self.assertTrue(w.mist.shown)
        self.assertIsNone(QApplication.activePopupWidget())
        s.now += 1
        QTest.mouseClick(next(b for b in w.mist.sheets[0].findChildren(QPushButton) if "開ける" in b.text()), Qt.LeftButton)
        s.turn()
        self.assertFalse(w.mist.shown)

    def test_fog_buttons_keep_their_width_when_stacked(self):
        """文字を大きくしたPCで、もやの帯のボタンが縦に並んだ。帯いっぱいに広げると、字が画面の真ん中に来る。"""
        import mist
        from PySide6.QtCore import QRect
        from PySide6.QtWidgets import QPushButton
        s = self.stage(1)
        for wide in (1920, 420):
            sheet = mist.Sheet(QRect(0, 0, wide, 600), s.w.mist, False, [1, 2])
            self.addCleanup(sheet.deleteLater)
            sheet.resize(wide, 600), sheet.layout().activate(), sheet.bar.layout().activate()
            a, b = sheet.bar.findChildren(QPushButton)
            self.assertEqual(a.y() < b.y(), wide == 420)
            self.assertEqual([x.width() for x in (a, b)], [x.sizeHint().width() for x in (a, b)], wide)

    def test_list_on_another_screen_is_closed_too(self):
        """もやはサブだけ、開いた一覧はメイン。ここでも、「開ける」の1回目で開く。"""
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QApplication, QPushButton
        s = self.stage(2)
        w = s.w
        s.start()
        s.see([s.face()], 2)
        w.go(w.options), s.turn()
        for box in (w.cams, w.spots):
            box.showPopup(), s.turn(6)
            self.assertTrue(QApplication.activePopupWidget())
            s.see([s.face(), s.face(x=400, wide=150, who=1)], 4)
            self.assertTrue(w.mist.shown)
            self.assertFalse(w.mist.sheets[0].geometry().intersects(w.geometry()))
            self.assertIsNone(QApplication.activePopupWidget())
            s.now += 1
            QTest.mouseClick(next(b for b in w.mist.sheets[0].findChildren(QPushButton) if "開ける" in b.text()), Qt.LeftButton)
            s.turn()
            self.assertFalse(w.mist.shown)
            s.see([s.face()], 20)

    def test_screens_a_few_pixels_apart_are_side_by_side(self):
        """拡大率から戻した画面の大きさは、数画素ずれる。ぴったり並んだ画面を、重なっていると見ない。"""
        from PySide6.QtCore import QRect
        import devices
        main = QRect(0, 0, 1921, 1080)
        for off in range(-4, 40, 4):
            self.assertEqual([devices.side_of(b, main) for b in (QRect(1920 + max(-2, off), 200, 1920, 1080), QRect(-1920 - max(-2, off), 0, 1921, 1080), QRect(300, 1080 + max(-2, off), 1920, 1080), QRect(0, -1080 - max(-2, off), 1920, 1081))], ["右", "左", "下", "上"], off)
        self.assertEqual(devices.side_of(QRect(100, 100, 1920, 1080), main), "")

    def test_serial_number_with_a_hash_is_not_a_twin(self):
        """製造番号に # が入る画面。同じ型の2台目の印と取り違えず、選んだとおりにかける。"""
        from dataclasses import replace
        import devices
        self.assertEqual([devices.base(k) for k in ("A|B|", "A|B|#2", "A|B|#12", "A|B|X#Y12", "A|B|S#123", "A|B|S#123#2")], ["A|B|", "A|B|", "A|B|", "A|B|X#Y12", "A|B|S#123", "A|B|S#123"])
        s = self.stage(3)
        w = s.w
        s.mons = [s.mons[0], replace(s.mons[1], key="DEL|U2720Q|#ABC1"), replace(s.mons[2], key="DEL|U2720Q|#XYZ2")]
        w.look_around()
        w.pick_monitor("m")
        w.pick_monitor("DEL|U2720Q|#XYZ2")
        self.assertEqual(w.hiding(), {"m", "DEL|U2720Q|#ABC1"})
        s.mons = [s.mons[0], s.mons[2]]                  # かけていたほうを抜いた。残ったのは、外した画面だと分かる
        w.look_around()
        self.assertEqual(w.hiding(), {"m"})

    def test_pictures_show_wherever_the_folder_is(self):
        """置き場所の名前に、& や ( や空白があっても、選択欄の印の絵が出る。"""
        import shutil
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QImage
        from PySide6.QtWidgets import QCheckBox, QWidget
        import look
        s, seen, art = self.stage(1), {}, look.ART
        self.addCleanup(lambda: setattr(look, "ART", art))
        for name in ("ふつう", "ソフト & ツール", "a (1)", "便利;ソフト{2}", "it's"):
            look.ART = Path(tempfile.mkdtemp()) / name / "art"
            shutil.copytree(art, look.ART)
            top = QWidget(objectName="window")
            box = QCheckBox("", top)
            box.setChecked(True)
            top.setStyleSheet(look.style())
            top.resize(60, 60), box.move(10, 10), box.adjustSize()
            shot = QImage(60, 60, QImage.Format_RGB32)
            shot.fill(Qt.white)
            top.render(shot)
            seen[name] = bytes(shot.constBits())
        self.assertGreater(len(set(seen["ふつう"])), 4)
        self.assertEqual([k for k, v in seen.items() if v != seen["ふつう"]], [])

    def test_camera_name_follows_the_camera_in_use(self):
        """選んだカメラがなくて別のカメラで見張っている間に、選んだ物がつながった。案内どおり止めて始め直すと、名前も替わる。止めている間は、次に使う物を出す。"""
        inner, outer = ("a", "Integrated Webcam"), ("b", "Logi C270")
        for chosen, before, after, names in (("b", [inner], [inner, outer], (inner, inner, outer, outer)), ("", [inner], [outer, inner], (inner, inner, outer, outer)), ("a", [inner], [outer, inner], (inner,) * 4)):
            s = self.stage(1, cams=before)
            w = s.w
            w.prefs.camera, w.prefs.camera_name = chosen, dict([inner, outer]).get(chosen, "")
            said = []
            def note():
                w.refresh()
                self.assertEqual(w.cam_name.text(), f"カメラ: {w.eye()[1]}")
                self.assertEqual((w.cams.currentText() if len(s.cams) > 1 else w.only_cam.text()), w.eye()[1])
                self.assertEqual(w.eye()[0], w.using if w.camera.running else w.eye()[0])
                said.append(w.eye())
            s.start(), note()
            s.cams = after
            w.look_around(), note()
            w.toggle(), note()
            s.start(), note()
            self.assertEqual(tuple(said), names, chosen)
            self.doCleanups()

    def test_camera_gone_from_the_list_is_still_named_until_it_is_replaced(self):
        """見張り中のカメラが一覧から消えても、開いている間は、その名前を出す。まだ使っていないカメラの名前を出さない。"""
        import app
        for rest in ([("b", "B")], []):
            s = self.stage(1, cams=[("a", "A")] + rest)
            w = s.w
            s.start()
            s.cams = rest
            w.look_around(), w.refresh()
            self.assertEqual((w.cam_name.text(), w.eye()), ("カメラ: A", ("a", "A")))
            self.assertEqual((w.cams.placeholderText(), w.cams.accessibleDescription()) if w.cams.currentIndex() < 0 and not w.cams.isHidden() else (w.only_cam.text(), w.only_cam.accessibleName()), ("A", "A"))
            w.on_fail(w.camera.run_id, app.BUSY)
            s.now += 4
            w.try_again(), w.refresh()
            self.assertEqual((w.cam_name.text(), w.cams.currentText() if len(rest) > 1 else w.only_cam.text()), ("カメラ: B", "B") if rest else ("カメラなし", "つながっていません"))
            self.doCleanups()
        w = self.stage(1, cams=[("@device:sw:o", "OBS Virtual Camera")]).w      # 仮想カメラだけ。選べば使える
        self.assertEqual((w.cams.isHidden(), w.cams.placeholderText(), w.cams.accessibleDescription()), (False, "選んでください", "選んでください"))

    def test_watch_angle_follows_the_place_of_the_next_camera(self):
        """止めている間にカメラが替わると、どちら側を広く見るかも、次に使うカメラの場所に合う。"""
        from dataclasses import replace
        s = self.stage(2, cams=[("a", "Integrated Webcam")])
        w = s.w
        s.mons = [s.mons[0], replace(s.mons[1], inside=True)]      # 外の画面がメインで、右の内蔵画面を隠す
        w.look_around()
        self.assertEqual((w.settings.right, "右" in w.yaw_text.text()), (0, False))
        s.cams = [("b", "Logi C270")] + s.cams
        w.look_around()
        self.assertGreater(w.settings.right, 0)
        self.assertIn("右の画面の側", w.yaw_text.text())

    def test_shown_camera_can_be_chosen_again(self):
        """選んだカメラがなく、別のカメラで見張っている。欄に出ている名前をあらためて選ぶと、それを選んだことになる。見張りは途切れない。"""
        s = self.stage(1, cams=[("a", "A"), ("b", "B")])
        w = s.w
        w.prefs.camera, w.prefs.camera_name = "c", "C"
        s.start()
        run = w.camera.run_id
        self.assertTrue(w.stray())
        w.cams.activated.emit(w.cams.currentIndex())
        self.assertEqual((w.prefs.camera, w.prefs.camera_name, w.stray(), w.camera.run_id), ("a", "A", False, run))
        w.cams.setCurrentIndex(1)
        w.cams.activated.emit(1)                         # 本物の欄は、替わったときも両方の合図を出す
        self.assertEqual((w.prefs.camera, w.camera.run_id - run, w.cam_name.text()), ("b", 1, "カメラ: B"))

    def test_nothing_on_screen_is_left_behind(self):
        """でたらめな操作のあと、窓の全部の文と欄、見る向きの範囲が、出し直しても替わらない。保存した設定とも同じ。古い物が残っていない。"""
        import json
        import random
        from dataclasses import asdict
        from PySide6.QtWidgets import QAbstractButton, QComboBox, QLabel, QWidget
        import app
        cams = [("a", "Integrated Webcam"), ("b", "Logi C270"), ("c", "Logi C270"), ("@device:sw:o", "OBS Virtual Camera")]
        def shot(w):
            seen = {}
            for n, x in enumerate(w.findChildren(QWidget)):
                if isinstance(x, QComboBox):
                    seen[n] = x.currentText(), x.currentData(), [x.itemText(i) for i in range(x.count())], x.accessibleDescription(), x.isHidden()
                elif isinstance(x, (QLabel, QAbstractButton)):
                    seen[n] = x.text(), x.accessibleName(), x.isHidden()
            return seen, w.tray.toolTip(), w.tray_toggle.text(), w.tray_rest.text()
        for seed in range(12):
            dice, did = random.Random(seed), []
            s = self.stage(2, cams=dice.sample(cams, dice.randint(1, 3)))
            w, mons = s.w, list(s.mons)
            for _ in range(14):
                act = dice.choice(("カメラ", "カメラ", "画面", "選ぶ", "場所", "途切れ", "幅", "映す", *("押す",) * 6))
                if act == "カメラ":
                    one = dice.choice(cams)
                    s.cams = [c for c in s.cams if c != one] if one in s.cams else dice.choice(([one] + s.cams, s.cams + [one]))
                    w.look_around()
                elif act == "画面":
                    s.mons = mons[:3 - len(s.mons)]
                    w.look_around()
                elif act in ("選ぶ", "場所"):
                    c = w.cams if act == "選ぶ" else w.spots
                    if c.count() > 1 and not c.isHidden():
                        c.setCurrentIndex(dice.randrange(c.count()))
                elif act == "途切れ" and w.camera.running:
                    w.on_fail(w.camera.run_id, app.BUSY)
                    s.now += 4
                    w.try_again()
                elif act == "幅":
                    w.resize(dice.choice((400, 560, 960)), dice.choice((360, 600, 900)))
                elif act == "映す" and w.camera.running:
                    w.on_prepared(w.camera.run_id)
                    s.see(lambda: [s.face()], 1)
                elif act == "押す":
                    b = dice.choice([b for b in w.findChildren(QAbstractButton) if b.isVisibleTo(w) and b.isEnabled() and b.text() not in ("終了", "消す", "Windowsのカメラの設定を開く")])
                    act = b.text() or b.accessibleName()
                    s.now += 1
                    b.click()
                did.append(act)
                if w.mist.shown:
                    continue
                w.refresh()
                s.turn(1)
                was = shot(w)
                rule = asdict(w.settings)
                w.apply(), w.show_monitors(), w.show_cameras(), w.show_unsaved(), w.refresh()
                self.assertEqual(shot(w), was, (seed, did))
                self.assertEqual(asdict(w.settings), rule, (seed, did))
                kept = s.here / "settings.json"
                self.assertEqual(json.loads(kept.read_text("utf-8")) if kept.exists() else asdict(app.Prefs()), asdict(w.prefs), (seed, did))
            self.doCleanups()

    def test_live_view_is_back_after_the_settings(self):
        """「映像を見る」を開いたまま設定へ行き、カメラを替えたり、通知領域から止めて始めたりした。戻ると映る。開いていない人では、映像を頼まない。"""
        for way in ("替える", "始め直す"):
            for seen in (True, False):
                s = self.stage(1)
                w = s.w
                s.start()
                s.see(lambda: [s.face()], 2)
                if seen:
                    w.see.click()
                w.go(w.options)
                self.assertEqual(w.see.isEnabledTo(w), True)
                if way == "替える":
                    w.cams.setCurrentIndex(1)
                    self.assertEqual(w.using, "b")
                else:
                    w.tray_toggle.trigger(), w.tray_toggle.trigger()
                w.on_prepared(w.camera.run_id)
                w.go(w.home)
                self.assertEqual((w.camera.want_image, w.view.isVisibleTo(w), w.see.text()), (seen, seen, "閉じる" if seen else "映像を見る"), way)
                s.see(lambda: [s.face()], 1)
                w.see.click()
                self.assertEqual((w.camera.want_image, w.view.isVisibleTo(w)), (not seen, not seen), way)
                self.doCleanups()

    def test_old_worry_is_not_shown_after_a_break(self):
        """自分が映らない間に、休み、もや、途切れ、真っ暗に入った。戻ったときに映っていれば、前の「自分が映っていません」を出さず、通知もしない。映っていなければ出す。"""
        import app
        for way in ("休み", "もや", "途切れ", "真っ暗"):
            for there in (True, False):
                s = self.stage(2)
                w = s.w
                s.start()
                s.see(lambda: [s.face()], 8)
                w.hide()
                s.see([], 6)
                self.assertEqual(w.shown_state, ("weak", "自分が映っていません"))
                after = lambda: [s.face()] if there else []
                if way == "休み":
                    w.toggle_rest()
                    s.see(after, 9)
                    w.toggle_rest()
                elif way == "もや":
                    s.see(lambda: [s.face(0, 400, 150, 1)], 9)
                    self.assertTrue(w.mist.shown)
                    after = lambda: [s.face()] * there + [s.face(60, 400, 150, 1)]
                elif way == "途切れ":
                    w.on_fail(w.camera.run_id, app.BUSY)
                    s.wait(4)
                    w.try_again()
                    w.on_prepared(w.camera.run_id)
                else:
                    s.see([], 9, "dark")
                back = []
                for _ in range(120):
                    s.see(after, 0.1)
                    back.append(w.shown_state)
                back = [b for b in back if b[0] in ("on", "weak", "check")]
                told = [h for _, h, _ in s.toasts if h == "自分が映っていません"]
                if there:
                    self.assertEqual(([b for b in back if b[0] == "weak"], back[-1][0], told), ([], "on", []), way)
                elif way == "もや":                        # もやの間も調べているので、確かめ直さず、すぐ出す。相手が映っているので、文はちがう
                    self.assertEqual(set(back), {("weak", "自分が見つかりません")})
                else:
                    self.assertEqual(back[-1], ("weak", "自分が映っていません"), way)
                    self.assertNotIn("on", [b[0] for b in back], way)
                self.doCleanups()

    def test_someone_back_in_the_seat_is_not_reported_missing(self):
        """席に戻った直後、画面の文が替わるまでの2秒に、「自分が映っていません」と通知しない。戻らなければ通知する。"""
        for back in (True, False):
            s = self.stage(1)
            s.start()
            s.see(lambda: [s.face()], 8)
            s.w.hide()
            s.see([], 13)
            self.assertEqual(s.w.shown_state[0], "weak")
            self.assertEqual(s.toasts, [])
            s.see(lambda: [s.face()] * back, 8)
            self.assertEqual([h for _, h, _ in s.toasts], [] if back else ["自分が映っていません"])
            self.doCleanups()

    def test_trial_lasts_three_seconds_every_time(self):
        """もやの試しを途中で止めて、すぐもう一度押しても、そこから3秒出る。"""
        from PySide6.QtTest import QTest
        s = self.stage(2)
        s.start()
        s.w.try_mist()
        QTest.qWait(60)
        s.w.halt()
        self.assertFalse(s.w.mist.shown)
        s.w.try_mist()
        self.assertGreater(s.w.over.remainingTime(), 2970)
        s.w.over.timeout.emit()
        self.assertFalse(s.w.mist.shown)

    def test_first_page_tells_what_is_left_now(self):
        """初めの画面の「前の登録」と「前の記録」は、開いたときではなく、いま残っているかで出す。"""
        import app
        s = self.stage(1, owner=False)
        w, shown = s.w, lambda: (w.again.isVisibleTo(w.welcome), w.left.isVisibleTo(w.welcome))
        self.assertEqual(shown(), (False, False))
        w.start_enroll()
        (s.here / "不具合.txt").write_text("a", encoding="utf-8")      # 登録の途中で、不具合の記録ができた
        w.cancel_enroll()
        self.assertEqual(shown(), (False, True))
        self.doCleanups()
        s = self.stage(1, owner=False, old=True)                       # 前の登録が、このPCでは読めない
        w = s.w
        self.assertEqual(shown(), (True, True))
        w.owner, w.ask = app.Owner([[1.0] + [0.0] * 511]), lambda *_: True       # 登録し直したが、保存できなかった。そのあとで消した
        w.go(w.home), w.forget()
        self.assertEqual(shown(), (False, True))

    def test_refused_press_is_not_an_unsaved_change(self):
        """最後の1台の絵を押しても、何も替わらない。保存できない間でも、「設定を保存できていません」と言わない。"""
        import store
        w = self.stage(2).w
        w.pick_monitor("m"), w.pick_monitor("m")
        def full(prefs):
            raise OSError(28, "空きがない")
        was, store.Prefs.save = store.Prefs.save, full
        try:
            w.pick_monitor("r")
            self.assertEqual((w.hiding(), bool(w.only), w.unkept), ({"r"}, True, False))
            w.pick_monitor("m")
            self.assertEqual((w.hiding(), bool(w.only), w.unkept), ({"m", "r"}, False, True))
        finally:
            store.Prefs.save = was

    def test_a_new_person_starts_at_their_own_place_on_the_plan(self):
        """上から見た図の点は、いなくなった人の場所から動き始めない。"""
        from gaze import Track
        w, keys = self.stage(1).w, set()
        for _ in range(50):
            w.judge.tracks = [Track(Face(900, 400, 200, 0.0), 0.0)]
            keys.add(w.places()[0][0])
        self.assertEqual(len(keys), 50)

    def test_reader_check_finds_faults(self):
        """読み上げの点検が、わざと入れたおかしい所を見つける。"""
        from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QVBoxLayout, QWidget
        from 読み上げの点検 import faults, tree
        self.app = QApplication.instance() or QApplication([])
        w = QWidget()
        w.setAccessibleName("試し")
        box = QVBoxLayout(w)
        one, two, text = QPushButton("押す"), QPushButton("別"), QLabel("文")
        for x in (one, two, text):
            box.addWidget(x)
        w.show()
        kinds = lambda: sorted({k for k, _ in faults(tree(w))})
        self.assertEqual(kinds(), [])
        one.setText("")
        self.assertEqual(kinds(), ["名前なし"])
        one.setText("別")
        self.assertEqual(kinds(), ["同じ名前が並ぶ"])
        one.setText("押す")
        one.setAccessibleName("ちがう言葉")
        self.assertEqual(kinds(), ["見えている文と名前が違う"])
        one.setAccessibleName("")
        text.setText("\u3000")
        self.assertEqual(kinds(), ["空の文が読まれる"])
        w.setAccessibleName("")
        text.setText("長い…")
        self.assertEqual(kinds(), ["名前なし", "略した文が読まれる"])
        w.hide()

    def test_reader_names_on_every_screen(self):
        """全部の画面で、読み上げに渡る名前と役目がそろっている。"""
        from 読み上げの点検 import Stage, faults, scenes, tree
        self.addCleanup(lambda: [s.close() for s in reversed(Stage.live[:])])
        seen, wrong = 0, []
        for name, top, _ in scenes(2):
            seen += 1
            wrong += [(name, kind, p["role"], p["name"]) for kind, p in faults(tree(top))]
        self.assertGreater(seen, 60)
        self.assertEqual(wrong, [])

    def test_reader_hears_the_fog_at_once(self):
        """「見られています」は、もやと同じコマで、焦点を動かさず、見られるたびに読む。窓をしまっていても出す。"""
        s = self.stage()
        s.start()
        s.see(lambda: [s.face()], 5)
        w, focus = s.w, s.w.focusWidget()
        for hidden in (False, True):
            w.setVisible(not hidden)
            n = len(s.ear.heard)
            while not w.mist.shown:
                s.see([s.face(), s.face(0, 400, 150, 1)], 0.1)
            shown = s.now
            s.see(lambda: [s.face(), s.face(0, 400, 150, 1)], 3)
            said = [h for h in s.ear.heard[n:] if h[2].startswith("見られています")]
            self.assertEqual([(round(h[0] - shown, 3), h[3], h[4]) for h in said], [(0.0, 1, "Sheet" if hidden else "Window")])
            self.assertEqual("Ctrl+Alt+O" in said[0][2], not hidden)          # キーは、初めの1回だけ
            self.assertIs(w.focusWidget(), focus)
            s.see(lambda: [s.face(), s.face(60, 400, 150, 1)], 5)
            self.assertTrue(self.texts(s)[-1].startswith("見張り中"))

    def news(self, dark, head):
        """明るさや本人の出入りがくり返しても、見張れなくなるたびに読む。最後に聞いたのが「見張り中」のままにならない。"""
        s = self.stage()
        s.w.clock.stop()                                 # 本物の時計の分は、作り物の時計で頼む
        s.start()
        s.see(lambda: [s.face()], 30)
        for turn in range(4):
            s.see(lambda: [s.face()], 14)
            s.see([], 7, dark)
            self.assertTrue(self.texts(s)[-1].startswith(head), (turn, self.texts(s)[-2:]))
            self.assertEqual(s.w.shown_state[1], head)

    def test_reader_never_ends_on_good_news_when_dark(self):
        self.news("dim", "暗くて見分けられません")

    def test_reader_never_ends_on_good_news_when_away(self):
        self.news("", "自分が映っていません")

    def hit(self, s, times=2):
        """焦点のあるボタンを、キーで続けて押す。"""
        from PySide6.QtCore import QEvent, Qt
        from PySide6.QtGui import QKeyEvent
        for _ in range(times):
            s.w.calm = 0.0                               # ゆっくり2回押した人のつもり。焦点の行き先だけで守れるか
            for kind in (QEvent.KeyPress, QEvent.KeyRelease):
                s.qt.sendEvent(s.w.focusWidget(), QKeyEvent(kind, Qt.Key_Space, Qt.NoModifier, " "))
            s.turn()

    def double(self, s, b):
        """同じ場所を、マウスで続けて2回押す。2回目は、そのとき一番上にある物に当たる。"""
        from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
        from PySide6.QtGui import QMouseEvent
        s.w.calm, spot = 0.0, b.mapTo(s.w, b.rect().center())
        for first, buttons in ((QEvent.MouseButtonPress, Qt.LeftButton), (QEvent.MouseButtonRelease, Qt.NoButton), (QEvent.MouseButtonDblClick, Qt.LeftButton), (QEvent.MouseButtonRelease, Qt.NoButton)):
            at = s.w.childAt(spot) or s.w
            here = QPointF(at.mapFrom(s.w, spot))
            s.qt.sendEvent(at, QMouseEvent(first, here, QPointF(s.w.mapToGlobal(spot)), Qt.LeftButton, buttons, Qt.NoModifier))
            s.turn()

    def test_double_click_does_not_hit_the_next_button(self):
        """画面が替わった直後の2回目の押しは、同じ場所に来た別のボタンに当たらない。"""
        s = self.stage(owner=False)
        s.w.start_enroll()
        s.turn()
        self.double(s, s.w.leave)
        self.assertFalse(s.w.camera.running)
        self.assertIs(s.w.pages.currentWidget(), s.w.welcome)
        s = self.stage()
        s.start()
        s.see(lambda: [s.face()], 12)
        s.w.start_enroll()
        s.turn()
        self.double(s, s.w.leave)
        self.assertTrue(s.w.watching)
        s.w.calm = 0.0
        self.double(s, s.w.main)                         # 「止める」は、2回押しても止まったまま
        self.assertFalse(s.w.camera.running)

    def test_quitting_new_register_twice_keeps_watching(self):
        """見張り中に登録し直しをやめたあと、キーをもう1回押しても、見張りは止まらない。"""
        s = self.stage()
        s.start()
        s.see(lambda: [s.face()], 12)
        s.w.start_enroll()
        s.w.activateWindow()
        s.turn()
        self.assertTrue(s.w.leave.hasFocus())
        self.hit(s)
        self.assertTrue(s.w.watching)
        self.assertFalse(s.w.view.isVisible())

    def test_erasing_the_log_is_told(self):
        """記録や前の登録を消したら、消えたことを読む。消せなかったら読まない。"""
        s = self.stage(owner=False)
        s.w.ask = lambda *a: True
        for work, text in ((s.w.clear_log, "記録を消しました"), (s.w.forget_old, "前の登録を消しました")):
            for done in (True, False):
                s.w.erase = lambda work, done=done: done
                n = len(s.ear.heard)
                work()
                s.turn()
                self.assertEqual(text in self.texts(s, n), done)

    def test_quitting_register_twice_does_not_start(self):
        """止まっているときに登録し直しをやめて、キーをもう1回押しても、見張りは始まらない。"""
        s = self.stage()
        s.w.start_enroll()
        s.w.activateWindow()
        s.turn()
        self.hit(s)
        self.assertFalse(s.w.camera.running)

    def test_pressing_twice_does_not_stop_watching(self):
        """押すと消えるボタンを、キーで続けて2回押しても、見張りは止まらず、カメラも替わらない。"""
        from PySide6.QtCore import QEvent, Qt
        from PySide6.QtGui import QKeyEvent
        s = self.stage(count=2)
        s.start()
        s.see(lambda: [s.face()], 12)
        s.see(lambda: [s.face(), s.face(x=400, who=1)], 6)
        s.see(lambda: [s.face()], 6)
        for b in (s.w.wrong_button, s.w.undo):
            self.assertTrue(b.isVisible(), b.text())
            s.w.signs.hide()
            s.w.activateWindow()
            b.setFocus()
            s.turn()
            self.assertTrue(b.hasFocus())
            self.hit(s, 1)
            self.assertFalse(b.isVisible())
            self.assertIs(s.w.focusWidget(), s.w.gear)
            self.hit(s, 1)                               # 2回目は、設定が開くだけ。周りの映像は出ない
            self.assertTrue(s.w.camera.running)
            self.assertFalse(s.w.view.isVisible())
            s.w.go(s.w.home)
        s.w.halt()
        s.w.start_enroll()
        s.w.enroll_failed("カメラを使えません", "ほかのソフトが使っています")
        s.turn()
        s.w.activateWindow()
        used = s.w.using
        self.assertIs(s.w.focusWidget(), s.w.retry)
        self.hit(s, 2)                                   # 2回目が来ても、登録をやめない
        self.assertIs(s.w.pages.currentWidget(), s.w.enrolling)
        self.assertTrue(s.w.camera.running)
        self.assertEqual(s.w.using, used)
        s.w.focusNextPrevChild(True)                     # Tabで、ボタンへ進める
        self.assertTrue(s.w.focusWidget() in (s.w.swap, s.w.leave))

    def test_retry_vanishing_under_the_finger_does_not_quit(self):
        """登録で、押そうとした「もう一度」が消えても、キーを押して登録をやめたことにならない。"""
        for lose, dark in ((lambda: [], ""), (lambda: [], "dim"), (lambda: [s.face(wide=120)], ""), (lambda: [s.face()], "")):
            s = self.stage()
            s.start()
            s.w.start_enroll()
            s.w.on_prepared(s.w.camera.run_id)
            s.w.activateWindow()
            s.see(lambda: [s.face()], 0.3)
            s.see(lambda: [s.face(who=1)], 10)
            self.assertTrue(s.w.retry.isVisible())
            s.w.retry.setFocus()
            s.see(lose, 1, dark)
            self.assertFalse(s.w.retry.isVisible())
            enroll = s.w.enroll
            self.hit(s, 2)
            self.assertIs(s.w.enroll, enroll)
            self.assertIs(s.w.pages.currentWidget(), s.w.enrolling)

    def test_register_words_always_fit(self):
        """登録の画面で、どの文が出ても、低い窓からはみ出さない。文が1行から2行になっても、映像の高さは変わらない。"""
        from PySide6.QtWidgets import QScrollArea
        from camera import BUSY, NONE
        from owner import Enroll
        long = [*Enroll.DOUBTS, "後ろの人も映っています。カメラに近づくか、向きを変えてください", "顔を正面に戻してから、少し下へ向けてください", "上を向いています。あごを引いて、少し下へ向けてください"]
        for high, watched in ((560, False), (560, True), (600, True)):
            s = self.stage(count=1, high=high)
            bar = s.w.enrolling.findChildren(QScrollArea)[0].verticalScrollBar()
            if watched:
                s.start()
            s.w.start_enroll()
            s.w.on_prepared(s.w.camera.run_id)
            s.see(lambda: [s.face(wide=120)], 1)
            tall = s.w.enroll_view.height()
            for text in ["カメラを見てください", *long]:
                s.w.enroll.said = None
                s.w.enroll.add = lambda faces, text=text: text
                s.see([], 0.1)
                self.assertEqual((s.w.enroll_text.text(), bar.maximum(), s.w.enroll_view.height()), (text, 0, tall), (high, watched))
            del s.w.enroll.add
            for dark in ("dark", "dim"):
                s.see([], 5, dark)
                self.assertEqual(bar.maximum(), 0, (high, watched, dark))
            for text in (BUSY, NONE):
                s.w.start_enroll()
                s.w.on_fail(s.w.camera.run_id, text)
                s.turn()
                self.assertTrue(s.w.enroll_view.failed)
                self.assertEqual(bar.maximum(), 0, (high, watched, text))

    def test_going_back_twice_does_not_stop_watching(self):
        """設定の「戻る」を続けて押しても、見張りは止まらない。止まっているときの「3秒かける」では、見張りが始まらない。"""
        s = self.stage(count=2)
        s.w.activateWindow()
        s.w.trial.setFocus()
        self.hit(s)
        self.assertFalse(s.w.camera.running)
        s.start()
        s.see(lambda: [s.face()], 12)
        s.w.go(s.w.options)
        s.w.activateWindow()
        s.w.home_button.setFocus()
        self.hit(s)
        self.assertTrue(s.w.camera.running)

    def test_quitting_register_twice_does_not_agree(self):
        """登録の「やめる」を続けて押しても、同意して登録を始めたことにならない。Tabで、ボタンへ進める。"""
        from PySide6.QtWidgets import QAbstractButton
        s = self.stage(owner=False)
        s.w.start_enroll()
        s.w.activateWindow()
        s.turn()
        self.assertTrue(s.w.leave.hasFocus())
        self.hit(s)
        self.assertFalse(s.w.camera.running)
        self.assertIs(s.w.pages.currentWidget(), s.w.welcome)
        s.w.focusNextPrevChild(True)
        self.assertIsInstance(s.w.focusWidget(), QAbstractButton)
        self.assertTrue(s.w.focusWidget().isVisible())

    def test_forgetting_face_does_not_agree_again(self):
        """登録した顔を消したあと、続けてキーを押しても、同意して登録を始めたことにならない。"""
        s = self.stage()
        s.w.go(s.w.options)
        s.w.activateWindow()
        s.w.go(s.w.welcome)                              # 顔を消したあとに通る所
        self.hit(s)
        self.assertFalse(s.w.camera.running)
        self.assertIs(s.w.pages.currentWidget(), s.w.welcome)

    def test_focus_stays_when_a_monitor_goes(self):
        """設定で画面の欄にいるとき、画面が減っても、焦点がなくならない。"""
        s = self.stage(count=3)
        s.w.go(s.w.options)
        keys = list(s.w.checks)
        s.w.checks[keys[1]].setFocus()
        del s.mons[2]
        s.w.look_around()
        s.turn()
        self.assertIs(s.w.focusWidget(), s.w.checks[keys[1]])
        del s.mons[1]
        s.w.look_around()
        s.turn()
        self.assertIs(s.w.focusWidget(), s.w.home_button)

    def test_reader_does_not_chatter_in_a_flickering_room(self):
        """明るい5秒と暗い2秒をくり返しても、しゃべり続けない。最後に聞く文は、悪いほうのまま。"""
        s = self.stage()
        s.w.clock.stop()
        s.start()
        s.see(lambda: [s.face()], 30)
        before = len(self.texts(s))
        for _ in range(17):                              # 約2分
            s.see(lambda: [s.face()], 5)
            s.see([], 2, "dim")
            self.assertFalse(self.texts(s)[-1].startswith("見張り中"))
        self.assertLess(len(self.texts(s)) - before, 16)

    def test_reader_hears_that_it_cannot_watch(self):
        """見張れなくなったら、窓に出すのと同時に、焦点を動かさず急ぎで読む。"""
        from camera import BUSY
        acts = {"カメラが真っ暗です": lambda s: s.see([], 1.9, "dark"), "映像が途切れています": lambda s: s.wait(2), "つなぎ直しています": lambda s: (s.w.on_fail(s.w.camera.run_id, BUSY), s.turn()),
                "見張りが止まりました": lambda s: (s.w.stopped(BUSY), s.turn()), "表示を更新できません": lambda s: (setattr(s.w, "weakness", lambda *a: 1 / 0), s.see(lambda: [s.face()], 0.6))}
        for head, act in acts.items():
            s = self.stage()
            s.start()
            s.see(lambda: [s.face()], 5)
            n, focus = len(s.ear.heard), s.w.focusWidget()
            act(s)
            said = [h for h in s.ear.heard[n:] if h[2].startswith(head)]
            self.assertEqual([h[3] for h in said], [1], head)
            self.assertNotIn("\n", said[0][2])
            self.assertIs(s.w.focusWidget(), focus)

    def test_reader_is_not_noisy(self):
        """状態が行き来しても、同じ文をくり返し読まない。悪いほうは待たせない。"""
        s = self.stage()
        s.start()
        s.see(lambda: [s.face()], 5)
        n, at = len(s.ear.heard), s.now
        while s.now - at < 120:
            s.see([s.face()], 0.1, "dark" if (s.now - at) % 8 < 3 else "")
        said = self.texts(s, n)
        self.assertTrue(said[0].startswith("カメラが真っ暗です"))
        self.assertLessEqual(len(said), 6)
        s.see(lambda: [s.face()], 30)                    # 落ち着いたら、いまの状態を伝える
        self.assertTrue(self.texts(s)[-1].startswith("見張り中"))
        n = len(s.ear.heard)
        s.w.change_camera("b")                           # 一瞬だけ止めてつなぎ直す。「止まっています」とは言わない
        s.turn()
        self.assertEqual([t.split("。")[0] for t in self.texts(s, n)], ["準備中"])

    def test_reader_hears_the_steps(self):
        """登録の指示は、替わるとすぐ読み、境目で行き来しても読み続けない。直し方も続けて読む。"""
        from camera import BUSY
        s = self.stage()
        s.start()
        s.see(lambda: [s.face()], 3)
        n = len(s.ear.heard)
        s.w.start_enroll()
        s.turn()
        self.assertEqual(self.texts(s, n), ["準備しています"])          # 見張りを止めたことより、登録の指示を先に
        s.w.on_prepared(s.w.camera.run_id)
        for i in range(100):
            s.see([s.face(60, wide=145 if i % 4 < 2 else 155)], 0.1)
        self.assertLessEqual(len(self.texts(s, n)), 9)
        s.see([], 1, "dark")
        self.assertIn("レンズのふた", self.texts(s)[-1])
        s.w.on_fail(s.w.camera.run_id, BUSY)
        s.turn()
        self.assertIn("接続を確かめて", self.texts(s)[-1])

    def test_reader_follows_the_keys(self):
        """キーだけで全部の部品に届き、絵とつまみは、替えた中身がそのまま読まれる。"""
        from PySide6.QtCore import QEvent, Qt
        from PySide6.QtGui import QKeyEvent
        from PySide6.QtWidgets import QWidget
        s = self.stage()
        w = s.w

        def press(to, key):
            for kind in (QEvent.KeyPress, QEvent.KeyRelease):
                s.qt.sendEvent(to, QKeyEvent(kind, key, Qt.NoModifier))
            w.signs.hide()
            w.activateWindow()
            s.turn()
        for page in (w.home, w.options):
            w.go(page)
            s.turn()
            all_, seen = {x for x in page.findChildren(QWidget) if x.isVisible() and x.isEnabled() and x.focusPolicy() & Qt.TabFocus}, []
            for _ in range(len(all_)):
                seen.append(w.focusWidget())
                press(w.focusWidget(), Qt.Key_Tab)
            self.assertEqual(set(seen), all_)
        w.go(w.home)
        w.map.setFocus()
        w.calm = 0.0                                     # 画面が替わってから、間をあけて押した
        n = len(s.ear.heard)
        for key in (Qt.Key_Right, Qt.Key_Left, Qt.Key_Space):
            press(w.map, key)
        self.assertEqual(self.texts(s, n), ["DELL U2720Q、もやをかける", "内蔵画面(メイン)、もやをかけない", "内蔵画面(メイン)、もやをかける"])
        press(w.map, Qt.Key_Space)
        press(w.map, Qt.Key_Right)
        press(w.map, Qt.Key_Space)                       # 最後の1台は外せない。そのわけを読む
        self.assertTrue(self.texts(s)[-1].startswith("少なくとも1台には"))
        w.go(w.options)
        w.hold.setFocus()
        n = len(s.ear.heard)
        press(w.hold, Qt.Key_Right)
        self.assertEqual(self.texts(s, n), ["早くて1.6秒"])


class LossTest(unittest.TestCase):
    def lost(self, gap, shift, need_live=False, back=0):
        """もやの間に見失い、少しずれて映り直す。その後の3秒で、もやが消えたコマの数。"""
        j = Judge(Settings(need_live=need_live))
        def face(x):
            return Face(x, 400, 150, head_yaw=back if x != 400 else 0.0, head_pitch=0.0, eye_yaw=0.0, eye_pitch=0.0, blink=0.05, who=0.0)
        t = 0.0
        for _ in range(60):
            t += 0.1
            j.update([face(400)], t)
            for k in j.tracks if need_live else []:
                k.live.proof = True
        self.assertTrue(j.mist)
        for _ in range(int(gap * 10)):
            t += 0.1
            j.update([], t)
        out = []
        for _ in range(200):
            t += 0.1
            out.append(j.update([face(400 + shift)], t))
        return out

    def swap_scene(self, second, fps=8, speed=900, need_live=True, base=None):
        """まばたきする人が去り、その後ろにあった顔(second の特徴)が見える。最後の10秒にもやが出ていたコマの数。"""
        rng = np.random.default_rng(2)
        a = rng.normal(size=512)
        b = a if second == "same" else rng.normal(size=512)
        def face(x, w, who, blink=0.05, n=0):
            v = (who + rng.normal(size=512) * 0.4).astype(np.float32) if n % 3 == 0 else None
            return Face(x, 400, w, 0.0, 0.0, 0.0, 0.0, blink, feature=v, who=0.0 if v is not None else None)
        j, out = Judge(Settings(need_live=need_live)), []
        for n in range(40 * fps):
            t = n / fps
            x = 500 - max(0, t - 8) * speed
            fs = [face(x, 150, a, 0.05, n)] if x > 0 else []
            if abs(x - 520) > 105:
                fs.append(face(520, 140, b, 0.05, n))
            for k in j.tracks:
                k.live.proof = k.live.proof or t < 7                  # 去った人は、本物だと確かめ済み
            out.append(j.update(fs, t))
        self.assertTrue(any(out[4 * fps:8 * fps]))
        return sum(out[-10 * fps:])

    def test_owner_mark_does_not_stay_on_someone_alike(self):
        """本人がかがむか席を外し、少し似た後ろの人へ「自分」の印が移った。8回続けて似ていなければ外す。1回でも似ていれば残す。"""
        from gaze import Track
        for likes, who in (([0.31] * 8, "unsure"), ([0.31] * 7 + [0.36] + [0.31] * 7, "me"), ([0.8] * 8, "me")):
            t = Track(Face(500, 400, 150, 0.0), 0.0, who="me")
            t.ids.extend([0.75] * 8)
            t.sure.extend([True] * 5)
            for like in likes:
                t.face = Face(500, 400, 150, 0.0, who=like)
                t.identify()
            self.assertEqual(t.who, who, likes)

    def test_brief_glances_do_not_hold_the_fog(self):
        """見続けたあと、0.25秒だけ見て1秒そらす人では、もやを残し続けない。"""
        for w in (50, 120):
            j, out = Judge(Settings(need_live=False)), []
            for n in range(60 * 8):
                look = n < 64 or n % 10 < 2
                out.append(j.update([Face(700, 700, 300, 0.0, 0.0, 0.0, 0.0, who=0.8), Face(1300, 300, w, 0.0 if look else 45.0, 0.0, 0.0, 0.0)], n / 8))
            self.assertTrue(out[60])
            self.assertLess(sum(out[20 * 8:]) / len(out[20 * 8:]), 0.3, w)

    def test_longer_hold_does_not_drop_the_fog(self):
        """もやが出た直後に「見られてから」を延ばしても、見られている間は晴らさない。"""
        for wait, gap in ((0, 0), (8, 0), (16, 0), (4, 7), (4, 10)):         # もやが出てから、延ばすまでのコマ / そのあと見失うコマ
            j, on = Judge(Settings(need_live=False)), None
            for n in range(24 * 8):          # 初めの4秒は、よそを見ている
                fs = [Face(700, 700, 300, 0.0, 0.0, 0.0, 0.0, who=0.8), Face(1300, 300, 120, 45.0 if n < 32 else 0.0, 0.0, 0.0, 0.0)]
                hid = on is not None and on + wait + 4 <= n < on + wait + 4 + gap
                m = j.update(fs[:1] if hid else fs, n / 8)
                on = n if on is None and m else on
                if on is not None and n == on + wait:
                    j.s.hold = 4.0
                self.assertTrue(on is None or m, (wait, n))
            self.assertIsNotNone(on)

    def test_wider_angle_reaches_near_people(self):
        """頭が20度横、目が4度こちら寄りの近い人。標準では見ていない扱い、35度に広げたら見ている扱い。"""
        f = Face(1300, 300, 150, 20.0, 0.0, -4.0, 0.0)
        self.assertFalse(is_looking(f, Settings()))
        self.assertTrue(is_looking(f, Settings(yaw=35.0)))

    def test_short_glance_away_keeps_the_fog(self):
        """見ている人が1.2秒だけ目をそらして戻っても、見られている間は晴らさない。見るのをやめたら晴れる。"""
        for w in (50, 120):              # 50は、特徴を読めない遠い顔
            j, rng, out = Judge(Settings(need_live=False)), np.random.default_rng(4), []
            v = rng.normal(size=512).astype(np.float32)
            for n in range(60 * 8):
                t = n / 8
                away = t > 50 or t > 10 and t % 6 < 1.2
                f = Face(1300, 300, w, 45.0 if away else 0.0, 0.0, 0.0, 0.0)
                if w >= 60 and n % 24 == 0:
                    f.who, f.feature = 0.0, v.copy()
                out.append(j.update([Face(700, 700, 300, 0.0, 0.0, 0.0, 0.0, who=0.8), f], t))
            self.assertTrue(all(out[5 * 8:50 * 8]), w)
            self.assertFalse(any(out[53 * 8:]), w)

    def peeks(self, look, away, turns, w=120, fps=8, then=(), tail=8):
        """look 秒見て away 秒そらすのを turns 回くり返し、そのあと tail 秒は then の顔が映る(then(秒, その人の顔))。(もやの列, かかった回数, 最後に見るのをやめたコマ)"""
        j, rng, out = Judge(Settings(need_live=False)), np.random.default_rng(4), []
        v = rng.normal(size=512).astype(np.float32)
        end = int(((look + away) * turns - away) * fps)
        for n in range(end + tail * fps):
            f = Face(1300, 300, w, 0.0 if n < end and n / fps % (look + away) < look else 45.0, 0.0, 0.0, 0.0)
            if w >= 60 and n % 3 == 0:
                f.who, f.feature = 0.0, v.copy()
            seen = [f] if n < end or then == "stays" else then(n / fps - end / fps, f) if callable(then) else []
            out.append(j.update([Face(700, 700, 300, 0.0, 0.0, 0.0, 0.0, who=0.8), *seen], n / fps))
        return out, sum(b and not a for a, b in zip([False] + out, out)), end

    def test_looking_again_and_again_does_not_blink_the_fog(self):
        """見てはそらすのをくり返す人。晴れてはかかるのは2回までで、そのあとは、そらしている間も晴らさない。"""
        for w in (50, 120):              # 50は、特徴を読めない遠い顔
            for fps in (4, 8, 12):
                for look, away in ((3, 2), (2, 2.5), (5, 2.5)):
                    out, times, end = self.peeks(look, away, 12, w, fps, "stays")
                    self.assertLessEqual(times, 3, (w, fps, look, away))
                    self.assertTrue(all(out[int((look + away) * 3 * fps):end]), (w, fps, look, away))
                    self.assertFalse(any(out[end + int(4.5 * fps):]), (w, fps, look, away))       # やめたら晴れる

    def test_one_missed_frame_keeps_waiting_for_a_repeater(self):
        """毎秒5コマまで落ちた混んだ場所で、1コマ見失っただけで、くり返す人への待ちを忘れない。"""
        r = np.random.default_rng(0)
        for fps in (4, 5):
            j, v, was, times, t = Judge(Settings(need_live=False)), r.normal(size=512).astype(np.float32), False, 0, 0.0
            for n in range(100 * fps):
                t += r.uniform(0.9, 1.1) / fps
                f = Face(1300, 300, 120, 0.0 if t % 5 < 3 else 45.0, 0.0, 0.0, 0.0, who=0.0, feature=v.copy())
                m = j.update([Face(700, 700, 300, 0.0, 0.0, 0.0, 0.0, who=0.8)] + ([] if n % 23 == 22 else [f]), t)
                times, was = times + (m and not was), m
            self.assertLessEqual(times, 5, fps)

    def test_waiting_for_a_repeater_does_not_spread(self):
        """待ちを延ばすのは、短くそらすのが2回続いた、その人が映っている間だけ。"""
        for fps in (4, 8, 12):
            out, _, end = self.peeks(3, 2, 8, fps=fps)                          # 去った
            self.assertTrue(out[end - 1])
            self.assertFalse(any(out[end + 2 * fps:]), fps)
            out, _, end = self.peeks(3, 6, 6, fps=fps, then="stays")            # 長くそらす人
            for n in range(6):
                self.assertFalse(any(out[(n * 9 + 5) * fps + 1:(n * 9 + 9) * fps]), (fps, n))
            out, _, end = self.peeks(3, 2, 2, fps=fps, then="stays")            # 2回だけ見た人
            self.assertFalse(any(out[end + int(2.5 * fps):]), fps)
            out, _, end = self.peeks(3, 3, 8, fps=fps, then=lambda t, f: [f] if t < 2 else [])       # 目をそらしている間に去った
            self.assertTrue(out[end + 2 * fps - 1])
            self.assertFalse(any(out[end + int(2.5 * fps):]), fps)
            other = lambda t, f: [f, Face(300, 300, 120, 0.0 if t < 6 else 45.0, 0.0, 0.0, 0.0, who=0.0)]      # くり返した人はよそを向き、別の人が1回だけ見る
            out, _, end = self.peeks(3, 3, 8, fps=fps, then=other, tail=14)
            self.assertTrue(out[end + 5 * fps])
            self.assertFalse(any(out[end + int(8.5 * fps):]), fps)
            def seat(t, f):                              # くり返した人が去り、すぐ同じ場所に、よそを向いた別の人が座る
                return [Face(f.x, f.y, f.w, 45.0, 0.0, 0.0, 0.0, who=0.0, feature=None if f.feature is None else np.roll(f.feature, 200))] if t >= 0.5 else []
            out, _, end = self.peeks(5, 3.4, 6, fps=fps, then=seat)
            self.assertTrue(out[end - 1])
            self.assertFalse(any(out[end + 3 * fps:]), fps)

    def dim_owner(self, like, peeker=False, seconds=60, first=0.75, lost=None):
        """登録した本人が、暗い所でマスクをして似方が like に落ちる。peeker は、照合できない人が30秒から見続ける。"""
        rng, j, out = np.random.default_rng(3), Judge(Settings(need_live=False)), []
        for n in range(seconds * 8):
            t = n / 8
            who = float((first if t < 10 else like) + rng.normal() * 0.03) if n % 3 == 0 else None
            fs = [Face(500, 400, 260, 0.0, 0.0, 0.0, 0.0, who=who)] if not lost or t % 20 >= lost else []
            if peeker and t >= 30:
                fs.append(Face(1100, 350, 90, 0.0, 0.0, 0.0, 0.0, dim=True))
            out.append(j.update(fs, t))
        return j, out

    def test_unclear_owner_still_counts_as_here(self):
        """本人がはっきりしなくなっても、本人だけならもやはかけない。照合できない人がのぞいたら、かける。"""
        j, out = self.dim_owner(0.31)
        self.assertEqual(j.tracks[0].who, "unsure")
        self.assertFalse(any(out))
        j, out = self.dim_owner(0.31, peeker=True)
        self.assertFalse(any(out[:30 * 8]))
        self.assertTrue(all(out[34 * 8:]))

    def test_unclear_owner_lost_for_a_moment_or_enrolled_weakly(self):
        """はっきりしない本人を1.2秒見失っても、初めから似方が低くても、本人がいる物として扱う。"""
        for kw in (dict(lost=1.2), dict(first=0.31)):
            for like in (0.27, 0.31):
                _, out = self.dim_owner(like, seconds=110, **kw)
                self.assertFalse(any(out), (kw, like))
            _, out = self.dim_owner(0.31, peeker=True, seconds=110, **kw)
            self.assertGreater(sum(out[34 * 8:]) / len(out[34 * 8:]), 0.9, kw)

    def test_registered_face_is_wiped_when_let_go(self):
        """登録を消したり、途中でやめたりしたとき、顔の数値を0で上書きしてから手放す。"""
        from owner import Enroll, Owner
        source = [np.eye(512, dtype=np.float32)[k] for k in range(3)]
        o = Owner(source)
        kept = o.features
        self.assertAlmostEqual(o.match(source[1]), 1.0, places=5)
        del o
        self.assertFalse(kept.any())
        self.assertTrue(all(v.any() for v in source))
        e = Enroll()
        for n in range(3):
            e.add([Face(900, 500, 250, 0.0, 0.0, 0.0, 0.0, feature=source[0].copy())], n / 3)
        mine = list(e.features)
        self.assertEqual(len(mine), 3)
        self.assertTrue(all(v.any() for v in mine))
        del e
        self.assertFalse(any(v.any() for v in mine))

    def test_features_that_overflow_are_wiped(self):
        """見失った人の続きとして特徴を受け取るとき、あふれた古い特徴も0で上書きする。"""
        face = Face(900, 500, 250, 0.0, 0.0, 0.0, 0.0)
        new, old = Track(face, 0.0), Track(face, 0.0)
        mine = [np.ones(512, np.float32) for _ in range(6)]
        new.marks.extend(mine)
        old.marks.extend(np.full(512, 2, np.float32) for _ in range(6))
        new.take(old, 1.0)
        self.assertFalse(any(m.any() for m in mine))
        self.assertTrue(all((m == 2).all() for m in new.marks) and all((m == 2).all() for m in old.marks))

    def test_owner_features_are_wiped_when_replaced(self):
        """本人と決まり直したとき、前に取っておいた特徴は0で上書きする。"""
        t = Track(Face(900, 500, 250, 0.0, 0.0, 0.0, 0.0), 0.0)
        old = [np.ones(512, np.float32) for _ in range(2)]
        t.own, t.stared = list(old), 1.0
        for _ in range(5):
            t.face = Face(900, 500, 250, 0.0, 0.0, 0.0, 0.0, who=0.8, feature=np.eye(512, dtype=np.float32)[2])
            t.identify()
        self.assertEqual(t.who, "me")
        self.assertGreaterEqual(len(t.own), 2)
        self.assertFalse(any(m.any() for m in old))

    def test_mistake_about_the_owner_does_not_hide_the_seat(self):
        """自分への反応に「まちがい」を押しても、同じ席へあとから座った別の人には反応する。"""
        me, other = np.eye(512, dtype=np.float32)[2], np.eye(512, dtype=np.float32)[3]
        j, n = Judge(Settings(need_live=False)), 0
        def sit(who, feature, seconds):
            nonlocal n
            hit = False
            for _ in range(int(seconds * 8)):
                fs = [] if feature is None else [Face(900, 500, 250, 0.0, 0.0, 0.0, 0.0, who=who, feature=feature.copy())]
                hit = j.update(fs, n / 8) or hit
                n += 1
            return hit
        self.assertTrue(sit(0.05, me, 4))
        whom = next(t for t in j.tracks if t.staring)
        face = whom.face
        sit(0.8, me, 4)                                  # 自分と分かって晴れた
        self.assertEqual(whom.who, "me")
        self.assertGreaterEqual(len(j.ignore(face, whom).looks), 2)
        self.assertFalse(sit(0.05, me, 6))               # また自分を取り違えても、もやはかけない
        sit(0.8, me, 4)
        sit(0, None, 20)
        self.assertTrue(sit(0.05, other, 10))

    def test_peeking_after_someone_was_ignored(self):
        """「まちがい」を押したあとも、顔の特徴を読めない別の人のちらちら見に反応する。"""
        v = np.random.default_rng(6).normal(size=512).astype(np.float32)
        me = lambda: Face(700, 700, 300, 0.0, 0.0, 0.0, 0.0, who=0.8)
        for kw in (dict(w=90, dim=True), dict(w=56), dict(w=90)):
            j, w = Judge(Settings(need_live=False)), kw["w"]
            for n in range(40):
                j.update([me(), Face(300, 300, 130, 0.0, 0.0, 0.0, 0.0, who=0.0, feature=v.copy())], n / 8)
            him = next(t for t in j.tracks if t.who == "other")
            j.ignore(him.face, him)
            out = [j.update([me(), Face(1300, 300, w, 0.0 if n / 8 % 1.6 < 1.2 else 45.0, 0.0, 0.0, 0.0, dim=kw.get("dim", False))], n / 8) for n in range(80, 320)]
            self.assertTrue(any(out[:8 * 6]), kw)

    def test_ignored_person_is_not_fogged_while_being_recognised(self):
        """無視した人が席を移って向き直る。反応までを0.5秒にしていても、だれか分かるまでの間にもやをかけない。"""
        from dataclasses import replace
        v = np.random.default_rng(6).normal(size=512).astype(np.float32)
        def face(x, yaw, n, who=v):
            return Face(x, 400, 130, yaw, 0.0, 0.0, 0.0, who=0.0 if n % 3 == 0 and yaw < 40 else None, feature=who.copy() if n % 3 == 0 and yaw < 40 else None)
        owner = Face(700, 700, 300, 0.0, 0.0, 0.0, 0.0, who=0.8)
        for who, fogged in ((v, False), (np.random.default_rng(7).normal(size=512).astype(np.float32), True)):
            j = Judge(Settings(need_live=False, hold=0.5))
            for n in range(40):
                j.update([replace(owner), face(500, 0.0, n)], n / 8)
            him = next(t for t in j.tracks if t.who == "other")
            j.ignore(him.face, him)
            for n in range(40, 80):
                j.update([replace(owner)], n / 8)
            out = [j.update([replace(owner), face(1200, 60.0 if n < 200 else 0.0, n, who)], n / 8) for n in range(80, 260)]
            self.assertEqual(any(out), fogged)

    def test_only_one_face_is_me(self):
        """戻った本人と、印の残った後ろの人が並んで映る。似ていないほうは「自分」をやめる。"""
        from gaze import Track
        j = Judge(Settings(need_live=False))
        fake, real = Track(Face(500, 400, 150, 0.0), 0.0, who="me"), Track(Face(900, 400, 200, 0.0), 0.0, who="me")
        fake.ids.extend([0.37, 0.30, 0.31] * 2)
        fake.sure.extend([False] * 5)
        real.ids.extend([0.8] * 6)
        real.sure.extend([True] * 5)
        j.tracks = [fake, real]
        out = [j.update([Face(500, 400, 150, 0.0, 0.0, 0.0, 0.0, who=(0.37, 0.30, 0.31)[n % 3]), Face(900, 400, 200, 0.0, 0.0, 0.0, 0.0, who=0.8)], n / 8) for n in range(1, 40)]
        self.assertEqual((fake.who == "me", real.who), (False, "me"))
        self.assertTrue(out[-1])

    def test_features_are_dropped_when_they_cannot_be_checked(self):
        """見ていた人の前に、横を向いた人が来て居続ける。照合できないまま、前の人の特徴を持ち続けない。"""
        from gaze import Track
        j = Judge(Settings())
        t = Track(Face(500, 400, 150, 0.0), 0.0, who="other", marks=[np.ones(512, np.float32)], read=0.0)
        t.before, t.jump = t.keep(), 0.0
        j.tracks = [t]
        for n in range(1, 8 * 11):
            j.update([Face(500, 400, 150, 40.0 if n < 8 else 60.0, 0.0, 0.0, 0.0)], n / 8)
            if n == 8 * 4:
                self.assertIsNone(t.before)
                self.assertTrue(t.marks)
        self.assertIn(t, j.tracks)
        self.assertFalse(t.marks)

    def test_two_people_trade_places(self):
        """見ている人と隣の人が入れ替わり、元の所に来た人へ証拠の記録が渡った。特徴で見ている人だと分かったら、共有せずに返してもらう。"""
        from gaze import Track
        from live import BLINK
        v = np.random.default_rng(4).normal(size=(2, 512)).astype(np.float32)
        v /= np.linalg.norm(v, axis=1, keepdims=True)
        for proof in (BLINK, None):
            j = Judge(Settings())
            old = Track(Face(500, 400, 110), 9.9, marks=[v[0].copy()], who="other", staring=True, stared=9.9)
            old.live.proof = proof
            old.looks.extend((8 + n / 8, True) for n in range(16))
            came = Track(Face(500, 400, 110), 11.0, marks=[v[1].copy()], who="other")          # 元の所に来た人。よそ見
            came.live = old.live
            back = Track(Face(700, 400, 110), 11.0, marks=[v[0].copy()], who="other")
            own = back.live
            j.seen, j.tracks, j.mist = [old], [came, back], True
            j._again(back, 11.0)
            self.assertTrue(back.staring)
            self.assertIsNot(back.live, came.live)
            self.assertIs(back.live, old.live if proof else own)
            self.assertIsNone(came.live.proof)
            self.assertGreaterEqual(back.lent, 20.9)

    def test_photo_does_not_inherit_the_leaver(self):
        for fps in (5, 8, 12):
            for speed in (400, 900, 1400, 2000):
                self.assertEqual(self.swap_scene("photo", fps, speed), 0, (fps, speed))

    def crossing(self, fps, speed, phase=0.0, rough=False, every=3, w=110, wide=150):
        """見続ける人の前を、別の人が横切る。横切り始めてから、もやが晴れていたコマの数。"""
        rng = np.random.default_rng(4)
        a, b = rng.normal(size=512), rng.normal(size=512)
        def face(x, size, who, n, yaw=0.0):
            v = (who + rng.normal(size=512) * 0.4).astype(np.float32) if n % every == 0 else None
            return Face(x, 400, size, yaw, 0.0, 0.0, 0.0, 0.05, feature=v, who=0.0 if v is not None else None)
        j, out, hid = Judge(Settings()), [], False
        for n in range(20 * fps):
            t = n / fps
            x = ((t - 8) * speed - 1 + phase * speed / fps) * wide
            odd, hid = hid and rough, t >= 8 and abs(x - 600) < (w + wide) / 2       # 陰から出た最初の1コマは、大きさと場所が狂う
            fs = [] if hid else [face(660 if odd else 600, w * 1.45 if odd else w, a, n)]
            if t >= 8 and x < 1280:
                fs.append(face(x, wide, b, n, 20.0))
            for k in j.tracks:
                k.live.proof = k.live.proof or t < 7
            out.append(j.update(fs, t))
        self.assertTrue(all(out[6 * fps:8 * fps]))
        return sum(not v for v in out[8 * fps:])

    def test_passer_does_not_clear_the_fog(self):
        for fps in (5, 8, 12):
            for speed in (1, 1.5, 2, 3, 4, 6):
                for rough in (False, True):
                    self.assertEqual(self.crossing(fps, speed, 0.25, rough), 0, (fps, speed, rough))
        for every in (1, 3):                    # 1コマで顔1つ分より速く通る
            self.assertEqual(self.crossing(5, 6, 0.5, False, every), 0, every)

    def hidden(self, gap, shift=0, second="same", me=True, fps=8, ignore=False):
        """本人の頭の陰に gap 秒隠れた人が、shift 画素ずれて見える。隠れてからの、もやの列。"""
        rng = np.random.default_rng(5)
        a, b = rng.normal(size=512), rng.normal(size=512)
        j, out = Judge(Settings()), []
        for n in range(int((14 + gap) * fps)):
            t = n / fps
            who = a if t < 8 or second == "same" else b
            v = (who + rng.normal(size=512) * 0.4).astype(np.float32) if n % 3 == 0 else None
            fs = [Face(960, 600, 300, 0.0, 0.0, 0.0, 0.0, 0.05, who=0.9)] if me else []
            if not 8 <= t < 8 + gap:
                fs.append(Face(730 + (shift if t >= 8 else 0), 560, 180, 0.0, 0.0, 0.0, 0.0, 0.05, feature=v, who=0.0 if v is not None else None))
            for k in j.tracks:
                k.live.proof = k.live.proof or t < 7
            out.append(j.update(fs, t))
        self.assertTrue(all(out[6 * fps:8 * fps]))
        return out[8 * fps:]

    def test_watcher_hidden_by_my_head(self):
        for gap in (1.5, 2.0, 2.75):
            self.assertTrue(all(self.hidden(gap)), gap)

    def test_watcher_who_comes_back_a_little_away(self):
        for fps in (5, 8, 12):
            for gap, shift in ((1.0, -240), (2.0, -240), (2.0, -100)):
                self.assertTrue(all(self.hidden(gap, shift, fps=fps)), (fps, gap, shift))
        self.assertFalse(any(self.hidden(2.0, -240, "photo")[-24:]))        # 別の人や写真は、続きとみない

    def test_hidden_time_is_not_counted_as_looking_away(self):
        from gaze import Track
        g = Track(Face(500, 400, 100), 10.0)
        g.looks.extend((9 + n / 8, True) for n in range(9))
        moved = Judge._past(g, 13.0)
        self.assertAlmostEqual(moved[-1][0], 12.9)
        self.assertEqual(len(moved), 9)
        self.assertAlmostEqual(g.looks[-1][0], 10.0)         # 控えのほうは変えない

    def test_place_of_a_doubtful_self_is_told(self):
        j = Judge(Settings())
        me = lambda who: [Face(900, 500, 300, 0.0, 0.0, 0.0, 0.0, 0.05, who=who)]
        for n in range(20):
            j.update(me(0.9), n / 8)
        self.assertEqual(j.wary(19 / 8), [])
        j.update(me(0.1), 20 / 8)
        self.assertEqual(j.tracks[0].who, "me")
        self.assertEqual(j.wary(20 / 8), [(900, 500, 300)])

    def test_unknown_face_where_the_watcher_was(self):
        """陰から出た顔の特徴がまだ読めない間は、晴らさない。別の場所の顔では待たない。"""
        def run(x):
            j, out = Judge(Settings()), []
            for n in range(12 * 8):
                t = n / 8
                fs = [Face(500, 400, 100, 0.0, 0.0, 0.0, 0.0, 0.05, who=0.0)] if t < 8 else []
                if t >= 9.2:
                    fs.append(Face(x, 400, 145, 0.0, 0.0, 0.0, 0.0, 0.05))        # 大きさが狂い、_resume の範囲を外れる
                for k in j.tracks:
                    k.live.proof = k.live.proof or t < 7
                out.append(j.update(fs, t))
            self.assertTrue(all(out[56:74]))
            return out
        self.assertTrue(all(run(520)[75:85]))
        self.assertFalse(any(run(1100)[77:]))

    def test_fog_clears_when_the_watcher_leaves_behind_me(self):
        self.assertFalse(any(self.hidden(12)[5 * 8:]))

    def test_fog_clears_when_the_watcher_leaves_behind_a_passer(self):
        j = Judge(Settings())
        out = []
        for n in range(20 * 8):
            t = n / 8
            fs = [Face(600, 400, 110, 0.0, 0.0, 0.0, 0.0, 0.05, who=0.0)] if t < 8.5 else []
            if t >= 8:
                fs.append(Face(300 + (t - 8) * 300, 400, 150, 30.0, 0.0, 0.0, 0.0, 0.05, who=0.0))
            for k in j.tracks:
                k.live.proof = k.live.proof or t < 7
            out.append(j.update(fs, t))
        self.assertTrue(out[60])
        self.assertFalse(any(out[int(12.5 * 8):]))

    def test_small_person_fidgets(self):
        """小さくて特徴を読めない人が、少しずつ動く。証拠を捨てない。"""
        j, out = Judge(Settings()), []
        for n in range(60 * 8):
            t = n / 8
            y = 400 + 22 * (int(t / 3) % 2)
            for k in j.tracks:
                k.live.proof = k.live.proof or t < 7
            out.append(j.update([Face(1400, 560, 300, 0.0, 0.0, 0.0, 0.0, 0.05, who=0.9), Face(500, y, 55, 0.0, 0.0, 0.0, 0.0, 0.05)], t))
        self.assertTrue(all(out[7 * 8:]))

    def test_small_photo_without_features(self):
        """遠くて特徴を読めない人が去り、後ろに写真がある。借りた証拠が切れたら、もやは晴れる。"""
        def run(leaves):
            j, out = Judge(Settings()), []
            for n in range(40 * 8):
                t = n / 8
                x = 500 - (max(0, t - 8) * 400 if leaves else 20 * (n // 8 % 2))
                fs = [Face(1400, 560, 300, 0.0, 0.0, 0.0, 0.0, 0.05, who=0.9)] + ([Face(x, 400, 55, 0.0, 0.0, 0.0, 0.0, 0.05)] if x > 0 else [])
                if leaves and abs(x - 522) > 40:
                    fs.append(Face(522, 400, 52, 0.0, 0.0, 0.0, 0.0, 0.05))
                for k in j.tracks:
                    k.live.proof = k.live.proof or t < 7
                out.append(j.update(fs, t))
            return out
        out = run(True)
        self.assertTrue(any(out[32:64]))
        self.assertEqual(sum(out[-120:]), 0)
        self.assertTrue(all(run(False)[40:110]))           # 小さく動いただけの人には、もやを残す

    def test_one_reading_is_enough_to_tell_people_apart(self):
        """特徴を1つだけ読んだ人の記録に、別の人が入っても、混ぜない。"""
        rng = np.random.default_rng(6)
        a, b = rng.normal(size=512), rng.normal(size=512)
        j = Judge(Settings(need_live=False))
        for n in range(16):
            v = (a if n < 2 else b) + rng.normal(size=512) * 0.4
            j.update([Face(500, 400, 150, 0.0, 0.0, 0.0, 0.0, 0.05, feature=v.astype(np.float32) if n == 0 or n > 2 and n % 3 == 0 else None, who=0.0 if n % 3 == 0 else None)], n / 8)
        t = j.tracks[0]
        self.assertGreaterEqual(len(t.marks), 3)
        self.assertLess(max(float(m @ a) / np.linalg.norm(a) for m in t.marks), 0.3)

    def test_person_in_my_place_is_noticed_soon(self):
        j = Judge(Settings(need_live=False))
        for n in range(40):
            j.update([Face(900, 500, 300, 0.0, 0.0, 0.0, 0.0, 0.05, who=0.9)], n / 8)
        first = None
        for n in range(40, 80):
            j.update([Face(1060, 500, 250, 0.0, 0.0, 0.0, 0.0, 0.05, who=0.2 if n % 3 == 1 else None)], n / 8)
            if first is None and j.tracks[0].who != "me":
                first = (n - 40) / 8
        self.assertLess(first if first is not None else 99, 1.0)

    def test_same_person_moving_fast_stays_the_same(self):
        self.assertGreater(self.swap_scene("same", 8, 900), 75)

    def test_someone_after_a_long_gap_is_not_me(self):
        j = Judge(Settings())
        for n in range(20):
            j.update([Face(960, 500, 300, 0.0, 0.0, 0.0, 0.0, 0.05, who=0.9)], n / 8)
        self.assertEqual(j.tracks[0].who, "me")
        j.update([Face(970, 500, 290, 0.0, 0.0, 0.0, 0.0, 0.05, who=0.05)], 65)
        self.assertNotEqual(j.tracks[0].who, "me")

    def test_short_loss_does_not_clear_the_fog(self):
        for gap in (0.3, 0.5, 0.8, 1.2):
            for shift in (0, 70, 120):
                self.assertTrue(all(self.lost(gap, shift)), (gap, shift))

    def test_photo_beside_a_leaver_does_not_keep_the_fog(self):
        """去った人のすぐ横の写真。借りた証拠は10秒で切れ、もやは晴れる。"""
        out = self.lost(0.5, 100, True)
        self.assertTrue(all(out[:90]))
        self.assertFalse(any(out[125:]))
        self.assertFalse(any(self.lost(0.5, 200, True)[20:]))       # 離れた物には貸さない
        self.assertFalse(any(self.lost(0.5, 100, True, 60)[20:]))   # 横を向いた顔にも貸さない


class FogTest(unittest.TestCase):
    """作り物のカメラと顔で、窓ごと動かす。前に見つかった不具合が戻らないように。"""
    def setUp(self):
        import time
        from PySide6.QtWidgets import QApplication
        import threading
        import app
        import mist
        import store
        self.qt = QApplication.instance() or QApplication([])
        self.mod, here = app, Path(tempfile.mkdtemp())
        self.old = (app.SAVE, app.DATA, store.DATA, app.Owner.__dict__["load"], app.Window.look_around, app.Window.pick_camera, time.monotonic)
        self.also = [(app.Camera, "start", app.Camera.start), (mist.Keys, "hold", mist.Keys.hold), (mist.Keys, "drop", mist.Keys.drop), (mist, "glass", mist.glass)]
        def start(cam, key):
            cam.run_id, cam.stop_event = cam.run_id + 1, threading.Event()
        app.Camera.start = start
        mist.Keys.hold, mist.Keys.drop, mist.glass = lambda s: [1, 2], lambda s: None, lambda: False
        app.SAVE, app.DATA, store.DATA = here / "me.dat", here, here
        for work in (app.Owner.save, app.Owner.wipe):    # 保存先は作ったときに決まっている。本物の「本人.dat」を書き替えないように
            self.also.append((work, "__defaults__", work.__defaults__))
            work.__defaults__ = (here / "me.dat",)
        app.Owner.load = classmethod(lambda c, p=None: c([[1.0] + [0.0] * 511]))
        self.addCleanup(self.put_back)
        from PySide6.QtCore import QRect
        room = QRect(0, 0, 1920, 1080)
        mons = [app.devices.Monitor("m", "試験", room, room, True, 14)]
        def look_around(window, *_):
            window.mons, window.found = mons, [("a", "A"), ("b", "B")]
        app.Window.look_around = look_around
        self.w = w = app.Window(600)
        self.shift, real = 0.0, time.monotonic
        time.monotonic = lambda: real() + self.shift
        app.Window.pick_camera = lambda s: "a"
        w.prefs.need_live = False
        w.apply()
        w.start()
        w.on_prepared(self.w.camera.run_id)

    def put_back(self):
        import store
        import time
        a = self.mod
        if hasattr(self, "w"):                           # 先に止める。差し替えを戻したあとに、残った窓を動かさない
            for clock in (self.w.clock, self.w.scout, self.w.lapse):
                clock.stop()
            self.w.kept = None
            self.w.halt()
            self.w.tray.hide()
        for thing, name, was in self.also:
            setattr(thing, name, was)
        a.SAVE, a.DATA, store.DATA, a.Owner.load, a.Window.look_around, a.Window.pick_camera, time.monotonic = self.old

    def see(self, yaw, seconds, who=1):
        import time
        for _ in range(int(seconds * 10)):
            self.shift += 0.1
            self.w.on_frame(self.w.camera.run_id, time.monotonic(), [self.face(yaw, 400, 150, who)] * (yaw is not None) + [self.face(0, 960, 300, 0)], None, (1920, 1080, "", True))

    def face(self, yaw, x, wide, who):
        mark = None if who is None else np.zeros(512, np.float32)
        if mark is not None:
            mark[who] = 1                                  # 0が登録した本人、1がほかの人
        return Face(x, 400, wide, head_yaw=yaw, head_pitch=0.0, eye_yaw=0.0, eye_pitch=0.0, blink=0.05, feature=mark)

    def test_tests_never_point_at_the_real_data(self):
        import app
        import owner
        import store
        real = Path(app.__file__).parent / "data"
        for p in (store.DATA, app.DATA, app.SAVE, owner.SAVE, *self.old[:3], os.environ["MPLCONFIGDIR"], *[w.__defaults__[0] for w in (owner.Owner.save, owner.Owner.wipe)]):
            self.assertNotIn(real, [Path(p), *Path(p).parents])

    def test_short_gap_does_not_clear_the_mist(self):
        for gap in (1.0, 1.4, 2.0, 2.9, 3.5):
            with self.subTest(gap=gap):
                self.w.judge.drop()
                self.w.judge.mist = False
                self.w.judge.jump_at = -1e9
                self.see(0, 8)
                self.assertTrue(self.w.mist.shown)
                self.shift += gap
                for _ in range(40):
                    self.see(0, 0.1)
                    self.assertTrue(self.w.judge.mist)
                self.see(None, 5)
                self.assertFalse(self.w.judge.mist)

    def test_gone_watcher_clears_after_a_gap(self):
        self.see(0, 8)
        self.shift += 2
        self.see(60, 4)
        self.assertFalse(self.w.judge.mist)

    def test_slow_camera_still_clears(self):
        import time
        self.see(0, 8)
        for _ in range(8):                               # 1秒に1コマ。見るのをやめたら、いつまでも残さない
            self.shift += 1
            self.w.on_frame(self.w.camera.run_id, time.monotonic(), [self.face(60, 400, 150, 1), self.face(0, 960, 300, 0)], None, (1920, 1080, "", True))
        self.assertFalse(self.w.judge.mist)

    def test_frequent_dark_frames_do_not_blink_it(self):
        """1コマだけの暗さが1.2秒おきに来るときは、緑と灰色をせわしなく行き来せず、灰色で待つ。"""
        import time
        was, turns = None, 0
        for i in range(700):
            self.shift += 0.1
            self.w.on_frame(self.w.camera.run_id, time.monotonic(), [self.face(0, 960, 300, 0)], None, (1920, 1080, "dim" if i > 100 and i % 12 == 0 else "", True))
            self.w.refresh()
            on = self.w.shown_state[0] == "on"
            turns, was = turns + (was is not None and on != was), on
        self.assertLess(turns, 20)

    def test_one_dark_frame_does_not_keep_it_gray(self):
        """1コマだけ暗いのがくり返しても、灰色のままにならない。そのコマでは、すぐ緑をやめる。"""
        import time
        def frame(dark=""):
            self.shift += 0.1
            self.w.on_frame(self.w.camera.run_id, time.monotonic(), [self.face(0, 960, 300, 0)], None, (1920, 1080, dark, True))
            self.w.refresh()
            return self.w.shown_state[0] == "on"
        for _ in range(100):
            frame()
        for _ in range(8):
            self.assertFalse(frame("dim"))
            self.assertGreater(sum(frame() for _ in range(49)), 30)

    def test_stranger_in_my_seat_is_forgotten(self):
        import time
        def sit(who, seconds):
            for _ in range(int(seconds * 10)):
                self.shift += 0.1
                self.w.on_frame(self.w.camera.run_id, time.monotonic(), [self.face(0, 960, 300, who)] * (who is not None), None, (1920, 1080, "", True))
        sit(0, 5)
        sit(1, 6)
        sit(None, 20)
        self.assertIsNone(self.w.mine)
        for leave in (self.w.toggle_rest, lambda: self.w.on_fail(self.w.camera.run_id, "x")):
            sit(0, 5)
            self.assertIsNotNone(self.w.mine)
            leave()
            self.assertIsNone(self.w.mine)
            if self.w.rest:
                self.w.toggle_rest()

    def test_opened_then_looked_away(self):
        self.see(0, 6)
        self.assertTrue(self.w.mist.shown)
        self.w.mist.cleared.emit()                       # 10秒だけ開ける
        self.see(0, 9.4)
        self.see(60, 0.9)
        self.assertFalse(self.w.mist.shown)              # もうだれも見ていない
        self.see(0, 4)
        self.assertTrue(self.w.mist.shown)
        self.w.mist.wrong.emit()                         # 「まちがい」は1回で効く
        self.see(0, 1)
        self.assertFalse(self.w.mist.shown)

    def test_wrong_ignores_the_one_who_was_there(self):
        self.see(0, 6)
        self.see(None, 5)                                # その人が去って、別の人が同じ席に来る
        self.see(0, 1, who=2)
        self.w.mark_wrong()
        self.see(0, 6, who=2)
        self.assertTrue(self.w.mist.shown)
        self.see(None, 5)
        self.see(0, 8)                                   # 押された人には反応しない
        self.assertFalse(self.w.mist.shown)

    def test_wrong_button_goes_away(self):
        self.see(0, 6)
        self.see(None, 70)
        self.w.refresh()
        self.assertIsNone(self.w.last)
        self.assertIsNone(self.w.whom)

    def test_ignored_place_ends_with_the_camera(self):
        from gaze import Spot
        self.w.judge.ignored = [Spot(self.face(0, 400, 150, 1))]
        self.w.change_camera("b")
        self.assertEqual(self.w.judge.ignored, [])

    def test_tab_scrolls_to_hidden_button(self):
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QPushButton
        w = self.w
        w.setAttribute(Qt.WA_DontShowOnScreen)
        w.resize(440, 400)
        w.go(w.options)
        w.show()
        self.qt.processEvents()
        next(b for b in w.options.findChildren(QPushButton) if b.text() == "戻る").setFocus()
        w.focusNextPrevChild(False)                      # Shift+Tabで、いちばん下のボタンへ
        self.qt.processEvents()
        now = w.focusWidget()
        self.assertEqual(now.visibleRegion().boundingRect().height(), now.height())

    def test_enrolling_again_goes_back_to_watching(self):
        self.see(60, 1)
        self.w.start_enroll()
        self.w.start_enroll()                            # 「もう一度」を押しても、戻ることは覚えている
        self.w.cancel_enroll()
        self.assertTrue(self.w.watching)
        self.w.halt()
        self.w.start_enroll()
        self.w.cancel_enroll()
        self.assertFalse(self.w.watching)                # 止めていたときは、止まったまま

    def test_enrolling_again_keeps_rest_and_ignored(self):
        self.see(60, 1)
        self.w.judge.ignored = ["印"]
        self.w.fell = True
        self.w.pause(600)
        self.w.start_enroll()
        self.w.cancel_enroll()
        self.assertTrue(self.w.rest and self.w.fell and self.w.watching)
        self.assertEqual(self.w.judge.ignored, ["印"])

    def test_closing_while_enrolling_again_goes_on_watching(self):
        a, old = self.mod, self.mod.QSystemTrayIcon.isSystemTrayAvailable
        a.QSystemTrayIcon.isSystemTrayAvailable = staticmethod(lambda: True)
        try:
            self.see(60, 1)
            self.w.start_enroll()
            self.w.close()
            self.assertTrue(self.w.watching)
            self.assertIsNone(self.w.enroll)
        finally:
            a.QSystemTrayIcon.isSystemTrayAvailable = old

    def test_enrolling_again_waits_for_the_camera(self):
        self.see(60, 1)
        found = self.w.found
        self.w.start_enroll()
        self.w.found = []
        self.w.on_fail(self.w.camera.run_id, self.mod.NONE)
        self.w.cancel_enroll()
        self.assertTrue(self.w.waiting)
        self.w.found = found or [("a", "A")]
        self.w.go(self.w.options)
        self.w.refresh()
        self.qt.processEvents()
        self.assertTrue(self.w.watching)
        self.assertIs(self.w.pages.currentWidget(), self.w.options)      # 開いていた画面のまま
        self.w.on_fail(self.w.camera.run_id, self.mod.BUSY)              # つないだ直後に開けなくても、また試す
        self.assertTrue(self.w.reconnect)

    def test_numbers_of_ignored_people_go_when_stopped(self):
        self.see(60, 1)
        self.w.change_camera("b")                        # カメラを替えても、戻るための控えは残さない
        self.assertIsNone(self.w.kept)
        self.w.judge.ignored = ["印"]
        self.w.start_enroll()
        self.w.cancel_enroll()
        self.w.toggle()
        self.assertIsNone(self.w.kept)
        self.assertEqual(self.w.judge.ignored, [])

    def test_numbers_go_when_resting_or_cut(self):
        w = self.w
        for road in (w.toggle_rest, lambda: w.on_fail(w.camera.run_id, self.mod.BUSY)):
            w.start()
            w.on_prepared(w.camera.run_id)
            self.see(60, 2)
            self.assertTrue(w.judge.tracks)
            w.judge.seen = [w.judge.tracks[0].keep()]
            road()
            self.assertTrue(w.watching)
            self.assertEqual(w.judge.tracks + w.judge.gone + w.judge.seen, [])

    def test_no_numbers_of_others_left_anywhere(self):
        """「まちがい」のあとの道をいくつかたどって止め、ほかの人の数値がメモリのどこにもないことを、全部の物から探す。"""
        import gc
        w = self.w
        def left():                                      # 配列は一覧に直接は出ないので、入れ物からたどる
            inside = {id(x): x for o in gc.get_objects() for x in gc.get_referents(o) if isinstance(x, np.ndarray)}
            return [x for x in inside.values() if x.shape == (512,) and x[1] > 0.5]
        def again():
            w.start_enroll()
            w.cancel_enroll()
        def finish():
            w.start_enroll()
            w.enroll.step, w.enroll.got, w.enroll.front = 3, 5, (0.0, 0.0)
            w.enroll.features = [np.eye(512, dtype=np.float32)[0]] * 23
            f = self.face(0, 960, 300, 0)
            f.head_pitch = -15.0
            w.take_enroll([f], None, (1920, 1080, "", True))
            self.assertTrue(w.watching)
            self.assertEqual(w.judge.ignored, [])        # 登録が替わったら、「まちがい」の相手も初めから
        for road in (lambda: None, lambda: w.change_camera("b"), again, finish, w.toggle_rest):
            w.start()
            w.on_prepared(w.camera.run_id)
            self.see(0, 6)
            w.mark_wrong()
            self.assertTrue(w.judge.ignored)
            self.assertTrue(left())                      # 止める前は、見つかる(探し方が正しい)
            road()
            w.toggle()
            self.assertFalse(w.watching)
            gc.collect()
            self.assertEqual(len(left()), 0)

    def shown(self):
        self.w.refresh()
        return self.w.shown_state

    def feed(self, seconds, step=0.1, dark="", moved=True):
        """本人だけが映る映像を送る。"""
        import time
        for _ in range(int(seconds / step)):
            self.shift += step
            self.w.on_frame(self.w.camera.run_id, time.monotonic(), [] if dark else [self.face(0, 960, 300, 0)], None, (1920, 1080, dark, moved))
            self.w.refresh()

    def test_never_green_when_it_cannot_see(self):
        """見えていないのに「見張り中」と出さない。"""
        self.feed(5)
        self.assertEqual(self.shown()[0], "on")
        self.feed(3, dark="dark")
        self.assertEqual(self.shown()[1], "カメラが真っ暗です")
        self.feed(5)
        self.assertEqual(self.shown()[0], "on")
        self.shift += 1.7                                # 映像が来ない
        self.assertEqual(self.shown()[1], "映像が途切れています")
        self.feed(12)
        self.assertEqual(self.shown()[0], "on")
        self.feed(12, step=0.9)                          # 遅い
        self.assertEqual(self.shown()[1], "遅すぎて見張れません")
        self.feed(30)
        self.assertEqual(self.shown()[0], "on")
        for _ in range(12):
            self.shift += 1
            self.w.refresh()
        self.assertTrue(self.w.reconnect)                # 来ないままなら、つなぎ直す

    def test_not_green_right_after_reconnecting(self):
        self.feed(5)
        self.w.view.image = "最後の1コマ"
        self.w.on_fail(self.w.camera.run_id, self.mod.BUSY)
        self.assertIsNone(self.w.view.image)
        self.w.try_again()
        self.w.on_prepared(self.w.camera.run_id)
        self.feed(1)
        self.assertNotEqual(self.shown()[0], "on")
        self.feed(6)
        self.assertEqual(self.shown()[0], "on")

    def test_missing_owner_is_not_green(self):
        import time
        self.feed(5)
        for _ in range(80):
            self.shift += 0.1
            self.w.on_frame(self.w.camera.run_id, time.monotonic(), [], None, (1920, 1080, "", True))
        self.assertEqual(self.shown()[0], "weak")

    def greens(self, seconds, step, faces, dark="", moved=True):
        """作り物の映像を送り、緑だった秒数を返す。step が None なら、映像は来ない。本物と同じく、時計は0.5秒おき。"""
        import time
        green = 0.0
        for n in range(int(seconds * 20)):
            self.shift += 0.05
            if step and n % round(step * 20) == round(step * 20) - 1:
                self.w.on_frame(self.w.camera.run_id, time.monotonic(), faces(), None, (1920, 1080, dark, moved))
            if n % 10 == 9 or not self.w.lapse.isActive() or time.monotonic() - self.w.proof_at > self.mod.LAPSE:
                self.w.refresh()                         # 途切れの時計(lapse)は、進めた時刻では鳴らないので、ここで鳴らす
            green += 0.05 * (self.w.shown_state[0] == "on")
        return green

    def test_green_goes_as_soon_as_it_cannot_see(self):
        """見張れなくなったら、警告を待たずに緑をやめ、続いたら今までの警告を出す。"""
        me = lambda: [self.face(0, 960, 300, 0)]
        for limit, step, faces, dark, end in ((0.75, 0.1, lambda: [], "", "自分が映っていません"), (0.15, 0.1, lambda: [], "dark", "カメラが真っ暗です"),
                                              (0.15, 0.1, me, "dim", "暗くて見分けられません"), (0.75, 1.0, me, "", "遅すぎて見張れません")):
            self.feed(40)
            self.assertEqual(self.shown()[0], "on")
            self.assertLessEqual(self.greens(8, step, faces, dark), limit, end)
            self.assertEqual(self.w.shown_state[1], end)
        self.feed(40)
        self.assertLessEqual(self.greens(1.2, None, None), 0.75)
        self.assertEqual(self.w.shown_state[:2], ("check", "確かめています"))
        self.assertLessEqual(self.greens(1.5, None, None), 0)
        self.assertEqual(self.w.shown_state[1], "映像が途切れています")

    def test_same_picture_is_no_proof(self):
        self.feed(5)
        self.assertLessEqual(self.greens(1.4, 0.1, lambda: [self.face(0, 960, 300, 0)], moved=False), 0.75)
        self.assertEqual(self.w.shown_state[0], "check")

    def test_green_needs_the_owner_first(self):
        """始めたときも、自分が1秒続けて映るまで、緑にしない。"""
        self.assertEqual(self.greens(3, 0.1, lambda: []), 0)
        self.assertEqual(self.w.shown_state[0], "check")
        self.feed(1)
        self.assertEqual(self.shown()[0], "check")
        self.feed(3)
        self.assertEqual(self.shown()[0], "on")

    def test_short_misses_do_not_flicker(self):
        """横顔、照合の間隔、短い抜け、手で口元を隠す、少しの遅れでは、緑のまま。"""
        self.feed(5)
        def blur():                                      # 似方が0.3に落ちた本人
            f = self.face(0, 960, 300, 0)
            f.feature = np.array([0.3, 0.954] + [0.0] * 510, np.float32)
            return [f]
        n = [0]
        def holes():
            n[0] += 1
            return [] if n[0] % 20 < 3 else [self.face(0, 960, 300, None)]
        for step, faces in ((0.1, lambda: [self.face(60, 960, 300, None)]), (0.1, holes), (0.25, lambda: [self.face(0, 960, 300, 0)]), (0.1, blur)):
            long = 3 if faces is blur else 10
            self.assertAlmostEqual(self.greens(long, step, faces), long, delta=0.01)
            self.feed(12)
        self.assertEqual(self.w.slips, [])

    def test_choppy_camera_keeps_one_message(self):
        """映っては止まるのをくり返すカメラで、文と読み上げが何度も替わらない。緑のまま止まらない。続けて映れば緑に戻る。"""
        import app
        w, old = self.w, app.speak
        self.addCleanup(lambda: setattr(app, "speak", old))
        for good, stop in ((6, 2), (4, 1), (9, 3), (10, 2), (15, 3), (20, 2), (3, 0.7), (5, 0.8)):
            with self.subTest(good=good, stop=stop):
                self.feed(40)
                self.assertEqual(self.shown()[0], "on")
                heads, heard = [], []
                app.speak = lambda who, text, urgent=False: heard.append(text)
                w.read_out()
                heard.clear()
                for turn in range(int(200 / (good + stop))):
                    self.feed(good)
                    for _ in range(round(stop * 10)):
                        self.shift += 0.1
                        w.refresh()
                        w.read_out()
                        heads.append(w.shown_state[1])
                    self.assertNotEqual(w.shown_state[0], "on")
                self.assertLessEqual(sum(a != b for a, b in zip(heads, heads[1:])), 12)
                self.assertTrue(heard)
                self.assertLessEqual(len(heard), 12)
                self.feed(30)
                self.assertEqual(self.shown()[0], "on")

    def test_one_cut_is_not_a_slow_pc(self):
        """毎秒4コマほどのPCで、映像が一度途切れて戻った。途切れた分を、PCの遅さと取り違えて「見張りが弱まっています」と出さない。"""
        for step in (0.21, 0.25, 0.27):
            for cut in (1.8, 2.4, 3.2):
                self.feed(30, step=step)
                self.assertEqual(self.shown()[0], "on", (step, cut))
                self.shift += cut
                self.w.refresh()
                seen = set()
                for _ in range(80):
                    self.feed(step, step=step)
                    seen.add(self.w.shown_state[0])
                self.assertNotIn("weak", seen, (step, cut))
                self.assertEqual(self.w.shown_state[0], "on", (step, cut))

    def test_slow_pc_stays_yellow_after_the_fog_and_a_rest(self):
        """遅くて「弱まっています」と出ているPC。もやが晴れたとき、休みから戻ったとき、途切れが済んだときに、緑を見せない。"""
        import time
        def look(seconds, step):
            for _ in range(int(seconds / step)):
                self.shift += step
                self.w.on_frame(self.w.camera.run_id, time.monotonic(), [self.face(0, 960, 300, 0), self.face(0, 400, 150, 1)], None, (1920, 1080, "", True))
                self.w.refresh()
        def rest():
            self.w.toggle_rest()
            self.shift += 6
            self.w.toggle_rest()
        def cut():
            self.shift += 4
            self.w.refresh()
        for step in (0.3, 0.45):
            for way in (lambda: look(6, step), rest, cut):
                self.feed(14, step)
                self.assertEqual(self.w.shown_state[0], "weak", step)
                way()
                seen = set()
                for _ in range(30):
                    self.feed(step, step)
                    seen.add(self.w.shown_state[0])
                self.assertNotIn("on", seen, step)
                self.assertEqual(self.w.shown_state[0], "weak", step)

    def test_owner_facing_a_side_screen_is_read_lightly(self):
        """横の画面を見ている本人は、確かめようがないので、間引いて読む。前を向いたのに確かめられない間は、毎コマ読む。"""
        import time
        cam = self.w.camera
        def go(yaw, aside, seconds):
            out = []
            for _ in range(int(seconds * 10)):
                self.shift += 0.1
                self.w.on_frame(cam.run_id, time.monotonic(), [self.face(yaw, 960 + aside, 300, 0 if aside == 0 else None)], None, (1920, 1080, "", True))
                out.append(bool(cam.mine))
            return out
        self.assertTrue(all(go(0, 0, 5)[20:]))
        self.assertTrue(all(go(55, 70, 5)))
        self.assertFalse(any(go(0, 5, 3)[1:]))
        self.assertTrue(all(go(0, 0, 3)[1:]))

    def test_edge_of_darkness_keeps_one_message(self):
        """明るさが「真っ暗」と「暗い」の境目でゆれても、文が行き来しない。本当に替わったら、3秒で替える。"""
        for kinds in (("dark", "dim"), ("dim", "dark")):
            self.feed(10)
            self.feed(3, dark=kinds[0])
            heads = []
            for n in range(300):
                self.feed(0.1, dark=kinds[n % 3 == 0])
                heads.append(self.w.shown_state[1])
            self.assertEqual(len(set(heads)), 1)
            self.feed(4, dark="dim")
            self.assertEqual(self.shown()[1], "暗くて見分けられません")
            self.feed(4, dark="dark")
            self.assertEqual(self.shown()[1], "カメラが真っ暗です")

    def test_edge_of_darkness_while_registering(self):
        """登録の画面でも、「真っ暗」と「暗い」の境目で指示が行き来しない。"""
        import time
        w, told = self.w, []
        w.start_enroll()
        w.on_prepared(w.camera.run_id)
        tell, w.tell = w.tell, lambda text, *more: (told.append(text), tell(text, *more))
        def go(kinds):
            told.clear()
            for kind in kinds:
                self.shift += 0.1
                w.on_frame(w.camera.run_id, time.monotonic(), [], None, (1920, 1080, kind, True))
            return told
        self.assertEqual(set(go(["dim", "dark", "dark"] * 60)), {"暗くて顔を読み取れません"})
        self.assertEqual(go(["dark"] * 40)[-1], "カメラが真っ暗です")
        self.assertEqual(set(go(["dark", "dim", "dim"] * 60)), {"カメラが真っ暗です"})
        told = go(["dim", ""] * 60)                      # 明るさの境目でも、文が細かく入れ替わらない。直し方は、文と同じ物を出す
        self.assertLessEqual(sum(a != b for a, b in zip(told, told[1:])), 1)
        for kinds, dim in ((["dim"] * 50, True), ([""] * 10, False), (["dim"], False)):
            self.assertEqual("暗くて" in go(kinds)[-1], dim)
            self.assertEqual("部屋を明るく" in w.enroll_hint.text(), dim)

    def test_register_screen_agrees_with_its_words(self):
        """登録の画面で、直し方の文、「もう一度」、矢印が、いつも、出ている文と合う。暗いコマが混ざっても同じ。"""
        import time
        from owner import Enroll
        w, seen = self.w, set()
        me, other = (lambda yaw=0.0, wide=300: [self.face(yaw, 960, wide, 0)]), (lambda yaw=0.0: [self.face(yaw, 960, 300, 1)])
        w.start_enroll()
        w.on_prepared(w.camera.run_id)
        def go(faces, seconds, kinds=("",)):
            for n in range(round(seconds * 10)):
                self.shift += 0.1
                w.on_frame(w.camera.run_id, time.monotonic(), faces, None, (1920, 1080, kinds[n % len(kinds)], True))
                e, text, how = w.enroll, w.enroll_text.text(), w.enroll_hint.text()
                self.assertEqual(text, e.said)
                self.assertEqual(how.split("。")[0], {"暗くて顔を読み取れません": "部屋を明るくしてください", "カメラが真っ暗です": "レンズのふたを開けてください"}.get(text, "眼鏡で作業するなら、かけたままで"))
                self.assertEqual(w.retry.isHidden(), not e.stuck())
                away = text in (*Enroll.DOUBTS, "カメラを見てください", "カメラに顔を映してください", "もう少しカメラに近づいてください", "向けすぎです。少し戻してください", "暗くて顔を読み取れません", "カメラが真っ暗です")
                self.assertEqual(w.enroll_view.toward, "" if away else ("", "left", "right", "down")[e.step], text)
                seen.add((text, w.retry.isHidden(), e.step))
        go([], 6, ("dim", ""))
        go(me(wide=120), 6, ("dim", ""))
        go(me(wide=120), 1)
        go(me(), 0.6)
        go(other(20.0), 12)
        go(other(20.0), 6, ("dim", "", ""))
        go([], 5, ("dim",))
        go(other(20.0), 2)
        go([], 5, ("dark",))
        go(me(20.0), 0.4)
        go(other(20.0), 1)
        go(me(45.0), 2.5)
        go(me(20.0), 0.6)
        go(me(20.0), 8)
        go(me(-20.0), 1)
        go(me(0.0), 8)
        texts = {text for text, *_ in seen}
        self.assertLessEqual({"暗くて顔を読み取れません", "カメラが真っ暗です", "もう少しカメラに近づいてください", "向けすぎです。少し戻してください", "反対です。顔を少し右へ向けてください", "もう少し下へ向けてください", *Enroll.DOUBTS[1:]}, texts)
        self.assertEqual({hidden for text, hidden, _ in seen if text == Enroll.DOUBTS[2]}, {False})

    def test_small_hitches_do_not_turn_yellow(self):
        """待ちを0.5秒にした人でも、ときどき0.25〜0.45秒引っかかるだけなら、黄色にしない。止まっている間は「いまは見張れません」と出す。"""
        import random
        dice, w = random.Random(3), self.w
        w.prefs.hold = 0.5
        w.apply()
        self.feed(20)
        warn = 0
        for _ in range(1500):
            step = dice.uniform(0.25, 0.45) if dice.random() < 0.05 else 0.083
            self.feed(step, step=step)
            warn += w.shown_state[0] == "warn"
        self.assertLess(warn, 30)
        for _ in range(5):
            self.feed(6)
            self.shift += 2
            w.refresh()
        self.assertEqual(w.shown_state[1], "映像が途切れがちです")
        self.assertIn("いまは見張れません", w.help.text())
        self.feed(1)
        self.assertIn("見張れていない時間があります", w.help.text())

    def test_crash_note_before_registration(self):
        """登録がないときは、まだ押せない「見張りを始める」を案内しない。"""
        w = self.w
        self.assertIn("見張りを始める", self.mod.fell_words(w))
        w.owner = None
        self.assertEqual(self.mod.fell_words(w), self.mod.FELL + "。")

    def test_count_comes_back_after_the_log_was_locked(self):
        """記録を一瞬読めなくても、読めるようになれば正しい数に戻る。"""
        import store
        for _ in range(3):
            store.Log().add("反応", self.w.prefs)
        log, read = store.Log(), store.Log._read
        def locked(self):
            raise PermissionError
        store.Log._read = locked
        try:
            self.assertIsNone(log.today()[0])
            self.w.log.known = self.w.log.seen = None         # 開いてから一度も読めていない
            self.w.refresh()
            self.assertEqual(self.w.today.text(), "今日のもや 記録を読めません")      # 「0回」とは言わない
        finally:
            store.Log._read = read
        self.assertEqual(log.today()[0], 3)

    def test_open_quote_does_not_hide_later_reactions(self):
        """記録に閉じない「"」があっても、あとの反応を数える。"""
        import store
        log = store.Log()
        log.add("反応", self.w.prefs)
        with log.path.open("a", encoding="utf-8", newline="") as fp:
            fp.write('2026-01-01 00:00:00,"メモ,1,2\r\n')
        log.add("反応", self.w.prefs)
        self.assertEqual(store.Log().today()[0], 2)

    def test_going_back_takes_longer_when_repeated(self):
        """途切れと戻りをくり返しても、緑と灰色が何度も替わらない。"""
        self.feed(5)
        seen = []
        for _ in range(12):
            self.greens(0.7, 0.1, lambda: [])
            for _ in range(18):
                self.feed(0.1)
                seen.append(self.w.shown_state[0])
        self.assertLessEqual(sum(a == "check" and b == "on" for a, b in zip(seen, seen[1:])), 6)

    def test_check_looks_and_reads_different(self):
        """「確かめています」は、色だけでなく、文と印の形でも見分けられる。短い間は読み上げない。"""
        import look
        color = look.mark(16, look.GRAY, False).toImage()
        self.assertNotEqual(color, look.mark(16, look.GRAY).toImage())
        self.assertEqual(look.icon("check").pixmap(16, 16).toImage(), look.icon("load").pixmap(16, 16).toImage())
        self.assertNotEqual(look.icon("check").pixmap(16, 16).toImage(), look.icon("off").pixmap(16, 16).toImage())
        told, w = [], self.w
        w.tray.showMessage = lambda *a: told.append(a[:2])
        self.feed(5)
        was = w.announced
        self.greens(1, 0.1, lambda: [])
        self.assertEqual((w.state.text(), w.announced), ("確かめています", was))
        self.assertIn("確かめています", w.tray.toolTip())
        self.assertEqual(w.tone, look.C.GRAY)
        self.assertIn(look.C.GRAY, w.panel.styleSheet())     # 緑の面は、薄れるのを待たずに消える
        old = self.mod.QSystemTrayIcon.isSystemTrayAvailable
        self.mod.QSystemTrayIcon.isSystemTrayAvailable = staticmethod(lambda: True)
        self.addCleanup(lambda: setattr(self.mod.QSystemTrayIcon, "isSystemTrayAvailable", old))
        w.close()                                        # 閉じたときも、「まだ見張っています」と言わない
        self.assertEqual(told[-1][0], "確かめています")

    def test_plan_is_emptied_behind_the_settings(self):
        self.w.resize(420, 640)
        self.w.show()
        self.see(60, 2)
        self.w.refresh()
        self.w.plan.show_people(self.w.places())
        self.assertTrue(self.w.plan.people)
        self.w.go(self.w.options)
        self.w.toggle()
        self.assertEqual(self.w.plan.people, [])
        self.w.hide()

    def test_left_enrolling_goes_back_by_itself(self):
        self.see(60, 1)
        told, self.w.tray.showMessage = [], lambda head, *_: told.append(head)
        self.w.start_enroll()
        for _ in range(7):
            self.shift += 10
            self.w.refresh()
        self.assertEqual(told, ["登録の途中です"])
        self.assertFalse(self.w.watching)
        self.shift += 300
        self.w.refresh()
        self.assertTrue(self.w.watching)

    def test_every_chosen_screen_is_covered(self):
        from PySide6.QtCore import QRect
        M = self.mod.devices.Monitor
        a, b, c = (QRect(1920 * i, 0, 1920, 1080) for i in range(3))
        self.w.mons = [M("a", "A", a, a, True, 14), M("b", "B", b, b, False, 24), M("c", "C", c, c, False, 24)]
        self.w.prefs.hide = {}
        self.assertEqual(self.w.areas(), [b, c])         # 選んでいなければ、メイン以外の全部
        self.w.prefs.hide = {"a": True, "b": False, "c": True}
        self.assertEqual(self.w.areas(), [a, c])
        self.w.prefs.hide = {"a": False, "b": False, "c": False}
        self.assertTrue(self.w.areas())                  # 少なくとも1台にはかける

    def test_fog_hides_without_blur(self):
        """ぼかせないPCでは、塗りつぶして隠す。"""
        self.see(0, 6)
        self.shift += 5
        sheet = self.w.mist.sheets[0]
        sheet.blurred, sheet.veil = False, None
        self.assertEqual(sheet.grab().toImage().pixelColor(5, 5).alpha(), 255)

    def test_fog_turns_solid_at_once_when_blur_stops(self):
        """もやの間に透明効果が切れたら、0.1秒ほどで塗りつぶす。1秒ごとの点検を待たない。"""
        import time
        import mist
        ready, mist.glass = [True], lambda: ready[0]
        real, mist.accent = mist.accent, lambda *a: True
        self.addCleanup(lambda: setattr(mist, "accent", real))
        self.see(0, 6)
        sheet = self.w.mist.sheets[0]
        self.assertTrue(sheet.blurred)
        ready[0], began = False, time.perf_counter()
        while sheet.blurred and time.perf_counter() - began < 2:
            self.qt.processEvents()
        self.assertLess(time.perf_counter() - began, 0.5)
        self.assertEqual(sheet.grab().toImage().pixelColor(5, 5).alpha(), 255)
        self.w.mist.hide()
        self.assertFalse(self.w.mist.eye.isActive())

    def test_no_bare_line_at_the_edge(self):
        """拡大率の端数で足りない画面だけ、もやを1つ広げる。"""
        from types import SimpleNamespace
        from PySide6.QtCore import QRect
        import mist
        was = mist.pixels, mist.QGuiApplication
        self.addCleanup(lambda: (setattr(mist, "pixels", was[0]), setattr(mist, "QGuiApplication", was[1])))
        for real, scale, logical, want in (((1920, 1080), 2.25, (853, 480), (854, 480)), ((1366, 768), 2.25, (607, 341), (607, 342)), ((2256, 1504), 1.75, (1289, 859), (1289, 860)),
                                           ((1920, 1080), 1.25, (1536, 864), (1536, 864)), ((2560, 1440), 1.5, (1707, 960), (1707, 960)), (None, 2.25, (853, 480), (853, 480))):
            mist.pixels = lambda area: real
            mist.QGuiApplication = SimpleNamespace(screenAt=lambda p: SimpleNamespace(devicePixelRatio=lambda: scale))
            got = mist.whole(QRect(1920, 0, *logical))
            self.assertEqual((got.x(), got.y(), got.width(), got.height()), (1920, 0, *want), (real, scale))

    def test_sudden_stop_is_noticed(self):
        a = self.mod.Running()
        self.assertFalse(a.fell)
        self.mod.faulthandler.disable()
        a.file.close()                                   # 終わりの片付けをせずに止まった
        b = self.mod.Running()
        self.assertTrue(b.fell)
        b.done()
        c = self.mod.Running()
        self.assertFalse(c.fell)
        c.done()

    def test_waiting_can_be_stopped(self):
        self.w.halt()
        self.w.found = []
        self.w.begin((0.0, False, [], False, False, ""))
        self.assertEqual(self.w.main.text(), "待つのをやめる")
        self.assertTrue(self.w.main.isEnabled())
        self.w.press_main()
        self.w.found = [("a", "A")]
        self.w.refresh()
        self.qt.processEvents()
        self.assertFalse(self.w.watching)

    def test_log_can_be_erased_after_the_face(self):
        a, old = self.mod, self.mod.Window.ask
        a.Window.ask = lambda *_: True
        try:
            self.w.log.add("反応", self.w.prefs)
            self.w.kept = self.w.held()
            self.w.forget()
            self.assertIsNone(self.w.kept)
            self.assertTrue(self.w.left.isVisibleTo(self.w.welcome))
            self.w.clear_log()
            self.assertFalse(self.w.log.path.exists())
            self.assertFalse(self.w.left.isVisibleTo(self.w.welcome))
        finally:
            a.Window.ask = old

    def test_ignoring_oneself_is_explained(self):
        self.see(None, 1)
        self.w.judge.ignored = []
        self.see(0, 6)
        self.w.mark_wrong()
        import time
        for _ in range(80):                              # 登録した本人が見つからず、無視した人だけが映る
            self.shift += 0.1
            self.w.on_frame(self.w.camera.run_id, time.monotonic(), [self.face(0, 400, 150, 1)], None, (1920, 1080, "", True))
        self.w.refresh()
        self.assertIn("取り消す", self.w.detail.text())

    def test_starts_when_the_camera_comes(self):
        self.w.halt()
        self.w.found = []
        self.w.begin((0.0, False, [], True, False, ""))
        self.assertFalse(self.w.watching)
        self.w.found = [("a", "A")]
        self.w.refresh()
        self.qt.processEvents()
        self.assertTrue(self.w.watching)
        self.assertTrue(self.w.fell)
        self.w.halt()
        self.assertFalse(self.w.waiting)                 # 止めたのに、また始めない

    def test_far_person_seen_again_is_still_ignored(self):
        self.see(0, 6, who=None)                         # 遠くて、顔を覚えられない人
        self.see(None, 2)
        self.see(0, 0.5, who=None)
        self.w.mark_wrong()
        self.see(0, 8, who=None)
        self.assertFalse(self.w.mist.shown)

    def test_camera_place_can_be_chosen(self):
        """名前で見分けられない外付けカメラ。場所を選ぶと、ノートの画面の側へ見張る向きが広がり、選んだ物は残る。"""
        from PySide6.QtCore import QRect
        import store
        w, make = self.w, lambda k, x, main, inside: self.mod.devices.Monitor(k, k, QRect(x, 0, 1920, 1080), QRect(x, 0, 1920, 1080), main, 14, "" if main else "左", inside=inside)
        w.mons, w.found, w.using = [make("内蔵画面", -1920, False, True), make("外付け", 0, True, False)], [("a", "USB Camera")], "a"
        w.show_monitors()
        self.assertEqual((w.settings.left, w.settings.right), (0, 0))         # 内蔵画面の上とみなしている
        w.advise("off")
        self.assertIn("どの画面の上にあるか", w.tip.text())
        w.spots.setCurrentIndex(w.spots.findData("外付け"))
        self.assertGreater(w.settings.left, 0)
        w.advise("off")
        self.assertNotIn("どの画面の上にあるか", w.tip.text())
        self.assertEqual(store.Prefs.load().spots, {"a": "外付け"})
        w.spots.setCurrentIndex(0)
        self.assertEqual((w.settings.left, w.prefs.spots), (0, {}))

    def test_chosen_camera_moves_to_another_port(self):
        """差し口を替えて印だけが変わったカメラは、場所ごと引き継ぐ。同じ名前が2台あるときは、決めつけない。"""
        w = self.w
        w.prefs.camera, w.prefs.camera_name, w.prefs.spots = "x1", "USB Camera", {"x1": "m"}
        w.found = [("a", "A"), ("x2", "USB Camera"), ("x3", "USB Camera")]
        w.adopt()
        self.assertEqual(w.prefs.camera, "x1")
        w.prefs.pairs = {}
        w.found = w.found[:2]
        w.adopt()
        self.assertEqual((w.prefs.camera, w.prefs.spots), ("x2", {"x2": "m"}))

    def test_camera_place_follows_home_and_office(self):
        """家と会社で、同じカメラを別の画面に付ける。選んだ組を覚えていて、行き来しても外れない。"""
        w, told = self.w, []
        w.tray.showMessage = lambda *a: told.append(a[0])
        w.found, w.prefs.camera = [("a", "USB Camera")], "a"
        w.mons = [w.mons[0], self.mod.devices.Monitor("家", "外付け", w.mons[0].area, w.mons[0].box, False, 24, "左")]
        for key in ("家", "会社"):
            w.mons[1].key = key
            w.show_spots()
            w.pick_spot(key)
        for key in ("家", "会社", "家"):
            w.mons[1].key = key
            self.old[5](w)
            self.assertEqual(w.spot("a", "USB Camera"), key)
        self.assertEqual(told, ["カメラの場所を確かめてください"])
        self.assertEqual(self.mod.Prefs.load().seats, {"USB Camera@家": "家", "USB Camera@会社": "会社"})
        w.pick_spot("")
        self.assertEqual((w.prefs.spots, w.prefs.seats), ({}, {}))

    def test_one_of_two_same_cameras_is_not_taken_over(self):
        w = self.w
        w.prefs.camera, w.prefs.camera_name = "x1", "C270"
        w.found = [("x1", "C270"), ("x2", "C270")]
        w.adopt()
        w.found = w.found[1:]
        w.adopt()
        self.assertEqual(w.prefs.camera, "x1")

    def test_camera_changed_while_enrolling_keeps_its_name(self):
        w = self.w
        w.prefs.camera, w.prefs.camera_name = "x1", "A"
        w.found, w.using = [("x1", "A"), ("x2", "B")], "x1"
        w.start_enroll = lambda: None
        w.next_camera()
        self.assertEqual((w.prefs.camera, w.prefs.camera_name), ("x2", "B"))

    def test_small_thing_taken_for_a_face_is_not_a_doubtful_self(self):
        """毛布などが小さい顔に見えても「自分か分かりません」にしない。比べられる大きさや、自分だった人なら出す。"""
        w = self.w
        w.pace, w.me_at, w.on_at = 0.1, 0.0, 0.0
        def shown(width, **k):
            w.weak, w.want, w.want_at = "", "", 0.0
            w.judge.tracks = [Track(Face(400.0, 600.0, width), 100.0, **{"born": 0.0, **k})]
            for n in range(5):
                w.weakness(100.0 + n)
            return w.weak
        self.assertEqual(shown(55.0), "lost")
        self.assertEqual(shown(59.0), "lost")
        self.assertEqual(shown(60.0), "check")
        self.assertEqual(shown(60.0, born=99.0), "lost")         # 映ったばかりの、大きくない顔
        self.assertEqual(shown(80.0, born=99.0), "check")
        self.assertEqual(shown(55.0, maybe=True), "check")
        self.assertEqual(shown(55.0, who="other", ids=[0.0]), "other")
        self.assertEqual(shown(55.0, who="other"), "lost")       # 本人といっしょに映っただけの毛布
        w.judge._skipped, was = lambda t: t.who == "me", w.judge._skipped
        w.weak, w.want, w.want_at = "", "", 0.0                  # 「まちがい」で無視した自分と、毛布
        w.judge.tracks = [Track(Face(900.0, 600.0, 300.0), 100.0, who="me"), Track(Face(400.0, 600.0, 55.0), 100.0)]
        for n in range(5):
            w.weakness(100.0 + n)
        self.assertEqual(w.weak, "skip")
        w.judge._skipped = was
        w.weak, w.want, w.want_at, seen = "", "", 0.0, []
        t = Track(Face(400.0, 600.0, 55.0), 100.0, born=0.0)               # 幅が境目を行き来しても、表示は行き来しない
        w.judge.tracks = [t]
        for n in range(200):
            t.face.w = 63.0 if n % 20 < 10 else 57.0
            w.weakness(200.0 + n)
            seen.append(w.weak)
        self.assertLessEqual(sum(a != b for a, b in zip(seen, seen[1:])), 1)

    def test_shaking_thing_does_not_flip_the_words(self):
        """だれもいない席で、毛布が途切れながら大きく揺れても、文が行き来しない。大きく映った人と、続けて映る人の文は出す。"""
        import time
        w, r, seen = self.w, random.Random(3), []
        def go(faces, seconds):
            for n in range(int(seconds * 10)):
                self.shift += 0.1
                w.on_frame(w.camera.run_id, time.monotonic(), faces(), None, (1920, 1080, "", True))
                if n % 5 == 4:
                    w.refresh()
                    seen.append(w.shown_state[1])
        on = [False]
        def cloth():                                     # 平均3秒続けて映り、7秒消える
            on[0] = r.random() > 1 / 30 if on[0] else r.random() < 1 / 70
            return [Face(384 + r.uniform(-65, 65), 648 + r.uniform(-30, 30), r.gauss(62, 4))] * on[0]
        self.feed(5)
        go(cloth, 600)
        self.assertLessEqual(sum(a != b for a, b in zip(seen, seen[1:])), 3)
        self.assertEqual(seen[-1], "自分が映っていません")
        self.assertGreater(w.small_at, time.monotonic() - 60)    # 比べられる幅でも、小さい顔が映っていたことは覚えておく
        go(lambda: [self.face(30, 1400, 90, None)], 3)           # 大きく映った人は、待たせない
        self.assertEqual(seen[-1], "自分か分かりません")
        go(lambda: [], 5)
        self.assertEqual(seen[-1], "自分が映っていません")
        go(lambda: [self.face(30, 1400, 70, None)], 19)          # 遠くても、続けて映る人
        self.assertEqual(seen[-1], "自分か分かりません")
        n = len(seen)
        for _ in range(5):                                       # その人が1秒ずつ抜けても、行き来しない
            go(lambda: [], 1)
            go(lambda: [self.face(30, 1400, 70, None)], 5)
        self.assertEqual(set(seen[n:]), {"自分か分かりません"})

    def test_small_watcher_is_not_called_fine(self):
        """小さい顔が映っている間は、「このままで大丈夫です」と知らせない。だれもいなければ、知らせる。"""
        w = self.w
        w.isVisible, w.pace = lambda: False, 0.1
        for faces, word in (([Track(Face(400.0, 600.0, 55.0), 100.0)], "反応しないことがあります"), ([], "このままで大丈夫です")):
            told = []
            w.tray.showMessage = lambda *a: told.append(a[1])
            w.weak_told, w.weak, w.want, w.me_at, w.on_at, w.small_at, w.judge.tracks = {}, "", "", 0.0, 0.0, -1e9, faces
            for n in range(30):
                w.weakness(1000.0 + n)
            self.assertEqual(len(told), 1)
            self.assertIn(word, told[0])

    def test_same_weakness_is_told_twice_at_most(self):
        w, told = self.w, []
        w.tray.showMessage = lambda *a: told.append(a[0])
        w.isVisible = lambda: False
        w.judge.tracks, w.pace, w.me_at, w.on_at = [], 0.1, 0.0, 0.0
        for n in range(3 * 3600):
            w.weakness(1000.0 + n)
        self.assertEqual(len(told), 2)
        told.clear()
        w.isVisible, w.isMinimized, w.isActiveWindow = lambda: True, lambda: False, lambda: False
        w.weak_told, w.weak, w.want = {}, "", ""
        for n in range(3600):                            # ほかの窓の後ろ。75秒いて20秒映らない、のくり返し
            now = 90000.0 + n
            w.me_at = now if n % 95 < 75 else w.me_at
            w.weakness(now)
        self.assertTrue(1 <= len(told) <= 4, told)
        told.clear()
        w.weak_told, w.weak, w.want = {}, "", ""
        for n in range(6180):                            # 40分の離席、3分戻る、また映らなくなる
            now = 93600.0 + n
            w.me_at = now if 2400 <= n < 2580 else w.me_at
            w.weakness(now)
            if n == 2580:
                self.assertEqual(len(told), 2)
        self.assertEqual(len(told), 3)
        w.isActiveWindow, w.me_at = lambda: True, 0.0    # 窓が前にあれば、見出しで分かる
        w.weak_told = {}
        told.clear()
        for n in range(600):
            w.weakness(199000.0 + n)
        self.assertEqual(told, [])

    def test_only_camera_in_another_port_keeps_its_place(self):
        """カメラが1台だけの人は、カメラを選んでいない。差し口が替わっても、名前で場所を引き継いで知らせる。"""
        w, told = self.w, []
        w.tray.showMessage = lambda *a: told.append(a[0])
        w.mons = [w.mons[0], self.mod.devices.Monitor("横", "外付け", w.mons[0].area, w.mons[0].box, False, 24, "左")]
        w.found, w.prefs.camera = [("p1", "C270")], ""
        w.show_spots()
        w.pick_spot("横")
        w.found = [("p2", "C270")]
        self.old[5](w)
        self.assertEqual((w.spot("p2", "C270"), told), ("横", ["カメラの場所を確かめてください"]))
        w.spot_told = None                               # 開き直しても、くり返し知らせない
        self.old[5](w)
        self.assertEqual(len(told), 1)
        w.prefs.pairs = {"C270": True}
        self.assertEqual(w.spot("p3", "C270"), "")
        w.found = [("p3", "C270")]                       # 同じ名前が2台ある人には、決めつけずに、選んでもらう
        w.using = "p3"
        self.assertTrue(w.lost_spot())

    def test_camera_is_not_called_connected_before_a_picture_comes(self):
        w, told = self.w, []
        w.tray.showMessage = lambda *a: told.append(a[0])
        self.see(None, 1)
        w.names = {"a": "C270", "a2": "C270"}
        w.on_fail(w.camera.run_id, "途切れ")
        w.launch = lambda: (setattr(w, "using", "a2"), self.mod.Camera.start(w.camera, "a2"))
        w.using = "a"
        w.try_again()
        w.refresh()
        self.assertNotIn("カメラがつながりました", told)
        w.on_prepared(w.camera.run_id)
        for _ in range(12):
            self.see(None, 1)
            w.refresh()
        self.assertEqual(w.shown_state[0], "on")
        self.assertEqual(told.count("カメラがつながりました"), 1)

    def test_screen_changed_while_watching_asks_for_the_place(self):
        w, told, make = self.w, [], lambda k, inside: self.mod.devices.Monitor(k, k, self.w.mons[0].area, self.w.mons[0].box, not inside, 24, "左" if inside else "", inside=inside)
        w.tray.showMessage = lambda *a: told.append(a[0])
        screens = [make("内蔵", True), make("家", False)]
        old, self.mod.devices.monitors = self.mod.devices.monitors, lambda: list(screens)
        self.addCleanup(setattr, self.mod.devices, "monitors", old)
        w.scan = lambda wait: w.found
        w.found, w.using = [("a", "USB Camera")], "a"
        self.old[4](w)
        w.pick_spot("家")
        told.clear()
        screens[1] = make("会社", False)
        for _ in range(3):
            self.old[4](w)
        self.assertEqual(told.count("カメラの場所を確かめてください"), 1)

    def test_missing_chosen_camera_is_told(self):
        w, told = self.w, []
        w.tray.showMessage = lambda *a: told.append(a[0])
        w.prefs.camera, w.found = "外付け", [("a", "A")]
        for _ in range(2):
            self.assertEqual(self.old[5](w), "a")
        self.assertEqual(told, ["選んだカメラが見つかりません"])
        w.advise("on")
        self.assertIn("ほかのカメラ", w.tip.text())
        self.assertFalse(w.tip.isHidden())
        w.found = [("a", "A"), ("外付け", "B")]
        w.advise("on")
        self.assertIn("つながりました", w.tip.text())

    def test_chosen_camera_in_the_list_is_not_called_missing(self):
        """見張りの途中で、選んだカメラが戻った。または、読めなかった前の設定を、あとから読めた。そのあと画面をつなぎ直す。"""
        w, told, both = self.w, [], [("a", "A"), ("外付け", "B")]
        w.tray.showMessage = lambda *a: told.append(a[0])
        self.see(None, 1)
        w.using, w.prefs.camera, w.found = "a", "外付け", both
        w.warn_camera()
        self.assertNotIn("選んだカメラが見つかりません", told)
        for found in ([("a", "A")], both, [("a", "A")]):         # 抜けたときは1回だけ言う。使うカメラが同じなら、くり返さない
            w.found = found
            w.warn_camera()
            self.assertEqual(told.count("選んだカメラが見つかりません"), 1)

    def test_laptop_opened_too_far_is_not_green(self):
        """自分は映像の下の端に映っているが、後ろの席は映らない角度。"""
        import time
        w = self.w
        def sit(y, seconds):
            for _ in range(int(seconds * 10)):
                self.shift += 0.1
                f = self.face(0, 960, 300, 0)
                f.y = y
                w.on_frame(w.camera.run_id, time.monotonic(), [f], None, (1920, 1080, "", True))
                w.refresh()
        w.mons[0].inside = True
        sit(500, 6)
        self.assertEqual(w.weak, "")
        sit(960, 6)
        self.assertEqual(w.weak, "tilt")
        w.toggle_rest()                                  # 休んでいる間に席を立った。前の角度のことを言わない
        self.shift += 60
        w.toggle_rest()
        for n in range(80):
            self.shift += 0.1
            w.on_frame(w.camera.run_id, time.monotonic(), [], None, (1920, 1080, "", True))
            w.refresh()
            self.assertNotEqual(w.weak, "tilt", n)
        self.assertEqual(w.weak, "lost")
        sit(500, 6)
        self.assertEqual(w.weak, "")
        w.mons[0].inside = False                         # 高い所に置いた外付けカメラ
        sit(960, 6)
        self.assertEqual(w.weak, "")

    def test_window_comes_back_from_a_missing_screen(self):
        from PySide6.QtWidgets import QApplication
        self.w.move(9000, 300)
        self.w.close()
        self.w.open()
        self.assertTrue(QApplication.primaryScreen().availableGeometry().contains(self.w.frameGeometry().topLeft()))

    def test_chosen_camera_is_used_before_the_list_arrives(self):
        self.w.found, self.w.prefs.camera = None, "b"
        self.assertEqual(self.old[5](self.w), "b")

    def test_front_face_is_harder_to_match_with_side_views(self):
        """左右を向いて登録した数値は、別人の正面の顔と似やすい。"""
        from owner import Owner
        front, side = np.eye(512)[0], np.eye(512)[1]
        o = Owner([front] * 6 + [side] * 12 + [front] * 6)
        near = 0.42 * side + (1 - 0.42 ** 2) ** 0.5 * np.eye(512)[2]
        self.assertAlmostEqual(o.match(near, 0), 0.35, 3)
        self.assertAlmostEqual(o.match(near, 25), 0.42, 3)
        self.assertAlmostEqual(o.match(front, 0), 1.0, 3)

    def test_five_minutes_tells_the_truth(self):
        """登録を放っておいて見張りに戻るとき、カメラが使えないなら、戻ったと言わない。"""
        told, self.w.tray.showMessage = [], lambda head, text, *_: told.append(text)
        for broken in (False, True):
            self.see(60, 1)
            self.w.start_enroll()
            self.w.enroll_view.failed = broken
            self.shift += 301
            self.w.camera.stop_event = None if broken else self.w.camera.stop_event
            self.w.refresh()
            self.assertIn("つなぎ直しています" if broken else "見張りに戻ります", told[-1])

    def test_fog_that_fails_is_tried_again(self):
        """もやを出せなかったのに、出ていることにしない。"""
        import mist
        real, fail = mist.Sheet.show, [1]
        def show(s):
            if fail[0]:
                fail[0] -= 1
                raise RuntimeError
            real(s)
        mist.Sheet.show = show
        self.addCleanup(lambda: setattr(mist.Sheet, "show", real))
        self.see(0, 5)
        self.assertTrue(self.w.mist.shown and all(s.isVisible() for s in self.w.mist.sheets))
        self.assertEqual(self.w.log.today()[0], 1)
        self.w.mist.sheets[0].hide()                     # ほかの何かに隠された
        self.w.mist._tend()
        self.assertTrue(self.w.mist.sheets[0].isVisible())
        self.w.mist.hide()
        fail[0] = 999
        self.w.judge.tracks, self.w.judge.mist = [], False
        self.see(60, 2)
        self.see(0, 6)
        self.assertFalse(self.w.watching)                # 出せないままなら、止めて知らせる
        self.assertIn("止まりました", self.w.state.text())

    def test_one_error_while_cleaning_does_not_stop_the_watch(self):
        import mist
        import look
        def once(where, name):
            real, left = getattr(where, name), [1]
            def act(*a, **k):
                if left[0]:
                    left[0] = 0
                    raise RuntimeError
                return real(*a, **k)
            setattr(where, name, act)
            return lambda: setattr(where, name, real)
        for where, name in ((mist.Keys, "drop"), (mist.Sheet, "leave"), (look.View, "clear"), (self.mod.devices, "choose"), (self.mod.Window, "launch")):
            self.w.halt()
            self.w.start()
            self.w.on_prepared(self.w.camera.run_id)
            self.see(0, 5)
            self.assertTrue(self.w.mist.shown, name)
            old = list(self.w.mist.sheets)
            back = once(where, name)
            for act in (lambda: self.w.on_fail(self.w.camera.run_id, self.mod.BUSY), self.w.try_again):
                try:
                    act()
                except RuntimeError:
                    pass
            self.assertTrue(self.w.reconnect, name)
            self.w.fog_until = 0.0
            self.w.refresh()
            self.assertFalse(self.w.mist.shown, name)
            self.assertTrue(self.w.reconnect, name)
            self.assertTrue(all(x in mist.LEAVING or not x.isVisible() for x in old), name)      # 窓が残らない
            self.w.try_again()
            self.assertTrue(self.w.camera.running, name)
            back()

    def two(self, *names, main=0):
        from PySide6.QtCore import QRect
        d = self.mod.devices
        g = [QRect(1920 * i, 0, 1920, 1080) for i in range(len(names))]
        return [d.Monitor(n, n, g[i], g[i], i == main, 24) for i, n in enumerate(names)]

    def swap(self, *names, main=0):
        d, real = self.mod.devices, self.mod.devices.monitors
        self.addCleanup(lambda: setattr(d, "monitors", real))
        d.monitors = lambda: self.two(*names, main=main)
        self.mod.Window.look_around = self.old[4]        # 本物のほうを使う
        self.w.scan = lambda wait: self.w.found
        self.w.look_around()
        self.w.refresh()

    def test_plugging_in_does_not_uncover(self):
        """ノートPCで見張っている途中に外付けをつないでも、ノートの画面を守り続ける。"""
        said = []
        self.w.tray.showMessage = lambda *a: said.append(a[0])
        self.w.halt()
        self.swap("内蔵")
        self.w.start()
        self.w.on_prepared(self.w.camera.run_id)
        self.see(60, 1)
        self.swap("内蔵", "外付け")
        self.assertEqual(self.w.hiding(), {"内蔵", "外付け"})
        self.assertFalse(said)
        self.assertTrue(all(c.isChecked() for c in self.w.checks.values()))
        self.swap("内蔵")
        self.swap("外付け", "内蔵")                        # 外付けがメインになる
        self.assertEqual(self.w.hiding(), {"内蔵", "外付け"})
        self.swap("別", "内蔵")
        self.assertEqual(self.w.hiding(), {"内蔵"})
        self.assertEqual(said, ["もやがかからない画面があります"])
        self.w.pick_monitor("別")                         # 本人が選べば、そのとおり
        self.w.pick_monitor("内蔵")
        self.assertEqual(self.w.hiding(), {"別"})

    def test_blinking_second_screen_does_not_cover_the_main(self):
        """サブだけにかけている人の、サブが一瞬切れても、戻ればサブだけにかける。"""
        said = []
        self.w.halt()
        self.swap("主", "副")
        self.w.start()
        self.w.on_prepared(self.w.camera.run_id)
        self.see(60, 1)
        self.w.tray.showMessage = lambda *a: said.append(a[0])
        self.swap("主")
        self.assertEqual(self.w.hiding(), {"主"})
        self.swap("主", "副")
        self.assertEqual(self.w.hiding(), {"副"})
        self.assertEqual(said, [])                       # もとに戻っただけ。ふたを開けるたびに知らせない

    def test_fog_stays_while_the_camera_is_cut(self):
        self.see(0, 5)
        self.assertTrue(self.w.mist.shown)
        self.w.on_fail(self.w.camera.run_id, self.mod.BUSY)
        self.assertTrue(self.w.mist.shown and self.w.reconnect)
        self.w.try_again()
        self.w.on_prepared(self.w.camera.run_id)
        self.see(0, 4)
        self.assertTrue(self.w.mist.shown and not self.w.reconnect)
        self.w.on_fail(self.w.camera.run_id, self.mod.BUSY)
        self.w.fog_until = 0.0                           # 15秒たっても、つながらない
        self.w.refresh()
        self.assertFalse(self.w.mist.shown)

    def test_fog_after_a_cut_clears_when_nobody_looks(self):
        self.see(0, 5)
        self.w.on_fail(self.w.camera.run_id, self.mod.BUSY)
        self.w.try_again()
        self.w.on_prepared(self.w.camera.run_id)
        self.see(60, 9)          # 確かめるのに約3秒、見ている人がいないかに3秒
        self.assertFalse(self.w.mist.shown)

    def test_late_settings_reach_the_window(self):
        self.late(False)

    def test_late_settings_reach_the_window_on_a_change(self):
        self.late(True)

    def late(self, direct):
        """読めなかった前の設定を読めたら、保存だけでなく、画面と見張りにも戻す。"""
        import store
        path = store.DATA / "settings.json"
        store.Prefs(hide={"n": True}, hold=4.0, need_live=False, autostart=True).save()
        real = Path.read_text
        def busy(p, *a, **k):
            if p == path:
                raise PermissionError
            return real(p, *a, **k)
        Path.read_text = busy
        try:
            self.w.prefs = store.Prefs.load()
            self.w.change("need_live", True)             # 初めの値と同じでも、本人が触った物は残す
            self.assertFalse(self.w.unkept)
            self.assertTrue(store.Prefs.locked)
        finally:
            Path.read_text = real
        self.w.change("yaw", 20.0) if direct else self.w.save_again()
        p = self.w.prefs
        self.assertEqual((p.hide, p.hold, p.need_live, p.autostart), ({"n": True}, 4.0, True, True))
        self.assertEqual((self.w.hold.value(), self.w.settings.hold, self.w.auto_check.isChecked(), self.w.live_check.isChecked()), (40, 4.0, True, True))
        self.assertFalse(store.Prefs.merged or store.Prefs.locked)
        self.assertFalse(p.broken)                       # 前の設定に戻ったのに、「設定も初めに戻しました」と言い続けない

    def test_busy_registration_is_not_called_unusable(self):
        import owner
        path, load = Path(self.mod.SAVE), self.old[3].__get__(None, owner.Owner)
        owner.Owner([[1.0] + [0.0] * 511]).save(path)
        real = Path.read_bytes
        left = [2]
        def busy(p):
            if left[0]:
                left[0] -= 1
                raise PermissionError
            return real(p)
        Path.read_bytes = busy
        try:
            load(path)
            self.assertFalse(owner.Owner.busy)
            left[0] = 99
            self.assertIsNone(load(path))
            self.assertTrue(owner.Owner.busy)
        finally:
            Path.read_bytes = real
            owner.Owner.busy = False

    def test_plugging_in_while_stopped_does_not_uncover(self):
        said = []
        self.w.halt()
        self.swap("内蔵")
        self.w.start()
        self.w.on_prepared(self.w.camera.run_id)
        self.see(60, 1)
        self.w.halt()
        self.swap("内蔵", "外付け")
        self.w.start()
        self.assertEqual(self.w.hiding(), {"内蔵", "外付け"})
        self.w.halt()
        self.w.tray.showMessage = lambda *a: said.append(a[0])
        self.swap("別", "内蔵")                            # 新しい画面がメイン。止めている間は言わず、始めたら知らせる
        self.assertFalse(said)
        self.w.start()
        self.assertEqual(said, ["もやがかからない画面があります"])
        self.w.refresh()
        self.assertEqual(len(said), 1)

    def test_same_model_screens_are_all_covered_when_one_leaves(self):
        """製造番号のない同じ型。左を抜くと右が左の印になるので、選び直すまでかける。"""
        self.swap("内蔵", "X", "X#2")
        self.w.prefs.hide = {"内蔵": True, "X": False, "X#2": True}
        self.assertEqual(self.w.hiding(), {"内蔵", "X#2"})
        self.swap("内蔵", "X")
        self.assertEqual(self.w.hiding(), {"内蔵", "X"})
        self.swap("内蔵", "X", "X#2")
        self.assertEqual(self.w.hiding(), {"内蔵", "X#2"})
        self.swap("内蔵", "X")
        self.w.pick_monitor("X")
        self.assertEqual(self.w.hiding(), {"内蔵"})

    def test_fog_waits_until_a_facing_person_is_checked(self):
        """途切れて戻ったあと、まだ本物と確かめていない人がこちらを向いている間は晴らさない。"""
        self.see(0, 5)
        self.w.settings.need_live = True
        self.w.on_fail(self.w.camera.run_id, self.mod.BUSY)
        self.w.try_again()
        self.w.on_prepared(self.w.camera.run_id)
        for _ in range(11):
            self.see(0, 1)
            self.assertTrue(self.w.mist.shown)
        self.see(0, 6)                                   # いつまでも確かめられない顔(写真など)では、残し続けない
        self.assertFalse(self.w.mist.shown)

    def test_repeated_cuts_do_not_stretch_the_fog(self):
        self.see(0, 5)
        left = 0
        for _ in range(8):
            self.w.on_fail(self.w.camera.run_id, self.mod.BUSY)
            self.w.try_again()
            self.w.on_prepared(self.w.camera.run_id)
            self.see(60, 4)                              # もうだれも見ていない
            self.w.refresh()
            left += 4 * self.w.mist.shown
        self.assertLessEqual(left, 16)

    def test_trial_works_while_the_camera_is_away(self):
        self.see(60, 1)
        self.w.on_fail(self.w.camera.run_id, self.mod.BUSY)
        self.shift += 20
        self.w.mist.show(self.w.areas(), test=True)
        self.w.refresh()
        self.assertTrue(self.w.mist.shown)
        self.w.mist.hide()

    def test_camera_really_opened_is_told(self):
        said = []
        self.w.tray.showMessage = lambda *a: said.append(a[:2])
        self.w.using = "a"
        self.w.camera.real = (self.w.camera.run_id, "b", "B")
        self.see(60, 1)
        self.w.refresh()
        self.assertEqual((self.w.using, said), ("b", [("別のカメラで見張ります", "カメラ: B")]))

    def test_moved_fog_goes_back(self):
        self.see(0, 5)
        s = self.w.mist.sheets[0]
        s.move(300, 300)
        self.w.mist._tend()
        self.assertEqual(s.geometry(), self.w.areas()[0])

    def test_changes_stay_when_only_writing_fails(self):
        import store
        real, path = store.os.replace, store.DATA / "settings.json"
        store.Prefs().save()
        store.Prefs.locked, store.Prefs.touched = True, {"hold"}
        self.w.prefs.hold = 3.0
        def fail(*a):
            raise PermissionError
        store.os.replace = fail
        try:
            self.w.save_again()
        finally:
            store.os.replace = real
        self.assertTrue(self.w.unkept)
        self.w.save_again()
        self.assertFalse(self.w.unkept)
        self.assertEqual(store.Prefs.load().hold, 3.0)

    def test_old_choice_does_not_uncover_in_a_new_place(self):
        """机で「内蔵はかけない」と選んだ人が、外でノートだけで見張り、知らない画面につなぐ。"""
        said = []
        self.w.halt()
        self.w.prefs.hide = {"内蔵": False, "机の": True}
        self.swap("内蔵")
        self.w.start()
        self.w.on_prepared(self.w.camera.run_id)
        self.see(60, 1)
        self.w.tray.showMessage = lambda *a: said.append(a[0])
        self.swap("内蔵", "会議室")
        self.assertEqual(self.w.hiding(), {"内蔵", "会議室"})
        self.assertFalse(said)
        self.w.pick_monitor("内蔵")                       # ここでも要らないと選べば、外す
        self.assertEqual(self.w.hiding(), {"会議室"})
        self.swap("内蔵", "会議室", "もう1台")
        self.assertEqual(self.w.hiding(), {"会議室", "もう1台"})

    def test_known_desk_keeps_the_choice_but_tells(self):
        said = []
        self.w.halt()
        self.w.prefs.hide = {"内蔵": False, "机の": True}
        self.swap("内蔵")
        self.w.start()
        self.w.on_prepared(self.w.camera.run_id)
        self.see(60, 1)
        self.w.tray.showMessage = lambda *a: said.append(a[0])
        self.swap("内蔵", "机の")
        self.assertEqual(self.w.hiding(), {"机の"})        # この組み合わせで選んだとおり
        self.assertEqual(said, ["もやがかからない画面があります"])

    def test_replugging_tells_what_was_uncovered(self):
        """一度も選んでいない人。外付けを抜いてしばらく使い、挿し直すと内蔵が外れるので、知らせる。"""
        said = []
        self.w.halt()
        self.swap("内蔵", "外付け")
        self.w.start()
        self.w.on_prepared(self.w.camera.run_id)
        self.see(60, 1)
        self.w.tray.showMessage = lambda *a: said.append(a[:2])
        self.shift += 60
        self.swap("内蔵")
        self.see(60, 20)
        self.swap("内蔵", "外付け")
        self.assertEqual(len(said), 1)
        self.assertIn("「内蔵」", said[0][1])

    def test_two_changes_in_a_row_keep_the_notice(self):
        said = []
        self.w.halt()
        self.w.prefs.hide = {"内蔵": False, "一": True, "二": True}
        self.swap("内蔵")
        self.w.start()
        self.w.on_prepared(self.w.camera.run_id)
        self.see(60, 1)
        self.w.halt()
        self.w.tray.showMessage = lambda *a: said.append(a[:2])
        self.shift += 60
        self.swap("内蔵", "一")
        self.swap("内蔵", "一", "二")
        self.assertFalse(said)
        self.w.start()
        self.assertEqual(len(said), 1)
        self.assertIn("「内蔵」", said[0][1])

    def test_one_of_two_same_screens_at_the_start(self):
        self.w.halt()
        self.w.prefs.hide = {"内蔵": True, "X": False, "X#2": True}
        self.w.twins = {}
        self.swap("内蔵", "X")
        self.assertEqual(self.w.hiding(), {"内蔵", "X"})

    def test_pick_while_settings_are_locked_keeps_the_others(self):
        import store
        store.Prefs(hide={"a": True, "b": True, "c": True}).save()
        self.swap("a", "b", "c")
        self.w.prefs = store.Prefs()
        store.Prefs.locked, store.Prefs.touched, store.Prefs.picked = True, set(), set()
        self.w.stay = {}
        real = store.Prefs.save
        def fail(p):
            raise OSError
        store.Prefs.save = fail
        try:
            self.w.pick_monitor("c")
        finally:
            store.Prefs.save = real
        self.w.save_again()
        self.assertEqual(self.w.prefs.hide, {"a": True, "b": True, "c": False})

    def test_stale_green_is_not_left(self):
        """表示を直せないとき、緑の「見張り中」を残さない。"""
        self.see(60, 2)
        self.w.refresh()
        self.assertEqual(self.w.shown_state[0], "on")
        real = self.w.advise
        def fail(*a):
            raise RuntimeError
        self.w.advise = fail
        self.w.refresh()
        self.assertEqual(self.w.shown_state[0], "alert")
        self.assertIn("更新できません", self.w.state.text())
        self.see(0, 5)
        self.assertTrue(self.w.mist.shown)               # 表示が壊れても、隠すほうは続ける
        self.w.advise = real
        self.w.refresh()
        self.assertEqual(self.w.shown_state[0], "mist")

    def test_trying_again_is_promised_even_after_an_error(self):
        said, real = [], self.mod.Window.again_soon
        self.see(60, 1)
        self.mod.Window.again_soon = lambda w: said.append(1)
        self.addCleanup(lambda: setattr(self.mod.Window, "again_soon", real))
        self.w.on_fail(self.w.camera.run_id, self.mod.BUSY)
        self.assertEqual(len(said), 1)
        def fail():
            raise RuntimeError
        self.w.launch = fail
        with self.assertRaises(RuntimeError):
            self.w.try_again()
        self.assertEqual(len(said), 2)

    def test_small_monitor_stays_pressable(self):
        """大小の差が大きい並びでも、どの画面の絵も、縦横24px以上の範囲で押せる。絵の真ん中では、その画面を選ぶ。"""
        from itertools import product
        from types import SimpleNamespace as N
        from PySide6.QtCore import QPointF, QRect
        from look import Screens
        small = QRect(0, 0, 1366, 768)
        wide = [QRect(1366 + 3840 * i, 0, 3840, 2160) for i in range(3)]
        for room, others in product((360, 400, 560), ([QRect(1366, -1500, 2160, 3840)], [QRect(0, -1440, 2560, 1440), QRect(0, -2880, 2560, 1440)], [QRect(1366, 0, 7680, 4320)], wide, [QRect(1366, 0, 5120, 1440), QRect(6486, 0, 5120, 1440)], [QRect(-3840, 0, 3840, 2160), QRect(1366, 0, 3840, 2160)],
                                                       [QRect(0, 768, 1366, 768), QRect(1366, 0, 7680, 4320)])):
            pic = Screens()
            pic.setFixedWidth(room)
            pic.set_screens([N(key=str(i), name="画面", box=b, main=i == 0) for i, b in enumerate([small] + others)], set())
            for i, r in enumerate(pic.rects()):
                c = r.center()
                self.assertEqual(pic.under(c), str(i))
                self.assertGreaterEqual(sum(pic.under(QPointF(c.x(), y + 0.5)) == str(i) for y in range(pic.height())), 24)
                self.assertGreaterEqual(sum(pic.under(QPointF(x + 0.5, c.y())) == str(i) for x in range(pic.width())), 24)

    def test_long_error_note_never_cuts_a_name(self):
        """長い不具合の文を切っても、切れ目に利用者の名前が残らない。"""
        import tempfile
        import app
        old = app.DATA
        with tempfile.TemporaryDirectory() as here:
            app.DATA = Path(here)
            try:
                for n in range(3900, 4000):
                    app.keep_note("見出し\n", "C:\\Users\\Taro Yamada\\moya" + "x" * n)
                    text = (Path(here) / "不具合.txt").read_text("utf-8")
                    self.assertNotIn("amada", text)
                    self.assertLessEqual(len(text), 4004)
            finally:
                app.DATA = old

    def test_self_check_never_says_ok_on_a_wrong_part(self):
        """動作確認は、本人を見分ける部品の結果が違えばOKと書かない。書けない場所では、結果を窓で見せる。"""
        import ctypes
        import tempfile
        import app
        import vision
        size = [512]
        part = type("Part", (), {"setInput": lambda s, x: None, "forward": lambda s: np.zeros(size[0])})()
        fake = type("Reader", (), {"read": lambda s, x: [], "namer": part})
        old, shown = (vision.Reader, app.DATA, ctypes.windll.user32.MessageBoxW, app.devices.cameras), []
        with tempfile.TemporaryDirectory() as here:
            try:
                vision.Reader, app.DATA, app.devices.cameras = fake, Path(here) / "data", lambda: []
                app.DATA.mkdir()
                ctypes.windll.user32.MessageBoxW = lambda *a: shown.append(a[1])
                for size[0], last in ((512, "結果: OK"), (128, "結果: 動きませんでした(本人を見分ける部品の結果が違います)")):
                    app.check()
                    self.assertEqual((Path(here) / "動作確認.txt").read_text("utf-8").split("\n")[-1], last)
                self.assertEqual(shown, [])
                (Path(here) / "動作確認.txt").unlink()
                (Path(here) / "動作確認.txt").mkdir()          # 書けない場所のかわり
                app.check()
                self.assertIn("結果: 動きませんでした", shown[0])
                self.assertIn("古い結果", shown[0])
            finally:
                vision.Reader, app.DATA, ctypes.windll.user32.MessageBoxW, app.devices.cameras = old

    def test_user_name_is_hidden_in_any_form(self):
        """不具合の文では、利用者の名前が入る場所を、大文字小文字、区切り、短い形によらず消す。ほかの文は変えない。"""
        import app
        home = str(Path.home())
        for form in (home, home.lower(), home.upper(), home.replace("\\", "/"), home.replace("\\", "\\\\"), "C:\\Users\\ABCDE~1", "d:/users/Taro Yamada"):
            text = app.hide_name(f"File '{form}\\moya\\app.py', line 3")
            self.assertEqual(text, "File '(利用者)\\moya\\app.py', line 3")
        for name in ("太郎", "佐藤 花子", "Zoë", "Taro", "O'Brien", "'taro", "O'太郎"):                       # 急に止まったときの記録の形、ほかのPCの共有、古いWindows
            for text in (f"C:\\Users\\{name}", f"\\\\PC\\Users\\{name}", f"C:\\Documents and Settings\\{name}", f"\\\\PC\\C$\\Users\\{name}", f"\\\\?\\UNC\\PC\\Users\\{name}", f"//PC/Users/{name}", f"\\\\nas\\my share\\a\\b\\c\\d\\Users\\{name}"):
                for form in (text, text.encode("ascii", "backslashreplace").decode()):
                    self.assertEqual(app.hide_name(f"File '{form}\\moya\\app.py', line 3"), "File '(利用者)\\moya\\app.py', line 3")
        for text in ("http://users/list/1", "https://example.com/users/list/1", "カメラを使えません", "C:\\Program Files\\moya\\app.py", "usersの数: 3"):
            self.assertEqual(app.hide_name(text), text)

    def test_settings_keep_a_broken_name(self):
        """カメラの名前に壊れた文字があっても、設定を保存して読み直せる。メモ帳がBOMを付けた物も読める。"""
        path = store.DATA / "settings.json"
        kept = path.read_bytes() if path.exists() else None
        try:
            for name in ("Cam\ud800", "内蔵カメラ"):
                store.Prefs(camera_name=name, hold=2.5).save()
                for text in (path.read_text("utf-8"), "\ufeff" + path.read_text("utf-8")):
                    path.write_text(text, "utf-8")
                    store.Prefs.broken = False
                    p = store.Prefs.load()
                    self.assertEqual((p.camera_name, p.hold, store.Prefs.broken), (name, 2.5, False))
        finally:
            path.unlink() if kept is None else path.write_bytes(kept)

    def test_locked_settings_are_not_overwritten(self):
        import store
        path = store.DATA / "settings.json"
        store.Prefs(hide={"m": True}, hold=2.5).save()
        real = Path.read_text
        def busy(p, *a, **k):
            if p == path:
                raise PermissionError
            return real(p, *a, **k)
        Path.read_text = busy
        try:
            p = store.Prefs.load()
            p.told_tray = True
            with self.assertRaises(OSError):
                p.save()
        finally:
            Path.read_text = real
        p.save()
        q = store.Prefs.load()
        self.assertEqual((q.hide, q.hold, q.told_tray), ({"m": True}, 2.5, True))
        store.Prefs.broken = False

    def test_inside_screen_keeps_its_mark(self):
        d = self.mod.devices
        real, last = d.built_in, list(d.INSIDE)
        from PySide6.QtGui import QGuiApplication
        g = QGuiApplication.primaryScreen().geometry()
        try:
            d.built_in = lambda: {(g.x(), g.y())}
            a = d.monitors()[0]
            d.built_in = lambda: None                    # 一瞬、調べられない
            self.assertEqual(d.monitors()[0].key, a.key)
            self.assertTrue(d.monitors()[0].inside)
            d.built_in = lambda: set()
            self.assertFalse(d.monitors()[0].inside)
        finally:
            d.built_in, d.INSIDE[:] = real, last

    def test_fog_comes_even_if_the_record_is_spoilt(self):
        """記録が壊れていても、先に隠す。"""
        import store
        log = self.w.log
        log.path.write_text('日時,種類\n"' + "あ" * 140000, "utf-8")
        order, add, show = [], log.add, self.w.mist.show
        log.add = lambda *a: (order.append("記録"), add(*a))
        self.w.mist.show = lambda *a, **k: (order.append("もや"), show(*a, **k))
        self.see(0, 5)
        self.assertTrue(self.w.mist.shown and self.w.watching)
        self.assertEqual(order[:2], ["もや", "記録"])
        self.assertEqual(log.today()[0], 1)
        self.assertTrue((store.DATA / store.SPOILT).exists() and log.left())
        log.clear()
        self.assertFalse((store.DATA / store.SPOILT).exists())      # 「消す」で残さない

    def test_no_record_error_stops_the_watch(self):
        def fail():
            raise ValueError
        self.w.log._read = fail
        self.w.log.path.write_text("x", "utf-8")
        self.w.log.add("反応", self.w.prefs)
        self.assertEqual(len(self.w.log.kept), 1)

    def test_cut_last_line_does_not_swallow_the_next(self):
        from datetime import datetime
        log = self.w.log
        log.path.write_text(f"日時,種類\n{datetime.now():%Y-%m-%d} 00:00:00,反応,1.5,15", "utf-8")
        log.add("反応", self.w.prefs)
        self.assertEqual(log.today()[0], 2)

    def test_broken_settings_are_told_once(self):
        import store
        for text, bad in (("{", True), ('{"hold": 99}', True), ("", True)):
            (store.DATA / "settings.json").write_text(text, "utf-8")
            store.Prefs.broken = False
            store.Prefs.load()
            self.assertTrue(store.Prefs.broken)
            store.Prefs.broken = False
            store.Prefs.load()
            self.assertFalse(store.Prefs.broken)
            self.assertEqual((store.DATA / "settings.bad").read_text("utf-8"), text)
        (store.DATA / "settings.json").unlink()
        (store.DATA / "settings.json").mkdir()               # 読めないだけの物には触らない
        store.Prefs.load()
        self.assertTrue(store.Prefs.broken and (store.DATA / "settings.json").is_dir())
        (store.DATA / "settings.json").rmdir()
        store.Prefs.broken = False

    def test_short_memory_is_not_called_broken_files(self):
        import camera
        import vision
        real = vision.Reader
        self.addCleanup(lambda: setattr(vision, "Reader", real))
        for error, said in ((MemoryError(), camera.FULL), (FileNotFoundError(), camera.PARTS)):
            def fail(e=error):
                raise e
            vision.Reader = fail
            with self.assertRaises(camera.Trouble) as got:
                camera.Camera()._make()
            self.assertEqual(str(got.exception), said)
        self.w.ready = False
        self.w.on_fail(self.w.camera.run_id, camera.FULL)
        self.assertFalse(self.w.hopeless())                  # 始め直せる
        self.assertEqual(self.w.main.text(), "見張りを始める")

    def test_warning_stays_over_the_view(self):
        self.see(60, 1)
        self.w.fell = True
        self.w.toggle_view()
        self.w.refresh()
        self.assertTrue(self.w.tip.isVisibleTo(self.w))
        self.assertIn("急に止まりました", self.w.tip.text())

    def test_view_says_what_it_waits_for(self):
        self.w.halt()
        self.w.start()
        self.w.toggle_view()
        self.assertEqual(self.w.view.note, "部品を読み込んでいます")
        self.w.on_prepared(self.w.camera.run_id)
        self.w.refresh()
        self.assertEqual(self.w.view.note, "カメラを開いています")

    def test_camera_cut_while_waking_reconnects(self):
        """休みから戻る途中に途切れても、止まらずにつなぎ直す。"""
        for silent in (False, True):
            self.w.reconnect, self.w.tries = False, 0
            self.see(60, 1)
            self.w.toggle_rest()
            self.w.toggle_rest()
            self.assertEqual(self.w.shown_state[0], "load")
            if silent:
                for _ in range(4):
                    self.shift += 2
                    self.w.refresh()
            else:
                self.w.on_fail(self.w.camera.run_id, self.mod.BUSY)
            self.assertTrue(self.w.watching and self.w.reconnect)
            self.assertFalse(self.w.woke)
            self.assertEqual(self.w.shown_state[1], "つなぎ直しています")
            self.w.try_again()
            for _ in range(200):
                self.shift += 0.1
                self.w.on_frame(self.w.camera.run_id, self.mod.time.monotonic(), [self.face(0, 960, 300, 0)], None, (1920, 1080, "", True, False))
            self.assertFalse(self.w.reconnect)

    def test_missing_parts_are_not_blamed_on_the_camera(self):
        self.see(60, 1)
        self.w.toggle_rest()
        self.w.on_fail(self.w.camera.run_id, self.mod.PARTS)
        self.assertTrue(self.w.watching)
        self.assertIn("部品", self.w.trouble)
        self.assertEqual(self.w.shown_state[1], "部品を読み直しています")
        self.assertFalse(self.w.fix.isVisibleTo(self.w))     # カメラの設定へは案内しない

    def test_undo_brings_the_count_back(self):
        self.see(0, 5)
        self.w.mark_wrong()
        self.assertEqual(self.w.log.today()[0], 0)
        self.w.undo_wrong()
        self.assertEqual(self.w.log.today()[0], 1)

    def test_count_survives_another_encoding(self):
        log = self.w.log
        log.add("反応", self.w.prefs)
        log.path.write_bytes(log.path.read_text("utf-8-sig").encode("cp932"))
        log.known = None
        self.assertEqual(log.today()[0], 1)
        log.add("反応", self.w.prefs)
        self.assertEqual(log.today()[0], 2)
        log.path.read_bytes().decode("cp932")            # 1つのファイルに2つの形式を混ぜない

    def test_buttons_stay_when_fog_comes_and_goes(self):
        from PySide6.QtCore import QRect, QPoint
        a, b = QRect(0, 0, 1920, 1080), QRect(1920, 0, 1920, 1080)
        mons = [self.mod.devices.Monitor("m", "一", a, a, True, 14), self.mod.devices.Monitor("n", "二", b, b, False, 24)]
        self.w.mons = mons
        self.w.map.set_monitors(mons) if hasattr(self.w.map, "set_monitors") else None
        self.w.prefs.hide = {"n": True, "m": False} if isinstance(self.w.prefs.hide, dict) else ["n"]
        self.w.apply()
        self.w.show()
        def top():
            for _ in range(5):
                self.w.refresh()
                self.qt.processEvents()
            return self.w.wrong_button.mapTo(self.w, QPoint(0, 0)).y()
        self.see(0, 5)
        self.assertTrue(self.w.mist.shown)
        fog = top()
        self.w.toggle_view()
        view = top()
        self.w.toggle_view()
        self.see(60, 5)
        self.assertFalse(self.w.mist.shown)
        clear = top()
        self.w.hide()
        self.assertLessEqual(max(fog, view, clear) - min(fog, view, clear), 2, (fog, view, clear))

    def test_not_green_until_awake_after_rest(self):
        self.see(60, 1)
        self.w.toggle_rest()
        size = (1920, 1080, "", True, True)
        self.w.on_frame(self.w.camera.run_id, self.w.judge.tracks[0].seen if self.w.judge.tracks else 1.0, [], None, size)
        self.w.toggle_rest()
        self.assertEqual(self.w.shown_state[0], "load")
        self.w.on_frame(self.w.camera.run_id, 2.0, [], None, size)       # 休みの間に撮ったコマ
        self.w.refresh()
        self.assertEqual(self.w.shown_state[0], "load")
        self.see(60, 1)
        self.w.refresh()
        self.assertNotEqual(self.w.shown_state[0], "load")

    def test_view_and_plan_say_the_same(self):
        self.see(0, 1)
        same = lambda: [self.w.box(t)[4] for t in self.w.judge.tracks] == [p[5] for p in self.w.places()]
        self.assertTrue(same())
        self.see(0, 4)
        self.assertTrue(self.w.mist.shown)
        self.w.mark_wrong()
        self.see(0, 0.5)
        self.assertEqual(self.w.box(self.w.judge.tracks[0])[4], "無視")
        self.assertTrue(same())

    def test_same_person_after_opening_counts_once(self):
        self.see(0, 5)
        self.assertEqual(self.w.log.today()[0], 1)
        self.w.pause(3)
        self.see(0, 6)
        self.assertTrue(self.w.mist.shown)
        self.assertEqual(self.w.log.today()[0], 1)

    def test_count_survives_a_locked_or_resaved_file(self):
        from datetime import datetime
        import store
        n, log = datetime.now(), self.w.log
        log.path.write_text(f"{n.year}/{n.month}/{n.day} 9:05,反応,1.5,15\n", "utf-8")
        log.known = None
        self.assertEqual(log.today(), (1, "09:05"))
        real, log.path = log.path, log.path.parent           # フォルダには書けない
        log.add("反応", self.w.prefs)
        self.assertEqual(log.today()[0], 2)              # 前に読めた1回と、まだ書けていない1回
        log.path = real
        log.add("反応", self.w.prefs)
        self.assertEqual(log.today()[0], 3)
        self.assertEqual(log.kept, [])

    def test_time_goes_back_after_wrong(self):
        from datetime import datetime
        day = datetime.now().strftime("%Y-%m-%d")
        self.w.log.path.write_text(f"{day} 10:00:00,反応,1.5,15\n{day} 14:20:00,反応,1.5,15\n{day} 14:20:09,誤反応,1.5,15\n", "utf-8")
        self.w.log.known = None
        self.assertEqual(self.w.log.today(), (1, "10:00"))

    def test_rest_survives_camera_change(self):
        self.see(60, 1)
        self.w.toggle_rest()
        self.w.change_camera("b")
        self.w.on_prepared(self.w.camera.run_id)
        self.see(0, 5)
        self.assertTrue(self.w.rest)
        self.assertFalse(self.w.mist.shown)

    def test_failed_erase_keeps_watching(self):
        a, old = self.mod, (self.mod.Owner.__dict__["wipe"], self.mod.Window.ask, self.mod.QMessageBox.exec)
        def refuse(*_):
            raise PermissionError
        a.Owner.wipe, a.Window.ask, a.QMessageBox.exec = staticmethod(refuse), lambda *_: True, lambda *_: 0
        try:
            self.w.forget()
            self.assertTrue(self.w.watching)
        finally:
            a.Owner.wipe, a.Window.ask, a.QMessageBox.exec = old


if __name__ == "__main__":
    unittest.main()
