"""Central configuration and persisted user settings for P2P FileShare."""
import getpass
import json
from pathlib import Path

APP_NAME = "P2P FileShare"
APP_VERSION = "1.0.0"
APP_ID = "P2PFileShare"
PROTOCOL_VERSION = 1

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "p2p_fileshare.db"
SETTINGS_PATH = DATA_DIR / "settings.json"
DEFAULT_DOWNLOAD_DIR = BASE_DIR / "received_files"

# ---- Networking -----------------------------------------------------------
DEFAULT_PORT = 5050            # TCP listening port (file transfers / messages)
DISCOVERY_PORT = 5051          # UDP port used for LAN broadcast discovery
DISCOVERY_INTERVAL = 3.0       # seconds between announcements
DISCOVERY_PEER_TTL = 12.0      # forget a peer after this many silent seconds
CHUNK_SIZE = 64 * 1024         # file data is streamed in 64 KB chunks
MAX_HEADER_SIZE = 64 * 1024    # max JSON header per frame
MAX_PAYLOAD_SIZE = 256 * 1024  # max binary payload per frame
MAX_CONNECTIONS = 20
CONNECT_TIMEOUT = 6.0
HELLO_TIMEOUT = 6.0
OFFER_TIMEOUT = 180.0          # how long a sender waits for Accept/Reject
RESULT_TIMEOUT = 120.0         # how long a sender waits for the final verdict
DEFAULT_MAX_FILE_MB = 2048

# Files with these extensions get an extra warning in the accept dialog.
# (The app NEVER opens or executes received files.)
RISKY_EXTENSIONS = {
    ".exe", ".msi", ".bat", ".cmd", ".com", ".scr", ".ps1", ".vbs", ".js",
    ".jar", ".lnk", ".reg", ".dll", ".sh", ".apk", ".app", ".hta",
}

# ---- Look & feel ----------------------------------------------------------
FONT_FAMILY = "Segoe UI"
COLORS = {
    "bg": "#0A1222", "sidebar": "#0D1830", "card": "#111E38", "card2": "#1A2B4C",
    "hover": "#243A63", "input": "#0B1730", "border": "#22365C",
    "accent": "#3B82F6", "accent_hover": "#5B9AFF",
    "text": "#E8EEFA", "muted": "#8EA3C7",
    "success": "#22C55E", "danger": "#EF4444", "warning": "#F59E0B",
}


def default_username() -> str:
    try:
        return getpass.getuser()
    except Exception:
        return "Peer"


class Settings:
    """Tiny JSON-backed settings store."""

    DEFAULTS = {
        "username": "",
        "port": DEFAULT_PORT,
        "download_dir": str(DEFAULT_DOWNLOAD_DIR),
        "max_file_mb": DEFAULT_MAX_FILE_MB,
        "discovery": True,
    }

    def __init__(self, path=SETTINGS_PATH):
        self.path = Path(path)
        self._data = dict(self.DEFAULTS)
        self.load()

    def load(self):
        try:
            loaded = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(loaded, dict):
            return
        for key, default in self.DEFAULTS.items():
            if key in loaded and isinstance(loaded[key], type(default)):
                self._data[key] = loaded[key]

    def save(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self._data, indent=2), encoding="utf-8")
        except OSError:
            pass

    def __getitem__(self, key):
        return self._data[key]

    def __setitem__(self, key, value):
        self._data[key] = value
