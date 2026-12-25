"""Speakers on a Mac, through Core Audio. For trying things out before the Pi is ready.

macOS keeps Bluetooth pairing to itself, so new speakers are connected in System Settings.
"""
from __future__ import annotations

import asyncio
import ctypes
import ctypes.util
import sys

from ..ports import CassettaError, Speaker

SYSTEM = 1
KINDS = {"blue": "bluetooth", "blea": "bluetooth", "usb ": "usb", "hdmi": "hdmi", "dprt": "hdmi", "bltn": "builtin"}
VIRTUAL = {"virt", "grup"}  # recording tools and the like, not speakers


def code(text: str) -> int:
    return int.from_bytes(text.encode(), "big")


class Address(ctypes.Structure):
    _fields_ = [("selector", ctypes.c_uint32), ("scope", ctypes.c_uint32), ("element", ctypes.c_uint32)]


class CoreAudio:
    def __init__(self):
        if sys.platform != "darwin":
            raise SystemExit("These speakers only work on a Mac")
        self._ca = ctypes.CDLL(ctypes.util.find_library("CoreAudio"))
        self._cf = ctypes.CDLL(ctypes.util.find_library("CoreFoundation"))
        self._cf.CFStringGetCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_long, ctypes.c_uint32]
        self._cf.CFStringGetCString.restype = ctypes.c_bool
        self._cf.CFRelease.argtypes = [ctypes.c_void_p]

    def _read(self, obj: int, selector: str, scope: str = "glob") -> bytes:
        address, size = Address(code(selector), code(scope), 0), ctypes.c_uint32()
        if self._ca.AudioObjectGetPropertyDataSize(obj, ctypes.byref(address), 0, None, ctypes.byref(size)):
            return b""
        data = ctypes.create_string_buffer(size.value)
        if self._ca.AudioObjectGetPropertyData(obj, ctypes.byref(address), 0, None, ctypes.byref(size), data):
            return b""
        return data.raw[:size.value]

    def _text(self, obj: int, selector: str) -> str:
        raw = self._read(obj, selector)
        if len(raw) != 8:
            return ""
        ref, out = int.from_bytes(raw, sys.byteorder), ctypes.create_string_buffer(1024)
        ok = self._cf.CFStringGetCString(ref, out, len(out), 0x08000100)  # UTF-8
        self._cf.CFRelease(ref)
        return out.value.decode() if ok else ""

    def _number(self, obj: int, selector: str) -> int:
        return int.from_bytes(self._read(obj, selector), sys.byteorder)

    def outputs(self) -> list[tuple[int, str, str, str, bool]]:
        """(device, uid, name, transport, is default) for everything that can play sound."""
        raw, default = self._read(SYSTEM, "dev#"), self._number(SYSTEM, "dOut")
        devices = [int.from_bytes(raw[i:i + 4], sys.byteorder) for i in range(0, len(raw), 4)]
        return [(d, self._text(d, "uid "), self._text(d, "lnam"),
                 self._number(d, "tran").to_bytes(4, "big").decode("latin-1"), d == default)
                for d in devices if self._read(d, "stm#", "outp")]

    def set_default(self, device: int) -> bool:
        address, value = Address(code("dOut"), code("glob"), 0), ctypes.c_uint32(device)
        return self._ca.AudioObjectSetPropertyData(SYSTEM, ctypes.byref(address), 0, None, 4, ctypes.byref(value)) == 0


class MacAudio:
    def __init__(self, system=None):
        self._system = system or CoreAudio()

    async def speakers(self) -> list[Speaker]:
        found = await asyncio.to_thread(self._system.outputs)
        return [Speaker(uid, name, KINDS.get(transport, "other"), active=default)
                for _, uid, name, transport, default in found if transport not in VIRTUAL or default]

    async def scan(self) -> list[Speaker]:
        raise CassettaError("On a Mac, connect new speakers in System Settings, under Bluetooth. Then open this page again.")

    async def use(self, speaker_id: str) -> None:
        for device, uid, *_ in await asyncio.to_thread(self._system.outputs):
            if uid == speaker_id:
                if not await asyncio.to_thread(self._system.set_default, device):
                    raise CassettaError("Couldn't switch to that speaker.")
                return
        raise CassettaError("Can't find that speaker. Is it turned on and connected?")
