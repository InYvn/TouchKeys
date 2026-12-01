#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""离线单测：不建窗口、不发真实按键（post_keycode 被替换成记录器）。

运行:
    <venv>/bin/python tests/test_keyboard.py
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

import touchkeys as K          # noqa: E402
import focuswatch as F         # noqa: E402

FAILED = []


def check(name, cond, extra=""):
    if cond:
        print("  [OK]   %s" % name)
    else:
        print("  [FAIL] %s %s" % (name, extra))
        FAILED.append(name)


print("== 1. 布局 ==")
rows = K.layout_rows()
check("5 行主键区", len(rows) == 5, "got %d" % len(rows))
for i, row in enumerate(rows, 1):
    widths = K.row_widths(row)
    total = sum(widths) + K.KEY_GAP * (len(row) - 1)
    check("第 %d 行铺满内容区" % i, abs(total - K.INNER_W) < 1e-6,
          "got %.3f vs %.3f" % (total, K.INNER_W))

allkeys = [spec[2] for row in rows for spec in row]
check("主键区 64 键", len(allkeys) == 64, "got %d" % len(allkeys))
check("退格在第 1 行末尾", rows[0][-1][2] == K.BACKSPACE)
check("回车在第 3 行末尾", rows[2][-1][2] == K.RETURN)
check("空格在第 5 行", K.SPACE in [s[2] for s in rows[4]])
check("快捷键行 10 个", len(K.SHORTCUTS) == 10, "got %d" % len(K.SHORTCUTS))
check("快捷键行含 esc", K.SHORTCUTS[-1][0] == "esc")

print("== 2. 键码 ==")
bad = []
for k in set(allkeys):
    if k in (K.IME, K.HIDE, K.LAYER):
        continue
    if K.keycode_for(k) is None:
        bad.append(k)
check("所有按键都有虚拟键码", not bad, "缺: %s" % bad)
print("== 2.5 数字小键盘层 ==")
nrows = K.layout_rows("num")
check("小键盘 4 行", len(nrows) == 4, "got %d" % len(nrows))
check("小键盘每行 5 键", all(len(r) == 5 for r in nrows))
nkeys = [spec[2] for row in nrows for spec in row]
check("小键盘含 0-9", all(str(d) in nkeys for d in range(10)), "got %s" % nkeys)
check("小键盘含 + % - @ .", all(op in nkeys for op in ("+", "%", "-", "@", ".")))
check("小键盘含退格/回车/空格", all(k in nkeys for k in (K.BACKSPACE, K.RETURN, K.SPACE)))
check("小键盘含 符/返回", K.LAYER_SYM in nkeys and K.LAYER_ABC in nkeys)
for i, row in enumerate(nrows, 1):
    total = sum(K.row_widths(row)) + K.KEY_GAP * (len(row) - 1)
    check("小键盘第 %d 行铺满" % i, abs(total - K.INNER_W) < 1e-6,
          "got %.3f vs %.3f" % (total, K.INNER_W))
srows = K.layout_rows("sym")
check("符号层 4 行 6 列", len(srows) == 4 and all(len(r) == 6 for r in srows))
check("符号层含返回", any(spec[2] == K.LAYER_ABC for r in srows for spec in r))

check("中/英 在 caps 位", rows[2][0][2] == K.IME)
check("123 在原中/英位", rows[4][7][2] == K.LAYER)

check("a -> 0", K.keycode_for("a") == 0)
check("空格 -> 49", K.keycode_for(K.SPACE) == 49)
check("退格 -> 51", K.keycode_for(K.BACKSPACE) == 51)
check("左方向 -> 123", K.keycode_for(K.LEFT) == 123)
check("Shift -> 56", K.keycode_for(K.SHIFT) == 56)
check("Caps -> 57", K.keycode_for(K.CAPS) == 57)
check("未知键返回 None", K.keycode_for("<NOPE>") is None)

seen, clash = {}, []
for k in set(allkeys):
    if k in (K.IME, K.HIDE, K.LAYER):
        continue
    kc = K.keycode_for(k)
    if kc in seen and seen[kc] != k:
        clash.append((seen[kc], k, kc))
    seen[kc] = k
check("无键码冲突", not clash, "%s" % clash)

print("== 3. 修饰键状态机 ==")
st = K.KeyState()
check("初始无修饰", st.flags() == 0)
st.toggle(K.SHIFT)
check("锁定 Shift", st.flags() == K.MODIFIER_FLAG[K.SHIFT])
st.toggle(K.CMD)
check("Shift+Cmd 叠加",
      st.flags() == K.MODIFIER_FLAG[K.SHIFT] | K.MODIFIER_FLAG[K.CMD])
