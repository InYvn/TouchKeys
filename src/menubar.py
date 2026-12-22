#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Menu bar and Dock launcher. Sending events and observing focus are separate choices."""

import objc
import sys

from AppKit import (
    NSApplication,
    NSApplicationActivationPolicyRegular, NSStatusBar,
    NSVariableStatusItemLength, NSMenu, NSMenuItem, NSTimer, NSObject,
    NSWorkspace, NSURL, NSAlert, NSImage, NSImageSymbolConfiguration, NSFont,
    NSWorkspaceDidActivateApplicationNotification, NSWorkspaceApplicationKey,
)
from ApplicationServices import (
    AXIsProcessTrustedWithOptions, kAXTrustedCheckOptionPrompt,
)

from Quartz import CGPreflightPostEventAccess, CGRequestPostEventAccess

import focuswatch as FW
import touchkeys as TK

TICK = 0.3
AX_PANE = ("x-apple.systempreferences:com.apple.settings.PrivacySecurity.extension"
           "?Privacy_Accessibility")


def can_type():
    """Read-only. Never invoke the system permission request here."""
    try:
        return bool(CGPreflightPostEventAccess())
    except Exception:
        return False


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

        menu.addItem_(NSMenuItem.separatorItem())
        quit_item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            "退出", "terminate:", "q")
        quit_item.setTarget_(NSApplication.sharedApplication())
        menu.addItem_(quit_item)
        self.status.setMenu_(menu)
        menu.setDelegate_(self)

        self.kb.can_type = can_type
        self.refresh_ax_()
        self.timer = NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
            TICK, self, "tick:", None, True)

        # 常驻 Dock，但启动时不要把焦点从用户正在用的 App 抢走
        NSApplication.sharedApplication().deactivate()

        if can_type():
            self.kb.show()
            self.refresh_()
        else:
            self.explain_(False)
        if "--auto" in sys.argv and ax_trusted() and can_type():
            self.toggleAuto_(None)

    @objc.python_method
    def explain_(self, focus):
        a = NSAlert.alloc().init()
        a.setMessageText_("允许跟随输入框？" if focus else "允许 TouchKeys 发送按键？")
        a.setInformativeText_(
            ("开启后会检查前台应用的焦点控件类型，用于自动显示和隐藏键盘。不会读取输入框内容。"
             "你也可以关闭此项，继续从菜单栏手动显示键盘。" if focus else
             "只有你点屏幕键盘时才向当前应用发送按键。不会记录键名或监听实体键盘。"
             "拒绝后可以从菜单栏的键盘图标重新申请。") +
            "\n\n请在「系统设置 → 隐私与安全性 → 辅助功能（设备控制和数据访问）」中只勾选 TouchKeys。")
        a.addButtonWithTitle_("打开系统设置…")
        a.addButtonWithTitle_("稍后").setKeyEquivalent_("\x1b")
        NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
        if a.runModal() == 1000:
            try:
                if focus:
                    ax_trusted(prompt=True)
                else:
                    CGRequestPostEventAccess()
            except Exception:
                pass
            self.openAccessibility_(None)
        NSApplication.sharedApplication().deactivate()
        self.refresh_ax_()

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
        if not can_type():
            self.explain_(False)
            return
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
    def refresh_ax_(self):
        self.item_ax.setTitle_("按键发送已允许" if can_type() else "允许发送按键…")

    def checkPermission_(self, sender):
        if not can_type():
            self.explain_(False)
        else:
            self.openAccessibility_(None)

    def openAccessibility_(self, sender):
        NSWorkspace.sharedWorkspace().openURL_(
            NSURL.URLWithString_(AX_PANE))

    # -- 菜单 --------------------------------------------------------
    def toggle_(self, sender):
        if not can_type():
            self.explain_(False)
            return
        self.kb.toggle()
        self.fw.hold(0.6)
        self.refresh_()

    def toggleAuto_(self, sender):
        if not self.auto and not can_type():
            self.explain_(False)
            return
        if not self.auto and not ax_trusted():
            self.explain_(True)
            return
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
        if self.kb.visible and not can_type():
            self.kb.hide("权限已关闭")
            self.refresh_()
        if not self.auto:
            return
        if not can_type() or not ax_trusted():
            self.toggleAuto_(None)
            self.refresh_()
            return
        self.fw.tick()
        role = self.fw.diag.get("role")
        pid = self.fw.diag.get("pid")
        if not self.fw.changed and role == getattr(self, "_last_role", None) \
                and pid == getattr(self, "_last_pid", None):
            return
        self._last_role, self._last_pid = role, pid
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

    with tempfile.TemporaryDirectory(prefix="touchkeys-") as temp:
        out = os.path.join(temp, "kb.png")
        ok = TK.render_preview(out, "aqua")
    print(json.dumps({"selftest": "pass" if ok else "fail",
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
