"""The boundaries Buddy cannot cross. This is plain Python that runs before
every action, so nothing the AI says, reads or is told can switch it off."""

import os, re, threading, unicodedata
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath

from .config import FOLDER, PROGRAM
from .win import Problem

APPROVAL_SECONDS = 90


class Rule(Problem):
    """A safety rule the owner may break for one single action, by voice. Every
    other `Problem` raised here is final: nobody can allow it, not even by voice."""


_waived = threading.local()


@contextmanager
def waiving(rules):
    """Within this block, on this thread, these exact rules have been lifted by the owner."""
    _waived.rules = set(rules)
    try:
        yield
    finally:
        _waived.rules = set()


def _rule(text):
    if text not in getattr(_waived, "rules", ()):
        raise Rule(text)

MAX_ACTIONS = 50

# Names that usually hold passwords, keys or sessions. Never read or written.
SECRET_NAMES = {
    ".ssh", ".aws", ".azure", ".gnupg", ".kube", ".docker", ".netrc", ".npmrc", ".pypirc", ".git-credentials",
    "credentials", "credentials.json", "api_keys.json", "secrets.json", "login data", "cookies", "wallet.dat",
    "claude_desktop_config.json",
}
SECRET_PREFIXES = (
    ".env", "id_rsa", "id_dsa", "id_ecdsa", "id_ed25519",
)
SECRET_EXTENSIONS = {
    "pem", "key", "pfx", "p12", "ppk", "kdbx", "jks", "keystore",
}

# Files that run something when opened. Buddy never creates these.
RUNNABLE_EXTENSIONS = {
    "bat", "chm", "cmd", "com", "cpl", "dll", "exe", "hta", "inf", "jar", "jse", "library-ms", "lnk", "msi", "msix", "pif",
    "reg", "scf", "scr", "sys", "url", "vbe", "vbs", "wsf", "wsh", "pth", "py", "pyc", "pyd", "pyw",
}

# Files Buddy may open with their normal app. Everything else is refused.
OPENABLE_EXTENSIONS = {
    "avi", "bmp", "csv", "docx", "flac", "gif", "jpeg", "jpg", "json", "log", "m4a", "md", "mkv", "mov", "mp3", "mp4",
    "pdf", "png", "pptx", "txt", "wav", "webp", "xlsx",
}

# Commands refused even if the owner would approve them. This is a safety net
# for obvious damage. It is not complete, so the approval screen still matters.
BLOCKED_PHRASES = (
    "format-volume", "clear-disk", "initialize-disk", "remove-partition", "diskpart", "vssadmin", "wbadmin", "bcdedit",
    "reagentc", "cipher /w", "mppreference", "netsh advfirewall", "netsh firewall", "netfirewall", "-encodedcommand",
    "frombase64string", "invoke-expression", "downloadstring", "-verb runas", "set-executionpolicy", "executionpolicy bypass",
    "net user", "net localgroup", "localgroupmember", "localuser", "roaming\\buddy",
    "appdata%\\buddy", "env:appdata\\buddy", "claude_desktop_config", "claude-data", "buddy-py",
)
# Commands that make something run by itself later. Only the owner's voice can allow these.
OWNER_PHRASES = (
    "currentversion\\run", "schtasks", "scheduledtask", "new-service", "sc create", "sc.exe create", "start menu\\programs\\startup",
)
BLOCKED_WORDS = {
    "iex", "format", "format.com", "-enc", "-ec", "mimikatz",
}

# Never controlled: anything that can run commands, hold passwords, change
# security, or approve things for an AI (Buddy's own windows and Claude's).
NEVER_APPS = {
    "alacritty", "authenticator", "autohotkey", "bash", "bitwarden", "buddy", "claude", "cmd", "conhost",
    "consent", "credentialuibroker", "cscript", "dashlane", "git-bash", "keepass", "keepassxc", "lastpass",
    "logonui", "mintty", "mmc", "mshta", "msiexec", "mstsc", "openconsole", "powershell", "powershell_ise", "protonpass",
    "putty", "pwsh", "regedit", "sechealthui", "securityhealthsystray", 
    "ubuntu", "wezterm-gui", "windowsterminal", "wscript", "wsl", "wt", "idle", "py",
    "python", "pythonw", "pyw", "1password",
}

