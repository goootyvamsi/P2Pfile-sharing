"""Send Files page, Received Files page, live transfer rows, incoming-file dialog."""
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import config
from gui.theme import (BasePage, C, FONT, card, header, make_tree, open_folder, show_in_folder, status_color)
from transfer import FINAL_STATUSES
from transfer.integrity import format_size


class TransferRow(ttk.Frame):
    def __init__(self, parent, app, info):
        super().__init__(parent, style="Row.TFrame", padding=(14, 10))
        self.app, self.uid, self._t0 = app, info.uid, None
        top = ttk.Frame(self, style="Row.TFrame")
        top.pack(fill="x")
        self.title = ttk.Label(top, style="Row.TLabel", font=(FONT, 10, "bold"))
        self.title.pack(side="left")
        self.status = ttk.Label(top, style="Row.TLabel", font=(FONT, 10, "bold"))
        self.status.pack(side="right")
        self.bar = ttk.Progressbar(self, maximum=100, style="Horizontal.TProgressbar")
        self.bar.pack(fill="x", pady=(8, 4))
        bottom = ttk.Frame(self, style="Row.TFrame")
        bottom.pack(fill="x")
        self.detail = ttk.Label(bottom, style="RowMuted.TLabel")
        self.detail.pack(side="left")
        self.cancel = ttk.Button(bottom, text="Cancel", padding=(10, 3), command=lambda: app.manager.cancel_transfer(self.uid))
        self.cancel.pack(side="right")
        self.final = False

    def update_info(self, info):
        arrow = "↑ Sending" if info.direction == "Sent" else "↓ Receiving"
        self.title.configure(text=f"{arrow}   {info.name}")
        self.status.configure(text=info.status, foreground=status_color(info.status))
        total = max(info.size, 1)
        done = info.size if info.status == "Completed" else info.done
        self.bar["value"] = min(100.0, done * 100.0 / total) if info.size or info.status == "Completed" else 0
        if info.status == "Transferring" and self._t0 is None:
            self._t0 = time.monotonic()
        speed = ""
        if self._t0 and info.status == "Transferring" and info.done:
            speed = f" · {format_size(info.done / max(0.001, time.monotonic() - self._t0))}/s"
        who = f"{'to' if info.direction == 'Sent' else 'from'} {info.peer_name} ({info.peer_ip})"
        text = f"{format_size(done)} of {format_size(info.size)}{speed} · {who}"
        if info.error:
            text += f" · {info.error}"
        self.detail.configure(text=text)
        if info.status in FINAL_STATUSES and not self.final:
            self.final = True
            self.cancel.pack_forget()
            self.bar.configure(style={"Completed": "Ok.Horizontal.TProgressbar", "Failed": "Bad.Horizontal.TProgressbar"}
                               .get(info.status, "Horizontal.TProgressbar"))


class ActiveTransfersView(ttk.Frame):
    """Scrollable list of live transfers for one direction ('Sent' or 'Received')."""

    def __init__(self, parent, app, direction, height=200):
        super().__init__(parent, style="Card.TFrame")
        self.app, self.direction, self.rows = app, direction, {}
        self.canvas = tk.Canvas(self, bg=C["card"], highlightthickness=0, height=height)
        sb = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=sb.set)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        sb.grid(row=0, column=1, sticky="ns")
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.inner = ttk.Frame(self.canvas, style="Card.TFrame")
        win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(win, width=e.width))
        self.canvas.bind("<Enter>", lambda e: self.canvas.bind_all("<MouseWheel>", self._wheel))
        self.canvas.bind("<Leave>", lambda e: self.canvas.unbind_all("<MouseWheel>"))
        self.empty = ttk.Label(self.inner, text="No transfers yet.", style="CardMuted.TLabel")
        self.empty.pack(pady=18)

    def _wheel(self, e):
        self.canvas.yview_scroll(int(-e.delta / 120), "units")

    def on_update(self, info):
        if info.direction != self.direction:
            return
        row = self.rows.get(info.uid)
        if row is None:
            self.empty.pack_forget()
            row = self.rows[info.uid] = TransferRow(self.inner, self.app, info)
            row.pack(fill="x", padx=4, pady=4)
        row.update_info(info)

    def clear_finished(self):
        for uid, row in list(self.rows.items()):
            if row.final:
                row.destroy()
                del self.rows[uid]
        if not self.rows:
            self.empty.pack(pady=18)


