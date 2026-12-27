"""Configuration persistence, schema migration, and Zalo default initialization."""

import json
import os
from pathlib import Path
from typing import Any, Dict

from .paths import detect_default_zalo


def default_config() -> Dict[str, Any]:
    """Return a fresh default configuration pre-configured for Zalo."""
    return {
        "schema_version": 3,
        "theme": "dark",
        "base_app": detect_default_zalo(fallback_to_standard=True),
        "instances": [],
    }


def load_config(cfg_file: Path) -> Dict[str, Any]:
    """Load configuration from disk, migrating legacy schemas cleanly."""
    data: Dict[str, Any]
    if cfg_file.is_file():
        try:
            raw = json.loads(cfg_file.read_text(encoding="utf-8"))
            data = raw if isinstance(raw, dict) else default_config()
        except Exception:
            data = default_config()
    else:
        data = default_config()

    if "instances" not in data and "clones" in data:
        data["instances"] = data.pop("clones")
    if not isinstance(data.get("instances"), list):
        data["instances"] = []

    data.pop("language", None)
    if data.get("theme") not in ("dark", "light"):
        data["theme"] = "dark"

    data["schema_version"] = 3

    if not data.get("base_app"):
        data["base_app"] = detect_default_zalo(fallback_to_standard=True)

    return repair_config(data, cfg_file)


def repair_config(data: Dict[str, Any], cfg_file: Path) -> Dict[str, Any]:
    """Clean stale PIDs, strip legacy duplicated .exe paths, and align app paths."""
    base_app = data.get("base_app") or detect_default_zalo(fallback_to_standard=True)
    if not os.path.isfile(base_app):
        detected = detect_default_zalo(fallback_to_standard=False)
        if detected:
            base_app = detected
    data["base_app"] = base_app

    for item in data.get("instances", []):
        item["pid"] = None
        bad_exe = item.pop("cloned_exe", None)
        if bad_exe and os.path.isfile(bad_exe) and os.path.abspath(bad_exe) != os.path.abspath(base_app):
            try:
                os.remove(bad_exe)
            except OSError:
                pass
        if not item.get("app_path") or (not os.path.isfile(item["app_path"]) and os.path.isfile(base_app)):
            item["app_path"] = base_app

    save_config(cfg_file, data)
    return data


def save_config(cfg_file: Path, data: Dict[str, Any]) -> None:
    """Atomically persist configuration JSON to disk."""
    cfg_file.parent.mkdir(parents=True, exist_ok=True)
    tmp_file = cfg_file.with_suffix(".json.tmp")
    tmp_file.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp_file, cfg_file)
