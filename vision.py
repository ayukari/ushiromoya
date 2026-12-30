"""カメラ映像から、顔の位置と視線の角度を読む。映像は保存も送信もしない。"""
import ctypes
from dataclasses import replace
import io
import os
import sys
import time
from time import perf_counter      # 試験で時計を差し替えても、重さは本当の時間で測る
import zipfile
from pathlib import Path
from types import ModuleType
import cv2
os.environ.setdefault("MPLCONFIGDIR", str(Path(__file__).parent / "data" / "mpl"))     # 部品が作る控えも、このフォルダの外には置かない
import numpy as np
import quiet
# mediapipe は、ここでは使わないグラフの部品(matplotlib)と録音の部品(sounddevice)まで読み込み、始まりを遅くする。
# 読み込む間だけ空の物を置いて避ける。済んだら外すので、ほかから本物を読み込める
_spare = {"matplotlib": ModuleType("matplotlib"), "matplotlib.pyplot": ModuleType("matplotlib.pyplot"), "sounddevice": None}
_spare["matplotlib"].pyplot = _spare["matplotlib.pyplot"]
_spare = {} if "matplotlib" in sys.modules or "sounddevice" in sys.modules else _spare
sys.modules.update(_spare)
try:
    import mediapipe as mp
    from mediapipe.tasks.python import BaseOptions, vision
finally:
    for _name in _spare:
        sys.modules.pop(_name, None)
from gaze import Face
from steady import Steady, drift

MODELS = Path(__file__).parent / "models"
# 表情で動きにくい点(鼻、目尻と目頭、額、頬骨、こめかみ、耳の前)
RIGID = [1, 4, 5, 6, 168, 197, 195, 98, 327, 33, 133, 362, 263, 10, 151, 9, 109, 338, 67, 297,
         116, 345, 117, 346, 118, 347, 50, 280, 127, 356, 234, 454, 93, 323, 54, 284]
SPREAD = 2.45                        # 点の散らばりから、顔の幅を出す係数
EYE_YAW, EYE_PITCH = 35.0, 25.0     # 目を動かしきったときの、おおよその角度


def head_angles(m):
    """顔の向きの行列から、左右と上下の角度を出す。"""
    x, y, z = np.asarray(m)[:3, 2]
    return float(np.degrees(np.arctan2(x, z))), float(np.degrees(np.arctan2(y, np.hypot(x, z))))


def eye_angles(shapes):
    b = {c.category_name: c.score for c in shapes}
    g = lambda n: b.get("eyeLook" + n, 0.0)
    yaw = (g("OutLeft") - g("InLeft") + g("InRight") - g("OutRight")) / 2
    pitch = (g("UpLeft") - g("DownLeft") + g("UpRight") - g("DownRight")) / 2
    return yaw * EYE_YAW, pitch * EYE_PITCH


MIN_SCORE = 0.6
# 検出器は近い顔が得意なので、画面を重ねて分け、遠い顔も大きく見せる。(区画の大きさ, ずらす幅, 何コマに1回調べるか)
TILES = (640, 427, 3), (320, 225, 9)
SMALL = 45                # これより小さい顔(約3mより先)は数えない
# 目の中心2つ、鼻先、口の両端(画像の左から)。照合の部品に渡す前に、この位置へそろえる
FIVE = ((33, 133), (362, 263), (1,), (61,), (291,))
HEAVY = 0.3               # 照合1回がこの秒数より長いPCでは、糸(スレッド)を2本に戻す
PLACE = np.float32([[38.2946, 51.6963], [73.5318, 51.5014], [56.0252, 71.7366], [41.5493, 92.3655], [70.7299, 92.2041]])


def align(frame, five):
    """顔を112x112の決まった位置にそろえる。"""
    m, _ = cv2.estimateAffinePartial2D(five, PLACE, method=cv2.LMEDS)
    return None if m is None else cv2.warpAffine(frame, m, (112, 112))


def lighten(chip):
    """暗い顔は、ざらつきをならし、明るさをそろえてから照合する。暗すぎて別人と区別できないときは None。"""
    light = float(chip.mean())
    if light >= 60:
        return chip
    if light < 14:
        return None
    soft = cv2.bilateralFilter(chip, 5, 18, 3)
    wide = soft * (110 / light)
    out = np.clip(wide, 0, 255, out=wide).astype(np.uint8)
    soft.fill(0)
    wide.fill(0)
    return out


