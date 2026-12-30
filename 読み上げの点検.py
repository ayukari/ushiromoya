"""読み上げソフトに渡る中身の点検。全部の画面を、見えない画面(offscreen)で開いて調べる。本物の読み上げは使わない。配布には入れない。
使い方: python -X utf8 読み上げの点検.py [調べるフォルダ] [絵と一覧の置き場。「時間」なら、読まれるまでの時間を測る] [light|dark|high] [文字の倍率] [画面の台数]"""
import html
import json
import os
import re
import sys
import tempfile
import threading
import time
from pathlib import Path
os.environ["QT_QPA_PLATFORM"] = "offscreen"

ACT = {"Button", "CheckBox", "Slider", "ComboBox", "MenuItem", "ListItem", "RadioButton", "EditableText", "ButtonMenu"}      # 押す・選ぶ物
SEEN = ACT | {"StaticText", "ScrollBar", "List", "PopupMenu", "Window", "Dialog", "AlertMessage", "Graphic", "Indicator", "ProgressBar"}
ROLE = {"QPushButton": {"Button"}, "QCheckBox": {"CheckBox"}, "QSlider": {"Slider"}, "QComboBox": {"ComboBox"}, "QLabel": {"StaticText", "Graphic"}, "QMenu": {"PopupMenu"}, "QScrollBar": {"ScrollBar"}}
BLANK = re.compile(r"[\s\u3000\u2060\u200b]+")


def plain(text):
    """見えている文。飾りの印と、見えないつなぎを除く。"""
    if "<" in text:
        text = html.unescape(re.sub(r"<[^>]*>", "", text.replace("<br>", "\n")))
    return BLANK.sub("", text)


def tree(top):
    """読み上げに渡る木をたどり、見えている部品を (役目、名前など) の一覧にする。"""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QAccessible
    from PySide6.QtWidgets import QAbstractButton, QLabel, QWidget
    out = []

    def go(i, deep, path):
        if i is None or not i.isValid():
            return
        s, w = i.state(), i.object()
        if s.invisible and deep:
            return
        role, base = str(i.role()).split(".")[-1], next((c for c in ROLE if w is not None and w.inherits(c)), "")
        words = w.text() if isinstance(w, (QLabel, QAbstractButton)) else ""
        text = lambda k: i.text(k) or ""
        out.append(dict(deep=deep, role=role, name=text(QAccessible.Text.Name), value=text(QAccessible.Text.Value), about=text(QAccessible.Text.Description), shown=plain(words), base=base,
                        kind=type(w).__name__ if w is not None else "", id=w.objectName() if w is not None else "", path=path, focus=bool(isinstance(w, QWidget) and w.focusPolicy() & Qt.TabFocus and w.isEnabled()),
                        state=[k for k in ("focused", "disabled", "checked", "checkable", "selected", "pressed", "expanded", "collapsed") if getattr(s, k)]))
        for n in range(i.childCount()):
            go(i.child(n), deep + 1, f"{path}/{n}")
    go(QAccessible.queryAccessibleInterface(top), 0, "")
    return out


def faults(parts):
    """おかしい所の一覧。(種類, 部品)"""
    out, same = [], {}
    for p in parts:
        name = BLANK.sub("", p["name"])
        means = p["role"] in SEEN or p["focus"] or p["deep"] == 0
        if means and not name:
            out.append(("空の文が読まれる" if p["role"] == "StaticText" and p["kind"] in ("QLabel", "Words") else "名前なし", p))
        if p["base"] and p["role"] not in ROLE[p["base"]]:
            out.append(("役目が合わない", p))
        if name and p["shown"] and p["shown"].rstrip("…") not in name:
            out.append(("見えている文と名前が違う", p))
        if "…" in name or "…" in p["value"] and not p["about"].startswith(p["value"].split("…")[0]):       # 説明に全部入っていればよい
            out.append(("略した文が読まれる", p))
        if p["role"] == "ComboBox" and not BLANK.sub("", p["value"] + p["about"]):
            out.append(("選んでいる物が読まれない", p))
        if not means and name and p["id"] == "rule":
            out.append(("飾りなのに読まれる", p))
        if p["role"] in ACT and name and p["role"] != "ListItem":
            same.setdefault((p["role"], name), []).append(p)
    out += [("同じ名前が並ぶ", p) for ps in same.values() if len(ps) > 1 for p in ps]
    return out


