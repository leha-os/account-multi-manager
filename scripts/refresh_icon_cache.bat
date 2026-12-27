@echo off
title Refresh Windows Explorer Icon Cache
echo [LEHA] Refreshing Windows Explorer icon cache...
ie4uinit.exe -show 2>nul
ie4uinit.exe -ClearIconCache 2>nul
powershell -NoProfile -ExecutionPolicy Bypass -Command "Add-Type -TypeDefinition 'using System; using System.Runtime.InteropServices; public class S { [DllImport(\"shell32.dll\")] public static extern void SHChangeNotify(int e, int f, IntPtr a, IntPtr b); }'; [S]::SHChangeNotify(0x08000000, 0, [IntPtr]::Zero, [IntPtr]::Zero)"
echo [OK] Explorer icon cache refreshed!
pause
