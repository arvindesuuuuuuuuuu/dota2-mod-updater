from __future__ import annotations

import argparse
import queue
import sys
import threading
import traceback
from pathlib import Path
from typing import Sequence

from .matchmaking import (
    DEFAULT_MOD_FOLDER,
    MatchmakingResult,
    MatchmakingStatus,
    detect_mod_folder,
    fix_matchmaking,
    inspect_matchmaking_state,
    restore_vanilla_matchmaking,
)
from .paths import find_dota2_dir, is_dota_directory


# -----------------------------------------------------------------------------
# REFINED MODERN DARK THEME COLOR PALETTE (MATCHING MOD UPDATER UI)
# -----------------------------------------------------------------------------
BG = "#0F111A"
SURFACE = "#161926"
SURFACE_CARD = "#1A1D2E"
FIELD_BG = "#10121D"
CONSOLE_BG = "#0B0C14"

BORDER = "#2A2E45"
BORDER_FOCUS = "#4F5885"

TEXT = "#F1F5F9"
TEXT_MUTED = "#94A3B8"
FAINT = "#475569"

ACCENT = "#E11D48"
ACCENT_HOVER = "#F43F5E"
BLUE = "#2563EB"
BLUE_HOVER = "#3B82F6"
SECONDARY_BTN = "#262B40"
SECONDARY_BTN_HOVER = "#323954"

SUCCESS = "#10B981"
SUCCESS_BG = "#064E3B"

WARNING = "#F59E0B"
WARNING_BG = "#451A03"

ERROR = "#EF4444"
ERROR_BG = "#451212"

PROGRESS_BG = "#0B0C14"


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dota2-fix-matchmaking",
        description=(
            "Standalone Dota 2 matchmaking repair tool. Syncs gameinfo_branchspecific.gi "
            "SearchPaths and re-signs dota.signatures after Dota 2 updates, or restores "
            "clean vanilla matchmaking files."
        ),
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--fix",
        action="store_true",
        help="Repair SearchPaths and sign dota.signatures while keeping mods active.",
    )
    mode.add_argument(
        "--restore",
        action="store_true",
        help="Strip custom SearchPaths and signature overrides to restore vanilla matchmaking.",
    )
    mode.add_argument(
        "--status",
        action="store_true",
        help="Inspect and print current matchmaking and signature integrity status.",
    )
    parser.add_argument(
        "--dota-dir",
        type=Path,
        default=None,
        help="Path to the 'dota 2 beta' installation folder (auto-detected if omitted).",
    )
    parser.add_argument(
        "--mod-folder",
        type=str,
        default=None,
        help=f"Mod folder name inside game/ (default: auto-detect or {DEFAULT_MOD_FOLDER}).",
    )
    parser.add_argument(
        "--no-backup",
        action="store_true",
        help="Do not write .orig backup files when running --fix.",
    )
    parser.add_argument(
        "--force-close",
        action="store_true",
        help="Automatically close running dota2.exe before applying changes.",
    )
    return parser


def _print_status_report(status: MatchmakingStatus) -> None:
    print(f"Dota 2 Directory : {status.dota_directory}")
    print(f"Mod Folder       : {status.mod_folder}")
    print(f"Mod VPK Installed: {'Yes' if status.mod_vpk_exists else 'No'} ({status.mod_vpk_path})")
    print(f"Dota 2 Running   : {'Yes' if status.dota_running else 'No'}")
    print(f"Branch Patched   : {'Yes' if status.branch_patched else 'No (Vanilla)'}")
    print(f"Signatures Valid : {'Yes' if status.signatures_valid else 'No'}")
    print(f"Matchmaking Ready: {'YES' if status.healthy_for_matchmaking else 'NO'}")
    print(f"State            : {status.state_code} — {status.summary}")


