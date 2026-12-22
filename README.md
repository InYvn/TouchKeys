# TouchKeys — macOS 触控屏幕键盘

任何能给 Mac 提供触控输入的设备（触屏显示器、便携触屏、带触控的副屏……）都能用：点一下就在屏幕上弹出，按下的键直接进入当前焦点所在的输入框，不抢焦点、不打断你正在做的事。

## 截图

浅色：

![TouchKeys 浅色键盘](docs/screenshots/kb-light.png)

深色：

![TouchKeys 深色键盘](docs/screenshots/kb-dark.png)

## 特点

- **非激活面板**（`nonactivating NSPanel` + `becomesKeyOnlyIfNeeded`）—— 点键盘不会把焦点从当前 App 抢走，这是能用的前提。
- **真实按键事件** —— 走 `CGEvent` 合成，输入法、快捷键、组合键都按系统规则处理，不是往输入框里塞文本。
- **焦点感知**（可选）—— 笔尖点中输入框自动呼出、焦点离开自动收回，只用公开的 AX API。
- **随手摆放** —— 左上角 `⠿` 拖动把手，松手记住位置；右上角 `⌄` 或底部把手收起；Dock / 菜单栏图标随时呼出。
- **中英切换** —— 走系统输入源（TIS），不依赖 `Ctrl+Space` 有没有被别的 App 占用。
- **UI 与策略分离** —— 既能作为独立 App 常驻，也能被其他应用以插件形式在进程内加载。

## 独立安装

[**下载 TouchKeys 0.1.3 · DMG**](https://github.com/InYvn/TouchKeys/releases/download/v0.1.3/TouchKeys-0.1.3.dmg)　·　[发布说明与 SHA-256](https://github.com/InYvn/TouchKeys/releases/tag/v0.1.3)

适用于 Apple 芯片 Mac，macOS 13 或更高版本。打开 DMG，把 **TouchKeys** 拖进「应用程序」，推出镜像后再从「应用程序」打开。无需安装 Mipad DP Touch、平板模块或 Python。

屏幕键盘默认手动显示。点菜单栏的键盘图标或 Dock 图标收放。只为 TouchKeys 开启所需的控制权限。跟随输入框默认关闭。

**权限与数据**　发送虚拟按键需要控制权限。跟随输入框为可选功能，需要辅助功能。不会记录键名、读取输入框内容或监听实体键盘。授权与宿主分开管理。升级后如需重新确认，请在「系统设置 → 隐私与安全性 → 辅助功能（设备控制和数据访问）」中核对应用。

**0.1.3 隐私修复**　独立版和插件版都已停止记录虚拟键名。旧版可能在本机的 `~/Library/Logs/TouchKeys.log` 或宿主的 `~/Library/Logs/MipadDPTouch.log` 中留下点击的键名。更新不会清理历史记录。请勿分享这些原始日志。若曾用旧版输入敏感信息，请按实际风险处置相关记录和凭据。

此构建采用本地临时签名，未经 Apple 公证。请先核对下载来源和发布页的 SHA-256。若仅因开发者未经验证被拦截，确认文件可信后可参考 [Apple 的打开说明](https://support.apple.com/zh-cn/102445)。若提示损坏、包含恶意软件或校验不一致，请停止安装。

## 使用

- 点 Dock 图标或菜单栏图标呼出键盘；再点一次收起，并把焦点还给刚才那个 App。
- 键盘左上角 `⠿` 是拖动把手，按住拖到想要的位置；空白处按住不会拖动。
- 右上角 `⌄` 收起；底部把手也能收起。
- 菜单里可以打开「跟随输入框自动呼出」：地址栏立即可用；Chromium 系浏览器网页内的输入框首次点击约 1.5 秒后才被识别（浏览器懒加载 AX 树），之后即时。
- 底部 `中/英` 键切换系统输入源。

## 作为插件嵌入其他应用

在 Mipad DP Touch 内使用时，进入「扩展」选择「安装」或「更新」，无需导入 ZIP。

仓库同时发布 `touchkeys-plugin-<版本>.zip`。宿主 App 从包内 `plugin.json` 读取 `id / version / min_host / api`，用 `importlib` 在进程内加载，调用 `create(on_hide=..., log=...)` 得到控制器，再调 `show / hide / toggle / is_visible / set_auto / tick / close`。

插件只包含键盘本身，不带菜单栏、Dock 入口和权限检查——这些由宿主负责。插件运行在宿主进程里，共用宿主的「设备控制和数据访问」授权。

## 构建插件和测试

```sh
python3 tools/make_plugin_zip.py
python3 tests/test_keyboard.py
python3 tests/test_permissions.py
```

## 预览

```bash
# 任意带 PyObjC 的 python 均可；离屏渲染，不弹窗口、不发按键
python tools/preview.py            # 输出 tools/out/kb-light.png 与 kb-dark.png
```

设计稿：`sketches/001-native-macos/index.html`（macOS 原生风：毛玻璃底、白键帽、顶部快捷键行、1px 按下位移）。

## 键位与尺寸

```python
KEY_W, KEY_H, KEY_GAP, PAD = 58.0, 52.0, 5.0, 16.0
PANEL_W = 1180.0     # 14 个单位宽
PANEL_H = 429.0     # 5 行
```

## 从源码构建独立 App

使用 Apple 芯片 Mac、Python 3.12 和 Xcode 命令行工具。所需的构建脚本和运行模块随本仓库提供。

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r standalone/requirements.txt
.venv/bin/python standalone/build.py
```

脚本在临时目录中构建并签名，完成离屏启动、镜像验证和文件比对后，生成 `dist/TouchKeys-0.1.3.dmg`。不会自动安装或修改系统授权。共享构建代码的校验记录见 [kit.json](standalone/kit.json)。
