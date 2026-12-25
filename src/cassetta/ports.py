"""The seams. Everything that touches hardware or an outside service is one of these.

`core.py` and `app.py` only know these shapes. To support something new (Apple Music,
another reader), write a class with the same methods and add it in `config.py`.
"""
from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Literal, Protocol

PlayStatus = Literal["idle", "playing", "paused"]


class CassettaError(Exception):
    """Something went wrong that the person using the app should read about."""


@dataclass(frozen=True)
class Song:
    """Anything playable: a track, an album or a playlist."""
    uri: str
    title: str
    subtitle: str = ""
    artwork: str = ""


@dataclass(frozen=True)
class Speaker:
    id: str
    name: str
    kind: Literal["bluetooth", "usb", "hdmi", "builtin", "other"]
    active: bool = False    # sound comes out here now
    known: bool = True      # paired or plugged in, as opposed to just found nearby


class TagReader(Protocol):
    def tags(self) -> AsyncIterator[str | None]:
        """Yield what is on the reader each time that changes: a tag's ID, or None when it's taken off."""
        ...


class MusicCatalog(Protocol):
    async def search(self, query: str) -> list[Song]: ...

    async def resolve(self, link: str) -> Song | None:
        """Turn a pasted share link into a song, or None if it isn't one of ours."""
        ...


class Player(Protocol):
    async def play(self, uri: str) -> None:
        """Play this and nothing after it. The status is "idle" once it has ended."""
        ...

    async def pause(self) -> None: ...
    async def resume(self) -> None:
        """Continue the last thing played, or start it over if it ended or something else took its place."""
        ...

    async def status(self) -> PlayStatus: ...


class AudioOutputs(Protocol):
    async def speakers(self) -> list[Speaker]:
        """Speakers that are connected or paired."""
        ...

    async def scan(self) -> list[Speaker]:
        """Look for new wireless speakers for a few seconds, then list everything."""
        ...

    async def use(self, speaker_id: str) -> None:
        """Connect if needed (pairing the first time) and send all sound there."""
        ...
