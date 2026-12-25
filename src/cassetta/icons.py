"""Icon search: our own few, plus the Iconify library when online."""
from __future__ import annotations

import asyncio
import re
from pathlib import Path

import httpx

from .ports import CassettaError

BUNDLED = Path(__file__).parent / "icons"
API = "https://api.iconify.design"
ICON_ID = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*:[a-z0-9]+(-[a-z0-9]+)*")
MAX_SVG = 200_000
# One-colour sets with plenty of solid shapes, all free to use (game-icons asks for credit).
SETS = ("ph", "tabler", "mdi", "game-icons", "fluent-emoji-high-contrast")


def check_svg(svg: str) -> str:
    """Uploaded SVGs are only ever shown as images, never put into the page itself."""
    if len(svg) > MAX_SVG:
        raise CassettaError("That SVG is too large. Try a simpler one.")
    if "<!DOCTYPE" in svg.upper() or "<!ENTITY" in svg.upper():
        raise CassettaError("That SVG uses features we don't accept. Export it as a plain SVG.")
    if "<svg" not in svg:
        raise CassettaError("That file isn't an SVG.")
    return svg


class Icons:
    def __init__(self, http: httpx.AsyncClient):
        self._http = http
        self._cache: dict[str, str] = {}

    async def search(self, query: str) -> list[str]:
        query = query.strip().lower()
        ours = [f"cassetta:{p.stem}" for p in sorted(BUNDLED.glob("*.svg")) if query in p.stem]
        if not query:
            return ours
        try:
            r = await self._http.get(f"{API}/search", params={"query": query, "limit": 64, "prefixes": ",".join(SETS)})
            r.raise_for_status()
            found = r.json().get("icons", [])
        except (httpx.HTTPError, ValueError):
            return ours  # offline: our own icons still work
        # Two-tone icons rely on see-through shades, which one filament can't do.
        found = [i for i in found if ICON_ID.fullmatch(i) and "duotone" not in i]
        # Solid shapes print best, thin outlines worst.
        found.sort(key=lambda i: 0 if re.search(r"fill|^game-icons", i) else 2 if re.search(r"thin|light|outline", i) else 1)
        found = found[:42]
        await self._load(found)
        return ours + [i for i in found if i in self._cache]

    async def _load(self, icon_ids: list[str]) -> None:
        """Fetch icons with one request per set. One request per icon gets us blocked."""
        wanted: dict[str, list[str]] = {}
        for icon_id in icon_ids:
            if icon_id not in self._cache:
                prefix, name = icon_id.split(":")
                wanted.setdefault(prefix, []).append(name)
        if len(self._cache) > 2000:
            self._cache.clear()

        async def fetch(prefix: str, names: list[str]) -> None:
            try:
                r = await self._http.get(f"{API}/{prefix}.json", params={"icons": ",".join(names)})
                r.raise_for_status()
                data = r.json()
            except (httpx.HTTPError, ValueError):
                return
            for name, icon in data.get("icons", {}).items():
                box = [icon.get(k, data.get(k, default)) for k, default in
                       (("left", 0), ("top", 0), ("width", 16), ("height", 16))]
                self._cache[f"{prefix}:{name}"] = check_svg(
                    f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{" ".join(map(str, box))}">{icon["body"]}</svg>')
        await asyncio.gather(*(fetch(p, n) for p, n in wanted.items()))

    async def svg(self, icon_id: str) -> str:
        if not ICON_ID.fullmatch(icon_id):
            raise CassettaError("Unknown icon.")
        prefix, name = icon_id.split(":")
        if prefix == "cassetta":
            path = BUNDLED / f"{name}.svg"
            if not path.exists():
                raise CassettaError("Unknown icon.")
            return path.read_text()
        if icon_id not in self._cache and prefix in SETS:
            await self._load([icon_id])
        if icon_id not in self._cache:
            raise CassettaError("Couldn't get that icon. Is Cassetta online?")
        return self._cache[icon_id]
