"""The few places Buddy talks to Windows directly. Standard library only."""

import base64, ctypes, json, os, subprocess, sys, threading, time, uuid, winreg
from ctypes import POINTER, Structure, byref, c_int, c_long, c_short, c_ubyte, c_uint, c_ushort, c_void_p, c_wchar_p, sizeof
from pathlib import Path


class Problem(Exception):
    """Something the owner or the AI should be told in plain words."""


def dll(name):
    return ctypes.WinDLL(name, use_last_error=True)


kernel32, user32, shell32, ole32, crypt32, gdi32 = map(dll, ("kernel32", "user32", "shell32", "ole32", "crypt32", "gdi32"))
oleaut32, dwmapi = dll("oleaut32"), dll("dwmapi")


def fn(lib, name, res, *args):
    f = getattr(lib, name)
    f.restype, f.argtypes = res, args
    return f


HANDLE = c_void_p
LONG_PTR = ctypes.c_ssize_t
SIZE_T = ctypes.c_size_t
CREATE_NO_WINDOW = 0x08000000
MAX_OUTPUT = 20_000
WIDE = ctypes.sizeof(c_void_p) == 8


class GUID(Structure):
    _fields_ = [("raw", c_ubyte * 16)]

    def __init__(self, text):
        super().__init__((c_ubyte * 16)(*uuid.UUID(text).bytes_le))


# ── COM: just enough to call an interface by position ──

_CoInitializeEx = fn(ole32, "CoInitializeEx", c_long, c_void_p, c_uint)
_CoCreateInstance = fn(ole32, "CoCreateInstance", c_long, POINTER(GUID), c_void_p, c_uint, POINTER(GUID), POINTER(c_void_p))
_CoTaskMemFree = fn(ole32, "CoTaskMemFree", None, c_void_p)
_SysStringLen = fn(oleaut32, "SysStringLen", c_uint, c_void_p)
_SysFreeString = fn(oleaut32, "SysFreeString", None, c_void_p)
_protos, _thread = {}, threading.local()


def com_ready(apartment=False):
    if not getattr(_thread, "ready", False):
        _CoInitializeEx(None, 2 if apartment else 0)
        _thread.ready = True


class Com:
    """One COM object, released when Python forgets it."""

    def __init__(self, ptr):
        self.ptr = ptr

    @classmethod
    def create(cls, clsid, iid):
        p = c_void_p()
        hr = _CoCreateInstance(byref(GUID(clsid)), None, 23, byref(GUID(iid)), byref(p))
        if hr < 0 or not p.value:
            raise Problem(f"Windows could not do that (code {hr & 0xFFFFFFFF:08x}).")
        return cls(p.value)

    def call(self, index, types=(), *args):
        proto = _protos.get(types) or _protos.setdefault(types, ctypes.WINFUNCTYPE(c_long, c_void_p, *types))
        table = ctypes.cast(self.ptr, POINTER(POINTER(c_void_p)))[0]
        hr = proto(table[index])(self.ptr, *args)
        if hr < 0:
            raise Problem(f"Windows could not do that (code {hr & 0xFFFFFFFF:08x}).")
        return hr

    def get(self, index, kind=c_int, types=(), *args):
        """Call something whose last argument is where the answer goes."""
        out = kind()
        self.call(index, (*types, POINTER(kind)), *args, byref(out))
        return out if isinstance(out, Structure) else out.value

    def obj(self, index, types=(), *args):
        p = self.get(index, c_void_p, types, *args)
        if not p:
            raise Problem("Windows gave no answer.")
        return Com(p)

    def text(self, index):
        p = self.get(index, c_void_p)
        if not p:
            return ""
        s = ctypes.wstring_at(p, _SysStringLen(p))
        _SysFreeString(p)
        return s

    def __del__(self, finalizing=sys.is_finalizing):
        if self.ptr and not finalizing():
            table = ctypes.cast(self.ptr, POINTER(POINTER(c_void_p)))[0]
            ctypes.WINFUNCTYPE(c_uint, c_void_p)(table[2])(self.ptr)
            self.ptr = None


