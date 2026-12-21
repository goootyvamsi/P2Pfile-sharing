"""Wire protocol for P2P FileShare.

Every message is ONE frame:

    +--------+------------+-------------+----------------+-----------------+
    | magic  | header_len | payload_len | JSON header    | binary payload  |
    | "PF"   | uint32 BE  | uint32 BE   | (UTF-8)        | (file chunk)    |
    +--------+------------+-------------+----------------+-----------------+

TCP is a byte stream, so frames are re-assembled with recv_exact(), which
loops until the exact number of bytes has arrived (partial reads are normal).
Control messages carry only a JSON header; FILE_CHUNK frames also carry up to
CHUNK_SIZE bytes of raw file data, so files never have to fit in memory.
"""
import json
import socket
import struct
import sys

import config

MAGIC = b"PF"
_HEAD = struct.Struct(">2sII")

# Message types
HELLO = "HELLO"              # identity exchange right after connecting
FILE_OFFER = "FILE_OFFER"    # sender -> receiver: name, size, sha256
FILE_ACCEPT = "FILE_ACCEPT"  # receiver -> sender
FILE_REJECT = "FILE_REJECT"  # receiver -> sender
FILE_CHUNK = "FILE_CHUNK"    # sender -> receiver: header + raw bytes
FILE_END = "FILE_END"        # sender -> receiver: all chunks sent
FILE_RESULT = "FILE_RESULT"  # receiver -> sender: integrity verdict
FILE_CANCEL = "FILE_CANCEL"  # either side
BYE = "BYE"                  # graceful disconnect


class ProtocolError(Exception):
    """The remote side sent something that is not valid protocol data."""


def recv_exact(sock, n):
    """Read exactly n bytes (handles partial TCP reads)."""
    if n == 0:
        return b""
    buf = bytearray(n)
    view = memoryview(buf)
    got = 0
    while got < n:
        r = sock.recv_into(view[got:], n - got)
        if r == 0:
            raise ConnectionError("Peer closed the connection")
        got += r
    return bytes(buf)


def encode_frame(header, payload=b""):
    raw = json.dumps(header, separators=(",", ":")).encode("utf-8")
    if len(raw) > config.MAX_HEADER_SIZE or len(payload) > config.MAX_PAYLOAD_SIZE:
        raise ProtocolError("frame too large")
    return _HEAD.pack(MAGIC, len(raw), len(payload)) + raw + payload


def send_frame(sock, header, payload=b""):
    sock.sendall(encode_frame(header, payload))


def recv_frame(sock):
    magic, hlen, plen = _HEAD.unpack(recv_exact(sock, _HEAD.size))
    if magic != MAGIC:
        raise ProtocolError("bad magic (not a P2P FileShare peer)")
    if hlen == 0 or hlen > config.MAX_HEADER_SIZE or plen > config.MAX_PAYLOAD_SIZE:
        raise ProtocolError("invalid frame size")
    raw = recv_exact(sock, hlen)
    payload = recv_exact(sock, plen)
    try:
        header = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise ProtocolError("header is not valid JSON")
    if not isinstance(header, dict) or not isinstance(header.get("type"), str):
        raise ProtocolError("header has no message type")
    return header, payload


def enable_keepalive(sock):
    """Detect silently dead peers (laptop lid closed, Wi-Fi dropped...)."""
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        if sys.platform.startswith("win"):
            sock.ioctl(socket.SIO_KEEPALIVE_VALS, (1, 10000, 3000))
        else:
            for name, val in (("TCP_KEEPIDLE", 10), ("TCP_KEEPINTVL", 3), ("TCP_KEEPCNT", 3)):
                if hasattr(socket, name):
                    sock.setsockopt(socket.IPPROTO_TCP, getattr(socket, name), val)
    except (OSError, AttributeError, ValueError):
        pass
