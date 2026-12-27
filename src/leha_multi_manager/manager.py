"""Core profile lifecycle controller: create, launch, stop, delete, and headless CLI."""

import os
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, Optional

from .config import load_config, save_config
from .paths import get_storage_paths, sanitize_name
from .win_utils import (
    apply_runtime_branding,
    convert_to_ico,
    create_desktop_shortcut,
    remove_desktop_shortcut,
    terminate_process_tree,
)


def prepare_profile_dirs(profiles_dir: Path, folder_name: str) -> Path:
    """Create isolated AppData and UserData folders for a managed profile."""
    profile_dir = profiles_dir / folder_name
    (profile_dir / "AppData" / "Roaming").mkdir(parents=True, exist_ok=True)
    (profile_dir / "AppData" / "Local").mkdir(parents=True, exist_ok=True)
    (profile_dir / "UserData").mkdir(parents=True, exist_ok=True)
    return profile_dir


def build_launch_spec(item: Dict[str, Any], profiles_dir: Path, fallback_app: str) -> tuple[list[str], dict[str, str], str]:
    """Construct subprocess argv, isolated environment, and working directory."""
    run_exe = item.get("app_path") if (item.get("app_path") and os.path.isfile(item["app_path"])) else fallback_app
    if not run_exe or not os.path.isfile(run_exe):
        raise FileNotFoundError(f"Executable not found: {run_exe}")

    profile_dir = prepare_profile_dirs(profiles_dir, item["folder_name"])
    env = os.environ.copy()
    env["USERPROFILE"] = str(profile_dir)
    env["APPDATA"] = str(profile_dir / "AppData" / "Roaming")
    env["LOCALAPPDATA"] = str(profile_dir / "AppData" / "Local")

    proxy_val = (item.get("proxy") or "").strip()
    if proxy_val:
        env["HTTP_PROXY"] = proxy_val
        env["HTTPS_PROXY"] = proxy_val
    if item.get("spoof_hwid"):
        env["LEHA_VIRTUAL_HWID"] = f"HWID-{item['folder_name']}"

    args = [
        run_exe,
        f"--user-data-dir={profile_dir / 'UserData'}",
        "--force-renderer-accessibility",
    ]
    if proxy_val:
        args.append(f"--proxy-server={proxy_val}")

    return args, env, os.path.dirname(run_exe)


def create_instance_record(
    config_data: Dict[str, Any],
    profiles_dir: Path,
    icons_dir: Path,
    raw_name: str,
    app_path: str,
    icon_src_path: str = "",
    proxy_val: str = "",
    spoof_hwid: bool = True,
) -> Dict[str, Any]:
    """Create profile directories, convert icon, and return a new profile dict."""
    existing = config_data.setdefault("instances", [])
    idx = len(existing) + 1
    folder_name = sanitize_name(raw_name)
    existing_folders = {x["folder_name"].lower() for x in existing}
    if folder_name.lower() in existing_folders:
        suffix = idx
        while f"{folder_name}_{suffix}".lower() in existing_folders:
            suffix += 1
        folder_name = f"{folder_name}_{suffix}"

    prepare_profile_dirs(profiles_dir, folder_name)
    custom_ico = convert_to_ico(icon_src_path, icons_dir, folder_name) if icon_src_path else ""

    record = {
        "id": folder_name,
        "folder_name": folder_name,
        "name": raw_name,
        "app_path": app_path,
        "icon_path": custom_ico,
        "proxy": proxy_val.strip(),
        "spoof_hwid": bool(spoof_hwid),
        "pid": None,
    }
    existing.append(record)
    create_desktop_shortcut(record)
    return record


def delete_instance_record(
    config_data: Dict[str, Any],
    profiles_dir: Path,
    icons_dir: Path,
    instance_id: str,
    active_proc: Optional[subprocess.Popen] = None,
) -> bool:
    """Stop if running, remove shortcut, icon, profile directory, and config entry."""
    target = next((x for x in config_data.get("instances", []) if x["id"] == instance_id), None)
    if not target:
        return False

    if active_proc is not None and active_proc.poll() is None:
        terminate_process_tree(active_proc.pid)

    remove_desktop_shortcut(target["name"], target["id"])

    profile_dir = profiles_dir / target["folder_name"]
    if profile_dir.exists():
        shutil.rmtree(profile_dir, ignore_errors=True)

    ico_path = target.get("icon_path")
    if ico_path and Path(ico_path).parent == icons_dir and os.path.isfile(ico_path):
        try:
            os.remove(ico_path)
        except OSError:
            pass

    config_data["instances"] = [x for x in config_data["instances"] if x["id"] != instance_id]
    return True


def launch_instance_headless(instance_id: str) -> int:
    """Launch a profile directly from a Desktop shortcut without flashing the GUI."""
    cfg_file, profiles_dir, _ = get_storage_paths()
    config_data = load_config(cfg_file)
    item = next((x for x in config_data.get("instances", []) if x["id"] == instance_id), None)
    if not item:
        return 1

    try:
        args, env, cwd = build_launch_spec(item, profiles_dir, config_data.get("base_app", ""))
        proc = subprocess.Popen(args, env=env, cwd=cwd)
    except Exception:
        return 2

    apply_runtime_branding(proc.pid, item["name"], item.get("icon_path", ""))
    save_config(cfg_file, config_data)
    return 0
