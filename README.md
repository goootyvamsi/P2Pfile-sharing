# P2P FileShare - Peer-to-Peer File Sharing over TCP

Desktop app (Python 3 + Tkinter) for the Computer Networks lab. Every computer runs its own TCP
server **and** client, so each one is both sender and receiver. No central server, no cloud.
Standard library only (socket, threading, json, sqlite3, hashlib, tkinter, pathlib, os).

## Run it

```bat
cd P2P_FileShare
python main.py
```
(On Windows you can also use `py -3 main.py` or double-click `run.bat`.)
Check Tkinter first if unsure: `python -c "import tkinter; print('Tk OK')"`
Linux only: `sudo apt install python3-tk`

Headless protocol self-test (no GUI): `python tests/selftest.py`
**This uses localhost only. It proves the protocol logic, not that two laptops can reach each other.**

## Two-laptop test (Windows, same Wi-Fi)

**Laptop A**
1. `python main.py`, enter a username (e.g. `Vamsi`).
2. Open **Connect to Peer** - note "Your address", e.g. `192.168.1.23:5050`.

**Laptop B**
1. `python main.py`, enter a username (e.g. `Friend`).
2. **Connect to Peer** -> type Laptop A's IP and port -> **Connect Peer**.
   (Or open **Available Peers**; if UDP broadcast works, A appears there - double-click it.)

**Then (either direction)**
1. **Send Files** -> choose peer -> **Add files…** -> **Send**.
2. The receiver gets an **Accept / Reject / Save to…** dialog.
3. Both sides see live progress bars. After the last byte the receiver verifies SHA-256;
   the sender is told "Completed" only if the hash matched.
4. Check **Transfer History** and **Received Files**.

## Windows Firewall (the #1 problem)

The first time Python listens, Windows asks to allow it - tick **Private networks** and click Allow.
If you missed it, or connecting from the other laptop times out, run in **Command Prompt as Administrator**
on the laptop that is being connected TO (and on both if you want discovery):

```bat
netsh advfirewall firewall add rule name="P2P FileShare TCP" dir=in action=allow protocol=TCP localport=5050
netsh advfirewall firewall add rule name="P2P FileShare UDP discovery" dir=in action=allow protocol=UDP localport=5051
```
Remove later with: `netsh advfirewall firewall delete rule name="P2P FileShare TCP"` (same for UDP).

## Troubleshooting

| Symptom | Fix |
|---|---|
| "Timed out connecting" | Firewall rule above; both on same Wi-Fi; correct IP (`ipconfig` -> IPv4 Address). |
| "Connection refused" | Other app not running / not listening (check its status bar) / wrong port. |
| Wi-Fi says same network but still fails | Router **AP/client isolation** or "guest network" blocks peers. Use a phone hotspot or a different Wi-Fi. |
| Available Peers is empty | Broadcast is often blocked. Use **Connect to Peer** with IP:port instead. |
| "Port unavailable" at startup | Another program (or second copy of the app) uses 5050. Change the port in **Settings**. |
| VPN active | Disable it, or it may route/hide the LAN address. |
| Wrong IP shown | The app shows the interface used for the default route; with several adapters, pick the Wi-Fi IP from `ipconfig`. |
| `localhost` / `127.0.0.1` works but laptops don't | Normal when the firewall blocks inbound traffic from the LAN - fix the firewall rule, test with the real IP. |

## Protocol (networking/protocol.py)

Every message is one frame: `"PF" | header_len (u32) | payload_len (u32) | JSON header | binary payload`.
`recv_exact()` loops until the exact byte count arrives, so partial TCP reads are handled.

```
A -> B   HELLO {peer_id, username, port, version}      (both sides, right after connect)
A -> B   FILE_OFFER {transfer_id, name, size, sha256}
B -> A   FILE_ACCEPT | FILE_REJECT {reason}             (after the user decides)
A -> B   FILE_CHUNK {transfer_id, seq} + 64 KB bytes    (repeated; file never fully in RAM)
A -> B   FILE_END
B -> A   FILE_RESULT {ok, reason}                       (SHA-256 verdict)
either   FILE_CANCEL, BYE
```
Several transfers share one connection; chunks are separate frames, so a transfer in each direction can run at once.
Discovery: UDP broadcast on port 5051 (`announce` / `who` / `bye` JSON datagrams).

## Security & reliability

- Incoming files always need your approval; offers above the size limit (Settings) are auto-rejected.
- File names are sanitised (directories, `..`, illegal characters, Windows reserved names removed);
  data is written to a private `.part` file first, so nothing can land outside the chosen folder.
- Existing files are never overwritten (`name (1).ext`).
- SHA-256 is computed while receiving and compared with the sender's hash; mismatches are deleted.
- Malformed/oversized frames, bad JSON, wrong versions and unknown peers are rejected or ignored.
- Lost peers (keep-alive + socket errors) fail their transfers cleanly and remove partial files.
- Received files are **never opened or executed** by the app.
- **There is NO encryption.** Traffic is plain TCP, so use trusted networks only.

## Layout

```
main.py  config.py  requirements.txt  run.bat
networking/  protocol.py  server.py (listener + PeerManager)  client.py (PeerConnection)  peer_discovery.py
transfer/    file_sender.py  file_receiver.py  integrity.py
gui/         app.py (window+nav)  theme.py  dashboard.py  peer_panel.py  transfer_panel.py  history_panel.py  settings_panel.py
database/    db_manager.py (SQLite: transfers + peers)
tests/       selftest.py
received_files/   data/ (settings.json + SQLite DB are created here)
```
Pages: Dashboard · Connect to Peer · Available Peers · Send Files · Received Files · Transfer History · Settings.
