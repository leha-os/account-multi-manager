<p align="center">
  <img src="assets/logo.png" alt="LEHA Multi Manager Logo" width="120" height="120" />
</p>

<h1 align="center">LEHA Multi Manager</h1>

<p align="center">
  macOS-inspired isolated multi-instance manager for Windows — pre-configured for <strong>Zalo PC</strong>.<br/>
  Cobalt Blue Edition • Native Windows Setup Installer • Smooth Micro-Animations • Authenticode-Ready.
</p>

<p align="center">
  <img alt="Platform" src="https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-0B0D14?style=flat-square" />
  <img alt="Theme" src="https://img.shields.io/badge/theme-Cobalt%20Blue-2563EB?style=flat-square" />
  <img alt="Python" src="https://img.shields.io/badge/python-3.10%2B-3B82F6?style=flat-square" />
  <img alt="License" src="https://img.shields.io/badge/license-Apache%202.0-10B981?style=flat-square" />
</p>

---

## Download & Install (For End Users)

1. Open the **[Releases](../../releases)** page.
2. Download **`LEHA_Multi_Manager_Setup_1.2.0.exe`**.
3. Run the installer — no administrator privileges required. It installs cleanly into Windows with **Desktop** and **Start Menu shortcuts** and a standard Windows Uninstaller.

*(A standalone **`LEHA_Multi_Manager_Portable_1.2.0.exe`** is also published in every release.)*

---

## One-Step Local Build (Windows)

Unzip the repository and double-click **`1_BUILD_FINAL.bat`** (requires Python 3.10+):

1. Creates `.venv` and installs dependencies.
2. Runs the full unit test suite (including strict Microsoft `.ico` validation).
3. Packages **`LEHA_Multi_Manager.exe`** and verifies its embedded PE `RT_GROUP_ICON`.
4. Compiles **`FINAL\LEHA_Multi_Manager_Setup_1.2.0.exe`** via Inno Setup 6 (auto-installed via `winget` if absent).
5. Writes **`FINAL\SHA256SUMS.txt`**, refreshes Explorer's icon cache, and opens `FINAL\`.

> Run directly from source: **`2_RUN_DEV.bat`**
> Authenticode code-signing wizard: **`3_SIGN_FINAL.bat`**

---

## Automated GitHub Releases

Push this repository and tag `v1.2.0`:

```powershell
git init
git add .
git commit -m "feat: release LEHA Multi Manager v1.2.0 (Cobalt Blue macOS Edition)"
git branch -M main
git remote add origin https://github.com/<your-username>/LEHA-Multi-Manager.git
git push -u origin main
git tag v1.2.0
git push origin v1.2.0
```

GitHub Actions (`.github/workflows/release.yml`) automatically builds, tests, verifies PE icons, optionally code-signs (`SIGN_CERT_BASE64`, `SIGN_CERT_PASSWORD`), and publishes both the **Windows Setup Installer** and **Portable `.exe`** to GitHub Releases.

---

## Features

- **Zalo-First Default**: Automatically locates `Zalo.exe` across standard paths and the Windows Registry.
- **macOS-Grade Cobalt Blue UI**: Native Windows 11 DWM rounded corners & unified caption bar, cubic-eased theme switch, breathing status pulses, hover-elevating profile cards, and floating HUD toast notifications.
- **Locked Cobalt Glass Icon Everywhere**: Strict 8-size Microsoft ICO (`16–256px` DIB + PNG) + Win32 `WM_SETICON` + `SetClassLongPtrW` + `AppUserModelID`.
- **True Profile Isolation**: Dedicated `USERPROFILE`, `APPDATA`, `LOCALAPPDATA`, and `--user-data-dir` per profile; upgrade-safe persistence in `%LocalAppData%\LEHA\MultiManager` when installed.
- **Zero Binary Tampering**: Window titles and icons of cloned apps are updated strictly in RAM.
- **Per-Profile Proxy & Virtual HWID**: Supports `http`, `https`, `socks4`, `socks5` plus async SOCKS5 discovery.

---

## License

Copyright © 2026 Le Ha. Licensed under the [Apache License, Version 2.0](LICENSE).
