"""macOS-inspired Cobalt Blue desktop UI with smooth micro-animations and native Win11 DWM chrome."""

import math
import os
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox
from typing import Dict, List, Optional, Tuple

import customtkinter as ctk
from PIL import Image, ImageTk

from . import __app_id__, __version__
from .config import load_config, save_config
from .manager import build_launch_spec, create_instance_record, delete_instance_record
from .paths import detect_default_zalo, get_storage_paths, resource_path
from .proxy import fetch_verified_socks5_proxy, normalize_and_validate_proxy
from .win_utils import (
    apply_dwm_macos_chrome,
    apply_runtime_branding,
    apply_window_icon_native,
    convert_to_ico,
    create_desktop_shortcut,
    set_windows_app_user_model_id,
    terminate_process_tree,
)

ctk.set_default_color_theme("blue")


def _lerp_hex(c1: str, c2: str, t: float) -> str:
    """Linearly interpolate between two #RRGGBB colors."""
    t = max(0.0, min(1.0, t))
    r1, g1, b1 = int(c1[1:3], 16), int(c1[3:5], 16), int(c1[5:7], 16)
    r2, g2, b2 = int(c2[1:3], 16), int(c2[3:5], 16), int(c2[5:7], 16)
    r = int(r1 + (r2 - r1) * t)
    g = int(g1 + (g2 - g1) * t)
    b = int(b1 + (b2 - b1) * t)
    return f"#{r:02x}{g:02x}{b:02x}"


def _ease_out_cubic(t: float) -> float:
    return 1.0 - (1.0 - max(0.0, min(1.0, t))) ** 3


class AnimatedMacThemeToggle(tk.Canvas):
    """macOS-style animated pill switch with smooth cubic-eased sliding knob."""

    def __init__(self, master, command=None, is_dark: bool = True):
        super().__init__(master, width=48, height=26, highlightthickness=0, bd=0, cursor="hand2")
        self.command = command
        self.is_dark = is_dark
        self._pos = 1.0 if is_dark else 0.0
        self._target = self._pos
        self._anim_job: Optional[str] = None
        self.bind("<Button-1>", self._toggle)
        self._draw()

    def _toggle(self, _event=None) -> None:
        self.is_dark = not self.is_dark
        self._target = 1.0 if self.is_dark else 0.0
        self._start_anim()
        if self.command:
            self.command(self.is_dark)

    def _start_anim(self) -> None:
        if self._anim_job:
            self.after_cancel(self._anim_job)
            self._anim_job = None
        start_pos = self._pos
        target = self._target
        steps = 12

        def _step(frame: int) -> None:
            eased = _ease_out_cubic(frame / steps)
            self._pos = start_pos + (target - start_pos) * eased
            self._draw()
            if frame < steps:
                self._anim_job = self.after(15, lambda: _step(frame + 1))
            else:
                self._pos = target
                self._draw()
                self._anim_job = None

        _step(1)

    def _draw(self) -> None:
        self.delete("all")
        p = self._pos
        host_bg = "#10131C" if self.is_dark else "#F6F8FC"
        track_bg = _lerp_hex("#D7DFEC", "#2563EB", p)
        track_border = _lerp_hex("#C4CFE0", "#3B82F6", p)
        knob_fill = "#FFFFFF"
        self.configure(bg=host_bg)

        # Rounded capsule track
        self.create_oval(1, 1, 25, 25, fill=track_bg, outline=track_border, width=1)
        self.create_oval(23, 1, 47, 25, fill=track_bg, outline=track_border, width=1)
        self.create_rectangle(13, 1, 35, 25, fill=track_bg, outline="")
        self.create_line(13, 1, 35, 1, fill=track_border)
        self.create_line(13, 25, 35, 25, fill=track_border)

        # Sliding macOS white knob with subtle depth ring
        kx = 3.0 + p * 22.0
        self.create_oval(kx, 3, kx + 20, 23, fill=knob_fill, outline="#CBD5E1" if p < 0.5 else "#1D4ED8", width=1)

        # Crisp micro crescent on dark / subtle warm core on light
        if p > 0.55:
            self.create_oval(kx + 6, 7, kx + 15, 16, fill="#2563EB", outline="")
            self.create_oval(kx + 9, 6, kx + 16, 13, fill=knob_fill, outline="")
        else:
            self.create_oval(kx + 7, 9, kx + 13, 15, fill="#2563EB", outline="")


class PulsingStatusDot(tk.Canvas):
    """Animated breathing halo dot for live macOS status feedback."""

    def __init__(self, master, color_hex: str, host_bg: str, size: int = 14):
        super().__init__(master, width=size, height=size, highlightthickness=0, bd=0, bg=host_bg)
        self._size = size
        self._color = color_hex
        self._host_bg = host_bg
        self._pulse_active = True
        self.render(0.5)

    def set_style(self, color_hex: str, host_bg: str, pulse_active: bool = True) -> None:
        self._color = color_hex
        self._host_bg = host_bg
        self._pulse_active = pulse_active
        self.configure(bg=host_bg)
        self.render(0.5)

    def render(self, phase: float) -> None:
        if not self.winfo_exists():
            return
        self.delete("all")
        c = self._size / 2.0
        if self._pulse_active:
            halo_mix = 0.22 + 0.28 * phase
            halo_color = _lerp_hex(self._host_bg, self._color, halo_mix)
            r_halo = 4.2 + 2.4 * phase
            self.create_oval(c - r_halo, c - r_halo, c + r_halo, c + r_halo, fill=halo_color, outline="")
        r_core = 3.2
        self.create_oval(c - r_core, c - r_core, c + r_core, c + r_core, fill=self._color, outline="")


