#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""dptouch_keyboard / dptouch_focus 的离线单测。

不创建任何窗口、不发送任何真实按键 —— 合成按键被 monkeypatch 成记录调用。
直接运行:  python3 test_keyboard.py
"""

import sys

import dptouch_keyboard as K
import dptouch_focus as F

FAILED = []


def check(name, cond, extra=""):
    if cond:
        print("  [OK]   %s" % name)
    else:
        print("  [FAIL] %s %s" % (name, extra))
        FAILED.append(name)


print("== 1. 键盘布局 ==")
rows = K.layout_rows()
check("5 行", len(rows) == 5, "got %d" % len(rows))
for i, row in enumerate(rows, 1):
    total = sum(u for (_b, _a, _k, u) in row)
    check("第 %d 行宽度 = 15 单位" % i, abs(total - K.UNITS_PER_ROW) < 1e-9,
          "got %s" % total)

allkeys = [k for row in rows for (_b, _a, k, _u) in row]
check("总键数 = 64", len(allkeys) == 64, "got %d" % len(allkeys))
check("退格在第 1 行末尾", rows[0][-1][2] == K.BACKSPACE)
check("回车在第 3 行末尾", rows[2][-1][2] == K.RETURN)
check("空格在第 5 行", K.SPACE in [k for (_b, _a, k, _u) in rows[4]])

print("== 2. 键码解析 ==")
bad = []
for k in set(allkeys):
    if k in (K.IME, K.HIDE):
        continue
    if K.keycode_for(k) is None:
        bad.append(k)
check("所有按键都有虚拟键码", not bad, "缺: %s" % bad)

check("a -> 0", K.keycode_for("a") == 0)
check("空格 -> 49", K.keycode_for(K.SPACE) == 49)
check("退格 -> 51", K.keycode_for(K.BACKSPACE) == 51)
check("左方向 -> 123", K.keycode_for(K.LEFT) == 123)
check("Shift -> 56", K.keycode_for(K.SHIFT) == 56)
check("未知键返回 None", K.keycode_for("<NOPE>") is None)

# 键码不应有冲突(两个不同按键映射到同一个码 = 打错字)
seen = {}
clash = []
for k in set(allkeys):
    if k in (K.IME, K.HIDE):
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
check("锁定 Shift 后 flags 含 Shift 位", st.flags() == K.MODIFIER_FLAG[K.SHIFT])
st.toggle(K.CMD)
check("Shift+Cmd 叠加", st.flags() == K.MODIFIER_FLAG[K.SHIFT] | K.MODIFIER_FLAG[K.CMD])
check("is_locked 正确", st.is_locked(K.SHIFT) and not st.is_locked(K.OPT))
st.toggle(K.SHIFT)
check("再点取消锁定", not st.is_locked(K.SHIFT))
st.consume()
check("consume 清空", st.flags() == 0)
check("consume 返回是否原本非空", st.consume() is False)

print("== 4. 按键分发 ==")
sent = []
real_post = K.post_keycode
K.post_keycode = lambda kc, flags=0: (sent.append((kc, flags)), True)[1]

st = K.KeyState()
ok, hide = K.press("a", st)
check("普通键发出按键", sent == [(K.KEYCODE["a"], 0)] and ok and not hide, "%s" % sent)

sent.clear()
st.toggle(K.SHIFT)
ok, hide = K.press("a", st)
check("Shift 锁定时带 Shift flags",
      sent == [(K.KEYCODE["a"], K.MODIFIER_FLAG[K.SHIFT])], "%s" % sent)
check("打完一个字后 Shift 自动解锁", not st.is_locked(K.SHIFT))

sent.clear()
ok, hide = K.press(K.SHIFT, st)
check("修饰键本身不发按键事件", sent == [] and st.is_locked(K.SHIFT))

sent.clear()
st.clear()
ok, hide = K.press(K.HIDE, st)
check("收起键 -> 要求隐藏, 不发按键", hide and sent == [])

sent.clear()
ok, hide = K.press(K.IME, st)
check("中英键 -> Ctrl+Space", sent == [(K.SPACE, K.MODIFIER_FLAG[K.CTRL])], "%s" % sent)

sent.clear()
st.toggle(K.SHIFT)
sent.clear()
ok, hide = K.press(K.RETURN, st)
check("回车带 Shift flags", sent == [(36, K.MODIFIER_FLAG[K.SHIFT])], "%s" % sent)

sent.clear()
st.clear()
ok, hide = K.press("<NOPE>", st)
check("未知键不发事件且不崩", sent == [] and ok is False)

K.post_keycode = real_post

print("== 5. 面板几何 ==")
check("面板宽 = 15 键 + 14 缝 + 2 内边距",
      abs(K.PANEL_W - (15 * K.KEY_W + 14 * K.KEY_GAP + 2 * K.PAD)) < 1e-9,
      "%s" % K.PANEL_W)
check("面板高 = 5 行 + 4 缝 + 2 内边距",
      abs(K.PANEL_H - (5 * K.KEY_H + 4 * K.KEY_GAP + 2 * K.PAD)) < 1e-9,
      "%s" % K.PANEL_H)
check("面板宽 < 2560 (能放进平板屏)", K.PANEL_W < 2560, "%s" % K.PANEL_W)
check("面板高 < 400 (不挡太多内容)", K.PANEL_H < 400, "%s" % K.PANEL_H)
# 逐行累加宽度不能超出内容区
inner = K.PANEL_W - 2 * K.PAD
widest = 0.0
for row in rows:
    w = sum(u * K.KEY_W + (u - 1) * K.KEY_GAP for (_b, _a, _k, u) in row)
    w += K.KEY_GAP * (len(row) - 1)
    widest = max(widest, w)
check("最宽一行不超出内容区", widest <= inner + 1e-6, "行宽 %s > 内容 %s" % (widest, inner))

print("== 6. 显示文本 ==")
check("Shift 未锁 -> 小写", K.display_label("a", "A", False) == "a")
check("Shift 锁定 -> 大写", K.display_label("a", "A", True) == "A")
check("数字键 Shift 显示符号", K.display_label("1", "!", True) == "!")
check("Shift 锁定但无 alt -> 仍是主标签", K.display_label("esc", None, True) == "esc")

print("== 7. 焦点判定 ==")
check("AX 模块可导入", F.ax_available(), F.ax_error())
check("文本角色集合", F.TEXT_ROLES == {"AXTextField", "AXTextArea",
                                     "AXComboBox", "AXSearchField"})
check("静态文本不算输入框", "AXStaticText" not in F.TEXT_ROLES)
w = F.FocusWatcher(interval=0.0)
check("初始状态非文本", w.is_text is False)
check("status 带 ax 标记", w.status()["ax"] is True)
w.hold(0.5)
check("hold 生效", w.hold_until > 0)

print()
if FAILED:
    print("!! %d 项失败: %s" % (len(FAILED), FAILED))
    sys.exit(1)
print("全部通过")
