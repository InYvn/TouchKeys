#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""TouchKeys 插件入口 —— 由宿主（Mipad DP Touch）动态加载。

宿主约定（api = 1）:
    mod = <import touchkeys_plugin>
    ctl = mod.create(on_hide=..., log=...)
    ctl.show() / ctl.hide() / ctl.toggle() / ctl.is_visible
    ctl.set_auto(True) / ctl.tick()      # tick 由宿主定时器驱动
    ctl.close()                          # 卸载前收尾

插件不自带菜单栏/Dock 入口，也不检查权限：权限是宿主进程的事。
"""

import json
import os

import objc

from .focuswatch import FocusWatcher
from .panel import ScreenKeyboard

_PKG_DIR = os.path.dirname(os.path.abspath(__file__))
_MANIFEST = os.path.join(os.path.dirname(_PKG_DIR), "plugin.json")


def _meta():
    try:
        with open(_MANIFEST, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


META = _meta()
PLUGIN_ID = META.get("id", "touchkeys")
VERSION = META.get("version", "0.0.0")
MIN_HOST = META.get("min_host", "0.0.0")
API = int(META.get("api", 1))


class Controller:
    """键盘面板 + 焦点跟随，生命周期交给宿主。"""

    def __init__(self, on_hide=None, log=None):
        self._log = log or (lambda _m: None)
        self._on_hide = on_hide
        self.kb = ScreenKeyboard.alloc().initWithCallback_(self._hidden_)
        self.fw = FocusWatcher()
        self.auto = False
        self.kb.logger = self._key_

    @objc.python_method
    def _hidden_(self, _flag=True):
        if self._on_hide is not None:
            self._on_hide()

    @objc.python_method
    def _key_(self, key):
        self._log("plugin key %r" % (key,))

    @property
    def is_visible(self):
        return bool(getattr(self.kb, "visible", False))

    @objc.python_method
    def show(self):
        self.kb.show()
        self.fw.hold(0.6)

    @objc.python_method
    def hide(self):
        self.kb.hide("插件收起")

    @objc.python_method
    def toggle(self):
        if self.is_visible:
            self.hide()
        else:
            self.show()
        return self.is_visible

    @objc.python_method
    def set_auto(self, on):
        self.auto = bool(on)
        if not self.auto:
            self.hide()

    @objc.python_method
    def tick(self):
        """宿主定时器每拍调用；只在自动模式下起作用。"""
        if not self.auto:
            return
        self.fw.tick()
        if not self.fw.changed:
            return
        if self.fw.is_text:
            self.show()
        else:
            self.hide()

    @objc.python_method
    def close(self):
        try:
            self.kb.hide("插件卸载")
        except Exception:
            pass


def create(on_hide=None, log=None):
    return Controller(on_hide=on_hide, log=log)
