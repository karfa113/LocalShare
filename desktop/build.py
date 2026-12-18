#!/usr/bin/env python3
"""Build a standalone LocalShare executable for the OS you run this on (Windows .exe / Linux binary).
PyInstaller cannot cross-compile: build on Windows for Windows, on Linux for Linux."""
import shutil
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parent.parent
npm = shutil.which("npm") or shutil.which("npm.cmd")
if not npm:
    sys.exit("npm not found – install Node.js 18+ to build the web UI")
fe = root / "frontend"
if not (fe / "node_modules").exists():
    subprocess.check_call([npm, "install", "--no-audit", "--no-fund"], cwd=fe)
subprocess.check_call([npm, "run", "build"], cwd=fe)
subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", "pyinstaller", "-r", str(root / "backend" / "requirements.txt")])
subprocess.check_call([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--distpath", str(root / "dist"), "--workpath", str(root / "build"), str(root / "desktop" / "localshare.spec")])
print("\nBuilt:", root / "dist" / ("LocalShare.exe" if sys.platform.startswith("win") else "LocalShare"))
