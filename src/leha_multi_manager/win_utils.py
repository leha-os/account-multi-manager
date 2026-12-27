"""Windows utilities: DWM macOS-like rounded chrome, strict ICO writer, HWND icon lock, shortcuts."""

import ctypes
import io
import os
import shutil
import struct
import subprocess
import sys
import time
from pathlib import Path
from typing import Optional
from PIL import Image

try:
    import psutil
except ImportError:  # pragma: no cover
    psutil = None  # type: ignore[assignment]

try:
    import win32con
    import win32gui
    import win32process
except ImportError:  # pragma: no cover
    win32con = None  # type: ignore[assignment]
    win32gui = None  # type: ignore[assignment]
    win32process = None  # type: ignore[assignment]

from .paths import get_install_dir, is_frozen, resource_path

_WM_SETICON = 0x0080
_ICON_SMALL = 0
_ICON_BIG = 1
_IMAGE_ICON = 1
_LR_LOADFROMFILE = 0x00000010
_LR_DEFAULTSIZE = 0x00000040
_GCLP_HICON = -14
_GCLP_HICONSM = -34
_SHCNE_ASSOCCHANGED = 0x08000000
_SHCNF_IDLIST = 0x0000

# Windows 11 DWM attributes for seamless macOS-like rounded window chrome
_DWMWA_USE_IMMERSIVE_DARK_MODE = 20
_DWMWA_WINDOW_CORNER_PREFERENCE = 33
_DWMWA_BORDER_COLOR = 34
_DWMWA_CAPTION_COLOR = 35
_DWMWA_TEXT_COLOR = 36
_DWMWCP_ROUND = 2


def hex_to_colorref(hex_color: str) -> int:
    """Convert '#RRGGBB' into a Win32 COLORREF integer (0x00BBGGRR)."""
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return (b << 16) | (g << 8) | r


def set_windows_app_user_model_id(app_id: str) -> None:
    """Assign an explicit AppUserModelID so the Windows taskbar displays our custom icon."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
    except Exception:
        pass


def notify_shell_icon_change() -> None:
    """Tell Windows Explorer to refresh file and shortcut icon caches immediately."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shell32.SHChangeNotify(_SHCNE_ASSOCCHANGED, _SHCNF_IDLIST, None, None)
    except Exception:
        pass


def apply_dwm_macos_chrome(tk_window, is_dark: bool, caption_hex: str, border_hex: str, text_hex: str) -> None:
    """Apply native Windows 11 rounded corners, hairline border, and unified caption bar."""
    if sys.platform != "win32":
        return
    try:
        user32 = ctypes.windll.user32
        dwmapi = ctypes.windll.dwmapi

        tk_window.update_idletasks()
        raw_hwnd = tk_window.winfo_id()
        hwnd = user32.GetParent(raw_hwnd) or raw_hwnd
        if not hwnd:
            return

        def _set_attr(attr: int, val: int) -> None:
            c_val = ctypes.c_int(val)
            dwmapi.DwmSetWindowAttribute(
                ctypes.c_void_p(hwnd),
                ctypes.c_uint(attr),
                ctypes.byref(c_val),
                ctypes.sizeof(c_val),
            )

        _set_attr(_DWMWA_USE_IMMERSIVE_DARK_MODE, 1 if is_dark else 0)
        _set_attr(_DWMWA_WINDOW_CORNER_PREFERENCE, _DWMWCP_ROUND)
        _set_attr(_DWMWA_CAPTION_COLOR, hex_to_colorref(caption_hex))
        _set_attr(_DWMWA_BORDER_COLOR, hex_to_colorref(border_hex))
        _set_attr(_DWMWA_TEXT_COLOR, hex_to_colorref(text_hex))
    except Exception:
        pass


def apply_window_icon_native(tk_window, ico_path: Path) -> None:
    """Force-bind both small & large Win32 HICONs onto the top-level window and its WNDCLASS."""
    if sys.platform != "win32":
        return
    try:
        user32 = ctypes.windll.user32
        shell32 = ctypes.windll.shell32

        tk_window.update_idletasks()
        raw_hwnd = tk_window.winfo_id()
        hwnd = user32.GetParent(raw_hwnd) or raw_hwnd
        if not hwnd:
            return

        hicon_big = 0
        hicon_small = 0

        if ico_path and ico_path.is_file():
            ico_str = str(ico_path)
            user32.LoadImageW.restype = ctypes.c_void_p
            hicon_big = user32.LoadImageW(0, ico_str, _IMAGE_ICON, 48, 48, _LR_LOADFROMFILE) or user32.LoadImageW(
                0, ico_str, _IMAGE_ICON, 0, 0, _LR_LOADFROMFILE | _LR_DEFAULTSIZE
            )
            hicon_small = user32.LoadImageW(0, ico_str, _IMAGE_ICON, 16, 16, _LR_LOADFROMFILE) or hicon_big

        if not hicon_big and is_frozen():
            big_arr = (ctypes.c_void_p * 1)()
            small_arr = (ctypes.c_void_p * 1)()
            count = shell32.ExtractIconExW(sys.executable, 0, big_arr, small_arr, 1)
            if count > 0:
                hicon_big = big_arr[0] or 0
                hicon_small = small_arr[0] or hicon_big

        if hicon_big:
            user32.SendMessageW(hwnd, _WM_SETICON, _ICON_BIG, hicon_big)
        if hicon_small:
            user32.SendMessageW(hwnd, _WM_SETICON, _ICON_SMALL, hicon_small)

        set_class_long = getattr(user32, "SetClassLongPtrW", None) or user32.SetClassLongW
        if hicon_big:
            set_class_long(hwnd, _GCLP_HICON, ctypes.c_void_p(hicon_big))
        if hicon_small:
            set_class_long(hwnd, _GCLP_HICONSM, ctypes.c_void_p(hicon_small))
    except Exception:
        pass


