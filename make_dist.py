"""別のPCでそのまま開ける形を「配布版」に作る。Pythonの入っていないPCでも動く。
この中にある物だけを写すので、登録した顔、反応の記録、設定、写真は入らない。"""
import base64
import csv
import hashlib
import py_compile
import re
import shutil
import subprocess
import sys
import sysconfig
import zipfile
from importlib.metadata import metadata, version
from pathlib import Path
from get_models import FILES, right

HERE = Path(__file__).parent
NAME, VERSION = "うしろもや", "体験版0.4"
ROOT = Path(sys.argv[1])             # 組み立てる場所。パスが長すぎると写せないので、短い所にする
OUT = ROOT / NAME
BASE, SITE = Path(sys.base_prefix), Path(sysconfig.get_paths()["purelib"])
CODE = ["app.py", "camera.py", "devices.py", "gaze.py", "live.py", "look.py", "mist.py", "owner.py", "quiet.py", "steady.py", "store.py", "vision.py"]
MODELS = ["face_landmarker.task", "glintr100.onnx"]
# mediapipe が名簿に載せていても、このソフトでは読まれない部品(グラフ、絵、文字の部品など)は入れない。古い部品の弱点を、配る物に残さないため
PARTS = ["numpy", "numpy.libs", "shiboken6", "cv2", "mediapipe", "certifi"]
LISTED = ["numpy", "PySide6_Essentials", "shiboken6", "opencv-contrib-python", "mediapipe", "certifi"]
DLLS = ["_bz2.pyd", "_ctypes.pyd", "_lzma.pyd", "_queue.pyd", "_wmi.pyd", "libffi-8.dll"]       # 通信(_socket、_ssl)と、使わない部品は入れない
QT = ["__init__.py", "_config.py", "_git_pyside_version.py", "QtCore.pyd", "QtGui.pyd", "QtWidgets.pyd", "Qt6Core.dll", "Qt6Gui.dll", "Qt6Widgets.dll", "Qt6Svg.dll",
      "plugins/platforms/qwindows.dll", "plugins/platforms/qoffscreen.dll", "plugins/styles", "plugins/imageformats/qsvg.dll", "plugins/imageformats/qico.dll", "plugins/iconengines"]
