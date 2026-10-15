#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""主界面 —— 设置与状态窗口。

菜单栏应用按设计没有主窗口(``LSUIElement``), 所有东西都藏在图标里。
但一个"能直接安装的图形化程序"应当有个看得见的主界面, 所以这里补一个:
左半是实时状态, 右半/下半是设置, 和菜单双向同步(改哪边都一样)。

刻意用**手算 frame** 而不是 Auto Layout / NSStackView:
PyObjC 调 Auto Layout 的 API 又长又容易踩常量改名, 而这里的布局是固定的,
手算 20 行就够了, 还顺便避开了 macOS 27 上常量被重命名的问题。
"""

import objc
from AppKit import (
    NSObject, NSWindow, NSView, NSButton, NSTextField, NSPopUpButton, NSColor,
    NSFont, NSMakeRect, NSApp, NSWindowStyleMaskTitled, NSWindowStyleMaskClosable,
    NSWindowStyleMaskMiniaturizable, NSBackingStoreBuffered,
)

try:                                    # 新系统里叫 NSButtonTypeSwitch
    from AppKit import NSSwitchButton as NS_BUTTON_SWITCH
except Exception:                       # pragma: no cover
    NS_BUTTON_SWITCH = 3

W, H = 560.0, 430.0
M = 22.0                                # 左右留白


def _label(text, rect, size=13.0, bold=False, dim=False, wrap=False):
    f = NSTextField.alloc().initWithFrame_(rect)
    f.setStringValue_(text)
    f.setBezeled_(False)
    f.setDrawsBackground_(False)
    f.setEditable_(False)
    f.setSelectable_(False)
    f.setFont_(NSFont.boldSystemFontOfSize_(size) if bold
               else NSFont.systemFontOfSize_(size))
    if dim:
        f.setTextColor_(NSColor.secondaryLabelColor())
    if wrap:
        f.cell().setWraps_(True)
    return f


def _button(text, rect, target, action, switch=False, state=0):
    b = NSButton.alloc().initWithFrame_(rect)
    b.setTitle_(text)
    if switch:
        b.setButtonType_(NS_BUTTON_SWITCH)
        b.setState_(state)
    else:
        b.setBezelStyle_(1)             # NSBezelStyleRounded
    b.setFont_(NSFont.systemFontOfSize_(13.0))
    b.setTarget_(target)
    b.setAction_(action)
    return b


class SettingsWindow(NSObject):
    """设置与状态窗口。一个实例常驻, 反复开关只做 orderFront/orderOut。"""

    def initWithApp_(self, app):
        self = objc.super(SettingsWindow, self).init()
        if self is None:
            return None
        self.app = app
        self.win = None
        self.ctl = {}                   # 控件登记表, 供刷新用
        self._build()
        return self

    # ---------------- 构建 ----------------
    @objc.python_method
    def _build(self):
        style = (NSWindowStyleMaskTitled | NSWindowStyleMaskClosable
                 | NSWindowStyleMaskMiniaturizable)
        self.win = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(0, 0, W, H), style, NSBackingStoreBuffered, False)
        self.win.setTitle_("Xiaomi DP Touch")
        self.win.setReleasedWhenClosed_(False)
        self.win.center()
        v = self.win.contentView()

        y = H - 46
        v.addSubview_(_label("Xiaomi DP Touch", NSMakeRect(M, y, 300, 24),
                             size=17, bold=True))
        v.addSubview_(_label("小米平板电磁笔桥接 · 菜单栏常驻",
                             NSMakeRect(M, y - 20, 400, 18), size=11, dim=True))

        # ---- 状态区 ----
        y -= 58
        v.addSubview_(_label("状态", NSMakeRect(M, y, 100, 18), size=12, bold=True))
        y -= 22
        self.ctl["conn"] = _label("正在检测…", NSMakeRect(M, y, W - 2 * M, 18))
        v.addSubview_(self.ctl["conn"])
        y -= 20
        self.ctl["counters"] = _label("", NSMakeRect(M, y, W - 2 * M, 18), dim=True)
        v.addSubview_(self.ctl["counters"])
        y -= 20
        self.ctl["perm"] = _label("", NSMakeRect(M, y, W - 2 * M, 18), dim=True)
        v.addSubview_(self.ctl["perm"])

        # ---- 设置区 ----
        y -= 30
        v.addSubview_(_label("设置", NSMakeRect(M, y, 100, 18), size=12, bold=True))
        y -= 30
        v.addSubview_(_label("滑动方式", NSMakeRect(M, y + 3, 70, 18)))
        self.ctl["mode"] = NSPopUpButton.alloc().initWithFrame_pullsDown_(
            NSMakeRect(M + 78, y, 200, 25), False)
        self.ctl["mode"].addItemsWithTitles_(["滑动翻页（不选中文字）", "滑动选择（拖拽 / 划选）"])
        self.ctl["mode"].setTarget_(self)
        self.ctl["mode"].setAction_("onMode:")
        v.addSubview_(self.ctl["mode"])

        y -= 30
        v.addSubview_(_label("滚动方向", NSMakeRect(M, y + 3, 70, 18)))
        self.ctl["nat"] = NSPopUpButton.alloc().initWithFrame_pullsDown_(
            NSMakeRect(M + 78, y, 200, 25), False)
        self.ctl["nat"].addItemsWithTitles_(["跟随系统", "始终自然", "始终传统"])
        self.ctl["nat"].setTarget_(self)
        self.ctl["nat"].setAction_("onNatural:")
        v.addSubview_(self.ctl["nat"])
        self.ctl["nat_hint"] = _label("", NSMakeRect(M + 288, y + 3, 240, 18),
                                      size=11, dim=True)
        v.addSubview_(self.ctl["nat_hint"])

        y -= 30
        v.addSubview_(_label("滚动速度", NSMakeRect(M, y + 3, 70, 18)))
        self.ctl["gain"] = NSPopUpButton.alloc().initWithFrame_pullsDown_(
            NSMakeRect(M + 78, y, 200, 25), False)
        self.ctl["gain"].addItemsWithTitles_(["0.5x 很慢", "0.75x 偏慢", "1x 标准",
                                              "1.5x 快", "2x 很快"])
        self.ctl["gain"].setTarget_(self)
        self.ctl["gain"].setAction_("onGain:")
        v.addSubview_(self.ctl["gain"])

        y -= 32
        self.ctl["kb_auto"] = _button("笔点输入框时自动呼出屏幕键盘",
                                      NSMakeRect(M, y, W - 2 * M, 20),
                                      self, "onKbAuto:", switch=True)
        v.addSubview_(self.ctl["kb_auto"])

        y -= 24
        self.ctl["unknown"] = _button("允许未验证的小米设备",
                                      NSMakeRect(M, y, W - 2 * M, 20),
                                      self, "onUnknown:", switch=True)
        v.addSubview_(self.ctl["unknown"])

        y -= 24
        self.ctl["takeover"] = _button("用笔的绝对坐标驱动光标（试验）",
                                       NSMakeRect(M, y, W - 2 * M, 20),
                                       self, "onTakeover:", switch=True)
        v.addSubview_(self.ctl["takeover"])

        # ---- 底部按钮 ----
        by = M - 4
        bw, gap = 104.0, 8.0
        v.addSubview_(_button("显示 / 收起键盘", NSMakeRect(M, by, 128, 28),
                              self, "onKbToggle:"))
        v.addSubview_(_button("打开日志", NSMakeRect(M + 136, by, bw, 28),
                              self, "onLog:"))
        v.addSubview_(_button("诊断…", NSMakeRect(M + 136 + bw + gap, by, bw, 28),
                              self, "onDiag:"))
        v.addSubview_(_button("退出", NSMakeRect(W - M - 72, by, 72, 28),
                              self, "onQuit:"))
        return True

    # ---------------- 刷新 ----------------
    @objc.python_method
    def refresh(self, st=None):
        """由 app 的主定时器调用, 保持窗口与菜单一致。"""
        if self.win is None or not self.win.isVisible():
            return
        a = self.app
        if st is None:
            return
        devs = st.get("devices") or []
        if devs:
            self.ctl["conn"].setStringValue_(
                "● 已连接  %s" % "、".join("%s%s" % (d[0], "" if d[3] else " ⚠︎未验证")
                                          for d in devs))
        else:
            self.ctl["conn"].setStringValue_("○ 未检测到设备（检查平板是否在 DP-in 模式）")
        self.ctl["counters"].setStringValue_(
            "笔事件 %d   点击 %d   滚动 %d   拖拽 %d"
            % (st.get("events", 0), st.get("clicks", 0),
               st.get("scrolls", 0), st.get("drags", 0)))
        self.ctl["perm"].setStringValue_(
            "辅助功能 %s      输入监控 %s      屏幕键盘 %s"
            % ("✓" if st.get("ax") else "✗ 未授权",
               "✓" if st.get("running") else "✗ 缺失",
               "可用" if a.kb is not None else "不可用"))
        self.ctl["mode"].selectItemAtIndex_(0 if a.cfg["mode"] == "scroll" else 1)
        self.ctl["nat"].selectItemAtIndex_(
            {"system": 0, "on": 1, "off": 2}.get(a.cfg["natural"], 0))
        self.ctl["nat_hint"].setStringValue_(
            "系统当前: %s" % ("自然" if st.get("natural") else "传统")
            if a.cfg["natural"] == "system" else "")
        gains = [0.5, 0.75, 1.0, 1.5, 2.0]
        best = min(range(len(gains)), key=lambda i: abs(gains[i] - a.cfg["gain"]))
        self.ctl["gain"].selectItemAtIndex_(best)
        self.ctl["kb_auto"].setState_(1 if a.cfg.get("auto_keyboard", True) else 0)
        self.ctl["unknown"].setState_(1 if a.cfg["allow_unknown"] else 0)
        self.ctl["takeover"].setState_(1 if a.cfg["takeover"] else 0)
        # 滚动相关的选项在"滑动选择"或"绝对坐标接管"下不生效
        usable = a.cfg["mode"] == "scroll" and not a.cfg["takeover"]
        self.ctl["nat"].setEnabled_(usable)
        self.ctl["gain"].setEnabled_(usable)

    # ---------------- 显示 ----------------
    @objc.python_method
    def show(self):
        if self.win is None:
            return False
        self.win.makeKeyAndOrderFront_(None)
        NSApp.activateIgnoringOtherApps_(True)
        self.refresh(self.app.engine.status())
        return True

    @objc.python_method
    def toggle(self):
        if self.win is not None and self.win.isVisible():
            self.win.orderOut_(None)
            return False
        return self.show()

    # ---------------- 交互 ----------------
    def onMode_(self, sender):
        self.app._apply(mode="scroll" if sender.indexOfSelectedItem() == 0 else "select")
        self.refresh(self.app.engine.status())

    def onNatural_(self, sender):
        self.app._apply(natural=("system", "on", "off")[sender.indexOfSelectedItem()])
        self.refresh(self.app.engine.status())

    def onGain_(self, sender):
        self.app._apply(gain=[0.5, 0.75, 1.0, 1.5, 2.0][sender.indexOfSelectedItem()])
        self.refresh(self.app.engine.status())

    def onKbAuto_(self, sender):
        self.app.actKbAuto_(None)
        self.refresh(self.app.engine.status())

    def onUnknown_(self, sender):
        self.app.actUnknown_(None)
        self.refresh(self.app.engine.status())

    def onTakeover_(self, sender):
        self.app.actTakeover_(None)
        self.refresh(self.app.engine.status())

    def onKbToggle_(self, sender):
        self.app.actKbToggle_(None)
        self.refresh(self.app.engine.status())

    def onLog_(self, sender):
        self.app.actOpenLog_(None)

    def onDiag_(self, sender):
        self.app.actDiagnostics_(None)

    def onQuit_(self, sender):
        self.app.actQuit_(None)
