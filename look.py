"""見た目の決まりと部品。角丸の箱や影は使わず、色の面と罫線で分ける。"""
import ctypes
import re
import winreg
from math import atan2, cos, degrees, radians, sin
from pathlib import Path
from types import SimpleNamespace
from PySide6.QtCore import QEasingCurve, QPointF, QRectF, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QAccessible, QAccessibleAnnouncementEvent, QColor, QFont, QFontMetricsF, QGuiApplication, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QCheckBox, QLabel, QPushButton, QScrollArea, QScrollBar, QSlider, QStyle, QStyleOptionSlider, QWidget

INK, SOFT, LINE, PAPER = "#1c2321", "#56605c", "#c9cdc8", "#f6f6f3"
GRAY, GREEN, RED, YELLOW = "#b9bfbc", "#8db8a4", "#f0616d", "#e6c65c"     # 見ていない(停止・休み) / 見張り中 / 見られている / 直す必要がある


def text_scale():
    """Windowsの「テキストのサイズ」(100〜225%)。"""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Accessibility") as key:
            return min(2.25, max(1.0, winreg.QueryValueEx(key, "TextScaleFactor")[0] / 100))
    except (OSError, TypeError):
        return 1.0


def room():
    """文字を大きくしても窓が画面に入る、いちばん大きい倍率。画面の拡大と重ねた人のため。"""
    user = ctypes.windll.user32
    return user.GetSystemMetrics(0) * 96 / max(96, user.GetDpiForSystem())


BIG = max(1.0, min(text_scale(), (room() - 16) / 440))


def px(n):
    return round(n * BIG)


def phrases(text):
    """言葉の途中で折れないように、切ってよい所のほかを、見えない「つなぎ」(U+2060)で留める。長すぎる言葉は留めない。"""
    out = []
    for part in re.split(r"(?<=[、。\n ・])|(?<=[ぁ-ん])(?=[^ぁ-んー、。」)\n ・])|(?<=」)(?=[^ぁ-ん、。)])|(?=「)", text):
        if out and re.match(r"[一-龥]", part) and re.search(r"[^ぁ-ん][いえきぎけげしじせちてべみめりれ]$|もう$|いちばん$", out[-1]):
            out[-1] += part                              # 「取り消す」「見張り中」などは1語
        else:
            out.append(part)
    return "".join("\u2060".join(x) if len(x) <= 14 else x for x in out)


ART = Path(__file__).parent / "art"
FONT = '"BIZ UDPGothic","Yu Gothic UI"'
# 画面の色。Windowsの「ライト/ダーク」と「コントラスト テーマ」に合わせて入れ替える
LIGHT = dict(INK=INK, SOFT=SOFT, LINE=LINE, PAPER=PAPER, GRAY=GRAY, GREEN=GREEN, RED=RED, YELLOW=YELLOW,
             HOVER="#e0e3dd", PRESS="#d3d7d1", TINT="#e9ebe6", BAR="#7e8782", GOHOT="#38423f", PICK=INK, PICKINK=PAPER, KIND="")
DARK = dict(INK="#eff2ef", SOFT="#aeb8b3", LINE="#3b4340", PAPER="#171b1a", GRAY="#353d3a", GREEN="#22523f", RED="#9c2836", YELLOW="#624d0c",
            HOVER="#323a37", PRESS="#414a46", TINT="#262d2a", BAR="#7d8782", GOHOT="#ccd2ce", PICK="#eff2ef", PICKINK="#171b1a", KIND="_dark")
C = SimpleNamespace(**LIGHT, contrast=())


def system(n):
    v = ctypes.windll.user32.GetSysColor(n)
    return QColor(v & 255, v >> 8 & 255, v >> 16 & 255).name()


def contrast():
    """Windowsの「コントラスト テーマ」を使っていれば、その色の組。途中で別のテーマに替えたときも気づけるように。"""
    class High(ctypes.Structure):
        _fields_ = [("size", ctypes.c_uint), ("flags", ctypes.c_uint), ("name", ctypes.c_void_p)]
    h = High(ctypes.sizeof(High))
    on = ctypes.windll.user32.SystemParametersInfoW(0x42, h.size, ctypes.byref(h), 0) and h.flags & 1
    return tuple(system(n) for n in (5, 8, 17, 13, 14)) if on else ()


def dress(dark=None, high=None):
    """いまのWindowsの設定に合う色にする。"""
    dark = QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark if dark is None else dark
    vars(C).update(DARK if dark else LIGHT, contrast=contrast() if high is None else high)
    if C.contrast:                                       # 色はすべて、本人が選んだ物を使う
        back, ink, gray, pick, pickink = contrast() or tuple(system(n) for n in (5, 8, 17, 13, 14))
        vars(C).update(dict.fromkeys(("PAPER", "GRAY", "GREEN", "RED", "YELLOW", "HOVER", "PRESS", "TINT"), back), INK=ink, SOFT=ink, BAR=ink, GOHOT=ink, LINE=gray,
                       PICK=pick, PICKINK=pickink, KIND="_dark" if QColor(back).lightness() < 128 else "")
    return C


