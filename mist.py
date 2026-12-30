"""画面に靄をかける。Windowsのぼかし機能を使うので、画面の中身は読み取らない。"""
import ctypes
import sys
import winreg
from ctypes import wintypes
from PySide6.QtCore import QAbstractNativeEventFilter, QObject, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPainter
from PySide6.QtWidgets import QSizePolicy, QApplication, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget, QFrame
from look import FONT, INK, PAPER, C, contrast, glide, px


class Accent(ctypes.Structure):
    _fields_ = [("state", ctypes.c_int), ("flags", ctypes.c_int), ("color", ctypes.c_uint), ("anim", ctypes.c_int)]


class CompositionData(ctypes.Structure):
    _fields_ = [("attr", ctypes.c_int), ("data", ctypes.c_void_p), ("size", ctypes.c_size_t)]


def glass():
    """すりガラスが効くPCの状態か。Windowsの「透明効果」がオフのときや省電力のときは、ぼけずに透けるかもしれない。"""
    class Power(ctypes.Structure):
        _fields_ = [("line", ctypes.c_ubyte), ("flag", ctypes.c_ubyte), ("percent", ctypes.c_ubyte), ("saver", ctypes.c_ubyte), ("life", wintypes.DWORD), ("full", wintypes.DWORD)]
    power = Power()
    if contrast():                                   # コントラスト テーマの間は、Windowsがぼかしを止める
        return False
    if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(power)) and power.saver == 1:
        return False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
            return winreg.QueryValueEx(k, "EnableTransparency")[0] != 0
    except OSError:
        return True                                  # 値がないPCでは、初めの設定(オン)


def frost(hwnd):
    return accent(hwnd, 4, 0xD8262A28 if C.KIND else 0xD8E8E6E4)             # 4 = すりガラス、色は AABBGGRR。濃さは明暗とも85%


def accent(hwnd, state, color):
    a = Accent(state, 0, color, 0)
    data = CompositionData(19, ctypes.cast(ctypes.pointer(a), ctypes.c_void_p), ctypes.sizeof(a))
    try:
        return bool(ctypes.windll.user32.SetWindowCompositionAttribute(wintypes.HWND(hwnd), ctypes.byref(data)))
    except (AttributeError, OSError):
        return False


def pixels(area):
    """Windowsから見た、その画面の本当の画素数。分からなければ None。"""
    class Info(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("all", wintypes.RECT), ("work", wintypes.RECT), ("flags", wintypes.DWORD)]
    if QGuiApplication.platformName() != "windows":
        return None
    find, info = ctypes.windll.user32.MonitorFromPoint, Info(ctypes.sizeof(Info))
    find.argtypes, find.restype = [wintypes.POINT, wintypes.DWORD], wintypes.HMONITOR
    mon, r = find(wintypes.POINT(area.x(), area.y()), 0), info.all
    if not mon or not ctypes.windll.user32.GetMonitorInfoW(wintypes.HMONITOR(mon), ctypes.byref(info)) or (r.left, r.top) != (area.x(), area.y()):
        return None
    return r.right - r.left, r.bottom - r.top


def whole(area):
    """拡大率が225%などの画面では、大きさの端数が切り捨てられ、右や下の端に1画素の覆えない線が残る。足りないときだけ広げる。"""
    screen, real = QGuiApplication.screenAt(area.topLeft()), pixels(area)
    if not screen or not real:
        return area
    short = [int(n * screen.devicePixelRatio() + 0.5) < r for n, r in zip((area.width(), area.height()), real)]
    return area.adjusted(0, 0, *map(int, short))


