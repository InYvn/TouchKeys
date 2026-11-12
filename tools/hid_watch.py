#!/usr/bin/env python3
"""被动 HID 监听（修正版）：只统计上报，不合成任何事件。

修正点：
  1. 匹配模式用 auto（笔 0x02 + 触摸 0x04）；原来默认 pen 只认笔接口
  2. 打开后轮询等待设备枚举（重插/重绑后设备不会立刻出现）
  3. 打印每个匹配到的接口的 VID/PID/Usage，确认真的接上了

用法: python hid_watch.py [秒数]
"""
import ctypes
import os
import sys
import time

_src = os.environ.get("HID_BRIDGE_SRC")
if not _src:
    raise SystemExit("请设置 HID_BRIDGE_SRC 指向包含 hid_bridge.py 的目录")
sys.path.insert(0, _src)

import hid_bridge as hb  # noqa: E402

seconds = float(sys.argv[1]) if len(sys.argv) > 1 else 90.0
mode = "auto"

print("===== 被动监听 %.0fs（mode=%s，不合成事件）%s ====="
      % (seconds, mode, time.strftime("%H:%M:%S")), flush=True)

iokit, cf, cfstr = hb.iokit, hb.cf, hb.cfstr

mgr = iokit.IOHIDManagerCreate(None, 0)
iokit.IOHIDManagerSetDeviceMatchingMultiple(mgr, hb.make_match(mode))

cb = hb.make_cb()
hb.KEEP.append(cb)
iokit.IOHIDManagerRegisterInputValueCallback(mgr, cb, None)
iokit.IOHIDManagerScheduleWithRunLoop(mgr, cf.CFRunLoopGetCurrent(), cfstr(hb.DEFAULT_MODE))

rc = iokit.IOHIDManagerOpen(mgr, 0)
print("IOHIDManagerOpen rc=%r" % (rc,), flush=True)
if rc != 0:
    print("  打不开：缺『输入监控』权限或设备被独占", flush=True)

# 轮询等待设备出现（最多 8 秒）
devs = None
n = 0
for i in range(16):
    devs = iokit.IOHIDManagerCopyDevices(mgr)
    n = cf.CFSetGetCount(devs) if devs else 0
    print("  t+%.1fs  接口数=%d" % (i * 0.5, n), flush=True)
    if n:
        print("  已匹配 %d 个接口" % n, flush=True)
        break

# 监听
end = time.time() + seconds
while time.time() < end:
    cf.CFRunLoopRunInMode(cfstr(hb.DEFAULT_MODE), 0.1, False)

hb.dump_stats("被动监听结果")
print("done", flush=True)
