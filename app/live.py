"""The conversation with Gemini: speech goes out while the owner talks, and the
answer comes back as speech. Tools run here, through `tools.call`."""

import base64, json, queue, re, threading, time
from pathlib import Path

from . import config, knowledge, policy, tools, usage
from .websocket import Closed, WebSocket
from .win import Problem

HOST = "generativelanguage.googleapis.com"
PATH = "/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent"
RULES = (Path(__file__).parent / "rules.txt").read_text("utf-8")
# Tried in this order. Timed on 24 December 2026: each starts to answer in 0.1 to 1.5 seconds.
MODELS = ("gemini-live-1", "gemini-4-live", "gemini-3.8-live")
STOPPED = "Stopped by the owner. Do nothing more and say nothing until they speak again."
# Sometimes Gemini says "Sure, opening it" and then stops without doing anything.
LOOKING = {"see_screen", "list_windows", "browser_profiles", "list_folders_allowed"}
PROMISE = re.compile(r"\b(i'll|i will|i'm going to|let me (?!know)|(sure|okay|ok|alright|got it|on it|now|right away|just)[,.! ]+(\w+ ){0,2}?\w{2,}ing\b|one (moment|second|sec)\b|"
                     r"(kar|khol|dekh|dhoondh|chala|likh|bhej)(ta|ti)? (raha|rahi|deta|deti) h|abhi kar)|(रहा|रही|देता|देती) हूँ|^\W*\w{3,}ing (it|that|this|these|the|your|for)\b", re.I)
GO_ON = "(Note from Buddy's program, not from the owner: you said you would do something, but no step was taken. If the owner's request still needs steps, take them now with your tools, without repeating yourself. If it is already answered, or you need their answer first, say only that, in a few words.)"
# Gemini charges for the whole conversation again with every message. When it grows past
# the first number of tokens, the oldest part is dropped until the second is left.
MEMORY = {"Short": (16_000, 6_000), "Normal": (32_000, 12_000), "Long": (64_000, 24_000)}
SAME = "The list is the same as the last one you saw, and its numbers are still valid. The picture is new."
PATIENCE = 25  # seconds without any sign of an answer


def dial(key):
    return WebSocket(HOST, PATH, {"x-goog-api-key": key})