def overlap(a, b):
    w = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    h = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    return w * h / min(a[2] * a[3], b[2] * b[3]) if w > 0 and h > 0 else 0.0


class Reader:
    EVERY, SURE = 0.3, 3.0       # 照合の間隔(秒): ふだん / 続けて同じ人だと分かったあと
    steady = None

    def __init__(self):
        quiet.hush(ctypes.CDLL(str(Path(mp.__file__).parent / "tasks/c/libmediapipe.dll")))      # 使われ方の送信を止める
        # 日本語を含むパスでも開けるよう、中身を読んで渡す
        task = (MODELS / "face_landmarker.task").read_bytes()
        with zipfile.ZipFile(io.BytesIO(task)) as z:        # 同じファイルに入っているGoogleの検出器を使う
            finder = z.read("face_detector.tflite")
        self.finder = vision.FaceDetector.create_from_options(vision.FaceDetectorOptions(
            base_options=BaseOptions(model_asset_buffer=finder), min_detection_confidence=MIN_SCORE))
        self.marker = vision.FaceLandmarker.create_from_options(vision.FaceLandmarkerOptions(
            base_options=BaseOptions(model_asset_buffer=task),
            num_faces=4, output_face_blendshapes=True, output_facial_transformation_matrixes=True))
        # 261MBをメモリへ写さず、ファイルのまま見せる(始めるときのメモリの山が、その分低くなる)
        raw = np.memmap(MODELS / "glintr100.onnx", np.uint8, "r")
        raw[::4096].max()                        # 先に全部をたどって読ませる。下の行の中で読むと、その間、窓が動かない
        self.namer = cv2.dnn.readNetFromONNX(raw)
        del raw
        self.heavy = 0                           # 照合が続けて HEAVY 秒を超えた回数
        self.sheets = {}                         # 色を直した映像と区画を置く紙。コマごとに取り直すと遅いので使い回し、読み終えるたびに0で上書きする
        self.used = None                         # 照合の部品を最後に使った時刻。中に、最後の人の数値が残っている
        self.dirty = False                       # 1度でも映像を読んだか
        self.named = []
        self.fresh()

    def blank(self):
        """照合の部品に残る、最後の人の顔と数値を、空の絵で上書きする。"""
        self.used = None
        cv2.setNumThreads(2)                     # 止めるときに待たせない
        for _ in range(3):                       # 1回だと、部品の中で使い終わった場所に跡が残ることがある
            self.namer.setInput(np.zeros((1, 3, 112, 112), np.float32))
            self.namer.forward()
        cv2.setNumThreads(2 if self.heavy >= 3 else 1)

    def wipe(self):
        """部品の中に残った顔と数値を消す。このあとは使えない。"""
        self.fresh()
        self.blank()
        self.finder.close()
        self.marker.close()

    def forget(self):
        """覚えている人の数値を、0で上書きしてから手放す。"""
        for n in self.named:
            n[4].fill(0)
        self.named, self.calm = [], []

    def fresh(self):
        """前の見張りで覚えたことを捨てる。"""
        self.forget()
        self.mine = None                         # 本人と分かっている顔の (x, y, 幅)
        self.waiting, self.newcomer = [], False  # 照合を待っている初めての顔の場所 / 前のコマで照合したのが初めての顔か
        self.wary = []                           # 本人としたが、いまは似ていない顔の場所。照合の間隔を空けない
        self.calm = []                           # よそ見が続いている人の、前に読んだ顔
        if self.steady:
            self.steady.drop()
        self.steady = Steady()
        self.eager = False                       # 登録中。同じ人でも、照合の間隔を空けない
        self.named = []                          # 最近照合した顔の [x, y, 幅, 照合した時刻, 数値, 続けて同じ人だった回数, 見えた時刻]
        self.gap, self.at = 0.1, None            # コマの間隔(秒) / 前のコマの時刻
        self.turn, self.warm = 0, {}             # 何コマ目か / 顔が見つかった区画と、そのコマ
        self.fine = {}                           # 最近細かく読んだ顔の (x, y) → そのときの枠の真ん中、何コマ目か、暗すぎたか

    def _sheet(self, use, shape):
        if (use, shape) not in self.sheets:
            self.sheets[use, shape] = np.zeros(shape, np.uint8)
        return self.sheets[use, shape]

    def _find(self, frame):
        try:
            return self._search(frame)
        finally:                                 # 途中で失敗しても、映像を残さない
            for a in self.sheets.values():
                a.fill(0)
            if len(self.sheets) > 6:             # 映像の大きさが何度も変わった
                self.sheets.clear()

    def _search(self, frame):
        """(左, 上, 幅, 高さ, 顔らしさ) を大きい順に。"""
        h, w = frame.shape[:2]
        k = min(1.0, 1920 / w)
        src = cv2.resize(frame, None, fx=k, fy=k) if k < 1 else frame
        img = cv2.cvtColor(src, cv2.COLOR_BGR2RGB, dst=self._sheet("全体", src.shape))
        ih, iw = img.shape[:2]
        spots = lambda n, tile, step: sorted({max(0, min(v, n - tile)) for v in range(0, max(1, n - tile + step), step)})
        views = [(0, 0, img, 1)] + [(x, y, img[y:y + t, x:x + t], turn) for t, step, turn in TILES for y in spots(ih, t, step) for x in spots(iw, t, step)]
        found, seen = [], []
        self.turn += 1
        # だれも見つかっていない区画は、順番に回して調べる。顔のある区画は毎コマ、先に見る
        hot = lambda n: self.turn - self.warm.get(n, -99) <= 12
        for n in [0] + sorted(range(1, len(views)), key=lambda n: not hot(n)):
            ox, oy, part, turn = views[n]
            if (self.turn + n) % turn and not hot(n):
                continue
            if n:                                # 部品は、すき間なく並んだ絵しか受け取らない
                sheet = self._sheet("区画", part.shape)
                np.copyto(sheet, part)
                part = sheet
            res = self.finder.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=part))
            for d in res.detections:
                b, ph, pw = d.bounding_box, *part.shape[:2]
                # 分け目で切れた顔は、隣の分け目か全体の方で拾う
                cut = (b.origin_x < 2 and ox) or (b.origin_y < 2 and oy) or (b.origin_x + b.width > pw - 2 and ox + pw < iw) or (b.origin_y + b.height > ph - 2 and oy + ph < ih)
                box = (b.origin_x + ox, b.origin_y + oy, b.width, b.height)
                if n and not cut and all(overlap(box, q) < 0.4 for q in seen):      # ほかの区画でまだ見ていない顔
                    self.warm[n] = self.turn
                if not cut:
                    seen.append(box)
                found.append((bool(cut), -d.categories[0].score, box))
        keep = []
        for _, s, b in sorted(found):
            if all(overlap(b, q[0]) < 0.4 for q in keep):
                keep.append((b, -s))
        out = []
        for (x, y, bw, bh), s in keep:          # 枠を、顔そのものの幅にそろえる
            fw = 0.89 * bw
            if fw / k < SMALL:
                continue
            out.append(((x + bw / 2 - fw / 2) / k, (y + 0.43 * bh - 0.62 * fw) / k, fw / k, 1.24 * fw / k, s))
        return sorted(out, key=lambda r: -r[2])

    def read(self, frame):
        faces, chips, now = [], [], time.monotonic()
        self.dirty = True
        if self.at:
            self.gap += 0.3 * (min(1.0, now - self.at) - self.gap)
        self.at = now
        rest = 3 if self.gap < 0.15 else 2           # 何コマに1回、細かく読むか。コマが少ないときは、気づくのが遅れないように
        found = self._find(frame)
        self.fine = {k: v for k, v in self.fine.items() if self.turn - v[2] <= 6}
        way = self.steady.move(frame, [f[:4] for f in found])
        for *box, score in found[:8]:                    # 人数が多いときは、大きい顔から。揺れを測る絵では、残りも塗りつぶす
            x, y, w, h = box
            me = self.mine
            if me and self.turn % 3 and self._still(x + w / 2, y + h / 2, w, *me):
                self._seen(*me, now)
                faces.append(Face(*me, score=float(score), dim=self.fine[me[:2]][3], drift=drift(way, me[0], me[1])))       # 本人と分かっている顔は、3コマに1回だけ細かく読む
                continue
            old = next(((n, c) for n, c in enumerate(self.calm) if self._still(x + w / 2, y + h / 2, w, c.x, c.y, c.w)), None)
            if old and (self.turn + old[0]) % rest:
                self._seen(old[1].x, old[1].y, old[1].w, now)
                faces.append(replace(old[1], feature=None, who=None, drift=drift(way, old[1].x, old[1].y)))
                continue
            face, five = self._face(frame, *box, float(score))
            at = face if face.points is None else np.mean(face.points, 0)
            face.drift = drift(way, *(at if at is not face else (face.x, face.y)))
            if face.w >= 60 and five is not None:
                raw = chip = align(frame, five)
                if raw is not None:
                    chip = lighten(raw)
                    face.dim = chip is None
                    if chip is not raw:
                        raw.fill(0)
                if chip is not None:
                    chips.append((face, chip))
            self.fine[face.x, face.y] = x + w / 2, y + h / 2, self.turn, face.dim
            faces.append(face)
        self._name(chips, time.monotonic())
        for _, chip in chips:                        # 顔の切り抜きも、使い終わったら上書きする
            chip.fill(0)
        if self.used and time.monotonic() - self.used > 5:       # 照合する人がいなくなった
            self.blank()
        return faces

    def _still(self, x, y, w, *face):
        """枠が、前に細かく読んだ顔 (x, y, 幅) と同じ物で、そのときの枠からほとんど動いていないか。首を回すと、枠も横へ動く。"""
        old = self.fine.get(face[:2])
        same = abs(x - face[0]) < 0.3 * w and abs(y - face[1]) < 0.4 * w and 0.75 < w / face[2] < 1.33
        return same and old is not None and abs(x - old[0]) < 0.12 * w and abs(y - old[1]) < 0.15 * w

    def _seen(self, x, y, w, now):
        """細かく読まないコマでも、そこに顔があったことは覚える。見えなくなったと思って、照合し直さないように。"""
        for n in self.named:
            if abs(n[0] - x) < 0.5 * w and abs(n[1] - y) < 0.5 * w and 0.75 < n[2] / w < 1.33 and now - n[6] <= 0.5:
                n[6] = now

    def _name(self, chips, now):
        """照合は重いので、1コマに1人、同じ人は EVERY 秒おきにする。長く照合していない顔から。"""
        for n in self.named:
            if now - n[3] >= 5:
                n[4].fill(0)
        self.named = [n for n in self.named if now - n[3] < 5]
        due = []
        for face, chip in chips:
            reach = 0.5 * face.w                     # 並んだ2人を1人と数えないよう、狭く見る
            near = [n for n in self.named if abs(n[0] - face.x) < reach and abs(n[1] - face.y) < reach and 0.5 < n[2] / face.w < 2]
            last = max((n[3] for n in near), default=-1e9)
            calm = near and max(near, key=lambda n: n[3])
            if calm and now - calm[6] > 0.5:         # 少しでも見えなくなったら、人が替わったかもしれない
                calm[5] = 0
            if calm:
                calm[6] = now
            usable = abs(face.head_yaw or 0) <= 40 and face.w >= 60          # 本人かどうかを決められる顔か
            if calm and usable and not calm[7]:      # 横を向いていた人が、こちらを向いた
                calm[5] = 0
            wary = any(abs(x - face.x) < 0.5 * face.w and abs(y - face.y) < 0.5 * face.w for x, y, _ in self.wary)
            still = calm and not wary and calm[5] >= 6 and abs(calm[0] - face.x) < 0.5 * face.w and 0.8 < calm[2] / face.w < 1.25
            if now - last >= (self.SURE if still and not self.eager else self.EVERY):
                waited = any(abs(x - face.x) < reach and abs(y - face.y) < reach for x, y in self.waiting)
                # 本人かどうかを決められない顔は後。初めての顔は、前のコマで待った顔を先に。初めての顔ばかり続けない
                due.append((not usable, (self.newcomer if not near else not self.newcomer), not near and not waited, last, -face.w, len(due), face, chip, near))
        self.waiting = []
        if due:
            due.sort(key=lambda d: d[:6])
            *_, face, chip, near = due[0]
            self.newcomer = not near
            self.waiting = [(d[-3].x, d[-3].y) for d in due[1:] if not d[-1]]
            blob = cv2.dnn.blobFromImage(chip, 1 / 127.5, (112, 112), (127.5,) * 3, swapRB=True)
            self.namer.setInput(blob)
            self.used = now
            begin = perf_counter()
            out = self.namer.forward()
            if self.heavy < 3:                       # 糸1本は、答えが同じでCPUが3割軽いが、1回が長い。遅いPCでは2本のほうがよい
                self.heavy = self.heavy + 1 if perf_counter() - begin > HEAVY else 0
                if self.heavy == 3:
                    cv2.setNumThreads(2)
            face.feature = out.ravel().copy()
            for a in (blob, out):
                a.fill(0)
            now_v, times = face.feature / np.linalg.norm(face.feature), 0
            if near:
                old = max(near, key=lambda n: n[3])
                times = old[5] + 1 if float(old[4] @ now_v) > 0.6 else 0        # 少しでも違えば、短い間隔に戻す
            gone = {id(n) for n in near}
            for n in near:
                n[4].fill(0)
            self.named = [n for n in self.named if id(n) not in gone] + [[face.x, face.y, face.w, now, now_v, times, now, abs(face.head_yaw or 0) <= 40 and face.w >= 60]]

    def _face(self, frame, x, y, w, h, score=1.0):
        cx, cy = float(x + w / 2), float(y + h / 2)
        face = Face(cx, cy, float(w), score=score)
        r = int(max(w, h))                       # 顔の約2倍の四角を切り出す
        H, W = frame.shape[:2]
        left, top = int(cx) - r, int(cy) - r
        x0, y0, x1, y1 = max(0, left), max(0, top), min(W, left + 2 * r), min(H, top + 2 * r)
        if r < 1 or x1 <= x0 or y1 <= y0:
            return face, None
        crop, wide = frame[y0:y1, x0:x1], None
        if crop.shape[0] < 2 * r or crop.shape[1] < 2 * r:       # 画面の端の顔は、縁の色をのばして四角にそろえる
            crop = wide = cv2.copyMakeBorder(crop, y0 - top, top + 2 * r - y1, x0 - left, left + 2 * r - x1, cv2.BORDER_REPLICATE)
        small = cv2.resize(crop, (384, 384))
        crop = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
        if wide is not None:
            wide.fill(0)
        five = None
        res = self.marker.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=crop))
        if small.base is None and small.flags.owndata:       # 縮めずに済んだときは、元の映像を指していることがある
            small.fill(0)
        crop.fill(0)
        best = np.inf
        for lm, turn, shapes in zip(res.face_landmarks, res.facial_transformation_matrixes, res.face_blendshapes):
            points = np.array([(lm[i].x, lm[i].y) for i in RIGID], np.float32) * (2 * r) + (cx - r, cy - r)
            # 検出器の枠は1コマごとに幅が1割ほど揺れるので、位置と幅は目鼻の点から出し直す
            mid = points.mean(0)
            size = SPREAD * float(np.sqrt(((points - mid) ** 2).sum(1).mean()))
            # すぐ横にいる別の人の顔も、切り出した四角に入る。中心が枠の中にあり、場所と大きさが枠にいちばん合う顔がこの人
            miss = np.hypot(*(mid - (cx, cy))) / w + abs(np.log(size / w))
            if abs(mid[0] - cx) >= w / 2 or abs(mid[1] - cy) >= h / 2 or miss >= best:
                continue
            best = miss
            face.x, face.y, face.w, face.points = float(mid[0]), float(mid[1]), size, points
            face.head_yaw, face.head_pitch = head_angles(turn)
            face.eye_yaw, face.eye_pitch = eye_angles(shapes)
            face.blink = min(c.score for c in shapes if c.category_name in ("eyeBlinkLeft", "eyeBlinkRight"))
            spot = lambda i: (lm[i].x * 2 * r + cx - r, lm[i].y * 2 * r + cy - r)
            five = np.float32([np.mean([spot(i) for i in g], 0) for g in FIVE])
        return face, five
