# -*- coding: utf-8 -*-
"""Writes a synthetic 30 s test song: test_mix.wav = test_mix_TRUE_vocals.wav + test_mix_TRUE_music.wav."""
import os

import numpy as np
import soundfile as sf

HERE = os.path.dirname(os.path.abspath(__file__))


def make(sr=44100, secs=30.0, seed=1):
    rng = np.random.default_rng(seed)
    t = np.arange(int(sr * secs)) / sr
    # "vocals": a sung melody with vibrato, harmonics and phrase gaps
    notes = 220 * 2 ** (np.array([0, 2, 4, 5, 7, 5, 4, 2]) / 12)
    f0 = notes[(t // 0.75).astype(int) % len(notes)] * (1 + 0.01 * np.sin(2 * np.pi * 5.5 * t))
    ph = 2 * np.pi * np.cumsum(f0) / sr
    voc = sum(np.sin(k * ph) / k for k in range(1, 8))
    voc *= (np.sin(2 * np.pi * t / 6) > -0.4) * 0.25
    # "music": chords + bass + noisy hi-hat
    chord = sum(np.sin(2 * np.pi * f * t) for f in (130.8, 164.8, 196.0)) * 0.08
    bass = np.sin(2 * np.pi * 65.4 * t) * 0.15 * (0.6 + 0.4 * np.sin(2 * np.pi * 2 * t))
    hat = rng.standard_normal(len(t)) * (np.mod(t, 0.25) < 0.02) * 0.08
    mus = chord + bass + hat
    voc = np.stack([voc, voc * 0.95], 1).astype(np.float32)
    mus = np.stack([mus, np.roll(mus, 200)], 1).astype(np.float32)
    return voc, mus, sr


if __name__ == "__main__":
    voc, mus, sr = make()
    sf.write(os.path.join(HERE, "test_mix_TRUE_vocals.wav"), voc, sr)
    sf.write(os.path.join(HERE, "test_mix_TRUE_music.wav"), mus, sr)
    sf.write(os.path.join(HERE, "test_mix.wav"), voc + mus, sr)
    print("wrote test_mix*.wav in", HERE)