def clipboard_text():
    """The text the owner copied last, or "" if it is something else."""
    for _ in range(10):
        if user32.OpenClipboard(None):
            break
        time.sleep(0.03)  # another program is using it
    else:
        raise Problem("The clipboard is busy. Try again.")
    try:
        h = fn(user32, "GetClipboardData", HANDLE, c_uint)(13)
        p = h and fn(kernel32, "GlobalLock", c_void_p, HANDLE)(h)
        if not p:
            return ""
        try:
            return ctypes.wstring_at(p)
        finally:
            fn(kernel32, "GlobalUnlock", c_int, HANDLE)(h)
    finally:
        user32.CloseClipboard()


# ── folders, encryption, opening things ──

def personal_folders():
    """Desktop, Documents and Downloads, wherever Windows keeps them (OneDrive included)."""
    get = fn(shell32, "SHGetKnownFolderPath", c_long, POINTER(GUID), c_uint, c_void_p, POINTER(c_void_p))
    found = []
    for id in ("B4BFCC3A-DB2C-424C-B029-7FE99A87C641", "FDD39AD0-238F-46AF-ADB4-6C85480369C7", "374DE290-123F-4565-9164-39C4925E467B"):
        p = c_void_p()
        if get(byref(GUID(id)), 0, None, byref(p)) >= 0 and p.value:
            found.append(ctypes.wstring_at(p.value))
            _CoTaskMemFree(p)
    return found


class _Blob(Structure):
    _fields_ = [("size", c_uint), ("data", c_void_p)]


def _crypt(data, encrypt):
    buf = ctypes.create_string_buffer(data, len(data))
    src, out = _Blob(len(data), ctypes.addressof(buf)), _Blob()
    f = fn(crypt32, "CryptProtectData" if encrypt else "CryptUnprotectData", c_int,
           POINTER(_Blob), c_void_p, c_void_p, c_void_p, c_void_p, c_uint, POINTER(_Blob))
    if not f(byref(src), None, None, None, None, 1, byref(out)):
        raise Problem("Windows could not unlock the saved key. Enter it again in Settings.")
    result = ctypes.string_at(out.data, out.size)
    fn(kernel32, "LocalFree", c_void_p, c_void_p)(out.data)
    return result


def protect(data):
    return _crypt(data, True)


def unprotect(data):
    return _crypt(data, False)


def shell_open(target):
    """Open a checked file, folder or web address with its normal app."""
    f = fn(shell32, "ShellExecuteW", LONG_PTR, HANDLE, c_wchar_p, c_wchar_p, c_wchar_p, c_wchar_p, c_int)
    r = f(None, "open", str(target), None, None, 1)
    if r <= 32:
        raise Problem(f"Windows could not open it (code {r}).")


def windows_dir():
    return Path(os.environ.get("SystemRoot", "C:\\Windows"))


def system32(name):
    """The real System32, even from a 32-bit Python."""
    native = windows_dir() / "Sysnative"
    return (native if native.is_dir() else windows_dir() / "System32") / name


def launch_app(app_id):
    """Launch an installed app by its Start menu ID, with no arguments."""
    subprocess.Popen([str(windows_dir() / "explorer.exe"), f"shell:AppsFolder\\{app_id}"])


class _FileOp(Structure):
    # Windows packs this structure tightly in 32-bit programs only.
    _layout_, _pack_ = "ms", 8 if WIDE else 1
    _fields_ = [("hwnd", HANDLE), ("func", c_uint), ("src", c_void_p), ("dst", c_void_p), ("flags", c_ushort),
                ("aborted", c_int), ("maps", c_void_p), ("title", c_wchar_p)]


def recycle(path):
    src = ctypes.create_unicode_buffer(str(path) + "\0")
    # delete, to the bin, quietly, but warn rather than erase for good
    op = _FileOp(None, 3, ctypes.addressof(src), None, 0x40 | 0x10 | 0x4 | 0x400 | 0x4000, 0, None, None)
    r = fn(shell32, "SHFileOperationW", c_int, POINTER(_FileOp))(byref(op))
    if r or op.aborted or os.path.lexists(path):
        raise Problem(f"Could not move it to the Recycle Bin (code {r}).")


def real_pixels():
    """Use true screen positions, so clicks land where they should on scaled displays."""
    fn(user32, "SetProcessDpiAwarenessContext", c_int, c_void_p)(-4)


