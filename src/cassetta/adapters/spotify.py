"""Search Spotify, and turn share links into songs."""
from __future__ import annotations

import re
import time

import httpx

from ..ports import CassettaError, Song

LINK = re.compile(r"(?:https?://)?open\.spotify\.com/(?:intl-[a-z-]+/)?(track|album|playlist|episode)/([A-Za-z0-9]+)"
                  r"|spotify:(track|album|playlist|episode):([A-Za-z0-9]+)")


def parse_link(text: str) -> tuple[str, str] | None:
    m = LINK.match(text.strip())
    return (m[1] or m[3], m[2] or m[4]) if m else None


def to_song(item: dict) -> Song:
    kind = item["type"]
    images = item.get("images") or item.get("album", {}).get("images") or []
    artists = ", ".join(a["name"] for a in item.get("artists", []))
    subtitle = {"track": artists, "album": f"Album, {artists}", "playlist": "Playlist"}.get(kind, "")
    return Song(item["uri"], item["name"], subtitle, images[-1]["url"] if images else "")


class SpotifyCatalog:
    def __init__(self, http: httpx.AsyncClient, client_id: str, client_secret: str):
        self._http, self._auth = http, (client_id, client_secret)
        self._token, self._expires = "", 0.0

    async def _headers(self) -> dict:
        if not all(self._auth):
            raise CassettaError("Song search needs a Spotify client ID and secret. You can still paste a Spotify link.")
        if time.monotonic() > self._expires:
            r = await self._http.post("https://accounts.spotify.com/api/token", auth=self._auth,
                                      data={"grant_type": "client_credentials"})
            if r.status_code in (400, 401):
                raise CassettaError("Spotify didn't accept the client ID and secret.")
            r.raise_for_status()
            body = r.json()
            self._token, self._expires = body["access_token"], time.monotonic() + body["expires_in"] - 60
        return {"Authorization": f"Bearer {self._token}"}

    async def search(self, query: str) -> list[Song]:
        try:
            r = await self._http.get("https://api.spotify.com/v1/search", headers=await self._headers(),
                                     params={"q": query, "type": "track,album,playlist", "limit": 5})
            if r.status_code == 429:
                raise CassettaError("Spotify is busy. Wait a moment and search again.")
            r.raise_for_status()
        except httpx.HTTPError as e:
            raise CassettaError("Couldn't reach Spotify. Check the internet connection.") from e
        found = r.json()
        # Spotify leaves empty slots in playlist results.
        return [to_song(item) for kind in ("tracks", "albums", "playlists")
                for item in found.get(kind, {}).get("items", []) if item]

    async def resolve(self, link: str) -> Song | None:
        """Uses Spotify's public link preview, which needs no login."""
        parsed = parse_link(link)
        if parsed is None:
            return None
        kind, id = parsed
        try:
            r = await self._http.get("https://open.spotify.com/oembed",
                                     params={"url": f"https://open.spotify.com/{kind}/{id}"})
            if r.status_code in (400, 404):
                raise CassettaError("Spotify doesn't know that link.")
            r.raise_for_status()
        except httpx.HTTPError as e:
            raise CassettaError("Couldn't reach Spotify. Check the internet connection.") from e
        body = r.json()
        return Song(f"spotify:{kind}:{id}", body["title"], kind.capitalize(), body.get("thumbnail_url", ""))
