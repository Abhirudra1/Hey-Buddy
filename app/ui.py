"""Buddy's window. Drawn with Tk, which comes with Python."""

import ctypes, functools, json, math, queue, random, sys, threading, time, tkinter as tk, winreg
from pathlib import Path
from tkinter import filedialog, font as tkfont

from . import audio, check, claude, config, desktop, knowledge, live, policy, tools, usage, voice, win
from .config import PROGRAM, Config
from .win import Problem


def _light():
    """Has the owner set Windows apps to light?"""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
            return winreg.QueryValueEx(k, "AppsUseLightTheme")[0] == 1
    except OSError:
        return False


LIGHT = _light()
if LIGHT:
    BG, PANEL, RAISED, HOVER, LINE = "#f3f5f2", "#ffffff", "#e4e9e5", "#d8dfda", "#d5dcd7"
    SIDE, TEXT, DIM, TEAL, AMBER, RED, MINE = "#e8ece8", "#18211f", "#586663", "#0b7d6b", "#a35c00", "#c0322f", "#cdeee5"
else:
    BG, PANEL, RAISED, HOVER, LINE = "#151b1a", "#1e2625", "#2a3533", "#36433f", "#33403d"
    SIDE, TEXT, DIM, TEAL, AMBER, RED, MINE = "#101514", "#edf3f1", "#9dafab", "#3ed6ba", "#ffba54", "#ff8580", "#22574d"
ON_TEAL, ON_AMBER = ("#ffffff", "#ffffff") if LIGHT else ("#0c1f1b", "#2a1a00")
# Buddy's face is the same in both.
INK, MINT, SUN, SKY = "#0f1a18", "#3ed6ba", "#ffba54", "#70aaff"
WINDOW = (1100, 760)
WIDE = 780  # from this width the menu on the left shows its words
# Pictures from Windows' own icon font.
ICONS = {"mic": "\ue720", "send": "\ue74a", "stop": "\ue71a", "settings": "\ue713", "back": "\ue72b", "check": "\ue73e", "cross": "\ue711",
         "warn": "\ue7ba", "down": "\ue70d", "paste": "\ue77f", "screen": "\ue7f4", "music": "\ue8d6", "folder": "\ue8b7", "clock": "\ue823", "shield": "\uea18", "key": "\ue8d7",
         "cursor": "\ue8b0", "add": "\ue710", "person": "\ue77b", "sound": "\ue767", "bolt": "\ue945", "link": "\ue71b", "bell": "\uea8f", "play": "\ue768", "doc": "\ue8a5", "book": "\ue82d", "wait": "\ue823", "chat": "\ue8bd", "bin": "\ue74d", "lock": "\ue72e", "chart": "\ue9d2", "coins": "\ue8c7", "memory": "\uea80"}
KINDS = {"pdf": "#e5625e", "docx": "#4d8df0", "xlsx": "#35a56b", "csv": "#35a56b", "pptx": "#e8833a", "png": "#a878e0", "jpg": "#a878e0", "jpeg": "#a878e0", "bmp": "#a878e0"}
ALLOW_DELAY = 1.0  # a click meant for something else cannot approve
QUIET_LIMIT = 120
VOICES = {"Puck": "Upbeat", "Charon": "Calm, informative", "Fenrir": "Excitable", "Orus": "Firm, deep", "Kore": "Firm, clear", "Aoede": "Breezy", "Leda": "Youthful", "Zephyr": "Bright"}
CONTROL_TEXT = (
    "Buddy will be able to see the window in front, click, and type in your apps. It remembers this until you turn it off.\n\n"
    "Everyday steps then happen without questions. Buddy still asks before anything serious, such as sending, paying, deleting, "
    "signing in or installing. It never types into password fields, and never controls terminals or security apps.\n\n"
    "Press Esc at any time to stop it.")
IDEAS = [("screen", "What's on my screen?"), ("music", "Play relaxing music on YouTube"), ("folder", "What's in my Downloads folder?"),
         ("clock", "Remind me to take a break in 30 minutes")]
DOING = {
    "see_screen": "Looking at the screen", "focus_window": "Switching windows", "click": "Clicking", "type_text": "Typing",
    "press_key": "Pressing keys", "scroll": "Scrolling", "open_app": "Opening an app", "open_path": "Opening a file",
    "open_url": "Opening a website", "web_search": "Searching the web", "read_file": "Reading a file",
    "list_folder": "Looking through folders", "find_files": "Looking through folders", "list_folders_allowed": "Looking through folders",
    "write_file": "Writing a file", "make_folder": "Organising files", "move_path": "Organising files", "recycle_path": "Organising files",
    "run_command": "Running a command", "volume": "Changing the volume", "window": "Arranging windows", "browser_profiles": "Checking browser profiles",
    "open_browser": "Opening the browser", "media": "Controlling the music", "brightness": "Changing the brightness", "open_settings_page": "Opening Settings",
    "save_screenshot": "Taking a screenshot", "power": "Using the power button", "remind_me": "Setting a reminder", "read_page": "Reading the whole page", "paste": "Pasting", "knowledge_search": "Checking what I know about you",
    "knowledge_read": "Reading your document", "remember": "Remembering that", "forget": "Forgetting that", "knowledge_add": "Adding to your knowledge", "show_me": "Pointing at it", "lock_computer": "Locking the computer"}

scale = 1.0


def px(n):
    return round(n * scale)