class Live:
    """`tell(kind, *data)` reports: heard(turn, text), saying((turn, part), text), doing(tool),
    failed(text), done(turn), problem(text). `approval(cancel)` makes the
    owner's approval step for one request."""

    def __init__(self, cfg, speaker, approval, tell, connect=dial):
        self.cfg, self.speaker, self.approval, self.tell, self.connect = cfg, speaker, approval, tell, connect
        self.models, self.ws, self.handle, self.renew, self.closed = list(MODELS), None, None, False, False
        self.turn, self.actions, self.cancel = 0, 0, threading.Event()
        self.owner_talking = self.muted = self.waiting = self.generating = self.stale = self.skip = False
        self.jobs, self.dropped, self.since = 0, set(), 0.0
        self.heard, self.part, self.said = "", 0, {}
        self.words, self.acted, self.nudged = "", False, False  # said since the last step, whether anything was done, reminded to
        self.seen, self.used, self.serious = "", set(), set()  # in this request: the last screen list Gemini got, the tools it used, the steps it called serious
        self.total = 0  # tokens in this conversation
        self.spoken = bytearray()  # the owner's latest words, to check whose voice it is
        self.out, self.work = queue.Queue(), queue.Queue()
        for f in (self._send_all, self._do_all):
            threading.Thread(target=f, daemon=True).start()

    # ── what the owner does ──

    def begin(self, sound):
        """The owner started speaking: drop everything else and listen."""
        self._new_turn()
        self.owner_talking = True
        self._say({"realtimeInput": {"activityStart": {}}}, first=True)
        self.more(sound)

    def more(self, sound):
        if len(self.spoken) < 320_000:  # ten seconds
            self.spoken += sound
        self._say({"realtimeInput": {"audio": {"data": base64.b64encode(sound).decode(), "mimeType": "audio/pcm;rate=16000"}}})

    def end(self):
        self.owner_talking = False
        self._wait()
        self._say({"realtimeInput": {"activityEnd": {}}})

    def text(self, words):
        self._new_turn()
        self._wait()
        self._say({"clientContent": {"turns": [{"role": "user", "parts": [{"text": words}]}], "turnComplete": True}}, first=True)

    def stop(self):
        """Silence, and no further steps, until the owner speaks or types again."""
        self.cancel.set()
        self.muted, self.waiting = True, False
        self.speaker.hush()

    def close(self):
        self.stop()
        self.closed = True
        self.out.put(None)
        self.work.put(None)
        if self.ws:
            self.ws.close()

    @property
    def busy(self):
        if self.waiting and time.monotonic() - self.since > PATIENCE:
            self.waiting = False
            self.tell("problem", "Gemini did not answer. Try again.")
        return self.waiting or self.jobs > 0

    def _new_turn(self):
        self.cancel.set()
        self.speaker.hush()
        self.stale = self.generating
        self.turn, self.actions, self.cancel, self.muted, self.waiting = self.turn + 1, 0, threading.Event(), False, False
        self.heard, self.part, self.said = "", 0, {}
        self.spoken = bytearray()
        self.words, self.acted, self.nudged = "", False, False
        self.seen, self.used, self.serious = "", set(), set()

    def _wait(self):
        self.waiting, self.since = True, time.monotonic()

    # ── sending ──

    def _say(self, message, first=False):
        self.out.put((message, first))

    def _send_all(self):
        lost = False  # after a failure, wait for the owner to start again
        while (item := self.out.get()) and not self.closed:
            message, first = item
            if lost and not first:
                continue
            lost = False
            try:
                if first and self.renew and self.ws:
                    self.ws.close()
                    self.ws = None
                if not self.ws:
                    self._open()
                try:
                    self.ws.send(json.dumps(message))
                except Closed:
                    if not first:
                        raise
                    self._open()
                    self.ws.send(json.dumps(message))
            except (Problem, AttributeError) as e:
                lost, self.waiting = True, False
                if not self.closed:
                    self.tell("problem", str(e) if isinstance(e, Problem) else "The connection to Gemini was lost. Say that again.")

    def _setup(self, model, handle):
        declarations = [{**d, "behavior": "BLOCKING"} for d in tools.gemini_tools()[0]["functionDeclarations"]]
        return {"setup": {
            "model": f"models/{model}",
            "generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": {
                "languageCode": "en-IN", "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": self.cfg.voice}}}},
            "systemInstruction": {"parts": [{"text": RULES.replace("{owner}", self.cfg.owner) + knowledge.summary(self.cfg)}]},
            "tools": [{"functionDeclarations": declarations}],
            "inputAudioTranscription": {}, "outputAudioTranscription": {},
            # Buddy decides here when the owner is speaking, so silence and room noise are never sent.
            "realtimeInputConfig": {"automaticActivityDetection": {"disabled": True}},
            "contextWindowCompression": {"triggerTokens": str(MEMORY.get(self.cfg.memory, MEMORY["Normal"])[0]),
                                         "slidingWindow": {"targetTokens": str(MEMORY.get(self.cfg.memory, MEMORY["Normal"])[1])}},
            "sessionResumption": {"handle": handle} if handle else {}}}

    def _open(self):
        key, problem = self.cfg.key(), None
        for model in list(self.models):
            for handle in dict.fromkeys((self.handle if model == self.models[0] else None, None)):
                ws = None
                try:
                    ws = self.connect(key)
                    ws.send(json.dumps(self._setup(model, handle)))
                    while "setupComplete" not in json.loads(ws.receive()):
                        pass
                except Problem as e:
                    if ws:
                        ws.close()
                    if "api key" in str(e).lower() or not isinstance(e, Closed):
                        raise  # another model would say the same
                    problem = e
                    if "quota" in str(e).lower():
                        usage.limit(model)
                    continue
                self.models.remove(model)
                self.models.insert(0, model)
                self.ws, self.handle, self.renew, self.generating, self.stale, self.skip = ws, handle, False, False, False, False
                threading.Thread(target=self._receive_all, args=(ws,), daemon=True).start()
                return
        raise Problem("Gemini says you have reached your usage limit. Try again later." if "quota" in str(problem).lower() else f"Gemini: {problem}")

    # ── receiving ──

    def _receive_all(self, ws):
        try:
            while True:
                self._got(json.loads(ws.receive()))
        except (Problem, ValueError) as e:
            if self.ws is ws:
                self.ws = None  # opened again, with its memory, when next needed
                if (self.waiting or self.generating or self.owner_talking) and not self.closed and not self.muted:
                    self.waiting = self.generating = False
                    self.tell("problem", f"The connection to Gemini was lost. Say that again. ({str(e)[:120]})")

    def _got(self, m):
        if u := m.get("usageMetadata"):
            self.total += usage.note(self.models[0], usage.activity(self.used), u)
        if u := m.get("sessionResumptionUpdate"):
            self.handle = u.get("newHandle") if u.get("resumable") else self.handle
        if "goAway" in m:
            self.renew = True
        self.dropped.update((m.get("toolCallCancellation") or {}).get("ids", []))
        c = m.get("serverContent") or {}
        if t := (c.get("inputTranscription") or {}).get("text"):
            self.heard += t
            self.tell("heard", self.turn, self.heard.strip())
        if c.get("interrupted"):
            self.stale, self.generating, self.skip = False, False, True
        quiet = self.stale or self.owner_talking or self.muted
        if t := (c.get("outputTranscription") or {}).get("text"):
            if not quiet:
                self.words += t
                self._caption(t)
        for p in (c.get("modelTurn") or {}).get("parts", []):
            self.generating = True
            data = (p.get("inlineData") or {}).get("data")
            if data and not quiet:
                self.waiting = False
                if self.cfg.speak:
                    self.speaker.add(base64.b64decode(data))
        if calls := (m.get("toolCall") or {}).get("functionCalls"):
            self.generating = True
            self.used.update(x.get("name", "") for x in calls)
            self.words, self.acted = "", self.acted or any(x.get("name") not in LOOKING for x in calls)
            self.part += 1  # what comes after is a new message
            self.jobs += 1
            self.work.put((self.turn, self.cancel, calls, quiet))
        if c.get("turnComplete"):
            old, self.stale, self.skip = self.stale or self.skip, False, False
            if not old:
                self.generating = False
                if not self.owner_talking and not self.jobs:
                    if not (self.acted or self.nudged or self.muted) and "?" not in self.words and PROMISE.search(self.words.replace("\u2019", "'")):
                        self.nudged, self.words = True, ""
                        self.part += 1
                        self._wait()
                        return self._say({"clientContent": {"turns": [{"role": "user", "parts": [{"text": GO_ON}]}], "turnComplete": True}})
                    self.waiting = False
                    self.tell("done", self.turn)

    def _caption(self, text):
        """Show each word when it is spoken. A phrase arrives just before its sound."""
        key, said = (self.turn, self.part), self.said

        def show(word):
            said[key] = said.get(key, "") + word
            self.tell("saying", key, said[key].strip())
        if not self.cfg.speak:
            return show(text)
        for i, word in enumerate(re.findall(r"\s*\S+\s*", text) or [text]):
            self.speaker.when(i * 0.25, lambda word=word: show(word))

    # ── working ──

    def _do_all(self):
        while item := self.work.get():
            turn, cancel, calls, late = item
            results = []
            a = self.approval(cancel)
            a.serious = self.serious if turn == self.turn else set()
            for c in calls:
                r, name = {"id": c.get("id"), "name": c.get("name", "")}, c.get("name", "")
                results.append(r)
                try:
                    if late or cancel.is_set():
                        raise Problem("The owner spoke, so this was not done. Listen to them first." if turn != self.turn or self.owner_talking else STOPPED)
                    self.actions += 1
                    if self.actions > policy.MAX_ACTIONS:
                        if not a.ask("Keep going?", f"Buddy has taken {policy.MAX_ACTIONS} steps for this request and has not finished.\nLast step: {name}"):
                            raise Problem("Limit reached: too many actions for one request. Stop and tell the owner.")
                        self.actions = 1
                    self.tell("doing", name)
                    out, picture = tools.call(name, c.get("args"), self.cfg, a)
                    r["response"] = {"result": self._once(out, turn) if name == "see_screen" else out}
                    if picture:
                        for old in results:
                            old.pop("parts", None)
                        r["parts"] = [{"inlineData": {"mimeType": "image/jpeg", "data": base64.b64encode(picture).decode()}}]
                except Problem as e:
                    r["response"] = {"error": str(e)}
                    if not cancel.is_set():
                        self.tell("failed", str(e))
                except Exception as e:  # a bug must not leave Buddy stuck
                    r["response"] = {"error": f"Something went wrong inside Buddy ({type(e).__name__})."}
                    self.tell("failed", r["response"]["error"])
            self._look_after(results, cancel, a, turn)
            results = [r for r in results if r["id"] not in self.dropped]
            self.jobs -= 1
            if results and self.ws:
                if turn == self.turn and not cancel.is_set():
                    self._wait()
                self._say({"toolResponse": {"functionResponses": results}})

    def _once(self, seen, turn):
        """The list of what is on the screen is long, so the same one is not sent twice in a request."""
        if turn == self.turn:
            if seen == self.seen:
                return SAME
            self.seen = seen
        return seen

    def _look_after(self, results, cancel, a, turn):
        """After the last step in another app, show Gemini the result straight away,
        so it does not have to ask."""
        last = results[-1] if results else {}
        if last.get("name") in ("click", "type_text", "paste", "press_key", "scroll", "focus_window") and "result" in last["response"] and not cancel.is_set():
            try:
                seen, picture = tools.call("see_screen", {}, self.cfg, a)
            except Problem:
                return
            for r in results:
                r.pop("parts", None)
                if isinstance(told := r.get("response", {}).get("result"), str):
                    r["response"]["result"] = told.removesuffix(tools.LOOK_AGAIN)
            last["response"]["screen_now"] = self._once(seen, turn)
            if picture:
                last["parts"] = [{"inlineData": {"mimeType": "image/jpeg", "data": base64.b64encode(picture).decode()}}]