def lock():
    if not user32.LockWorkStation():
        raise Problem("Windows did not lock the screen.")


def volume(change, steps):
    press = fn(user32, "keybd_event", None, c_ubyte, c_ubyte, c_uint, c_void_p)
    for _ in range(steps):
        key = {"up": 0xAF, "down": 0xAE}.get(change, 0xAD)
        press(key, 0, 0, None)
        press(key, 0, 2, None)


def set_volume(percent=None):
    """The speaker volume from 0 to 100. Changes it if a number is given."""
    com_ready()
    all_ = Com.create("BCDE0395-E52F-467C-8E3D-C4579291692E", "A95664D2-9614-4F35-A746-DE8DB63617E6")
    id = GUID("5CDF2C82-841E-4546-9722-0CF74078229A")
    v = all_.obj(4, (c_int, c_int), 0, 1).obj(3, (POINTER(GUID), c_uint, c_void_p), byref(id), 23, None)
    if percent is not None:
        v.call(7, (ctypes.c_float, c_void_p), percent / 100, None)
        v.call(14, (c_int, c_void_p), 0, None)
    return round(v.get(9, ctypes.c_float) * 100)


MEDIA = {"play_pause": 0xB3, "next": 0xB0, "previous": 0xB1, "stop": 0xB2}


def media(action):
    press = fn(user32, "keybd_event", None, c_ubyte, c_ubyte, c_uint, c_void_p)
    press(MEDIA[action], 0, 1, None)
    press(MEDIA[action], 0, 3, None)


def brightness(percent, cancel):
    out = powershell("$m = Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods -ErrorAction Stop | Select-Object -First 1; "
                     f"Invoke-CimMethod -InputObject $m -MethodName WmiSetBrightness -Arguments @{{Timeout=1;Brightness={int(percent)}}} -ErrorAction Stop | Out-Null", 20, cancel)
    if not out.startswith("Exit code 0") or "Errors:" in out:
        raise Problem("This screen's brightness cannot be changed from Windows.")


POWER = {"sleep": None, "restart": "/r", "shut_down": "/s", "sign_out": "/l"}


def power(action):
    if action == "sleep":
        # After a moment, so Buddy can finish its sentence.
        threading.Timer(4, lambda: fn(dll("powrprof"), "SetSuspendState", c_ubyte, c_ubyte, c_ubyte, c_ubyte)(0, 0, 0)).start()
    else:
        wait = [] if action == "sign_out" else ["/t", "10"]
        subprocess.Popen([str(system32("shutdown.exe")), POWER[action], *wait], creationflags=CREATE_NO_WINDOW)


# ── browsers and their profiles ──

BROWSERS = {"chrome": ("chrome.exe", "Google/Chrome/User Data", "--incognito"), "edge": ("msedge.exe", "Microsoft/Edge/User Data", "--inprivate"),
            "brave": ("brave.exe", "BraveSoftware/Brave-Browser/User Data", "--incognito")}


def browser_profiles(browser):
    """[(folder, name shown in the browser, other names to match)]. Read from the
    browser's own list of names; nothing inside a profile is opened."""
    file = Path(os.environ.get("LOCALAPPDATA", ""), BROWSERS[browser][1], "Local State")
    try:
        found = json.loads(file.read_text("utf-8"))["profile"]["info_cache"]
        return [(d, str(p.get("name") or d), [str(p.get(k) or "") for k in ("gaia_name", "user_name", "shortcut_name")]) for d, p in found.items()]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        raise Problem(f"No {browser} profiles were found on this computer.")


def open_browser(browser, profile, url="", private=False):
    exe, _, hidden = BROWSERS[browser]
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            path = winreg.QueryValue(root, f"SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\App Paths\\{exe}").strip('"')
            break
        except OSError:
            path = ""
    if not os.path.isfile(path):
        raise Problem(f"{browser} is not installed.")
    subprocess.Popen([path, *([f"--profile-directory={profile}"] if profile else []), *([hidden] if private else []), *([url] if url else [])])


class _Memory(Structure):
    _fields_ = [("size", c_uint), ("load", c_uint)] + [(n, ctypes.c_ulonglong) for n in ("total", "free", "a", "b", "c", "d", "e")]


