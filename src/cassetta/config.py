"""Settings come from settings.json, secrets from .env, and together they pick the adapters.

Without a settings.json, everything is simulated.
"""
from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass, fields, replace
from pathlib import Path

import httpx

from .adapters import simulated
from .ports import AudioOutputs, CassettaError, MusicCatalog, Player, TagReader


@dataclass(frozen=True)
class Config:
    reader: str = "simulated"     # or "pn532"
    music: str = "simulated"      # or "spotify"
    speakers: str = "simulated"   # or "system", for this computer's own
    host: str = "127.0.0.1"       # "0.0.0.0" lets phones on the home network in; there is no login
    port: int = 8000
    data: str = "data"
    web: str = "web/dist"
    soloist: str = "127.0.0.1:9090"


def load_config(path: Path) -> Config:
    if not path.exists():
        return Config()
    try:
        values = json.loads(path.read_text())
    except ValueError as e:
        raise SystemExit(f"{path} is not valid JSON: {e}")
    if not isinstance(values, dict):
        raise SystemExit(f"{path} should hold settings between {{ and }}")
    known = {f.name: type(f.default) for f in fields(Config)}
    for key, value in values.items():
        if key not in known:
            raise SystemExit(f'{path}: "{key}" is not a setting. Choose from: {", ".join(known)}')
        if type(value) is not known[key]:
            raise SystemExit(f'{path}: "{key}" should be {"a number" if known[key] is int else "text in quotes"}')
    return Config(**values)


def save_config(path: Path, changes: dict) -> Config:
    """Change some settings in the file and keep the others. Refuses settings that can't start here."""
    try:
        new = replace(load_config(path), **changes)
        make_reader(new)
        make_audio(new)
        values = json.loads(path.read_text()) if path.exists() else {}
        draft = path.with_name(path.name + ".new")
        draft.write_text(json.dumps(values | changes, indent=2, ensure_ascii=False) + "\n")
        draft.replace(path)  # in one step, so losing power can't leave half a file
    except (SystemExit, Exception) as e:
        raise CassettaError(f"Couldn't save the settings: {e}") from e
    return new


def load_secrets(path: Path) -> None:
    """Put the lines of a .env file in the environment. What is already there wins."""
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        key, found, value = line.partition("=")
        if found and not key.lstrip().startswith("#"):
            os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


def pick(setting: str, name: str, options: dict):
    if name not in options:
        raise SystemExit(f'"{setting}": "{name}" is not known. Choose from: {", ".join(options)}')
    return options[name]()


# Adapters are imported when chosen: the Pi ones need packages a laptop doesn't have.

def make_reader(c: Config) -> TagReader:
    def pn532():
        from .adapters.pn532 import PN532Reader
        return PN532Reader()
    return pick("reader", c.reader, {"simulated": simulated.SimulatedReader, "pn532": pn532})


def make_music(c: Config, http: httpx.AsyncClient) -> tuple[MusicCatalog, Player]:
    """Search and playback go together: a player can only play its own service's songs."""
    def spotify():
        from .adapters.soloist import SoloistPlayer
        from .adapters.spotify import SpotifyCatalog
        id, secret = (os.environ.get(f"SPOTIFY_CLIENT_{k}", "") for k in ("ID", "SECRET"))
        return SpotifyCatalog(http, id, secret), SoloistPlayer(c.soloist)
    return pick("music", c.music, {
        "simulated": lambda: (simulated.DemoCatalog(), simulated.SimulatedPlayer()), "spotify": spotify})


def make_audio(c: Config) -> AudioOutputs:
    def system():
        if sys.platform == "darwin":
            from .adapters.mac_audio import MacAudio
            return MacAudio()
        from .adapters.linux_audio import LinuxAudio
        return LinuxAudio()
    return pick("speakers", c.speakers, {"simulated": simulated.SimulatedAudio, "system": system})
