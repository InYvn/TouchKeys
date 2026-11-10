#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""切换 macOS 输入源（TIS API，不依赖用户快捷键）。

系统默认的 Ctrl+Space 在很多机器上被关掉/改掉，所以“中/英”键直接调
Text Input Sources 的公开 API 轮换已启用的键盘输入源。
"""

import ctypes
import ctypes.util

_cf = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
_carbon = ctypes.CDLL("/System/Library/Frameworks/Carbon.framework/Carbon")

CFStringRef = ctypes.c_void_p
CFArrayRef = ctypes.c_void_p
CFIndex = ctypes.c_long

_cf.CFStringCreateWithCString.restype = CFStringRef
_cf.CFStringCreateWithCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_uint32]
_cf.CFArrayGetCount.restype = CFIndex
_cf.CFArrayGetCount.argtypes = [CFArrayRef]
_cf.CFArrayGetValueAtIndex.restype = ctypes.c_void_p
_cf.CFArrayGetValueAtIndex.argtypes = [CFArrayRef, CFIndex]
_cf.CFStringGetCString.restype = ctypes.c_bool
_cf.CFStringGetCString.argtypes = [CFStringRef, ctypes.c_char_p, CFIndex, ctypes.c_uint32]
_cf.CFBooleanGetValue.restype = ctypes.c_bool
_cf.CFBooleanGetValue.argtypes = [ctypes.c_void_p]
_cf.CFRelease.argtypes = [ctypes.c_void_p]

_carbon.TISCreateInputSourceList.restype = CFArrayRef
_carbon.TISCreateInputSourceList.argtypes = [ctypes.c_void_p, ctypes.c_bool]
_carbon.TISCopyCurrentKeyboardInputSource.restype = ctypes.c_void_p
_carbon.TISGetInputSourceProperty.restype = ctypes.c_void_p
_carbon.TISGetInputSourceProperty.argtypes = [ctypes.c_void_p, CFStringRef]
_carbon.TISSelectInputSource.restype = ctypes.c_int32
_carbon.TISSelectInputSource.argtypes = [ctypes.c_void_p]

KCFSTRING_ENCODING_UTF8 = 0x08000100


def _key(name):
    return _cf.CFStringCreateWithCString(None, name.encode(), KCFSTRING_ENCODING_UTF8)


def _str(ref):
    if not ref:
        return ""
    buf = ctypes.create_string_buffer(512)
    if _cf.CFStringGetCString(ref, buf, len(buf), KCFSTRING_ENCODING_UTF8):
        return buf.value.decode("utf-8", "replace")
    return ""


def _prop(src, key):
    return _carbon.TISGetInputSourceProperty(src, key)


def enabled_sources():
    """[(id, name, source_ref)] —— 已启用、可切换的键盘输入源。"""
    k_cat = _key("TISPropertyInputSourceCategory")
    k_en = _key("TISPropertyInputSourceIsEnabled")
    k_sel = _key("TISPropertyInputSourceIsSelectCapable")
    k_id = _key("TISPropertyInputSourceID")
    k_name = _key("TISPropertyLocalizedName")
    out = []
    try:
        arr = _carbon.TISCreateInputSourceList(None, False)
        if not arr:
            return out
        for i in range(_cf.CFArrayGetCount(arr)):
            src = _cf.CFArrayGetValueAtIndex(arr, i)
            cat = _str(_prop(src, k_cat))
            if cat != "TISCategoryKeyboardInputSource":
                continue
            en = _prop(src, k_en)
            if en and not _cf.CFBooleanGetValue(en):
                continue
            sel = _prop(src, k_sel)
            if sel and not _cf.CFBooleanGetValue(sel):
                continue
            out.append((_str(_prop(src, k_id)), _str(_prop(src, k_name)), src))
    finally:
        for k in (k_cat, k_en, k_sel, k_id, k_name):
            _cf.CFRelease(k)
    return out


def current_id():
    src = _carbon.TISCopyCurrentKeyboardInputSource()
    if not src:
        return ""
    k_id = _key("TISPropertyInputSourceID")
    try:
        return _str(_prop(src, k_id))
    finally:
        _cf.CFRelease(k_id)
        _cf.CFRelease(src)


def switch_next():
    """切到下一个输入源；返回新输入源 id（失败返回空串）。"""
    srcs = enabled_sources()
    if len(srcs) < 2:
        return ""
    cur = current_id()
    ids = [s[0] for s in srcs]
    try:
        idx = ids.index(cur)
    except ValueError:
        idx = -1
    nxt = srcs[(idx + 1) % len(srcs)]
    rc = _carbon.TISSelectInputSource(nxt[2])
    return nxt[0] if rc == 0 else ""
