"""うしろもやの画面。判定は gaze.py、カメラは camera.py、靄は mist.py。"""
import ctypes
import ctypes.wintypes
import os
import re
ctypes.windll.kernel32.SetDefaultDllDirectories(0x1000)      # 部品が名前だけで探すDLLを、PATHのフォルダから読まない。ほかの人が置いた物を動かさないため
for _name in ("QT_PLUGIN_PATH", "QT_QPA_PLATFORM_PLUGIN_PATH", "QT_QPA_GENERIC_PLUGINS"):
    os.environ.pop(_name, None)                          # ほかのソフトが残した変数で、別の場所の画面の部品を読まない
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")       # numpy が、使わない計算用のメモリをCPUの数だけ取るのを防ぐ。numpy より先に決める
import faulthandler
import sys
import threading
import time
import traceback
from html import escape
from math import atan, degrees
from dataclasses import replace
from pathlib import Path
from PySide6.QtCore import QAbstractNativeEventFilter, QEvent, QLockFile, QDir, QPoint, Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractButton, QApplication, QBoxLayout, QCheckBox, QComboBox, QFrame, QHBoxLayout, QLabel, QMenu, QMessageBox,
                               QPushButton, QScrollArea, QStackedWidget, QStyledItemDelegate, QSystemTrayIcon, QVBoxLayout, QWidget)
os.add_dll_directory(os.path.dirname(sys.modules["PySide6"].__file__))      # 絵(SVG)の部品が、隣のDLLを見つけられるように
import devices
from camera import BROKEN, BUSY, FULL, NONE, PARTS, STUCK, UNBORN, Camera
from gaze import Judge, NAMED, Settings, is_looking, finish
from look import C, GRAY, GREEN, RED, YELLOW, Area, Plan, Screens, Slide, Switch, View, contrast, dress, glide, icon, phrases, px, speak, style, title_bar
from mist import Mist, Signs
from owner import SAVE, Enroll, Owner
from quiet import TALKS
from store import DATA, Log, Prefs

NAME, VERSION = "うしろもや", "体験版 0.4"
HOME = Path(__file__).parent.parent      # 配布版では、説明書と部品の権利がここにある
TRIES = 10                       # カメラが途切れたとき、3秒おきにつなぎ直す回数。そのあとは30秒おき
SILENT, SLOW_START, LOADING = 5, 40, 180       # 映像が届かないとき、途切れたとみなす秒数(見張り中 / カメラを開くとき / 部品の準備)
PROVE = 3                        # 途切れたあとは、動く映像がこの秒数続くまで「見張り中」に戻さない。くり返すたびに延ばす
LAPSE = 0.6                      # 見張れている証拠(明るくて新しいコマに、自分が映っている)が、この秒数届かなければ「見張り中」をやめる
FIRM, FIRMEST = 1.0, 4.0         # 証拠がこの秒数続くまで「見張り中」に戻さない。30秒のうちにくり返すと、倍ずつ延ばす
LARGE, LASTING = 80, 15.0        # 見逃しやすい理由の文を替えてよい顔: この幅(画素)以上か、この秒数続けて映っている
LATER = "前の設定を、ほかのソフトが使っています。\n読めるまで、初めの設定で動きます"
RESET = "前の設定を読めませんでした。\nもやをかける画面を確かめてください"
FELL = "止まっていた間は見張れていません"
CALM = 0.5                    # 画面が替わったあと、続けて押した分を受けない秒数。Windowsのダブルクリックの初めの設定と同じ
STEADY = 30                      # この秒数続けて映ったら、つながったとみなす。不具合もこの秒数の中で数える
SIDE = 15.0                      # 隠す画面がメインの横にあるとき、その側だけ視線の範囲を広げる角度
UNSAVED = "このまま見張れますが、終了すると登録は消えます。\n空きを作るか読み取り専用を外すと、保存し直します"
KEPT = "このまま見張れますが、終了すると、前の登録に戻ります。\n空きを作るか読み取り専用を外すと、保存し直します"
JOINED = "カメラがつながりました"
REOPEN = "このソフトを終了して、開き直してください。"
GLOOM = {"暗くて顔を読み取れません": "部屋を明るくしてください。",         # 登録の画面で、映像が暗いときの文と直し方
         "カメラが真っ暗です": "レンズのふたを開けてください。キーボードにカメラのボタンがあれば、オンにしてください。"}
AGAIN = "「もう一度」を押してください。続くときは、「終了」を押して、うしろもやを開き直してください。"
MOVES = {Qt.Key_Up: -0.2, Qt.Key_Down: 0.2, Qt.Key_PageUp: -0.9, Qt.Key_PageDown: 0.9, Qt.Key_Home: -99, Qt.Key_End: 99}      # 画面を送るキーと、送る量
CLEAR, REST = 10, 600            # 靄を晴らす秒数、休む秒数


class Words(QLabel):
    """折り返す文。QLabelのままだと行間が詰まるので、行の高さを指定する。"""
    def setText(self, text):
        if text != self.property("raw"):
            self.setProperty("raw", text)
            # つなぎの字は書体になく、別の書体で描かれて行の間が開くので、1ドットの大きさにする
            shown = escape(phrases(text)).replace(chr(10), "<br>").replace("\u2060", '<span style="font-size:1px">\u2060</span>')
            super().setText(f'<p style="line-height:135%">{shown}</p>')
            self.setAccessibleName(text)                 # 読み上げには、つなぎの字のない文を渡す

    def text(self):
        return self.property("raw") or ""


def label(text="", name="", wrap=True):
    w = Words(objectName=name) if wrap else QLabel(objectName=name)
    if not wrap:
        w.setTextFormat(Qt.PlainText)                    # カメラやモニターの名前に書かれた記号を、文字の飾りや絵の場所として読まない
    w.setWordWrap(wrap)
    w.setText(text)
    return w


class Press(QPushButton):
    """Enterでも押せるボタン。矢印などは、画面を送るために上へ渡す。"""
    def keyPressEvent(self, e):
        if e.key() in MOVES:
            return e.ignore()
        if e.key() in (Qt.Key_Return, Qt.Key_Enter) and not e.isAutoRepeat():
            self.click()
        else:
            super().keyPressEvent(e)


class Check(QCheckBox):
    """Enterでも替わるチェック欄。"""
    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter) and not e.isAutoRepeat():
            self.click()
        else:
            super().keyPressEvent(e)


class Toggle(Switch):
    """Enterでも替わる、入り切り。"""
    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter) and not e.isAutoRepeat():
            self.click()
        else:
            super().keyPressEvent(e)


class Combo(QComboBox):
    """Enterでも開く選択欄。"""
    turned = False       # いま選んだ答えを、もう渡したか

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.showPopup()
        else:
            super().keyPressEvent(e)


def button(text, click, name="", read=""):
    """read は、同じ言葉のボタンが並ぶときや、横の文がないと分からないときの、読み上げの名前。見えている言葉を必ず入れる。"""
    b = Press(text, objectName=name)
    b.setAccessibleName(read)
    b.setCursor(Qt.PointingHandCursor)
    b.clicked.connect(lambda: click())
    return b


def keep_room(w, on=True):
    """隠しても場所を空けておく。空の文を読ませずに、ほかの物を動かさないため。"""
    p = w.sizePolicy()
    p.setRetainSizeWhenHidden(on)
    w.setSizePolicy(p)


def row(*items, gap=8):
    h = QHBoxLayout()
    h.setSpacing(gap)
    for i in items:
        h.addStretch() if i is None else h.addWidget(i)
    return h


def stack(*items, margins=(20, 16, 20, 16), gap=8, name="page"):
    w = QWidget(objectName=name)
    box = QVBoxLayout(w)
    box.setContentsMargins(*margins)
    box.setSpacing(gap)
    for i in items:
        box.addStretch() if i is None else box.addLayout(i) if isinstance(i, QBoxLayout) else box.addWidget(i)
    return w


def rule():
    w = QFrame(objectName="rule")
    w.setFixedHeight(1)
    return w