def title_bar(widget, color):
    """題名の帯を、下の面と同じ色にする(Windows 11だけ。10では何も起きない)。"""
    if QGuiApplication.platformName() != "windows":
        return
    ref = lambda c: ctypes.c_uint(0xFFFFFFFF if C.contrast else QColor(c).red() | QColor(c).green() << 8 | QColor(c).blue() << 16)      # コントラスト テーマでは標準の色に戻す
    dark = ctypes.c_int(QColor(color).lightness() < 128)
    for what, value in ((20, dark), (35, ref(color)), (36, ref(C.INK))):
        try:
            ctypes.windll.dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(int(widget.winId())), what, ctypes.byref(value), 4)
        except (AttributeError, OSError):
            return


def style():
    return f"""QWidget{{color:{C.INK};font:{px(14)}px {FONT}}}
#window,#page,QScrollArea,QMessageBox{{background:{C.PAPER};border:none}}
#state{{font:700 {px(28)}px {FONT};background:transparent}}
#now{{background:transparent}}
#ask{{font:700 {px(20)}px {FONT}}}
#head{{font:700 {px(14)}px {FONT}}}
#soft{{color:{C.SOFT}}}
#notice{{background:{C.YELLOW};padding:10px 20px}}
QPushButton{{background:{C.PAPER};border:1px solid {C.INK};border-radius:4px;padding:8px 16px}}
QPushButton:hover{{background:{C.HOVER}}}
QPushButton:disabled{{color:{C.LINE if C.contrast else C.SOFT}{f";border-color:{C.LINE}" if C.contrast else ""}}}
QPushButton:pressed{{background:{C.PRESS}}}
QPushButton:focus,QComboBox:focus{{border:2px solid {C.INK};padding:7px 15px}}
#go{{background:{C.INK};color:{C.PAPER};font:700 {px(14)}px {FONT};padding:8px 26px}}
#go:hover{{background:{C.GOHOT}}}
#go:focus{{border:2px solid {C.PICKINK if C.contrast else C.YELLOW};padding:7px 25px{f";background:{C.PICK};color:{C.PICKINK}" if C.contrast else ""}}}
#go:disabled{{background:{C.PAPER if C.contrast else C.LINE};color:{C.LINE if C.contrast else C.SOFT};border-color:{C.LINE}}}
#text{{background:{C.TINT};border:1px solid {C.BAR};border-radius:4px;padding:8px 12px}}
#text:hover{{background:{C.HOVER};border-color:{C.SOFT}}}
#text:pressed{{background:{C.PRESS}}}
#text:disabled{{color:{C.LINE if C.contrast else C.SOFT};background:transparent;border-color:{C.LINE}}}
#text:focus{{border:2px solid {C.INK};padding:7px 11px}}
#rule{{background:{C.LINE}}}
#panel #text{{background:transparent;border-color:{C.INK}}}
#panel #text:hover{{background:{C.PAPER}}}
QToolTip{{background:{C.PAPER};color:{C.INK};border:1px solid {C.INK};padding:6px}}
QComboBox{{background:{C.PAPER};border:1px solid {C.INK};border-radius:4px;padding:8px 12px}}
QComboBox:focus{{padding:7px 11px}}
QComboBox::drop-down{{border:none;width:28px}}
QComboBox::down-arrow{{image:url("{(ART / f'arrow{C.KIND}.svg').as_posix()}");width:11px;height:11px}}
QComboBox QAbstractItemView{{background:{C.PAPER};border:1px solid {C.INK};outline:0}}
QComboBox QAbstractItemView::item{{min-height:{px(28)}px;padding:0 8px}}
QComboBox QAbstractItemView::item:selected{{background:{C.PICK};color:{C.PICKINK}}}
QCheckBox{{spacing:8px;min-height:{px(28)}px}}
QCheckBox::indicator{{width:{px(16)}px;height:{px(16)}px;border:1px solid {C.INK};background:{C.PAPER}}}
QCheckBox::indicator:checked{{image:url("{(ART / f'check{C.KIND}.svg').as_posix()}")}}
QCheckBox::indicator:focus{{border:2px solid {C.INK}}}
QScrollBar:vertical{{width:12px;background:transparent}}
QScrollBar::handle:vertical{{background:{C.BAR};min-height:30px;margin:0 2px}}
QScrollBar:horizontal{{height:12px;background:{C.PAPER}}}
QScrollBar::handle:horizontal{{background:{C.BAR};min-width:30px;margin:2px 0}}
QScrollBar::add-line,QScrollBar::sub-line{{width:0;height:0}}
QScrollBar::add-page,QScrollBar::sub-page{{background:transparent}}
"""


def speak(widget, text, urgent=False):
    """焦点を動かさずに、読み上げソフトへ文を渡す。urgent は、読んでいる途中の文を止めて先に読んでもらう。"""
    e = QAccessibleAnnouncementEvent(widget, text)
    if urgent:
        e.setPoliteness(QAccessible.AnnouncementPoliteness.Assertive)
    QAccessible.updateAccessibility(e)


