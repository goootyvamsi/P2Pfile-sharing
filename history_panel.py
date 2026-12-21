"""Transfer history page."""
from tkinter import messagebox, ttk

from gui.theme import BasePage, card, header, make_tree, status_tag
from transfer.integrity import format_size


class HistoryPage(BasePage):
    def __init__(self, parent, app):
        super().__init__(parent, app)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)
        header(self, "Transfer History", "Every file you sent or received, stored locally in SQLite").grid(row=0, column=0, sticky="w", pady=(0, 14))
        c = card(self)
        c.grid(row=1, column=0, sticky="nsew")
        c.columnconfigure(0, weight=1)
        c.rowconfigure(1, weight=1)
        bar = ttk.Frame(c, style="Card.TFrame")
        bar.grid(row=0, column=0, sticky="w", pady=(0, 10))
        ttk.Label(bar, text="Show:", style="CardMuted.TLabel").pack(side="left")
        self.filter = ttk.Combobox(bar, values=["All", "Sent", "Received"], state="readonly", width=10)
        self.filter.set("All")
        self.filter.pack(side="left", padx=8)
        self.filter.bind("<<ComboboxSelected>>", lambda _e: self.refresh())
        ttk.Button(bar, text="Refresh", command=self.refresh).pack(side="left")
        ttk.Button(bar, text="Clear history", style="Danger.TButton", command=self._clear).pack(side="left", padx=8)
        frame, self.tree = make_tree(c, [
            ("time", "Date & time", 140, "w"), ("file", "Filename", 210, "w"), ("sender", "Sender", 100, "w"),
            ("receiver", "Receiver", 100, "w"), ("dir", "Direction", 80, "center"), ("size", "Size", 80, "e"),
            ("status", "Status", 90, "w"), ("detail", "Details", 220, "w")], height=12)
        frame.grid(row=1, column=0, sticky="nsew")

    def refresh(self):
        f = self.filter.get()
        self.tree.delete(*self.tree.get_children())
        for r in self.app.db.list_transfers(direction=None if f == "All" else f):
            self.tree.insert("", "end", tags=(status_tag(r["status"]),), values=(
                r["started_at"], r["filename"], r["sender"], r["receiver"], r["direction"],
                format_size(r["size"] or 0), r["status"], r["detail"] or ""))

    def on_event(self, name, **kw):
        if name == "history_changed":
            self.refresh_if_visible()

    def _clear(self):
        if messagebox.askyesno("Clear history", "Delete all transfer history records?\n(Received files on disk are not touched.)", parent=self):
            self.app.db.clear_history()
            self.app.manager.emit("history_changed")
