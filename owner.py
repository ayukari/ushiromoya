"""本人の顔の登録。写真は残さず、顔の特徴を表す数値だけを暗号化して保存する。"""
import time
import ctypes
import os
from ctypes import wintypes
from pathlib import Path
import numpy as np

SAVE = Path(__file__).parent / "data" / "本人.dat"
SAME = 0.35      # AuraFaceの数値で「同じ人」とみなす基準
KIND = b"AuraFace1"  # 別の部品で登録した数値と混ぜないための印


class Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char))]


def _dpapi(name, raw):
    """Windowsの暗号化。同じPCの同じユーザーでないと元に戻せない。"""
    buf = (ctypes.c_char * len(raw)).from_buffer_copy(raw)
    src, out = Blob(len(raw), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), Blob()
    done = getattr(ctypes.windll.crypt32, name)(ctypes.byref(src), None, None, None, None, 1, ctypes.byref(out))
    ctypes.memset(buf, 0, len(raw))
    if not done:
        raise OSError("暗号化の処理に失敗しました")
    try:
        return bytearray((ctypes.c_char * out.size).from_address(ctypes.addressof(out.data.contents)))
    finally:
        ctypes.memset(out.data, 0, out.size)         # 戻した顔の数値を、手放すメモリに残さない
        free = ctypes.windll.kernel32.LocalFree
        free.argtypes = [ctypes.c_void_p]
        free(ctypes.cast(out.data, ctypes.c_void_p))


def unit(v):
    v = np.asarray(v, np.float32).ravel()
    return v / (np.linalg.norm(v) + 1e-9)


class Owner:
    def __init__(self, features=()):
        parts = [unit(f) for f in features]
        self.features = np.array(parts, np.float32)
        for v in parts:
            v.fill(0)

    def __del__(self):                               # 消したときや登録し直したとき、手放す前に0で上書きする
        if hasattr(self, "features"):
            self.features.fill(0)

    def match(self, feature, yaw=0.0):
        """本人とどれだけ似ているか(-1〜1)。"""
        if feature is None or not len(self.features):
            return None
        v = unit(feature)
        like = self.features @ v
        v.fill(0)                                    # 使い終わった顔の数値を、メモリに残さない
        if abs(yaw or 0.0) <= 15 and len(like) == Enroll.EACH * 4:      # 正面の顔と、左右を向いて登録した数値。別人でも似やすいので割り引く
            like[Enroll.EACH:Enroll.EACH * 3] -= Enroll.ASIDE
        return float(like.max())

    def save(self, path=SAVE):
        path.parent.mkdir(exist_ok=True)
        spare = path.with_suffix(".new")
        raw = bytearray(KIND) + memoryview(self.features).cast("B")
        try:
            spare.write_bytes(_dpapi("CryptProtectData", raw))
            os.replace(spare, path)
        finally:                                     # 置き換えに失敗しても、書きかけの顔を残さない
            raw[:] = bytes(len(raw))
            spare.unlink(missing_ok=True)

    @staticmethod
    def wipe(path=SAVE):
        for p in (path.with_suffix(".new"), path):       # 途中で失敗しても、登録は残る順
            p.unlink(missing_ok=True)

    busy = False                 # 登録はあるが、ほかのソフトが使っていて読めなかった

    @classmethod
    def load(cls, path=SAVE):
        """登録がないか、読めなければ None。"""
        cls.busy = False
        try:
            for n in range(5):                           # ほかのソフトが、一瞬つかんでいることがある
                try:
                    data = path.read_bytes()
                    break
                except FileNotFoundError:
                    return None
                except OSError:
                    if n == 4:
                        cls.busy = True
                        return None
                    time.sleep(0.1)
            raw = _dpapi("CryptUnprotectData", data)
        except (OSError, ValueError):
            return None
        try:
            if not raw.startswith(KIND):
                return None
            a = np.frombuffer(raw, np.float32, offset=len(KIND)).reshape(-1, 512)
            return cls(a) if 0 < len(a) <= Enroll.EACH * 4 and np.isfinite(a).all() else None      # 登録で作る数より多い物は、書き足された物
        except ValueError:
            return None
        finally:
            raw[:] = bytes(len(raw))


