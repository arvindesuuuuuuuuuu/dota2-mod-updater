from __future__ import annotations

import queue
import threading
import traceback
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext

from . import __version__
from .paths import find_dota2_dir, is_dota_directory
from .updater import update_mod_vpk


BACKGROUND = "#1a1a2e"
PANEL = "#16213e"
ACCENT = "#e94560"
TEXT = "#e0e0e0"
SUCCESS = "#00cc66"
ERROR = "#ff6666"


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.events: queue.Queue[tuple[str, object]] = queue.Queue()
        self.dota_dir = tk.StringVar()
        self.mod_vpk = tk.StringVar()
        self.backup = tk.BooleanVar(value=True)

        root.title(f"D2Thoughts Mod Updater v{__version__}")
        root.geometry("760x650")
        root.minsize(680, 560)
        root.configure(bg=BACKGROUND)
        self._build()
        self._auto_detect()
        root.after(100, self._drain_events)

    def _build(self) -> None:
        tk.Label(
            self.root,
            text="D2Thoughts Mod Updater",
            bg=BACKGROUND,
            fg=ACCENT,
            font=("Segoe UI", 20, "bold"),
        ).pack(pady=(18, 3))
        tk.Label(
            self.root,
            text="Merge current Dota 2 item definitions into a modded VPK",
            bg=BACKGROUND,
            fg=TEXT,
        ).pack(pady=(0, 15))

        panel = tk.Frame(self.root, bg=PANEL, padx=14, pady=14)
        panel.pack(fill="x", padx=20)
        self._path_row(panel, 0, "Dota 2 directory", self.dota_dir, self._browse_dota)
        self._path_row(panel, 1, "Modded VPK", self.mod_vpk, self._browse_vpk)
        tk.Checkbutton(
            panel,
            text="Create .bak copy before replacing the mod",
            variable=self.backup,
            bg=PANEL,
            fg=TEXT,
            activebackground=PANEL,
            activeforeground=TEXT,
            selectcolor=BACKGROUND,
        ).grid(row=2, column=1, sticky="w", pady=(8, 0))
        panel.columnconfigure(1, weight=1)

        self.status = tk.Label(self.root, text="Ready", bg=BACKGROUND, fg=TEXT)
        self.status.pack(pady=(12, 5))
        self.update_button = tk.Button(
            self.root,
            text="UPDATE VPK",
            command=self._start_update,
            bg=ACCENT,
            fg="white",
            activebackground="#c93650",
            activeforeground="white",
            relief="flat",
            cursor="hand2",
            padx=28,
            pady=9,
            font=("Segoe UI", 11, "bold"),
        )
        self.update_button.pack(pady=(0, 12))
        self.log = scrolledtext.ScrolledText(
            self.root,
            height=20,
            bg="#0a0a1a",
            fg="#00ff88",
            insertbackground="white",
            wrap="word",
            font=("Consolas", 9),
        )
        self.log.pack(fill="both", expand=True, padx=20, pady=(0, 20))

    @staticmethod
    def _path_row(parent: tk.Widget, row: int, label: str, variable: tk.StringVar, command) -> None:
        tk.Label(parent, text=label + ":", bg=PANEL, fg=TEXT, anchor="w").grid(
            row=row, column=0, sticky="w", padx=(0, 10), pady=5
        )
        tk.Entry(parent, textvariable=variable, state="readonly", readonlybackground="#0f3460", fg="white").grid(
            row=row, column=1, sticky="ew", pady=5
        )
        tk.Button(parent, text="Browse", command=command, relief="flat", cursor="hand2").grid(
            row=row, column=2, padx=(10, 0), pady=5
        )

    def _auto_detect(self) -> None:
        detected = find_dota2_dir()
        if detected:
            self.dota_dir.set(str(detected))
            self.status.configure(text=f"Dota 2 detected: {detected}", fg=SUCCESS)
        else:
            self.status.configure(text="Dota 2 not found; select its directory manually.", fg=ERROR)

    def _browse_dota(self) -> None:
        selected = filedialog.askdirectory(title="Select your Dota 2 beta directory")
        if selected:
            if not is_dota_directory(selected):
                messagebox.showerror("Invalid directory", "pak01_dir.vpk was not found under game/dota.")
                return
            self.dota_dir.set(selected)
            self.status.configure(text=f"Dota 2 set: {selected}", fg=SUCCESS)

    def _browse_vpk(self) -> None:
        selected = filedialog.askopenfilename(
            title="Select your modded VPK",
            filetypes=(("VPK files", "*.vpk"), ("All files", "*.*")),
        )
        if selected:
            self.mod_vpk.set(selected)

    def _append_log(self, message: str) -> None:
        self.log.insert("end", message + "\n")
        self.log.see("end")

    def _start_update(self) -> None:
        dota = Path(self.dota_dir.get())
        mod = Path(self.mod_vpk.get())
        if not is_dota_directory(dota):
            messagebox.showerror("Missing Dota 2", "Select a valid Dota 2 beta directory first.")
            return
        if not mod.is_file():
            messagebox.showerror("Missing mod", "Select your modded VPK first.")
            return
        if not messagebox.askyesno("Confirm update", f"Update this VPK in place?\n\n{mod}"):
            return

        self.log.delete("1.0", "end")
        self.update_button.configure(state="disabled")
        self.status.configure(text="Working...", fg=TEXT)
        threading.Thread(
            target=self._worker,
            args=(dota, mod, self.backup.get()),
            daemon=True,
        ).start()

    def _worker(self, dota: Path, mod: Path, backup: bool) -> None:
        try:
            result = update_mod_vpk(
                dota,
                mod,
                create_backup=backup,
                log=lambda message: self.events.put(("log", message)),
            )
            self.events.put(("done", result))
        except Exception as exc:  # Display full diagnostics in the log for custom builds.
            self.events.put(("error", (exc, traceback.format_exc())))

    def _drain_events(self) -> None:
        try:
            while True:
                event, payload = self.events.get_nowait()
                if event == "log":
                    self._append_log(str(payload))
                elif event == "done":
                    self.update_button.configure(state="normal")
                    self.status.configure(text="Update complete", fg=SUCCESS)
                    messagebox.showinfo("Done", "VPK updated successfully.")
                elif event == "error":
                    exc, trace = payload
                    self._append_log("ERROR: " + str(exc))
                    self._append_log(trace)
                    self.update_button.configure(state="normal")
                    self.status.configure(text="Update failed", fg=ERROR)
                    messagebox.showerror("Update failed", str(exc))
        except queue.Empty:
            pass
        self.root.after(100, self._drain_events)


def main() -> None:
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()

