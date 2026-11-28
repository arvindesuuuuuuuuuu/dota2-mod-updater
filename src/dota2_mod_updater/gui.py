from __future__ import annotations

import queue
import re
import threading
import traceback
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from .matchmaking import DEFAULT_MOD_FOLDER, fix_matchmaking, is_dota_running
from .paths import find_dota2_dir, is_dota_directory
from .updater import UpdateResult, update_mod_vpk
from .vpk import VPKError, resolve_vpk_directory_path


# -----------------------------------------------------------------------------
# REFINED MODERN DARK THEME COLOR PALETTE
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

SUCCESS = "#10B981"
SUCCESS_BG = "#064E3B"

WARNING = "#F59E0B"
WARNING_BG = "#451A03"

ERROR = "#EF4444"
ERROR_BG = "#451212"

PROGRESS_BG = "#0B0C14"


class App:
    """Enhanced modern desktop UI for the Dota 2 VPK update workflow."""

    def __init__(self, root: tk.Tk):
        self.root = root
        self.events: queue.Queue[tuple[str, object]] = queue.Queue()

        self.dota_dir = tk.StringVar()
        self.mod_vpk = tk.StringVar()
        self.backup = tk.BooleanVar(value=True)
        self.install_mod = tk.BooleanVar(value=True)
        self.repair_matchmaking = tk.BooleanVar(value=False)

        self.is_working = False

        root.title("Dota 2 Mod Updater")
        root.geometry("780x680")
        root.minsize(780, 680)
        root.maxsize(780, 680)
        root.resizable(False, False)
        root.configure(bg=BG)

        self._configure_styles()
        self._build()
        self._auto_detect()
        self._refresh_selection_state()

        root.after(100, self._drain_events)

    # ------------------------------------------------------------------
    # Styling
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

    # ------------------------------------------------------------------
    # Layout Construction
    # ------------------------------------------------------------------
    def _build(self) -> None:
        container = tk.Frame(self.root, bg=BG, padx=20, pady=20)
        container.pack(fill="both", expand=True)

        self._build_header(container)
        self._build_source_card(container)
        self._build_action_area(container)
        self._build_console(container)

    def _build_header(self, parent: tk.Widget) -> None:
        header = tk.Frame(parent, bg=BG)
        header.pack(fill="x", pady=(0, 16))

        title_area = tk.Frame(header, bg=BG)
        title_area.pack(side="left")

        tk.Label(
            title_area,
            text="Dota 2 Mod Updater",
            bg=BG,
            fg=TEXT,
            font=("Segoe UI", 16, "bold"),
        ).pack(anchor="w")

        tk.Label(
            title_area,
            text="Update custom VPK archives against current Dota 2 game files.",
            bg=BG,
            fg=TEXT_MUTED,
            font=("Segoe UI", 9),
        ).pack(anchor="w", pady=(2, 0))

    def _build_source_card(self, parent: tk.Widget) -> None:
        card = tk.Frame(
            parent,
            bg=SURFACE_CARD,
            padx=18,
            pady=16,
            highlightbackground=BORDER,
            highlightthickness=1,
        )
        card.pack(fill="x")

        header = tk.Frame(card, bg=SURFACE_CARD)
        header.pack(fill="x", pady=(0, 12))

        tk.Label(
            header,
            text="Source Directories",
            bg=SURFACE_CARD,
            fg=TEXT,
            font=("Segoe UI", 10, "bold"),
        ).pack(side="left")

        tk.Label(
            header,
            text="LOCAL ENVIROMENT",
            bg=SUCCESS_BG,
            fg=SUCCESS,
            padx=8,
            pady=2,
            font=("Segoe UI", 7, "bold"),
        ).pack(side="right")

        self.dota_entry = self._path_row(
            card,
            label="Dota 2 Installation Directory",
            variable=self.dota_dir,
            button_text="Browse",
            command=self._browse_dota,
        )

        self.mod_entry = self._path_row(
            card,
            label="Target Mod VPK Archive",
            variable=self.mod_vpk,
            button_text="Browse",
            command=self._browse_vpk,
            top_pad=12,
        )

    def _path_row(
        self,
        parent: tk.Widget,
        *,
        label: str,
        variable: tk.StringVar,
        button_text: str,
        command,
        top_pad: int = 0,
    ) -> tk.Entry:
        wrapper = tk.Frame(parent, bg=SURFACE_CARD)
        wrapper.pack(fill="x", pady=(top_pad, 0))

        tk.Label(
            wrapper,
            text=label,
            bg=SURFACE_CARD,
            fg=TEXT_MUTED,
            font=("Segoe UI", 8, "bold"),
        ).pack(anchor="w", pady=(0, 4))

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
            relief="flat",
            bd=0,
            font=("Consolas", 9),
        )
        entry.pack(fill="x", padx=10, pady=7)

        btn = tk.Button(
            row,
            text=button_text,
            command=command,
            bg=BLUE,
            fg=TEXT,
            activebackground=BLUE_HOVER,
            activeforeground=TEXT,
            relief="flat",
            bd=0,
            width=10,
            pady=6,
            cursor="hand2",
            font=("Segoe UI", 8, "bold"),
        )
        btn.pack(side="left", padx=(8, 0))

        # Focus state bindings for field
        entry.bind("<FocusIn>", lambda e: field_shell.configure(highlightbackground=BORDER_FOCUS))
        entry.bind("<FocusOut>", lambda e: field_shell.configure(highlightbackground=BORDER))

        return entry

    def _build_action_area(self, parent: tk.Widget) -> None:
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
            width=230,
            padx=16,
            pady=14,
            highlightbackground=BORDER,
            highlightthickness=1,
        )
        right.pack(side="right", fill="y", padx=(12, 0))
        right.pack_propagate(False)

        # Status Frame
        tk.Label(
            left,
            text="Execution Status",
            bg=SURFACE_CARD,
            fg=TEXT,
            font=("Segoe UI", 10, "bold"),
        ).pack(anchor="w")

        self.notice = tk.Frame(
            left,
            bg=WARNING_BG,
            padx=10,
            pady=8,
        )
        self.notice.pack(fill="x", pady=(10, 12))

        self.notice_icon = tk.Label(
            self.notice,
            text="!",
            bg=WARNING_BG,
            fg=WARNING,
            font=("Segoe UI", 9, "bold"),
        )
        self.notice_icon.pack(side="left", padx=(0, 8))

        self.status = tk.Label(
            self.notice,
            text="Checking Dota 2 installation path...",
            bg=WARNING_BG,
            fg=WARNING,
            anchor="w",
            justify="left",
            font=("Segoe UI", 8, "bold"),
        )
        self.status.pack(side="left", fill="x", expand=True)

        # Progress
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
            text="0 / 5",
            bg=SURFACE_CARD,
            fg=TEXT_MUTED,
            font=("Consolas", 8, "bold"),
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

        # Options Control
        tk.Label(
            right,
            text="Configuration",
            bg=SURFACE_CARD,
            fg=TEXT,
            font=("Segoe UI", 10, "bold"),
        ).pack(anchor="w")

        self.backup_check = self._option_check(
            right,
            text="Create backup (.bak)",
            variable=self.backup,
        )
        self.backup_check.pack(anchor="w", pady=(10, 2))

        self.install_check = self._option_check(
            right,
            text="Auto-install to Dota 2",
            variable=self.install_mod,
        )
        self.install_check.pack(anchor="w", pady=2)

        self.matchmaking_check = self._option_check(
            right,
            text="Fix Matchmaking",
            variable=self.repair_matchmaking,
        )
        self.matchmaking_check.pack(anchor="w", pady=2)

        tk.Frame(right, bg=BORDER, height=1).pack(fill="x", pady=(8, 8))

        self.update_button = tk.Button(
            right,
            text="UPDATE VPK",
            command=self._start_update,
            bg=ACCENT,
            fg="white",
            activebackground=ACCENT_HOVER,
            activeforeground="white",
            disabledforeground="#64748B",
            relief="flat",
            bd=0,
            pady=9,
            cursor="hand2",
            font=("Segoe UI", 9, "bold"),
        )
        self.update_button.pack(fill="x")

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
            fg=TEXT_MUTED,
            activebackground=SURFACE_CARD,
            activeforeground=TEXT,
            selectcolor=FIELD_BG,
            highlightthickness=0,
            bd=0,
            cursor="hand2",
            font=("Segoe UI", 8),
        )

    def _build_console(self, parent: tk.Widget) -> None:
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
        self.log.tag_configure("error", foreground="#EF4444")

        self._append_log("System initialized. Awaiting input target...", "muted")

    # ------------------------------------------------------------------
    # Updater Logic Handlers
    # ------------------------------------------------------------------
    def _auto_detect(self) -> None:
        detected = find_dota2_dir()

        if detected:
            self.dota_dir.set(str(detected))
            self._append_log(f"Auto-detected Dota 2 path: {detected}", "success")
        else:
            self._append_log("Dota 2 installation could not be automatically located.", "muted")

    def _browse_dota(self) -> None:
        selected = filedialog.askdirectory(
            title="Select Dota 2 Directory"
        )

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
        self._append_log(f"Set game directory: {selected}", "success")
        self._refresh_selection_state()

    def _browse_vpk(self) -> None:
        selected = filedialog.askopenfilename(
            title="Select Mod Archive",
            filetypes=(
                ("Valve Package", "*.vpk"),
                ("All Files", "*.*"),
            ),
        )

        if selected:
            try:
                archive_path = resolve_vpk_directory_path(selected)
            except VPKError as exc:
                messagebox.showerror("Invalid VPK Selection", str(exc), parent=self.root)
                return

            self.mod_vpk.set(str(archive_path))
            if archive_path != Path(selected):
                self._append_log(
                    f"Selected a numbered data part; using its directory archive: {archive_path}",
                    "success",
                )
            else:
                self._append_log(f"Set target mod VPK: {archive_path}", "success")
            self._refresh_selection_state()

    def _refresh_selection_state(self) -> None:
        dota_ready = is_dota_directory(self.dota_dir.get())
        mod_ready = Path(self.mod_vpk.get()).is_file()

        if self.is_working:
            return

        if dota_ready and mod_ready:
            self.update_button.configure(
                state="normal",
                cursor="hand2",
                text="UPDATE VPK",
            )
            self._set_notice(
                "Ready to process VPK update.",
                "ready",
            )

        elif dota_ready:
            self.update_button.configure(
                state="disabled",
                cursor="arrow",
                text="UPDATE VPK",
            )
            self._set_notice(
                "Dota 2 verified. Select target mod VPK to continue.",
                "ready",
            )

        else:
            self.update_button.configure(
                state="disabled",
                cursor="arrow",
                text="UPDATE VPK",
            )
            self._set_notice(
                "Select a valid Dota 2 installation path.",
                "warning",
            )

    def _set_notice(self, message: str, kind: str) -> None:
        colors = {
            "ready": (SUCCESS_BG, SUCCESS, "✓"),
            "warning": (WARNING_BG, WARNING, "!"),
            "error": (ERROR_BG, ERROR, "×"),
            "working": ("#0F2942", "#38BDF8", "↻"),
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
        dota = Path(self.dota_dir.get())
        mod = Path(self.mod_vpk.get())

        if not is_dota_directory(dota) or not mod.is_file():
            self._refresh_selection_state()

            messagebox.showerror(
                "Missing Files",
                "Ensure valid paths are set for both Dota 2 and the mod archive.",
                parent=self.root,
            )
            return

        if self.repair_matchmaking.get() and is_dota_running():
            messagebox.showerror(
                "Close Dota 2",
                "Close Dota 2 before updating the VPK and repairing matchmaking configuration.",
                parent=self.root,
            )
            return

        backup_note = (
            "A .bak backup file will be generated."
            if self.backup.get()
            else "No backup file will be created."
        )

        install_note = (
            "The modified archive will be installed directly into Dota 2."
            if self.install_mod.get()
            else "The modified archive will not be auto-installed."
        )
        matchmaking_note = (
            "Matchmaking configuration will be repaired after the VPK update."
            if self.repair_matchmaking.get()
            else "Matchmaking configuration will not be changed."
        )

        if not messagebox.askyesno(
            "Confirm Update Process",
            f"The selected archive will be rebuilt:\n\n"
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

        self.update_button.configure(
            state="disabled",
            text="PROCESSING...",
            cursor="arrow",
        )

        total_steps = 9 if self.repair_matchmaking.get() else 5
        self.progress.configure(value=0, maximum=total_steps)
        self.progress_text.configure(text=f"0 / {total_steps}")

        self._set_notice(
            "Updating VPK and matchmaking configuration..."
            if self.repair_matchmaking.get()
            else "Rebuilding archive... Please leave the application open.",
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
            self.events.put(
                ("error", (exc, traceback.format_exc()))
            )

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

        self.update_button.configure(
            state="normal",
            text="UPDATE AGAIN",
            cursor="hand2",
        )

        self._set_notice(
            f"Completed · {result.files_written} files processed.",
            "ready",
        )

        details = (
            f"Successfully updated {result.output_path.name}.\n\n"
            f"Patched entries: {result.merge.patched}\n"
            f"Added entries: {result.merge.added}\n"
            f"Total written: {result.files_written}"
        )

        if result.backup_path:
            details += f"\n\nBackup Location: {result.backup_path.name}"

        if result.install_path:
            details += f"\n\nInstalled Path:\n{result.install_path}"

        if matchmaking_fixed:
            details += "\n\nMatchmaking configuration repaired."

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

        self._append_log(
            "ERROR: " + str(exc),
            "error",
        )
        self._append_log(
            trace,
            "error",
        )

        self.update_button.configure(
            state="normal",
            text="RETRY PROCESS",
            cursor="hand2",
        )

        self._set_notice(
            "Update failed. Check activity console output.",
            "error",
        )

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

        self.root.after(
            100,
            self._drain_events,
        )


def main() -> None:
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
