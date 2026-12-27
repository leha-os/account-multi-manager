# Changelog

All notable changes to **LEHA Multi Manager** will be documented in this file.

## [1.2.0] - 2026-12-27

### Added
- **Option 02 — Cobalt Blue (macOS & Zalo Pro) Identity**: Frosted sapphire-glass layered logo (`assets/logo.svg`, `assets/logo.png`, strict 8-size `assets/app_icon.ico`) paired with a clean dark/light Cobalt Blue (`#2563EB`) interface.
- **Native Windows 11 macOS-Style Window Chrome**: Uses `DwmSetWindowAttribute` for rounded window corners, hairline border, and a seamless unified titlebar matching the top header bar.
- **Smooth Micro-Animations**:
  - Cubic-eased 60fps window fade-in on launch.
  - Animated sliding macOS pill theme toggle with smooth color interpolation.
  - Breathing halo status pulse on the Ready indicator and running profile cards.
  - Hover elevation on profile cards (`border` + surface tint).
  - Floating macOS HUD toast notifications (`MacToastOverlay`) replacing disruptive modal popups for routine feedback.
  - Animated `Scanning...` indicator during live SOCKS5 proxy lookup.

### Changed
- **English-Only UI**: Removed Vietnamese localization and language switcher for a streamlined, uncluttered macOS header.

## [1.1.0] - 2026-12-27

### Added
- Rebranded to **LEHA Multi Manager**, added native Windows Setup Installer (`Inno Setup 6`) with Desktop & Start Menu shortcuts, and dual Installed/Portable storage isolation.
