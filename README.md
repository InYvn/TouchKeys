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

## 安装

1. 下载 `TouchKeys-<版本>.dmg`，打开后把 **TouchKeys** 拖进「应用程序」。
2. 首次打开如果被系统拦下（应用未公证，不是文件损坏）：打开 **系统设置 → 隐私与安全性**，在「安全性」一栏点被拦那条的 **「仍要打开」**，再确认一次。
3. 授权：**系统设置 → 隐私与安全性 → 设备控制和数据访问**，在列表里打开 TouchKeys（更早的 macOS 里这一项叫「辅助功能」）。改完退出重开。

## 使用

- 点 Dock 图标或菜单栏图标呼出键盘；再点一次收起，并把焦点还给刚才那个 App。
- 键盘左上角 `⠿` 是拖动把手，按住拖到想要的位置；空白处按住不会拖动。
- 右上角 `⌄` 收起；底部把手也能收起。
- 菜单里可以打开「跟随输入框自动呼出」：地址栏立即可用；Chromium 系浏览器网页内的输入框首次点击约 1.5 秒后才被识别（浏览器懒加载 AX 树），之后即时。
- 底部 `中/英` 键切换系统输入源。

## 作为插件嵌入其他应用

仓库同时发布 `touchkeys-plugin-<版本>.zip`。宿主 App 从包内 `plugin.json` 读取 `id / version / min_host / api`，用 `importlib` 在进程内加载，调用 `create(on_hide=..., log=...)` 得到控制器，再调 `show / hide / toggle / is_visible / set_auto / tick / close`。

插件只包含键盘本身，不带菜单栏、Dock 入口和权限检查——这些由宿主负责。插件运行在宿主进程里，共用宿主的「设备控制和数据访问」授权。

## 构建

```bash
./tools/make_signing_cert.sh   # 只跑一次：生成固定自签证书
./build_app.sh                 # -> dist-pyi/TouchKeys.app
./make_dmg.sh                  # -> dist-pyi/TouchKeys-<版本>.dmg
```

固定自签证书（`TouchKeys Local Signing`）让 designated requirement 不含内容哈希，重打包后系统授权继续有效；自签仍未公证，所以首次打开要走上面的「仍要打开」。

## 预览

```bash
# 任意带 PyObjC 的 python 均可；离屏渲染，不弹窗口、不发按键
python tools/preview.py            # 输出 tools/out/kb-light.png 与 kb-dark.png
```

设计稿：`sketches/001-native-macos/index.html`（macOS 原生风：毛玻璃底、白键帽、顶部快捷键行、1px 按下位移）。

## 键位与尺寸

```python
KEY_W, KEY_H, KEY_GAP, PAD = 58.0, 52.0, 5.0, 16.0
PANEL_W = 972.0     # 14 个单位宽
PANEL_H = 312.0     # 5 行
```
