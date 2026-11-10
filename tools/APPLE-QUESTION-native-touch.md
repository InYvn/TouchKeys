# Apple 技术支持提问草稿：第三方 USB 触屏的原生触控接入

状态：待提交（Developer Technical Support / Feedback）
日期：2026-10-29

## 背景

我们维护一个开源工具，让 Xiaomi Pad 9 Pro Max 以 DisplayPort Alt Mode 作为 Mac 的外接显示器，
并把平板的触摸/笔通过 USB HID 上报给 Mac（仓库：https://github.com/InYvn/mipad-dp-touch）。

目标不是模拟鼠标，而是让手指输入进入 macOS 的原生触控路由，由应用的
`NSGestureRecognizer`（`allowedTouchTypes = .direct`）接收。

## 环境

| 项 | 值 |
| --- | --- |
| Mac | Mac mini M4（Mac16,10） |
| macOS | 27.0（26A428） |
| SDK | Xcode 27（Swift 6.4，target arm64-apple-macosx27.0.0） |
| 设备 | Xiaomi Pad 9 Pro Max，USB VID `0x18D1` / PID `0x2D05` |
| HID 接口 | Usage Page `0x0D`，Usage `0x04`（Touch Screen）+ `0x02`（Pen） |
| 描述符 | 10 触点槽，含 TipSwitch / InRange / ContactID / ContactCount(max 10) / X / Y / Pressure / Tilt |

## 已确认的事实

1. `NSScreen.touchCapabilities() == 1`，`NSScreen._isTouchScreen() == true`（私有）。
2. 系统的 `AppleUserHIDEventDriver` 已解析该接口：
   `collectionDispatch = Yes`、`DisplayIntegrated = Yes`，`Digitizer.Transducers` 含 10 个触点槽。
3. 用被动 `IOHIDManager` 监听确认数据在上报：一次触摸会话内
   X 442 / Y 465 / TipSwitch 40 / InRange 31 / ContactID 6 / ContactCount 28 次。
4. 原生 Swift `.app`（ad-hoc 签名、前台、`NSIsTouchNative = true`、`pan.buttonMask = 0`、
   `allowedTouchTypes = .direct`、实现 `gestureRecognizer(_:shouldReceive:)`）中：
   - `.direct` 手势识别器回调 **0 次**
   - `shouldReceive` **0 次**
   - `NSEventTypeDirectTouch`（type 37）**0 次**
   - 但鼠标事件正常：`leftMouseDown` / `leftMouseUp` / `leftMouseDragged` 均可收到
5. 尝试伪装 Apple VID（`0x05AC`）+ 制造商字符串 `Apple`：`AppleMultitouchHIDService` 能附着，
   但 `AppleMultitouchDevice` 的 `Sensor Surface Width/Height`、`Max Packet Size`、`bcdVersion`、
   `Sensor Region/Surface Descriptor` 全为 0，服务停在 `!registered, !matched`。
6. `configfs` 的 `idProduct` 写入后读回正常，但 macOS 仍上报 `0x2D05` —— 该设备 PID 由固件固定。

## 想请教的问题

1. macOS 27 是否支持把**第三方 USB HID TouchScreen**（usage 0x0D/0x04）路由为 AppKit 的
   direct touch 输入？支持范围与最低系统版本是什么？
2. `IOUserHIDEventService.dispatchDigitizerTouchEvent()` 是否是该场景推荐的派发入口？
   如果是，派发后的事件是否会进入与内置触屏相同的路由？
3. 是否有受支持的方式，把一个 Digitizer 服务**关联到指定的外接显示器**（例如 DP Alt Mode
   接入的显示器）？需要哪些属性或服务配置？
4. 该场景是否需要额外的 entitlement、设备认证或 Info.plist 声明（除 `NSIsTouchNative` 外）？
5. 对于「HID 多点数据完整、系统也已按 collection 解析，但应用只收到鼠标」的设备，
   建议提供哪些诊断材料以便定位？

## 可提供的材料

- HID 报告描述符（4096 字节，含 10 触点集合与 Pen 集合）
- 原始触点帧记录（按下 → 移动 → 抬起，单指与双指）
- `ioreg` 导出的 HID 服务属性、`AppleMultitouchDevice` 属性
- 最小 Swift 测试 App 源码与运行日志
- 系统 build、设备固件版本、模块版本
