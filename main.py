"""P2P FileShare - entry point.   Run with:  python main.py"""
import sys
import tkinter as tk
from tkinter import messagebox, simpledialog

import config
from config import Settings
from database.db_manager import Database
from gui.app import App


def main():
    if sys.platform.startswith("win"):
        try:                                   # crisp text on high-DPI Windows laptops
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass

    settings = Settings()
    root = tk.Tk()
    root.geometry("1180x740")

    if not settings["username"]:               # first run: register an identity
        name = simpledialog.askstring(config.APP_NAME, "Welcome! Choose a username that other peers will see:",
                                      initialvalue=config.default_username(), parent=root)
        name = "".join(c for c in (name or "") if c.isprintable()).strip()[:32]
        settings["username"] = name or config.default_username()
        settings.save()

    try:
        db = Database(config.DB_PATH)
    except Exception as e:
        messagebox.showerror(config.APP_NAME, f"Cannot open the history database:\n{e}")
        return
    app = App(root, settings, db)
    root.protocol("WM_DELETE_WINDOW", app.on_close)
    root.mainloop()


if __name__ == "__main__":
    main()
