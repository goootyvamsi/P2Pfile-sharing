"""Dashboard page."""
from tkinter import ttk

from gui.theme import BasePage, C, StatCard, card, header, make_tree, status_tag
from transfer.integrity import format_size


class DashboardPage(BasePage):
    def __init__(self, parent, app):
        super().__init__(parent, app)
        for i in range(3):
            self.columnconfigure(i, weight=1, uniform="stat")
        self.rowconfigure(3, weight=1)
        header(self, "Dashboard", "Overview of your peer-to-peer node").grid(row=0, column=0, columnspan=3,
                                                                             sticky="w", pady=(0, 14))
        self.c_net = StatCard(self, "Network status")
        self.c_addr = StatCard(self, "My IP address")
        self.c_id = StatCard(self, "My peer ID")
        self.c_peers = StatCard(self, "Connected peers")
        self.c_sent = StatCard(self, "Files sent")
        self.c_recv = StatCard(self, "Files received")
        for i, c in enumerate((self.c_net, self.c_addr, self.c_id, self.c_peers, self.c_sent, self.c_recv)):
            c.grid(row=1 + i // 3, column=i % 3, sticky="nsew", padx=5, pady=5)

        recent = card(self)
        recent.grid(row=3, column=0, columnspan=3, sticky="nsew", pady=(10, 0))
        recent.columnconfigure(0, weight=1)
        recent.rowconfigure(1, weight=1)
        ttk.Label(recent, text="Recent transfers", style="CardHeading.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 10))
        frame, self.tree = make_tree(recent, [
            ("time", "Time", 140, "w"), ("file", "File", 240, "w"), ("dir", "Direction", 80, "center"),
            ("peer", "Peer", 130, "w"), ("size", "Size", 80, "e"), ("status", "Status", 100, "w")], height=8)
        frame.grid(row=1, column=0, sticky="nsew")

    def refresh(self):
        m = self.app.manager
        if m.listening:
            disc = "discovery on" if (m.discovery and m.discovery.running and not m.discovery.error) else "discovery off"
            self.c_net.set("● Online", f"TCP {m.port} · {disc}", C["success"])
        else:
            self.c_net.set("● Offline", "Not listening (see Settings)", C["danger"])
        self.c_addr.set(m.local_ip, f"Port {m.port} · user: {m.username}")
        self.c_id.set(m.peer_id, "Unique for this session")
        n = len(m.connections())
        self.c_peers.set(str(n), "direct TCP connections" if n else "none connected yet")
        st = self.app.db.stats()
        self.c_sent.set(str(st["Sent"][0]), format_size(st["Sent"][1]) + " total")
        self.c_recv.set(str(st["Received"][0]), format_size(st["Received"][1]) + " total")
        self.tree.delete(*self.tree.get_children())
        for r in self.app.db.list_transfers(limit=8):
            self.tree.insert("", "end", tags=(status_tag(r["status"]),), values=(
                (r["started_at"] or "")[5:16], r["filename"], r["direction"],
                r["receiver"] if r["direction"] == "Sent" else r["sender"], format_size(r["size"] or 0), r["status"]))

    def on_event(self, name, **kw):
        if name in ("peers_changed", "history_changed", "server_status", "discovery_changed"):
            self.refresh_if_visible()
