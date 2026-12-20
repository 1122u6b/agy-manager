#!/usr/bin/env python3
"""设置 / 修改 agy-manager 的启动口令。

在项目目录运行：

    python3 set_password.py

按提示输入口令（输入时屏幕不显示字符，属正常），本脚本会把口令的
不可逆哈希（PBKDF2-SHA256 + 随机盐）写入 gui.py，明文口令不会被保存、
不会离开你的电脑。写入后重新打包即可生效。

想取消口令锁：运行时在口令处直接留空回车，即可清除。
"""
from __future__ import annotations

import getpass
import hashlib
import os
import re
import secrets
import sys

ITERS = 200000
GUI = os.path.join(os.path.dirname(os.path.abspath(__file__)), "gui.py")


def _write(salt_hex: str, hash_hex: str) -> bool:
    with open(GUI, "r", encoding="utf-8") as f:
        src = f.read()
    src, n1 = re.subn(r'_UNLOCK_SALT = "[^"]*"',
                      f'_UNLOCK_SALT = "{salt_hex}"', src, count=1)
    src, n2 = re.subn(r'_UNLOCK_HASH = "[^"]*"',
                      f'_UNLOCK_HASH = "{hash_hex}"', src, count=1)
    if n1 != 1 or n2 != 1:
        print("✗ 没能在 gui.py 里找到口令位置，文件可能被改过。请联系开发者。")
        return False
    with open(GUI, "w", encoding="utf-8") as f:
        f.write(src)
    return True


def main() -> int:
    if not os.path.exists(GUI):
        print(f"✗ 找不到 gui.py（{GUI}）。请在项目目录里运行本脚本。")
        return 1

    print("=== 设置 agy-manager 启动口令 ===")
    print("（输入口令时屏幕不显示字符，这是正常的；直接回车留空 = 取消口令锁）")
    pw1 = getpass.getpass("请输入口令: ")

    if pw1 == "":
        if _write("", ""):
            print("✓ 已清除口令锁，软件启动将不再要求输入口令。重新打包即可生效。")
        return 0

    pw2 = getpass.getpass("再输入一次确认: ")
    if pw1 != pw2:
        print("✗ 两次输入不一致,已取消,口令未改动。")
        return 1

    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", pw1.encode("utf-8"), salt, ITERS)
    if _write(salt.hex(), dk.hex()):
        print("✓ 口令设置成功！现在重新打包，打开软件时就会要求输入这个口令。")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
