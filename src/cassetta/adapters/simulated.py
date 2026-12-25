"""Stand-ins for the hardware and Spotify, so everything runs on a laptop."""
from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from dataclasses import replace

from ..ports import CassettaError, PlayStatus, Song, Speaker

log = logging.getLogger(__name__)


class SimulatedReader:
    def __init__(self):
        self._taps: asyncio.Queue[str | None] = asyncio.Queue()

    def tap(self, tag: str) -> None:
        self._taps.put_nowait(tag)

    def lift(self) -> None:
        self._taps.put_nowait(None)

    async def tags(self) -> AsyncIterator[str | None]:
        while True:
            yield await self._taps.get()


class SimulatedPlayer:
    def __init__(self):
        self.uri: str | None = None
        self._status: PlayStatus = "idle"

    async def play(self, uri: str) -> None:
        log.info("Pretending to play %s", uri)
        self.uri, self._status = uri, "playing"

    async def pause(self) -> None:
        self._status = "paused"

    async def resume(self) -> None:
        self._status = "playing"

    async def status(self) -> PlayStatus:
        return self._status


class DemoCatalog:
    """Made-up songs, used until Spotify search is set up."""
    SONGS = [
        Song("demo:track:1", "Blast-off song", "The Demo Band"),
        Song("demo:track:2", "Bath time", "The Demo Band"),
        Song("demo:track:3", "Cat dance", "Whiskers"),
        Song("demo:track:4", "Goodnight moonlight", "Whiskers"),
        Song("demo:track:5", "Road trip", "Four Wheels"),
        Song("demo:playlist:6", "Songs for dancing", "Playlist"),
    ]

    async def search(self, query: str) -> list[Song]:
        q = query.lower()
        return [s for s in self.SONGS if q in f"{s.title} {s.subtitle}".lower()]

    async def resolve(self, link: str) -> Song | None:
        return next((s for s in self.SONGS if s.uri == link), None)


class SimulatedAudio:
    def __init__(self, scan_seconds: float = 1.5):
        self._scan_seconds = scan_seconds
        self._speakers = [
            Speaker("sim:kitchen", "Kitchen speaker", "bluetooth", active=True),
            Speaker("sim:usb", "USB speaker", "usb"),
        ]

    async def speakers(self) -> list[Speaker]:
        return list(self._speakers)

    async def scan(self) -> list[Speaker]:
        await asyncio.sleep(self._scan_seconds)
        if len(self._speakers) == 2:
            self._speakers.append(Speaker("sim:bear", "Bear speaker", "bluetooth", known=False))
        return list(self._speakers)

    async def use(self, speaker_id: str) -> None:
        if speaker_id not in {s.id for s in self._speakers}:
            raise CassettaError("Can't find that speaker. Is it turned on?")
        self._speakers = [replace(s, active=s.id == speaker_id, known=s.known or s.id == speaker_id)
                          for s in self._speakers]