def moves():
    """Windowsの「アニメーション効果」が切ってあれば、動かさない。"""
    on = ctypes.c_int(1)
    ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(on), 0)
    return bool(on.value)


def glide(owner, start, end, step, ms=200):
    """start から end へ動かす。同じ所の前の動きは止め、最後に頼まれた動きだけを残す。"""
    running = owner.__dict__.setdefault("_glides", {})
    old = running.pop(step.__name__, None)
    if old:
        old.stop()
        old.deleteLater()
    if start == end or not moves():              # 長さ0の動きは途中の合図が来ないので、最後の形を直接頼む
        return step(float(end))
    a = QVariantAnimation(owner)
    a.setDuration(ms)
    a.setStartValue(float(start))
    a.setEndValue(float(end))
    a.setEasingCurve(QEasingCurve.OutCubic)
    a.valueChanged.connect(step)
    running[step.__name__] = a
    a.start()


def nameplate(w, h, name, font, fine=1.0):
    """モニターの中身の絵。型番だけを大きく書く。隠すときは、この文字がぼける。"""
    w, h = max(1, int(w)), max(1, int(h))
    pm = QPixmap(round(w * fine), round(h * fine))      # 表示を拡大しているPCでも、文字が粗くならないように
    pm.setDevicePixelRatio(fine)
    pm.fill(QColor(C.PAPER))
    room = QRectF(6, 4, w - 12, h - 8)
    if not name:
        return pm
    words, best = name.split(), (0, name)
    f = QFont(font)
    f.setBold(True)
    f.setPixelSize(100)
    m = QFontMetricsF(f)
    for lines in [[name]] + [[" ".join(words[:i]), " ".join(words[i:])] for i in range(1, len(words))]:     # 1行か2行、大きく書けるほう
        size = 100 * min(room.width() / max(m.horizontalAdvance(x) for x in lines), room.height() / (m.height() * len(lines)))
        best = max(best, (size, "\n".join(lines)))
    cut = next((i for i in range(1, len(name)) if name[i - 1].isalpha() and name[i].isdigit()), 0)
    if best[0] < 12 and " " not in name and cut:         # 縦長の画面では、型番を文字と数字の間で折る
        lines = [name[:cut], name[cut:]]
        best = max(best, (100 * min(room.width() / max(m.horizontalAdvance(x) for x in lines), room.height() / (m.height() * 2)), "\n".join(lines)))
    f.setPixelSize(next((px(n) for n in (28, 20, 14, 12) if px(n) <= best[0]), int(max(8, best[0]))))       # 画面の文字と同じ大きさだけを使う
    p = QPainter(pm)
    p.setFont(f)
    p.setPen(QColor(C.INK))
    p.drawText(room, Qt.AlignCenter, best[1])
    p.end()
    return pm