class Ear:
    """読み上げに出した文を控える。QAccessible の代わりに置く。"""
    def __init__(self, clock):
        self.heard, self.clock = [], clock

    def __getattr__(self, name):
        from PySide6.QtGui import QAccessible
        return getattr(QAccessible, name)

    def updateAccessibility(self, e):
        self.heard.append((self.clock(), time.perf_counter(), e.message(), int(e.politeness().value), type(e.object()).__name__))


class Stage:
    """作り物のカメラと画面で、窓を動かす。時刻も作り物。"""
    live = []                                            # まだ閉じていない物。途中で失敗しても、試験の側で元に戻せるように

    def __init__(self, count=2, owner=True, old=False, high=600, cams=(("a", "カメラA"), ("b", "とても長い名前の外付けのウェブカメラ 4K Ultra HD Pro Streaming Edition 2026"))):
        import numpy as np
        from PySide6.QtCore import QRect
        from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter
        from PySide6.QtWidgets import QApplication
        import app, look, mist, store
        self.np, self.app, self.qt, self.now = np, app, QApplication.instance() or QApplication([]), 100000.0
        self.qt.setApplicationName(app.NAME)
        self.here = here = Path(tempfile.mkdtemp())
        self.was = [(o, n, getattr(o, n) if n != "load" else o.__dict__[n]) for o, n in ((app, "SAVE"), (app, "DATA"), (store, "DATA"), (app.Owner, "load"), (app.Window, "look_around"), (app.Window, "pick_camera"), (time, "monotonic"),
                    (app.Camera, "start"), (mist.Keys, "hold"), (mist.Keys, "drop"), (mist, "glass"), (look, "moves"), (app.os, "startfile"), (app.QSystemTrayIcon, "showMessage"), (store.Log, "today"), *((m, "QAccessible") for m in (app, look) if hasattr(m, "QAccessible")))]
        self.was += [(f, "__defaults__", f.__defaults__) for f in (app.Owner.save, app.Owner.wipe)]
        app.SAVE, app.DATA, store.DATA = here / "me.dat", here, here
        app.Owner.save.__defaults__ = app.Owner.wipe.__defaults__ = (here / "me.dat",)
        if old:
            app.SAVE.write_bytes(b"x")
            (here / "不具合.txt").write_text("a", encoding="utf-8")
        mark = [[1.0] + [0.0] * 511]
        app.Owner.load = classmethod(lambda c, p=None: c(mark) if owner else None)
        time.monotonic = lambda: self.now
        self.ear = Ear(lambda: self.now)
        for m in (app, look):
            if hasattr(m, "QAccessible"):
                m.QAccessible = self.ear
        self.toasts = []
        app.QSystemTrayIcon.showMessage = lambda s, head, text="", *a: self.toasts.append((self.now, head, text))
        store.Log.today = lambda s: (3, "12:34")
        app.os.startfile = lambda *a: None

        def start(cam, key):
            cam.run_id, cam.stop_event = cam.run_id + 1, threading.Event()
        app.Camera.start = start
        mist.Keys.hold, mist.Keys.drop, mist.glass, look.moves = lambda s: [1, 2], lambda s: None, lambda: False, lambda: False
        boxes = [QRect(0, 0, 1920, 1080), QRect(1920, 0, 2560, 1440), QRect(-1080, 0, 1080, 1920)][:count]
        self.mons = [app.devices.Monitor(k, n, b, b, k == "m", inch, side) for k, n, b, inch, side in zip("mrl", ("内蔵画面", "DELL U2720Q", "EV2456"), boxes, (14, 27, 24), ("", "右", "左"))]
        real, stage = app.Window.look_around, self
        find = (app.devices.monitors, app.devices.cameras)
        self.was += [(app.devices, "monitors", find[0]), (app.devices, "cameras", find[1]), (app.Window, "scan", app.Window.scan)]
        app.devices.monitors, app.Window.scan = lambda: list(stage.mons), lambda s, wait: list(stage.cams)
        self.cams = list(cams)
        self.live.append(self)
        self.w = w = app.Window(high)
        w.show()
        w.activateWindow()
        self.image = QImage(640, 360, QImage.Format_RGB32)
        shade = QLinearGradient(0, 0, 640, 360)
        shade.setColorAt(0, QColor("#345"))
        shade.setColorAt(1, QColor("#cba"))
        p = QPainter(self.image)
        p.fillRect(self.image.rect(), shade)
        p.end()
        self.turn()

    def turn(self, n=4):
        for _ in range(n):
            self.qt.processEvents()

    def close(self):
        self.live.remove(self)
        self.w.halt()
        self.w.tray.hide()
        for t in (self.w.clock, self.w.scout, self.w.lapse):
            t.stop()
        self.w.hide()
        self.turn()
        for thing, name, was in reversed(self.was):
            setattr(thing, name, was)
        self.w.deleteLater()

    def face(self, yaw=0, x=960, wide=300, who=0, pitch=0.0):
        mark = None if who is None else self.np.zeros(512, self.np.float32)
        if mark is not None:
            mark[who] = 1
        from gaze import Face
        return Face(x, 400, wide, head_yaw=yaw, head_pitch=pitch, eye_yaw=0.0, eye_pitch=0.0, blink=0.05, feature=mark)

    def start(self):
        self.w.prefs.need_live = False
        self.w.apply()
        self.w.start()
        self.w.on_prepared(self.w.camera.run_id)
        self.turn()

    def see(self, faces, seconds, dark="", moved=True, step=0.1):
        """faces を seconds 秒映す。時計(0.5秒)の分の画面の直しも、同じ間隔で頼む。"""
        for _ in range(max(1, round(seconds / step))):
            self.now += step
            self.w.on_frame(self.w.camera.run_id, self.now, faces() if callable(faces) else list(faces), self.image, (1920, 1080, dark, moved))
            self.tick()
            self.turn(1)
        self.turn()

    def tick(self):
        if self.now - getattr(self, "ticked", -9) >= 0.499:
            self.ticked = self.now
            self.w.refresh()

    def wait(self, seconds):
        """映像が届かないまま、時がたつ。"""
        for _ in range(round(seconds * 10)):
            self.now += 0.1
            self.tick()
            self.turn(1)
        self.turn()


