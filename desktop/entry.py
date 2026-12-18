"""PyInstaller entry point (keeps `app` importable as a package so relative imports work)."""
import multiprocessing
import sys
from pathlib import Path

if getattr(sys, "frozen", False):
    sys.path.insert(0, sys._MEIPASS)  # type: ignore[attr-defined]
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from app.__main__ import main  # noqa: E402

if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
