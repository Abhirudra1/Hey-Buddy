"""Seeing and using other apps: reads the window in front, then clicks and types
like a person would. `policy.control` decides what is allowed."""

import ctypes, os, re, time
from ctypes import POINTER, Structure, Union, byref, c_int, c_long, c_short, c_uint, c_ulonglong, c_ushort, c_void_p, sizeof

from . import policy, win
from .policy import Target
from .win import Com, GUID, HANDLE, LONG_PTR, Problem, SIZE_T, dwmapi, fn, gdi32, kernel32, ole32, user32


class RECT(Structure):
    _fields_ = [(n, c_long) for n in ("left", "top", "right", "bottom")]


class POINT(Structure):
    _fields_ = [("x", c_long), ("y", c_long)]


class VARIANT(Structure):
    _fields_ = [("kind", c_ushort), ("pad", c_ushort * 3), ("value", c_ulonglong)] + ([("more", c_void_p)] if win.WIDE else [])


class _Key(Structure):
    _fields_ = [("vk", c_ushort), ("scan", c_ushort), ("flags", c_uint), ("time", c_uint), ("extra", SIZE_T)]


class _Mouse(Structure):
    _fields_ = [("dx", c_long), ("dy", c_long), ("data", c_uint), ("flags", c_uint), ("time", c_uint), ("extra", SIZE_T)]


class _Either(Union):
    _fields_ = [("mouse", _Mouse), ("key", _Key)]


class INPUT(Structure):
    _fields_ = [("kind", c_uint), ("u", _Either)]


W = HANDLE
_foreground = fn(user32, "GetForegroundWindow", W)
_set_foreground = fn(user32, "SetForegroundWindow", c_int, W)
_pid = fn(user32, "GetWindowThreadProcessId", c_uint, W, POINTER(c_uint))
_text_out = fn(gdi32, "TextOutW", c_int, W, c_int, c_int, ctypes.c_wchar_p, c_int)
_title = fn(user32, "GetWindowTextW", c_int, W, ctypes.c_wchar_p, c_int)
_class = fn(user32, "GetClassNameW", c_int, W, ctypes.c_wchar_p, c_int)
_visible = fn(user32, "IsWindowVisible", c_int, W)
_iconic = fn(user32, "IsIconic", c_int, W)
_show = fn(user32, "ShowWindow", c_int, W, c_int)
_style = fn(user32, "GetWindowLongW", c_long, W, c_int)
_rect = fn(user32, "GetWindowRect", c_int, W, POINTER(RECT))
_dwm = fn(dwmapi, "DwmGetWindowAttribute", c_long, W, c_uint, c_void_p, c_uint)
_at_point = fn(user32, "WindowFromPoint", W, POINT)
_ancestor = fn(user32, "GetAncestor", W, W, c_uint)
_send = fn(user32, "SendInput", c_uint, c_uint, c_void_p, c_int)
_key_state = fn(user32, "GetAsyncKeyState", c_short, c_int)
_cursor = fn(user32, "GetCursorPos", c_int, POINTER(POINT))
_move = fn(user32, "SetCursorPos", c_int, c_int, c_int)
_open_process = fn(kernel32, "OpenProcess", HANDLE, c_uint, c_int, c_uint)
_image_name = fn(kernel32, "QueryFullProcessImageNameW", c_int, HANDLE, c_uint, ctypes.c_wchar_p, POINTER(c_uint))
_close = fn(kernel32, "CloseHandle", c_int, HANDLE)

KINDS = {50000: "button", 50031: "button", 50004: "field", 50005: "link", 50002: "checkbox", 50013: "option", 50003: "dropdown",
         50007: "item", 50029: "item", 50024: "item", 50011: "menu item", 50019: "tab", 50015: "slider", 50030: "document",
         50020: "text", 50006: "image"}
_ui = None
_items = []
_marks = []  # (number, x, y) for the same controls, drawn on the picture
_area = None  # the window and its place at the last look, for clicks by position


def ui():
    global _ui
    win.com_ready()
    if _ui is None:
        _ui = Com.create("ff48dba4-60ef-4201-aa87-54103eef594e", "30cbe57d-d9d0-452a-ab13-7ac5ac4825ee")
    return _ui


# ── windows ──

def app_of_pid(pid):
    """The program's name in lower case without ".exe". Empty if unknown."""
    p = _open_process(0x1000, 0, pid)
    if not p:
        return ""
    buf, n = ctypes.create_unicode_buffer(1024), c_uint(1024)
    ok = _image_name(p, 0, buf, byref(n))
    _close(p)
    return os.path.basename(buf.value).lower().removesuffix(".exe") if ok else ""


def _text(f, h):
    b = ctypes.create_unicode_buffer(300)
    f(h, b, 300)
    return b.value


def title_of(h):
    return _text(_title, h)


def class_of(h):
    return _text(_class, h)


def app_of(h):
    pid = c_uint()
    _pid(h, byref(pid))
    app = app_of_pid(pid.value)
    # Buddy runs inside Python, so tell its own windows apart from other scripts.
    return "buddy" if app in ("python", "pythonw") and title_of(h).startswith("Buddy") else app


def rect_of(h):
    r = RECT()
    if _dwm(h, 9, byref(r), sizeof(r)) < 0:
        _rect(h, byref(r))
    return r


