"""カメラを読む裏方。画面が受け取り終えるまで、次のコマは送らない。"""
import os
import sys
import threading
import time
os.environ.setdefault("OPENCV_VIDEOIO_MSMF_ENABLE_HW_TRANSFORMS", "0")    # カメラの準備を速くする
import cv2
from gaze import finish
import devices
from quiet import Trouble
from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QImage

cv2.setNumThreads(1)     # 多くしても少ししか速くならず、PCの負担だけが増える。照合が遅いPCでは、vision.py が2本にする
FPS = 12
LEAST, SHARE = 5, 0.45    # 人が増えて1コマが重くなったら、CPUを1コアのこの割合に収めるようコマ数を減らす。ただし毎秒 LEAST コマまで
DARK, DIM = 8, 15        # 映像の平均の明るさ。これより暗いと、真っ暗 / 人を見分けられない
FROZEN = 5       # まったく同じ映像がこの秒数続いたら、止まっているとみなす
NONE = "カメラをつないでください。内蔵なら、キーボードのカメラのボタンか、Windowsの設定でオンにしてください。"
STUCK = "カメラが応答しません。窓を開き、「終了」を押してから、開き直してください。"
BROKEN = "ソフトの不具合で止まりました。もう一度始めてください。続くときは、設定のいちばん下の「終了」を押してから、開き直してください。"
UNBORN = "ソフトの不具合で始められませんでした。窓の「見張りを始める」を、もう一度押してください。続くときは、設定のいちばん下の「終了」を押してから、開き直してください。"
PARTS = "このソフトの部品を読み込めません。\nこのソフトを終了し、ほかのアプリを閉じて開き直してください。\n直らなければ、ZIPからフォルダごと取り出し直してください。"
FULL = "メモリが足りません。ほかのアプリを閉じてから、もう一度始めてください。"
BUSY = "カメラを使うほかのアプリを閉じ、接続を確かめてください。\n直らなければ、Windowsの設定の「プライバシー」\n(11は「プライバシーとセキュリティ」)で「カメラ」をオンに。"


OPENED = []                               # 最後に開いたカメラの印と名前


def open_camera(key):
    """印のカメラを開く。番号は抜き差しで変わるので、開く直前に調べ直す。"""
    cams = devices.cameras()
    if cams is None:                      # 調べられないPCでは、先頭を試す
        tries = [(0, cv2.CAP_DSHOW), (0, cv2.CAP_MSMF)]
    else:
        index = devices.choose(cams, key)
        if index is None:
            raise Trouble(NONE)
        tries = [(index, cv2.CAP_DSHOW)]
        if len(cams) == 1:                # 2つ目の開き方は番号の順が違うことがあるので、1台のときだけ使う
            tries.append((0, cv2.CAP_MSMF))
    for index, api in tries:
        cam = None
        try:                              # 開く途中の失敗も、使えないカメラと同じに扱い、つなぎ直しを続ける
            cam = cv2.VideoCapture(index, api)
            if not cam.isOpened():
                raise MemoryError
            cam.set(cv2.CAP_PROP_FRAME_WIDTH, 1920)
            cam.set(cv2.CAP_PROP_FRAME_HEIGHT, 1080)
            # 形式は必ず最後に。あとから大きさなどを変えると圧縮なしに戻り、毎秒5コマまで落ちるカメラがある
            cam.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
            if any(cam.read()[0] for _ in range(5)):
                OPENED[:] = cams[index] if cams and api == cv2.CAP_DSHOW else []
                return cam
        except (cv2.error, MemoryError):
            pass
        if cam is not None:
            cam.release()
    raise Trouble(BUSY)


def to_image(frame):
    h, w = frame.shape[:2]
    small = cv2.resize(frame, (720, round(720 * h / w)), interpolation=cv2.INTER_AREA)
    rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
    return QImage(rgb.data, rgb.shape[1], rgb.shape[0], rgb.strides[0], QImage.Format_RGB888).copy()


def following(due, pace, now):
    """次のコマを始める時刻。照合で1コマが長くなった分や、起きるのが遅れた分は、あとの休みを縮めて、決めたコマ数に戻す。
    いつも間に合わないPCで遅れをため込まないよう、取り戻すのは1コマ分まで。"""
    return max(due + pace, now - pace)


