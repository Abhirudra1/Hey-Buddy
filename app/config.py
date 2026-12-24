"""Settings and the activity log, kept in %APPDATA%\\Buddy for this Windows user."""

import base64, json, os, time
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from . import win
from .win import Problem

FOLDER = Path(os.environ.get("APPDATA", "")) / "Buddy"
PROGRAM = Path(__file__).resolve().parent.parent


@dataclass
class Config:
    owner: str = field(default_factory=lambda: (os.environ.get("USERNAME", "").split() or ["friend"])[0])
    # One of Gemini's voices.
    voice: str = "Puck"
    # The Gemini key, encrypted by Windows so only this user account can read it.
    key_encrypted: str = field(default="", repr=False)
    folders: list = field(default_factory=win.personal_folders)
    speak: bool = True
    sounds: bool = True
    # Whether Buddy may use the mouse, keyboard and screen. The owner says yes once.
    control: bool = False
    # Where the floating Buddy sits, as "x,y".
    spot: str = ""
    # The microphone the owner chose (empty = Buddy finds the one that hears them), and the one it found.
    mic: str = ""
    mic_found: str = ""
    # How the owner's voice sounds on each microphone, encrypted like the key. Never the recordings.
    voices: str = field(default="", repr=False)
    # How fast Buddy moves the mouse: Slow, Normal or Fast.
    pointer: str = "Normal"
    # The folder with the owner's own documents and notes. Empty = Documents\\Buddy Knowledge.
    knowledge: str = ""
    # How much of a conversation Gemini keeps in mind: Short, Normal or Long. All of it is paid for with every message.
    memory: str = "Normal"
    # Whether Claude Desktop may use Buddy's tools. Off until the owner connects it.
    claude: bool = False

    @classmethod
    def load(cls):
        """A damaged settings file is an error, not a reason to fall back to
        defaults that could be wider than what the owner chose."""
        file = FOLDER / "settings.json"
        try:
            raw = json.loads(file.read_text("utf-8"))
        except FileNotFoundError:
            return cls()
        except (OSError, ValueError) as e:
            raise Problem(f"Settings could not be read ({e}). Fix or delete {file}")
        kinds = {"owner": str, "voice": str, "key_encrypted": str, "folders": list, "speak": bool, "sounds": bool, "control": bool, "spot": str, "mic": str, "mic_found": str, "voices": str, "pointer": str, "knowledge": str, "memory": str, "claude": bool}
        if not isinstance(raw, dict) or any(k in raw and type(raw[k]) is not t for k, t in kinds.items()) \
                or not all(isinstance(f, str) for f in raw.get("folders", [])):
            raise Problem(f"Settings are damaged. Fix or delete {file}")
        return cls(**{f.name: raw[f.name] for f in fields(cls) if f.name in raw})

    def save(self):
        try:
            FOLDER.mkdir(parents=True, exist_ok=True)
            (FOLDER / "settings.tmp").write_text(json.dumps(asdict(self), indent=2, ensure_ascii=False), "utf-8")
            os.replace(FOLDER / "settings.tmp", FOLDER / "settings.json")
        except OSError as e:
            raise Problem(f"Settings were not saved: {e}")

    def has_key(self):
        return bool(self.key_encrypted)

    def set_key(self, key):
        key = key.strip()
        self.key_encrypted = base64.b64encode(win.protect(key.encode())).decode() if key else ""

    def key(self):
        if not self.has_key():
            raise Problem("Add your Gemini API key in Settings first.")
        try:
            return win.unprotect(base64.b64decode(self.key_encrypted)).decode()
        except ValueError:
            raise Problem("The saved key is damaged. Enter it again in Settings.")


def known_voices(cfg):
    """{microphone: voice print}. Empty if none were taught, or they cannot be read."""
    try:
        return json.loads(win.unprotect(base64.b64decode(cfg.voices))) if cfg.voices else {}
    except (Problem, ValueError):
        return {}


def keep_voices(cfg, voices):
    cfg.voices = base64.b64encode(win.protect(json.dumps(voices).encode())).decode() if voices else ""


def log(source, tool, what, outcome):
    """Record what was asked for and what happened. File contents and command
    output are left out on purpose."""
    file = FOLDER / "activity.jsonl"
    line = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "from": source, "tool": str(tool)[:80], "what": str(what)[:500], "outcome": str(outcome)[:500]}
    try:
        FOLDER.mkdir(parents=True, exist_ok=True)
        if file.exists() and file.stat().st_size > 2_000_000:
            os.replace(file, FOLDER / "activity.old.jsonl")
        with file.open("a", encoding="utf-8") as f:
            f.write(json.dumps(line, ensure_ascii=False) + "\n")
    except OSError:
        pass