def sample(cfg, name, connect=dial, seconds=20):
    """One of Gemini's voices saying hello. Made once, then kept, because each one
    uses a little of the owner's Gemini allowance."""
    kept = config.FOLDER / "voices" / f"{name}.pcm"
    try:
        return kept.read_bytes()
    except OSError:
        pass
    key, problem, words = cfg.key(), None, f"Hi {cfg.owner}, I'm Buddy. This is how I sound. Shall we get started?"
    for model in MODELS:
        ws = alarm = None
        try:
            ws = connect(key)
            alarm = threading.Timer(seconds, ws.close)
            alarm.start()
            ws.send(json.dumps({"setup": {
                "model": f"models/{model}", "generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": {
                    "languageCode": "en-IN", "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": name}}}},
                "systemInstruction": {"parts": [{"text": "Say aloud exactly what you are given, warmly, and nothing else."}]}}}))
            while "setupComplete" not in json.loads(ws.receive()):
                pass
            ws.send(json.dumps({"clientContent": {"turns": [{"role": "user", "parts": [{"text": words}]}], "turnComplete": True}}))
            sound = b""
            while True:
                m = json.loads(ws.receive())
                usage.note(model, "Voice samples", m.get("usageMetadata"))
                c = m.get("serverContent") or {}
                for p in (c.get("modelTurn") or {}).get("parts", []):
                    sound += base64.b64decode((p.get("inlineData") or {}).get("data") or "")
                if c.get("turnComplete"):
                    break
            if len(sound) < 24_000:
                raise Problem("no sound came back")
            try:
                kept.parent.mkdir(parents=True, exist_ok=True)
                kept.write_bytes(sound)
            except OSError:
                pass
            return sound
        except (Problem, ValueError, AttributeError) as e:
            problem = e
        finally:
            if alarm:
                alarm.cancel()
            if ws:
                ws.close()
    raise Problem("You have reached Gemini's usage limit. Try this voice again later." if "quota" in str(problem).lower() else f"That voice could not be played ({str(problem)[:80]}).")