class MacToastOverlay:
    """Floating macOS HUD notification pill with smooth slide-up / slide-out animation."""

    def __init__(self, parent: ctk.CTk):
        self.parent = parent
        self._frame: Optional[ctk.CTkFrame] = None
        self._hide_job: Optional[str] = None
        self._anim_job: Optional[str] = None

    def show(self, message: str, tone: str = "info", is_dark: bool = True, duration_ms: int = 2600) -> None:
        self._cancel_jobs()
        if self._frame is not None and self._frame.winfo_exists():
            self._frame.destroy()

        tone_map = {
            "info": ("#2563EB", "#3B82F6"),
            "ok": ("#059669", "#10B981"),
            "warn": ("#D97706", "#F59E0B"),
            "error": ("#DC2626", "#EF4444"),
        }
        dot_color = tone_map.get(tone, tone_map["info"])[1 if is_dark else 0]
        bg = "#171C29" if is_dark else "#FFFFFF"
        border = "#2D3852" if is_dark else "#D6DFED"
        fg = "#F1F5F9" if is_dark else "#0F172A"

        self._frame = ctk.CTkFrame(
            self.parent,
            fg_color=bg,
            border_width=1,
            border_color=border,
            corner_radius=999,
        )
        inner = ctk.CTkFrame(self._frame, fg_color="transparent")
        inner.pack(padx=14, pady=7)

        dot = tk.Canvas(inner, width=8, height=8, highlightthickness=0, bd=0, bg=bg)
        dot.create_oval(1, 1, 7, 7, fill=dot_color, outline="")
        dot.pack(side="left", padx=(0, 8))

        ctk.CTkLabel(
            inner,
            text=message,
            font=("Segoe UI", 11, "bold"),
            text_color=fg,
        ).pack(side="left")

        self._animate_y(1.06, 0.935, steps=11)
        self._hide_job = self.parent.after(duration_ms, self.dismiss)

    def dismiss(self) -> None:
        self._hide_job = None
        if self._frame is not None and self._frame.winfo_exists():
            self._animate_y(0.935, 1.07, steps=9, destroy_on_end=True)

    def _cancel_jobs(self) -> None:
        if self._hide_job:
            self.parent.after_cancel(self._hide_job)
            self._hide_job = None
        if self._anim_job:
            self.parent.after_cancel(self._anim_job)
            self._anim_job = None

    def _animate_y(self, start_y: float, end_y: float, steps: int = 10, destroy_on_end: bool = False) -> None:
        def _step(i: int) -> None:
            if self._frame is None or not self._frame.winfo_exists():
                return
            t = _ease_out_cubic(i / steps)
            y = start_y + (end_y - start_y) * t
            self._frame.place(relx=0.5, rely=y, anchor="center")
            if i < steps:
                self._anim_job = self.parent.after(15, lambda: _step(i + 1))
            else:
                self._anim_job = None
                if destroy_on_end and self._frame is not None and self._frame.winfo_exists():
                    self._frame.destroy()
                    self._frame = None

        _step(1)


