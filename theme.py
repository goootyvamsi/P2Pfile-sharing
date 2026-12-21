"""Dark navy theme + small reusable widgets."""
import os
import subprocess
import sys
import tkinter as tk
from tkinter import messagebox, ttk
from pathlib import Path

import config

C = config.COLORS
FONT = config.FONT_FAMILY


def setup_theme(root):
    root.configure(bg=C["bg"])
    s = ttk.Style(root)
    s.theme_use("clam")
    for opt, val in (("background", C["input"]), ("foreground", C["text"]),
                     ("selectBackground", C["accent"]), ("selectForeground", "#ffffff")):
        root.option_add(f"*TCombobox*Listbox.{opt}", val)
    root.option_add("*TCombobox*Listbox.font", (FONT, 10))

    s.configure(".", background=C["bg"], foreground=C["text"], font=(FONT, 10), bordercolor=C["border"],
                focuscolor=C["bg"], troughcolor=C["input"])
    s.configure("TFrame", background=C["bg"])
    for name, bg in (("Card", C["card"]), ("Sidebar", C["sidebar"]), ("Row", C["card2"])):
        s.configure(f"{name}.TFrame", background=bg)
        s.configure(f"{name}.TLabel", background=bg, foreground=C["text"])
    s.configure("TLabel", background=C["bg"], foreground=C["text"])
    s.configure("Title.TLabel", font=(FONT, 22, "bold"))
    s.configure("Subtitle.TLabel", foreground=C["muted"])
    s.configure("Muted.TLabel", foreground=C["muted"])
    s.configure("CardMuted.TLabel", background=C["card"], foreground=C["muted"])
    s.configure("CardTitle.TLabel", background=C["card"], foreground=C["muted"], font=(FONT, 8, "bold"))
    s.configure("CardValue.TLabel", background=C["card"], font=(FONT, 17, "bold"))
    s.configure("CardHeading.TLabel", background=C["card"], font=(FONT, 12, "bold"))
    s.configure("Big.TLabel", background=C["card"], font=("Consolas", 20, "bold"), foreground=C["accent_hover"])
    s.configure("RowMuted.TLabel", background=C["card2"], foreground=C["muted"])
    s.configure("Brand.TLabel", background=C["sidebar"], font=(FONT, 15, "bold"))
    s.configure("SidebarMuted.TLabel", background=C["sidebar"], foreground=C["muted"], font=(FONT, 9))

    s.configure("TButton", background=C["card2"], foreground=C["text"], borderwidth=0, focusthickness=0,
                padding=(16, 9), font=(FONT, 10, "bold"), lightcolor=C["card2"], darkcolor=C["card2"],
                bordercolor=C["card2"])
    s.map("TButton", background=[("active", C["hover"]), ("disabled", C["card"])],
          foreground=[("disabled", C["muted"])], lightcolor=[("active", C["hover"])],
          darkcolor=[("active", C["hover"])])
    for name, col, hov in (("Accent", C["accent"], C["accent_hover"]), ("Danger", "#B91C1C", C["danger"])):
        s.configure(f"{name}.TButton", background=col, foreground="#ffffff", lightcolor=col, darkcolor=col, bordercolor=col)
        s.map(f"{name}.TButton", background=[("active", hov), ("disabled", C["card2"])],
              lightcolor=[("active", hov)], darkcolor=[("active", hov)])
    s.configure("Nav.TButton", background=C["sidebar"], foreground=C["muted"], anchor="w", padding=(20, 12),
                font=(FONT, 11), lightcolor=C["sidebar"], darkcolor=C["sidebar"], bordercolor=C["sidebar"])
    s.map("Nav.TButton", background=[("active", C["card"])], foreground=[("active", C["text"])],
          lightcolor=[("active", C["card"])], darkcolor=[("active", C["card"])])
    s.configure("NavActive.TButton", background=C["card2"], foreground="#ffffff", anchor="w", padding=(20, 12),
                font=(FONT, 11, "bold"), lightcolor=C["card2"], darkcolor=C["card2"], bordercolor=C["accent"])
    s.map("NavActive.TButton", background=[("active", C["card2"])])

    s.configure("TEntry", fieldbackground=C["input"], foreground=C["text"], insertcolor=C["text"], padding=8,
                lightcolor=C["input"], darkcolor=C["input"], bordercolor=C["border"])
    s.map("TEntry", bordercolor=[("focus", C["accent"])], lightcolor=[("focus", C["accent"])],
          darkcolor=[("focus", C["accent"])])
    s.configure("TCombobox", fieldbackground=C["input"], background=C["card2"], foreground=C["text"],
                arrowcolor=C["text"], padding=7, lightcolor=C["input"], darkcolor=C["input"], bordercolor=C["border"])
    s.map("TCombobox", fieldbackground=[("readonly", C["input"])], foreground=[("readonly", C["text"])],
          selectbackground=[("readonly", C["input"])], selectforeground=[("readonly", C["text"])])
    s.configure("Card.TCheckbutton", background=C["card"], foreground=C["text"])
    s.map("Card.TCheckbutton", background=[("active", C["card"])])

    s.configure("Treeview", background=C["card"], fieldbackground=C["card"], foreground=C["text"],
                rowheight=30, borderwidth=0, font=(FONT, 10),
                bordercolor=C["card"], lightcolor=C["card"], darkcolor=C["card"])
    s.configure("Treeview.Heading", background=C["card2"], foreground=C["muted"], relief="flat",
                padding=8, font=(FONT, 9, "bold"))
    s.map("Treeview.Heading", background=[("active", C["hover"])])
    s.map("Treeview", background=[("selected", C["accent"])], foreground=[("selected", "#ffffff")])
    s.configure("Vertical.TScrollbar", background=C["card2"], troughcolor=C["bg"], bordercolor=C["bg"],
                arrowcolor=C["muted"], lightcolor=C["card2"], darkcolor=C["card2"])
    # clam paints a scrollbar light grey when there is nothing to scroll ("disabled"); blend it in instead
    s.map("Vertical.TScrollbar", background=[("disabled", C["bg"]), ("active", C["hover"])],
          lightcolor=[("disabled", C["bg"])], darkcolor=[("disabled", C["bg"])],
          arrowcolor=[("disabled", C["bg"])])
    for name, col in (("", C["accent"]), ("Ok.", C["success"]), ("Bad.", C["danger"])):
        s.configure(f"{name}Horizontal.TProgressbar", troughcolor=C["input"], background=col,
                    bordercolor=C["input"], lightcolor=col, darkcolor=col, thickness=10)


