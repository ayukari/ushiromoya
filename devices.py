"""つながっているモニターとカメラを調べる。名前と並びだけを読み、映像や画面の中身には触らない。"""
import ctypes
import re
import struct
from ctypes import POINTER, byref, c_long, c_ulong, c_void_p, c_wchar_p
from dataclasses import dataclass
from math import hypot
from PySide6.QtCore import QRect
from PySide6.QtGui import QGuiApplication


@dataclass
class Monitor:
    key: str            # 次につないだときも同じ物と分かる印
    name: str
    area: QRect         # もやをかける範囲
    box: QRect          # 絵に描くための、実際の画素での位置と大きさ
    main: bool
    inch: int = 0
    side: str = ""      # メインから見た向き
    inside: bool = False        # ノートPCの内蔵画面か
    tall: float = 0.0           # 画面の高さ(cm)。分からなければ0


EDGE = 4            # 画面の大きさは、拡大率から戻すと数画素ずれる。ぴったり並んだ画面を、重なっていると見ない


def side_of(box, main):
    if box.right() < main.left() + EDGE:
        return "左"
    if box.left() > main.right() - EDGE:
        return "右"
    if box.bottom() < main.top() + EDGE:
        return "上"
    if box.top() > main.bottom() - EDGE:
        return "下"
    return ""


def base(key):
    """見分けのつかない同じ型に付けた番号(終わりの #2 など)を除いた印。製造番号そのものに # が入る画面もある。"""
    return re.sub(r"#\d{1,2}$", "", key)


def built_in():
    """ノートPCなどの内蔵画面の左上の位置。調べられなければ None。内蔵画面は型番が取れないことが多いので、これで見分ける。"""
    u = ctypes.windll.user32
    n, k = c_ulong(), c_ulong()
    try:
        if u.GetDisplayConfigBufferSizes(2, byref(n), byref(k)):
            return None
        paths, modes = ctypes.create_string_buffer(72 * n.value), ctypes.create_string_buffer(64 * k.value)
        if u.QueryDisplayConfig(2, byref(n), paths, byref(k), modes, None):
            return None
    except (AttributeError, OSError):
        return None
    out = set()
    for i in range(n.value):
        mode = struct.unpack_from("<I", paths, 72 * i + 12)[0]
        kind = struct.unpack_from("<I", paths, 72 * i + 36)[0]
        if kind in (0x80000000, 6, 11, 13) and mode < k.value:       # 内蔵、LVDS、eDP、UDI
            out.add(struct.unpack_from("<ii", modes, 64 * mode + 28))
    return out


INSIDE = [set()]                 # 前に調べた内蔵画面の位置。一瞬調べられないだけで、別の画面とみなさないように


def monitors():
    first = QGuiApplication.primaryScreen()
    now = built_in()
    INSIDE[0] = INSIDE[0] if now is None else now
    out, seen, inside = [], {}, INSIDE[0]
    screens = sorted(QGuiApplication.screens(), key=lambda s: (s.geometry().x(), s.geometry().y()))
    for n, s in enumerate(screens, 1):
        g, size = s.geometry(), s.physicalSize()
        model = s.model().strip() or ("内蔵画面" if (g.x(), g.y()) in inside else s.name().strip())      # Windowsの画面の番号は替わることがあるので、内蔵の印には使わない
        name = "内蔵画面" if (g.x(), g.y()) in inside else f"画面{n}" if not model or model.startswith("\\\\") or "PnP" in model else model
        key = "|".join((s.manufacturer(), model, s.serialNumber()))
        seen[key] = seen.get(key, 0) + 1
        if seen[key] > 1:                         # 見分けのつかない同じ型が並ぶときは、左からの順
            key = f"{key}#{seen[key]}"
        box = QRect(g.topLeft(), (g.size().toSizeF() * s.devicePixelRatio()).toSize())
        out.append(Monitor(key, name, g, box, s is first or s == first, round(hypot(size.width(), size.height()) / 25.4), inside=(g.x(), g.y()) in inside, tall=size.height() / 10))
    names = [m.name for m in out]
    for n, m in enumerate(out):                   # 名前が同じ画面には、左からの番号を付ける
        if names.count(m.name) > 1:
            m.name += f" {names[:n + 1].count(names[n])}"
    main = next((m for m in out if m.main), None)
    for m in out:
        m.side = "" if m.main or not main else side_of(m.box, main.box)
    return out


OUTER = ("logi", "logicool", "c270", "c310", "c505", "c920", "c922", "c930", "c980", "brio", "streamcam", "elgato", "facecam", "anker", "razer", "kiyo", "obsbot", "insta360", "elecom", "buffalo", "sanwa", "webcam c", "lifecam", "emeet", "nexigo", "ugreen", "aukey", "osmo", "modern webcam", "dell webcam", "hp 320")
INNER = ("integrated", "built-in", "builtin", "internal", "内蔵", "easycamera", "truevision", "front")


