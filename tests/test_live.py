import base64, json, math, queue, time
from array import array

from app import audio, config, live, policy, tools, usage
from app.config import Config
from app.websocket import Closed
from app.win import Problem

from .base import Base

LOUD, HUSH = 4000, 20


class Server:
    """Stands in for Gemini: remembers what was sent, and answers when told to."""

    def __init__(self, refuse=None):
        self.sent, self.news, self.refuse = [], queue.Queue(), refuse

    def send(self, text):
        m = json.loads(text)
        self.sent.append(m)
        if "setup" in m:
            self.news.put(self.refuse or {"setupComplete": {}})

    def receive(self):
        m = self.news.get()
        if isinstance(m, Exception):
            raise m
        return json.dumps(m).encode()

    def close(self):
        self.news.put(Closed(1000, "closed"))

    def says(self, text="", sound=b"\1\0", done=True):
        self.news.put({"serverContent": {"outputTranscription": {"text": text}, "modelTurn": {"parts": [{"inlineData": {"data": base64.b64encode(sound).decode()}}]}}})
        if done:
            self.news.put({"serverContent": {"turnComplete": True}})

    def uses(self, *calls):
        self.news.put({"toolCall": {"functionCalls": [{"id": str(i), "name": n, "args": a} for i, (n, a) in enumerate(calls)]}})

    def results(self):
        return [r for m in self.sent if "toolResponse" in m for r in m["toolResponse"]["functionResponses"]]


class Speaker:
    def __init__(self):
        self.played, self.hushed, self.talking = b"", 0, False

    def add(self, s):
        self.played += s

    def when(self, seconds, f):
        f()

    def hush(self):
        self.played, self.hushed = b"", self.hushed + 1


