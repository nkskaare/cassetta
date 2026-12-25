import asyncio
import io
import json
import os
import sqlite3
import time
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from cassetta.adapters import soloist
from cassetta.adapters.linux_audio import LinuxAudio
from cassetta.adapters.mac_audio import MacAudio
from cassetta.adapters.pn532 import Placements, PN532Reader
from cassetta.adapters.simulated import SimulatedAudio, SimulatedPlayer, SimulatedReader
from cassetta.adapters.spotify import parse_link, to_song
from cassetta.app import create_app
from cassetta.cardmaker import CardSpec, build, load_icon, make_card
from cassetta.config import Config, load_config, load_secrets
from cassetta.core import Cassetta
from cassetta.icons import BUNDLED, Icons
from cassetta.ports import CassettaError
from cassetta.store import Card, Store

ROCKET = (BUNDLED / "rocket.svg").read_text()
CARD = {"name": "Rocket", "uri": "demo:track:1", "title": "Blast-off song", "icon": ROCKET, "primary": "#D23A20", "secondary": "#FFFFFF"}


@pytest.fixture
def client(tmp_path):
    config = Config(web=str(tmp_path / "none"))
    with TestClient(create_app(config, Store(":memory:"))) as client:
        yield client


def until(check, seconds=2):
    end = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.01)


# The whole flow, simulated

def test_tapping_a_saved_card_plays_it(client):
    assert client.put("/api/cards/04aa", json=CARD).status_code == 200
    client.post("/api/simulate/tap", json={"tag": "04aa"})
    until(lambda: client.get("/api/state").json()["now"] == "04aa")
    assert client.get("/api/state").json()["status"] == "playing"


def test_a_card_can_get_a_new_song(client):
    client.put("/api/cards/04aa", json=CARD)
    client.put("/api/cards/04aa", json={**CARD, "uri": "demo:track:2", "title": "Bath time"})
    client.post("/api/simulate/tap", json={"tag": "04aa"})
    until(lambda: client.app.state.cassetta.player.uri == "demo:track:2")
    assert len(client.get("/api/state").json()["cards"]) == 1


def test_bad_cards_are_refused(client):
    assert client.put("/api/cards/1", json={**CARD, "primary": "red;"}).status_code == 422
    assert client.put("/api/cards/1", json={**CARD, "icon": "<!DOCTYPE x><svg/>"}).status_code == 400
    assert client.get("/api/cards/nope/print.3mf").status_code == 404


class FakeSoloist:
    """Plays one song or album, then Spotify's own picks, on a sped-up clock."""
    def __init__(self, monkeypatch, songs, seconds=1.0):
        self.songs, self.seconds, self.calls = songs, seconds, []
        self.context, self.start, self.paused_at = "spotify:track:old", time.monotonic() - 50, None
        monkeypatch.setattr(soloist, "run", self.run)
        monkeypatch.setattr(soloist, "CHECK_SECONDS", 0.1)
        monkeypatch.setattr(soloist, "MARGIN", 0.05)

    def at(self):
        return (self.paused_at or time.monotonic()) - self.start

    async def run(self, tool, ctl, command, *args):
        self.calls.append(command)
        if command == "pause":
            self.paused_at = time.monotonic()
        elif command == "play" and args[0] != "--ws":
            self.context, self.start, self.paused_at = args[0], time.monotonic(), None
        playlist = self.songs + ["auto1", "auto2", "auto3"]
        n = min(int(self.at() / self.seconds), len(playlist) - 1)
        if command == "now":
            return 0, json.dumps({"status": "paused" if self.paused_at else "playing", "context": {"uri": self.context},
                "item": {"uri": playlist[n], "decorations": {"playback": {"duration_ms": self.seconds * 1000}}},
                "position": {"position_ms": (self.at() - n * self.seconds) * 1000}})
        if command == "queue":
            return 0, json.dumps({"upcoming": [{"source": "context" if s in self.songs else "autoplay"} for s in playlist[n + 1:n + 2]]})
        return 0, ""


@pytest.mark.parametrize("songs", [["a"], ["a", "b"]])
def test_music_stops_where_the_card_ends(monkeypatch, songs):
    fake = FakeSoloist(monkeypatch, songs)

    async def go():
        player = soloist.SoloistPlayer("x")
        await player.play("spotify:x")
        assert await player.status() == "playing"
        await asyncio.sleep(len(songs) + 0.3)
        assert len(songs) - 0.2 < fake.at() < len(songs)  # at the end, before Spotify's own pick
        assert await player.status() == "idle"
        await player.resume()  # starts it over
        assert fake.at() < 0.1 and await player.status() == "playing"
        await player._stop_watching()
    asyncio.run(go())