def unsure(mons, camera):
    """カメラがどの画面の上にあるか、名前からは決めきれないか。"""
    low = camera.lower()
    return bool(camera) and len(mons) > 1 and any(m.inside for m in mons) and not any(x in low for x in OUTER + INNER)


def home(mons, camera, spot=""):
    """カメラが付いている画面。本人が選んだ画面(spot)がつながっていれば、それ。内蔵画面があれば、外付けと分かる名前のカメラでないかぎり、内蔵画面とみなす。"""
    told = next((m for m in mons if spot and m.key == spot), None)
    if told:
        return told
    inner = next((m for m in mons if m.inside), None)
    if inner and not any(x in camera.lower() for x in OUTER):
        return inner
    return next((m for m in mons if m.main), mons[0] if mons else None)


def covered(mons, saved):
    """隠すモニターの印。選んでいないモニターは、メイン以外なら隠す。隠す物が1つもない状態にはしない。"""
    pick = {m.key for m in mons if saved.get(m.key, not m.main)}
    return pick or {m.key for m in mons if not m.main} or {m.key for m in mons}


# ---- カメラ(DirectShow)。OpenCVの番号と同じ順に並ぶ ----
class Guid(ctypes.Structure):
    _fields_ = [("a", c_ulong), ("b", ctypes.c_ushort), ("c", ctypes.c_ushort), ("d", ctypes.c_ubyte * 8)]

    def __init__(self, text):
        super().__init__()
        ctypes.oledll.ole32.CLSIDFromString(c_wchar_p(text), byref(self))


class Variant(ctypes.Structure):
    _fields_ = [("vt", ctypes.c_ushort), ("pad", ctypes.c_ushort * 3), ("text", c_void_p), ("more", c_void_p)]


def call(obj, slot, types, *args):
    """COMの部品の、slot番目の働きを呼ぶ。"""
    table = ctypes.cast(obj, POINTER(POINTER(c_void_p))).contents
    return ctypes.WINFUNCTYPE(c_long, c_void_p, *types)(table[slot])(obj, *args)


def release(obj):
    if obj:
        call(obj, 2, ())


def cameras():
    """[(印, 名前)]。調べられないときは None、1台もないときは空。"""
    ole, aut = ctypes.windll.ole32, ctypes.windll.oleaut32
    aut.SysFreeString.argtypes = [c_void_p]
    ole.CoTaskMemFree.argtypes = [c_void_p]
    began = ole.CoInitializeEx(None, 2) >= 0
    maker, each, out = c_void_p(), c_void_p(), []
    try:
        create = Guid("{62BE5D10-60EB-11d0-BD3B-00A0C911CE86}")
        if ole.CoCreateInstance(byref(create), None, 1, byref(Guid("{29840822-5B84-11D0-BD3B-00A0C911CE86}")), byref(maker)) < 0:
            return None
        got = call(maker, 3, (c_void_p, c_void_p, c_ulong), byref(Guid("{860BB310-5D01-11d0-BD3B-00A0C911CE86}")), byref(each), 0)
        if got < 0:
            return None
        while each:
            one, bag, path = c_void_p(), c_void_p(), c_void_p()
            if call(each, 3, (c_ulong, c_void_p, c_void_p), 1, byref(one), None) != 0:
                break
            key, name = "", ""
            if call(one, 20, (c_void_p, c_void_p, c_void_p), None, None, byref(path)) >= 0 and path:
                key = ctypes.wstring_at(path.value)
                ole.CoTaskMemFree(path)
            if call(one, 9, (c_void_p, c_void_p, c_void_p, c_void_p), None, None, byref(Guid("{55272A00-42CB-11CE-8135-00AA004BB851}")), byref(bag)) >= 0:
                v = Variant(vt=8)
                if call(bag, 3, (c_wchar_p, c_void_p, c_void_p), "FriendlyName", byref(v), None) >= 0 and v.vt == 8 and v.text:
                    name = ctypes.wstring_at(v.text)
                    aut.SysFreeString(v.text)
            release(bag)
            release(one)
            out.append((key or f"#{len(out)}", name or f"カメラ {len(out) + 1}"))      # 番号がずれないよう、読めない物も数える
        return out
    except OSError:
        return None
    finally:
        release(each)
        release(maker)
        if began:
            ole.CoUninitialize()


def real(key):
    """本物の機器か。配信ソフトなどの仮想カメラは「sw」になる。"""
    return not key.startswith("@device:sw")


def twin(cams, saved, name):
    """選んだカメラが一覧になく、同じ名前の本物のカメラが1台だけあれば、その印。差し口を替えると、印だけが変わる物がある。"""
    same = [k for k, n in cams or [] if name and n == name and real(k)]
    return same[0] if saved and saved not in [k for k, _ in cams or []] and len(same) == 1 else ""


def choose(cams, saved):
    """使うカメラの番号。選んだ物があればそれ、なければ本物のカメラの先頭。仮想カメラは、選ばれたときだけ使う。"""
    if not cams:
        return None
    keys = [k for k, _ in cams]
    return keys.index(saved) if saved in keys else next((i for i, k in enumerate(keys) if real(k)), None)