class Conversation(Base):
    def setUp(self):
        self.cfg = Config(folders=[])
        self.cfg.set_key("k")
        self.told, self.servers, self.refusals = [], [], []
        self.speaker = Speaker()

        def connect(key):
            self.servers.append(Server(self.refusals.pop(0) if self.refusals else None))
            return self.servers[-1]
        self.live = live.Live(self.cfg, self.speaker, lambda c: tools.Approval(lambda *_: False, lambda: False, c, "test"),
                              lambda *e: self.told.append(e), connect)
        self.addCleanup(self.live.close)

    def until(self, f):
        end = time.monotonic() + 3
        while not f():
            self.assertLess(time.monotonic(), end, (self.told, [s.sent[1:] for s in self.servers]))
            time.sleep(0.005)

    def ask(self, words="hi"):
        self.live.text(words)
        self.until(lambda: any(words in str(m.get("clientContent")) for s in self.servers for m in s.sent))
        return self.servers[-1]

    def test_answers_and_uses_tools(self):
        s = self.ask()
        s.uses(("system_info", {}))
        self.until(s.results)
        self.assertIn("Memory", s.results()[0]["response"]["result"])
        self.assertTrue(self.live.busy)
        s.says("You have plenty.", b"\5\0")
        self.until(lambda: ("done", 1) in self.told)
        self.assertEqual(self.speaker.played, b"\5\0")
        self.assertIn(("saying", (1, 1), "You have plenty."), self.told)
        self.assertFalse(self.live.busy)

    def test_a_promise_without_a_step_is_followed_up_once(self):
        s = self.ask("add the banana")
        s.says("Sure, adding the banana.")
        self.until(lambda: "Note from Buddy" in json.dumps(s.sent[-1]))
        self.assertNotIn(("done", 1), self.told)
        self.assertTrue(self.live.busy)
        s.says("Okay, adding it now.")
        self.until(lambda: ("done", 1) in self.told)

    def test_answers_are_not_taken_for_promises(self):
        for i, words in enumerate(("You have plenty of memory.", "It is on Monday morning.", "Let me know if you need more.", "Shall I open it? I'll wait.", "There are two buildings nearby."), 1):
            s = self.ask()
            s.says(words)
            self.until(lambda: ("done", i) in self.told)

    def test_counts_tokens_and_what_they_were_for(self):
        s = self.ask()
        before = dict(usage.split(1)), usage.total(1)[0]
        s.uses(("volume", {"change": "nonsense"}))
        self.until(s.results)
        s.news.put({"usageMetadata": {"promptTokenCount": 1000, "responseTokenCount": 40, "thoughtsTokenCount": 10}})
        s.says("Done.")
        self.until(lambda: ("done", 1) in self.told)
        self.assertEqual(self.live.total, 1050)
        self.assertEqual(usage.total(1)[0] - before[1], 1050)
        self.assertEqual(dict(usage.split(1))["Quick actions"] - before[0].get("Quick actions", 0), 1050)
        kept = (config.FOLDER / "usage.json").read_text("utf-8")
        self.assertNotIn("Done.", kept, "only numbers are kept")

    def test_gemini_is_told_what_is_serious_where_it_matters(self):
        by = {d["name"]: d for d in tools.gemini_tools()[0]["functionDeclarations"]}
        for name in ("click", "press_key"):
            self.assertIn("deletes", by[name]["parameters"]["properties"]["serious"]["description"])
        for t in tools.mcp_tools():
            if "serious" in t["inputSchema"]["properties"]:
                self.assertIn("deletes", t["inputSchema"]["properties"]["serious"]["description"])
        for words in ("Sending this mail to Ravi right away.", "Opening it now."):
            self.assertTrue(live.PROMISE.search(words), words)
        for words in ("The meeting is at five.", "To make tea, boil water."):
            self.assertFalse(live.PROMISE.search(words), words)

    def test_a_conversation_does_not_grow_without_end(self):
        for size, (most, left) in live.MEMORY.items():
            self.cfg.memory = size
            c = self.live._setup("m", None)["setup"]["contextWindowCompression"]
            self.assertEqual((c["triggerTokens"], c["slidingWindow"]["targetTokens"]), (str(most), str(left)))

    def test_the_same_screen_is_sent_once_in_a_request(self):
        s, real = self.ask(), tools.call
        self.addCleanup(setattr, tools, "call", real)
        screen = ["A long list"]
        tools.call = lambda name, args, cfg, a: (screen[0], None) if name == "see_screen" else ("Clicked." + tools.LOOK_AGAIN, None)
        s.uses(("see_screen", {}))
        self.until(lambda: len(s.results()) == 1)
        s.uses(("click", {}))
        self.until(lambda: len(s.results()) == 2)
        screen[0] = "Another list"
        s.uses(("click", {}))
        self.until(lambda: len(s.results()) == 3)
        first, second, third = (r["response"] for r in s.results())
        self.assertEqual(first["result"], "A long list")
        self.assertEqual(second, {"result": "Clicked.", "screen_now": live.SAME})
        self.assertEqual(third["screen_now"], "Another list")
        self.live.text("next")  # a new request always gets the whole list
        self.until(lambda: self.live.turn == 2 and self.live.seen == "")

    def test_speaking_over_buddy_silences_it_at_once(self):
        s = self.ask()
        s.says("A long story", b"\5\0", done=False)
        self.until(lambda: self.speaker.played)
        self.live.begin(b"\0\0")
        self.assertEqual(self.speaker.played, b"")
        s.says("old words", b"\6\0", done=False)  # still on its way when the owner spoke
        s.news.put({"serverContent": {"interrupted": True}})
        s.news.put({"serverContent": {"turnComplete": True}})
        self.live.more(b"\0\0")
        self.live.end()
        self.until(lambda: "activityEnd" in s.sent[-1].get("realtimeInput", {}))
        time.sleep(0.05)
        self.assertEqual(self.speaker.played, b"")
        self.assertNotIn(("done", 2), self.told, "the end of the old answer is not the end of the new one")
        s.says("Yes?", b"\7\0")
        self.until(lambda: ("done", 2) in self.told)
        self.assertEqual(self.speaker.played, b"\7\0")
        self.assertNotIn("old words", str(self.told))

    def test_speaking_stops_the_steps_in_progress(self):
        s, done, real = self.ask(), [], tools.call
        self.addCleanup(setattr, tools, "call", real)

        def slow(name, args, cfg, a):
            done.append(args["path"])
            a.cancel.wait(2)
            return "ok", None
        tools.call = slow
        s.uses(*(("read_file", {"path": str(i)}) for i in range(3)))
        self.until(lambda: done)
        self.live.begin(b"\0\0")
        self.until(s.results)
        self.assertEqual(done, ["0"])
        self.assertIn("The owner spoke", s.results()[1]["response"]["error"])

    def test_cancelled_steps_are_not_reported_back(self):
        s = self.ask()
        s.news.put({"toolCallCancellation": {"ids": ["0"]}})
        s.uses(("system_info", {}), ("list_folders_allowed", {}))
        self.until(s.results)
        self.assertEqual([r["id"] for r in s.results()], ["1"])

    def test_stop_means_no_words_and_no_steps(self):
        s = self.ask()
        self.live.stop()
        s.says("still going", done=False)
        s.uses(("system_info", {}))
        self.until(s.results)
        self.assertIn("Stopped by the owner", s.results()[0]["response"]["error"])
        self.assertEqual(self.speaker.played, b"")
        self.assertFalse(self.live.busy)
        s.news.put({"serverContent": {"turnComplete": True}})
        self.ask("hello again")
        s.says("Hi!", b"\5\0")
        self.until(lambda: self.speaker.played)

    def test_moves_to_another_model_when_one_is_refused(self):
        self.refusals = [Closed(1011, "You exceeded your current quota")]
        s = self.ask()
        self.assertEqual(s.sent[0]["setup"]["model"], "models/" + live.MODELS[1])
        self.assertEqual(self.live.models[0], live.MODELS[1])

    def test_says_so_when_nothing_works(self):
        self.refusals = [Closed(1011, "quota")] * 3
        self.live.text("hi")
        self.until(lambda: self.told)
        self.assertIn("usage limit", self.told[0][1])
        self.assertFalse(self.live.busy)

    def test_wrong_key_is_not_tried_everywhere(self):
        self.refusals = [Closed(1007, "API key not valid")] * 3
        self.live.text("hi")
        self.until(lambda: self.told)
        self.assertEqual(len(self.servers), 1)

    def test_reconnects_with_its_memory(self):
        s = self.ask()
        s.news.put({"sessionResumptionUpdate": {"newHandle": "H", "resumable": True}})
        s.says("ok")
        self.until(lambda: ("done", 1) in self.told)
        s.close()  # Gemini hangs up after two quiet minutes
        self.until(lambda: self.live.ws is None)
        self.ask("again")
        self.assertEqual(self.servers[1].sent[0]["setup"]["sessionResumption"], {"handle": "H"})
        self.assertNotIn("problem", [t[0] for t in self.told])

    def test_a_lost_connection_is_reported(self):
        self.ask().close()
        self.until(lambda: self.told)
        self.assertIn("lost", self.told[0][1])

    def test_runaway_is_stopped(self):
        s = self.ask()
        for _ in range(policy.MAX_ACTIONS + 3):
            s.uses(("list_folders_allowed", {}))
        self.until(lambda: len(s.results()) == policy.MAX_ACTIONS + 3)
        self.assertIn("Limit reached", s.results()[-1]["response"]["error"])


