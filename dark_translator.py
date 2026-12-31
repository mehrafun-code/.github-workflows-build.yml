import json
import os
import sys
import traceback

# Windowed .exe mein console nahi hota; kuch libraries isse crash karti hain.
for _name in ("stdout", "stderr"):
    if getattr(sys, _name) is None:
        setattr(sys, _name, open(os.devnull, "w", encoding="utf-8"))

import tkinter as tk
from tkinter import colorchooser, filedialog, font as tkfont, ttk

import engine
import winapps

BG, PANEL, GOLD, LINE, RED = "#120d08", "#1c130b", "#f2b233", "#6b4a17", "#e8200a"
FG, CREAM, GREEN, MUTED = "#f5e6c8", "#f5e6c8", "#6dffb0", "#b8a888"
HEAD = "Bahnschrift"
LANGS = {"Hindi": "hi", "Punjabi": "pa"}
SOURCES = {"Auto": None, "English": "en", "Japanese": "ja", "Korean": "ko", "Chinese": "zh"}
DATA_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "DarkTranslator")
SETTINGS = os.path.join(DATA_DIR, "settings.json")
DEFAULTS = {"lang": "Hindi", "source": "Auto", "font": "Nirmala UI", "size": 26,
            "bold": True, "italic": False, "fg": "#ffffff", "bg": "#000000",
            "apps": [], "last": ""}


def resource(name):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, name)


def load_settings():
    try:
        with open(SETTINGS, encoding="utf-8") as f:
            return {**DEFAULTS, **json.load(f)}
    except (OSError, ValueError):
        return dict(DEFAULTS)


