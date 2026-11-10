# 实验：伪装成苹果触控设备（2026-10-29）

## 目的

验证「把平板 gadget 伪装成苹果触控硬件，能否让 macOS 走原生触控管线」。

官方文档范围（TN3212，2026-06-08）：苹果把 direct touch 明确定义在 **Sidecar** 场景 ——
"gesture recognizers are the only mechanism for receiving direct Sidecar touches"，
全文未提及第三方 USB 触屏或普通外接显示器；该文同时说明
`NSScreen.touchCapabilities` 在连接 Sidecar 时对**所有显示器**返回 true，
因此它不能作为"本屏已绑定触控"的证据。

前置事实：这块屏在 macOS 27 上 `NSScreen.touchCapabilities() = 1`、`_isTouchScreen() = True`，
但现有探针只观察到鼠标事件（type 5/6/1/2），未观察到 `type 37`（DirectTouch）。

## 关键证据：苹果驱动按「制造商字符串」匹配

`/System/Library/Extensions/AppleMultitouchDriver.kext/Contents/Info.plist`：

```
"AppleMultitouchHIDService (0x0D,0x04)"
    IOProviderClass  = IOHIDInterface
    DeviceUsagePairs = [(DeviceUsagePage 13, DeviceUsage 4)]
    Manufacturer     = "Apple"
```

平板原本 `strings/0x409/manufacturer = Xiaomi`，落到通用 `AppleUserHIDEventDriver`。

## 方法

平板侧（root / KernelSU，configfs `g1`）：

```
echo "" > /config/usb_gadget/g1/UDC          # 解绑
echo 0x05AC > /config/usb_gadget/g1/idVendor
printf %s Apple > /config/usb_gadget/g1/strings/0x409/manufacturer
echo cc500000.dwc3 > /config/usb_gadget/g1/UDC   # 重新绑定
```

窗口 150 秒后自动回滚；期间在 Mac 侧跑现有 NSEvent 探针（`tools/touch_probe.py`）。
**本次为多变量同时修改（VID + 制造商 + 产品字符串），不能归因到单一变量。**

## 结果

| 检查 | 结果 |
| --- | --- |
| macOS `idVendor` | 1452（0x05AC）✅ |
| macOS `USB Vendor Name` | Apple ✅ |
| `kextstat` | `com.apple.driver.AppleMultitouchDriver 1000.44` 已加载 ✅ |
| `ioreg` | `AppleMultitouchHIDService` 附着到 0x0D/0x04 接口 ✅ |
| 服务状态 | `!registered, !matched`（含义未定，见下） |
| 现有探针观察 | 未观察到事件；原有鼠标转换同时消失 |

## 证据边界（重要）

1. **`type 37 = 0` 不足以作为"无原生触控"的判据。** 现有探针只监听 NSEvent / 事件监视器，
   未按苹果推荐路径验证：在真实窗口的视图上安装手势识别器
   （`allowedTouchTypes = .direct`）并观察 began/changed/ended 回调。
   因此准确表述是「该探针未观察到事件」，而非「系统不产生原生触控」。
2. **`!registered, !matched` 不能解释为"驱动已正常工作但解析失败"。** 它也可能是服务未完成
   初始化、Feature Report 握手失败或设备属性不满足要求。区分这两种情况需要驱动日志、
   服务完整属性与 USB 控制传输记录。
3. **"私有协议不兼容"目前是推测。** `parser-type 1 / parser-options 16` 的具体要求未被证明；
   同样，"驱动独占接口"应表述为「Apple 服务附着后原有通用鼠标转换消失，替代机制未验证」。
4. **单变量归因缺失。** 本次同时改了 VID 与制造商，只能证明这组改动会触发服务附着；
   若要断定制造商字符串是决定因素，需要补「只改字符串」「只改 VID」两组对照。

## 补充验证：AppKit `.direct` 手势窗口（15:40–15:45）

配置：视图 `allowedTouchTypes=1`、`pan` 手势 `allowedTouchTypes=1`、窗口
`isKey=True / appActive=True / frontmost='python'`（已排除焦点问题），并先退出鼠标桥接。

| 轮次 | 观察 |
| --- | --- |
| A（挂 click 识别器） | 1 次 `CLICK state=ended`，`numberOfTouches()` 抛异常（鼠标驱动特征）；`VIEW touches*` 0；EVENT37 0 |
| B（去掉 click 识别器） | 仅 3 条 EV5（鼠标移动）；EV1/EV2 0；EV37 0；PAN 0 |

两轮均未出现 direct touch 证据；A 轮唯一回调由鼠标事件触发（click 识别器吞掉 mouseDown，
故 MOUSE 计数为 0，说明该轮无法区分来源）。

### 决定性复测（物理拔插后，15:49–15:52）