class Window(QWidget):
    def __init__(self, height=None):
        super().__init__(objectName="window")
        self.setWindowTitle(NAME)
        self.setWindowIcon(icon("on"))
        dress()
        self.setStyleSheet(style())
        room = QApplication.primaryScreen().availableGeometry()
        self.setMinimumSize(min(px(400), room.width() - 16), 260)
        self.resize(min(px(440), room.width() - 16), height or max(260, min(px(600 if len(devices.monitors()) > 1 else 560), room.height() - 48)))      # 題名の帯の分を空ける
        self.born = self.size()
        self.prefs, self.log, self.owner = Prefs.load(), Log(), Owner.load()
        self.settings = Settings()
        self.judge = Judge(self.settings)
        self.enroll = None
        self.until = 0.0                 # この時刻まで靄をかけない
        self.rest = False
        self.last, self.whom, self.last_at = None, None, 0.0       # 最後に反応した顔、その人、見ていた最後の時刻。晴れて1分で忘れる
        self.unkept = Prefs.unsaved      # 設定を保存できていない
        self.message = ""                # 止まった理由
        self.dark_since, self.dim, self.darks = None, False, []
        self.dim_at = self.gloom_at = -1e9               # 暗さの種類が、最後に出している文と合っていた時刻 / 登録の間に、最後に暗かった時刻
        self.lit = False                                 # 始めてから、明るい映像が一度でも来たか
        self.dark_at = self.slow_at = -1e9               # 最後にそれを知らせた時刻
        self.gap, self.still = 0.1, None                 # 直前のコマの間隔 / つなぎ直したのに絵が動かなくなった時刻
        self.fresh = self.back = 0.0                     # つなぎ直したあと、最後に絵が動いた時刻 / 動き始めた時刻
        self.cut_at, self.cut_told, self.last_cam = 0.0, True, ""
        self.me_at = self.on_at = 0.0                    # 自分が最後に映った時刻 / 見張りが始まるか戻るかした時刻
        self.proof_at = self.firm_at = -1e9              # 見張れている証拠が最後に届いた時刻 / 途切れずに届き始めた時刻
        self.mine = None                                 # 最後に本人と分かった人の記録
        self.slips = []                                  # 最近「見張り中」をやめた時刻
        self.good_at = self.blip = -1e9                  # 証拠が最後に届いた時刻。暗いコマが来ても戻さない / 1コマだけ暗かった時刻
        self.step = 0.0                                  # コマの間隔
        self.check_at, self.announced = 0.0, None        # 「確かめています」を出した時刻 / 最後に読み上げた状態
        self.words, self.said, self.since = None, {}, 0.0        # これから読み上げる状態 / 言葉 → 読み上げた時刻 / いまの状態になった時刻
        self.keyed = False                               # もやを開けるキーを、読み上げで伝えたか
        self.hushed = False                              # 良くなった知らせを、読まずに飛ばしたか
        self.ask_at, self.ask_said, self.asks = 0.0, "", {}      # 登録の指示が替わった時刻 / 最後に読み上げた指示 / 指示 → 読み上げた時刻
        self.tone = ""                                   # いまの状態の色
        self.weak = self.want = ""                       # 見逃しやすい理由 / そう見え始めた理由
        self.weak_at = self.want_at = 0.0
        self.small_at = -1e9            # 小さすぎて本人かを比べない顔だけが、最後に映っていた時刻
        self.weak_told = {}                              # 見逃しやすい理由 → 知らせた時刻。緑が1分続き、15分たったら忘れる
        self.low_at = None                               # 自分が、映像の下の端に映り続けている時刻。後ろの席は映っていない
        self.swapped_from = ""                           # 替わる前のカメラの印。見張りに戻ったら知らせる
        self.asked = "", ""                             # 場所の欄を出したときの、カメラの印と名前
        self.stray_told, self.spot_told, self.names = "", None, {}       # 知らせ済みの、選んだ物ではないカメラ / カメラとその場所 / 見たことのあるカメラの印と名前
        self.kept = None                                 # 登録し直しやカメラ待ちのあとで、見張りに戻るための様子。戻ったら捨てる
        self.enroll_at, self.enroll_told = 0.0, False
        self.stay = {}                                   # 見張りの途中で台数が変わる前に、かけていた画面といなかった画面(保存しない)
        self.twins = {}                                  # 見分けのつかない同じ型の台数(選んだとき、または初めに見たとき)
        self.changed = -1e9                              # 台数が変わった時刻
        self.bare = {}                                   # 台数が変わって、もやがかからなくなった画面。見張っている間に知らせる
        self.used = False                                # 開いてから、一度でも見張ったか
        self.sure = False                                # 前の途切れのあと、見ている人を確かめたか
        self.doubt = 0.0                                 # 途切れたあと、こちら向きの人を確かめ終わるまで、もやを残す期限
        self.fog_until = 0.0                             # 途切れても、この時刻まではもやを残す
        self.wiped = False                               # 設定を読めず、初めに戻した
        self.calm = 0.0                                  # この時刻までは、続けて押した分を受けない
        self.fell = False                                # 前回は急に止まった。自動で見張り始めたときも、窓に出す
        self.saved_at = 0.0                              # 保存し直した時刻
        self.lacked, self.loose = False, ""              # カメラがなかったか / 保存できていない登録の案内
        self.slow_since, self.slow_told = None, False    # 遅すぎて判定できなくなった時刻 / それを知らせたか
        self.reconnect, self.tries, self.ready = False, 0, False
        self.loading, self.began, self.trouble = False, None, ""
        self.parts = False                               # つなぎ直しの理由が、カメラでなく部品か
        self.tipped = False                              # 絵の下に、案内の行があるか
        self.woke = False                                # 休みから戻ったところ。まだ顔を調べていない
        self.told_cut, self.stuck = -1e9, 0              # 途切れを最後に知らせた時刻 / 続けて応答しなかった回数
        self.heard = self.ticked = time.monotonic()      # 最後に映像が届いた時刻、最後に画面を直した時刻
        self.pace, self.before = 0.1, None               # 1コマにかかる秒数
        self.blacks, self.seen_at = [], 0.0              # 真っ暗だった [時刻, 秒数] / 前のコマの時刻
        self.quick_at = self.again_at = -1e9             # ふつうの間隔でコマが来た時刻 / いったん戻ったあと、また途切れた時刻
        self.rough = False                               # 「途切れがち」と出している
        self.gaps = []                                   # 直近24秒で、長く途切れた分の (時刻, 秒数)
        self.errors, self.dark_told = [], False
        self.camera = Camera()
        self.camera.note = keep_error
        self.only = 0.0                                  # 最後の1台を外そうとした知らせを、いつまで出すか
        self.job, self.ending = None, False              # カメラを調べる裏方 / Windowsが終わるところ
        self.camera.frame.connect(self.on_frame)
        self.camera.failed.connect(self.on_fail)
        self.camera.prepared.connect(self.on_prepared)
        self.mist = Mist()
        self.mist.note = lambda *error: keep_error(*error)
        self.signs = Signs()
        self.mist.cleared.connect(lambda: self.pause(CLEAR))
        self.mist.wrong.connect(self.mark_wrong)

        self.pages = QStackedWidget()
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.addWidget(self.pages)
        self.welcome, self.enrolling, self.home, self.options = self.build_welcome(), self.build_enroll(), self.build_home(), self.build_options()
        for p, name in ((self.welcome, "はじめに"), (self.enrolling, "顔の登録"), (self.home, "見張り"), (self.options, "設定")):
            p.setAccessibleName(name)
            self.pages.addWidget(p)
        self.build_tray()
        self.mons, self.found, self.using, self.eye_shown = None, None, "", None
        self.look_around(2.0)
        for sig in (QApplication.instance().screenAdded, QApplication.instance().screenRemoved, QApplication.instance().primaryScreenChanged):
            sig.connect(lambda _: QTimer.singleShot(200, lambda: self.look_around()))
        self.apply()
        self.go(self.home if self.owner else self.welcome)
        self.wear()
        QApplication.styleHints().colorSchemeChanged.connect(lambda _: self.wear())
        self.over = QTimer(self, singleShot=True)        # もやの試しを終える。もう一度押したら、数え直す
        self.over.timeout.connect(lambda: (self.mist.hide(), self.refresh()) if self.mist.test else None)
        self.lapse = QTimer(self, singleShot=True)       # コマが来なくなったとき、次の時計を待たずに「見張り中」をやめる
        self.lapse.timeout.connect(self.refresh)
        self.clock = QTimer(self)
        self.clock.timeout.connect(self.refresh)
        self.clock.start(500)
        self.scout = QTimer(self)                   # 抜き差しや並べ替えに気づくため
        self.scout.timeout.connect(lambda: self.wear() if contrast() != C.contrast else self.look_around())
        self.scout.start(2000)

    def wear(self, dark=None, high=None):
        """Windowsのライト/ダークとコントラスト テーマに合わせて、色を着せ直す。"""
        dress(dark, high)
        self.setStyleSheet(style())
        self.shown_state, self.tone = None, ""
        self.stale = False                               # 表示を、いまの状態に合わせられていない
        self.front.setStyleSheet(f"#panel{{background:{C.GREEN}}}")
        self.refresh()
        self.band()

    def _tint(self, v):
        """状態の色を、前の色から移す。"""
        a, b = self.fade
        now = QColor(*(round(x + (y - x) * v) for x, y in zip(a.getRgb()[:3], b.getRgb()[:3]))).name()
        self.panel.setStyleSheet(f"#panel{{background:{now}}}")
        if v >= 1:
            self.band()

    def band(self):
        """題名の帯の色を、いま出ている画面のいちばん上の色にそろえる。"""
        now = self.pages.currentWidget()
        title_bar(self, self.tone or C.PAPER if now is self.home else C.GREEN if now is self.welcome and not self.front.isHidden() else C.PAPER)

    # ---- 画面を組む ----
    def page(self, *items):
        w = QWidget(objectName="page")
        box = QVBoxLayout(w)
        box.setContentsMargins(24, 24, 24, 24)
        box.setSpacing(16)
        for i in items:
            if i is None:
                box.addStretch()
            else:
                box.addLayout(i) if isinstance(i, QBoxLayout) else box.addWidget(i)
        return w

    def scroll(self, body, *foot):
        """小さい画面では、はみ出した分を送って見られるようにする。foot はいつも下に見せておく。"""
        area = Area()
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)          # 文字がとても大きいときも、右のボタンに届くように
        area.setFocusPolicy(Qt.NoFocus)
        area.setWidget(body)
        return stack(area, *foot, margins=(0, 0, 0, 0), gap=0)

    def build_welcome(self):
        away = synced()                                  # 顔の数値が外へ送られる場所。移すほうを目立たせる
        self.agree = button("同意して、ここで登録する" if away else "同意して登録する", self.start_enroll, "" if away else "go")
        self.move_out = button("終了", self.quit, "go")
        self.move_out.setVisible(away)
        self.again = stack(label("前の登録を、ほかのソフトが使っています。\n少し待って、うしろもやを開き直してください。" if Owner.busy else "前の登録を、このPCでは使えません。\nもう一度、顔を登録してください。", "notice"),
                           row(None, button("終了", self.quit, "text", "うしろもやを終了") if Owner.busy else button("前の登録を消す", self.forget_old, "text")), margins=(0, 0, 0, 0))
        self.again.layout().itemAt(1).layout().setContentsMargins(20, 4, 20, 0)
        self.left = stack(row(label("前の記録が残っています。", ""), None, button("記録を消す", self.clear_log, "text")), margins=(20, 12, 20, 0))
        self.sample = Screens()
        self.sample.still = True
        self.sample.set_fog(True)
        self.sample.setAttribute(Qt.WA_TransparentForMouseEvents)
        top = stack(self.sample, margins=(0, 16, 0, 8), name="panel")
        top.setAttribute(Qt.WA_StyledBackground)
        self.front = top
        if self.height() < px(470):                      # 入りきらないPCでは、絵より説明を先に見せる
            top.hide()
        sync = [label("このフォルダはOneDriveで同期されます。\nこの窓を閉じ、フォルダを同期しない場所\n(C:\\Users の下の、自分の名前のフォルダなど)へ移してから、開き直してください。", "notice")] if away else []
        self.later = label("もやをかける画面は、登録のあとで選べます。")
        words = stack(label("だれかが画面を見続けたら、\nもやをかけます。", "ask"),
                      label("先に自分の顔を登録します。\n正面、左、右、下の順に向いてください。"),
                      self.later,
                      label("映像は保存しません。\n登録した顔は数値にし、暗号化してこのPCに置きます。\n周りの人の顔も数値にして比べますが、ファイルに残しません。\nもやをかけた相手は晴れて1分まで、「まちがい」を\n押した相手は止めるか登録し直すまで、メモリに置きます。\n反応した時刻は、このフォルダの中に記録します。\n登録した顔と記録は、消すまで残ります。設定から消せます。", "soft"), None)
        return self.scroll(stack(self.again, *sync, self.left, top, words, margins=(0, 0, 0, 0), gap=0),
                           stack(row(self.move_out, self.agree, None) if away else row(self.agree, None)))

    def build_enroll(self):
        self.enroll_view = View(guide=True)
        self.enroll_text = label("", "ask")
        self.enroll_hint = label("", "soft")
        self.count = label("", "soft", False)
        self.swap = button("別のカメラにする", self.next_camera, "text")
        self.retry = button("もう一度", self.start_enroll, "go")
        self.leave = button("やめる", self.cancel_enroll)
        self.shut = button("終了", self.quit, "go")         # もう一度押しても直らないとき
        self.shut.hide()
        self.fix2 = button("Windowsのカメラの設定を開く", lambda: os.startfile("ms-settings:privacy-webcam"), "text")
        self.fix2.hide()
        self.enroll_words = stack(row(self.count, None, self.swap), self.enroll_text, self.enroll_hint, row(self.fix2, None), None)
        self.enroll_foot = stack(row(self.leave, self.retry, self.shut, None))
        self.room = 0                                    # 登録の画面で、映像のほかの物に要る高さ
        return self.scroll(stack(self.enroll_view, self.enroll_words, margins=(0, 0, 0, 0), gap=0), self.enroll_foot)

    def build_home(self):
        self.state, self.detail = label("", "state", False), label("", "now")
        self.map = Screens()
        self.map.picked.connect(self.pick_monitor)
        self.gear = button("設定", lambda: self.go(self.options), "text")
        head = row(self.state, self.gear)
        head.setAlignment(self.gear, Qt.AlignTop)
        head.setStretch(0, 1)
        head.setContentsMargins(20, 0, 20, 0)
        keep_room(self.detail)
        self.detail.setMinimumHeight(px(24))         # 1行の文があってもなくても、下の絵が動かないように
        line = row(self.detail)
        line.setContentsMargins(20, 0, 20, 8)
        self.view = View(height=248)
        self.view.hide()
        self.plan = Plan()                           # だれがどこを向いているかの図。見張っている間だけ
        self.plan.hide()
        self.pair = QBoxLayout(QBoxLayout.TopToBottom)       # 画面が1台のPCでは、絵の右に図を並べる
        self.pair.setSpacing(4)
        self.pair.addWidget(self.map, 0, Qt.AlignLeft | Qt.AlignTop)
        self.pair.addWidget(self.plan, 1)
        self.pair.addStretch(0)
        self.tip = label("絵を押すと、かける・かけないが替わります。", "now")
        self.tip.setMinimumHeight(px(22))                # 空の行でも、文が出るときと同じ高さ
        self.tip.setContentsMargins(20, 0, 20, 0)
        self.help = label("", "now")
        self.help.setContentsMargins(20, 4, 20, 0)
        self.help.hide()
        self.fix = button("Windowsのカメラの設定を開く", lambda: os.startfile("ms-settings:privacy-webcam"), "text")
        fix = row(self.fix, None)
        fix.setContentsMargins(20, 4, 20, 4)
        self.fix.hide()
        self.panel = stack(head, line, self.pair, self.help, fix, self.tip, self.view, margins=(0, 16, 0, 12), gap=4, name="panel")
        self.panel.setAttribute(Qt.WA_StyledBackground)
        self.main = button("", self.press_main, "go")
        self.rest_button = button("", self.toggle_rest)
        self.today = label("", "", False)
        self.today.setMinimumHeight(px(22))              # 右にボタンがない日も、行の高さをそろえる
        self.wrong_button = button("まちがい(無視する)", self.mark_wrong, "text")
        self.skip_text = label("", "", False)
        self.undo = button("取り消す", self.undo_wrong, "text", "無視を取り消す")
        self.see = button("映像を見る", self.toggle_view)
        self.cam_name = label("", "", False)
        self.which = label("どれがどの画面か", "", False)
        self.trying = label("もやの試し", "", False)
        self.trial = button("3秒かける", self.try_mist, "text", "もやの試し、3秒かける")
        self.name_them = button("画面に名前を出す", self.show_names, "text")
        self.limits = label("カメラに映らない人には反応しません。\n始めたら「映像を見る」で、後ろの席を確かめてください。\n暗い部屋、逆光、遠い人、マスクや眼鏡の人、\n画面の端を見る人は苦手です。", "soft")
        body = stack(row(self.today, None, self.wrong_button),
                     row(self.skip_text, None, self.undo),
                     row(self.cam_name, None), self.limits, None,
                     row(self.which, None, self.name_them),
                     row(self.trying, None, self.trial), gap=8)          # 道具は下に寄せ、上の文の長さで動かさない
        foot = stack(row(self.main, self.rest_button, None, self.see), margins=(20, 12, 20, 12))       # 状態が変わっても、押す物は同じ所
        whole = stack(self.panel, body, margins=(0, 0, 0, 0), gap=0)
        whole.layout().setStretch(1, 1)                  # 余った高さは、下の行のほうへ
        home = self.scroll(whole, rule(), foot)
        self.pane = home.findChild(QScrollArea).viewport()
        return home

    def build_options(self):
        p = self.prefs
        self.unsaved = label("", "notice")
        self.unsaved.hide()

        def slider(lo, hi, value, change, name):
            s = Slide(Qt.Horizontal, minimum=lo, maximum=hi, value=value)
            s.setAccessibleName(name)
            s.valueChanged.connect(change)
            s.sliderReleased.connect(self.keep)
            s.wheelEvent = lambda e: e.ignore()          # 画面を送るつもりで値が変わるのを防ぐ
            return s

        def combo(items, value, change, name, again=None):
            c = Combo()
            c.setItemDelegate(QStyledItemDelegate(c))    # 選んでいる行の色を、こちらで決めるため
            for text, data in items:
                c.addItem(text, data)
            c.setCurrentIndex(max(0, c.findData(value)))
            for w in (c, c.view(), c.view().window()):
                w.setAccessibleName(name)
            c.setMinimumWidth(170)
            def turn(_):
                c.turned = True
                change(c.currentData())

            def press(_):                                # 出ている物を、あらためて選んだとき。別の物を選んだときは、turn が先に渡している
                turned, c.turned = c.turned, False
                if again and not turned and c.currentData() != again():
                    change(c.currentData())

            c.currentIndexChanged.connect(turn)
            c.activated.connect(press)
            c.wheelEvent = lambda e: e.ignore()
            return c

        def check(text, name):
            c = Toggle(text)
            c.setChecked(getattr(p, name))
            c.toggled.connect(lambda v: self.change(name, v))
            return c

        self.auto_check = check("開いたらすぐ見張る", "autostart")
        self.live_check = check("写真やポスターを、なるべく無視する", "need_live")
        self.hold_text, self.yaw_text = label("", "", False), label("", "", False)
        self.hold = slider(5, 40, round(p.hold * 10), self.pick_hold, "もやをかけるまで")
        self.yaw = slider(8, 35, round(p.yaw), lambda v: self.change("yaw", float(v)), "反応する顔の向き")
        self.screens = QVBoxLayout()                 # モニターの数だけ、選択欄を並べる
        self.screens.setSpacing(8)
        shelf = QWidget()
        shelf.setLayout(self.screens)
        self.screens.setContentsMargins(0, 0, 0, 0)
        self.least = label("少なくとも1台にはかかります。先に、かける画面を選んでください。", "notice")
        self.least.hide()
        self.checks = {}
        self.cams = combo([], None, self.change_camera, "カメラ", lambda: self.prefs.camera)
        self.cams.setMinimumWidth(230)
        self.only_cam = label("", "", False)
        self.spots = combo([], None, self.pick_spot, "カメラが付いている画面")
        self.spots.setMinimumWidth(230)
        self.spot_note = label("カメラが付いている画面を選びます。ちがっていると、\n横の画面を見ている人を見逃します。", "soft")
        body = stack(
            label("反応のしかた", "head"),
            row(label("もやをかけるまで", "", False), None, self.hold_text), self.hold,
            row(label("反応する顔の向き", "", False), None, self.yaw_text), self.yaw,
            label("大きくすると、斜めを向いた人にも反応しますが、\n近くでよそ見をしている人にも、よく反応します。\n遠い人には、これより狭い角度で反応します。", "soft"),
            self.live_check,
            label("まばたきや動きを確かめるので、10秒以上かかることや、反応しないことがあります。入れていても、写真に反応することがあります。外すと早く反応しますが、写真やポスターにもよく反応します。", "soft"),
            rule(), label("もやをかける画面", "head"), shelf, self.least,
            rule(), label("カメラ", "head"), self.cams, self.only_cam, self.spots, self.spot_note,
            rule(), label("起動", "head"),
            self.auto_check,
            label("このソフトを開いたときです。PCを起動しただけでは始まりません。", "soft"),
            rule(), label("このPCに保存したもの", "head"),
            row(label("自分の顔", "", False), None, button("登録し直す", self.start_enroll, "text", "自分の顔を登録し直す"), button("消す", self.forget, "text", "自分の顔を消す"), gap=16),
            row(label("反応と不具合の記録", "", False), None, button("消す", self.clear_log, "text", "反応と不具合の記録を消す")),
            *([label("このフォルダはOneDriveで同期されます。顔と記録も外へ送られます。", "notice")] if synced() else []),
            rule(), label("このソフト", "head"),
            row(label(VERSION, "", False), None, *(button(text, lambda f=f: os.startfile(f), "text")
                for text, f in (("説明を読む", HOME / "はじめに.txt"), ("部品の権利", HOME / "licenses")) if f.exists()), gap=16),
            row(label("うしろもやを終える(見張りも止まる)", "", False), None, button("終了", self.quit, "text")), None, gap=12)
        self.home_button = button("戻る", lambda: self.go(self.home), "text")
        head = row(self.home_button, None)
        head.setContentsMargins(20, 12, 20, 8)
        return stack(head, rule(), self.unsaved, self.scroll(body), margins=(0, 0, 0, 0), gap=0)

    def build_tray(self):
        self.tray = QSystemTrayIcon(icon("off"), self)
        menu = QMenu()
        menu.setAccessibleName(NAME)
        menu.addAction("窓を開く", self.open)
        self.tray_toggle = menu.addAction("見張りを始める", self.toggle)
        self.tray_rest = menu.addAction("10分だけ休む", self.toggle_rest)
        menu.addSeparator()
        menu.addAction("終了", self.quit)
        self.menu = menu
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(lambda why: self.open() if why == QSystemTrayIcon.Trigger else None)
        self.tray.messageClicked.connect(self.open)
        self.tray.show()
        if self.prefs.broken:
            self.message = LATER if Prefs.locked else RESET
            self.tray.showMessage(*("前の設定をまだ読めません", "いまは初めの設定で動いています。読めたら、自動で前の設定に戻します。") if Prefs.locked else ("設定を初めの状態に戻しました", "読めなかった項目だけです。もやをかける画面を確かめてください。"), icon("warn"), 8000)

    # ---- つながっている機器 ----
    def scan(self, wait):
        """カメラの一覧を裏方で調べる。wait 秒で終わらなければ、いまの一覧のまま進み、次の回に受け取る。"""
        if self.job is None:
            done = []
            self.job = threading.Thread(target=lambda: done.append(devices.cameras()), daemon=True)
            self.job.done = done
            self.job.start()
            self.job.join(wait)
        if self.job.is_alive():
            return self.found
        done, self.job = self.job.done, None
        return done[0] if done else self.found

    def look_around(self, wait=0.1):
        """モニターとカメラを調べ、変わっていたら画面に反映する。"""
        mons, found, before_mons = devices.monitors(), self.scan(wait), self.mons
        if mons and mons != self.mons:
            if len(mons) > 1 and self.size() == self.born:               # 2台目をつないだ。大きさを変えていなければ、図の分だけ広げる
                self.resize(self.width(), max(self.height(), min(px(600), self.screen().availableGeometry().height() - 48)))
                self.born = self.size()
            old, was = self.mons or [], self.hiding()
            if self.watching or self.used:               # 一度でも見張ったら、止めている間に台数が変わっても引き継ぐ
                for m in old:
                    self.stay.setdefault(m.key, m.key in was)
            self.mons = mons
            for m in mons:
                self.twins.setdefault(devices.base(m.key), 0)
            for k, n in self.twins.items():
                saved = [int(x.rsplit("#", 1)[1]) for x in self.prefs.hide if x != k == devices.base(x)]
                self.twins[k] = n or max([sum(devices.base(m.key) == k for m in mons), *saved])      # 前は2台で選んだのに、いまは1台のとき
            if old:
                told, long = {x.key for x in old}, time.monotonic() - self.changed > 10       # サブが一瞬切れて戻っただけなら、知らせない
                self.changed = time.monotonic()
                now_open = {m.key: m.name for m in mons if m.key not in self.hiding()}
                self.bare = {k: n for k, n in now_open.items() if k in self.bare or k in was and (long or self.stay.get(k) is not False) or k not in told and self.stay.get(k, self.prefs.hide.get(k)) is not False}
            held = next((k for k, c in self.checks.items() if c is self.focusWidget()), None) if old else None      # キーで選んでいた画面
            while self.screens.count():
                self.screens.takeAt(0).widget().deleteLater()
            self.checks = {}
            for m in mons:
                about = "、".join(x for x in ("メイン" if m.main and len(mons) > 1 else m.side, f"{m.inch}型" if m.inch else "") if x)
                text = m.name + (f"({about})" if about else "")
                if len(mons) == 1:
                    self.screens.addWidget(label(text, "", False))
                    continue
                c = self.checks[m.key] = Check(text)
                c.setAccessibleName(f"{text}に、もやをかける")
                c.clicked.connect(lambda _, key=m.key: self.pick_monitor(key))
                self.screens.addWidget(c)
            before = self.live_check                 # Tabで進む順を、見た目の順に合わせる
            for c in self.checks.values():
                self.setTabOrder(before, c)
                before = c
            self.setTabOrder(before, self.cams)
            self.setTabOrder(self.cams, self.spots)
            self.show_monitors()
            if held:
                self.checks.get(held, self.home_button).setFocus()
        swapped = bool(mons and mons != before_mons)
        if found != self.found:
            self.found = found
            self.names.update(found or [])
            self.adopt()
            if self.camera.running and not self.using:       # 一覧が来る前に始めていた。いまのカメラの場所で、見張る向きを決め直す
                i = devices.choose(found, self.prefs.camera)
                self.using = "" if i is None else found[i][0]
                self.warn_camera()
            self.show_cameras()
            self.refresh()
        if swapped and self.watching and self.camera.running:         # 見張りの途中で画面が替わり、カメラの場所が変わったか分からなくなった
            self.warn_camera()

    def hiding(self):
        """もやをかける画面の印。本人が選んでいない画面は、見張りの途中で台数が変わっても、変わる前と同じに扱う。"""
        mons, count = self.mons or [], {}
        for m in mons:
            count.setdefault(devices.base(m.key), []).append(m.key)
        # 製造番号のない同じ型が並んでいて台数が変わると、どれが残ったか分からない。選び直すまで、その型には全部かける
        lost = {k: True for base, keys in count.items() if self.twins.get(base, 0) not in (0, len(keys)) for k in keys}
        # 前に選んだことのない画面が混じるときは、選んだときと別の環境。いままで隠していた画面を、昔の選択で外さない
        keep = {k: True for k, v in self.stay.items() if v} if any(m.key not in self.prefs.hide for m in mons) else {}
        return devices.covered(mons, {**self.stay, **self.prefs.hide, **keep, **lost})

    def areas(self):
        hidden = self.hiding()
        return [m.area for m in self.mons if m.key in hidden]

    def pick_monitor(self, key):
        now = self.hiding()
        new = now ^ {key} or now                     # 最後の1台は外せない
        self.only = time.monotonic() + 6 if new == now else 0.0
        self.wiped, self.bare = False, {}
        for base in {devices.base(m.key) for m in self.mons}:
            self.twins[base] = sum(devices.base(m.key) == base for m in self.mons)
        self.stay.update({m.key: m.key in new for m in self.mons})
        if Prefs.locked:                             # 前の設定を読めない間に押した画面だけを、あとで重ねる
            Prefs.picked.add(key)
        hide = {**self.prefs.hide, **{m.key: m.key in new for m in self.mons}}
        if hide != self.prefs.hide:                      # 押しても替わらなかったときは、保存し直さない
            self.change("hide", hide)
        self.show_monitors()
        if self.only:                                    # 押しても替わらなかったわけ
            speak(self, self.least.text())
        if not self.mist.shown:
            self.signs.show([m for m in self.mons if m.key == key], new, 1500)       # 押した絵が本物のどれかを、その画面で見せる

    def show_names(self):
        if not self.mist.shown:
            self.signs.show(self.mons, self.hiding())

    def show_monitors(self):
        hidden = self.hiding()
        for m in (self.map, self.sample):
            m.set_screens(self.mons, hidden)
        many = len(self.mons) > 1
        self.show_spots()
        self.advise()
        self.which.setVisible(many)
        self.name_them.setVisible(many)
        for key, c in self.checks.items():
            c.setChecked(key in hidden)
        if self.mist.shown:                          # もやの最中に変わったら、かけ直す
            test = self.mist.test
            self.mist.hide()
            self.signs.hide()
            self.mist.show(self.areas(), test)

    def show_cameras(self):
        if self.cams.view().isVisible() or self.spots.view().isVisible():      # 開いている一覧を作り直すと、押そうとした行に別の物が来る。閉じてから直す
            self.eye_shown = None
            return
        cams, (now, name) = self.found or [], self.eye()
        i = next((i for i, (key, _) in enumerate(cams) if key == now), -1)
        self.eye_shown = now, name
        self.cams.blockSignals(True)
        self.cams.clear()
        short = lambda text: self.cams.fontMetrics().elidedText(text, Qt.ElideRight, min(px(330), self.width() - 130))
        for key, text in cams:
            same = [k for k, n in cams if n == text]
            text += f" {same.index(key) + 1}" if len(same) > 1 else ""         # 名前が同じカメラには、番号を付ける
            self.cams.addItem(short(text), key)
            self.cams.setItemData(self.cams.count() - 1, text, Qt.AccessibleTextRole)      # 読み上げには、略さない名前を渡す
        self.cams.setCurrentIndex(i)
        self.cams.setAccessibleDescription(name or "選んでください" if i < 0 else name if "…" in self.cams.currentText() else "")
        self.cams.setPlaceholderText(short(name) or "選んでください")
        self.cams.blockSignals(False)
        choice = len(cams) > 1 or (cams and i < 0)               # 仮想カメラしかないときも、選べば使える
        self.cams.setVisible(bool(choice))
        self.only_cam.setVisible(not choice)
        none, name = self.found == [] and not name, name or ("カメラ" if self.found is None else "カメラなし")
        self.only_cam.setText("つながっていません" if none else self.only_cam.fontMetrics().elidedText(name, Qt.ElideRight, min(px(370), self.width() - 80)))
        for w, full in ((self.only_cam, "つながっていません" if none else name), (self.cam_name, name if name.startswith("カメラ") else f"カメラ: {name}")):
            w.setAccessibleName(full)
        self.cam_name.setText(self.cam_name.fontMetrics().elidedText(name if name.startswith("カメラ") else f"カメラ: {name}", Qt.ElideRight, min(px(400), self.width() - 48)))
        was = self.swap.isHidden()
        self.swap.setVisible(bool(choice))
        if was != self.swap.isHidden() and self.pages.currentWidget() is self.enrolling:         # 登録の途中でボタンが増えても、下が切れないように
            self.room = 0
            self.fit_enroll()
        self.show_spots()

    def eye(self):
        """使うカメラの (印, 名前)。見張りの間は、一覧から消えていても、いま開いている物。まだ分からなければ空。"""
        now = self.using if self.camera.running else ""
        if now in self.names:
            return now, self.names[now]
        i = devices.choose(self.found or [], now or self.prefs.camera)
        return ("", "") if i is None else self.found[i]

    def spot(self, key, name):
        """カメラが付いている画面として選んだ印。その画面がつながっていなければ、同じ名前のカメラで前に選んだ、いまつながっている画面。"""
        saved, on = self.prefs.spots.get(key, ""), [m.key for m in self.mons or []]
        if saved in on or name in self.prefs.pairs or not saved and not key:       # 差し口が替わると、印だけが変わる物がある。同じ名前が2台ある人には決めつけない
            return saved
        return next((v for k, v in reversed(list(self.prefs.seats.items())) if k == f"{name}@{v}" and v in on), saved)

    def show_spots(self):
        """カメラがどの画面の上にあるかの選択欄。画面が2台以上のときだけ出す。場所が変わると、見張る向きも変わる。"""
        self.apply()
        if self.spots.view().isVisible():
            self.eye_shown = None
            return
        self.asked, mons = self.eye(), self.mons or []
        key, name = self.asked
        auto, saved = devices.home(mons, name), self.spot(key, name)
        guess = f"下から選んでください(仮に{auto.name}の上)" if auto and self.lost_spot() else f"おまかせ({auto.name}の上)" if auto else "おまかせ"
        self.spots.blockSignals(True)
        self.spots.clear()
        for text, data in [(guess, "")] + [(f"{m.name}の上", m.key) for m in mons]:
            self.spots.addItem(self.spots.fontMetrics().elidedText(text, Qt.ElideRight, min(px(330), self.width() - 130)), data)
            self.spots.setItemData(self.spots.count() - 1, text, Qt.AccessibleTextRole)
        self.spots.model().item(0).setEnabled(not self.lost_spot())       # 選べる答えに見せない
        self.spots.setCurrentIndex(max(0, self.spots.findData(saved)))
        full = self.spots.currentData(Qt.AccessibleTextRole)
        self.spots.setAccessibleDescription(full if full != self.spots.currentText() else "")
        self.spots.blockSignals(False)
        for x in (self.spots, self.spot_note):
            x.setVisible(len(mons) > 1 and bool(key))

    def pick_spot(self, data):
        key, name = self.asked                           # 欄を開いている間に使うカメラが替わっても、答えは、聞いたときのカメラの物
        self.spot_told = None
        if key:
            seat = f"{name}@{data}"                      # おまかせに戻したら、そのカメラで選んだ組は全部忘れる
            self.prefs.seats = {**{k: v for k, v in self.prefs.seats.items() if k != seat and (data or k != f"{name}@{v}")}, **({seat: data} if data else {})}
            self.change("spots", {**{k: v for k, v in self.prefs.spots.items() if k != key}, **({key: data} if data else {})})
            self.show_spots()                            # 先頭の行の文を、いまの選び方に合わせる
            self.advise(self.shown_state[0] if self.shown_state else "off")

    # ---- 動き ----
    @property
    def watching(self):
        return (self.camera.running or self.reconnect) and self.enroll is None

    def go(self, page):
        came = self.pages.currentWidget()
        moved = came is not page
        if moved:
            self.settle()
        if page is self.welcome:                         # 前の登録や記録が残っているかは、開くたびに見る
            self.again.setVisible(self.owner is None and SAVE.exists())
            self.left.setVisible(self.log.left())
        self.pages.setCurrentWidget(page)
        self.refresh()
        self.band()
        if moved and page is self.home:                  # 続けてキーを押しても、見張りが止まらないように
            (self.gear if came is self.options or self.watching else self.main).setFocus()
        elif page is self.welcome:                       # 登録をやめたあとや顔を消したあと、続けて押しても、同意したことにしない
            (self if came in (self.enrolling, self.options) else self.move_out if synced() else self.agree).setFocus()
        elif moved and page is self.enrolling:       # 続けてキーを押しても、カメラが替わらないように
            self.leave.setFocus()
        elif moved and not (self.focusWidget() and self.focusWidget().isVisibleTo(self)):       # 前に選んでいた欄が、もう出ていない
            self.home_button.setFocus()

    def settle(self):
        """画面やボタンの働きが替わった直後は、2回目の押しが別のボタンに当たる。少しの間、窓のボタンを受けない。"""
        self.calm = time.monotonic() + CALM
        for b in self.findChildren(QAbstractButton):
            b.installEventFilter(self)

    def eventFilter(self, thing, e):
        press = e.type() in (QEvent.MouseButtonPress, QEvent.MouseButtonDblClick) or e.type() == QEvent.KeyPress and e.key() in (Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter)
        return press and time.monotonic() < self.calm

    def open(self):
        self.setWindowState(self.windowState() & ~Qt.WindowMinimized)       # 最大にしていた窓は、最大のまま開く
        self.show()
        frame = self.frameGeometry()
        if not self.isMaximized() and not any((s.availableGeometry() & frame).width() > 80 and (s.availableGeometry() & frame).height() > 40 for s in QApplication.screens()):
            self.move(QApplication.primaryScreen().availableGeometry().topLeft() + QPoint(40, 40))       # しまっている間に、あった画面が外された
        self.raise_()
        self.activateWindow()

    def change(self, name, value):
        setattr(self.prefs, name, value)
        self.apply()
        if not (name in ("hold", "yaw") and (self.hold.isSliderDown() or self.yaw.isSliderDown())):       # 引いている間は、放すまで保存しない
            self.keep()

    def pick_hold(self, v):
        self.change("hold", v / 10)
        if self.hold.hasFocus() and not self.hold.isSliderDown():
            speak(self.hold, self.hold_text.text())      # つまみの値は10倍の整数なので、秒で言い直す

    def keep(self):
        was = self.unkept
        try:
            self.prefs.save()
            self.unkept = False
        except OSError:
            self.unkept = not Prefs.locked               # 読めないだけなら、読めしだい重ねて保存する。別の知らせを出してある
        self.take_back()
        self.show_unsaved()
        if self.unkept and not was:                      # 窓の上にも出しているので、通知は初めの1回だけ
            self.tray.showMessage("設定を保存できませんでした", "いまの設定は、終了するまで使えます。空きを作るか読み取り専用を外すと、保存し直します。", icon("warn"), 8000)

    def take_back(self):
        """読めなかった前の設定を読めたら、画面と見張りを合わせる。"""
        if not Prefs.merged:
            return
        Prefs.merged = Prefs.broken = False
        p = self.prefs
        for w, v in ((self.hold, round(p.hold * 10)), (self.yaw, round(p.yaw))):
            w.blockSignals(True)
            w.setValue(v)
            w.blockSignals(False)
        self.live_check.setChecked(p.need_live)
        self.auto_check.setChecked(p.autostart)
        self.wiped = False
        if self.message == LATER:
            self.message = ""
        self.show_monitors()
        self.show_cameras()
        self.tray.showMessage("前の設定に戻りました", "もやをかける画面を、窓の絵で確かめてください。" + ("カメラは、次に始めたときに替わります。" if self.camera.running and p.camera and p.camera != self.using else ""), icon("on" if self.watching else "off"), 8000)

    def save_again(self):
        """保存できていない物を、静かに保存し直す。"""
        self.saved_at = time.monotonic()
        try:
            if self.unkept or Prefs.locked:
                self.prefs.save()
                self.unkept = False
        except OSError:
            self.unkept = not Prefs.locked               # 読めたのに書けない。変えた物を残し、また試す
        self.take_back()
        try:                                             # 設定が保存できなくても、登録は別に試す
            if self.loose and self.owner:
                self.owner.save(SAVE)
                self.loose = ""
                if self.message in (UNSAVED, KEPT):
                    self.message = "登録できました"
        except OSError:
            pass
        self.show_unsaved()

    def show_unsaved(self):
        """保存できていない物があるあいだ、設定の画面のいちばん上に出す。"""
        self.unsaved.setText("設定を保存できていません。終了すると、元に戻ります。\n空きを作るか読み取り専用を外すと、保存し直します。" if self.unkept else self.loose)
        self.unsaved.setVisible(self.unkept or bool(self.loose))

    def change_camera(self, key):
        self.swapped_from = ""                           # 本人が選んだ
        self.prefs.camera_name = dict(self.found or []).get(key) or self.names.get(key, "")      # 一覧を開いている間に抜けた物でも、名前は控えておく
        self.change("camera", key)
        if self.watching and key != self.using:
            self.begin(self.held()[:-1] + (None,))       # 場所だけの無視は、カメラが替わると外す
        self.show_cameras()

    def adopt(self):
        """選んだカメラの名前を控える。差し口を替えて印だけが変わっていたら、選び直しなしで引き継ぐ。"""
        p, names = self.prefs, [n for _, n in self.found or []]
        if Prefs.locked:
            return
        both = {n: True for n in names if names.count(n) > 1 and n not in p.pairs}
        if both:                                         # 同じ名前が2台ある人には、残ったほうを、選んだ物と決めつけない
            self.change("pairs", {**p.pairs, **both})
        new, name = "" if p.camera_name in p.pairs else devices.twin(self.found, p.camera, p.camera_name), dict(self.found or []).get(p.camera, "")
        if not p.camera:
            return
        if new:
            p.spots = {**({new: p.spots[p.camera]} if p.camera in p.spots else {}), **{k: v for k, v in p.spots.items() if k != p.camera}}
            self.change("camera", new)
        elif name and name != p.camera_name:
            self.change("camera_name", name)

    def stray(self):
        """選んだ物ではないカメラで見張っているか。"""
        return bool(self.camera.running and self.prefs.camera and self.using and self.using != self.prefs.camera)

    def lost_spot(self):
        """カメラがどの画面の上にあるか、本人に選んでもらう必要があるか。"""
        key, name = self.eye()
        saved = self.spot(key, name)
        if not saved and name in self.prefs.pairs and any(k == f"{name}@{v}" for k, v in self.prefs.seats.items()):      # 同じ名前の2台のどちらかで、場所を選んだことがある
            return bool(key) and len(self.mons or []) > 1
        return bool(key) and len(self.mons or []) > 1 and (saved not in [m.key for m in self.mons] if saved else devices.unsure(self.mons, name))

    def warn_camera(self):
        """始めるときに、選んだ物ではないカメラと、場所の分からないカメラを、1度ずつ知らせる。"""
        cams = dict(self.found or [])
        name = cams.get(self.using, "")
        if self.prefs.camera and name and self.prefs.camera not in cams:
            told, self.stray_told = self.stray_told, self.using
            if told != self.using and not self.reconnect:          # つなぎ直しのときは、other_camera が知らせる
                self.tray.showMessage("選んだカメラが見つかりません", f"「{name}」を使います。", icon("warn"), 8000)
        else:
            self.stray_told = self.stray_told * self.stray()      # 見張っている間に、選んだカメラが戻った。替わるのは次に始めたとき
            place = self.spot(self.using, name)
            back = next((m.name for m in self.mons or [] if m.key == place != self.prefs.spots.get(self.using)), "")
            if back and self.spot_told != (self.using, place):
                self.spot_told = (self.using, place)
                if self.using not in self.prefs.spots:       # 差し口が替わった。次からは同じ物として扱い、くり返し知らせない
                    self.change("spots", {**self.prefs.spots, self.using: place})
                self.tray.showMessage("カメラの場所を確かめてください", f"「{back}」の上にある物として見張ります。ちがうときは、設定で選んでください。", icon("on"), 8000)
            elif self.using and self.spot_told != (self.using, "") and self.lost_spot():
                self.spot_told = (self.using, "")
                self.tray.showMessage("カメラの場所を確かめてください", "カメラがどの画面の上にあるかを、設定で選んでください。", icon("warn"), 8000)

    def pick_camera(self):
        """これから使うカメラの印を決める。"""
        i = devices.choose(self.found, self.prefs.camera)
        self.using = (self.prefs.camera if self.found is None else "") if i is None else self.found[i][0]      # 一覧がまだなら、選んであるカメラをそのまま渡す
        self.apply()                                     # カメラの場所が変わると、見張る向きも変わる
        self.warn_camera()
        return self.using

    def advise(self, mode="off"):
        """画面の絵の下の案内。始める前は選び方を、見張り中はかからない画面だけを書く。直すことがあるときは出さない。"""
        hidden = self.hiding()
        bare = next((m for m in self.mons if m.main and m.key not in hidden), None)
        if mode == "off":
            text = f"メインの画面には、もやがかかりません。\nかけるなら「{bare.name}」の絵を押してください。" if bare else "絵を押すと、かける・かけないが替わります。"
            if self.lost_spot():
                text += "\nカメラがどの画面の上にあるかを、設定で選んでください。"
        else:
            text = "メインの画面にはかかりません" if bare and mode not in ("alert", "warn", "mist", "rest") else ""
            if self.lost_spot() and mode not in ("alert", "warn"):
                text = "カメラがどの画面の上か、設定で選んでください"
        tracks = self.judge.tracks
        stranger = bool(mode == "mist" and tracks and not any(t.who == "me" for t in tracks) and not all(self.judge._skipped(t) for t in tracks))
        if stranger and self.pace <= 0.25:                                 # 本人を見分けられていないのかもしれない
            text = "映っているのが自分なら、設定の「登録し直す」へ。"
        stray = self.stray() and mode in ("on", "weak", "check")
        if stray:
            text = "選んだカメラがつながりました。\n使うには、止めてから始め直してください。" if self.prefs.camera in dict(self.found or []) else "選んだカメラが見つからないので、ほかのカメラで見張っています。"
        if self.fell and mode in ("on", "weak", "check"):
            self.fell = time.monotonic() + 600 if self.fell is True else self.fell if time.monotonic() < self.fell else False       # 10分たったら片付ける
            text = "前回は急に止まりました。" + FELL + "。" + ("\n" + text if text else "")
        if self.wiped and mode in ("on", "weak", "check"):        # かける画面を選び直すか止めるまで、出しておく
            text = LATER + "。" if Prefs.locked else "設定を初めに戻しました。\nもやをかける画面を確かめてください。"
        if self.loose and self.message not in (UNSAVED, KEPT):
            text = self.loose
        if self.unkept:
            text = "設定を保存できていません。終了すると、元に戻ります。\n空きを作るか読み取り専用を外すと、保存し直します。"
        self.least.setVisible(time.monotonic() < self.only)
        if time.monotonic() < self.only:
            text = "少なくとも1台にはかかります。\n先に、かける画面を押してください。"
        self.tip.setText(text)
        room = bool(bare and mode in ("mist", "rest") and not text)       # 1行分を空けておき、もやがかかっても下のボタンを動かさない
        self.tipped = bool(text or room) and (len(self.mons) > 1 or stray or self.fell or self.wiped or self.unkept or self.loose and self.message not in (UNSAVED, KEPT) or stranger and self.pace <= 0.25)
        loud = self.unkept or self.wiped or self.fell and mode in ("on", "weak", "check") or self.loose and self.message not in (UNSAVED, KEPT)      # 映像を見ていても隠さない
        there = bool(self.tipped) and (bool(loud) or self.view.isHidden())
        keep_room(self.tip, room and there)
        self.tip.setVisible(there and not room)

    def apply(self):
        p, s = self.prefs, self.settings
        s.hold, s.yaw, s.need_live = p.hold, p.yaw, p.need_live
        self.later.setVisible(len(self.mons or []) > 1)
        hidden = self.hiding()
        key, name = self.eye()
        eye = devices.home(self.mons or [], name, self.spot(key or self.using or p.camera, name))
        mine = [m for m in self.mons or [] if m.key in hidden]
        sides = {devices.side_of(m.box, eye.box) for m in mine if m is not eye}       # カメラのある画面から見た向き
        s.left, s.right = SIDE * ("左" in sides), SIDE * ("右" in sides)
        s.up, s.down = 12 + SIDE * ("上" in sides), 15 + 10 * ("下" in sides)
        s.tall = max((m.tall if 10 < m.tall < 80 else 20 for m in mine), default=20)
        self.hold_text.setText(f"早くて{p.hold:.1f}秒")
        wide = "".join(x for x in "左右" if x in sides)
        self.hold.setAccessibleName(f"もやをかけるまで、早くて{p.hold:.1f}秒")
        self.yaw.setAccessibleName(f"反応する顔の向き、{p.yaw:.0f}度まで")
        self.yaw_text.setText(f"{p.yaw:.0f}度まで" + (f"({wide}の画面の側は{p.yaw + SIDE:.0f}度まで)" if wide else ""))        # 横の画面を隠すとき、その側は広い

    def hopeless(self):
        """開き直さないと直らない止まり方か。"""
        return self.reconnect and self.trouble == STUCK if self.watching else self.message in (STUCK, PARTS, TALKS)

    def press_main(self):
        self.quit() if self.hopeless() else self.toggle()

    def toggle(self):
        if self.enroll:                              # 登録の途中に、右下のメニューから押された
            self.open()
            self.go(self.enrolling)
        elif self.watching:
            self.halt()
        elif self.waiting:                           # カメラを待つのをやめる
            self.kept = None
            self.refresh()
        elif self.owner:
            self.start()
        else:
            self.open()
            self.go(self.welcome)

    def start(self):
        self.halt()
        self.kept = None
        self.judge = Judge(self.settings)
        self.camera.want_image = not self.view.isHidden()        # 設定の画面から始まっても、戻ったときに映るように
        self.view.clear()
        self.launch()
        self.go(self.home)

    def held(self):
        """見張りの途中の様子。カメラを替えたり、登録し直したりしたあとで、続きから見張るため。"""
        return self.until, self.rest, list(self.judge.ignored), self.fell, self.wiped, self.using or self.last_cam

    @property
    def waiting(self):
        """見張りたいが、カメラがつながるのを待っている。"""
        return self.kept is not None and self.pages.currentWidget() is not self.enrolling

    def begin(self, kept):
        """前の様子のまま、いまの画面で見張りを始める。カメラがなければ、つながるのを待つ。初めに失敗しても、くり返し試す。"""
        page, focus = self.pages.currentWidget(), self.focusWidget()
        if self.found is not None and devices.choose(self.found, self.prefs.camera) is None:
            self.halt(NONE)
            self.kept = kept[:2] + ([],) + kept[3:]      # 待つ間は、「まちがい」の相手の数値も持たない
        else:
            self.start()
            self.until, self.rest, self.judge.ignored, self.fell, self.wiped, cam = kept
            self.hopeful = True
            if self.using != cam:
                self.judge.moved_camera()
            self.go(page)
            if focus and focus.isVisible():
                focus.setFocus()
        self.refresh()

    def launch(self):
        self.ready, self.heard, self.pace, self.before, self.gaps, self.quick_at, self.again_at, self.rough = False, time.monotonic(), 0.1, None, [], -1e9, -1e9, False
        self.blacks, self.seen_at = [], time.monotonic()
        self.loading, self.began, self.slow_since, self.darks, self.still = True, None, None, [], None
        self.woke = False
        self.camera.calm, self.low_at = [], None
        self.camera.start(self.pick_camera())

    def halt(self, message=""):
        self.mist.hide()
        self.camera.stop()
        self.camera.eager = False
        self.weak, self.want, self.fell, self.wiped = "", "", False, False
        self.proof_at, self.slips, self.mine = -1e9, [], None
        self.reconnect, self.tries, self.hopeful = False, 0, False        # swapped_from は残す。止めて始め直した人にも、カメラが替わったことを知らせる
        self.enroll, self.message, self.until, self.rest, self.dark_since, self.lit = None, message, 0.0, False, None, False
        self.errors, self.dark_told = [], False
        self.told_cut, self.stuck = -1e9, 0
        self.camera.calm, self.camera.wary = [], []
        self.judge = Judge(self.settings)            # 覚えていた周りの人の顔の数値を、ここで捨てる
        self.last = self.whom = None
        self.ready = False
        self.view.clear("見張りを始めると映ります")
        self.enroll_view.clear()                         # 登録のときの最後の映像も残さない
        self.refresh()

    def on_prepared(self, run):
        if run == self.camera.run_id:
            self.loading, self.heard = False, time.monotonic()

    def pause(self, seconds):
        self.until, self.rest = time.monotonic() + seconds, seconds > CLEAR
        self.judge.mist = False
        self.mist.hide()
        self.refresh()

    def wake(self):
        """休みから見張りへ。顔を調べたコマが届くまでは、見張り中と出さない。"""
        self.rest, self.until, self.judge.mist = False, 0.0, False
        if self.ready and self.camera.running and not self.reconnect:
            self.ready, self.woke, self.before, self.heard = False, True, None, time.monotonic()

    def toggle_rest(self):
        if self.rest:
            self.wake()
            self.refresh()
        elif self.watching:
            self.pause(REST)
            self.camera.calm, self.camera.wary = [], []
            self.judge.drop()
            self.last = self.whom = self.mine = None       # 休む間は、周りの人の数値も持たない
            self.refresh()

    def toggle_view(self):
        on = self.view.isHidden()
        self.view.setVisible(on)
        self.map.setVisible(not on)
        self.tip.setVisible(not on and len(self.mons) > 1)
        self.camera.want_image = on
        self.view.clear()
        self.see.setText("閉じる" if on else "映像を見る")
        self.see.setAccessibleName("映像を閉じる" if on else "")
        self.refresh()

    def try_mist(self):
        if not self.mist.shown:
            self.signs.hide()
            self.mist.show(self.areas(), test=True)
            self.refresh()
            speak(self, "もやの試しです。3秒で消えます")
            self.over.start(3000)

    def blame(self, t, now):
        """もやをかけた相手を覚える。「まちがい」で、あとから来た別の人を無視しないように。"""
        self.whom, self.last_at = t, now
        self.last = replace(t.face, feature=None, points=None) if t else None

    def mark_wrong(self):
        if self.last:
            self.log.add("誤反応", self.prefs)
            spot, mine = self.judge.ignore(self.last, self.whom), bool(self.whom and self.whom.who == "me")
            self.last = self.whom = None
            if mine:
                kept = "この顔を、止めるか登録し直すまで無視します。取り消しは、このソフトの窓から。" if spot else ""
                self.tray.showMessage("自分に反応したようです", kept + "くり返すときは、設定の「登録し直す」で、いつもの席と明るさで登録してください。", icon("on"), 8000)
            elif not spot:
                self.tray.showMessage("無視する相手がもういません", "いま同じ場所にいるのは、別の人のようです。", icon("on"), 5000)
            elif len(spot.looks) >= 2:
                self.tray.showMessage("この人を無視します", "止めるか登録し直すまで続きます。取り消しは、このソフトの窓から。自分だったときは、取り消してから登録し直してください。", icon("on"), 5000)
            else:
                self.tray.showMessage("この場所を無視します", "顔をはっきり読めない相手なので、動くとまた反応します。人がいなくなって1分で見張りに戻ります。", icon("on"), 5000)
        self.judge.mist = False
        self.mist.hide()
        self.refresh()

    def undo_wrong(self):
        if self.judge.ignored:
            self.judge.ignored.pop()
            self.log.add("取り消し", self.prefs)
        self.refresh()

    # ---- 顔の登録 ----
    def start_enroll(self):
        if self.watching:
            self.kept = self.held()
        self.enroll_at, self.enroll_told = time.monotonic(), False
        self.halt()
        self.enroll, self.camera.eager = Enroll(), True
        self.enroll_view.clear()
        self.enroll_view.advance(0.0)
        self.enroll_view.show()
        self.count.show()
        self.fix2.hide()
        self.asks, self.ask_said = {}, ""
        self.tell("準備しています")
        self.enroll_hint.setText("")
        self.settle()                                    # 「もう一度」や「別のカメラにする」を続けて押しても、登録をやめたり、カメラが戻ったりしない
        self.retry.hide()
        self.shut.hide()
        self.show_steps()
        self.camera.want_image = True
        self.launch()
        self.room = 0
        self.go(self.enrolling)
        self.fit_enroll()

    def fit_enroll(self):
        """低い窓でも文が全部見えるように、映像の高さを決める。文が短くなっても戻さず、映像を動かさない。"""
        failed, high = self.enroll_view.failed, self.enroll_text.heightForWidth(self.width() - 40)
        spare = high if not failed and high < 2 * self.enroll_text.fontMetrics().height() else 0      # 指示が1行の間も、2行の分を空けておく
        self.room = max(self.room, self.enroll_words.layout().totalHeightForWidth(self.width()) + spare + self.enroll_foot.sizeHint().height())
        self.enroll_view.setFixedHeight(max(px(60) if failed else min(72, px(72)), min(px(365), self.height() - self.room)))

    def next_camera(self):
        """登録の途中でも、違うカメラが映っていたら切り替えられるように。"""
        if self.found:
            keys = [k for k, _ in self.found]
            key = keys[(keys.index(self.using) + 1) % len(keys)] if self.using in keys else keys[0]
            self.prefs.camera_name, self.swapped_from = dict(self.found)[key], ""
            self.change("camera", key)
        self.start_enroll()

    def show_steps(self):
        i, said = self.enroll.step, self.enroll.said or ""
        self.enroll_view.toward = next((side for word, side in (("左へ", "left"), ("右へ", "right"), ("下へ", "down")) if word + "向けて" in said), "")      # 矢印は、いま出ている文が言う向きだけ
        self.count.setText(f"{i + 1}/4")
        self.count.setAccessibleName(f"{i + 1}/4、4つのうち{i + 1}つ目")

    def cancel_enroll(self):
        kept, self.kept = self.kept, None
        self.halt()
        self.go(self.home if self.owner else self.welcome)
        if self.owner and kept:
            self.begin(kept)
        if self.owner:
            self.gear.setFocus()                         # 続けて押しても、見張りは止まらず、始まらず、周りの映像も出ない

    def forget(self):
        if self.ask("登録した顔を消しますか？", "見張りも止まり、もう一度登録するまで使えません。\n反応の記録は残ります。元には戻せません。"):
            if not self.erase(lambda: Owner.wipe(SAVE)):       # 消せなかったら、見張りは続ける
                return
            self.halt()
            self.owner, self.loose, self.kept = None, "", None
            self.show_unsaved()
            self.go(self.welcome)

    def forget_old(self):
        if self.ask("前の登録を消しますか？", "元には戻せません。") and self.erase(lambda: Owner.wipe(SAVE)):
            self.again.hide()
            speak(self, "前の登録を消しました")

    def clear_log(self):
        if self.ask("反応と不具合の記録を消しますか？", "元には戻せません。"):
            gone = self.erase(self.log.clear)
            self.left.setVisible(self.log.left())
            self.last = self.whom = None
            self.refresh()
            if gone:
                speak(self, "記録を消しました")

    def erase(self, work):
        try:
            work()
            return True
        except OSError:
            box = QMessageBox(QMessageBox.NoIcon, NAME, "消せませんでした。\nExcelなど、ファイルを開いているソフトを閉じ、\nもう一度押してください。", parent=self)
            box.setWindowModality(Qt.WindowModal)
            box.exec()
            return False

    def ask(self, head, text):
        box = QMessageBox(QMessageBox.NoIcon, NAME, f"{head}\n{text}", parent=self)
        yes, no = box.addButton("消す", QMessageBox.DestructiveRole), box.addButton("やめる", QMessageBox.RejectRole)
        for b in (yes, no):
            b.setAccessibleDescription(head)             # 何を消すかを、ボタンに来た人にも伝える
        box.setDefaultButton(no)
        box.setWindowModality(Qt.WindowModal)            # 開いている間も、もやのボタンは押せるように
        box.exec()
        return box.clickedButton() is yes

    # ---- カメラから届く ----
    def on_frame(self, run, now, faces, image, size):
        try:
            if run == self.camera.run_id and self.camera.running:
                if len(size) > 4 and size[4] and not self.rest:      # 休みの間の、顔を調べていないコマ
                    self.heard = time.monotonic()
                    return
                if self.reconnect and not self.proven(len(size) < 4 or size[3], len(size) > 2 and size[2] == "dark"):
                    return
                if self.reconnect and self.mist.shown and not self.mist.test:       # 途切れる前からのもや。見ている人がいるかを確かめ終わるまで残す
                    self.judge.mist, self.judge.last_stare = True, now + self.prefs.hold
                    self.doubt = now + 10
                back = self.reconnect or not self.ready          # 始まったときも、すぐ表示に出す
                self.ready, self.reconnect, self.loading, self.woke, self.heard = True, False, False, False, time.monotonic()
                self.began, self.used = self.began or self.heard, True
                self.true_camera()
                if self.heard - self.began > STEADY:
                    self.tries = 0
                if len(size) > 2 and size[2] == "dark":  # 真っ暗は、途切れとは別に数える
                    self.before = now
                elif len(size) < 4 or size[3]:             # 新しい絵が来たときだけ数える。同じ絵が続く間は、見えていない
                    self.time_gap(now)
                self.take_enroll(faces, image, size) if self.enroll else self.take_watch(now, faces, image, size)
                green = self.shown_state and {"on": True, "check": False}.get(self.shown_state[0])
                if back or green is not None and not self.enroll and green != self.firm(time.monotonic()):      # つながったことや、見張れなくなったことを、すぐ表示に出す
                    self.refresh()
        except Exception:                                # 動いていないのに「見張り中」と出し続けない
            keep_error(*sys.exc_info())
            t = time.monotonic()                         # 続けてでなくても、短い間に何度も起きたら止める
            self.errors = [e for e in self.errors if t - e < STEADY] + [t]
            if len(self.errors) >= 10:
                self.enroll_failed("登録を続けられません", AGAIN) if self.enroll else self.stopped(BROKEN if self.began else UNBORN)
        finally:
            finish(faces, True)
            if run == self.camera.run_id:
                self.camera.taken.set()

    def time_gap(self, now):
        """映像がどれだけ途切れているかを数え、見張れていないときを見つける。"""
        gap = now - self.before if self.before and not self.rest else 0
        self.before = now
        if gap > 30:                                     # スリープなど。数え直す
            self.gaps = []
        elif gap:
            limit = max(0.35, min(0.6, self.prefs.hold / 2.5))
            self.pace += min(1.0, gap / 2) * (min(3.0, gap) - self.pace)
            last, self.gap = max(gap, self.gap), min(3.0, gap)
            if gap <= limit:
                self.quick_at = now
            elif self.gaps and self.quick_at > self.gaps[-1][0]:
                self.again_at = now
            if last < limit:                             # 1度引っかかっただけ。もう戻っている
                self.pace = min(self.pace, last)
            self.gaps = [g for g in self.gaps if now - g[0] < 24] + ([(now, gap)] if gap > limit else [])
            often = sum(min(3.0, g) for t, g in self.gaps if now - t < 10) > 3.5      # 合間に数コマ来ても、見張れていない
            big = [g for _, g in self.gaps if g > 0.6]      # 待ちを短くした人は、もっと短い引っかかりも gaps に入る
            long = len(big) > 1 and sum(big) > 3 or len(self.gaps) > 1 and sum(g for _, g in self.gaps) > 8      # 数秒の途切れが、くり返している
            if often or long:
                self.slow_since = min(self.slow_since or now, now - 3.1)
            else:
                self.slow_since = (self.slow_since or now) if self.pace > limit else None

    def proven(self, moved, black):
        """つなぎ直したカメラが、動く映像を続けて送ってきたか。一瞬だけ映って止まるカメラで、見張り中と出さない。"""
        self.heard, self.loading = time.monotonic(), False
        self.still = None if moved else self.still or self.heard
        if self.still and self.heard - self.still > 8:       # 絵が動かないまま。開き直せば直ることがある
            self.still = None
            self.on_fail(self.camera.run_id, BUSY)
            if black:
                self.trouble = "カメラが真っ暗です。レンズのふたを開けてください。\n自動でつなぎ直しています"
            return False
        if moved:
            if self.heard - self.fresh > 1:
                self.back = self.heard
            self.fresh = self.heard
        return moved and self.heard - self.back >= min(15, PROVE * max(1, self.tries))

    def pick_dim(self, dark, now, fresh):
        """真っ暗か、映ってはいるがだれか見分けられないか。境目の明るさで文が行き来しないよう、替えるのは3秒続けて替わったとき。"""
        if (dark == "dim") == self.dim:
            self.dim_at = now
        elif fresh or now - self.dim_at >= 3:
            self.dim, self.dim_at = dark == "dim", now

    def take_enroll(self, faces, image, size):
        self.enroll_view.show_frame(image, size)
        e = self.enroll
        if len(size) > 2 and size[2]:
            now = time.monotonic()
            self.pick_dim(size[2], now, now - self.gloom_at > 1)
            self.gloom_at = now
            text = e.trouble(list(GLOOM)[not self.dim])
        else:
            text = e.add(faces)
        if text:                                         # 直し方、ボタン、矢印は、いま出す文に合わせる
            how = GLOOM.get(text, "")
            self.tell(text, how)
            self.enroll_hint.setText(how or "眼鏡で作業するなら、かけたままで。" + ("\n登録の間は、見張りを止めています。終わると" + ("休みに" if self.kept[1] and self.kept[0] > time.monotonic() else "") + "戻ります。" if self.kept else ""))
            self.retry.setVisible(e.stuck())
            self.show_steps()
            self.enroll_view.advance((e.step + e.got / e.EACH) / len(e.STEPS))
            self.fit_enroll()
            return
        self.owner = Owner(self.enroll.features)
        try:
            self.owner.save(SAVE)
            self.loose = ""
            self.show_unsaved()
            self.halt("登録できました")
        except OSError:
            old = Owner.load(SAVE) is not None           # 前の登録が、このPCで読めるか
            self.loose = "登録を保存できていません。終了すると、" + ("前の登録に戻ります。" if old else "登録は消えます。") + "\n空きを作るか読み取り専用を外すと、保存し直します。"
            self.halt(KEPT if old else UNSAVED)
            self.show_unsaved()
        kept, self.kept = self.kept, None
        self.go(self.home)
        if kept:                                         # 登録が替わったので、「まちがい」の相手は初めから
            self.begin(kept[:2] + ([],) + kept[3:])
            self.gear.setFocus()

    def take_watch(self, now, faces, image, size):
        self.settings.wide = size[0]
        dark = len(size) > 2 and size[2]
        self.lit = self.lit or not dark
        self.darks.append((now, bool(dark)))             # 1コマだけ外れても、数え直さない
        while len(self.darks) > 2 and now - self.darks[1][0] > 1.2:
            self.darks.pop(0)
        share = sum(d for _, d in self.darks) / len(self.darks)
        self.blacks = [t for t in self.blacks if now - t[0] < 24]
        if dark == "dark":                               # 明るい映像と行き来するときは、真っ暗だった時間を足して見る
            self.blacks.append((now, min(1.0, now - self.seen_at)))
        self.seen_at = now
        blink = self.blacks and now - self.blacks[-1][0] < 4 and sum(d for _, d in self.blacks) > 8
        near = [t for t in self.blacks if now - t[0] < 5]            # 短い真っ暗が続けて何度も来るときは、待たない
        blink = blink or sum(d for _, d in near) > 2 and any(b[0] - a[0] > 0.5 for a, b in zip(near, near[1:]))
        if now - self.darks[0][0] > 1.2 and share >= 0.8 or blink:
            self.dark_since = self.dark_since or now - 3.1
        elif share < 0.5:
            self.dark_since = None
        if dark:
            self.pick_dim(dark, now, not self.dark_since)
        if self.rest:                                    # 休み中は顔を調べていない
            if image is not None:
                self.view.show_frame(image, size, [])
            return
        for f in faces:
            f.who = self.owner.match(f.feature, f.head_yaw)
        want = self.judge.update(faces, now)
        if any(t.staring for t in self.judge.tracks):
            self.sure, self.doubt = True, 0.0
        elif self.mist.shown and now < self.doubt and any(t.who != "me" and t.seen == now and t.looks and t.looks[-1][1] and not self.judge._skipped(t) for t in self.judge.tracks):
            want = self.judge.mist = True                # こちらを向いている。本物の人かを確かめ終わるまで晴らさない
            self.judge.last_stare = max(self.judge.last_stare, now)
        want = want and now >= self.until
        if want and not self.mist.shown:                 # 開けている間に目をそらした人が残っていても、いま見ている人がいなければかけない
            want = any(t.staring for t in self.judge.tracks)
        mine = next((t for t in self.judge.tracks if t.who == "me" and t.seen == now), None)
        me = mine and mine.face
        self.me_at, self.mine = now if me else self.me_at, mine or (self.mine if self.mine in self.judge.tracks else None)      # 去った人の数値を持ち続けない
        # 手で口元を隠すなどして似方が落ちただけで、途切れずに追えている本人は、4秒(weakness と同じ)まで映っているとみなす
        here = me or self.mine and self.mine.maybe and self.mine.seen == now and self.mine in self.judge.tracks and now - self.me_at <= 4
        if me:                                           # 画面を起こせば映る。行き来しないよう、入る所と出る所を分ける
            self.low_at = (self.low_at or now) if me.y > (0.75 if self.weak == "tilt" else 0.8) * size[1] else None
        if dark:
            self.proof_at = -1e9
        elif here and (len(size) < 4 or size[3]):        # 同じ絵のくり返しは、証拠にしない
            if now - self.proof_at > LAPSE or self.slow_since:
                self.firm_at = now
                if now - self.good_at < min(LAPSE, max(0.35, 2.5 * self.step)) and self.slips and self.slips[-1] >= self.good_at:      # 1コマだけ暗かった。4秒以上あいていれば、くり返しに数えて待ちを延ばすことはしない
                    if now - self.blip >= 4:
                        self.slips.pop()
                    self.blip = now
            else:
                self.step = min(0.3, now - self.good_at)
            self.proof_at = self.good_at = now
            self.lapse.start(int(LAPSE * 1000) + 20)
        self.camera.mine = me and not (mine.jump is not None and abs(mine.yaw) <= 40) and (me.x, me.y, me.w)       # 大きく動いて、別の人かもしれない間は、間引かずに読む
        self.camera.calm = self.judge.calm(now)
        self.camera.wary = self.judge.wary(now)
        if want and (not self.mist.shown or self.mist.test):
            t = next((t for t in self.judge.tracks if t.staring), None)
            again = t and t is self.whom and self.until and now - self.until < 5      # 開けている間も見続けていた人。同じ1回と数える
            self.blame(t, now)
            self.signs.hide()
            self.mist.show(self.areas())                 # 先に隠す。記録の失敗で、もやが遅れないように
            if self.mist.shown and not again:
                self.log.add("反応", self.prefs)
            elif not self.mist.shown:
                self.until = 0.0
                raise RuntimeError("もやを出せません")       # 続くと、見張りを止めて知らせる
            self.refresh()
        elif self.mist.shown and want:     # 動いた人の、いまの場所を覚えておく。「まちがい」で違う場所を無視しないように
            here = [t for t in self.judge.tracks if t.staring and t.seen == now]
            if here:
                self.blame(self.whom if any(t is self.whom for t in here) else here[0], now)
        elif self.mist.shown and not want and not self.mist.test:
            self.mist.hide()
            self.refresh()
        if self.plan.isVisible():
            self.plan.show_people(self.places())
        if image is not None:
            self.view.show_frame(image, size, [self.box(t) for t in self.judge.tracks])

    def kind(self, t):
        """その人をどう見ているか。映像の札と図とで、同じ言葉を使う。"""
        if t.who == "me":
            return "me", "自分"
        if self.judge._skipped(t):
            return "skip", "無視"
        if t.staring:
            return "stare", "見ている"
        if t.looks and t.looks[-1][1]:
            sure = t.live.proof or not self.settings.need_live
            return "look", "こちら向き" if sure and (t.who == "other" or any(q.who == "me" for q in self.judge.tracks)) else "確かめ中"
        return "away", "よそ見"

    def box(self, t):
        kind, word = self.kind(t)
        return t.face.x, t.face.y, t.face.w, {"me": GREEN, "stare": RED, "look": YELLOW}.get(kind, GRAY), word

    def places(self):
        """映っている人の場所と向き。距離は顔の幅からの見積もりで、映像も数値も残さない。"""
        wide, out = self.settings.wide, []
        for t in self.judge.tracks:
            f, (kind, word), part = t.face, self.kind(t), 0.0
            if kind == "stare":
                part = 1.0
            elif kind == "look":
                since = next((b[0] for a, b in zip(reversed(list(t.looks)[:-1]), reversed(t.looks)) if not a[1]), t.looks[0][0])
                part = min(1.0, (t.looks[-1][0] - since) / self.settings.hold)
            out.append((t.no, degrees(atan((f.x - wide / 2) / (0.72 * wide))), 0.72 * wide * 0.145 / max(f.w, 1.0), f.head_yaw or 0.0, kind, word, part))
        return out

    def exposed(self):
        """もやの間も、中身が見えている画面。"""
        hidden = self.hiding()
        names = [f"「{m.name}」" for m in self.mons if m.key not in hidden]
        return "と".join(names[:2]) + ("など" if len(names) > 2 else "") + "は見えたままです" if names else ""

    def tilted(self, now):
        """ノートPCを開きすぎて、自分は下の端に映っているが、後ろの席は映っていないか。高い所に置いた外付けカメラでは調べない。"""
        key, name = self.eye()
        eye = devices.home(self.mons or [], name, self.spot(key, name))
        return bool(self.low_at and now - self.low_at > 4 >= now - self.me_at and eye and eye.inside and not any(x in name.lower() for x in devices.OUTER))

    def firm(self, now):
        """「見張り中」と言えるだけの証拠が、いま続いているか。"""
        self.slips = [t for t in self.slips if now - t < 30]
        need = min(FIRMEST, FIRM * 2 ** max(0, len(self.slips) - 1))
        return now - self.proof_at <= LAPSE and now - self.firm_at >= need and not self.slow_since

    def doubtful(self, now):
        """まだ「見張り中」と言えない間に出す、確かめていること。"""
        if self.darks and self.darks[-1][1]:
            return "映像の明るさを確かめています"
        if self.before and now - self.before > LAPSE:
            return "新しい映像を待っています"
        return "映像の速さを確かめています" if self.slow_since else "自分が映っているかを確かめています" if now - self.proof_at > LAPSE else "映像が続くかを確かめています"

    WEAK = {"tilt": ("後ろが映りにくい角度です", "後ろの席が映っていなければ、画面を起こしてください"),
            "slow": ("見張りが弱まっています", "動きが遅く、見逃しやすいです。ほかのアプリを閉じてください"),
            "lost": ("自分が映っていません", "自分が映る向きにするか、カメラに近づいてください"),
            "skip": ("自分が見つかりません", "自分を無視したのなら、窓の「取り消す」を押してください"),
            "check": ("自分か分かりません", "自分なら、明るくするか、マスクを外してください"),
            "other": ("自分が見つかりません", "映っているのが自分なら、設定で登録し直してください")}

    def weakness(self, now, back=False):
        """見張ってはいるが、見逃しやすいとき。緑のままにしない。すぐ行き来しないよう、遅さは入る所と出る所を分け、文を替えるときと緑へ戻すときは2秒待つ。
        back は、休み、もや、途切れなどから戻った直後。前の見え方を出し続けず、すぐ替える。"""
        was = self.weak == "slow"
        kind = "slow" if (was or not back) and self.pace > (0.21 if was else 0.28) else ""      # 途切れて戻った1コマ目は、途切れた分だけ遅く見える。前から遅かったPCなら、遅いまま
        tracks = [t for t in self.judge.tracks if not self.judge._skipped(t)]
        if not kind and now - max(self.me_at, self.on_at) > 4:
            # 小さすぎて本人かを比べない顔(遠くの人や、顔に見えた物)だけなら、自分は映っていない
            for t in tracks:
                t.near = t.face.w >= (NAMED - 5 if t.near else NAMED)        # 境目で行き来しない
            able = [t for t in tracks if t.near or t.maybe or t.who == "me" or t.who == "other" and t.ids]
            # 揺れる毛布などは、途切れては映り直す。大きくない顔が映ったばかりのうちは、文を替えない
            clear = lambda t: t.face.w >= LARGE or now - t.born >= LASTING
            near = [t for t in able if t.maybe or t.who == "me" or clear(t)]
            if tracks and not near:
                self.small_at = now
            if near:
                kind = "check" if any(t.who == "unsure" for t in near) else "other"
            elif able and self.weak in ("check", "other"):
                kind = self.weak
            else:
                kind = "skip" if any(self.weak == "skip" or clear(t) for t in self.judge.tracks if t not in tracks) else "lost"
        if not kind and self.tilted(now):
            kind = "tilt"
        if kind != self.want:
            self.want, self.want_at = kind, now
        if kind and kind != "slow":                      # 弱まりが済んでも、証拠がそろうまで「見張り中」に戻さない。少し遅いだけなら、見張れてはいる
            self.firm_at = now
        wait = 2 if self.weak or kind == "slow" else 0
        if (self.weak == "check" or self.weak == "lost" and now - self.small_at < 3) and not kind and not any(t.who == "me" and len(t.sure) == 5 and all(t.sure) for t in tracks):
            wait = 10            # ときどき本人に見えるだけ。緑と行き来しない
        if back or now - self.want_at >= wait:
            if bool(kind) != bool(self.weak):
                self.weak_at = now
            self.weak = kind
        hidden, told = not self.isVisible() or self.isMinimized() or not self.isActiveWindow(), self.weak_told.get(self.weak, [])
        if not self.weak and now - self.weak_at > 60:
            self.weak_told = {k: v for k, v in self.weak_told.items() if now - v[-1] < 900}      # 短い離席をくり返しても、知らせ続けない
        if self.weak and self.weak == kind and hidden and now - self.weak_at > 10 and now - max((t[-1] for t in self.weak_told.values()), default=-1e9) > 300 and (not told or len(told) < 2 and now - told[0] > 1800 or told[-1] < self.weak_at < now - 600):      # 窓が見えていないかもしれないとき。同じ理由は、30分後のもう1回まで。前の知らせのあとに始まった弱まりは、10分続いたら別に知らせる
            self.weak_told[self.weak] = told + [now]
            self.tray.showMessage(self.WEAK[self.weak][0], (("小さく映っている人には、反応しないことがあります。席に戻っても続くときは、" if now - self.small_at < 10 else "席を外している間は、このままで大丈夫です。戻っても続くときは、") if self.weak == "lost" else "") + self.WEAK[self.weak][1] + "。" + ("見逃しやすくなっています。続くなら、設定で登録し直してください。" if self.weak == "check" else ""), icon("weak"), 8000)
        return self.WEAK.get(self.weak)

    def scene(self):
        """いま映っている人を、そのまま言葉にする。"""
        others = [t for t in self.judge.tracks if t.who != "me"]
        me = len(others) < len(self.judge.tracks)
        shown = [t for t in others if not self.judge._skipped(t)]
        if shown:
            return f"ほかに{len(shown)}人映っています" if me else f"自分と分からない人が{len(shown)}人映っています"
        if others:
            return "無視した人のほかは、" + ("自分だけです" if me else "だれも映っていません")
        return "映っているのは自分だけです" if me else "だれも映っていません"

    def tell(self, text, how=""):
        """登録の指示。替わったら、読み上げにも伝える。how は、続けて読む直し方。境目で行き来する指示は、1秒続くか5秒たつまで読み直さない。"""
        now = time.monotonic()
        if text != self.enroll_text.text():
            self.enroll_text.setText(text)
            self.ask_at = now
        if text != self.ask_said and (now - self.asks.get(text, -1e9) > 5 or now - self.ask_at > 1):
            self.ask_said, self.asks[text] = text, now
            speak(self, text + (f"。{how}" if how else "").replace("\n", ""))

    def echo(self, mode, head, now):
        """良いほうと悪いほうを行き来している間の、同じ文のくり返しか。10秒続いたら、もう一度読む。
        「見張り中」を読んだあとの悪い知らせは、待たせない。間の「見張り中」を読まなかったときは、同じ悪い知らせを30秒に1回まで読む。"""
        last = self.announced[0] if self.announced else ""
        if mode == "weak" and last in ("on", "check") and now - self.said.get(head, -1e9) >= 10:      # 最後に聞いたのが「見張り中」のままにしない
            return False
        hush = mode in ("on", "weak") and last in ("on", "weak", "check", "warn") and now - self.said.get(head, -1e9) < 60 and now - self.since < 10
        if mode == "check" and last in ("warn", "weak") and now - self.said.get(head, -1e9) < 30:      # 悪い知らせのあとの「確かめています」は、30秒に1回まで。最後に聞いた文は、悪いほうのまま
            hush = True
        self.hushed = self.hushed or hush
        return hush

    def read_out(self):
        """替わった状態を、焦点を動かさずに読み上げへ伝える。"""
        if not self.words:
            return
        (mode, head, text), self.words = self.words, None
        self.announced, self.said[head], self.hushed = (mode, head), time.monotonic(), False
        text = "。".join(text.replace("\n", "").rstrip("。").split("。")[:2])       # 長い直し方は、窓で読める
        who = self
        if mode == "mist" and self.mist.sheets:
            who = self if self.isActiveWindow() else self.mist.sheets[0]       # 窓をしまっていても、見えている窓から出す
            if 1 in self.mist.held and not self.keyed:
                self.keyed = True
                text += "。Ctrl+Alt+Oで、10秒だけ開けます"
        speak(who, f"{head}。{text}" if text else head, mode in ("mist", "alert", "warn"))

    def enroll_failed(self, head, text):
        self.camera.stop()
        self.asks, self.ask_said = {}, ""
        self.tell(head, text)
        self.enroll_view.fail()                          # 映らない面の代わりに、どこを見ればよいかの絵
        self.count.hide()
        self.enroll_hint.setText(text)
        self.fix2.setVisible(text not in (REOPEN, PARTS, TALKS, AGAIN))
        again = text not in (REOPEN, PARTS, TALKS)       # 開き直さないと直らないものは、「終了」だけを目立たせる
        self.retry.setVisible(again)
        self.shut.setObjectName("" if again else "go")   # 「もう一度」と並ぶときは、目立たせない
        self.shut.style().unpolish(self.shut)
        self.shut.style().polish(self.shut)
        self.shut.setVisible(not again or text == AGAIN)
        self.room = 0
        self.fit_enroll()
        (self.retry if again else self.shut).setFocus()

    def on_fail(self, run, text):
        if run != self.camera.run_id or not self.camera.running:
            return
        if self.enroll:
            head = {NONE: "カメラがありません", BROKEN: "ソフトの不具合です", STUCK: "カメラが応答しません", PARTS: "部品を読み込めません", FULL: "メモリが足りません", TALKS: "このままでは始められません"}
            if text == NONE and not self.swap.isHidden():              # 仮想カメラだけが見つかっている
                return self.enroll_failed(head[NONE], "カメラをつなぎ、「もう一度」を押してください。\nほかのカメラを使うなら、右の「別のカメラにする」を押してください。")
            return self.enroll_failed(head.get(text, "カメラを使えません"), {STUCK: REOPEN, BROKEN: AGAIN, FULL: "ほかのアプリを閉じてから、「もう一度」を押してください。"}.get(text, text))
        if text == BROKEN:
            return self.stopped(text if self.began else UNBORN)
        if text != TALKS and (self.ready or self.woke or self.reconnect or self.hopeful and text != PARTS):                 # スリープのあとや、線のゆるみ。自分でつなぎ直す
            now, first, seen, parts = time.monotonic(), not self.reconnect, self.ready or self.woke, text in (PARTS, FULL)
            self.camera.stop()
            # 先に、つなぎ直す約束をする。片付けや知らせが失敗しても、黙って止まらないように
            self.reconnect, self.ready, self.woke, self.dark_since, self.lit = True, False, False, None, False
            self.tries += 1
            self.parts = parts                           # カメラでなく、部品を読めない
            self.trouble = STUCK if text == STUCK else "いまは見張れません。部品を読み込めないので、自動でやり直します。\nほかのアプリを閉じて、メモリを空けてください。\n直らなければ、ZIPからフォルダごと取り出し直してください" if parts else "いまは見張れません。自動でつなぎ直します。\n続くときは、カメラを使うほかのアプリを閉じてください。\nカメラのふたやボタン、外付けなら線も確かめてください"
            self.stuck = self.stuck + 1 if text == STUCK else 0
            self.again_soon()
            self.camera.calm, self.camera.wary = [], []
            self.judge.drop()
            self.mine = None
            self.judge.mist = False      # 途切れた間、周りの人の数値を持たない
            if first and self.sure:                      # つながるたびに延ばさない。見ている人を確かめたときだけ
                self.fog_until, self.sure = now + 15, False
            if not self.mist.shown or self.mist.test or now >= self.fog_until:      # 見られている最中なら、つなぎ直すまで残す
                self.mist.hide()
            self.view.clear()                            # 最後の1コマを出し続けない
            if first:
                self.cut_at, self.cut_told = now, now - self.told_cut > 60      # すぐ前に知らせたばかりなら、10秒待ってから
                if self.cut_told:
                    self.told_cut = now
                    self.tray.showMessage("部品を読み込めません" if parts else "カメラが途切れました" if seen else "カメラを開けません", "やり直しています。その間は見張れません。" if parts else "つなぎ直しています。その間は見張れません。", icon("warn"), 8000)
            if self.stuck == 2:
                self.tray.showMessage("カメラが応答しません", "見張れていません。窓を開き、「終了」を押して、うしろもやを開き直してください。", icon("warn"), 8000)
            if self.tries == TRIES:
                self.tray.showMessage("部品をまだ読み込めません" if parts else "カメラがまだつながりません", "見張れていません。ほかのアプリを閉じてください。読み込めれば、自動で見張りに戻ります。" if parts else "見張れていません。つながれば、自動で見張りに戻ります。", icon("warn"), 8000)
            self.refresh()
            return
        self.stopped(text)

    def stopped(self, text):
        try:
            self.halt(text)
        except Exception:                                # 片付けの途中で失敗しても、止まったことは必ず知らせる
            keep_error(*sys.exc_info())
        self.tray.showMessage("見張りが止まりました" if self.began else "見張りを始められません", text, icon("off"), 8000)     # 気づかないまま無防備になるのを防ぐ

    def again_soon(self):
        QTimer.singleShot(3000 if self.tries <= TRIES else 30000, self.try_again)

    def try_again(self):
        if self.reconnect and not self.camera.running:
            before = self.last_cam = self.using or self.last_cam
            try:
                self.launch()
            finally:
                if not self.camera.running:              # 始められなかった。あきらめずに、また試す
                    self.tries += 1
                    self.again_soon()
            if self.using and before and self.using != before:
                self.other_camera(before)

    def other_camera(self, before):
        """カメラが替わった。知らせは、映像が届いて見張りに戻ってから出す。開けないうちに「つながった」と言わない。"""
        self.swapped_from = self.swapped_from or before
        self.judge.moved_camera()
        self.last = self.whom = None
        self.show_cameras()
        if self.enroll:
            self.tell_camera()

    def tell_camera(self):
        before, self.swapped_from = self.swapped_from, ""
        was, name = self.names.get(before), self.names.get(self.using, "")
        same = was and was == name and was not in self.prefs.pairs      # 名前が同じで、同じ名前が2台なければ、差し口を替えただけ
        if before != self.using:
            self.tray.showMessage("別のカメラに替わりました" if self.enroll else "カメラがつながりました" if same else "別のカメラで見張ります", f"カメラ: {name}" if name else "", icon("warn"), 8000)

    def true_camera(self):
        """選んだカメラと、実際に開いたカメラが違えば、開いたほうに合わせて知らせる。"""
        real = self.camera.real
        if real and real[0] == self.camera.run_id and real[1] != self.using:
            before, self.using = self.using, real[1]
            self.names[real[1]] = real[2]
            self.apply()
            if before:
                self.other_camera(before)

    # ---- 表示 ----
    def refresh(self):
        """窓とアイコンを、いまの状態に合わせる。合わせられないときに、古い「見張り中」を残さない。"""
        try:
            self._refresh()
            self.stale = False
        except Exception:
            keep_error(*sys.exc_info())
            head, text = "表示を更新できません", "見張りが止まっていることがあります。\n「終了」を押して、うしろもやを開き直してください"
            first, self.stale = not self.stale, True
            self.shown_state = ("alert", head)
            self.state.setText(head)
            self.detail.setText(" ")
            self.detail.hide()
            self.help.setText(text)
            self.help.show()
            self.tray.setIcon(icon("alert"))
            self.tray.setToolTip(f"{NAME}: {head}")
            if first:
                self.words = "alert", head, text
                self.read_out()
                self.tray.showMessage(head, text.replace("\n", ""), icon("alert"), 8000)

    def _refresh(self):
        now = time.monotonic()
        if self.eye() != self.eye_shown:                 # 始める、止める、つなぎ直すで、使うカメラが替わった
            self.show_cameras()
        if now - self.ticked > 3:                        # スリープから戻ったところ。映像が届くのを待ち直す
            self.heard = now
        self.ticked = now
        if self.camera.running and now - self.heard > (LOADING if self.loading or self.camera.making else SILENT if self.ready or self.woke else SLOW_START):
            self.heard = now
            return self.on_fail(self.camera.run_id, BUSY)
        if self.reconnect and not self.cut_told and now - self.cut_at > 10:
            self.cut_told, self.told_cut = True, now
            self.tray.showMessage("部品を読み込めません" if self.parts else "カメラが途切れました", "やり直しています。その間は見張れません。" if self.parts else "つなぎ直しています。その間は見張れません。", icon("warn"), 8000)
        if self.bare and self.watching:                  # 窓を閉じていても気づけるように
            names, self.bare = list(self.bare.values()), {}
            self.tray.showMessage("もやがかからない画面があります", "".join(f"「{n}」" for n in names[:2]) + "にはかかりません。かけるなら、窓を開いて画面の絵を押してください。", icon("weak"), 8000)
        if self.reconnect and self.mist.shown and not self.mist.test and now >= self.fog_until:
            self.mist.hide()
        if (self.unkept or self.loose or Prefs.locked) and now - self.saved_at > 5:
            self.save_again()
        if self.last and not self.mist.shown and now - self.last_at > 60:       # 晴れて1分。相手の数値も、ここで捨てる
            self.last = self.whom = None
        left = self.until - now
        if left <= 0 and self.rest:
            self.wake()
        self.camera.idle = self.rest
        on = self.watching
        bare = not on and self.found is not None and devices.choose(self.found, self.prefs.camera) is None
        if self.lacked and not bare and self.message == NONE:       # 足りなかったカメラがつながった
            self.message = JOINED
        if self.waiting and not bare and not on:
            QTimer.singleShot(0, lambda: self.waiting and self.owner and not self.watching and self.begin(self.kept))
        self.lacked = bare
        if self.kept and not self.waiting:               # 登録し直しの途中で、席を立ったり窓をしまったりした
            back = "休み" if self.kept[1] and self.kept[0] > now else "見張り"
            if now - self.enroll_at > 300:
                text, sign = self.leave_enroll()
                self.tray.showMessage("登録をやめました", "5分たちました。" + text, icon(sign), 8000)
                return
            if now - self.enroll_at > 60 and not self.enroll_told:
                self.enroll_told = True
                self.tray.showMessage("登録の途中です", f"見張りは止まっています。登録を終えるか、「やめる」を押すと、{back}に戻ります。", icon("warn"), 8000)
        if bare and not self.hopeless():                 # ほかの知らせは残しておき、カメラがつながったら出す
            view = ("alert", "カメラがありません", NONE + ("\nつながると、見張りを始めます" if self.waiting else "" if self.found else "\nつながると、始められます") + ("\n設定で、ほかのカメラを選ぶこともできます" if self.found else ""))
        elif not on:
            done = self.message in ("登録できました", JOINED)
            view = ("off", self.message, "見張りを始められます") if done else ("alert", "登録を保存できません", self.message) if self.message in (UNSAVED, KEPT) else ("alert", "前回は急に止まりました", FELL + ("。\n設定も初めに戻しました。かける画面を確かめてください" if self.prefs.broken else "")) if self.message == FELL else ("alert", "設定を戻しました", RESET) if self.message == RESET else ("alert", "前の設定をまだ読めません", LATER) if self.message == LATER else ("alert", "カメラが応答しません", "「終了」を押して、うしろもやを開き直してください") if self.message == STUCK else ("alert", "見張りが止まりました" if self.began else "見張りを始められません", self.message.replace("閉じてから、もう一度始めてください。", "閉じてから、\n「見張りを始める」を押してください。").replace("閉じ、接続を確かめてください。", "閉じ、\n「見張りを始める」を押してください。")) if self.message else ("off", "止まっています", "")
        elif self.reconnect:
            view = ("alert", "カメラが応答しません", "いまは見張れません。「終了」を押して、うしろもやを開き直してください") if self.trouble == STUCK else ("warn", "部品を読み直しています" if self.parts else "つなぎ直しています", self.trouble)
        elif not self.ready:
            view = ("load", "準備中", "見張りに戻っています" if self.woke else "カメラを開いています" if not self.loading else "部品を読み込んでいます" + ("。初めは時間がかかることがあります" if now - self.heard > 5 else ""))
        elif self.mist.shown and not self.mist.test:
            view = ("mist", "見られています", self.exposed() or self.scene())
        elif left > 0:
            view = ("rest", "休み中" if self.rest else "もやを開けています", f"あと{int(left // 60) + (left % 60 > 1)}分" if left > 60 else f"あと{max(1, round(left))}秒")
            if self.rest:
                view = (*view[:2], view[2] + "。カメラは開いたままです。\n会議などで使うときは「止める」を押してください")
        elif self.dark_since and now - self.dark_since > 1.5:
            view = ("warn", "暗くて見分けられません", "いまは見張れません。部屋を明るくしてください") if self.dim else ("warn", "カメラが真っ暗です", "いまは見張れません。レンズのふたを開けるか、部屋を明るくしてください" + ("。\nほかのカメラは、設定で選べます" if len(self.found or []) > 1 else ""))
            if not self.dark_told and now - self.dark_since > 3 and now - self.dark_at > 60:       # 明るさが行き来する所で、何度も知らせない
                self.dark_told, self.dark_at = True, now
                self.tray.showMessage(view[1], view[2].replace("いまは見張れません", "見張れていません") + "。", icon("warn"), 8000)
        elif self.darks and not self.lit:                # 真っ暗なまま始まった。確かめる間も「見張り中」とは言わない
            view = ("load", "準備中", "映像の明るさを確かめています")
        elif self.before and now - self.before > (5 if self.rough else 1.5):    # いま、新しい絵が来ていない
            self.rough = False
            view = ("warn", "映像が途切れています", "いまは見張れません")
        elif self.slow_since and now - self.slow_since > 3 or self.rough and any(g > 0.6 and now - t < 22 for t, g in self.gaps):      # 途切れがちなときは、22秒続けて映るまで文を替えない
            self.rough = now - self.again_at < 24 and now - self.quick_at < 8 or self.pace <= max(0.35, min(0.6, self.prefs.hold / 2.5))      # 遅いのではなく、ときどき止まる
            halted = self.before and now - self.before > 1.5
            view = ("warn", "映像が途切れがちです", ("いまは見張れません。" if halted else "見張れていない時間があります。") + "\nほかのアプリを閉じるか、カメラをつなぎ直してください") if self.rough else ("warn", "遅すぎて見張れません", "いまは見張れません。ほかのアプリを閉じてください。\n外付けのカメラなら、つなぎ直してください")
            if not self.slow_told and now - self.slow_at > 60:
                self.slow_told, self.slow_at = True, now
                self.tray.showMessage(view[1], view[2] + "。", icon("warn"), 8000)
        else:
            self.rough = False
            weak = self.weakness(now, not self.shown_state or self.shown_state[0] not in ("on", "weak", "check"))
            view = ("weak", *weak) if weak else ("on", "見張り中", self.scene()) if self.firm(now) else ("check", "確かめています", self.doubtful(now))
            self.dark_told = False
            self.slow_told = self.slow_told and (self.pace > 0.25 or bool(self.gaps))
        if self.enroll and self.camera.running and not self.ready:       # 登録の画面でも、待っている理由を出す
            slow = self.loading and now - self.heard > 5
            self.enroll_hint.setText("初めは時間がかかることがあります。そのままお待ちください。" if slow else "部品を読み込んでいます。" if self.loading else "カメラを開いています。")
        wait = "見張りに戻っています" if self.woke else "部品を読み込んでいます" if self.loading else "カメラを開いています"
        if self.camera.running and not self.ready and self.enroll_view.image is None and not self.enroll_view.failed and self.enroll_view.note != wait:
            self.enroll_view.put(wait)
        mode, head, text = view
        long = "\n" in text or mode in ("alert", "warn")       # 直し方は絵の下へ。見出しと絵の位置を動かさない
        self.state.setText(head)
        self.detail.setText(" " if long else text or " ")
        self.detail.setVisible(bool(self.detail.text().strip()))         # 場所は空いたまま
        self.help.setText(text if long else "")
        self.help.setVisible(long and bool(text))
        self.fix.setVisible(bare or BUSY in (self.message, self.trouble) or self.reconnect and self.trouble != STUCK and not self.parts)
        self.map.set_fog(self.mist.shown)
        self.advise(mode)
        if (mode, head) != getattr(self, "shown_state", None):
            self.since = now
            if mode == "mist" and self.shown_state:      # 見られるたびに、必ず読む
                self.announced = None
            if mode == "check":
                self.check_at = now
                if self.shown_state and self.shown_state[0] == "on":
                    self.slips.append(now)
            self.shown_state = (mode, head)
            before, self.tone = self.tone, {"on": C.GREEN, "mist": C.RED, "alert": C.YELLOW, "warn": C.YELLOW, "weak": C.YELLOW}.get(mode, C.GRAY)
            self.fade = QColor(before or self.tone), QColor(self.tone)
            glide(self, 1 if before == C.GREEN and mode != "mist" else 0, 1, self._tint, 160)       # 緑は、薄れるのを待たずに消す
            self.tray.setIcon(icon(mode))
            self.tray.setToolTip(f"{NAME}: {head}")
        self.words = None
        if self.enroll:                                  # 登録の間は、登録の指示だけを読む
            self.announced = None
        elif ((mode, head) != self.announced or self.hushed and mode in ("warn", "alert") and now - self.said.get(head, -1e9) >= 30) and (mode != "check" or now - self.check_at > 3) and not self.echo(mode, head, now):       # 短い「確かめています」は、読み上げない
            self.words = mode, head, text
            self.read_out() if mode == "mist" else QTimer.singleShot(0, self.read_out)       # カメラを替えるときなど、一瞬だけ通る「止まっています」は読まない
        if mode not in ("on", "weak", "mist", "check"):           # 見張りに戻ってから数え始める
            self.on_at = now
        elif self.swapped_from:
            self.tell_camera()
        self.map.set_live(on)
        wide = self.pane.width() if self.isVisible() else self.width()
        need = max((q.right() for q in self.map.rects(wide)), default=0) + 24
        side = wide - need >= px(170) and (self.height() < px(510) or self.width() > px(640))         # 高さがあるときは、絵の下に置く
        self.pair.setDirection(QBoxLayout.LeftToRight if side else QBoxLayout.TopToBottom)
        self.map.setFixedWidth(int(need) if side else wide)
        self.plan.setMaximumWidth(px(320) if side else 16777215)         # 広い窓でも、絵のすぐ右に置く
        self.map.setFixedHeight(int(max((q.bottom() for q in self.map.rects(wide)), default=self.map.TALL)) + 10)
        live = on and not long and self.view.isHidden() and self.height() >= px(380 if side else 510 if len(self.mons or []) == 1 else 560)
        self.plan.setFixedHeight(px(142) if side else max(px(94), px(142) - max(0, px(560) - self.height())))      # 低い窓では図を低くして、送り棒を出さない
        if live != self.plan.isVisibleTo(self):
            self.plan.setVisible(live)
            self.plan.show_people(self.places() if live else [])
        elif not live and self.plan.people:              # 設定を開いたまま止めたり休んだりしたとき
            self.plan.show_people([])
        tools = not live and not (long and self.height() < px(560)) and self.view.isHidden()       # 低い窓で直し方を出すときは、そちらを先に
        for w in (self.which, self.name_them):           # 始める前の準備の道具。見張っている間は、図に場所をゆずる
            w.setVisible(tools and len(self.mons or []) > 1)
        for w in (self.trying, self.trial):
            w.setVisible(tools)
        self.see.setEnabled(on or not self.view.isHidden())         # 映る物がないときは押せない
        self.view.setFixedHeight(max(px(200), self.map.height() + self.pair.spacing() + self.plan.height() + (max(px(22), self.tip.heightForWidth(self.width())) + 4 if self.tipped else 0)) if on and not side else px(248) if on else px(72))     # 絵と図を足した高さ。下のボタンを動かさない
        self.limits.setVisible(mode == "off" and self.view.isHidden())
        text = "終了" if self.hopeless() else "止める" if on else "待つのをやめる" if self.waiting else "見張りを始める"
        if text != self.main.text():
            self.settle()
        self.main.setText(text)
        plain = on and not self.hopeless()
        if self.main.objectName() != ("" if plain else "go"):
            self.main.setObjectName("" if plain else "go")
            self.main.style().unpolish(self.main)
            self.main.style().polish(self.main)
        self.main.setEnabled(not bare or self.waiting or self.hopeless())                   # カメラがない間は、押しても始まらない
        self.tray_toggle.setEnabled(not bare or self.waiting)
        rest = "見張りに戻る" if self.rest else "10分休む"
        able = on and (self.rest or self.ready and not self.reconnect)      # 見張れていない間は、休むも出さない
        self.rest_button.setVisible(able)
        self.rest_button.setText(rest)
        n, last = self.log.today()
        self.today.setText("今日のもや 記録を読めません" if n is None else f"今日のもや {n}回" + (f"(最後 {last})" if n and last else ""))
        self.wrong_button.setVisible(bool(self.last))
        skip = len(self.judge.ignored) if on else 0
        self.skip_text.setText(f"無視している人や場所 {skip}つ")
        for w in (self.skip_text, self.undo):
            w.setVisible(bool(skip))
        self.tray_toggle.setText("止める" if on else "待つのをやめる" if self.waiting else "見張りを始める")
        self.tray_rest.setEnabled(able)
        self.tray_rest.setText(rest)
        for b in (self.name_them, self.trial):           # もやの間は、押しても何も起きない
            b.setEnabled(not self.mist.shown)
        if self.view.image is None:
            lost = bare or self.reconnect or self.hopeless()
            self.view.put("映像がありません" if lost else wait if on else "見張りを始めると映ります")

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape and self.pages.currentWidget() is self.options:
            self.go(self.home)
        elif e.key() in MOVES:
            for area in self.pages.currentWidget().findChildren(QScrollArea):
                bar = area.verticalScrollBar()
                bar.setValue(bar.value() + int(MOVES[e.key()] * area.viewport().height()))
        else:
            super().keyPressEvent(e)

    def focusNextPrevChild(self, ahead):
        """Tabで移った先が隠れていたら、見える所まで送る。押したボタンが消えたときは、続けて押しても見張りが止まらない所へ移す。"""
        old = self.focusWidget()
        lost = old and old is not self and not (old.isVisibleTo(self) and old.isEnabled())
        done, now = super().focusNextPrevChild(ahead), self.focusWidget()
        safe = lost and {self.home: (self.gear,), self.enrolling: (self,), self.options: (self.home_button,), self.welcome: (self,)}.get(self.pages.currentWidget(), ())
        safe = next((b for b in safe or () if b is not old and b.isVisibleTo(self) and b.isEnabled()), None)
        if safe:
            safe.setFocus()
            now = safe
        area = now and now.parentWidget()
        while area and not isinstance(area, QScrollArea):
            area = area.parentWidget()
        if area:
            area.ensureWidgetVisible(now)
        return done

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if hasattr(self, "clock"):
            self.room = 0
            self.fit_enroll()
            if self.found is not None and e.oldSize().width() != e.size().width():
                self.show_cameras()                      # 長いカメラ名を、新しい幅で略し直す
            self.refresh()

    def leave_enroll(self):
        """登録をやめて前の見張りに戻る。実際にどうなったかを、知らせる文と印で返す。"""
        failed = self.enroll_view.failed
        self.cancel_enroll()
        if self.waiting:
            return "カメラがつながると、見張りに戻ります。", "warn"
        if failed or self.reconnect:
            return "カメラを使えず、まだ見張れていません。つなぎ直しています。", "warn"
        return ("休みに戻ります。時間が来ると、見張りに戻ります。", "off") if self.rest else ("見張りに戻ります。", "load")

    def closeEvent(self, e):
        leaving = self.ending and ctypes.windll.user32.GetSystemMetrics(0x2000)      # Windowsが本当に終わる途中か。取り消されたあとなら0
        if self.kept and not self.waiting and not leaving and QSystemTrayIcon.isSystemTrayAvailable():
            e.ignore()                                   # 見張り中に登録し直していた。登録をやめて、見張りに戻る
            text, sign = self.leave_enroll()
            self.hide()
            return self.tray.showMessage("登録をやめました", text + "画面右下の「^」の中のアイコンを押すと、窓が出ます。", icon(sign), 8000)
        if (self.watching or self.waiting) and not leaving and QSystemTrayIcon.isSystemTrayAvailable():
            e.ignore()
            self.hide()
            mode, head = self.shown_state                # 窓に出していた状態と、同じことを知らせる
            where = "画面右下の「^」の中のアイコンを押すと、窓が出ます。"
            if self.hopeless():
                return self.tray.showMessage("見張れていません", "カメラが応答しません。画面右下の「^」の中のアイコンから窓を出し、「終了」を押して、うしろもやを開き直してください。", icon("alert"), 8000)
            if mode == "rest":
                return self.tray.showMessage(head, "時間が来ると、見張りに戻ります。" + where, icon("off"), 8000)
            if mode == "weak":
                return self.tray.showMessage(head, self.detail.text() + "。" + where, icon("warn"), 8000)
            if mode == "check":
                return self.tray.showMessage(head, self.detail.text() + "。" + where, icon(mode), 8000)
            if mode not in ("on", "mist"):
                return self.tray.showMessage("いまは見張れていません", f"{head}。{where}", icon("warn"), 8000)
            if self.prefs.told_tray:
                return
            self.prefs.told_tray = True
            self.keep()
            self.tray.showMessage("まだ見張っています", "終わるときは、設定のいちばん下の「終了」を押してください。画面右下の「^」の中のアイコンを押すと、窓が出ます。", icon("on"), 8000)
        else:
            self.quit()

    def quit(self):
        if self.unkept or self.loose:
            self.save_again()
        self.log.flush()
        self.halt()
        self.tray.hide()
        for t in self.camera.works:
            t.join(3)
        QApplication.quit()


