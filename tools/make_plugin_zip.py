#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把键盘代码打成可下载的插件包 touchkeys-plugin-<ver>.zip。

产物结构（解压后）：
    plugin.json
    touchkeys_plugin/__init__.py
    touchkeys_plugin/panel.py        <- src/touchkeys.py
    touchkeys_plugin/imeswitch.py
    touchkeys_plugin/focuswatch.py

插件包**不包含**菜单栏入口、App bundle、图标；宿主自己决定怎么调。
"""

from pathlib import Path
import argparse
import hashlib
import json
import os
import shutil
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
PLUGIN = os.path.join(ROOT, "plugin")
OUT_DIR = os.path.join(ROOT, "dist-pyi")

FILES = {
    "panel.py": os.path.join(SRC, "touchkeys.py"),
    "imeswitch.py": os.path.join(SRC, "imeswitch.py"),
    "focuswatch.py": os.path.join(SRC, "focuswatch.py"),
    "__init__.py": os.path.join(PLUGIN, "__init__.py"),
}


def build(version, min_host="2.0.0", out_dir=OUT_DIR):
    with open(os.path.join(PLUGIN, "plugin.json"), encoding="utf-8") as f:
        meta = json.load(f)
    meta["version"] = version
    meta["min_host"] = min_host

    tmp = tempfile.mkdtemp(prefix="tk-plugin-")
    try:
        pkg = os.path.join(tmp, "touchkeys_plugin")
        os.makedirs(pkg)
        for name, path in FILES.items():
            shutil.copy2(path, os.path.join(pkg, name))
        with open(os.path.join(tmp, "plugin.json"), "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False, indent=2)

        os.makedirs(out_dir, exist_ok=True)
        name = "touchkeys-plugin-%s.zip" % version
        dest = os.path.join(out_dir, name)
        # 固定时间戳，便于复现 hash
        with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
            for rel in ["plugin.json"] + ["touchkeys_plugin/" + n for n in FILES]:
                info = zipfile.ZipInfo(rel, date_time=(2026, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o644 << 16
                z.writestr(info, (Path(tmp)/rel).read_bytes())
        h = hashlib.sha256(Path(dest).read_bytes()).hexdigest()
        return dest, h, os.path.getsize(dest)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", default=json.loads((Path(ROOT)/"plugin"/"plugin.json").read_text())["version"])
    ap.add_argument("--min-host", default="2.0.0")
    a = ap.parse_args()
    dest, h, size = build(a.version, a.min_host)
    print(json.dumps({"zip": dest, "bytes": size, "sha256": h}, ensure_ascii=False))


if __name__ == "__main__":
    main()
