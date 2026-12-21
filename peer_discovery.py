"""LAN peer discovery using UDP broadcast (manual IP connect is the fallback)."""
import json
import socket
import threading
import time

import config


def get_local_ip():
    """Best guess of this PC's LAN address (no packet is actually sent)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        try:
            return socket.gethostbyname(socket.gethostname())
        except OSError:
            return "127.0.0.1"
    finally:
        s.close()


class PeerDiscovery:
    def __init__(self, peer_id, get_info, on_change=None):
        self.peer_id = peer_id
        self.get_info = get_info                  # -> {"peer_id","username","port"} or None
        self.on_change = on_change or (lambda: None)
        self._peers = {}
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._rx = self._tx = None
        self._last_who = 0.0
        self.error = ""
        self.running = False

    def start(self):
        self._stop.clear()
        try:
            rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            rx.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            rx.bind(("", config.DISCOVERY_PORT))
            rx.settimeout(1.0)
            self._rx = rx
        except OSError as e:
            self._rx = None
            self.error = f"Cannot listen on UDP {config.DISCOVERY_PORT}: {e.strerror or e}"
        tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        tx.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        self._tx = tx
        self.running = True
        threading.Thread(target=self._listen, daemon=True, name="udp-listen").start()
        threading.Thread(target=self._announce_loop, daemon=True, name="udp-announce").start()

    def stop(self):
        if not self.running:
            return
        self._send({"type": "bye", "peer_id": self.peer_id})
        self.running = False
        self._stop.set()
        for s in (self._rx, self._tx):
            try:
                s.close()
            except (OSError, AttributeError):
                pass

    def peers(self):
        now = time.monotonic()
        with self._lock:
            return sorted(({**p, "age": now - p["seen"]} for p in self._peers.values()),
                          key=lambda p: p["username"].lower())

    def scan(self):
        self._send({"app": config.APP_ID, "type": "who", "peer_id": self.peer_id})
        self._announce()

    # ----------------------------------------------------------- internals
    def _targets(self):
        out = [("255.255.255.255", config.DISCOVERY_PORT), ("127.0.0.1", config.DISCOVERY_PORT)]
        ip = get_local_ip()
        parts = ip.split(".")
        if len(parts) == 4 and parts[0] != "127":
            out.append((".".join(parts[:3] + ["255"]), config.DISCOVERY_PORT))
        return out

    def _send(self, msg):
        msg.setdefault("app", config.APP_ID)
        data = json.dumps(msg).encode()
        for target in self._targets():
            try:
                self._tx.sendto(data, target)
            except (OSError, AttributeError):
                pass

    def _announce(self):
        info = self.get_info()
        if info:
            self._send({"type": "announce", "v": config.PROTOCOL_VERSION, **info})

    def _announce_loop(self):
        self._announce()
        while not self._stop.wait(config.DISCOVERY_INTERVAL):
            self._announce()
            self._purge()

    def _purge(self):
        now = time.monotonic()
        with self._lock:
            dead = [k for k, p in self._peers.items() if now - p["seen"] > config.DISCOVERY_PEER_TTL]
            for k in dead:
                del self._peers[k]
        if dead:
            self.on_change()

    def _listen(self):
        while not self._stop.is_set() and self._rx is not None:
            try:
                data, addr = self._rx.recvfrom(2048)
            except socket.timeout:
                continue
            except OSError:
                break
            self._handle(data, addr)

    def _handle(self, data, addr):
        try:
            msg = json.loads(data.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return
        if not isinstance(msg, dict) or msg.get("app") != config.APP_ID:
            return
        pid, kind = msg.get("peer_id"), msg.get("type")
        if not isinstance(pid, str) or not 0 < len(pid) <= 64 or pid == self.peer_id:
            return
        if kind == "bye":
            with self._lock:
                gone = self._peers.pop(pid, None)
            if gone:
                self.on_change()
        elif kind == "who":
            if time.monotonic() - self._last_who > 1.0:
                self._last_who = time.monotonic()
                self._announce()
        elif kind == "announce":
            name, port = msg.get("username"), msg.get("port")
            if not (isinstance(name, str) and isinstance(port, int) and not isinstance(port, bool)
                    and 1 <= port <= 65535):
                return
            entry = {"peer_id": pid, "username": "".join(c for c in name if c.isprintable())[:32] or "Unknown",
                     "ip": addr[0], "port": port, "seen": time.monotonic()}
            with self._lock:
                old = self._peers.get(pid)
                self._peers[pid] = entry
                changed = old is None or (old["username"], old["port"], old["ip"]) != (entry["username"], port, entry["ip"])
            if changed:
                self.on_change()
