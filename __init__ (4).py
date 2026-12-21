"""File transfer logic (sender, receiver, integrity helpers)."""
import time
import uuid
from dataclasses import dataclass, field
from typing import Optional

FINAL_STATUSES = {"Completed", "Rejected", "Failed", "Cancelled"}
ACTIVE_STATUSES = {"Queued", "Preparing", "Waiting for approval", "Transferring", "Verifying"}


@dataclass
class TransferInfo:
    """Everything the GUI/database needs to know about one transfer."""
    tid: str                 # protocol transfer id (chosen by the sender)
    direction: str           # "Sent" or "Received"
    name: str
    size: int
    peer_name: str
    peer_ip: str
    local_name: str
    status: str = "Queued"
    done: int = 0
    error: str = ""
    sha256: str = ""
    saved_path: str = ""
    db_id: Optional[int] = None
    uid: str = field(default_factory=lambda: uuid.uuid4().hex[:10])  # local unique key
    last_emit: float = 0.0
    started: float = field(default_factory=time.time)
