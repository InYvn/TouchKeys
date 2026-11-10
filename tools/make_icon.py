#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成 AppIcon.icns：深色圆角底 + 白色键盘线条 + 一颗蓝色强调键。

只用 AppKit + sips + iconutil，不依赖设计文件。
"""

import os
import subprocess
import sys

import AppKit
from AppKit import (
    NSBitmapImageRep, NSBezierPath, NSColor, NSDeviceRGBColorSpace, NSGradient,
    NSGraphicsContext, NSMakeRect, NSMakeSize, NSBitmapImageFileTypePNG,
)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SIZE = 1024


def draw(path):
    rep = NSBitmapImageRep.alloc().initWithBitmapDataPlanes_pixelsWide_pixelsHigh_bitsPerSample_samplesPerPixel_hasAlpha_isPlanar_colorSpaceName_bytesPerRow_bitsPerPixel_(
        None, SIZE, SIZE, 8, 4, True, False, NSDeviceRGBColorSpace, 0, 0)
    if rep is None:
        raise RuntimeError("cannot allocate bitmap")
    ctx = NSGraphicsContext.graphicsContextWithBitmapImageRep_(rep)
    NSGraphicsContext.saveGraphicsState()
    NSGraphicsContext.setCurrentContext_(ctx)

    # 底：深色圆角方（macOS 图标的安全边距 ~6%）
    inset = SIZE * 0.055
    body = NSMakeRect(inset, inset, SIZE - 2 * inset, SIZE - 2 * inset)
    radius = SIZE * 0.225
    squircle = NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
        body, radius, radius)
    top = NSColor.colorWithCalibratedRed_green_blue_alpha_(0.16, 0.19, 0.25, 1.0)
    bottom = NSColor.colorWithCalibratedRed_green_blue_alpha_(0.07, 0.09, 0.12, 1.0)
    grad = NSGradient.alloc().initWithStartingColor_endingColor_(top, bottom)
    grad.drawInBezierPath_angle_(squircle, -90.0)

    # 键盘外框
    kb = NSMakeRect(SIZE * 0.20, SIZE * 0.31, SIZE * 0.60, SIZE * 0.38)
    frame = NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
        kb, SIZE * 0.045, SIZE * 0.045)
    NSColor.colorWithCalibratedWhite_alpha_(1.0, 0.92).setStroke()
    frame.setLineWidth_(SIZE * 0.018)
    frame.stroke()

    # 键：三行均匀铺满外框，最后一行 3 键 + 空格条
    inner_pad = SIZE * 0.035
    inner_x = kb.origin.x + inner_pad
    inner_w = kb.size.width - 2 * inner_pad
    gap = SIZE * 0.014
    key_w = (inner_w - 7 * gap) / 8.0
    top_pad = SIZE * 0.045
    avail_h = kb.size.height - 2 * top_pad
    key_h = (avail_h - 2 * gap) / 3.0
    white = NSColor.colorWithCalibratedWhite_alpha_(1.0, 0.88)
    accent = NSColor.colorWithCalibratedRed_green_blue_alpha_(0.04, 0.52, 1.0, 1.0)

    y = kb.origin.y + kb.size.height - top_pad - key_h
    for row in range(2):
        x = inner_x
        for i in range(8):
            path_key = NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
                NSMakeRect(x, y, key_w, key_h), SIZE * 0.010, SIZE * 0.010)
            (accent if (row == 0 and i == 7) else white).setFill()
            path_key.fill()
            x += key_w + gap
        y -= key_h + gap

    x = inner_x
    for i in range(3):
        p = NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
            NSMakeRect(x, y, key_w, key_h), SIZE * 0.010, SIZE * 0.010)
        white.setFill()
        p.fill()
        x += key_w + gap
    space_w = inner_w - 3 * (key_w + gap)
    space = NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
        NSMakeRect(x, y, space_w, key_h), SIZE * 0.010, SIZE * 0.010)
    white.setFill()
    space.fill()

    NSGraphicsContext.restoreGraphicsState()

    data = rep.representationUsingType_properties_(NSBitmapImageFileTypePNG, {})
    data.writeToFile_atomically_(path, True)


def main():
    png = os.path.join(ROOT, "build", "AppIcon-1024.png")
    iconset = os.path.join(ROOT, "build", "AppIcon.iconset")
    icns = os.path.join(ROOT, "AppIcon.icns")
    os.makedirs(os.path.dirname(png), exist_ok=True)
    if os.path.isdir(iconset):
        for f in os.listdir(iconset):
            os.remove(os.path.join(iconset, f))
    else:
        os.makedirs(iconset)

    draw(png)
    for base in (16, 32, 128, 256, 512):
        for scale in (1, 2):
            px = base * scale
            name = "icon_%dx%d%s.png" % (base, base, "@2x" if scale == 2 else "")
            subprocess.check_call(["sips", "-z", str(px), str(px), png,
                                   "--out", os.path.join(iconset, name)],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.check_call(["iconutil", "-c", "icns", iconset, "-o", icns])
    print("icon -> %s" % icns)


if __name__ == "__main__":
    main()
