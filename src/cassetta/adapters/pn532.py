"""The PN532 NFC reader over I2C (red V3 board: switch 1 on, switch 2 off)."""
from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Callable

log = logging.getLogger(__name__)


def connect():
    import board
    import busio
    from adafruit_pn532.i2c import PN532_I2C

    chip = PN532_I2C(busio.I2C(board.SCL, board.SDA), debug=False)
    chip.SAM_configuration()
    return chip


class Placements:
    """Turns a stream of readings into what is on the reader now.

    A card at the edge of the reader's range drops out now and then, so it only
    counts as removed after a few empty readings in a row.
    """

    def __init__(self, misses_to_remove: int = 3):
        self._limit, self._misses = misses_to_remove, 0
        self.current: str | None = None

    def see(self, tag: str | None) -> bool:
        """Whether this reading changed what is on the reader."""
        self._misses = 0 if tag else self._misses + 1
        if tag == self.current or (tag is None and self._misses < self._limit):
            return False
        self.current = tag
        return True


class PN532Reader:
    def __init__(self, connect: Callable = connect, retry_seconds: float = 5):
        self._connect, self._retry = connect, retry_seconds

    async def tags(self) -> AsyncIterator[str | None]:
        placements, chip = Placements(), None
        while True:
            try:
                if chip is None:
                    chip = await asyncio.to_thread(self._connect)
                    log.info("NFC reader ready")
                uid = await asyncio.to_thread(chip.read_passive_target, timeout=0.3)
            except Exception as e:  # loose wire, reader asleep: keep trying
                log.warning("NFC reader not responding (%s). Trying again in %s s.", e, self._retry)
                chip = None
                await asyncio.sleep(self._retry)
                continue
            if placements.see(bytes(uid).hex() if uid else None):
                yield placements.current
            await asyncio.sleep(0.1)
