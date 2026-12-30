"""本物の人か、写真やポスターかを見分ける。

写真は平らで、まばたきせず、目だけが動くこともない。次のどれか1つを見たら本物とする。
  まばたき: 目が閉じて、すぐ開いた
  目の動き: 顔は止まったまま、目だけが動いた
  立体感  : 顔の向きが変わり、点の動きが「平らな板」では説明できない
  体の揺れ: 何秒もかけて、位置がなめらかに少しずつ動き続けた(まばたきを読めない遠い人や眼鏡の人のため)。PCの揺れは差し引き、大きく揺れた1秒は使わない
写真の前に人の頭などが重なると、読み違えて印が付く。印のあとで、しばらくまばたきがなく、次のどちらかなら取り消す。
  5秒間、まったく動かない / 「立体感」のすぐあとに、前とまったく同じ顔に戻った
動画に映った人は見分けられない。
"""
from collections import deque
import cv2
import numpy as np

BLINK, EYE, DEPTH, SWAY = "まばたき", "目の動き", "立体感", "体の揺れ"
# 傾けた写真での実測: 目の閉じ具合は0.04以下、板からのずれは約1%(激しく振ると約2.6%)。立体の顔は約5%
BLINK_RISE = 0.20
BLINK_FAR, FAR_FACE = 0.25, 60       # 遠い人のまばたき。本物の人の動画では幅70画素で0.39〜0.72、静止画のざらつきは0.14まで
EYE_MOVE = 12.0
TURN = 12.0
BEND = 0.035
TURN_FRAMES = 3      # 続けてこの回数確認できたら立体とみなす
SWAY_TIME = 7        # 1秒ごとの平均の位置を、この数だけ比べる
SWAY_ALL, SWAY_STEP = 0.08, 0.02     # 全体の動き / 1秒の動き(顔の幅との比)。PCを一度動かしただけでは、続けて動いたことにならない
SHAKE = 0.012        # 1秒のうちにPCの揺れがこれだけあれば、その1秒は使わない(顔の幅との比)。奥行きと首振りの分は、差し引けない
SAME, KEPT = 0.008, 14.0      # 前と同じ顔とみなす、点のずれ(顔の幅との比) / 比べるために覚えておく秒数
BACK = 12.0          # 前と比べるのは、立体感を認めてからこの秒数まで
STILL, STILL_TIME = 0.007, 5         # まったく動かないとみなす、1秒ごとの平均のずれ / その秒数。写真は0.3〜0.5%、本物の人の動画では1.6%以上
AWAKE = 10.0         # まばたきを見てから、この秒数は取り消さない
SWAY_JUMP = 0.05     # 約0.3秒でこれより動いたら、人の揺れではなく検出のふらつき(顔の幅との比)


def bend(a, b):
    """点の動きを平らな板の動きで説明したときに残るずれ(顔の大きさとの比)。"""
    h, _ = cv2.findHomography(a, b, 0)
    if h is None:
        return 0.0
    q = cv2.perspectiveTransform(a[None], h)[0]
    return float(np.sqrt(((q - b) ** 2).sum(1).mean()) / np.linalg.norm(np.ptp(b, 0)))


