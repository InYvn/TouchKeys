#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""屏幕键盘 —— 给触屏副屏用的自绘浮动键盘（设计稿 001 · macOS 原生风）。

为什么要自己画
--------------
macOS 自带的屏幕键盘没有公开 API 可以程序化唤起：
  - 独立的 KeyboardViewer.app 从 macOS 13 起已从系统移除；
  - 「辅助功能键盘」由 AccessibilityUIServer 提供，只能用户手动开；
  - 写偏好域被保护、launchctl 无权限、killall 杀不掉。

所以自己画一个面板，点下去时合成真实按键事件（CGEvent）。好处是中文输入法、
剪贴板快捷键、App 自身键位都照常工作 —— 系统收到的是真键盘事件。

实现关键
--------
* 面板是 nonactivating panel + becomesKeyOnlyIfNeeded，点键盘不抢输入框焦点。
* 整个键盘是**一个**自绘视图：一次 drawRect 画完所有键，鼠标事件自己做命中
  测试。早先「每个键一个 NSView + layer-backed 容器」在真机上整块不渲染
  （PDF 能画出来、窗口合成时空白），单视图方案绕开这个坑。
* 视图覆写 acceptsFirstMouse_，否则非活动窗口的第一下点击会被系统吞掉。
"""

import objc
import json
import os
from AppKit import (
    NSObject, NSColor, NSFont, NSMakeRect, NSPanel, NSScreen, NSEvent, NSView,
    NSBackingStoreBuffered, NSStatusWindowLevel,
    NSWindowStyleMaskBorderless, NSWindowStyleMaskNonactivatingPanel,
    NSWindowCollectionBehaviorCanJoinAllSpaces,
    NSWindowCollectionBehaviorFullScreenAuxiliary,
    NSBezierPath, NSFontAttributeName, NSForegroundColorAttributeName,
    NSMakePoint, NSMidX, NSMidY, NSPointInRect, NSBitmapImageFileTypePNG,
    NSImage, NSBitmapImageRep, NSApplication, NSApplicationActivationPolicyAccessory,
)
from Foundation import NSAttributedString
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
FN = "<FN>"
CAPS = "<CAPS>"
SPACE = " "
IME = "<IME>"
HIDE = "<HIDE>"
LAYER = "<LAYER>"
LAYER_SYM = "<SYM>"
LAYER_ABC = "<ABC>"
COLLAPSE = "<COLLAPSE>"
DRAG = "<DRAG>"

# ---------------------------------------------------------------- 布局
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


def _char(c, kind="key"):
    return (c, None, c, 1.0, kind)


def numpad_rows():
    """数字层：4 行 × 5 列，按参考图（左侧 + % - 符，1-9 居中，右列 ⌫ . @）。"""
    return [
        [_char("+"), _char("1"), _char("2"), _char("3"),
         ("⌫", None, BACKSPACE, 1.0, "mod")],
        [_char("%"), _char("4"), _char("5"), _char("6"), _char(".")],
        [_char("-"), _char("7"), _char("8"), _char("9"), _char("@")],
        [("符", None, LAYER_SYM, 1.0, "accent"), ("返回", None, LAYER_ABC, 1.0, "accent"),
         _char("0"), ("空格", None, SPACE, 1.4, "key"), ("⏎", None, RETURN, 1.0, "mod")],
    ]


def symbol_rows():
    """符号层：4 行 × 6 列。"""
    return [
        [_char("!"), _char("@"), _char("#"), _char("$"), _char("%"), _char("^")],
        [_char("&"), _char("*"), _char("("), _char(")"), _char("["), _char("]")],
        [_char("{"), _char("}"), _char("\\"), _char("|"), _char("-"), _char("_")],
        [_char("+"), _char("="), _char("/"), _char("<"), _char(">"),
         ("返回", None, LAYER_ABC, 1.0, "accent")],
    ]


def layout_rows(mode="abc"):
    """返回 5 行按键定义（纯数据，方便离线单测）。mode: abc / num。"""
    if mode == "num":
        return numpad_rows()
    if mode == "sym":
        return symbol_rows()
    row1 = _letters(R_DIGITS) + [("delete", None, BACKSPACE, WIDE, "mod")]
    row2 = ([("tab", None, TAB, WIDE, "mod")] + _letters(R_ALPHA1)
            + [("\\", "|", "\\", 1.0, "key")])
    row3 = ([("中/英", None, IME, WIDE, "accent")] + _letters(R_ALPHA2)
            + [("return", None, RETURN, WIDE, "mod")])
    row4 = ([("shift", None, SHIFT, WIDE, "mod")] + _letters(R_ALPHA3)
            + [("shift", None, SHIFT, WIDE, "mod")])
    row5 = [("fn", None, FN, 1.0, "mod"), ("⌃", None, CTRL, 1.0, "mod"),
            ("⌥", None, OPT, 1.0, "mod"), ("⌘", None, CMD, 1.0, "mod"),
            ("空格", None, SPACE, SPACE_W, "key"),
            ("⌘", None, CMD, 1.0, "mod"), ("⌥", None, OPT, 1.0, "mod"),
            ("123", None, LAYER, 1.0, "mod"),
            ("◀", None, LEFT, 1.0, "mod"), ("▼", None, DOWN, 1.0, "mod"),
            ("▶", None, RIGHT, 1.0, "mod")]
    return [row1, row2, row3, row4, row5]


# ---------------------------------------------------------------- 虚拟键码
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

# 上档符号 -> 基键（发送时自动带 Shift）
SHIFT_CHARS = {
    "!": "1", "@": "2", "#": "3", "$": "4", "%": "5", "^": "6",
    "&": "7", "*": "8", "(": "9", ")": "0", "_": "-", "+": "=",
    "{": "[", "}": "]", "|": "\\", ":": ";", '"': "'", "<": ",",
    ">": ".", "?": "/", "~": "`",
}

IME_KEYCODE = SPACE
IME_FLAGS = MODIFIER_FLAG[CTRL]
SHORTCUT_FLAGS = MODIFIER_FLAG[CMD]

# ---------------------------------------------------------------- 尺寸
KEY_H = 62.0
KEY_GAP = 8.0
PAD = 12.0
SC_H = 44.0
RADIUS = 12.0
KEY_RADIUS = 7.0
GRAB_W, GRAB_H = 56.0, 5.0
GRAB_GAP = 6.0
PANEL_W = 1180.0
PANEL_H = (PAD + SC_H + KEY_GAP + 5 * KEY_H + 4 * KEY_GAP
           + GRAB_GAP + GRAB_H + PAD)          # 429
BOTTOM_MARGIN = 0.0
INNER_W = PANEL_W - 2 * PAD
BTN_W = 34.0
BTN_GAP = 8.0
SC_ROW_W = INNER_W - BTN_W - BTN_GAP
POS_PATH = os.path.expanduser("~/Library/Application Support/TouchKeys/position.json")


def keycode_for(key):
    if key in SPECIAL_KEYCODE:
        return SPECIAL_KEYCODE[key]
    if key in MODIFIER_KEYCODE:
        return MODIFIER_KEYCODE[key]
    return KEYCODE.get(key)


def display_label(base, alt, shifted):
    return alt if (shifted and alt) else base


def row_widths(row):
    gaps = KEY_GAP * (len(row) - 1)
    unit = (INNER_W - gaps) / sum(spec[3] for spec in row)
    return [spec[3] * unit for spec in row]


def geometry(mode="abc"):
    """[(rect, label, alt, key, kind, font_size)]，坐标原点在左下。

    顶部一行：[拖动][10 个快捷键][收起]。
    """
    items = []
    y = PANEL_H - PAD - SC_H
    n = len(SHORTCUTS)
    x0 = PAD + BTN_W + BTN_GAP
    unit = (INNER_W - 2 * (BTN_W + BTN_GAP) - KEY_GAP * (n - 1)) / n
    x = x0
    for label, kc in SHORTCUTS:
        items.append((NSMakeRect(x, y, unit, SC_H), label, None,
                      "<SC:%d>" % kc, "mod", 16.0))
        x += unit + KEY_GAP
    rows = layout_rows(mode)
    nrow = len(rows)
    area_h = 5 * KEY_H + 4 * KEY_GAP
    row_h = (area_h - (nrow - 1) * KEY_GAP) / nrow
    y -= KEY_GAP + row_h
    for row in rows:
        widths = row_widths(row)
        x = PAD
        for i, (base, alt, key, _w, kind) in enumerate(row):
            font = 20.0 if kind == "key" else 15.0
            if key == SPACE:
                font = 15.0
            items.append((NSMakeRect(x, y, widths[i], row_h), base, alt,
                          key, kind, font))
            x += widths[i] + KEY_GAP
        y -= row_h + KEY_GAP
    return items


# ---------------------------------------------------------------- 合成按键
def post_keycode(keycode, flags=0):
    if keycode is None:
        return False
    src = CGEventSourceCreate(kCGEventSourceStateHIDSystemState)
    ok = False
    for is_down in (True, False):
        ev = CGEventCreateKeyboardEvent(src, keycode, is_down)
        if ev is None:
            continue
        CGEventSetFlags(ev, flags)
        CGEventPost(kCGHIDEventTap, ev)
        ok = True
    return ok


def press_shortcut(keycode):
    flags = 0 if keycode == SPECIAL_KEYCODE[ESC] else SHORTCUT_FLAGS
    return post_keycode(keycode, flags)


class KeyState:
    """修饰键：点一下锁定，用掉一个普通键后自动解锁。"""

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
    if key == HIDE:
        return True, True
    if key == IME:
        # 直接切系统输入源（TIS），不依赖用户是否开了 Ctrl+Space
        try:
            try:
                from . import imeswitch
            except ImportError:
                import imeswitch
            if imeswitch.switch_next():
                return True, False
        except Exception:
            pass
        return post_keycode(IME_KEYCODE, IME_FLAGS), False
    if key == CAPS:
        return post_keycode(SPECIAL_KEYCODE[CAPS]), False
    if key in MODIFIERS:
        state.toggle(key)
        return True, False
    kc = keycode_for(SHIFT_CHARS.get(key, key))
    if kc is None:
        return False, False
    flags = state.flags()
    if key in SHIFT_CHARS:
        flags |= MODIFIER_FLAG[SHIFT]
    ok = post_keycode(kc, flags)
    if ok:
        state.consume()
    return ok, False


# ---------------------------------------------------------------- 单视图键盘
class KeyboardView(NSView):
    """整个键盘画在一个视图里：一次 drawRect 画完，鼠标事件自己命中测试。"""

    def initWithOwner_(self, owner):
        self = objc.super(KeyboardView, self).initWithFrame_(
            NSMakeRect(0, 0, PANEL_W, PANEL_H))
        if self is None:
            return None
        self.owner = owner
        self.items = geometry()
        self.pressed = None
        self.dragging = False
        self._drag_mouse = None
        self._drag_origin = None
        return self

    def acceptsFirstMouse_(self, event):
        return True

    @objc.python_method
    def _fill(self, kind, key):
        locked = self.owner is not None and key in self.owner.state.locked
        if kind == "accent" or locked:
            base = NSColor.controlAccentColor()
        elif kind == "mod":
            base = NSColor.controlBackgroundColor().blendedColorWithFraction_ofColor_(
                0.10, NSColor.labelColor())
        else:
            base = NSColor.controlBackgroundColor()
        if self.pressed == key:
            base = base.blendedColorWithFraction_ofColor_(0.16, NSColor.labelColor())
        return base

    @objc.python_method
    def _text_color(self, kind, key):
        locked = self.owner is not None and key in self.owner.state.locked
        if kind == "accent" or locked:
            return NSColor.whiteColor()
        return NSColor.labelColor() if kind == "key" else NSColor.secondaryLabelColor()

    @objc.python_method
    def _draw_label(self, text, rect, size, color):
        attrs = {
            NSFontAttributeName: NSFont.systemFontOfSize_(size),
            NSForegroundColorAttributeName: color,
        }
        s = NSAttributedString.alloc().initWithString_attributes_(text, attrs)
        sz = s.size()
        s.drawAtPoint_(NSMakePoint(NSMidX(rect) - sz.width / 2.0,
                                   NSMidY(rect) - sz.height / 2.0))

    def drawRect_(self, rect):
        bg = NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
            NSMakeRect(0, 0, PANEL_W, PANEL_H), RADIUS, RADIUS)
        NSColor.windowBackgroundColor().colorWithAlphaComponent_(0.97).setFill()
        bg.fill()
        NSColor.separatorColor().setStroke()
        bg.setLineWidth_(1.0)
        bg.stroke()

        # 快捷键行下的细分隔线
        sep_y = PANEL_H - PAD - SC_H - KEY_GAP / 2.0
        NSColor.separatorColor().setFill()
        NSBezierPath.bezierPathWithRect_(
            NSMakeRect(PAD, sep_y, INNER_W, 1.0)).fill()

        shifted = self.owner is not None and self.owner.state.is_locked(SHIFT)
        for (r, label, alt, key, kind, size) in self.items:
            shown = display_label(label, alt, shifted)
            rr = r
            if self.pressed == key:
                rr = NSMakeRect(r.origin.x, r.origin.y - 1.0,
                                r.size.width, r.size.height)
            path = NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
                rr, KEY_RADIUS, KEY_RADIUS)
            self._fill(kind, key).setFill()
            path.fill()
            NSColor.separatorColor().setStroke()
            path.setLineWidth_(1.0)
            path.stroke()
            self._draw_label(shown, rr, size, self._text_color(kind, key))

        # 左上角：拖动把手；右上角：收起
        self._draw_button(self.drag_rect(), "⠿", self.pressed == DRAG)
        self._draw_button(self.collapse_rect(), "⌄", self.pressed == COLLAPSE)

        grab = NSMakeRect((PANEL_W - GRAB_W) / 2.0, PAD - 2.0, GRAB_W, GRAB_H)
        NSColor.tertiaryLabelColor().setFill()
        NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
            grab, GRAB_H / 2.0, GRAB_H / 2.0).fill()

    @objc.python_method
    def _draw_button(self, r, glyph, pressed):
        rr = r
        if pressed:
            rr = NSMakeRect(r.origin.x, r.origin.y - 1.0, r.size.width, r.size.height)
        path = NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
            rr, KEY_RADIUS, KEY_RADIUS)
        NSColor.controlBackgroundColor().blendedColorWithFraction_ofColor_(
            0.10, NSColor.labelColor()).setFill()
        path.fill()
        NSColor.separatorColor().setStroke()
        path.setLineWidth_(1.0)
        path.stroke()
        self._draw_label(glyph, rr, 16.0, NSColor.secondaryLabelColor())

    @objc.python_method
    def drag_rect(self):
        return NSMakeRect(PAD, PANEL_H - PAD - SC_H, BTN_W, SC_H)

    @objc.python_method
    def collapse_rect(self):
        return NSMakeRect(PAD + INNER_W - BTN_W, PANEL_H - PAD - SC_H,
                          BTN_W, SC_H)

    @objc.python_method
    def _hit(self, point):
        if NSPointInRect(point, self.drag_rect()):
            return DRAG
        if NSPointInRect(point, self.collapse_rect()):
            return COLLAPSE
        grab_zone = NSMakeRect((PANEL_W - GRAB_W) / 2.0, PAD - 4.0,
                               GRAB_W, GRAB_H + 8.0)
        if NSPointInRect(point, grab_zone):
            return HIDE
        for (r, _label, _alt, key, _kind, _size) in self.items:
            if NSPointInRect(point, r):
                return key
        return None

    def mouseDown_(self, event):
        p = self.convertPoint_fromView_(event.locationInWindow(), None)
        key = self._hit(p)
        if key is None:
            return
        self.pressed = key
        self.setNeedsDisplay_(True)
        if key == DRAG:
            self.dragging = True
            self._drag_mouse = NSEvent.mouseLocation()
            self._drag_origin = self.owner.panel.frame().origin

    def mouseDragged_(self, event):
        if getattr(self, "dragging", False):
            cur = NSEvent.mouseLocation()
            self.owner.panel.setFrameOrigin_(
                (self._drag_origin.x + cur.x - self._drag_mouse.x,
                 self._drag_origin.y + cur.y - self._drag_mouse.y))
            return
        p = self.convertPoint_fromView_(event.locationInWindow(), None)
        key = self._hit(p)
        if key != self.pressed and key != DRAG:
            self.pressed = key
            self.setNeedsDisplay_(True)

    def mouseUp_(self, event):
        if getattr(self, "dragging", False):
            self.dragging = False
            self.pressed = None
            self.setNeedsDisplay_(True)
            if self.owner is not None:
                self.owner.save_position()
            return
        p = self.convertPoint_fromView_(event.locationInWindow(), None)
        key = self.pressed
        self.pressed = None
        self.setNeedsDisplay_(True)
        if key is not None and key == self._hit(p) and self.owner is not None:
            self.owner.fire_(HIDE if key == COLLAPSE else key)


# ---------------------------------------------------------------- 面板
class ScreenKeyboard(NSObject):
    def initWithCallback_(self, callback):
        self = objc.super(ScreenKeyboard, self).init()
        if self is None:
            return None
        self.callback = callback
        self.panel = None
        self.view = None
        self.state = KeyState()
        self.layer = "abc"
        self.visible = False
        self._build()
        return self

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

        self.view = KeyboardView.alloc().initWithOwner_(self)
        p.setContentView_(self.view)

    @objc.python_method
    def _reset_visual(self):
        if self.view is not None:
            self.view.setNeedsDisplay_(True)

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
        pos = self._load_position()
        if pos is not None and self._on_some_screen(pos):
            self.panel.setFrame_display_(
                ((pos[0], pos[1]), (PANEL_W, PANEL_H)), True)
            return
        f = s.frame()
        x = f.origin.x + (f.size.width - PANEL_W) / 2.0
        self.panel.setFrame_display_(
            ((x, f.origin.y + BOTTOM_MARGIN), (PANEL_W, PANEL_H)), True)

    # -- 位置记忆 ----------------------------------------------------
    @objc.python_method
    def _load_position(self):
        try:
            with open(POS_PATH) as f:
                d = json.load(f)
            return float(d["x"]), float(d["y"])
        except Exception:
            return None

    @objc.python_method
    def _on_some_screen(self, pos):
        cx, cy = pos[0] + PANEL_W / 2.0, pos[1] + PANEL_H / 2.0
        for s in NSScreen.screens():
            f = s.frame()
            if (f.origin.x <= cx <= f.origin.x + f.size.width
                    and f.origin.y <= cy <= f.origin.y + f.size.height):
                return True
        return False

    @objc.python_method
    def save_position(self):
        try:
            f = self.panel.frame()
            os.makedirs(os.path.dirname(POS_PATH), exist_ok=True)
            with open(POS_PATH, "w") as fh:
                json.dump({"x": f.origin.x, "y": f.origin.y}, fh)
        except Exception:
            pass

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
        self.layer = "abc"
        self.view.items = geometry("abc")
        self._reset_visual()
        return True

    @objc.python_method
    def toggle(self):
        if self.visible:
            self.hide("手动")
        else:
            self.show()
        return self.visible

    def fire_(self, key):
        # Never expose a key to diagnostics, including through a plugin callback.
        allowed = getattr(self, "can_type", None)
        if key != HIDE and allowed is not None and not allowed():
            self.hide("权限已关闭")
            if self.callback:
                self.callback(True)
            return
        if key in (LAYER, LAYER_SYM, LAYER_ABC):
            self.layer = {LAYER: "num", LAYER_SYM: "sym", LAYER_ABC: "abc"}[key]
            self.view.items = geometry(self.layer)
            self._reset_visual()
            return
        if isinstance(key, str) and key.startswith("<SC:"):
            press_shortcut(int(key[4:-1]))
            return
        _ok, want_hide = press(key, self.state)
        if want_hide:
            self.hide("收起键")
            if self.callback:
                self.callback(True)
            return
        if key in MODIFIERS or not self.state.locked:
            self._reset_visual()

    @objc.python_method
    def render_png(self, path):
        view = self.panel.contentView()
        view.layoutSubtreeIfNeeded()
        pdf = view.dataWithPDFInsideRect_(view.bounds())
        img = NSImage.alloc().initWithData_(pdf)
        if img is None:
            return False
        rep = NSBitmapImageRep.imageRepWithData_(img.TIFFRepresentation())
        data = rep.representationUsingType_properties_(NSBitmapImageFileTypePNG, {})
        return bool(data.writeToFile_atomically_(path, True))


def render_preview(path, appearance=None):
    """离屏渲染一张预览图。appearance: None / "aqua" / "darkaqua"。"""
    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(NSApplicationActivationPolicyAccessory)
    kb = ScreenKeyboard.alloc().initWithCallback_(None)
    if appearance:
        from AppKit import NSAppearance
        name = ("NSAppearanceNameDarkAqua" if appearance == "darkaqua"
                else "NSAppearanceNameAqua")
        kb.panel.contentView().setAppearance_(NSAppearance.appearanceNamed_(name))
    return kb.render_png(path)
