"""The microphone with Buddy's own voice removed, using the echo canceller that
comes with Windows. This is what lets the owner talk over Buddy."""

import ctypes
from ctypes import POINTER, Structure, byref, c_int, c_long, c_short, c_uint, c_ushort, c_void_p

from .win import GUID, Com, Problem, com_ready

_MODE = "6F52C567-0360-4BD2-9617-CCBF1421C939"
ROOM = 32_000  # bytes: one second


class _Key(Structure):
    _fields_ = [("set", GUID), ("id", c_uint)]


class _Value(Structure):
    _fields_ = [("kind", c_ushort), ("pad", c_ushort * 3), ("number", c_int), ("rest", c_int * 3)]


class Format(Structure):
    _layout_, _pack_ = "ms", 1
    _fields_ = [("tag", c_ushort), ("channels", c_ushort), ("rate", c_uint), ("bytes", c_uint), ("align", c_ushort), ("bits", c_ushort), ("extra", c_ushort)]


class _Media(Structure):
    _fields_ = [("major", GUID), ("sub", GUID), ("fixed", c_int), ("packed", c_int), ("sample", c_uint), ("form", GUID),
                ("unknown", c_void_p), ("size", c_uint), ("data", c_void_p)]


class _Output(Structure):
    _fields_ = [("buffer", c_void_p), ("status", c_uint), ("time", ctypes.c_longlong), ("length", ctypes.c_longlong)]


def microphones():
    """The names of the microphones in use, in Windows' order, and the default one."""
    com_ready()
    all_ = Com.create("BCDE0395-E52F-467C-8E3D-C4579291692E", "A95664D2-9614-4F35-A746-DE8DB63617E6")

    def name(device):
        v = _Value()
        key = _Key(GUID("A45C254E-DF1C-4EFD-8020-67D146A850E0"), 14)
        device.obj(4, (c_uint,), 0).call(5, (POINTER(_Key), POINTER(_Value)), byref(key), byref(v))
        text = c_void_p.from_address(ctypes.addressof(v) + 8).value
        return ctypes.wstring_at(text) if v.kind == 31 and text else ""
    found = all_.obj(3, (c_int, c_uint), 1, 1)
    names = [name(found.obj(4, (c_uint,), i)) for i in range(found.get(3, c_uint))]
    if not names:
        raise Problem("No microphone was found.")
    return names, name(all_.obj(4, (c_int, c_int), 1, 0))


class _Buffer:
    """The IMediaBuffer that Windows writes the sound into."""

    def __init__(self):
        self.space, self.used = (ctypes.c_char * ROOM)(), 0
        W = ctypes.WINFUNCTYPE
        self._keep = (W(c_long, c_void_p, c_void_p, POINTER(c_void_p))(self._query), W(c_uint, c_void_p)(lambda p: 2), W(c_uint, c_void_p)(lambda p: 1),
                      W(c_long, c_void_p, c_uint)(self._set), W(c_long, c_void_p, POINTER(c_uint))(self._max),
                      W(c_long, c_void_p, POINTER(c_void_p), POINTER(c_uint))(self._where))
        self._table = (c_void_p * 6)(*(ctypes.cast(f, c_void_p).value for f in self._keep))
        self._head = c_void_p(ctypes.addressof(self._table))
        self.ptr = ctypes.addressof(self._head)

    def _query(self, me, iid, out):
        out[0] = me
        return 0

    def _set(self, me, n):
        self.used = min(n, ROOM)
        return 0

    def _max(self, me, out):
        out[0] = ROOM
        return 0

    def _where(self, me, data, n):
        if data:
            data[0] = ctypes.addressof(self.space)
        if n:
            n[0] = self.used
        return 0


class EchoFreeMic:
    """Must be made, read and closed on one thread that has called com_ready()."""

    def __init__(self, name="", rate=16_000):
        self.dmo = Com.create("745057C7-F353-4F2D-A7EE-58434477730E", "D8AD0F58-5494-4102-97C5-EC798E59BCF4")
        store = self.dmo.obj(0, (POINTER(GUID),), byref(GUID("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99")))
        # 2 = one microphone with echo cancelling; 3 = Windows collects the sound itself
        names = microphones()[0]
        # The low half picks the microphone, the high half the speaker (-1 is the default one).
        which = names.index(name) if name in names else 0xFFFF
        for id, kind, number in ((2, 3, 0), (3, 11, 0xFFFF), (4, 3, ctypes.c_int(0xFFFF0000 | which).value)):
            store.call(6, (POINTER(_Key), POINTER(_Value)), byref(_Key(GUID(_MODE), id)), byref(_Value(kind=kind, number=number)))
        self._form = Format(1, 1, rate, rate * 2, 2, 16, 0)
        kind = _Media(GUID("73647561-0000-0010-8000-00AA00389B71"), GUID("00000001-0000-0010-8000-00AA00389B71"), 1, 0, 2,
                      GUID("05589F81-C356-11CE-BF01-00AA0055595A"), None, ctypes.sizeof(self._form), ctypes.addressof(self._form))
        self.dmo.call(9, (c_uint, POINTER(_Media), c_uint), 0, byref(kind), 0)
        self.dmo.call(18)
        self._buffer = _Buffer()

    def read(self):
        """Whatever sound has arrived since the last call, as bytes."""
        got = b""
        while True:
            self._buffer.used = 0
            out, status = _Output(self._buffer.ptr), c_uint()
            self.dmo.call(22, (c_uint, c_uint, POINTER(_Output), POINTER(c_uint)), 0, 1, byref(out), byref(status))
            got += self._buffer.space.raw[:self._buffer.used]
            if not out.status & 0x01000000:  # nothing more is waiting
                return got

    def close(self):
        self.dmo.call(19)
        self.dmo = None