class Enroll:
    """正面、左、右、下の順に向いてもらい、それぞれの特徴を集める。"""
    STEPS = [("カメラを見てください", lambda y, p: abs(y) < 12 and abs(p) < 25),
             ("顔を少し左へ向けてください", lambda y, p: 12 <= y <= 35),
             ("顔を少し右へ向けてください", lambda y, p: -35 <= y <= -12),
             ("顔を少し下へ向けてください", lambda y, p: p <= -10)]           # 左右のずれは aside で見る
    EACH = 6
    ASIDE = 0.07        # 正面の顔を、左右を向いた登録と比べるときに引く分
    BACK = 0.1          # 別の人ではないかと疑ったあとは、これだけ多く似るまで、初めの人に戻ったと見ない
    DOUBTS = ("途中で別の人に替わったようです。同じ人が映ってください", "同じ人か分かりません。少し正面へ戻してください",
              "別の人に替わったようです。初めの人が映るか、「もう一度」を押してください")

    def __init__(self):
        self.step, self.got, self.features, self.front = 0, 0, [], None
        self.other = None                # 別の人だと見え始めた時刻。続くなら、初めの顔が違っていたのかもしれない
        self.odd = 0                     # 似ていない顔が、続けて届いた数。1つだけなら、読みちがいかもしれない
        self.eased = False               # 疑ってすぐ映らなくなり、数え直したか。1回だけにする
        self.wary = False                # 疑ったまま、だれも映らなくなった。戻った人も、多めに似るまでは初めの人と見ない
        self.doubts = 0                  # 同じ段で、別の人ではないかと伝えた回数
        self.late = None                 # 進まなくなった時刻。長くなったら、直し方を出す
        self.now, self.fine = 0.0, -1e9  # いまの時刻と、最後に、使える顔が映っていた時刻
        self.missed = False              # そのあとに、使えないコマが来たか。遅いPCでコマの間が長いだけの物と分ける
        self.aside = 15                  # 下を向く番で、左右のずれを許す角度
        self.said, self.said_at = None, 0.0      # いま出している文と、それが最後に合っていた時刻
        self.gone = {}                   # それぞれの文を、最後に消した時刻
        self.blind = False               # いま出している文は、顔を使えなかったコマの物か

    def __del__(self):                               # やめたときも、集めた数値を残さない
        for v in self.features:
            v.fill(0)

    def stuck(self):
        """「もう一度」を押せるようにするか。別の人のまま8秒たったときと、同じ段で2回疑ったとき。どちらも文と一緒に出す。"""
        return self.doubts > 1 or self.said == self.DOUBTS[2]

    def add(self, faces, now=None):
        """顔を1コマ分受け取り、画面に出す文を返す。終わったら None。"""
        self.now = time.monotonic() if now is None else now
        near = sorted((f for f in faces if f.w >= 60), key=lambda f: -f.w)
        if not near:
            return self.trouble("カメラに顔を映してください", self.now)
        if len(near) > 1 and near[0].w < 1.8 * near[1].w:          # 後ろの席の人は小さく映るので、かまわず進める
            return self.trouble("後ろの人も映っています。カメラに近づくか、向きを変えてください", self.now)
        if near[0].w < 150:
            return self.trouble("もう少しカメラに近づいてください", self.now)
        gap, self.fine = self.now - self.fine, self.now
        lost = max(0.0, gap - 0.5)
        self.late, self.other = (None if t is None else t + lost for t in (self.late, self.other))      # 顔を使えなかった間は、待った時間に数えない
        self.said_at = min(self.now, self.said_at + max(0.0, gap - 0.25))      # 映り直した初めの1コマだけでは、文を替えない
        if lost and self.missed and 0 < self.odd < 4 and not self.eased:      # 疑ってすぐ映らなくなった。席を立つときの、流れた顔かもしれないので、見比べ直す
            self.odd, self.eased = 0, True
        self.missed = False
        return self._turn(near[0])

    def trouble(self, text, now=None):
        """このコマは登録に使わない。使える顔が0.5秒映らなかったら、直してほしいことを伝える。"""
        self.now, self.missed = time.monotonic() if now is None else now, True
        if self.now - self.fine > 3:                 # 席を立ったのかもしれない。ときどき顔が抜けるだけなら、疑いの文を消さない
            self.wary = self.wary or self.other is not None
            self.other, self.doubts = None, 0
        if self.now - self.fine >= 0.5 and self._say(text) == text:
            self.blind = True
        return self.said

    def _say(self, text, soon=False):
        """出す文を決める。soon なら、すぐ替える。ほかは、境目で行き来しないよう、0.5秒続けて替わったとき。直す文は、消してから1.5秒は出し直さない。"""
        if text == self.said:
            self.said_at = self.now
        elif soon or self.said is None or self.now - self.said_at >= 0.5 and (text == self.STEPS[self.step][0] or self.now - self.gone.get(text, -1e9) >= 1.5):
            self.gone[self.said] = self.said_at = self.now
            self.said, self.blind = text, False
            self.doubts += text in self.DOUBTS[:2]
        return self.said

    def _guide(self, f):
        """いまの段で出す文と、向きが合っているか。"""
        text, right = self.STEPS[self.step]
        front = self.front or (0, 0)                     # 2つ目からは、正面からの差で見る
        yaw, pitch = f.head_yaw - front[0], f.head_pitch - front[1]
        wait = 0 if self.late is None else self.now - self.late
        if self.step == 3 and wait > 4:                  # 初めの正面がずれていて、正面へ戻しても15度あたりに残る人を、止めない
            self.aside = 22
        ok = right(yaw, pitch) and (self.step != 3 or abs(yaw) < self.aside)
        side = {1: yaw, 2: -yaw}.get(self.step, 0)       # 向いてほしい側へ、どれだけ向いたか
        if side > 35:
            text = "向けすぎです。少し戻してください"
        elif self.step == 0 and wait > 2.5 and not ok:
            text = "顔がカメラのほうを向いていません。画面ではなく、カメラを見てください"
        elif self.step == 2 and side <= -12 and wait > 6:      # 左から戻る途中には言わない
            text = "反対です。顔を少し右へ向けてください"
        elif self.step == 3 and pitch >= 5 and wait > 6:
            text = "上を向いています。あごを引いて、少し下へ向けてください"
        elif self.step == 1 and side <= -12:             # 右の番は、上で少し待ってから言う
            text = "反対です。顔を少し左へ向けてください"
        elif self.step == 3 and abs(yaw) >= self.aside:
            text = "顔を正面に戻してから、少し下へ向けてください"
        elif self.step and wait > 6 and not ok:          # 向きは合っているが、足りない
            text = "もう少し" + ("左", "右", "下")[self.step - 1] + "へ向けてください"
        return text, ok

    def _turn(self, f):
        """大きさに問題のない顔1コマで、向きを見て登録を進める。"""
        if f.head_yaw is None:
            return self._say(self.STEPS[self.step][0], self.blind)
        text, ok = self._guide(f)
        if self.late is None and not ok:
            self.late = self.now
        if f.feature is not None:
            v = unit(f.feature)
            if not self.features or max(float(v @ g) for g in self.features) >= SAME + (self.wary or self.other is not None) * self.BACK:
                self.other, self.wary = None, False
            elif ok:                                     # 横を向きすぎた顔は似にくいので、合った向きのときだけ疑う
                self.other, self.odd, self.eased = (self.now, 1, False) if self.other is None else (self.other, self.odd + 1, self.eased)
            if self.other is not None or not ok:         # 登録に使わない
                v.fill(0)
        if self.other is not None and self.odd > 1:      # 1回の読みちがいでは言わない。言ったら、初めの人に戻るまで出し続ける
            return self._say(self.DOUBTS[2 if self.now - self.other > 8 else 1 if self.step else 0], self.blind)
        if ok and f.feature is not None and self.other is None:
            self.features.append(v)
            self.got, self.late = self.got + 1, None     # 向きが、合う所の境目で揺れているだけの人にも、直し方を出せるように
            if self.got >= self.EACH:
                if not self.step:
                    self.front = (f.head_yaw, f.head_pitch)
                self.step, self.got, self.doubts = self.step + 1, 0, 0
                if self.step == len(self.STEPS):
                    return None
                text = self._guide(f)[0]                 # 次の段の文は、すぐ出す
        return self._say(text, ok or self.blind)