def mix(a, b, k):
    c = [round(int(a[i:i + 2], 16) * (1 - k) + int(b[i:i + 2], 16) * k) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(c)


def svg(w, h, body):
    return tk.PhotoImage(data=f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}">{body}</svg>', format="svg")


@functools.lru_cache(120)
def rounded(w, h, fill, r=10, line=None):
    edge = f'stroke="{line}" stroke-width="{max(1, px(1.5))}"' if line else ""
    m = px(1) if line else 0
    return svg(w, h, f'<rect x="{m}" y="{m}" width="{w - 2 * m}" height="{h - 2 * m}" rx="{px(r)}" fill="{fill}" {edge}/>')


@functools.lru_cache(None)
def _family(*names):
    have = set(tkfont.families())
    return next((n for n in names if n in have), names[-1])


def F(size=11, bold=False):
    kind = "Display" if size >= 14 else "Text"
    if bold:
        return (_family(f"Segoe UI Variable {kind} Semibold", "Segoe UI Semibold"), size)
    return (_family(f"Segoe UI Variable {kind}", "Segoe UI"), size)


def I(size=12):
    return (_family("Segoe Fluent Icons", "Segoe MDL2 Assets"), size)


@functools.lru_cache(40)
def disc(size, fill, ring=0.0):
    """A round button, with a soft ring around it that grows with the voice."""
    c, core = size / 2, size * 0.36
    halo = f'<circle cx="{c}" cy="{c}" r="{core + (c - core) * ring:.1f}" fill="{fill}" fill-opacity="0.28"/>' if ring else ""
    return svg(size, size, f'{halo}<circle cx="{c}" cy="{c}" r="{core:.1f}" fill="{fill}"/>')


class Tip:
    """A small label that explains an icon when the mouse rests on it."""

    def __init__(self, widget, text):
        self.widget, self.text, self.box, self.wait = widget, text, None, None
        widget.bind("<Enter>", lambda e: self._later(), add="+")
        for event in ("<Leave>", "<ButtonPress>", "<Destroy>"):
            widget.bind(event, lambda e: self._hide(), add="+")

    def _later(self):
        self._hide()
        self.wait = self.widget.after(450, self._show)

    def _show(self):
        self.wait, w = None, self.widget
        self.box = tk.Label(w.winfo_toplevel(), text=self.text, bg=TEXT, fg=BG, font=F(9), padx=px(8), pady=px(4))
        self.box.update_idletasks()
        top = w.winfo_toplevel()
        x = w.winfo_rootx() - top.winfo_rootx() + (w.winfo_width() - self.box.winfo_reqwidth()) // 2
        self.box.place(x=max(px(6), min(x, top.winfo_width() - self.box.winfo_reqwidth() - px(6))), y=w.winfo_rooty() - top.winfo_rooty() + w.winfo_height() + px(4))

    def _hide(self):
        if self.wait:
            self.widget.after_cancel(self.wait)
            self.wait = None
        if self.box:
            self.box.destroy()
            self.box = None


class Button(tk.Canvas):
    """Works with the mouse only, so stray key presses can never press it."""

    def __init__(self, parent, text, command, fill=RAISED, color=TEXT, width=0, height=36, bg=None, size=11, icon="", tip=""):
        super().__init__(parent, highlightthickness=0, bd=0, takefocus=0, bg=bg or parent["bg"], cursor="hand2")
        self.icon = ICONS.get(icon, "")
        if tip:
            Tip(self, tip)
        self.command, self.on, self.over, self.size, self.least, self.tall = command, True, False, size, px(width), px(height)
        self.set(text, fill, color)
        self.bind("<Enter>", lambda e: self._hover(True), add="+")
        self.bind("<Leave>", lambda e: self._hover(False), add="+")
        self.bind("<ButtonRelease-1>", self._click)

    def set(self, text=None, fill=None, color=None, on=None):
        now = (self.text if text is None else text, fill or self.fill, color or self.color, self.on if on is None else on) \
            if hasattr(self, "text") else (text, fill, color, True)
        if now != (getattr(self, "text", None), getattr(self, "fill", None), getattr(self, "color", None), self.on):
            self.text, self.fill, self.color, self.on = now
            self.draw()

    def _hover(self, over):
        self.over = over
        self.draw()

    def draw(self):
        words = tkfont.Font(font=F(self.size)).measure(self.text) if self.text else 0
        mark = px(self.size + 15) if self.icon and self.text else 0
        w = max(self.least, words + mark + px(32)) if self.text else self.tall
        self.configure(width=w, height=self.tall, cursor="hand2" if self.on else "arrow")
        self.delete("all")
        fill = mix(self.fill, TEXT, 0.10) if self.over and self.on else self.fill if self.on else mix(self.fill, self["bg"], 0.55)
        color = self.color if self.on else mix(self.color, fill, 0.6)
        if fill != self["bg"]:
            self.pic = rounded(w, self.tall, fill, 9)
            self.create_image(0, 0, image=self.pic, anchor="nw")
        x = (w - words - mark) // 2
        if self.icon:
            self.create_text(x if self.text else w // 2, self.tall // 2, text=self.icon, font=I(self.size + 1), fill=color, anchor="w" if self.text else "center")
        if self.text:
            self.create_text(x + mark, self.tall // 2, text=self.text, font=F(self.size), fill=color, anchor="w")

    def _click(self, e):
        if self.on and 0 <= e.x < self.winfo_width() and 0 <= e.y < self.winfo_height():
            self.command()


class Item(tk.Canvas):
    """One line of the menu on the left. Only its icon shows when the window is narrow."""

    def __init__(self, parent, text, icon, command, tip=""):
        super().__init__(parent, bg=parent["bg"], highlightthickness=0, bd=0, height=px(40), width=px(40), takefocus=0, cursor="hand2")
        self.text, self.icon, self.command, self.now, self.over, self.state = text, ICONS[icon], command, None, False, (False, True, DIM, "")
        Tip(self, tip or text)
        self.bind("<Configure>", lambda e: self.draw())
        self.bind("<Enter>", lambda e: (setattr(self, "over", True), self.draw()), add="+")
        self.bind("<Leave>", lambda e: (setattr(self, "over", False), self.draw()), add="+")
        self.bind("<ButtonRelease-1>", lambda e: self.state[1] and 0 <= e.x < self.winfo_width() and 0 <= e.y < self.winfo_height() and self.command())

    def set(self, chosen=False, on=True, color=DIM, end=""):
        """`end` is a word on the right, such as On."""
        self.state = chosen, on, color, end
        self.draw()

    def draw(self):
        now = (self.state, self.over, self.winfo_width())
        if now == self.now or now[2] < px(30):
            return
        self.now, w, h = now, now[2], px(40)
        chosen, on, color, end = self.state
        fill = mix(SIDE, TEAL, 0.17) if chosen else mix(SIDE, TEXT, 0.07) if self.over and on else SIDE
        ink = TEXT if chosen else mix(DIM, TEXT, 0.35)
        ink, color = (ink, TEAL if chosen else color) if on else (mix(SIDE, DIM, 0.5),) * 2
        self.configure(cursor="hand2" if on else "arrow")
        self.delete("all")
        self.pic = rounded(w, h, fill, 10)
        self.create_image(0, 0, image=self.pic, anchor="nw")
        if w < px(100):
            self.create_text(w // 2, h // 2, text=self.icon, font=I(13), fill=color)
            return
        self.create_text(px(22), h // 2, text=self.icon, font=I(12), fill=color)
        self.create_text(px(44), h // 2, text=self.text, font=F(11, chosen), fill=ink, anchor="w")
        if end:
            self.create_text(w - px(12), h // 2, text=end, font=F(9, True), fill=color, anchor="e")


def centred(frame, widest, least=18):
    """Keep what is inside to a comfortable width, in the middle of a wide window."""
    frame.bind("<Configure>", lambda e: frame.configure(padx=max(px(least), (e.width - px(widest)) // 2)), add="+")


def chip(parent, text):
    """Keys to press, drawn like a key."""
    w, h = tkfont.Font(font=F(9, True)).measure(text) + px(20), px(28)
    c = tk.Canvas(parent, width=w, height=h, bg=parent["bg"], highlightthickness=0, bd=0)
    c.pic = rounded(w, h, RAISED, 7, LINE)
    c.create_image(0, 0, image=c.pic, anchor="nw")
    c.create_text(w // 2, h // 2, text=text, font=F(9, True), fill=TEXT)
    return c


class Toggle(tk.Canvas):
    def __init__(self, parent, on, command):
        super().__init__(parent, width=px(46), height=px(26), bg=parent["bg"], highlightthickness=0, bd=0, takefocus=0, cursor="hand2")
        self.command = command
        self.draw(on)
        self.bind("<ButtonRelease-1>", lambda e: self.command())

    def draw(self, on):
        w, h = px(46), px(26)
        d = h - px(8)
        self.delete("all")
        self.pics = rounded(w, h, TEAL if on else mix(PANEL, TEXT, 0.35), 13), rounded(d, d, ON_TEAL if on else PANEL, 13)
        self.create_image(0, 0, anchor="nw", image=self.pics[0])
        self.create_image(w - d - px(4) if on else px(4), px(4), anchor="nw", image=self.pics[1])


class Choice(Button):
    """Shows the current choice and opens a list of all of them."""

    def __init__(self, parent, now, options, chosen):
        super().__init__(parent, now if len(now) < 34 else now[:32] + "...", self._list)
        self.now, self.options, self.chosen = now, options, chosen

    def draw(self):
        super().draw()
        w = int(self["width"]) + px(14)
        self.configure(width=w)
        self.delete("all")
        self.pic = rounded(w, self.tall, HOVER if self.over else RAISED, 9)
        self.create_image(0, 0, image=self.pic, anchor="nw")
        self.create_text(px(14), self.tall // 2, text=self.text, font=F(self.size), fill=TEXT, anchor="w")
        self.create_text(w - px(12), self.tall // 2, text=ICONS["down"], font=I(8), fill=DIM, anchor="e")

    def pick(self, name):
        self.now = name
        self.set(name if len(name) < 34 else name[:32] + "...")
        self.chosen(name)

    def _list(self):
        m = menu(self)
        for name in self.options:
            m.add_command(label=("\u2713  " if name == self.now else "     ") + name, command=lambda n=name: self.pick(n))
        m.tk_popup(self.winfo_rootx(), self.winfo_rooty() + self.winfo_height() + px(4))


def menu(parent):
    return tk.Menu(parent, tearoff=0, bg=PANEL, fg=TEXT, activebackground=HOVER, activeforeground=TEXT, bd=0, relief="flat", activeborderwidth=0, font=F(10))


class Days(tk.Canvas):
    """Tokens for each day as bars. Resting the mouse on a day shows its numbers."""

    def __init__(self, parent, days):
        super().__init__(parent, bg=PANEL, highlightthickness=0, bd=0, height=px(190), width=px(100), takefocus=0)
        self.days, self.at = days, None
        self.bind("<Configure>", lambda e: self.draw())
        self.bind("<Motion>", lambda e: self._over(e.x))
        self.bind("<Leave>", lambda e: self._over(-1))

    def _over(self, x):
        left, w = px(48), self.winfo_width()
        at = int((x - left) * len(self.days) / max(1, w - left)) if x >= left else None
        if at is not None and at >= len(self.days):
            at = None
        if at != self.at:
            self.at = at
            self.draw()

    def draw(self):
        w, left, top, base = self.winfo_width(), px(48), px(26), px(162)
        if w < px(120):
            return
        self.delete("all")
        self.pics, tokens = [], [v["in"] + v["out"] if v else 0 for _, v in self.days]
        most = max(max(tokens), 1000)
        unit = 10 ** int(math.log10(most))
        full = next(k * unit for k in (1, 2, 5, 10) if k * unit >= most)
        for part in (0, 0.5, 1):
            y = base - (base - top) * part
            self.create_line(left, y, w, y, fill=LINE if not part else mix(PANEL, LINE, 0.55))
            self.create_text(left - px(10), y, text=usage.short(int(full * part)), font=F(9), fill=DIM, anchor="e")
        step = (w - left) / len(self.days)
        wide = int(min(px(26), step - px(4)))
        for i, ((day, _), n) in enumerate(zip(self.days, tokens)):
            x, when = left + step * (i + 0.5), time.strptime(day, "%Y-%m-%d")
            if n:
                tall = max(px(3), int((base - top) * n / full))
                k = min(px(4), tall)
                color = mix(TEAL, TEXT, 0.35) if i == self.at else TEAL
                self.pics.append(svg(wide, tall, f'<path d="M0 {tall} V{k} Q0 0 {k} 0 H{wide - k} Q{wide} 0 {wide} {k} V{tall} Z" fill="{color}"/>'))
                self.create_image(x - wide // 2, base - tall, image=self.pics[-1], anchor="nw")
            last = i == len(self.days) - 1
            if last or (len(self.days) - 1 - i) % 2 == 0 and i < len(self.days) - 1:
                self.create_text(min(x, w - px(20)) if last else x, base + px(14), text="Today" if last else f"{when.tm_mday} {time.strftime('%b', when)}", font=F(9, last), fill=TEXT if last else DIM)
        if self.at is not None:
            (day, v), n = self.days[self.at], tokens[self.at]
            when = time.strptime(day, "%Y-%m-%d")
            text = f"{time.strftime('%A', when)}, {when.tm_mday} {time.strftime('%B', when)}\n" + (f"{n:,} tokens in {v['messages']} answers\n{v['in']:,} sent, {v['out']:,} received" if n else "Nothing used")
            t = self.create_text(0, 0, text=text, font=F(9), fill=TEXT, anchor="nw")
            x0, y0, x1, y1 = self.bbox(t)
            bw, bh = x1 - x0 + px(20), y1 - y0 + px(14)
            x = left + step * (self.at + 0.5)
            x = x + step / 2 + px(4) if x + step / 2 + bw + px(4) < w else x - step / 2 - bw - px(4)
            self.pics.append(rounded(bw, bh, RAISED, 8, LINE))
            self.tag_raise(t, self.create_image(x, px(4), image=self.pics[-1], anchor="nw"))
            self.moveto(t, x + px(10), px(11))


class Share(tk.Canvas):
    """One activity, its tokens, and its share of all of them."""

    def __init__(self, parent, name, n, whole):
        super().__init__(parent, bg=PANEL, highlightthickness=0, bd=0, height=px(46), width=px(100), takefocus=0)
        self.what = name, n, whole
        self.bind("<Configure>", lambda e: self.draw())

    def draw(self):
        (name, n, whole), w = self.what, self.winfo_width()
        if w < 50:
            return
        self.delete("all")
        self.create_text(0, px(13), text=name, font=F(11), fill=TEXT, anchor="w")
        part = n / max(1, whole)
        self.create_text(w, px(13), text=f"{usage.short(n)}  \u00b7  {'under 1' if part < 0.01 else round(part * 100)}%", font=F(10), fill=DIM, anchor="e")
        self.pics = rounded(w, px(8), RAISED, 4), rounded(max(px(8), int(w * part)), px(8), TEAL, 4)
        for pic in self.pics:
            self.create_image(0, px(28), image=pic, anchor="nw")


class VoiceCard(tk.Canvas):
    """One of Buddy's voices: the round button plays it, a click anywhere else chooses it."""

    def __init__(self, parent, name, mood, play, choose):
        super().__init__(parent, bg=PANEL, highlightthickness=0, bd=0, height=px(58), width=px(100), takefocus=0, cursor="hand2")
        self.name, self.mood, self.play, self.choose, self.now = name, mood, play, choose, None
        self.bind("<ButtonRelease-1>", lambda e: play(name) if e.x < px(54) else choose(name))

    def show(self, chosen, state):
        now = (chosen, state, self.winfo_width())
        if now == self.now or now[2] < 50:
            return
        self.now, w, h = now, now[2], px(58)
        self.delete("all")
        self.pics = rounded(w, h, mix(PANEL, TEAL, 0.14) if chosen else RAISED, 12, TEAL if chosen else None), disc(px(46), TEAL if state == "playing" else mix(RAISED, TEXT, 0.16))
        self.create_image(0, 0, image=self.pics[0], anchor="nw")
        self.create_image(px(30), h // 2, image=self.pics[1])
        self.create_text(px(30), h // 2, text=ICONS[{"playing": "stop", "loading": "wait"}.get(state, "play")], font=I(10), fill=ON_TEAL if state == "playing" else TEXT)
        self.create_text(px(60), h // 2 - px(9), text=self.name, font=F(11, True), fill=TEXT, anchor="w")
        self.create_text(px(60), h // 2 + px(10), text="Getting it ready..." if state == "loading" else self.mood, font=F(9), fill=DIM, anchor="w")
        if chosen:
            self.create_text(w - px(16), h // 2, text=ICONS["check"], font=I(11), fill=TEAL, anchor="e")


class Group(tk.Canvas):
    """A rounded panel that grows to fit what is in `inside`."""

    def __init__(self, parent, pad=16):
        super().__init__(parent, bg=parent["bg"], highlightthickness=0, bd=0, height=10)
        self.inside, self.pad = tk.Frame(self, bg=PANEL), px(pad)
        self.back = self.create_image(0, 0, anchor="nw")
        self.window = self.create_window(self.pad, px(6), window=self.inside, anchor="nw")
        self.bind("<Configure>", self._fit)
        self.inside.bind("<Configure>", self._fit)

    def _fit(self, e):
        w, h = self.winfo_width(), self.inside.winfo_reqheight() + px(12)
        if w > 50:
            self.itemconfigure(self.window, width=w - 2 * self.pad)
            self.pic = rounded(w, h, PANEL, 14)
            self.itemconfigure(self.back, image=self.pic)
            self.configure(height=h)


def wrapped(label, **pack):
    """A label that always wraps to the width it is given."""
    label.configure(justify="left", anchor="w")
    label.pack(fill="x", **pack)
    label.bind("<Configure>", lambda e: label.configure(wraplength=max(50, e.width - px(4))))
    return label


class Idea(tk.Canvas):
    """Something to try, on the first screen."""

    def __init__(self, parent, icon, text, command):
        super().__init__(parent, bg=BG, highlightthickness=0, bd=0, height=px(74), width=px(100), takefocus=0, cursor="hand2")
        self.icon, self.text, self.fill = ICONS[icon], text, PANEL
        self.bind("<Configure>", lambda e: self.draw())
        self.bind("<Enter>", lambda e: self.draw(RAISED))
        self.bind("<Leave>", lambda e: self.draw(PANEL))
        self.bind("<ButtonRelease-1>", lambda e: command(text))

    def draw(self, fill=None):
        self.fill, w, h = fill or self.fill, self.winfo_width(), px(74)
        self.delete("all")
        self.pic = rounded(w, h, self.fill, 14)
        self.create_image(0, 0, image=self.pic, anchor="nw")
        self.create_text(px(16), h // 2, text=self.icon, font=I(15), fill=TEAL, anchor="w")
        self.create_text(px(50), h // 2, text=self.text, font=F(11), fill=TEXT, anchor="w", width=w - px(62))


class Typing:
    """Copy and paste for a text box: by keyboard, by right-click anywhere on the box, or by button."""

    def set_up_typing(self):
        for w in (self, self.entry, self.hint):
            w.bind("<Button-3>", self._menu)
        self.entry.bind("<Control-KeyPress>", self._keys)
        # The cursor blinks as soon as the box is clicked, and the hint never covers it.
        self.entry.configure(insertwidth=max(2, px(2)), insertontime=550, insertofftime=450, insertbackground=TEAL)
        self.before, self.after_, self.last, self.at = [], [], self.entry.get(), 0.0
        self.growing = True
        self.words = tk.StringVar(self, self.last)
        self.entry.configure(textvariable=self.words)
        self.words.trace_add("write", self._changed)

    def _changed(self, *_):
        """Remember steps for undo: a word at a time while typing, or a whole paste or deletion."""
        now, text, old = time.monotonic(), self.words.get(), self.last
        if text == old:
            return
        same_step = now - self.at < 0.03 or now - self.at < 1.2 and abs(len(text) - len(old)) == 1 and (len(text) > len(old)) == self.growing and not text.endswith(" ")
        if not (same_step and self.before):
            self.before = [*self.before, old][-200:]
        self.after_, self.last, self.at, self.growing = [], text, now, len(text) > len(old)

    def undo(self, back=True):
        take, keep = (self.before, self.after_) if back else (self.after_, self.before)
        if take:
            text, old = take.pop(), self.last
            keep.append(old)
            self.last, self.at = text, 0.0
            self.words.set(text)
            same = next((i for i, (a, b) in enumerate(zip(text, old)) if a != b), min(len(text), len(old)))
            self.entry.icursor(same + max(0, len(text) - len(old)))
            self.entry.xview("insert")
            self.typed()

    def _keys(self, e):
        """By key position, so Caps Lock and other keyboard languages work too."""
        if e.keycode == 86:
            self.paste()
        elif e.keycode in (67, 88):
            self.entry.event_generate("<<Copy>>" if e.keycode == 67 else "<<Cut>>")
        elif e.keycode == 65:
            self.entry.select_range(0, "end")
        elif e.keycode in (89, 90):  # Ctrl+Z goes back; Ctrl+Y or Ctrl+Shift+Z goes forward again
            self.undo(e.keycode == 90 and not e.state & 1)
        else:
            return None
        return "break"

    def paste(self):
        try:
            text = self.clipboard_get()
        except tk.TclError:
            text = ""
        # A key has no spaces; anything else goes on one line.
        text = ("" if self.entry["show"] else " ").join(text.split())
        self.entry.focus_set()
        if text:
            if self.entry.selection_present():
                self.entry.delete("sel.first", "sel.last")
            self.entry.insert("insert", text)
            self.entry.xview("insert")
        self.typed()
        return bool(text)

    def _menu(self, e):
        m, secret = menu(self), bool(self.entry["show"])
        m.add_command(label="Paste", command=self.paste)
        if not secret:
            some = "normal" if self.entry.selection_present() else "disabled"
            for name in ("Copy", "Cut"):
                m.add_command(label=name, state=some, command=lambda n=name: self.entry.event_generate(f"<<{n}>>"))
        m.add_command(label="Undo", state="normal" if self.before else "disabled", command=self.undo)
        self.entry.focus_set()
        m.tk_popup(e.x_root, e.y_root)


class Field(Typing, tk.Canvas):
    def __init__(self, parent, hint="", value="", secret=False, enter=None, width=200, height=38):
        super().__init__(parent, highlightthickness=0, bd=0, bg=parent["bg"], width=px(width), height=px(height))
        self.entry = tk.Entry(self, bg=RAISED, fg=TEXT, insertbackground=TEXT, relief="flat", bd=0, highlightthickness=0, font=F(),
                              show="•" if secret else "", selectbackground=TEAL, selectforeground=ON_TEAL)
        self.hint = tk.Label(self.entry, text=hint, bg=RAISED, fg=DIM, font=F(), cursor="xterm", padx=0)
        self.entry.insert(0, value)
        self.back = self.create_image(0, 0, anchor="nw")
        self.box = self.create_window(px(12), px(height) // 2, window=self.entry, anchor="w")
        self.bind("<Configure>", self._size)
        self.hint.bind("<Button-1>", lambda e: self.entry.focus_set())
        self.bind("<Button-1>", lambda e: self.entry.focus_set())
        self.set_up_typing()
        self.typed = self._hint
        for event in ("<KeyRelease>", "<<Cut>>"):
            self.entry.bind(event, lambda e: self.after(10, self._hint))
        if enter:
            self.entry.bind("<Return>", lambda e: enter())
        self._hint()

    def _size(self, e):
        self.pic = rounded(e.width, e.height, RAISED, 9)
        self.itemconfigure(self.back, image=self.pic)
        self.itemconfigure(self.box, width=e.width - px(24))

    def _hint(self, *_):
        self.hint.place_forget() if self.entry.get() else self.hint.place(x=px(4), rely=0.5, anchor="w")

    def get(self):
        return self.entry.get().strip()

    def clear(self):
        self.entry.delete(0, "end")
        self._hint()


class Composer(Typing, tk.Canvas):
    """The one place to talk or type. Its round button is the microphone, and becomes
    Send while there is text."""

    def __init__(self, parent, send, talk):
        super().__init__(parent, bg=parent["bg"], highlightthickness=0, bd=0, height=px(60))
        self.send, self.talk, self.now, self.focused, self.empty_until = send, talk, None, False, 0.0
        self.entry = tk.Entry(self, bg=PANEL, fg=TEXT, insertbackground=TEXT, relief="flat", bd=0, highlightthickness=0, font=F(12), selectbackground=TEAL, selectforeground=ON_TEAL)
        self.hint = tk.Label(self.entry, bg=PANEL, fg=DIM, font=F(12), cursor="xterm", padx=0)
        self.back = self.create_image(0, 0, anchor="nw")
        self.box = self.create_window(px(20), px(30), window=self.entry, anchor="w")
        self.round, self.mark = self.create_image(0, px(30), tags="go"), self.create_text(0, px(30), tags="go", font=I(15))
        # An invisible square makes the thin icon easy to hit.
        self.paste_box = self.create_rectangle(0, 0, 0, 0, tags="paste", outline="", fill=PANEL)
        self.create_text(0, px(30), tags=("paste", "paste_icon"), font=I(13), text=ICONS["paste"], fill=DIM)
        self.bind("<Configure>", lambda e: self._place())
        self.hint.bind("<Button-1>", lambda e: self.entry.focus_set())
        self.entry.bind("<Return>", lambda e: send())
        self.entry.bind("<FocusIn>", lambda e: setattr(self, "focused", True))
        self.entry.bind("<FocusOut>", lambda e: setattr(self, "focused", False))
        self.tag_bind("go", "<ButtonRelease-1>", lambda e: self.send() if self.get() else self.talk())
        self.set_up_typing()
        self.tag_bind(self.back, "<Button-1>", lambda e: self.entry.focus_set())
        self.tag_bind("paste", "<ButtonRelease-1>", lambda e: self._paste_click())
        for tag in ("go", "paste"):
            self.tag_bind(tag, "<Enter>", lambda e: self.configure(cursor="hand2"))
            self.tag_bind(tag, "<Leave>", lambda e: self.configure(cursor=""))

    def _place(self):
        w = self.winfo_width()
        self.itemconfigure(self.box, width=max(10, w - px(132)))
        self.coords(self.paste_box, w - px(104), px(12), w - px(66), px(48))
        self.coords("paste_icon", w - px(85), px(30))
        for i in (self.round, self.mark):
            self.coords(i, w - px(32), px(30))
        self.now = None

    def show(self, listening, level, on):
        """Redraws only what changed; this runs many times a second."""
        typed = bool(self.get())
        ring = 0 if not listening or typed else 0.25 + round(min(level, 1) * 6) / 8
        empty = time.monotonic() < self.empty_until
        now = (listening, typed, ring, on, self.focused, empty)
        if now == self.now or self.winfo_width() < 50:
            return
        self.now = now
        live = listening or typed
        self.pics = rounded(self.winfo_width(), px(60), PANEL, 20, TEAL if listening or self.focused else LINE), disc(px(58), TEAL if live or on else RAISED, min(1, ring))
        self.itemconfigure(self.back, image=self.pics[0])
        self.itemconfigure(self.round, image=self.pics[1])
        self.itemconfigure(self.mark, text=ICONS["send" if typed else "stop" if listening else "mic"], fill=ON_TEAL if live or on else DIM)
        self.hint.configure(text="Nothing copied yet" if empty else "Listening. Just talk, or type" if listening else "Tap the mic, or type here")
        self.hint.place_forget() if typed else self.hint.place(x=px(4), rely=0.5, anchor="w")

    def typed(self):
        self.now = None  # draw again

    def _paste_click(self):
        if not self.paste():
            self.empty_until = time.monotonic() + 3

    def get(self):
        return self.entry.get().strip()

    def clear(self):
        self.entry.delete(0, "end")


class Scroller(tk.Frame):
    """A scrolling area with a slim marker instead of a scroll bar."""

    def __init__(self, parent):
        super().__init__(parent, bg=BG)
        self.canvas = tk.Canvas(self, bg=BG, highlightthickness=0, bd=0, yscrollcommand=self._mark, yscrollincrement=px(20))
        self.mark = tk.Frame(self, bg=RAISED, width=px(4))
        self.canvas.pack(fill="both", expand=True)
        self.bind("<Enter>", lambda e: self.bind_all("<MouseWheel>", self._wheel))
        self.bind("<Leave>", lambda e: self.unbind_all("<MouseWheel>"))

    def _wheel(self, e):
        if self.canvas.yview() != (0.0, 1.0):
            self.canvas.yview_scroll(round(-e.delta / 40), "units")

    def _mark(self, a, b):
        a, b = float(a), float(b)
        if b - a >= 0.999:
            self.mark.place_forget()
        else:
            self.mark.place(relx=1, rely=a, relheight=b - a, anchor="ne")


class Chat(Scroller):
    def __init__(self, parent):
        super().__init__(parent)
        self.items, self.stale, self.working, self.places = [], True, False, []
        self.canvas.bind("<Configure>", lambda e: self.draw())
        self.canvas.bind("<Button-3>", self._copy)

    def add(self, who, text, key=None):
        self.items = [*self.items, (who, text, key)][-200:]
        self.stale = True

    def put(self, who, text, turn):
        """Add a message, or update it while it is still being said."""
        for i in range(len(self.items) - 1, -1, -1):
            if self.items[i][::2] == (who, turn):
                self.items[i] = (who, text, turn)
                self.stale = True
                return
        self.add(who, text, turn)

    def drop(self, who, turn):
        self.items = [i for i in self.items if i[::2] != (who, turn)]
        self.stale = True

    def refresh(self, working=False):
        if self.stale or working != self.working:
            self.working = working
            self.draw()

    def draw(self):
        """The owner's words are in bubbles on the right; Buddy's are plain text on the left."""
        c, full, y, self.places = self.canvas, self.canvas.winfo_width(), px(12), []
        if full < 50:
            return
        w = min(full, px(780))
        self.stale, before, self.pics = False, None, []
        c.delete("all")
        for n, (who, text, _) in enumerate(self.items):
            if before and (who == "me" or before == "me" or "problem" in (who, before)):
                y += px(12)
            before = who
            if who == "step":
                failed, going = text.startswith("Didn't work"), self.working and n == len(self.items) - 1
                mark, color = ("cross", RED) if failed else ("bolt", AMBER) if going else ("check", TEAL)
                m = c.create_text(px(2), y + px(2), text=ICONS[mark], anchor="nw", font=I(10), fill=color)
                i = c.create_text(px(26), y, text=text if going else text.removesuffix("..."), anchor="nw", width=w - px(60), font=F(10), fill=DIM)
                y = c.bbox(i)[3] + px(6)
                continue
            if who == "buddy":
                i = c.create_text(px(2), y, text=text, anchor="nw", width=min(w - px(50), px(620)), font=F(12), fill=TEXT)
                y0, y = y, c.bbox(i)[3] + px(8)
                self.places.append((y0, y, text))
                continue
            wide = w - px(24) if who == "problem" else int(w * 0.72)
            lead = px(28) if who == "problem" else 0
            i = c.create_text(0, 0, text=text, anchor="nw", width=wide - px(32) - lead, font=F(12 if who == "me" else 11), fill=TEXT)
            x0, y0, x1, y1 = c.bbox(i)
            bw, bh = x1 - x0 + px(32) + lead, y1 - y0 + px(20)
            x = w - bw - px(12) if who == "me" else 0
            self.pics.append(rounded(bw, bh, MINE if who == "me" else mix(BG, RED, 0.16), 16))
            b = c.create_image(x, y, image=self.pics[-1], anchor="nw")
            c.tag_raise(i, b)
            c.moveto(i, x + px(16) + lead, y + px(10))
            if lead:
                c.create_text(x + px(15), y + px(12), text=ICONS["warn"], anchor="nw", font=I(12), fill=RED)
            self.places.append((y, y + bh, text))
            y += bh + px(8)
        c.move("all", (full - w) // 2, 0)
        c.configure(scrollregion=(0, 0, full, max(y + px(8), c.winfo_height())))
        c.yview_moveto(1)

    def _copy(self, e):
        y = self.canvas.canvasy(e.y)
        for a, b, text in self.places:
            if a <= y <= b:
                m = menu(self)
                m.add_command(label="Copy", command=lambda t=text: (self.clipboard_clear(), self.clipboard_append(t)))
                m.tk_popup(e.x_root, e.y_root)


class Card(tk.Frame):
    """Shows exactly what will happen. A yes is a mouse click on Allow, or the owner's
    own voice. With a code, only the owner's voice saying that code counts."""

    def __init__(self, parent, title, detail, answer, note="", spoken=False, code=""):
        super().__init__(parent, bg=PANEL, padx=px(24), pady=px(20))
        self.answer, self.born, self.done = answer, time.monotonic(), False
        self.spoken, self.code, self.tries, self.title = spoken, code, 0, title
        self.bar = tk.Frame(self, bg=AMBER, height=px(4))
        self.bar.place(x=-px(24), y=-px(20), relwidth=1.2)
        top = tk.Frame(self, bg=PANEL)
        top.pack(fill="x", pady=(px(4), 0))
        tk.Label(top, text=ICONS["shield"], bg=PANEL, fg=AMBER, font=I(20)).pack(side="left", anchor="n", padx=(0, px(12)), pady=px(3))
        said = tk.Frame(top, bg=PANEL)
        said.pack(side="left", fill="x", expand=True)
        tk.Label(said, text=title, bg=PANEL, fg=TEXT, font=F(15, True), wraplength=px(440), justify="left").pack(anchor="w")
        lines = len(detail.splitlines()) or 1
        prose = title.startswith("Let ")
        about = note or ("Breaks a safety rule. Only your voice can allow it." if code else "" if prose else "Buddy needs your permission for this step.")
        if about:
            tk.Label(said, text=about + (f" Read all {lines} lines first." if lines > 6 and not prose else ""), bg=PANEL, fg=DIM, font=F(10), wraplength=px(440), justify="left").pack(anchor="w")

        row = tk.Frame(self, bg=PANEL)
        row.pack(side="bottom", fill="x", pady=(px(16), 0))
        self.yes = Button(row, "Allow" if prose else "Allow once", self._allow, AMBER, ON_AMBER, width=130, height=42)
        if not code:
            self.yes.pack(side="right")
        self.yes.set(on=False)
        Button(row, "Don't allow", lambda: self.finish(False), width=120, height=42).pack(side="right", padx=px(10) if not code else 0)
        self.left = tk.Label(row, bg=PANEL, fg=DIM, font=F(10))
        self.left.pack(side="left")
        if spoken:
            line = tk.Frame(self, bg=PANEL)
            line.pack(side="bottom", fill="x", pady=(px(14), 0))
            tk.Label(line, text=ICONS["mic"], bg=PANEL, fg=TEAL, font=I(16 if code else 12)).pack(side="left", anchor="n", padx=(0, px(10)), pady=px(2))
            self.hint = tk.Label(line, text=self.ask_for(), bg=PANEL, fg=TEAL, font=F(15 if code else 11, True), wraplength=px(430), justify="left")
            self.hint.pack(side="left", anchor="w")
        # The exact text of what will happen, in a fixed-width font unless it is an explanation.
        font, wide = (F(11), 62) if prose else (("Consolas", 11), 52)
        area = Scroller(self)
        area.canvas.destroy()
        back = PANEL if prose else BG
        area.canvas = t = tk.Text(area, bg=back, fg=TEXT, font=font, wrap="word", relief="flat", padx=0 if prose else px(14), pady=px(4 if prose else 10), highlightthickness=0,
                                  height=min(14, max(1, lines + sum(len(l) // wide for l in detail.splitlines()))), width=50, takefocus=0, cursor="arrow",
                                  yscrollcommand=area._mark)
        t.insert("1.0", detail)
        t.configure(state="disabled")
        t.pack(fill="both", expand=True)

        def fit(e):
            """As tall as the text really is at this width, so no line hides below the edge."""
            tall = min(14, t.count("1.0", "end", "update", "displaylines", return_ints=True) or 1)
            if tall != int(t["height"]):
                t.configure(height=tall)
        t.bind("<Configure>", fit)
        area.mark.lift()
        area.pack(fill="both", expand=True, pady=(px(14), 0))
        self._tick()

    def ask_for(self):
        return f'To allow it, say: "Yes, {self.code}"' if self.code else 'You can also say: "Yes, I allow it" or "No"'

    def _allow(self):
        if time.monotonic() - self.born > ALLOW_DELAY:
            self.finish(True)

    def _tick(self):
        if self.done:
            return
        age = time.monotonic() - self.born
        if age > policy.APPROVAL_SECONDS:
            return self.finish(False)
        self.yes.set(on=age > ALLOW_DELAY and not self.code)
        self.left.configure(text=f"No answer means no: {math.ceil(policy.APPROVAL_SECONDS - age)}s")
        self.after(200, self._tick)

    def finish(self, yes):
        if not self.done:
            self.done = True
            self.answer(yes)


def face_svg(size, mood, t, level, hover=False, solid=False):
    """Buddy's face. Every number moves a little with time, so it feels alive."""
    s = math.sin
    color, energy = {
        "ready": (mix(DIM, MINT, 0.55), 0.06 + 0.04 * s(t * 1.6)), "listening": (MINT, 0.25 + 0.05 * s(t * 2.4) + level * 0.5),
        "hearing": (MINT, 0.4 + level), "working": (SKY, 0.3 + 0.15 * s(t * 5)), "asking": (SUN, 0.35),
        "speaking": (MINT, 0.35 + 0.25 * s(t * 9) * math.cos(t * 3.1))}[mood]
    if hover:
        color = mix(color, "#ffffff", 0.15)
    lx, ly = (s(t * 2.2) * 6, -3) if mood == "working" else (s(t * 0.7) * 1.5, 0)
    cy = s(t * 1.8) * 2
    b = [f'<circle cx="0" cy="{cy:.2f}" r="{40 + i * (4 + energy * 9):.2f}" fill="{color}" fill-opacity="{0.07 + 0.03 * (3 - i):.2f}"/>' for i in (3, 2, 1, 0)]
    if solid:  # floating on the desktop: a dark disc instead of a glow
        b = [f'<circle cx="0" cy="0" r="62" fill="{INK}"/>', f'<circle cx="0" cy="0" r="{min(60, 47 + energy * 14):.2f}" fill="{color}" fill-opacity="0.28"/>']
    if mood == "working":
        b += [f'<circle cx="{math.cos(a) * 52:.2f}" cy="{cy + s(a) * 52:.2f}" r="3.5" fill="{color}"/>' for a in (t * 3 + i * 2.094 for i in range(3))]
    b.append(f'<circle cx="0" cy="{cy:.2f}" r="38" fill="{color}"/>')
    blink = 0.12 if t % 4.6 < 0.13 else 1.15 if mood == "hearing" else 1
    for x in (-13, 13):
        b.append(f'<rect x="{x + lx - 4:.2f}" y="{cy + ly - 6 - 7 * blink:.2f}" width="8" height="{14 * blink:.2f}" rx="{min(4, 7 * blink):.2f}" fill="{INK}"/>')
    if mood == "speaking":
        o = 3 + 6 * abs(s(t * 11) * math.cos(t * 4.3))
        b.append(f'<rect x="-9" y="{cy + 13 - o / 2:.2f}" width="18" height="{o:.2f}" rx="{o / 2:.2f}" fill="{INK}"/>')
    else:
        x, y, d = lx / 2, cy + ly / 2 + 12, 9 + energy * 4
        b.append(f'<path d="M{x - 12:.2f} {y:.2f} Q{x:.2f} {y + d:.2f} {x + 12:.2f} {y:.2f}" stroke="{INK}" stroke-width="3.5" stroke-linecap="round" fill="none"/>')
    k = size / 130
    return svg(size, size, f'<g transform="translate({size / 2} {size / 2}) scale({k:.4f})">{"".join(b)}</g>')


class Face(tk.Label):
    def __init__(self, parent, size, click=None):
        super().__init__(parent, bg=parent["bg"], bd=0, takefocus=0, cursor="hand2" if click else "")
        self.size, self.over = px(size), False
        self.bind("<Enter>", lambda e: setattr(self, "over", bool(click)))
        self.bind("<Leave>", lambda e: setattr(self, "over", False))
        if click:
            self.bind("<ButtonRelease-1>", lambda e: click())

    def draw(self, mood, level=0.0):
        if not self.winfo_ismapped():
            return
        self.image = face_svg(self.size, mood, time.monotonic() % 10_000, level, self.over)
        self.configure(image=self.image)


class Floater(tk.Toplevel):
    """Buddy's face floating on the desktop while the window is minimised. Drag it
    anywhere, click it to talk, double-click it to open the window."""

    # Everything in the CLEAR colour is see-through. The words stay dark in both themes,
    # because their soft edges blend with it.
    CLEAR, SIZE, WIDE = "#0b1017", 92, 400
    COLORS = {TEXT: "#edf3f1", RED: "#ff8580", AMBER: SUN}

    def __init__(self, app):
        super().__init__(app.root, bg=self.CLEAR)
        self.app, self.shown, self.text, self.until, self.drag, self.click_later, self.away = app, False, "", 0.0, None, None, 0.0
        self.stop_at, self.face_at = None, 0
        self.withdraw()
        self.title("Buddy floating")  # the name that keeps Buddy from controlling itself
        self.overrideredirect(True)
        self.attributes("-topmost", True, "-transparentcolor", self.CLEAR)
        self.canvas = tk.Canvas(self, width=px(self.WIDE), height=px(self.SIZE), bg=self.CLEAR, highlightthickness=0, bd=0, cursor="hand2")
        self.canvas.pack()
        for event, f in (("<ButtonPress-1>", self._press), ("<B1-Motion>", self._move), ("<ButtonRelease-1>", self._release),
                         ("<Double-Button-1>", self._open), ("<Button-3>", self._menu)):
            self.canvas.bind(event, f)
        try:
            self.spot = [int(n) for n in app.cfg.spot.split(",")][:2]
            assert len(self.spot) == 2
        except (ValueError, AssertionError):
            self.spot = [self.winfo_screenwidth() - px(90), self.winfo_screenheight() - px(170)]

    def show(self):
        if self.shown:
            return
        self.shown = True
        self._place()
        self.deiconify()
        self.update_idletasks()
        h = self.handle = int(self.wm_frame(), 16)
        style = win.fn(win.user32, "SetWindowLongW", ctypes.c_long, win.HANDLE, ctypes.c_int, ctypes.c_long)
        # Never takes the keyboard from the app the owner is using, and stays off the taskbar.
        style(h, -20, desktop._style(h, -20) | 0x08000000 | 0x80)
        win.fn(win.user32, "SetWindowTextW", ctypes.c_int, win.HANDLE, win.c_wchar_p)(h, "Buddy floating")
        # Buddy sees the app underneath instead of itself.
        win.fn(win.user32, "SetWindowDisplayAffinity", ctypes.c_int, win.HANDLE, ctypes.c_uint)(h, 0x11)

    def hide(self):
        if self.shown:
            self.shown = False
            self.withdraw()

    def _place(self):
        """The spot is the middle of the face. The words go on whichever side has room."""
        left, top, w, h = (win.user32.GetSystemMetrics(n) for n in (76, 77, 78, 79))  # all screens together
        half = px(self.SIZE) // 2
        x = self.spot[0] = max(left + half, min(left + w - half, self.spot[0]))
        y = self.spot[1] = max(top + half, min(top + h - half, self.spot[1]))
        self.right = x - left > px(self.WIDE)
        x = x + half - px(self.WIDE) if self.right else x - half
        self.geometry(f"+{x}+{y - half}")

    def say(self, text, seconds=5.0, color=TEXT):
        self.text, self.until, self.color = text, time.monotonic() + seconds, color

    def draw(self, mood, level, words):
        if time.monotonic() < self.away:
            return self.withdraw() if self.state() != "withdrawn" else None
        if self.state() == "withdrawn":
            self.deiconify()
        c, size, wide = self.canvas, px(self.SIZE), px(self.WIDE)
        c.delete("all")
        middle = wide - size // 2 if self.right else size // 2
        self.image = face_svg(size, mood, time.monotonic() % 10_000, level, solid=True)
        c.create_image(middle, size // 2, image=self.image)
        self.face_at, self.stop_at = middle, None
        if mood in ("working", "speaking"):  # one click stops it
            d = px(30)
            self.stop_at = (middle + size // 2 - d // 2 - px(2), size - d // 2 - px(2), d // 2)
            self.badge = rounded(d, d, "#e5484d", 15, self.CLEAR)
            c.create_image(*self.stop_at[:2], image=self.badge)
            c.create_text(*self.stop_at[:2], text=ICONS["stop"], font=I(8), fill="#ffffff")
        color = TEXT
        if time.monotonic() < self.until:
            words, color = self.text, self.color
        elif mood == "ready":
            return
        if len(words) > 85:
            words = "..." + words[-82:].split(" ", 1)[-1]  # the newest words
        room = wide - size - px(8)
        i = c.create_text(0, 0, text=words, font=F(11), fill=self.COLORS.get(color, color), width=room - px(32), anchor="nw")
        x0, y0, x1, y1 = c.bbox(i)
        w, h = x1 - x0 + px(30), y1 - y0 + px(18)
        x, y = (room - w if self.right else size + px(8)), (size - h) // 2
        self.bubble = rounded(w, h, "#1e2625", 14, "#36433f")
        b = c.create_image(x, y, image=self.bubble, anchor="nw")
        c.tag_lower(b, i)
        c.moveto(i, x + px(15), y + px(9))

    def _press(self, e):
        self.drag = (e.x_root, e.y_root, *self.spot, False)

    def _move(self, e):
        if self.drag:
            x, y, sx, sy, moved = self.drag
            if moved or abs(e.x_root - x) + abs(e.y_root - y) > px(6):
                self.drag = (x, y, sx, sy, True)
                self.spot = [sx + e.x_root - x, sy + e.y_root - y]
                self._place()

    def _release(self, e):
        drag, self.drag = self.drag, None
        if drag and drag[4]:
            self.app.keep_spot(self.spot)
        elif drag and self.stop_at and math.hypot(e.x - self.stop_at[0], e.y - self.stop_at[1]) <= self.stop_at[2] + px(2):
            self.app.stop()
        elif drag and abs(e.x - self.face_at) > px(self.SIZE) // 2:
            self.app.open_window()  # the words were clicked
        elif drag and not self.click_later:
            self.click_later = self.after(280, self._clicked)  # unless it turns out to be a double-click

    def _clicked(self):
        self.click_later = None
        self.app.poke()

    def _open(self, e):
        self.drag = None
        if self.click_later:
            self.after_cancel(self.click_later)
            self.click_later = None
        self.app.open_window()

    def _menu(self, e):
        m, app = menu(self), self.app
        m.add_command(label="Stop listening" if app.mic else "Talk to Buddy", command=app.talk)
        m.add_command(label="Stop what you're doing", command=app.stop, state="normal" if app.busy or app.speaker.talking else "disabled")
        m.add_command(label="Open the window", command=app.open_window)
        m.add_separator()
        m.add_command(label="Close Buddy", command=app.close)
        m.tk_popup(e.x_root, e.y_root)


class Pointer(tk.Toplevel):
    """Rings and labels drawn over the screen, to show the owner where something is.
    Clicks go straight through to the app underneath."""

    CLEAR = "#0b1017"

    def __init__(self, root):
        super().__init__(root, bg=self.CLEAR)
        self.marks, self.timer = [], None
        self.withdraw()
        self.title("Buddy pointing")
        self.overrideredirect(True)
        self.attributes("-topmost", True, "-transparentcolor", self.CLEAR)
        self.area = [win.user32.GetSystemMetrics(n) for n in (76, 77, 78, 79)]
        self.canvas = tk.Canvas(self, bg=self.CLEAR, highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)

    def add(self, spot, label):
        self.marks.append((time.monotonic() + 9, spot, label))
        self._draw()

    def clear(self):
        if self.marks:
            self.marks = []
            self._draw()

    def _draw(self):
        now = time.monotonic()
        self.marks = [m for m in self.marks if m[0] > now][-8:]
        c = self.canvas
        c.delete("all")
        if not self.marks:
            return self.withdraw()
        left, top, w, h = self.area
        self.geometry(f"{w}x{h}+{left}+{top}")
        for _, (l, t, r, b), label in self.marks:
            l, t, r, b, pad = l - left, t - top, r - left, b - top, px(7)
            for width, color in ((px(7), INK), (px(4), SUN)):
                c.create_rectangle(l - pad, t - pad, r + pad, b + pad, outline=color, width=width)
            i = c.create_text(0, 0, text=label, font=F(12, True), fill=INK, anchor="nw", width=px(320))
            _, _, tw, th = c.bbox(i)
            x = max(px(6), min(l, w - tw - px(30)))
            y = b + px(16) if b + th + px(40) < h else max(px(6), t - th - px(34))
            box = c.create_rectangle(x, y, x + tw + px(20), y + th + px(12), fill=SUN, outline=INK, width=px(2))
            c.tag_raise(i, box)
            c.moveto(i, x + px(10), y + px(6))
        if self.state() == "withdrawn":
            self.deiconify()
            self.update_idletasks()
            f = int(self.wm_frame(), 16)
            # Click-through, never focused, and not in Buddy's own pictures.
            win.fn(win.user32, "SetWindowLongW", ctypes.c_long, win.HANDLE, ctypes.c_int, ctypes.c_long)(f, -20, desktop._style(f, -20) | 0x080000A0)
            win.fn(win.user32, "SetWindowTextW", ctypes.c_int, win.HANDLE, win.c_wchar_p)(f, "Buddy pointing")
            win.fn(win.user32, "SetWindowDisplayAffinity", ctypes.c_int, win.HANDLE, ctypes.c_uint)(f, 0x11)
        if self.timer:
            self.after_cancel(self.timer)
        self.timer = self.after(500, self._draw)


def new_window(title, w, h):
    global scale
    root = tk.Tk()
    root.withdraw()
    scale = root.winfo_fpixels("1i") / 96
    root.title(title)
    root.configure(bg=BG)
    try:
        root.iconbitmap(default=str(PROGRAM / "assets" / "buddy.ico"))
    except tk.TclError:
        pass
    w, h = min(px(w), root.winfo_screenwidth() - 40), min(px(h), root.winfo_screenheight() - 100)
    root.geometry(f"{w}x{h}+{(root.winfo_screenwidth() - w) // 2}+{max(10, (root.winfo_screenheight() - h) // 2 - 20)}")
    root.update_idletasks()
    # A title bar in the window's own colour.
    for what, value in ((20, 0 if LIGHT else 1), (35, int(BG[5:7] + BG[3:5] + BG[1:3], 16))):
        win.dwmapi.DwmSetWindowAttribute(win.HANDLE(int(root.wm_frame(), 16)), what, ctypes.byref(ctypes.c_int(value)), 4)
    root.deiconify()
    return root


class Buddy:
    def __init__(self, root):
        self.root, self.broken = root, None
        try:
            self.cfg = Config.load()
        except Problem as e:
            # Buddy does nothing until the settings file is fixed.
            self.cfg, self.broken = Config(folders=[]), str(e)
        # Older settings may point into a code project, which could be published.
        self.left_project = "" if self.broken else knowledge.settle(self.cfg)
        if self.left_project:
            self._save()
        self.events, self.step, self.live = queue.Queue(), "", None
        self.card = self.reply = self.mic = self.settings = None
        self.reading = self.new_facts = False  # whether documents are being read now, and whether knowledge changed
        self.wide, self.today = None, ""
        self.go_back = False  # return to floating after an answer
        # Whether Buddy may use the mouse, keyboard and screen.
        self.control = threading.Event()
        if self.cfg.control:
            self.control.set()
        self.speaker, self.active = audio.Speaker(), time.monotonic()
        self._build()
        self.floater, self.pointer = Floater(self), Pointer(root)
        self.answering, self.code, self.lifted = None, "", (None, set())
        desktop.pointer_speed = self.cfg.pointer
        tools.point = lambda spot, label: self.events.put(("point", spot, label))
        tools.remind = lambda minutes, text: self.events.put(("remind", minutes, text))
        desktop.step_aside = lambda: self.events.put(("aside",))
        root.bind("<Unmap>", lambda e: e.widget is root and root.after(50, self._minimised))
        root.bind("<Map>", lambda e: e.widget is root and self.floater.hide())
        if self.broken:
            self.chat.add("problem", self.broken)
        self.sound("hello")
        threading.Thread(target=self._warm_up, args=(self.cfg,), daemon=True).start()
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<Escape>", lambda e: self.stop())
        root.bind("<Control-KeyPress>", self._paste_anywhere)
        threading.Thread(target=self._watch_esc, daemon=True).start()
        threading.Thread(target=self._watch_shortcut, daemon=True).start()
        self._count()
        self._tick()

    def _count(self):
        """Today's tokens, shown in the menu."""
        n = usage.total(1)[0]
        self.today = usage.short(n) if n else ""

    def _warm_up(self, cfg):
        """Get slow things ready before they are needed."""
        for n in audio.NOTES:
            audio.synth(n)
        if not self.broken:
            claude.repair(cfg)
            knowledge.warm(cfg)
        try:
            tools.start_apps(threading.Event())
        except Problem:
            pass

    def read_knowledge(self):
        """Read new documents in the background, so questions about them are answered at once."""
        self.reading = True

        def go():
            knowledge.warm(self.cfg)
            self.reading = False
            self.events.put(("read",))
        threading.Thread(target=go, daemon=True).start()

    def _build(self):
        r = self.root
        r.minsize(px(560), px(560))
        self.side = tk.Frame(r, bg=SIDE, width=px(230))
        self.side.pack(side="left", fill="y")
        self.side.pack_propagate(False)
        self.main = tk.Frame(r, bg=BG)
        self.main.pack(side="left", fill="both", expand=True)

        self.rail = tk.Frame(self.side, bg=SIDE, padx=px(12), pady=px(14))
        self.rail.pack(fill="both", expand=True)
        top = tk.Frame(self.rail, bg=SIDE)
        top.pack(fill="x", pady=(0, px(12)))
        self.small_face = Face(top, 46, self._side_face)
        self.small_face.pack(side="left")
        self.names = tk.Frame(top, bg=SIDE)
        self.names.pack(side="left", fill="x", padx=(px(8), 0))
        tk.Label(self.names, text="Buddy", bg=SIDE, fg=TEXT, font=F(13, True), pady=0).pack(anchor="w")
        self.status = tk.Label(self.names, bg=SIDE, fg=DIM, font=F(9), pady=0)
        self.status.pack(anchor="w")

        self.fresh = Item(self.rail, "New chat", "add", self._fresh_chat)
        self.fresh.pack(fill="x", pady=(0, px(10)))
        self.nav = {}
        for name, icon in (("Chat", "chat"), ("Knowledge", "book"), ("Usage", "chart"), (None, ""), *((n, i) for n, (i, _) in Settings.PAGES.items() if n not in ("Knowledge", "Usage"))):
            if name:
                self.nav[name] = Item(self.rail, name, icon, lambda n=name: self.go(n))
                self.nav[name].pack(fill="x", pady=px(1))
            else:
                self.words = tk.Label(self.rail, text="Settings", bg=SIDE, fg=DIM, font=F(9, True), anchor="w", padx=px(12))
                self.words.pack(fill="x", pady=(px(18), px(4)))
        self.switch = Item(self.rail, "Desktop control", "cursor", self.toggle_control, "Whether Buddy may see your screen, click and type")
        self.switch.pack(side="bottom", fill="x")
        r.bind("<Configure>", lambda e: e.widget is r and self._fit(e.width), add="+")

        low = tk.Frame(self.main, bg=BG)
        low.pack(side="bottom", fill="x", pady=(px(8), px(20)))
        centred(low, 800)
        self.input = Composer(low, self.send_text, self.talk)
        self.input.pack(side="bottom", fill="x")
        self.halt = Button(low, "Stop", self.stop, fill=RED, color="#ffffff" if LIGHT else "#2b0908", size=10, height=32, icon="stop")

        self.middle = tk.Frame(self.main, bg=BG)
        self.middle.pack(fill="both", expand=True, padx=px(18), pady=(px(10), 0))
        self.chat = Chat(self.middle)
        self.home, self.home_key, self.where = tk.Frame(self.middle, bg=BG), None, None
        self.middle.bind("<Configure>", self._fit_middle)

    def _fit(self, w):
        """In a narrow window the menu shrinks to its icons."""
        wide = w >= px(WIDE)
        if wide != self.wide:
            self.wide = wide
            self.side.configure(width=px(230 if wide else 64))
            self.words.configure(text="Settings" if wide else "")
            self.names.pack(side="left", fill="x", padx=(px(8), 0)) if wide else self.names.pack_forget()
            self.rail.configure(padx=px(12 if wide else 9))

    def _fit_middle(self, e):
        self.home_key = None
        if self.where == "home":
            self.home.place_configure(width=min(e.width, px(700)))

    def _side_face(self):
        if self.settings and not self.card:
            self.settings.leave()
        if not self.settings:
            self.poke()

    def _fresh_chat(self):
        if self.settings:
            self.settings.leave()
        if not self.settings:
            self.new_chat()

    def go(self, page):
        """A line in the menu was clicked."""
        if self.busy or self.card:
            return
        if page == "Chat":
            if self.settings:
                self.settings.leave()
        elif self.settings:
            self.settings.show(page)
        else:
            self.open_settings(page)

    def _menu(self, mood, words):
        """Keep the menu on the left up to date."""
        free, page = not self.busy and not self.card, self.settings.page if self.settings else "Chat"
        for name, item in self.nav.items():
            item.set(name == page, free or name == page, end=self.today if name == "Usage" else "")
        self.fresh.set(on=free, color=TEAL)
        on = self.control.is_set()
        self.switch.set(on=not self.card, color=TEAL if on else DIM, end="On" if on else "Off")
        self.small_face.draw(mood, self.speaker.level if mood == "speaking" else self.mic.level if self.mic else 0.0)
        self.status.configure(text=words if len(words) < 24 else words[:21] + "...", fg=DIM if mood == "ready" else TEAL)

    def refresh_home(self):
        """The first screen: Buddy, a greeting, and things to try or set up."""
        hour, ready = time.localtime().tm_hour, self.cfg.has_key() and not self.broken
        hello = "Good morning" if 4 <= hour < 12 else "Good afternoon" if 12 <= hour < 17 else "Good evening"
        room = self.middle.winfo_height()
        size = 170 if room > px(500) else 120 if room > px(400) else 90
        key = (hello, ready, self.cfg.owner, size, self.cfg.claude)
        if key == self.home_key or room < 50:
            return
        self.home_key, h = key, self.home
        for w in h.winfo_children():
            w.destroy()
        self.face = Face(h, size, self.poke if ready else None)
        self.face.pack()
        tk.Label(h, text=f"{hello}, {self.cfg.owner}", bg=BG, fg=TEXT, font=F(22, True)).pack(pady=(px(4), 0))
        self.lead = tk.Label(h, bg=BG, fg=DIM, font=F(12))
        self.lead.pack(pady=(px(2), px(20)))
        if ready:
            grid = tk.Frame(h, bg=BG)
            grid.pack(fill="x")
            for i, (icon, text) in enumerate(IDEAS):
                grid.columnconfigure(i % 2, weight=1, uniform="ideas")
                Idea(grid, icon, text, self._idea).grid(row=i // 2, column=i % 2, sticky="ew", padx=(0, px(5)) if i % 2 == 0 else (px(5), 0), pady=px(5))
        else:
            Button(h, "Add my Gemini key", lambda: self.open_settings("Connections"), TEAL, ON_TEAL, icon="key", height=46, size=12, width=260).pack(pady=px(5))
            Button(h, "Claude Desktop is connected" if self.cfg.claude else "Use Claude Desktop instead", lambda: self.open_settings("Connections"), icon="link", height=46, size=12, width=260).pack(pady=px(5))

    def _show_part(self, where):
        """The first screen until something is said, then the chat."""
        if where != self.where:
            self.where = where
            if where == "home":
                self.chat.pack_forget()
                self.home.place(relx=0.5, rely=0.48, anchor="center", width=min(self.middle.winfo_width(), px(700)))
            else:
                self.home.place_forget()
                self.chat.pack(fill="both", expand=True)
                self.chat.stale = True

    # ── state ──

    def sound(self, name):
        if self.cfg.sounds:
            audio.play(name)

    @property
    def busy(self):
        return bool(self.live and self.live.busy)

    def mood(self):
        if self.card:
            return "asking"
        if self.mic and self.mic.talking:
            return "hearing"
        if self.speaker.talking:
            return "speaking"
        if self.busy:
            return "working"
        if self.mic:
            return "listening"
        return "ready"

    def _tick(self):
        try:
            while True:
                self._event(*self.events.get_nowait())
        except queue.Empty:
            pass
        if self.reply and self.live and self.live.cancel.is_set():
            self._answer(False)  # the owner has moved on, so the question is void
        self._converse()
        mood = self.mood()
        words = {"ready": "Ready", "listening": "I'm listening", "hearing": "Go on...", "working": f"{self.step or 'Thinking'}...",
                 "asking": "I need your answer", "speaking": "Talk to interrupt me" if self.mic else "Speaking"}[mood]
        level = self.speaker.level if mood == "speaking" else self.mic.level if self.mic else 0.0
        if not self.floater.shown:
            self._menu(mood, words)
        if self.floater.shown:
            self.floater.draw(mood, level, words)
        elif self.card:
            self.card_face.draw(mood, level)
        elif not self.settings and self.root.state() != "iconic":
            ready = self.cfg.has_key() and not self.broken
            self._show_part("chat" if self.chat.items else "home")
            if self.chat.items:
                self.chat.refresh(self.busy)
            else:
                self.refresh_home()
                if self.home_key:
                    self.face.draw(mood, level)
                    self.lead.configure(text=("What can I do for you?" if ready else "Let's get you set up. It takes a minute.") if mood == "ready" else words, fg=DIM if mood == "ready" else TEAL)
            self.input.show(bool(self.mic), level, ready)
            if (self.busy or self.speaker.talking) != self.halt.winfo_ismapped():
                self.halt.pack_forget() if self.halt.winfo_ismapped() else self.halt.pack(side="top", pady=(0, px(8)))
        self.root.after(35, self._tick)

    def _converse(self):
        """Keep the microphone and the window in step with the conversation."""
        if self.busy or self.speaker.talking or self.mic and self.mic.talking:
            self.active = time.monotonic()
        if not (m := self.mic):
            return
        if m.error:
            self._trouble(m.error)
            return self._mic_off()
        # While a card is up, speech is only ever an answer to it, and only if the
        # owner has taught Buddy their voice.
        m.paused = bool(self.card and not self.card.spoken)
        if time.monotonic() - self.active > QUIET_LIMIT:
            self._mic_off()
            self.chat.add("step", "I stopped listening after two quiet minutes.")

    def _event(self, kind, *data):
        if kind == "speaking":
            self._answer(False)
            self.pointer.clear()
            self.step = ""
            self.chat.put("me", "...", data[0])
        elif kind == "heard":
            self.chat.put("me", data[1], data[0])
        elif kind == "saying":
            self.chat.put("buddy", data[1], data[0])
            self.floater.say(data[1])
        elif kind == "doing":
            self.step = DOING.get(data[0], "Checking the computer")
            if data[0] in tools.DESKTOP_TOOLS and self.control.is_set():
                self.step_back()
            if not self.chat.items or self.chat.items[-1][:2] != ("step", self.step + "..."):
                self.chat.add("step", self.step + "...")
        elif kind == "failed":
            self.chat.add("step", f"Didn't work: {(data[0].splitlines() or [''])[0]}")
        elif kind == "moved":
            self.cfg.mic_found = data[0]
            self._save()
            self.chat.add("step", f"I hear you better on {data[0]}, so I switched to it.")
            self.chat.add("buddy", "Now I can hear you. Please say that again.")
            self.floater.say("Now I can hear you. Please say that again.", 6)
        elif kind == "aside":
            self.floater.away = time.monotonic() + 1.5
        elif kind == "control":
            self._set_control(data[0])
        elif kind == "ask":
            self._show_card(*data)
        elif kind == "answered":
            self._spoken(*data)
        elif kind == "point":
            self.pointer.add(*data)
        elif kind == "remind":
            self.root.after(int(data[0] * 60_000), lambda: self.events.put(("reminder", data[1])))
        elif kind == "reminder":
            self.sound("ask")
            self.chat.add("buddy", f"Reminder: {data[0]}")
            self.floater.say(f"Reminder: {data[0]}", 60, AMBER)
            if not self.floater.shown:
                come_forward(self.root)
                self.root.after(1500, lambda: self.root.attributes("-topmost", False))
        elif kind == "shortcut":
            self.poke()
        elif kind == "done":
            self.step = ""
            self.root.after(400, self._count)  # Gemini's report comes with the end of the answer
            if ("me", "...", data[0]) in self.chat.items:
                self.chat.drop("me", data[0])  # it was only a noise
        elif kind == "problem":
            self.step = ""
            self.chat.items = [i for i in self.chat.items if i[:2] != ("me", "...")]
            config.log("gemini", "reply", "Answer the owner", data[0])
            self.sound("problem")
            self._trouble(data[0])
        elif kind == "sample":
            if self.settings:
                self.settings.play_sample(*data)
        elif kind == "read":
            if self.settings and self.settings.page == "Knowledge" and not self.settings.writing():
                self.settings.fill()
                if "reading" in self.settings.news[0]:
                    self.settings.say("Buddy has read your documents. Ask about them any time.")
        elif kind == "checked":
            if self.settings:
                self.settings.show_checks(data[0])

    # ── talking and sending ──

    def _trouble(self, text):
        self.chat.add("problem", text)
        self.floater.say(text, 8, RED)

    def _line(self):
        """The conversation with Gemini, started when first needed."""
        if not self.live:
            self.live = live.Live(self.cfg, self.speaker, self._approval, lambda *e: self.events.put(e))
        return self.live

    def _hang_up(self):
        """Forget the conversation, so the next one uses the latest settings."""
        if self.live:
            self.live.close()
            self.live = None

    def talk(self):
        """One click starts a hands-free conversation; another ends it."""
        if self.mic:
            self.stop()
            return self._mic_off()
        if self.broken:
            return
        if not self.cfg.has_key():
            return self._need_key()
        line = self._line()

        def begin(sound):
            if self.card:  # an answer to the card, not part of the conversation
                self.answering = (self.card, bytearray(sound))
                return
            self.answering = None
            line.begin(sound)
            self.events.put(("speaking", line.turn))

        def more(sound):
            line.more(sound) if not self.answering else self.answering[1].extend(sound) if len(self.answering[1]) < 320_000 else None

        def end():
            if not self.answering:
                return line.end()
            card, sound = self.answering
            self.answering = None
            threading.Thread(target=self._judge, args=(card, bytes(sound)), daemon=True).start()
        try:
            self.mic = audio.Mic(self.speaker.hold, begin, more, end, self.speaker,
                                 self.cfg.mic or self.cfg.mic_found, not self.cfg.mic, lambda name: self.events.put(("moved", name)))
            self.active = time.monotonic()
            if not self.mic.clean:
                self.chat.add("step", "Use headphones if you can, so I don't hear myself.")
            self.sound("listen")
        except Problem as e:
            self.mic = None
            self._trouble(str(e))

    def _mic_off(self):
        self.mic.close()
        self.mic = None

    def poke(self):
        """Buddy's face was clicked."""
        if self.mood() == "speaking" and not self.mic:
            self.stop()
        elif not self.card:
            self.talk()

    def _idea(self, text):
        if not self.busy:
            self._say(text)

    def _paste_anywhere(self, e):
        """Ctrl+V before clicking in a box goes to the box on screen."""
        if e.keycode == 86 and not self.card and not isinstance(e.widget, tk.Entry):
            if not self.settings:
                self.input.paste()
            elif self.settings.page == "Connections" and not self.settings.teach:
                self.settings.paste_key()

    def _need_key(self):
        """Go straight to where the key is added."""
        self.open_window()
        self.open_settings("Connections")
        if self.settings:
            self.settings.say("Add your Gemini key first, then you can talk to Buddy.", False)

    def send_text(self):
        text = self.input.get()
        if text and not self.broken:
            self.input.clear()
            self._say(text)

    def _say(self, text):
        if not self.cfg.has_key():
            return self._need_key()
        self._answer(False)
        self.step = ""
        line = self._line()
        line.text(text)
        self.chat.add("me", text, line.turn)

    def _watch_esc(self):
        """Esc stops Buddy whichever app is in front."""
        while True:
            if desktop.owner_pressed_esc() and (line := self.live) and (line.jobs or line.waiting or self.speaker.talking):
                line.stop()
            time.sleep(0.03)

    def _watch_shortcut(self):
        """Ctrl+Alt+B starts or stops the conversation from any app."""
        if not win.user32.RegisterHotKey(None, 1, 0x4003, 0x42):
            return  # another app already uses it
        message = (ctypes.c_byte * 64)()
        while win.user32.GetMessageW(message, None, 0, 0) > 0:
            if int.from_bytes(bytes(message)[win.sizeof(win.HANDLE):][:4], "little") == 0x312:
                self.events.put(("shortcut",))

    # ── the owner's voice ──

    def _known_voice(self):
        """The voice print for the microphone in use, or None."""
        if not self.mic:
            return None
        return config.known_voices(self.cfg).get(self.mic.name or audio.microphones()[1])

    def _judge(self, card, sound):
        """Is this speech a yes or a no to the card, and is it the owner's voice?"""
        try:
            known = self._known_voice()
            mine = bool(known) and voice.is_owner(known, sound)
            answer = policy.spoken_answer(live.words_in(self.cfg, sound), card.code)
            self.events.put(("answered", card, answer, mine, ""))
        except Problem as e:
            self.events.put(("answered", card, None, False, str(e)))

    def _spoken(self, card, answer, mine, trouble):
        if card is not self.card:
            return  # it is already closed
        if answer is False:
            return self._answer(False)  # anyone may say no
        if answer and mine:
            return self._answer(True, "voice")
        card.tries += 1
        why = trouble or ("That did not sound like your voice." if answer else "I did not catch a clear answer.")
        config.log("owner", "spoken_answer", why, "not accepted")
        if card.tries >= 3:
            return self._answer(False)
        if card.code:
            card.code = new_code()
        card.hint.configure(text=f"{why} {card.ask_for()}", fg=AMBER)
        self.sound("problem")

    def _approval(self, cancel):
        def ask(title, detail, code=""):
            reply = queue.Queue()
            self.events.put(("ask", title, detail, reply, code))
            end = time.monotonic() + policy.APPROVAL_SECONDS + 5
            while not cancel.is_set() and time.monotonic() < end:
                try:
                    return reply.get(timeout=0.1) and not cancel.is_set()
                except queue.Empty:
                    pass
            return False

        def control():
            if not self.control.is_set() and ask("Let Buddy use your desktop?", CONTROL_TEXT):
                self.events.put(("control", True))
                self.control.set()
            return self.control.is_set()
        def override(title, detail):
            """May this one action break a safety rule? Asked for aloud by the owner, and allowed aloud by the owner."""
            line, known = self.live, self._known_voice()
            if not known:
                return "Only the owner's voice can allow this, and it is not set up for this microphone. They can teach it in Settings, under Your voice."
            if not line or not line.spoken or not voice.is_owner(known, bytes(line.spoken)):
                return "Only the owner can ask for this, out loud, and that did not sound like them."
            return ask(title, detail, new_code())
        if self.lifted[0] is not cancel:
            self.lifted = (cancel, set())
        return tools.Approval(ask, control, cancel, "gemini", override, self.lifted[1])

    def stop(self):
        if self.live:
            self.live.stop()
        self.speaker.hush()
        self._answer(False)

    def new_chat(self):
        if not self.busy:
            self.speaker.hush()
            self._hang_up()
            self.chat.items = []

    def toggle_control(self):
        on = not self.control.is_set()
        if on:
            # Turning it on shows the same explanation as when Buddy asks.
            if not self.card:
                self._show_card("Let Buddy use your desktop?", CONTROL_TEXT, None)
            return
        self._set_control(False)

    def _set_control(self, on):
        """Remembered, so Buddy asks only once."""
        (self.control.set if on else self.control.clear)()
        config.log("owner", "desktop_control", "turned on" if on else "turned off", "done")
        self.cfg.control = on
        self._save()
        if self.settings and self.settings.page == "Permissions":
            self.settings.fill()

    def _save(self):
        if not self.broken:
            try:
                self.cfg.save()
            except Problem as e:
                self._trouble(str(e))

    # ── asking ──

    def _show_card(self, title, detail, reply, code=""):
        back = self.floater.shown
        if reply:
            self._answer(False)
        self.go_back = back or self.go_back
        self.close_settings()
        self.reply = reply
        self.cover = tk.Frame(self.main, bg=BG)
        self.cover.place(x=0, y=0, relwidth=1, relheight=1)
        try:
            spoken = bool(reply and self._known_voice())
        except Problem:
            spoken = False
        self.card = Card(self.cover, title, detail, self._answer, spoken=spoken, code=code)
        self.card.place(relx=0.5, rely=0.5, anchor="center", width=min(px(660), int(self.main.winfo_width() * 0.93)))
        self.cover.bind("<Configure>", lambda e, c=self.card: c.place_configure(width=min(px(660), int(e.width * 0.93))))
        self.card_face = Face(self.cover, 110)
        self.root.update_idletasks()
        tall = self.card.winfo_reqheight()
        if tall + px(130) < self.main.winfo_height():
            self.card.place_configure(y=px(50))
            self.card_face.place(relx=0.5, rely=0.5, y=px(40) - tall // 2, anchor="s")
        if self.card.winfo_reqheight() > self.main.winfo_height() * 0.95:
            self.card.place_configure(relheight=0.95)
        if reply:
            self.sound("ask")
            come_forward(self.root)
            self.root.after(1500, lambda: self.root.attributes("-topmost", False))

    def _answer(self, yes, how="click"):
        if not self.card:
            return
        if yes:
            config.log("owner", "approval", self.card.title, f"allowed by {how}")
        self.card.done = True
        self.card = None
        self.cover.destroy()
        if self.reply:
            self.reply.put(yes)
        elif yes:
            self._set_control(True)
        self.reply = None
        if self.go_back:
            self.go_back = False
            self.root.iconify()

    # ── floating ──

    def _minimised(self):
        if self.root.state() == "iconic":
            self.floater.show()

    def step_back(self):
        """Float while working in other apps, so they are not covered."""
        if not self.floater.shown and self.root.state() in ("normal", "zoomed"):
            self.close_settings()
            self.root.iconify()

    def open_window(self):
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()
        self.chat.stale = True
        self.input.entry.focus_set()

    def keep_spot(self, spot):
        self.cfg.spot = f"{spot[0]},{spot[1]}"
        self._save()

    # ── settings ──

    def open_settings(self, page="General"):
        if not self.busy and not self.card and not self.settings:
            self.stop()
            if self.mic:
                self._mic_off()
            self.before = dict(vars(self.cfg))
            self.settings = Settings(self, page)
            if page == "Knowledge" and self.left_project:
                self.settings.say(f"{self.left_project} is a code project, so Buddy stopped keeping your knowledge there. It now uses the folder shown below. Check the project for files you added.", False)
                self.left_project = ""
            self.settings.place(x=0, y=0, relwidth=1, relheight=1)

    def close_settings(self):
        if self.settings:
            if self.settings.teach:
                self.settings.teach.close()
            self.speaker.hush()
            self.settings.destroy()
            self.settings = None
            if self.before != vars(self.cfg) or self.new_facts:
                self._hang_up()
                self.new_facts = False
            self.chat.stale, self.home_key = True, None

    def close(self):
        self.stop()
        self.close_settings()
        if self.mic:
            self._mic_off()
        self._hang_up()
        self.root.destroy()


def new_code():
    pick = random.SystemRandom()
    return f"{pick.choice(policy.COLOURS)} {pick.choice(policy.THINGS)}"


class Teach(tk.Frame):
    """Learns the owner's voice from a few sentences. Nothing said here leaves the computer."""

    def __init__(self, settings):
        super().__init__(settings, bg=BG, padx=px(34), pady=px(28))
        centred(self, 640, 34)
        self.settings, self.app, self.clips, self.now, self.news = settings, settings.app, [], None, queue.Queue()
        wrapped(tk.Label(self, text="Teach Buddy your voice", bg=BG, fg=TEXT, font=F(18, True)))
        wrapped(tk.Label(self, text="Read each sentence in your normal voice, then pause. Do this alone, somewhere quiet.", bg=BG, fg=DIM, font=F(11)), pady=(px(4), px(18)))
        self.bar = tk.Canvas(self, bg=BG, height=px(6), highlightthickness=0, bd=0)
        self.bar.pack(fill="x")
        self.count = tk.Label(self, bg=BG, fg=DIM, font=F(10))
        self.count.pack(anchor="w", pady=(px(8), 0))
        self.line = wrapped(tk.Label(self, bg=BG, fg=TEXT, font=F(19, True), height=4), pady=px(12))
        self.face = Face(self, 130)
        self.face.pack(pady=px(6))
        self.state = tk.Label(self, bg=BG, fg=DIM, font=F(12), wraplength=px(440))
        self.state.pack(pady=px(8))
        Button(self, "Cancel", self.close, height=42, width=120).pack(side="bottom")
        cfg = self.app.cfg

        def begin(sound):
            self.now = bytearray(sound)

        def end():
            self.news.put(("clip", bytes(self.now)))
        self.mic = audio.Mic(lambda on: None, begin, lambda sound: self.now.extend(sound), end, self.app.speaker,
                             cfg.mic or cfg.mic_found, not cfg.mic, lambda name: self.news.put(("moved", name)))
        self.done = False
        self._tick()

    def _tick(self):
        try:
            while True:
                kind, data = self.news.get_nowait()
                if kind == "moved":
                    self.app.cfg.mic_found, self.clips = data, []
                elif kind == "clip" and len(data) > 40_000 and not self.done:  # longer than a cough
                    self.clips.append(data)
                    if len(self.clips) == len(voice.SENTENCES):
                        self.done = True
                        threading.Thread(target=self._learn, daemon=True).start()
                elif kind == "learned":
                    return self._keep(data)
                elif kind == "failed":
                    self.done, self.clips = False, []
                    self.state.configure(text=data, fg=RED)
        except queue.Empty:
            pass
        if self.mic.error:
            self.settings.say(self.mic.error, False)
            return self.close()
        i = min(len(self.clips), len(voice.SENTENCES) - 1)
        self.count.configure(text=f"Sentence {i + 1} of {len(voice.SENTENCES)}")
        self.line.configure(text=voice.SENTENCES[i])
        self.face.draw("working" if self.done else "hearing" if self.mic.talking else "listening", self.mic.level)
        n, w = len(voice.SENTENCES), self.bar.winfo_width()
        self.bar.delete("all")
        for k in range(n):
            self.bar.create_rectangle(k * w // n, 0, (k + 1) * w // n - px(5), px(6), fill=TEAL if k < len(self.clips) else RAISED, width=0)
        if self.done:
            self.state.configure(text="Learning your voice...", fg=TEAL)
        elif self.mic.talking:
            self.state.configure(text="I hear you. Pause when you finish.", fg=TEAL)
        elif self.clips or self.state.cget("text") == "":
            self.state.configure(text="Listening...", fg=DIM)
        self.after(60, self._tick)

    def _learn(self):
        try:
            self.news.put(("learned", voice.learn(self.clips)))
        except Problem as e:
            self.news.put(("failed", f"{e} Start again with the first sentence."))

    def _keep(self, found):
        cfg = self.app.cfg
        name = self.mic.name or audio.microphones()[1]
        config.keep_voices(cfg, {**config.known_voices(cfg), name: found})
        config.log("owner", "admin_voice", f"Taught on {name}", "done")
        self.close()
        if self.settings.attempt(self.settings.keep, "Buddy knows your voice now. You can answer its questions out loud."):
            self.settings.fill()

    def close(self):
        self.mic.close()
        self.settings.teach = None
        self.destroy()


class Settings(tk.Frame):
    # Each page's picture, and what it is for.
    PAGES = {"Knowledge": ("book", "Your documents, and facts for Buddy to remember."), "Usage": ("chart", "How many Gemini tokens Buddy uses, and where they go."), "General": ("settings", "Your name, sounds, shortcuts and help."),
             "Voice": ("mic", "How Buddy sounds, and how it hears you."), "Permissions": ("shield", "What Buddy may use on this computer."),
             "Connections": ("link", "The AI that Buddy thinks with.")}

    def __init__(self, app, page="General"):
        super().__init__(app.main, bg=BG)
        self.app, self.cfg, self.teach, self.owner, self.page = app, app.cfg, None, None, page
        self.news = "", True
        self.playing, self.play_until, self.cards, self.fact, self.columns, self.beside = ("", ""), 0.0, [], None, None, None
        self.scroll = Scroller(self)
        self.scroll.pack(fill="both", expand=True, padx=(px(6), px(6)))
        self.body = tk.Frame(self.scroll.canvas, bg=BG)
        self.inside = self.scroll.canvas.create_window(0, 0, window=self.body, anchor="nw")
        self.body.bind("<Configure>", lambda e: self.scroll.canvas.configure(scrollregion=(0, 0, self.scroll.canvas.winfo_width(), e.height + px(28))))
        self.scroll.canvas.bind("<Configure>", lambda e: self._place())
        self.fill()

    def _place(self):
        """A comfortable width in the middle, and two columns where there is room."""
        full = self.scroll.canvas.winfo_width()
        w = min(full - px(28), px(1080 if self.page == "Knowledge" else 760))
        if w < 50:
            return
        self.scroll.canvas.itemconfigure(self.inside, width=w)
        self.scroll.canvas.coords(self.inside, (full - w) // 2, 0)
        beside = w >= px(740)
        if self.columns and beside != self.beside:
            self.beside, (left, right) = beside, self.columns
            f = left.master
            f.columnconfigure(0, weight=5, uniform="page")
            f.columnconfigure(1, weight=4 if beside else 0, uniform="page" if beside else "")
            left.grid(row=0, column=0, sticky="new")
            right.grid(row=0 if beside else 1, column=1 if beside else 0, sticky="new", padx=(px(18), 0) if beside else 0)

    def show(self, page):
        if self.teach:
            self.teach.close()
        self._take_name()
        self.app.speaker.hush()
        self.playing = "", ""
        self.page = page
        self.say("")
        self.scroll.canvas.yview_moveto(0)
        self.fill()

    def group(self, title, about=""):
        """A titled panel. Its rows are added with `line`."""
        tk.Label(self.at, text=title, bg=BG, fg=TEXT, font=F(12, True)).pack(anchor="w", padx=px(4), pady=(px(18), 0))
        if about:
            wrapped(tk.Label(self.at, text=about, bg=BG, fg=DIM, font=F(10), padx=0), padx=px(4))
        g = Group(self.at)
        g.pack(fill="x", pady=(px(8), 0))
        self.here = g.inside

    def line(self, title, about="", control=None, below=None, icon=""):
        """One setting: what it is on the left, its control on the right or underneath."""
        if self.here.winfo_children():
            tk.Frame(self.here, bg=LINE, height=1).pack(fill="x")
        row = tk.Frame(self.here, bg=PANEL)
        row.pack(fill="x", pady=px(10))
        if below:
            below(row).pack(side="bottom", fill="x", pady=(px(8), 0))
        if control:
            control(row).pack(side="right", padx=(px(12), 0))
        if icon:
            tk.Label(row, text=ICONS[icon], bg=PANEL, fg=DIM, font=I(13)).pack(side="left", padx=(0, px(12)))
        words = tk.Frame(row, bg=PANEL)
        words.pack(side="left", fill="x", expand=True)
        wrapped(tk.Label(words, text=title, bg=PANEL, fg=TEXT, font=F(11), padx=0))
        if about:
            wrapped(tk.Label(words, text=about, bg=PANEL, fg=DIM, font=F(10), padx=0))

    def _buttons(self, *buttons):
        """Several buttons in a row, as (text, action, colour)."""
        def make(parent):
            f = tk.Frame(parent, bg=PANEL)
            for text, go, color in buttons:
                b = Button(f, text, go, TEAL if color == ON_TEAL else RAISED, color)
                b.pack(side="left", padx=(px(8) if f.winfo_children()[1:] else 0, 0))
                self.made[text] = b
            return f
        return make

    def _toggle(self, name):
        def make(parent):
            t = Toggle(parent, getattr(self.cfg, name), lambda: (self.flip(name), t.draw(getattr(self.cfg, name))))
            return t
        return make

    def fill(self):
        self._take_name()
        at = self.scroll.canvas.yview()[0]
        for w in self.body.winfo_children():
            w.destroy()
        self.made, self.at, self.columns, self.beside = {}, self.body, None, None
        top = tk.Frame(self.body, bg=BG)
        top.pack(fill="x", pady=(px(22), 0), padx=px(4))
        self.action = tk.Frame(top, bg=BG)
        self.action.pack(side="right", anchor="n")
        tk.Label(top, text=self.page, bg=BG, fg=TEXT, font=F(20, True), padx=0).pack(anchor="w")
        tk.Label(top, text=self.PAGES[self.page][1], bg=BG, fg=DIM, font=F(11), padx=0).pack(anchor="w")
        # The latest news stays when the page is drawn again.
        self.note = wrapped(tk.Label(self.body, bg=BG, font=F(10, True), padx=0), padx=px(4))
        self.say(*self.news)
        getattr(self, "_" + self.page.lower())()
        self._place()
        self.after(120, lambda: self.scroll.canvas.yview_moveto(at + 0.005 if at else 0))  # once the new rows have their heights

    def _take_name(self):
        if self.owner and self.owner.winfo_exists():
            self.cfg.owner = self.owner.get()[:60] or self.cfg.owner

    def _general(self):
        cfg = self.cfg

        def name(parent):
            self.owner = Field(parent, value=cfg.owner, width=190)
            return self.owner
        self.group("You and Buddy")
        self.line("Buddy calls you", control=name)
        self.line("Play sounds", "Short sounds when Buddy listens, asks or has a problem.", self._toggle("sounds"))
        self.line("Mouse speed", "How fast Buddy moves the mouse. Move it yourself and Buddy lets go.", lambda p: Choice(p, cfg.pointer, ["Slow", "Normal", "Fast"], self.pick_pointer))
        self.line("Desktop icon", "Open Buddy from your Desktop.", self._buttons(("Add icon", self.shortcut, TEXT)))
        self.group("Shortcuts")
        for keys, what in (("Ctrl + Alt + B", "Start or stop talking, from any app"), ("Esc", "Stop Buddy straight away, from any app")):
            self.line(what, control=lambda p, k=keys: chip(p, k))
        self.group("Help")
        self.line("Is everything working?", "Tests Gemini, your microphone, apps and Claude Desktop.", self._buttons(("Check now", self.check, TEXT)))
        self.results = tk.Frame(self.here, bg=PANEL)
        self.results.pack(fill="x")
        self.line("Activity log", "Everything Buddy did, asked about or was blocked from doing.", self._buttons(("Open", lambda: win.shell_open(config.FOLDER), TEXT)))

    def _voice(self):
        cfg, known = self.cfg, config.known_voices(self.cfg)
        self.group("Buddy's voice")
        self.line("Speak answers", "Turn off to only read them.", self._toggle("speak"))
        self.line("Choose a voice", "Press play to hear it. The first time takes a few seconds and uses a little of your Gemini allowance.", below=self._voices)
        self.group("Microphone")
        self.line("Listen with", "Automatic finds the one that hears you." + (f" Last used: {cfg.mic_found}." if cfg.mic_found and not cfg.mic else ""),
                  below=lambda p: self._left(p, lambda f: Choice(f, cfg.mic or "Automatic", ["Automatic", *audio.microphones()[0]], self.pick_mic)))
        self.group("Your voice", "Once Buddy knows your voice, you can answer its questions out loud. Only your voice can allow a step that breaks a safety rule.")
        self.line("Buddy knows your voice" if known else "Buddy doesn't know your voice yet", f"Taught on: {', '.join(known)}." if known else "Read six short sentences. It takes about a minute.",
                  below=self._buttons(("Teach again", self.start_teaching, TEXT), ("Forget my voice", self.forget, RED)) if known else self._buttons(("Teach Buddy my voice", self.start_teaching, ON_TEAL)))
        wrapped(tk.Label(self.body, text="Your voice print stays on this computer, encrypted. It is a good filter, not a perfect lock.", bg=BG, fg=DIM, font=F(10)), padx=px(4), pady=px(10))

    def _voices(self, parent):
        f = tk.Frame(parent, bg=PANEL)
        self.cards = []
        for i, (name, mood) in enumerate(VOICES.items()):
            f.columnconfigure(i % 2, weight=1, uniform="voices")
            c = VoiceCard(f, name, mood, self.play_voice, self.pick_voice)
            c.grid(row=i // 2, column=i % 2, sticky="ew", padx=(0, px(4)) if i % 2 == 0 else (px(4), 0), pady=px(4))
            self.cards.append(c)
        self.after(30, self._show_voices)
        return f

    def _show_voices(self):
        """Keeps the voice cards up to date while they are on screen."""
        if self.page != "Voice" or not self.cards or not self.cards[0].winfo_exists():
            return
        name, state = self.playing
        if state == "playing" and not self.app.speaker.talking and time.monotonic() > self.play_until:
            self.playing = name, state = "", ""
        for c in self.cards:
            c.show(c.name == self.cfg.voice, state if c.name == name else "")
        self.after(120, self._show_voices)

    def play_voice(self, name):
        was, self.playing = self.playing, ("", "")
        self.app.speaker.hush()
        if was[0] == name or was[1] == "loading":
            self.playing = was if was[1] == "loading" else ("", "")
            return
        self.playing = name, "loading"
        self.say("")

        def get():
            try:
                self.app.events.put(("sample", name, live.sample(self.cfg, name), ""))
            except Problem as e:
                self.app.events.put(("sample", name, b"", str(e)))
        threading.Thread(target=get, daemon=True).start()

    def play_sample(self, name, sound, trouble):
        self.app._count()
        if self.playing != (name, "loading"):
            return
        if trouble:
            self.playing = "", ""
            return self.say(trouble, False)
        self.playing, self.play_until = (name, "playing"), time.monotonic() + 0.8
        self.app.speaker.add(sound)

    def _left(self, parent, make):
        f = tk.Frame(parent, bg=PANEL)
        make(f).pack(side="left")
        return f

    def _knowledge(self):
        cfg = self.cfg
        docs, trouble, home = [], "", ""
        try:
            home = str(knowledge.folder(cfg))
            docs = [d for d in knowledge.files(cfg) if d.name != knowledge.NOTES]
        except (Problem, OSError) as e:
            trouble = str(e)
        facts = knowledge.notes(cfg)
        if docs:
            Button(self.action, "Add files", self.add_documents, TEAL, ON_TEAL, icon="add", height=40).pack()
        both = tk.Frame(self.body, bg=BG)
        both.pack(fill="x")
        self.columns = left, right = tk.Frame(both, bg=BG), tk.Frame(both, bg=BG)

        self.at = left
        self.group(f"Documents ({len(docs)})" if docs else "Documents")
        waiting = sum(self._document(d) for d in docs[:60])
        if len(docs) > 60:
            self.line(f"And {len(docs) - 60} more", "Open the folder to see them all.")
        if not docs:
            f = tk.Frame(self.here, bg=PANEL)
            f.pack(fill="x", pady=px(22))
            tk.Label(f, text=ICONS["doc"], bg=PANEL, fg=TEAL, font=I(26)).pack()
            tk.Label(f, text="Nothing here yet", bg=PANEL, fg=TEXT, font=F(12, True)).pack(pady=(px(8), 0))
            tk.Label(f, text="Add your CV, a lease, bills or notes. Then ask\n\u201cWhen does my lease end?\u201d", bg=PANEL, fg=DIM, font=F(10)).pack(pady=(px(2), px(14)))
            Button(f, "Add files", self.add_documents, TEAL, ON_TEAL, icon="add", height=40).pack()
        wrapped(tk.Label(left, text="PDF, Word, Excel, PowerPoint, text, and photos of text. Buddy keeps a copy; your originals stay where they are.", bg=BG, fg=DIM, font=F(9)), padx=px(4), pady=(px(6), 0))

        self.at = right
        self.group("Buddy remembers")

        def new(parent):
            f = tk.Frame(parent, bg=PANEL)
            Button(f, "Add", self.add_fact, height=38).pack(side="right", padx=(px(8), 0))
            self.fact = Field(f, "My sister lives in Pune", enter=self.add_fact, width=100)
            self.fact.pack(side="left", fill="x", expand=True)
            return f
        self.line("Add a fact about you", "Or just tell Buddy: \u201cRemember that...\u201d", below=new)
        for _, t in reversed(facts[-60:]):
            self.line(t, control=lambda p, t=t: Button(p, "", lambda: self.drop_fact(t), fill=PANEL, color=DIM, icon="cross", size=9, height=30, tip="Forget"))
        self.group("Private to you")
        self.line("Kept in " + (Path(home).name or "no folder"), trouble or home, icon="folder", below=self._buttons(("Open folder", self.open_knowledge, TEXT), ("Change", self.move_knowledge, TEXT)))
        self.line("Stays off GitHub", "It is kept outside your code. Buddy refuses a folder that belongs to a code project.", icon="lock")
        self.line("What the AI sees", "Your facts and file names go to Google with each chat, and so do the parts Buddy looks up. Through Claude Desktop, they go to Anthropic. Don't keep passwords here.", icon="shield")
        if waiting and not self.app.reading:
            self.app.read_knowledge()

    def _document(self, d):
        """One document in the list. Returns whether it still has to be read."""
        how, kind = knowledge.state(d), d.suffix.lower().lstrip(".")
        try:
            size, when = d.stat().st_size, time.localtime(d.stat().st_mtime)
        except OSError:
            return False
        if self.here.winfo_children():
            tk.Frame(self.here, bg=LINE, height=1).pack(fill="x")
        row = tk.Frame(self.here, bg=PANEL)
        row.pack(fill="x", pady=px(9))
        color = KINDS.get(kind, DIM)
        mark = tk.Canvas(row, width=px(40), height=px(40), bg=PANEL, highlightthickness=0, bd=0)
        mark.pic = rounded(px(40), px(40), mix(PANEL, color, 0.2), 9)
        mark.create_image(0, 0, image=mark.pic, anchor="nw")
        mark.create_text(px(20), px(20), text=kind.upper()[:4], font=F(8, True), fill=mix(color, TEXT, 0.25))
        mark.pack(side="left", padx=(0, px(12)))
        Button(row, "", lambda: self.drop_document(d), fill=PANEL, color=DIM, icon="bin", size=10, height=34, tip="Move to the Recycle Bin").pack(side="right", padx=(px(8), 0))
        words = tk.Frame(row, bg=PANEL)
        words.pack(side="left", fill="x", expand=True)
        wrapped(tk.Label(words, text=d.stem, bg=PANEL, fg=TEXT, font=F(11), padx=0, pady=0))
        good = how in ("ready", "waiting")
        day = "today" if when[:3] == time.localtime()[:3] else time.strftime("%d %b %Y", when).lstrip("0")
        about = "Reading it..." if how == "waiting" else (f"{size / 1_048_576:.1f} MB" if size > 900_000 else f"{max(1, size // 1024)} KB") + f"  \u00b7  {day}" if good else how
        wrapped(tk.Label(words, text=about, bg=PANEL, fg=TEAL if how == "waiting" else DIM if good else AMBER, font=F(9), padx=0, pady=0))
        return how == "waiting"

    def writing(self):
        """Is the owner in the middle of typing a fact? Then the page must not be redrawn."""
        return self.fact is not None and self.fact.winfo_exists() and bool(self.fact.get())

    def add_fact(self):
        if self.fact.get() and self.attempt(lambda: knowledge.remember(self.cfg, self.fact.get())):
            config.log("owner", "remember", "Added a fact in Settings", "done")
            self.fact.clear()
            self.changed()
            self.fact.entry.focus_set()

    def drop_fact(self, text):
        if self.attempt(lambda: knowledge.forget(self.cfg, text)):
            self.changed()

    def changed(self):
        self.app.new_facts = True  # the next conversation starts with them
        self.fill()

    def add_documents(self):
        kinds = " ".join(f"*.{k}" for k in sorted(knowledge.KINDS))
        chosen = filedialog.askopenfilenames(parent=self, title="Choose documents for Buddy", filetypes=[("Documents Buddy can read", kinds), ("All files", "*.*")])
        if not chosen:
            return
        done, trouble = 0, ""
        for f in chosen:
            try:
                knowledge.add(self.cfg, f)
                done += 1
            except (Problem, OSError) as e:
                trouble = str(e)
        config.log("owner", "knowledge", f"Added {done} documents", "done")
        self.say(trouble or f"Added {done} document{'s' * (done != 1)}. Buddy is reading {'them' if done != 1 else 'it'} now.", not trouble)
        self.changed()

    def drop_document(self, path):
        if self.attempt(lambda: win.recycle(path), "Moved to the Recycle Bin."):
            self.changed()

    def open_knowledge(self):
        self.attempt(lambda: win.shell_open(knowledge.ready(self.cfg)))

    def move_knowledge(self):
        if chosen := filedialog.askdirectory(parent=self, title="Choose where to keep your knowledge, outside any code project"):
            def go():
                new = knowledge.choose(self.cfg, chosen)
                self.keep()
                return f"Your knowledge is now in {new}."
            if self.attempt(go):
                self.changed()

    def _usage(self):
        app, days = self.app, usage.days(14)
        app._count()
        tiles = tk.Frame(self.body, bg=BG)
        tiles.pack(fill="x", pady=(px(18), 0))
        talk = app.live.total if app.live else 0
        for i, (name, n, about) in enumerate([("Today", *usage.total(1)[::2]), ("This chat", talk, None), ("Last 7 days", *usage.total(7)[::2]), ("Last 30 days", *usage.total(30)[::2])]):
            tiles.columnconfigure(i, weight=1, uniform="tiles")
            g = Group(tiles, 14)
            g.grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else px(5), 0 if i == 3 else px(5)))
            for text, font, color in ((name, F(9), DIM), (usage.short(n), F(18, True), TEXT), ("since it began" if about is None else f"{about} answer{'s' * (about != 1)}", F(9), DIM)):
                tk.Label(g.inside, text=text, bg=PANEL, fg=color, font=font, padx=0, pady=0).pack(anchor="w", pady=px(1))
        self.group("Tokens each day")
        if any(v for _, v in days):
            Days(self.here, days).pack(fill="x", pady=px(8))
        else:
            tk.Label(self.here, text="Nothing counted yet. Talk to Buddy, then look here again.", bg=PANEL, fg=DIM, font=F(11)).pack(pady=px(36))
        if parts := usage.split(7):
            self.group("Where they went, last 7 days")
            for name, n in parts:
                Share(self.here, name, n, sum(x for _, x in parts)).pack(fill="x", pady=px(3))
        self.group("Use fewer tokens")
        self.line("How much of a chat Buddy keeps in mind", "Google counts the whole chat again with every message. Short uses the least, but Buddy forgets the start of a long chat sooner.",
                  lambda p: Choice(p, self.cfg.memory, list(live.MEMORY), self.pick_memory), icon="memory")
        self.line("Start a new chat for a new subject", "The old chat is then no longer sent.", icon="add")
        self.group("Limits and cost")
        if hit := (days[-1][1] or {}).get("limits"):
            self.line("Google's limit was reached today", f"For {', '.join(hit)}. Buddy tries its other models, which have limits of their own.", icon="warn")
        self.line(f"Paid plan: up to about {usage.dollars(usage.total(30)[1])} for the last 30 days", "On the free plan you pay nothing, but Google limits how much you can use. This is an estimate from prices of December 2026.",
                  self._buttons(("Google's page", lambda: win.shell_open("https://aistudio.google.com/usage"), TEXT)), icon="coins")
        wrapped(tk.Label(self.body, text="The counts come from Google, from the day Buddy got this page. Buddy keeps 90 days of numbers on this computer, never what was said. "
                         "Some short checks of your spoken answers may be missing. What Claude Desktop uses is not counted here.", bg=BG, fg=DIM, font=F(9)), padx=px(4), pady=px(8))

    def pick_memory(self, name):
        self.cfg.memory = name
        self.attempt(self.keep, "Saved. It applies from your next message, in a new chat.")

    def _permissions(self):
        on = self.app.control.is_set()
        self.group("Desktop")
        self.line("Desktop control", "Buddy can see the window in front, click and type. It still asks before anything serious.", lambda p: Toggle(p, on, self.control))
        self.group("Folders", "Buddy can look inside these and add new files. It asks before replacing or deleting anything.")
        for f in self.cfg.folders:
            self.line(Path(f).name or f, f, lambda p, f=f: Button(p, "", lambda: self.drop_folder(f), fill=PANEL, color=DIM, icon="cross", size=10, height=34, tip="Remove"), icon="folder")
        self.line("Another folder" if self.cfg.folders else "No folders yet", control=lambda p: Button(p, "Add folder", self.add_folder, icon="add"))
        self.group("Always off limits")
        self.line("Passwords, card numbers, terminals, security settings and Buddy's own files", "Buddy refuses these every time, whoever asks.", icon="shield")

    def _connections(self):
        cfg = self.cfg

        def key(parent):
            f = tk.Frame(parent, bg=PANEL)
            Button(f, "Save key", self.save_key, TEAL, ON_TEAL, height=38).pack(side="right", padx=(px(8), 0))
            Button(f, "Paste", self.paste_key, height=38, icon="paste").pack(side="right", padx=(px(8), 0))
            self.key = Field(f, "Paste a new key" if cfg.has_key() else "Paste your API key", secret=True, enter=self.save_key)
            self.key.pack(side="left", fill="x", expand=True)
            return f
        self.group("Gemini", "Lets you talk to Buddy.")
        saved = cfg.has_key()
        self.line("Key saved" if saved else "Step 1: get a free key", "Encrypted for your Windows account." if saved else "Opens Google AI Studio in your browser.",
                  self._buttons(("Remove", self.remove_key, RED) if saved else ("Get a key", lambda: win.shell_open("https://aistudio.google.com/apikey"), TEXT)), icon="key")
        self.line("Change the key" if saved else "Step 2: paste it here", below=key)
        wrapped(tk.Label(self.body, text="While the microphone is on, what is said near it goes to Google, with any files, results or pictures of the window Buddy is using. On Google's free plan "
                         "they may use it to improve their products; on a paid plan they don't.", bg=BG, fg=DIM, font=F(10)), padx=px(4), pady=(px(8), 0))
        self.group("Claude Desktop", "Use Buddy from inside Claude Desktop, with the same limits.")
        self.line("Connected" if cfg.claude else "Not connected", "What Claude reads through Buddy goes to Anthropic.",
                  self._buttons(("Disconnect", self.claude, RED) if cfg.claude else ("Connect", self.claude, TEXT)), icon="link")

    def control(self):
        if self.app.control.is_set():
            self.app.toggle_control()
        elif self.app.broken or self.attempt(self.keep):
            self.app.toggle_control()  # explains first, and asks

    def say(self, text, good=True):
        self.news = text, good
        self.note.configure(text=text, fg=TEAL if good else RED, height=0 if text else 1, font=F(10, True) if text else F(1), pady=px(8) if text else 0)
        if text:
            self.scroll.canvas.yview_moveto(0)  # where it is written

    def attempt(self, f, message=""):
        try:
            message = f() or message
            self.say(message)
            return True
        except (Problem, OSError) as e:
            self.say(str(e), False)

    def keep(self):
        """Save, unless the settings file is damaged and must be fixed first."""
        if self.app.broken:
            raise Problem(self.app.broken)
        self._take_name()
        self.cfg.save()

    def leave(self):
        if self.app.broken or self.attempt(self.keep):
            self.app.close_settings()

    def paste_key(self):
        self.say("Now click Save key.") if self.key.paste() else self.say("Copy your key first, then click Paste.", False)

    def save_key(self):
        if self.key.get():
            self.cfg.set_key(self.key.get())
            if self.attempt(self.keep, "Key saved."):
                self.fill()

    def remove_key(self):
        self.cfg.set_key("")
        if self.attempt(self.keep, "Key removed."):
            self.fill()

    def flip(self, name):
        setattr(self.cfg, name, not getattr(self.cfg, name))
        self.attempt(self.keep)

    def pick_mic(self, name):
        self.cfg.mic = "" if name == "Automatic" else name
        self.attempt(self.keep)

    def start_teaching(self):
        if self.app.broken or self.teach:
            return
        try:
            self.teach = Teach(self)
            self.teach.place(x=0, y=0, relwidth=1, relheight=1)
        except Problem as e:
            self.say(str(e), False)

    def forget(self):
        config.keep_voices(self.cfg, {})
        config.log("owner", "admin_voice", "Forgotten", "done")
        if self.attempt(self.keep, "Forgotten. Buddy's questions now need a click."):
            self.fill()

    def pick_pointer(self, speed):
        self.cfg.pointer = desktop.pointer_speed = speed
        self.attempt(self.keep)

    def pick_voice(self, name):
        self.cfg.voice = name
        self.attempt(self.keep)

    def claude(self):
        def go():
            on = not self.cfg.claude
            done = claude.connect(on)
            self.cfg.claude = on
            self.keep()
            return done
        if self.attempt(go):
            self.fill()

    def add_folder(self):
        if chosen := filedialog.askdirectory(parent=self, title="Choose a folder Buddy may use"):
            def go():
                f = str(policy.check_folder(chosen))
                if f not in self.cfg.folders:
                    self.cfg.folders = [*self.cfg.folders, f]
                self.keep()
            if self.attempt(go, "Folder added."):
                self.fill()

    def drop_folder(self, f):
        self.cfg.folders = [x for x in self.cfg.folders if x != f]
        if self.attempt(self.keep, "Folder removed."):
            self.fill()

    def shortcut(self):
        self.attempt(lambda: make_shortcut(win.personal_folders()[0]), "Buddy is on your Desktop.")

    def check(self):
        self.made["Check now"].set("Checking...", on=False)
        threading.Thread(target=lambda: self.app.events.put(("checked", check.run(self.cfg))), daemon=True).start()

    def show_checks(self, lines):
        if self.page != "General":
            return
        self.made["Check now"].set("Check now", on=True)
        for w in self.results.winfo_children():
            w.destroy()
        for name, ok, text in lines:
            r = tk.Frame(self.results, bg=PANEL)
            r.pack(fill="x", pady=(0, px(8)))
            tk.Label(r, text=ICONS["check" if ok else "warn"], bg=PANEL, fg=TEAL if ok else RED, font=I(12)).pack(side="left", anchor="n", padx=(0, px(10)), pady=px(2))
            f = tk.Frame(r, bg=PANEL)
            f.pack(side="left", fill="x", expand=True)
            wrapped(tk.Label(f, text=f"{name}: {text}", bg=PANEL, fg=TEXT, font=F(10), padx=0))
        self.after(80, lambda: self.scroll.canvas.yview_moveto(1))  # the results are at the end


def make_shortcut(folder):
    """A normal Windows shortcut that starts Buddy with Python's signed program."""
    quote = lambda s: "'" + str(s).replace("'", "''") + "'"
    script = (f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut({quote(Path(folder) / 'Buddy.lnk')});"
              f"$s.TargetPath={quote(claude.python(True))};$s.Arguments={quote(f'-I {chr(34)}{PROGRAM / 'Buddy.pyw'}{chr(34)}')};"
              f"$s.WorkingDirectory={quote(PROGRAM)};$s.IconLocation={quote(PROGRAM / 'assets' / 'buddy.ico')};$s.Save()")
    out = win.powershell(script, 20, threading.Event())
    if not out.startswith("Exit code 0") or "Errors:" in out:
        raise Problem("Could not make the shortcut.")


def come_forward(root):
    root.deiconify()
    root.attributes("-topmost", True)
    root.lift()
    root.focus_force()


def approval_window():
    """Asks for Claude Desktop, in a window of its own. Prints ALLOW only for a clear yes."""
    try:
        v = json.loads(sys.stdin.buffer.read())
        title, detail = str(v["title"]), str(v["detail"])
    except (ValueError, KeyError, TypeError):
        return
    root = new_window("Buddy needs your answer", 640, 480)
    try:
        if Config.load().sounds:
            audio.play("ask")
    except Problem:
        pass

    def answer(yes):
        if yes:
            print("ALLOW", flush=True)
        root.destroy()

    card = Card(root, title, detail, answer, "Claude Desktop wants to use Buddy")
    card.pack(fill="both", expand=True)
    root.update()
    root.geometry(f"{root.winfo_width()}x{min(card.winfo_reqheight() + px(8), root.winfo_screenheight() - 100)}")
    root.bind("<Escape>", lambda e: card.finish(False))
    root.protocol("WM_DELETE_WINDOW", lambda: card.finish(False))
    come_forward(root)
    root.mainloop()


def main():
    # One Buddy at a time: opening it again brings the first one forward.
    win.fn(win.kernel32, "CreateMutexW", win.HANDLE, win.c_void_p, win.c_int, win.c_wchar_p)(None, 0, "Local\\BuddyWindow")
    if ctypes.get_last_error() == 183:
        h = win.fn(win.user32, "FindWindowW", win.HANDLE, win.c_wchar_p, win.c_wchar_p)("TkTopLevel", "Buddy")
        if h:
            desktop._show(h, 9)
            desktop._set_foreground(h)
            return
    win.shell32.SetCurrentProcessExplicitAppUserModelID(win.c_wchar_p("Buddy.Assistant"))
    root = new_window("Buddy", *WINDOW)
    Buddy(root)
    root.mainloop()
