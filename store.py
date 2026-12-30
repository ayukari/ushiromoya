"""設定と反応の記録。どちらもこのPCの中だけに置く。"""
import csv
import re
import shutil
import time
import json
import math
import os
from dataclasses import asdict, dataclass, field, fields
from datetime import datetime
from pathlib import Path

DATA = Path(__file__).parent / "data"
HEAD = ["時刻", "種類", "待ち秒数", "視線の範囲"]          # 映った人の顔の大きさや向きは残さない


@dataclass
class Prefs:
    hold: float = 1.5            # 何秒見られたら反応するか
    yaw: float = 15.0            # 「見ている」とみなす左右の角度
    hide: dict = field(default_factory=dict)     # モニターの印 → 隠すか。書いていない物は、メイン以外なら隠す
    need_live: bool = True
    camera: str = ""             # カメラの印。空なら、つながっている本物のカメラの先頭
    camera_name: str = ""        # 選んだカメラの名前。差し口を替えても、同じ物と分かるように
    spots: dict = field(default_factory=dict)    # カメラの印 → そのカメラが上に付いている画面の印。書いていなければ、名前から決める
    seats: dict = field(default_factory=dict)    # 「カメラの名前@画面の印」 → 画面の印。家と会社など、選んだことのある組を古い順に
    pairs: dict = field(default_factory=dict)    # 同じ名前の物が2台以上つながっていたことのある、カメラの名前
    autostart: bool = False      # 開いたらすぐ見張る
    told_tray: bool = False      # 閉じても動き続けることを、もう知らせたか

    RANGE = {"hold": (0.5, 4.0), "yaw": (8.0, 35.0)}      # この外の値では、反応しなくなる
    locked = False               # 設定を、ほかのソフトが使っていて読めなかった
    touched = set()              # 読めない間に、本人が変えた項目
    picked = set()               # 読めない間に、本人が押した画面
    merged = False               # 前の設定を読めたので、重ねた。画面に出し直す
    unsaved = False              # 直した設定を書けなかった
    broken = False               # 設定を読めず、初めの状態に戻した(型を書かないので、保存はされない)

    @classmethod
    def load(cls):
        cls.locked = cls.unsaved = cls.merged = False
        try:
            p = cls._load()
        except Exception:                         # 桁あふれなど、思わぬ壊れ方でも開けるように
            cls.broken, p = True, cls()
        cls.touched, cls.picked = set(), set()
        if cls.broken and not cls.locked:         # 読めた分で書き直す。開くたびに同じ知らせを出さない。前の物は settings.bad に残す
            try:
                shutil.copyfile(DATA / "settings.json", DATA / BAD)
                p.save()
            except OSError:                       # 壊れた物が残るので、次に開いたときも知らせる
                cls.unsaved = True
        return p

    @classmethod
    def _load(cls):
        try:
            for n in range(5):                    # ウイルス対策や同期のソフトが、一瞬つかんでいることがある
                try:
                    text = (DATA / "settings.json").read_text("utf-8-sig")
                    break
                except FileNotFoundError:
                    raise
                except OSError:
                    if n == 4:
                        raise
                    time.sleep(0.1)
            raw = json.loads(text)
        except FileNotFoundError:
            return cls()
        except OSError:                           # ほかのソフトが使っているだけかもしれない。書き直さない
            p = cls()
            cls.broken = cls.locked = True
            return p
        except ValueError:
            cls.broken = True
            return cls()
        p = cls()
        for f in fields(cls):
            v = raw.get(f.name) if isinstance(raw, dict) else None
            now = getattr(p, f.name)
            low, high = cls.RANGE.get(f.name, (None, None))
            if (type(v) is type(now) or isinstance(now, float) and type(v) is int) and (low is None or math.isfinite(v) and low <= v <= high):
                setattr(p, f.name, v)
            elif v is not None or not isinstance(raw, dict):
                cls.broken = True
        good = {k: v for k, v in p.hide.items() if type(v) is bool}
        cls.broken |= len(good) < len(p.hide)
        p.hide = good
        for name, kind in (("spots", str), ("seats", str), ("pairs", bool)):
            all_, good = getattr(p, name), {k: v for k, v in getattr(p, name).items() if type(v) is kind}
            cls.broken |= len(good) < len(all_)
            setattr(p, name, good)
        return p

    def __setattr__(self, name, value):
        if Prefs.locked:
            Prefs.touched.add(name)
        super().__setattr__(name, value)

    def save(self):
        if Prefs.locked:                          # 読めないまま始めた。前の設定に、変えた所だけを重ねる
            was, Prefs.locked = Prefs.broken, False
            old = Prefs._load()
            if Prefs.locked:
                raise OSError("設定を読めません")
            Prefs.broken = was
            for f in fields(self):
                mine, before = getattr(self, f.name), getattr(old, f.name)
                if f.name not in Prefs.touched:
                    setattr(self, f.name, before)
                elif f.name == "hide":
                    self.hide = {**before, **{k: v for k, v in mine.items() if k in Prefs.picked or k not in before}}
                elif f.name in ("spots", "seats", "pairs"):
                    setattr(self, f.name, {**before, **mine})
            Prefs.merged = True
        DATA.mkdir(exist_ok=True)
        spare = DATA / "settings.new"             # 書きかけで切れても、前の設定が残るように
        try:
            spare.write_text(json.dumps(asdict(self), indent=1), "utf-8")      # カメラの名前に壊れた文字があっても書けるよう、英数字だけにする
            os.replace(spare, DATA / "settings.json")
        finally:
            spare.unlink(missing_ok=True)


