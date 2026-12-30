"""mediapipeの通信を止める。
この部品には、使われ方をGoogleへ送る仕組みが入っていて、公式の切り方がない。
そこで、送る関数だけを必ず失敗する関数に差し替え、ネットにつながっていないPCと同じ状態にする。変わるのはこのソフトの中だけ。"""
import ctypes
from ctypes import wintypes

NET = {"wininet.dll", "winhttp.dll", "ws2_32.dll", "wsock32.dll", "urlmon.dll"}
SEND = {"HttpSendRequestA", "HttpSendRequestW", "HttpSendRequestExA", "HttpSendRequestExW", "InternetOpenUrlA", "InternetOpenUrlW"}
HARMLESS = {"InternetOpenA", "InternetOpenW", "InternetCloseHandle", "InternetConnectA", "InternetConnectW", "HttpOpenRequestA", "HttpOpenRequestW",
            "HttpAddRequestHeadersA", "HttpAddRequestHeadersW", "HttpQueryInfoA", "HttpQueryInfoW", "InternetReadFile", "InternetReadFileExA",
            "InternetReadFileExW", "InternetQueryDataAvailable", "InternetSetOptionA", "InternetSetOptionW", "InternetQueryOptionA", "InternetQueryOptionW",
            "InternetSetStatusCallbackA", "InternetSetStatusCallbackW", "InternetSetStatusCallback", "InternetWriteFile", "HttpEndRequestA", "HttpEndRequestW",
            "InternetCrackUrlA", "InternetCrackUrlW", "InternetGetLastResponseInfoA", "InternetGetLastResponseInfoW"}      # 送る関数が失敗すれば、外へは出ない


TALKS = "外へ送らないようにする準備ができないため、始めません。\nこのソフトのファイルが壊れているかもしれません。\n終了し、ZIPからフォルダごと取り出し直してください。\n直らなければ、BOOTHのメッセージで知らせてください。"


class Trouble(RuntimeError):
    """使う人に、そのまま見せてよい文を持つ失敗。"""


def imports(base):
    """読み込まれた部品が使う通信の関数を (名前, 番地の置き場所) で返す。"""
    u32 = lambda at: ctypes.c_uint32.from_address(at).value
    u64 = lambda at: ctypes.c_uint64.from_address(at).value
    at = base + u32(base + u32(base + 0x3C) + 24 + 112 + 8)               # 取り込み表(64ビット)
    while u32(at + 12):
        if ctypes.string_at(base + u32(at + 12)).decode("ascii", "replace").lower() in NET:
            name, slot = base + u32(at), base + u32(at + 16)
            while u64(name):
                yield (f"#{u64(name) & 0xFFFF}" if u64(name) >> 63 else ctypes.string_at(base + u64(name) + 2).decode("ascii", "replace")), slot
                name, slot = name + 8, slot + 8
        at += 20


def hush(lib):
    """送る関数を塞ぐ。知らない通信の関数があったり、塞げなかったりしたら、見張りを始めない。黙って送ることはしない。"""
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.VirtualProtect.argtypes = [ctypes.c_void_p, ctypes.c_size_t, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    never = ctypes.cast(k.IsDebuggerPresent, ctypes.c_void_p).value       # ふだん 0(ここでは「失敗」)を返す関数
    found, old = list(imports(lib._handle)), wintypes.DWORD()
    send = [slot for name, slot in found if name in SEND]
    if not send or any(name not in SEND | HARMLESS for name, _ in found):
        raise Trouble(TALKS)
    for slot in send:
        if not k.VirtualProtect(slot, 8, 4, ctypes.byref(old)):
            raise Trouble(TALKS)
        ctypes.c_uint64.from_address(slot).value = never
        k.VirtualProtect(slot, 8, old.value, ctypes.byref(old))
