"""Verify that a built Windows .exe embeds a valid RT_GROUP_ICON PE resource."""

import ctypes
import sys
from pathlib import Path

LOAD_LIBRARY_AS_DATAFILE = 0x00000002
RT_GROUP_ICON = 14


def verify_exe_has_icon(exe_path: Path) -> bool:
    if not exe_path.is_file():
        print(f"[ERROR] File not found: {exe_path}", file=sys.stderr)
        return False

    if sys.platform != "win32":
        print("[SKIP] PE icon verification runs on Windows only.")
        return True

    kernel32 = ctypes.windll.kernel32
    kernel32.LoadLibraryExW.restype = ctypes.c_void_p
    hmod = kernel32.LoadLibraryExW(str(exe_path), None, LOAD_LIBRARY_AS_DATAFILE)
    if not hmod:
        print(f"[ERROR] Could not load PE module: {exe_path}", file=sys.stderr)
        return False

    found: list[int] = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)
    def _enum_cb(_hmod, _lptype, lpname, _lparam):
        found.append(int(lpname or 0))
        return True

    try:
        kernel32.EnumResourceNamesW(ctypes.c_void_p(hmod), ctypes.c_void_p(RT_GROUP_ICON), _enum_cb, 0)
    finally:
        kernel32.FreeLibrary(ctypes.c_void_p(hmod))

    if not found:
        print(f"[ERROR] No RT_GROUP_ICON resource found in {exe_path}!", file=sys.stderr)
        return False

    print(f"[OK] Verified embedded PE RT_GROUP_ICON resource(s) in {exe_path.name}: {len(found)} group(s).")
    return True


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python scripts/verify_exe_icon.py <path_to_exe>", file=sys.stderr)
        raise SystemExit(2)
    ok = verify_exe_has_icon(Path(sys.argv[1]))
    raise SystemExit(0 if ok else 1)
