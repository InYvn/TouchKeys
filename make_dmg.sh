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
TouchKeys 是菜单栏程序：打开后屏幕右上角出现 ⌨ 图标，不会出现在 Dock 里。

首次打开若被系统拦下（adhoc 签名，不是文件坏了）：
  系统设置 → 隐私与安全性 → 安全性 → 「仍要打开」

使用：
  - 点 ⌨ → 显示键盘 / 收起键盘
  - 菜单里可开启「跟随输入框自动呼出」
  - 自动呼出需要「辅助功能」权限：系统设置 → 隐私与安全性 → 辅助功能
TXT

echo "==> 创建 DMG"
hdiutil create -volname "TouchKeys" -srcfolder "$STAGE" -ov -format UDZO "$OUT" >/dev/null
echo "==> 完成: $OUT"
shasum -a 256 "$OUT"
du -sh "$OUT"
