import json, subprocess, threading, time

from app import claude, config, policy, tools, win
from app.config import PROGRAM, Config
from app.win import Problem

from .base import Base, folder


class Tools(Base):
    def test_everyday_changes_just_happen_and_serious_ones_ask(self):
        d = folder("severity")
        cfg, file, sub = Config(folders=[str(d)]), d / "a.txt", d / "sub"
        args = {"path": str(file), "content": "line1\nTAIL"}

        def quiet(name, **a):
            r, shown = self.go(cfg, False, name, a)
            self.assertEqual((shown, isinstance(r, Problem)), ([], False), (name, r))

        def asks(name, **a):
            r, shown = self.go(cfg, False, name, a)
            self.assertEqual((len(shown), isinstance(r, Problem)), (1, True), name)
            return shown[0]
        self.assertIn("TAIL", asks("write_file", **args, serious=True))
        self.assertFalse(file.exists(), "the AI called it serious, so it had to ask")
        quiet("write_file", **args)
        self.assertEqual(file.read_bytes(), b"line1\nTAIL")
        shown = asks("write_file", **args)
        self.assertTrue("Replace" in shown and "a.txt" in shown and shown.endswith("TAIL"))
        quiet("make_folder", path=str(sub))
        quiet("move_path", **{"from": str(file), "to": f"{sub}\\b.txt"})
        self.assertTrue(not file.exists() and (sub / "b.txt").exists())
        asks("move_path", **{"from": str(sub), "to": f"{d}\\other"})
        asks("recycle_path", path=f"{sub}\\b.txt")
        self.assertTrue((sub / "b.txt").exists())
        self.assertEqual(self.go(cfg, True, "recycle_path", {"path": f"{sub}\\b.txt"})[0], "Moved to the Recycle Bin.")
        asks("run_command", command="echo hi")
        quiet("run_command", command="Get-Date")
        asks("open_url", url="https://example.com/page")

    def test_a_step_once_called_serious_stays_so(self):
        d, asked = folder("stays"), []
        a = tools.Approval(lambda t, _: asked.append(t), lambda: True, threading.Event(), "test")
        for serious in (True, False, None):
            args = {"path": str(d / "new"), **({} if serious is None else {"serious": serious})}
            with self.assertRaises(Problem):
                tools.call("make_folder", args, Config(folders=[str(d)]), a)
        self.assertEqual(len(asked), 3)
        self.assertFalse((d / "new").exists())
        # The same for a click, whose question is worded differently when it need not be asked.
        spot = policy.Target("chrome", "Mail", "button", "Archive")
        real = tools.desktop.by_position
        self.addCleanup(setattr, tools.desktop, "by_position", real)
        tools.desktop.by_position = lambda *_, **__: spot
        for serious in (True, False):
            with self.assertRaises(Problem):
                tools.call("click", {"x": 5, "y": 5, "about": "Archive it", "serious": serious}, Config(), a)
        self.assertEqual(len(asked), 5)

    def test_saying_it_is_not_serious_changes_nothing(self):
        for name, a in (("run_command", {"command": "echo hi"}), ("open_url", {"url": "https://example.com/x"})):
            self.assertEqual(len(self.go(Config(folders=[]), False, name, {**a, "serious": False})[1]), 1, name)

    def test_blocked_things_are_refused_without_asking(self):
        d = folder("blocked")
        for name, args in (("run_command", {"command": "vssadmin delete shadows"}), ("write_file", {"path": "C:\\Windows\\x.txt", "content": ""}),
                           ("move_path", {"from": f"{d}\\a.txt", "to": f"{d}\\a.exe"}), ("open_url", {"url": "file:///C:/x.exe"}),
                           ("recycle_path", {"path": str(d)}), ("open_path", {"path": "C:\\Windows\\System32\\cmd.exe"}), ("click_mouse", {}),
                           ("web_search", {"query": "x" * 200}), ("write_file", {"path": 5}), (None, None), ("volume", {"change": "up; calc"})):
            r, shown = self.go(Config(folders=[str(d)]), True, name, args)
            self.assertTrue(isinstance(r, Problem) and shown == [], name)

    def test_reads_and_finds(self):
        d = folder("read")
        cfg = Config(folders=[str(d)])
        (d / "Report.txt").write_text("hello")
        (d / "bin.dat").write_bytes(b"\xff\xfe\0")
        self.assertEqual(self.go(cfg, False, "read_file", {"path": f"{d}\\Report.txt"})[0], "hello")
        self.assertIsInstance(self.go(cfg, False, "read_file", {"path": f"{d}\\bin.dat"})[0], Problem)
        self.assertIn("Report.txt", self.go(cfg, False, "find_files", {"path": str(d), "name": "REPORT"})[0])
        self.assertIn("2 items", self.go(cfg, False, "list_folder", {"path": str(d)})[0])
        self.assertIn("Memory", self.go(cfg, False, "system_info", {})[0])

    def test_picks_apps_safely(self):
        apps = [("Google Chrome", "c"), ("Notepad", "n"), ("Notepad++", "np"), ("Uninstall Foo", "u"), ("Foo site", "https://foo")]
        for want, got in (("notepad", "n"), ("chrome", "c"), ("note", "n")):
            self.assertEqual(tools.pick_app(want, apps)[1], got)
        for bad in ("e", "foo", "cmd /c calc", ""):
            self.refused(tools.pick_app, bad, apps)

    def test_commands_are_contained(self):
        cmd, no, yes = win.system32("cmd.exe"), threading.Event(), threading.Event()
        yes.set()
        self.assertRegex(win.run(cmd, ["/c", "echo hello"], 20, no), "(?s)Exit code 0.*hello")
        start, slow = time.monotonic(), ["/c", "ping -n 30 127.0.0.1"]
        self.assertIn("Stopped after", win.run(cmd, slow, 1, no))
        self.assertIn("Stopped by", win.run(cmd, slow, 20, yes))
        self.assertLess(time.monotonic() - start, 12)