def test_music_picked_in_the_spotify_app_is_left_alone(monkeypatch):
    fake = FakeSoloist(monkeypatch, ["a"], seconds=0.6)

    async def go():
        player = soloist.SoloistPlayer("x")
        await player.play("spotify:x")
        await asyncio.sleep(0.25)
        fake.context = "spotify:playlist:theirs"
        await asyncio.sleep(0.6)
        assert await player.status() == "idle"
        await player.resume()  # brings the card's own song back
        assert fake.context == "spotify:x"
        await player._stop_watching()
    asyncio.run(go())
    assert "pause" not in fake.calls


def test_stopping_cassetta_stops_the_music():
    async def go():
        player = SimulatedPlayer()
        cassetta = Cassetta(Store(":memory:"), SimulatedReader(), player, SimulatedAudio())
        task = asyncio.create_task(cassetta.run())
        await cassetta.play(Card(tag="1", **{**CARD, "subtitle": "", "artwork": ""}))
        await asyncio.sleep(0.05)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert await player.status() == "paused"
    asyncio.run(go())


def test_choosing_a_speaker(client):
    found = client.post("/api/speakers/scan").json()
    assert [s["known"] for s in found] == [True, True, False]
    after = client.post("/api/speakers/use", json={"id": "sim:bear"}).json()
    assert [s["id"] for s in after if s["active"]] == ["sim:bear"]


def test_scan_mode_reports_instead_of_playing():
    async def go():
        store = Store(":memory:")
        store.save(Card(tag="04aa", subtitle="", artwork="", **CARD))
        player = SimulatedPlayer()
        cassetta = Cassetta(store, SimulatedReader(), player, SimulatedAudio())
        events = cassetta.listen()
        cassetta.scan_mode(True)
        await cassetta.on_tag("04aa")
        assert events.get_nowait() == {"type": "reader", "tag": "04aa"}
        assert events.get_nowait() == {"type": "scanned", "tag": "04aa", "known": True}
        assert player.uri is None
        await cassetta.on_tag(None)
        await cassetta.on_tag("04aa")  # scan mode covers one tap only
        assert player.uri == "demo:track:1"
        await cassetta.on_tag("04bb")
        types = [events.get_nowait()["type"] for _ in range(events.qsize())]
        assert [t for t in types if t != "reader"] == ["playback", "unknown_tag"]
    asyncio.run(go())


def test_music_plays_while_the_card_is_on_the_reader():
    class Player(SimulatedPlayer):
        calls = []

        async def play(self, uri):
            self.calls.append(uri)
            await super().play(uri)

        async def resume(self):
            self.calls.append("resume")
            await super().resume()

    async def go():
        store, player = Store(":memory:"), Player()
        for n in "12":
            store.save(Card(tag=n, **{**CARD, "subtitle": "", "artwork": "", "uri": n}))
        cassetta = Cassetta(store, SimulatedReader(), player, SimulatedAudio())
        await cassetta.on_tag("1")
        await cassetta.on_tag(None)
        assert cassetta.status == await player.status() == "paused"
        await cassetta.on_tag("1")  # the same card continues
        assert cassetta.status == "playing"
        await cassetta.on_tag("2")  # swapped in one go
        await cassetta.on_tag(None)
        await cassetta.on_tag("1")  # another card starts from the top
        assert player.calls == ["1", "resume", "2", "1"]
        await cassetta.play(store.card("2"))  # from the web app
        await cassetta.on_tag(None)
        assert cassetta.status == "playing"
    asyncio.run(go())


# Adapters

def test_a_flickering_card_counts_once():
    p = Placements(misses_to_remove=3)
    seen = ["a", "a", None, "a", None, None, None, None, "a", "b"]
    assert [p.current if p.see(t) else "-" for t in seen] == ["a", "-", "-", "-", "-", "-", None, "-", "a", "b"]


def test_reader_recovers_from_a_loose_wire():
    class Chip:
        readings = iter([OSError("i2c"), b"\x04\xaa"])

        def read_passive_target(self, timeout):
            reading = next(self.readings)
            if isinstance(reading, Exception):
                raise reading
            return reading

    async def first():
        async for tag in PN532Reader(Chip, retry_seconds=0).tags():
            return tag
    assert asyncio.run(first()) == "04aa"


