#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""在自己的 App 里嵌入 TouchKeys 的最小示例。

    python reference-usage-example.py

不打包、不安装，直接弹一个小窗口：点「显示键盘」呼出屏幕键盘，
点「收起键盘」或键盘上的 ⌄ 收起。
"""

import os
import sys

import objc
from AppKit import (
    NSApplication, NSApplicationActivationPolicyRegular, NSBackingStoreBuffered,
    NSButton, NSFont, NSMakeRect, NSObject, NSTextField, NSWindow,
    NSWindowStyleMaskClosable, NSWindowStyleMaskMiniaturizable,
    NSWindowStyleMaskTitled,
)

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))
import touchkeys as TK  # noqa: E402


def label(text, rect, size=13, bold=False):
    f = NSTextField.alloc().initWithFrame_(rect)
    f.setStringValue_(text)
    f.setBezeled_(False)
    f.setDrawsBackground_(False)
    f.setEditable_(False)
    f.setSelectable_(False)
    f.setFont_(NSFont.boldSystemFontOfSize_(size) if bold else NSFont.systemFontOfSize_(size))
    return f


class DemoApp(NSObject):
    def init(self):
        self = objc.super(DemoApp, self).init()
        if self is None:
            return None
        # 键盘本体：构造时就把面板建好，之后 show/hide 只是上屏/下屏
        self.kb = TK.ScreenKeyboard.alloc().initWithCallback_(self._on_keyboard_hide)
        self._build_window()
        return self

    @objc.python_method
    def _build_window(self):
        style = (NSWindowStyleMaskTitled | NSWindowStyleMaskClosable
                 | NSWindowStyleMaskMiniaturizable)
        self.win = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(0, 0, 460, 210), style, NSBackingStoreBuffered, False)
        self.win.setTitle_("TouchKeys 嵌入示例")
        self.win.setReleasedWhenClosed_(False)
        self.win.center()

        v = self.win.contentView()
        v.addSubview_(label("把屏幕键盘嵌进自己的 App", NSMakeRect(24, 158, 400, 22), 16, True))
        v.addSubview_(label("下面两个按钮调用 ScreenKeyboard 的 show() / hide()。",
                            NSMakeRect(24, 132, 412, 18), 11))

        show_btn = NSButton.buttonWithTitle_target_action_("显示键盘", self, "showKeyboard:")
        show_btn.setFrame_(NSMakeRect(24, 78, 120, 32))
        v.addSubview_(show_btn)

        hide_btn = NSButton.buttonWithTitle_target_action_("收起键盘", self, "hideKeyboard:")
        hide_btn.setFrame_(NSMakeRect(156, 78, 120, 32))
        v.addSubview_(hide_btn)

        self.status = label("键盘未显示", NSMakeRect(24, 36, 400, 18), 11)
        v.addSubview_(self.status)

        self.win.makeKeyAndOrderFront_(None)

    @objc.python_method
    def _on_keyboard_hide(self, reason=""):
        """键盘自己收起时（⌄ / 底部把手 / hide）会回调到这里。"""
        self.status.setStringValue_("键盘已收起：%s" % (reason or "无"))
        print("keyboard hidden:", reason)

    def showKeyboard_(self, sender):
        self.kb.show()
        self.status.setStringValue_("键盘已显示（点键盘上的 ⌄ 收起）")

    def hideKeyboard_(self, sender):
        self.kb.hide("示例按钮")
        self.status.setStringValue_("键盘已收起：示例按钮")

    def applicationShouldTerminateAfterLastWindowClosed_(self, app):
        return True


def main():
    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(NSApplicationActivationPolicyRegular)
    demo = DemoApp.alloc().init()
    app.setDelegate_(demo)
    demo.win.makeKeyAndOrderFront_(None)
    app.activateIgnoringOtherApps_(True)
    app.run()


if __name__ == "__main__":
    main()
