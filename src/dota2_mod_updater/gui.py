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
# MINIMAL DARK PALETTE
# -----------------------------------------------------------------------------
BG = "#0B0D14"
CARD = "#131622"
CARD_BORDER = "#22273B"
INPUT_BG = "#0D0F18"
CONSOLE_BG = "#090B11"

BORDER_FOCUS = "#4F62C0"

TEXT = "#F8FAFC"
MUTED = "#8B95AA"
SUBTLE = "#566178"

ACCENT = "#E11D48"
ACCENT_HOVER = "#F43F5E"
ACCENT_DISABLED = "#251A25"

BTN_BLUE = "#2563EB"
BTN_BLUE_HOVER = "#3B82F6"

BTN_NEUTRAL = "#1E2438"
BTN_NEUTRAL_HOVER = "#2A324D"

SUCCESS = "#34D399"
SUCCESS_BG = "#0B2E26"

WARNING = "#FBBF24"
WARNING_BG = "#2E1E0B"

ERROR = "#F87171"
ERROR_BG = "#2F1218"

WORKING = "#38BDF8"
WORKING_BG = "#0E2439"

STATUS_COLORS = {
    "ready": (SUCCESS_BG, SUCCESS, "●"),
    "warning": (WARNING_BG, WARNING, "●"),
    "error": (ERROR_BG, ERROR, "●"),
    "working": (WORKING_BG, WORKING, "●"),
}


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


def _configure_ttk_styles(root: tk.Tk) -> None:
    style = ttk.Style(root)
    style.theme_use("clam")

    style.configure(
        "Slim.Horizontal.TProgressbar",
        troughcolor=CARD,
        background=ACCENT,
        bordercolor=CARD,
        lightcolor=ACCENT,
        darkcolor=ACCENT,
        thickness=4,
    )

    style.configure(
        "Dark.Vertical.TScrollbar",
        gripcount=0,
        background=CARD_BORDER,
        darkcolor=CARD_BORDER,
        lightcolor=CARD_BORDER,
        troughcolor=CONSOLE_BG,
        bordercolor=CONSOLE_BG,
        arrowcolor=MUTED,
        arrowsize=10,
    )
    style.map(
        "Dark.Vertical.TScrollbar",
        background=[("active", BORDER_FOCUS), ("pressed", BORDER_FOCUS)],
        arrowcolor=[("active", TEXT)],
    )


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
    padx: int = 12,
    pady: int = 6,
    font_size: int = 9,
    bold: bool = True,
    hover_guard: Callable[[], bool] | None = None,
) -> tk.Button:
    weight = "bold" if bold else "normal"
    button = tk.Button(
        parent,
        text=text,
        command=command,
        bg=bg,
        fg=fg,
        activebackground=hover_bg,
        activeforeground=fg,
        disabledforeground=SUBTLE,
        relief="flat",
        bd=0,
        highlightthickness=0,
        padx=padx,
        pady=pady,
        cursor="hand2",
        font=(ui_font, font_size, weight),
    )
    _bind_hover(button, normal_bg=bg, hover_bg=hover_bg, is_enabled=hover_guard)
    return button


def _create_card(parent: tk.Widget, *, padx: int = 12, pady: int = 10) -> tk.Frame:
    return tk.Frame(
        parent,
        bg=CARD,
        padx=padx,
        pady=pady,
        highlightbackground=CARD_BORDER,
        highlightthickness=1,
    )


def _create_header(parent: tk.Widget, *, ui_font: str, title: str, subtitle: str) -> None:
    header = tk.Frame(parent, bg=BG)
    header.pack(fill="x", pady=(0, 10))

    tk.Label(
        header,
        text=title,
        bg=BG,
        fg=TEXT,
        font=(ui_font, 13, "bold"),
    ).pack(anchor="w")

    tk.Label(
        header,
        text=subtitle,
        bg=BG,
        fg=MUTED,
        font=(ui_font, 8),
    ).pack(anchor="w", pady=(1, 0))


