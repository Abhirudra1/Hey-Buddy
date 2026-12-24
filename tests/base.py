import atexit, os, shutil, sys, threading, unittest

sys.dont_write_bytecode = True
from app import config, tools
from app.config import PROGRAM
from app.win import Problem

# Tests cannot use %TEMP%: it is inside AppData, which is off limits to Buddy.
# Each run has its own folder, so test files can run side by side.
ROOT = PROGRAM.parent / f"buddy-test-{os.getpid()}"
config.FOLDER = ROOT / "settings"
config.FOLDER.mkdir(parents=True)
atexit.register(shutil.rmtree, ROOT, ignore_errors=True)


def folder(name):
    d = ROOT / name
    d.mkdir()
    return d


class Base(unittest.TestCase):
    def refused(self, f, *a):
        with self.assertRaises(Problem, msg=str(a)):
            f(*a)

    def go(self, cfg, yes, name, args):
        """Use a tool as the AI would, with the owner always giving the same answer."""
        shown = []
        a = tools.Approval(lambda t, d: (shown.append(f"{t}|{d}"), yes)[1], lambda: False, threading.Event(), "test")
        try:
            return tools.call(name, args, cfg, a)[0], shown
        except Problem as e:
            return e, shown