def fogged(pm, amount):
    """中身をぼかして白くする。amount は 0〜1。"""
    if amount <= 0:
        return pm
    fine = pm.devicePixelRatio()
    k = (1 + (px(14) - 1) * amount) * fine       # 文字を大きくしているPCでは、ぼかしも強くする
    w, h = pm.width(), pm.height()
    small = pm.scaled(max(3, int(w / k)), max(3, int(h / k)), Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    small.setDevicePixelRatio(1)
    out = small.scaled(w, h, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    p = QPainter(out)
    p.fillRect(out.rect(), QColor(*QColor(C.PAPER).darker(103).getRgb()[:3], int(120 * amount)))
    p.end()
    out.setDevicePixelRatio(fine)
    return out


def mark(size, color, sure=True):
    """もやの帯が、画面の枠を横切って外まで出る印。16画素の升目で決め、どの大きさでも角がにじまないようにする。sure でなければ、帯の代わりに3つの点。"""
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    u = size / 16
    inside = ((0, 4, 11, 2, PAPER), (5, 7, 11, 2, PAPER), (1, 10, 12, 2, PAPER)) if sure else ((4, 7, 2, 2, INK), (7, 7, 2, 2, INK), (10, 7, 2, 2, INK))
    for x, y, w, h, c in ((2, 1, 12, 14, INK), (3, 2, 10, 12, color), *inside):
        x0, y0, x1, y1 = round(x * u), round(y * u), round((x + w) * u), round((y + h) * u)
        p.fillRect(x0, y0, x1 - x0, y1 - y0, QColor(c))
    p.end()
    return pm


def icon(mode="on"):
    color = {"on": GREEN, "mist": RED, "alert": YELLOW, "warn": YELLOW, "weak": YELLOW}.get(mode, GRAY)
    out = QIcon()
    for size in (16, 20, 24, 32, 48, 64, 256):
        out.addPixmap(mark(size, color, mode not in ("load", "check")))
    return out


class Screens(QPushButton):
    """つながっているモニターを、実際の並びと大きさの比で描く。押すと、もやをかける画面を選べる。"""
    picked = Signal(str)
    TALL = px(124)

    def __init__(self):
        super().__init__()
        self.setFixedHeight(self.TALL + 12)
        self.mons, self.hidden = [], set()
        self.fog = 0.0
        self.goal = 0.0
        self.art = {}
        self.live = False                            # 見張っているか
        self.still = False                           # 見本として置くだけ。選べない
        self.at = 0                                  # キーボードで選んでいる画面の番号
        self.said = ""                               # 選んでいる画面の、いまの読み上げ
        self.setAccessibleName("画面の絵")
        self.clicked.connect(lambda: self.picked.emit(self.mons[self.at].key))       # 読み上げソフトの「押す」。マウスとキーは下で受け、ここは通らない

    def set_screens(self, mons, hidden):
        if mons != self.mons:
            self.mons, self.art, self.at = mons, {}, 0
            self.setFocusPolicy(Qt.TabFocus if len(mons) > 1 and not self.still else Qt.NoFocus)
            self.setEnabled(len(mons) > 1 and not self.still)       # 選べない絵は、押せる物として読み上げない
            self.setCursor(Qt.PointingHandCursor if len(mons) > 1 else Qt.ArrowCursor)
            self.setFixedHeight(int(max((r.bottom() for r in self.rects(px(440))), default=self.TALL)) + 10)
        self.hidden = hidden
        self.name()
        self.update()

    def name(self):
        """読み上げの名前。いま選んでいる画面と、かけるかどうか。"""
        if self.still:
            self.setAccessibleName("もやがかかった画面の見本")
        elif self.mons:
            m, many = self.mons[self.at], len(self.mons) > 1
            said = m.name + ("(メイン)" if m.main and many else "") + "、もやを" + ("かける" if m.key in self.hidden else "かけない")
            if self.hasFocus() and said != self.said:        # ボタンの名前が替わっただけでは、読み上げに伝わらない
                speak(self, said)
            self.said = said
            self.setAccessibleName(said + (f"。{len(self.mons)}台のうち{self.at + 1}台目。左右の矢印で選ぶ" if many else ""))

    def set_live(self, on):
        if on != self.live:
            self.live = on
            self.update()

    def set_fog(self, on):
        """もやがかかっているあいだ、絵の文字もぼかす。"""
        if self.goal != float(on):
            self.goal = float(on)
            glide(self, self.fog, self.goal, self._fog, 260)

    def _fog(self, v):
        self.fog = v
        self.update()

    def rects(self, width=None):
        if not self.mons:
            return []
        boxes = [m.box for m in self.mons]
        x0, y0 = min(b.x() for b in boxes), min(b.y() for b in boxes)
        x1, y1 = max(b.x() + b.width() for b in boxes), max(b.y() + b.height() for b in boxes)
        k = min(((width or self.width()) - 40) / (x1 - x0), self.TALL / (y1 - y0))
        return [QRectF(20 + (b.x() - x0) * k + 1, 2 + (b.y() - y0) * k + 1, b.width() * k - 4, b.height() * k - 4) for b in boxes]

    def mousePressEvent(self, e):
        if len(self.mons) > 1 and e.button() == Qt.LeftButton:
            key = self.under(e.position())
            if key:
                self.picked.emit(key)

    def under(self, at):
        """その点にある画面。大小の差が大きい並びでは絵が小さくなるので、小さい絵は、29px四方までを絵の内と数える(隣の大きい絵の端に、数px重なることがある)。"""
        near = []
        for m, r in zip(self.mons, self.rects()):
            wide, tall = [max(d, 29) if d < 25 else d for d in (r.width(), r.height())]
            x = max(0, min(r.center().x() - wide / 2, self.width() - wide))
            y = max(0, min(r.center().y() - tall / 2, self.height() - tall))
            if QRectF(x, y, wide, tall).contains(at):
                far = max(abs(at.x() - x - wide / 2) / wide, abs(at.y() - y - tall / 2) / tall)
                near.append((min(r.width(), r.height()) >= 25, far, m.key))      # 小さい絵が先。小さい絵どうしでは、近いほう
        return min(near)[2] if near else None

    def keyPressEvent(self, e):
        """左右の矢印で画面を選び、EnterかSpaceで、かける・かけないを替える。"""
        step = {Qt.Key_Left: -1, Qt.Key_Right: 1}.get(e.key())
        if len(self.mons) < 2:
            super().keyPressEvent(e)
        elif step:
            order = sorted(range(len(self.mons)), key=lambda i: (self.mons[i].box.x(), self.mons[i].box.y()))
            self.at = order[(order.index(self.at) + step) % len(order)]
            self.name()
            self.update()
        elif e.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            if not e.isAutoRepeat():
                self.picked.emit(self.mons[self.at].key)
        else:
            super().keyPressEvent(e)

    def focusInEvent(self, e):
        super().focusInEvent(e)
        self.update()

    def focusOutEvent(self, e):
        super().focusOutEvent(e)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        rects = self.rects()
        if self.hasFocus() and self.at < len(rects):
            p.setPen(QPen(QColor(C.INK), 2, Qt.DashLine))
            p.drawRect(rects[self.at].adjusted(-3, -2, 3, 3))
            p.setPen(Qt.NoPen)
        for m, r in zip(self.mons, rects):
            on = m.key in self.hidden
            edge = 4 if on else 2
            p.fillRect(r, QColor(C.INK))
            q = r.adjusted(edge, edge, -edge, -edge).toRect()
            foot = QRectF(r.center().x() - 15, r.bottom(), 30, 5)
            if not any(foot.intersects(o) for o in rects if o is not r):       # 下に別の画面があれば、足は描かない
                p.fillRect(foot, QColor(C.INK))
            f = QFont(self.font())
            f.setPixelSize(px(12))
            f.setBold(on)
            p.setFont(f)
            low = q.height() < px(40)                    # 低すぎる画面では、名前だけを書き、黒地かどうかで示す
            bar = q if low else q.adjusted(0, q.height() - px(24), 0, 0)
            if not low:
                size = (m.key, q.width(), q.height(), self.devicePixelRatioF(), C.PAPER)
                if size not in self.art:
                    self.art[size] = nameplate(q.width(), q.height() - px(24), m.name, self.font(), self.devicePixelRatioF())
                p.drawPixmap(q.topLeft(), fogged(self.art[size], self.fog if on else 0))
            p.fillRect(bar, QColor(C.INK if on else C.PAPER if low else C.HOVER))
            p.setPen(QColor(C.PAPER if on else C.INK))
            word = m.name if low else ("もやをかける" if q.width() > px(100) else "かける") if on else "見えたまま" if self.live else "かけない"
            if m.main and len(self.mons) > 1 and not low and q.width() <= px(140):     # 狭い絵でも、どれがメインか分かるように
                word = "メイン・" + word
                if p.fontMetrics().horizontalAdvance(word) > bar.width() - 14:      # 小さな字にはしない。入らなければ短く書く
                    word = "メイン"
            box = bar.adjusted(8 if not low else 3, 0, -6 if not low else -3, 0)
            p.drawText(box, Qt.AlignVCenter | Qt.AlignLeft, p.fontMetrics().elidedText(word, Qt.ElideRight, box.width()))
            if m.main and len(self.mons) > 1 and q.width() > px(140) and not low:
                f.setBold(False)
                p.setFont(f)
                p.drawText(box, Qt.AlignVCenter | Qt.AlignRight, "メイン")


class Plan(QLabel):
    """上から見た図。上がPC、下が後ろの席。だれがどこにいて、どちらを向いているかを、映像なしで見せる。"""
    FAR = 3.2                    # 図に入れる距離(m)

    def __init__(self):
        super().__init__()
        self.setFixedHeight(px(142))
        self.people, self.spots = [], {}

    def show_people(self, people):
        """people は (印, 横の角度, 距離m, 顔の向き, 種類, 言葉, 見続けた割合)。種類は me / look / stare / away / skip。"""
        self.people = people
        old, self.spots = self.spots, {}
        for key, side, far, *_ in people:
            was = old.get(key, (side, far))
            self.spots[key] = tuple(a + 0.45 * (b - a) for a, b in zip(was, (side, far)))      # 読み取りの細かい揺れで、点が震えないように
        where = lambda side, far: ("左" if side > 10 else "右" if side < -10 else "真ん中") + ("、3mより遠く" if far > 3.2 else f"、{max(1, round(far))}m")      # 図の中の左右
        said = "上から見た図。" + ("、".join(p[5] + ("" if p[4] == "me" else f"({where(*self.spots[p[0]])})") for p in people) or "だれも映っていません")
        if said != self.accessibleName():
            self.setAccessibleName(said)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        k = (self.height() - 6) / self.FAR
        half = self.FAR * k * sin(radians(35))
        top = QPointF(max(self.width() / 2, min(self.width() - half - 1, half + px(30))), 2)      # 狭いときは、左の「3m」が切れないように右へ寄せる
        ink = QColor(C.INK)
        ring = lambda m: QRectF(top.x() - m * k, top.y() - m * k, 2 * m * k, 2 * m * k)
        fan = QPainterPath(top)
        fan.arcTo(ring(self.FAR), 270 - 35, 70)
        fan.closeSubpath()
        ink.setAlpha(26)
        p.fillPath(fan, ink)
        f = QFont(self.font())
        f.setPixelSize(px(12))
        p.setFont(f)
        m = p.fontMetrics()
        scale = []                                        # 距離の字の場所
        for far in (1, 2, 3):
            ink.setAlpha(180)
            p.setPen(QPen(ink, 1))
            p.drawArc(ring(far), int((270 - 35) * 16), 70 * 16)
            p.setPen(QColor(C.INK))
            p.drawText(QPointF(max(1, top.x() - far * k * sin(radians(35)) - 5 - m.horizontalAdvance(f"{far}m")), top.y() + far * k * cos(radians(35)) + m.ascent() / 2), f"{far}m")
            scale.append(QRectF(max(1, top.x() - far * k * sin(radians(35)) - 5 - m.horizontalAdvance(f"{far}m")), top.y() + far * k * cos(radians(35)) - m.ascent() / 2, m.horizontalAdvance(f"{far}m"), m.ascent()))
        tags, spots, marks = [], [], []                   # 名札 / 人 / 印と向きの場所
        for key, _, _, yaw, kind, word, part in sorted(self.people, key=lambda q: q[4] == "stare"):
            side, far = self.spots[key]
            far = min(max(far, 0.35), self.FAR - 0.25)
            at = QPointF(top.x() - far * k * sin(radians(side)), top.y() + far * k * cos(radians(side)))
            size = px(7) if kind != "stare" else px(9)
            if kind in ("look", "stare", "away"):         # 顔の向き。カメラのほうを0度として、読み取った角度だけ回す
                aim = degrees(atan2(top.y() - at.y(), top.x() - at.x())) - yaw
                beam, reach = QPainterPath(at), px(26)
                beam.lineTo(at + QPointF(cos(radians(aim - 16)), sin(radians(aim - 16))) * reach)
                beam.lineTo(at + QPointF(cos(radians(aim + 16)), sin(radians(aim + 16))) * reach)
                beam.closeSubpath()
                ink.setAlpha(205 if kind == "away" else 230)
                p.fillPath(beam, ink)
            p.setPen(QPen(QColor(C.INK), 2))
            p.setBrush(QColor(C.INK if kind in ("look", "stare") else C.PAPER))
            if kind == "me":                              # 色の明暗が替わっても、自分だけは形で分かる
                p.drawRect(QRectF(at.x() - size, at.y() - size, 2 * size, 2 * size))
            else:
                p.drawEllipse(at, size, size)
            p.setBrush(Qt.NoBrush)
            if kind == "skip":
                p.drawLine(at + QPointF(-size, size) * .7, at + QPointF(size, -size) * .7)
            if part > 0:                                  # 見続けた長さ。1周すると、もやがかかる
                p.setPen(QPen(QColor(C.INK), 3))
                p.drawArc(QRectF(at.x() - size - 5, at.y() - size - 5, 2 * size + 10, 2 * size + 10), 90 * 16, int(-360 * 16 * min(1, part)))
            area = QRectF(at.x() - size, at.y() - size, 2 * size, 2 * size)
            marks.append(area.united(beam.boundingRect()) if kind in ("look", "stare", "away") else area)
            spots.append((kind, word, at, size, marks[-1]))
        many = sum(k[0] == "away" for k in spots) > 2     # よそ見の人が多いときは、名札を省く
        order = {"stare": 0, "look": 1, "me": 2}
        for kind, word, at, size, own in sorted(spots, key=lambda k: order.get(k[0], 3)):
            if many and kind == "away":
                continue
            f.setBold(kind == "stare")
            p.setFont(f)
            wide, high = p.fontMetrics().horizontalAdvance(word) + 8, m.height() + 2
            sides = [x for x in (at.x() + size + 8, at.x() - size - 8 - wide) if 0 <= x and x + wide < self.width() - 4]
            others = [q for q in marks if q is not own]
            fits = lambda tag, avoid: tag.top() >= 0 and tag.bottom() <= self.height() and not any(tag.intersects(t) for t in avoid)
            places = [QRectF(x, at.y() - high / 2 + shift * high, wide, high) for shift in (0, 1, -1, 2, -2) for x in sides]
            tag = next((t for avoid in (tags + others + scale, tags + scale, tags) for t in places if fits(t, avoid)), None)      # ほかの人の印に重ならない所を先に
            if tag is None:
                continue
            tags.append(tag)
            p.fillRect(tag, QColor(C.PAPER))
            p.setPen(QColor(C.INK))
            p.drawText(tag, Qt.AlignCenter, word)


class Switch(QCheckBox):
    """入り切りの部品。左に言葉、右につまみ。色だけでなく、つまみの位置と塗りでも分かる。"""
    def sizeHint(self):
        s = super().sizeHint()
        s.setHeight(max(px(36), s.height()))
        return s

    def hitButton(self, _):
        return True

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = px(40), px(20)
        box, on = QRectF(self.width() - w - 3, (self.height() - h) / 2, w, h), self.isChecked()
        p.setPen(QColor(C.INK))
        p.drawText(self.rect().adjusted(0, 0, -w - 12, 0), Qt.AlignVCenter | Qt.AlignLeft | Qt.TextWordWrap, self.text())
        p.setPen(QPen(QColor(C.INK), 1.5))
        p.setBrush(QColor(C.INK if on else C.HOVER if self.underMouse() else C.PAPER))
        p.drawRoundedRect(box, h / 2, h / 2)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(C.PAPER if on else C.INK))
        p.drawEllipse(QPointF(box.right() - h / 2 if on else box.left() + h / 2, box.center().y()), h * .3, h * .3)
        if self.hasFocus():
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(C.INK), 2))
            p.drawRoundedRect(QRectF(self.rect()).adjusted(w * 0 + self.width() - w - 6, 1, -1, -1), 4, 4)


