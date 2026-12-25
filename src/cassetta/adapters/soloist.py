"""Plays through Spotify Soloist, which runs next to us as its own service.

https://developer.spotify.com/documentation/soloist/reference/soloist-ctl
"""
from __future__ import annotations

import json

from ..ports import CassettaError, PlayStatus
from .process import run

PROBLEMS = {
    2: "The Spotify player isn't running.",
    3: "The Spotify player isn't logged in. Open Spotify on your phone and pick Cassetta as the speaker.",
    127: "The Spotify player (Soloist) isn't installed.",
}


class SoloistPlayer:
    def __init__(self, address: str):
        self._address = address

    async def _ctl(self, *args: str) -> str:
        code, out = await run("soloist", "ctl", *args, "--ws", self._address)
        if code:
            raise CassettaError(PROBLEMS.get(code, "The Spotify player didn't respond."))
        return out

    async def play(self, uri: str) -> None:
        if not uri.startswith("spotify:"):
            raise CassettaError("This card's song isn't from Spotify. Pick a new song for it.")
        # The docs don't say that play takes over from another device, so ask first.
        await self._ctl("activate")
        await self._ctl("play", uri)

    async def pause(self) -> None:
        await self._ctl("pause")

    async def resume(self) -> None:
        await self._ctl("play")

    async def status(self) -> PlayStatus:
        try:
            status = json.loads(await self._ctl("now", "--json"))["status"]
        except (ValueError, KeyError, TypeError) as e:
            raise CassettaError("The Spotify player gave an answer we don't understand.") from e
        return {"playing": "playing", "buffering": "playing", "paused": "paused"}.get(status, "idle")
