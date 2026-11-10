#!/bin/bash
# 抓取 Apple 多点触控驱动初始化时的 USB 活动
# 用法: sudo bash tools/usb_trace.sh
set -u

ADB=/Users/inyvn/Downloads/platform-tools/adb
S=0585D89009983540
OUT=/tmp/usb_trace.log
SUBSYS=com.apple.iokit.IOUSBHostFamily

echo "== 1/4 打开 USB 调试日志 =="
log config --subsystem "$SUBSYS" --mode level:debug || echo "  (log config 失败，继续)"

echo "== 2/4 开始收集（30 秒）=="
log stream --predicate "subsystem == \"$SUBSYS\" OR eventMessage CONTAINS[c] \"Multitouch\" OR eventMessage CONTAINS[c] \"IOHIDDeviceGetReport\"" --style compact > "$OUT" 2>&1 &
LOGPID=$!
sleep 2

echo "== 3/4 触发身份伪装（12 秒窗口）=="
$ADB -s "$S" shell "su -c '
G=/config/usb_gadget/g1
OV=\$(cat \$G/idVendor); OM=\$(cat \$G/strings/0x409/manufacturer)
echo \"\" > \$G/UDC; sleep 2
echo 0x05AC > \$G/idVendor
printf %s Apple > \$G/strings/0x409/manufacturer
echo cc500000.dwc3 > \$G/UDC
sleep 12
echo \"\" > \$G/UDC; sleep 2
echo \$OV > \$G/idVendor
printf %s \"\$OM\" > \$G/strings/0x409/manufacturer
echo cc500000.dwc3 > \$G/UDC
echo restored
'"

sleep 14
echo "== 4/4 收尾 =="
kill "$LOGPID" 2>/dev/null
log config --subsystem "$SUBSYS" --mode level:default 2>/dev/null
echo "日志: $OUT"
echo "行数: $(wc -l < "$OUT" 2>/dev/null || echo 0)"
echo
echo "--- 含 transfer / report / stall 的行 ---"
grep -iE 'transfer|report|stall|control|Multitouch' "$OUT" 2>/dev/null | tail -40
