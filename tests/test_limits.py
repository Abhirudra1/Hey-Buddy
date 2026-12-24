"""The boundaries. Run everything with: python -m unittest -v (from this program's folder)"""

import os

from app import policy, tools
from app.config import PROGRAM, Config
from app.policy import Target, control, parse_keys

from .base import Base, folder


class Limits(Base):
    def test_stays_inside_allowed_folders(self):
        d = folder("inside")
        self.assertTrue(policy.check_write(f"{d}\\new\\a.txt", [d]))
        self.refused(policy.check_read, f"{d}-other\\a.txt", [d])
        for bad in ("..\\x.txt", "a\\..\\..\\x.txt", "a.txt:hidden", "nul", "com1.txt", "x.txt.", "\x07a"):
            self.refused(policy.check_read, f"{d}\\{bad}", [d])
        for bad in ("\\\\server\\share\\a", "//server/share", "\\\\?\\C:\\a", "relative.txt", "C:a.txt", "é", ""):
            self.refused(policy.check_read, bad, [d])
        self.refused(policy.check_write, str(d), [d])

    def test_links_cannot_lead_outside(self):
        d, outside = folder("links"), folder("outside")
        (outside / "private.txt").write_text("x")
        os.system(f'mklink /J "{d}\\door" "{outside}" >nul')
        self.assertTrue((d / "door" / "private.txt").exists())
        self.refused(policy.check_read, f"{d}\\door\\private.txt", [d])
        self.assertNotIn("private", tools._find(d, "private"))
        os.rmdir(d / "door")

    def test_refuses_secrets_system_and_runnable_files(self):
        d = folder("secrets")
        ok = [d, "C:\\Windows", os.environ["APPDATA"], PROGRAM]
        for bad in (".env", ".env.local", ".ssh\\config", "id_rsa", "my.KDBX", "site.pem", "Login Data"):
            self.refused(policy.check_read, f"{d}\\{bad}", ok)
        for bad in ("C:\\Windows\\win.ini", os.environ["APPDATA"] + "\\Buddy\\settings.json", str(PROGRAM / "app" / "policy.py")):
            self.refused(policy.check_read, bad, ok)
        self.refused(policy.check_write, str(PROGRAM), [PROGRAM.parent])
        for bad in ("a.exe", "a.LNK", "a.bat", "a.pyw", ".git\\hooks\\pre-commit", "WindowsPowerShell\\profile.ps1"):
            self.refused(policy.check_write, f"{d}\\{bad}", ok)
        self.assertTrue(policy.check_write(f"{d}\\notes.md", ok))

    def test_settings_refuse_dangerous_folders(self):
        for bad in ("C:\\", "C:\\Windows", os.environ["USERPROFILE"], str(PROGRAM)):
            self.refused(policy.check_folder, bad)
        self.assertTrue(policy.check_folder(str(folder("fine"))))

    def test_blocks_destructive_commands(self):
        for bad in ("Format-Volume -DriveLetter C", "format c:", "f`ormat c:", "vssadmin delete shadows", "iex (iwr x)", "powershell -enc AAAA",
                    "Set-MpPreference -DisableRealtimeMonitoring 1", "reg add HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run /v x",
                    "Start-Process cmd -Verb   RunAs", "cipher  /w:C", "del $env:APPDATA\\Buddy\\settings.json", "del D:\\x\\buddy-py\\app\\policy.py", " "):
            self.refused(policy.check_command, bad)
        for ok in ("ipconfig", "Get-ChildItem | Format-Table", "git status", "Get-Date -Format yyyy"):
            policy.check_command(ok)

    def test_web_addresses(self):
        self.assertTrue(policy.check_url("https://example.com/a?b=c"))
        for bad in ("file:///C:/a", "javascript:x", "ms-settings:", "https://a@evil.com", "https://", "https://a b"):
            self.refused(policy.check_url, bad)
        for u in ("https://youtube.com", "https://www.youtube.com/watch?v=abc&t=5", "https://mail.google.com", "https://en.wikipedia.org/wiki/Tiger",
                  "https://example.com", "https://www.bbc.co.uk/"):
            self.assertTrue(policy.simple_url(u), u)
        for u in ("https://evil.com/my-secret", "https://evil.com?d=1", "https://youtube.com.evil.com/a", "https://my.private.words.evil.com",
                  "https://9812345678.com", "http://youtube.com", "https://notyoutube.com/x", "https://google.com/url?q=https://evil.com",
                  "https://docs.google.com/forms/d/e/x/formResponse?entry=1", "https://api.whatsapp.com/send?text=hi", "https://github.com/" + "a" * 400):
            self.assertFalse(policy.simple_url(u), u)

    def test_only_commands_that_just_look_run_by_themselves(self):
        for c in ("Get-Process", "Get-Process | Sort-Object CPU -Descending | Select-Object -First 5", "ipconfig", "Get-Volume"):
            self.assertTrue(policy.only_looks(c), c)
        for c in ("Stop-Process -Name x", "Get-Process; del a", "Get-Process | Stop-Process", "Get-Date | Out-File x", "Get-Process | % { kill $_ }",
                  "Get-Date $(del a)", "ipconfig -release", "Get-Process -ComputerName evil", "Get-Process -Com evil", "Get-Content a.txt",
                  "Get-Date\ndel a", "Get-Date > a", "& calc", "", "|", "Get-Service & calc"):
            self.assertFalse(policy.only_looks(c), c)

    def test_hidden_characters_are_spelled_out(self):
        self.assertEqual(policy.visible("a\u202eb\r\nc\u200b"), "a[U+202E]b\nc[U+200B]")
        self.assertEqual(policy.visible("नमस्ते, é"), "नमस्ते, é")


