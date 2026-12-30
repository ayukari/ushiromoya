"""PCそのものの揺れを、背景の動きから測る。膝の上で使うと、壁のポスターも動いて見えるため。"""
import cv2
import numpy as np

WIDE, BLOCK = 480, 64      # 小さくした映像の幅 / 比べる四角の大きさ
FAR = 8.0                  # 基準の絵からこれだけ動いたら、基準を取り直す


def drift(way, x, y):
    """映像のその場所が、見始めてからどれだけずれたか(元の画素)。way は Steady.move の答え。"""
    if way is None:
        return None
    old = np.linalg.solve(way[:2, :2], np.array([x, y]) - way[:2, 2])
    return float(x - old[0]), float(y - old[1])


class Steady:
    def __init__(self):
        self.key, self.base = None, np.eye(3)
        self.window = cv2.createHanningWindow((BLOCK, BLOCK), cv2.CV_32F)

    def move(self, frame, boxes=()):
        """見始めてからの映像の動き(ずれ、傾き、伸び縮み)。boxes は人の顔 (左, 上, 幅, 高さ)。測れなければ None。
        傾くと場所ごとにずれが違うので、1つの値でなく 3x3 の行列で返す。顔の場所でのずれは drift で出す。"""
        k = WIDE / frame.shape[1]
        img = cv2.cvtColor(cv2.resize(frame, None, fx=k, fy=k, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY).astype(np.float32)
        if self.key is None or self.key.shape != img.shape:
            self._keep(img, boxes, k)
            return self._full(self.base, k)
        found, where = [], []
        h, w = img.shape
        for y in np.linspace(0, h - BLOCK, max(1, h // BLOCK)).astype(int):
            for x in np.linspace(0, w - BLOCK, max(1, w // BLOCK)).astype(int):
                # 顔と、その下の体は数えない
                if any(x < (bx + 1.6 * bw) * k and x + BLOCK > (bx - 0.6 * bw) * k and y + BLOCK > (by - 0.3 * bh) * k for bx, by, bw, bh in boxes):
                    continue
                a, b = self.key[y:y + BLOCK, x:x + BLOCK], img[y:y + BLOCK, x:x + BLOCK]
                if a.std() < 7:                      # 無地の壁。映像のざらつきだけでは測れない
                    continue
                d, sure = cv2.phaseCorrelate(a, b, self.window)
                if sure > 0.3:
                    found.append(d)
                    where.append((x + BLOCK / 2, y + BLOCK / 2))
        # 模様が片側だけなら、窓の外や人の動きと区別できない
        if len(found) >= 3 and np.ptp([x for x, _ in where]) >= 0.4 * w:
            a, d = np.array(where), np.array(found)
            m, ok = cv2.estimateAffinePartial2D(a, a + d, method=cv2.RANSAC, ransacReprojThreshold=0.7)
            if m is not None and ok.mean() >= 0.6 and ok.sum() >= 3:       # ばらばらなら、背景ではなく物が動いている
                now = np.vstack([m, [0, 0, 1]]) @ self.base
                corners = np.array([[0, 0, 1], [w, 0, 1], [0, h, 1], [w, h, 1]], float).T
                if np.hypot(*(m @ corners - corners[:2])).max() > FAR:
                    self._keep(img, boxes, k)
                    self.base = now
                return self._full(now, k)
        self._keep(img, boxes, k)
        self.base = np.eye(3)
        return None

    def _keep(self, img, boxes, k):
        """基準の絵を取り替える。長く持つので、見つけた顔の所は塗りつぶす。前の絵は0で上書きしてから手放す。"""
        for x, y, w, h in boxes:
            img[max(0, int((y - 0.4 * h) * k)):max(0, int((y + 1.1 * h) * k) + 1), max(0, int((x - 0.2 * w) * k)):max(0, int((x + 1.2 * w) * k) + 1)] = 0
        self.drop()
        self.key = img

    def drop(self):
        if self.key is not None:
            self.key.fill(0)
        self.key, self.base = None, np.eye(3)

    @staticmethod
    def _full(way, k):
        """小さくした映像での動きを、元の画素に直す。"""
        way = way.copy()
        way[:2, 2] /= k
        return way
