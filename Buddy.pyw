"""Buddy, the owner's personal assistant for Windows. Uses only what comes with Python."""

import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))


def too_old():
    """Without a terminal nobody would see an error, so say it in a window."""
    try:
        import tkinter
        if sys.version_info >= (3, 15) and tkinter.TkVersion >= 9:
            return False
    except ImportError:
        pass
    text = f"Buddy needs Python 3.15 or newer, with tcl/tk included. This is Python {sys.version.split()[0]}.\n\nGet it from python.org/downloads"
    if sys.argv[1:] in (["mcp"], ["check"]):
        print(text, file=sys.stderr)
    else:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, "Buddy", 0x30)
    return True


def main():
    from app import win
    win.real_pixels()
    match sys.argv[1:]:
        case ["mcp"]:
            from app import claude
            claude.serve()
        case ["approve"]:
            from app import ui
            ui.approval_window()
        case ["check"]:
            from app import check
            check.show()
        case _:
            from app import ui
            ui.main()


if not too_old():
    main()