监听器修正为 `mode=auto` 后能匹配到触摸接口；复测时 App（鼠标桥接）保持关闭，并先做了一次物理拔插。

| 通道 | 结果 |
| --- | --- |
| 被动 HID 上报 | X 442 / Y 465 / TipSwitch 40 / InRange 31 / ContactID 6 / ContactCount 28 —— **数据确实在上报** |
| 窗口 NSEvent | 仅 EV5（鼠标移动）100+ 次；EV1/EV2（按下/抬起）0；EV37 0 |
| `.direct` 手势 | PAN 0；VIEW touches* 0 |

**数据源假设已排除。** 在原始 Xiaomi 身份、物理拔插、窗口前台、`allowedTouchTypes=.direct` 的条件下，
系统仍只把该设备当作绝对定位指针：光标跟随移动，但不派发 direct touch，也不由 TipSwitch 合成点击。

未排除的残余变量：被测进程是裸 `python`（非 .app bundle），该因素对触摸投递的影响尚未验证。

### 原生 .app 复测（排除进程类型，15:57–15:58）

改用 Swift/Cocoa 编译的原生 `.app`（`io.github.inyvn.direct-touch-test`，ad-hoc 签名，
`Bundle.main.bundleIdentifier` 与 `bundlePath` 均正确，前台确认 `frontmost=DirectTouchTest`）：

| 通道 | 结果 |
| --- | --- |
| 鼠标点击/拖拽 | EV1=1、EV2=1、EV6=1，视图 `MOUSE down/up` 均触发 |
| 鼠标移动 | EV5 大量（n 至 100） |
| **EV37 DirectTouch** | **0** |
| **PAN（.direct）** | **0** |
| **VIEW touches\*** | **0** |

结论：排除"裸进程"变量后，系统仍把该设备当作鼠标消费（点击、拖拽都能正常合成），
但**不向应用派发任何 direct touch 事件**，`.direct` 手势识别器收不到回调。

### 规格完整复测（`NSIsTouchNative` + `buttonMask=0`，16:15–16:18）

按 Touch on Mac 的应用适配要求补齐三处后再测：

- Info.plist 增加 `NSIsTouchNative = true`（声明原生触控，关闭非原生模拟层）
- `pan.buttonMask = 0`
- 实现 `gestureRecognizer(_:shouldReceive:)` 记录 `NSTouch`

结果：

| 通道 | 结果 |
| --- | --- |
| `SHOULD-RECEIVE` | **0** |
| `PAN` / `VIEW touches*` | **0 / 0** |
| `EV37` | **0** |
| 鼠标 | EV1=1、EV2=1、EV6=1，`MOUSE down/up` 仍触发 |

补规格后结果不变。TN3212 说明 `NSIsTouchNative` 的作用是**关闭 AppKit 对非原生框架的
「触摸→鼠标」模拟**；既然本设备从未产生触摸事件，该键没有可关闭的对象 —— 它在此处必然是
no-op，观察到的鼠标事件来自 HID 驱动而非 AppKit 模拟层。这条不确定性可以关闭。

### 初始化阶段诊断（16:21）

伪装窗口内 `AppleMultitouchDevice` 的属性显示，传感器几何、包大小与描述符等初始化字段均为零：

```
Sensor Surface Width/Height = 0     Sensor Columns/Rows = 0
Max Packet Size = 0                 bcdVersion = 0
ExtendedFeatures = 0                Family ID = 0
Sensor Region Descriptor  = <000…000>   (64 字节全零)
Sensor Surface Descriptor = <000…000>   (64 字节全零)
```

> **证据边界**：以上只能证明「驱动没有取得有效的传感器配置，最终属性保留默认零值」。
> 不能据此断定「设备返回了全零 Feature Report」—— 请求失败、返回长度不足、报告未被解析、
> 初始化提前退出，都可能产生同样的结果。`!registered, !matched` 与零值同时出现，
> 也不足以证明注册失败就是零值导致。
>
> 因此准确表述是：**Apple 身份伪装已触发苹果多点触控驱动附着，但其传感器几何、包大小及
> 描述符等初始化属性均为零，提示设备未满足驱动所需的私有配置协议；具体缺失的 Feature Report
> 及其与注册失败的因果关系，仍需控制传输与驱动日志确认。**

补充事实：`idProduct` 在 configfs 写入后读回正常（`0x1234`），但 macOS 仍报 `0x2D05` ——
该设备 PID 由固件固定，无法伪装成具体苹果型号。

下一步取证：抓取初始化阶段的控制传输（Feature Report ID、返回内容/STALL/短包、长度与时序），
并检查驱动日志是否明确指出几何参数、版本或包大小校验失败。确认缺失项后再构造有依据的响应，
观察传感器属性是否恢复、服务是否完成注册 —— 以此建立因果关系；不应先验地把宽高或包大小
改为任意非零值（这些字段可能决定后续报告解析与缓冲区大小）。

