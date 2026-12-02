from __future__ import annotations

import argparse
import queue
import re
import sys
import threading
import traceback
import tkinter as tk
import tkinter.font as tkfont
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Callable

from .matchmaking import (
    DEFAULT_MOD_FOLDER,
    detect_mod_folder,
    fix_matchmaking,
    inspect_matchmaking_state,
    is_dota_running,
    restore_vanilla_matchmaking,
)
from .paths import find_dota2_dir, is_dota_directory
from .updater import UpdateResult, update_mod_vpk
from .vpk import VPKError, resolve_vpk_directory_path


# -----------------------------------------------------------------------------
# DARK THEME PALETTE
# -----------------------------------------------------------------------------
BG = "#0F111A"
SURFACE = "#161926"
SURFACE_CARD = "#1A1D2E"
FIELD_BG = "#10121D"
CONSOLE_BG = "#0B0C14"

BORDER = "#2A2E45"
BORDER_FOCUS = "#5B6AD0"

TEXT = "#F1F5F9"
TEXT_MUTED = "#94A3B8"
TEXT_DISABLED = "#64748B"

ACCENT = "#E11D48"
ACCENT_HOVER = "#F43F5E"
ACCENT_DISABLED = "#281D2B"

BLUE = "#2563EB"
BLUE_HOVER = "#3B82F6"

SECONDARY_BG = "#22273D"
SECONDARY_HOVER = "#2E3552"

SUCCESS = "#10B981"
SUCCESS_BG = "#064E3B"

WARNING = "#F59E0B"
WARNING_BG = "#451A03"

ERROR = "#EF4444"
ERROR_BG = "#451212"

WORKING = "#38BDF8"
WORKING_BG = "#0F2942"

PROGRESS_BG = "#0B0C14"


def _pick_font(root: tk.Tk, candidates: tuple[str, ...], fallback: str) -> str:
    """Return the first installed font family from candidates."""
    try:
        available = {name.lower(): name for name in tkfont.families(root)}
    except tk.TclError:
        return fallback

    for candidate in candidates:
        match = available.get(candidate.lower())
        if match:
            return match
    return fallback


def _bind_hover(
    widget: tk.Widget,
    *,
    normal_bg: str,
    hover_bg: str,
    is_enabled: Callable[[], bool] | None = None,
) -> None:
    def on_enter(_event: tk.Event[tk.Misc]) -> None:
        if is_enabled is None or is_enabled():
            widget.configure(bg=hover_bg)

    def on_leave(_event: tk.Event[tk.Misc]) -> None:
        if is_enabled is None or is_enabled():
            widget.configure(bg=normal_bg)

    widget.bind("<Enter>", on_enter)
    widget.bind("<Leave>", on_leave)


def _create_button(
    parent: tk.Widget,
    *,
    ui_font: str,
    text: str,
    command: Callable[[], None],
    bg: str,
    hover_bg: str,
    fg: str = TEXT,
    padx: int = 14,
    pady: int = 7,
    font_size: int = 9,
    bold: bool = True,
    width: int | None = None,
    hover_guard: Callable[[], bool] | None = None,
) -> tk.Button:
    weight = "bold" if bold else "normal"
    kwargs: dict[str, object] = {
        "text": text,
        "command": command,
        "bg": bg,
        "fg": fg,
        "activebackground": hover_bg,
        "activeforeground": fg,
        "disabledforeground": TEXT_DISABLED,
        "relief": "flat",
        "bd": 0,
        "highlightthickness": 0,
        "padx": padx,
        "pady": pady,
        "cursor": "hand2",
        "font": (ui_font, font_size, weight),
    }
    if width is not None:
        kwargs["width"] = width

    button = tk.Button(parent, **kwargs)
    _bind_hover(button, normal_bg=bg, hover_bg=hover_bg, is_enabled=hover_guard)
    return button


def _pick_app_fonts(root: tk.Tk) -> tuple[str, str]:
    ui_font = _pick_font(
        root,
        ("Segoe UI", "Ubuntu", "Inter", "Noto Sans", "DejaVu Sans"),
        "TkDefaultFont",
    )
    mono_font = _pick_font(
        root,
        ("Consolas", "Ubuntu Mono", "JetBrains Mono", "DejaVu Sans Mono"),
        "TkFixedFont",
    )
    return ui_font, mono_font


def _apply_notice_style(
    notice: tk.Frame,
    icon_label: tk.Label,
    status_label: tk.Label,
    message: str,
    kind: str,
) -> None:
    colors = {
        "ready": (SUCCESS_BG, SUCCESS, "✓"),
        "warning": (WARNING_BG, WARNING, "!"),
        "error": (ERROR_BG, ERROR, "×"),
        "working": (WORKING_BG, WORKING, "↻"),
    }
    background, foreground, icon = colors[kind]
    notice.configure(bg=background)
    icon_label.configure(text=icon, bg=background, fg=foreground)
    status_label.configure(text=message, bg=background, fg=foreground)


