"""EQ editor window for the Moondrop DAWN PRO 2 (opened by right-clicking the EQ pill).

- graph: drag a band's dot to change frequency/gain, mouse wheel over the graph changes the
  selected band's Q; click a dot to select it
- table: exact values per band (on/off, type, Hz, dB, Q) + preamp
- every change is previewed live on the DAC (RAM only, via HardwareEQ.preview)
- Save overwrites the profile file (old copy kept in versions\\eq-profiles\\), Save as new
  creates a new file, Cancel/close puts the chosen profile back
"""
import math
import os
import shutil
import time
import tkinter as tk

import dawn_eq

BG, PANEL, LINE, TXT, DIM = "#16181f", "#1f222b", "#2c303b", "#e8e8ee", "#8a8d99"
ACCENT = "#ffffff"
COLORS = ["#ff8a80", "#ffd180", "#ffff8d", "#b9f6ca", "#80d8ff", "#8c9eff", "#ea80fc", "#cfd8dc"]
TYPES = [("PK", 2), ("LSC", 1), ("HSC", 3), ("LP", 4), ("HP", 5)]
TYPE_NAME = {v: k for k, v in TYPES}
GW, GH = 620, 230            # graph size (logical px)
FMIN, FMAX, DBR = 20, 20000, 15
HERE = os.path.dirname(os.path.abspath(__file__))
VERS_DIR = os.path.join(os.path.dirname(HERE), "versions", "eq-profiles")


def fx(f):
    return math.log10(f / FMIN) / math.log10(FMAX / FMIN) * GW


def xf(x):
    return FMIN * (FMAX / FMIN) ** (min(max(x, 0), GW) / GW)


def gy(db):
    return GH / 2 - db * (GH / 2) / DBR


def yg(y):
    return (GH / 2 - y) * DBR / (GH / 2)


