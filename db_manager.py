"""SQLite storage for transfer history and known peers."""
import sqlite3
import threading
from datetime import datetime
from pathlib import Path

_FIELDS = {"status", "detail", "size", "sha256", "saved_path", "filename"}


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


class Database:
    def __init__(self, path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(str(path), check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        with self._lock:
            self._db.executescript("""
                CREATE TABLE IF NOT EXISTS transfers (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    filename TEXT NOT NULL, sender TEXT, receiver TEXT, direction TEXT,
                    size INTEGER, peer_ip TEXT, status TEXT, detail TEXT DEFAULT '',
                    sha256 TEXT DEFAULT '', saved_path TEXT DEFAULT '',
                    started_at TEXT, finished_at TEXT);
                CREATE TABLE IF NOT EXISTS peers (
                    peer_id TEXT PRIMARY KEY, username TEXT, ip TEXT, port INTEGER,
                    first_seen TEXT, last_seen TEXT, times_connected INTEGER DEFAULT 1);
            """)
            self._db.execute("UPDATE transfers SET status='Failed', detail='Interrupted (app closed)', "
                             "finished_at=? WHERE status IN ('Queued','Preparing','Waiting for approval',"
                             "'Transferring','Verifying')", (_now(),))
            self._db.commit()

    def _run(self, sql, params=()):
        with self._lock:
            cur = self._db.execute(sql, params)
            self._db.commit()
            return cur

    def _all(self, sql, params=()):
        with self._lock:
            return [dict(r) for r in self._db.execute(sql, params).fetchall()]

    def add_transfer(self, info, finished=False):
        sent = info.direction == "Sent"
        cur = self._run(
            "INSERT INTO transfers (filename, sender, receiver, direction, size, peer_ip, status, detail,"
            " started_at, finished_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (info.name, info.local_name if sent else info.peer_name, info.peer_name if sent else info.local_name,
             info.direction, info.size, info.peer_ip, info.status, info.error, _now(), _now() if finished else None))
        return cur.lastrowid

    def update_transfer(self, db_id, finished=False, **fields):
        fields = {k: v for k, v in fields.items() if k in _FIELDS}
        if finished:
            fields["finished_at"] = _now()
        if not fields:
            return
        cols = ", ".join(f"{k}=?" for k in fields)
        self._run(f"UPDATE transfers SET {cols} WHERE id=?", (*fields.values(), db_id))

    def list_transfers(self, direction=None, status=None, limit=500):
        sql, params = "SELECT * FROM transfers WHERE 1=1", []
        if direction:
            sql += " AND direction=?"
            params.append(direction)
        if status:
            sql += " AND status=?"
            params.append(status)
        sql += " ORDER BY id DESC LIMIT ?"
        params.append(limit)
        return self._all(sql, params)

    def stats(self):
        out = {}
        for d in ("Sent", "Received"):
            rows = self._all("SELECT COUNT(*) c, COALESCE(SUM(size),0) b FROM transfers "
                             "WHERE direction=? AND status='Completed'", (d,))
            out[d] = (rows[0]["c"], rows[0]["b"])
        return out

    def clear_history(self):
        self._run("DELETE FROM transfers")

    def upsert_peer(self, peer_id, username, ip, port):
        self._run("INSERT INTO peers (peer_id, username, ip, port, first_seen, last_seen) VALUES (?,?,?,?,?,?) "
                  "ON CONFLICT(peer_id) DO UPDATE SET username=excluded.username, ip=excluded.ip, "
                  "port=excluded.port, last_seen=excluded.last_seen, times_connected=times_connected+1",
                  (peer_id, username, ip, port, _now(), _now()))

    def list_peers(self):
        return self._all("SELECT * FROM peers ORDER BY last_seen DESC")

    def close(self):
        with self._lock:
            self._db.close()
