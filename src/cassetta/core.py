"""What Cassetta does when a card lands on it. No hardware or web code here."""
from __future__ import annotations

import asyncio
import logging
import time
from contextlib import suppress

from .ports import AudioOutputs, CassettaError, Player, PlayStatus, TagReader
from .store import Card, Store

log = logging.getLogger(__name__)
SCAN_MODE_SECONDS = 120
SPEAKER_SETTING = "speaker"


class Cassetta:
    """Ties the parts together."""

    def __init__(self, store: Store, reader: TagReader, player: Player, audio: AudioOutputs):
        self.store, self.reader, self.player, self.audio = store, reader, player, audio
        self.now: Card | None = None
        self.on_reader: str | None = None
        self.status: PlayStatus = "idle"
        self._scan_until = 0.0
        self._listeners: set[asyncio.Queue] = set()

    # Events for the web app

    def listen(self) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue(maxsize=100)
        self._listeners.add(queue)
        return queue

    def unlisten(self, queue: asyncio.Queue) -> None:
        self._listeners.discard(queue)

    def emit(self, type: str, **data) -> None:
        for queue in self._listeners:
            if not queue.full():
                queue.put_nowait({"type": type, **data})

    def hang_up(self) -> None:
        """End every event stream, so a restart doesn't have to wait for them."""
        for queue in self._listeners:
            if queue.full():
                queue.get_nowait()
            queue.put_nowait(None)

    def _set_status(self, status: PlayStatus) -> None:
        self.status = status
        self.emit("playback", status=status, tag=self.now.tag if self.now else None)

    # Tags

    def scan_mode(self, on: bool) -> None:
        """While someone is adding a card, a tap is reported instead of played."""
        self._scan_until = time.monotonic() + SCAN_MODE_SECONDS if on else 0.0

    async def on_tag(self, tag: str | None) -> None:
        """A card plays while it lies on the reader. Put back, it continues where it was."""
        lifted, self.on_reader = self.on_reader, tag
        self.emit("reader", tag=tag)
        if tag is None:
            # Music started from the web app doesn't need a card, so only this card's own is paused.
            if self.now and self.now.tag == lifted and self.status == "playing":
                await self.pause()
            return
        card = self.store.card(tag)
        if time.monotonic() < self._scan_until:
            self.scan_mode(False)
            self.emit("scanned", tag=tag, known=card is not None)
        elif card is None:
            self.emit("unknown_tag", tag=tag)
        elif self.status == "paused" and self.now and (self.now.tag, self.now.uri) == (tag, card.uri):
            await self.resume()
        else:
            await self.play(card)

    # Playback

    async def play(self, card: Card) -> None:
        await self.player.play(card.uri)
        self.now = card
        self._set_status("playing")

    async def pause(self) -> None:
        await self.player.pause()
        self._set_status("paused")

    async def resume(self) -> None:
        await self.player.resume()
        self._set_status("playing")

    # Speakers

    async def use_speaker(self, speaker_id: str) -> None:
        await self.audio.use(speaker_id)
        self.store.set_setting(SPEAKER_SETTING, speaker_id)
        self.emit("speakers")

    # Background work

    async def watch_tags(self) -> None:
        async for tag in self.reader.tags():
            try:
                await self.on_tag(tag)
            except CassettaError as e:
                self.emit("problem", message=str(e))
            except Exception:
                log.exception("Could not handle tag")
                self.emit("problem", message="That card didn't work. Try it again.")

    async def watch_player(self, every: float = 3) -> None:
        """Notice when a song ends, or is paused from the music app."""
        while True:
            await asyncio.sleep(every)
            if self.now is None or self.status == "idle":
                continue
            before = self.status
            try:
                status = await self.player.status()
            except CassettaError:
                continue
            if status != before and self.status == before:
                self._set_status(status)

    async def reconnect_speaker(self) -> None:
        speaker = self.store.setting(SPEAKER_SETTING)
        if speaker:
            try:
                await self.audio.use(speaker)
                self.emit("speakers")
            except CassettaError as e:
                log.warning("Last speaker not available: %s", e)

    async def run(self) -> None:
        try:
            await asyncio.gather(self.watch_tags(), self.watch_player(), self.reconnect_speaker())
        finally:
            # Nobody would be left to stop the music at the end of the song.
            if self.status == "playing":
                with suppress(CassettaError):
                    await self.player.pause()