APACHE = next(f for f in SITE.glob("absl_py-*.dist-info/**/LICENSE") if f.is_file())        # Apache 2.0の全文
SKIP = shutil.ignore_patterns("__pycache__", "*.pyi", "tests", "test", "opencv_videoio_ffmpeg*.dll", "sample_data", "include")
LAUNCH = r'''
using System; using System.IO; using System.Reflection; using System.Runtime.InteropServices; using System.Windows.Forms;
[assembly: AssemblyTitle("%NAME%")] [assembly: AssemblyProduct("%NAME%")] [assembly: AssemblyFileVersion("0.4.0.0")]
static class Start {
  [DllImport("kernel32", CharSet = CharSet.Unicode)] static extern bool SetDllDirectory(string path);
  [DllImport("python312.dll", CallingConvention = CallingConvention.Cdecl)]
  static extern int Py_Main(int argc, [MarshalAs(UnmanagedType.LPArray, ArraySubType = UnmanagedType.LPWStr)] string[] argv);
  [STAThread] static int Main(string[] extra) {
    string home = AppDomain.CurrentDomain.BaseDirectory, runtime = Path.Combine(home, "runtime"), app = Path.Combine(home, "app", "app.py");
    if (!File.Exists(Path.Combine(runtime, "python312.dll")) || !File.Exists(app)) {
      MessageBox.Show("必要なファイルが見つかりません。\nZIPの中から直接開かず、フォルダごと取り出してから開いてください。", "%NAME%"); return 1; }
    SetDllDirectory(runtime);
    var args = new string[6 + extra.Length];
    args[0] = Assembly.GetExecutingAssembly().Location; args[1] = "-X"; args[2] = "utf8"; args[3] = "-B"; args[4] = "-I"; args[5] = app; extra.CopyTo(args, 6);
    return Py_Main(args.Length, args);
  }
}'''.replace("%NAME%", NAME)
README = f"""{NAME}(体験版 0.4)

自分以外の人が画面を見続けたら、選んだモニターにもやをかけるソフトです。

■ はじめに
1. ZIPを右クリックして「すべて展開」を選び、展開先の「Downloads\\うしろもや_体験版0.4」の所を「うしろもや」に書き替えて、「展開」を押してください
　(C:\\Users\\自分の名前\\うしろもや になります)。
　ほかの場所でもかまいませんが、OneDriveで同期されず、このPCのほかの利用者が書き替えられない所にしてください。
　C:\\ のすぐ下や、ほかのドライブに置くと、ほかの利用者が中のファイルを替えたり、記録を読んだりできることがあります。
2. 取り出した中の「{NAME}」フォルダを開き、「{NAME}.exe」を開きます(「.exe」は見えないこともあります)。
　「WindowsによってPCが保護されました」と出たら、作り手の署名がまだないためです。
　BOOTHの配布ページから手に入れたものなら、「詳細情報」→「実行」で開けます。
　ほかの場所で手に入れたものは、開かないでください。
3. 自分の顔を登録して、「見張りを始める」を押します。
体験版に、期間や機能の制限はありません。

「スマート アプリ コントロール」が止めたと出たPCでは、この体験版は開けないことがあります。その場合は使えません。
このソフトのためにWindowsの守りを切ることは、おすすめしません。

■ モニターとカメラ
モニターが2台以上あるときは、初めはメイン以外の画面だけにもやをかけます。メインにもかけるときは、画面の絵を押してください。少なくとも1台にはかかります。
モニターをつなぐと、もやをかける画面が替わることがあります。かからない画面ができたら知らせます(前に「かけない」を選んだ画面は、知らせないことがあります)。つないだあとは、窓の絵で確かめてください。
Windowsの「透明効果」がオフのときや省電力のときは、ぼかしの代わりに灰色で塗りつぶして隠します。
カメラは、内蔵の物ならその画面の上、外付けと分かる名前の物ならメインの画面の上、分からない物は、ノートPCでは内蔵画面の上にある物として見張ります。画面が2台以上なら、始める前に、設定の「カメラ」で確かめてください。
選んだカメラが見つからないと、知らせて、ほかのカメラで見張ります(同じ名前のカメラが1台だけなら、それを選んだ物とみなします。同じ名前を2台つないだことがあるときは、選び直してください)。
カメラの「背景ぼかし」や「自動で人を追う」機能は切ってください。後ろの人を見つけられなくなります。
1台のPCを何人かで使うときは、Windowsの利用者ごとに、自分の名前のフォルダの中へ取り出してください。同じフォルダでは、あとの人の登録が前の人の登録を消します。

■ 必要なもの
64ビットのWindows 10(1809以降)か11(ARM版のWindowsでは試していません)、カメラ1台、空き容量 約1GB(取り出したあとは約590MB)。
見張り中は、メモリを約0.5〜0.7GB使います(人が映ると増えます。始めるときは、一時的に約1GB。体験版0.4、2026-12-30、Ryzen 7 7700XのPC、作り物のカメラで測定)。
Pythonなどを別に入れる必要はありません。
カメラは1920×1080で撮れるものを勧めます。粗いカメラでは、遠い人を見つけにくくなります。
見張り中は、Web会議などほかのソフトがカメラを使えないことがあります。「10分休む」の間もカメラは開いたままなので、会議の前は「止める」を押してください。
見張り中はCPUを使い続けるので、電池の減りが早くなることがあります。ノートPCでの負担と電池の減りは、まだ測っていません。

■ キーボードで使う
Tabで移り、EnterかSpaceで押します。説明が下へ続くときは、上下の矢印で送れます。画面の絵は、左右の矢印で選び、Enterでかける・かけないが替わります。
もやがかかっている間は、Ctrl+Alt+O で10秒だけ開けます。Ctrl+Alt+M は「まちがい」です。
ほかのソフトが同じキーを使っているときは効きません。そのときは、もやの帯にキーの名前が出ません。

■ 画面の見かた
緑は見張り中、赤は見られている、黄は見張れないか見逃しやすい、灰色は見張っていないとき
(止めた、準備中、休み中、もやを開けている間)か、見張れているかを確かめているときです。
準備中と「確かめています」の間は、画面右下のアイコンの3本の帯が、3つの点に替わります。
暗いときはすぐに、自分が映らないときと映像が来ないときは約0.6秒で「確かめています」になり、
続くと黄に替わります。
見張り中の扇の図は、上から見た席です。四角が自分、塗りつぶした丸がこちらを向いている人、
中を塗っていない丸がよそ見の人です。
距離は顔の大きさからの見積もりなので、ずれます。窓が低いときは、図は出ません。

■ できないこと
のぞき見を完全に防ぐものではありません。画面のロックの代わりにもなりません。もやは、だれでもボタンで開けられます。
席を離れるときは、Windowsキー+L で画面をロックしてください。
次のときは反応しないか、遅れます。
・カメラに映らない場所から見られたとき(真後ろの高い所、横の離れた席など)。
　ノートPCは、画面を傾けるとカメラの向きも変わります。自分と後ろの席が映る角度にしてください。大きく開くと(目安は120度より先。計算の値)、自分が映っていても後ろの席は映りません。開きすぎは黄色で知らせますが、気づけないこともあります
・相手がマスクや眼鏡をしているとき、顔が隠れているとき、部屋が暗いとき、逆光のとき、遠いとき
・相手の顔が、カメラの映像の端で2〜3割切れているとき
・離れた人が、ほとんど動かずに見ているとき(目安は2mより先。カメラで変わり、距離は測っていません)
・自分が席を外している間に、遠い人、暗くてはっきり映らない人、自分と似た人が見たとき
・家族や双子など、自分とよく似た人が見たとき(試していません)
・自分が立ってすぐ、同じ席に別の人が座ったとき(反応が数秒、長いと10秒ほど遅れます)
・動きの遅いPCで使っているとき(とても遅いときは、画面に出ます)
・周りに人が多いとき(調べる回数が減り、遅れや見逃しが増えます)
・画面の下のほうや端、横に置いた画面を見られたとき(ノートPCを近くから見られたときも同じです)
・1〜2秒ほど見てはそらす、をくり返されたとき
・相手がとても遠く、小さく映るとき(目安は3mより先。計算で出した距離で、カメラで変わります。数えません)
・見ている人が、横切る人や自分の頭の陰に入ったとき(まだ見ていても、もやがいったん晴れることがあります)
・カメラが途切れている間(もやがかかっていれば、途切れてから20秒ほど残します)
・画面を写真に撮られたとき
もやがかかるまでは、標準の設定で早くて1.5秒です(0.5〜4秒に変えられます)。相手のまばたきや動きを読み取れない間は、近くの人にも反応しません。10秒以上かかることや、反応しないこともあります。その間は見えています。
見出しくらいの大きな文字は、もやをかけても、ぼけた形から読まれることがあります(計算で出した結果です。本物の画面では確かめていません)。
もやがかかっている間も、Windowsの通知やスタートメニューは、もやの上に出ることがあります(まだ確かめていません)。
ほかの人を、本人と間違えることもあります。顔が似ていない人でも起きます。その間は反応しません。
Windowsの「応答不可」や全画面のときは、見張れなくなった知らせが出ないことがあります。ときどき、画面右下のアイコンの色を見てください(緑は見張り中、黄は見張れないか、見逃しやすいとき、灰色で点が3つなら確かめているとき)。
反対に、画面を見ていない人に反応することもあります。向かいの席で自分のPCやスマホを見ている人や、近くで話し相手のほうを見ている人で起きやすいです。そのときは「まちがい」を押すと、止めるか登録し直すまで、その人を無視します(顔が小さくて読めない相手は、その場所だけを、いなくなって1分たつまで)。
眼鏡や部屋の明るさで、結果が変わることがあります。
動画に映った人や写真に反応し、もやが残ることがあります。写真の前に人が重なって動いたときや、手に持って揺らしたときに起きやすいです。人が去っても残るときは、「まちがい」で消せます。
公開の動画での試験(8人、12場面。体験版0.4、2026-12-30、Ryzen 7 7700XのPC)では、反応までの中央の値は、近い人で約1.9秒、遠い人で約2.6秒でした(カメラのほうを見ている人での値で、調整にも使った動画です。別の人では遅くなることがあります)。
一度も調整に使っていない公開の動画の人では(体験版0.4、2026-12-30、Ryzen 7 7700XのPCで測定)、カメラを見ている人(2人)に48回中12回、10秒以内に反応しませんでした。よそ見の人(3人)には、48回中15回反応しました。カメラのすぐ近くを見ていて、どちらとも決められない人(6人)には、180回中144回反応しました。人数が少ないので、目安です。
試したのは、公開の動画に映った人だけです。本物の人が後ろからのぞく試験は、まだしていません。Windows 10のPCでも、まだ試していません。
大事な情報を扱うときは、のぞき見防止フィルムや席選びと合わせて使ってください。

■ 保存するもの(すべてこのPCの中。場所を書いていない物は、このフォルダの app\\data)
・登録した顔の特徴の数値(暗号化。ほかのPCや、このPCのほかの利用者には読めません。自分が動かすほかのソフトからは守れません)
・反応した時刻、そのときの設定(待つ秒数と、反応する顔の向き)、「まちがい」や「取り消す」を押したこと(暗号化はしません。消すまで残ります)
・設定(モニターの型番と製造番号、カメラを見分ける番号を含みます。壊れて読めなかったときは、前の設定も残ります)
・反応の記録が壊れて読めなかったときは、前の記録(別の名前で残し、設定の「消す」で消えます)
・不具合が起きたときの記録
・ソフトが動いている間だけ置く印(app\\data と、Windowsの一時フォルダ)
・「動作確認.bat」の結果(app の中)
・PCに入っている書体(フォント)の一覧(前の版から data を写したときだけ。いまの版は作りません)
カメラに映った周りの人の顔も、自分かどうかを見分けるため、数値にして比べます。
この数値は、映っている間と、その後の長くて十数秒だけ、メモリに置きます。もやをかけた相手の分は、晴れてから1分まで置きます。「まちがい」を押した相手の分は、見張りを止めるか、登録し直しが済むまで置きます。
どちらもファイルには残しません。使い終わると上書きして消しますが、ソフトを終えるまで、メモリに跡が残ることがあります。
PCの揺れを測るため、縮めた白黒の絵を1枚、見張りと顔の登録の間だけメモリに置きます。見つけた顔は塗りつぶします。
カメラの映像は保存も送信もしません。このソフトは、外へ何も送りません。
急に止まったとき、Windowsが自分のエラー報告を送ることがあります(Windowsの設定によります)。メモリの中身は含めないように頼んでいますが、確かめきれていません。
作り手にも届きません。登録した顔、反応と不具合の記録は、設定から消せます。
このフォルダをOneDriveなどが同期する場所に置くと、上の物もそこへ送られます。同期しない場所(C:\\Users の下の、自分の名前のフォルダなど)に置いてください。デスクトップが同期されているPCもあります。

■ 利用のきまり
・個人でも仕事でも使えます。
・ZIPやフォルダを、ほかの人に配ったり売ったりしないでください。
  ただし、licensesフォルダにある部品は、それぞれの決まりに従って扱えます。
・人をこっそり見張る目的には使わないでください。
・会社や店などの仕事で使うときは、映った人の顔の扱いに責任を負うのは、
  使う会社や店(個人事業主なら本人)です。
  使う目的と、カメラで顔を見分けることを、先に周りの人や社員に知らせてください。
・場所の持ち主に断られたら、使わないでください。周りの人に聞かれたら、画面を見る人がいるかを調べていて、映像は残していないと伝えてください。
・体験版です。動作は保証しません。使ったことで起きた損害には、
  作り手の故意や重い過失による場合を除いて、責任を負えません。

■ 終わるとき
設定のいちばん下の「終了」を押します。見張り中は、窓を閉じても見張りが続きます。
窓を出すときは、画面右下の「^」の中の、うしろもやのアイコンを押してください。

■ 使うのをやめるとき
先に、設定で「自分の顔」と「反応と不具合の記録」を消してください(フォルダを捨てるだけだと、ごみ箱に残ります)。
そのあと終了して、このフォルダを捨ててください。
ソフトが急に止まったときは、Windowsの一時フォルダに小さな印(ushiromoya.lock)が残ることがあります。

■ 新しい版にするとき
先に、前のうしろもやを、設定のいちばん下の「終了」で終えてください。見張り中は、窓を閉じても動き続けています。
前の app\\data フォルダを、新しい版の app の中へ写すと、登録と設定を引き継げます。
写したら、古いフォルダは捨ててください。登録した顔と記録が残っているためです。

■ 自分に反応するとき
自分に何度も反応するときは、設定の「登録し直す」で、いつもの席と明るさで登録してください。
「まちがい」は、ポスターや、画面を見ていない人に反応したときに押すボタンです。ボタンは、もやが晴れて1分たつと消えます(その人を無視するのは、止めるか登録し直すまでです)。

■ 動かないとき
「動作確認.bat」を開くと、結果が app\\動作確認.txt に出ます(書き込めない場所では、窓に出ます)。
その内容を添えて、BOOTHのメッセージで知らせてください。顔や映像は含まれません。送る前に、中身を見てください。
送ってもらった内容は、不具合を直すためだけに使い、済んだら消します。

■ 安全の問題(脆弱性)を見つけたとき
BOOTHのメッセージに「安全の問題」と書いて、知らせてください。直すまで、くわしい中身の公開は待ってください。
IPA(情報処理推進機構)へ届けることもできます。直すのは、いちばん新しい版だけです。直すのをやめるときは、配布ページで知らせます。

使っている部品と権利は licenses フォルダにあります。版は「部品の一覧.txt」にあります。
"""