class Bar(QScrollBar):
    """見た目は12ドット、つかめる幅は24ドットの送り棒。色の面の上でも見えるように、紙の色の溝を敷く。"""
    def paintEvent(self, _):
        o = QStyleOptionSlider()
        self.initStyleOption(o)
        r = self.style().subControlRect(QStyle.CC_ScrollBar, o, QStyle.SC_ScrollBarSlider, self)
        p = QPainter(self)
        p.fillRect(self.width() - 12, 0, 12, self.height(), QColor(C.PAPER))
        p.fillRect(self.width() - 10, r.top(), 8, r.height(), QColor(C.BAR))


class Area(QScrollArea):
    """縦の送り棒を、右の余白の上に重ねる。棒が出たり消えたりしても、中の物の幅と位置が変わらない。"""
    def __init__(self):
        super().__init__(widgetResizable=True)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.horizontalScrollBar().setAccessibleName("横に送る棒")
        self.side, bar = Bar(Qt.Vertical, self), self.verticalScrollBar()
        self.side.hide()
        bar.rangeChanged.connect(self.fit)
        bar.valueChanged.connect(self.side.setValue)
        self.side.valueChanged.connect(bar.setValue)

    def fit(self, *_):
        bar, view = self.verticalScrollBar(), self.viewport().geometry()
        self.side.setPageStep(bar.pageStep())
        self.side.setSingleStep(bar.singleStep())
        self.side.setRange(0, bar.maximum())
        self.side.setValue(bar.value())
        self.side.setGeometry(view.right() - 23, view.top(), 24, view.height())
        self.side.setVisible(bar.maximum() > 0)
        self.side.raise_()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.fit()


