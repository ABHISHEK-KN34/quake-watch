"""Quake Watch desktop. Runs as the signed-in user. No inbound connections."""

import ctypes as ct
import datetime as dt
import os
import shutil
import sys
import threading
import time
import tkinter as tk
from ctypes import wintypes as wt
from pathlib import Path
from tkinter import messagebox, ttk

from pipeline import Engine, localday

ROOT = Path(__file__).resolve().parent
START = (
    Path(os.environ["APPDATA"])
    / "Microsoft/Windows/Start Menu/Programs/Startup/Quake Watch.lnk"
)
BLUE = "#70e2cf"
GOLD = "#ffbd72"
RED = "#ff766b"
BG = "#091521"
PANEL = "#102335"
TEXT = "#eff7fd"
SUB = "#a2bbcf"
LINE = "#213c50"
# Simplified equirectangular coast outlines, drawn locally. Coordinates are lon/lat.
LAND = [
    "-168,66 -156,71 -142,70 -123,70 -115,67 -101,72 -84,69 -96,60 -83,54 -78,61 -65,58 -60,53 -55,51 -61,46 -66,45 -72,41 -76,36 -80,32 -80,25 -84,29 -90,29 -97,26 -96,19 -90,19 -87,22 -86,16 -83,14 -79,9 -77,8 -81,7 -87,12 -96,16 -104,19 -110,27 -114,31 -111,24 -116,30 -123,38 -124,48 -131,54 -142,60 -151,59 -163,55 -157,61 -166,62",
    "-73,77 -61,82 -30,84 -12,80 -20,70 -42,60 -51,63 -56,72",
    "-81,8 -75,11 -69,12 -60,8 -50,1 -48,-1 -36,-6 -35,-10 -42,-22 -49,-26 -54,-34 -62,-40 -67,-47 -65,-54 -71,-55 -75,-48 -73,-34 -70,-22 -78,-10 -81,-4 -78,2",
    "-17,15 -16,23 -9,31 -6,36 10,37 18,32 25,31 32,31 35,24 43,12 51,12 48,5 42,-1 39,-10 41,-16 35,-22 31,-30 22,-35 17,-34 12,-19 14,-12 10,-3 9,4 0,5 -7,4 -14,9",
    "-10,36 -9,43 -2,44 -5,48 4,52 9,54 10,57 5,59 15,68 26,71 34,69 39,65 48,68 59,68 69,73 78,70 95,77 109,75 121,72 136,72 146,71 162,69 177,69 180,65 170,61 159,60 161,53 156,51 155,58 143,59 138,54 141,48 132,43 129,42 129,35 125,39 120,38 122,31 119,25 109,21 106,16 109,10 105,9 101,14 104,2 99,6 98,15 90,22 86,21 80,13 77,8 73,16 68,24 60,25 57,26 54,24 58,23 51,16 44,12 40,20 35,28 33,32 36,36 27,37 25,40 23,36 15,44 17,40 15,38 11,43 6,43 1,42 -4,36",
    "112,-22 114,-15 124,-14 129,-11 136,-12 140,-17 143,-10 146,-17 153,-26 151,-34 145,-39 139,-35 131,-32 124,-34 115,-35",
    "130,-2 140,-2 149,-6 151,-10 141,-8",
    "95,5 105,-3 107,-7 101,-4",
    "109,6 119,7 118,-4 111,-3",
    "105,-6 115,-7 114,-9 106,-8",
    "130,32 137,35 141,41 145,44 143,42 140,35 134,33",
    "119,18 123,19 125,8 121,10",
    "166,-46 173,-40 178,-37 176,-41 168,-47",
    "44,-16 50,-12 49,-23 45,-26",
    "-8,50 -5,58 0,57 2,51",
    "-24,64 -17,67 -13,64",
    "-108,76 -101,79 -76,82 -65,76 -77,72",
    "-180,-76 -120,-74 -74,-72 -63,-64 -58,-75 -20,-72 10,-70 60,-68 90,-67 140,-66 165,-73 180,-76 180,-90 -180,-90",
]