def check():
    """別のPCで動くかを確かめ、結果を書き出す。カメラは開かない。名前や顔などの個人の情報は書かない。"""
    import platform
    import numpy as np
    out = [f"{NAME} {VERSION} 動作確認", f"Windows {platform.version()} / {platform.machine()}"]
    try:
        out += [f"モニター: {len(devices.monitors())}台", f"カメラ: {len(devices.cameras() or [])}台"]
        from vision import Reader
        start = time.monotonic()
        reader = Reader()
        reader.read(np.zeros((1080, 1920, 3), np.uint8))
        out += [f"顔を見つける部品: 動きました({time.monotonic() - start:.1f}秒)", "部品の通信: 止めました"]
        reader.namer.setInput(np.zeros((1, 3, 112, 112), np.float32))
        fine = reader.namer.forward().size == 512
        out += [f"本人を見分ける部品: {'動きました' if fine else '結果が違います'}", "結果: " + ("OK" if fine else "動きませんでした(本人を見分ける部品の結果が違います)")]
    except Exception as e:
        out += [hide_name(f"結果: 動きませんでした({type(e).__name__}: {e})")]
    try:
        (DATA / "..").resolve().joinpath("動作確認.txt").write_text("\n".join(out), "utf-8")
    except OSError:                                      # 書けない場所に置いてある。結果は、窓で見せる
        if (DATA / "..").resolve().joinpath("動作確認.txt").exists():
            out += ["", "このあと開くメモは、前に確かめたときの古い結果です。"]
        ctypes.windll.user32.MessageBoxW(None, "\n".join(out) + "\n\nこの場所には、結果のファイルを書けませんでした。\nフォルダごと、書き込める場所へ移してください。", NAME, 0)


