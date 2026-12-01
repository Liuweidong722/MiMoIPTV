# -*- coding: utf-8 -*-
"""PyInstaller 打包入口。"""

import os
import sys

os.environ.setdefault("ProgramFiles", r"C:\Program Files")
os.environ.setdefault("ProgramFiles(x86)", r"C:\Program Files (x86)")
os.environ.setdefault("ProgramW6432", r"C:\Program Files")

# 打包后隐藏控制台
if sys.platform == "win32":
    try:
        import ctypes

        ctypes.windll.user32.ShowWindow(ctypes.windll.kernel32.GetConsoleWindow(), 0)
    except Exception:
        pass

from mimo_iptv.app import run

if __name__ == "__main__":
    run()