class ClaudeDesktop(Base):
    def ask(self, method, yes=False, **params):
        return claude.handle({"id": 1, "method": method, "params": params}, lambda *_: yes)

    def test_speaks_mcp(self):
        self.assertEqual(self.ask("initialize", protocolVersion="2025-06-18")["result"]["protocolVersion"], "2025-06-18")
        self.assertIsNone(claude.handle({"method": "notifications/initialized"}, None))
        self.assertEqual(self.ask("server/discover")["error"]["code"], -32601)
        found = {t["name"]: t for t in self.ask("tools/list")["result"]["tools"]}
        self.assertTrue(found["run_command"]["annotations"]["destructiveHint"])
        self.assertEqual(found["click"]["inputSchema"]["required"], [])

    def test_owner_switch_controls_claude(self):
        file = config.FOLDER / "settings.json"
        file.unlink(missing_ok=True)

        def call():
            return self.ask("tools/call", True, name="system_info", arguments={})["result"]
        self.assertIn("not turned on", call()["content"][0]["text"])
        Config(claude=True).save()
        self.assertFalse(call()["isError"])
        for damaged in ("{broken", '{"claude": "yes"}', "[]"):
            file.write_text(damaged)
            self.assertTrue(call()["isError"], "damaged settings must not open access")
        file.unlink()

    def test_keeps_other_claude_settings(self):
        d = folder("claude")
        f = d / "claude_desktop_config.json"
        f.write_text('{"theme":"dark","mcpServers":{"other":{"command":"x"}}}')
        claude._edit(d, True)
        v = json.loads(f.read_text("utf-8"))
        self.assertEqual((v["theme"], v["mcpServers"]["other"]["command"], v["mcpServers"]["buddy"]["args"][-1]), ("dark", "x", "mcp"))
        claude._edit(d, False)
        self.assertNotIn("buddy", f.read_text())
        f.write_text("{oops")
        self.refused(claude._edit, d, True)
        self.assertEqual(f.read_text(), "{oops")

    def test_works_over_a_real_pipe(self):
        asked = '{"id":1,"method":"tools/list"}\n{nope\n{"id":2,"method":"ping"}\n'
        p = subprocess.run([claude.python(False), "-I", str(PROGRAM / "Buddy.pyw"), "mcp"], input=asked.encode(), capture_output=True, timeout=30)
        got = [json.loads(line) for line in p.stdout.splitlines()]
        self.assertEqual([len(got), got[1]["error"]["code"], got[2]["result"]], [3, -32700, {}], p.stderr)


class Settings(Base):
    def test_key_is_encrypted_at_rest(self):
        c = Config(folders=[])
        self.refused(c.key)
        c.set_key(" test-key-123 ")
        c.save()
        self.assertNotIn("test-key-123", (config.FOLDER / "settings.json").read_text())
        self.assertNotIn(c.key_encrypted, repr(c))
        self.assertEqual(Config.load().key(), "test-key-123")
        c.set_key("")
        self.assertFalse(c.has_key())
        (config.FOLDER / "settings.json").unlink()


