"""Settings page."""
import os
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import config
from gui.theme import BasePage, card, header


class SettingsPage(BasePage):
    def __init__(self, parent, app):
        super().__init__(parent, app)
        self.columnconfigure(0, weight=1)
        header(self, "Settings", "Identity, network and storage options").grid(row=0, column=0, sticky="w", pady=(0, 14))
        s = app.settings
        self.user = tk.StringVar(value=app.manager.username)
        self.port = tk.StringVar(value=str(s["port"]))
        self.folder = tk.StringVar(value=s["download_dir"])
        self.maxmb = tk.StringVar(value=str(s["max_file_mb"]))
        self.disc = tk.BooleanVar(value=s["discovery"])

        c = card(self)
        c.grid(row=1, column=0, sticky="ew")
        c.columnconfigure(1, weight=1)
        rows = [("Username", self.user, "Shown to peers you connect to (applies to new connections)"),
                ("Listening port (TCP)", self.port, "Restarts the listening service. Default 5050"),
                ("Max incoming file size (MB)", self.maxmb, "Larger offers are rejected automatically")]
        for i, (label, var, hint) in enumerate(rows):
            ttk.Label(c, text=label, style="Card.TLabel").grid(row=i * 2, column=0, sticky="w", pady=(8, 0))
            ttk.Entry(c, textvariable=var, width=30).grid(row=i * 2, column=1, sticky="w", padx=14, pady=(8, 0))
            ttk.Label(c, text=hint, style="CardMuted.TLabel").grid(row=i * 2 + 1, column=1, sticky="w", padx=14)
        ttk.Label(c, text="Save received files to", style="Card.TLabel").grid(row=6, column=0, sticky="w", pady=(8, 0))
        f = ttk.Frame(c, style="Card.TFrame")
        f.grid(row=6, column=1, sticky="ew", padx=14, pady=(8, 0))
        f.columnconfigure(0, weight=1)
        ttk.Entry(f, textvariable=self.folder).grid(row=0, column=0, sticky="ew")
        ttk.Button(f, text="Browse…", command=self._browse).grid(row=0, column=1, padx=(8, 0))
        ttk.Checkbutton(c, text="Auto-discover peers on the LAN (UDP broadcast)", variable=self.disc,
                        style="Card.TCheckbutton").grid(row=7, column=1, sticky="w", padx=14, pady=(14, 0))
        ttk.Button(c, text="Save settings", style="Accent.TButton", command=self._save).grid(row=8, column=1, sticky="w", padx=14, pady=(18, 0))

        sec = card(self)
        sec.grid(row=2, column=0, sticky="ew", pady=(12, 0))
        ttk.Label(sec, text="Security notes", style="CardHeading.TLabel").pack(anchor="w")
        ttk.Label(sec, justify="left", style="CardMuted.TLabel", wraplength=800, text=(
            "•  Transfers are NOT encrypted - anyone on the same network could capture the traffic. Use trusted networks only.\n"
            "•  Integrity IS checked: every file's SHA-256 is verified after transfer and corrupted files are discarded.\n"
            "•  Incoming files always need your approval, never overwrite existing files, and are never opened or executed by this app.\n"
            "•  File names from peers are sanitised, so nothing can be written outside your chosen folder.")).pack(anchor="w", pady=(8, 0))

    def _browse(self):
        d = filedialog.askdirectory(parent=self, initialdir=self.folder.get() or None)
        if d:
            self.folder.set(d)

    def _save(self):
        name = "".join(ch for ch in self.user.get() if ch.isprintable()).strip()[:32]
        try:
            port = int(self.port.get())
            maxmb = int(self.maxmb.get())
            assert 1024 <= port <= 65535 and 1 <= maxmb <= 1_000_000 and name
        except (ValueError, AssertionError):
            return messagebox.showerror("Invalid settings", "Check the values:\n• username must not be empty\n"
                                        "• port must be 1024-65535\n• max file size must be a positive number", parent=self)
        folder = Path(self.folder.get()).expanduser()
        try:
            folder.mkdir(parents=True, exist_ok=True)
            if not os.access(folder, os.W_OK):
                raise OSError("folder is not writable")
        except OSError as e:
            return messagebox.showerror("Invalid folder", f"Cannot use that folder: {e}", parent=self)
        s, m = self.app.settings, self.app.manager
        s["username"], s["port"], s["max_file_mb"] = name, port, maxmb
        s["download_dir"], s["discovery"] = str(folder), bool(self.disc.get())
        s.save()
        m.set_username(name)
        m.set_discovery(bool(self.disc.get()))
        if port != m.port or not m.listening:
            err = m.restart_server(port)
            if err:
                messagebox.showerror("Port unavailable", err, parent=self)
        self.app.refresh_status()
        self.app.toast("Settings saved", "success")
