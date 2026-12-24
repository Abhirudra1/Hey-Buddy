"""Checks that each part of Buddy really works on this computer."""

import sys, threading, time

from . import audio, claude, desktop, live, tools
from .config import Config
from .win import Problem


def _gemini(cfg):
    used, start = [], time.monotonic()
    live.ask_once(cfg, "This is a connection test. Call system_info once, then say only: Working",
                  lambda cancel: tools.Approval(lambda *_: False, lambda: False, cancel, "check"),
                  lambda kind, *data: used.append(data[0]) if kind == "doing" else None)
    if "system_info" not in used:
        raise Problem("Gemini answered but did not use Buddy's tools.")
    return f"Working. The test took {time.monotonic() - start:.1f} seconds"


def _mic(cfg):
    nothing = lambda *_: None
    names, default = audio.microphones()
    name = cfg.mic or cfg.mic_found or default
    m = audio.Mic(nothing, nothing, nothing, nothing, audio.Speaker(), name, False)
    time.sleep(1)
    m.close()
    if m.error:
        raise Problem(m.error)
    return f"Listening on {name}" + (", with Buddy's own voice filtered out" if m.clean else ". Use headphones, so Buddy does not hear itself")


def _windows(cfg):
    if not (n := len(desktop.window_list().splitlines())):
        raise Problem("No open windows found.")
    return f"Can see {n} open windows"


def _claude(cfg):
    if not cfg.claude:
        raise Problem("Not connected. Use the button in Settings.")
    return claude.status()


CHECKS = [("Gemini", _gemini), ("Microphone", _mic), ("Apps", lambda cfg: f"Can open {len(tools.start_apps(threading.Event()))} apps"),
          ("Reading apps", lambda cfg: desktop.self_test()), ("Windows", _windows), ("Claude Desktop", _claude)]


def run(cfg):
    """[(name, worked, message)]"""
    out = [None] * len(CHECKS)

    def one(i, name, f):
        try:
            out[i] = (name, True, f(cfg))
        except (Problem, OSError) as e:
            out[i] = (name, False, str(e))
    threads = [threading.Thread(target=one, args=(i, *c)) for i, c in enumerate(CHECKS)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return out


def show():
    """`python Buddy.pyw check`, for a terminal."""
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    try:
        cfg = Config.load()
    except Problem as e:
        return print(f"FAIL  Settings: {e}")
    for name, ok, text in run(cfg):
        print(f"{'OK  ' if ok else 'FAIL'}  {name}: {text}", flush=True)
