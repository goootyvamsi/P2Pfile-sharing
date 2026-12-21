"""Receiving side of a file transfer: write chunks, hash them, verify."""
import hashlib
import os
import uuid
from pathlib import Path

from transfer.integrity import is_within, unique_path


class TransferError(Exception):
    pass


class IncomingTransfer:
    def __init__(self, info, dest_dir, safe_name, expected_sha256):
        self.info = info
        self.dest_dir = Path(dest_dir)
        self.safe_name = safe_name
        self.expected = expected_sha256.lower()
        self.hasher = hashlib.sha256()
        self.received = 0
        self.next_seq = 0
        self.fh = None
        self.part_path = None

    def open(self):
        """Create a private temp file; the final name is only claimed after SHA-256 passes."""
        self.dest_dir.mkdir(parents=True, exist_ok=True)
        self.part_path = self.dest_dir / f".{uuid.uuid4().hex}.part"
        self.fh = open(self.part_path, "xb")

    def write_chunk(self, seq, data):
        if self.fh is None:
            raise TransferError("transfer is not open")
        if not isinstance(seq, int) or seq != self.next_seq:
            raise TransferError("chunk out of order")
        if self.received + len(data) > self.info.size:
            raise TransferError("peer sent more data than announced")
        self.fh.write(data)
        self.hasher.update(data)
        self.received += len(data)
        self.next_seq += 1

    def finish(self):
        """Verify and move into place. Returns (final_path, sha256). Raises TransferError."""
        self._close()
        if self.received != self.info.size:
            self.abort()
            raise TransferError(f"incomplete file: got {self.received} of {self.info.size} bytes")
        digest = self.hasher.hexdigest()
        if digest != self.expected:
            self.abort()
            raise TransferError("SHA-256 mismatch - file was corrupted in transit and was discarded")
        while True:
            final = unique_path(self.dest_dir, self.safe_name)
            if not is_within(self.dest_dir, final):
                self.abort()
                raise TransferError("unsafe destination path")
            try:
                os.rename(self.part_path, final)   # never overwrites on Windows
                break
            except FileExistsError:
                continue
        self.part_path = None
        return final, digest

    def abort(self):
        self._close()
        if self.part_path is not None:
            try:
                os.remove(self.part_path)
            except OSError:
                pass
            self.part_path = None

    def _close(self):
        if self.fh is not None:
            try:
                self.fh.close()
            except OSError:
                pass
            self.fh = None