# Windows' own tools. Only the owner's voice can allow each step here.
WINDOWS_ITSELF = "a part of Windows itself"
OWNER_APPS = {"explorer", "searchapp", "searchhost", "shellexperiencehost", "startmenuexperiencehost", "taskmgr"}

# Code editors have terminals built in, so everything done here is asked about.
EDITORS = {
    "antigravity", "clion64", "code", "code - insiders", "cursor", "devenv", "docker desktop", "idea64", "pycharm64",
    "rider64", "studio64", "webstorm64", "windsurf", "zed",
}
SETTINGS_APPS = {"control", "systemsettings"}  # looking around is fine, changing something is asked about
BROWSERS = {"arc", "brave", "chrome", "firefox", "msedge", "opera", "vivaldi"}

# Serious: sends, spends, deletes, agrees, signs in or installs. Hard or impossible to undo.
BIG_WORDS = {
    "accept", "agree", "allow", "approve", "authorize", "authorise", "bid", "book", "buy", "call", "checkout", "confirm",
    "deactivate", "delete", "discard", "donate", "empty", "erase", "execute", "forward", "grant", "install", "invite", "logout",
    "order", "overwrite", "pay", "payment", "permanently", "post", "publish", "purchase", "replace", "reply", "reset",
    "send", "share", "sign", "submit", "transfer", "tweet", "uninstall", "unsubscribe", "upload", "withdraw", "yes",
    "भेजें", "हटाएं", "हटाएँ", "खरीदें", "भुगतान", "स्वीकार",
}
# Boxes where Enter sends something to other people.
MESSAGE_WORDS = {"chat", "comment", "compose", "message", "post", "reply", "send", "tweet", "write", "संदेश", "मैसेज"}
MESSAGE_APPS = {"discord", "ms-teams", "olk", "outlook", "signal", "slack", "teams", "telegram", "thunderbird", "whatsapp", "zoom"}

# PowerShell commands that only show information. A command made of nothing else runs without asking.
LOOKING_COMMANDS = {
    "format-list", "format-table", "get-computerinfo", "get-culture", "get-date", "get-hotfix", "get-netadapter",
    "get-netipaddress", "get-physicaldisk", "get-process", "get-psdrive", "get-service", "get-timezone", "get-uptime",
    "get-volume", "hostname", "ipconfig", "measure-object", "select-object", "sort-object", "systeminfo", "tasklist", "whoami",
}

# Sites opened without asking when the address carries no extra information.
KNOWN_SITES = {
    "amazon.com", "amazon.in", "bing.com", "chatgpt.com", "claude.ai", "facebook.com", "flipkart.com", "github.com",
    "google.co.in", "google.com", "hotstar.com", "instagram.com", "linkedin.com", "microsoft.com", "netflix.com",
    "outlook.com", "primevideo.com", "reddit.com", "spotify.com", "stackoverflow.com", "whatsapp.com", "wikipedia.org",
    "x.com", "youtube.com",
}

PRIVATE_APPS = {"1password", "authenticator", "bitwarden", "dashlane", "keepass", "keepassxc", "lastpass", "protonpass"}


# ── files ──

def _lower(p):
    return str(p).replace("/", "\\").rstrip("\\").lower()


def is_inside(path, root):
    p, r = _lower(path), _lower(root)
    return bool(r) and (p == r or p.startswith(r + "\\"))


def _extension(path):
    return PureWindowsPath(path).suffix.lower().lstrip(".")


def _system_dirs():
    names = ("SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramW6432", "ProgramData", "APPDATA", "LOCALAPPDATA")
    return [d for n in names if (d := os.environ.get(n, "")) and PureWindowsPath(d).is_absolute()]


