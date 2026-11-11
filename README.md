# TouchKeys — 给触屏显示器用的 macOS 屏幕键盘

把 iPad / 安卓平板当 Mac 副屏时，系统自带的屏幕键盘**打不开也用不顺**。TouchKeys 是一个独立的屏幕键盘：点一下就在触屏上弹出，点键位直接输入到 Mac 当前的焦点里。

## 为什么自己画

macOS 自带的「辅助功能键盘」**没有任何公开 API** 可以程序化唤起：

- 独立的 `KeyboardViewer.app` 从 macOS 13 起已从系统移除；
- 「辅助功能键盘」由 `AccessibilityUIServer` 提供，只能用户在系统设置里手动开；
- 实测四条路全堵死：写偏好域（被保护）、`launchctl kill`（Not privileged）、`killall`（杀不掉）、AX 隐藏（面板是 NSPanel 不跟随）。

所以唯一可靠的做法是**自己画一个面板**，点下去时**合成真实的按键事件**（CGEvent）。
好处是**中文输入法、剪贴板快捷键、App 自身键位都照常工作** —— 系统收到的是货真价实的键盘事件。

## 设计要点

- **非激活面板**（`nonactivating NSPanel` + `becomesKeyOnlyIfNeeded`）—— 点键盘**不会抢走当前 App 的焦点**，这是能用的前提。
- **真实按键事件** —— 不注入文本，走 `CGEvent` 合成，输入法/快捷键全部正常。
- **焦点感知**（可选）—— 笔尖点中输入框自动呼出、焦点离开自动收回（`focuswatch.py`，只用公开 AX API，复用「辅助功能」权限）。
- **纯 UI + 策略分离** —— `touchkeys.py` 只管画和发事件；"什么时候弹"由调用方决定，方便以后被别的程序当模块接入。

## 现状

| 部分 | 状态 |
| --- | --- |
| 键盘本体（快捷键行 + 5 行 QWERTY） | ✓ 按设计稿 001 重写（`src/touchkeys.py`，1180×429）|
| 焦点监视（自动呼出/收回） | ✓ 代码已迁入（`src/focuswatch.py`）|
| 配套测试 | ✓ `tests/test_keyboard.py`（布局/键码/修饰键/分发/几何）|
| 独立入口（菜单栏 App） | ✓ `src/menubar.py` |
| 打包脚本 + 图标 | ✓ `build_app.sh` / `make_dmg.sh` / `tools/make_icon.py` |
| 平板侧模块接入 | ⏳ 规划中 |

## 安装

```bash
./tools/make_signing_cert.sh   # 只跑一次：生成固定自签证书
./build_app.sh      # -> dist-pyi/TouchKeys.app（24MB，固定证书签名，常驻 Dock）
./make_dmg.sh       # -> dist-pyi/TouchKeys-0.1.0.dmg
```

- 菜单里可开「跟随输入框自动呼出」：地址栏立即可用；Chromium 系浏览器（Edge）**网页内输入框首次点击约 1.5 秒后**才被识别（浏览器懒加载 AX 树），之后即时。
- Dock：App 常驻 Dock，点 Dock 图标直接呼出键盘，再点一次收起，并自动把焦点还给刚才那个 App。
- 键盘在**左上角 `⠿` 拖动把手**上按住拖动，松手后记住位置；右上角 `⌄` 收起键盘，底部把手也能收起。空白处不再触发拖动。
- 首次打开被系统拦下（自签/未公证，不是文件坏了）：系统设置 → 隐私与安全性 → 安全性 →「仍要打开」。
- 输入权限：**macOS 27.3 里位置是 隐私与安全性 → 设备控制和数据访问，在列表里把 TouchKeys 打开**（旧系统叫「辅助功能」）。勾选后退出重开。

### 签名：重打包不再重新授权

`tools/make_signing_cert.sh` 生成固定自签证书 `TouchKeys Local Signing`：

- 证书与私钥在独立 keychain：`~/Library/Keychains/touchkeys-signing.keychain-db`
- keychain 密码随机生成，存 `~/.config/touchkeys/signing.pass`（600）
- 证书标记为用户级受信任根（仅代码签名用途），`codesign` 才把它算作 valid identity

designated requirement 是 `identifier "io.github.inyvn.touchkeys" and certificate root = H"5f2529…"`，
**不含内容哈希**，所以每次重打包 TCC 授权都继续有效。自签 App 仍会被 Gatekeeper 判 `rejected`（另一条线）。
撤销信任：`security delete-certificate -c "TouchKeys Local Signing"`。

## 预览

```bash
# 任意带 PyObjC 的 python 均可；离屏渲染，不弹窗口、不发按键
python tools/preview.py            # 输出 tools/out/kb-light.png 与 kb-dark.png
```

设计稿：`sketches/001-native-macos/index.html`（macOS 原生风：毛玻璃底、白键帽、顶部快捷键行、1px 按下位移）。

代码来源：从 [mipad-dp-touch](https://github.com/InYvn/mipad-dp-touch) 的 `attic/keyboard-mainwindow/` 迁出
（那套实现已在真机上验证过：笔点输入框自动呼出、中文输入法正常）。

`reference-usage-example.py` 是原项目里调用这套键盘的示例，留作接入参考。

## 键位与尺寸

```python
KEY_W, KEY_H, KEY_GAP, PAD = 58.0, 52.0, 5.0, 16.0
PANEL_W = 972.0     # 14 个单位宽
PANEL_H = 312.0     # 5 行
```
