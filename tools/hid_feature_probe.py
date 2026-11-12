#!/usr/bin/env python3
"""枚举触控接口的 Feature Report：哪些 ID 存在、返回什么、是否 STALL。

用设备匹配回调拿 device ref（CFSetGetValues 会段错误，不用它）。
不修改设备状态，只做 GetReport 读取。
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

iokit, cf, cfstr = hb.iokit, hb.cf, hb.cfstr

iokit.IOHIDDeviceGetReport.restype = ctypes.c_int
iokit.IOHIDDeviceGetReport.argtypes = [
    ctypes.c_void_p, ctypes.c_int, ctypes.c_long,
    ctypes.POINTER(ctypes.c_ubyte), ctypes.POINTER(ctypes.c_long),
]
iokit.IOHIDManagerRegisterDeviceMatchingCallback.restype = None
iokit.IOHIDManagerRegisterDeviceMatchingCallback.argtypes = [
    ctypes.c_void_p, ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_int,
                                      ctypes.c_void_p, ctypes.c_void_p), ctypes.c_void_p,
]

TYPE_FEATURE = 2
BUF = 256
DEVS = []

CB = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)


def _on_device(ctx, result, sender, device):
    if device:
        DEVS.append(device)


mgr = iokit.IOHIDManagerCreate(None, 0)
iokit.IOHIDManagerSetDeviceMatchingMultiple(mgr, hb.make_match("auto"))
cb = CB(_on_device)
iokit.IOHIDManagerRegisterDeviceMatchingCallback(mgr, cb, None)
iokit.IOHIDManagerScheduleWithRunLoop(mgr, cf.CFRunLoopGetCurrent(), cfstr(hb.DEFAULT_MODE))
rc = iokit.IOHIDManagerOpen(mgr, 0)
print("IOHIDManagerOpen rc=%r" % (rc,), flush=True)

end = time.time() + 1.5
while time.time() < end:
    cf.CFRunLoopRunInMode(cfstr(hb.DEFAULT_MODE), 0.05, False)

print("匹配到设备回调 %d 个" % len(DEVS), flush=True)

for di, dev in enumerate(DEVS):
    print("\n--- 设备 %d ---" % di, flush=True)
    ok = []
    for rid in [0, 1, 2, 3, 4, 5, 0x40, 0x41, 0xF1, 0xF2, 0xF3, 0xF7, 0xF8]:
        data = (ctypes.c_ubyte * BUF)()
        length = ctypes.c_long(BUF)
        ret = iokit.IOHIDDeviceGetReport(dev, TYPE_FEATURE, rid, data, ctypes.byref(length))
        if ret == 0 and length.value > 0:
            body = bytes(bytearray(data[i] for i in range(min(length.value, 32))))
            print("  FEATURE id=0x%02X len=%d  %s" % (rid, length.value, body.hex(" ")), flush=True)
            ok.append((hex(rid), length.value))
        elif ret != 0:
            print("  FEATURE id=0x%02X rc=0x%08X" % (rid, ret & 0xFFFFFFFF), flush=True)
    print("  => 可读 Feature Report: %s" % (ok if ok else "无"), flush=True)