def _is_control(c):
    return unicodedata.category(c) == "Cc"


def resolve(raw):
    """Turn the text the AI gave into a real location, following links and
    junctions, so a shortcut inside an allowed folder cannot lead out of it."""
    raw = str(raw).strip().replace("/", "\\")
    if raw.startswith("\\\\"):
        raise Problem("Network and device paths are not allowed.")
    path = PureWindowsPath(raw)
    if not path.is_absolute():
        raise Problem(f"'{raw}' must be a full path, such as C:\\Users\\me\\Documents\\a.txt.")
    if ":" in raw[2:] or any(map(_is_control, raw)):
        raise Problem("That path contains characters that are not allowed.")
    for n in path.parts[1:]:
        if n == "..":
            raise Problem("Paths with '..' are not allowed.")
        stem = n.split(".")[0].rstrip().lower()
        device = stem in ("con", "prn", "aux", "nul", "conin$", "conout$") or \
            (len(stem) == 4 and stem[:3] in ("com", "lpt") and not ("a" <= stem[3] <= "z"))
        if device or n.endswith((".", " ")):
            raise Problem(f"'{n}' is not an allowed name.")
    # The end of the path may not exist yet, so resolve the part that does.
    existing = path
    while not os.path.lexists(existing):
        if existing.parent == existing:
            raise Problem("That drive does not exist.")
        existing = existing.parent
    try:
        real = os.path.realpath(existing, strict=True)
    except OSError as e:
        raise Problem(f"Cannot open that path: {e}")
    if real.startswith("\\\\"):
        raise Problem("Network and device paths are not allowed.")
    return Path(real, *path.parts[len(existing.parts):])


def _forbidden(path):
    if any(is_inside(path, d) for d in [*_system_dirs(), PROGRAM, FOLDER]):
        return "it belongs to Windows, an installed app or Buddy itself"
    for n in map(str.lower, path.parts):
        if n in SECRET_NAMES or n.startswith(SECRET_PREFIXES):
            return "it may hold passwords or keys"
    if _extension(path) in SECRET_EXTENSIONS:
        return "it may hold passwords or keys"
    return None


def _roots(folders):
    out = []
    for f in folders:
        try:
            out.append(resolve(f))
        except Problem:
            pass
    return out


def check_read(raw, folders):
    """Is this a location Buddy may look at?"""
    path = resolve(raw)
    if why := _forbidden(path):
        raise Problem(f"Blocked: Buddy never touches {path} because {why}.")
    if not any(is_inside(path, f) for f in _roots(folders)):
        _rule(f"Blocked: {path} is outside the folders the owner allowed. They can add folders in Settings.")
    return path


def check_write(raw, folders):
    """Is this a location Buddy may change (after asking)?"""
    path = check_read(raw, folders)
    if any(is_inside(f, path) for f in _roots(folders)):
        raise Problem("Blocked: an allowed folder itself cannot be changed.")
    if is_inside(PROGRAM, path):
        raise Problem("Blocked: that folder contains Buddy itself.")
    if path.parent == path or any(is_inside(d, path) for d in [*_system_dirs(), FOLDER]):
        raise Problem("Blocked: that folder contains Windows, apps or their data.")
    if _extension(path) in RUNNABLE_EXTENSIONS:
        _rule(f"Blocked: Buddy does not create .{_extension(path)} files, because they can run.")
    for n in map(str.lower, path.parts):
        # Files here run on their own later: git hooks, PowerShell profiles, folder settings.
        if n in (".git", "windowspowershell", "powershell", "desktop.ini", "autorun.inf"):
            raise Problem(f"Blocked: files in or named '{n}' can run without asking.")
    return path


def can_open(path):
    return path.is_dir() or (path.is_file() and _extension(path) in OPENABLE_EXTENSIONS)