def open_windows():
    """Ordinary open windows, front to back."""
    found = []

    def add(h, _):
        hidden = c_uint()
        _dwm(h, 14, byref(hidden), 4)
        if _visible(h) and not hidden.value and not _style(h, -20) & 0x80 and title_of(h) and class_of(h) != "Progman":
            found.append(h)
        return 1

    kind = ctypes.WINFUNCTYPE(c_int, W, LONG_PTR)
    fn(user32, "EnumWindows", c_int, kind, LONG_PTR)(kind(add), 0)
    return found


def front():
    """The window the owner is working in, looking past Buddy's own window."""
    f = _foreground()
    if f and app_of(f) != "buddy" and class_of(f) not in ("Progman", "WorkerW", "Shell_TrayWnd"):
        return f
    for h in open_windows():
        if app_of(h) != "buddy" and not _iconic(h):
            return h
    raise Problem("No app window is open.")


def bring(h):
    if _foreground() == h:
        return
    if _iconic(h):
        _show(h, 9)
    for _ in range(4):
        # Windows only lets the program that last had input change the front window.
        # An unassigned key gives us that without typing anything.
        send(key(0xE8), key(0xE8, up=True))
        _set_foreground(h)
        time.sleep(0.12)
        if _foreground() == h:
            return
    raise Problem("Could not bring that window to the front.")


def window_list():
    return "\n".join(f"- {title_of(h)} ({a})" for h in open_windows() if (a := app_of(h)) != "buddy")


def find_window(title):
    """An open window by its title or app. The one in front if no title is given."""
    if not title.strip():
        return front()
    want, all_ = title.strip().lower(), [h for h in open_windows() if app_of(h) != "buddy"]
    h = next((h for h in all_ if want in title_of(h).lower()), None) or next((h for h in all_ if want in app_of(h)), None)
    if not h:
        raise Problem(f"No open window matches '{title}'. Open windows:\n{window_list()}")
    return h


WINDOW_ACTIONS = ("minimize", "maximize", "restore", "close", "left_half", "right_half", "next_screen", "full_screen", "show_desktop")


class _Monitor(Structure):
    _fields_ = [("size", c_uint), ("all", RECT), ("work", RECT), ("flags", c_uint)]


def _screens():
    """The usable area of each screen, left to right."""
    found = []
    kind = ctypes.WINFUNCTYPE(c_int, W, W, c_void_p, LONG_PTR)

    def add(m, *_):
        i = _Monitor(sizeof(_Monitor))
        fn(user32, "GetMonitorInfoW", c_int, W, POINTER(_Monitor))(m, byref(i))
        found.append(i.work)
        return 1
    fn(user32, "EnumDisplayMonitors", c_int, W, c_void_p, kind, LONG_PTR)(None, None, kind(add), 0)
    return sorted(found, key=lambda r: (r.left, r.top))


def _place(h, x, y, w, height):
    """Put the visible edges of a window here. Windows adds an invisible border."""
    outer, seen = RECT(), rect_of(h)
    _rect(h, byref(outer))
    fn(user32, "SetWindowPos", c_int, W, W, *[c_int] * 4, c_uint)(
        h, None, x - (seen.left - outer.left), y - (seen.top - outer.top),
        w + (seen.left - outer.left) + (outer.right - seen.right), height + (seen.top - outer.top) + (outer.bottom - seen.bottom), 0x14)


def arrange(h, action):
    """Do one of WINDOW_ACTIONS to a window, and report how it ended up."""
    if action == "show_desktop":
        for w in open_windows():
            if app_of(w) != "buddy":
                _show(w, 6)
        return "All windows are minimized."
    name, shown = title_of(h), fn(user32, "IsZoomed", c_int, W)
    if action == "close":
        fn(user32, "PostMessageW", c_int, W, c_uint, c_void_p, c_void_p)(h, 0x10, None, None)
        for _ in range(20):
            time.sleep(0.1)
            if not _visible(h):
                return f"Closed '{name}'."
        return f"'{name}' is still open. It may be asking whether to save. Use see_screen."
    if action == "full_screen":
        bring(h)
        _press(0x7A)
        return f"Pressed F11 in '{name}'. Most browsers and players turn full screen on or off with it."
    if action in ("minimize", "maximize", "restore"):
        _show(h, {"minimize": 6, "maximize": 3, "restore": 9}[action])
    else:
        big, screens, r = shown(h), _screens(), rect_of(h)
        if _iconic(h) or big:
            _show(h, 9)
            time.sleep(0.2)
            r = rect_of(h)
        x, y = (r.left + r.right) // 2, (r.top + r.bottom) // 2
        at = next((i for i, s in enumerate(screens) if s.left <= x < s.right and s.top <= y < s.bottom), 0)
        if action == "next_screen":
            if len(screens) < 2:
                raise Problem("There is only one screen.")
            a, b = screens[at], screens[(at + 1) % len(screens)]
            w, high = min(r.right - r.left, b.right - b.left), min(r.bottom - r.top, b.bottom - b.top)
            _place(h, b.left + max(0, min(r.left - a.left, b.right - b.left - w)), b.top + max(0, min(r.top - a.top, b.bottom - b.top - high)), w, high)
            if big:
                _show(h, 3)
        else:
            s = screens[at]
            half = (s.right - s.left) // 2
            _place(h, s.left + (half if action == "right_half" else 0), s.top, half, s.bottom - s.top)
    time.sleep(0.3)
    ok = {"minimize": _iconic(h), "maximize": shown(h), "restore": not _iconic(h) and not shown(h)}.get(action, True)
    if not ok:
        raise Problem(f"'{name}' did not change. It may be running as administrator.")
    if action != "minimize":
        bring(h)
    return f"Done: {action.replace('_', ' ')} '{name}'."