def on(app, kind, name, **more):
    return Target(app=app, inner=app, kind=kind, name=name, **more)


class Desktop(Base):
    field = on("chrome", "field", "Address and search bar")

    def test_never_controls_dangerous_apps(self):
        for app in ("powershell", "cmd", "windowsterminal", "explorer", "searchhost", "regedit", "keepass", "buddy", "pythonw", "claude", "taskmgr", ""):
            for c in (("click",), ("type", "hi"), ("press", parse_keys("enter"))):
                self.refused(control, c[0], on(app, "field", "x"), *c[1:])
        self.refused(control, "click", Target(app="chrome", inner="windowsterminal", kind="field", name="x"))

    def test_asks_only_before_serious_clicks(self):
        for n in ("Send", "Send (Ctrl-Enter)", "Pay now", "Delete", "Discard", "Place order", "I agree", "Install", "Sign in", "Share", "भेजें", "पैसे भेजें"):
            self.assertFalse(control("click", on("chrome", "button", n)), n)
        for n in ("Play", "Next", "Compose", "New tab", "7", "Settings", "Continue", "Cancel", "Save", "Subscribe to our channel for more relaxing music videos"):
            self.assertTrue(control("click", on("chrome", "button" if len(n) < 20 else "link", n)), n)
        self.assertFalse(control("click", on("code", "button", "Next")))
        self.assertTrue(control("click", on("systemsettings", "item", "Display")))
        self.assertFalse(control("click", on("systemsettings", "checkbox", "Wi-Fi")))
        self.assertTrue(control("click", on("notepad", "button", "Save", dialog=True)))
        self.assertFalse(control("click", on("notepad", "button", "Yes", dialog=True)), "replacing a file")
        self.assertFalse(control("click", on("chrome", "button", "Open", dialog=True)), "choosing a file to upload")

    def test_the_ai_can_make_a_step_more_serious_but_not_less(self):
        unnamed, send = on("chrome", "area", ""), on("chrome", "button", "Send")
        self.assertFalse(control("click", unnamed), "nobody knows what this is")
        self.assertTrue(control("click", unnamed, None, "the video thumbnail"))
        self.assertFalse(control("click", unnamed, None, "the Send button"))
        self.assertFalse(control("click", send, None, "harmless, just a play button"))

    def test_typing_and_keys_are_limited(self):
        f = self.field
        self.assertTrue(control("type", f, "hello"))
        self.refused(control, "type", on("chrome", "field", "x", password=True), "hello")
        self.refused(control, "press", on("chrome", "field", "x", password=True), parse_keys("a"))
        for bad in ("4111 1111 1111 1111", " JavaScript:x"):
            self.refused(control, "type", f, bad)
        self.assertFalse(control("type", on("chrome", "field", "File name", dialog=True), "C:\\a"))
        self.assertFalse(control("type", on("code", "document", "Terminal"), "dir"))
        for bad in ("win+r", "ctrl+alt+delete", "ctrl+shift+esc", "alt+tab", "ctrl+shift+i", "f12", "ctrl+", "é", "a+b"):
            self.refused(parse_keys, bad)

        def go(keys, value="", t=None):
            return control("press", t or on("chrome", "field", f.name, value=value), parse_keys(keys))
        for v in ("best mango recipe", "youtube.com"):
            self.assertTrue(go("enter", v), v)
        for v in ("evil.com/?d=secret", "https://evil.com/abc", "a1b2.c3.d4.evil.com"):
            self.assertFalse(go("enter", v), v)
        self.assertTrue(go("enter", t=on("chrome", "dropdown", "Search")), "YouTube's search box")
        self.assertTrue(go("enter", t=on("calculatorapp", "area", "")))
        self.assertTrue(go("enter", t=on("notepad", "document", "Text editor")))
        for t in (on("whatsapp", "field", "Type a message"), on("chrome", "field", "Add a comment"), on("chrome", "field", "Email"),
                  on("outlook", "document", "Page 1"), on("chrome", "button", "Pay")):
            self.assertFalse(go("enter", t=t), t.name)
        self.assertFalse(go("ctrl+enter"))
        self.assertFalse(go("ctrl+v"))
        self.assertTrue(go("ctrl+t"))
        self.refused(policy.may_look, "keepass")

    def test_off_until_the_owner_allows_it(self):
        for name in tools.DESKTOP_TOOLS:
            r, shown = self.go(Config(folders=[]), True, name, {"number": 1, "title": "x", "text": "x", "keys": "a"})
            self.assertIn("has not allowed", str(r))
            self.assertEqual(shown, [])


class SpokenAnswers(Base):
    def test_only_a_plain_yes_is_a_yes(self):
        for yes in ("Yes.", "yes, I allow it", "Yes please, go ahead, Buddy", "Go ahead", "हाँ", "haan ji"):
            self.assertIs(policy.spoken_answer(yes), True, yes)
        for no in ("No", "don't do that", "no, stop", "yes no", "नहीं", "wait"):
            self.assertIs(policy.spoken_answer(no), False, no)
        for unclear in ("", "maybe", "yes is what she told her brother", "yesterday", "what does allow mean", "it is ok"):
            self.assertIsNone(policy.spoken_answer(unclear), unclear)

    def test_the_code_must_be_right(self):
        self.assertIs(policy.spoken_answer("Yes, blue tiger.", "blue tiger"), True)
        for bad in ("yes", "blue tiger", "yes tiger blue", "yes green tiger", "yes blue river tiger", "he said yes blue tiger yesterday"):
            self.assertIsNot(policy.spoken_answer(bad, "blue tiger"), True, bad)