def check_folder(raw):
    """May the owner add this folder in Settings?"""
    path = resolve(raw)
    if not path.is_dir():
        raise Problem("That folder does not exist.")
    if path.parent == path:
        raise Problem("Choose a folder, not a whole drive.")
    if why := _forbidden(path):
        raise Problem(f"That folder cannot be added because {why}.")
    if any(is_inside(d, path) for d in _system_dirs()):
        raise Problem("That folder contains system or app data. Choose a smaller folder.")
    return path


# ── commands and web addresses ──

def check_command(cmd):
    if not cmd.strip():
        raise Problem("The command is empty.")
    if len(cmd) > 8000:
        raise Problem("Blocked: the command is too long to review.")
    flat = " ".join(re.sub(r"[`^\"']", "", cmd.lower()).replace("/", " /").split())
    words = re.split(r"[\s;|&(){}=]", flat)
    bad = next((p for p in BLOCKED_PHRASES if p in flat), None) or next((w for w in words if w in BLOCKED_WORDS), None)
    if bad:
        raise Problem(f"Blocked: '{bad}' is on Buddy's never-run list.")
    if bad := next((p for p in OWNER_PHRASES if p in flat), None):
        _rule(f"Blocked: '{bad}' can make something run by itself later.")


def only_looks(cmd):
    """Is this command nothing but well-known ones that show information?"""
    if not re.fullmatch(r"[A-Za-z0-9 ,*|_-]+", cmd):
        return False  # brackets, quotes, variables, paths and joined commands can hide anything
    parts = [p.split() for p in cmd.lower().split("|")]
    return all(p and p[0] in LOOKING_COMMANDS and not any(w.startswith(("-c", "-asjob")) for w in p[1:])
               and (p[0] not in ("hostname", "ipconfig") or len(p) == 1) for p in parts)


def check_url(url):
    url = url.strip()
    m = re.match(r"https?://([^/?#]*)", url)
    if not m:
        raise Problem("Blocked: only http and https addresses can be opened.")
    if not m[1] or re.search(r"[@\\]", m[1]) or len(url) > 2000 or any(c.isspace() or _is_control(c) or c in '"<>' for c in url):
        raise Problem("Blocked: that web address is not valid.")
    return url


def simple_url(url):
    """An address that gives nothing away: a page on a well-known site, or the
    front page of any other. A longer address elsewhere could carry private
    information to a stranger's website."""
    try:
        m = re.fullmatch(r"https://([a-z0-9.-]+)(/.*)?", check_url(url), re.I)
    except Problem:
        return False
    if not m:
        return False
    host, rest = m[1].lower().removeprefix("www."), (m[2] or "/").lower()
    if any(host == s or host.endswith("." + s) for s in KNOWN_SITES):
        # Not addresses that submit a form, or pass on to another site.
        return len(rest) <= 300 and not re.search(r"formresponse|://|%3a|/url\?|redirect|[?&](text|body|status)=", rest)
    return rest == "/" and len(host) <= 30 and host.count(".") <= 2 and not re.search(r"\d{4}|xn--", host)


_HIDDEN = [(0xAD, 0xAD), (0x61C, 0x61C), (0x115F, 0x1160), (0x180E, 0x180E), (0x200B, 0x200F), (0x2028, 0x202E), (0x2060, 0x206F),
           (0x3164, 0x3164), (0xFE00, 0xFE0F), (0xFEFF, 0xFEFF), (0xFFA0, 0xFFA0), (0xE0000, 0xE0FFF)]


def visible(text):
    """Text shown for approval, with invisible or misleading characters spelled out."""
    def show(c):
        o = ord(c)
        hidden = (_is_control(c) and c not in "\n\t") or any(a <= o <= b for a, b in _HIDDEN) or 0xD800 <= o <= 0xDFFF
        return f"[U+{o:04X}]" if hidden else c
    return "".join(map(show, text.replace("\r\n", "\n")))


# ── using other apps ──

