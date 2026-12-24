"""Recognises the owner's voice, on this computer only. It compares the tone and
pitch of speech, not the words. It is a helpful filter and not a lock: a good
imitation could pass, so breaking a safety rule also needs a fresh code phrase."""

import cmath, json, math, random
from array import array
from pathlib import Path

from .win import Problem

RATE, SIZE, HOP, BANDS, COEFFS, POINTS = 16_000, 512, 256, 26, 14, 24
SENTENCES = (
    "Buddy, this is my voice, and only I can give you permission.",
    "Please open my documents and show me the newest file.",
    "The quick brown fox jumps over the lazy dog near the river.",
    "Yes, go ahead. I allow this one time, blue river, golden tiger.",
    "Every morning I check my messages, my calendar and the weather.",
    "Turn the volume down, close that window, and play some music.",
)
_window = [0.54 - 0.46 * math.cos(2 * math.pi * i / (SIZE - 1)) for i in range(SIZE)]
_turn = [cmath.exp(-2j * math.pi * i / SIZE) for i in range(SIZE // 2)]
_order = [int(f"{i:09b}"[::-1], 2) for i in range(SIZE)]


def _spectrum(x):
    a = [x[i] for i in _order]
    half = 1
    while half < SIZE:
        step = SIZE // (2 * half)
        turns = _turn[::step]
        for s in range(0, SIZE, 2 * half):
            for k in range(half):
                u, v = a[s + k], a[s + k + half] * turns[k]
                a[s + k], a[s + k + half] = u + v, u - v
        half *= 2
    return [abs(c) ** 2 for c in a[:SIZE // 2 + 1]]


def _bands():
    mel = lambda f: 2595 * math.log10(1 + f / 700)
    lo, hi = mel(120), mel(7000)
    edge = [700 * (10 ** ((lo + (hi - lo) * i / (BANDS + 1)) / 2595) - 1) * SIZE / RATE for i in range(BANDS + 2)]
    out = []
    for a, b, c in zip(edge, edge[1:], edge[2:]):
        out.append([(k, (k - a) / (b - a) if k <= b else (c - k) / (c - b)) for k in range(math.ceil(a), math.floor(c) + 1)])
    return out


_mel = _bands()
_dct = [[math.cos(math.pi * n * (b + 0.5) / BANDS) for b in range(BANDS)] for n in range(1, COEFFS + 1)]


def _pitch(x):
    """How high the voice is in this frame, in Hz. 0 if it has no clear pitch."""
    y = [sum(x[i:i + 4]) for i in range(0, len(x) - 3, 4)]  # 4 kHz is plenty
    n, whole = len(y), sum(v * v for v in y) or 1
    score, lag = max((sum(a * b for a, b in zip(y, y[k:])) / whole * n / (n - k), k) for k in range(12, 60))
    return RATE / 4 / lag if score > 0.55 else 0


def features(sound):
    """(tone of each voiced moment, middle pitch) of 16 kHz speech."""
    x = array("h", sound[:len(sound) & ~1])
    x = x[:RATE * 15]
    starts = range(0, len(x) - 2 * SIZE, HOP)
    power = [sum(v * v for v in x[s:s + SIZE:4]) for s in starts]
    if not power:
        return [], 0
    loud = sorted(power)[int(len(power) * 0.9)] * 0.02
    rows, pitches = [], []
    for s, p in zip(starts, power):
        if p <= loud or not p:
            continue
        frame = [(x[s + i] - 0.97 * x[s + i - 1 if s + i else 0]) * _window[i] for i in range(SIZE)]
        power_at = _spectrum(frame)
        logs = [math.log(sum(power_at[k] * w for k, w in band) + 1) for band in _mel]
        rows.append([sum(c * v for c, v in zip(cs, logs)) / 5 for cs in _dct])
        if len(rows) % 2:
            if hz := _pitch(x[s:s + 2 * SIZE]):
                pitches.append(hz)
    # Taking away the average removes the sound of the room and the microphone.
    if rows:
        means = [sum(c) / len(rows) for c in zip(*rows)]
        rows = [[v - m for v, m in zip(r, means)] for r in rows]
    return rows, sorted(pitches)[len(pitches) // 2] if len(pitches) >= 5 else 0


def _near(row, points):
    return min(sum((a - b) * (a - b) for a, b in zip(row, p)) for p in points)


def summarise(rows):
    """The most typical moments of a voice."""
    pick = random.Random(7)
    points = pick.sample(rows, min(POINTS, len(rows)))
    for _ in range(8):
        groups = [[] for _ in points]
        for r in rows:
            groups[min(range(len(points)), key=lambda i: sum((a - b) * (a - b) for a, b in zip(r, points[i])))].append(r)
        points = [[sum(c) / len(g) for c in zip(*g)] if g else p for g, p in zip(groups, points)]
    return [[round(v, 3) for v in p] for p in points]


# Other voices to compare with, so "close to the owner" means closer than to these.
_others = Path(__file__).parent / "voices.json"
LEAST = 18  # moments of voice needed, about a third of a second


def _compare(rows, hz, points, pitch):
    near = lambda pts: sum(_near(r, pts) for r in rows) / len(rows)
    score = near(points) / min(map(near, json.loads(_others.read_text("utf-8"))))
    return score, abs(math.log(hz / pitch)) if hz and pitch else 0.0


def learn(clips):
    """Make a voice print from several sentences by the owner."""
    parts = [features(c) for c in clips]
    if sum(len(r) for r, _ in parts) < 400 or not all(len(r) >= LEAST for r, _ in parts):
        raise Problem("I did not hear enough. Speak a little louder and closer, and try again.")
    pitches = sorted(hz for _, hz in parts if hz)
    if not pitches:
        raise Problem("I could not hear your voice clearly. Try again somewhere quieter.")
    pitch = pitches[len(pitches) // 2]
    # How well does each half recognise the other? That sets how strict to be.
    worst = 0
    for half in (0, 1):
        points = summarise([r for rows, _ in parts[half::2] for r in rows])
        scores = sorted(_compare(rows, hz, points, pitch)[0] for rows, hz in parts[1 - half::2])
        worst = max(worst, scores[len(scores) // 2])
    if worst > 1.0:
        raise Problem("Those sentences did not sound like one clear voice. Try again somewhere quieter.")
    return {"points": summarise([r for rows, _ in parts for r in rows]), "pitch": round(pitch, 1), "limit": round(max(0.65, min(0.9, worst + 0.12)), 3)}


def is_owner(known, sound):
    """Does this speech sound like the voice that was learned?"""
    rows, hz = features(sound)
    if len(rows) < LEAST:
        return False
    score, off = _compare(rows, hz, known["points"], known["pitch"])
    return score < known["limit"] and off < 0.25
