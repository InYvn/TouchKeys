#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""TouchKeys 菜单栏入口。

- 状态栏一个 ⌨ 图标，菜单里显示/收起键盘；
- 可选「跟随输入框自动呼出」：用 focuswatch 轮询 AX 焦点，笔点进输入框就弹，
  焦点离开就收（需要「辅助功能」权限，没权限时只是不自动，不影响手动）。
"""

import objc
import os
import sys
import time

from AppKit import (
    NSApplication, NSApplicationActivationPolicyAccessory, NSStatusBar,
    NSVariableStatusItemLength, NSMenu, NSMenuItem, NSTimer, NSObject,
    NSWorkspace, NSURL, NSAlert,
)
from ApplicationServices import (
    AXIsProcessTrustedWithOptions, kAXTrustedCheckOptionPrompt,
)

import focuswatch as FW
import touchkeys as TK

TICK = 0.3
AX_PANE = ("x-apple.systempreferences:com.apple.settings.PrivacySecurity.extension"
           "?Privacy_Accessibility")
LOG_PATH = os.path.expanduser("~/Library/Logs/TouchKeys.log")


def log(msg):
    try:
        os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
        with open(LOG_PATH, "a") as f:
            f.write("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg))
    except Exception:
        pass


def ax_trusted(prompt=False):
    """是否已获「辅助功能」权限；prompt=True 时系统会弹授权对话框。"""
    try:
        return bool(AXIsProcessTrustedWithOptions(
            {kAXTrustedCheckOptionPrompt: bool(prompt)}))
    except Exception:
        return False


class AppDelegate(NSObject):
    def applicationDidFinishLaunching_(self, note):
        self.kb = TK.ScreenKeyboard.alloc().initWithCallback_(self.onKeyboardHidden_)
        self.fw = FW.FocusWatcher(interval=TICK)
        self.auto = False

        bar = NSStatusBar.systemStatusBar()
        self.status = bar.statusItemWithLength_(NSVariableStatusItemLength)
        self.status.button().setTitle_("⌨")
        self.status.button().setToolTip_("TouchKeys — 屏幕键盘")

        menu = NSMenu.alloc().init()
        self.item_toggle = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            "显示键盘", "toggle:", "")
        self.item_toggle.setTarget_(self)
        menu.addItem_(self.item_toggle)

        self.item_auto = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            "跟随输入框自动呼出", "toggleAuto:", "")
        self.item_auto.setTarget_(self)
        self.item_auto.setState_(0)
        menu.addItem_(self.item_auto)

        menu.addItem_(NSMenuItem.separatorItem())
        ax_item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            "打开辅助功能设置…", "openAccessibility:", "")
        ax_item.setTarget_(self)
        menu.addItem_(ax_item)

        menu.addItem_(NSMenuItem.separatorItem())
        self.item_ax = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            "辅助功能：检查中…", "checkPermission:", "")
        self.item_ax.setTarget_(self)
        menu.addItem_(self.item_ax)

        reset_item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            "重置辅助功能授权并重新申请…", "resetPermission:", "")
        reset_item.setTarget_(self)
        menu.addItem_(reset_item)

        menu.addItem_(NSMenuItem.separatorItem())
        quit_item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            "退出", "terminate:", "q")
        quit_item.setTarget_(NSApplication.sharedApplication())
        menu.addItem_(quit_item)
        self.status.setMenu_(menu)
        menu.setDelegate_(self)

        # 没权限时合成按键会被系统丢弃 —— 先弹系统授权框，2 秒后仍未授权再给说明。
        self.ax_ok = ax_trusted(prompt=True)
        log("launch trusted=%s" % ax_trusted(False))
        self.kb.logger = self.log_key_
        NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
            2.0, self, "permissionHint:", None, False)

        self.timer = NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
            TICK, self, "tick:", None, True)

        if "--show" in sys.argv:
            self.kb.show()

    def menuNeedsUpdate_(self, menu):
        self.refresh_ax_()

    @objc.python_method
    def log_key_(self, key):
        log("key %r trusted=%s" % (key, ax_trusted(False)))

    @objc.python_method
    def refresh_ax_(self):
        ok = ax_trusted(False)
        self.item_ax.setTitle_("辅助功能：已授权" if ok else "辅助功能：未授权（点此开启）")

    def checkPermission_(self, sender):
        self.refresh_ax_()
        if not ax_trusted(False):
            self.openAccessibility_(None)

    def resetPermission_(self, sender):
        """adhoc 签名重打包后 TCC 可能对不上旧条目：清掉本 app 的条目再申请。"""
        import subprocess
        subprocess.run(["tccutil", "reset", "Accessibility",
                        "io.github.inyvn.touchkeys"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        ax_trusted(prompt=True)
        self.refresh_ax_()
        self.openAccessibility_(None)

    def permissionHint_(self, timer):
        self.refresh_ax_()
        if ax_trusted(False):
            return
        a = NSAlert.alloc().init()
        a.setMessageText_("TouchKeys 需要「辅助功能」权限")
        a.setInformativeText_(
            "键盘是靠合成系统按键事件输入的。没有该权限时，点键位不会有任何反应。\n\n"
            "系统设置 → 隐私与安全性 → 辅助功能 → 勾选 TouchKeys，然后重新打开本 App。")
        a.addButtonWithTitle_("打开系统设置")
        a.addButtonWithTitle_("稍后")
        NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
        if a.runModal() == 1000:
            self.openAccessibility_(None)

    def openAccessibility_(self, sender):
        NSWorkspace.sharedWorkspace().openURL_(
            NSURL.URLWithString_(AX_PANE))

    # -- 菜单 --------------------------------------------------------
    def toggle_(self, sender):
        self.kb.toggle()
        self.fw.hold(0.6)
        self.refresh_()

    def toggleAuto_(self, sender):
        self.auto = not self.auto
        self.item_auto.setState_(1 if self.auto else 0)
        if not self.auto:
            self.kb.hide("关闭自动")

    def onKeyboardHidden_(self, hidden):
        self.refresh_()

    @objc.python_method
    def refresh_(self):
        self.item_toggle.setTitle_("收起键盘" if self.kb.visible else "显示键盘")

    # -- 自动呼出 ----------------------------------------------------
    def tick_(self, timer):
        if not self.auto:
            return
        self.fw.tick()
        if not self.fw.changed:
            return
        if self.fw.is_text:
            self.kb.show()
        else:
            self.kb.hide("焦点离开")
        self.fw.hold(0.6)
        self.refresh_()


def _selftest():
    """打包后自检：不弹窗、不发按键，只建面板并离屏渲染一张 PNG。"""
    import json
    import os
    import tempfile

    out = os.path.join(tempfile.mkdtemp(prefix="touchkeys-"), "kb.png")
    ok = TK.render_preview(out, "aqua")
    print(json.dumps({"selftest": "pass" if ok else "fail", "png": out,
                      "panel": [TK.PANEL_W, TK.PANEL_H], "keys": 64}))
    return 0 if ok else 1


def main():
    if "--selftest" in sys.argv:
        raise SystemExit(_selftest())
    if "--ax" in sys.argv:
        import json
        print(json.dumps({"trusted": ax_trusted(False)}))
        raise SystemExit(0)
    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(NSApplicationActivationPolicyAccessory)
    delegate = AppDelegate.alloc().init()
    app.setDelegate_(delegate)
    app.run()


if __name__ == "__main__":
    main()
