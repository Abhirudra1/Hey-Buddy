"""How many Gemini tokens Buddy uses. Only numbers are kept, in %APPDATA%\\Buddy, and never
what was said. The counts are Google's own; the cost is an estimate."""

import json, os, threading, time

from . import config

# US dollars for a million tokens on Google's paid plan, from ai.google.dev/gemini-api/docs/pricing
# on 24 December 2026. The same for all three models Buddy uses. The free plan costs nothing.
PRICE = {"text": 0.75, "audio": 3.00, "image": 1.00, "say": 12.00, "think": 4.50}
# Only this model has a published discount for what Google still remembers from the message before.
REMEMBERED = {"gemini-live-1": 0.05}
KEEP_DAYS = 90
SCREEN = {"see_screen", "click", "type_text", "press_key", "scroll", "read_page", "paste", "show_me", "focus_window"}
KNOW = {"knowledge_search", "knowledge_read", "remember", "forget", "knowledge_add"}
FILES = {"list_folder", "find_files", "read_file", "write_file", "make_folder", "move_path", "recycle_path", "list_folders_allowed"}
_lock = threading.Lock()


def activity(used):
    """What a request was mostly about, going by the tools it used."""
    return "Using apps and websites" if used & SCREEN else "Your knowledge" if used & KNOW else "Files" if used & FILES else "Quick actions" if used - {""} else "Talking"


def load():
    """{day: {"by": {activity: tokens}, "in", "out", "cost", "messages", "limits": [model]}}"""
    try:
        data = json.loads((config.FOLDER / "usage.json").read_text("utf-8"))
        return {d: v for d, v in data.items() if isinstance(v, dict) and isinstance(v.get("by"), dict)}
    except (OSError, ValueError, AttributeError):
        return {}


def _change(f):
    """Counting must never get in the way of the conversation, so a failure is ignored."""
    with _lock:
        data, today = load(), time.strftime("%Y-%m-%d")
        f(data.setdefault(today, {"by": {}, "in": 0, "out": 0, "cost": 0.0, "messages": 0, "limits": []}))
        oldest = time.strftime("%Y-%m-%d", time.localtime(time.time() - KEEP_DAYS * 86400))
        try:
            config.FOLDER.mkdir(parents=True, exist_ok=True)
            new = config.FOLDER / "usage.tmp"
            new.write_text(json.dumps({d: v for d, v in data.items() if d >= oldest}), "utf-8")
            os.replace(new, config.FOLDER / "usage.json")
        except OSError:
            pass


def cost(model, u):
    """About what these tokens cost on the paid plan, in US dollars."""
    kinds = lambda name: {d.get("modality"): d.get("tokenCount", 0) for d in u.get(name) or []}
    came, said = kinds("promptTokensDetails"), kinds("responseTokensDetails")
    sent = u.get("promptTokenCount", 0)
    audio, image = came.get("AUDIO", 0), came.get("IMAGE", 0) + came.get("VIDEO", 0)
    total = max(0, sent - audio - image) * PRICE["text"] + audio * PRICE["audio"] + image * PRICE["image"]
    if sent and model in REMEMBERED:
        total *= 1 - min(1, u.get("cachedContentTokenCount", 0) / sent) * (1 - REMEMBERED[model])
    spoken = said.get("AUDIO", 0)
    rest = max(0, u.get("responseTokenCount", 0) - spoken) + u.get("thoughtsTokenCount", 0)
    return (total + spoken * PRICE["say"] + rest * PRICE["think"]) / 1_000_000


def note(model, what, u):
    """Count one report from Gemini. Returns its number of tokens."""
    if not isinstance(u, dict):
        return 0
    came = u.get("promptTokenCount", 0) + u.get("toolUsePromptTokenCount", 0)
    out = u.get("responseTokenCount", 0) + u.get("thoughtsTokenCount", 0)

    def add(day):
        day["by"][what] = day["by"].get(what, 0) + came + out
        day["in"] += came
        day["out"] += out
        day["cost"] += cost(model, u)
        day["messages"] += 1
    if came + out:
        _change(add)
    return came + out


def limit(model):
    """Google refused a model because the owner's allowance for it is used up."""
    _change(lambda day: model in day["limits"] or day["limits"].append(model))


def days(n):
    """The last n days, oldest first, as (day, numbers or None)."""
    data = load()
    # Noon, so that a change of the clocks cannot skip or repeat a day.
    noon = time.mktime((*time.localtime()[:3], 12, 0, 0, 0, 0, -1))
    names = [time.strftime("%Y-%m-%d", time.localtime(noon - i * 86400)) for i in range(n - 1, -1, -1)]
    return [(d, data.get(d)) for d in names]


def total(n):
    """(tokens, cost, messages) of the last n days."""
    got = [v for _, v in days(n) if v]
    return sum(v["in"] + v["out"] for v in got), sum(v["cost"] for v in got), sum(v["messages"] for v in got)


def split(n):
    """[(activity, tokens)] of the last n days, largest first."""
    out = {}
    for _, v in days(n):
        for k, x in (v or {"by": {}})["by"].items():
            out[k] = out.get(k, 0) + x
    return sorted(out.items(), key=lambda x: -x[1])


def short(n):
    return f"{n / 1_000_000:.1f}M" if n >= 999_500 else f"{n / 1000:.0f}K" if n >= 9_950 else f"{n / 1000:.1f}K" if n >= 1000 else str(n)


def dollars(x):
    return "$0" if x <= 0 else "under $0.01" if x < 0.01 else f"${x:.2f}"