def synced():
    """OneDriveが同期しているフォルダの中か。"""
    here = str(DATA.resolve()).lower()
    roots = {os.environ.get(k, "") for k in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial")}
    return any(r and here.startswith(r.lower().rstrip("\\") + "\\") for r in roots)


def fell_words(w):
    """急に止まったあとの知らせ。登録がないときは、まだ押せないボタンを案内しない。"""
    return FELL + "。" + ("" if w.prefs.autostart or not w.owner else "続けるときは「見張りを始める」を押してください。")


def hide_name(text):
    """人に見せるかもしれない文から、利用者の名前が入る場所を消す。"""
    gap = r"[\\/]+"                                      # 区切りは、\ と、2つ重ねた物と、/ がある
    home = str(Path.home()).rstrip("\\/")
    homes = [gap.join(map(re.escape, re.split(gap, h))) for h in (home, home.encode("ascii", "backslashreplace").decode())]
    # 急に止まったときの記録では、日本語の名前が \\u592a の形になる。短い形(ABCDE~1)の名前もある
    homes.append(r"(?:(?<![a-z])[a-z]:|(?<!:)[\\/]{2}[^\\/\s]+(?:[\\/]+[^\\/:*?\"<>|\r\n]+){0,8}?)" + gap + "(?:users|documents and settings)" + gap + r"(?:\\+u[0-9a-f]{4}|\\+U[0-9a-f]{8}|\\+x[0-9a-f]{2}|(?<=[\\/])'|'(?=[\w(~.-]|\\+u[0-9a-f]{4})|[^\\/:*?\"<>|\r\n'。])+")
    return re.sub("|".join(homes), "(利用者)", text, flags=re.IGNORECASE)


def writable():
    try:
        DATA.mkdir(exist_ok=True)
        probe = DATA / "書き込みの確認"
        probe.write_bytes(b"")
        probe.unlink()
        return True
    except OSError:
        return False


def keep_error(kind, value, trace):
    """不具合の中身をこのPCに残す。送信はしない。"""
    keep_note(f"{NAME} {VERSION}\n", "".join(traceback.format_exception(kind, value, trace)))


def keep_note(head, body):
    try:
        text = head + hide_name(body)[-4000:]            # 名前を消してから切る。先に切ると、途中で切れた道の名前が残る
        path = DATA / "不具合.txt"
        if not path.exists() or path.read_text("utf-8", "replace") != text:
            path.write_text(text, "utf-8")
    except OSError:
        pass


CALL = ctypes.windll.user32.RegisterWindowMessageW("ushiromoya.open")      # 2回目に開かれたとき、動いているほうへ送る合図


class Called(QAbstractNativeEventFilter):
    def __init__(self, act):
        super().__init__()
        self.act, self.last = act, -1e9

    def nativeEventFilter(self, kind, message):
        if kind == b"windows_generic_MSG" and ctypes.wintypes.MSG.from_address(int(message)).message == CALL:
            if time.monotonic() - self.last > 1:         # 窓の数だけ届くので、1回だけ受ける
                self.last = time.monotonic()
                QTimer.singleShot(0, self.act)
        return False, 0


class Running:
    """動いている間だけ置く印。次に開いたとき残っていたら、前回は急に止まっている。中には、落ちた所が書かれる。"""
    def __init__(self):
        self.path = DATA / "動作中.txt"
        self.fell = self.path.exists()
        if self.fell:
            where = self.path.read_text("utf-8", "replace")
            keep_note(f"{NAME} {VERSION}\n前回は急に止まりました\n", where)
        self.open()

    def open(self):
        self.file = open(self.path, "w", encoding="utf-8")
        faulthandler.enable(self.file)

    def done(self):
        if self.file:
            faulthandler.disable()
            self.file.close()
            self.file = None
            self.path.unlink(missing_ok=True)


def main():
    ctypes.windll.kernel32.SetErrorMode(ctypes.windll.kernel32.GetErrorMode() | 3)       # 急に止まったとき、Windowsの報告に、メモリの中身(顔の数値)を渡さない
    ctypes.windll.kernel32.WerSetFlags(1)
    app = QApplication(sys.argv)
    app.setApplicationName(NAME)
    app.setWindowIcon(icon("on"))
    if "--check" in sys.argv:
        return check()
    app.setQuitOnLastWindowClosed(False)
    if not writable():
        QMessageBox.information(None, NAME, "この場所には設定を保存できません。\nフォルダごと、書き込める場所(C:\\Users の下の、自分の名前のフォルダなど)へ\n移してから開いてください。")
        return
    sys.excepthook = keep_error
    lock = QLockFile(QDir.tempPath() + "/ushiromoya.lock")
    if not lock.tryLock(100) and lock.error() == QLockFile.LockFailedError:       # 印を置けないだけのPCでは、そのまま開く
        ctypes.windll.user32.AllowSetForegroundWindow((lock.getLockInfo() or [0])[0])      # 動いているうしろもやだけに、前へ出てよいと伝える
        ctypes.windll.user32.PostMessageW(ctypes.c_void_p(0xFFFF), CALL, 0, 0)
        return
    try:
        w = Window()
    except Exception:
        keep_error(*sys.exc_info())
        QMessageBox.warning(None, NAME, "開けませんでした。\nZIPからフォルダごと取り出し直してください。\n直らなければ、フォルダの「動作確認.bat」を開き、\n出た結果をBOOTHのメッセージで送ってください。\n理由は app\\data の「不具合.txt」にも残しました。")
        return
    try:
        mark = Running()
        app.aboutToQuit.connect(mark.done)
        if mark.fell:
            if w.owner:
                w.message = FELL
            say = lambda: w.tray.showMessage("前回は急に止まりました", fell_words(w), icon("warn"), 8000)
            QTimer.singleShot(9000 if w.prefs.broken else 0, say)          # 設定の知らせと重ねない
    except OSError:
        mark = None

    def ending(_):                                       # Windowsの終了やログオフ。急に止まったことにはしない
        w.ending = True
        w.log.flush()                                    # Excelで開いていて書けなかった記録
        if mark:
            mark.done()
        QTimer.singleShot(15000, still_here)

    def still_here():                                    # しばらくたっても動いていれば、終了は取り消されている
        w.ending = False
        if mark and not mark.file:
            mark.open()
    app.commitDataRequest.connect(ending)
    called = Called(w.open)
    app.installNativeEventFilter(called)
    w.show()
    if w.owner and w.prefs.autostart:
        w.begin((0.0, False, [], bool(mark and mark.fell), w.prefs.broken, ""))
    QTimer.singleShot(300, w.camera.preload)             # 窓が描かれてから
    app.exec()


if __name__ == "__main__":
    main()
