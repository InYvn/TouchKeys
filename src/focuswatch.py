#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""焦点监视 —— 判断 macOS 的键盘焦点是否落在「可输入文本控件」上。

用途: 笔尖点中输入框 -> 自动呼出屏幕键盘; 焦点离开 -> 自动收回。

浏览器网页内的输入框（Edge / Chrome 等 Chromium 系）默认不会出现在 AX 树里，
需要先给该 App 的 AX 元素打开 AXEnhancedUserInterface（Chromium 的公开约定），
否则系统级 AXFocusedUIElement 只会返回 None 或 AXWebArea。
"""

import time

try:
    from ApplicationServices import (
        AXUIElementCreateSystemWide,
        AXUIElementCreateApplication,
        AXUIElementCopyAttributeValue,
        AXUIElementSetAttributeValue,
        AXUIElementGetPid,
        kAXFocusedUIElementAttribute,
        kAXRoleAttribute,
        kAXSubroleAttribute,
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

# Chromium 系浏览器：必须显式打开网页 AX 树
BROWSERS = frozenset((
    "com.microsoft.edgemac",
    "com.microsoft.edgemac.beta",
    "com.microsoft.edgemac.dev",
    "com.google.Chrome",
    "com.google.Chrome.beta",
    "com.google.Chrome.canary",
    "org.chromium.Chromium",
    "com.brave.Browser",
    "com.vivaldi.Vivaldi",
    "com.operasoftware.Opera",
    "company.thebrowser.Browser",     # Arc
))

_enhanced_at = {}          # pid -> monotonic 时间
_enhanced_log = []         # [(pid, bundle, ok)]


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


def _attr_err(el, name):
    """(值, 错误码) —— 诊断用。"""
    try:
        err, val = AXUIElementCopyAttributeValue(el, name, None)
        return (val if err == 0 else None), err
    except Exception as e:
        return None, -1


def front_app():
    """(pid, bundle_id, name)。"""
    try:
        from AppKit import NSWorkspace
        a = NSWorkspace.sharedWorkspace().frontmostApplication()
        if a is None:
            return (0, "", "")
        return (a.processIdentifier(), a.bundleIdentifier() or "", a.localizedName() or "")
    except Exception:
        return (0, "", "")


def enable_web_accessibility(pid, force=False):
    """给 Chromium 系 App 打开 AXEnhancedUserInterface，让网页控件进 AX 树。

    每次调用带 3 秒节流；返回是否真的下发过。
    """
    if not _AX_OK or not pid:
        return False
    now = time.monotonic()
    if not force and now - _enhanced_at.get(pid, 0.0) < 3.0:
        return False
    _enhanced_at[pid] = now
    ok = False
    try:
        app_el = AXUIElementCreateApplication(pid)
        for attr in ("AXEnhancedUserInterface", "AXManualAccessibility"):
            try:
                err = AXUIElementSetAttributeValue(app_el, attr, True)
                ok = ok or err == 0
            except Exception:
                pass
    except Exception:
        pass
    if ok and (pid, "") not in _enhanced_log:
        _enhanced_log.append((pid, ""))
    return ok


def _focused_element():
    """系统级焦点元素；取不到时退回前台 App 的 AXFocusedUIElement。"""
    el, _err = _attr_err(AXUIElementCreateSystemWide(), kAXFocusedUIElementAttribute)
    if el is not None:
        return el
    pid, _bundle, _name = front_app()
    if pid:
        try:
            app_el = AXUIElementCreateApplication(pid)
            el, _err = _attr_err(app_el, kAXFocusedUIElementAttribute)
            return el
        except Exception:
            return None
    return None


def focused_info():
    """(是否可输入, role, diag dict)。diag 用于日志定位。"""
    diag = {"role": None, "sub": None, "err": None, "pid": None,
            "app": "", "bundle": "", "enabled": None, "web": False}
    if not _AX_OK:
        diag["err"] = "no-ax-module"
        return False, None, diag
    fpid, bundle, name = front_app()
    diag.update({"app": name, "bundle": bundle, "pid": fpid})
    if bundle in BROWSERS:
        diag["web"] = True
        enable_web_accessibility(fpid)
    el = _focused_element()
    if el is None:
        return False, None, diag
    try:
        ep = AXUIElementGetPid(el)
        diag["pid"] = int(ep)
    except Exception:
        pass
    role, err = _attr_err(el, kAXRoleAttribute)
    diag["err"] = err
    role = str(role) if role is not None else None
    diag["role"] = role
    sub = _attr(el, kAXSubroleAttribute)
    diag["sub"] = str(sub) if sub is not None else None
    if role not in TEXT_ROLES:
        return False, role, diag
    en = _attr(el, kAXEnabledAttribute)
    diag["enabled"] = None if en is None else bool(en)
    if en is not None and not bool(en):
        return False, role, diag
    return True, role, diag


def focused_role():
    """当前系统级焦点元素的 AXRole(失败返回 None)。"""
    return focused_info()[1]


def focused_is_text():
    """焦点是否在**可输入**文本控件上 -> (bool, role)。

    不确定的一律 False: 宁可少弹一次键盘, 也不要在用户点按钮/菜单时冒出键盘。
    """
    ok, role, _diag = focused_info()
    return ok, role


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
        self.diag = {}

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
        ok, role, diag = focused_info()
        self.diag = diag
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