#### 取证结果（16:48，sudo + USB debug 日志）

```
kernel[0]        (AppleMultitouchDriver) [HID] [MT] AppleMultitouchDevice::start [0x…] Entered
WindowServer[618] [com.apple.Multitouch:ReportIntervalServiceFilter] [HID] [MT] <private>
                  Service matched: <private>, service: <private>, score: 1000
```

- 日志仅 3 行；驱动打出 `start Entered` 后**没有后续步骤日志**。
- 私有字段全部被 `<private>` 遮蔽（本机 `log show` 不支持 `--private`），无法看到服务身份与判定结果。
- `IOUSBHostFamily` 的 debug 日志未记录控制传输细节。

用户态 Feature Report 探测（`tools/hid_feature_probe.py`）：

| ID | 返回 |
| --- | --- |
| `0x02` | `02 0a …`（Contact Count Maximum = 10） |
| 其余探测 ID | 均返回 62 字节全零 |

→ **未取得控制传输级证据**。"驱动读到零 → 注册失败"目前仍是相关性假设，不是因果结论。

## 结论

本次实验成功触发 `AppleMultitouchHIDService` 附着，但未获得可用触控输出。
在排除数据源（HID 上报正常）、焦点（前台 .app）、进程类型（原生 bundle）、身份伪装
（回到原始 Xiaomi 身份）、应用适配（`NSIsTouchNative` + `buttonMask=0`）五个变量后，
系统仍只把该外设当作鼠标：可合成点击/拖拽，但不派发 direct touch。
**在本机 macOS 27.0（26A428）上，这台外接屏未获得 direct touch；系统在 HID 事件服务层
即只产出指针事件。** 该结论不外推为"macOS 对所有第三方触屏都不开放"。
未验证的剩余路线：自定义 HIDDriverKit 驱动（`IOUserHIDEventService.dispatchDigitizerTouchEvent`），
以及系统/窗口服务器层的"显示器↔触控设备"绑定。

## 下一步：最小 HIDDriverKit 原型

只做一件事：**绕开苹果私有的设备初始化协议，直接检验官方事件入口
（`IOUserHIDEventService.dispatchDigitizerTouchEvent`）能否把触摸送进 `.direct` 管线。**

### 范围

- 保持 Xiaomi 身份与现有描述符：不改 VID / 制造商 / PID，不伪装苹果设备
- DEXT 匹配：`IOUserHIDEventService`，接口 usage page `0x0D` / usage `0x04`，
  VID `0x2717` 或 `0x18D1`，PID `0x2D05`
- 只解析**一根手指**：`identifier / x / y / touch / inRange`，按帧重建「按下 → 移动 → 抬起」
- 通过 `dispatchDigitizerTouchEvent()` 提交；不处理双指、笔、手势
- 测试时退出鼠标桥接，避免重复输入

### 验证判据（逐级）

1. DEXT 加载并接管接口：`ioreg` 可见自定义服务，原 `AppleUserHIDEventDriver` 不再处理该接口
2. 单指「按下 → 移动 → 抬起」，驱动侧日志显示触点帧正确、`dispatch` 返回成功
3. 下游可观察到 Digitizer 事件（事件服务 / WindowServer 侧，若工具可见）
4. `tools/swift/DirectTouchTest.app` 收到 `PAN state=1/2/3` 或 `shouldReceive` 回调
5. 关闭桥接后无重复光标移动 / 重复点击

### 前置条件（决定能否开始）

| 事项 | 是否需要付费会员 |
| --- | --- |
| 维护现有桥接、写 AppKit 测试程序 | 不需要 |
| 阅读文档、下载工具、开发者论坛、提交反馈 | 免费账号即可 |
| **用正常开发签名测试 DriverKit** | **需要付费会员**（开发用权限通常无需另行审批） |
| 正式分发 DriverKit 驱动 | 需要会员，并申请对应分发权限 |

**当前决策：暂不购买会员。** 在原型能否成功尚未验证前，不为不确定方案付年费。

因此这一级原型目前处于「已定义、未开工」状态，触发条件是：
① 已有会员；或 ② 出现证据表明官方入口对本设备可能有效（苹果回复、他人复现等）。

### 判定

- 第 1–2 级通过、第 3–4 级通过 → 官方入口可用，再扩展双指与显示器关联
- 第 1–2 级通过、第 3–4 级失败 → 门在系统路由层，DEXT 不可解，回到合成方案

## 复现/回滚

- 实验脚本：`/data/local/tmp/mt_live.sh`（自动回滚）、`mt_restore.sh`（手动恢复）
- 原身份：`0x18d1 / 0x2d05 / Xiaomi / Xiaomi Pad 9 Pro Max`
- 重启平板也会复位（configfs 非持久）