def _create_path_field(
    parent: tk.Widget,
    *,
    ui_font: str,
    mono_font: str,
    label: str,
    variable: tk.StringVar,
    on_browse: Callable[[], None],
    on_auto: Callable[[], None] | None = None,
    top_pad: int = 0,
) -> tk.Entry:
    block = tk.Frame(parent, bg=CARD)
    block.pack(fill="x", pady=(top_pad, 0))

    label_row = tk.Frame(block, bg=CARD)
    label_row.pack(fill="x", pady=(0, 4))

    tk.Label(
        label_row,
        text=label,
        bg=CARD,
        fg=MUTED,
        font=(ui_font, 8, "bold"),
    ).pack(side="left")

    if on_auto is not None:
        _create_button(
            label_row,
            ui_font=ui_font,
            text="Auto",
            command=on_auto,
            bg=CARD,
            hover_bg=BTN_NEUTRAL,
            fg=BTN_BLUE_HOVER,
            padx=6,
            pady=1,
            font_size=8,
            bold=True,
        ).pack(side="right")

    input_row = tk.Frame(block, bg=CARD)
    input_row.pack(fill="x")

    shell = tk.Frame(
        input_row,
        bg=INPUT_BG,
        highlightbackground=CARD_BORDER,
        highlightthickness=1,
    )
    shell.pack(side="left", fill="x", expand=True)

    entry = tk.Entry(
        shell,
        textvariable=variable,
        bg=INPUT_BG,
        fg=TEXT,
        insertbackground=TEXT,
        selectbackground=BTN_BLUE,
        selectforeground=TEXT,
        relief="flat",
        bd=0,
        highlightthickness=0,
        font=(mono_font, 8),
    )
    entry.pack(fill="x", padx=8, pady=6)
    entry.bind("<FocusIn>", lambda _e: shell.configure(highlightbackground=BORDER_FOCUS))
    entry.bind("<FocusOut>", lambda _e: shell.configure(highlightbackground=CARD_BORDER))

    _create_button(
        input_row,
        ui_font=ui_font,
        text="Browse",
        command=on_browse,
        bg=BTN_NEUTRAL,
        hover_bg=BTN_NEUTRAL_HOVER,
        fg=TEXT,
        padx=10,
        pady=5,
        font_size=8,
    ).pack(side="left", padx=(6, 0))

    return entry


def _create_status_banner(
    parent: tk.Widget,
    *,
    ui_font: str,
    initial_text: str,
    wraplength: int = 290,
) -> tuple[tk.Frame, tk.Label, tk.Label]:
    banner = tk.Frame(parent, bg=WARNING_BG, padx=10, pady=7)
    dot = tk.Label(
        banner,
        text="●",
        bg=WARNING_BG,
        fg=WARNING,
        font=(ui_font, 8),
    )
    dot.pack(side="left", padx=(0, 7))

    label = tk.Label(
        banner,
        text=initial_text,
        bg=WARNING_BG,
        fg=WARNING,
        anchor="w",
        justify="left",
        wraplength=wraplength,
        font=(ui_font, 8, "bold"),
    )
    label.pack(side="left", fill="x", expand=True)
    return banner, dot, label


def _apply_status_banner(
    banner: tk.Frame,
    dot: tk.Label,
    label: tk.Label,
    message: str,
    kind: str,
) -> None:
    bg, fg, glyph = STATUS_COLORS[kind]
    banner.configure(bg=bg)
    dot.configure(text=glyph, bg=bg, fg=fg)
    label.configure(text=message, bg=bg, fg=fg)


def _lock_portrait_window(root: tk.Tk, title: str, width: int, height: int) -> None:
    root.title(title)
    root.geometry(f"{width}x{height}")
    root.minsize(width, height)
    root.maxsize(width, height)
    root.resizable(False, False)
    root.configure(bg=BG)


def _confirm_close_dota(parent: tk.Tk) -> bool:
    return messagebox.askyesno(
        "Dota 2 Running",
        "Dota 2 must be closed first.\n\nClose Dota 2 now?",
        icon="warning",
        parent=parent,
    )


