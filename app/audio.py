"""Sounds, the microphone and the speaker. Everything here stays on this computer;
only `live.py` sends anything out, and only while someone is speaking."""

import ctypes, math, struct, threading, time
from collections import deque
from array import array
from ctypes import POINTER, Structure, byref, c_uint, c_ushort, c_void_p, sizeof

import winsound

from .echo import EchoFreeMic, Format, microphones
from .win import HANDLE, Problem, com_ready, dll, fn

RATE = 16_000
FRAME_MS = 30
FRAME = RATE * FRAME_MS // 1000

# Notes as (frequency, start in seconds, loudness).
NOTES = {
    "hello": [(392.0, 0.0, 0.8), (523.3, 0.11, 0.8), (659.3, 0.22, 0.9), (784.0, 0.33, 1.0)],
    "listen": [(587.3, 0.0, 0.9), (880.0, 0.08, 0.9)],
    "heard": [(880.0, 0.0, 0.8), (587.3, 0.08, 0.8)],
    "done": [(659.3, 0.0, 0.7), (987.8, 0.09, 0.8)],
    "ask": [(698.5, 0.0, 1.0), (698.5, 0.22, 1.0), (932.3, 0.44, 1.0)],
    "problem": [(311.1, 0.0, 0.9), (233.1, 0.14, 0.9)],
}
_made = {}


def wav(samples, rate=RATE):
    data = samples.tobytes()
    return b"RIFF" + struct.pack("<I", 36 + len(data)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16) \
        + b"data" + struct.pack("<I", len(data)) + data


def synth(name):
    """Soft bell notes: a sine with two quieter overtones, fading out."""
    if name not in _made:
        rate, notes = 22_050, NOTES[name]
        n = int((notes[-1][1] + 0.55) * rate)
        out = [0.0] * n
        for f, at, loud in notes:
            w, first = math.tau * f, int(at * rate)
            for i in range(first, n):
                t = (i - first) / rate
                out[i] += loud * min(t / 0.006, 1) * math.exp(-t * 9) * (math.sin(w * t) + 0.28 * math.sin(2 * w * t) * math.exp(-t * 8)
                                                                         + 0.1 * math.sin(3 * w * t) * math.exp(-t * 14))
        tail = 0.03 * rate
        _made[name] = wav(array("h", (int(max(-1, min(1, v * min((n - i) / tail, 1) * 0.22)) * 32767) for i, v in enumerate(out))), rate)
    return _made[name]


def play(name):
    def go():
        try:
            winsound.PlaySound(synth(name), winsound.SND_MEMORY | winsound.SND_NODEFAULT)
        except RuntimeError:
            pass  # no speakers
    threading.Thread(target=go, daemon=True).start()


def loudness(frame):
    return math.sqrt(sum(s * s for s in frame) / max(1, len(frame)))


def louder(frame, gain):
    return frame.tobytes() if gain == 1 else array("h", (max(-32768, min(32767, int(s * gain))) for s in frame)).tobytes()


