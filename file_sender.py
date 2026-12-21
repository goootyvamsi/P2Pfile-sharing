"""Sending side of a file transfer (runs in a worker thread)."""
import threading
import time

import config
from networking import protocol as P
from transfer.integrity import sha256_file


class OutgoingTransfer:
    def __init__(self, info, path):
        self.info = info
        self.path = path
        self.response_event = threading.Event()
        self.accepted = False
        self.reject_reason = ""
        self.result_event = threading.Event()
        self.result_ok = False
        self.result_reason = ""
        self.cancel = threading.Event()
        self.cancelled_by_peer = False


def _wait(conn, out, event, timeout):
    deadline = time.monotonic() + timeout
    while True:
        if event.wait(0.25):
            return "ok"
        if out.cancel.is_set():
            return "cancel"
        if conn.closed.is_set():
            return "closed"
        if time.monotonic() > deadline:
            return "timeout"


def send_file(conn, out):
    mgr = conn.manager
    info = out.info
    try:
        mgr.transfer_update(info, status="Preparing")
        res = sha256_file(out.path, should_cancel=out.cancel.is_set)
        if res is None:
            return mgr.transfer_update(info, status="Cancelled", error="Cancelled")
        digest, size = res
        info.size, info.sha256 = size, digest
        conn.add_outgoing(out)
        conn.send({"type": P.FILE_OFFER, "transfer_id": info.tid, "name": info.name,
                   "size": size, "sha256": digest})
        mgr.transfer_update(info, status="Waiting for approval")

        r = _wait(conn, out, out.response_event, config.OFFER_TIMEOUT)
        if r != "ok":
            return _abort(conn, out, r)
        if not out.accepted:
            return mgr.transfer_update(info, status="Rejected",
                                       error=out.reject_reason or "Rejected by peer")

        mgr.transfer_update(info, status="Transferring", done=0)
        sent = seq = 0
        with open(out.path, "rb") as fh:
            while True:
                if out.cancel.is_set():
                    return _abort(conn, out, "cancel")
                if out.result_event.is_set():      # receiver gave up early
                    break
                data = fh.read(config.CHUNK_SIZE)
                if not data:
                    break
                conn.send({"type": P.FILE_CHUNK, "transfer_id": info.tid, "seq": seq}, data)
                sent += len(data)
                seq += 1
                mgr.transfer_update(info, done=sent)

        if not out.result_event.is_set():
            if sent != size:
                conn.try_send({"type": P.FILE_CANCEL, "transfer_id": info.tid})
                return mgr.transfer_update(info, status="Failed",
                                           error="File changed while it was being sent")
            conn.send({"type": P.FILE_END, "transfer_id": info.tid, "size": sent, "chunks": seq})
            mgr.transfer_update(info, status="Verifying", done=sent)
            r = _wait(conn, out, out.result_event, config.RESULT_TIMEOUT)
            if r != "ok":
                return _abort(conn, out, r)

        if out.result_ok:
            mgr.transfer_update(info, status="Completed", done=size)
        else:
            mgr.transfer_update(info, status="Failed",
                                error=out.result_reason or "Receiver reported a failure")
    except ConnectionError:
        mgr.transfer_update(info, status="Failed", error="Connection lost")
    except OSError as e:
        mgr.transfer_update(info, status="Failed", error=f"File error: {e.strerror or e}")
    finally:
        conn.remove_outgoing(info.tid)


def _abort(conn, out, reason):
    mgr, info = conn.manager, out.info
    if reason == "cancel":
        if not out.cancelled_by_peer:
            conn.try_send({"type": P.FILE_CANCEL, "transfer_id": info.tid})
        mgr.transfer_update(info, status="Cancelled",
                            error="Cancelled by peer" if out.cancelled_by_peer else "Cancelled")
    elif reason == "closed":
        mgr.transfer_update(info, status="Failed", error="Connection lost")
    else:
        conn.try_send({"type": P.FILE_CANCEL, "transfer_id": info.tid})
        mgr.transfer_update(info, status="Failed", error="No response from peer (timed out)")
