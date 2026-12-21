"""'Connect to Peer' and 'Available Peers' pages."""
import time
import tkinter as tk
from tkinter import messagebox, ttk

import config
from gui.theme import BasePage, C, card, header, make_tree


class ConnectPage(BasePage):
    def __init__(self, parent, app):
        super().__init__(parent, app)
        self.columnconfigure((0, 1), weight=1, uniform="c")
        self.rowconfigure(2, weight=1)
        header(self, "Connect to Peer", "Open a direct TCP connection to another computer on your network").grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 14))

        left = card(self)
        left.grid(row=1, column=0, sticky="nsew", padx=(0, 6))
        ttk.Label(left, text="Connect to a peer", style="CardHeading.TLabel").grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 12))
        ttk.Label(left, text="Peer IP address", style="CardMuted.TLabel").grid(row=1, column=0, sticky="w")
        ttk.Label(left, text="Port", style="CardMuted.TLabel").grid(row=1, column=1, sticky="w", padx=(10, 0))
        self.ip = tk.StringVar()
        self.port = tk.StringVar(value=str(config.DEFAULT_PORT))
        e = ttk.Entry(left, textvariable=self.ip, width=26)
        e.grid(row=2, column=0, sticky="ew", pady=(4, 12))
        ttk.Entry(left, textvariable=self.port, width=8).grid(row=2, column=1, sticky="w", padx=(10, 0), pady=(4, 12))
        left.columnconfigure(0, weight=1)
        self.btn = ttk.Button(left, text="Connect Peer", style="Accent.TButton", command=self._connect)
        self.btn.grid(row=3, column=0, sticky="w")
        self.msg = ttk.Label(left, text="", style="CardMuted.TLabel", wraplength=380, justify="left")
        self.msg.grid(row=4, column=0, columnspan=2, sticky="w", pady=(12, 0))
        e.bind("<Return>", lambda _e: self._connect())

        right = card(self)
        right.grid(row=1, column=1, sticky="nsew", padx=(6, 0))
        ttk.Label(right, text="Your address (share this)", style="CardHeading.TLabel").pack(anchor="w")
        self.addr = ttk.Label(right, text="", style="Big.TLabel")
        self.addr.pack(anchor="w", pady=(12, 4))
        ttk.Label(right, text="Your friend types this IP and port under 'Connect to Peer'.\n"
                              "Both computers must be on the same Wi-Fi / LAN.",
                  style="CardMuted.TLabel", justify="left").pack(anchor="w")
        ttk.Button(right, text="Copy address", command=self._copy).pack(anchor="w", pady=(12, 0))

        bottom = card(self)
        bottom.grid(row=2, column=0, columnspan=2, sticky="nsew", pady=(12, 0))
        bottom.columnconfigure(0, weight=1)
        bottom.rowconfigure(1, weight=1)
        ttk.Label(bottom, text="Connected peers", style="CardHeading.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 8))
        frame, self.tree = make_tree(bottom, [
            ("name", "Username", 150, "w"), ("ip", "IP address", 130, "w"), ("port", "Port", 60, "center"),
            ("id", "Peer ID", 120, "w"), ("since", "Connected at", 100, "center")], height=5)
        frame.grid(row=1, column=0, sticky="nsew")
        row = ttk.Frame(bottom, style="Card.TFrame")
        row.grid(row=2, column=0, sticky="w", pady=(10, 0))
        ttk.Button(row, text="Send files to selected…", style="Accent.TButton", command=self._send).pack(side="left")
        ttk.Button(row, text="Disconnect", command=self._disconnect).pack(side="left", padx=8)

    def refresh(self):
        m = self.app.manager
        self.addr.configure(text=f"{m.local_ip}:{m.port}" if m.listening else f"{m.local_ip}  (not listening)")
        self.tree.delete(*self.tree.get_children())
        for c in m.connections():
            self.tree.insert("", "end", iid=c.id, values=(
                c.username, c.ip, c.listen_port or "-", c.peer_id, time.strftime("%H:%M:%S", time.localtime(c.connected_at))))

    def on_event(self, name, **kw):
        if name in ("peers_changed", "server_status"):
            self.refresh_if_visible()

    def _selected_conn(self):
        sel = self.tree.selection()
        for c in self.app.manager.connections():
            if sel and c.id == sel[0]:
                return c
        messagebox.showinfo("Select a peer", "Select a connected peer in the list first.")

    def _copy(self):
        m = self.app.manager
        self.clipboard_clear()
        self.clipboard_append(f"{m.local_ip}:{m.port}")
        self.app.toast("Address copied to clipboard", "info")

    def _connect(self):
        ip, port = self.ip.get().strip(), self.port.get().strip()
        if ":" in ip and not port:
            ip, port = ip.rsplit(":", 1)
        self.btn.state(["disabled"])
        self.msg.configure(text=f"Connecting to {ip}:{port} …", foreground=C["muted"])

        def done(conn, exc):
            self.btn.state(["!disabled"])
            if exc:
                self.msg.configure(text="Connection failed.", foreground=C["danger"])
                messagebox.showerror("Connection failed", str(exc), parent=self)
            else:
                self.msg.configure(text=f"Connected to {conn.username} ({conn.ip}).", foreground=C["success"])
                self.refresh()

        self.app.run_async(lambda: self.app.manager.connect(ip, port), done)

    def _disconnect(self):
        c = self._selected_conn()
        if c:
            self.app.manager.disconnect(c)

    def _send(self):
        c = self._selected_conn()
        if c:
            self.app.show("send")
            self.app.pages["send"].select_peer(c)


class PeersPage(BasePage):
    def __init__(self, parent, app):
        super().__init__(parent, app)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)
        header(self, "Available Peers", "Computers on your LAN that are running P2P FileShare").grid(row=0, column=0, sticky="w", pady=(0, 14))
        c = card(self)
        c.grid(row=1, column=0, sticky="nsew")
        c.columnconfigure(0, weight=1)
        c.rowconfigure(1, weight=1)
        self.info = ttk.Label(c, text="", style="CardMuted.TLabel", wraplength=800, justify="left")
        self.info.grid(row=0, column=0, sticky="w", pady=(0, 10))
        frame, self.tree = make_tree(c, [
            ("name", "Username", 150, "w"), ("ip", "IP address", 130, "w"), ("port", "Port", 60, "center"),
            ("id", "Peer ID", 120, "w"), ("seen", "Last seen", 90, "center"), ("state", "Status", 100, "w")], height=10)
        frame.grid(row=1, column=0, sticky="nsew")
        row = ttk.Frame(c, style="Card.TFrame")
        row.grid(row=2, column=0, sticky="w", pady=(10, 0))
        ttk.Button(row, text="Connect to selected", style="Accent.TButton", command=self._connect).pack(side="left")
        ttk.Button(row, text="Scan now", command=self._scan).pack(side="left", padx=8)
        self.tree.bind("<Double-1>", lambda _e: self._connect())
        self._peers = {}
        self._tick()

    def _tick(self):
        self.refresh_if_visible()
        self.after(2000, self._tick)

    def refresh(self):
        m = self.app.manager
        d = m.discovery
        if d is None:
            self.info.configure(text="Auto-discovery is turned off (Settings). Use 'Connect to Peer' with the other computer's IP and port.")
        elif d.error:
            self.info.configure(text=f"{d.error}\nUse 'Connect to Peer' to connect manually by IP and port.")
        else:
            self.info.configure(text=f"Listening for UDP broadcasts on port {config.DISCOVERY_PORT}. If nothing shows up "
                                     "(some routers/guest Wi-Fi block broadcasts, or the firewall blocks UDP), use 'Connect to Peer'.")
        connected = {c.peer_id for c in m.connections()}
        self._peers = {p["peer_id"]: p for p in (d.peers() if d else [])}
        sel = self.tree.selection()
        self.tree.delete(*self.tree.get_children())
        for pid, p in self._peers.items():
            self.tree.insert("", "end", iid=pid, tags=("ok",) if pid in connected else (), values=(
                p["username"], p["ip"], p["port"], pid, f"{int(p['age'])}s ago",
                "Connected" if pid in connected else "Available"))
        if sel and self.tree.exists(sel[0]):
            self.tree.selection_set(sel[0])

    def on_event(self, name, **kw):
        if name in ("discovery_changed", "peers_changed"):
            self.refresh_if_visible()

    def _scan(self):
        if self.app.manager.discovery:
            self.app.manager.discovery.scan()
            self.app.toast("Scanning the local network …", "info")
        else:
            self.app.toast("Auto-discovery is off - enable it in Settings", "warning")

    def _connect(self):
        sel = self.tree.selection()
        p = self._peers.get(sel[0]) if sel else None
        if not p:
            return messagebox.showinfo("Select a peer", "Select a peer in the list first.", parent=self)

        def done(conn, exc):
            if exc:
                messagebox.showerror("Connection failed", str(exc), parent=self)

        self.app.run_async(lambda: self.app.manager.connect(p["ip"], p["port"]), done)