class Slide(QSlider):
    """つまみのまわり28ドットのどこでもつかめるスライダー。ほかの所を押すと、そこへ動く。"""
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.setFixedHeight(px(28))
        self.off = 0.0

    def at(self):
        half = px(14)
        return half + (self.width() - 2 * half) * (self.value() - self.minimum()) / max(1, self.maximum() - self.minimum())

    def move_to(self, x):
        half = px(14)
        self.setValue(round(self.minimum() + (x - half) / max(1, self.width() - 2 * half) * (self.maximum() - self.minimum())))

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            x = e.position().x()
            self.off = x - self.at() if abs(x - self.at()) <= px(14) else 0.0
            self.setSliderDown(True)
            self.move_to(x - self.off)

    def mouseMoveEvent(self, e):
        if self.isSliderDown():
            self.move_to(e.position().x() - self.off)

    def mouseReleaseEvent(self, e):
        if self.isSliderDown():
            self.setSliderDown(False)

    def paintEvent(self, _):
        p = QPainter(self)
        x, y = self.at(), self.height() / 2
        p.fillRect(QRectF(0, y - 1, self.width(), 2), QColor(C.BAR))
        p.fillRect(QRectF(0, y - 2, x, 4), QColor(C.INK))
        box = QRectF(x - px(6), y - px(11), px(12), px(22))
        p.fillRect(box, QColor(C.INK))
        if self.hasFocus():
            p.setPen(QPen(QColor(C.INK), 2))
            p.drawRect(box.adjusted(-4, -2, 4, 2))


