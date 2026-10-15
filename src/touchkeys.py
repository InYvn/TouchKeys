#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""屏幕键盘 —— 「笔点中输入框自动呼出键盘」用的自绘浮动键盘。

为什么要自己画
--------------
macOS 自带的屏幕键盘**没有公开 API** 可以程序化唤起:
  - 独立的 ``KeyboardViewer.app`` 从 macOS 13 起已从系统移除;
  - 「辅助功能键盘」由 ``AccessibilityUIServer`` 提供, 只能用户在系统设置里手动开,
    或者用 AppleScript 去点菜单栏(脆弱 + 还要额外的自动化授权);
  - 官方没有 "show accessibility keyboard" 这类 API。

所以唯一可靠的做法是自己画一个面板, 点下去时**合成真实的按键事件**(CGEvent)。
好处是中文输入法、剪贴板快捷键、App 自身的键位都照常工作 ——
因为系统收到的是货真价实的键盘事件, 而不是某个私有输入通道。

实现关键
--------
* 面板必须是 **nonactivating panel** + ``becomesKeyOnlyIfNeeded=True``:
  否则点键盘会把键盘焦点从输入框抢到键盘窗口上, 之后合成的按键就全部打给键盘自己了。
* 用 ``orderFrontRegardless()`` 显示, 不激活本 app(本 app 是 LSUIElement 后台程序)。
* 按键 View 覆写 ``acceptsFirstMouse_`` 返回 True: 面板永远不是"活动窗口",
  不这样第一下点击会被系统吞掉。