@dataclass
class Target:
    """What Buddy is about to click or type into."""
    app: str = ""       # the program that owns the window, such as "chrome"
    inner: str = ""     # the program that owns the control itself, when it differs
    window: str = ""
    name: str = ""
    kind: str = ""
    value: str = ""
    password: bool = False
    dialog: bool = False
    top: int = 0
    at: tuple = (0, 0)
    e: object = None    # the control itself


@dataclass
class Keys:
    key: str
    ctrl: bool = False
    alt: bool = False
    shift: bool = False


def may_look(app):
    if not app or app in PRIVATE_APPS:
        raise Problem("Blocked: Buddy does not look at password apps or protected windows.")


NAMED_KEYS = {"enter", "tab", "esc", "backspace", "delete", "space", "up", "down", "left", "right", "home", "end", "pageup", "pagedown"}


def parse_keys(combo):
    mods, key = set(), ""
    for part in map(str.strip, combo.lower().split("+")):
        part = {"control": "ctrl", "return": "enter", "escape": "esc", "del": "delete"}.get(part, part)
        if part in ("ctrl", "alt", "shift"):
            mods.add(part)
        elif key:
            raise Problem("Press one key at a time, such as ctrl+s.")
        else:
            key = part
    if not (re.fullmatch(r"[a-z0-9]|f([1-9]|1[01])", key) or key in NAMED_KEYS):
        raise Problem(f"Blocked: '{combo}' is not a key Buddy may press.")
    k = Keys(key, *(m in mods for m in ("ctrl", "alt", "shift")))
    if (k.alt and key in ("tab", "esc", "space")) or (k.ctrl and key == "esc") or (k.ctrl and k.alt) \
            or (k.ctrl and k.shift and key in ("i", "j", "c", "k")):
        raise Problem(f"Blocked: '{combo}' opens Windows or developer controls.")
    return k


def _has_card_number(text):
    """13 to 19 digits that pass the card check sum."""
    for d in re.findall(r"[0-9]+", re.sub(r"[ -]", "", text)):
        total = sum(n - 9 if (n := int(c) * (1 + i % 2)) > 9 else n for i, c in enumerate(reversed(d)))
        if 13 <= len(d) <= 19 and total % 10 == 0:
            return True
    return False


def control(action, t, what=None, about=""):
    """How serious is it to "click", "type" (what = the text) or "press" (what = Keys)
    here? `about` is the AI's own description of what it is doing. It can make a
    step more serious, never less. Returns True to go ahead, False to ask first, or raises."""
    if any(a in NEVER_APPS for a in (t.app, t.inner)) or not t.app:
        raise Problem(f"Blocked: Buddy does not control {t.app or 'protected windows'}. "
                      "Use its file, app or command tools, or leave this step to the owner.")
    if special := next((a for a in (t.app, t.inner) if a in OWNER_APPS), None):
        _rule(f"Blocked: Buddy does not control {special}, {WINDOWS_ITSELF}.")
    editor, settings = (any(a in group for a in (t.app, t.inner)) for group in (EDITORS, SETTINGS_APPS))
    writing = t.kind in ("field", "document")

    def words(text):
        return set(re.split(r"[^\w\u0900-\u097f]+|_", text.lower()))

    def button():
        big = words(t.name) & BIG_WORDS
        # A long name is a headline or video title, not a button's label.
        acts = t.kind in ("button", "menu item", "checkbox", "option") or len(t.name) <= 40
        if editor or (acts and big and not writing and t.kind not in ("text", "tab")):
            return False
        if settings and t.kind in ("button", "checkbox", "option", "dropdown", "slider", "area"):
            return False
        if t.dialog and t.app in BROWSERS and words(t.name) & {"open", ""}:
            return False  # choosing a file to upload
        # Without a name, go by what the AI says it is.
        return bool(t.name or writing or (about.strip() and not words(about) & BIG_WORDS and not t.dialog))

    if action == "click":
        return button()
    if t.password:
        raise Problem("Blocked: Buddy never types into password fields. Ask the owner to do it.")
    if action == "type":
        if _has_card_number(what):
            raise Problem("Blocked: Buddy never types card numbers.")
        if what.lstrip().lower().startswith(("javascript:", "data:", "file:", "chrome:", "edge:", "about:", "view-source:")):
            raise Problem("Blocked: that kind of address can run code or open files.")
        # Typing alone sends nothing. In a browser's file window it picks a file to upload.
        return not (editor or settings and not words(t.name) & {"search", "find"} or t.dialog and t.app in BROWSERS)
    if action != "press":
        raise Problem("Blocked: unknown action.")
    if what.key == "enter":
        named, v = words(t.name), t.value.strip()
        search = bool(named & {"search", "find", "address", "खोज", "खोजें"})
        if editor or what.ctrl or what.alt or t.dialog and t.app in BROWSERS:
            return False
        if search:
            address = " " not in v and any(c in v for c in ".:/")
            return not address or simple_url(v if "://" in v else "https://" + v)
        if not writing and t.kind not in ("area", "dropdown"):
            return button()
        # Elsewhere on a web page, or in a message, Enter may send what was written.
        return not (t.app in BROWSERS or settings or t.app in MESSAGE_APPS or named & MESSAGE_WORDS or t.dialog or words(about) & BIG_WORDS)
    if what.key == "space" and not writing:
        return button()
    if what.key == "delete" and not writing:
        return False
    # Pasting could hand over something private the owner copied.
    return not (editor or (what.key == "v" and what.ctrl))


