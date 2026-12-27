"""Path resolution, installed/portable storage isolation, asset lookup, and Zalo auto-detection."""

import os
import re
import sys
import time
from pathlib import Path
from typing import Optional, Tuple

ZALO_FALLBACK_REL = r"%LocalAppData%\Programs\Zalo\Zalo.exe"
INSTALLED_MARKER = ".installed"


def is_frozen() -> bool:
    """Return True when running from a PyInstaller-packaged executable."""
    return bool(getattr(sys, "frozen", False))


def get_install_dir() -> Path:
    """Return the directory containing the executable or project root."""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def resource_path(relative_path: str) -> Path:
    """Resolve bundled resource files in both dev mode and PyInstaller builds."""
    if is_frozen() and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS) / relative_path  # type: ignore[attr-defined]
    return get_install_dir() / relative_path


def _is_writable_dir(directory: Path) -> bool:
    """Check whether the application has write permission in a directory."""
    try:
        directory.mkdir(parents=True, exist_ok=True)
        probe = directory / f".leha_write_test_{os.getpid()}"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def get_appdata_dir() -> Path:
    """Return the persistent user AppData directory for installed Windows builds."""
    local_app_data = os.environ.get("LOCALAPPDATA") or str(Path.home())
    data_root = Path(local_app_data) / "LEHA" / "MultiManager"
    data_root.mkdir(parents=True, exist_ok=True)
    return data_root


def get_data_dir() -> Path:
    """Return writable data root (AppData when installed, adjacent folder when portable)."""
    install_dir = get_install_dir()
    if (install_dir / INSTALLED_MARKER).is_file():
        return get_appdata_dir()
    if _is_writable_dir(install_dir):
        return install_dir
    return get_appdata_dir()


def get_storage_paths(data_dir: Optional[Path] = None) -> Tuple[Path, Path, Path]:
    """Return (config_file, profiles_dir, icons_dir) and ensure directories exist."""
    root = data_dir if data_dir is not None else get_data_dir()
    cfg_file = root / "instances_config.json"
    profiles_dir = root / "Profiles"
    icons_dir = root / "Custom_Icons"
    profiles_dir.mkdir(parents=True, exist_ok=True)
    icons_dir.mkdir(parents=True, exist_ok=True)
    return cfg_file, profiles_dir, icons_dir


def _detect_zalo_from_registry() -> str:
    """Attempt to locate Zalo.exe via Windows Uninstall registry keys."""
    if sys.platform != "win32":
        return ""
    try:
        import winreg  # type: ignore[import-not-found]
    except ImportError:
        return ""

    uninstall_subkeys = [
        (winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
    ]
    for hive, subkey in uninstall_subkeys:
        try:
            with winreg.OpenKey(hive, subkey) as root_key:
                idx = 0
                while True:
                    try:
                        name = winreg.EnumKey(root_key, idx)
                        idx += 1
                    except OSError:
                        break
                    try:
                        with winreg.OpenKey(root_key, name) as app_key:
                            display_name, _ = winreg.QueryValueEx(app_key, "DisplayName")
                            if "zalo" not in str(display_name).lower():
                                continue
                            for val_name in ("InstallLocation", "DisplayIcon"):
                                try:
                                    raw_val, _ = winreg.QueryValueEx(app_key, val_name)
                                    cleaned = str(raw_val).strip().strip('"').split(",")[0]
                                    candidate = Path(cleaned)
                                    if candidate.is_dir():
                                        candidate = candidate / "Zalo.exe"
                                    if candidate.is_file() and candidate.name.lower() == "zalo.exe":
                                        return str(candidate)
                                except OSError:
                                    continue
                    except OSError:
                        continue
        except OSError:
            continue
    return ""


def get_default_zalo_path() -> str:
    """Return the standard default Zalo.exe path for the current Windows user."""
    expanded = os.path.expandvars(ZALO_FALLBACK_REL)
    if expanded == ZALO_FALLBACK_REL:
        return r"C:\Users\%USERNAME%\AppData\Local\Programs\Zalo\Zalo.exe"
    return expanded


def detect_default_zalo(fallback_to_standard: bool = True) -> str:
    """Locate Zalo.exe across standard directories and Windows Registry."""
    candidates = [
        os.path.expandvars(ZALO_FALLBACK_REL),
        r"C:\Program Files (x86)\Zalo\Zalo.exe",
        r"C:\Program Files\Zalo\Zalo.exe",
    ]
    for path in candidates:
        if path and os.path.isfile(path):
            return path

    reg_path = _detect_zalo_from_registry()
    if reg_path:
        return reg_path

    return get_default_zalo_path() if fallback_to_standard else ""


def sanitize_name(raw_name: str) -> str:
    """Sanitize a profile name into a safe Windows directory/file identifier."""
    cleaned = re.sub(r'[\\/*?:"<>|]', "", raw_name).strip().rstrip(".")
    reserved = {
        "CON", "PRN", "AUX", "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }
    if not cleaned or cleaned.upper() in reserved:
        return f"Profile_{int(time.time())}"
    return cleaned
