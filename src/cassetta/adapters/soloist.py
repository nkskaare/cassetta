"""Plays through Spotify Soloist, which runs next to us as its own service.

https://developer.spotify.com/documentation/soloist/reference/soloist-ctl
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from contextlib import suppress

from ..ports import CassettaError, PlayStatus
from .process import run

log = logging.getLogger(__name__)
CHECK_SECONDS = 2.0
MARGIN = 0.5  # pause this long before the end; Soloist moves on about 0.3 s early

PROBLEMS = {
    2: "The Spotify player isn't running.",
    3: "The Spotify player isn't logged in. Open Spotify on your phone and pick Cassetta as the speaker.",
    127: "The Spotify player (Soloist) isn't installed.",
}
CONFUSED = "The Spotify player gave an answer we don't understand."


class SoloistPlayer:
    """Spotify follows a song with others it picks itself, and has no setting to stop that.
    So we watch the queue, which marks those as "autoplay", and pause when ours has ended.
    """

    def __init__(self, address: str):
        self._address = address
        self._uri = ""
        self._watcher: asyncio.Task | None = None

    async def _ctl(self, *args: str) -> str:
        code, out = await run("soloist", "ctl", *args, "--ws", self._address)
        if code:
            raise CassettaError(PROBLEMS.get(code, "The Spotify player didn't respond."))
        return out

    async def play(self, uri: str) -> None:
        if not uri.startswith("spotify:"):
            raise CassettaError("This card's song isn't from Spotify. Pick a new song for it.")
        await self._stop_watching()
        # The docs don't say that play takes over from another device, so ask first.
        await self._ctl("activate")
        await self._ctl("play", uri)
        self._uri = uri
        self._watcher = asyncio.create_task(self._stop_at_end(uri))

    async def pause(self) -> None:
        await self._ctl("pause")

    async def resume(self) -> None:
        if self._over():
            await self.play(self._uri)
        else:
            await self._ctl("activate")
            await self._ctl("play")

    async def status(self) -> PlayStatus:
        if self._over():
            return "idle"
        try:
            status = (await self._ask("now"))["status"]
        except (KeyError, TypeError) as e:
            raise CassettaError(CONFUSED) from e
        return {"playing": "playing", "buffering": "playing", "paused": "paused"}.get(status, "idle")

    def _over(self) -> bool:
        """Ours has ended, or someone picked other music in the Spotify app."""
        return self._watcher is None or self._watcher.done()

    async def _ask(self, *args: str) -> dict:
        try:
            return json.loads(await self._ctl(*args, "--json"))
        except ValueError as e:
            raise CassettaError(CONFUSED) from e

    async def _stop_watching(self) -> None:
        if self._watcher:
            self._watcher.cancel()
            with suppress(asyncio.CancelledError):
                await self._watcher
            self._watcher = None

    async def _stop_at_end(self, uri: str) -> None:
        started, seen, last = time.monotonic(), False, None
        while True:
            try:
                asked = time.monotonic()
                now = await self._ask("now")
                took = time.monotonic() - asked
                item, position = now["item"]["uri"], now["position"]["position_ms"] / 1000
                ours = (now.get("context") or {}).get("uri") == uri
                if not seen:
                    # Right after a tap this can still be the song from before.
                    seen = ours and position <= time.monotonic() - started + 1
                elif not ours:
                    return
                if seen:
                    upcoming = (await self._ask("queue", "1"))["upcoming"]
                    if last and item != last:
                        return await self.pause()  # we were too late
                    last = item if not upcoming or upcoming[0]["source"] == "autoplay" else None
                    if last and now["status"] == "playing":
                        left = now["item"]["decorations"]["playback"]["duration_ms"] / 1000 - position
                        left -= time.monotonic() - asked - took  # what the queue question took
                        if left <= CHECK_SECONDS + MARGIN + took:
                            await asyncio.sleep(max(0, left - MARGIN - took))
                            return await self.pause()
            except CassettaError as e:
                log.warning("Can't tell when the song ends: %s", e)
            except (KeyError, TypeError, IndexError):
                pass  # nothing is loaded yet
            await asyncio.sleep(CHECK_SECONDS)