class App:
    def __init__(self, root):
        self.root, self.cfg, self.session, self.labels = root, load_settings(), None, {}
        root.title("Dark Translator")
        root.configure(bg=BG, padx=18, pady=14)
        root.resizable(False, False)
        self._style()
        self._header()
        self._source_panel()
        self._text_panel()
        self._controls()
        self._overlay()
        self.refresh()
        self.apply_style()
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.after(100, self.poll)

    # ---------- UI ----------
    def _style(self):
        s = ttk.Style()
        s.theme_use("clam")
        s.configure("TCombobox", fieldbackground=BG, background=PANEL, foreground=FG,
                    arrowcolor=GOLD, bordercolor=GOLD, padding=5)
        s.map("TCombobox", fieldbackground=[("readonly", BG)], foreground=[("readonly", FG)])

    def _header(self):
        row = tk.Frame(self.root, bg=BG)
        row.pack(fill="x")
        if os.path.exists(resource("logo.png")):
            img = tk.PhotoImage(file=resource("logo.png"))
            self.root.iconphoto(True, img)
            self.icon, self.logo = img, img.subsample(3)
            tk.Label(row, image=self.logo, bg=CREAM).pack(side="left", padx=(0, 14))
        tk.Label(row, text="DARK TRANSLATOR", bg=BG, fg=GOLD,
                 font=(HEAD, 24, "bold")).pack(side="left")
        self.state = tk.Label(row, text="● SYSTEM READY", bg=BG, fg=GREEN,
                              font=(HEAD, 11, "bold"))
        self.state.pack(side="right")
        tk.Frame(self.root, bg=LINE, height=1).pack(fill="x", pady=12)

    def panel(self, parent, title):
        box = tk.Frame(parent, bg=PANEL, highlightthickness=1,
                       highlightbackground=LINE, padx=16, pady=12)
        tk.Label(box, text=title, bg=PANEL, fg=GOLD,
                 font=(HEAD, 11, "bold")).pack(anchor="w", pady=(0, 6))
        return box

    def button(self, parent, text, command, color=GOLD, size=11):
        return tk.Button(parent, text=text, command=command, bg=PANEL, fg=color,
                         activebackground=GOLD, activeforeground=BG, relief="solid",
                         bd=1, padx=10, pady=3, font=(HEAD, size, "bold"), cursor="hand2")

    def combo(self, parent, values, value, width=10):
        box = ttk.Combobox(parent, values=values, state="readonly", width=width)
        box.set(value)
        return box

    def _source_panel(self):
        top = tk.Frame(self.root, bg=BG)
        top.pack(fill="x")
        top.columnconfigure((0, 1), weight=1, uniform="col")

        left = self.panel(top, "TARGET GAME / APP")
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        self.app_box = ttk.Combobox(left, state="readonly", width=38)
        self.app_box.pack(fill="x")
        row = tk.Frame(left, bg=PANEL)
        row.pack(fill="x", pady=8)
        self.button(row, "⟳ SCAN APPS", self.refresh).pack(side="left")
        self.button(row, "+ ADD APP", self.add_app).pack(side="left", padx=6)
        self.button(row, "REMOVE", self.remove_app, MUTED).pack(side="left")
        row = tk.Frame(left, bg=PANEL)
        row.pack(fill="x")
        tk.Label(row, text="Game ki bhasha", bg=PANEL, fg=FG).pack(side="left", padx=(0, 8))
        self.source = self.combo(row, list(SOURCES), self.cfg["source"])
        self.source.pack(side="left")

        right = self.panel(top, "OUTPUT LANGUAGE")
        right.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        row = tk.Frame(right, bg=PANEL)
        row.pack(fill="x")
        self.lang = tk.StringVar(value=self.cfg["lang"])
        for name, shown in (("Hindi", "हिन्दी"), ("Punjabi", "ਪੰਜਾਬੀ")):
            tk.Radiobutton(row, text=shown, value=name, variable=self.lang, indicatoron=False,
                           bg=PANEL, fg=FG, selectcolor=LINE, activebackground=GOLD,
                           font=("Nirmala UI", 14, "bold"), pady=4, cursor="hand2"
                           ).pack(side="left", fill="x", expand=True, padx=3)
        self.start_btn = tk.Button(right, text="▶  START", command=self.toggle, bg=RED,
                                   fg="#ffffff", activebackground=GOLD, relief="flat",
                                   font=(HEAD, 16, "bold"), pady=6, cursor="hand2")
        self.start_btn.pack(fill="x", padx=3, pady=(10, 0))

    def _text_panel(self):
        p = tk.Frame(self.root, bg=PANEL, highlightthickness=1,
                     highlightbackground=LINE, padx=16, pady=10)
        p.pack(fill="x", pady=12)
        tk.Label(p, text="TEXT STYLE", bg=PANEL, fg=GOLD,
                 font=(HEAD, 11, "bold")).pack(side="left", padx=(0, 12))
        families = sorted({f for f in tkfont.families() if not f.startswith("@")})
        self.font_box = self.combo(p, families, self.cfg["font"], 18)
        self.font_box.pack(side="left")
        self.size = tk.IntVar(value=self.cfg["size"])
        spin = tk.Spinbox(p, from_=14, to=48, textvariable=self.size, width=4, bg=BG, fg=FG,
                          buttonbackground=PANEL, state="readonly", readonlybackground=BG,
                          command=self.apply_style, font=(HEAD, 12))
        spin.pack(side="left", padx=8)
        self.bold = tk.BooleanVar(value=self.cfg["bold"])
        self.italic = tk.BooleanVar(value=self.cfg["italic"])
        for text, var in (("B", self.bold), ("I", self.italic)):
            tk.Checkbutton(p, text=text, variable=var, command=self.apply_style,
                           indicatoron=False, width=3, bg=PANEL, fg=FG, selectcolor=LINE,
                           font=(HEAD, 12, "bold")).pack(side="left", padx=2)
        self.button(p, "Text color", lambda: self.pick("fg")).pack(side="left", padx=(10, 4))
        self.button(p, "Background", lambda: self.pick("bg")).pack(side="left")
        self.font_box.bind("<<ComboboxSelected>>", lambda _: self.apply_style())

    def _controls(self):
        box = self.live_box = tk.Frame(self.root, bg="#080503", highlightthickness=2,
                                       highlightbackground=GOLD, width=840, height=180)
        box.pack(fill="x")
        box.pack_propagate(False)
        tk.Label(box, text="LIVE SUBTITLE", bg="#080503", fg=GOLD,
                 font=(HEAD, 10, "bold")).pack(pady=(10, 4))
        self.live = tk.Label(box, text="Yahan translation dikhega", wraplength=800)
        self.live.pack(expand=True)
        self.original = tk.Label(box, text="", bg="#080503", fg=MUTED, wraplength=800)
        self.original.pack(pady=(4, 10))
        self.status = tk.Label(self.root, text="Game chalayein, SCAN APPS dabayein, phir START.",
                               bg=BG, fg=FG, wraplength=840, justify="left")
        self.status.pack(anchor="w", pady=(8, 0))

    def _overlay(self):
        w = self.overlay = tk.Toplevel(self.root)
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        w.attributes("-alpha", 0.88)
        width = min(1000, w.winfo_screenwidth() - 100)
        x = (w.winfo_screenwidth() - width) // 2
        w.geometry(f"+{x}+{int(w.winfo_screenheight() * 0.75)}")
        self.sub = tk.Label(w, text="Subtitle yahan dikhega (mouse se khiskayein)",
                            wraplength=width - 40, padx=20, pady=8)
        self.sub.pack()
        self.sub.bind("<ButtonPress-1>",
                      lambda e: setattr(self, "drag", (e.x_root - w.winfo_x(),
                                                       e.y_root - w.winfo_y())))
        self.sub.bind("<B1-Motion>",
                      lambda e: w.geometry(f"+{e.x_root - self.drag[0]}+{e.y_root - self.drag[1]}"))

    # ---------- actions ----------
    def apply_style(self):
        style = " ".join(n for n, on in (("bold", self.bold.get()),
                                         ("italic", self.italic.get())) if on) or "normal"
        self.sub.configure(font=(self.font_box.get(), self.size.get(), style),
                           fg=self.cfg["fg"], bg=self.cfg["bg"])
        self.live.configure(font=self.sub.cget("font"), fg=self.cfg["fg"], bg=self.cfg["bg"])

    def pick(self, key):
        color = colorchooser.askcolor(self.cfg[key], parent=self.root)[1]
        if color:
            self.cfg[key] = color
            self.apply_style()

    def refresh(self):
        running = winapps.windowed_apps()
        self.labels = {f"{exe}  —  {title[:40]}": exe for exe, title in running}
        open_names = {exe.lower() for exe, _ in running}
        for exe in self.cfg["apps"]:
            if exe.lower() not in open_names:
                self.labels[f"{exe}  —  (added)"] = exe
        self.app_box["values"] = list(self.labels)
        current = next((k for k, v in self.labels.items() if v == self.cfg["last"]), "")
        self.app_box.set(current)

    def add_app(self):
        path = filedialog.askopenfilename(parent=self.root, title="Game ya app ki .exe chunein",
                                          filetypes=[("Application", "*.exe")])
        if path:
            exe = os.path.basename(path)
            if exe not in self.cfg["apps"]:
                self.cfg["apps"].append(exe)
            self.cfg["last"] = exe
            self.refresh()
            self.save()

    def remove_app(self):
        exe = self.labels.get(self.app_box.get())
        if exe in self.cfg["apps"]:
            self.cfg["apps"].remove(exe)
            self.cfg["last"] = ""
            self.refresh()
            self.save()

    def save(self):
        self.cfg.update(lang=self.lang.get(), source=self.source.get(),
                        font=self.font_box.get(), size=self.size.get(),
                        bold=self.bold.get(), italic=self.italic.get())
        os.makedirs(DATA_DIR, exist_ok=True)
        with open(SETTINGS, "w", encoding="utf-8") as f:
            json.dump(self.cfg, f, indent=2)

    def toggle(self):
        if self.session:
            self.halt("Ruk gaya.")
            return
        exe = self.labels.get(self.app_box.get())
        pid = winapps.find_root_pid(exe) if exe else None
        if not pid:
            self.status.configure(text="Pehle game chalayein aur list se chunein.", fg=RED)
            return
        self.cfg["last"] = exe
        self.save()
        self.session = engine.Session(pid, LANGS[self.lang.get()], SOURCES[self.source.get()])
        self.start_btn.configure(text="■  STOP")
        self.state.configure(text="● LISTENING")

    def halt(self, message, color=FG):
        self.session.stop.set()
        self.session = None
        self.start_btn.configure(text="▶  START")
        self.state.configure(text="● SYSTEM READY")
        self.status.configure(text=message, fg=color)

    def poll(self):
        while self.session and not self.session.events.empty():
            kind, text = self.session.events.get()
            if kind == "subtitle":
                translated, original = text
                self.sub.configure(text=translated)
                self.live.configure(text=translated)
                self.original.configure(text=original)
            elif kind == "error":
                self.halt(text, RED)
            else:
                self.status.configure(text=text, fg=FG)
        self.root.after(100, self.poll)

    def close(self):
        if self.session:
            self.session.stop.set()
        self.save()
        self.root.destroy()


def selftest():
    """GitHub build ke baad check: model, VAD, translator aur window load hote hain."""
    try:
        import numpy as np
        import winaudio  # noqa: F401
        from deep_translator import GoogleTranslator  # noqa: F401
        engine.transcribe(engine.load_model(), np.zeros(engine.SR, dtype=np.float32), "en")
        winapps.windowed_apps()
        root = tk.Tk()
        App(root)
        root.update()
        root.destroy()
        return 0
    except Exception:
        with open("selftest_error.txt", "w", encoding="utf-8") as f:
            traceback.print_exc(file=f)
        return 1


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    window = tk.Tk()
    App(window)
    window.mainloop()
