#!/usr/bin/env python3
"""MiMo 网络电视入口。"""

import os

# 必须在 import vlc 之前设置，否则 python-vlc 可能找不到 libvlc
os.environ.setdefault("ProgramFiles", r"C:\Program Files")
os.environ.setdefault("ProgramFiles(x86)", r"C:\Program Files (x86)")
os.environ.setdefault("ProgramW6432", r"C:\Program Files")

from mimo_iptv.app import run

if __name__ == "__main__":
    run()