def escape_powershell_single_quoted(value: str) -> str:
    """Escape a string safely for inclusion inside PowerShell single quotes."""
    return value.replace("'", "''")


def save_windows_strict_ico(img_rgba: Image.Image, out_path: Path) -> None:
    """Write a strict Microsoft-compliant multi-resolution Windows .ico file."""
    sizes = [256, 128, 64, 48, 40, 32, 24, 16]
    entries: list[tuple[int, bytes]] = []

    for sz in sizes:
        resized = img_rgba.resize((sz, sz), Image.Resampling.LANCZOS).convert("RGBA")
        if sz == 256:
            buf = io.BytesIO()
            resized.save(buf, format="PNG", optimize=True)
            data = buf.getvalue()
        else:
            raw = resized.tobytes("raw", "BGRA")
            stride = sz * 4
            bgra_bottom_up = b"".join(raw[(sz - 1 - y) * stride : (sz - y) * stride] for y in range(sz))

            alpha_bytes = resized.getchannel("A").tobytes()
            row_bytes = ((sz + 31) // 32) * 4
            and_mask = bytearray(row_bytes * sz)
            for y in range(sz):
                src_row = sz - 1 - y
                row_offset = src_row * sz
                dst_row = y * row_bytes
                for x in range(sz):
                    if alpha_bytes[row_offset + x] < 128:
                        and_mask[dst_row + (x >> 3)] |= 0x80 >> (x & 7)

            bih = struct.pack(
                "<IIIHHIIIIII",
                40,
                sz,
                sz * 2,
                1,
                32,
                0,
                len(bgra_bottom_up) + len(and_mask),
                0,
                0,
                0,
                0,
            )
            data = bih + bgra_bottom_up + bytes(and_mask)
        entries.append((sz, data))

    header = struct.pack("<HHH", 0, 1, len(entries))
    offset = 6 + 16 * len(entries)
    dir_entries = bytearray()
    payload = bytearray()

    for sz, data in entries:
        dim = 0 if sz >= 256 else sz
        dir_entries += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(data), offset)
        payload += data
        offset += len(data)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(header + bytes(dir_entries) + bytes(payload))


