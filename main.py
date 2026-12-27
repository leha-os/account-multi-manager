"""Entry point for LEHA Multi Manager."""

import argparse
import ctypes
import sys
import traceback
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parent / "src"
if SRC_DIR.is_dir() and str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from leha_multi_manager import __version__
from leha_multi_manager.manager import launch_instance_headless


def _report_fatal_error(exc: BaseException) -> None:
    """Write crash details to disk and display a native popup when running without a console."""
    tb = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    try:
        base_dir = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
        log_file = base_dir / "leha_crash.log"
        log_file.write_text(tb, encoding="utf-8")
        log_note = f"\n\nLog saved to:\n{log_file}"
    except Exception:
        log_note = ""

    msg = f"LEHA Multi Manager encountered an unexpected error:\n\n{exc}{log_note}"
    if sys.platform == "win32":
        try:
            ctypes.windll.user32.MessageBoxW(0, msg, "LEHA Multi Manager - Error", 0x10)
            return
        except Exception:
            pass
    print(tb, file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="LEHA_Multi_Manager",
        description="LEHA Multi Manager — Isolated Windows Multi-Instance Manager",
    )
    parser.add_argument("--launch", metavar="PROFILE_ID", help="Launch a specific profile headlessly.")
    parser.add_argument("--version", action="version", version=f"LEHA Multi Manager {__version__}")
    args = parser.parse_args(argv)

    if args.launch:
        return launch_instance_headless(args.launch)

    from leha_multi_manager.ui import LEHAMultiManagerApp

    app = LEHAMultiManagerApp()
    app.mainloop()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception as exc:
        _report_fatal_error(exc)
        raise SystemExit(1)