@pytest.mark.parametrize("text, expected", [
    ("https://open.spotify.com/track/4cOdK2?si=x", ("track", "4cOdK2")),
    ("https://open.spotify.com/intl-nb/album/1abc", ("album", "1abc")),
    ("spotify:playlist:37i9", ("playlist", "37i9")),
    ("baby whale", None),
    ("https://evil.example/open.spotify.com/track/1", None),
])
def test_spotify_links(text, expected):
    assert parse_link(text) == expected


def test_spotify_results_become_songs():
    song = to_song({"type": "track", "uri": "spotify:track:1", "name": "Hi", "artists": [{"name": "A"}, {"name": "B"}],
                    "album": {"images": [{"url": "big"}, {"url": "small"}]}})
    assert (song.subtitle, song.artwork) == ("A, B", "small")


def test_new_bluetooth_speaker_is_paired_and_playing_music_moves_to_it():
    calls, connected = [], False

    async def fake(*cmd, timeout=10):
        nonlocal connected
        calls.append(" ".join(cmd))
        if cmd[:2] == ("bluetoothctl", "connect"):
            connected = True
        if cmd[0] == "pactl" and cmd[-1] == "sinks":
            return 0, '[{"name": "bluez_output.AA_BB_CC_DD_EE_FF.1"}]' if connected else "[]"
        if cmd[-1] == "sink-inputs":
            return 0, "42\t1\t7\tPipeWire\n"
        return 0, ""
    asyncio.run(LinuxAudio(fake, 0).use("bt:AA:BB:CC:DD:EE:FF"))
    sink = "bluez_output.AA_BB_CC_DD_EE_FF.1"
    assert "bluetoothctl pair AA:BB:CC:DD:EE:FF" in calls
    assert calls[-3:] == [f"pactl set-default-sink {sink}", "pactl list short sink-inputs", f"pactl move-sink-input 42 {sink}"]


def test_speaker_ids_cannot_smuggle_in_other_arguments():
    async def fake(*cmd, timeout=10):
        return 0, "[]"
    for bad in ("bt:--help", "sink:--x", "nonsense"):
        with pytest.raises(CassettaError):
            asyncio.run(LinuxAudio(fake, 0).use(bad))


# The printed card

@pytest.mark.parametrize("svg", sorted(BUNDLED.glob("*.svg")), ids=lambda p: p.stem)
def test_card_is_solid_with_a_sealed_pocket(svg):
    spec = CardSpec()
    primary, secondary = build(spec, load_icon(svg.read_text(), spec.icon_size))
    whole = primary + secondary
    x0, y0, z0, x1, y1, z1 = whole.bounding_box()
    assert (x1 - x0, y1 - y0, z1 - z0) == pytest.approx((spec.width, spec.height, spec.thickness), abs=0.01)
    assert (primary ^ secondary).volume() == pytest.approx(0, abs=1e-3)
    # The only space inside is the pocket, and it touches no outer face.
    pocket = 3.1416 * (spec.tag_diameter / 2) ** 2 * spec.tag_depth
    assert whole.hull().volume() - whole.volume() == pytest.approx(pocket, rel=0.01)
    assert whole.genus() == -1  # an outer surface plus one closed inner one


def test_print_file_has_two_filaments():
    files = make_card(ROCKET, 'Tom & "Jo" <3', "#D23A20", "#FFFFFF")
    z = zipfile.ZipFile(io.BytesIO(files.threemf))
    for name in z.namelist():
        ET.fromstring(z.read(name))
    parts = ET.fromstring(z.read("Metadata/model_settings.config")).findall("object/part")
    assert [p.find("metadata[@key='extruder']").get("value") for p in parts] == ["1", "2"]


def test_pause_comes_right_after_the_pocket_is_open():
    spec = CardSpec()
    pocket_top = spec.thickness - spec.tag_cover
    assert spec.pause_z == pytest.approx(pocket_top + spec.layer_height)
    assert pocket_top / spec.layer_height == pytest.approx(round(pocket_top / spec.layer_height))


def test_icon_holes_follow_the_fill_rule():
    square = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><path {} d="M0 0H10V10H0Z{}"/></svg>'
    same, opposite = "M3 3H7V7H3Z", "M3 3V7H7V3Z"
    area = lambda attr, inner: load_icon(square.format(attr, inner), 10).area
    assert area("", same) == pytest.approx(100)
    assert area("", opposite) == pytest.approx(84)
    assert area('fill-rule="evenodd"', same) == pytest.approx(84)
    assert area('fill="currentColor"', opposite) == pytest.approx(84)


def test_icons_sized_in_em_work():
    svg = '<svg xmlns="http://www.w3.org/2000/svg" width="1em" height="1em" viewBox="0 0 24 24"><path d="M2 2h9v9H2z"/></svg>'
    assert load_icon(svg, 40).area == pytest.approx(1600)