class Exceptions(Base):
    """Breaking a safety rule: possible for some, only through `override`, one action at a time."""

    def ask(self, cfg, answer, name, args):
        shown, clicks = [], []
        a = tools.Approval(lambda t, d: (clicks.append(t), True)[1], lambda: True, threading.Event(), "test",
                           lambda t, d: (shown.append(f"{t}|{d}"), answer)[1])
        try:
            return tools.call(name, args, cfg, a)[0], shown, clicks
        except Problem as e:
            return e, shown, clicks

    def test_only_the_owners_voice_can_lift_a_rule(self):
        d, other = folder("mine"), folder("elsewhere")
        (other / "note.txt").write_text("hello")
        cfg, args = Config(folders=[str(d)]), {"path": f"{other}\\note.txt"}
        self.assertIsInstance(self.go(cfg, True, "read_file", args)[0], Problem, "a click is not enough, and Claude Desktop has no way to ask")
        for no in (False, "Only the owner can ask for this."):
            r, shown, _ = self.ask(cfg, no, "read_file", args)
            self.assertTrue(isinstance(r, Problem) and len(shown) == 1 and "outside the folders" in shown[0])
        r, shown, clicks = self.ask(cfg, True, "read_file", args)
        self.assertEqual((r, len(shown), clicks), ("hello", 1, []))
        self.assertIsInstance(self.go(cfg, True, "read_file", args)[0], Problem, "it was for one action only")

    def test_every_broken_rule_is_shown_together_with_the_action(self):
        d, other = folder("mine2"), folder("elsewhere2")
        r, shown, _ = self.ask(Config(folders=[str(d)]), False, "write_file", {"path": f"{other}\\run.bat", "content": "echo TAIL"})
        self.assertTrue(isinstance(r, Problem) and len(shown) == 1 and not (other / "run.bat").exists())
        for part in ("outside the folders", "can run", "run.bat", "echo TAIL"):
            self.assertIn(part, shown[0])

    def test_some_rules_can_never_be_lifted(self):
        """Only asks for the decision. Nothing here is ever carried out."""
        d = folder("mine3")

        def final(check, *a):
            lifted = set()
            while True:
                try:
                    with policy.waiving(lifted):
                        check(*a)
                    self.fail(f"allowed: {a}")
                except policy.Rule as r:
                    self.assertNotIn(str(r), lifted)
                    lifted.add(str(r))  # as if the owner had said yes
                except Problem:
                    return
        folders = [str(d)]
        for path in (f"{d}\\.env", f"{PROGRAM}\\app\\policy.py", str(policy.FOLDER / "settings.json"), "C:\\Windows\\win.ini"):
            final(policy.check_read, path, folders)
        for path in ("C:\\Windows\\x.txt", "D:\\", "C:\\Users", str(PROGRAM.parent)):
            final(policy.check_write, path, folders)
        for command in ("schtasks /create /tr x; format-volume D", "Set-MpPreference -x 1", "notepad %appdata%\\buddy\\settings.json"):
            final(policy.check_command, command)

    def test_parts_of_windows(self):
        for app in ("explorer", "taskmgr", "searchhost"):
            t = policy.Target(app=app, name="Copy", kind="button")
            with self.assertRaises(policy.Rule) as why:
                policy.control("click", t)
            with policy.waiving([str(why.exception)]):
                self.assertTrue(policy.control("click", t))
                self.assertFalse(policy.control("click", policy.Target(app=app, name="Delete", kind="button")), "still asks")
                self.refused(policy.control, "type", policy.Target(app=app, kind="field", password=True), "x")
                self.refused(policy.control, "click", policy.Target(app="cmd", name="Copy", kind="button"))
            self.refused(policy.control, "click", t)


class Everyday(Base):
    def test_choosing_a_browser_profile(self):
        P = [("Default", "Work", ["A B", "ab.work@example.com", ""]), ("Profile 1", "Home", ["A B", "home@example.org", ""]), ("Profile 2", "home", ["C", "c@example.org", ""])]
        self.assertEqual(tools.pick_profile("work", P)[0], "Default")
        self.assertEqual(tools.pick_profile("c@example.org", P)[0], "Profile 2")
        self.assertEqual(tools.pick_profile("Profile 1", P)[0], "Profile 1")
        for unclear in ("home", "a b", "nobody"):
            self.refused(tools.pick_profile, unclear, P)
        self.assertEqual(tools.profile_label(P[0]), "Work (ab...rk@example.com)", "the whole address is not sent")

    def test_bad_values_are_refused_and_power_asks(self):
        plan = lambda name, a: tools._plan(name, a, Config(folders=[]), threading.Event())  # decides, and does nothing
        for name, a in (("window", {"action": "explode"}), ("media", {"action": "calc"}), ("open_settings_page", {"page": "../x"}),
                        ("open_browser", {"browser": "cmd"}), ("remind_me", {"minutes": 1, "text": "x"}), ("open_browser", {"address": "file:///C:/x"})):
            self.refused(plan, name, a)
        for action in ("sleep", "restart", "shut_down", "sign_out"):
            self.assertTrue(plan("power", {"action": action}).ask, action)
