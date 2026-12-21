"""TCP listening service + PeerManager (the networking 'brain' used by the GUI)."""
import copy
import socket
import sys
import threading
import time
import uuid
from pathlib import Path

import config
from networking import protocol as P
from networking.client import PeerConnection, open_socket
from networking.peer_discovery import PeerDiscovery, get_local_ip
from transfer import FINAL_STATUSES, TransferInfo
from transfer.file_sender import OutgoingTransfer, send_file


class PeerServer:
    """Accepts incoming TCP connections in a background thread."""

    def __init__(self, port, on_socket, host="0.0.0.0"):
        self.host, self.port, self.on_socket = host, port, on_socket
        self.sock = None
        self.running = False

    def start(self):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if sys.platform.startswith("win"):
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind((self.host, self.port))
            s.listen(16)
        except OSError:
            s.close()
            raise
        s.settimeout(1.0)
        self.sock, self.running = s, True
        threading.Thread(target=self._loop, daemon=True, name="tcp-accept").start()

    def _loop(self):
        while self.running:
            try:
                client, addr = self.sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                client.settimeout(None)
                self.on_socket(client, addr)
            except Exception:
                client.close()

    def stop(self):
        self.running = False
        try:
            self.sock.close()
        except (OSError, AttributeError):
            pass