class EQEditor:
    def __init__(self, master, hweq, scale=1.0, log=print):
        self.hw, self.log, self.k = hweq, log, scale
        hweq.reload()
        if not hweq.profiles:
            raise RuntimeError("no profiles in eq-profiles")
        self.label, self.path = hweq.profiles[hweq.idx]
        self.preamp, self.bands = dawn_eq.parse_profile(self.path)
        self.sel = 0
        self.drag = False
        self.dirty = False

        k = self.k
        self.win = w = tk.Toplevel(master)
        w.title(f"EQ – {self.label}")
        w.configure(bg=BG)
        w.attributes("-topmost", True)
        w.protocol("WM_DELETE_WINDOW", self.cancel)
        w.resizable(False, False)
        self.font = ("Segoe UI", int(10 * k))
        self.font_b = ("Segoe UI Semibold", int(10 * k))

        top = tk.Frame(w, bg=BG)
        top.pack(fill="x", padx=int(14 * k), pady=(int(12 * k), int(4 * k)))
        tk.Label(top, text="Tên", bg=BG, fg=DIM, font=self.font).pack(side="left")
        self.name = tk.StringVar(value=self.label)
        tk.Entry(top, textvariable=self.name, bg=PANEL, fg=TXT, insertbackground=TXT, relief="flat",
                 font=self.font_b, width=22).pack(side="left", padx=(int(6 * k), int(16 * k)), ipady=int(3 * k))
        tk.Label(top, text="Preamp dB", bg=BG, fg=DIM, font=self.font).pack(side="left")
        self.pre_var = tk.StringVar(value=f"{self.preamp:.1f}")
        self._spin(top, self.pre_var, -20, 0, 0.5, self.on_pre).pack(side="left", padx=int(6 * k))
        self.status = tk.Label(top, text="", bg=BG, fg=DIM, font=self.font)
        self.status.pack(side="right")

        self.cv = tk.Canvas(w, width=int(GW * k), height=int(GH * k), bg=PANEL, highlightthickness=0)
        self.cv.pack(padx=int(14 * k), pady=int(6 * k))
        self.cv.bind("<Button-1>", self.on_down)
        self.cv.bind("<B1-Motion>", self.on_move)
        self.cv.bind("<ButtonRelease-1>", lambda e: setattr(self, "drag", False))
        self.cv.bind("<MouseWheel>", self.on_wheel)

        tbl = tk.Frame(w, bg=BG)
        tbl.pack(padx=int(14 * k), pady=int(4 * k))
        for c, h in enumerate(["", "Bật", "Loại", "Tần số Hz", "Gain dB", "Q"]):
            tk.Label(tbl, text=h, bg=BG, fg=DIM, font=self.font).grid(row=0, column=c, padx=int(4 * k))
        self.rows = []
        for i, b in enumerate(self.bands):
            r = {}
            r["dot"] = tk.Label(tbl, text=f"● {i + 1}", bg=BG, fg=COLORS[i], font=self.font_b, cursor="hand2")
            r["dot"].grid(row=i + 1, column=0, padx=int(4 * k), sticky="w")
            r["dot"].bind("<Button-1>", lambda e, i=i: self.select(i))
            r["on"] = tk.BooleanVar(value=b.get("on", True))
            tk.Checkbutton(tbl, variable=r["on"], bg=BG, activebackground=BG, selectcolor=PANEL,
                           fg=TXT, command=lambda i=i: self.on_row(i)).grid(row=i + 1, column=1)
            r["type"] = tk.StringVar(value=TYPE_NAME.get(b.get("type", 2), "PK"))
            om = tk.OptionMenu(tbl, r["type"], *[t for t, _ in TYPES], command=lambda _v, i=i: self.on_row(i))
            om.configure(bg=PANEL, fg=TXT, activebackground=LINE, activeforeground=TXT, relief="flat",
                         highlightthickness=0, font=self.font, width=4)
            om["menu"].configure(bg=PANEL, fg=TXT, font=self.font)
            om.grid(row=i + 1, column=2, padx=int(4 * k), pady=1)
            r["freq"] = tk.StringVar(value=str(int(b["freq"])))
            r["gain"] = tk.StringVar(value=f"{b['gain']:.1f}")
            r["q"] = tk.StringVar(value=f"{b['q']:.2f}")
            self._spin(tbl, r["freq"], 20, 20000, 10, lambda i=i: self.on_row(i), w=7).grid(row=i + 1, column=3, padx=int(4 * k))
            self._spin(tbl, r["gain"], -20, 20, 0.1, lambda i=i: self.on_row(i)).grid(row=i + 1, column=4, padx=int(4 * k))
            self._spin(tbl, r["q"], 0.1, 20, 0.05, lambda i=i: self.on_row(i)).grid(row=i + 1, column=5, padx=int(4 * k))
            self.rows.append(r)

        bot = tk.Frame(w, bg=BG)
        bot.pack(fill="x", padx=int(14 * k), pady=(int(8 * k), int(12 * k)))
        tk.Label(bot, text="Kéo chấm: tần số/gain · Lăn chuột: Q · Chỉ nạp tạm, rút DAC ra là về EQ gốc",
                 bg=BG, fg=DIM, font=("Segoe UI", int(9 * k))).pack(side="left")
        for txt, cmd in (("Huỷ", self.cancel), ("Lưu thành mới", self.save_new), ("Lưu", self.save)):
            tk.Button(bot, text=txt, command=cmd, bg=PANEL if txt != "Lưu" else "#e8e8ee",
                      fg=TXT if txt != "Lưu" else "#111", activebackground=LINE, relief="flat",
                      font=self.font_b, padx=int(12 * k), pady=int(3 * k)).pack(side="right", padx=int(4 * k))

        self.redraw()
        w.update_idletasks()
        sw, sh = w.winfo_screenwidth(), w.winfo_screenheight()
        w.geometry(f"+{(sw - w.winfo_width()) // 2}+{(sh - w.winfo_height()) // 3}")
        w.focus_force()

    # ---------------------------------------------------------------- widgets
    def _spin(self, parent, var, lo, hi, step, cb, w=5):
        sp = tk.Spinbox(parent, textvariable=var, from_=lo, to=hi, increment=step, width=w,
                        bg=PANEL, fg=TXT, buttonbackground=LINE, insertbackground=TXT, relief="flat",
                        font=self.font, command=cb, justify="right")
        sp.bind("<Return>", lambda e: cb())
        sp.bind("<FocusOut>", lambda e: cb())
        return sp

    # ---------------------------------------------------------------- model <-> ui
    def on_pre(self):
        try:
            self.preamp = max(-20.0, min(0.0, float(self.pre_var.get())))
        except ValueError:
            pass
        self.pre_var.set(f"{self.preamp:.1f}")
        self.changed()

    def on_row(self, i):
        r, b = self.rows[i], self.bands[i]
        try:
            b["freq"] = int(max(20, min(20000, float(r["freq"].get()))))
            b["gain"] = round(max(-20.0, min(20.0, float(r["gain"].get()))), 1)
            b["q"] = round(max(0.1, min(20.0, float(r["q"].get()))), 2)
        except ValueError:
            pass
        b["type"] = dict(TYPES).get(r["type"].get(), 2)
        b["on"] = r["on"].get()
        self.sync_row(i)
        self.sel = i
        self.changed()

    def sync_row(self, i):
        r, b = self.rows[i], self.bands[i]
        r["freq"].set(str(int(b["freq"])))
        r["gain"].set(f"{b['gain']:.1f}")
        r["q"].set(f"{b['q']:.2f}")

    def select(self, i):
        self.sel = i
        self.redraw()

    def changed(self):
        self.dirty = True
        self.redraw()
        self.hw.preview(self.bands, self.preamp)
        self.status.configure(text="đang nghe thử (chưa lưu)" if self.hw.connected else "DAC chưa cắm")

    # ---------------------------------------------------------------- graph
    def redraw(self):
        cv, k = self.cv, self.k
        cv.delete("all")
        for f in (20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000):
            x = fx(f) * k
            cv.create_line(x, 0, x, GH * k, fill=LINE)
            cv.create_text(x + 3 * k, GH * k - 8 * k, text=f"{f // 1000}k" if f >= 1000 else str(f),
                           fill=DIM, anchor="w", font=("Segoe UI", int(8 * k)))
        for db in range(-DBR, DBR + 1, 5):
            y = gy(db) * k
            cv.create_line(0, y, GW * k, y, fill=LINE if db else "#454a58")
            if db and abs(db) < DBR:
                cv.create_text(4 * k, y - 7 * k, text=f"{db:+d}", fill=DIM, anchor="w",
                               font=("Segoe UI", int(8 * k)))
        xs = [i * GW / 180 for i in range(181)]
        fs = [xf(x) for x in xs]
        # selected band alone (soft), then the total curve
        sb = self.bands[self.sel]
        if sb.get("on", True):
            one = dawn_eq.response_db([sb], fs)
            cv.create_line(*[v for x, d in zip(xs, one) for v in (x * k, gy(max(-DBR, min(DBR, d))) * k)],
                           fill=COLORS[self.sel], width=1, dash=(3, 3), smooth=True)
        tot = dawn_eq.response_db(self.bands, fs, self.preamp)
        cv.create_line(*[v for x, d in zip(xs, tot) for v in (x * k, gy(max(-DBR, min(DBR, d))) * k)],
                       fill=ACCENT, width=max(2, int(2 * k)), smooth=True)
        for i, b in enumerate(self.bands):
            x, y = fx(b["freq"]) * k, gy(b["gain"] if b.get("type", 2) not in (4, 5) else 0) * k
            r = (7 if i == self.sel else 5) * k
            cv.create_oval(x - r, y - r, x + r, y + r, fill=COLORS[i] if b.get("on", True) else PANEL,
                           outline="#ffffff" if i == self.sel else COLORS[i], width=2 if i == self.sel else 1)
            cv.create_text(x, y - r - 7 * k, text=str(i + 1), fill=COLORS[i], font=("Segoe UI", int(8 * k)))
        for i, r in enumerate(self.rows):
            r["dot"].configure(bg=LINE if i == self.sel else BG)

    def on_down(self, e):
        k = self.k
        best, bd = None, 1e9
        for i, b in enumerate(self.bands):
            x, y = fx(b["freq"]) * k, gy(b["gain"] if b.get("type", 2) not in (4, 5) else 0) * k
            dd = (x - e.x) ** 2 + (y - e.y) ** 2
            if dd < bd:
                best, bd = i, dd
        if best is not None and bd <= (14 * k) ** 2:
            self.sel, self.drag = best, True
            self.redraw()

    def on_move(self, e):
        if not self.drag:
            return
        b = self.bands[self.sel]
        b["freq"] = int(round(xf(e.x / self.k)))
        if b.get("type", 2) not in (4, 5):
            b["gain"] = round(max(-DBR, min(DBR, yg(e.y / self.k))) * 2) / 2
        b["on"] = True
        self.rows[self.sel]["on"].set(True)
        self.sync_row(self.sel)
        self.changed()

    def on_wheel(self, e):
        b = self.bands[self.sel]
        b["q"] = round(max(0.1, min(20.0, b["q"] * (1.1 if e.delta > 0 else 1 / 1.1))), 2)
        self.sync_row(self.sel)
        self.changed()

    # ---------------------------------------------------------------- save / cancel
    def _write(self, path, name):
        if os.path.exists(path):
            os.makedirs(VERS_DIR, exist_ok=True)
            stamp = time.strftime("%Y%m%d-%H%M%S")
            shutil.copy2(path, os.path.join(VERS_DIR, f"{os.path.splitext(os.path.basename(path))[0]}.{stamp}.txt"))
        with open(path, "w", encoding="utf-8") as f:
            f.write(dawn_eq.format_profile(name, self.preamp, self.bands))
        self.hw.select(path)
        self.hw.preview(self.bands, self.preamp)
        self.log(f"EQ editor: saved '{name}' -> {os.path.basename(path)}")
        self.dirty = False
        self.win.destroy()

    def save(self):
        self._write(self.path, self.name.get().strip() or self.label)

    def save_new(self):
        name = self.name.get().strip() or "EQ mới"
        if name == self.label:
            name += " (mới)"
        folder = os.path.dirname(self.path)
        nums = [int(f[:2]) for f in os.listdir(folder) if f[:2].isdigit()]
        n = max(nums, default=0) + 1
        slug = "".join(c if c.isalnum() else "-" for c in name.lower()).strip("-")[:30] or "eq"
        self._write(os.path.join(folder, f"{n:02d}-{slug}.txt"), name)

    def cancel(self):
        if self.dirty:
            self.hw.revert()
        self.win.destroy()