def scenes(count):
    """(場面の名前, 調べる窓) を順に返す。"""
    import app
    from camera import BUSY, NONE, PARTS, STUCK
    # 最初の画面
    s = Stage(count, owner=False)
    yield "最初の画面", s.w, s
    s.close()
    s = Stage(count, owner=False, old=True)
    yield "最初の画面・前の登録あり", s.w, s
    was, app.synced = app.synced, lambda: True
    app.Owner.busy = True
    t = Stage(count, owner=False, old=True)
    yield "最初の画面・同期フォルダ", t.w, t
    t.w.go(t.w.options)
    yield "設定・同期フォルダ", t.w, t
    app.synced, app.Owner.busy = was, False
    t.close()
    # 登録
    s.close()
    s = Stage(count, owner=False)
    w = s.w
    w.start_enroll()
    s.turn()
    yield "登録・準備", w, s
    w.on_prepared(w.camera.run_id)
    s.now += 1
    w.refresh()
    yield "登録・カメラを開く", w, s
    me = lambda yaw=0, pitch=0.0: [s.face(yaw, pitch=pitch)]
    s.see([], 1)
    yield "登録・顔なし", w, s
    s.see(me(), 0.3)
    yield "登録・正面", w, s
    s.see(me(), 1, "dim")
    yield "登録・暗い", w, s
    s.see(me(), 0.4)
    yield "登録・左", w, s
    s.see(me(20), 0.7)
    yield "登録・右", w, s
    s.see(lambda: [s.face(-20, who=3)], 10)
    yield "登録・別の人", w, s
    s.see(me(-20), 0.7)
    yield "登録・下", w, s
    w.on_fail(w.camera.run_id, BUSY)
    s.turn()
    yield "登録・カメラを使えない", w, s
    w.start_enroll()
    w.on_fail(w.camera.run_id, STUCK)
    s.turn()
    yield "登録・応答しない", w, s
    w.start_enroll()
    w.on_prepared(w.camera.run_id)
    s.see(me(), 0.7), s.see(me(20), 0.7), s.see(me(-20), 0.7), s.see(me(0, -20), 0.7)
    yield "ホーム・登録できました", w, s
    s.close()
    # 見張り
    s = Stage(count)
    w = s.w
    yield "ホーム・止まっています", w, s
    s.start()
    yield "ホーム・準備中", w, s
    mine, looker, aside = s.face(), lambda: s.face(0, 400, 150, 1), lambda: s.face(60, 400, 150, 1)
    s.see(lambda: [s.face()], 0.5)
    yield "ホーム・確かめています", w, s
    s.see(lambda: [s.face()], 4)
    yield "ホーム・見張り中", w, s
    s.see(lambda: [s.face(), aside()], 4)
    yield "ホーム・見張り中2人", w, s
    w.toggle_view()
    s.see(lambda: [s.face(), aside()], 1)
    yield "ホーム・映像を見る", w, s
    w.toggle_view()
    s.see(lambda: [s.face(), looker()], 5)
    yield "見られています", w, s
    for n, sheet in enumerate(w.mist.sheets):
        yield f"もやの帯{n + 1}", sheet, s
    w.toggle_view()
    s.see(lambda: [s.face(), looker()], 0.5)
    yield "見られています・映像を見る", w, s
    w.toggle_view()
    was = w.size()
    for wide, high in ((was.width(), 330), (was.width(), 470), (760, 420)):
        w.resize(wide, high)
        s.see(lambda: [s.face(), looker()], 0.5)
        yield f"見られています・窓{wide}×{high}", w, s
    w.resize(was)
    s.see(lambda: [s.face(), aside()], 5)
    yield "ホーム・もやのあと", w, s
    w.mark_wrong()
    s.see(lambda: [s.face(), aside()], 4)
    yield "ホーム・無視あり", w, s
    w.toggle_rest()
    s.turn()
    yield "休み", w, s
    w.toggle_rest()
    s.see(lambda: [s.face()], 4)
    s.see([], 6)
    yield "弱まり", w, s
    s.see(lambda: [s.face()], 6)
    s.see([], 5, "dark")
    yield "警告・真っ暗", w, s
    s.see(lambda: [s.face()], 6)
    s.wait(3)
    yield "警告・途切れ", w, s
    was = w.size()
    for wide, high in ((was.width(), 330), (760, 420)):
        w.resize(wide, high)
        w.refresh()
        s.turn()
        yield f"警告・窓{wide}×{high}", w, s
    w.resize(was)
    s.see(lambda: [s.face()], 6)
    w.on_fail(w.camera.run_id, BUSY)
    s.turn()
    yield "警告・つなぎ直し", w, s
    w.halt(BUSY)
    s.turn()
    yield "警告・止まりました", w, s
    w.halt(STUCK)
    s.turn()
    yield "警告・応答しない", w, s
    w.halt(PARTS)
    s.turn()
    yield "警告・部品", w, s
    w.halt()
    cams, s.cams = s.cams, []
    w.look_around()
    s.turn()
    yield "警告・カメラなし", w, s
    s.cams = cams
    w.look_around()
    w.refresh()
    s.turn()
    yield "ホーム・カメラがつながりました", w, s
    w.try_mist()
    s.turn()
    yield "もやの試し", w, s
    for sheet in w.mist.sheets[:1]:
        yield "もやの試しの帯", sheet, s
    w.mist.hide()
    w.show_names()
    s.turn()
    for n, sign in enumerate(w.signs.now):
        yield f"画面の名前{n + 1}", sign, s
    w.signs.hide()
    # 設定
    w.halt()
    w.go(w.options)
    s.turn()
    yield "設定", w, s
    area = w.options.findChild(app.QScrollArea)
    bar = area.verticalScrollBar()
    for n in (1, 2, 3):
        bar.setValue(bar.maximum() * n // 3)
        s.turn()
        yield f"設定・下へ{n}", w, s
    bar.setValue(0)
    if count > 1:
        for key in sorted(w.hiding()):                   # 順を決めておく。毎回同じ絵になるように
            w.pick_monitor(key)
        s.turn()
        yield "設定・最後の1台", w, s
        w.signs.hide()
    w.unkept = True
    w.save_again = lambda: None
    w.show_unsaved()
    s.turn()
    yield "設定・保存できない", w, s
    w.unkept = False
    w.show_unsaved()
    for name, c in (("カメラ選び", w.cams), ("カメラの場所選び", w.spots)):
        if c.isVisible():
            c.showPopup()
            s.turn()
            yield name, c.view().window(), s
            c.hidePopup()
            s.turn()
    # 確認の箱
    got, real = [], app.QMessageBox.exec
    app.QMessageBox.exec = lambda box: (box.show(), s.turn(), got.append(box))
    was, app.QMessageBox.clickedButton = getattr(app.QMessageBox, "clickedButton", None), lambda box: None       # ほかの試験が消していることがある
    for name, act in (("消す確認・顔", w.forget), ("消す確認・記録", w.clear_log), ("消す確認・前の登録", w.forget_old), ("消せませんでした", lambda: w.erase(lambda: (_ for _ in ()).throw(OSError())))):
        act()
        yield name, got[-1], s
        got[-1].hide()
    app.QMessageBox.exec = real
    if was:
        app.QMessageBox.clickedButton = was
    # 通知領域
    w.change_camera("b")                                 # 略して出す、長い名前のカメラ
    s.turn()
    yield "設定・長い名前のカメラ", w, s
    w.go(w.home)
    s.turn()
    yield "ホーム・長い名前のカメラ", w, s
    w.change_camera("a")
    w.go(w.options)
    s.turn()
    for state in ("止まっている", "見張り中"):
        w.menu.popup(w.pos())
        s.turn()
        yield f"通知領域のメニュー・{state}", w.menu, s
        w.menu.hide()
        if state == "止まっている":
            s.start()
            s.see(lambda: [s.face()], 4)
    w.go(w.home)
    # 低い窓、直せない表示
    w.resize(w.width(), 330)
    s.turn()
    yield "小さい窓・見張り中", w, s
    w.halt()
    w.go(w.options)
    s.turn()
    yield "小さい窓・設定", w, s
    w.go(w.home)
    w.weakness = w.scene = lambda *a: 1 / 0
    s.start()
    s.see(lambda: [s.face()], 3)
    yield "表示を更新できません", w, s
    del w.weakness, w.scene
    s.close()


def times():
    """状態が替わってから、読み上げに出すまでの時間と文。くり返しの多さも測る。"""
    from camera import BUSY
    import app

    def heard(s, since, note):
        for at, _, text, loud, who in s.ear.heard[since:]:
            print(f"    {at - 100000:7.1f}秒 {'急ぎ' if loud else '順番'} {who}: {text!r}")
        print(f"  → {note}: {len(s.ear.heard) - since}回、通知 {len(s.toasts)}件")

    def ready(count=2, hold=None):
        s = Stage(count)
        if hold:
            s.w.prefs.hold = hold
        s.start()
        s.see(lambda: [s.face()], 5)
        return s
    print("■ 始める・止める")
    s = Stage()
    s.start(), s.see(lambda: [s.face()], 5), s.w.toggle(), s.turn()
    heard(s, 0, "開く→始める→止める")
    s.close()
    print("■ 見られています")
    for hidden in (False, True):
        s = ready()
        look = lambda: [s.face(), s.face(0, 400, 150, 1)]
        if hidden:
            s.w.hide()
        s.turn()
        n, focus, fog = len(s.ear.heard), s.w.focusWidget(), None
        real = s.app.Mist.show
        def show(m, *a, **k):
            real(m, *a, **k)
            s.fog = s.fog or (s.now, time.perf_counter())
        s.fog, s.app.Mist.show = None, show
        began = s.now
        s.see(look, 5)
        s.app.Mist.show = real
        said = next(h for h in s.ear.heard[n:] if h[2].startswith("見られています"))
        print(f"  窓{'を閉じて' if hidden else 'を出して'}: 見始めて{s.fog[0] - began:.1f}秒でもや。もやから読み上げまで {said[0] - s.fog[0]:.1f}秒(実際の処理 {1000 * (said[1] - s.fog[1]):.1f}ミリ秒)。焦点はそのまま: {s.w.focusWidget() is focus}")
        heard(s, n, "見られている5秒")
        s.close()
    print("■ 見張れません")
    for name, act in (("真っ暗", lambda s: s.see([], 6, "dark")), ("暗い", lambda s: s.see([], 6, "dim")), ("コマが止まる", lambda s: s.wait(4)), ("カメラが抜けた", lambda s: (s.w.on_fail(s.w.camera.run_id, BUSY), s.turn())),
                      ("遅い", lambda s: s.see(lambda: [s.face()], 12, step=1.0)), ("止まった", lambda s: (s.w.stopped(BUSY), s.turn())), ("表示を直せない", lambda s: (setattr(s.w, "weakness", lambda *a: 1 / 0), s.see(lambda: [s.face()], 1)))):
        s = ready()
        n, at, focus, shown = len(s.ear.heard), s.now, s.w.focusWidget(), []
        real = s.w.state.setText
        s.w.state.setText = lambda t: (real(t), shown.append((s.now, t)) if not shown or shown[-1][1] != t else None)
        act(s)
        first = next((t for t in shown if t[1] not in ("見張り中", "確かめています", "見張りが弱まっています")), None)
        said = next((h for h in s.ear.heard[n:] if not h[2].startswith(("見張り中", "確かめて", "見張りが弱まって"))), None)
        print(f"  {name}: 起きてから窓に出るまで {first[0] - at if first else -1:.1f}秒、読み上げまで {said[0] - at if said else -1:.1f}秒(窓から {said[0] - first[0] if said and first else -1:.1f}秒)。焦点はそのまま: {s.w.focusWidget() is focus}")
        heard(s, n, name)
        s.close()
    print("■ 操作で替わる知らせ")
    s = ready()
    n = len(s.ear.heard)
    s.w.change_camera("b"), s.turn(), s.see(lambda: [s.face()], 5)
    heard(s, n, "見張り中にカメラを替える")
    n = len(s.ear.heard)
    s.w.start_enroll(), s.turn(), s.w.on_prepared(s.w.camera.run_id), s.see(lambda: [s.face()], 0.3)
    heard(s, n, "見張り中に登録し直す")
    n = len(s.ear.heard)
    s.w.on_fail(s.w.camera.run_id, BUSY), s.turn()
    heard(s, n, "登録でカメラを使えない")
    n = len(s.ear.heard)
    s.w.cancel_enroll(), s.turn()
    heard(s, n, "登録をやめる")
    n = len(s.ear.heard)
    s.w.halt(), s.w.go(s.w.home), s.turn(), s.w.map.setFocus()
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent
    press = lambda w, k: (s.qt.sendEvent(w, QKeyEvent(QEvent.KeyPress, k, Qt.NoModifier)), s.qt.sendEvent(w, QKeyEvent(QEvent.KeyRelease, k, Qt.NoModifier)), s.turn())
    n = len(s.ear.heard)
    for k in (Qt.Key_Right, Qt.Key_Left, Qt.Key_Return, Qt.Key_Return, Qt.Key_Right, Qt.Key_Return):
        press(s.w.map, k)
    heard(s, n, "画面の絵で 右、左、Enter、Enter、右、Enter")
    s.w.signs.hide(), s.w.go(s.w.options), s.w.activateWindow(), s.turn()
    print("  設定を開いた直後の焦点:", type(s.w.focusWidget()).__name__, s.w.focusWidget() and s.w.focusWidget().accessibleName() or s.w.focusWidget().text())
    n = len(s.ear.heard)
    s.w.hold.setFocus(), press(s.w.hold, Qt.Key_Right), press(s.w.hold, Qt.Key_Right), press(s.w.hold, Qt.Key_Left)
    heard(s, n, "つまみを 右、右、左")
    s.close()
    print("■ くり返し(それぞれ10分)")
    import math
    other = lambda s, yaw: s.face(yaw, 400, 150, 1)
    cases = {"何もない": lambda s, t: ([s.face()], ""), "20秒ごとに5秒見る人": lambda s, t: ([s.face(), other(s, 0 if t % 20 < 5 else 60)], ""), "本人が8秒ごとに1秒映らない": lambda s, t: ([s.face()] if t % 8 > 1 else [], ""),
             "本人が20秒ごとに8秒映らない": lambda s, t: ([s.face()] if t % 20 > 8 else [], ""), "明るさが8秒ごとに3秒暗くなる": lambda s, t: ([s.face()], "dark" if t % 8 < 3 else "")}
    for name, f in cases.items():
        s = ready()
        n, at = len(s.ear.heard), s.now
        s.see(lambda: [], 0.1)
        while s.now - at < 600:
            faces, dark = f(s, s.now - at)
            s.see(faces, 0.1, dark)
        words = {}
        for h in s.ear.heard[n:]:
            words[h[2]] = words.get(h[2], 0) + 1
        print(f"  {name}: {len(s.ear.heard) - n}回", words)
        s.close()
    s = ready()
    n, at = len(s.ear.heard), s.now
    while s.now - at < 600:                              # 20秒ごとに、3秒ずつ映像が途切れる
        s.see(lambda: [s.face()], 17)
        s.wait(3)
    print(f"  20秒ごとに3秒途切れる: {len(s.ear.heard) - n}回", sorted({h[2] for h in s.ear.heard[n:]}))
    s.close()
    s = Stage(owner=False)
    s.w.start_enroll(), s.w.on_prepared(s.w.camera.run_id)
    n = len(s.ear.heard)
    for i in range(100):                                 # 大きさが境目で揺れる
        s.see([s.face(20 * math.sin(i), wide=145 if i % 4 < 2 else 155)], 0.1)
        if s.w.enroll is None:
            break
    print(f"  登録で、近さが境目で揺れる{(i + 1) / 10:.0f}秒: {len(s.ear.heard) - n}回", sorted({h[2] for h in s.ear.heard[n:]}))
    s.close()


def main():
    code, out, look_as, big, count = (sys.argv[1:] + [None] * 5)[:5]
    code = Path(code or Path(__file__).parent).resolve()
    sys.path.insert(0, str(code))
    if big:                                              # 文字を大きくしたPCのつもりで
        import winreg
        real = winreg.QueryValueEx
        winreg.QueryValueEx = lambda key, name: (int(float(big) * 100), 4) if name == "TextScaleFactor" else real(key, name)
    import app, look
    assert Path(app.__file__).parent == code
    if big:
        assert look.BIG > 1, look.BIG
    if look_as in ("dark", "high"):
        dress, tone = look.dress, look_as
        app.dress = lambda dark=None, high=None: dress(tone == "dark", (1,) if tone == "high" else ())
        app.contrast = lambda: look.C.contrast
    else:
        dress = look.dress
        app.dress = lambda dark=None, high=None: dress(False, ())
        app.contrast = lambda: ()
    if out == "時間":
        times()
        sys.stdout.flush()
        os._exit(0)
    from PySide6.QtGui import QFontDatabase
    from PySide6.QtWidgets import QApplication
    qt = QApplication([])                                # 見えない画面には書体がない。絵を比べられるように、Windowsの物を読む
    for f in Path(os.environ.get("WINDIR", "C:/Windows"), "Fonts").glob("*"):
        if f.name.lower().startswith(("biz-udgothic", "yugoth")):
            QFontDatabase.addApplicationFont(str(f))
    said, total, wrong, acts = [], 0, [], 0
    for name, top, stage in scenes(int(count or 2)):
        parts = tree(top)
        total += sum(p["role"] in SEEN or p["focus"] for p in parts)
        acts += sum(p["focus"] or p["role"] in ACT for p in parts)
        bad = faults(parts)
        wrong += [(name, *b) for b in bad]
        said.append(dict(scene=name, parts=parts))
        if out:
            Path(out).mkdir(exist_ok=True, parents=True)
            top.grab().save(str(Path(out) / f"{len(said):02} {name}.png"))
    if out:
        (Path(out) / "一覧.json").write_text(json.dumps(said, ensure_ascii=False, indent=1), "utf-8")
        with open(Path(out) / "一覧.txt", "w", encoding="utf-8") as f:
            for s in said:
                f.write(f"\n== {s['scene']}\n")
                for p in s["parts"]:
                    if p["role"] in SEEN or p["focus"]:
                        f.write(f"{'*' if p['focus'] else ' '} {p['role']} [{p['name']}] 値[{p['value']}] 説明[{p['about']}] {','.join(p['state'])} ({p['kind']}#{p['id']})\n".replace("\n", "/", p["name"].count("\n") + p["value"].count("\n") + p["about"].count("\n")))
    print(f"画面 {len(said)}、意味を持つ部品 のべ{total}、うち押す・選ぶ物 のべ{acts}")
    kinds = {}
    for scene, kind, p in wrong:
        kinds.setdefault(kind, {}).setdefault((p["role"], p["kind"], p["id"], p["name"][:40], p["shown"][:30], p["value"][:30]), []).append(scene)
    for kind, items in kinds.items():
        print(f"{kind}: のべ{sum(map(len, items.values()))}、種類{len(items)}")
        for k, where in items.items():
            print("   ", k, f"{where[0]} ほか{len(where) - 1}" if len(where) > 1 else where[0])
    sys.stdout.flush()
    os._exit(0)


if __name__ == "__main__":
    main()
