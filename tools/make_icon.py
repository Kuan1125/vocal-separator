# -*- coding: utf-8 -*-
"""Draws app.ico: a rounded dark tile with a waveform split in two colours
(left = vocals, coral; right = instrumental, teal). Original design."""
import math
import os

from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = 512


def draw():
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([16, 16, S - 16, S - 16], radius=110, fill=(28, 32, 48, 255))
    bars = 13
    gap = 10
    left, right = 70, S - 70
    w = (right - left - gap * (bars - 1)) / bars
    mid = S / 2
    for i in range(bars):
        x0 = left + i * (w + gap)
        t = i / (bars - 1)
        h = 40 + 150 * abs(math.sin(t * math.pi * 1.6 + 0.4)) * (0.55 + 0.45 * math.sin(t * math.pi))
        col = (255, 112, 112, 255) if i < bars // 2 else (64, 214, 196, 255)
        if i == bars // 2:
            continue  # the split
        d.rounded_rectangle([x0, mid - h, x0 + w, mid + h], radius=w / 2, fill=col)
    # split line
    cx = left + (bars // 2) * (w + gap) + w / 2
    d.line([(cx, 90), (cx, S - 90)], fill=(235, 235, 245, 255), width=8)
    return img


if __name__ == "__main__":
    img = draw()
    img.save(os.path.join(HERE, "app.ico"), sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    img.save(os.path.join(HERE, "app_icon.png"))
    print("ok")