def place_of(number=None, x=None, y=None):
    """Where on the screen a control or a position in the last picture is, for pointing at it."""
    if number is not None:
        if not _area or not 1 <= number <= len(_items):
            raise Problem("No such number. Use see_screen again.")
        try:
            r = _items[number - 1].get(43, RECT)
        except Problem:
            raise Problem("That control is gone. Use see_screen again.")
        return r.left, r.top, r.right, r.bottom
    if not _area:
        raise Problem("Use see_screen first.")
    if x is None or y is None or not (0 <= x <= 1000 and 0 <= y <= 1000):
        raise Problem("Give a number, or x and y between 0 and 1000.")
    r = _area[1]
    cx, cy = r.left + int((r.right - r.left) * x / 1000), r.top + int((r.bottom - r.top) * y / 1000)
    return cx - 30, cy - 30, cx + 30, cy + 30


def save_picture(folder):
    """A picture of the whole main screen, saved on this computer only."""
    path = folder / time.strftime("Screenshot %Y-%m-%d %H.%M.%S.jpg")
    size = lambda n: user32.GetSystemMetrics(n)
    data = picture(RECT(0, 0, size(0), size(1)), 4000)
    if not data:
        raise Problem("The picture could not be taken.")
    path.write_bytes(data)
    return f"Saved {path}."


def focus_window(title):
    if not title.strip():
        raise Problem("Which window?")
    h = find_window(title)
    bring(h)
    return f"'{title_of(h)}' is now in front."


# ── looking ──

def look():
    """The window in front: its controls as a numbered list, and a picture of it."""
    h = front()
    app = app_of(h)
    policy.may_look(app)
    bring(h)
    r = rect_of(h)
    try:
        seen = controls(h, r)
    except Problem:
        # Some apps don't describe themselves; the picture still works.
        seen = "This app does not list its controls. Use the picture, with x and y."
    return f"Window in front: {title_of(h)} ({app})\n{seen}\n\nOther open windows:\n{window_list()}", picture(r, 1536, _marks)


def self_test():
    """Can Buddy read the controls of the window in front? Changes nothing."""
    h = front()
    policy.may_look(app_of(h))
    controls(h, rect_of(h))
    n = len(_items)
    _items.clear()
    if not n:
        raise Problem(f"No controls found in '{title_of(h)}'.")
    return f"Found {n} controls in '{title_of(h)}'"


def _yes(e, prop, cached=False):
    """Is this yes-or-no property of a control true?"""
    try:
        v = e.get(12 if cached else 10, VARIANT, (c_int,), prop)
        return v.kind == 11 and bool(v.value & 0xFFFF)
    except Problem:
        return False


def _kind(e, code, cached=False):
    """The kind of control. Many web pages build text boxes out of plain areas."""
    kind = KINDS.get(code, "area")
    if kind in ("area", "document", "text", "dropdown") and (kind != "dropdown" or _yes(e, 30040, cached)) and _yes(e, 30009, cached) and _yes(e, 30043, cached) and not _yes(e, 30046, cached):
        return "field"  # it takes the keyboard, holds a value, and the value can be changed
    if kind == "area" and _yes(e, 30009, cached):
        try:
            if "multiline=true" in e.text(78 if cached else 46):
                return "field"  # an editable part of a web page that has no name or value
        except Problem:
            pass
    return kind


def _find_all(h, r):
    cache = ui().obj(20)
    # name, kind, password, place, enabled, focus, can focus, has value, read-only, ticked, chosen, web details
    for prop in (30005, 30003, 30019, 30001, 30010, 30008, 30009, 30043, 30046, 30086, 30079, 30102, 30040):
        cache.call(3, (c_int,), prop)
    on_screen = ui().obj(23, (c_int, VARIANT), 30022, VARIANT(kind=11))  # IsOffscreen is false
    found = ui().obj(6, (W,), h).obj(8, (c_int, c_void_p, c_void_p), 4, on_screen.ptr, cache.ptr)
    rows, page = [], None
    for i in range(min(found.get(3), 4000)):
        try:
            e = found.obj(4, (c_int,), i)
            code, b = e.get(53), e.get(75, RECT)
            kind, name = _kind(e, code, True), " ".join(e.text(55).split())[:140]
        except Problem:
            continue
        if b.right <= b.left or b.bottom <= b.top or b.right <= r.left or b.left >= r.right or b.bottom <= r.top or b.top >= r.bottom:
            continue
        if code == 50030 and (page is None or _size(b) > _size(page)):
            page = b
        rows.append((e, kind, name, b))
    return rows, page


def _size(b):
    return (b.right - b.left) * (b.bottom - b.top)