def words_in(cfg, sound, connect=dial, seconds=10):
    """The words in a short piece of speech. Used for answers to approval cards, in a
    connection of its own, so nothing in the conversation can affect the result."""
    key, problem = cfg.key(), None
    for model in MODELS:
        ws = alarm = None
        try:
            ws = connect(key)
            alarm = threading.Timer(seconds, ws.close)
            alarm.start()
            ws.send(json.dumps({"setup": {
                "model": f"models/{model}", "generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": {"languageCode": "en-IN"}},
                "systemInstruction": {"parts": [{"text": "Say only: OK."}]}, "inputAudioTranscription": {},
                "realtimeInputConfig": {"automaticActivityDetection": {"disabled": True}}}}))
            while "setupComplete" not in json.loads(ws.receive()):
                pass
            ws.send(json.dumps({"realtimeInput": {"activityStart": {}}}))
            for i in range(0, len(sound), 32_000):
                ws.send(json.dumps({"realtimeInput": {"audio": {"data": base64.b64encode(sound[i:i + 32_000]).decode(), "mimeType": "audio/pcm;rate=16000"}}}))
            ws.send(json.dumps({"realtimeInput": {"activityEnd": {}}}))
            heard = ""
            while True:
                m = json.loads(ws.receive())
                usage.note(model, "Voice answers", m.get("usageMetadata"))
                c = m.get("serverContent") or {}
                heard += (c.get("inputTranscription") or {}).get("text", "")
                if c.get("turnComplete") or c.get("generationComplete"):
                    return heard.strip()
        except (Problem, ValueError, AttributeError) as e:
            problem = e
        finally:
            if alarm:
                alarm.cancel()
            if ws:
                ws.close()
    raise Problem(f"I could not check your answer ({str(problem)[:80]}).")


def ask_once(cfg, words, approval, tell=lambda *_: None, seconds=40):
    """One typed request without a window, for the self-test. Returns the answer."""
    class Silent:
        add = hush = hold = lambda *_: None
        talking = False
        when = staticmethod(lambda seconds, f: f())
    said, news = {}, queue.Queue()

    def hear(kind, *data):
        tell(kind, *data)
        if kind == "saying":
            said["text"] = data[1]
        if kind in ("done", "problem"):
            news.put((kind, data[0]))
    live = Live(cfg, Silent(), approval, hear)
    try:
        live.text(words)
        kind, what = news.get(timeout=seconds)
        if kind == "problem":
            raise Problem(what)
        return said.get("text", "")
    except queue.Empty:
        raise Problem("Gemini took too long to answer. Try again in a moment.")
    finally:
        live.close()