class App:
    """Desktop UI for the Dota 2 VPK update workflow."""

    def __init__(self, root: tk.Tk):
        self.root = root
        self.events: queue.Queue[tuple[str, object]] = queue.Queue()

        self.dota_dir = tk.StringVar()
        self.mod_vpk = tk.StringVar()
        self.backup = tk.BooleanVar(value=True)
        self.install_mod = tk.BooleanVar(value=True)
        self.repair_matchmaking = tk.BooleanVar(value=False)

        self.is_working = False
        self._update_enabled = False

        self.ui_font = _pick_font(
            root,
            ("Segoe UI", "Ubuntu", "Inter", "Noto Sans", "DejaVu Sans"),
            "TkDefaultFont",
        )
        self.mono_font = _pick_font(
            root,
            ("Consolas", "Ubuntu Mono", "JetBrains Mono", "DejaVu Sans Mono"),
            "TkFixedFont",
        )

        root.title("Dota 2 Mod Updater")
        root.geometry("640x520")
        root.minsize(640, 520)
        root.maxsize(640, 520)
        root.resizable(False, False)
        root.configure(bg=BG)

        self._configure_styles()
        self._build()
        self._bind_traces()
        self._auto_detect()
        self._refresh_selection_state()

        root.after(100, self._drain_events)

    # ------------------------------------------------------------------
    # Styling & Helpers
    # ------------------------------------------------------------------
    def _configure_styles(self) -> None:
        style = ttk.Style(self.root)
        style.theme_use("clam")

        style.configure(
            "Modern.Horizontal.TProgressbar",
            troughcolor=PROGRESS_BG,
            background=ACCENT,
            bordercolor=BORDER,
            lightcolor=ACCENT,
            darkcolor=ACCENT,
            thickness=8,
        )

        style.configure(
            "Dark.Vertical.TScrollbar",
            gripcount=0,
            background=BORDER,
            darkcolor=BORDER,
            lightcolor=BORDER,
            troughcolor=CONSOLE_BG,
            bordercolor=CONSOLE_BG,
            arrowcolor=TEXT_MUTED,
            arrowsize=12,
        )
        style.map(
            "Dark.Vertical.TScrollbar",
            background=[("active", BORDER_FOCUS), ("pressed", BORDER_FOCUS)],
            arrowcolor=[("active", TEXT)],
        )

    def _make_button(
        self,
        parent: tk.Widget,
        *,
        text: str,
        command: Callable[[], None],
        bg: str,
        hover_bg: str,
        fg: str = TEXT,
        padx: int = 14,
        pady: int = 7,
        font_size: int = 9,
        bold: bool = True,
        width: int | None = None,
        hover_guard: Callable[[], bool] | None = None,
    ) -> tk.Button:
        weight = "bold" if bold else "normal"
        kwargs: dict[str, object] = {
            "text": text,
            "command": command,
            "bg": bg,
            "fg": fg,
            "activebackground": hover_bg,
            "activeforeground": fg,
            "disabledforeground": TEXT_DISABLED,
            "relief": "flat",
            "bd": 0,
            "highlightthickness": 0,
            "padx": padx,
            "pady": pady,
            "cursor": "hand2",
            "font": (self.ui_font, font_size, weight),
        }
        if width is not None:
            kwargs["width"] = width

        button = tk.Button(parent, **kwargs)
        _bind_hover(button, normal_bg=bg, hover_bg=hover_bg, is_enabled=hover_guard)
        return button

    def _bind_traces(self) -> None:
        self.dota_dir.trace_add("write", lambda *_: self._refresh_selection_state())
        self.mod_vpk.trace_add("write", lambda *_: self._refresh_selection_state())

    # ------------------------------------------------------------------
    # Layout Construction
    # ------------------------------------------------------------------
    def _build(self) -> None:
        container = tk.Frame(self.root, bg=BG, padx=14, pady=12)
        container.pack(fill="both", expand=True)

        self._build_header(container)
        self._build_source_card(container)
        self._build_action_area(container)
        self._build_console(container)

    def _build_header(self, parent: tk.Widget) -> None:
        header = tk.Frame(parent, bg=BG)
        header.pack(fill="x", pady=(0, 10))

        title_area = tk.Frame(header, bg=BG)
        title_area.pack(side="left")

        tk.Label(
            title_area,
            text="Dota 2 Mod Updater",
            bg=BG,
            fg=TEXT,
            font=(self.ui_font, 13, "bold"),
        ).pack(anchor="w")

        tk.Label(
            title_area,
            text="Update custom VPK mods to match your Dota 2 files.",
            bg=BG,
            fg=TEXT_MUTED,
            font=(self.ui_font, 8),
        ).pack(anchor="w")

        tk.Label(
            header,
            text="LOCAL",
            bg=SUCCESS_BG,
            fg=SUCCESS,
            padx=7,
            pady=2,
            font=(self.ui_font, 7, "bold"),
        ).pack(side="right", anchor="n", pady=(2, 0))

    def _build_source_card(self, parent: tk.Widget) -> None:
        card = tk.Frame(
            parent,
            bg=SURFACE_CARD,
            padx=12,
            pady=10,
            highlightbackground=BORDER,
            highlightthickness=1,
        )
        card.pack(fill="x")

        self.dota_entry = self._path_row(
            card,
            label="Dota 2 Folder",
            variable=self.dota_dir,
            command=self._browse_dota,
            extra_button=("Detect", self._redetect_dota),
        )

        self.mod_entry = self._path_row(
            card,
            label="Mod VPK File",
            variable=self.mod_vpk,
            command=self._browse_vpk,
            top_pad=8,
        )

    def _path_row(
        self,
        parent: tk.Widget,
        *,
        label: str,
        variable: tk.StringVar,
        command: Callable[[], None],
        top_pad: int = 0,
        extra_button: tuple[str, Callable[[], None]] | None = None,
    ) -> tk.Entry:
        wrapper = tk.Frame(parent, bg=SURFACE_CARD)
        wrapper.pack(fill="x", pady=(top_pad, 0))

        tk.Label(
            wrapper,
            text=label,
            bg=SURFACE_CARD,
            fg=TEXT_MUTED,
            font=(self.ui_font, 8, "bold"),
        ).pack(anchor="w", pady=(0, 3))

        row = tk.Frame(wrapper, bg=SURFACE_CARD)
        row.pack(fill="x")

        field_shell = tk.Frame(
            row,
            bg=FIELD_BG,
            highlightbackground=BORDER,
            highlightthickness=1,
        )
        field_shell.pack(side="left", fill="x", expand=True)

        entry = tk.Entry(
            field_shell,
            textvariable=variable,
            bg=FIELD_BG,
            fg=TEXT,
            insertbackground=TEXT,
            disabledbackground=FIELD_BG,
            disabledforeground=TEXT_MUTED,
            selectbackground=BLUE,
            selectforeground=TEXT,
            relief="flat",
            bd=0,
            highlightthickness=0,
            font=(self.mono_font, 8),
        )
        entry.pack(fill="x", padx=8, pady=6)

        if extra_button is not None:
            extra_text, extra_cmd = extra_button
            detect_btn = self._make_button(
                row,
                text=extra_text,
                command=extra_cmd,
                bg=SECONDARY_BG,
                hover_bg=SECONDARY_HOVER,
                padx=10,
                pady=5,
                font_size=8,
            )
            detect_btn.pack(side="left", padx=(6, 0))

        browse_btn = self._make_button(
            row,
            text="Browse",
            command=command,
            bg=BLUE,
            hover_bg=BLUE_HOVER,
            padx=12,
            pady=5,
            font_size=8,
        )
        browse_btn.pack(side="left", padx=(6, 0))

        entry.bind("<FocusIn>", lambda _e: field_shell.configure(highlightbackground=BORDER_FOCUS))
        entry.bind("<FocusOut>", lambda _e: field_shell.configure(highlightbackground=BORDER))

        return entry

    def _build_action_area(self, parent: tk.Widget) -> None:
        section = tk.Frame(parent, bg=BG)
        section.pack(fill="x", pady=(10, 0))
        section.columnconfigure(0, weight=1)
        section.columnconfigure(1, minsize=210)

        left = tk.Frame(
            section,
            bg=SURFACE_CARD,
            padx=12,
            pady=10,
            highlightbackground=BORDER,
            highlightthickness=1,
        )
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 10))

        right = tk.Frame(
            section,
            bg=SURFACE_CARD,
            padx=12,
            pady=10,
            highlightbackground=BORDER,
            highlightthickness=1,
        )
        right.grid(row=0, column=1, sticky="nsew")

        # Status & Progress
        tk.Label(
            left,
            text="Status",
            bg=SURFACE_CARD,
            fg=TEXT,
            font=(self.ui_font, 9, "bold"),
        ).pack(anchor="w")

        self.notice = tk.Frame(
            left,
            bg=WARNING_BG,
            padx=10,
            pady=7,
        )
        self.notice.pack(fill="x", pady=(7, 10))

        self.notice_icon = tk.Label(
            self.notice,
            text="!",
            bg=WARNING_BG,
            fg=WARNING,
            font=(self.ui_font, 9, "bold"),
        )
        self.notice_icon.pack(side="left", padx=(0, 6))

        self.status = tk.Label(
            self.notice,
            text="Checking Dota 2 folder...",
            bg=WARNING_BG,
            fg=WARNING,
            anchor="w",
            justify="left",
            font=(self.ui_font, 8, "bold"),
        )
        self.status.pack(side="left", fill="x", expand=True)

        progress_meta = tk.Frame(left, bg=SURFACE_CARD)
        progress_meta.pack(fill="x", pady=(0, 4))

        tk.Label(
            progress_meta,
            text="Progress",
            bg=SURFACE_CARD,
            fg=TEXT_MUTED,
            font=(self.ui_font, 8, "bold"),
        ).pack(side="left")

        self.progress_text = tk.Label(
            progress_meta,
            text="0 / 5",
            bg=SURFACE_CARD,
            fg=TEXT_MUTED,
            font=(self.mono_font, 8, "bold"),
        )
        self.progress_text.pack(side="right")

        self.progress = ttk.Progressbar(
            left,
            style="Modern.Horizontal.TProgressbar",
            mode="determinate",
            maximum=5,
            value=0,
        )
        self.progress.pack(fill="x")

        # Options & Primary Action
        tk.Label(
            right,
            text="Options",
            bg=SURFACE_CARD,
            fg=TEXT,
            font=(self.ui_font, 9, "bold"),
        ).pack(anchor="w")

        self.backup_check = self._option_check(
            right,
            text="Backup (.bak)",
            variable=self.backup,
        )
        self.backup_check.pack(anchor="w", pady=(6, 1))

        self.install_check = self._option_check(
            right,
            text="Install to Dota 2",
            variable=self.install_mod,
        )
        self.install_check.pack(anchor="w", pady=1)

        self.matchmaking_check = self._option_check(
            right,
            text="Fix matchmaking",
            variable=self.repair_matchmaking,
        )
        self.matchmaking_check.pack(anchor="w", pady=1)

        tk.Frame(right, bg=BORDER, height=1).pack(fill="x", pady=(7, 8))

        self.update_button = self._make_button(
            right,
            text="Update VPK",
            command=self._start_update,
            bg=ACCENT,
            hover_bg=ACCENT_HOVER,
            fg="#FFFFFF",
            padx=12,
            pady=7,
            font_size=9,
            hover_guard=lambda: self._update_enabled,
        )
        self.update_button.pack(fill="x", side="bottom")

    def _option_check(
        self,
        parent: tk.Widget,
        *,
        text: str,
        variable: tk.BooleanVar,
    ) -> tk.Checkbutton:
        return tk.Checkbutton(
            parent,
            text=text,
            variable=variable,
            bg=SURFACE_CARD,
            fg=TEXT,
            activebackground=SURFACE_CARD,
            activeforeground=TEXT,
            selectcolor=FIELD_BG,
            highlightthickness=0,
            bd=0,
            padx=3,
            pady=1,
            cursor="hand2",
            font=(self.ui_font, 8),
        )

    def _build_console(self, parent: tk.Widget) -> None:
        card = tk.Frame(
            parent,
            bg=SURFACE_CARD,
            padx=12,
            pady=10,
            highlightbackground=BORDER,
            highlightthickness=1,
        )
        card.pack(fill="both", expand=True, pady=(10, 0))

        header = tk.Frame(card, bg=SURFACE_CARD)
        header.pack(fill="x", pady=(0, 6))

        tk.Label(
            header,
            text="Log",
            bg=SURFACE_CARD,
            fg=TEXT,
            font=(self.ui_font, 9, "bold"),
        ).pack(side="left")

        self._make_button(
            header,
            text="Clear",
            command=self._clear_log,
            bg=SECONDARY_BG,
            hover_bg=SECONDARY_HOVER,
            fg=TEXT_MUTED,
            padx=8,
            pady=2,
            font_size=8,
            bold=True,
        ).pack(side="right")

        console_shell = tk.Frame(
            card,
            bg=CONSOLE_BG,
            highlightbackground=BORDER,
            highlightthickness=1,
        )
        console_shell.pack(fill="both", expand=True)

        self.log = tk.Text(
            console_shell,
            bg=CONSOLE_BG,
            fg=TEXT_MUTED,
            insertbackground=TEXT,
            selectbackground="#334155",
            relief="flat",
            bd=0,
            highlightthickness=0,
            wrap="word",
            height=6,
            font=(self.mono_font, 8),
            padx=10,
            pady=8,
            state="disabled",
        )

        scrollbar = ttk.Scrollbar(
            console_shell,
            orient="vertical",
            command=self.log.yview,
            style="Dark.Vertical.TScrollbar",
        )

        self.log.configure(yscrollcommand=scrollbar.set)

        scrollbar.pack(side="right", fill="y")
        self.log.pack(side="left", fill="both", expand=True)

        self.log.tag_configure("muted", foreground=TEXT_DISABLED)
        self.log.tag_configure("success", foreground=SUCCESS)
        self.log.tag_configure("error", foreground=ERROR)

        self._append_log("Ready. Waiting for Dota 2 folder and VPK file...", "muted")

    def _set_update_button_state(self, enabled: bool, text: str) -> None:
        self._update_enabled = enabled
        if enabled:
            self.update_button.configure(
                state="normal",
                bg=ACCENT,
                fg="#FFFFFF",
                activebackground=ACCENT_HOVER,
                activeforeground="#FFFFFF",
                cursor="hand2",
                text=text,
            )
        else:
            self.update_button.configure(
                state="disabled",
                bg=ACCENT_DISABLED,
                fg=TEXT_DISABLED,
                activebackground=ACCENT_DISABLED,
                activeforeground=TEXT_DISABLED,
                cursor="arrow",
                text=text,
            )

    # ------------------------------------------------------------------
    # Updater Logic Handlers
    # ------------------------------------------------------------------
    def _auto_detect(self) -> None:
        detected = find_dota2_dir()

        if detected:
            self.dota_dir.set(str(detected))
            self._append_log(f"Detected Dota 2 folder: {detected}", "success")
        else:
            self._append_log("Could not auto-detect Dota 2 folder.", "muted")

    def _redetect_dota(self) -> None:
        if self.is_working:
            return
        detected = find_dota2_dir()
        if detected:
            self.dota_dir.set(str(detected))
            self._append_log(f"Detected Dota 2 folder: {detected}", "success")
        else:
            self._append_log("Could not auto-detect Dota 2 folder.", "error")
            messagebox.showinfo(
                "Not Found",
                "Could not find a Dota 2 folder automatically. Use Browse to select it.",
                parent=self.root,
            )

    def _browse_dota(self) -> None:
        current = Path(self.dota_dir.get().strip()) if self.dota_dir.get().strip() else None
        initial = str(current) if current and current.is_dir() else str(Path.home())

        selected = filedialog.askdirectory(
            title="Select Dota 2 Folder",
            initialdir=initial,
            parent=self.root,
        )

        if not selected:
            return

        if not is_dota_directory(selected):
            messagebox.showerror(
                "Invalid Folder",
                "The selected folder does not contain game/dota/pak01_dir.vpk.",
                parent=self.root,
            )
            return

        self.dota_dir.set(selected)
        self._append_log(f"Selected Dota 2 folder: {selected}", "success")

    def _browse_vpk(self) -> None:
        current_mod = Path(self.mod_vpk.get().strip()) if self.mod_vpk.get().strip() else None
        current_dota = Path(self.dota_dir.get().strip()) if self.dota_dir.get().strip() else None

        if current_mod and current_mod.parent.is_dir():
            initial = str(current_mod.parent)
        elif current_dota and current_dota.is_dir():
            initial = str(current_dota)
        else:
            initial = str(Path.home())

        selected = filedialog.askopenfilename(
            title="Select Mod VPK File",
            initialdir=initial,
            filetypes=(
                ("Valve Package", "*.vpk"),
                ("All Files", "*.*"),
            ),
            parent=self.root,
        )

        if selected:
            try:
                archive_path = resolve_vpk_directory_path(selected)
            except VPKError as exc:
                messagebox.showerror("Invalid VPK File", str(exc), parent=self.root)
                return

            self.mod_vpk.set(str(archive_path))
            if archive_path != Path(selected):
                self._append_log(
                    f"Using directory index archive: {archive_path}",
                    "success",
                )
            else:
                self._append_log(f"Selected mod VPK: {archive_path}", "success")

    def _refresh_selection_state(self) -> None:
        if self.is_working:
            return

        dota_ready = is_dota_directory(self.dota_dir.get().strip())
        mod_text = self.mod_vpk.get().strip()
        mod_ready = bool(mod_text) and Path(mod_text).is_file()

        if dota_ready and mod_ready:
            self._set_update_button_state(True, "Update VPK")
            self._set_notice("Ready to update VPK.", "ready")
        elif dota_ready:
            self._set_update_button_state(False, "Update VPK")
            self._set_notice("Dota 2 found. Select a mod VPK file.", "ready")
        else:
            self._set_update_button_state(False, "Update VPK")
            self._set_notice("Select a valid Dota 2 folder.", "warning")

    def _set_notice(self, message: str, kind: str) -> None:
        colors = {
            "ready": (SUCCESS_BG, SUCCESS, "✓"),
            "warning": (WARNING_BG, WARNING, "!"),
            "error": (ERROR_BG, ERROR, "×"),
            "working": (WORKING_BG, WORKING, "↻"),
        }

        background, foreground, icon = colors[kind]

        self.notice.configure(bg=background)
        self.notice_icon.configure(
            text=icon,
            bg=background,
            fg=foreground,
        )
        self.status.configure(
            text=message,
            bg=background,
            fg=foreground,
        )

    def _append_log(
        self,
        message: str,
        tag: str | None = None,
    ) -> None:
        self.log.configure(state="normal")
        self.log.insert("end", f"> {message}\n", tag or "")
        self.log.configure(state="disabled")
        self.log.see("end")

    def _clear_log(self) -> None:
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")

    def _start_update(self) -> None:
        dota = Path(self.dota_dir.get().strip())
        mod = Path(self.mod_vpk.get().strip())

        if not is_dota_directory(dota) or not mod.is_file():
            self._refresh_selection_state()
            messagebox.showerror(
                "Missing Files",
                "Select a valid Dota 2 folder and mod VPK file.",
                parent=self.root,
            )
            return

        if self.repair_matchmaking.get() and is_dota_running():
            messagebox.showerror(
                "Close Dota 2",
                "Close Dota 2 before updating the VPK and fixing matchmaking.",
                parent=self.root,
            )
            return

        backup_note = (
            "A .bak backup file will be created."
            if self.backup.get()
            else "No backup file will be created."
        )
        install_note = (
            "The updated archive will be installed to Dota 2."
            if self.install_mod.get()
            else "The updated archive will not be auto-installed."
        )
        matchmaking_note = (
            "Matchmaking files will be repaired after the update."
            if self.repair_matchmaking.get()
            else "Matchmaking files will not be changed."
        )

        if not messagebox.askyesno(
            "Confirm Update",
            f"Rebuild this archive?\n\n"
            f"{mod}\n\n"
            f"{backup_note}\n"
            f"{install_note}\n"
            f"{matchmaking_note}",
            icon="warning",
            parent=self.root,
        ):
            return

        self._clear_log()
        self.is_working = True
        self._set_update_button_state(False, "Updating...")

        total_steps = 9 if self.repair_matchmaking.get() else 5
        self.progress.configure(value=0, maximum=total_steps)
        self.progress_text.configure(text=f"0 / {total_steps}")

        self._set_notice(
            "Updating VPK and matchmaking..."
            if self.repair_matchmaking.get()
            else "Updating VPK... Please wait.",
            "working",
        )

        threading.Thread(
            target=self._worker,
            args=(
                dota,
                mod,
                self.backup.get(),
                self.install_mod.get(),
                self.repair_matchmaking.get(),
            ),
            daemon=True,
        ).start()

    def _worker(
        self,
        dota: Path,
        mod: Path,
        backup: bool,
        install_mod: bool,
        repair_matchmaking: bool,
    ) -> None:
        try:
            result = update_mod_vpk(
                dota,
                mod,
                create_backup=backup,
                install_mod=install_mod,
                log=lambda message: self.events.put(("log", message)),
            )

            if repair_matchmaking:
                fix_matchmaking(
                    dota,
                    mod_folder=DEFAULT_MOD_FOLDER,
                    log=self._log_matchmaking_progress,
                )

            self.events.put(("done", (result, repair_matchmaking)))

        except Exception as exc:
            self.events.put(("error", (exc, traceback.format_exc())))

    def _handle_log(self, message: str) -> None:
        progress = re.match(r"^\[(\d+)/(\d+)\]", message)
        if progress:
            step, total = (int(value) for value in progress.groups())
            if total == 5 and int(self.progress.cget("maximum")) == 9:
                total = 9
            self.progress.configure(value=step, maximum=total)
            self.progress_text.configure(text=f"{step} / {total}")

        self._append_log(
            message,
            "success" if message.startswith("DONE") else None,
        )

    def _log_matchmaking_progress(self, message: str) -> None:
        progress = re.match(r"^\[(\d+)/4\]", message)
        if progress:
            step = int(progress.group(1)) + 5
            message = f"[{step}/9]{message[progress.end():]}"
        self.events.put(("log", message))

    def _finish_update(self, payload: tuple[UpdateResult, bool]) -> None:
        result, matchmaking_fixed = payload
        total_steps = 9 if matchmaking_fixed else 5
        self.is_working = False

        self.progress.configure(value=total_steps, maximum=total_steps)
        self.progress_text.configure(text=f"{total_steps} / {total_steps}")

        self._set_update_button_state(True, "Update Again")

        self._set_notice(
            f"Done · {result.files_written} files updated.",
            "ready",
        )

        details = (
            f"Updated {result.output_path.name}.\n\n"
            f"Patched entries: {result.merge.patched}\n"
            f"Added entries: {result.merge.added}\n"
            f"Files written: {result.files_written}"
        )

        if result.backup_path:
            details += f"\n\nBackup: {result.backup_path.name}"

        if result.install_path:
            details += f"\n\nInstalled to:\n{result.install_path}"

        if matchmaking_fixed:
            details += "\n\nMatchmaking repaired."

        messagebox.showinfo(
            "Update Complete",
            details,
            parent=self.root,
        )

    def _fail_update(
        self,
        exc: Exception,
        trace: str,
    ) -> None:
        self.is_working = False

        self._append_log("ERROR: " + str(exc), "error")
        self._append_log(trace, "error")

        self._set_update_button_state(True, "Retry")
        self._set_notice("Update failed. Check the log.", "error")

        messagebox.showerror(
            "Update Failed",
            str(exc),
            parent=self.root,
        )

    def _drain_events(self) -> None:
        try:
            while True:
                event, payload = self.events.get_nowait()

                if event == "log":
                    self._handle_log(str(payload))

                elif event == "done":
                    self._finish_update(payload)  # type: ignore[arg-type]

                elif event == "error":
                    exc, trace = payload  # type: ignore[misc]
                    self._fail_update(exc, trace)

        except queue.Empty:
            pass

        self.root.after(100, self._drain_events)