class Ears:
    """Decides when the owner is speaking. Calls `maybe(True)` at the first hint of a
    voice and `maybe(False)` if it was only a noise, then `begin(sound)`,
    `more(sound)` and `end()` around real speech."""

    def __init__(self, maybe, begin, more, end, least=45.0, over=4.0):
        self.maybe, self.begin, self.more, self.end = maybe, begin, more, end
        self.least, self.over, self.floor = least, over, least / over
        self.loud_room = False  # Buddy is speaking, so be harder to interrupt by accident
        self.recent, self.voiced, self.quiet, self.hint, self.talking, self.length = deque(maxlen=20), 0, 0, False, False, 0
        self.gain = 1.0

    def push(self, frame, level):
        voice = level > max(self.floor * self.over, self.least) * (3 if self.loud_room and not self.talking else 1)
        if not voice:
            # Follow the room's background noise, quickly down and slowly up.
            self.floor += (level - self.floor) * (0.3 if level < self.floor else 0.03)
        if self.talking:
            self.more(louder(frame, self.gain))
            self.length += 1
            self.quiet = 0 if voice else self.quiet + 1
            if self.quiet * FRAME_MS >= 690 or self.length * FRAME_MS >= 60_000:
                self.stop()
            return
        self.recent.append(frame)
        self.voiced = self.voiced + 1 if voice else max(0, self.voiced - 0.5)
        if self.voiced >= 8:  # about a quarter of a second of real voice
            # A quiet microphone is turned up, so Gemini hears the words well.
            self.gain = max(1.0, min(12.0, 1500 / max(map(loudness, self.recent))))
            before = b"".join(louder(f, self.gain) for f in self.recent)
            self.recent.clear()
            self.talking, self.hint, self.voiced, self.quiet, self.length = True, False, 0, 0, 0
            self.begin(before)
        elif self.hint != (hint := self.voiced >= (1 if self.hint else 3)):
            self.hint = hint
            self.maybe(hint)

    def stop(self):
        """Nothing more is coming, or it should be ignored."""
        self.recent.clear()
        self.voiced = 0
        if self.hint:
            self.hint = False
            self.maybe(False)
        if self.talking:
            self.talking = False
            self.end()


class _Header(Structure):
    _fields_ = [("data", c_void_p), ("size", c_uint), ("used", c_uint), ("user", c_void_p), ("flags", c_uint), ("loops", c_uint), ("next", c_void_p), ("x", c_void_p)]


_mm = dll("winmm")
_in_open, _out_open = (fn(_mm, f"wave{d}Open", c_uint, POINTER(HANDLE), c_uint, POINTER(Format), c_void_p, c_void_p, c_uint) for d in ("In", "Out"))
_in_name = fn(_mm, "waveInGetDevCapsW", c_uint, c_void_p, c_void_p, c_uint)
_in_prepare, _in_unprepare, _in_add = (fn(_mm, f"waveIn{n}", c_uint, HANDLE, POINTER(_Header), c_uint) for n in ("PrepareHeader", "UnprepareHeader", "AddBuffer"))
_in_start, _in_reset, _in_close = (fn(_mm, f"waveIn{n}", c_uint, HANDLE) for n in ("Start", "Reset", "Close"))
_out_prepare, _out_unprepare, _out_write = (fn(_mm, f"waveOut{n}", c_uint, HANDLE, POINTER(_Header), c_uint) for n in ("PrepareHeader", "UnprepareHeader", "Write"))
_out_reset, _out_close = (fn(_mm, f"waveOut{n}", c_uint, HANDLE) for n in ("Reset", "Close"))


class PlainMic:
    """The microphone as it is, for computers where echo cancelling is not available."""

    def __init__(self, name=""):
        self.h, self.buffers, self.next = HANDLE(), [], 0
        code = _in_open(byref(self.h), self._number(name), byref(Format(1, 1, RATE, RATE * 2, 2, 16, 0)), None, None, 0)
        if code:
            why = {2: "No microphone was found.", 6: "No microphone was found.", 4: "Another app is using the microphone."}
            raise Problem(why.get(code, f"The microphone cannot be used (code {code}). Check Windows' microphone settings."))
        for _ in range(10):
            space = (ctypes.c_char * (FRAME * 2))()
            head = _Header(ctypes.addressof(space), FRAME * 2)
            _in_prepare(self.h, byref(head), sizeof(head))
            _in_add(self.h, byref(head), sizeof(head))
            self.buffers.append((head, space))
        _in_start(self.h)

    @staticmethod
    def _number(name):
        caps = ctypes.create_string_buffer(80)
        for i in range(_mm.waveInGetNumDevs() if name else 0):
            # Windows cuts this name to 31 letters.
            if not _in_name(i, caps, 80) and name.startswith(ctypes.wstring_at(ctypes.addressof(caps) + 8) or "?"):
                return i
        return 0xFFFFFFFF

    def read(self):
        got = b""
        while self.buffers[self.next][0].flags & 1:
            head, space = self.buffers[self.next]
            got += space.raw[:head.used]
            _in_add(self.h, byref(head), sizeof(head))
            self.next = (self.next + 1) % len(self.buffers)
        return got

    def close(self):
        _in_reset(self.h)
        for head, _ in self.buffers:
            _in_unprepare(self.h, byref(head), sizeof(head))
        _in_close(self.h)


