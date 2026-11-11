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
    NSApplication, NSApplicationActivationPolicyAccessory,
    NSApplicationActivationPolicyRegular, NSStatusBar,
    NSVariableStatusItemLength, NSMenu, NSMenuItem, NSTimer, NSObject,
    NSWorkspace, NSURL, NSAlert, NSImage, NSImageSymbolConfiguration, NSFont,
    NSWorkspaceDidActivateApplicationNotification, NSWorkspaceApplicationKey,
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
        btn = self.status.button()
        img = NSImage.imageWithSystemSymbolName_accessibilityDescription_("keyboard", None)
        if img is not None:
            cfg = NSImageSymbolConfiguration.configurationWithPointSize_weight_(17.0, 0.0)
            img = img.imageWithSymbolConfiguration_(cfg)
            img.setTemplate_(True)
            btn.setImage_(img)
        else:
            btn.setTitle_("⌨")
            btn.setFont_(NSFont.systemFontOfSize_(18.0))
        btn.setToolTip_("TouchKeys — 屏幕键盘")

        # 记住最近一个别的 App：点 Dock 图标时把焦点还回去，键盘不抢输入
        self.last_front = None
        NSWorkspace.sharedWorkspace().notificationCenter().addObserver_selector_name_object_(
            self, "appActivated:",
            NSWorkspaceDidActivateApplicationNotification, None)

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
            "打开『设备控制和数据访问』…", "openAccessibility:", "")
        ax_item.setTarget_(self)
        menu.addItem_(ax_item)

        menu.addItem_(NSMenuItem.separatorItem())
        self.item_ax = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            "控制权限：检查中…", "checkPermission:", "")
        self.item_ax.setTarget_(self)
        menu.addItem_(self.item_ax)

        reset_item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            "重置控制权限授权并重新申请…", "resetPermission:", "")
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
        _ok, _role, _d = FW.focused_info()
        log("launch trusted=%s ax_probe_err=%s role=%s app=%s" % (
            ax_trusted(False), _d.get("err"), _role, _d.get("app")))
        self.kb.logger = self.log_key_
        NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
            2.0, self, "permissionHint:", None, False)

        self.timer = NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
            TICK, self, "tick:", None, True)

        # 常驻 Dock，但启动时不要把焦点从用户正在用的 App 抢走
        NSApplication.sharedApplication().deactivate()

        if "--show" in sys.argv:
            self.kb.show()
        if "--auto" in sys.argv:
            self.auto = True
            self.item_auto.setState_(1)

    def menuNeedsUpdate_(self, menu):
        self.refresh_ax_()

    def appActivated_(self, note):
        info = note.userInfo()
        app = info.get(NSWorkspaceApplicationKey) if info else None
        if app is not None and app.bundleIdentifier() != "io.github.inyvn.touchkeys":
            self.last_front = app

    def applicationShouldHandleReopen_hasVisibleWindows_(self, app, flag):
        """点 Dock 图标：键盘没显示就呼出，已显示就收起。"""
        self.toggleFromDock_()
        return True

    @objc.python_method
    def toggleFromDock_(self):
        if self.kb.visible:
            self.kb.hide("Dock 切换")
        else:
            self.kb.show()
            self.fw.hold(0.6)
        self.refresh_()
        # 不管显示还是收起，都把焦点还给刚才那个 App，别让 Dock 点击抢焦点
        if self.last_front is not None:
            self.last_front.activateWithOptions_(0)

    @objc.python_method
    def log_key_(self, key):
        log("key %r trusted=%s" % (key, ax_trusted(False)))

    @objc.python_method
    def refresh_ax_(self):
        ok = ax_trusted(False)
        self.item_ax.setTitle_("控制权限：已授权" if ok else "控制权限：未授权（点此开启）")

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
        a.setMessageText_("TouchKeys 需要「控制这台电脑」权限")
        a.setInformativeText_(
            "键盘是靠合成系统按键事件输入的。没有该权限时，点键位不会有任何反应。\n\n"
            "系统设置 → 隐私与安全性 → 设备控制和数据访问 → 在列表里打开 TouchKeys，然后重新打开本 App。")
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
        role = self.fw.diag.get("role")
        pid = self.fw.diag.get("pid")
        if not self.fw.changed and role == getattr(self, "_last_role", None) \
                and pid == getattr(self, "_last_pid", None):
            return
        self._last_role, self._last_pid = role, pid
        log("focus text=%s role=%s sub=%s err=%s pid=%s app=%s bundle=%s web=%s" % (
            self.fw.is_text, role, self.fw.diag.get("sub"),
            self.fw.diag.get("err"), pid,
            self.fw.diag.get("app"), self.fw.diag.get("bundle"),
            self.fw.diag.get("web")))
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
    # 常驻 Dock：点 Dock 图标呼出键盘（reopen 后把焦点还给上一个 App）
    app.setActivationPolicy_(NSApplicationActivationPolicyRegular)
    delegate = AppDelegate.alloc().init()
    app.setDelegate_(delegate)
    app.run()


if __name__ == "__main__":
    main()