class App:
    """Minimal portrait UI for the Dota 2 VPK update workflow."""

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
        self.ui_font, self.mono_font = _pick_app_fonts(root)

        _lock_portrait_window(root, "Dota 2 Mod Updater", 380, 560)
        _configure_ttk_styles(root)

        self._build()
        self.dota_dir.trace_add("write", lambda *_: self._refresh_selection_state())
        self.mod_vpk.trace_add("write", lambda *_: self._refresh_selection_state())
        self._auto_detect()
        self._refresh_selection_state()

        root.after(100, self._drain_events)

    def _build(self) -> None:
        container = tk.Frame(self.root, bg=BG, padx=16, pady=14)
        container.pack(fill="both", expand=True)

        _create_header(
            container,
            ui_font=self.ui_font,
            title="Dota 2 Mod Updater",
            subtitle="Update custom VPK mods for Dota 2",
        )

        # Paths card
        files_card = _create_card(container)
        files_card.pack(fill="x")

        self.dota_entry = _create_path_field(
            files_card,
            ui_font=self.ui_font,
            mono_font=self.mono_font,
            label="Dota 2 Folder",
            variable=self.dota_dir,
            on_browse=self._browse_dota,
            on_auto=self._redetect_dota,
        )

        self.mod_entry = _create_path_field(
            files_card,
            ui_font=self.ui_font,
            mono_font=self.mono_font,
            label="Mod VPK File",
            variable=self.mod_vpk,
            on_browse=self._browse_vpk,
            top_pad=8,
        )

        # Options card
        options_card = _create_card(container, pady=8)
        options_card.pack(fill="x", pady=(10, 0))

        self.backup_check = self._option_check(options_card, "Backup (.bak)", self.backup)
        self.backup_check.pack(anchor="w", pady=1)

        self.install_check = self._option_check(options_card, "Install to Dota 2", self.install_mod)
        self.install_check.pack(anchor="w", pady=1)

        self.matchmaking_check = self._option_check(options_card, "Fix matchmaking", self.repair_matchmaking)
        self.matchmaking_check.pack(anchor="w", pady=1)

        # Status, progress & primary CTA
        action_block = tk.Frame(container, bg=BG)
        action_block.pack(fill="x", pady=(10, 0))

        self.notice, self.notice_icon, self.status = _create_status_banner(
            action_block,
            ui_font=self.ui_font,
            initial_text="Checking Dota 2 folder...",
            wraplength=260,
        )
        self.progress_text = tk.Label(
            self.notice,
            text="0/5",
            bg=WARNING_BG,
            fg=MUTED,
            font=(self.mono_font, 8, "bold"),
        )
        self.progress_text.pack(side="right", padx=(6, 0))
        self.notice.pack(fill="x")

        self.progress = ttk.Progressbar(
            action_block,
            style="Slim.Horizontal.TProgressbar",
            mode="determinate",
            maximum=5,
            value=0,
        )
        self.progress.pack(fill="x", pady=(3, 8))

        self.update_button = _create_button(
            action_block,
            ui_font=self.ui_font,
            text="Update VPK",
            command=self._start_update,
            bg=ACCENT,
            hover_bg=ACCENT_HOVER,
            fg="#FFFFFF",
            padx=12,
            pady=9,
            font_size=9,
            hover_guard=lambda: self._update_enabled,
        )
        self.update_button.pack(fill="x")

        # Minimal log card
        log_card = _create_card(container, padx=10, pady=8)
        log_card.pack(fill="both", expand=True, pady=(10, 0))

        log_header = tk.Frame(log_card, bg=CARD)
        log_header.pack(fill="x", pady=(0, 5))

        tk.Label(
            log_header,
            text="Log",
            bg=CARD,
            fg=MUTED,
            font=(self.ui_font, 8, "bold"),
        ).pack(side="left")

        _create_button(
            log_header,
            ui_font=self.ui_font,
            text="Clear",
            command=self._clear_log,
            bg=CARD,
            hover_bg=BTN_NEUTRAL,
            fg=MUTED,
            padx=6,
            pady=1,
            font_size=8,
            bold=False,
        ).pack(side="right")

        console_shell = tk.Frame(
            log_card,
            bg=CONSOLE_BG,
            highlightbackground=CARD_BORDER,
            highlightthickness=1,
        )
        console_shell.pack(fill="both", expand=True)

        self.log = tk.Text(
            console_shell,
            bg=CONSOLE_BG,
            fg=MUTED,
            insertbackground=TEXT,
            selectbackground="#334155",
            relief="flat",
            bd=0,
            highlightthickness=0,
            wrap="word",
            width=36,
            height=5,
            font=(self.mono_font, 8),
            padx=8,
            pady=6,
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

        self.log.tag_configure("muted", foreground=SUBTLE)
        self.log.tag_configure("success", foreground=SUCCESS)
        self.log.tag_configure("error", foreground=ERROR)

        self._append_log("Ready.", "muted")

    def _option_check(
        self,
        parent: tk.Widget,
        text: str,
        variable: tk.BooleanVar,
    ) -> tk.Checkbutton:
        return tk.Checkbutton(
            parent,
            text=text,
            variable=variable,
            bg=CARD,
            fg=TEXT,
            activebackground=CARD,
            activeforeground=TEXT,
            selectcolor=INPUT_BG,
            highlightthickness=0,
            bd=0,
            padx=3,
            pady=1,
            cursor="hand2",
            font=(self.ui_font, 9),
        )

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
                fg=SUBTLE,
                activebackground=ACCENT_DISABLED,
                activeforeground=SUBTLE,
                cursor="arrow",
                text=text,
            )

    def _set_notice(self, message: str, kind: str) -> None:
        _apply_status_banner(self.notice, self.notice_icon, self.status, message, kind)
        bg = STATUS_COLORS[kind][0]
        self.progress_text.configure(bg=bg, fg=MUTED)

    def _auto_detect(self) -> None:
        detected = find_dota2_dir()
        if detected:
            self.dota_dir.set(str(detected))
            self._append_log(f"Found Dota 2: {detected}", "success")
        else:
            self._append_log("Dota 2 folder not found automatically.", "muted")

    def _redetect_dota(self) -> None:
        if self.is_working:
            return
        detected = find_dota2_dir()
        if detected:
            self.dota_dir.set(str(detected))
            self._append_log(f"Found Dota 2: {detected}", "success")
        else:
            self._append_log("Dota 2 folder not found automatically.", "error")
            messagebox.showinfo(
                "Not Found",
                "Could not locate Dota 2 automatically. Use Browse instead.",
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
        self._append_log(f"Folder: {selected}", "success")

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
            filetypes=(("Valve Package", "*.vpk"), ("All Files", "*.*")),
            parent=self.root,
        )
        if not selected:
            return

        try:
            archive_path = resolve_vpk_directory_path(selected)
        except VPKError as exc:
            messagebox.showerror("Invalid VPK File", str(exc), parent=self.root)
            return

        self.mod_vpk.set(str(archive_path))
        self._append_log(f"VPK: {archive_path.name}", "success")

    def _refresh_selection_state(self) -> None:
        if self.is_working:
            return

        dota_ready = is_dota_directory(self.dota_dir.get().strip())
        mod_text = self.mod_vpk.get().strip()
        mod_ready = bool(mod_text) and Path(mod_text).is_file()

        if dota_ready and mod_ready:
            self._set_update_button_state(True, "Update VPK")
            self._set_notice("Ready to update.", "ready")
        elif dota_ready:
            self._set_update_button_state(False, "Update VPK")
            self._set_notice("Select a mod VPK file.", "ready")
        else:
            self._set_update_button_state(False, "Update VPK")
            self._set_notice("Select a Dota 2 folder.", "warning")

    def _append_log(self, message: str, tag: str | None = None) -> None:
        self.log.configure(state="normal")
        self.log.insert("end", f"{message}\n", tag or "")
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
                "Close Dota 2 before updating and fixing matchmaking.",
                parent=self.root,
            )
            return

        summary_lines = [
            f"Archive: {mod.name}",
            f"Backup: {'Yes' if self.backup.get() else 'No'}",
            f"Install: {'Yes' if self.install_mod.get() else 'No'}",
            f"Fix matchmaking: {'Yes' if self.repair_matchmaking.get() else 'No'}",
        ]
        if not messagebox.askyesno(
            "Confirm Update",
            "\n".join(summary_lines),
            icon="warning",
            parent=self.root,
        ):
            return

        self._clear_log()
        self.is_working = True
        self._set_update_button_state(False, "Updating...")

        total_steps = 9 if self.repair_matchmaking.get() else 5
        self.progress.configure(value=0, maximum=total_steps)
        self.progress_text.configure(text=f"0/{total_steps}")
        self._set_notice("Updating VPK...", "working")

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
            self.progress_text.configure(text=f"{step}/{total}")

        self._append_log(message, "success" if message.startswith("DONE") else None)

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
        self.progress_text.configure(text=f"{total_steps}/{total_steps}")
        self._set_update_button_state(True, "Update Again")
        self._set_notice(f"Done · {result.files_written} files.", "ready")

        details = (
            f"Updated {result.output_path.name}.\n\n"
            f"Patched: {result.merge.patched}\n"
            f"Added: {result.merge.added}\n"
            f"Total files: {result.files_written}"
        )
        if result.backup_path:
            details += f"\nBackup: {result.backup_path.name}"
        if result.install_path:
            details += f"\nInstalled: {result.install_path}"
        if matchmaking_fixed:
            details += "\nMatchmaking: Repaired"

        messagebox.showinfo("Update Complete", details, parent=self.root)

    def _fail_update(self, exc: Exception, trace: str) -> None:
        self.is_working = False
        self._append_log(f"ERROR: {exc}", "error")
        self._append_log(trace, "error")
        self._set_update_button_state(True, "Retry")
        self._set_notice("Update failed.", "error")
        messagebox.showerror("Update Failed", str(exc), parent=self.root)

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

        if self.root.winfo_exists():
            self.root.after(100, self._drain_events)