def _within(b, page):
    x, y = (b.left + b.right) // 2, (b.top + b.bottom) // 2
    return page is not None and page.left <= x < page.right and page.top - 2 <= y < page.bottom


def controls(h, r):
    """Number the controls of a window, and remember them for `by_id`."""
    global _area
    _items.clear()
    _marks.clear()
    _area = (h, r)
    # A browser describes its page only once someone asks, and only when it has loaded.
    # Until then it lists nothing but its own buttons, so wait for the page.
    web = app_of(h) in policy.BROWSERS or class_of(h) == "Chrome_WidgetWin_1"
    end = time.monotonic() + 4
    while True:
        rows, page = _find_all(h, r)
        if not web or time.monotonic() > end or sum(k not in ("area", "document") and _within(b, page) for _, k, _, b in rows) > 1:
            break
        time.sleep(0.3)

    names, texts = {}, [(b, n) for _, k, n, b in rows if k == "text" and n]
    for _, k, n, _ in rows:
        names[k, n] = names.get((k, n), 0) + 1

    def near(b, name):
        """The words beside or above a control, for telling twins apart."""
        beside = [(b.left - t.right, n) for t, n in texts if n != name and t.right <= b.left + 4 and t.top < (b.top + b.bottom) / 2 < t.bottom and b.left - t.right < 500]
        above = [(b.top - t.bottom, n) for t, n in texts if n != name and t.bottom <= b.top + 4 and t.left < b.right and t.right > b.left and b.top - t.bottom < 80]
        best = min(beside, default=None) or min(above, default=None)
        return f' (near "{best[1][:50]}")' if best else ""

    out = {True: [], False: []}
    # Everything listed here is paid for again with each later message, so nothing is said twice.
    named = {n for _, k, n, _ in rows if k not in ("text", "image", "document", "area")}
    # The page first: that is nearly always what is wanted.
    for inside in (True, False):
        said, last = 0, ""
        for e, kind, name, b in rows:
            if (page is None or _within(b, page)) != inside:
                continue
            if kind == "area" or (not name and kind not in ("field", "button", "dropdown", "checkbox")):
                continue
            if kind in ("text", "image", "document"):
                if kind == "text" and said < 6000 and name != last and name not in named:
                    out[inside].append(name[:300])
                    said += len(out[inside][-1])
                    last = name
                continue
            if len(_items) >= (250 if inside or page is None else 290) or not inside and len(out[False]) >= 40:
                continue
            _items.append(e)
            _marks.append((len(_items), max(b.left, r.left) - r.left, max(b.top, r.top) - r.top))
            extra = near(b, name) if not name or names[kind, name] > 1 else ""
            if e.get(67):
                extra += " (password, off limits)"
            elif kind in ("field", "dropdown") and (v := value_of(e)[:80]):
                extra += f' = "{v}"'
            if kind == "checkbox":
                extra += " (ticked)" if _number(e, 30086) == 1 else " (not ticked)"
            if kind in ("tab", "option", "item") and _yes(e, 30079, True):
                extra += " (selected)"
            if kind == "field" and e.get(58):
                extra += " (the cursor is here)"
            off = "" if e.get(60) else " (disabled)"
            out[inside].append(f'[{len(_items)}] {kind} "{name}"{extra}{off}')
            last = name
    if page is None:
        return "\n".join(out[True])
    note = "" if out[True] else "\nNothing here yet. It may still be loading: look again, or use the picture with x and y."
    return "\n".join(["In the page:" + note, *out[True], "", "Around the page (the app's own buttons):", *out[False]])


def _number(e, prop):
    try:
        v = e.get(12, VARIANT, (c_int,), prop)
        return v.value & 0xFFFFFFFF if v.kind == 3 else None
    except Problem:
        return None


def value_of(e):
    try:
        return _pattern(e, 10002, "a94cd8b1-0844-4cd6-9d2d-640537ab39e9").text(4)
    except Problem:
        pass
    try:  # editable parts of web pages only have text
        return "\n".join(_all_text(e)) if _kind(e, e.get(21)) == "field" else ""
    except Problem:
        return ""


def picture(r, widest=1280, marks=()):
    """A JPEG of one window's area, at most this many pixels wide, with small numbers
    drawn at `marks`. None if it fails."""
    w, h = r.right - r.left, r.bottom - r.top
    if w < 20 or h < 20:
        return None
    k = min(widest / max(w, h), 1)
    sw, sh = int(w * k), int(h * k)
    get_dc, free_dc = fn(user32, "GetDC", W, W), fn(user32, "ReleaseDC", c_int, W, W)
    make_dc, end_dc = fn(gdi32, "CreateCompatibleDC", W, W), fn(gdi32, "DeleteDC", c_int, W)
    make_bmp, delete = fn(gdi32, "CreateCompatibleBitmap", W, W, c_int, c_int), fn(gdi32, "DeleteObject", c_int, W)
    select = fn(gdi32, "SelectObject", W, W, W)
    screen = get_dc(None)
    mem, bmp = make_dc(screen), make_bmp(screen, sw, sh)
    old = select(mem, bmp)
    fn(gdi32, "SetStretchBltMode", c_int, W, c_int)(mem, 4)
    ok = fn(gdi32, "StretchBlt", c_int, W, *[c_int] * 4, W, *[c_int] * 4, c_uint)(mem, 0, 0, sw, sh, screen, r.left, r.top, w, h, 0xCC0020)
    if ok and marks:
        font = fn(gdi32, "CreateFontW", W, *[c_int] * 5, *[c_uint] * 8, ctypes.c_wchar_p)(-13, 0, 0, 0, 700, 0, 0, 0, 0, 0, 0, 0, 0, "Segoe UI")
        before = select(mem, font)
        fn(gdi32, "SetBkColor", c_uint, W, c_uint)(mem, 0x66F0FF)
        fn(gdi32, "SetTextColor", c_uint, W, c_uint)(mem, 0)
        for n, x, y in marks:
            _text_out(mem, max(0, int(x * k) - 6), max(0, int(y * k) - 7), str(n), len(str(n)))
        select(mem, before)
        delete(font)
    select(mem, old)
    data = _jpeg(bmp) if ok else None
    delete(bmp)
    end_dc(mem)
    free_dc(None, screen)
    return data