class PeerManager:
    def __init__(self, settings, db, event_cb):
        self.settings, self.db, self._event_cb = settings, db, event_cb
        self.peer_id = uuid.uuid4().hex[:12].upper()          # unique per session
        self.username = settings["username"] or config.default_username()
        self.port = int(settings["port"])
        self.local_ip = get_local_ip()
        self.server = None
        self.server_error = ""
        self.discovery = None
        self._conns = {}
        self._handshaking = set()
        self._lock = threading.RLock()

    # ---------------------------------------------------------- properties
    @property
    def listening(self):
        return self.server is not None and self.server.running

    @property
    def max_file_bytes(self):
        return int(self.settings["max_file_mb"]) * 1024 * 1024

    @property
    def download_dir(self):
        return Path(self.settings["download_dir"])

    def emit(self, name, **kw):
        try:
            self._event_cb(name, **kw)
        except Exception:
            pass

    def connections(self):
        with self._lock:
            return [c for c in self._conns.values() if not c.closed.is_set()]

    def active_transfer_count(self):
        return sum(len(c.incoming) + len(c.outgoing) for c in self.connections())

    # -------------------------------------------------------- start / stop
    def start_server(self):
        """Returns None on success or a human-readable error."""
        try:
            srv = PeerServer(self.port, self._on_incoming_socket)
            srv.start()
        except OSError as e:
            self.server = None
            self.server_error = f"TCP port {self.port} is unavailable ({e.strerror or e}). Pick another port in Settings."
            self.emit("server_status")
            return self.server_error
        self.server, self.server_error = srv, ""
        self.emit("server_status")
        return None

    def restart_server(self, port):
        if self.server:
            self.server.stop()
            self.server = None
        self.port = int(port)
        return self.start_server()

    def set_username(self, name):
        self.username = name
        self.emit("server_status")

    def set_discovery(self, enabled):
        if enabled and self.discovery is None:
            self.discovery = PeerDiscovery(self.peer_id, self._discovery_info,
                                           lambda: self.emit("discovery_changed"))
            self.discovery.start()
        elif not enabled and self.discovery is not None:
            self.discovery.stop()
            self.discovery = None
        self.emit("discovery_changed")

    def _discovery_info(self):
        if not self.listening:
            return None
        return {"peer_id": self.peer_id, "username": self.username, "port": self.port}

    def stop(self):
        if self.discovery:
            self.discovery.stop()
        if self.server:
            self.server.stop()
        for c in self.connections():
            c.close("Application closed", send_bye=True)

    # --------------------------------------------------------- connections
    def _on_incoming_socket(self, sock, addr):
        if len(self._conns) >= config.MAX_CONNECTIONS or len(self._handshaking) >= 50:
            sock.close()
            return
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        P.enable_keepalive(sock)
        conn = PeerConnection(sock, addr, self, outbound=False)
        self._handshaking.add(conn.id)
        conn.start()
        t = threading.Timer(config.HELLO_TIMEOUT, lambda: None if conn.hello.is_set() else conn.close("handshake timeout"))
        t.daemon = True
        t.start()

    def connect(self, host, port):
        """Open a direct TCP connection to a peer (blocking - call from a worker thread)."""
        host = (host or "").strip()
        if not host:
            raise ValueError("Please enter the peer's IP address.")
        try:
            port = int(port)
            assert 1 <= port <= 65535
        except (ValueError, AssertionError):
            raise ValueError("Port must be a number between 1 and 65535.")
        sock = open_socket(host, port)
        conn = PeerConnection(sock, sock.getpeername(), self, outbound=True)
        conn.listen_port = port
        conn.start()
        if not conn.hello.wait(config.HELLO_TIMEOUT):
            conn.close("handshake timeout")
            raise ConnectionError("Connected, but the other side did not answer like a P2P FileShare peer.\n"
                                  "Check that the port number is the one shown in the other app.")
        if conn.registered:
            return conn
        existing = self._find_by_peer(conn.peer_id)
        if existing:
            return existing
        raise ConnectionError(f"Connection failed: {conn.close_reason}")

    def disconnect(self, conn):
        conn.close("Disconnected by you", send_bye=True)

    def _find_by_peer(self, peer_id):
        for c in self.connections():
            if c.peer_id == peer_id and c.registered:
                return c
        return None

    def register(self, conn):
        """Called after HELLO. Keeps exactly one connection per peer (deterministic tie-break)."""
        old = None
        with self._lock:
            self._handshaking.discard(conn.id)
            existing = self._find_by_peer(conn.peer_id)
            if existing:
                def initiator(c):
                    return self.peer_id if c.outbound else c.peer_id
                ni, oi = initiator(conn), initiator(existing)
                if ni == oi or ni > oi:
                    return False                       # keep the existing connection
                old = existing
                old.registered = False
                self._conns.pop(old.id, None)
            self._conns[conn.id] = conn
            conn.registered = True
        if old:
            old.close("Replaced by a newer connection")
        self.db.upsert_peer(conn.peer_id, conn.username, conn.ip, conn.listen_port)
        self.emit("peers_changed")
        self.emit("notify", message=f"{conn.username} ({conn.ip}) connected", kind="success")
        return True

    def connection_closed(self, conn, reason):
        with self._lock:
            self._handshaking.discard(conn.id)
            was = conn.registered
            conn.registered = False
            self._conns.pop(conn.id, None)
        if was:
            self.emit("peers_changed")
            self.emit("notify", message=f"{conn.username} disconnected - {reason}", kind="warning")

    # ----------------------------------------------------------- transfers
    def new_transfer(self, info, finished=False):
        info.db_id = self.db.add_transfer(info, finished)
        self.emit("transfer_update", info=copy.copy(info))
        self.emit("history_changed")

    def transfer_update(self, info, **fields):
        prev = info.status
        for k, v in fields.items():
            setattr(info, k, v)
        changed = info.status != prev
        final = info.status in FINAL_STATUSES
        now = time.monotonic()
        if not changed and now - info.last_emit < 0.1:
            return
        info.last_emit = now
        if changed and info.db_id:
            self.db.update_transfer(info.db_id, finished=final, status=info.status, detail=info.error,
                                    size=info.size, sha256=info.sha256, saved_path=info.saved_path,
                                    filename=info.name)
        if changed and final:
            self._notify_final(info)
        self.emit("transfer_update", info=copy.copy(info))
        if changed:
            self.emit("history_changed")

    def _notify_final(self, info):
        verb = "sent to" if info.direction == "Sent" else "received from"
        if info.status == "Completed":
            self.emit("notify", kind="success", message=f"'{info.name}' {verb} {info.peer_name} - SHA-256 verified")
        elif info.status == "Failed":
            self.emit("notify", kind="error", message=f"Transfer of '{info.name}' failed: {info.error}")
        elif info.status == "Rejected" and info.direction == "Sent":
            self.emit("notify", kind="warning", message=f"{info.peer_name} rejected '{info.name}': {info.error}")

    def send_files(self, conn, paths):
        outs = []
        for p in paths:
            path = Path(p)
            try:
                if not path.is_file():
                    raise OSError("not a file")
                size = path.stat().st_size
            except OSError:
                self.emit("notify", kind="error", message=f"Cannot read '{path.name}'")
                continue
            info = TransferInfo(tid=uuid.uuid4().hex, direction="Sent", name=path.name, size=size,
                                peer_name=conn.username, peer_ip=conn.ip, local_name=self.username)
            self.new_transfer(info)
            outs.append(OutgoingTransfer(info, path))
        if outs:
            threading.Thread(target=self._send_worker, args=(conn, outs), daemon=True, name="sender").start()

    def _send_worker(self, conn, outs):
        for out in outs:
            if conn.closed.is_set() or out.cancel.is_set():
                self.transfer_update(out.info, status="Failed" if conn.closed.is_set() else "Cancelled",
                                     error="Connection lost" if conn.closed.is_set() else "Cancelled")
                continue
            send_file(conn, out)

    def respond_offer(self, conn, tid, accept, dest_dir=None):
        threading.Thread(target=conn.respond_offer, args=(tid, accept, dest_dir), daemon=True).start()

    def cancel_transfer(self, uid):
        for conn in self.connections():
            for out in list(conn.outgoing.values()):
                if out.info.uid == uid:
                    out.cancel.set()
            for inc in list(conn.incoming.values()):
                if inc.info.uid == uid:
                    threading.Thread(target=conn.cancel_incoming, args=(inc.info.tid,), daemon=True).start()
