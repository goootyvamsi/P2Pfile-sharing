"""PeerConnection (one live TCP link to a peer, used for both directions)
and the helper that opens outgoing connections."""
import re
import socket
import threading
import time
import uuid

import config
from networking import protocol as P
from transfer import TransferInfo
from transfer.file_receiver import IncomingTransfer, TransferError
from transfer.integrity import format_size, safe_filename

_TID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_SHA_RE = re.compile(r"^[0-9a-fA-F]{64}$")
_CTRL = re.compile(r"[\x00-\x1f\x7f]")


def clean_text(value, limit):
    return _CTRL.sub("", value).strip()[:limit]


def open_socket(host, port, timeout=config.CONNECT_TIMEOUT):
    """Open an outgoing TCP connection with clear error messages."""
    try:
        sock = socket.create_connection((host, port), timeout=timeout)
    except socket.timeout:
        raise ConnectionError(
            f"Timed out connecting to {host}:{port}.\n\nCheck the IP/port, make sure both PCs are on the "
            "same network and the other app is running. Windows Firewall on the other PC may be blocking it.")
    except ConnectionRefusedError:
        raise ConnectionError(f"{host}:{port} refused the connection. The other app is not listening on "
                              "that port (check the port number).")
    except socket.gaierror:
        raise ConnectionError(f"'{host}' is not a valid IP address or host name.")
    except OSError as e:
        raise ConnectionError(f"Network error: {e.strerror or e}")
    sock.settimeout(None)
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    P.enable_keepalive(sock)
    return sock