BAD = "settings.bad"                      # 壊れていた設定の控え
SPOILT = "反応の記録(読めない物).csv"


class Log:
    def __init__(self):
        self.path = DATA / "反応の記録.csv"
        self.kept = []               # 書けなかった行。次に書けたときに足す
        self.known = None            # (日付, 回数, 最後の時刻)。毎回全部を読み直さないため
        self.seen = None             # 最後に読めた、今日の行。いまだけ読めないときに使う

    def add(self, kind, prefs):
        self.known = None
        self.kept.append([datetime.now().strftime("%Y-%m-%d %H:%M:%S"), kind, prefs.hold, prefs.yaw])
        self.flush()

    def flush(self):
        """まだ書けていない行を書く。Excelで開いている間などは書けないので、次の反応か、終わるときにまた試す。"""
        if not self.kept:
            return
        try:
            DATA.mkdir(exist_ok=True)
            try:
                raw = self.path.read_bytes()
                code = self._read()[1]
                gap = "" if not raw or raw.endswith(b"\n") else "\r\n"     # 最後の行が切れていても、次の行をつなげない
            except FileNotFoundError:
                raw, code, gap = b"", "utf-8", ""
            except csv.Error:                    # 壊れて読めない物は、別の名前で残して、新しく始める
                os.replace(self.path, DATA / SPOILT)
                raw, code, gap = b"", "utf-8", ""
            new = not raw
            with self.path.open("a", newline="", encoding="utf-8-sig" if new else code) as fp:
                fp.write(gap)
                csv.writer(fp).writerows(([HEAD] if new else []) + self.kept)
            if self.seen is not None:
                self.seen += self.kept
            self.kept = []
        except Exception:                        # 何があっても、見張りは止めない
            pass

    def _read(self):
        """記録の行と、文字の形式。ほかのソフトで保存し直した物でも読む。"""
        raw = self.path.read_bytes()
        rows = lambda text: [r for line in text.splitlines() for r in csv.reader([line])]      # 1行ずつ。閉じない「"」があっても、次の行を巻き込まない
        for code in ("utf-8-sig", "cp932"):
            try:
                return rows(raw.decode(code)), code.replace("-sig", "")
            except (UnicodeDecodeError, csv.Error):
                pass
        return rows(raw.decode("utf-8", "replace").replace("\0", "")), "utf-8"

    def today(self):
        """今日の反応の回数(誤反応を除く)と、最後の時刻。いまだけ読めないときの回数は None。"""
        day, times, undone = datetime.now().strftime("%Y-%m-%d"), [], []
        if self.known and self.known[0] == day:
            return self.known[1:]
        rows, sure, now = [], True, []
        try:
            rows = self._read()[0]
        except FileNotFoundError:
            pass
        except OSError:                              # ほかのソフトが使っていて、いまだけ読めない。前に読めた分に足して数え、次にまた読む
            if self.seen is None:
                return None, None
            rows, sure = self.seen, False
        except (ValueError, csv.Error):
            pass
        for at, r in enumerate(rows + self.kept):
            m = re.match(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2}) +(\d{1,2}):(\d\d)", r[0]) if len(r) > 1 else None     # Excelで保存し直すと 2026/1/5 9:05 になる
            if m and "{}-{:0>2}-{:0>2}".format(*m.groups()) == day:
                now += [r] if at < len(rows) else []
                if r[1] == "反応":
                    times.append(m[4].zfill(2) + ":" + m[5])
                elif r[1] == "誤反応" and times:
                    undone.append(times.pop())       # 取り消したのは、いちばん新しい反応
                elif r[1] == "取り消し" and undone:
                    times = sorted(times + [undone.pop()])
        found = day, len(times), times[-1] if times else None
        if sure:
            self.known, self.seen = found, now
        return found[1:]

    def left(self):
        """記録が残っているか。"""
        return any((DATA / name).exists() for name in (self.path.name, SPOILT, BAD, "不具合.txt"))

    def clear(self):
        self.known = self.seen = None
        for name in (self.path.name, SPOILT, BAD, "不具合.txt"):
            (DATA / name).unlink(missing_ok=True)
            if name == self.path.name:               # 消せなかったら、書けていない行も残す
                self.kept = []
