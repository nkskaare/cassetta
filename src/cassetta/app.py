"""The web API, and the built web app when there is one."""
from __future__ import annotations

import asyncio
import json
import logging
import re
import secrets
from collections.abc import Callable
from contextlib import asynccontextmanager, suppress
from dataclasses import asdict
from pathlib import Path
from typing import Literal

import httpx
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from . import config as cfg
from .adapters.simulated import SimulatedReader
from .cardmaker import make_card
from .core import Cassetta
from .icons import Icons, check_svg
from .ports import CassettaError
from .store import Card, Store

log = logging.getLogger(__name__)
COLOUR = r"^#[0-9A-Fa-f]{6}$"
SVG_HEADERS = {"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; sandbox",
               "X-Content-Type-Options": "nosniff", "Cache-Control": "no-cache"}


class CardIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    uri: str = Field(min_length=1, max_length=300)
    title: str = Field(min_length=1, max_length=200)
    subtitle: str = Field("", max_length=200)
    artwork: str = Field("", max_length=500)
    icon: str
    primary: str = Field(pattern=COLOUR)
    secondary: str = Field(pattern=COLOUR)


class ScanMode(BaseModel):
    on: bool


class SpeakerChoice(BaseModel):
    id: str


class Settings(BaseModel):
    """The ones the web app can change. Address and port stay in the file: a wrong one locks you out."""
    reader: Literal["simulated", "pn532"]
    music: Literal["simulated", "spotify"]
    speakers: Literal["simulated", "system"]


class Tap(BaseModel):
    tag: str | None = Field(None, max_length=40)


def create_app(config: cfg.Config | None = None, store: Store | None = None,
               settings: Path = Path("settings.json"), restart: Callable[[], None] = lambda: None) -> FastAPI:
    config = config or cfg.Config()
    store = store or Store(Path(config.data) / "cassetta.db")
    http = httpx.AsyncClient(timeout=10)
    reader = cfg.make_reader(config)
    catalog, player = cfg.make_music(config, http)
    cassetta = Cassetta(store, reader, player, cfg.make_audio(config))
    icons = Icons(http)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        task = asyncio.create_task(cassetta.run())
        task.add_done_callback(lambda t: t.cancelled() or not t.exception()
                               or log.error("Cassetta stopped", exc_info=t.exception()))
        yield
        task.cancel()
        with suppress(asyncio.CancelledError, Exception):
            await task
        await http.aclose()

    app = FastAPI(title="Cassetta", lifespan=lifespan)
    app.state.cassetta = cassetta

    @app.exception_handler(CassettaError)
    async def problem(_: Request, e: CassettaError):
        return JSONResponse({"detail": str(e)}, status_code=400)

    def find(tag: str) -> Card:
        card = store.card(tag)
        if card is None:
            raise HTTPException(404, "There is no card with that tag.")
        return card

    @app.get("/api/state")
    def state():
        return {"cards": [asdict(c) for c in store.cards()], "status": cassetta.status,
                "now": cassetta.now.tag if cassetta.now else None,
                "on_reader": cassetta.on_reader,
                "simulated": isinstance(reader, SimulatedReader)}

    @app.get("/api/events")
    async def events():
        queue = cassetta.listen()

        async def stream():
            try:
                yield ": hello\n\n"
                while True:
                    try:
                        event = await asyncio.wait_for(queue.get(), 15)
                        if event is None:
                            return
                        yield f"data: {json.dumps(event)}\n\n"
                    except TimeoutError:
                        yield ": still here\n\n"
            finally:
                cassetta.unlisten(queue)
        return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})

    # Cards

    @app.put("/api/cards/{tag}")
    def save_card(tag: str, body: CardIn):
        check_svg(body.icon)
        store.save(Card(tag=tag, **body.model_dump()))
        cassetta.emit("cards")

    @app.delete("/api/cards/{tag}")
    def delete_card(tag: str):
        store.delete(tag)
        cassetta.emit("cards")

    @app.get("/api/cards/{tag}/icon.svg")
    def card_icon(tag: str):
        return Response(find(tag).icon, media_type="image/svg+xml", headers=SVG_HEADERS)

    @app.get("/api/cards/{tag}/print.3mf")
    async def card_print(tag: str):
        card = find(tag)
        try:
            files = await run_in_threadpool(make_card, card.icon, card.name, card.primary, card.secondary)
        except Exception as e:
            log.exception("Could not build card")
            raise CassettaError("This icon can't be turned into a card. Try another one.") from e
        name = re.sub(r"[^a-z0-9]+", "-", card.name.lower()).strip("-") or "card"
        return Response(files.threemf, media_type="model/3mf",
                        headers={"Content-Disposition": f'attachment; filename="{name}.3mf"'})

    @app.post("/api/scan")
    async def scan(body: ScanMode):
        cassetta.scan_mode(body.on)

    # Playback

    @app.post("/api/cards/{tag}/play")
    async def play(tag: str):
        await cassetta.play(find(tag))

    @app.post("/api/pause")
    async def pause():
        await cassetta.pause()

    @app.post("/api/resume")
    async def resume():
        await cassetta.resume()

    # Search

    @app.get("/api/songs")
    async def songs(q: str):
        q = q.strip()
        if not q:
            return []
        linked = await catalog.resolve(q)
        return [linked] if linked else await catalog.search(q)

    @app.get("/api/icons")
    async def icon_search(q: str = ""):
        return await icons.search(q)

    @app.get("/api/icons/{icon_id}.svg")
    async def icon_svg(icon_id: str):
        return Response(await icons.svg(icon_id), media_type="image/svg+xml", headers=SVG_HEADERS)

    # Speakers

    @app.get("/api/speakers")
    async def speakers():
        return await cassetta.audio.speakers()

    @app.post("/api/speakers/scan")
    async def scan_speakers():
        return await cassetta.audio.scan()

    @app.post("/api/speakers/use")
    async def use_speaker(body: SpeakerChoice):
        await cassetta.use_speaker(body.id)
        return await cassetta.audio.speakers()

    # Settings

    @app.get("/api/settings")
    def get_settings() -> Settings:
        return Settings(reader=config.reader, music=config.music, speakers=config.speakers)

    @app.put("/api/settings")
    async def save_settings(body: Settings):
        """Saves to the settings file, then restarts to use it."""
        cfg.save_config(settings, body.model_dump())
        cassetta.hang_up()
        restart()

    if isinstance(reader, SimulatedReader):
        @app.post("/api/simulate/tap")
        async def tap(body: Tap):
            """Pretend to put a card on the reader; without a tag, briefly hold a brand new one to it."""
            tag = body.tag or "04" + secrets.token_hex(6)
            reader.tap(tag)
            if not body.tag:
                reader.lift()
            return {"tag": tag}

        @app.post("/api/simulate/lift")
        async def lift():
            reader.lift()

    if Path(config.web).is_dir():
        app.mount("/", StaticFiles(directory=config.web, html=True))
    return app