def convert_to_ico(src_path: str, icons_dir: Path, dest_name: str) -> str:
    """Convert an image (PNG/JPG/WEBP/ICO) into a strict multi-resolution Windows ICO file."""
    if not src_path or not os.path.isfile(src_path):
        return ""
    icons_dir.mkdir(parents=True, exist_ok=True)
    out_ico = icons_dir / f"{dest_name}.ico"
    if src_path.lower().endswith(".ico"):
        if os.path.abspath(src_path) != os.path.abspath(out_ico):
            shutil.copyfile(src_path, out_ico)
        return str(out_ico)
    try:
        with Image.open(src_path) as img:
            rgba = img.convert("RGBA")
            w, h = rgba.size
            if w != h:
                side = max(w, h)
                square = Image.new("RGBA", (side, side), (0, 0, 0, 0))
                square.paste(rgba, ((side - w) // 2, (side - h) // 2))
                rgba = square
            save_windows_strict_ico(rgba, out_ico)
        return str(out_ico)
    except Exception:
        return ""


def build_shortcut_command(item: dict, desktop_dir: Optional[str] = None) -> tuple[str, str]:
    """Build (shortcut_path, powershell_command) for creating a safe Desktop .lnk."""
    desktop = desktop_dir or os.path.join(os.environ.get("USERPROFILE", ""), "Desktop")
    safe_link_name = "".join(c for c in item["name"] if c not in r'\/:*?"<>|').strip() or item["id"]
    lnk_path = os.path.join(desktop, f"{safe_link_name}.lnk")

    if is_frozen():
        target_path = sys.executable
        arguments = f'--launch "{item["id"]}"'
        working_dir = str(Path(sys.executable).resolve().parent)
    else:
        py_exe = Path(sys.executable)
        pyw_exe = py_exe.with_name("pythonw.exe")
        target_path = str(pyw_exe if pyw_exe.exists() else py_exe)
        entry_script = str(get_install_dir() / "main.py")
        arguments = f'"{entry_script}" --launch "{item["id"]}"'
        working_dir = str(get_install_dir())

    if item.get("icon_path") and os.path.isfile(item["icon_path"]):
        icon_loc = f"{item['icon_path']},0"
    elif item.get("app_path") and os.path.isfile(item["app_path"]):
        icon_loc = f"{item['app_path']},0"
    else:
        bundled_ico = resource_path("assets/app_icon.ico")
        icon_loc = f"{bundled_ico},0" if bundled_ico.is_file() else f"{target_path},0"

    ps_cmd = (
        "$ws = New-Object -ComObject WScript.Shell; "
        f"$s = $ws.CreateShortcut('{escape_powershell_single_quoted(lnk_path)}'); "
        f"$s.TargetPath = '{escape_powershell_single_quoted(target_path)}'; "
        f"$s.Arguments = '{escape_powershell_single_quoted(arguments)}'; "
        f"$s.WorkingDirectory = '{escape_powershell_single_quoted(working_dir)}'; "
        f"$s.IconLocation = '{escape_powershell_single_quoted(icon_loc)}'; "
        "$s.Save()"
    )
    return lnk_path, ps_cmd


def create_desktop_shortcut(item: dict) -> bool:
    """Create or update a Windows Desktop shortcut (.lnk) for a profile."""
    if sys.platform != "win32":
        return False
    try:
        _, ps_cmd = build_shortcut_command(item)
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        res = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_cmd],
            creationflags=creationflags,
            capture_output=True,
            timeout=15,
            check=False,
        )
        if res.returncode == 0:
            notify_shell_icon_change()
            return True
        return False
    except Exception:
        return False


def remove_desktop_shortcut(instance_name: str, instance_id: str) -> None:
    """Remove a profile's Desktop shortcut if present."""
    if sys.platform != "win32":
        return
    desktop = os.path.join(os.environ.get("USERPROFILE", ""), "Desktop")
    safe_name = "".join(c for c in instance_name if c not in r'\/:*?"<>|').strip() or instance_id
    for candidate in {f"{instance_name}.lnk", f"{safe_name}.lnk"}:
        lnk_path = os.path.join(desktop, candidate)
        if os.path.exists(lnk_path):
            try:
                os.remove(lnk_path)
            except OSError:
                pass


def apply_runtime_branding(root_pid: int, display_name: str, ico_path: str) -> None:
    """Apply custom window title and taskbar/window icon in RAM without touching disk binaries."""
    if sys.platform != "win32" or win32gui is None or win32con is None or win32process is None:
        return

    time.sleep(2.2)
    hicon_big = 0
    hicon_small = 0
    if ico_path and os.path.isfile(ico_path):
        try:
            hicon_big = win32gui.LoadImage(0, ico_path, win32con.IMAGE_ICON, 48, 48, win32con.LR_LOADFROMFILE)
            hicon_small = win32gui.LoadImage(0, ico_path, win32con.IMAGE_ICON, 16, 16, win32con.LR_LOADFROMFILE)
        except Exception:
            pass

    for _ in range(5):
        target_pids = {root_pid}
        if psutil is not None:
            try:
                parent = psutil.Process(root_pid)
                for child in parent.children(recursive=True):
                    target_pids.add(child.pid)
            except Exception:
                pass

        def enum_cb(hwnd, _):
            if win32gui.IsWindowVisible(hwnd):
                _, win_pid = win32process.GetWindowThreadProcessId(hwnd)
                if win_pid in target_pids:
                    try:
                        win32gui.SetWindowText(hwnd, display_name)
                        if hicon_big:
                            win32gui.SendMessage(hwnd, win32con.WM_SETICON, win32con.ICON_BIG, hicon_big)
                        if hicon_small:
                            win32gui.SendMessage(hwnd, win32con.WM_SETICON, win32con.ICON_SMALL, hicon_small)
                    except Exception:
                        pass

        try:
            win32gui.EnumWindows(enum_cb, None)
        except Exception:
            pass
        time.sleep(1.2)


def terminate_process_tree(pid: int) -> None:
    """Gracefully terminate a process and all its child processes."""
    if psutil is None:
        return
    try:
        parent = psutil.Process(pid)
    except psutil.NoSuchProcess:
        return

    children = parent.children(recursive=True)
    for child in children:
        try:
            child.terminate()
        except Exception:
            pass
    try:
        parent.terminate()
    except Exception:
        pass

    _, alive = psutil.wait_procs([*children, parent], timeout=3.0)
    for proc in alive:
        try:
            proc.kill()
        except Exception:
            pass