class PeerConnection:
    def __init__(self, sock, addr, manager, outbound):
        self.id = uuid.uuid4().hex[:8]
        self.sock = sock
        self.ip = addr[0]
        self.manager = manager
        self.outbound = outbound
        self.peer_id = ""
        self.username = ""
        self.listen_port = addr[1] if outbound else 0
        self.connected_at = time.time()
        self.closed = threading.Event()
        self.hello = threading.Event()
        self.registered = False
        self.close_reason = ""
        self.incoming = {}   # tid -> IncomingTransfer
        self.outgoing = {}   # tid -> OutgoingTransfer
        self.pending = {}    # tid -> offer waiting for the user's decision
        self._send_lock = threading.Lock()
        self._lock = threading.Lock()
        self._handlers = {
            P.HELLO: self._on_hello, P.FILE_OFFER: self._on_offer, P.FILE_ACCEPT: self._on_accept,
            P.FILE_REJECT: self._on_reject, P.FILE_CHUNK: self._on_chunk, P.FILE_END: self._on_end,
            P.FILE_RESULT: self._on_result, P.FILE_CANCEL: self._on_cancel, P.BYE: self._on_bye,
        }

    # ------------------------------------------------------------ lifecycle
    def start(self):
        threading.Thread(target=self._reader, daemon=True, name=f"peer-{self.id}").start()
        m = self.manager
        self.try_send({"type": P.HELLO, "peer_id": m.peer_id, "username": m.username,
                       "port": m.port if m.listening else 0, "version": config.PROTOCOL_VERSION})

    def send(self, header, payload=b""):
        if self.closed.is_set():
            raise ConnectionError("Connection is closed")
        try:
            with self._send_lock:
                P.send_frame(self.sock, header, payload)
        except OSError as e:
            self.close(f"Send failed: {e}")
            raise ConnectionError("Connection lost")

    def try_send(self, header):
        try:
            self.send(header)
        except ConnectionError:
            pass

    def close(self, reason="Disconnected", send_bye=False):
        with self._lock:
            if self.closed.is_set():
                return
            self.closed.set()
            self.close_reason = reason
        if send_bye and self._send_lock.acquire(timeout=1):
            try:
                P.send_frame(self.sock, {"type": P.BYE})
            except OSError:
                pass
            finally:
                self._send_lock.release()
        for fn in (lambda: self.sock.shutdown(socket.SHUT_RDWR), self.sock.close):
            try:
                fn()
            except OSError:
                pass

    def _reader(self):
        reason = "Connection closed by peer"
        try:
            while not self.closed.is_set():
                header, payload = P.recv_frame(self.sock)
                self._dispatch(header, payload)
        except P.ProtocolError as e:
            reason = f"Protocol error: {e}"
        except OSError as e:
            reason = self.close_reason or f"Connection lost ({e.strerror or e})"
        except Exception as e:  # never let one bad peer kill the app
            reason = f"Internal error: {e}"
        finally:
            self._cleanup(reason)

    def _cleanup(self, reason):
        self.closed.set()
        if not self.close_reason:
            self.close_reason = reason
        try:
            self.sock.close()
        except OSError:
            pass
        self.hello.set()
        with self._lock:
            incoming, pending = list(self.incoming.values()), list(self.pending)
            self.incoming.clear()
            self.pending.clear()
        for inc in incoming:
            inc.abort()
            self.manager.transfer_update(inc.info, status="Failed", error="Connection lost")
        for tid in pending:
            self.manager.emit("offer_cancelled", conn=self, tid=tid)
        self.manager.connection_closed(self, self.close_reason)

    # ------------------------------------------------------------- dispatch
    def _dispatch(self, header, payload):
        t = header["type"]
        if not self.hello.is_set() and t != P.HELLO:
            raise P.ProtocolError("expected HELLO first")
        handler = self._handlers.get(t)
        if handler:                      # unknown message types are ignored
            handler(header, payload)

    def _on_hello(self, h, _):
        if self.hello.is_set():
            raise P.ProtocolError("duplicate HELLO")
        peer_id, user, port = h.get("peer_id"), h.get("username"), h.get("port")
        if not (isinstance(peer_id, str) and 1 <= len(peer_id) <= 64 and isinstance(user, str)
                and isinstance(port, int) and not isinstance(port, bool) and 0 <= port <= 65535):
            raise P.ProtocolError("invalid HELLO")
        if h.get("version") != config.PROTOCOL_VERSION:
            raise P.ProtocolError("incompatible protocol version")
        if peer_id == self.manager.peer_id:
            raise P.ProtocolError("that address is your own computer")
        self.peer_id = clean_text(peer_id, 64)
        self.username = clean_text(user, 32) or "Unknown"
        if port:
            self.listen_port = port
        ok = self.manager.register(self)
        self.hello.set()
        if not ok:
            raise ConnectionError("Duplicate connection closed")

    def _on_bye(self, h, _):
        self.close("Peer disconnected")
        raise ConnectionError("Peer disconnected")

    # ----------------------------------------------------- receiving files
    def _make_info(self, tid, name, size, direction):
        return TransferInfo(tid=tid, direction=direction, name=name, size=size, peer_name=self.username,
                            peer_ip=self.ip, local_name=self.manager.username)

    def _on_offer(self, h, _):
        tid, name, size, sha = h.get("transfer_id"), h.get("name"), h.get("size"), h.get("sha256")
        valid = (isinstance(tid, str) and _TID_RE.match(tid) and isinstance(name, str) and 0 < len(name) <= 1024
                 and isinstance(size, int) and not isinstance(size, bool) and size >= 0
                 and isinstance(sha, str) and _SHA_RE.match(sha))
        if not valid:
            return self.try_send({"type": P.FILE_REJECT, "transfer_id": str(tid)[:64], "reason": "Invalid offer"})
        with self._lock:
            if tid in self.pending or tid in self.incoming:
                return self.try_send({"type": P.FILE_REJECT, "transfer_id": tid, "reason": "Duplicate transfer id"})
        safe = safe_filename(name)
        limit = self.manager.max_file_bytes
        if size > limit:
            info = self._make_info(tid, safe, size, "Received")
            info.status, info.error = "Rejected", f"Larger than your limit ({format_size(limit)})"
            self.manager.new_transfer(info, finished=True)
            self.manager.emit("notify", message=f"Rejected '{safe}' from {self.username}: too large", kind="warning")
            return self.try_send({"type": P.FILE_REJECT, "transfer_id": tid,
                                  "reason": f"File is larger than the receiver's limit ({format_size(limit)})"})
        offer = {"tid": tid, "name": safe, "orig_name": name, "size": size, "sha256": sha.lower(),
                 "peer": self.username, "peer_ip": self.ip}
        with self._lock:
            self.pending[tid] = offer
        self.manager.emit("offer", conn=self, offer=offer)

    def respond_offer(self, tid, accept, dest_dir=None):
        """Called (in a worker thread) once the user pressed Accept/Reject."""
        with self._lock:
            offer = self.pending.pop(tid, None)
        if offer is None:
            return                                       # sender cancelled meanwhile
        info = self._make_info(tid, offer["name"], offer["size"], "Received")
        if not accept:
            info.status, info.error = "Rejected", "Rejected by you"
            self.manager.new_transfer(info, finished=True)
            return self.try_send({"type": P.FILE_REJECT, "transfer_id": tid, "reason": "Rejected by user"})
        self.manager.new_transfer(info)
        dest = dest_dir or self.manager.download_dir
        inc = IncomingTransfer(info, dest, offer["name"], offer["sha256"])
        try:
            inc.open()
        except OSError as e:
            self.manager.transfer_update(info, status="Failed", error=f"Cannot write to folder: {e.strerror or e}")
            return self.try_send({"type": P.FILE_REJECT, "transfer_id": tid,
                                  "reason": "Receiver cannot write to the destination folder"})
        with self._lock:
            self.incoming[tid] = inc
        self.manager.transfer_update(info, status="Transferring")
        self.try_send({"type": P.FILE_ACCEPT, "transfer_id": tid})

    def _on_chunk(self, h, payload):
        inc = self.incoming.get(h.get("transfer_id"))
        if inc is None:
            return                                       # stale chunk after cancel/failure
        try:
            inc.write_chunk(h.get("seq"), payload)
        except TransferError as e:
            return self._fail_incoming(inc, str(e))
        except OSError as e:
            return self._fail_incoming(inc, f"Disk error: {e.strerror or e}")
        self.manager.transfer_update(inc.info, done=inc.received)

    def _fail_incoming(self, inc, reason):
        with self._lock:
            self.incoming.pop(inc.info.tid, None)
        inc.abort()
        self.manager.transfer_update(inc.info, status="Failed", error=reason)
        self.try_send({"type": P.FILE_RESULT, "transfer_id": inc.info.tid, "ok": False, "reason": reason})

    def _on_end(self, h, _):
        with self._lock:
            inc = self.incoming.pop(h.get("transfer_id"), None)
        if inc is None:
            return
        info = inc.info
        self.manager.transfer_update(info, status="Verifying", done=inc.received)
        try:
            final, digest = inc.finish()
        except TransferError as e:
            self.manager.transfer_update(info, status="Failed", error=str(e))
            return self.try_send({"type": P.FILE_RESULT, "transfer_id": info.tid, "ok": False, "reason": str(e)})
        except OSError as e:
            reason = f"Disk error: {e.strerror or e}"
            inc.abort()
            self.manager.transfer_update(info, status="Failed", error=reason)
            return self.try_send({"type": P.FILE_RESULT, "transfer_id": info.tid, "ok": False, "reason": reason})
        self.manager.transfer_update(info, status="Completed", done=info.size, sha256=digest,
                                     saved_path=str(final), name=final.name)
        self.try_send({"type": P.FILE_RESULT, "transfer_id": info.tid, "ok": True, "sha256": digest})

    def cancel_incoming(self, tid):
        with self._lock:
            inc = self.incoming.pop(tid, None)
        if inc:
            inc.abort()
            self.try_send({"type": P.FILE_CANCEL, "transfer_id": tid})
            self.manager.transfer_update(inc.info, status="Cancelled", error="Cancelled by you")

    # ------------------------------------------------------- sending files
    def add_outgoing(self, out):
        with self._lock:
            self.outgoing[out.info.tid] = out

    def remove_outgoing(self, tid):
        with self._lock:
            self.outgoing.pop(tid, None)

    def _on_accept(self, h, _):
        out = self.outgoing.get(h.get("transfer_id"))
        if out:
            out.accepted = True
            out.response_event.set()

    def _on_reject(self, h, _):
        out = self.outgoing.get(h.get("transfer_id"))
        if out:
            out.accepted = False
            out.reject_reason = clean_text(str(h.get("reason", "")), 200)
            out.response_event.set()

    def _on_result(self, h, _):
        out = self.outgoing.get(h.get("transfer_id"))
        if out:
            out.result_ok = h.get("ok") is True
            out.result_reason = clean_text(str(h.get("reason", "")), 200)
            out.result_event.set()

    def _on_cancel(self, h, _):
        tid = h.get("transfer_id")
        with self._lock:
            was_pending = self.pending.pop(tid, None)
            inc = self.incoming.pop(tid, None)
            out = self.outgoing.get(tid)
        if was_pending:
            self.manager.emit("offer_cancelled", conn=self, tid=tid)
        if inc:
            inc.abort()
            self.manager.transfer_update(inc.info, status="Cancelled", error="Cancelled by sender")
        if out:
            out.cancelled_by_peer = True
            out.cancel.set()