class SendPage(BasePage):
    def __init__(self, parent, app):
        super().__init__(parent, app)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(3, weight=1)
        self.files, self._conns = [], {}
        header(self, "Send Files", "Pick a connected peer, add files, and send - the receiver must approve each file").grid(
            row=0, column=0, sticky="w", pady=(0, 14))
        c = card(self)
        c.grid(row=1, column=0, sticky="ew")
        c.columnconfigure(1, weight=1)
        ttk.Label(c, text="Send to", style="Card.TLabel").grid(row=0, column=0, sticky="w")
        self.peer = ttk.Combobox(c, state="readonly", width=44)
        self.peer.grid(row=0, column=1, sticky="w", padx=12)
        ttk.Button(c, text="Add files…", command=self._add).grid(row=0, column=2, padx=4)
        ttk.Button(c, text="Clear", command=self._clear).grid(row=0, column=3)
        frame, self.tree = make_tree(c, [("name", "File", 380, "w"), ("size", "Size", 90, "e"), ("path", "Location", 300, "w")], height=4)
        frame.grid(row=1, column=0, columnspan=4, sticky="ew", pady=(12, 8))
        self.total = ttk.Label(c, text="No files selected", style="CardMuted.TLabel")
        self.total.grid(row=2, column=0, columnspan=2, sticky="w")
        ttk.Button(c, text="Send", style="Accent.TButton", command=self._send).grid(row=2, column=3, sticky="e")

        top = ttk.Frame(self)
        top.grid(row=2, column=0, sticky="ew", pady=(14, 6))
        ttk.Label(top, text="Outgoing transfers", font=(FONT, 12, "bold")).pack(side="left")
        ttk.Button(top, text="Clear finished", padding=(10, 4), command=lambda: self.view.clear_finished()).pack(side="right")
        self.view = ActiveTransfersView(self, app, "Sent")
        self.view.grid(row=3, column=0, sticky="nsew")

    def refresh(self):
        self._conns = {f"{c.username}  —  {c.ip}:{c.listen_port or '?'}": c for c in self.app.manager.connections()}
        names = list(self._conns)
        self.peer["values"] = names
        if self.peer.get() not in self._conns:
            self.peer.set(names[0] if names else "")

    def select_peer(self, conn):
        self.refresh()
        for name, c in self._conns.items():
            if c is conn:
                self.peer.set(name)

    def on_event(self, name, **kw):
        if name == "peers_changed":
            self.refresh()
        elif name == "transfer_update":
            self.view.on_update(kw["info"])

    def _add(self):
        paths = filedialog.askopenfilenames(parent=self, title="Choose files to send")
        for p in paths:
            if p not in self.files:
                self.files.append(p)
        self._redraw()

    def _clear(self):
        self.files.clear()
        self._redraw()

    def _redraw(self):
        self.tree.delete(*self.tree.get_children())
        total = 0
        for p in self.files:
            try:
                size = Path(p).stat().st_size
            except OSError:
                size = 0
            total += size
            self.tree.insert("", "end", values=(Path(p).name, format_size(size), str(Path(p).parent)))
        self.total.configure(text=f"{len(self.files)} file(s) · {format_size(total)}" if self.files else "No files selected")

    def _send(self):
        conn = self._conns.get(self.peer.get())
        if not conn or conn.closed.is_set():
            return messagebox.showwarning("No peer", "Connect to a peer first (Connect to Peer / Available Peers).", parent=self)
        if not self.files:
            return messagebox.showinfo("No files", "Add at least one file first.", parent=self)
        self.app.manager.send_files(conn, list(self.files))
        self.files.clear()
        self._redraw()


