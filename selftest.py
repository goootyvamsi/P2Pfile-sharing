"""Headless self-test of the networking/transfer core (no GUI needed).

Runs two peer nodes in one process over loopback.  NOTE: this proves the
protocol logic works, NOT that two different laptops can reach each other -
for that, follow the two-laptop test in README.md.

    python tests/selftest.py
"""
import hashlib
import json
import os
import socket
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config
from config import Settings
from database.db_manager import Database
from networking.peer_discovery import PeerDiscovery
from networking.server import PeerManager
from transfer import FINAL_STATUSES
from transfer.integrity import safe_filename

passed = failed = 0


def check(name, cond):
    global passed, failed
    print(("  PASS  " if cond else "  FAIL  ") + name)
    passed, failed = (passed + 1, failed) if cond else (passed, failed + 1)


def wait_for(cond, timeout=20):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


class Node:
    def __init__(self, name, port, root, auto="accept", max_mb=100):
        s = Settings(Path(root) / f"{name}.json")
        s["username"], s["port"], s["max_file_mb"] = name, port, max_mb
        s["download_dir"] = str(Path(root) / f"{name}_inbox")
        self.auto, self.final = auto, {}
        self.mgr = PeerManager(s, Database(Path(root) / f"{name}.db"), self.on_event)
        assert self.mgr.start_server() is None

    def on_event(self, name, **kw):
        if name == "offer":
            self.mgr.respond_offer(kw["conn"], kw["offer"]["tid"], self.auto == "accept")
        elif name == "transfer_update" and kw["info"].status in FINAL_STATUSES:
            self.final[kw["info"].uid] = kw["info"]

    def results(self, direction):
        return [i for i in self.final.values() if i.direction == direction]


def make_file(path, size):
    with open(path, "wb") as f:
        f.write(os.urandom(size))
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


tmp = tempfile.mkdtemp(prefix="p2p_test_")
print("Working in", tmp)

print("\n[1] Filename safety")
check("path traversal stripped", safe_filename("../../evil.exe") == "evil.exe")
check("windows path stripped", safe_filename("C:\\Windows\\x.txt") == "x.txt")
check("reserved name fixed", safe_filename("CON.txt") == "_CON.txt")
check("illegal chars replaced", safe_filename('a:b?.txt') == "a_b_.txt")
check("empty name handled", safe_filename("..") == "received_file")

print("\n[2] Connect two peers over TCP")
A, B = Node("Alice", 5101, tmp), Node("Bob", 5102, tmp)
conn = A.mgr.connect("127.0.0.1", 5102)
check("A connected to B", conn.username == "Bob")
check("B sees A", wait_for(lambda: len(B.mgr.connections()) == 1 and B.mgr.connections()[0].username == "Alice"))
try:
    A.mgr.connect("127.0.0.1", 5101)
    check("self-connection refused", False)
except ConnectionError:
    check("self-connection refused", True)
try:
    A.mgr.connect("127.0.0.1", 5999)
    check("closed port gives clear error", False)
except ConnectionError as e:
    check("closed port gives clear error", "refused" in str(e))

print("\n[3] Transfer A -> B with SHA-256 verification")
src = Path(tmp) / "data.bin"
digest = make_file(src, 5 * 1024 * 1024 + 123)
A.mgr.send_files(conn, [src])
check("sender completed", wait_for(lambda: A.results("Sent") and A.results("Sent")[0].status == "Completed"))
check("receiver completed", wait_for(lambda: B.results("Received") and B.results("Received")[0].status == "Completed"))
got = Path(B.mgr.settings["download_dir"]) / "data.bin"
check("received file is byte-identical", got.exists() and hashlib.sha256(got.read_bytes()).hexdigest() == digest)

print("\n[4] No overwrite: same file again")
A.mgr.send_files(conn, [src])
check("second copy saved as 'data (1).bin'", wait_for(lambda: (got.parent / "data (1).bin").exists()))
check("original untouched", hashlib.sha256(got.read_bytes()).hexdigest() == digest)