class Hearing(Base):
    def setUp(self):
        self.log, self.ears = [], None
        self.ears = audio.Ears(lambda on: self.log.append(("maybe", on)), lambda b: self.log.append(("begin", len(b))),
                               lambda b: self.log.append(("more",)), lambda: self.log.append(("end",)))

    def feed(self, ms, loud):
        for i in range(ms // audio.FRAME_MS):
            f = array("h", (int(math.sin((i * audio.FRAME + j) * 0.09) * loud) for j in range(audio.FRAME)))
            self.ears.push(f, audio.loudness(f))
        got, self.log[:] = [k for k in self.log if k != ("more",)], []
        return [k[0] if k[0] != "maybe" else k for k in got]

    def test_hears_speech_quickly_and_keeps_the_start(self):
        self.assertEqual(self.feed(3000, HUSH), [])
        self.assertEqual(self.feed(150, LOUD), [("maybe", True)], "Buddy pauses within a sixth of a second")
        self.assertEqual(self.feed(150, LOUD), ["begin"])
        self.assertEqual(self.feed(600, LOUD) + self.feed(450, HUSH) + self.feed(600, LOUD), [], "a pause for thought is not the end")
        self.assertEqual(self.feed(750, HUSH), ["end"])

    def test_a_click_only_pauses_buddy_for_a_moment(self):
        self.assertEqual(self.feed(120, LOUD) + self.feed(300, HUSH), [("maybe", True), ("maybe", False)])

    def test_quiet_speech_is_heard(self):
        self.feed(2000, HUSH)
        self.assertIn("begin", self.feed(500, 90))
        self.assertGreater(self.ears.gain, 10, "and turned up")

    def test_steady_noise_is_not_speech_for_ever(self):
        self.feed(60_300, LOUD)
        self.assertFalse(self.ears.talking and self.ears.length > 100)

    def test_pausing_ends_what_was_being_said(self):
        self.feed(500, LOUD)
        self.ears.stop()
        self.assertEqual(self.log, [("end",)])

    def test_sounds_are_valid(self):
        for name in audio.NOTES:
            self.assertTrue(audio.synth(name).startswith(b"RIFF"))


class Choosing(Base):
    """Two pretend microphones: the owner speaks near only one of them."""

    def listen(self, near, choose=True, seconds=2.5):
        t0 = time.monotonic()

        class Pretend:
            def __init__(self, name=""):
                self.loud, self.n = (3000 if (name or "usb") == near else 20), 0

            def read(self):
                out = b""
                while t0 + self.n * 0.03 < time.monotonic():
                    speaking = 1 < self.n * 0.03 < 2
                    out += array("h", [self.loud if speaking else 20, -self.loud if speaking else -20] * (audio.FRAME // 2)).tobytes()
                    self.n += 1
                return out

            def close(self):
                pass

        class Quiet(Speaker):
            stay = hold = lambda *_: None
        for name, new in (("EchoFreeMic", Pretend), ("PlainMic", Pretend), ("microphones", lambda: (["usb", "laptop"], "usb"))):
            self.addCleanup(setattr, audio, name, getattr(audio, name))
            setattr(audio, name, new)
        heard, moved = [], []
        m = audio.Mic(lambda on: None, heard.append, lambda s: None, lambda: None, Quiet(), "", choose, moved.append)
        time.sleep(seconds)
        m.close()
        self.assertIsNone(m.error)
        return bool(heard), moved, m.name

    def test_finds_the_microphone_that_hears_the_owner(self):
        self.assertEqual(self.listen("laptop"), (True, ["laptop"], "laptop"))

    def test_stays_when_it_already_hears_them(self):
        self.assertEqual(self.listen("usb"), (True, [], ""))

    def test_keeps_the_microphone_the_owner_chose(self):
        self.assertEqual(self.listen("laptop", False), (False, [], ""))