def test_icon_search_uses_one_request_per_set_and_skips_two_tone():
    requests = []

    def server(request):
        requests.append(request.url.path)
        if request.url.path == "/search":
            return httpx.Response(200, json={"icons": ["ph:cat-thin", "ph:cat-fill", "ph:cat-duotone", "mdi:cat"]})
        names = request.url.params["icons"].split(",")
        return httpx.Response(200, json={"width": 24, "height": 24, "icons": {n: {"body": "<path d='M0 0h9v9z'/>"} for n in names}})

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(server)) as http:
            icons = Icons(http)
            assert await icons.search("cat") == ["cassetta:cat", "ph:cat-fill", "mdi:cat", "ph:cat-thin"]
            assert 'viewBox="0 0 24 24"' in await icons.svg("ph:cat-fill")
    asyncio.run(go())
    assert sorted(requests) == ["/mdi.json", "/ph.json", "/search"]


def test_cards_from_before_names_get_one(tmp_path):
    db = sqlite3.connect(tmp_path / "old.db")
    db.execute("CREATE TABLE cards (tag TEXT NOT NULL PRIMARY KEY, uri TEXT NOT NULL, title TEXT NOT NULL, subtitle TEXT NOT NULL, "
               "artwork TEXT NOT NULL, icon TEXT NOT NULL, 'primary' TEXT NOT NULL, secondary TEXT NOT NULL)")
    db.execute("INSERT INTO cards VALUES ('1', 'u', 'Hello', '', '', '<svg/>', '#000000', '#FFFFFF')")
    db.commit()
    db.close()
    card = Store(tmp_path / "old.db").card("1")
    assert (card.name, card.title, card.secondary) == ("Hello", "Hello", "#FFFFFF")


def test_mac_speakers_hide_virtual_devices_and_switch():
    class System:
        chosen = None

        def outputs(self):
            return [(7, "a", "MacBook Speakers", "bltn", True), (8, "b", "Bear", "blue", False), (9, "c", "BlackHole", "virt", False)]

        def set_default(self, device):
            self.chosen = device
            return True
    system = System()
    audio = MacAudio(system)
    assert [(s.name, s.kind, s.active) for s in asyncio.run(audio.speakers())] == \
        [("MacBook Speakers", "builtin", True), ("Bear", "bluetooth", False)]
    asyncio.run(audio.use("b"))
    assert system.chosen == 8
    with pytest.raises(CassettaError):
        asyncio.run(audio.use("gone"))


def test_settings_file(tmp_path):
    path = tmp_path / "settings.json"
    assert load_config(path) == Config()
    path.write_text('{"reader": "pn532", "port": 9000}')
    assert load_config(path) == Config(reader="pn532", port=9000)
    for bad in ("{", "[]", '{"raeder": "x"}', '{"port": "9000"}'):
        path.write_text(bad)
        with pytest.raises(SystemExit):
            load_config(path)


@pytest.mark.parametrize("name", ["settings.json", "settings.pi.json"])
def test_the_settings_files_we_ship_are_valid(name):
    assert load_config(Path(__file__).parent.parent / name).music == "spotify"


def test_changing_settings_in_the_app(tmp_path):
    path, restarts = tmp_path / "settings.json", []
    path.write_text('{"music": "spotify", "port": 9000}')
    app = create_app(Config(web=str(tmp_path / "none")), Store(":memory:"), path, lambda: restarts.append(1))
    new = {"reader": "pn532", "music": "simulated", "speakers": "simulated"}
    with TestClient(app) as client:
        assert client.get("/api/settings").json() == {**new, "reader": "simulated"}
        assert client.put("/api/settings", json={**new, "reader": "x"}).status_code == 422
        assert not restarts
        assert client.put("/api/settings", json=new).status_code == 200
        assert json.loads(path.read_text()) == {**new, "port": 9000}  # what the app doesn't show is kept
        path.write_text("{")
        assert client.put("/api/settings", json=new).status_code == 400
    assert path.read_text() == "{" and len(restarts) == 1


def test_secrets_file(tmp_path, monkeypatch):
    monkeypatch.setattr(os, "environ", {"KEPT": "old"})
    (tmp_path / ".env").write_text('# NOTE=1\nID="abc"\nSECRET = x=y\nKEPT=new\n')
    load_secrets(tmp_path / ".env")
    assert os.environ == {"KEPT": "old", "ID": "abc", "SECRET": "x=y"}
