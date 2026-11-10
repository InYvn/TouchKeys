#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把键盘离屏渲染成 PNG（浅色/深色各一张），用于设计回归。

不弹窗口、不创建真实按键事件；只走 drawRect。
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "src"))

import touchkeys as T  # noqa: E402


def main():
    out = os.path.join(HERE, "out")
    os.makedirs(out, exist_ok=True)
    for name, appearance in (("kb-light.png", "aqua"), ("kb-dark.png", "darkaqua")):
        path = os.path.join(out, name)
        ok = T.render_preview(path, appearance)
        print("%s -> %s" % (name, "ok" if ok else "FAILED"))


if __name__ == "__main__":
    main()
