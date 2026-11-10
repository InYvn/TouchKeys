#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""屏幕键盘 —— 给触屏副屏用的自绘浮动键盘（设计稿 001 · macOS 原生风）。

为什么要自己画
--------------
macOS 自带的屏幕键盘没有公开 API 可以程序化唤起：
  - 独立的 ``KeyboardViewer.app`` 从 macOS 13 起已从系统移除；
  - 「辅助功能键盘」由 ``AccessibilityUIServer`` 提供，只能用户手动开；
  - 写偏好域被保护、``launchctl`` 无权限、``killall`` 杀不掉。

所以自己画一个面板，点下去时合成真实按键事件（CGEvent）。好处是中文输入法、
剪贴板快捷键、App 自身键位都照常工作 —— 系统收到的是真键盘事件。

实现关键
--------
* 面板必须是 nonactivating panel + ``becomesKeyOnlyIfNeeded=True``，否则点键盘会把
  焦点从输入框抢到面板上，之后合成的按键就全打给键盘自己了。
* 用 ``orderFrontRegardless()`` 显示，不激活本 app（菜单栏程序是 accessory）。
* 按键 View 覆写 ``acceptsFirstMouse_`` 返回 True：面板永远不是活动窗口，不这样
  第一下点击会被系统吞掉。