print("\n[5] Transfer B -> A (both directions)")
bconn = B.mgr.connections()[0]
src2 = Path(tmp) / "reply.txt"
d2 = make_file(src2, 70000)
B.mgr.send_files(bconn, [src2])
check("B->A arrives intact", wait_for(lambda: (Path(A.mgr.settings["download_dir"]) / "reply.txt").exists()
      and hashlib.sha256((Path(A.mgr.settings["download_dir"]) / "reply.txt").read_bytes()).hexdigest() == d2))

print("\n[6] Empty file")
empty = Path(tmp) / "empty.txt"
empty.write_bytes(b"")
A.mgr.send_files(conn, [empty])
check("0-byte file transferred", wait_for(lambda: (got.parent / "empty.txt").exists()))

print("\n[7] Reject + size limit")
B.auto = "reject"
A.mgr.send_files(conn, [src2])
check("rejected by receiver", wait_for(lambda: any(i.status == "Rejected" and i.name == "reply.txt" for i in A.results("Sent"))))
B.auto = "accept"
B.mgr.settings["max_file_mb"] = 1
A.mgr.send_files(conn, [src])
check("oversize file rejected automatically",
      wait_for(lambda: any(i.status == "Rejected" and "limit" in i.error for i in A.results("Sent"))))
B.mgr.settings["max_file_mb"] = 100

print("\n[8] Corrupted bytes are detected")
import transfer.file_receiver as fr
orig = fr.IncomingTransfer.write_chunk
def corrupt(self, seq, data):
    return orig(self, seq, b"X" + data[1:] if seq == 0 and data else data)
fr.IncomingTransfer.write_chunk = corrupt
before = set(os.listdir(got.parent))
A.mgr.send_files(conn, [src2])
check("SHA-256 mismatch -> Failed", wait_for(lambda: any(i.status == "Failed" and "SHA-256" in i.error for i in B.results("Received"))))
check("sender is told it failed", wait_for(lambda: any(i.status == "Failed" and i.name == "reply.txt" for i in A.results("Sent"))))
check("corrupt file not kept", set(os.listdir(got.parent)) == before)
fr.IncomingTransfer.write_chunk = orig

print("\n[9] Peer disappears mid-transfer")
big = Path(tmp) / "big.bin"
make_file(big, 60 * 1024 * 1024)
A.mgr.send_files(conn, [big])
wait_for(lambda: any(i.status == "Transferring" and i.done > 1_000_000 for c in B.mgr.connections() for i in [x.info for x in c.incoming.values()]))
for c in B.mgr.connections():
    c.close("test: killed")
check("sender reports failure", wait_for(lambda: any(i.name == "big.bin" and i.status == "Failed" for i in A.results("Sent"))))
check("receiver leaves no .part file", wait_for(lambda: not [f for f in os.listdir(got.parent) if f.endswith(".part")]))
check("no half-written big.bin", not (got.parent / "big.bin").exists())

print("\n[10] Garbage / invalid input is survived")
s = socket.create_connection(("127.0.0.1", 5102))
s.sendall(b"GET / HTTP/1.1\r\n\r\n" + b"\x00" * 64)
time.sleep(0.5)
s.close()
check("server still alive after garbage", B.mgr.listening)

print("\n[11] UDP discovery message handling")
d = PeerDiscovery("me", lambda: None)
d._handle(json.dumps({"app": config.APP_ID, "type": "announce", "peer_id": "xyz", "username": "Zed", "port": 5050}).encode(), ("192.168.1.9", 5051))
d._handle(b"not json", ("1.2.3.4", 1))
d._handle(json.dumps({"app": "other", "type": "announce", "peer_id": "q", "username": "q", "port": 1}).encode(), ("1.2.3.4", 1))
pl = d.peers()
check("valid announce stored, junk ignored", len(pl) == 1 and pl[0]["ip"] == "192.168.1.9" and pl[0]["port"] == 5050)

print("\n[12] History database")
st = A.mgr.db.stats()
check("history counts completed transfers", st["Sent"][0] >= 3 and st["Received"][0] >= 1)

A.mgr.stop(); B.mgr.stop()
print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