class Keys(QAbstractNativeEventFilter):
    """もやの間だけ効くキー。もやの窓は入力を受けないので、Windowsに登録して受け取る。"""
    def __init__(self, acts):
        super().__init__()
        self.acts, self.held = acts, []
        QApplication.instance().installNativeEventFilter(self)

    def hold(self):
        """使えたキーの番号を返す。ほかのソフトが先に使っているキーは入らない。"""
        self.drop()
        self.held = [n for n, (key, _) in self.acts.items() if ctypes.windll.user32.RegisterHotKey(None, n, 0x4003, ord(key))]      # 0x4003 = Ctrl+Alt、押しっぱなしは1回
        return self.held

    def drop(self):
        for n in self.held:
            ctypes.windll.user32.UnregisterHotKey(None, n)
        self.held = []

    def nativeEventFilter(self, kind, message):
        if kind == b"windows_generic_MSG" or kind == b"windows_dispatcher_MSG":
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == 0x0312 and msg.wParam in self.held:
                QTimer.singleShot(0, self.acts[msg.wParam][1])
                return True, 0
        return False, 0


LEAVING = []                                     # 晴れる途中の窓


class Sheet(QWidget):
    def __init__(self, area, owner, test=False, keys=()):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus)
        self.area = area = whole(area)
        self.setAccessibleName("うしろもや")
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setGeometry(area)
        bar = QFrame(objectName="bar")           # 画面の下端の帯。中央には何も浮かべない
        bar.setStyleSheet(f"""
            #bar{{background:{INK}}}
            QLabel{{color:{PAPER};font:700 {px(14)}px {FONT}}}
            QPushButton{{font:{px(14)}px {FONT};border:1px solid {PAPER};border-radius:4px;padding:9px 16px;min-height:{px(20)}px;background:{INK};color:{PAPER}}}
            QPushButton:hover{{background:{PAPER};color:{INK}}}""")
        bar.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)      # 縦に並べても、中身より高くしない
        line = QHBoxLayout(bar)
        line.setContentsMargins(24, 12, 24, 12)
        line.setSpacing(12)
        clear, wrong = QPushButton("10秒だけ開ける" + ("  Ctrl+Alt+O" if 1 in keys else "")), QPushButton("まちがい(無視する)" + ("  Ctrl+Alt+M" if 2 in keys else ""))
        clear.clicked.connect(owner.cleared)
        wrong.clicked.connect(owner.wrong)
        line.addWidget(QLabel("もやの試しです。3秒で消えます" if test else "見られています"))
        line.addSpacing(12)
        for b in (clear, wrong):
            b.setParent(bar) if test else line.addWidget(b)
            b.setVisible(not test)
        line.addStretch()
        if bar.sizeHint().width() > area.width():      # 文字を大きくしているPCでは、縦に並べる
            line.setDirection(QHBoxLayout.TopToBottom)
            for b in (clear, wrong):
                line.setAlignment(b, Qt.AlignLeft)       # 帯いっぱいに広げない
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.addStretch()
        box.addWidget(bar)
        self.bar, self.veil = bar, None          # veil は、晴れる途中の濃さ
        self.blurred = glass() and frost(int(self.winId()))

    def check(self):
        """もやの間に省電力などでぼかしが切れたら、塗りつぶしに替える。場所も確かめる。"""
        if self.geometry() != self.area:         # 画面が消えて戻ったときなどに、別の場所へ動かされた
            self.setGeometry(self.area)
        self.guard()

    def guard(self):
        if self.blurred and not glass():
            self.blurred = False
            self.update()

    def leave(self):
        """薄れて消える。動きを切っているPCでは、すぐ消える。"""
        LEAVING.append(self)                     # 消え終わるまで、Pythonに片付けられないように
        glide(self, 1, 0, self._fade, 180)

    def _fade(self, v):
        if v > 0:                                # ぼかしは途中の濃さにできないので、塗りに替えてから薄くする
            if self.veil is None:
                accent(int(self.winId()), 0, 0)
                self.bar.hide()
            self.veil = v
            return self.update()
        self.close()
        self.deleteLater()
        if self in LEAVING:
            LEAVING.remove(self)

    def paintEvent(self, _):
        # ぼかせないPCでは塗りつぶして隠す。ぼかせるときも、クリックが下へ抜けないよう薄く塗る
        QPainter(self).fillRect(self.rect(), QColor(*((40, 42, 38) if C.KIND else (228, 230, 232)), int(215 * self.veil) if self.veil is not None else 1 if self.blurred else 255))