class _Other:
    """Another microphone, watched only for whether someone is speaking into it."""

    def __init__(self, name):
        self.name, self.mic, self.rest, self.floor, self.voiced = name, PlainMic(name), b"", 150.0, 0

    def listen(self, ignore):
        self.rest += self.mic.read()
        while len(self.rest) >= FRAME * 2:
            level = loudness(array("h", self.rest[:FRAME * 2]))
            self.rest = self.rest[FRAME * 2:]
            voice = level > max(self.floor * 3, 350) and not ignore
            if not voice:
                self.floor += (level - self.floor) * (0.3 if level < self.floor else 0.03)
            self.voiced = self.voiced + 1 if voice else max(0, self.voiced - 0.5)


class Mic:
    """The microphone, open only while one of these is running. Sound goes no
    further than `Ears` unless it is speech."""

    def __init__(self, maybe, begin, more, end, speaker, name="", choose=True, moved=lambda name: None):
        """`choose` lets it change to another microphone that hears the owner better."""
        self.name, self.choose, self.moved, self._others = name, choose, moved, []
        self.level, self.paused, self.error, self.clean, self.speaker = 0.0, False, None, False, speaker
        def started(sound):
            self.choose = False  # this microphone works
            begin(sound)
        self.ears = Ears(maybe, started, more, end)
        self._ended, self._ready = threading.Event(), threading.Event()
        # Windows can only remove echo while the speaker is running, so keep it running.
        speaker.stay(True)
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        self._ready.wait(8)
        if self.error:
            raise Problem(self.error)

    def _run(self):
        """Reopens the microphone if it stops, such as when headphones are plugged in."""
        com_ready()
        failures = 0
        while not self._ended.is_set():
            began, mic = time.monotonic(), None
            try:
                # After three quick failures, do without echo removal.
                self.clean = failures < 3
                mic = EchoFreeMic(self.name) if self.clean else PlainMic(self.name)
                self.ears.least, self.ears.over = (45, 4.0) if self.clean else (330, 2.5)
                self._scout()
                if better := self._listen(mic):
                    self.name, failures = better, 0
                    self.moved(better)
            except Problem as e:
                failures = failures + 1 if time.monotonic() - began < 20 else 1
                if failures >= 6:
                    self.error = str(e)
                    break
                self._ended.wait(0.3)
            finally:
                self.ears.stop()
                for m in [mic, *(o.mic for o in self._others)]:
                    try:
                        m and m.close()
                    except Problem:
                        pass
                self._others = []
        self.speaker.stay(False)
        self._ready.set()

    def _scout(self):
        """Until this microphone has heard the owner, keep an ear on the others too.
        Only their loudness is looked at."""
        if self.choose:
            names, default = microphones()
            for n in names:
                if n != (self.name or default):
                    try:
                        self._others.append(_Other(n))
                    except Problem:
                        pass

    def _listen(self, mic):
        """Returns the name of another microphone if that one hears the owner instead."""
        rest, last = b"", time.monotonic()
        while not self._ended.wait(0.01):
            if got := mic.read():
                rest, last = rest + got, time.monotonic()
                self._ready.set()
            elif time.monotonic() - last > 1.5:
                raise Problem("The microphone stopped working.")
            while len(rest) >= FRAME * 2:
                self._hear(array("h", rest[:FRAME * 2]))
                rest = rest[FRAME * 2:]
            for o in self._others:
                o.listen(self.paused or self.speaker.talking)
                if self.choose and o.voiced >= 14 and self.ears.voiced < 2 and not self.ears.talking:
                    return o.name
            if self._others and not self.choose:
                for o in self._others:
                    o.mic.close()
                self._others = []

    def _hear(self, frame):
        now = loudness(frame)
        self.level = self.level * 0.6 + min(1.0, now / 3000) * 0.4
        if self.paused:
            return self.ears.stop()
        self.ears.loud_room = self.speaker.talking
        self.ears.push(frame, now)

    @property
    def talking(self):
        return self.ears.talking

    def close(self):
        self._ended.set()
        self._thread.join(2)


