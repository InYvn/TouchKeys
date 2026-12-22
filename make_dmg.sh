#!/bin/bash
# 打一个能直接发给用户的 DMG：TouchKeys.app + 「应用程序」快捷方式 + 首次打开说明。
set -euo pipefail
cd "$(dirname "$0")"

APP="dist-pyi/TouchKeys.app"
[ -d "$APP" ] || { echo "==> 没找到 $APP，先跑 ./build_app.sh" >&2; exit 1; }
VER=$(/usr/libexec/PlistBuddy -c "Print :CFBundleShortVersionString" "$APP/Contents/Info.plist")
OUT="dist-pyi/TouchKeys-${VER}.dmg"
STAGE=$(mktemp -d)
trap 'rm -rf "$STAGE"' EXIT

echo "==> 准备内容"
cp -R "$APP" "$STAGE/"
ln -s /Applications "$STAGE/应用程序"
cat > "$STAGE/首次打开请看这里.txt" <<'TXT'
TouchKeys · 屏幕键盘
拖入「应用程序」后再启动。
屏幕键盘默认手动显示。点菜单栏的键盘图标或 Dock 图标收放。只为 TouchKeys 开启所需的控制权限。跟随输入框默认关闭。
发送虚拟按键需要控制权限。跟随输入框为可选功能，需要辅助功能。不会记录键名、读取输入框内容或监听实体键盘。
本地签名，未经 Apple 公证。请核对来源和校验值。遇到文件损坏或恶意软件提示时，请停止安装。
TXT

echo "==> 创建 DMG"
hdiutil create -volname "TouchKeys" -srcfolder "$STAGE" -ov -format ULMO "$OUT" >/dev/null
echo "==> 完成: $OUT"
shasum -a 256 "$OUT"
du -sh "$OUT"