class View(QLabel):
    """鏡写しのカメラ映像。boxes は (x, y, 幅, 色, 文字) で、位置は元の映像の画素。"""
    def __init__(self, guide=False, height=248):
        super().__init__()
        self.setFixedHeight(height)
        self.guide, self.image, self.boxes, self.size_px, self.note = guide, None, [], (1920, 1080), ""
        self.progress = self.goal = 0.0
        self.failed = False
        self.toward = ""                 # 顔を向けてほしい側: left / right / down
        self.name()

    def name(self):
        """読み上げの名前。絵の中の字と札、登録の進み。"""
        what = "使えません" if self.failed else self.note if self.image is None else "、".join(b[4] for b in self.boxes)
        what = what or (f"登録は{round(self.goal * 100)}%まで進みました" if self.guide else "")
        said = "カメラの映像" + (f"。{what}" if what else "")
        if said != self.accessibleName():
            self.setAccessibleName(said)

    def put(self, note):
        """映像がない間の字。"""
        self.note = note
        self.name()
        self.update()

    def advance(self, v):
        if v != self.goal:
            self.goal = v
            self.name()
            glide(self, self.progress, v, self._progress, 260)

    def _progress(self, v):
        self.progress = v
        self.update()

    def fail(self):
        self.clear()
        self.failed = True
        self.name()

    def lens(self, p):
        """カメラを使えないときの絵。画面の上のレンズに、斜線。"""
        p.fillRect(self.rect(), QColor(C.YELLOW))
        h = self.height() * .82
        box = QRectF(20, self.height() - h, self.width() - 40, h * 2)      # 画面の上の端だけを大きく見せる
        p.setPen(QPen(QColor(C.INK), 3))
        p.setBrush(QColor(C.PAPER))
        p.drawRoundedRect(box, 8, 8)
        c, q = QPointF(self.width() / 2, box.top() + h * .45), h * .24
        p.drawEllipse(c, q, q)
        p.setBrush(QColor(C.INK))
        p.drawEllipse(c, q * .45, q * .45)
        for color, wide in ((C.PAPER, 12), (C.INK, 5)):
            p.setPen(QPen(QColor(color), wide, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(c + QPointF(-q, q) * 1.25, c + QPointF(q, -q) * 1.25)

    def ring(self):
        """顔を合わせる輪の、中心と半径。低い窓では縮める。"""
        k = min(1.35, (self.height() - 14) / 188)
        return QPointF(self.width() / 2, self.height() / 2 - 3), 70 * k, 94 * k

    def show_frame(self, image, size, boxes=()):
        if image is not None:
            self.image, self.size_px, self.boxes = image.mirrored(True, False), size, list(boxes)
            self.name()
            self.update()

    def clear(self, note="カメラを開いています"):
        self.image, self.boxes, self.failed = None, [], False
        self.put(note)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        if self.failed:
            return self.lens(p)
        p.fillRect(self.rect(), QColor("#3a423f"))
        if self.image is None:
            p.setPen(QColor(PAPER))
            p.drawText(self.rect().adjusted(20, 0, -20, -16), Qt.AlignLeft | Qt.AlignBottom, self.note)
            if self.guide:                        # 待つ間に、顔を合わせる場所を先に見せる
                c, rx, ry = self.ring()
                p.setPen(QPen(QColor(PAPER), 2, Qt.DashLine))
                p.drawEllipse(c, rx, ry)
                if p.fontMetrics().horizontalAdvance("顔を合わせます") < 1.7 * rx:
                    p.drawText(QRectF(c.x() - rx, c.y() - ry, 2 * rx, 2 * ry), Qt.AlignCenter, "ここに\n顔を合わせます")
            return
        w, h = self.size_px[:2]
        k = max(self.width() / w, self.height() / h)
        if self.guide and self.width() > 1.2 * w * self.height() / h:        # 文字を大きくして窓が広いとき。顔が輪より大きくならないように
            k = self.height() / h
        ox, oy = (self.width() - w * k) / 2, (self.height() - h * k) / 2
        p.drawImage(QRectF(ox, oy, w * k, h * k), self.image)
        if self.guide:
            c, rx, ry = self.ring()
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(INK), 4))
            p.drawEllipse(c, rx, ry)
            p.setPen(QPen(QColor(PAPER), 2))
            p.drawEllipse(c, rx, ry)
            if self.toward:                       # 輪の、向いてほしい側を太くする
                box, mid = QRectF(c.x() - rx, c.y() - ry, 2 * rx, 2 * ry), {"left": 180, "right": 0, "down": 270}[self.toward]
                for color, wide in ((INK, 14), (YELLOW, 9)):
                    p.setPen(QPen(QColor(color), wide, Qt.SolidLine, Qt.RoundCap))
                    p.drawArc(box, (mid - 38) * 16, 76 * 16)
            if self.toward:                       # 向いてほしい側に、塗りつぶした三角
                x, y, a = {"left": (c.x() - rx - 34, c.y(), 180), "right": (c.x() + rx + 34, c.y(), 0), "down": (c.x() + rx + 34, c.y() + 40, 90)}[self.toward]
                p.save()
                p.translate(x, y)
                p.rotate(a)
                p.setPen(QPen(QColor(INK), 2))
                p.setBrush(QColor(YELLOW))
                p.drawPolygon(QPolygonF([QPointF(-14, -18), QPointF(16, 0), QPointF(-14, 18)]))
                p.restore()
            p.fillRect(QRectF(0, self.height() - 6, self.width(), 6), QColor(INK))
            p.fillRect(QRectF(0, self.height() - 6, self.width() * self.progress, 6), QColor(YELLOW))
        f = QFont(self.font())
        f.setPixelSize(px(12))
        p.setFont(f)
        tags = []
        for x, y, fw, color, text in self.boxes:
            r = fw * .65 * k
            cx, cy = ox + (w - x) * k, oy + y * k
            p.setBrush(Qt.NoBrush)
            for ink, wide in ((INK, 5), (color, 2)):          # どんな映像の上でも見えるように、濃い縁を下に敷く
                p.setPen(QPen(QColor(ink), wide))
                p.drawRect(QRectF(cx - r, cy - r, 2 * r, 2 * r))
            tw = p.fontMetrics().horizontalAdvance(text) + 10
            left = min(max(cx - r - 1, 0), self.width() - tw)
            tag = QRectF(left, max(cy - r - px(19), 0), tw, px(18))
            if any(tag.intersects(q) for q in tags):          # 札が重なるときは、枠の下に付ける
                tag.moveTop(min(cy + r + 1, self.height() - px(18)))
            tags.append(tag)
            p.fillRect(tag, QColor(color))
            p.setPen(QColor(INK))
            p.drawText(tag, Qt.AlignCenter, text)