def _confirm_close_dota(parent: tk.Tk) -> bool:
    return messagebox.askyesno(
        "Dota 2 Running",
        "Dota 2 must be closed before changing matchmaking files.\n\nClose Dota 2 now?",
        icon="warning",
        parent=parent,
    )


class FixMatchmakingApp:
    """Compact desktop utility for checking, fixing, and restoring Dota 2 matchmaking files."""

    def __init__(self, root: tk.Tk):
        self.root = root
        self.dota_dir = tk.StringVar()
        self.ui_font, self.mono_font = _pick_app_fonts(root)

        root.title("Fix Matchmaking — Dota 2")
        root.geometry("520x350")
        root.minsize(520, 350)
        root.maxsize(520, 350)
        root.resizable(False, False)
        root.configure(bg=BG)

        self._build()
        self.dota_dir.trace_add("write", lambda *_: self._refresh_state())
        self._detect_dota()
        self._refresh_state()

    def _build(self) -> None:
        container = tk.Frame(self.root, bg=BG, padx=14, pady=12)
        container.pack(fill="both", expand=True)

        header = tk.Frame(container, bg=BG)
        header.pack(fill="x", pady=(0, 10))

        title_area = tk.Frame(header, bg=BG)
        title_area.pack(side="left")

        tk.Label(
            title_area,
            text="Fix Matchmaking",
            bg=BG,
            fg=TEXT,
            font=(self.ui_font, 13, "bold"),
        ).pack(anchor="w")

        tk.Label(
            title_area,
            text="Mount mod paths and update Dota 2 signatures safely.",
            bg=BG,
            fg=TEXT_MUTED,
            font=(self.ui_font, 8),
        ).pack(anchor="w")

        tk.Label(
            header,
            text="LOCAL",
            bg=SUCCESS_BG,
            fg=SUCCESS,
            padx=7,
            pady=2,
            font=(self.ui_font, 7, "bold"),
        ).pack(side="right", anchor="n", pady=(2, 0))

        card = tk.Frame(
            container,
            bg=SURFACE_CARD,
            padx=12,
            pady=10,
            highlightbackground=BORDER,
            highlightthickness=1,
        )
        card.pack(fill="x")

        tk.Label(
            card,
            text="Dota 2 Folder",
            bg=SURFACE_CARD,
            fg=TEXT_MUTED,
            font=(self.ui_font, 8, "bold"),
        ).pack(anchor="w", pady=(0, 3))

        row = tk.Frame(card, bg=SURFACE_CARD)
        row.pack(fill="x")

        field_shell = tk.Frame(
            row,
            bg=FIELD_BG,
            highlightbackground=BORDER,
            highlightthickness=1,
        )
        field_shell.pack(side="left", fill="x", expand=True)

        entry = tk.Entry(
            field_shell,
            textvariable=self.dota_dir,
            bg=FIELD_BG,
            fg=TEXT,
            insertbackground=TEXT,
            selectbackground=BLUE,
            selectforeground=TEXT,
            relief="flat",
            bd=0,
            highlightthickness=0,
            font=(self.mono_font, 8),
        )
        entry.pack(fill="x", padx=8, pady=6)
        entry.bind("<FocusIn>", lambda _e: field_shell.configure(highlightbackground=BORDER_FOCUS))
        entry.bind("<FocusOut>", lambda _e: field_shell.configure(highlightbackground=BORDER))

        _create_button(
            row,
            ui_font=self.ui_font,
            text="Detect",
            command=self._detect_dota,
            bg=SECONDARY_BG,
            hover_bg=SECONDARY_HOVER,
            padx=10,
            pady=5,
            font_size=8,
        ).pack(side="left", padx=(6, 0))

        _create_button(
            row,
            ui_font=self.ui_font,
            text="Browse",
            command=self._browse_dota,
            bg=BLUE,
            hover_bg=BLUE_HOVER,
            padx=12,
            pady=5,
            font_size=8,
        ).pack(side="left", padx=(6, 0))

        status_card = tk.Frame(
            container,
            bg=SURFACE_CARD,
            padx=12,
            pady=10,
            highlightbackground=BORDER,
            highlightthickness=1,
        )
        status_card.pack(fill="both", expand=True, pady=(10, 0))

        tk.Label(
            status_card,
            text="Status",
            bg=SURFACE_CARD,
            fg=TEXT,
            font=(self.ui_font, 9, "bold"),
        ).pack(anchor="w")

        self.notice = tk.Frame(status_card, bg=WARNING_BG, padx=10, pady=8)
        self.notice.pack(fill="x", pady=(7, 8))

        self.notice_icon = tk.Label(
            self.notice,
            text="!",
            bg=WARNING_BG,
            fg=WARNING,
            font=(self.ui_font, 9, "bold"),
        )
        self.notice_icon.pack(side="left", padx=(0, 6))

        self.status = tk.Label(
            self.notice,
            text="Checking Dota 2 folder...",
            bg=WARNING_BG,
            fg=WARNING,
            anchor="w",
            justify="left",
            wraplength=420,
            font=(self.ui_font, 8, "bold"),
        )
        self.status.pack(side="left", fill="x", expand=True)

        self.detail_label = tk.Label(
            status_card,
            text="",
            bg=SURFACE_CARD,
            fg=TEXT_MUTED,
            anchor="w",
            justify="left",
            wraplength=460,
            font=(self.mono_font, 8),
        )
        self.detail_label.pack(fill="x", pady=(0, 8))

        actions = tk.Frame(status_card, bg=SURFACE_CARD)
        actions.pack(fill="x", side="bottom")
        actions.columnconfigure(0, weight=1)
        actions.columnconfigure(1, weight=1)

        self._can_act = False

        self.fix_button = _create_button(
            actions,
            ui_font=self.ui_font,
            text="Fix Matchmaking",
            command=self._run_fix,
            bg=ACCENT,
            hover_bg=ACCENT_HOVER,
            fg="#FFFFFF",
            padx=12,
            pady=8,
            font_size=9,
            hover_guard=lambda: self._can_act,
        )
        self.fix_button.grid(row=0, column=0, sticky="ew", padx=(0, 6))

        self.restore_button = _create_button(
            actions,
            ui_font=self.ui_font,
            text="Restore Vanilla",
            command=self._run_restore,
            bg=SECONDARY_BG,
            hover_bg=SECONDARY_HOVER,
            fg=TEXT,
            padx=12,
            pady=8,
            font_size=9,
            hover_guard=lambda: self._can_act,
        )
        self.restore_button.grid(row=0, column=1, sticky="ew", padx=(6, 0))

    def _detect_dota(self) -> None:
        detected = find_dota2_dir()
        if detected:
            self.dota_dir.set(str(detected))

    def _browse_dota(self) -> None:
        current = Path(self.dota_dir.get().strip()) if self.dota_dir.get().strip() else None
        initial = str(current) if current and current.is_dir() else str(Path.home())
        selected = filedialog.askdirectory(title="Select Dota 2 Folder", initialdir=initial, parent=self.root)
        if not selected:
            return
        if not is_dota_directory(selected):
            messagebox.showerror(
                "Invalid Folder",
                "The selected folder does not contain game/dota/pak01_dir.vpk.",
                parent=self.root,
            )
            return
        self.dota_dir.set(selected)

    def _set_buttons_enabled(self, enabled: bool) -> None:
        self._can_act = enabled
        if enabled:
            self.fix_button.configure(state="normal", bg=ACCENT, fg="#FFFFFF", cursor="hand2")
            self.restore_button.configure(state="normal", bg=SECONDARY_BG, fg=TEXT, cursor="hand2")
        else:
            self.fix_button.configure(state="disabled", bg=ACCENT_DISABLED, fg=TEXT_DISABLED, cursor="arrow")
            self.restore_button.configure(state="disabled", bg=FIELD_BG, fg=TEXT_DISABLED, cursor="arrow")

    def _refresh_state(self) -> None:
        raw = self.dota_dir.get().strip()
        if not is_dota_directory(raw):
            self._set_buttons_enabled(False)
            _apply_notice_style(
                self.notice,
                self.notice_icon,
                self.status,
                "Select a valid Dota 2 folder.",
                "warning",
            )
            self.detail_label.configure(text="")
            return

        status = inspect_matchmaking_state(raw)
        self._set_buttons_enabled(True)
        kind = "ready" if status.healthy_for_matchmaking else "warning"
        _apply_notice_style(self.notice, self.notice_icon, self.status, status.summary, kind)
        sig_note = "dota.signatures found" if status.signatures_exists else "no dota.signatures on build"
        self.detail_label.configure(text=f"Mod folder: {status.mod_folder} · {sig_note}")

    def _run_fix(self) -> None:
        dota = Path(self.dota_dir.get().strip())
        if not is_dota_directory(dota):
            self._refresh_state()
            return
        force_close = False
        if is_dota_running():
            if not _confirm_close_dota(self.root):
                return
            force_close = True

        try:
            folder = detect_mod_folder(dota)
            result = fix_matchmaking(dota, mod_folder=folder, force_close_dota=force_close)
            self._refresh_state()
            messagebox.showinfo(
                "Matchmaking Fixed",
                f"Mounted: {result.mod_folder}\n"
                f"SHA1: {result.branch_hashes.sha1}\n"
                f"CRC: {result.branch_hashes.crc32}",
                parent=self.root,
            )
        except Exception as exc:
            self._refresh_state()
            messagebox.showerror("Fix Failed", str(exc), parent=self.root)

    def _run_restore(self) -> None:
        dota = Path(self.dota_dir.get().strip())
        if not is_dota_directory(dota):
            self._refresh_state()
            return
        force_close = False
        if is_dota_running():
            if not _confirm_close_dota(self.root):
                return
            force_close = True

        try:
            result = restore_vanilla_matchmaking(dota, force_close_dota=force_close)
            self._refresh_state()
            messagebox.showinfo(
                "Vanilla Restored",
                f"Restored clean Valve matchmaking config.\n"
                f"SHA1: {result.branch_hashes.sha1}\n"
                f"CRC: {result.branch_hashes.crc32}",
                parent=self.root,
            )
        except Exception as exc:
            self._refresh_state()
            messagebox.showerror("Restore Failed", str(exc), parent=self.root)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--fix-matchmaking", action="store_true")
    args, _ = parser.parse_known_args(sys.argv[1:] if argv is None else argv)

    root = tk.Tk()
    if args.fix_matchmaking:
        FixMatchmakingApp(root)
    else:
        App(root)
    root.mainloop()


def main_fix_matchmaking() -> None:
    main(["--fix-matchmaking"])


if __name__ == "__main__":
    main()