def system_info():
    m = _Memory(sizeof(_Memory))
    kernel32.GlobalMemoryStatusEx(byref(m))
    up = fn(kernel32, "GetTickCount64", ctypes.c_ulonglong)() // 60_000
    gb = 1 << 30
    out = [f"Time: {time.strftime('%A %d %B %Y, %H:%M')}", f"Memory: {m.free / gb:.1f} GB free of {m.total / gb:.1f} GB",
           f"Processor threads: {os.cpu_count()}", f"Running for: {up // 60} h {up % 60} min"]
    for letter in "CDEFGHIJKLMNOPQRSTUVWXYZ":
        free, total = ctypes.c_ulonglong(), ctypes.c_ulonglong()
        if kernel32.GetDiskFreeSpaceExW(f"{letter}:\\", byref(free), byref(total), None):
            out.append(f"Drive {letter}: {free.value / gb:.0f} GB free of {total.value / gb:.0f} GB")
    return "\n".join(out)


# ── running commands ──

class _JobLimits(Structure):
    _fields_ = [("a", ctypes.c_longlong * 2), ("flags", c_uint), ("min", SIZE_T), ("max", SIZE_T), ("count", c_uint),
                ("affinity", SIZE_T), ("priority", c_uint), ("sched", c_uint), ("io", ctypes.c_ulonglong * 6), ("mem", SIZE_T * 4)]


_CloseHandle = fn(kernel32, "CloseHandle", c_int, HANDLE)


def _contain(process):
    """Everything the command starts ends when the returned job is closed."""
    job = fn(kernel32, "CreateJobObjectW", HANDLE, c_void_p, c_void_p)(None, None)
    limits = _JobLimits(flags=0x2000)
    ok = job and fn(kernel32, "SetInformationJobObject", c_int, HANDLE, c_int, c_void_p, c_uint)(job, 9, byref(limits), sizeof(limits)) \
        and fn(kernel32, "AssignProcessToJobObject", c_int, HANDLE, HANDLE)(job, int(process._handle))
    if not ok:
        process.kill()
        if job:
            _CloseHandle(job)
        raise Problem("Stopped: could not contain the command.")
    return job


def run(program, args, limit, cancel):
    """Run a program with no window, a time limit, a stop switch and capped output."""
    try:
        p = subprocess.Popen([str(program), *args], cwd=os.environ.get("USERPROFILE", "C:\\"), stdin=subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=CREATE_NO_WINDOW)
    except OSError as e:
        raise Problem(f"Could not start it: {e}")
    job = _contain(p)
    kept = [bytearray(), bytearray()]

    def reader(stream, into):
        while chunk := stream.read1(8192):
            into.extend(chunk[:max(0, MAX_OUTPUT - len(into))])

    threads = [threading.Thread(target=reader, args=a, daemon=True) for a in zip((p.stdout, p.stderr), kept)]
    for t in threads:
        t.start()
    start = time.monotonic()
    while True:
        if p.poll() is not None:
            ended = f"Exit code {p.returncode}"
        elif cancel.is_set():
            ended = "Stopped by the owner"
        elif time.monotonic() - start > limit:
            ended = f"Stopped after {limit} seconds"
        else:
            time.sleep(0.04)
            continue
        break
    _CloseHandle(job)
    for t in threads:
        t.join(5)
    p.wait(5)
    p.stdout.close()
    p.stderr.close()
    out, err = (bytes(k).decode("utf-8", "replace").strip() for k in kept)
    cut = "\n[output cut short]" if len(kept[0]) >= MAX_OUTPUT else ""
    return f"{ended}\n{out}{cut}" + (f"\nErrors:\n{err}" if err else "")


def powershell(script, limit, cancel):
    # Encoding passes the approved text through exactly, with no quoting surprises.
    full = f"$ProgressPreference='SilentlyContinue';[Console]::OutputEncoding=[Text.Encoding]::UTF8;\n{script}"
    code = base64.b64encode(full.encode("utf-16-le")).decode()
    return run(system32("WindowsPowerShell\\v1.0\\powershell.exe"),
               ["-NoLogo", "-NoProfile", "-NonInteractive", "-EncodedCommand", code], limit, cancel)
