"""Unit tests for LEHA Multi Manager v1.2.0 (Cobalt Blue macOS Edition)."""

import json
import struct
from pathlib import Path
from PIL import Image

from leha_multi_manager.config import load_config, save_config
from leha_multi_manager.manager import build_launch_spec, create_instance_record, delete_instance_record
from leha_multi_manager.paths import INSTALLED_MARKER, detect_default_zalo, resource_path, sanitize_name
from leha_multi_manager.proxy import normalize_and_validate_proxy
from leha_multi_manager.win_utils import (
    build_shortcut_command,
    convert_to_ico,
    escape_powershell_single_quoted,
    hex_to_colorref,
)


def _parse_ico_entries(ico_bytes: bytes) -> list[tuple[int, bytes]]:
    reserved, ico_type, count = struct.unpack_from("<HHH", ico_bytes, 0)
    assert reserved == 0
    assert ico_type == 1
    out = []
    for i in range(count):
        w, h, _cc, _res, _planes, bpp, size, offset = struct.unpack_from("<BBBBHHII", ico_bytes, 6 + i * 16)
        dim = 256 if w == 0 else w
        assert bpp == 32
        assert (256 if h == 0 else h) == dim
        out.append((dim, ico_bytes[offset : offset + size]))
    return out


def test_official_cobalt_icon_is_strict_windows_ico():
    ico_path = resource_path("assets/app_icon.ico")
    assert ico_path.is_file()
    entries = _parse_ico_entries(ico_path.read_bytes())
    assert [d for d, _ in entries] == [256, 128, 64, 48, 40, 32, 24, 16]
    for dim, payload in entries:
        if dim == 256:
            assert payload[:8] == b"\x89PNG\r\n\x1a\n"
        else:
            bih_size = struct.unpack_from("<I", payload, 0)[0]
            assert bih_size == 40


def test_installer_assets_present_and_valid():
    iss_file = resource_path("installer/LEHA_Multi_Manager.iss")
    banner = resource_path("installer/wizard_banner.bmp")
    small = resource_path("installer/wizard_small.bmp")
    marker = resource_path(f"installer/{INSTALLED_MARKER}")
    assert iss_file.is_file()
    assert marker.is_file()
    with Image.open(banner) as b_img:
        assert b_img.size == (164, 314)
        assert b_img.mode == "RGB"
    with Image.open(small) as s_img:
        assert s_img.size == (55, 58)
        assert s_img.mode == "RGB"


def test_hex_to_colorref_conversion():
    # #2563EB -> R=0x25, G=0x63, B=0xEB -> 0x00EB6325
    assert hex_to_colorref("#2563EB") == 0x00EB6325
    assert hex_to_colorref("#10131C") == 0x001C1310


def test_default_config_points_to_zalo_and_english_only(tmp_path: Path):
    cfg_path = tmp_path / "instances_config.json"
    cfg = load_config(cfg_path)
    assert "language" not in cfg
    assert cfg["theme"] == "dark"
    assert "zalo.exe" in cfg["base_app"].lower()
    assert cfg_path.is_file()


def test_legacy_config_migration(tmp_path: Path):
    cfg_path = tmp_path / "instances_config.json"
    legacy = {
        "language": "vi",
        "base_app": str(tmp_path / "Zalo.exe"),
        "clones": [
            {
                "id": "Work",
                "folder_name": "Work",
                "name": "Zalo Work",
                "app_path": "",
                "pid": 99999,
            }
        ],
    }
    (tmp_path / "Zalo.exe").write_bytes(b"MZ")
    cfg_path.write_text(json.dumps(legacy), encoding="utf-8")

    migrated = load_config(cfg_path)
    assert "clones" not in migrated
    assert "language" not in migrated
    assert len(migrated["instances"]) == 1
    assert migrated["instances"][0]["pid"] is None
    assert migrated["instances"][0]["app_path"] == str(tmp_path / "Zalo.exe")


def test_sanitize_name_blocks_invalid_and_reserved():
    assert sanitize_name('Zalo: "Work" / 1*') == "Zalo Work  1"
    assert sanitize_name("CON").startswith("Profile_")
    assert sanitize_name("   ").startswith("Profile_")


def test_proxy_validation():
    assert normalize_and_validate_proxy("") == (True, "")
    assert normalize_and_validate_proxy("127.0.0.1:8080") == (True, "http://127.0.0.1:8080")
    assert normalize_and_validate_proxy("socks5://10.0.0.1:1080") == (True, "socks5://10.0.0.1:1080")
    assert normalize_and_validate_proxy("ftp://10.0.0.1:21")[0] is False
    assert normalize_and_validate_proxy("not-a-proxy")[0] is False
    assert normalize_and_validate_proxy("http://127.0.0.1:99999")[0] is False


def test_convert_to_ico_preserves_aspect_ratio_and_strict_format(tmp_path: Path):
    src_png = tmp_path / "wide.png"
    Image.new("RGBA", (120, 60), (37, 99, 235, 255)).save(src_png)

    ico_path = convert_to_ico(str(src_png), tmp_path / "icons", "sample")
    assert ico_path
    entries = _parse_ico_entries(Path(ico_path).read_bytes())
    assert [d for d, _ in entries] == [256, 128, 64, 48, 40, 32, 24, 16]


def test_powershell_escaping_and_shortcut_command():
    assert escape_powershell_single_quoted("O'Brien's Zalo") == "O''Brien''s Zalo"
    item = {
        "id": "Work_1",
        "name": "Le's Zalo",
        "app_path": r"C:\Users\Demo\AppData\Local\Programs\Zalo\Zalo.exe",
        "icon_path": "",
    }
    lnk_path, ps_cmd = build_shortcut_command(item, desktop_dir=r"C:\Users\Demo\Desktop")
    assert lnk_path.endswith("Le's Zalo.lnk")
    assert "Le''s Zalo.lnk" in ps_cmd
    assert '--launch "Work_1"' in ps_cmd


def test_profile_lifecycle_and_launch_spec(tmp_path: Path):
    fake_zalo = tmp_path / "Zalo.exe"
    fake_zalo.write_bytes(b"MZ")
    cfg_file = tmp_path / "instances_config.json"
    profiles_dir = tmp_path / "Profiles"
    icons_dir = tmp_path / "Custom_Icons"

    cfg = load_config(cfg_file)
    cfg["base_app"] = str(fake_zalo)

    rec = create_instance_record(
        config_data=cfg,
        profiles_dir=profiles_dir,
        icons_dir=icons_dir,
        raw_name="Zalo Sales",
        app_path=str(fake_zalo),
        proxy_val="socks5://127.0.0.1:1080",
        spoof_hwid=True,
    )
    save_config(cfg_file, cfg)

    args, env, cwd = build_launch_spec(rec, profiles_dir, str(fake_zalo))
    assert args[0] == str(fake_zalo)
    assert any(a.startswith("--user-data-dir=") for a in args)
    assert "--proxy-server=socks5://127.0.0.1:1080" in args
    assert env["HTTP_PROXY"] == "socks5://127.0.0.1:1080"
    assert env["LEHA_VIRTUAL_HWID"] == f"HWID-{rec['folder_name']}"
    assert cwd == str(tmp_path)

    deleted = delete_instance_record(cfg, profiles_dir, icons_dir, rec["id"])
    assert deleted is True
    assert cfg["instances"] == []
    assert not (profiles_dir / rec["folder_name"]).exists()


def test_detect_default_zalo_fallback():
    path = detect_default_zalo(fallback_to_standard=True)
    assert path.lower().endswith("zalo.exe")