class Sign(QWidget):
    """本物のモニターの中央に、名前と、もやをかけるかどうかを少しのあいだ出す。"""
    def __init__(self, mon, on):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus | Qt.WindowTransparentForInput)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setObjectName("sign")
        self.setAccessibleName("画面の名前")
        self.setAttribute(Qt.WA_StyledBackground)
        back, front = (INK, PAPER) if on else (PAPER, INK)
        self.setStyleSheet(f"#sign{{background:{back};border:3px solid {INK}}}QLabel{{color:{front};background:transparent}}")
        name, state = QLabel(mon.name, textFormat=Qt.PlainText), QLabel("もやをかける" if on else "もやをかけない")
        name.setStyleSheet(f"font:700 {px(28)}px {FONT}")
        state.setStyleSheet(f"font:700 {px(44)}px {FONT}")
        box = QVBoxLayout(self)
        box.setContentsMargins(40, 28, 40, 32)
        box.setSpacing(8)
        box.addWidget(name)
        box.addWidget(state)
        self.adjustSize()
        self.move(mon.area.center() - self.rect().center())


class Signs:
    def __init__(self):
        self.now = []

    def show(self, mons, hidden, ms=2500):
        self.hide()
        self.now = [Sign(m, m.key in hidden) for m in mons]
        for s in self.now:
            s.show()
        mine = self.now
        QTimer.singleShot(ms, lambda: self.hide() if self.now is mine else None)

    def hide(self):
        for s in self.now:
            s.close()
            s.deleteLater()
        self.now = []


class Mist(QObject):
    cleared = Signal()
    wrong = Signal()

    def __init__(self):
        super().__init__()
        self.sheets = []
        self.missed = []                 # 出せなかった画面。1秒ごとに出し直す
        self.held = []
        self.test = False
        self.note = lambda *error: None  # 不具合の中身を残す所
        self.look = QTimer(self)
        self.look.timeout.connect(self._tend)
        self.eye = QTimer(self)          # ぼかしが切れたら、0.1秒で塗りつぶしに替える
        self.eye.timeout.connect(lambda: [self._try(s.guard) for s in list(self.sheets)])
        self.keys = Keys({1: ("O", self.cleared.emit), 2: ("M", self.wrong.emit)})

    @property
    def shown(self):
        return bool(self.sheets)

    def _try(self, act, *args):
        """片付けや点検の1つが失敗しても、残りを続ける。"""
        try:
            return act(*args)
        except Exception:
            self.note(*sys.exc_info())

    def _put(self, area):
        s = None
        try:
            s = Sheet(area, self, self.test, self.held)
            s.show()
            self.sheets.append(s)
        except Exception:
            self.note(*sys.exc_info())
            self.missed.append(area)
            if s:
                self._try(s.close)

    def _tend(self):
        """出ているかを確かめ、ほかの窓より手前へ出す。"""
        again, self.missed = self.missed, []
        for area in again:
            self._put(area)
        for s in list(self.sheets):
            if self._try(s.isVisible) is False:
                self._try(s.show)
            self._try(s.check)
            self._try(s.raise_)

    def show(self, areas, test=False):
        """もやを出す。1枚も出せなければ、出ていることにしない(次のコマでまた試す)。"""
        if self.test and not test:               # 試しの最中に本当に見られたら、本物に替える
            self.hide()
        if not self.sheets:
            pop = QApplication.activePopupWidget()
            if pop:                              # 開いていた一覧やメニューは閉じる。残すと、もやの「開ける」の1回目が、それを閉じるだけになる
                self._try(pop.close)
            self.test, self.missed = test, []
            self.held = [] if test else self._try(self.keys.hold) or []
            for a in areas:
                self._put(a)
            if self.sheets:
                self.look.start(1000)
                self.eye.start(100)
            else:
                self.hide()

    def hide(self):
        old, self.sheets, self.missed, self.test = self.sheets, [], [], False      # 先に「出ていない」にする
        self.look.stop()
        self.eye.stop()
        self._try(self.keys.drop)
        for s in old:
            try:
                s.leave()
            except Exception:                    # きれいに消せなければ、すぐ閉じる
                self.note(*sys.exc_info())
                self._try(s.close)
