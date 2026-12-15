# -*- coding: utf-8 -*-
"""Headless test: runs core.separate() for each mode / model on a synthetic song and checks the stems.

Run from the app folder:  venv\\Scripts\\python.exe test\\run_test.py
(needs the models: run install.bat first)
"""
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import numpy as np  # noqa: E402
import soundfile as sf  # noqa: E402

import core  # noqa: E402

mix = os.path.join(HERE, "test_mix.wav")
if not os.path.exists(mix):
    import make_test_audio

    v, m, sr = make_test_audio.make()
    sf.write(os.path.join(HERE, "test_mix_TRUE_vocals.wav"), v, sr)
    sf.write(os.path.join(HERE, "test_mix_TRUE_music.wav"), m, sr)
    sf.write(mix, v + m, sr)
tv, _ = sf.read(os.path.join(HERE, "test_mix_TRUE_vocals.wav"), dtype="float32")
tm, _ = sf.read(os.path.join(HERE, "test_mix_TRUE_music.wav"), dtype="float32")
mi = sf.info(mix)


def sdr(ref, est):
    n = min(len(ref), len(est))
    ref, est = ref[:n], est[:n]
    return 10 * np.log10(np.sum(ref ** 2) / (np.sum((ref - est) ** 2) + 1e-12))


cases = [("ins", "roformer", ["MP3", "FLAC"]), ("voc", "roformer", []), ("both", "hp2", []), ("both", "hp5", [])]
for mode, model, extra in cases:
    t0 = time.time()
    r = core.separate(mix, mode, model, "none", "none", extra, core.Job())
    print(f"\n=== {mode} / {model} / {time.time() - t0:.1f}s")
    print("\n".join(r["log"]))
    for k, p in r["stems"].items():
        x, sr = sf.read(p, dtype="float32")
        ref = tv if k == "vocals" else tm
        print(f"  {k}: {x.shape} sr={sr} rms={np.sqrt(np.mean(x ** 2)):.4f} SDR vs truth={sdr(ref, x):.1f} dB")
        assert sr == mi.samplerate and x.shape[0] == mi.frames and x.ndim == 2 and x.shape[1] == 2
        assert np.sqrt(np.mean(x ** 2)) > 1e-3
print("\nALL OK")
