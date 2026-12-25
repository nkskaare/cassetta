"""Speakers on Raspberry Pi OS: BlueZ for Bluetooth, PipeWire for where sound goes.

Needs `bluetoothctl` and `pactl` (packages bluez, pulseaudio-utils, libspa-0.2-bluetooth).
IDs are "bt:<address>" for Bluetooth and "sink:<name>" for anything plugged in.
"""
from __future__ import annotations

import asyncio
import json
import re

from ..ports import CassettaError, Speaker
from .process import run

ADDRESS = re.compile(r"[0-9A-F]{2}(:[0-9A-F]{2}){5}")
DEVICE = re.compile(r"^Device ([0-9A-F:]{17}) (.+)$", re.M)
SCAN_SECONDS = 10


def sink_kind(name: str) -> str:
    return "usb" if "usb" in name else "hdmi" if "hdmi" in name else "other"


def address_of(sink_name: str) -> str | None:
    m = re.match(r"bluez_output\.([0-9A-Fa-f_:]{17})", sink_name)
    return m[1].replace("_", ":").upper() if m else None


class LinuxAudio:
    def __init__(self, run=run, wait_seconds: float = 1):
        self._run, self._wait = run, wait_seconds

    async def _sinks(self) -> list[dict]:
        code, out = await self._run("pactl", "-f", "json", "list", "sinks")
        if code:
            raise CassettaError("Cassetta's sound system isn't running.")
        return json.loads(out)

    async def _bluetooth(self, *filter: str) -> list[tuple[str, str]]:
        code, out = await self._run("bluetoothctl", "devices", *filter)
        return DEVICE.findall(out) if code == 0 else []

    async def speakers(self) -> list[Speaker]:
        sinks = await self._sinks()
        _, default = await self._run("pactl", "get-default-sink")
        default = default.strip()
        paired = [Speaker(f"bt:{a}", name, "bluetooth", active=address_of(default) == a)
                  for a, name in await self._bluetooth("Paired")]
        wired = [Speaker(f"sink:{s['name']}", s.get("description") or s["name"], sink_kind(s["name"]),
                         active=s["name"] == default)
                 for s in sinks if address_of(s["name"]) is None and s["name"] != "auto_null"]
        return paired + wired

    async def scan(self) -> list[Speaker]:
        await self._run("bluetoothctl", "power", "on")
        await self._run("bluetoothctl", "--timeout", str(SCAN_SECONDS), "scan", "on", timeout=SCAN_SECONDS + 5)
        known = await self.speakers()
        ids, new = {s.id for s in known}, []
        for address, name in await self._bluetooth():
            if f"bt:{address}" in ids:
                continue
            _, info = await self._run("bluetoothctl", "info", address)
            if re.search(r"Icon: audio|UUID: Audio Sink", info):  # leave out phones, watches, TVs
                new.append(Speaker(f"bt:{address}", name, "bluetooth", known=False))
        return known + new

    async def use(self, speaker_id: str) -> None:
        kind, _, value = speaker_id.partition(":")
        if kind == "bt" and ADDRESS.fullmatch(value):
            sink = await self._connect(value)
        elif kind == "sink" and value in {s["name"] for s in await self._sinks()}:
            sink = value
        else:
            raise CassettaError("Can't find that speaker. Is it plugged in?")
        code, _ = await self._run("pactl", "set-default-sink", sink)
        if code:
            raise CassettaError("Couldn't switch to that speaker.")
        # Music that is already playing stays on the old speaker unless we move it.
        _, streams = await self._run("pactl", "list", "short", "sink-inputs")
        for line in streams.splitlines():
            if line[:1].isdigit():
                await self._run("pactl", "move-sink-input", line.split()[0], sink)

    async def _connect(self, address: str) -> str:
        await self._run("bluetoothctl", "power", "on")
        if address not in {a for a, _ in await self._bluetooth("Paired")}:
            code, _ = await self._run("bluetoothctl", "pair", address, timeout=30)
            if code:
                raise CassettaError("Couldn't pair. Put the speaker in pairing mode and try again.")
            await self._run("bluetoothctl", "trust", address)
        code, _ = await self._run("bluetoothctl", "connect", address, timeout=20)
        if code:
            raise CassettaError("Couldn't connect. Is the speaker turned on and close by?")
        for _ in range(10):  # the sound output shows up a moment after connecting
            for sink in await self._sinks():
                if address_of(sink["name"]) == address:
                    return sink["name"]
            await asyncio.sleep(self._wait)
        raise CassettaError("The speaker connected, but no sound output appeared. Try again.")
