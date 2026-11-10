#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把键盘“真的显示到屏幕上”再抓自己的窗口，验证窗口合成（不只是 PDF/drawRect）。

离线预览（tools/preview.py）走 PDF，能证明画得对；这个脚本证明**窗口里真的看得见**。
用法：<venv>/bin/python tools/window_shot.py [输出路径]
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "src"))

import Quartz  # noqa: E402
from AppKit import (  # noqa: E402
    NSApplication, NSDate, NSRunLoop, NSDefaultRunLoopMode,
    NSBitmapImageRep, NSBitmapImageFileTypePNG,
)
import touchkeys as T  # noqa: E402


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "out", "kb-window.png")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(1)
    kb = T.ScreenKeyboard.alloc().initWithCallback_(None)
    kb.show()
    end = NSDate.dateWithTimeIntervalSinceNow_(0.8)
    while NSDate.date().compare_(end) < 0:
        NSRunLoop.currentRunLoop().runMode_beforeDate_(
            NSDefaultRunLoopMode, NSDate.dateWithTimeIntervalSinceNow_(0.05))
    img = Quartz.CGWindowListCreateImage(
        Quartz.CGRectNull, Quartz.kCGWindowListOptionIncludingWindow,
        kb.panel.windowNumber(), Quartz.kCGWindowImageBoundsIgnoreFraming)
    if img is None:
        print("FAILED: no window image")
        return 1
    rep = NSBitmapImageRep.alloc().initWithCGImage_(img)
    data = rep.representationUsingType_properties_(NSBitmapImageFileTypePNG, {})
    ok = bool(data.writeToFile_atomically_(out, True))
    kb.hide()
    print("%s -> %s (%dx%d)" % (out, "ok" if ok else "FAILED",
                                rep.pixelsWide(), rep.pixelsHigh()))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