"""

import objc
from AppKit import (
    NSObject, NSButton, NSColor, NSFont, NSMakeRect, NSPanel, NSScreen, NSEvent,
    NSView, NSVisualEffectView, NSBackingStoreBuffered, NSStatusWindowLevel,
    NSWindowStyleMaskBorderless, NSWindowStyleMaskNonactivatingPanel,
    NSWindowCollectionBehaviorCanJoinAllSpaces,
    NSWindowCollectionBehaviorFullScreenAuxiliary,
    NSVisualEffectBlendingModeBehindWindow, NSVisualEffectStateActive,
)
from Quartz import (
    CGEventCreateKeyboardEvent, CGEventPost, CGEventSetFlags, CGEventSourceCreate,
    kCGEventSourceStateHIDSystemState, kCGHIDEventTap,
)

# ---------------------------------------------------------------- 键名
BACKSPACE = "<BACKSPACE>"
TAB = "<TAB>"
RETURN = "<RETURN>"
ESC = "<ESC>"
LEFT = "<LEFT>"
RIGHT = "<RIGHT>"
UP = "<UP>"
DOWN = "<DOWN>"
SHIFT = "<SHIFT>"
CTRL = "<CTRL>"
OPT = "<OPT>"
CMD = "<CMD>"
SPACE = " "
IME = "<IME>"          # 中英切换
HIDE = "<HIDE>"        # 收起键盘

# ---------------------------------------------------------------- 布局
# 5 行, 每行宽度合计 15 个单位(第 1 行 13 键 + 2 宽退格 = 15)。
# 单元: (显示文本, 按住 Shift 时的显示文本, 键名, 宽度单位)
# 纯数据, 方便离线单测(见 test_keyboard.py)。
R_ALPHA1 = [("q", "Q"), ("w", "W"), ("e", "E"), ("r", "R"), ("t", "T"), ("y", "Y"),
            ("u", "U"), ("i", "I"), ("o", "O"), ("p", "P"), ("[", "{"), ("]", "}")]
R_ALPHA2 = [("a", "A"), ("s", "S"), ("d", "D"), ("f", "F"), ("g", "G"), ("h", "H"),
            ("j", "J"), ("k", "K"), ("l", "L"), (";", ":"), ("'", '"')]
R_ALPHA3 = [("z", "Z"), ("x", "X"), ("c", "C"), ("v", "V"), ("b", "B"), ("n", "N"),
            ("m", "M"), (",", "<"), (".", ">"), ("/", "?")]
R_DIGITS = [("`", "~"), ("1", "!"), ("2", "@"), ("3", "#"), ("4", "$"), ("5", "%"),
            ("6", "^"), ("7", "&"), ("8", "*"), ("9", "("), ("0", ")"),
            ("-", "_"), ("=", "+")]


def layout_rows():
    """返回 5 行按键定义。每行的宽度单位之和都是 15.0。"""
    row1 = [(lbl, sh, lbl, 1) for (lbl, sh) in R_DIGITS] + [("⌫", None, BACKSPACE, 2)]
    row2 = ([("⇥", None, TAB, 1.5)]
            + [(lbl, sh, lbl, 1) for (lbl, sh) in R_ALPHA1]
            + [("\\", "|", "\\", 1.5)])
    row3 = ([("esc", None, ESC, 1.75)]
            + [(lbl, sh, lbl, 1) for (lbl, sh) in R_ALPHA2]
            + [("⏎", None, RETURN, 2.25)])
    row4 = ([("⇧", None, SHIFT, 2.25)]
            + [(lbl, sh, lbl, 1) for (lbl, sh) in R_ALPHA3]
            + [("⇧", None, SHIFT, 2.75)])
    row5 = [("⌃", None, CTRL, 1), ("⌥", None, OPT, 1), ("⌘", None, CMD, 1.25),
            ("空格", None, SPACE, 4), ("⌘", None, CMD, 1.25),
            ("中/英", None, IME, 1.5), ("⌄", None, HIDE, 1),
            ("◀", None, LEFT, 1), ("▼", None, DOWN, 1),
            ("▲", None, UP, 1), ("▶", None, RIGHT, 1)]
    return [row1, row2, row3, row4, row5]


UNITS_PER_ROW = 15.0

# ---------------------------------------------------------------- 虚拟键码
# 取自 Carbon HIToolbox Events.h (kVK_*), 是稳定 ABI。
KEYCODE = {
    "a": 0, "s": 1, "d": 2, "f": 3, "h": 4, "g": 5, "z": 6, "x": 7, "c": 8,
    "v": 9, "b": 11, "q": 12, "w": 13, "e": 14, "r": 15, "y": 16, "t": 17,
    "1": 18, "2": 19, "3": 20, "4": 21, "6": 22, "5": 23, "=": 24, "9": 25,
    "7": 26, "-": 27, "8": 28, "0": 29, "]": 30, "o": 31, "u": 32, "[": 33,
    "i": 34, "p": 35, "l": 37, "j": 38, "'": 39, "k": 40, ";": 41, "\\": 42,
    ",": 43, "/": 44, "n": 45, "m": 46, ".": 47, "`": 50,
    SPACE: 49,
}
SPECIAL_KEYCODE = {
    BACKSPACE: 51, TAB: 48, RETURN: 36, ESC: 53,
    LEFT: 123, RIGHT: 124, DOWN: 125, UP: 126,
}
MODIFIER_KEYCODE = {SHIFT: 56, CTRL: 59, OPT: 58, CMD: 55}
MODIFIER_FLAG = {SHIFT: 0x20000, CTRL: 0x40000, OPT: 0x80000, CMD: 0x100000}
MODIFIERS = (SHIFT, CTRL, OPT, CMD)

# 中英切换的默认系统快捷键: Control+Space
# (这是 macOS 出厂默认; 若用户改过 Caps Lock 方案, 这一键就无效, 但不影响其它键)
IME_KEYCODE = SPACE
IME_FLAGS = MODIFIER_FLAG[CTRL]

# ---------------------------------------------------------------- 尺寸
KEY_W, KEY_H, KEY_GAP, PAD = 58.0, 52.0, 5.0, 16.0
PANEL_W = UNITS_PER_ROW * KEY_W + 14 * KEY_GAP + 2 * PAD        # 972
PANEL_H = 5 * KEY_H + 4 * KEY_GAP + 2 * PAD                     # 312
BOTTOM_MARGIN = 44.0


def keycode_for(key):
    """键名 -> 虚拟键码; 未知返回 None。"""
    if key in SPECIAL_KEYCODE:
        return SPECIAL_KEYCODE[key]
    if key in MODIFIER_KEYCODE:
        return MODIFIER_KEYCODE[key]
    return KEYCODE.get(key)


def display_label(base, alt, shifted):
    """按 Shift 状态取按键应显示的文本。

    没有 alt 的键(回车/方向键/修饰键)任何情况下都显示 base。
    """
    return alt if (shifted and alt) else base


# ---------------------------------------------------------------- 合成按键
def post_keycode(keycode, flags=0):
    """合成一次"按下 + 抬起"。返回是否成功。"""
    if keycode is None:
        return False
    src = CGEventSourceCreate(kCGEventSourceStateHIDSystemState)
    ok = False
    for is_down in (True, False):
        ev = CGEventCreateKeyboardEvent(src, keycode, is_down)
        if ev is None:
            continue
        if flags:
            CGEventSetFlags(ev, flags)
        CGEventPost(kCGHIDEventTap, ev)
        ok = True
    return ok


class KeyState:
    """修饰键状态(点一下锁定, 用掉一个普通键后自动解锁)。"""

    def __init__(self):
        self.locked = set()

    def flags(self):
        f = 0
        for m in self.locked:
            f |= MODIFIER_FLAG.get(m, 0)
        return f

    def is_locked(self, key):
        return key in self.locked

    def toggle(self, key):
        if key in self.locked:
            self.locked.discard(key)
        else:
            self.locked.add(key)
        return key in self.locked

    def clear(self):
        had = bool(self.locked)
        self.locked.clear()
        return had

    def consume(self):
        """一个普通键用掉了修饰键 -> 返回是否需要刷新 UI。"""
        return self.clear()


def press(key, state):
    """处理一次按键。返回 (是否成功, 是否需要收起键盘)。"""
    if key == HIDE:
        return True, True
    if key == IME:
        return post_keycode(IME_KEYCODE, IME_FLAGS), False
    if key in MODIFIERS:
        state.toggle(key)
        return True, False
    kc = keycode_for(key)
    if kc is None:
        return False, False
    # 字母/符号键: 带当前锁定的修饰键(大小写由 Shift 决定)
    flags = state.flags()
    ok = post_keycode(kc, flags)
    if ok:
        state.consume()
    return ok, False


# ---------------------------------------------------------------- View
class KbButton(NSButton):
    """键盘按键。覆写 acceptsFirstMouse_ —— 面板不是活动窗口,
    不返回 True 的话第一次点击会被系统吞掉(要点两下才生效)。"""

    def acceptsFirstMouse_(self, event):
        return True


# ---------------------------------------------------------------- 面板
class ScreenKeyboard(NSObject):
    """浮动键盘面板。纯 UI, 不含"什么时候该弹"的策略(那在 dptouch.py)。"""

    def initWithCallback_(self, callback):
        self = objc.super(ScreenKeyboard, self).init()
        if self is None:
            return None
        self.callback = callback          # callback(hidden: bool) -> None
        self.panel = None
        self.buttons = []                 # [(button, key, base, alt)]
        self.state = KeyState()
        self.visible = False
        self._build()
        return self

    # -- 构建 --------------------------------------------------------
    @objc.python_method
    def _build(self):
        style = NSWindowStyleMaskBorderless | NSWindowStyleMaskNonactivatingPanel
        rect = NSMakeRect(0, 0, PANEL_W, PANEL_H)
        self.panel = NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
            rect, style, NSBackingStoreBuffered, False)
        p = self.panel
        p.setFloatingPanel_(True)
        # 关键: 只有真正需要键盘输入的子控件才让面板成为 key window,
        # 这样点按键不会把焦点从用户的输入框抢走。
        p.setBecomesKeyOnlyIfNeeded_(True)
        p.setLevel_(NSStatusWindowLevel)
        p.setOpaque_(False)
        p.setHasShadow_(True)
        p.setBackgroundColor_(NSColor.clearColor())
        p.setHidesOnDeactivate_(False)
        p.setCollectionBehavior_(
            NSWindowCollectionBehaviorCanJoinAllSpaces
            | NSWindowCollectionBehaviorFullScreenAuxiliary)

        bg = NSVisualEffectView.alloc().initWithFrame_(rect)
        bg.setBlendingMode_(NSVisualEffectBlendingModeBehindWindow)
        bg.setState_(NSVisualEffectStateActive)
        try:
            from AppKit import NSVisualEffectMaterialHUDWindow
            bg.setMaterial_(NSVisualEffectMaterialHUDWindow)
        except Exception:
            bg.setMaterial_(0)
        bg.setWantsLayer_(True)
        bg.layer().setCornerRadius_(16.0)
        bg.layer().setMasksToBounds_(True)
        p.setContentView_(bg)

        font = NSFont.systemFontOfSize_(16.0)
        small = NSFont.systemFontOfSize_(12.0)
        rows = layout_rows()
        top = PANEL_H - PAD
        idx = 0
        for r, row in enumerate(rows):
            x = PAD
            y = top - (r + 1) * KEY_H - r * KEY_GAP
            for (base, alt, key, units) in row:
                w = units * KEY_W + (units - 1) * KEY_GAP
                b = KbButton.alloc().initWithFrame_(NSMakeRect(x, y, w, KEY_H))
                b.setTitle_(base)
                b.setFont_(small if len(base) > 1 else font)
                b.setBezelStyle_(1)                 # NSBezelStyleRounded
                b.setTag_(idx)
                b.setTarget_(self)
                b.setAction_("onKey:")
                bg.addSubview_(b)
                self.buttons.append((b, key, base, alt))
                idx += 1
                x += w + KEY_GAP
        return True

    @objc.python_method
    def _reset_visual(self):
        shifted = self.state.is_locked(SHIFT)
        for (b, _key, base, alt) in self.buttons:
            b.setTitle_(display_label(base, alt, shifted))

    @objc.python_method
    def _active_screen(self):
        """键盘出现在"鼠标/笔当前所在"的那块屏幕上(用户的平板就是主屏)。"""
        try:
            p = NSEvent.mouseLocation()
            for s in NSScreen.screens():
                f = s.frame()
                if (f.origin.x <= p.x <= f.origin.x + f.size.width
                        and f.origin.y <= p.y <= f.origin.y + f.size.height):
                    return s
        except Exception:
            pass
        return NSScreen.mainScreen()

    @objc.python_method
    def _place(self):
        s = self._active_screen()
        if s is None:
            return
        f = s.frame()
        x = f.origin.x + (f.size.width - PANEL_W) / 2.0
        y = f.origin.y + BOTTOM_MARGIN
        self.panel.setFrame_display_(((x, y), (PANEL_W, PANEL_H)), True)

    # -- 显示/隐藏 ---------------------------------------------------
    @objc.python_method
    def show(self):
        if self.visible:
            return False
        self._place()
        self.panel.orderFrontRegardless()
        self.visible = True
        return True

    @objc.python_method
    def hide(self, reason=""):
        if not self.visible:
            return False
        self.panel.orderOut_(None)
        self.visible = False
        self.state.clear()
        self._reset_visual()
        return True

    @objc.python_method
    def toggle(self):
        if self.visible:
            self.hide("手动")
        else:
            self.show()
        return self.visible

    # -- 按键 --------------------------------------------------------
    def onKey_(self, sender):
        idx = sender.tag()
        if not (0 <= idx < len(self.buttons)):
            return
        _b, key, _base, _alt = self.buttons[idx]
        ok, want_hide = press(key, self.state)
        if want_hide:
            if self.callback:
                self.callback(True)
            self.hide("收起键")
            return
        if key in MODIFIERS:
            self._reset_visual()
        # 普通键用掉修饰键后也要刷新高亮
        elif not self.state.locked:
            self._reset_visual()
        if not ok:
            pass   # 未知键: 静默忽略(不打扰用户)
