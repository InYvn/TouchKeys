#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""焦点监视 —— 判断 macOS 的键盘焦点是否落在「可输入文本控件」上。

用途: 笔尖点中输入框 -> 自动呼出屏幕键盘; 焦点离开 -> 自动收回。
见 dptouch_keyboard.py 的键盘本体。

实现说明
--------
* 只用**公开** AX (Accessibility) API, 复用「辅助功能」权限(与合成鼠标事件同一个)。
* 用**轮询**而不是 AXObserver:
  - AXObserver 要针对每个前台 app 单独注册、还要处理 app 切换/退出, 坑多;
  - 单次 AX 查询在本机 <1ms, 0.3s 轮一次完全无感, 且跨 app 行为一致。
* **任何一步失败都返回安全值 False**, 绝不抛异常: 没给权限时这个功能应当只是
  "不工作", 而不是把整个 app 带崩。
"""

import time

try:
    from ApplicationServices import (
        AXUIElementCreateSystemWide,
        AXUIElementCopyAttributeValue,
        kAXFocusedUIElementAttribute,
        kAXRoleAttribute,
        kAXEnabledAttribute,
    )
    _AX_OK = True
    _AX_ERR = ""
except Exception as _e:                                  # pragma: no cover
    _AX_OK = False
    _AX_ERR = str(_e)

# 这些 AXRole 才是「能打字」的控件
TEXT_ROLES = frozenset((
    "AXTextField",      # 单行输入框
    "AXTextArea",       # 多行文本域
    "AXComboBox",       # 可编辑下拉框
    "AXSearchField",    # 搜索框
))

# 常见但不是输入框的角色, 单列出来是为了让日志好读(它们会被正常排除)
NON_TEXT_ROLES = frozenset((
    "AXStaticText", "AXHeading", "AXButton", "AXMenuItem",
    "AXImage", "AXLink", "AXGroup", "AXWebArea", "AXScrollArea",
))


def ax_available():
    """AX API 是否导入成功(不代表有权限)。"""
    return _AX_OK


def ax_error():
    return _AX_ERR


def _attr(el, name):
    """读一个 AX 属性; 失败返回 None。"""
    try:
        err, val = AXUIElementCopyAttributeValue(el, name, None)
    except Exception:
        return None
    return val if err == 0 else None


def _focused_element():
    try:
        return _attr(AXUIElementCreateSystemWide(), kAXFocusedUIElementAttribute)
    except Exception:
        return None


def focused_role():
    """当前系统级焦点元素的 AXRole(失败返回 None)。"""
    el = _focused_element()
    if el is None:
        return None
    role = _attr(el, kAXRoleAttribute)
    return str(role) if role is not None else None


def focused_is_text():
    """焦点是否在**可输入**文本控件上 -> (bool, role)。

    不确定的一律 False: 宁可少弹一次键盘, 也不要在用户点按钮/菜单时冒出键盘。
    """
    if not _AX_OK:
        return False, None
    el = _focused_element()
    if el is None:
        return False, None
    role = _attr(el, kAXRoleAttribute)
    role = str(role) if role is not None else None
    if role not in TEXT_ROLES:
        return False, role
    # 灰掉的输入框不接受输入
    en = _attr(el, kAXEnabledAttribute)
    if en is not None and not bool(en):
        return False, role
    return True, role


class FocusWatcher:
    """节流轮询 + 状态翻转通知。

    用法::

        w = FocusWatcher()
        ...
        w.tick()              # 主循环里随便频繁调用, 内部按 interval 节流
        if w.changed:         # 焦点"是否在输入框"发生了翻转
            show_or_hide(w.is_text)

    另外提供 ``hold_until``: 显示/隐藏键盘时系统焦点会短暂抖动, 用它压住误判。
    """

    def __init__(self, interval=0.3):
        self.interval = interval
        self.is_text = False
        self.role = None
        self.changed = False
        self.polls = 0
        self.hold_until = 0.0        # 到这个时刻之前不改变状态
        self._next = 0.0

    def hold(self, seconds=0.6):
        """压住 <seconds> 秒内的状态变化(防抖)。"""
        self.hold_until = time.monotonic() + seconds
        self._next = self.hold_until

    def force(self):
        """忽略节流立刻查一次。"""
        self._next = 0.0
        return self.tick()

    def tick(self, now=None):
        now = time.monotonic() if now is None else now
        if now < self._next:
            self.changed = False
            return self.is_text
        self._next = now + self.interval
        self.polls += 1
        ok, role = focused_is_text()
        if now < self.hold_until:
            # 防抖窗口内: 丢弃结果, 但记下角色便于日志
            self.role = role
            self.changed = False
            return self.is_text
        self.changed = (ok != self.is_text)
        self.is_text, self.role = ok, role
        return self.is_text

    def status(self):
        return {
            "text": self.is_text,
            "role": self.role,
            "polls": self.polls,
            "ax": _AX_OK,
        }