def card(parent, padding=18):
    return ttk.Frame(parent, style="Card.TFrame", padding=padding)


def header(parent, title, subtitle=""):
    f = ttk.Frame(parent)
    ttk.Label(f, text=title, style="Title.TLabel").pack(anchor="w")
    if subtitle:
        ttk.Label(f, text=subtitle, style="Subtitle.TLabel").pack(anchor="w", pady=(2, 0))
    return f


def make_tree(parent, columns, height=8):
    """columns: [(id, heading, width, anchor)] -> (frame, tree)"""
    frame = ttk.Frame(parent, style="Card.TFrame")
    tree = ttk.Treeview(frame, columns=[c[0] for c in columns], show="headings", height=height, selectmode="browse")
    for cid, text, width, anchor in columns:
        tree.heading(cid, text=text)
        tree.column(cid, width=width, minwidth=50, anchor=anchor, stretch=True)
    sb = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=sb.set)
    tree.grid(row=0, column=0, sticky="nsew")
    sb.grid(row=0, column=1, sticky="ns")
    frame.rowconfigure(0, weight=1)
    frame.columnconfigure(0, weight=1)
    for tag, col in (("ok", C["success"]), ("bad", C["danger"]), ("warn", C["warning"])):
        tree.tag_configure(tag, foreground=col)
    return frame, tree


def status_tag(status):
    return {"Completed": "ok", "Failed": "bad", "Rejected": "warn", "Cancelled": "warn"}.get(status, "")


def status_color(status):
    return {"Completed": C["success"], "Failed": C["danger"], "Rejected": C["warning"],
            "Cancelled": C["warning"]}.get(status, C["accent_hover"])


def open_folder(path):
    path = str(path)
    try:
        Path(path).mkdir(parents=True, exist_ok=True)
        if sys.platform.startswith("win"):
            os.startfile(path)           # opens the FOLDER in Explorer
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
    except Exception as e:
        messagebox.showerror("Cannot open folder", str(e))


def show_in_folder(file_path):
    """Reveal a file in the file manager (never opens/executes the file itself)."""
    p = Path(file_path)
    if sys.platform.startswith("win") and p.exists():
        subprocess.Popen(["explorer", f"/select,{p}"])
    else:
        open_folder(p.parent)


class StatCard(ttk.Frame):
    def __init__(self, parent, title):
        super().__init__(parent, style="Card.TFrame", padding=(18, 14))
        ttk.Label(self, text=title.upper(), style="CardTitle.TLabel").pack(anchor="w")
        self.value = ttk.Label(self, text="-", style="CardValue.TLabel")
        self.value.pack(anchor="w", pady=(6, 0))
        self.sub = ttk.Label(self, text=" ", style="CardMuted.TLabel")
        self.sub.pack(anchor="w")

    def set(self, value, sub=" ", color=None):
        self.value.configure(text=value, foreground=color or C["text"])
        self.sub.configure(text=sub)


class BasePage(ttk.Frame):
    """Every page: gets the App, may react to on_show() and on_event()."""

    def __init__(self, parent, app):
        super().__init__(parent, padding=(28, 24))
        self.app = app

    def refresh(self):
        pass

    def on_show(self):
        self.refresh()

    def on_event(self, name, **kw):
        pass

    def refresh_if_visible(self):
        if self.winfo_ismapped():
            self.refresh()