def cli_main(argv: Sequence[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    dota_dir = args.dota_dir or find_dota2_dir()
    if dota_dir is None:
        print(
            "ERROR: Could not auto-detect Dota 2 directory. Pass --dota-dir \"<path to dota 2 beta>\".",
            file=sys.stderr,
        )
        return 1

    resolved_folder = args.mod_folder or detect_mod_folder(dota_dir)

    try:
        if args.status:
            status = inspect_matchmaking_state(dota_dir, resolved_folder)
            _print_status_report(status)
            return 0 if status.healthy_for_matchmaking else 2

        if args.restore:
            result = restore_vanilla_matchmaking(
                dota_dir,
                mod_folder=resolved_folder,
                force_close_dota=args.force_close,
                log=print,
            )
            print()
            _print_status_report(result.status)
            return 0

        # Default CLI action when --fix (or CLI flags like --dota-dir without --restore/--status) is passed
        result = fix_matchmaking(
            dota_dir,
            mod_folder=resolved_folder,
            create_backup=not args.no_backup,
            force_close_dota=args.force_close,
            log=print,
        )
        print()
        _print_status_report(result.status)
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


def gui_main() -> int:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    class MatchmakingApp:
        """Dedicated modern desktop UI for repairing Dota 2 matchmaking & signatures."""

        def __init__(self, root: tk.Tk):
            self.root = root
            self.events: queue.Queue[tuple[str, object]] = queue.Queue()

            self.dota_dir = tk.StringVar()
            self.mod_folder = tk.StringVar(value=DEFAULT_MOD_FOLDER)
            self.backup = tk.BooleanVar(value=True)
            self.force_close = tk.BooleanVar(value=False)

            self.is_working = False
            self.total_steps = 4

            root.title("Dota 2 Matchmaking Fixer")
            root.geometry("780x710")
            root.minsize(780, 710)
            root.maxsize(780, 710)
            root.resizable(False, False)
            root.configure(bg=BG)

            self._configure_styles(ttk)
            self._build(tk, ttk)
            self._auto_detect()
            self._refresh_diagnostics()

            self.dota_dir.trace_add("write", lambda *_: self._refresh_diagnostics())
            self.mod_folder.trace_add("write", lambda *_: self._refresh_diagnostics())

            root.after(100, lambda: self._drain_events(messagebox))

        def _configure_styles(self, ttk) -> None:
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

        def _build(self, tk, ttk) -> None:
            self._tk = tk
            container = tk.Frame(self.root, bg=BG, padx=20, pady=20)
            container.pack(fill="both", expand=True)

            self._build_header(tk, container)
            self._build_source_card(tk, container)
            self._build_action_area(tk, ttk, container)
            self._build_console(tk, container)

        def _build_header(self, tk, parent) -> None:
            header = tk.Frame(parent, bg=BG)
            header.pack(fill="x", pady=(0, 14))

            title_area = tk.Frame(header, bg=BG)
            title_area.pack(side="left")

            tk.Label(
                title_area,
                text="Dota 2 Matchmaking Fixer",
                bg=BG,
                fg=TEXT,
                font=("Segoe UI", 16, "bold"),
            ).pack(anchor="w")

            tk.Label(
                title_area,
                text="Sync mod SearchPaths and re-sign dota.signatures after Dota 2 updates.",
                bg=BG,
                fg=TEXT_MUTED,
                font=("Segoe UI", 9),
            ).pack(anchor="w", pady=(2, 0))

        def _build_source_card(self, tk, parent) -> None:
            card = tk.Frame(
                parent,
                bg=SURFACE_CARD,
                padx=18,
                pady=15,
                highlightbackground=BORDER,
                highlightthickness=1,
            )
            card.pack(fill="x")

            header = tk.Frame(card, bg=SURFACE_CARD)
            header.pack(fill="x", pady=(0, 10))

            tk.Label(
                header,
                text="Target Environment",
                bg=SURFACE_CARD,
                fg=TEXT,
                font=("Segoe UI", 10, "bold"),
            ).pack(side="left")

            tk.Label(
                header,
                text="SIGNATURE REPAIR",
                bg=SUCCESS_BG,
                fg=SUCCESS,
                padx=8,
                pady=2,
                font=("Segoe UI", 7, "bold"),
            ).pack(side="right")

            # Row 1: Dota 2 directory
            dota_wrap = tk.Frame(card, bg=SURFACE_CARD)
            dota_wrap.pack(fill="x")

            tk.Label(
                dota_wrap,
                text="Dota 2 Installation Directory",
                bg=SURFACE_CARD,
                fg=TEXT_MUTED,
                font=("Segoe UI", 8, "bold"),
            ).pack(anchor="w", pady=(0, 4))

            dota_row = tk.Frame(dota_wrap, bg=SURFACE_CARD)
            dota_row.pack(fill="x")

            dota_shell = tk.Frame(
                dota_row,
                bg=FIELD_BG,
                highlightbackground=BORDER,
                highlightthickness=1,
            )
            dota_shell.pack(side="left", fill="x", expand=True)

            self.dota_entry = tk.Entry(
                dota_shell,
                textvariable=self.dota_dir,
                bg=FIELD_BG,
                fg=TEXT,
                insertbackground=TEXT,
                relief="flat",
                bd=0,
                font=("Consolas", 9),
            )
            self.dota_entry.pack(fill="x", padx=10, pady=7)
            self.dota_entry.bind(
                "<FocusIn>", lambda _: dota_shell.configure(highlightbackground=BORDER_FOCUS)
            )
            self.dota_entry.bind(
                "<FocusOut>", lambda _: dota_shell.configure(highlightbackground=BORDER)
            )

            tk.Button(
                dota_row,
                text="Browse",
                command=self._browse_dota,
                bg=BLUE,
                fg=TEXT,
                activebackground=BLUE_HOVER,
                activeforeground=TEXT,
                relief="flat",
                bd=0,
                width=9,
                pady=6,
                cursor="hand2",
                font=("Segoe UI", 8, "bold"),
            ).pack(side="left", padx=(8, 0))

            tk.Button(
                dota_row,
                text="Re-scan",
                command=self._rescan_clicked,
                bg=SECONDARY_BTN,
                fg=TEXT,
                activebackground=SECONDARY_BTN_HOVER,
                activeforeground=TEXT,
                relief="flat",
                bd=0,
                width=9,
                pady=6,
                cursor="hand2",
                font=("Segoe UI", 8, "bold"),
            ).pack(side="left", padx=(6, 0))

            # Row 2: Mod Folder Name
            folder_wrap = tk.Frame(card, bg=SURFACE_CARD)
            folder_wrap.pack(fill="x", pady=(10, 0))

            tk.Label(
                folder_wrap,
                text="Mod Folder Name (mounted under game/<ModFolder>)",
                bg=SURFACE_CARD,
                fg=TEXT_MUTED,
                font=("Segoe UI", 8, "bold"),
            ).pack(anchor="w", pady=(0, 4))

            folder_row = tk.Frame(folder_wrap, bg=SURFACE_CARD)
            folder_row.pack(fill="x")

            folder_shell = tk.Frame(
                folder_row,
                bg=FIELD_BG,
                highlightbackground=BORDER,
                highlightthickness=1,
            )
            folder_shell.pack(side="left", fill="x", expand=True)

            self.folder_entry = tk.Entry(
                folder_shell,
                textvariable=self.mod_folder,
                bg=FIELD_BG,
                fg=TEXT,
                insertbackground=TEXT,
                relief="flat",
                bd=0,
                font=("Consolas", 9),
            )
            self.folder_entry.pack(fill="x", padx=10, pady=7)
            self.folder_entry.bind(
                "<FocusIn>", lambda _: folder_shell.configure(highlightbackground=BORDER_FOCUS)
            )
            self.folder_entry.bind(
                "<FocusOut>", lambda _: folder_shell.configure(highlightbackground=BORDER)
            )

            tk.Button(
                folder_row,
                text="Default",
                command=lambda: self.mod_folder.set(DEFAULT_MOD_FOLDER),
                bg=SECONDARY_BTN,
                fg=TEXT,
                activebackground=SECONDARY_BTN_HOVER,
                activeforeground=TEXT,
                relief="flat",
                bd=0,
                width=9,
                pady=6,
                cursor="hand2",
                font=("Segoe UI", 8, "bold"),
            ).pack(side="left", padx=(8, 0))

        def _build_action_area(self, tk, ttk, parent) -> None:
            section = tk.Frame(parent, bg=BG)
            section.pack(fill="x", pady=(14, 0))

            left = tk.Frame(
                section,
                bg=SURFACE_CARD,
                padx=16,
                pady=14,
                highlightbackground=BORDER,
                highlightthickness=1,
            )
            left.pack(side="left", fill="both", expand=True)

            right = tk.Frame(
                section,
                bg=SURFACE_CARD,
                width=245,
                padx=16,
                pady=14,
                highlightbackground=BORDER,
                highlightthickness=1,
            )
            right.pack(side="right", fill="y", padx=(12, 0))
            right.pack_propagate(False)

            tk.Label(
                left,
                text="Matchmaking Diagnostics",
                bg=SURFACE_CARD,
                fg=TEXT,
                font=("Segoe UI", 10, "bold"),
            ).pack(anchor="w")

            self.notice = tk.Frame(left, bg=WARNING_BG, padx=10, pady=8)
            self.notice.pack(fill="x", pady=(10, 10))

            self.notice_icon = tk.Label(
                self.notice,
                text="!",
                bg=WARNING_BG,
                fg=WARNING,
                font=("Segoe UI", 9, "bold"),
            )
            self.notice_icon.pack(side="left", padx=(0, 8))

            self.status_label = tk.Label(
                self.notice,
                text="Checking Dota 2 matchmaking integrity...",
                bg=WARNING_BG,
                fg=WARNING,
                anchor="w",
                justify="left",
                wraplength=410,
                font=("Segoe UI", 8, "bold"),
            )
            self.status_label.pack(side="left", fill="x", expand=True)

            pills = tk.Frame(left, bg=SURFACE_CARD)
            pills.pack(fill="x", pady=(0, 12))

            self.pill_paths = self._metric_pill(tk, pills, "SearchPaths", "UNKNOWN")
            self.pill_sigs = self._metric_pill(tk, pills, "Signatures", "UNKNOWN", pad_left=8)
            self.pill_vpk = self._metric_pill(tk, pills, "Mod VPK", "UNKNOWN", pad_left=8)

            progress_meta = tk.Frame(left, bg=SURFACE_CARD)
            progress_meta.pack(fill="x", pady=(0, 6))

            tk.Label(
                progress_meta,
                text="Operation Progress",
                bg=SURFACE_CARD,
                fg=TEXT_MUTED,
                font=("Segoe UI", 8, "bold"),
            ).pack(side="left")

            self.progress_text = tk.Label(
                progress_meta,
                text="0 / 4",
                bg=SURFACE_CARD,
                fg=TEXT_MUTED,
                font=("Consolas", 8, "bold"),
            )
            self.progress_text.pack(side="right")

            self.progress = ttk.Progressbar(
                left,
                style="Modern.Horizontal.TProgressbar",
                mode="determinate",
                maximum=4,
                value=0,
            )
            self.progress.pack(fill="x")

            # Right panel: Repair Actions
            tk.Label(
                right,
                text="Repair Actions",
                bg=SURFACE_CARD,
                fg=TEXT,
                font=("Segoe UI", 10, "bold"),
            ).pack(anchor="w")

            self._option_check(
                tk,
                right,
                text="Save clean backups (.orig)",
                variable=self.backup,
            ).pack(anchor="w", pady=(8, 2))

            self._option_check(
                tk,
                right,
                text="Close running Dota 2",
                variable=self.force_close,
            ).pack(anchor="w", pady=2)

            tk.Frame(right, bg=BORDER, height=1).pack(fill="x", pady=(10, 10))

            self.fix_button = tk.Button(
                right,
                text="FIX MATCHMAKING",
                command=self._start_fix,
                bg=ACCENT,
                fg="white",
                activebackground=ACCENT_HOVER,
                activeforeground="white",
                disabledforeground="#64748B",
                relief="flat",
                bd=0,
                pady=8,
                cursor="hand2",
                font=("Segoe UI", 9, "bold"),
            )
            self.fix_button.pack(fill="x")

            self.restore_button = tk.Button(
                right,
                text="RESTORE VANILLA",
                command=self._start_restore,
                bg=SECONDARY_BTN,
                fg=TEXT,
                activebackground=SECONDARY_BTN_HOVER,
                activeforeground="white",
                disabledforeground="#64748B",
                relief="flat",
                bd=0,
                pady=7,
                cursor="hand2",
                font=("Segoe UI", 8, "bold"),
            )
            self.restore_button.pack(fill="x", pady=(8, 0))

        def _metric_pill(self, tk, parent, title: str, initial: str, pad_left: int = 0):
            box = tk.Frame(
                parent,
                bg=FIELD_BG,
                padx=10,
                pady=6,
                highlightbackground=BORDER,
                highlightthickness=1,
            )
            box.pack(side="left", fill="x", expand=True, padx=(pad_left, 0))

            tk.Label(
                box,
                text=title.upper(),
                bg=FIELD_BG,
                fg=FAINT,
                font=("Segoe UI", 7, "bold"),
            ).pack(anchor="w")

            val = tk.Label(
                box,
                text=initial,
                bg=FIELD_BG,
                fg=TEXT_MUTED,
                font=("Consolas", 8, "bold"),
            )
            val.pack(anchor="w", pady=(2, 0))
            return val

        def _option_check(self, tk, parent, *, text: str, variable):
            return tk.Checkbutton(
                parent,
                text=text,
                variable=variable,
                bg=SURFACE_CARD,
                fg=TEXT_MUTED,
                activebackground=SURFACE_CARD,
                activeforeground=TEXT,
                selectcolor=FIELD_BG,
                highlightthickness=0,
                bd=0,
                cursor="hand2",
                font=("Segoe UI", 8),
            )

        def _build_console(self, tk, parent) -> None:
            card = tk.Frame(
                parent,
                bg=SURFACE_CARD,
                padx=16,
                pady=14,
                highlightbackground=BORDER,
                highlightthickness=1,
            )
            card.pack(fill="both", expand=True, pady=(14, 0))

            header = tk.Frame(card, bg=SURFACE_CARD)
            header.pack(fill="x", pady=(0, 10))

            title = tk.Frame(header, bg=SURFACE_CARD)
            title.pack(side="left")

            tk.Label(
                title,
                text="Process Output",
                bg=SURFACE_CARD,
                fg=TEXT,
                font=("Segoe UI", 10, "bold"),
            ).pack(side="left")

            tk.Label(
                title,
                text="CONSOLE",
                bg=SUCCESS_BG,
                fg=SUCCESS,
                padx=6,
                pady=1,
                font=("Segoe UI", 6, "bold"),
            ).pack(side="left", padx=(8, 0))

            tk.Button(
                header,
                text="Clear Log",
                command=self._clear_log,
                bg=SURFACE_CARD,
                fg=TEXT_MUTED,
                activebackground=SURFACE,
                activeforeground=TEXT,
                relief="flat",
                bd=0,
                padx=8,
                pady=2,
                cursor="hand2",
                font=("Segoe UI", 8),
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
                fg="#94A3B8",
                insertbackground="white",
                selectbackground="#334155",
                relief="flat",
                bd=0,
                wrap="word",
                font=("Consolas", 8),
                padx=12,
                pady=10,
                state="disabled",
            )

            scrollbar = tk.Scrollbar(
                console_shell,
                command=self.log.yview,
                relief="flat",
                bd=0,
                highlightthickness=0,
            )
            self.log.configure(yscrollcommand=scrollbar.set)
            scrollbar.pack(side="right", fill="y")
            self.log.pack(side="left", fill="both", expand=True)

            self.log.tag_configure("muted", foreground="#64748B")
            self.log.tag_configure("success", foreground="#10B981")
            self.log.tag_configure("warning", foreground="#F59E0B")
            self.log.tag_configure("error", foreground="#EF4444")

            self._append_log("Matchmaking diagnostic engine initialized.", "muted")

        def _auto_detect(self) -> None:
            detected = find_dota2_dir()
            if detected:
                self.dota_dir.set(str(detected))
                folder = detect_mod_folder(detected)
                self.mod_folder.set(folder)
                self._append_log(f"Auto-detected Dota 2 path: {detected}", "success")
                self._append_log(f"Selected mod folder: {folder}", "muted")
            else:
                self._append_log("Dota 2 directory was not automatically detected.", "muted")

        def _browse_dota(self) -> None:
            from tkinter import filedialog, messagebox

            selected = filedialog.askdirectory(title="Select Dota 2 Directory")
            if not selected:
                return
            if not is_dota_directory(selected):
                messagebox.showerror(
                    "Invalid Directory",
                    "The selected folder does not contain game/dota/pak01_dir.vpk.",
                    parent=self.root,
                )
                return
            self.dota_dir.set(selected)
            self.mod_folder.set(detect_mod_folder(selected))
            self._append_log(f"Set Dota 2 directory: {selected}", "success")

        def _rescan_clicked(self) -> None:
            self._refresh_diagnostics(verbose=True)

        def _refresh_diagnostics(self, verbose: bool = False) -> None:
            if self.is_working:
                return

            raw_dota = self.dota_dir.get().strip()
            raw_folder = self.mod_folder.get().strip() or DEFAULT_MOD_FOLDER

            if not raw_dota or not is_dota_directory(raw_dota):
                self.fix_button.configure(state="disabled", cursor="arrow")
                self.restore_button.configure(state="disabled", cursor="arrow")
                self._set_notice("Select a valid Dota 2 installation path.", "warning")
                self.pill_paths.configure(text="UNAVAILABLE", fg=TEXT_MUTED)
                self.pill_sigs.configure(text="UNAVAILABLE", fg=TEXT_MUTED)
                self.pill_vpk.configure(text="UNAVAILABLE", fg=TEXT_MUTED)
                return

            try:
                status = inspect_matchmaking_state(raw_dota, raw_folder)
            except Exception as exc:
                self.fix_button.configure(state="disabled", cursor="arrow")
                self.restore_button.configure(state="disabled", cursor="arrow")
                self._set_notice(str(exc), "error")
                return

            self.fix_button.configure(state="normal", cursor="hand2")
            self.restore_button.configure(state="normal", cursor="hand2")

            if status.branch_patched:
                if status.search_paths_current:
                    self.pill_paths.configure(text=f"MOUNTED ({status.mod_folder})", fg=SUCCESS)
                else:
                    self.pill_paths.configure(text="OUTDATED", fg=WARNING)
            else:
                self.pill_paths.configure(text="VANILLA", fg=TEXT_MUTED)

            if not status.signatures_exists:
                self.pill_sigs.configure(text="N/A (PLATFORM)", fg=TEXT_MUTED)
            elif status.signatures_valid:
                self.pill_sigs.configure(
                    text="SIGNED" if status.branch_patched else "CLEAN",
                    fg=SUCCESS,
                )
            else:
                self.pill_sigs.configure(text="MISMATCH", fg=ERROR)

            if status.mod_vpk_exists:
                self.pill_vpk.configure(text="PRESENT", fg=SUCCESS)
            else:
                self.pill_vpk.configure(text="MISSING", fg=WARNING)

            if status.state_code == "ready_modded":
                self._set_notice(status.summary, "ready")
            elif status.state_code == "ready_vanilla":
                self._set_notice(status.summary, "warning")
            else:
                self._set_notice(status.summary, "error")

            if verbose:
                tag = "success" if status.healthy_for_matchmaking else "warning"
                self._append_log(f"Status [{status.state_code}]: {status.summary}", tag)

        def _set_notice(self, message: str, kind: str) -> None:
            colors = {
                "ready": (SUCCESS_BG, SUCCESS, "✓"),
                "warning": (WARNING_BG, WARNING, "!"),
                "error": (ERROR_BG, ERROR, "×"),
                "working": ("#0F2942", "#38BDF8", "↻"),
            }
            background, foreground, icon = colors[kind]
            self.notice.configure(bg=background)
            self.notice_icon.configure(text=icon, bg=background, fg=foreground)
            self.status_label.configure(text=message, bg=background, fg=foreground)

        def _append_log(self, message: str, tag: str | None = None) -> None:
            self.log.configure(state="normal")
            self.log.insert("end", f"> {message}\n", tag or "")
            self.log.configure(state="disabled")
            self.log.see("end")

        def _clear_log(self) -> None:
            self.log.configure(state="normal")
            self.log.delete("1.0", "end")
            self.log.configure(state="disabled")

        def _start_fix(self) -> None:
            from tkinter import messagebox

            dota = Path(self.dota_dir.get().strip())
            folder = self.mod_folder.get().strip() or DEFAULT_MOD_FOLDER

            if not is_dota_directory(dota):
                messagebox.showerror(
                    "Invalid Directory",
                    "Select a valid Dota 2 directory before running Fix Matchmaking.",
                    parent=self.root,
                )
                return

            self._begin_worker(
                steps=4,
                notice="Repairing SearchPaths and signing dota.signatures...",
                target=self._fix_worker,
                args=(dota, folder, self.backup.get(), self.force_close.get()),
            )

        def _start_restore(self) -> None:
            from tkinter import messagebox

            dota = Path(self.dota_dir.get().strip())
            folder = self.mod_folder.get().strip() or DEFAULT_MOD_FOLDER

            if not is_dota_directory(dota):
                messagebox.showerror(
                    "Invalid Directory",
                    "Select a valid Dota 2 directory before restoring vanilla files.",
                    parent=self.root,
                )
                return

            if not messagebox.askyesno(
                "Confirm Restore Vanilla",
                "Remove custom mod SearchPaths and signature overrides?\n\n"
                "Your mod VPK files will NOT be deleted, only unmounted so Dota 2 runs clean vanilla.",
                icon="warning",
                parent=self.root,
            ):
                return

            self._begin_worker(
                steps=3,
                notice="Restoring clean vanilla gameinfo and dota.signatures...",
                target=self._restore_worker,
                args=(dota, folder, self.force_close.get()),
            )

        def _begin_worker(self, *, steps: int, notice: str, target, args: tuple) -> None:
            self._clear_log()
            self.is_working = True
            self.total_steps = steps

            self.fix_button.configure(state="disabled", cursor="arrow")
            self.restore_button.configure(state="disabled", cursor="arrow")
            self.progress.configure(maximum=steps, value=0)
            self.progress_text.configure(text=f"0 / {steps}")
            self._set_notice(notice, "working")

            threading.Thread(target=target, args=args, daemon=True).start()

        def _fix_worker(
            self,
            dota: Path,
            folder: str,
            backup: bool,
            force_close: bool,
        ) -> None:
            try:
                result = fix_matchmaking(
                    dota,
                    mod_folder=folder,
                    create_backup=backup,
                    force_close_dota=force_close,
                    log=lambda msg: self.events.put(("log", msg)),
                )
                self.events.put(("done", result))
            except Exception as exc:
                self.events.put(("error", (exc, traceback.format_exc())))

        def _restore_worker(self, dota: Path, folder: str, force_close: bool) -> None:
            try:
                result = restore_vanilla_matchmaking(
                    dota,
                    mod_folder=folder,
                    force_close_dota=force_close,
                    log=lambda msg: self.events.put(("log", msg)),
                )
                self.events.put(("done", result))
            except Exception as exc:
                self.events.put(("error", (exc, traceback.format_exc())))

        def _handle_log(self, message: str) -> None:
            marker = f"/{self.total_steps}]"
            if message.startswith("[") and marker in message:
                try:
                    step = int(message[1 : message.index("/")])
                    self.progress.configure(value=step)
                    self.progress_text.configure(text=f"{step} / {self.total_steps}")
                except ValueError:
                    pass

            self._append_log(
                message,
                "success" if message.startswith("DONE") else None,
            )

        def _finish_operation(self, result: MatchmakingResult, messagebox) -> None:
            self.is_working = False
            self.progress.configure(value=self.total_steps)
            self.progress_text.configure(text=f"{self.total_steps} / {self.total_steps}")
            self._refresh_diagnostics()

            if result.action == "fix":
                details = (
                    f"Matchmaking repaired and signed for '{result.mod_folder}'.\n\n"
                    f"Branch SHA1: {result.branch_hashes.sha1[:16]}...\n"
                    f"Branch CRC : {result.branch_hashes.crc32}\n"
                    f"Mod Folder : {result.mod_directory}"
                )
                if not result.status.mod_vpk_exists:
                    details += (
                        "\n\nNote: pak01_dir.vpk was not found inside the mod folder yet. "
                        "Run Dota 2 Mod Updater to install your VPK."
                    )
                messagebox.showinfo("Matchmaking Fixed", details, parent=self.root)
            else:
                details = (
                    "Restored clean vanilla Dota 2 matchmaking files.\n\n"
                    f"Branch SHA1: {result.branch_hashes.sha1[:16]}...\n"
                    f"Branch CRC : {result.branch_hashes.crc32}"
                )
                messagebox.showinfo("Vanilla Restored", details, parent=self.root)

        def _fail_operation(self, exc: Exception, trace: str, messagebox) -> None:
            self.is_working = False
            self._append_log(f"ERROR: {exc}", "error")
            self._append_log(trace, "error")
            self._refresh_diagnostics()
            self._set_notice("Operation failed. Inspect console log for details.", "error")
            messagebox.showerror("Operation Failed", str(exc), parent=self.root)

        def _drain_events(self, messagebox) -> None:
            try:
                while True:
                    event, payload = self.events.get_nowait()
                    if event == "log":
                        self._handle_log(str(payload))
                    elif event == "done":
                        self._finish_operation(payload, messagebox)  # type: ignore[arg-type]
                    elif event == "error":
                        exc, trace = payload  # type: ignore[misc]
                        self._fail_operation(exc, trace, messagebox)
            except queue.Empty:
                pass
            self.root.after(100, lambda: self._drain_events(messagebox))

    root = tk.Tk()
    MatchmakingApp(root)
    root.mainloop()
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args:
        return cli_main(args)
    return gui_main()


if __name__ == "__main__":
    raise SystemExit(main())