class Camera(QObject):
    frame = Signal(int, float, object, object, tuple)     # 回, 時刻, 顔, 映像, 元の大きさ
    prepared = Signal(int)           # 部品の準備が済み、これからカメラを開く
    failed = Signal(int, str)

    def __init__(self):
        super().__init__()
        self.run_id = 0
        self.real = None                 # (回, 印, 名前)。実際に開いたカメラ
        self.want_image = False
        self.eager = False               # 登録中。照合を続ける
        self.idle = False                # 休み中。顔を調べず、PCを軽くする
        self.taken = threading.Event()
        self.making = False              # 部品を準備している途中
        self.lock = threading.Lock()     # 読んでいる途中に、部品を捨てないように
        self.stop_event = None
        self.frozen = None               # 止まった映像の印。つなぎ直しても同じ絵なら、見張りに戻らない
        self.wary = []                   # 本人としたが、いまは似ていない顔の場所
        self.mine = None                 # 本人と分かっている顔の (x, y, 幅)
        self.calm = []                   # よそ見が続いている人の顔。3コマに1回だけ細かく読む
        self.reader = None               # 顔を読む部品。つなぎ直しても使い回す
        self.note = lambda *error: None  # 不具合の中身を残す所
        self.works = []                  # まだ終わっていない裏方

    @property
    def running(self):
        return self.stop_event is not None

    def start(self, key):
        self.stop()
        self.run_id += 1
        self.mine = None
        self.stop_event = threading.Event()
        old = [t for t in self.works if t.is_alive()]
        new = threading.Thread(target=self._work, args=(self.run_id, key, self.stop_event, old), daemon=True)
        new.building = False             # 休みの間に、部品を作り直している途中か
        new.opening, new.opened, new.since = False, False, 0.0      # カメラを開き始めたか / 開けたか / 開き始めた時刻
        self.works = old + [new]
        new.start()

    def stop(self):
        if self.stop_event:
            self.stop_event.set()
            self.taken.set()
        self.stop_event = None
        r, run = self.reader, self.run_id
        if r:                            # 裏方が動けなくても、周りの人の数値はここで捨てる
            r.forget()
        if any(t.is_alive() for t in self.works):        # カメラが固まっていて裏方が終わらないときは、部品をここから捨てる
            late = threading.Timer(3, lambda: self.drop() if run == self.run_id and not self.running and self.reader and self.reader.dirty else None)
            late.daemon = True
            late.start()

    def drop(self):
        """顔を読む部品を、中に残った最後の人の顔と数値を消してから捨てる。"""
        with self.lock:
            r, self.reader = self.reader, None
            try:
                if r:
                    r.wipe()
            except Exception:                        # 捨てる途中の失敗で、カメラを放せなくならないように
                self.note(*sys.exc_info())

    @staticmethod
    def preload():
        """窓が出ている間に、読み取りの部品のプログラムだけを先に読んでおく。始めるボタンを押してから待つ時間が短くなる。
        カメラも、顔を読む部品も、まだ作らない。失敗は、始めるときに改めて出る。"""
        def load():
            try:
                import vision                        # noqa: F401
            except Exception:
                pass
        t = threading.Thread(target=load, daemon=True)
        t.start()
        return t

    def _make(self):
        if self.reader is None:
            try:
                self.making = True
                from vision import Reader
                self.reader = Reader()
            except Trouble:
                raise
            except Exception as e:
                self.note(*sys.exc_info())
                short = isinstance(e, MemoryError) or getattr(e, "winerror", 0) in (8, 14, 1455) or isinstance(e, cv2.error) and getattr(e, "code", 0) == -4
                raise Trouble(FULL if short else PARTS)
            finally:
                self.making = False
        return self.reader

    def _work(self, run, key, stop, old):
        me = threading.current_thread()
        while any(t.is_alive() and not t.opening for t in old):      # 部品の準備が長いだけなら、終わるまで待つ
            if stop.wait(0.05):
                return
        limit = time.monotonic() + 5
        while any(t.is_alive() and (t.building or time.monotonic() < max(limit, 0 if t.opened else t.since + 40)) for t in old):       # 前の回がカメラを放すまで待つ。開く途中なら長めに
            if stop.wait(0.05):
                return
        cam = None
        try:
            if any(t.is_alive() for t in old):       # 固まったまま。部品をもう1つ作ると、つなぎ直すたびにメモリが増える
                raise Trouble(STUCK)
            reader = self._make()
            reader.fresh()
            if stop.is_set():
                return
            me.since, me.opening = time.monotonic(), True
            self.prepared.emit(run)
            cam = open_camera(key)
            self.real = (run, *OPENED) if OPENED else None
            me.opened = True
            misses, slips, same, since, cost, spent, due = 0, [], None, time.monotonic(), 0.02, 0, time.monotonic()
            while not stop.is_set():
                frame = image = None                 # カメラが固まっても、前の映像を持ち続けない
                begin = time.monotonic()
                try:
                    ok, frame = cam.read()
                except cv2.error:
                    ok = False
                if stop.is_set():
                    break
                if not ok:
                    misses += 1
                    if misses > 20:
                        raise Trouble("カメラの映像が途切れました。接続を確かめてください。")
                    stop.wait(0.1)
                    continue
                misses = 0
                look = hash(frame[::24, ::24].tobytes())     # 本物の映像は、ざらつきで毎回少し違う
                moved = look != same
                if moved:
                    same, since = look, begin
                light = frame[::16, ::16].mean()
                if light >= DARK and begin - since > FROZEN:
                    self.frozen = look
                    raise Trouble("カメラの映像が止まっています。カメラをつなぎ直してください。")
                if look == self.frozen:                  # つなぎ直す前と同じ絵。動くまで、画面へは送らない
                    stop.wait(0.1)
                    continue
                self.frozen = None
                resting = self.idle
                if resting and self.reader and self.reader.dirty:       # 休みの間は、周りの人の数値を持たない
                    reader = None                        # 古い部品を持ったまま作り直すと、メモリの山が2つ分になる
                    self.drop()
                me.building = self.reader is None
                try:
                    reader = self._make()                # 休みに入ったらすぐ作り直しておき、戻るときに待たせない
                finally:
                    me.building = False
                if reader:
                    reader.eager = self.eager
                    reader.mine = None if self.want_image else self.mine
                    reader.wary = self.wary
                    reader.calm = [] if self.want_image else self.calm
                spent = time.process_time()              # 読み取りの分だけを数える。カメラの分はコマ数を減らしても減らず、入れると下限まで落ちてしまう
                try:
                    with self.lock:
                        faces = [] if resting or stop.is_set() else reader.read(frame)
                except Exception:                    # 1コマの失敗では止めない。続くときだけ止める
                    self.note(*sys.exc_info())
                    slips = [t for t in slips if begin - t < 30] + [begin]
                    if len(slips) >= 10:
                        raise
                    stop.wait(0.1)
                    continue
                if not resting:
                    cost += 0.15 * (min(0.5, time.process_time() - spent) - cost)
                image = to_image(frame) if self.want_image else None
                self.taken.clear()
                if stop.is_set():
                    finish(faces, True)              # 渡さずに捨てる
                    finish(faces, False)
                    break
                near = [f for f in faces if f.w >= 60]
                dark = "dark" if light < DARK else "dim" if light < DIM or near and all(f.dim for f in near) else ""
                self.frame.emit(run, time.monotonic(), faces, image, (frame.shape[1], frame.shape[0], dark, moved, resting))
                self.taken.wait(2)
                finish(faces, False)
                faces = near = None                  # 次の映像を待つ間に、数値を持ち続けない
                now = time.monotonic()
                due = following(due, 0.5 if resting else min(1 / LEAST, max(1 / FPS, cost / SHARE)), now)
                stop.wait(max(0, due - now))
        except Trouble as e:
            self.failed.emit(run, str(e))
        except Exception:
            self.note(*sys.exc_info())
            self.drop()
            self.failed.emit(run, BROKEN)
        finally:
            faces = near = None
            frame = image = reader = None
            if self.reader and self.reader.dirty:        # 止めたら、周りの人の数値をすぐ捨てる
                self.drop()
            if cam:
                cam.release()