check("is_locked", st.is_locked(K.SHIFT) and not st.is_locked(K.OPT))
st.toggle(K.SHIFT)
check("再点取消", not st.is_locked(K.SHIFT))
st.consume()
check("consume 清空", st.flags() == 0)
check("consume 二次返回 False", st.consume() is False)

print("== 4. 按键分发 ==")
sent = []
real_post = K.post_keycode
K.post_keycode = lambda kc, flags=0: (sent.append((kc, flags)), True)[1]

st = K.KeyState()
ok, hide = K.press("a", st)
check("普通键发按键", sent == [(K.KEYCODE["a"], 0)] and ok and not hide, "%s" % sent)

sent.clear()
st.toggle(K.SHIFT)
K.press("a", st)
check("Shift 锁定带 flags", sent == [(K.KEYCODE["a"], K.MODIFIER_FLAG[K.SHIFT])], "%s" % sent)
check("打完自动解锁", not st.is_locked(K.SHIFT))

sent.clear()
K.press(K.SHIFT, st)
check("修饰键本身不发键", sent == [] and st.is_locked(K.SHIFT))

sent.clear()
st.clear()
ok, hide = K.press(K.HIDE, st)
check("收起键 -> 要求隐藏", hide and sent == [])

sent.clear()
import sys as _sys, types as _types
_ims = _types.ModuleType("imeswitch")
_ims.switch_next = lambda: "com.apple.keylayout.ABC"
_sys.modules["imeswitch"] = _ims
K.press(K.IME, st)
check("中英 -> TIS 切输入源（不发快捷键）", sent == [], "%s" % sent)
_sys.modules.pop("imeswitch", None)

sent.clear()
K.press(K.CAPS, st)
check("Caps -> 键码 57", sent == [(57, 0)], "%s" % sent)

sent.clear()
st.toggle(K.SHIFT)
K.press(K.RETURN, st)
check("回车带 Shift", sent == [(36, K.MODIFIER_FLAG[K.SHIFT])], "%s" % sent)

sent.clear()
st.clear()
ok, _ = K.press("<NOPE>", st)
check("未知键不崩", sent == [] and ok is False)

sent.clear()
K.press_shortcut(8)
check("⌘C 发 Cmd+C", sent == [(8, K.MODIFIER_FLAG[K.CMD])], "%s" % sent)
sent.clear()
K.press_shortcut(53)
check("esc 不带修饰", sent == [(53, 0)], "%s" % sent)

K.post_keycode = real_post

print("== 5. 面板几何 ==")
expect_h = (K.PAD + K.SC_H + K.KEY_GAP + 5 * K.KEY_H + 4 * K.KEY_GAP
            + K.GRAB_GAP + K.GRAB_H + K.PAD)
check("面板高按设计公式", abs(K.PANEL_H - expect_h) < 1e-9, "%s" % K.PANEL_H)
check("面板宽 1180", abs(K.PANEL_W - 1180.0) < 1e-9, "%s" % K.PANEL_W)
check("能放进平板逻辑宽度 1704", K.PANEL_W < 1704, "%s" % K.PANEL_W)
check("高度不超过 520", K.PANEL_H < 520, "%s" % K.PANEL_H)

print("== 6. 显示文本 ==")
check("Shift 未锁 -> 小写", K.display_label("a", "A", False) == "a")
check("Shift 锁定 -> 大写", K.display_label("a", "A", True) == "A")
check("数字 Shift 显示符号", K.display_label("1", "!", True) == "!")
check("无 alt 保持主标签", K.display_label("esc", None, True) == "esc")

print("== 7. 焦点判定 ==")
check("AX 模块可导入", F.ax_available(), F.ax_error())
check("文本角色集合", F.TEXT_ROLES == {"AXTextField", "AXTextArea", "AXComboBox", "AXSearchField"})
check("静态文本不算输入框", "AXStaticText" not in F.TEXT_ROLES)
w = F.FocusWatcher(interval=0.0)
check("初始非文本", w.is_text is False)
check("status 带 ax 标记", w.status()["ax"] is True)
w.hold(0.5)
check("hold 生效", w.hold_until > 0)

print()
if FAILED:
    print("!! %d 项失败: %s" % (len(FAILED), FAILED))
    sys.exit(1)
print("全部通过")