_gdiplus = None


def _jpeg(bmp):
    global _gdiplus
    if _gdiplus is None:
        class Start(Structure):
            _fields_ = [("version", c_uint), ("cb", c_void_p), ("a", c_int), ("b", c_int)]
        _gdiplus, token = win.dll("gdiplus"), SIZE_T()
        fn(_gdiplus, "GdiplusStartup", c_int, POINTER(SIZE_T), POINTER(Start), c_void_p)(byref(token), byref(Start(1)), None)
    image, stream = c_void_p(), c_void_p()
    if fn(_gdiplus, "GdipCreateBitmapFromHBITMAP", c_int, W, W, POINTER(c_void_p))(bmp, None, byref(image)):
        return None
    fn(ole32, "CreateStreamOnHGlobal", c_long, c_void_p, c_int, POINTER(c_void_p))(None, 1, byref(stream))
    out, encoder = Com(stream.value), GUID("557cf401-1a04-11d3-9a73-0000f81ef32e")
    bad = fn(_gdiplus, "GdipSaveImageToStream", c_int, c_void_p, c_void_p, POINTER(GUID), c_void_p)(image, out.ptr, byref(encoder), None)
    fn(_gdiplus, "GdipDisposeImage", c_int, c_void_p)(image)
    if bad:
        return None
    size = out.get(5, c_ulonglong, (ctypes.c_longlong, c_uint), 0, 2)
    out.get(5, c_ulonglong, (ctypes.c_longlong, c_uint), 0, 0)
    buf = ctypes.create_string_buffer(size)
    out.get(3, c_uint, (c_void_p, c_uint), buf, size)
    return buf.raw


# ── finding what to act on ──

def _describe(e, top, at=(0, 0)):
    inner, outer = app_of_pid(e.get(20)), app_of(top)
    # Store apps are drawn inside a shared frame, so the inner program is the real one.
    app = inner if outer == "applicationframehost" and inner else outer
    try:
        password = bool(e.get(35))
    except Problem:
        password = True  # cannot tell, so treat it as one
    return Target(app, inner, title_of(top), e.text(23).strip(), _kind(e, e.get(21)), "" if password else value_of(e),
                  password, class_of(top) == "#32770", top, at, e)


def by_id(number):
    """The control with this number in the last look."""
    if not _area or not 1 <= number <= len(_items):
        raise Problem("No such number. Use see_screen again.")
    win.com_ready()
    e = _items[number - 1]
    return _describe(e, _area[0], _middle(e))


def _middle(e):
    try:
        r = e.get(43, RECT)
    except Problem:
        raise Problem("That control is gone. Use see_screen again.")
    if r.right <= r.left or r.bottom <= r.top:
        raise Problem("That control is no longer visible. Use see_screen again.")
    return (r.left + r.right) // 2, (r.top + r.bottom) // 2


def _same(a, b):
    try:
        return bool(ui().get(3, c_int, (c_void_p, c_void_p), a.ptr, b.ptr))
    except Problem:
        return False


def _holds(outer, inner, levels=14):
    """Is `inner` the same control as `outer`, or a part of it?"""
    walker = ui().obj(16)
    for _ in range(levels):
        if _same(outer, inner):
            return True
        try:
            inner = walker.obj(3, (c_void_p,), inner.ptr)
        except Problem:
            return False
    return False


def _hit(p):
    """What is at this point. Browsers answer at once from a slightly old guess, and
    correct it a moment later, so ask, wait, and ask again."""
    ui().obj(7, (POINT,), p)
    time.sleep(0.06)
    return ui().obj(7, (POINT,), p)


