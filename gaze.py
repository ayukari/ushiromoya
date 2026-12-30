"""のぞき見の判定。カメラにも画面にも触らない、計算だけの部分。"""
from collections import deque
from dataclasses import dataclass, field, replace
from itertools import count
import numpy as np
from live import BLINK, Liveness


SAME, DIFFERENT = 0.35, 0.25     # 同じ人とみなす / 他人とみなす似ている度合い
NAMED = 60                       # 本人かどうかを比べる、いちばん小さい顔の幅(画素)
MINE, TILTED = 0.38, 0.45        # 本人と決めるときの度合い: 正面に近い顔 / 左右15度より横の顔(別人どうしが似た数値になりやすい)
SURELY = 0.12                    # これ未満なら、はっきり他人


@dataclass
class Settings:
    hold: float = 1.5        # この秒数の間、見続けたら靄をかける
    ratio: float = 0.7       # その間のうち、見ていた割合
    clear: float = 1.5       # 誰も見なくなってから晴れるまでの秒数
    yaw: float = 15.0        # 左右のずれがこの角度以内なら「見ている」
    left: float = 0.0        # 隠す画面がカメラの左右にあるとき、その側だけ広げる角度
    right: float = 0.0
    up: float = 12.0
    down: float = 15.0       # 画面はカメラの下にあるので、下向きは広めに許す。広げすぎると、向かいで自分のPCを見る人に反応する
    tall: float = 20.0       # 隠す画面の高さ(cm)。すぐ近くの人は、画面の下の方を見るのに15度より下を向く
    wide: float = 1920.0     # カメラの映像の幅(画素)。顔の幅と合わせて、距離を見積もる
    eye_px: float = 110.0    # 顔の幅がこれ未満だと黒目が約8画素を切るので、顔の向きだけで見る
    need_live: bool = True   # 本物の人だと確かめられた顔にだけ反応する
    aside: float = 12.0       # 頭が横を向いているとき、目を足した向きがこの角度以内なら「見ている」
    cross: float = 8.0       # 頭と目が逆を向くとき、2つを足した向きがこの角度以内なら「見ている」。横の話し相手を見る人と分けるため
    keep: float = 5.0        # 一度「見ている」になったら、この角度だけ甘くして揺れを防ぐ


@dataclass
class Face:
    """角度は「カメラへまっすぐ」が0度。右と上がプラス。None は読み取れなかった印。"""
    x: float                 # 顔の中心と幅(ピクセル)
    y: float
    w: float
    head_yaw: float | None = None
    head_pitch: float | None = None
    eye_yaw: float = 0.0
    eye_pitch: float = 0.0
    score: float = 1.0       # 顔らしさ(0〜1)
    blink: float = 0.0       # 目の閉じ具合(0〜1)
    points: object = None    # 顔の硬い部分の点(立体感の判定用)
    feature: object = None   # 顔の特徴を表す数値
    who: float | None = None # 登録した本人と似ている度合い
    dim: bool = False        # 暗すぎて、だれなのか照合できない
    spent: bool = False      # 判定が済んだ
    late: bool = False       # 裏方は、判定を待たずに次の映像へ進んだ
    drift: tuple | None = (0.0, 0.0)     # PCの揺れによる映像全体のずれ。None は測れなかった印


def lowest(w, s):
    """画面の下の端を見るときの、下向きの角度。近い人ほど大きい。読み取りが揺れるので、5度の余裕を足す。遠ければ、いつもの角度のまま。"""
    far = 0.72 * s.wide * 14.5 / max(w, 1.0)          # カメラの広さ(横70度)と顔の幅(14.5cm)は、ふつうの値で見積もる
    return max(s.down, min(28.0, float(np.degrees(np.arctan2(s.tall, far))) + 5))


def is_looking(f: Face, s: Settings, before: bool = False) -> bool:
    if f.head_yaw is None or f.head_pitch is None:
        return False
    if abs(f.head_yaw) > 50:              # ほぼ横顔。目の読み取りも当てにならない
        return False
    side = s.left if f.head_yaw > 0 else s.right
    aside = abs(f.head_yaw) > max(28, s.yaw + 8) + side
    if aside and (f.w < s.eye_px or abs(f.head_yaw + f.eye_yaw) > s.aside):      # 頭がここまで横だと、目の読み取りは内側へ狂いやすい
        return False                      # 横目でのぞく人は、目がはっきりこちらを向いたときだけ数える
    if f.w >= s.eye_px and not aside and abs(f.head_yaw) > 15 and f.eye_yaw * f.head_yaw < 0 and abs(f.head_yaw + f.eye_yaw) > s.cross + side + max(0.0, s.yaw - 15):
        return False
    if f.w >= s.eye_px:
        inward = 0.5 if f.eye_yaw * f.head_yaw < 0 and not aside else 1.0      # 頭と逆を向く目は、大きめに読まれるので半分だけ足す
        yaw, pitch, k = f.head_yaw + inward * f.eye_yaw, f.head_pitch + f.eye_pitch, 1.0
    else:                                 # 遠い顔の目は粗いので、頭と同じ外側を向くときだけ足す
        yaw, pitch, k = f.head_yaw + (f.eye_yaw if f.eye_yaw * f.head_yaw > 0 else 0.0), f.head_pitch, 0.75
    extra = s.keep if before else 0.0
    # 角度のプラスは映像の右。PCの前から見て左にある画面をのぞく人は、プラスの側を向く
    # 下は甘くしない。向かいで自分のPCを見ている人が、揺れで入ったまま残るため
    return -(s.yaw + s.right) * k - extra <= yaw <= (s.yaw + s.left) * k + extra and -(lowest(f.w, s) if k == 1 else s.down * k) <= pitch <= s.up + extra


