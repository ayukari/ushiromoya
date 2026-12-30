"""顔を見つける、視線を読む、本人か照合する部品を公式の配布元から取る。"""
import hashlib
import urllib.request
from pathlib import Path

FILES = {
    "face_landmarker.task": ("https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task", "64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff"),
    "glintr100.onnx": ("https://huggingface.co/fal/AuraFace-v1/resolve/af6d057c9b0ec4071d4c49c80e3539258798b609/glintr100.onnx", "a7933ea5330113b01c9b60351d8f4c33003f145d8470ac5f0e52ee2effe25c60"),
}
folder = Path(__file__).parent / "models"


def right(name):
    """手元の物が、配布元の物と同じか。中身から計算した値(SHA-256)で比べる。"""
    path = folder / name
    return path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == FILES[name][1]


def main():
    folder.mkdir(exist_ok=True)
    for name, (url, sha) in FILES.items():
        if right(name):
            continue
        data = urllib.request.urlopen(url, timeout=60).read()
        if hashlib.sha256(data).hexdigest() != sha:
            raise SystemExit(f"{name} の中身が、確かめた物と違います。取り込みを中止しました")
        (folder / name).write_bytes(data)
        print("取得しました:", name)


if __name__ == "__main__":
    main()