class Liveness:
    SPAN = 4.0      # この秒数の間の動きを見る

    def __init__(self):
        self.past = deque()
        self.proof = None
        self.turns = 0
        self.spots = deque(maxlen=SWAY_TIME)     # 1秒ごとの平均の位置
        self.second = []
        self.shapes = deque()                    # 直近 KEPT 秒の点の位置
        self.olds = None                         # 立体感を認める前の、1秒ごとの平均の位置
        self.flat = -1e9                         # この時刻までは、立体感と目の動きでは認めない。取り消した直後
        self.since = 0.0                         # 証拠が付いた時刻
        self.wink = -1e9                         # 最後にまばたきを見た時刻

    def add(self, now, f, eyes_ok):
        """本物だと分かったら、その証拠の名前を返す。見失うまで覚えておくが、写真らしいと分かったら取り消す。"""
        if f.head_yaw is None or f.points is None:
            return self.proof
        self.shapes.append((now, f.points - (f.drift or (0.0, 0.0))))
        while now - self.shapes[0][0] > KEPT:
            self.shapes.popleft()
        self.past.append((now, f.head_yaw, f.head_pitch, f.eye_yaw, f.eye_pitch, f.blink, f.points))
        while now - self.past[0][0] > self.SPAN:
            self.past.popleft()
        v = np.array([p[:6] for p in self.past])
        blinked = len(v) >= 3 and f.w >= FAR_FACE and self._blinked(v, BLINK_RISE if eyes_ok else BLINK_FAR)
        if blinked:
            self.wink = now
        if self.proof:
            if now - self.wink > AWAKE and (self._still(now, f.w) or self.proof == DEPTH and now - self.since <= BACK and self._back(now, f.w)):
                self.proof, self.olds, self.flat, self.turns = None, None, now + 60, 0
                self.past.clear()
                self.spots.clear()
                self.second = []
            return self.proof
        if self._swayed(now, f):
            self.proof = SWAY
        elif blinked:
            self.proof = BLINK
        elif len(v) >= 3 and now >= self.flat:
            if eyes_ok and self._eyes_moved(v):
                self.proof = EYE
            else:
                self.turns = self.turns + 1 if self._turned(v) else 0
                if self.turns >= TURN_FRAMES:
                    self.proof, self.olds = DEPTH, self._means(now - 0.3)
        if self.proof:
            self.since = now
        return self.proof

    def copy(self):
        """証拠だけの写し。動きの記録は取り直す。"""
        new = Liveness()
        new.proof, new.since, new.wink, new.flat = self.proof, self.since, self.wink, self.flat
        new.settle()
        return new

    def settle(self):
        """別の顔の点が混ざったかもしれない。証拠は残し、動きの記録だけ取り直す。"""
        self.past.clear()
        self.shapes.clear()
        self.spots.clear()
        self.second, self.olds, self.turns = [], (), 0

    def _means(self, until):
        """until より前の、1秒ごとの平均の位置。0.25秒ずつずらす。"""
        old, out = [(t, p) for t, p in self.shapes if t < until], []
        while old:
            part = [p for t, p in old if t - old[0][0] < 1.0]
            if old[-1][0] - old[0][0] < 0.7:
                break
            out.append(np.mean(part, 0))
            nxt = old[0][0] + 0.25
            old = [q for q in old if q[0] >= nxt]
        return np.array(out)

    def _still(self, now, w):
        """直近 STILL_TIME 秒、1秒ごとの平均の形と場所が、まったく動いていないか。"""
        old = [(now - t, p) for t, p in self.shapes if now - t < STILL_TIME]
        if now - self.since < STILL_TIME or old[0][0] < STILL_TIME - 0.5:
            return False
        part = [[p for ago, p in old if k <= ago < k + 1] for k in range(STILL_TIME)]
        if min(map(len, part)) < 2:
            return False
        v = np.array([np.mean(q, 0) for q in part])
        return bool(np.sqrt(((v - v.mean(0)) ** 2).sum(2).mean(1)).max() / w < STILL)

    def _back(self, now, w):
        """直近1秒の顔が、立体感を認める前とまったく同じ形と場所に戻ったか。生きた人は、ここまで同じには戻らない。"""
        last = [p for t, p in self.shapes if now - t < 1.0]
        if len(last) < 4 or now - self.since < 1.0 or not len(self.olds):
            return False
        d = self.olds - np.mean(last, 0)
        return bool((np.sqrt((d ** 2).sum(2).mean(1)) / w < SAME).any())

    def _swayed(self, now, f):
        if self.second and now - self.second[0][0] >= 1.0:
            self.spots.append(self._middle(f.w))
            self.second = []
            if len(self.spots) == SWAY_TIME and all(s is not None for s in self.spots):
                v = np.array(self.spots)
                steps = np.hypot(*np.diff(v[:, :2], axis=0).T) / f.w
                if max(np.ptp(v[:, 0]), np.ptp(v[:, 1])) / f.w >= SWAY_ALL and (steps >= SWAY_STEP).sum() >= 4:
                    return True
        x, y = np.mean(f.points, 0) - f.drift if f.drift is not None else (np.nan, np.nan)
        self.second.append((now, x, y, *(f.drift or (np.nan, np.nan))))
        return False

    def _middle(self, w):
        """この1秒の平均の位置。PCの揺れを測れなかったか、位置が跳んだ1秒は None。"""
        v = np.array(self.second)
        if len(v) < 2 or np.isnan(v).any():
            return None
        if np.ptp(v[:, 3:], 0).max() / w > SHAKE:
            return None
        part = np.minimum((v[:, 0] - v[0, 0]) * 3, 2).astype(int)        # 1コマごとのざらつきは、真ん中の値でならす
        mids = np.array([np.median(v[part == i, 1:3], 0) for i in np.unique(part)])
        return None if (np.hypot(*np.diff(mids, axis=0).T) / w > SWAY_JUMP).any() else v[:, 1:3].mean(0)

    @staticmethod
    def _blinked(v, rise):
        v = v[v[:, 0] >= v[-1, 0] - 1.5]          # 直近1.5秒の中で、開→閉→開
        if len(v) < 3 or np.ptp(v[:, 1]) > 10 or np.ptp(v[:, 2]) > 10:
            return False
        b = v[:, 5]
        k = int(b[1:-1].argmax()) + 1
        base = np.median(np.delete(b, k))         # ふだんの閉じ具合。半目のままの顔は、写真でも値が揺れるので厳しくする
        rise = max(rise, 0.35) if base > 0.2 else rise
        up = b[k] - max(b[:k].min(), b[k + 1:].min())
        calm = np.abs(np.diff(b))[[i for i in range(len(b) - 1) if i not in (k - 1, k)]]       # 山のほかのざわつき。半目の写真は全体が揺れる
        return up >= rise and (len(calm) < 2 or up >= 3 * np.median(calm))

    @staticmethod
    def _eyes_moved(v):
        if len(v) < 8:
            return False
        a, b = np.median(v[-8:-4], 0), np.median(v[-4:], 0)
        steady = np.ptp(v[-8:, 1]) < 5 and np.ptp(v[-8:, 2]) < 5
        # 目を閉じかけたときの値の乱れは数えない
        return bool(steady and v[-8:, 5].max() < 0.35 and np.hypot(b[3] - a[3], b[4] - a[4]) >= EYE_MOVE)

    def _turned(self, v):
        d = np.hypot(v[:, 1] - v[-1, 1], v[:, 2] - v[-1, 2])
        for i in np.flatnonzero(d >= TURN):
            # 写真の差し替えのように、一瞬で変わったものは数えない
            steps = np.hypot(np.diff(v[i:, 1]), np.diff(v[i:, 2]))
            if steps.max() < 0.6 * d[i] and bend(self.past[i][6], self.past[-1][6]) >= BEND:
                return True
        return False