class LEHAMultiManagerApp(ctk.CTk):
    """Main macOS-grade desktop window for LEHA Multi Manager (English-only, Cobalt Blue)."""

    def __init__(self) -> None:
        set_windows_app_user_model_id(__app_id__)

        self.cfg_file, self.profiles_dir, self.icons_dir = get_storage_paths()
        self.config_data = load_config(self.cfg_file)
        self.is_dark: bool = self.config_data.get("theme", "dark") == "dark"

        ctk.set_appearance_mode("Dark" if self.is_dark else "Light")
        super().__init__()

        # Prevent CustomTkinter's built-in 200ms timer from reverting to the legacy default icon
        self._iconbitmap_method_called = True

        self.selected_icon_path: str = ""
        self.active_processes: Dict[str, subprocess.Popen] = {}
        self._logo_image: Optional[ctk.CTkImage] = None
        self._tk_icon_photos: List[ImageTk.PhotoImage] = []
        self._pulse_dots: List[PulsingStatusDot] = []
        self._pulse_tick: float = 0.0
        self._proxy_scan_active: bool = False
        self._proxy_scan_step: int = 0

        # Option 02: Cobalt Blue — macOS & Zalo Pro Palette (Light, Dark)
        self.palette = {
            "bg_root": ("#F1F4F9", "#0B0D14"),
            "bg_topbar": ("#F6F8FC", "#10131C"),
            "bg_surface": ("#FFFFFF", "#131722"),
            "bg_card": ("#FFFFFF", "#161B27"),
            "bg_card_hover": ("#F5F8FF", "#1B2233"),
            "bg_subtle": ("#EEF2F8", "#181D2A"),
            "bg_hover": ("#E2E8F3", "#232A3C"),
            "border": ("#DCE3EF", "#232A3B"),
            "border_hover": ("#93C5FD", "#3B82F6"),
            "border_active": ("#2563EB", "#3B82F6"),
            "fg_main": ("#0F172A", "#F8FAFC"),
            "fg_muted": ("#64748B", "#94A3B8"),
            "cobalt_bg": ("#2563EB", "#2563EB"),
            "cobalt_hover": ("#1D4ED8", "#3B82F6"),
            "cobalt_fg": ("#FFFFFF", "#FFFFFF"),
            "cobalt_tint_bg": ("#EFF6FF", "#162444"),
            "cobalt_tint_hover": ("#DBEAFE", "#1E325E"),
            "cobalt_tint_fg": ("#1D4ED8", "#60A5FA"),
            "cobalt_tint_border": ("#BFDBFE", "#263F73"),
            "danger_bg": ("#FEF2F2", "#2B151A"),
            "danger_fg": ("#DC2626", "#F87171"),
            "danger_hover": ("#FEE2E2", "#3E1C24"),
            "danger_border": ("#FECACA", "#52232D"),
            "ok": ("#059669", "#10B981"),
            "warn": ("#D97706", "#F59E0B"),
        }

        self.title(f"LEHA Multi Manager v{__version__}")
        self.geometry("790x530")
        self.minsize(730, 460)
        self.configure(fg_color=self.palette["bg_root"])

        # Prepare graceful startup fade-in on Windows
        if sys.platform == "win32":
            try:
                self.attributes("-alpha", 0.0)
            except Exception:
                pass

        self.toast = MacToastOverlay(self)
        self._load_branding_assets()
        self._build_ui()
        self._refresh_app_status()
        self._render_instances()
        self._apply_native_chrome()
        self._start_pulse_loop()
        self.after(20, self._animate_window_fade_in)

    def _c(self, key: str) -> str:
        """Resolve the active hex color from a (light, dark) palette tuple."""
        val = self.palette[key]
        return val[1] if self.is_dark else val[0]

    def _animate_window_fade_in(self) -> None:
        if sys.platform != "win32":
            return
        steps = 12

        def _step(i: int) -> None:
            try:
                alpha = _ease_out_cubic(i / steps)
                self.attributes("-alpha", alpha)
            except Exception:
                return
            if i < steps:
                self.after(15, lambda: _step(i + 1))

        _step(1)

    def _apply_native_chrome(self) -> None:
        apply_dwm_macos_chrome(
            self,
            is_dark=self.is_dark,
            caption_hex=self._c("bg_topbar"),
            border_hex=self._c("border"),
            text_hex=self._c("fg_main"),
        )

    def _apply_window_icon(self) -> None:
        ico_file = resource_path("assets/app_icon.ico")
        if sys.platform == "win32":
            if ico_file.is_file():
                try:
                    super().iconbitmap(str(ico_file))
                except Exception:
                    pass
                try:
                    self.wm_iconbitmap(default=str(ico_file))
                except Exception:
                    pass
            apply_window_icon_native(self, ico_file)

        if self._tk_icon_photos:
            try:
                self.wm_iconphoto(True, *self._tk_icon_photos)
            except Exception:
                pass

    def _load_branding_assets(self) -> None:
        png_file = resource_path("assets/logo.png")
        if png_file.is_file():
            try:
                pil_logo = Image.open(png_file).convert("RGBA")
                self._logo_image = ctk.CTkImage(light_image=pil_logo, dark_image=pil_logo, size=(32, 32))
                self._tk_icon_photos = [
                    ImageTk.PhotoImage(pil_logo.resize((64, 64), Image.Resampling.LANCZOS)),
                    ImageTk.PhotoImage(pil_logo.resize((32, 32), Image.Resampling.LANCZOS)),
                    ImageTk.PhotoImage(pil_logo.resize((16, 16), Image.Resampling.LANCZOS)),
                ]
            except Exception:
                pass

        self._apply_window_icon()
        self.after(180, self._apply_window_icon)
        self.after(450, self._apply_window_icon)

    def _on_theme_changed(self, dark_mode: bool) -> None:
        self.is_dark = dark_mode
        self.config_data["theme"] = "dark" if dark_mode else "light"
        save_config(self.cfg_file, self.config_data)
        ctk.set_appearance_mode("Dark" if dark_mode else "Light")
        self._apply_native_chrome()
        self._refresh_app_status()
        self._render_instances()
        self.after(120, self._apply_window_icon)

    def _start_pulse_loop(self) -> None:
        def _tick() -> None:
            self._pulse_tick += 0.14
            phase = 0.5 + 0.5 * math.sin(self._pulse_tick)
            alive: List[PulsingStatusDot] = []
            for dot in self._pulse_dots:
                if dot.winfo_exists():
                    dot.render(phase)
                    alive.append(dot)
            self._pulse_dots = alive
            self.after(45, _tick)

        self.after(60, _tick)

    def _bind_card_hover(self, card: ctk.CTkFrame, is_running: bool) -> None:
        """Apply smooth macOS hover elevation on a profile card without child-widget flicker."""
        base_bg = self.palette["bg_card"]
        hover_bg = self.palette["bg_card_hover"]
        base_border = self.palette["border_active"] if is_running else self.palette["border"]
        hover_border = self.palette["border_hover"]

        def _on_enter(_e=None) -> None:
            if card.winfo_exists():
                card.configure(fg_color=hover_bg, border_color=hover_border)

        def _on_leave(_e=None) -> None:
            if not card.winfo_exists():
                return
            x, y = card.winfo_pointerxy()
            rx, ry = card.winfo_rootx(), card.winfo_rooty()
            if not (rx <= x <= rx + card.winfo_width() and ry <= y <= ry + card.winfo_height()):
                card.configure(fg_color=base_bg, border_color=base_border)

        def _attach(widget) -> None:
            widget.bind("<Enter>", _on_enter, add="+")
            widget.bind("<Leave>", _on_leave, add="+")
            for child in widget.winfo_children():
                _attach(child)

        _attach(card)

    def _build_ui(self) -> None:
        # Unified macOS Top Header Bar
        topbar = ctk.CTkFrame(
            self,
            height=60,
            corner_radius=0,
            fg_color=self.palette["bg_topbar"],
        )
        topbar.pack(fill="x")
        topbar.pack_propagate(False)

        brand_wrap = ctk.CTkFrame(topbar, fg_color="transparent")
        brand_wrap.pack(side="left", padx=18)

        if self._logo_image is not None:
            ctk.CTkLabel(brand_wrap, text="", image=self._logo_image).pack(side="left", padx=(0, 11))

        title_stack = ctk.CTkFrame(brand_wrap, fg_color="transparent")
        title_stack.pack(side="left")

        ctk.CTkLabel(
            title_stack,
            text="LEHA Multi Manager",
            font=("Segoe UI", 14, "bold"),
            text_color=self.palette["fg_main"],
        ).pack(anchor="w")

        ctk.CTkLabel(
            title_stack,
            text="Isolated Multi-Instance Studio",
            font=("Segoe UI", 10),
            text_color=self.palette["cobalt_tint_fg"],
        ).pack(anchor="w")

        # Right Controls: Animated macOS Theme Toggle | Rebuild Shortcuts | Profile Count Pill
        toggle_wrap = ctk.CTkFrame(topbar, fg_color="transparent")
        toggle_wrap.pack(side="right", padx=(8, 18))
        self.theme_toggle = AnimatedMacThemeToggle(toggle_wrap, command=self._on_theme_changed, is_dark=self.is_dark)
        self.theme_toggle.pack()

        ctk.CTkButton(
            topbar,
            text="Rebuild Shortcuts",
            width=120,
            height=30,
            corner_radius=9,
            font=("Segoe UI", 11, "bold"),
            fg_color=self.palette["bg_subtle"],
            text_color=self.palette["fg_main"],
            hover_color=self.palette["bg_hover"],
            border_width=1,
            border_color=self.palette["border"],
            command=self._recreate_all_shortcuts,
        ).pack(side="right", padx=6)

        count_pill = ctk.CTkFrame(
            topbar,
            fg_color=self.palette["bg_subtle"],
            border_width=1,
            border_color=self.palette["border"],
            corner_radius=999,
        )
        count_pill.pack(side="right", padx=6)
        self.lbl_count = ctk.CTkLabel(
            count_pill,
            text="0 profiles",
            font=("Segoe UI", 10, "bold"),
            text_color=self.palette["fg_muted"],
        )
        self.lbl_count.pack(padx=11, pady=4)

        # Crisp 1px hairline separator below topbar
        ctk.CTkFrame(self, height=1, corner_radius=0, fg_color=self.palette["border"]).pack(fill="x")

        # Section 1: Target App & Quick Create Card
        form_card = ctk.CTkFrame(
            self,
            fg_color=self.palette["bg_surface"],
            corner_radius=14,
            border_width=1,
            border_color=self.palette["border"],
        )
        form_card.pack(fill="x", padx=18, pady=(16, 10))

        # Row 1: Target App (Defaults to Zalo PC)
        r1 = ctk.CTkFrame(form_card, fg_color="transparent")
        r1.pack(fill="x", padx=16, pady=(14, 8))

        ctk.CTkLabel(
            r1,
            text="Target App",
            font=("Segoe UI", 11, "bold"),
            text_color=self.palette["fg_muted"],
        ).pack(side="left")

        self.ent_app = ctk.CTkEntry(
            r1,
            height=34,
            corner_radius=10,
            border_width=1,
            font=("Segoe UI", 11),
            fg_color=self.palette["bg_subtle"],
            text_color=self.palette["fg_main"],
            border_color=self.palette["border"],
        )
        self.ent_app.insert(0, self.config_data.get("base_app", ""))
        self.ent_app.bind("<KeyRelease>", lambda _e: self._refresh_app_status())
        self.ent_app.pack(side="left", fill="x", expand=True, padx=(10, 8))

        # Live pulsing status indicator
        status_wrap = ctk.CTkFrame(r1, fg_color="transparent")
        status_wrap.pack(side="left", padx=(0, 8))

        self.app_status_dot = PulsingStatusDot(status_wrap, self._c("ok"), self._c("bg_surface"), size=14)
        self.app_status_dot.pack(side="left", padx=(0, 4))
        self._pulse_dots.append(self.app_status_dot)

        self.lbl_app_status = ctk.CTkLabel(
            status_wrap,
            text="Ready",
            font=("Segoe UI", 10, "bold"),
            text_color=self.palette["ok"],
        )
        self.lbl_app_status.pack(side="left")

        ctk.CTkButton(
            r1,
            text="Browse",
            width=72,
            height=34,
            corner_radius=10,
            font=("Segoe UI", 11, "bold"),
            fg_color=self.palette["bg_subtle"],
            text_color=self.palette["fg_main"],
            hover_color=self.palette["bg_hover"],
            border_width=1,
            border_color=self.palette["border"],
            command=self._browse_base_app,
        ).pack(side="right")

        ctk.CTkButton(
            r1,
            text="Zalo",
            width=58,
            height=34,
            corner_radius=10,
            font=("Segoe UI", 11, "bold"),
            fg_color=self.palette["cobalt_tint_bg"],
            text_color=self.palette["cobalt_tint_fg"],
            hover_color=self.palette["cobalt_tint_hover"],
            border_width=1,
            border_color=self.palette["cobalt_tint_border"],
            command=self._auto_detect_zalo,
        ).pack(side="right", padx=(0, 6))

        # Row 2: Create Isolated Profile Controls
        r2 = ctk.CTkFrame(form_card, fg_color="transparent")
        r2.pack(fill="x", padx=16, pady=(2, 14))

        self.ent_name = ctk.CTkEntry(
            r2,
            width=192,
            height=34,
            corner_radius=10,
            border_width=1,
            font=("Segoe UI", 11),
            placeholder_text="Profile name (e.g. Zalo Work)...",
            fg_color=self.palette["bg_subtle"],
            text_color=self.palette["fg_main"],
            border_color=self.palette["border"],
        )
        self.ent_name.pack(side="left", padx=(0, 6))

        self.btn_icon = ctk.CTkButton(
            r2,
            text="Icon",
            width=70,
            height=34,
            corner_radius=10,
            font=("Segoe UI", 11, "bold"),
            fg_color=self.palette["bg_subtle"],
            text_color=self.palette["fg_main"],
            hover_color=self.palette["bg_hover"],
            border_width=1,
            border_color=self.palette["border"],
            command=self._pick_custom_icon,
        )
        self.btn_icon.pack(side="left", padx=3)

        self.ent_proxy = ctk.CTkEntry(
            r2,
            width=154,
            height=34,
            corner_radius=10,
            border_width=1,
            font=("Segoe UI", 11),
            placeholder_text="Proxy (optional)",
            fg_color=self.palette["bg_subtle"],
            text_color=self.palette["fg_main"],
            border_color=self.palette["border"],
        )
        self.ent_proxy.pack(side="left", padx=3)

        self.btn_proxy = ctk.CTkButton(
            r2,
            text="Auto Proxy",
            width=88,
            height=34,
            corner_radius=10,
            font=("Segoe UI", 11, "bold"),
            fg_color=self.palette["bg_subtle"],
            text_color=self.palette["fg_main"],
            hover_color=self.palette["bg_hover"],
            border_width=1,
            border_color=self.palette["border"],
            command=self._auto_fill_proxy,
        )
        self.btn_proxy.pack(side="left", padx=3)

        self.var_hwid = tk.BooleanVar(value=True)
        ctk.CTkCheckBox(
            r2,
            text="HWID",
            width=56,
            checkbox_width=18,
            checkbox_height=18,
            border_width=1,
            corner_radius=6,
            variable=self.var_hwid,
            fg_color=self.palette["cobalt_bg"],
            hover_color=self.palette["cobalt_hover"],
            checkmark_color="#FFFFFF",
            font=("Segoe UI", 11, "bold"),
            text_color=self.palette["fg_main"],
        ).pack(side="left", padx=8)

        ctk.CTkButton(
            r2,
            text="+ New Profile",
            width=116,
            height=34,
            corner_radius=10,
            fg_color=self.palette["cobalt_bg"],
            hover_color=self.palette["cobalt_hover"],
            font=("Segoe UI", 11, "bold"),
            text_color=self.palette["cobalt_fg"],
            command=self._create_instance,
        ).pack(side="right")

        # Section 2: Managed Profiles Container
        self.list_frame = ctk.CTkScrollableFrame(
            self,
            fg_color=self.palette["bg_surface"],
            corner_radius=14,
            border_width=1,
            border_color=self.palette["border"],
        )
        self.list_frame.pack(fill="both", expand=True, padx=18, pady=(2, 10))

        # Minimal macOS Footer
        footer = ctk.CTkFrame(self, fg_color="transparent", height=22)
        footer.pack(fill="x", padx=20, pady=(0, 10))
        ctk.CTkLabel(
            footer,
            text=f"v{__version__}  •  by LEHA  •  Copyright © 2026 Le Ha",
            font=("Segoe UI", 9),
            text_color=self.palette["fg_muted"],
        ).pack(side="right")

    def _refresh_app_status(self) -> None:
        app_path = self.ent_app.get().strip()
        ready = bool(app_path and os.path.isfile(app_path))
        if ready:
            self.lbl_app_status.configure(text="Ready", text_color=self.palette["ok"])
            self.app_status_dot.set_style(self._c("ok"), self._c("bg_surface"), pulse_active=True)
        else:
            self.lbl_app_status.configure(text="Not found", text_color=self.palette["warn"])
            self.app_status_dot.set_style(self._c("warn"), self._c("bg_surface"), pulse_active=False)

    def _auto_detect_zalo(self) -> None:
        detected = detect_default_zalo(fallback_to_standard=False)
        target = detected or detect_default_zalo(fallback_to_standard=True)
        self.ent_app.delete(0, "end")
        self.ent_app.insert(0, target)
        self.config_data["base_app"] = target
        for item in self.config_data.get("instances", []):
            item["app_path"] = target
        save_config(self.cfg_file, self.config_data)
        self._refresh_app_status()
        if detected:
            self.toast.show("Zalo PC detected and linked automatically", tone="ok", is_dark=self.is_dark)
        else:
            self.toast.show("Default Zalo path restored — install Zalo or click Browse", tone="warn", is_dark=self.is_dark)

    def _browse_base_app(self) -> None:
        selected = filedialog.askopenfilename(filetypes=[("Executable", "*.exe")])
        if selected:
            self.ent_app.delete(0, "end")
            self.ent_app.insert(0, selected)
            self.config_data["base_app"] = selected
            for item in self.config_data.get("instances", []):
                item["app_path"] = selected
            save_config(self.cfg_file, self.config_data)
            self._refresh_app_status()
            self.toast.show(f"Target app set to {os.path.basename(selected)}", tone="info", is_dark=self.is_dark)

    def _pick_custom_icon(self) -> None:
        selected = filedialog.askopenfilename(filetypes=[("Icon / Image", "*.ico;*.png;*.jpg;*.jpeg;*.webp")])
        if selected:
            self.selected_icon_path = selected
            self.btn_icon.configure(
                text="Icon ✓",
                fg_color=self.palette["cobalt_tint_bg"],
                text_color=self.palette["cobalt_tint_fg"],
                border_color=self.palette["cobalt_tint_border"],
            )

    def _animate_proxy_scan_button(self) -> None:
        if not self._proxy_scan_active:
            return
        dots = "." * ((self._proxy_scan_step % 3) + 1)
        self._proxy_scan_step += 1
        self.btn_proxy.configure(text=f"Scanning{dots}")
        self.after(320, self._animate_proxy_scan_button)

    def _auto_fill_proxy(self) -> None:
        self._proxy_scan_active = True
        self._proxy_scan_step = 0
        self.btn_proxy.configure(state="disabled")
        self._animate_proxy_scan_button()

        def _worker():
            proxy_str = fetch_verified_socks5_proxy()
            self.after(0, lambda: self._apply_fetched_proxy(proxy_str))

        threading.Thread(target=_worker, daemon=True).start()

    def _apply_fetched_proxy(self, proxy_str: str) -> None:
        self._proxy_scan_active = False
        self.btn_proxy.configure(text="Auto Proxy", state="normal")
        if proxy_str:
            self.ent_proxy.delete(0, "end")
            self.ent_proxy.insert(0, proxy_str)
            self.toast.show(f"Live proxy found: {proxy_str}", tone="ok", is_dark=self.is_dark)
        else:
            self.toast.show("No fast SOCKS5 proxy responded right now — try again", tone="warn", is_dark=self.is_dark)

    def _create_instance(self) -> None:
        app_path = self.ent_app.get().strip()
        if not app_path or not os.path.isfile(app_path):
            messagebox.showerror("Target Executable Not Found", "Please install Zalo PC or click Browse to select a valid .exe file.")
            return

        is_valid_proxy, normalized_proxy = normalize_and_validate_proxy(self.ent_proxy.get())
        if not is_valid_proxy:
            messagebox.showerror(
                "Invalid Proxy Format",
                "Use host:port, http://host:port, https://host:port, or socks5://host:port.",
            )
            return

        self.config_data["base_app"] = app_path
        idx = len(self.config_data["instances"]) + 1
        raw_name = self.ent_name.get().strip() or f"Zalo Profile {idx}"

        create_instance_record(
            config_data=self.config_data,
            profiles_dir=self.profiles_dir,
            icons_dir=self.icons_dir,
            raw_name=raw_name,
            app_path=app_path,
            icon_src_path=self.selected_icon_path,
            proxy_val=normalized_proxy,
            spoof_hwid=self.var_hwid.get(),
        )
        save_config(self.cfg_file, self.config_data)

        self.ent_name.delete(0, "end")
        self.ent_proxy.delete(0, "end")
        self.selected_icon_path = ""
        self.btn_icon.configure(
            text="Icon",
            fg_color=self.palette["bg_subtle"],
            text_color=self.palette["fg_main"],
            border_color=self.palette["border"],
        )
        self._render_instances()
        self.toast.show(f"Created profile '{raw_name}' with Desktop shortcut", tone="ok", is_dark=self.is_dark)

    def _recreate_all_shortcuts(self) -> None:
        if sys.platform != "win32":
            self.toast.show("Desktop shortcuts are supported on Windows only", tone="warn", is_dark=self.is_dark)
            return
        count = 0
        for item in self.config_data.get("instances", []):
            if create_desktop_shortcut(item):
                count += 1
        self.toast.show(f"Rebuilt {count} Desktop shortcut(s)", tone="ok", is_dark=self.is_dark)

    def _change_existing_icon(self, instance_id: str) -> None:
        selected = filedialog.askopenfilename(filetypes=[("Icon / Image", "*.ico;*.png;*.jpg;*.jpeg;*.webp")])
        if not selected:
            return
        for item in self.config_data["instances"]:
            if item["id"] == instance_id:
                new_ico = convert_to_ico(selected, self.icons_dir, item["folder_name"])
                if new_ico:
                    item["icon_path"] = new_ico
                    create_desktop_shortcut(item)
                    save_config(self.cfg_file, self.config_data)
                    self._render_instances()
                    self.toast.show(f"Updated custom icon for '{item['name']}'", tone="ok", is_dark=self.is_dark)
                break

    def _edit_existing_proxy(self, instance_id: str) -> None:
        target = next((x for x in self.config_data["instances"] if x["id"] == instance_id), None)
        if not target:
            return
        dialog = ctk.CTkInputDialog(
            text=f"Enter proxy for [{target['name']}] (e.g. socks5://1.2.3.4:1080 or http://host:port).\nLeave blank to remove proxy:",
            title="Edit Proxy",
        )
        new_val = dialog.get_input()
        if new_val is not None:
            is_valid, normalized = normalize_and_validate_proxy(new_val)
            if not is_valid:
                messagebox.showerror(
                    "Invalid Proxy Format",
                    "Use host:port, http://host:port, https://host:port, or socks5://host:port.",
                )
                return
            target["proxy"] = normalized
            save_config(self.cfg_file, self.config_data)
            self._render_instances()
            msg = f"Proxy updated for '{target['name']}'" if normalized else f"Proxy cleared for '{target['name']}'"
            self.toast.show(msg, tone="info", is_dark=self.is_dark)

    def launch_instance(self, instance_id: str) -> None:
        item = next((x for x in self.config_data["instances"] if x["id"] == instance_id), None)
        if not item:
            return
        try:
            args, env, cwd = build_launch_spec(item, self.profiles_dir, self.config_data.get("base_app", ""))
            proc = subprocess.Popen(args, env=env, cwd=cwd)
        except FileNotFoundError:
            messagebox.showerror("Executable Not Found", "Target .exe was not found. Click Zalo or Browse to update it.")
            return
        except Exception as exc:
            messagebox.showerror("Launch Error", f"Failed to launch [{item['name']}]:\n{exc}")
            return

        item["pid"] = proc.pid
        self.active_processes[instance_id] = proc
        save_config(self.cfg_file, self.config_data)
        self._render_instances()
        self.toast.show(f"Launched '{item['name']}'", tone="info", is_dark=self.is_dark)

        threading.Thread(
            target=apply_runtime_branding,
            args=(proc.pid, item["name"], item.get("icon_path", "")),
            daemon=True,
        ).start()
        threading.Thread(target=self._wait_process_exit, args=(instance_id, proc), daemon=True).start()

    def stop_instance(self, instance_id: str) -> None:
        proc = self.active_processes.get(instance_id)
        item = next((x for x in self.config_data["instances"] if x["id"] == instance_id), None)
        if proc is None or proc.poll() is not None:
            self.active_processes.pop(instance_id, None)
            self._render_instances()
            return
        try:
            terminate_process_tree(proc.pid)
            name = item["name"] if item else instance_id
            self.toast.show(f"Stopped '{name}'", tone="warn", is_dark=self.is_dark)
        except Exception as exc:
            name = item["name"] if item else instance_id
            messagebox.showerror("Stop Error", f"Failed to stop [{name}]:\n{exc}")

    def _wait_process_exit(self, instance_id: str, proc: subprocess.Popen) -> None:
        proc.wait()
        self.active_processes.pop(instance_id, None)
        for item in self.config_data.get("instances", []):
            if item["id"] == instance_id:
                item["pid"] = None
                break
        save_config(self.cfg_file, self.config_data)
        self.after(0, self._render_instances)

    def _render_instances(self) -> None:
        for widget in self.list_frame.winfo_children():
            widget.destroy()

        instances = self.config_data.get("instances", [])
        count = len(instances)
        self.lbl_count.configure(text=f"{count} profile" if count == 1 else f"{count} profiles")

        if not instances:
            empty_box = ctk.CTkFrame(self.list_frame, fg_color="transparent")
            empty_box.pack(expand=True, pady=68)
            ctk.CTkLabel(
                empty_box,
                text="No profiles yet",
                font=("Segoe UI", 14, "bold"),
                text_color=self.palette["fg_main"],
            ).pack()
            ctk.CTkLabel(
                empty_box,
                text="Enter a name above and click '+ New Profile' to create an isolated Zalo instance.",
                font=("Segoe UI", 11),
                text_color=self.palette["fg_muted"],
            ).pack(pady=(5, 0))
            return

        for item in instances:
            is_running = item["id"] in self.active_processes and self.active_processes[item["id"]].poll() is None

            card = ctk.CTkFrame(
                self.list_frame,
                fg_color=self.palette["bg_card"],
                border_width=1,
                border_color=self.palette["border_active"] if is_running else self.palette["border"],
                corner_radius=13,
            )
            card.pack(fill="x", pady=5, padx=6)

            left_box = ctk.CTkFrame(card, fg_color="transparent")
            left_box.pack(side="left", padx=14, pady=10)

            title_row = ctk.CTkFrame(left_box, fg_color="transparent")
            title_row.pack(anchor="w")

            dot = PulsingStatusDot(
                title_row,
                color_hex=self._c("ok") if is_running else self._c("fg_muted"),
                host_bg=self._c("bg_card"),
                size=12,
            )
            dot.set_style(
                self._c("ok") if is_running else self._c("fg_muted"),
                self._c("bg_card"),
                pulse_active=is_running,
            )
            dot.pack(side="left", padx=(0, 6))
            if is_running:
                self._pulse_dots.append(dot)

            ctk.CTkLabel(
                title_row,
                text=item["name"],
                font=("Segoe UI", 12, "bold"),
                text_color=self.palette["fg_main"],
            ).pack(side="left")

            meta_parts = ["Running" if is_running else "Stopped"]
            meta_parts.append(item["proxy"] if item.get("proxy") else "Direct IP")
            if item.get("icon_path"):
                meta_parts.append("Custom Icon")
            if item.get("spoof_hwid"):
                meta_parts.append("Virtual HWID")

            ctk.CTkLabel(
                left_box,
                text="  •  ".join(meta_parts),
                font=("Segoe UI", 10, "bold" if is_running else "normal"),
                text_color=self.palette["ok"] if is_running else self.palette["fg_muted"],
            ).pack(anchor="w", pady=(3, 0), padx=(18, 0))

            right_box = ctk.CTkFrame(card, fg_color="transparent")
            right_box.pack(side="right", padx=12)

            ctk.CTkButton(
                right_box,
                text="Delete",
                width=58,
                height=30,
                corner_radius=9,
                font=("Segoe UI", 10, "bold"),
                fg_color=self.palette["danger_bg"],
                text_color=self.palette["danger_fg"],
                hover_color=self.palette["danger_hover"],
                border_width=1,
                border_color=self.palette["danger_border"],
                command=lambda target_id=item["id"]: self._delete_instance(target_id),
            ).pack(side="right", padx=(5, 0))

            ctk.CTkButton(
                right_box,
                text="Proxy",
                width=58,
                height=30,
                corner_radius=9,
                font=("Segoe UI", 10, "bold"),
                fg_color=self.palette["bg_subtle"],
                text_color=self.palette["fg_main"],
                hover_color=self.palette["bg_hover"],
                border_width=1,
                border_color=self.palette["border"],
                command=lambda target_id=item["id"]: self._edit_existing_proxy(target_id),
            ).pack(side="right", padx=3)

            ctk.CTkButton(
                right_box,
                text="Icon",
                width=56,
                height=30,
                corner_radius=9,
                font=("Segoe UI", 10, "bold"),
                fg_color=self.palette["bg_subtle"],
                text_color=self.palette["fg_main"],
                hover_color=self.palette["bg_hover"],
                border_width=1,
                border_color=self.palette["border"],
                command=lambda target_id=item["id"]: self._change_existing_icon(target_id),
            ).pack(side="right", padx=3)

            if is_running:
                ctk.CTkButton(
                    right_box,
                    text="■ Stop",
                    width=84,
                    height=30,
                    corner_radius=9,
                    font=("Segoe UI", 10, "bold"),
                    fg_color=self.palette["danger_bg"],
                    hover_color=self.palette["danger_hover"],
                    text_color=self.palette["danger_fg"],
                    border_width=1,
                    border_color=self.palette["danger_border"],
                    command=lambda target_id=item["id"]: self.stop_instance(target_id),
                ).pack(side="right", padx=(0, 4))
            else:
                ctk.CTkButton(
                    right_box,
                    text="▶ Launch",
                    width=84,
                    height=30,
                    corner_radius=9,
                    font=("Segoe UI", 10, "bold"),
                    fg_color=self.palette["cobalt_bg"],
                    hover_color=self.palette["cobalt_hover"],
                    text_color=self.palette["cobalt_fg"],
                    command=lambda target_id=item["id"]: self.launch_instance(target_id),
                ).pack(side="right", padx=(0, 4))

            self._bind_card_hover(card, is_running)

    def _delete_instance(self, instance_id: str) -> None:
        target = next((x for x in self.config_data["instances"] if x["id"] == instance_id), None)
        if not target:
            return
        if not messagebox.askyesno(
            "Confirm Deletion",
            f"Delete profile [{target['name']}] and all of its isolated profile data?",
        ):
            return

        active_proc = self.active_processes.pop(instance_id, None)
        delete_instance_record(self.config_data, self.profiles_dir, self.icons_dir, instance_id, active_proc)
        save_config(self.cfg_file, self.config_data)
        self._render_instances()
        self.toast.show(f"Deleted profile '{target['name']}'", tone="warn", is_dark=self.is_dark)