class ReceivedPage(BasePage):
    def __init__(self, parent, app):
        super().__init__(parent, app)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(4, weight=1)
        header(self, "Received Files", "Files other peers sent to you (verified with SHA-256)").grid(row=0, column=0, sticky="w", pady=(0, 14))
        c = card(self, padding=(18, 12))
        c.grid(row=1, column=0, sticky="ew")
        c.columnconfigure(1, weight=1)
        ttk.Label(c, text="Save folder", style="CardMuted.TLabel").grid(row=0, column=0, sticky="w")
        self.folder = ttk.Label(c, text="", style="Card.TLabel")
        self.folder.grid(row=0, column=1, sticky="w", padx=12)
        ttk.Button(c, text="Open folder", command=lambda: open_folder(self.app.manager.download_dir)).grid(row=0, column=2, padx=4)
        ttk.Button(c, text="Change…", command=self._change).grid(row=0, column=3)

        top = ttk.Frame(self)
        top.grid(row=2, column=0, sticky="ew", pady=(14, 6))
        ttk.Label(top, text="Incoming transfers", font=(FONT, 12, "bold")).pack(side="left")
        ttk.Button(top, text="Clear finished", padding=(10, 4), command=lambda: self.view.clear_finished()).pack(side="right")
        self.view = ActiveTransfersView(self, app, "Received", height=130)
        self.view.grid(row=3, column=0, sticky="ew")

        c2 = card(self)
        c2.grid(row=4, column=0, sticky="nsew", pady=(14, 0))
        c2.columnconfigure(0, weight=1)
        c2.rowconfigure(1, weight=1)
        ttk.Label(c2, text="Received file log", style="CardHeading.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 8))
        frame, self.tree = make_tree(c2, [
            ("time", "Received", 130, "w"), ("file", "File", 200, "w"), ("from", "From", 100, "w"), ("size", "Size", 80, "e"),
            ("sha", "SHA-256 (verified)", 130, "w"), ("path", "Saved to", 260, "w")], height=6)
        frame.grid(row=1, column=0, sticky="nsew")
        ttk.Button(c2, text="Show selected in folder", command=self._show).grid(row=2, column=0, sticky="w", pady=(10, 0))

    def refresh(self):
        self.folder.configure(text=str(self.app.manager.download_dir))
        self.tree.delete(*self.tree.get_children())
        for r in self.app.db.list_transfers(direction="Received", status="Completed"):
            sha = (r["sha256"] or "")[:16] + "…" if r["sha256"] else ""
            self.tree.insert("", "end", values=(r["finished_at"] or r["started_at"], r["filename"], r["sender"],
                                                format_size(r["size"] or 0), sha, r["saved_path"] or ""))

    def on_event(self, name, **kw):
        if name == "transfer_update":
            self.view.on_update(kw["info"])
        elif name == "history_changed":
            self.refresh_if_visible()

    def _change(self):
        d = filedialog.askdirectory(parent=self, initialdir=str(self.app.manager.download_dir))
        if d:
            self.app.settings["download_dir"] = d
            self.app.settings.save()
            self.refresh()

    def _show(self):
        sel = self.tree.selection()
        if sel and self.tree.set(sel[0], "path"):
            show_in_folder(self.tree.set(sel[0], "path"))


class IncomingOfferDialog(tk.Toplevel):
    """Asks permission before any incoming file is accepted."""

    def __init__(self, app, conn, offer, on_decision):
        super().__init__(app.root)
        self.on_decision, self.dest, self._done = on_decision, str(app.manager.download_dir), False
        self.title("Incoming file")
        self.configure(bg=C["bg"])
        self.resizable(False, False)
        body = ttk.Frame(self, style="Card.TFrame", padding=24)
        body.pack(fill="both", expand=True, padx=12, pady=12)
        ttk.Label(body, text="Incoming file transfer", style="CardHeading.TLabel", font=(FONT, 14, "bold")).grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 14))
        for i, (k, v) in enumerate((("From", f"{offer['peer']}  ({offer['peer_ip']})"), ("File", offer["name"]),
                                    ("Size", format_size(offer["size"])))):
            ttk.Label(body, text=k, style="CardMuted.TLabel").grid(row=i + 1, column=0, sticky="nw", pady=3)
            ttk.Label(body, text=v, style="Card.TLabel", wraplength=360, justify="left").grid(row=i + 1, column=1, sticky="w", padx=14, pady=3)
        ttk.Label(body, text="Save to", style="CardMuted.TLabel").grid(row=4, column=0, sticky="nw", pady=3)
        self.dest_lbl = ttk.Label(body, text=self.dest, style="Card.TLabel", wraplength=360, justify="left")
        self.dest_lbl.grid(row=4, column=1, sticky="w", padx=14, pady=3)
        r = 5
        if Path(offer["name"]).suffix.lower() in config.RISKY_EXTENSIONS:
            ttk.Label(body, wraplength=440, justify="left", foreground=C["warning"], style="Card.TLabel",
                      text="⚠ This file type can run programs. P2P FileShare never opens or runs received files, "
                           "but only accept it if you trust the sender.").grid(row=r, column=0, columnspan=2, sticky="w", pady=(10, 0))
            r += 1
        ttk.Label(body, wraplength=440, justify="left", style="CardMuted.TLabel",
                  text="The file's SHA-256 is checked after transfer. Existing files are never overwritten.").grid(
            row=r, column=0, columnspan=2, sticky="w", pady=(10, 14))
        btns = ttk.Frame(body, style="Card.TFrame")
        btns.grid(row=r + 1, column=0, columnspan=2, sticky="e")
        ttk.Button(btns, text="Reject", style="Danger.TButton", command=self.reject).pack(side="left", padx=4)
        ttk.Button(btns, text="Save to…", command=self._pick).pack(side="left", padx=4)
        ttk.Button(btns, text="Accept", style="Accent.TButton", command=self.accept).pack(side="left", padx=4)
        self.protocol("WM_DELETE_WINDOW", self.reject)
        self.update_idletasks()
        x = app.root.winfo_rootx() + (app.root.winfo_width() - self.winfo_width()) // 2
        y = app.root.winfo_rooty() + (app.root.winfo_height() - self.winfo_height()) // 3
        self.geometry(f"+{max(x, 0)}+{max(y, 0)}")
        self.attributes("-topmost", True)
        self.after(400, lambda: self.attributes("-topmost", False))
        self.bell()

    def _pick(self):
        d = filedialog.askdirectory(parent=self, initialdir=self.dest)
        if d:
            self.dest = d
            self.dest_lbl.configure(text=d)

    def accept(self):
        self._decide(True)

    def reject(self):
        self._decide(False)

    def _decide(self, accept):
        if not self._done:
            self._done = True
            self.on_decision(accept, self.dest)
        self.destroy()
