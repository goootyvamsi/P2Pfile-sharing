"""Main window: sidebar navigation, page switching, thread-safe event pump."""
import queue
import threading
import tkinter as tk
import traceback
from tkinter import messagebox, ttk

import config
from gui.dashboard import DashboardPage
from gui.history_panel import HistoryPage
from gui.peer_panel import ConnectPage, PeersPage
from gui.settings_panel import SettingsPage
from gui.theme import C, FONT, setup_theme
from gui.transfer_panel import IncomingOfferDialog, ReceivedPage, SendPage
from networking.server import PeerManager

PAGES = [
    ("dashboard", "◈   Dashboard", DashboardPage),
    ("connect", "⇄   Connect to Peer", ConnectPage),
    ("peers", "◉   Available Peers", PeersPage),
    ("send", "⇪   Send Files", SendPage),
    ("received", "⇩   Received Files", ReceivedPage),
    ("history", "☰   Transfer History", HistoryPage),
    ("settings", "⚙   Settings", SettingsPage),
]


class App:
    def __init__(self, root, settings, db):
        self.root, self.settings, self.db = root, settings, db
        self.events = queue.Queue()
        self._toast, self._toast_after, self._dialogs = None, None, {}
        setup_theme(root)
        root.title(f"{config.APP_NAME}  -  peer-to-peer file sharing")
        root.geometry("1180x740")
        root.minsize(980, 640)
        root.columnconfigure(1, weight=1)
        root.rowconfigure(0, weight=1)

        self.manager = PeerManager(settings, db, self.post)
        self._build_sidebar()
        self.content = ttk.Frame(root)
        self.content.grid(row=0, column=1, sticky="nsew")
        self.content.columnconfigure(0, weight=1)
        self.content.rowconfigure(0, weight=1)
        self.pages = {}
        for key, _label, cls in PAGES:
            page = cls(self.content, self)
            page.grid(row=0, column=0, sticky="nsew")
            page.grid_remove()
            self.pages[key] = page
        self._build_statusbar()

        err = self.manager.start_server()
        self.manager.set_discovery(bool(settings["discovery"]))
        self.show("dashboard")
        self.refresh_status()
        if err:
            root.after(300, lambda: messagebox.showwarning("Not listening", err + "\n\nYou can still connect OUT to other peers.", parent=root))
        root.after(60, self._poll)

    # ---------------------------------------------------------------- layout
    def _build_sidebar(self):
        sb = ttk.Frame(self.root, style="Sidebar.TFrame", width=250)
        sb.grid(row=0, column=0, sticky="ns")
        sb.grid_propagate(False)
        sb.columnconfigure(0, weight=1)
        ttk.Label(sb, text="◆  P2P FileShare", style="Brand.TLabel").grid(row=0, column=0, sticky="w", padx=22, pady=(26, 2))
        ttk.Label(sb, text="Direct peer-to-peer sharing", style="SidebarMuted.TLabel").grid(row=1, column=0, sticky="w", padx=24, pady=(0, 24))
        self.nav = {}
        for i, (key, label, _c) in enumerate(PAGES):
            b = ttk.Button(sb, text=label, style="Nav.TButton", command=lambda k=key: self.show(k))
            b.grid(row=2 + i, column=0, sticky="ew", padx=10, pady=1)
            self.nav[key] = b
        sb.rowconfigure(len(PAGES) + 2, weight=1)
        box = ttk.Frame(sb, style="Sidebar.TFrame")
        box.grid(row=len(PAGES) + 3, column=0, sticky="ew", padx=22, pady=20)
        self.id_user = ttk.Label(box, style="Sidebar.TLabel", font=(FONT, 11, "bold"))
        self.id_addr = ttk.Label(box, style="SidebarMuted.TLabel")
        self.id_peer = ttk.Label(box, style="SidebarMuted.TLabel")
        for w in (self.id_user, self.id_addr, self.id_peer):
            w.pack(anchor="w")

    def _build_statusbar(self):
        bar = ttk.Frame(self.root, style="Sidebar.TFrame")
        bar.grid(row=1, column=0, columnspan=2, sticky="ew")
        self.st_left = ttk.Label(bar, style="Sidebar.TLabel", padding=(14, 6))
        self.st_left.pack(side="left")
        self.st_right = ttk.Label(bar, style="SidebarMuted.TLabel", padding=(14, 6))
        self.st_right.pack(side="right")

    def refresh_status(self):
        m = self.manager
        if m.listening:
            self.st_left.configure(text=f"●  Online - listening on {m.local_ip}:{m.port}", foreground=C["success"])
        else:
            self.st_left.configure(text="●  Offline - not listening (you can still connect out)", foreground=C["danger"])
        n = len(m.connections())
        self.st_right.configure(text=f"{n} peer{'s' if n != 1 else ''} connected")
        self.id_user.configure(text=m.username)
        self.id_addr.configure(text=f"{m.local_ip}:{m.port}")
        self.id_peer.configure(text=f"ID {m.peer_id}")

    def show(self, key):
        for k, p in self.pages.items():
            if k != key:
                p.grid_remove()
        self.pages[key].grid()
        self.pages[key].on_show()
        for k, b in self.nav.items():
            b.configure(style="NavActive.TButton" if k == key else "Nav.TButton")

    # ------------------------------------------------- thread-safe plumbing
    def post(self, name, **kw):
        self.events.put((name, kw))

    def ui_call(self, fn):
        self.post("call", fn=fn)

    def run_async(self, work, done):
        """Run work() in a thread, then done(result, exception) on the GUI thread."""
        def runner():
            try:
                res, exc = work(), None
            except Exception as e:
                res, exc = None, e
            self.ui_call(lambda: done(res, exc))
        threading.Thread(target=runner, daemon=True).start()

    def _poll(self):
        try:
            while True:
                name, kw = self.events.get_nowait()
                try:
                    self._handle(name, kw)
                except Exception:
                    traceback.print_exc()
        except queue.Empty:
            pass
        self.root.after(60, self._poll)

    def _handle(self, name, kw):
        if name == "call":
            return kw["fn"]()
        if name == "notify":
            self.toast(kw["message"], kw.get("kind", "info"))
        elif name == "offer":
            self._show_offer(kw["conn"], kw["offer"])
        elif name == "offer_cancelled":
            dlg = self._dialogs.pop((kw["conn"].id, kw["tid"]), None)
            if dlg and dlg.winfo_exists():
                dlg._done = True
                dlg.destroy()
                self.toast("The sender cancelled the offer", "warning")
        elif name in ("peers_changed", "server_status"):
            self.refresh_status()
        for page in self.pages.values():
            page.on_event(name, **kw)

    def _show_offer(self, conn, offer):
        tid = offer["tid"]

        def decided(accept, dest):
            self._dialogs.pop((conn.id, tid), None)
            self.manager.respond_offer(conn, tid, accept, dest)

        self._dialogs[(conn.id, tid)] = IncomingOfferDialog(self, conn, offer, decided)

    # ----------------------------------------------------------------- toast
    def toast(self, message, kind="info"):
        color = {"success": C["success"], "error": C["danger"], "warning": C["warning"]}.get(kind, C["accent_hover"])
        if self._toast is not None:
            self._toast.destroy()
        if self._toast_after:
            self.root.after_cancel(self._toast_after)
        t = tk.Label(self.content, text=message, bg=C["card2"], fg=color, font=(FONT, 10, "bold"), padx=16, pady=10,
                     wraplength=380, justify="left", highlightthickness=1, highlightbackground=color)
        t.place(relx=1.0, x=-24, y=18, anchor="ne")
        t.lift()
        self._toast = t
        self._toast_after = self.root.after(4500, self._hide_toast)

    def _hide_toast(self):
        if self._toast is not None:
            self._toast.destroy()
            self._toast = None

    # ----------------------------------------------------------------- close
    def on_close(self):
        n = self.manager.active_transfer_count()
        if n and not messagebox.askyesno("Transfers in progress", f"{n} transfer(s) are still running and will be "
                                         "cancelled. Quit anyway?", parent=self.root):
            return
        self.manager.stop()
        self.db.close()
        self.root.destroy()