def copy(src, dst):
    if src.is_dir():
        shutil.copytree(src, dst, ignore=SKIP)
    else:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)


def ready(folder):
    """プログラムを、読み込みやすい形(.pyc)にも直しておく。ないと、開くたびと始めるたびに全部を訳し直し、遅いPCほど待たせる。
    ZIPから出すとファイルの時刻が変わるので、時刻でなく中身で確かめる形にする(使う人が部品を入れ替えたら、入れ替えた物が動く)。
    中に書く場所の名前は、作ったPCのフォルダが残らないよう短くする。"""
    n = 0
    for f in folder.rglob("*.py"):
        try:
            py_compile.compile(str(f), dfile=f.relative_to(folder).as_posix(), doraise=True, invalidation_mode=py_compile.PycInvalidationMode.CHECKED_HASH)
            n += 1
        except py_compile.PyCompileError:            # 使わない見本など。元のままで動く
            pass
    return n


def lost():
    """部品の名簿(RECORD)にあるのに、元のフォルダにないか、中身(SHA-256)が違う物(cv2は、2つの名簿が同じファイルを載せているので、どちらかと同じならよい)。消えたまま配らないため。.pycは作り直せ、.exeは配らない。"""
    names = {}
    for info in SITE.glob("*.dist-info/RECORD"):
        for row in csv.reader(info.read_text("utf-8").splitlines()):
            if row and not row[0].endswith((".pyc", ".exe")):
                names.setdefault(row[0], set()).add(row[1])
    same = lambda f, marks: "" in marks or "sha256=" + base64.urlsafe_b64encode(hashlib.sha256(f.read_bytes()).digest()).decode().rstrip("=") in marks
    return [name for name, marks in names.items() if not (SITE / name).exists() or not same(SITE / name, marks)]