class Speaker:
    """Plays Buddy's voice as it arrives, and can fall silent at once."""

    RATE, PIECE = 24_000, 1920  # 40 ms

    def __init__(self):
        self.level, self._todo, self._held, self._cut, self._stay = 0.0, bytearray(), False, False, False
        self._lock, self._news, self._playing = threading.Lock(), threading.Event(), False
        self._added = self._played = self._round = 0  # bytes of voice since the last hush
        self._words = deque()
        threading.Thread(target=self._run, daemon=True).start()

    @property
    def talking(self):
        return self._playing or bool(self._todo)

    def add(self, sound):
        with self._lock:
            self._todo += sound
            self._added += len(sound)
        self._news.set()

    def when(self, seconds, f):
        """Call f once everything added so far, and this many seconds more, has been
        heard. Forgotten if Buddy is interrupted first."""
        with self._lock:
            self._words.append((self._added + int(seconds * self.RATE) * 2, f))
        self._news.set()

    def hold(self, on):
        """Pause for a moment, without losing the rest."""
        self._held = on

    def stay(self, on):
        """Keep the speaker running, silently, even when there is nothing to say."""
        self._stay = on
        self._news.set()

    def hush(self):
        with self._lock:
            self._todo.clear()
            self._words.clear()
            self._added = self._played = 0
            self._round += 1
            self._cut, self._held = True, False
        self._news.set()

    def _run(self):
        while True:
            self._news.wait(1)
            self._news.clear()
            if self._todo or self._stay:
                self._play()
            self._tell(True)

    def _tell(self, everything=False):
        """Show the words that have now been spoken."""
        due = []
        with self._lock:
            while self._words and (everything or self._words[0][0] <= self._played):
                due.append(self._words.popleft()[1])
        for f in due:
            f()

    def _play(self):
        """Opened for each conversation, so it follows a change of speakers or headphones."""
        h = HANDLE()
        if _out_open(byref(h), 0xFFFFFFFF, byref(Format(1, 1, self.RATE, self.RATE * 2, 2, 16, 0)), None, None, 0):
            with self._lock:
                self._todo.clear()  # no speakers: the words are still shown
            return time.sleep(0.5)
        self._cut, going, idle = False, deque(), time.monotonic()
        while True:
            if self._cut:
                self._cut = False
                _out_reset(h)
            while going and going[0][0].flags & 1:
                head, _, voice, part = going.popleft()
                with self._lock:
                    self._played += voice if part == self._round else 0
                _out_unprepare(h, byref(head), sizeof(_Header))
            while len(going) < 4:
                piece, part = b"", self._round
                if not self._held:
                    with self._lock:
                        piece = bytes(self._todo[:self.PIECE])
                        del self._todo[:self.PIECE]
                voice = len(piece)
                if not piece:
                    if not self._stay or len(going) >= 3:
                        break
                    piece = bytes(self.PIECE)
                space = ctypes.create_string_buffer(piece, len(piece))
                head = _Header(ctypes.addressof(space), len(piece))
                _out_prepare(h, byref(head), sizeof(head))
                if _out_write(h, byref(head), sizeof(head)):
                    _out_close(h)  # the speaker went away; open the new one
                    self._playing = False
                    return time.sleep(0.3)
                going.append((head, space, voice, part))
                self.level = min(1.0, loudness(array("h", piece[:len(piece) & ~1])) / 6000)
            self._playing = any(g[2] for g in going)
            self._tell(not self.talking)
            if going or self._todo:
                idle = time.monotonic()
            elif time.monotonic() - idle > 1.5:
                break
            time.sleep(0.01)
        _out_close(h)