def stamp(t):
    return (
        dt.datetime.fromtimestamp(float(t)).strftime("%d %b %Y  %H:%M:%S")
        if t
        else "Never"
    )


def elapsed(occurred, now):
    # Subtract POSIX instants, never local clock labels (DST, midnight).
    delta = now - occurred
    if delta < 0:
        return "Future time" if delta <= -60 else "Just now"
    days, seconds = divmod(int(delta), 86400)
    hours, seconds = divmod(seconds, 3600)
    minutes, seconds = divmod(seconds, 60)
    if days:
        return f"{days}d {hours}h ago"
    if hours:
        return f"{hours}h {minutes:02d}m ago"
    if minutes:
        return f"{minutes}m {seconds:02d}s ago"
    return f"{seconds}s ago" if seconds else "Just now"


def local_event(t):
    return dt.datetime.fromtimestamp(t).strftime("%d %b %H:%M:%S")


def age(t):
    delta = max(0, int(time.time() - float(t)))
    return (
        str(delta) + "s"
        if delta < 60
        else (
            str(delta // 60) + "m"
            if delta < 3600
            else "%dh %02dm" % (delta // 3600, delta % 3600 // 60)
        )
    )


def color(m):
    return SUB if m is None else RED if m >= 5 else GOLD if m >= 3 else BLUE


def label(p, t, size=10, fg=TEXT, bold=False, **kw):
    return tk.Label(
        p,
        text=t,
        fg=fg,
        bg=p["bg"],
        font=("Segoe UI", -size, "bold" if bold else "normal"),
        anchor="w",
        **kw,
    )


def button(p, t, fn, accent=False):
    b = tk.Button(
        p,
        text=t,
        command=fn,
        font=("Segoe UI", -13, "bold"),
        bg=BLUE if accent else LINE,
        fg=BG if accent else TEXT,
        activebackground="#85c9cb",
        activeforeground=BG,
        relief="flat",
        bd=0,
        padx=13,
        pady=8,
        cursor="hand2",
        takefocus=True,
    )
    b.pack(side="left", padx=(0, 7))
    return b


def frame(p, bg=BG, **kw):
    f = tk.Frame(p, bg=bg, **kw)
    return f


def active():
    class L(ct.Structure):
        _fields_ = [("size", wt.UINT), ("tick", wt.DWORD)]

    u = ct.windll.user32
    u.OpenInputDesktop.restype = wt.HANDLE
    desktop = u.OpenInputDesktop(0, False, 0x0100)
    if not desktop:
        return False
    u.CloseDesktop(wt.HANDLE(desktop))
    last = L(ct.sizeof(L), 0)
    return (
        u.GetLastInputInfo(ct.byref(last))
        and ((ct.windll.kernel32.GetTickCount() - last.tick) & 0xFFFFFFFF) < 8000
    )


class Watch:
    def __init__(self, win, engine, signal):
        self.w = win
        self.e = engine
        self.signal = signal
        self.dialog = None
        self.rows = []
        self.stats = []
        self.meta = {}
        self.view = []
        self.selected = None
        self.day = localday(time.time())
        self.last = None
        win.title("Quake Watch   |   USGS Earthquakes")
        win.configure(bg=BG)
        win.geometry(
            "%dx%d"
            % (
                min(1230, win.winfo_screenwidth() - 60),
                min(850, win.winfo_screenheight() - 100),
            )
        )
        win.minsize(900, 640)
        win.protocol("WM_DELETE_WINDOW", self.hide)
        if (ROOT / "Quake.ico").exists():
            win.iconbitmap(str(ROOT / "Quake.ico"))
        outer = frame(win)
        outer.pack(fill="both", expand=True, padx=24, pady=16)
        head = frame(outer)
        head.pack(fill="x")
        label(head, "QUAKE  WATCH", 26, BLUE, True).pack(side="left")
        label(head, "    /    USGS    ·    PAST 24 HOURS", 13, SUB, True).pack(
            side="left", pady=(6, 0)
        )
        ctl = frame(head)
        ctl.pack(side="right")
        if (ROOT / "Startup.lnk").is_file():
            self.start = button(ctl, "", self.toggle)
            self.startcaption()
        button(ctl, "Quit", self.quit)
        bar = frame(outer, PANEL)
        bar.pack(fill="x", pady=(12, 6))
        self.state = label(bar, "", 15, BLUE, True)
        self.state.pack(side="left", padx=14, pady=11)
        actions = frame(bar, PANEL)
        actions.pack(side="right", padx=4, pady=6)
        button(actions, "Daily approval", self.prompt, True)
        self.refresh = button(actions, "Refresh now", self.manual)
        self.stop = button(
            actions, "Stop today", lambda: self.decide("stopped", localday(time.time()))
        )
        self.fresh = label(outer, "", 13, SUB)
        self.fresh.pack(fill="x")
        self.error = label(outer, "", 13, GOLD)
        self.error.pack(fill="x")
        cards = frame(outer)
        cards.pack(fill="x", pady=(3, 11))
        self.values = []
        for i, name in enumerate(
            ["EARTHQUAKES", "LARGEST MAGNITUDE", "M 5 AND ABOVE", "MEAN DEPTH"]
        ):
            cards.grid_columnconfigure(i, weight=1, uniform="cards")
            card = frame(cards, PANEL)
            card.grid(row=0, column=i, sticky="ew", padx=(0, 8 if i < 3 else 0))
            label(card, name, 11, SUB, True).pack(fill="x", padx=13, pady=(9, 0))
            value = label(card, "—", 24, TEXT, True)
            value.pack(fill="x", padx=13, pady=(0, 9))
            self.values.append(value)
        filters = frame(outer)
        filters.pack(fill="x", pady=(0, 10))
        self.query = tk.StringVar()
        self.minmag = tk.StringVar(value="All magnitudes")
        self.hours = tk.StringVar(value="24 hours")
        for var, options in [
            (self.minmag, ["All magnitudes", "M 1+", "M 2.5+", "M 4+", "M 5+", "M 6+"]),
            (self.hours, ["24 hours", "12 hours", "6 hours", "1 hour"]),
        ]:
            box = ttk.Combobox(
                filters,
                textvariable=var,
                values=options,
                state="readonly",
                width=16,
                font=("Segoe UI", -14),
            )
            box.pack(side="left", padx=(0, 10), ipady=3)
        label(filters, "Place or ID  ", 13, SUB).pack(side="left")
        tk.Entry(
            filters,
            textvariable=self.query,
            bg=LINE,
            fg=TEXT,
            insertbackground=TEXT,
            relief="flat",
            font=("Segoe UI", -15),
            width=21,
        ).pack(side="left", ipady=5, padx=(0, 8))
        button(filters, "Reset", self.reset)
        label(filters, "M < 3     ", 12, BLUE, True).pack(side="right")
        label(filters, "3 ≤ M < 5     ", 12, GOLD, True).pack(side="right")
        label(filters, "M 5+     ", 12, RED, True).pack(side="right")
        pane = frame(outer)
        pane.pack(fill="both", expand=True)
        pane.columnconfigure(0, weight=5, uniform="layout")
        pane.columnconfigure(1, weight=5, uniform="layout")
        pane.rowconfigure(0, weight=1)
        left = frame(pane, PANEL)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        label(left, "EPICENTRES    /    SELECT A POINT", 12, SUB, True).pack(
            anchor="w", padx=12, pady=(8, 0)
        )
        self.chart = tk.Canvas(
            left, bg=PANEL, highlightthickness=0, height=115, width=1
        )
        self.chart.pack(side="bottom", fill="x")
        self.map = tk.Canvas(left, bg=PANEL, highlightthickness=0, height=1, width=1)
        self.map.pack(fill="both", expand=True)
        self.map.bind("<Configure>", lambda e: self.draw())
        self.map.bind("<Button-1>", self.near)
        right = frame(pane, PANEL)
        right.grid(row=0, column=1, sticky="nsew")
        self.caption = label(right, "LATEST EVENTS", 12, SUB, True)
        self.caption.pack(fill="x", padx=12, pady=9)
        style = ttk.Style()
        style.theme_use("clam")
        style.configure(
            "Treeview",
            background=PANEL,
            foreground=TEXT,
            fieldbackground=PANEL,
            rowheight=27,
            borderwidth=0,
            font=("Segoe UI", -13),
        )
        style.configure(
            "Treeview.Heading",
            background=LINE,
            foreground=TEXT,
            font=("Segoe UI", -12, "bold"),
        )
        style.map("Treeview", background=[("selected", "#245368")])
        self.detail = label(
            right, "", 13, BLUE, wraplength=375, justify="left", height=5
        )
        self.detail.pack(side="bottom", fill="x", padx=12, pady=4)
        self.table = ttk.Treeview(
            right,
            columns=("Mag", "Local time", "Elapsed", "Location"),
            show="headings",
            height=3,
            selectmode="browse",
        )
        for col, width in zip(self.table["columns"], (44, 119, 104, 160)):
            self.table.column(col, width=width, minwidth=40, stretch=col == "Location")
            self.table.heading(col, text=col, anchor="w")
        scroll = ttk.Scrollbar(right, command=self.table.yview)
        scroll.pack(side="right", fill="y")
        self.table.configure(yscrollcommand=scroll.set)
        self.table.pack(fill="both", expand=True, padx=(8, 0))
        self.table.bind("<<TreeviewSelect>>", self.select)
        self.footer = label(outer, "", 12, SUB)
        self.footer.pack(fill="x", pady=(7, 0))
        for var in (self.query, self.minmag, self.hours):
            var.trace_add("write", lambda *_: self.apply())
        self.reload()
        self.tick()

    def show(self):
        self.w.deiconify()
        self.w.lift()
        self.w.attributes("-topmost", True)
        self.w.after(450, lambda: self.w.attributes("-topmost", False))
        if self.dialog:
            self.dialog.lift()

    def hide(self):
        if self.dialog:
            self.dismiss()
        self.w.withdraw()

    def quit(self):
        if self.e.choice() == "approved":
            self.decide("stopped", localday(time.time()))
        self.w.destroy()

    def startcaption(self):
        self.start.config(
            text="Disable startup" if START.exists() else "Enable startup"
        )

    def toggle(self):
        try:
            if START.exists():
                START.unlink()
            else:
                shutil.copyfile(ROOT / "Startup.lnk", START)
            self.startcaption()
        except OSError as exc:
            messagebox.showerror("Startup shortcut", str(exc))

    def dismiss(self):
        if self.dialog:
            self.dialog.destroy()
            self.dialog = None

    def decide(self, action, day):
        self.dismiss()
        if self.e.decide(action, day) and action == "approved":
            self.run()
        self.update()

    def prompt(self):
        if self.dialog:
            self.dialog.lift()
            return
        now = time.time()
        day = localday(now)
        self.show()
        if self.e.choice() == "approved":
            messagebox.showinfo(
                "Quake Watch",
                "Collection is approved until local midnight. Use Stop today to revoke it.",
                parent=self.w,
            )
            return
        if self.e.choice() == "pending":
            self.e.decide("asked", day)
        self.dialog_day = day
        d = self.dialog = tk.Toplevel(self.w)
        d.title("USGS daily collection permission")
        d.configure(bg=PANEL)
        d.transient(self.w)
        d.resizable(False, False)
        d.protocol("WM_DELETE_WINDOW", self.dismiss)
        d.geometry(
            "+%d+%d"
            % (
                max(0, (self.w.winfo_screenwidth() - 555) // 2),
                max(0, (self.w.winfo_screenheight() - 295) // 2),
            )
        )
        label(d, "DAILY PERMISSION     /     " + day, 13, BLUE, True).pack(
            anchor="w", padx=24, pady=(20, 6)
        )
        label(d, "Collect USGS earthquake data today?", 24, TEXT, True).pack(
            anchor="w", padx=24, pady=(0, 9)
        )
        label(
            d,
            "If you approve, this PC will request the public past-day earthquake feed from earthquake.usgs.gov now and every minute until local midnight. Data stays in local SQLite. No location or files are uploaded.",
            15,
            TEXT,
            wraplength=490,
            justify="left",
        ).pack(anchor="w", padx=24)
        label(
            d, "Closing or ignoring this question keeps collection off.", 14, GOLD, True
        ).pack(anchor="w", padx=24, pady=12)
        options = frame(d, PANEL)
        options.pack(anchor="w", padx=24, pady=(0, 20))
        button(options, "Approve today", lambda: self.decide("approved", day), True)
        button(options, "Skip today", lambda: self.decide("skipped", day))
        button(options, "Later · 15 min", lambda: self.decide("later", day))
        d.bind("<Escape>", lambda e: self.dismiss())
        d.lift()

    def manual(self):
        if self.e.choice() == "approved":
            self.run(True)

    def run(self, manual=False):
        if self.e.busy:
            return
        threading.Thread(target=self.e.poll, args=(manual,), daemon=True).start()

    def tick(self):
        now = time.time()
        day = localday(now)
        if self.dialog and self.dialog_day != day:
            self.dismiss()
        if ct.windll.kernel32.WaitForSingleObject(wt.HANDLE(self.signal), 0) == 0:
            self.show()
        if self.e.choice() == "pending" and active():
            self.prompt()
        if self.e.due():
            self.run()
        change = (self.e.get("success"), self.e.get("failed"))
        if change != self.last:
            self.reload()
            self.last = change
        self.refresh_ages(now)
        self.update()
        self.w.after(1000, self.tick)

    def update(self):
        choice = self.e.choice()
        on = choice == "approved"
        meta = self.meta
        state = {
            "pending": "Awaiting permission",
            "asked": "Awaiting permission",
            "later": "Reminder deferred",
            "skipped": "Skipped today",
            "stopped": "Stopped today",
            "expired": "Permission expired",
            "approved": "Approved until midnight",
        }[choice]
        if on:
            state += "   ·   " + (
                "Fetching…"
                if self.e.busy
                else "next check in %ds"
                % max(0, int(float(self.e.get("next", 0)) - time.time()))
            )
        self.state.config(text=state, fg=BLUE if on else GOLD)
        for b in (self.refresh, self.stop):
            b.config(state="normal" if on else "disabled")
        self.fresh.config(
            text="Last success   "
            + stamp(meta.get("success"))
            + "      /      Feed generated   "
            + stamp(meta.get("generated"))
            + (
                "   ·   " + age(meta["generated"]) + " old"
                if meta.get("generated")
                else ""
            )
            + "      /      Local time"
        )
        msg = "No snapshot yet. Nothing is collected without daily approval."
        if meta.get("success"):
            msg = "Elapsed time uses your PC clock. Filters use the feed time. Select a row or point for details."
        if meta.get("error"):
            msg = (
                "Failed "
                + stamp(meta.get("failed"))
                + "   ·   "
                + meta["error"][:75]
                + ("   ·   Will retry" if on else "")
            )
        self.error.config(text=msg, fg=GOLD if meta.get("error") or not on else SUB)

    def reset(self):
        self.query.set("")
        self.hours.set("24 hours")
        self.minmag.set("All magnitudes")

    def reload(self):
        self.rows, self.stats, self.meta = self.e.snapshot()
        self.apply()

    def apply(self):
        query = self.query.get().strip().casefold()
        low = self.minmag.get()
        hours = int(self.hours.get().split()[0])
        end = float(self.meta.get("generated", time.time()))
        self.view = [
            r
            for r in self.rows
            if r["occurred"] >= end - hours * 3600
            and (not query or query in (r["place"] + " " + r["id"]).casefold())
            and (
                low.startswith("All")
                or r["mag"] != None
                and r["mag"] >= float(low[2:-1])
            )
        ]
        mags = [r["mag"] for r in self.view if r["mag"] != None]
        n = len(self.view)
        vals = [
            str(n),
            ("%.1f" % max(mags)) if mags else "—",
            str(sum(m >= 5 for m in mags)),
            ("%.1f km" % (sum(r["depth"] for r in self.view) / n)) if n else "—",
        ]
        for lab, v in zip(self.values, vals):
            lab.config(text=v if self.meta.get("success") else "—")
        self.caption.config(
            text="LATEST EVENTS    /    "
            + (str(n) + " MATCHES" if self.meta.get("success") else "NO SNAPSHOT")
        )
        previous = self.chosen if hasattr(self, "chosen") else None
        scroll = self.table.yview()[0]
        self.table.delete(*self.table.get_children())
        self.selected = None
        self.chosen = None
        now = time.time()
        self.labels = []
        for i, r in enumerate(self.view):
            self.table.insert(
                "",
                "end",
                iid=str(i),
                values=(
                    "—" if r["mag"] is None else "%.1f" % r["mag"],
                    local_event(r["occurred"]),
                    elapsed(r["occurred"], now),
                    r["place"],
                ),
            )
            self.labels.append(
                (local_event(r["occurred"]), elapsed(r["occurred"], now))
            )
            if r["id"] == previous:
                self.selected = i
                self.chosen = previous
        self.detail.config(
            text="Select a row or a map point."
            if n
            else "No matching events."
            if self.meta.get("success")
            else "Waiting for the first successful refresh."
        )
        self.footer.config(
            text="Source: USGS Earthquake Hazards Program    ·    Local SQLite    ·    "
            + str(sum(r["events"] for r in self.stats))
            + " in snapshot    ·    "
            + self.meta.get("invalid", "0")
            + " invalid    ·    "
            + self.meta.get("duplicates", "0")
            + " duplicate    ·    Close hides to background"
        )
        if self.selected is not None:
            self.table.selection_set(str(self.selected))
            self.table.yview_moveto(scroll)
            self.show_details(now)
        self.draw()

    def refresh_ages(self, now):
        for i, r in enumerate(self.view):
            t = r["occurred"]
            values = (local_event(t), elapsed(t, now))
            if self.labels[i] != values:
                if self.labels[i][0] != values[0]:
                    self.table.set(str(i), "Local time", values[0])
                self.table.set(str(i), "Elapsed", values[1])
                self.labels[i] = values
        if self.selected is not None:
            self.show_details(now)
            self.map.itemconfigure("elapsed", text=self.labels[self.selected][1])

    def show_details(self, now):
        r = self.view[self.selected]
        t = r["occurred"]
        age_text = elapsed(t, now)
        if age_text == "Future time":
            age_text = "Future timestamp · check PC clock"
        local = (
            dt.datetime.fromtimestamp(t).astimezone().strftime("%d %b %Y %H:%M:%S %z")
        )
        self.detail.config(
            text=f"{local}   /   {age_text}\n{r['id']}    ·    {r['lat']:.3f}°, {r['lon']:.3f}°   /   {r['depth']:.1f} km deep\n{r['place']}"
        )

    def select(self, *_):
        sel = self.table.selection()
        if not sel:
            return
        self.selected = int(sel[0])
        self.chosen = self.view[self.selected]["id"]
        self.show_details(time.time())
        self.draw()

    def near(self, event):
        if not self.points:
            return
        d, i = min(
            ((x - event.x) ** 2 + (y - event.y) ** 2, i)
            for i, (x, y) in enumerate(self.points)
        )
        if d <= 225:
            self.table.selection_set(str(i))
            self.table.see(str(i))

    def draw(self):
        c = self.map
        c.delete("all")
        w, h = c.winfo_width(), c.winfo_height()
        self.points = []
        if w < 40 or h < 40:
            return
        scale = min((w - 16) / 360, (h - 8) / 180)

        def xy(lon, lat):
            return (w / 2 + lon * scale, h / 2 - lat * scale)

        for lon in range(-180, 181, 30):
            c.create_line(*xy(lon, 90), *xy(lon, -90), fill=LINE)
        for lat in range(-90, 91, 30):
            c.create_line(*xy(-180, lat), *xy(180, lat), fill=LINE)
        for poly in LAND:
            c.create_polygon(
                [xy(*map(float, pt.split(","))) for pt in poly.split()],
                fill="#28495c",
                outline="#396074",
            )
        for i, r in enumerate(self.view):
            x, y = xy(r["lon"], r["lat"])
            self.points.append((x, y))
            a = max(2, (r["mag"] or 0) * 1.3)
            c.create_oval(x - a, y - a, x + a, y + a, fill=color(r["mag"]), outline="")
        if self.selected is not None:
            x, y = self.points[self.selected]
            c.create_oval(x - 10, y - 10, x + 10, y + 10, outline=TEXT, width=2)
            tx = max(62, min(w - 62, x))
            ty = y - 26 if y > 45 else y + 26
            c.create_rectangle(
                tx - 57, ty - 12, tx + 57, ty + 12, fill=BG, outline=BLUE
            )
            c.create_text(
                tx,
                ty,
                text=self.labels[self.selected][1],
                fill=TEXT,
                font=("Segoe UI", -13, "bold"),
                tags="elapsed",
            )
        if not self.view:
            c.create_rectangle(
                w / 2 - 137, h / 2 - 20, w / 2 + 137, h / 2 + 20, fill=BG, outline=LINE
            )
            c.create_text(
                w / 2,
                h / 2,
                text="No matches"
                if self.meta.get("success")
                else "No earthquake data loaded",
                font=("Segoe UI", -15, "bold"),
                fill=TEXT,
            )
        c = self.chart
        c.delete("all")
        w = c.winfo_width()
        c.create_text(
            12,
            11,
            text="EVENTS PER HOUR    /    ROLLING WINDOW",
            fill=SUB,
            anchor="w",
            font=("Segoe UI", -12, "bold"),
        )
        if not self.meta.get("success"):
            return
        n = int(self.hours.get().split()[0])
        end = float(self.meta["generated"])
        counts = [0] * n
        for r in self.view:
            counts[n - 1 - min(n - 1, max(0, int((end - r["occurred"]) / 3600)))] += 1
        step = (w - 28) / n
        for i, num in enumerate(counts):
            x = 14 + i * step
            top = 87 - 48 * num / max(1, max(counts))
            c.create_rectangle(x, top, x + step - 3, 87, fill=BLUE, outline="")
            if num:
                c.create_text(
                    x + (step - 3) / 2,
                    top - 8,
                    text=num,
                    fill=TEXT,
                    font=("Segoe UI", -10),
                )
        for x, anchor, t in [(14, "w", end - n * 3600), (w - 14, "e", end)]:
            c.create_text(
                x,
                101,
                text=dt.datetime.fromtimestamp(t).strftime("%d %b %H:%M"),
                anchor=anchor,
                fill=SUB,
                font=("Segoe UI", -11),
            )


if __name__ == "__main__":
    kernel = ct.windll.kernel32
    kernel.CreateEventW.restype = wt.HANDLE
    event = kernel.CreateEventW(None, False, False, "Local\\QuakeWatchStandalone_v1")
    if kernel.GetLastError() == 183:
        if "--startup" not in sys.argv:
            kernel.SetEvent(wt.HANDLE(event))
        sys.exit()
    root = tk.Tk()
    if "--startup" in sys.argv:
        root.withdraw()
    app = Watch(root, Engine(ROOT / "earthquakes.sqlite3"), event)
    if "--startup" not in sys.argv:
        app.show()
        if app.e.choice() == "pending":
            app.prompt()
    root.mainloop()