def finish(faces, spent):
    """判定する側(spent=True)と読み取る側が1回ずつ呼ぶ。あとから呼んだほうが、顔の数値を0で上書きする。"""
    for f in faces or ():
        if spent:
            f.spent = True
        else:
            f.late = True
        if f.spent and f.late and f.feature is not None:
            f.feature.fill(0)


@dataclass(eq=False)      # 中身でなく、同じ物かどうかで比べる
class Track:
    face: Face
    seen: float
    looks: deque = field(default_factory=deque)   # (時刻, 見ているか)
    real: deque = field(default_factory=lambda: deque(maxlen=128))     # 同じ記録。ただし、隠れたりそらしたりした間を詰めない
    staring: bool = False
    live: Liveness = field(default_factory=Liveness)
    ids: deque = field(default_factory=lambda: deque(maxlen=8))
    sure: deque = field(default_factory=lambda: deque(maxlen=5))       # 本人と決めてよい似方だったか
    who: str = "unsure"      # me / other / unsure
    marks: deque = field(default_factory=lambda: deque(maxlen=6))      # 最近の顔の特徴(本人と分かったら持たない)
    stared: float = -1e9     # 最後に見続けていた時刻
    held: float = 99.0       # 見続けていると決めたときの「見られてから」の秒数。もやの最中に延ばしても、見ている人を切らない
    lent: float = -1e9       # もやの間に見失った人の続きとみて、この時刻までは本物の人として扱う
    hid: float = -1e9        # 最後に、前を横切る人の陰にいた時刻
    jump: float | None = None        # 大きく動いた時刻。同じ人だと確かめるまで残す
    doubt: bool = False      # その前後で、ほかの顔が重なったか、一瞬見失った。特徴を読めなければ、証拠を取り直す
    pace: tuple = (0.0, 0.0)         # 動く速さ(画素/秒)。横切る人を、止まっている人と取り違えないように
    before: object = None    # 大きく動く前の控え。別の人が前を横切っただけなら、ここへ戻す
    alien: int = 0           # 続けて、いままでと似ていなかった回数
    mark: object = field(default_factory=object)     # 同じ人の控えどうしを結ぶ札
    born: float = 1e9        # 初めて映った時刻
    no: int = field(default_factory=count().__next__)       # 図の中で、同じ人の点を追う番号
    near: bool = False       # 本人かどうかを比べられる大きさで映っているか(表示だけに使う)
    beside: int = 0          # はっきりしないまま、本人と同時に映った回数
    own: list = field(default_factory=list)      # もやをかけたあとで本人と分かったときの、本人の顔の特徴。「まちがい」を場所だけの無視にしないため
    read: float = -1e9       # 最後に顔の特徴を読めた時刻
    wait: float = 0.0        # 見てはそらすのをくり返す人だけ、晴らすまで待つ秒数。0なら、いつもどおり
    again: int = 0           # 晴れてすぐ、また見続けた回数
    maybe: bool = False      # 「自分」だったが、はっきりしなくなった。暗い所やマスクの本人かもしれない
    yaw: float = 0.0         # 最後に読めた、顔の左右の向き。間引いたコマの face には入っていない

    def __post_init__(self):
        self.yaw = self.yaw if self.face.head_yaw is None else self.face.head_yaw

    def identify(self):
        f = self.face
        # 横顔や小さすぎる顔では、本人かどうかを決めない
        if f.who is None or f.head_yaw is None or abs(f.head_yaw) > 40 or f.w < NAMED:
            return
        self.ids.append(f.who)
        self.sure.append(f.who >= (MINE if abs(f.head_yaw) <= 15 else TILTED))
        if f.feature is not None and not self.alien:     # 替わったかもしれない顔を、いままでの顔に混ぜない
            self._put(unit(f.feature))
            self.read = self.seen
        last = sorted(list(self.ids)[-5:])
        if len(last) >= 3:
            mid = last[len(last) // 2]
            if sum(self.sure) > len(self.sure) / 2:
                if self.who != "me" and self.stared > -1e8 and len(self.marks) >= 2:
                    for m in self.own:
                        m.fill(0)
                    self.own = [m.copy() for m in self.marks]
                self.who, self.maybe = "me", False
                self.forget()
            elif mid < DIFFERENT and (self.who != "me" and not self.maybe or self._below(6, SURELY) or self._below(8, DIFFERENT)):
                self.who, self.maybe = "other", False        # 本人だった顔は、値が少し落ちただけでは他人にしない(暗さや手で隠れたとき)
            elif self.who == "me" and self._below(8, SAME):      # 本人のいた所に、少し似た人が来たのかもしれない。決め直す
                self.who, self.maybe = "unsure", True

    def _put(self, mark):
        """顔の特徴を足す。あふれる古い物は、0で上書きしてから手放す。"""
        if len(self.marks) == self.marks.maxlen:
            self.marks[0].fill(0)
        self.marks.append(mark)

    def take(self, old, now):
        """見失った人の続きとみる。特徴も受け取り、次に読めたコマで同じ人かを確かめる。"""
        for m in old.marks:
            self._put(m.copy())
        self.read = old.read
        self.jump = now if self.marks else None

    def keep(self):
        """いまの記録の控え。顔の特徴は写しを持つ。"""
        old = replace(self, looks=self.looks.copy(), real=self.real.copy(), marks=deque((m.copy() for m in self.marks), maxlen=6), own=[m.copy() for m in self.own], ids=self.ids.copy(), sure=self.sure.copy(), before=None)
        return old

    def where(self, now):
        """この速さで動き続けていたら、いまいる場所。"""
        dt = min(now - self.seen, 0.5)
        return self.face.x + self.pace[0] * dt, self.face.y + self.pace[1] * dt

    def swapped(self, now):
        """途中で別の人や写真に替わったか。場所だけでつないでいるので、顔の特徴でも確かめる。"""
        f = self.face
        if self.who == "me":                             # 本人の特徴は持たないので、登録との似方で見る
            likes = [f.who] if f.who is not None and self.jump is not None and abs(f.head_yaw or 0) <= 40 else []       # 横顔は、本人でも似ない
        else:
            seen = f.feature is not None and f.head_yaw is not None and abs(f.head_yaw) <= 40 and f.w >= NAMED and len(self.marks) >= 1
            likes = []
            if seen:
                v = unit(f.feature)
                likes = [float(m @ v) for m in self.marks]
                v.fill(0)
        if likes:
            self.alien = self.alien + 1 if max(likes) < DIFFERENT else 0
            if not self.alien:
                self.jump, self.doubt, self.before = None, False, None
            return self.alien >= (1 if self.jump is not None and self.who != "me" else 2)
        if self.who != "me" and self.jump is not None and now - self.jump > 2 and (self.doubt or not self.alien):       # 特徴を読めず、確かめられない
            if self.doubt:                               # 本物だという証拠だけを取り直す。途切れず、近くにほかの顔もなかったなら、同じ人とみる
                if self.live.proof:                      # 本当に同じ人のこともあるので、10秒は貸す
                    self.lent = now + 10
                self.live = Liveness()
            self.jump, self.doubt, self.before = None, False, None
        return False

    def forget(self):
        """顔の数値を、0で上書きしてから手放す。"""
        for m in self.marks:
            m.fill(0)
        self.marks.clear()

    def __del__(self):
        self.forget()
        for m in self.own:
            m.fill(0)

    def _below(self, n, limit):
        return len(self.ids) >= n and max(list(self.ids)[-n:]) < limit


@dataclass(eq=False)      # 中身でなく、同じ物かどうかで比べる
class Spot:
    """「まちがい」を押された場所と人。場所は、そこから顔が消えてしばらくたつまで。人は、見張りを止めるか、登録し直すまで。"""
    face: Face
    seen: float | None = None
    place: bool = True       # この場所を、まだ無視しているか
    again: bool = False      # 映像が途切れたあと、まだいるかを見直す間を、もう取ったか
    looks: list = field(default_factory=list)        # その人の顔の特徴。無視している間だけ、メモリの中だけで持つ

    def __del__(self):
        for m in self.looks:
            m.fill(0)

    def alike(self, marks):
        """同じ人らしさ。顔の特徴が足りなければ None。"""
        if len(self.looks) < 2 or len(marks) < 3:
            return None
        a, b = np.array(marks), np.array(self.looks)
        like = float(np.median((a @ b.T).max(1)))
        a.fill(0)
        b.fill(0)
        return like


def unit(v):
    v = np.asarray(v, np.float32).ravel()
    return v / (np.linalg.norm(v) + 1e-9)


class Judge:
    LOST = 0.7       # この秒数見えなければ、いなくなったとみなす
    BACK = 3.0       # この秒数のうちに同じ場所へ戻れば、同じ人とみなす
    WAIT = 4.0       # 見続けていた人を見失ってから、続きとみる秒数
    HOLD = 10.0      # 顔の特徴を読めないまま、この秒数がたったら、覚えていた特徴を捨てる
    LEFT = 60.0      # 無視した場所が、この秒数だれもいなければ、無視をやめる
    LONG, PART = 10.0, 0.6       # ちらちら見る人: この秒数のうち、この割合を見ていたら反応する
    AGAIN = 3.5                  # くり返す人で、晴らすまで待つ秒数の上限。控えを持つ WAIT より0.5秒短く
    LATE = 2.0                   # ただし、直近のこの秒数でも同じ割合を見ていること。もう見ていない人を引きずらない

    def __init__(self, settings: Settings | None = None):
        self.s = settings or Settings()
        self.tracks: list[Track] = []
        self.mist = False
        self.last_stare = -1e9
        self.gone: list[Track] = []
        self.ignored: list[Spot] = []
        self.at = -1e9           # 前のコマの時刻
        self.beat = self.jump_at = -1e9  # 前のコマまでの間隔と、最後に映像の空きを埋めた時刻
        self.seen: list[Track] = []      # 直近 WAIT 秒に見続けていた人の控え。人の陰から出たとき、続きとみるため

    def drop(self):
        """周りの人の記録を、控えも含めて全部捨てる。無視する人の分は残す。"""
        self.tracks, self.gone, self.seen = [], [], []

    def ignore(self, face: Face, whom: Track | None = None):
        """誤反応だった場所と人を覚え、同じ位置で同じ大きさの物には反応しない。whom は、反応した相手。無視する物がなければ None。"""
        t = next((t for t in self.tracks if t.who != "me" and self._same_spot(t.face, face)), None)
        it = whom or t
        looks = list(it.marks or it.own) if it else []         # 写しは、覚えると決まってから作る
        if it and it.who == "me" and len(looks) < 2:     # 自分だった。場所だけを無視すると、次にその席へ座った人を見逃す
            return None
        if whom and t and t is not whom and len(looks) < 2 and len(t.marks) >= 3:      # 顔を覚えられなかった相手が去り、いまは別の人がいる
            return None
        self.ignored.append(Spot(face, looks=[m.copy() for m in looks]))
        return self.ignored[-1]

    def moved_camera(self):
        """カメラが替わると場所の意味も変わる。顔を覚えた人だけ、無視を続ける。"""
        self.ignored = [i for i in self.ignored if len(i.looks) >= 2]
        for i in self.ignored:
            i.place = False

    def _skipped(self, t):
        if t.who == "me":
            return False
        for i in self.ignored:
            like = i.alike(t.marks)
            if like is not None and like >= SAME:                    # 押された人が動いた
                return True
            if i.place and self._same_spot(t.face, i.face) and (like is None or like >= DIFFERENT):      # 同じ席でも、別の人なら見張る
                return True
        return False

    def _maybe_skipped(self, t, now):
        """無視した人かもしれないので、顔の特徴が3個そろうのを待つか。長くても、こちらを見ていた時間が合わせて1.5秒になるまで。"""
        if t.staring or len(t.marks) >= 3 or t.face.dim or t.face.w < 60 or not any(len(i.looks) >= 2 for i in self.ignored):
            return False
        looks = list(t.looks)
        return sum(b[0] - a[0] for a, b in zip(looks, looks[1:]) if a[1]) < 1.5

    @staticmethod
    def _turned(t, f):
        """前のコマから、顔が左右へ何度向いたか。本人は間引いて読むので、最後に読めた向きと比べる。"""
        if t.who == "me":
            return 0.0 if f.head_yaw is None else f.head_yaw - t.yaw
        return (f.head_yaw or 0) - (t.face.head_yaw or 0)

    @staticmethod
    def _same_spot(a, b):
        return abs(a.x - b.x) < 0.4 * b.w and abs(a.y - b.y) < 0.4 * b.w and 0.7 < a.w / b.w < 1.4

    def update(self, faces: list[Face], now: float) -> bool:
        gap, was, looks = now - self.at, self.at, [(t, t.looks) for t in self.tracks if t.staring and t.seen == self.at]
        self._follow(faces, now)
        # 見られている最中に、映像が一度だけ引っかかった。来なかった間を「見ていない」と数えない。いつも遅いPCでは、晴れなくなるのでしない
        if self.mist and 0.7 < gap <= self.BACK and self.beat < 0.4 and now - self.jump_at > 5:
            late = gap - 0.1
            for t, old in looks:
                if t.looks is old and t.seen == now and old[-1][1]:      # 戻った最初のコマでも、まだ見ている人だけ
                    self.last_stare = self.last_stare if self.jump_at == now else min(now, self.last_stare + late)
                    self.jump_at = now
                    t.looks = deque((at + late if at <= was else at, v) for at, v in old)
                    t.stared = min(now, t.stared + late)
        self.beat = gap
        for i in self.ignored:
            if i.seen is None or any(self._same_spot(f, i.face) for f in faces):
                i.seen, i.again = now, False
            elif gap > 1 and not i.again and now - i.seen > self.LEFT - 5:      # 休みや途切れの間に1分たった。毛布などはまだそこにあるので、戻ってから5秒だけ見直す
                i.seen, i.again = now - self.LEFT + 5, True
            i.place = i.place and now - i.seen < self.LEFT
        self.ignored = [i for i in self.ignored if i.place or len(i.looks) >= 2]
        me_here = any(t.who == "me" and t.seen == now for t in self.tracks)
        maybe = any(t.maybe and t.seen == now for t in self.tracks)
        here = [t for t in self.tracks if t.seen == now]
        if here and not me_here and not maybe:           # 登録が弱い本人や、休んだあとの暗い所の本人。いちばん手前の顔が、少し似たままなら
            t = max(here, key=lambda t: t.face.w)
            if t.who == "unsure" and len(t.ids) == t.ids.maxlen and float(np.median(t.ids)) >= DIFFERENT:
                t.maybe = maybe = True
        staring = False
        for t in self.tracks:
            # はっきりしない顔は、本人が別に映っているときだけ他人とみなす。続けて一緒に映った顔は、本人が席を立っても他人のまま
            # 本人かもしれない顔は、ほかの顔に対しては本人として数え、その顔自身は、はっきりした本人が別に映るまで他人にしない
            beside = me_here or not t.maybe and maybe
            if t.who == "unsure" and beside and t.seen == now:
                t.beside += 1
                if t.beside >= 6:
                    t.who, t.maybe = "other", False
            stranger = t.who == "other" or (t.who == "unsure" and beside)
            was = t.staring
            t.staring = stranger and not self._skipped(t) and not self._maybe_skipped(t, now) and self._stares(t, now)
            if t.staring and not was:
                t.held = self.s.hold
                if not self.mist:        # 晴れたあと、また見続けた。短くそらすのが2回続いたら、次からはその間を待つ。長くそらす人では待っても無駄なので、延ばさない
                    away = next((at for at, v in t.looks if v), now) - t.stared
                    t.again = t.again + 1 if away < self.AGAIN else 0
                    t.wait = min(self.AGAIN, max(t.wait, away + 0.5)) if t.again >= 2 else 0.0
            t.stared = now if t.staring else t.stared
            staring |= t.staring
            if t.staring:
                self.seen = [g for g in self.seen if g.mark is not t.mark] + [t.keep()]
        self.seen = [g for g in self.seen if now - g.seen <= self.WAIT]
        hidden = self.mist and not staring and (self._behind(now) or self._checking(now))       # 毎コマ見ておく
        if staring:
            self.mist, self.last_stare = True, now
        elif self.mist and now - self.last_stare >= self.s.clear and not hidden and not self._returns(now):
            self.mist = False
            for t in self.tracks:        # 晴れたら数え直す。前に見ていた分で、すぐまたかけない
                t.looks.clear()
        return self.mist

    def _returns(self, now):
        """見てはそらすのをくり返す人が、また目をそらした所か。映らなくなった人は待たない。"""
        return any(now - t.stared < t.wait and now - t.seen < 0.3 and t.who != "me" and not self._skipped(t) for t in self.tracks)

    def _checking(self, now):
        """見ていた人のいた所に映ったばかりで、まだ同じ人か分からない顔が、こちらを見ているか。分かるまで晴らさない。"""
        return any(t.seen == now and t.who != "me" and now - t.born < 1.5 and t.looks and t.looks[-1][1] and not self._skipped(t)
                   and any(g.seen < t.born and self._near(g, t, 1.0) and not self._differ(g, t) for g in self.seen) for t in self.tracks)

    @staticmethod
    def _near(g, t, reach):
        return ((g.face.x - t.face.x) ** 2 + (g.face.y - t.face.y) ** 2) ** 0.5 < reach * max(g.face.w, t.face.w) and 0.6 < t.face.w / g.face.w < 1.6

    @staticmethod
    def _past(g, now):
        """見ていたかの記録。隠れていた間は「見ていない」と数えないよう、その分だけ時刻をずらす。"""
        gap = max(0.0, now - g.seen - 0.1)
        return deque((at + gap, v) for at, v in g.looks)

    def _again(self, t, now):
        """顔の特徴で、少し前まで見続けていた人だと分かったら、続きから数える。"""
        for g in self.seen:
            if g.seen < now and t.marks and g.marks and self._near(g, t, 2.0) and max(float(x @ t.marks[-1]) for x in g.marks) >= SAME and not any(k.mark is g.mark and k.staring and k.seen == now for k in self.tracks):
                t.lent = max(t.lent, g.lent)
                for k in self.tracks:            # 元の所に映った別の顔に、証拠の記録が渡っていた。返してもらい、そちらは初めから確かめる
                    if k is not t and k.live is g.live:
                        k.live, k.lent = Liveness(), now + 10
                        t.lent = max(t.lent, now + 10)
                if g.live.proof:
                    t.live = g.live
                    t.live.settle()
                t.who, t.staring, t.stared, t.mark = "other", True, g.stared, g.mark
                t.held, t.again = g.held, g.again
                t.wait = g.wait if abs(t.face.head_yaw or 0) <= 40 else t.wait        # 横顔では、いま映っている人の特徴とは限らない
                self._go_on(t, g, now, is_looking(t.face, self.s, True))
                return

    def _go_on(self, t, g, now, looking):
        """控え g の続きから数える。控えは目をそらした分も入った、割合がぎりぎりの物。コマの間がばらつくと足りなくなり、
        何秒見ても同じ控えに戻るだけで晴れてしまう。そのときは、最後に見ていたコマが今だったことにして続ける。ちらっと見るだけの人では、しない。"""
        t.looks = self._past(g, now)
        t.looks.append((now, looking))
        if looking and self._often(t, now, 10) and not self._stares(t, now):
            last = next((at for at, v in reversed(g.looks) if v), None)
            if last is not None:
                t.looks = deque((at + now - last, v) for at, v in g.looks if at <= last)

    def _behind(self, now):
        """見ていた人が、前を横切る人の陰にいるか。陰から出るまで、もやを晴らさない(見失ってから BACK 秒まで)。"""
        found = False
        for g in self.tracks + self.gone:
            if g.seen < now and now - g.seen <= self.BACK and g.seen - g.stared < 0.5 and g.who != "me":
                for k in self.tracks:
                    walks = (k.pace[0] ** 2 + k.pace[1] ** 2) ** 0.5 > 0.5 * k.face.w
                    wide = 0.5 * (k.face.w + g.face.w)
                    dx, dy = abs(k.face.x - g.face.x), abs(k.face.y - g.face.y)
                    ahead = k.who == "me" and dx < 1.3 * wide and dy < 2 * wide                          # 本人の頭や肩の陰
                    if k is not g and k.seen == now and k.face.w > 0.7 * g.face.w and (walks and max(dx, dy) < 1.6 * wide or ahead):
                        g.hid = now
            found |= now - g.hid <= 0.7
        return found

    def wary(self, now):
        """照合を急いでほしい顔の場所。本人としたが、いまは似ていない顔と、数え直したばかりか、大きく動いて、だれなのかまだ分からない顔。"""
        return [(t.face.x, t.face.y, t.face.w) for t in self.tracks if t.seen == now and abs(t.yaw) <= 40
                and (len(t.ids) < 6 or t.jump is not None or t.who == "me" and t.ids[-1] < DIFFERENT)]

    def calm(self, now):
        """しばらくこちらを見ていない他人の顔。細かく読む回数を減らしてよい。"""
        return [replace(t.face, feature=None, who=None) for t in self.tracks if t.seen == now and t.who == "other" and t.live.proof and not t.staring and t.looks
                and now - t.looks[0][0] > 2 and not any(v for at, v in t.looks if now - at <= 2)]

    def _follow(self, faces, now):
        self.gone = [t for t in self.gone if now - t.seen <= self.BACK]      # 映像が長く空いたあと、前の人の印を渡さない
        pairs = []
        for i, t in enumerate(self.tracks):
            for j, f in enumerate(faces):
                size = max(t.face.w, f.w)
                if now - t.seen > self.BACK:                             # 映像が長く空いた。前の人とは限らない
                    continue
                d = ((t.face.x - f.x) ** 2 + (t.face.y - f.y) ** 2) ** 0.5 / size
                x, y = t.where(now)
                ahead = ((x - f.x) ** 2 + (y - f.y) ** 2) ** 0.5 / size
                if ((x - t.face.x) ** 2 + (y - t.face.y) ** 2) ** 0.5 / size > 0.1:        # 歩いている人。元の場所の顔より、進んだ先の顔を選ぶ
                    d = min(ahead, d + 0.2)
                turned = self._turned(t, f)
                swung = t.who == "me" and d < 0.6 and (f.head_yaw is None or (f.x - t.face.x) * turned > 0) and 0.75 < f.w / t.face.w < 1.33      # 首を回すと、顔の真ん中も、向いたほうへずれる。大きく回すと、向きは読めない
                if d > 0.2 and abs(turned) > 45 and not swung:      # 人が去って、後ろのポスターが見えたときなど。本人は、横の画面などへ顔ごと向くので、追い続けて顔の特徴で確かめる
                    continue
                if now - t.seen > 0.25 and not swung and (d > 0.4 or not 0.7 < f.w / t.face.w < 1.4):    # 見えない間に人が替わったかもしれない
                    continue
                if d < 1.0 and 0.5 < f.w / t.face.w < 2.0:
                    pairs.append((d + (0.1 if t.seen < self.at else 0.0), d, i, j))       # 見失っている人より、前のコマにもいた人を先に
        used_t, used_f = set(), set()
        for _, d, i, j in sorted(pairs):
            if i in used_t or j in used_f:
                continue
            used_t.add(i); used_f.add(j)
            t, f = self.tracks[i], faces[j]
            moved = d > 0.3 or d > 0.2 and abs(self._turned(t, f)) > 45
            if t.who == "me" and (moved or t.seen < self.at):        # 別の人に替わったのかもしれない。ここからの記録だけを、その人に渡せるようにする
                t.looks.clear()
                t.real.clear()
                t.live = Liveness()
            if moved:
                near = any(k is not f and abs(k.x - f.x) + abs(k.y - f.y) < 3 * f.w for k in faces) or t.seen < self.at
                if t.jump is None:
                    t.jump, t.doubt = now, False
                    t.before = t.keep() if t.who != "me" else None
                t.doubt = t.doubt or near
            if t.seen < now:
                dt = now - t.seen
                if dt > min(0.55, max(0.4, 2.6 * self.beat)):       # 1コマ抜けただけではない。見えない間に人が替わったかもしれない。くり返す人への待ちは、正面で同じ人と分かったら戻す
                    t.wait = 0.0
                t.pace = ((f.x - t.face.x) / dt, (f.y - t.face.y) / dt) if dt < 0.5 else (0.0, 0.0)
            t.face, t.seen, t.yaw = f, now, t.yaw if f.head_yaw is None else f.head_yaw
        for j, f in enumerate(faces):
            if j not in used_f:
                self.tracks.append(self._welcome(f, now))
        self.at = now
        self.gone = [t for t in self.gone if now - t.seen <= self.BACK] + [t for t in self.tracks if now - t.seen > self.LOST]
        self.tracks = [t for t in self.tracks if now - t.seen <= self.LOST]
        if self.mist:
            for t in list(self.tracks):         # 陰から出かけた顔は、大きさや場所が狂って読める。落ち着いたところで、もう一度さっきの人かを見る
                if t.seen == now and t.who != "me" and not t.live.proof and not t.staring and 0 < len(t.looks) < 12:
                    self._give_back(t, now)
                    self._resume(t, now, True)
        for i, t in enumerate(self.tracks):
            if t.seen == now:
                if t.swapped(now):
                    if t.before and now - t.before.seen <= self.BACK:        # 前を横切った人に、記録が渡っていた。元の人が映り直すのを待つ
                        self.gone.append(t.before)
                    since = dict(looks=t.looks, real=t.real, live=t.live) if t.who == "me" else {}       # 本人の所に映っていた別の人。映ってからの分は、数え直さない
                    t = self.tracks[i] = Track(t.face, now, pace=t.pace, born=now, **since)
                t.identify()
                if t.who != "me" and t.marks and not t.live.proof:
                    self._prove(t, now)
                had = t.live.proof
                t.live.add(now, t.face, t.face.w >= self.s.eye_px)
                if had and had != BLINK and not t.live.proof:     # 写真らしいので取り消した。本物の人のこともあるので、まばたきを待つ間は貸す。まばたきの印は、もう10秒待ってある
                    t.lent = max(t.lent, now + 5)
                if t.before and now - t.before.seen > self.BACK:
                    t.before = None
                if t.who != "me" and t.marks and now - t.read > self.HOLD:       # 横顔や小さい顔が続き、照合できない。前にいた人の物かもしれない
                    t.forget()
                    t.alien = 0                          # 残すと、次に読めた顔を覚えない
                before = bool(t.looks) and t.looks[-1][1]
                t.looks.append((now, is_looking(t.face, self.s, before)))
                t.real.append(t.looks[-1])
                late = t.wait > 0 and now - t.stared >= self.s.clear         # いつもなら晴れている所。ちらっと見ただけでは、続きとみない
                often = before and t.looks[-1][1] and self._often(t, now, 10 if late else 4)
                if self.mist and not t.staring and t.who != "me" and t.face.feature is not None and (often or not late):
                    self._again(t, now)
                if self.mist and t.who == "other" and not t.staring and t.jump is None and now - t.stared <= max(self.s.clear, t.wait) + 0.5 and often:
                    # 途切れず追えている同じ顔が、少し目をそらして戻った。特徴を読めるのを待つと、見られている最中に晴れる
                    g = next((g for g in self.seen if g.mark is t.mark and g.seen < now), None)
                    if g:
                        t.staring = True
                        self._go_on(t, g, now, True)
                while len(t.looks) > 1 and t.looks[1][0] <= now - max(self.LONG, self.s.hold * 3):      # 何時間も映る人の分をためない
                    t.looks.popleft()

        mine = [t for t in self.tracks if t.who == "me" and t.seen == now]
        if len(mine) > 1 and any(sum(t.sure) > len(t.sure) / 2 for t in mine):       # 本人は1人。印を持ったまま、いまは似ていないほうを決め直す
            for t in mine:
                if len(t.sure) >= 3 and sum(t.sure) <= len(t.sure) / 2:
                    t.who, t.beside = "unsure", 0

    def _prove(self, t, now):
        """急に向き直ったときなど、別の人とみて数え直した顔が、顔の特徴で、少し前までいた人と分かった。本物の人だという証拠を返す。"""
        for g in self.gone + self.tracks:
            if g.seen < now and g.who != "me" and g.live.proof and g.marks and self._near(g, t, 2.0) and max(float(m @ t.marks[-1]) for m in g.marks) >= SAME:
                t.live = g.live.copy()           # 元の記録にも残す。ちらっと見て、また横を向いたときに使う
                return

    def _welcome(self, f, now):
        """新しく映った顔。さっきまで同じ場所にいた他人なら、本物の人だという証拠を引き継ぐ。"""
        t = Track(f, now, born=now)
        self._give_back(t, now)
        if self.mist and self._resume(t, now):
            return t
        for g in self.gone:
            if (g.who == "me" or g.maybe) and self._same_spot(g.face, f):        # 本人を少し見失った。暗い所やマスクだと、映り直してもすぐには決まらない
                t.maybe = True
                self.gone.remove(g)
                break
            if g.who == "other" and self._same_spot(g.face, f) and abs((f.head_yaw or 0) - (g.face.head_yaw or 0)) < 25:
                t.who, t.live = "other", g.live
                t.take(g, now)
                self.gone.remove(g)
                break
        return t

    def _give_back(self, t, now):
        """t のいる場所の記録を、横切った人が持っていったなら、取り返して控えに戻す。"""
        for i, k in enumerate(self.tracks):
            b = k.before
            if b and k is not t and now - b.seen <= self.BACK and self._same_spot(b.face, t.face) and not self._same_spot(k.face, t.face) and not self._differ(b, t):
                self.gone.append(b)
                self.tracks[i] = Track(k.face, k.seen, pace=k.pace, born=k.born)

    @staticmethod
    def _differ(a, b):
        """顔の特徴で、はっきり別の人と分かるか。"""
        return bool(a.marks and b.marks) and max(float(x @ y) for x in a.marks for y in b.marks) < DIFFERENT

    def _resume(self, t, now, late=False):
        """もやの間に少し見失った人が、すぐ近くに映り直した。同じ人とみて、数え直しの間に晴らさない。"""
        f, near = t.face, []
        for g in self.gone + self.tracks:
            d = ((g.face.x - f.x) ** 2 + (g.face.y - f.y) ** 2) ** 0.5 / max(g.face.w, f.w)
            if g.seen < now <= g.seen + 6 and g.seen - g.stared < 0.5 and d < 1.0 and 0.7 < f.w / g.face.w < 1.4 and abs((f.head_yaw or 0) - (g.face.head_yaw or 0)) < 45:
                if late and (not self._same_spot(g.face, f) or self._differ(g, t)):
                    continue
                near.append((d, id(g), g))
        if not near:
            return False
        g = min(near)[2]
        t.who, t.looks, t.staring, t.stared, t.lent = "other", self._past(g, now), True, g.stared, g.lent
        t.take(g, now)
        t.mark, t.held, t.again = g.mark, g.held, g.again       # 待ち(wait)は、場所だけでは渡さない
        t.before = g.keep()                      # 歩いて来た別の人だったら、控えに戻す
        t.hid = now if now - g.hid <= 1 else g.hid       # 陰から出てすぐの1コマが外れても、晴らさない
        if self._same_spot(g.face, f) and abs((f.head_yaw or 0) - (g.face.head_yaw or 0)) < 25:
            t.live = g.live
        elif g.live.proof:                       # ずれて映った物は、横の写真かもしれない。10秒のうちに、自分で証拠を出してもらう
            t.lent = now + 10
        for there in (self.gone, self.tracks):
            if g in there:
                there.remove(g)
        return True

    def _stares(self, t, now):
        if self.s.need_live and not t.live.proof and now >= t.lent:
            return False
        if t.seen != now or not t.looks[-1][1] and not t.staring:
            return False
        hold = min(self.s.hold, t.held) if t.staring else self.s.hold
        long = max(self.LONG, hold * 3)
        return self._looked(t, now, hold, self.s.ratio) or t.looks[-1][1] and self._looked(t, now, long, self.PART, False) and self._looked(t, now, self.LATE, self.PART, False)

    @staticmethod
    def _often(t, now, span=4):
        """直近 span 秒のうち、35%以上はこちらを見ていたか。ちらっと見るだけの人で、もやを残し続けない。"""
        last = [v for at, v in t.real if at > now - span]
        return sum(last) >= 0.35 * len(last)

    @staticmethod
    def _looked(t, now, span, part, begun=True):
        """いまから span 秒の間、part 以上の割合で見ていたか。begun なら、その初めにも見ていたこと。"""
        old = [v for at, v in t.looks if at <= now - span + 1e-6]
        new = [v for at, v in t.looks if at > now - span]
        return bool(old) and (old[-1] or t.staring or not begun) and len(new) >= (2 if span < 1 else 3) and sum(new) / len(new) >= part
