# -*- coding: utf-8 -*-
"""Downloads the separation models into models\\ and ffmpeg into bin\\ (run by install.bat; safe to run again).

Files that are already there are skipped. Downloads go to <name>.part first and are renamed when complete,
so an interrupted download just starts that file again next time.
"""
import os
import shutil
import sys
import time
import urllib.request
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODELS = os.path.join(ROOT, "models")
BIN = os.path.join(ROOT, "bin")

UVR5 = "https://huggingface.co/lj1995/VoiceConversionWebUI/resolve/main/uvr5_weights/"
MODEL_FILES = [
    # (file name, url)  — weights are downloaded from their original hosts, not redistributed here
    ("model_bs_roformer_ep_317_sdr_12.9755.ckpt",
     "https://github.com/TRvlvr/model_repo/releases/download/all_public_uvr_models/"
     "model_bs_roformer_ep_317_sdr_12.9755.ckpt"),
    ("HP2_all_vocals.pth", UVR5 + "HP2_all_vocals.pth"),
    ("HP5_only_main_vocal.pth", UVR5 + "HP5_only_main_vocal.pth"),
    ("VR-DeEchoDeReverb.pth", UVR5 + "VR-DeEchoDeReverb.pth"),
]
FFMPEG_ZIP = "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip"


def fetch(url, dest):
    part = dest + ".part"
    req = urllib.request.Request(url, headers={"User-Agent": "audio-separator-installer"})
    with urllib.request.urlopen(req, timeout=60) as r, open(part, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        done, t0, last = 0, time.time(), 0.0
        while True:
            buf = r.read(1 << 20)
            if not buf:
                break
            f.write(buf)
            done += len(buf)
            now = time.time()
            if now - last > 0.5:
                last = now
                mb, speed = done / 2**20, done / 2**20 / max(0.1, now - t0)
                pct = f"{done * 100 / total:5.1f}%  " if total else ""
                sys.stdout.write(f"\r    {pct}{mb:8.1f} MB  {speed:6.1f} MB/s ")
                sys.stdout.flush()
    if total and done != total:
        raise IOError(f"incomplete download ({done} of {total} bytes)")
    os.replace(part, dest)
    sys.stdout.write("\n")


def main():
    os.makedirs(MODELS, exist_ok=True)
    os.makedirs(BIN, exist_ok=True)
    failed = []
    for name, url in MODEL_FILES:
        dest = os.path.join(MODELS, name)
        if os.path.exists(dest):
            print(f"[ok]   models\\{name}")
            continue
        print(f"[get]  models\\{name}")
        try:
            fetch(url, dest)
        except Exception as e:
            print(f"\n[fail] {name}: {e}")
            failed.append(name)

    if all(os.path.exists(os.path.join(BIN, x)) for x in ("ffmpeg.exe", "ffprobe.exe")):
        print("[ok]   bin\\ffmpeg.exe, bin\\ffprobe.exe")
    else:
        print("[get]  ffmpeg (BtbN FFmpeg-Builds, win64 gpl)")
        zpath = os.path.join(BIN, "ffmpeg.zip")
        try:
            fetch(FFMPEG_ZIP, zpath)
            with zipfile.ZipFile(zpath) as z:
                for member in z.namelist():
                    base = member.rsplit("/", 1)[-1].lower()
                    if base in ("ffmpeg.exe", "ffprobe.exe"):
                        with z.open(member) as src, open(os.path.join(BIN, base), "wb") as dst:
                            shutil.copyfileobj(src, dst)
            os.remove(zpath)
        except Exception as e:
            print(f"\n[fail] ffmpeg: {e}")
            failed.append("ffmpeg")

    if failed:
        print("\nSome downloads failed: " + ", ".join(failed) + ". Check the internet connection and run install.bat again.")
        return 1
    print("\nAll models and ffmpeg are ready.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
