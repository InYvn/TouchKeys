#!/usr/bin/env python3
"""AppKit .direct 手势验证窗口。

按苹果推荐路径验证原生触控：
  - 真实窗口中的视图
  - 手势识别器 allowedTouchTypes = .direct（= 1）
  - 观察 began / changed / ended 回调，而不是只数 NSEvent 编号
  - 视图本身也实现 touchesBegan/Moved/Ended 作为对照
  - 同时挂 NSEvent type 37 监视器做交叉检查

用法: python direct_touch_test.py [秒数]
日志: /tmp/direct_touch_test.log
"""
import sys
import time

import objc
from AppKit import (
    NSApplication,
    NSBackingStoreBuffered,
    NSColor,
    NSEvent,
    NSGestureRecognizer,
    NSObject,
    NSPanGestureRecognizer,
    NSClickGestureRecognizer,
    NSScreen,
    NSTimer,
    NSView,
    NSWindow,
    NSWindowStyleMaskClosable,
    NSWindowStyleMaskResizable,
    NSWindowStyleMaskTitled,
)

LOG_PATH = "/tmp/direct_touch_test.log"
_logf = open(LOG_PATH, "a", buffering=1)


def log(msg):
    _logf.write("[%s] %s\n" % (time.strftime("%H:%M:%S"), msg))


STATE = {0: "possible", 1: "began", 2: "changed", 3: "ended", 4: "cancelled", 5: "failed"}


class TestView(NSView):
    def initWithFrame_(self, rect):
        self = objc.super(TestView, self).initWithFrame_(rect)
        if self is None:
            return None
        self.setWantsLayer_(True)
        self.layer().setBackgroundColor_(NSColor.blackColor().CGColor())
        return self

    def acceptsFirstResponder(self):
        return True

    def acceptsFirstMouse_(self, event):
        return True

    # ---- 鼠标路径（对照组）----
    def mouseDown_(self, event):
        log("MOUSE down")

    def mouseUp_(self, event):
        log("MOUSE up")

    # ---- 触摸路径（若系统派发 direct touch 才会进来）----
    @objc.python_method
    def _count(self, event, phase):
        try:
            ts = event.touchesMatchingPhase_inView_(phase, self) or []
            return len(ts)
        except Exception:
            return -1

    def touchesBeganWithEvent_(self, event):
        log("VIEW touchesBegan n=%d" % self._count(event, 1))

    def touchesMovedWithEvent_(self, event):
        log("VIEW touchesMoved n=%d" % self._count(event, 2))

    def touchesEndedWithEvent_(self, event):
        log("VIEW touchesEnded n=%d" % self._count(event, 8))

    def touchesCancelledWithEvent_(self, event):
        log("VIEW touchesCancelled n=%d" % self._count(event, 16))


class Handler(NSObject):
    def pan_(self, g):
        st = int(g.state())
        try:
            n = int(g.numberOfTouches())
        except Exception:
            n = -1
        log("PAN state=%s n=%d" % (STATE.get(st, st), n))

    def click_(self, g):
        st = int(g.state())
        try:
            n = int(g.numberOfTouches())
        except Exception:
            n = -1
        log("CLICK state=%s n=%d" % (STATE.get(st, st), n))


class Tick(NSObject):
    def fire_(self, timer):
        from AppKit import NSWorkspace
        front = NSWorkspace.sharedWorkspace().frontmostApplication()
        log("  [active] isKey=%r appActive=%r frontmost=%r"
            % (bool(WIN.isKeyWindow()), bool(APP.isActive()),
               front.localizedName() if front else None))


def main():
    duration = float(sys.argv[1]) if len(sys.argv) > 1 else 120.0

    global APP, WIN
    APP = NSApplication.sharedApplication()
    APP.setActivationPolicy_(0)

    screen = NSScreen.screens()[0]
    f = screen.frame()
    rect = ((f.origin.x + 60, f.origin.y + 60), (f.size.width - 120, f.size.height - 120))

    WIN = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
        rect,
        NSWindowStyleMaskTitled | NSWindowStyleMaskClosable | NSWindowStyleMaskResizable,
        NSBackingStoreBuffered,
        False,
    )
    WIN.setTitle_("DIRECT TOUCH TEST — 请用手指触摸本窗口")

    view = TestView.alloc().initWithFrame_(((0, 0), rect[1]))
    WIN.setContentView_(view)
    WIN.setLevel_(3)
    WIN.orderFrontRegardless()
    WIN.makeKeyAndOrderFront_(None)
    WIN.makeFirstResponder_(view)
    APP.activateIgnoringOtherApps_(True)
    try:
        from AppKit import NSRunningApplication
        NSRunningApplication.currentApplication().activateWithOptions_(2)
    except Exception as e:
        log("activateWithOptions 失败: %r" % (e,))

    # 关键：视图只接收 direct 触摸
    try:
        view.setAllowedTouchTypes_(1)
        view.setWantsRestingTouches_(True)
    except Exception as e:
        log("view allowedTouchTypes 设置失败: %r" % (e,))

    handler = Handler.alloc().init()

    pan = NSPanGestureRecognizer.alloc().initWithTarget_action_(handler, "pan:")
    pan.setAllowedTouchTypes_(1)          # .direct
    view.addGestureRecognizer_(pan)

    click = None  # 不挂 click：它会吞事件，无法区分鼠标/触摸来源

    log("=== 启动 ===")
    try:
        from Foundation import NSBundle
        _b = NSBundle.mainBundle()
        log("bundle: id=%r path=%r" % (_b.bundleIdentifier(), _b.bundlePath()))
    except Exception as e:
        log("bundle 读取失败: %r" % (e,))
    log("屏幕: touchCapabilities=%r _isTouchScreen=%r"
        % (screen.touchCapabilities(), screen._isTouchScreen()))
    log("视图: allowedTouchTypes=%r wantsRestingTouches=%r"
        % (view.allowedTouchTypes(), view.wantsRestingTouches()))
    log("手势: pan.allowedTouchTypes=%r（不挂 click，避免吞事件）"
        % (pan.allowedTouchTypes(),))

    # 事件监视器：鼠标/滚轮/DirectTouch 全记录（限流，避免刷屏）
    NAMES = {1: "左键按", 2: "左键抬", 5: "移动", 6: "拖拽", 22: "滚轮", 37: "DirectTouch"}
    COUNTS = {}

    def monitor(event):
        t = int(event.type())
        if t not in NAMES:
            return event
        COUNTS[t] = COUNTS.get(t, 0) + 1
        c = COUNTS[t]
        if t == 37 or c <= 3 or c % 100 == 0:
            extra = ""
            if t == 37:
                try:
                    extra = " touches=%d" % len(event.touchesMatchingPhase_inView_(1, view) or [])
                except Exception:
                    extra = " (取 touches 失败)"
            log("EV%d %s n=%d%s" % (t, NAMES[t], c, extra))
        return event

    mask = (1 << 1) | (1 << 2) | (1 << 5) | (1 << 6) | (1 << 22) | (1 << 37)
    NSEvent.addLocalMonitorForEventsMatchingMask_handler_(mask, monitor)

    tick = Tick.alloc().init()
    NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(5.0, tick, "fire:", None, True)

    def quit_(_timer):
        log("=== 结束 ===")
        APP.terminate_(None)

    # 退出定时器
    class Quitter(NSObject):
        def fire_(self, timer):
            log("=== 结束 ===")
            APP.terminate_(None)

    NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
        duration, Quitter.alloc().init(), "fire:", None, False
    )

    APP.run()


if __name__ == "__main__":
    main()