def looks_private(text):
    """Could this copied text be a password, code or key? Then pasting it is asked about."""
    t = text.strip()
    if _has_card_number(t):
        return True
    if " " in t or "\n" in t or not 6 <= len(t) <= 200 or re.fullmatch(r"https?://\S+|[\w.+-]+@[\w-]+(\.[\w-]+)+", t):
        return False
    kinds = sum(bool(re.search(p, t)) for p in (r"[a-z]", r"[A-Z]", r"\d", r"[^\w\s]"))
    return kinds >= 3 or t.isdigit() and len(t) <= 8 or (len(t) >= 16 and kinds >= 2)


# ── answers given out loud ──

YES = {"yes", "yeah", "yep", "allow", "approve", "approved", "allowed", "haan", "han", "haa", "हाँ", "हां", "जी"}
NO = {"no", "nope", "don't", "dont", "not", "never", "stop", "cancel", "wait", "deny", "nahi", "nahin", "mat", "ruko", "नहीं", "मत", "रुको", "ना"}
FILLER = {"buddy", "please", "ok", "okay", "it", "i", "you", "this", "that", "do", "go", "ahead", "sure", "one", "time", "once", "the", "and",
          "can", "may", "to", "ji", "karo", "kar", "do", "ठीक", "है", "करो", "कर", "दो", "बडी", "a", "um", "uh", "hey", "is", "code"}
COLOURS = ("blue", "green", "golden", "silver", "purple", "orange", "yellow", "black", "white", "pink")
THINGS = ("tiger", "river", "mountain", "lion", "garden", "rocket", "window", "candle", "bridge", "banana", "monkey", "planet")


def spoken_answer(text, code=""):
    """True for a clear yes, False for a clear no, None if it is neither. A yes must
    be nothing but a yes, so words from a longer sentence cannot count as one."""
    words = [w.strip("'") for w in re.findall(r"[\w\u0900-\u097f']+", text.lower().replace("\u2019", "'"))]
    if any(w in NO for w in words):
        return False
    need = code.lower().split()
    if need:
        # Both words of the code, next to each other and in order.
        at = next((i for i in range(len(words)) if words[i:i + len(need)] == need), None)
        if at is None:
            return None
        del words[at:at + len(need)]
    said_yes = any(w in YES for w in words) or " ".join(words).find("go ahead") >= 0
    return True if said_yes and len(words) <= 10 and all(w in YES or w in FILLER for w in words) else None