def _aim(t):
    """A point where a click really lands on this control. Links can wrap over two
    lines, pages move, and banners cover things, so check instead of trusting the middle."""
    middle, r = _middle(t.e), t.e.get(43, RECT)
    points = [middle]
    try:
        p, got = POINT(), c_int()
        t.e.call(84, (POINTER(POINT), POINTER(c_int)), byref(p), byref(got))
        if got.value:
            points.append((p.x, p.y))
    except Problem:
        pass
    w, h = r.right - r.left, r.bottom - r.top
    dx, dy = min(w // 4, 40), min(h // 4, 10)
    points += [(r.left + dx, r.bottom - dy - 1), (r.right - dx - 1, r.top + dy), (r.left + dx, r.top + dy), (r.right - dx - 1, r.bottom - dy - 1)]
    loose, cover = None, ""
    for x, y in points:
        p = POINT(x, y)
        if _top_at(p) != t.top:
            continue
        try:
            hit = _hit(p)
        except Problem:
            continue
        if _holds(t.e, hit):
            return p
        if loose is None and _holds(hit, t.e):
            loose = p  # some apps only say which larger area was hit
        elif not cover:
            try:
                cover = hit.text(23).strip()[:60]
            except Problem:
                pass
    if loose and not cover:
        return loose
    raise Problem(f"Something else{f' ({chr(34)}{cover}{chr(34)})' if cover else ''} is on top of that, so I did not click. Close it or scroll, then use see_screen again.")


def by_position(x, y):
    """Whatever is at a position in the last picture, from 0 to 1000 in each direction."""
    if not _area:
        raise Problem("Use see_screen first.")
    if not (0 <= x <= 1000 and 0 <= y <= 1000):
        raise Problem("x and y must be between 0 and 1000.")
    r = _area[1]
    p = POINT(r.left + int((r.right - r.left) * x / 1000), r.top + int((r.bottom - r.top) * y / 1000))
    return _describe(ui().obj(7, (POINT,), p), _top_at(p), (p.x, p.y))


def _top_at(p):
    return _ancestor(_at_point(p), 2) or 0


def focused():
    """Where typing would go right now, in the owner's window."""
    bring(front())
    return _describe(ui().obj(8), _foreground())


# ── acting ──

def _same_focus(t):
    """Return to the window that was checked, and make sure nothing changed since."""
    bring(t.top)
    e = ui().obj(8)
    now = _describe(e, _foreground())
    # Web boxes often change their name while in use, so the same control is enough.
    same = (now.top, now.app, now.inner) == (t.top, t.app, t.inner) and t.e is not None and _same(e, t.e)
    if now.password or not (same or (now.top, now.app, now.inner, now.name, now.kind) == (t.top, t.app, t.inner, t.name, t.kind)):
        raise Problem("The screen changed before I could do that, so I did nothing. Use see_screen again.")


step_aside = lambda: None  # set by the window, to move the floating Buddy out of the way


def _clear(t):
    """Bring the checked window forward, and move Buddy's own face out of the way."""
    bring(t.top)
    top = _top_at(POINT(*t.at))
    if top != t.top and app_of(top) == "buddy":
        step_aside()
        time.sleep(0.25)


def _uncovered(t):
    _clear(t)
    p = POINT(*t.at)
    top = _top_at(p)
    if top != t.top:
        raise Problem("Buddy's own window is in the way there." if app_of(top) == "buddy"
                      else "Another window is covering that. Use see_screen again.")
    return p


def settle(h, longest=2.0):
    """Wait until the window stops changing, so the next look is not half loaded."""
    r, last, end = rect_of(h), None, time.monotonic() + longest
    time.sleep(0.3)
    while time.monotonic() < end:
        now = picture(r, 240)
        if now == last:
            return
        last = now
        time.sleep(0.15)


def click(t, double=False, right=False, exact=False):
    if exact:  # chosen by number, so make sure the click lands on that control
        t.at = _middle(t.e)
        _clear(t)
        p = _aim(t)
    else:
        p = _uncovered(t)
        now = _describe(ui().obj(7, (POINT,), p), t.top)
        # The page may have moved while the owner was deciding.
        if (now.kind, now.name) != (t.kind, t.name) and not policy.control("click", now):
            raise Problem("Something else is there now, so I did not click. Use see_screen again.")
    _glide(p)
    down, up = (0x8, 0x10) if right else (0x2, 0x4)
    for _ in range(2 if double else 1):
        send(mouse(down), mouse(up))
        time.sleep(0.06)
    settle(t.top)


pointer_speed = "Normal"  # or "Slow" or "Fast", from Settings


def _glide(to):
    """Move the pointer visibly, so the owner can follow and stop it in time."""
    a, now = POINT(), POINT()
    _cursor(byref(a))
    steps = {"Slow": 45, "Fast": 5}.get(pointer_speed, 14)
    for i in range(1, steps + 1):
        k = i / steps
        k = k * k * (3 - 2 * k)
        x, y = int(a.x + (to.x - a.x) * k), int(a.y + (to.y - a.y) * k)
        _move(x, y)
        time.sleep(0.014)
        _cursor(byref(now))
        if abs(now.x - x) + abs(now.y - y) > 12:
            raise Problem("The owner moved the mouse themselves, so I stopped to let them. Ask before you carry on.")
    _move(to.x, to.y)


def scroll(t, down, steps):
    _glide(_uncovered(t))
    for _ in range(steps):
        send(mouse(0x800, -120 if down else 120))
        time.sleep(0.04)
    settle(t.top, 1.2)


def scroll_to(words):
    """Bring the first control or text containing these words into view, wherever it is in the page."""
    h = front()
    policy.may_look(app_of(h))
    bring(h)
    text = ctypes.create_unicode_buffer(words)
    alloc, free = fn(win.dll("oleaut32"), "SysAllocString", c_void_p, c_void_p), fn(win.dll("oleaut32"), "SysFreeString", None, c_void_p)
    b = alloc(ctypes.addressof(text))
    try:
        has = ui().obj(24, (c_int, VARIANT, c_int), 30005, VARIANT(kind=8, value=b), 3)  # any case, any part of the name
        found = ui().obj(6, (W,), h).obj(6, (c_int, c_void_p), 4, has.ptr)
    finally:
        free(b)
    for i in range(min(found.get(3), 40)):
        try:
            e = found.obj(4, (c_int,), i)
            if e.get(21) == 50030 or e.get(21) == 50032:
                continue  # the page or the window itself
            _pattern(e, 10017, "b488300f-d015-4f19-9c29-bb595e3645ef").call(3)
        except Problem:
            continue
        settle(h, 1.2)
        try:  # away from the edges, where fixed bars often cover things
            a, (x, y) = rect_of(h), _middle(e)
            part = (y - a.top) / max(1, a.bottom - a.top)
            if part > 0.75 or part < 0.25:
                p = POINT((a.left + a.right) // 2, (a.top + a.bottom) // 2)
                _glide(_uncovered(_describe(e, h, (p.x, p.y))))
                for _ in range(3):
                    send(mouse(0x800, -120 if part > 0.75 else 120))
                    time.sleep(0.04)
                settle(h, 1.2)
        except Problem:
            pass
        return f"Moved to: {e.text(23).strip()[:120]}"
    raise Problem(f"Could not find '{words[:60]}' in this window. Try other words, or scroll.")


def _pattern(e, number, iid):
    p = c_void_p()
    e.call(14, (c_int, POINTER(GUID), POINTER(c_void_p)), number, byref(GUID(iid)), byref(p))
    if not p.value:
        raise Problem("This control cannot do that.")
    return Com(p.value)


# ── reading a whole page ──

READ_LIMIT = 40_000


def _document(h):
    """The biggest part of the window that can give all of its text."""
    has_text = ui().obj(23, (c_int, VARIANT), 30040, VARIANT(kind=11, value=0xFFFF))
    found, best = ui().obj(6, (W,), h).obj(6, (c_int, c_void_p), 4, has_text.ptr), None
    for i in range(min(found.get(3), 400)):
        try:
            e = found.obj(4, (c_int,), i)
            size = _size(e.get(43, RECT)) * (4 if e.get(21) == 50030 else 1)
            if not e.get(35) and (best is None or size > best[0]):
                best = (size, e)
        except Problem:
            continue
    return best and best[1]


def _all_text(e):
    whole = _pattern(e, 10014, "32eba289-3583-42c9-9c59-3b6d9a1e9b6a").obj(7)
    p = whole.get(12, c_void_p, (c_int,), 400_000)
    if not p:
        return []
    text = ctypes.wstring_at(p, win._SysStringLen(p))
    win._SysFreeString(p)
    return [line for part in text.replace("\ufffc", "\n").splitlines() if (line := " ".join(part.split()))]


def _add_new(lines, more):
    """Join what is on the screen now to what was read before, without repeating it."""
    if lines == more[:len(lines)]:
        return more
    for n in range(min(len(lines), len(more)), 0, -1):
        if lines[-n:] == more[:n]:
            return lines + more[n:]
    seen = set(lines)
    return lines + [x for x in more if x not in seen]


def read_page(screens, cancel):
    """All the text of the page or document in front, not only the part on the screen.
    Scrolls down for parts that load late, then goes back to where it was."""
    h = front()
    policy.may_look(app_of(h))
    bring(h)
    controls(h, rect_of(h))  # wakes the browser and waits for the page
    e = _document(h)
    if not e:
        raise Problem("This app does not give its text. Use see_screen and scroll, and read the picture.")
    lines, place, before = _all_text(e), None, 0.0
    try:
        place = _pattern(e, 10004, "88f4d42a-e881-459d-a77c-73bbbb7e02dc")
        before = place.get(6, ctypes.c_double)
        if not place.get(8):  # everything is already on the screen
            place, screens = None, 0 if app_of(h) in policy.BROWSERS and len(lines) > 60 else screens
    except Problem:
        place = None
    quiet = 0
    for _ in range(screens):
        if cancel.is_set():
            raise Problem("Stopped by the owner.")
        if place:
            place.call(4, (ctypes.c_double, ctypes.c_double), -1.0, 100.0)
        else:
            r = e.get(43, RECT)
            at = ((r.left + r.right) // 2, (r.top + r.bottom) // 2)
            _glide(_uncovered(_describe(e, h, at)))
            for _ in range(5):
                send(mouse(0x800, -120))
                time.sleep(0.03)
        settle(h, 1.5)
        more = _add_new(lines, _all_text(e))
        quiet = quiet + 1 if len(more) == len(lines) else 0
        lines = more
        if quiet or sum(map(len, lines)) > READ_LIMIT:
            break
    if place and screens:
        place.call(4, (ctypes.c_double, ctypes.c_double), -1.0, before)
    text = "\n".join(lines)
    return f"All the text of '{title_of(h)}':\n{text[:READ_LIMIT]}" + ("\n[cut short: the page is longer]" if len(text) > READ_LIMIT else "")


# ── typing ──

def _plain(s):
    return " ".join(s.replace("\u200b", "").replace("\ufeff", "").split())


def can_type_in(t):
    """Only a box takes typing. Anything else would be a click in disguise."""
    return t.kind in ("field", "document", "dropdown")


def type_into(t, text, cancel, add=False):
    """Click one box, make sure the cursor really is in it, type, and check the result."""
    click(t, exact=True)
    end = time.monotonic() + 1.2
    helped = False
    while True:
        e = ui().obj(8)
        if _holds(t.e, e) or _holds(e, t.e, 4) and _kind(e, e.get(21)) == "field":
            break
        if time.monotonic() > end:
            raise Problem("The cursor did not go into that box, so I typed nothing. Use see_screen again, and try clicking the box first.")
        if not helped:
            helped = True
            try:
                t.e.call(3)  # ask the box itself to take the cursor
            except Problem:
                pass
        time.sleep(0.12)
    f = _describe(e, _foreground())
    policy.control("type", f, text)  # refuses password boxes and card numbers
    note = ""
    if f.value and not add and t.kind == "field":
        if len(f.value) <= 300:
            _press(0x41, 0x11)  # select what is there, so the new text replaces it
            time.sleep(0.08)
        else:
            note = " The box already held a lot of text, so this was added to it."
    if note or add:
        _press(0x23, 0x11)  # Ctrl+End
    type_text(f, text, cancel)
    if t.kind == "dropdown":
        if _is_open(t.e):
            _press(0x0D)  # choose it. The list is open, so this cannot submit the form
            time.sleep(0.25)
        now = value_of(t.e)
        return f'"{now}" is chosen now.' if _plain(now).lower().startswith(_plain(text).lower()) else f'NOT right yet: "{now}" is chosen. Click the list and pick the choice.'
    return _check_typed(text) + note


def _is_open(e):
    try:
        return _pattern(e, 10005, "619be086-1f4e-4ee4-bafa-210128738730").get(5) == 1
    except Problem:
        return False


def _check_typed(text):
    """What is in the box now, so the AI notices when it went wrong."""
    time.sleep(0.2)
    f = _describe(ui().obj(8), _foreground())
    if f.password or not f.value:
        return "Typed. Check with see_screen that it is there."
    now, want = _plain(f.value), _plain(text)
    if want.lower() == now.lower():
        return f'Typed. The box "{f.name[:60]}" now holds exactly that.'
    if want.lower() in now.lower():
        return f'Typed. The box "{f.name[:60]}" now holds: {now[:300]}'
    return f'NOT right yet: the box "{f.name[:60]}" now holds: {now[:300]}'


def type_text(t, text, cancel):
    if "\t" in text:
        raise Problem("Tabs cannot be typed. Use press_key.")
    _same_focus(t)
    text = text.replace("\r\n", "\n")
    for at in range(0, len(text), 16):
        if cancel.is_set():
            raise Problem("Stopped by the owner.")
        if _foreground() != t.top:
            raise Problem("Another window came to the front, so I stopped typing.")
        for piece in re.split("(\n)", text[at:at + 16]):
            if piece == "\n":
                _press(0x0D, 0x10)  # Shift+Enter makes a new line; plain Enter could send or submit
            elif piece:
                raw = piece.encode("utf-16-le", "replace")
                units = [int.from_bytes(raw[j:j + 2], "little") for j in range(0, len(raw), 2)]
                send(*(key(0, u, up=up) for u in units for up in (False, True)))
        time.sleep(0.03)


def type_here(t, text, cancel):
    type_text(t, text, cancel)
    return _check_typed(text)


KEYS = {"enter": 0x0D, "tab": 0x09, "esc": 0x1B, "backspace": 0x08, "delete": 0x2E, "space": 0x20, "up": 0x26, "down": 0x28,
        "left": 0x25, "right": 0x27, "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22}
_our_esc = 0.0


def press(t, k):
    global _our_esc
    _same_focus(t)
    vk = KEYS.get(k.key) or (0x6F + int(k.key[1:]) if len(k.key) > 1 else ord(k.key.upper()))
    if vk == 0x1B:
        _our_esc = time.monotonic()
    _press(vk, *(code for on, code in ((k.ctrl, 0x11), (k.alt, 0x12), (k.shift, 0x10)) if on))
    settle(t.top)


def owner_pressed_esc():
    """True while the owner holds Esc, which stops Buddy from anywhere."""
    return bool(_key_state(0x1B) & 0x8000) and time.monotonic() > _our_esc + 0.5


def _press(vk, *mods):
    send(*(key(m) for m in mods), key(vk), key(vk, up=True), *(key(m, up=True) for m in reversed(mods)))


def key(vk, unicode=0, up=False):
    flags = (4 if unicode else 0) | (2 if up else 0) | (1 if 0x21 <= vk <= 0x28 or vk == 0x2E else 0)
    return INPUT(1, _Either(key=_Key(vk, unicode, flags, 0, 0)))


def mouse(flags, data=0):
    return INPUT(0, _Either(mouse=_Mouse(0, 0, data & 0xFFFFFFFF, flags, 0, 0)))


def send(*inputs):
    _send(len(inputs), byref((INPUT * len(inputs))(*inputs)), sizeof(INPUT))