class FixMatchmakingApp:
    """Minimal portrait tool for repairing and restoring Dota 2 matchmaking."""

    def __init__(self, root: tk.Tk):
        self.root = root
        self.dota_dir = tk.StringVar()
        self._can_act = False
        self.ui_font, self.mono_font = _pick_app_fonts(root)

        _lock_portrait_window(root, "Fix Matchmaking", 360, 390)
        self._build()
        self.dota_dir.trace_add("write", lambda *_: self._refresh_state())
        self._detect_dota()
        self._refresh_state()

    def _build(self) -> None:
        container = tk.Frame(self.root, bg=BG, padx=16, pady=14)
        container.pack(fill="both", expand=True)

        _create_header(
            container,
            ui_font=self.ui_font,
            title="Fix Matchmaking",
            subtitle="Mount mod paths and update signatures",
        )

        folder_card = _create_card(container)
        folder_card.pack(fill="x")

        _create_path_field(
            folder_card,
            ui_font=self.ui_font,
            mono_font=self.mono_font,
            label="Dota 2 Folder",
            variable=self.dota_dir,
            on_browse=self._browse_dota,
            on_auto=self._detect_dota,
        )

        status_card = _create_card(container)
        status_card.pack(fill="both", expand=True, pady=(10, 0))

        tk.Label(
            status_card,
            text="Status",
            bg=CARD,
            fg=MUTED,
            font=(self.ui_font, 8, "bold"),
        ).pack(anchor="w", pady=(0, 6))

        self.notice, self.notice_icon, self.status = _create_status_banner(
            status_card,
            ui_font=self.ui_font,
            initial_text="Checking Dota 2 folder...",
            wraplength=265,
        )
        self.notice.pack(fill="x")

        self.detail_label = tk.Label(
            status_card,
            text="",
            bg=CARD,
            fg=MUTED,
            anchor="w",
            justify="left",
            wraplength=300,
            font=(self.mono_font, 8),
        )
        self.detail_label.pack(fill="x", pady=(8, 0))

        actions = tk.Frame(container, bg=BG)
        actions.pack(fill="x", pady=(10, 0))

        self.fix_button = _create_button(
            actions,
            ui_font=self.ui_font,
            text="Fix Matchmaking",
            command=self._run_fix,
            bg=ACCENT,
            hover_bg=ACCENT_HOVER,
            fg="#FFFFFF",
            padx=12,
            pady=9,
            font_size=9,
            hover_guard=lambda: self._can_act,
        )
        self.fix_button.pack(fill="x")

        self.restore_button = _create_button(
            actions,
            ui_font=self.ui_font,
            text="Restore Vanilla",
            command=self._run_restore,
            bg=BTN_NEUTRAL,
            hover_bg=BTN_NEUTRAL_HOVER,
            fg=TEXT,
            padx=12,
            pady=7,
            font_size=8,
            hover_guard=lambda: self._can_act,
        )
        self.restore_button.pack(fill="x", pady=(8, 0))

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
            self.restore_button.configure(state="normal", bg=BTN_NEUTRAL, fg=TEXT, cursor="hand2")
        else:
            self.fix_button.configure(state="disabled", bg=ACCENT_DISABLED, fg=SUBTLE, cursor="arrow")
            self.restore_button.configure(state="disabled", bg=CARD, fg=SUBTLE, cursor="arrow")

    def _refresh_state(self) -> None:
        raw = self.dota_dir.get().strip()
        if not is_dota_directory(raw):
            self._set_buttons_enabled(False)
            _apply_status_banner(
                self.notice,
                self.notice_icon,
                self.status,
                "Select a Dota 2 folder.",
                "warning",
            )
            self.detail_label.configure(text="")
            return

        status = inspect_matchmaking_state(raw)
        self._set_buttons_enabled(True)
        kind = "ready" if status.healthy_for_matchmaking else "warning"
        _apply_status_banner(self.notice, self.notice_icon, self.status, status.summary, kind)
        sig_note = "Signatures: Ready" if status.signatures_exists else "Signatures: Not needed"
        self.detail_label.configure(text=f"Mod: {status.mod_folder}\n{sig_note}")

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
                f"Mod: {result.mod_folder}\n"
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
                f"Restored Valve matchmaking config.\n"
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