"""

import objc
from AppKit import (
    NSObject, NSColor, NSFont, NSMakeRect, NSInsetRect, NSPanel, NSScreen, NSEvent,
    NSView, NSVisualEffectView, NSBackingStoreBuffered, NSStatusWindowLevel,
    NSWindowStyleMaskBorderless, NSWindowStyleMaskNonactivatingPanel,
    NSWindowCollectionBehaviorCanJoinAllSpaces,
    NSWindowCollectionBehaviorFullScreenAuxiliary,
    NSVisualEffectBlendingModeBehindWindow, NSVisualEffectStateActive,
    NSBezierPath, NSFontAttributeName, NSForegroundColorAttributeName,
    NSParagraphStyleAttributeName, NSTextAlignmentCenter, NSMakePoint,
    NSBitmapImageFileTypePNG, NSPointInRect, NSMidX, NSMidY,
)
from AppKit import NSApplication, NSApplicationActivationPolicyAccessory
from Foundation import NSAttributedString, NSMutableParagraphStyle
from AppKit import NSImage, NSBitmapImageRep
from Quartz import (
    CGEventCreateKeyboardEvent, CGEventPost, CGEventSetFlags, CGEventSourceCreate,
    kCGEventSourceStateHIDSystemState, kCGHIDEventTap,
    kCALayerMinXMaxYCorner, kCALayerMaxXMaxYCorner,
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
FN = "<FN>"
CAPS = "<CAPS>"
SPACE = " "
IME = "<IME>"          # 中英切换
HIDE = "<HIDE>"        # 收起键盘

# ---------------------------------------------------------------- 布局
# 设计稿 001：顶部一行快捷键（当控制面板），下面 5 行 QWERTY。
# 单元: (显示文本, Shift 文本, 键名, 权重, 类型)  类型: key / mod / accent
R_DIGITS = [("`", "~"), ("1", "!"), ("2", "@"), ("3", "#"), ("4", "$"), ("5", "%"),
            ("6", "^"), ("7", "&"), ("8", "*"), ("9", "("), ("0", ")"),
            ("-", "_"), ("=", "+")]
R_ALPHA1 = [("q", "Q"), ("w", "W"), ("e", "E"), ("r", "R"), ("t", "T"), ("y", "Y"),
            ("u", "U"), ("i", "I"), ("o", "O"), ("p", "P"), ("[", "{"), ("]", "}")]
R_ALPHA2 = [("a", "A"), ("s", "S"), ("d", "D"), ("f", "F"), ("g", "G"), ("h", "H"),
            ("j", "J"), ("k", "K"), ("l", "L"), (";", ":"), ("'", '"')]
R_ALPHA3 = [("z", "Z"), ("x", "X"), ("c", "C"), ("v", "V"), ("b", "B"), ("n", "N"),
            ("m", "M"), (",", "<"), (".", ">"), ("/", "?")]

WIDE = 1.55
SPACE_W = 6.2

SHORTCUTS = [
    ("⌘C", 8), ("⌘V", 9), ("⌘X", 7), ("⌘Z", 6), ("⌘A", 0),
    ("⌘S", 1), ("⌘W", 13), ("⌘Tab", 48), ("⌘Space", 49), ("esc", 53),
]


def _letters(rows, kind="key"):
    return [(lbl, alt, lbl, 1.0, kind) for (lbl, alt) in rows]


def layout_rows():
    """返回 5 行按键定义（纯数据，方便离线单测）。"""
    row1 = _letters(R_DIGITS) + [("delete", None, BACKSPACE, WIDE, "mod")]
    row2 = ([("tab", None, TAB, WIDE, "mod")] + _letters(R_ALPHA1)
            + [("\\", "|", "\\", 1.0, "key")])
    row3 = ([("caps", None, CAPS, WIDE, "mod")] + _letters(R_ALPHA2)
            + [("return", None, RETURN, WIDE, "mod")])
    row4 = ([("shift", None, SHIFT, WIDE, "mod")] + _letters(R_ALPHA3)
            + [("shift", None, SHIFT, WIDE, "mod")])
    row5 = [("fn", None, FN, 1.0, "mod"), ("⌃", None, CTRL, 1.0, "mod"),
            ("⌥", None, OPT, 1.0, "mod"), ("⌘", None, CMD, 1.0, "mod"),
            ("空格", None, SPACE, SPACE_W, "key"),
            ("⌘", None, CMD, 1.0, "mod"), ("⌥", None, OPT, 1.0, "mod"),
            ("中/英", None, IME, 1.0, "accent"),
            ("◀", None, LEFT, 1.0, "mod"), ("▼", None, DOWN, 1.0, "mod"),
            ("▶", None, RIGHT, 1.0, "mod")]
    return [row1, row2, row3, row4, row5]


# ---------------------------------------------------------------- 虚拟键码
# 取自 Carbon HIToolbox Events.h (kVK_*)，是稳定 ABI。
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
    CAPS: 57, FN: 63,
}
MODIFIER_KEYCODE = {SHIFT: 56, CTRL: 59, OPT: 58, CMD: 55, FN: 63}
MODIFIER_FLAG = {SHIFT: 0x20000, CTRL: 0x40000, OPT: 0x80000, CMD: 0x100000,
                 FN: 0x800000}
MODIFIERS = (SHIFT, CTRL, OPT, CMD, FN)

# 中英切换的默认系统快捷键: Control+Space（macOS 出厂默认）。
IME_KEYCODE = SPACE
IME_FLAGS = MODIFIER_FLAG[CTRL]

SHORTCUT_FLAGS = MODIFIER_FLAG[CMD]

# ---------------------------------------------------------------- 尺寸
KEY_H = 62.0
KEY_GAP = 8.0
PAD = 12.0
SC_H = 44.0
RADIUS = 7.0
GRAB_W, GRAB_H = 56.0, 5.0
GRAB_GAP = 6.0
PANEL_W = 1180.0
PANEL_H = (PAD + SC_H + KEY_GAP + 5 * KEY_H + 4 * KEY_GAP
           + GRAB_GAP + GRAB_H + PAD)          # 429
BOTTOM_MARGIN = 0.0                             # 贴着屏幕底边
INNER_W = PANEL_W - 2 * PAD


def keycode_for(key):
    """键名 -> 虚拟键码；未知返回 None。"""
    if key in SPECIAL_KEYCODE:
        return SPECIAL_KEYCODE[key]
    if key in MODIFIER_KEYCODE:
        return MODIFIER_KEYCODE[key]
    return KEYCODE.get(key)


def display_label(base, alt, shifted):
    """按 Shift 状态取按键应显示的文本；没有 alt 的键永远显示 base。"""
    return alt if (shifted and alt) else base


def row_widths(row):
    """返回一行里每个键的像素宽度。权重之和决定单键宽度，行宽严格等于 INNER_W。"""
    gaps = KEY_GAP * (len(row) - 1)
    unit = (INNER_W - gaps) / sum(spec[3] for spec in row)
    return [spec[3] * unit for spec in row]


# ---------------------------------------------------------------- 合成按键
def post_keycode(keycode, flags=0):
    """合成一次「按下 + 抬起」。返回是否成功。"""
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


def press_shortcut(keycode):
    """快捷键行：Cmd + 键（esc 不带修饰）。"""
    flags = 0 if keycode == SPECIAL_KEYCODE[ESC] else SHORTCUT_FLAGS
    return post_keycode(keycode, flags)


class KeyState:
    """修饰键状态（点一下锁定，用掉一个普通键后自动解锁）。"""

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
        return self.clear()


def press(key, state):
    """处理一次按键。返回 (是否成功, 是否需要收起键盘)。"""
    if key == HIDE:
        return True, True
    if key == IME:
        return post_keycode(IME_KEYCODE, IME_FLAGS), False
    if key == CAPS:
        # Caps Lock 是真实按键（键码 57），由系统维护锁定状态。
        return post_keycode(SPECIAL_KEYCODE[CAPS]), False
    if key in MODIFIERS:
        state.toggle(key)
        return True, False
    kc = keycode_for(key)
    if kc is None:
        return False, False
    flags = state.flags()
    ok = post_keycode(kc, flags)
    if ok:
        state.consume()
    return ok, False


# ---------------------------------------------------------------- 按键 View
class KeyView(NSView):
    """一个自绘键帽：圆角底、语义色、按下位移 1px。"""

    def acceptsFirstMouse_(self, event):
        return True

    def isFlipped(self):
        return False

    @objc.python_method
    def setup(self, label, key, kind, font_size, owner):
        self.label = label
        self.key = key
        self.kind = kind
        self.font_size = font_size
        self.owner = owner
        self.pressed = False
        return self

    # -- 颜色 ---------------------------------------------------------
    @objc.python_method
    def _fill_color(self):
        if self.kind == "accent":
            base = NSColor.controlAccentColor()
        elif self.kind == "mod":
            base = NSColor.controlBackgroundColor().blendedColorWithFraction_ofColor_(
                0.10, NSColor.labelColor())
        else:
            base = NSColor.controlBackgroundColor()
        if self.pressed:
            base = base.blendedColorWithFraction_ofColor_(0.16, NSColor.labelColor())
        elif self.owner is not None and self.key in self.owner.state.locked:
            base = NSColor.controlAccentColor()
        return base

    @objc.python_method
    def _text_color(self):
        if self.kind == "accent" or (
                self.owner is not None and self.key in self.owner.state.locked):
            return NSColor.whiteColor()
        return NSColor.labelColor() if self.kind == "key" else NSColor.secondaryLabelColor()

    # -- 画 -----------------------------------------------------------
    def drawRect_(self, rect):
        rect = NSInsetRect(rect, 0.5, 0.5)
        if self.pressed:
            rect = NSMakeRect(rect.origin.x, rect.origin.y - 1.0,
                              rect.size.width, rect.size.height)
        path = NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
            rect, RADIUS, RADIUS)
        self._fill_color().setFill()
        path.fill()
        NSColor.separatorColor().setStroke()
        path.setLineWidth_(1.0)
        path.stroke()

        attrs = {
            NSFontAttributeName: NSFont.systemFontOfSize_(self.font_size),
            NSForegroundColorAttributeName: self._text_color(),
        }
        s = NSAttributedString.alloc().initWithString_attributes_(self.label, attrs)
        size = s.size()
        s.drawAtPoint_(NSMakePoint(NSMidX(rect) - size.width / 2.0,
                                   NSMidY(rect) - size.height / 2.0))

    # -- 鼠标 ---------------------------------------------------------
    def mouseDown_(self, event):
        self.pressed = True
        self.setNeedsDisplay_(True)

    def mouseDragged_(self, event):
        p = self.convertPoint_fromView_(event.locationInWindow(), None)
        inside = NSPointInRect(p, self.bounds())
        if inside != self.pressed:
            self.pressed = inside
            self.setNeedsDisplay_(True)

    def mouseUp_(self, event):
        was = self.pressed
        self.pressed = False
        self.setNeedsDisplay_(True)
        p = self.convertPoint_fromView_(event.locationInWindow(), None)
        if was and NSPointInRect(p, self.bounds()) and self.owner is not None:
            self.owner.fire_(self.key)


class PreviewRoot(NSView):
    """离屏预览用的底：不启用 layer，保证导出时子视图会被真正绘制。"""

    def drawRect_(self, rect):
        path = NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
            rect, 12.0, 12.0)
        NSColor.windowBackgroundColor().setFill()
        path.fill()


class GrabView(NSView):
    """底部收起把手：点一下收起键盘。"""

    def acceptsFirstMouse_(self, event):
        return True

    def drawRect_(self, rect):
        w, h = GRAB_W, GRAB_H
        r = NSMakeRect((rect.size.width - w) / 2.0, (rect.size.height - h) / 2.0, w, h)
        path = NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(r, h / 2.0, h / 2.0)
        NSColor.tertiaryLabelColor().setFill()
        path.fill()

    def mouseUp_(self, event):
        if self.owner is not None:
            self.owner.fire_(HIDE)


# ---------------------------------------------------------------- 面板
class ScreenKeyboard(NSObject):
    """浮动键盘面板。纯 UI，不含「什么时候该弹」的策略。"""

    def initWithCallback_(self, callback):
        return self.initWithCallback_preview_(callback, False)

    def initWithCallback_preview_(self, callback, preview):
        self = objc.super(ScreenKeyboard, self).init()
        if self is None:
            return None
        self.callback = callback          # callback(hidden: bool) -> None
        self.preview = bool(preview)
        self.panel = None
        self.keys = []                    # [(view, key, base, alt)]
        self.state = KeyState()
        self.visible = False
        self._build()
        return self

    # -- 构建 --------------------------------------------------------
    @objc.python_method
    def _background(self, rect):
        if self.preview:
            return PreviewRoot.alloc().initWithFrame_(rect)
        bg = NSVisualEffectView.alloc().initWithFrame_(rect)
        bg.setBlendingMode_(NSVisualEffectBlendingModeBehindWindow)
        bg.setState_(NSVisualEffectStateActive)
        try:
            from AppKit import NSVisualEffectMaterialUnderWindowBackground
            bg.setMaterial_(NSVisualEffectMaterialUnderWindowBackground)
        except Exception:
            bg.setMaterial_(0)
        bg.setWantsLayer_(True)
        bg.layer().setCornerRadius_(12.0)
        bg.layer().setMasksToBounds_(True)
        bg.layer().setMaskedCorners_(
            kCALayerMinXMaxYCorner | kCALayerMaxXMaxYCorner)
        return bg

    @objc.python_method
    def _add_key(self, parent, rect, label, key, kind, font_size):
        v = KeyView.alloc().initWithFrame_(rect)
        v.setup(label, key, kind, font_size, self)
        parent.addSubview_(v)
        self.keys.append((v, key, label, None))
        return v

    @objc.python_method
    def _build(self):
        style = NSWindowStyleMaskBorderless | NSWindowStyleMaskNonactivatingPanel
        rect = NSMakeRect(0, 0, PANEL_W, PANEL_H)
        self.panel = NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
            rect, style, NSBackingStoreBuffered, False)
        p = self.panel
        p.setFloatingPanel_(True)
        p.setBecomesKeyOnlyIfNeeded_(True)
        p.setLevel_(NSStatusWindowLevel)
        p.setOpaque_(False)
        p.setHasShadow_(True)
        p.setBackgroundColor_(NSColor.clearColor())
        p.setHidesOnDeactivate_(False)
        p.setCollectionBehavior_(
            NSWindowCollectionBehaviorCanJoinAllSpaces
            | NSWindowCollectionBehaviorFullScreenAuxiliary)

        bg = self._background(rect)
        p.setContentView_(bg)

        top = PANEL_H - PAD

        # 1) 快捷键行
        n = len(SHORTCUTS)
        unit = (INNER_W - KEY_GAP * (n - 1)) / n
        x = PAD
        y = top - SC_H
        for label, kc in SHORTCUTS:
            v = KeyView.alloc().initWithFrame_(
                NSMakeRect(x, y, unit, SC_H))
            v.setup(label, ("<SC:%d>" % kc), "mod", 16.0, self)
            bg.addSubview_(v)
            x += unit + KEY_GAP

        # 快捷键行下的细分隔线
        sep = NSView.alloc().initWithFrame_(
            NSMakeRect(PAD, y - KEY_GAP / 2.0, INNER_W, 1.0))
        sep.setWantsLayer_(True)
        sep.layer().setBackgroundColor_(NSColor.separatorColor().CGColor())
        bg.addSubview_(sep)

        # 2) 五行主键区
        rows = layout_rows()
        y = y - KEY_GAP - KEY_H
        for row in rows:
            widths = row_widths(row)
            x = PAD
            for idx, (base, alt, key, _w, kind) in enumerate(row):
                w = widths[idx]
                font = 20.0 if kind == "key" else 15.0
                if key == SPACE:
                    font = 15.0
                self._add_key(bg, NSMakeRect(x, y, w, KEY_H),
                              base, key, kind, font)
                x += w + KEY_GAP
            y -= KEY_H + KEY_GAP

        # 3) 收起把手
        grab = GrabView.alloc().initWithFrame_(
            NSMakeRect(PAD, PAD - 2.0, INNER_W, GRAB_H + 4.0))
        grab.owner = self
        bg.addSubview_(grab)

    # -- 状态刷新 ----------------------------------------------------
    @objc.python_method
    def _reset_visual(self):
        shifted = self.state.is_locked(SHIFT)
        for (v, _key, base, alt) in self.keys:
            v.label = display_label(base, alt, shifted)
            v.setNeedsDisplay_(True)

    @objc.python_method
    def _active_screen(self):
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
        self.panel.setFrame_display_(
            ((x, f.origin.y + BOTTOM_MARGIN), (PANEL_W, PANEL_H)), True)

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
    def fire_(self, key):
        if isinstance(key, str) and key.startswith("<SC:"):
            kc = int(key[4:-1])
            press_shortcut(kc)
            return
        ok, want_hide = press(key, self.state)
        if want_hide:
            if self.callback:
                self.callback(True)
            self.hide("收起键")
            return
        if key in MODIFIERS or not self.state.locked:
            self._reset_visual()

    # -- 离屏渲染（给设计预览 / 回归用） ------------------------------
    @objc.python_method
    def render_png(self, path):
        view = self.panel.contentView()
        view.layoutSubtreeIfNeeded()
        # PDF 导出会走完整的 drawRect 层级（含子视图）；layer-backed 的窗口用
        # cacheDisplay 只会拿到背景层，所以预览路径必须用 PDF 再栅格化。
        pdf = view.dataWithPDFInsideRect_(view.bounds())
        img = NSImage.alloc().initWithData_(pdf)
        if img is None:
            return False
        tiff = img.TIFFRepresentation()
        rep = NSBitmapImageRep.imageRepWithData_(tiff)
        data = rep.representationUsingType_properties_(NSBitmapImageFileTypePNG, {})
        ok = bool(data.writeToFile_atomically_(path, True))
        return ok


# ---------------------------------------------------------------- 预览
def render_preview(path, appearance=None):
    """离屏渲染一张预览图。appearance: None / "aqua" / "darkaqua"。"""
    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(NSApplicationActivationPolicyAccessory)
    kb = ScreenKeyboard.alloc().initWithCallback_preview_(None, True)
    if appearance:
        from AppKit import NSAppearance
        name = ("NSAppearanceNameDarkAqua" if appearance == "darkaqua"
                else "NSAppearanceNameAqua")
        kb.panel.contentView().setAppearance_(NSAppearance.appearanceNamed_(name))
    return kb.render_png(path)
