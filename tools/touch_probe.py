#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""触控探针：判断 macOS 27 是否把某个外接屏的触控当作「直接触控（direct touch）」处理。

区别：
  * indirect（触控板）—— NSTouch.type == 1
  * direct（触摸屏）  —— NSTouch.type == 0

用法：
  python3 touch_probe.py [秒数]
窗口会出现在「非主屏」上（也就是平板那块屏）。用手指在白色区域点/划一下，
日志会记录：touches* 回调、鼠标事件、滚轮、手势识别器、以及所有 NSEvent 类型。
结果写到 /tmp/touchprobe.log。
"""

import os
import sys
import time

import objc
from AppKit import (
    NSObject,
    NSApplication, NSApplicationActivationPolicyRegular, NSBackingStoreBuffered,
    NSColor, NSEvent, NSEventMaskAny, NSGestureRecognizer, NSMakeRect,
    NSPanGestureRecognizer, NSScreen, NSTimer, NSTouch, NSTouchPhaseBegan,
    NSTouchPhaseCancelled, NSTouchPhaseEnded, NSTouchPhaseMoved,
    NSView, NSWindow, NSWindowStyleMaskClosable, NSWindowStyleMaskTitled,
)

LOG = "/tmp/touchprobe.log"
DURATION = float(sys.argv[1]) if len(sys.argv) > 1 else 60.0
_f = open(LOG, "w", buffering=1, encoding="utf-8")


def log(msg):
    line = "[%s] %s" % (time.strftime("%H:%M:%S"), msg)
    _f.write(line + "\n")
    print(line, flush=True)


def describe_touch(t):
    try:
        pos = t.normalizedPosition()
        px, py = float(pos.x), float(pos.y)
    except Exception:
        px = py = -1.0
    try:
        tt = int(t.type())
    except Exception:
        tt = -1
    try:
        ident = str(t.identity())[:24]
    except Exception:
        ident = "?"
    try:
        dev = str(t.device())[:40]
    except Exception:
        dev = "?"
    try:
        resting = bool(t.isResting())
    except Exception:
        resting = None
    return "type=%d pos=(%.3f,%.3f) id=%s dev=%s resting=%s" % (tt, px, py, ident, dev, resting)


class ProbeView(NSView):
    def initWithFrame_(self, rect):
        self = objc.super(ProbeView, self).initWithFrame_(rect)
        if self is None:
            return None
        try:
            self.setAcceptsTouchEvents_(True)
        except Exception as e:
            log("setAcceptsTouchEvents_ 失败: %r" % (e,))
        return self

    def acceptsFirstResponder(self):
        return True

    # ---- 原始触摸 ----
    @objc.python_method
    def _dump(self, phase, event):
        try:
            touches = event.touchesMatchingPhase_inView_(phase, self)
            n = len(touches) if touches is not None else 0
        except Exception as e:
            log("取 touches 失败: %r" % (e,))
            touches, n = [], 0
        log("TOUCH phase=%d 数量=%d" % (phase, n))
        for t in (touches or []):
            log("    " + describe_touch(t))

    def touchesBeganWithEvent_(self, event):
        self._dump(NSTouchPhaseBegan, event)

    def touchesMovedWithEvent_(self, event):
        self._dump(NSTouchPhaseMoved, event)

    def touchesEndedWithEvent_(self, event):
        self._dump(NSTouchPhaseEnded, event)

    def touchesCancelledWithEvent_(self, event):
        self._dump(NSTouchPhaseCancelled, event)

    # ---- 鼠标（对照：如果触控被转成鼠标，会走这里）----
    def mouseDown_(self, e):
        log("MOUSE down @ %.0f,%.0f" % (e.locationInWindow().x, e.locationInWindow().y))

    def mouseDragged_(self, e):
        log("MOUSE drag @ %.0f,%.0f" % (e.locationInWindow().x, e.locationInWindow().y))

    def mouseUp_(self, e):
        log("MOUSE up   @ %.0f,%.0f" % (e.locationInWindow().x, e.locationInWindow().y))

    def scrollWheel_(self, e):
        log("SCROLL dy=%.2f dx=%.2f" % (e.scrollingDeltaY(), e.scrollingDeltaX()))

    def magnifyWithEvent_(self, e):
        log("MAGNIFY %.3f" % e.magnification())

    def swipeWithEvent_(self, e):
        log("SWIPE dx=%.1f dy=%.1f" % (e.deltaX(), e.deltaY()))

    def pan_(self, g):
        try:
            st = int(g.state())
            loc = g.locationInView_(self)
            log("PAN state=%d @ %.0f,%.0f" % (st, loc.x, loc.y))
        except Exception as e:
            log("PAN err %r" % (e,))

    def drawRect_(self, rect):
        NSColor.whiteColor().set()
        from AppKit import NSBezierPath
        NSBezierPath.fillRect_(rect)


class TimerTarget(objc.lookUpClass("NSObject")):
    def tick_(self, timer):
        log("=== 探针结束（%.0f 秒到）===" % DURATION)
        NSApplication.sharedApplication().stop_(None)
        NSApplication.sharedApplication().terminate_(None)


def start_hid_probe():
    """旁路监听平板触摸屏的原始 HID 报告 —— 证明硬件/驱动层到底有没有数据。

    如果这里一直有报告、而 AppKit 的 touches*/mouse* 一个都没有，
    就说明：设备在工作，但 macOS 不把它当作输入源（我们只能自己合成事件）。
    """
    try:
        import Quartz
        from CoreFoundation import CFRunLoopGetCurrent, kCFRunLoopDefaultMode
    except Exception as e:
        log("Quartz 不可用: %r" % (e,))
        return
    try:
        mgr = Quartz.IOHIDManagerCreate(None, 0)
        Quartz.IOHIDManagerSetDeviceMatchingMultiple(
            mgr, [{Quartz.kIOHIDDeviceUsagePageKey: 0x0D,
                   Quartz.kIOHIDDeviceUsageKey: 0x04}])
        state = {"n": 0}

        def _cb(context, result, sender, rtype, rid, report, rlen):
            state["n"] += 1
            n = state["n"]
            if n <= 3 or n % 200 == 0:
                try:
                    dev = Quartz.IOHIDDeviceGetProperty(sender, Quartz.kIOHIDProductKey)
                    vid = Quartz.IOHIDDeviceGetProperty(sender, Quartz.kIOHIDVendorIDKey)
                    pid = Quartz.IOHIDDeviceGetProperty(sender, Quartz.kIOHIDProductIDKey)
                except Exception:
                    dev = vid = pid = "?"
                log("HID 报告 #%d len=%d id=%d dev=%r vid=%r pid=%r"
                    % (n, rlen, rid, dev, vid, pid))

        Quartz.IOHIDManagerRegisterInputReportCallback(mgr, _cb, None)
        Quartz.IOHIDManagerScheduleWithRunLoop(mgr, CFRunLoopGetCurrent(),
                                               kCFRunLoopDefaultMode)
        rc = Quartz.IOHIDManagerOpen(mgr, 0)
        log("HID 旁路监听已开: rc=%s（0=成功）" % rc)
    except Exception as e:
        log("HID 旁路监听失败: %r" % (e,))


def pick_screen():
    screens = list(NSScreen.screens())
    for i, s in enumerate(screens):
        f = s.frame()
        log("屏幕[%d] frame=%.0fx%.0f @ %.0f,%.0f" % (i, f.size.width, f.size.height,
                                                   f.origin.x, f.origin.y))
    # 优先找 1704x1136（平板当前逻辑分辨率）或非主屏
    for s in screens:
        f = s.frame()
        if abs(f.size.width - 1704) < 60 or abs(f.size.height - 1136) < 60:
            log("选中：尺寸匹配平板的屏 %.0fx%.0f" % (f.size.width, f.size.height))
            return s
    main = NSScreen.mainScreen()
    for s in screens:
        if s is not main:
            log("选中：非主屏 %.0fx%.0f" % (s.frame().size.width, s.frame().size.height))
            return s
    log("选中：主屏（没找到第二块屏）")
    return main


def main():
    log("=== 触控探针启动，持续 %.0f 秒 ===" % DURATION)
    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(NSApplicationActivationPolicyRegular)

    # 全局事件类型记录（只看本 App 收到的）
    TYPE_NAMES = {1: "左键按", 2: "左键抬", 5: "鼠标移动", 6: "左键拖", 8: "光标进",
                  9: "光标出", 12: "修饰键", 13: "AppKitDefined", 14: "SystemDefined",
                  22: "滚轮", 23: "TabletPoint", 24: "TabletProx", 29: "Gesture",
                  30: "Magnify", 31: "Swipe", 34: "Pressure", 37: "DirectTouch"}
    _counts = {}

    def _monitor(event):
        try:
            t = int(event.type())
            _counts[t] = _counts.get(t, 0) + 1
            c = _counts[t]
            if t == 37 or c <= 2 or c % 200 == 0:
                log("EVENT type=%d(%s) n=%d window=%r"
                    % (t, TYPE_NAMES.get(t, "?"), c, str(event.window())[:26]))
                if t == 37:
                    try:
                        for tt in (event.touchesMatchingPhase_inView_(1, view) or []):
                            log("    DIRECT " + describe_touch(tt))
                    except Exception:
                        pass
        except Exception:
            pass
        return event

    try:
        NSEvent.addLocalMonitorForEventsMatchingMask_handler_(NSEventMaskAny, _monitor)
    except Exception as e:
        log("事件监视器注册失败: %r" % (e,))

    scr = pick_screen()
    f = scr.frame()
    # 铺满该屏的下半部分（保证好点）
    rect = NSMakeRect(f.origin.x + 40, f.origin.y + 40, f.size.width - 80, f.size.height * 0.55)
    win = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
        rect, NSWindowStyleMaskTitled | NSWindowStyleMaskClosable,
        NSBackingStoreBuffered, False)
    win.setTitle_("Touch Probe — 请用手指点这块白色区域")
    view = ProbeView.alloc().initWithFrame_(NSMakeRect(0, 0, rect.size.width, rect.size.height))
    win.setContentView_(view)
    win.setLevel_(3)  # floating，保证在最前面
    win.makeKeyAndOrderFront_(None)
    win.makeFirstResponder_(view)
    app.activateIgnoringOtherApps_(True)
    try:
        # ★顺序很关键：先挂进窗口，再开触摸接收（在 init 里设会被 AppKit 丢掉）
        view.setAcceptsTouchEvents_(True)
        view.setWantsRestingTouches_(True)
        view.setAllowedTouchTypes_(1)      # 只收 direct 触摸
        log("视图配置: acceptsTouchEvents=%r allowedTouchTypes=%r wantsResting=%r"
            % (view.acceptsTouchEvents(), view.allowedTouchTypes(),
               view.wantsRestingTouches()))
    except Exception as e:
        log("视图 direct 配置失败: %r" % (e,))
    try:
        scr0 = NSScreen.screens()[0]
        log("屏幕触控能力: touchCapabilities=%r _isTouchScreen=%r"
            % (scr0.touchCapabilities(), scr0._isTouchScreen()))
    except Exception as e:
        log("读屏幕触控能力失败: %r" % (e,))
    log("窗口状态: isKey=%r appActive=%r"
        % (bool(win.isKeyWindow()), bool(app.isActive())))

    # 手势识别器：分别注册「只吃 direct」和「只吃 indirect」两种
    for name, mask in (("direct", 1), ("indirect", 2)):
        try:
            g = NSPanGestureRecognizer.alloc().initWithTarget_action_(view, "pan:")
            g.setAllowedTouchTypes_(mask)
            view.addGestureRecognizer_(g)
            log("手势识别器已加：pan %s (mask=%d)" % (name, mask))
        except Exception as e:
            log("手势识别器 %s 注册失败: %r" % (name, e))

    # 旁路监听 HID 原始报告（对照组：证明触摸硬件到底有没有在发数据）
    start_hid_probe()

    # 1 秒后再抢一次焦点并打印状态（启动瞬间的 activate 常被前台 App 顶回去）
    class _Activate(NSObject):
        def fire_(self, t):
            try:
                app.activateIgnoringOtherApps_(True)
                win.makeKeyAndOrderFront_(None)
                win.makeFirstResponder_(view)
                log("激活重试: isKey=%r appActive=%r acceptsTouch=%r"
                    % (bool(win.isKeyWindow()), bool(app.isActive()),
                       view.acceptsTouchEvents()))
            except Exception as e:
                log("激活重试失败: %r" % (e,))

    _act = _Activate.alloc().init()
    NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
        1.0, _act, "fire:", None, False)

    # 定时退出
    helper = TimerTarget.alloc().init()
    NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
        DURATION, helper, "tick:", None, False)
    log("窗口已显示，等待触摸……")
    app.run()
    log("=== 退出 ===")


if __name__ == "__main__":
    main()