def listing():
    """入れた部品の名前と版の一覧。弱点の知らせが出たとき、当てはまるかをすぐ確かめるため。"""
    rows = [("Python", sys.version.split()[0], "https://www.python.org/")]
    rows += [(metadata(n)["Name"], version(n), f"https://pypi.org/project/{n}/") for n in LISTED]
    rows += [(n, "SHA-256 " + sha, url) for n, (url, sha) in FILES.items()]
    return f"{NAME} {VERSION} に入れた部品\n(ほかに、Microsoft Visual C++ の実行用の部品)\n\n" + "".join(f"{a} {b}\n  {c}\n" for a, b, c in rows)


def main():
    if OUT.exists():
        raise SystemExit(f"前の配布版が残っています: {OUT}")
    if lost():
        raise SystemExit(f"元の部品が{len(lost())}個、足りないか違います: {lost()[:5]}")
    if not all(map(right, MODELS)):
        raise SystemExit("顔を読む部品の中身が、確かめた物と違います。get_models.py で取り直してください")
    app, run, site, lic = OUT / "app", OUT / "runtime", OUT / "runtime/site", OUT / "licenses"
    for f in CODE:
        copy(HERE / f, app / f)
    for f in MODELS:
        copy(HERE / "models" / f, app / "models" / f)
    for f in ("arrow.svg", "arrow_dark.svg", "check.svg", "check_dark.svg"):
        copy(HERE / "art" / f, app / "art" / f)
    for f in ("python312.dll", "python3.dll", "vcruntime140.dll", "vcruntime140_1.dll"):
        copy(BASE / f, run / f)
    for f in DLLS:
        copy(BASE / "DLLs" / f, run / "DLLs" / f)
    leave = {"__pycache__", "test", "tests", "idlelib", "ensurepip", "tkinter", "turtledemo", "lib2to3", "site-packages", "venv"}
    with zipfile.ZipFile(run / "python312.zip", "w", zipfile.ZIP_DEFLATED) as z:        # 標準の部品は1つにまとめ、中のパスを短くする
        for f in (BASE / "Lib").rglob("*.py"):
            name = f.relative_to(BASE / "Lib")
            if not leave & set(name.parts):
                z.write(f, name)
                try:                                     # ZIPの中では、訳した物を隣に置く決まり
                    done = py_compile.compile(str(f), str(ROOT / "work.pyc"), name.as_posix(), True, invalidation_mode=py_compile.PycInvalidationMode.CHECKED_HASH)
                    z.write(done, name.with_suffix(".pyc"))
                except py_compile.PyCompileError:
                    pass
    (ROOT / "work.pyc").unlink(missing_ok=True)
    for f in PARTS:
        copy(SITE / f, site / f)
    for f in QT + [x.name for x in (SITE / "PySide6").glob("*") if x.name.lower().startswith(("msvcp", "vcruntime", "concrt", "pyside6.abi3"))]:
        copy(SITE / "PySide6" / f, site / "PySide6" / f)
    for f in (SITE / "PySide6").glob("msvcp*.dll"):                     # ほかの部品も使うので、入口の横にも置く
        copy(f, run / f.name)
    (run / "python312._pth").write_text("python312.zip\nDLLs\nsite\n..\\app\n", "utf-8")          # このPCに入っているPythonとは混ざらない
    print("先に訳した物", ready(app) + ready(site), "個")
    copy(BASE / "LICENSE.txt", lic / "Python.txt")
    for f in ("lgpl-3.0.txt", "gpl-3.0.txt", "Qtに含まれる部品.txt"):                        # Qtの部品の決まり。Python用の包みには入っていない
        copy(HERE / "権利の文書" / f, lic / "PySide6とQt" / f)
    for info in SITE.glob("*.dist-info"):
        if not info.name.lower().startswith(tuple(n.lower().replace("-", "_") + "-" for n in LISTED)):         # 配布版に入れていない部品
            continue
        got = [f for f in info.rglob("*") if f.is_file() and ("licen" in str(f.relative_to(info)).lower() or f.name.upper().startswith(("COPYING", "NOTICE")))]
        part = lic / info.name.split(".dist-info")[0]
        for f in got:                                                   # 同じ名前の文書が何枚もある部品があるので、元の場所を名前に入れる
            copy(f, part / "_".join(p for p in f.relative_to(info).parts if p != "licenses"))
        if not got:
            raise SystemExit(f"権利の文書がありません: {info.name}")
    copy(APACHE, lic / "AuraFace v1" / "LICENSE.txt")
    (lic / "AuraFace v1" / "出どころ.txt").write_text("fal AuraFace-v1 (glintr100.onnx)\nhttps://huggingface.co/fal/AuraFace-v1\nApache License 2.0。中身は変えていません。\n", "utf-8")
    (lic / "はじめに.txt").write_text("PySide6(Qt)はLGPL v3の部品です。runtime\\site\\PySide6 のファイルを入れ替えて使えます。元のソースは https://code.qt.io/ と https://download.qt.io/ にあります。\n"
                                  "この部品を入れ替えるため、また、その不具合を調べるために、このソフトを解析することを認めます。\n"
                                  "顔の検出はGoogleのMediaPipe(Apache 2.0)、本人の照合はfalのAuraFace v1(Apache 2.0)です。\n", "utf-8")
    (lic / "部品の一覧.txt").write_text(listing(), "utf-8-sig")
    (OUT / "はじめに.txt").write_text(README, "utf-8-sig")
    (OUT / "動作確認.bat").write_text(f'@"%SystemRoot%\\System32\\chcp.com" 932>nul\n@echo 確かめています。しばらくかかります。閉じないでください。\n@start "" /wait "%~dp0{NAME}.exe" --check\n@if exist "%~dp0app\\動作確認.txt" start "" "%SystemRoot%\\System32\\notepad.exe" "%~dp0app\\動作確認.txt"\n', "cp932")

    from PIL import Image
    from PySide6.QtGui import QGuiApplication
    import look
    gui = QGuiApplication([])
    work = ROOT / "work"
    work.mkdir(parents=True, exist_ok=True)
    pics = []
    for size in (256, 48, 32, 24, 20, 16):
        look.mark(size, look.GREEN).save(str(work / f"{size}.png"))
        pics.append(Image.open(work / f"{size}.png"))
    pics[0].save(work / "icon.ico", sizes=[p.size for p in pics], append_images=pics[1:])
    (work / "start.cs").write_text(LAUNCH, "utf-8-sig")
    done = subprocess.run([r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe", "/nologo", "/target:winexe", "/platform:x64", "/optimize", "/r:System.Windows.Forms.dll",
                           f"/win32icon:{work / 'icon.ico'}", f"/out:{OUT / (NAME + '.exe')}", str(work / "start.cs")], capture_output=True)
    if done.returncode:
        raise SystemExit(done.stdout.decode("cp932", "replace"))
    out = HERE / f"{NAME}_{VERSION}.zip"
    files = [f for f in OUT.rglob("*") if f.is_file()]
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for f in files:
            z.write(f, f.relative_to(ROOT))
    print("ZIP", round(out.stat().st_size / 1e6), "MB", len(files), "個")
    page = HERE / "販売" / "BOOTHに貼る文章_無料体験版.md"        # 買う人が、手に入れた物を確かめられるよう、配布ページの値も替える
    text, n = re.subn(r"SHA-256: .*", "SHA-256: " + hashlib.sha256(out.read_bytes()).hexdigest(), page.read_text("utf-8"))
    if n != 1:
        raise SystemExit("配布ページの文に、SHA-256 の行がありません")
    page.write_text(text, "utf-8")
    print("できました", round(sum(f.stat().st_size for f in OUT.rglob("*") if f.is_file()) / 1e6), "MB、中でいちばん長いパス", max(len(str(f.relative_to(ROOT))) for f in OUT.rglob("*")), "文字")


main()
