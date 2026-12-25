![Cassetta: a red car on a sunny Italian coast road, its cassette tape spelling the name in the sky](docs/header.svg)

# Cassetta

A jukebox played with printed cards: put a card on the reader, hear its song. The music
pauses when the card is taken off, and continues when it is put back. A web app gives each card a
song, an icon and colors, and makes the file for printing it.

## Hardware

Written for a Raspberry Pi Zero 2 WH. A Pi 5 or Pi 4 uses the same wiring.

| Part | Notes |
|---|---|
| Raspberry Pi Zero 2 WH | The "H" means the pins are already soldered on. 512 MB of memory, Wi-Fi and Bluetooth built in |
| microSD card, 16 GB or more | For 64-bit Raspberry Pi OS |
| Power supply, 5 V 2.5 A, micro-USB | The Pi 5 needs its own USB-C supply |
| PN532 NFC Module V3 (the red board) | Its own pins often come loose and need soldering |
| 4 female-to-female jumper wires | |
| Round NFC stickers, 25 mm, NTAG213 or NTAG215 | One per card |
| Bluetooth speaker | USB and HDMI sound also work |
| 3D printer with two colors | Files are made for Bambu Studio with an AMS |

```text
 card with sticker
        |  NFC
     PN532 ---I2C, 4 wires--- Raspberry Pi Zero 2 WH ---Bluetooth--- speaker
                                  |         |
                              Wi-Fi: app   Wi-Fi: Spotify
```

### Wiring

Unplug the Pi first. On the PN532, set switch 1 to ON and switch 2 to OFF.

| PN532 | Pi pin | Name |
|---|---|---|
| VCC | 1 | 3.3V |
| SDA | 3 | GPIO2 |
| SCL | 5 | GPIO3 |
| GND | 6 | GND |

Pin 1 is at the microSD end of the header, on the row nearer the middle of the board. The pins
opposite 1 and 3 carry 5V, so leave them alone. [pinout.xyz](https://pinout.xyz) shows every pin.

## Run it on a Mac

```bash
cd web && pnpm install && pnpm build
```

```bash
uv run cassetta
```

Open http://127.0.0.1:8000. While working on the web app, also run `pnpm dev` in `web/` and use
the address it prints.

Tests: `uv run pytest` and, in `web/`, `pnpm check`.

### Settings

`settings.json` says what is real and what is simulated:

| Setting | Simulated | Real |
|---|---|---|
| `reader` | `"simulated"`: buttons in the web app | `"pn532"` |
| `music` | `"simulated"`: demo songs, no sound | `"spotify"`: search, and playback through Soloist |
| `speakers` | `"simulated"`: made-up speakers | `"system"`: this computer's own, on a Mac or a Pi |

As it comes, only the reader is simulated. To use another file, such as the one for the Pi, run
`uv run cassetta --settings settings.pi.json`. The other settings are in `Config` in
`src/cassetta/config.py`.

The Settings screen in the web app changes these three in the same file, and restarts Cassetta.

Secrets go in `.env`, which git ignores. Restart after changing it.

### Set up Spotify

1. Create an app in the [dashboard](https://developer.spotify.com/dashboard). Copy `.env.example`
   to `.env` and fill in the client ID and secret. This is for song search.
2. Download Soloist, Spotify's player, from
   [Spotify](https://developer.spotify.com/documentation/soloist/reference/downloads-and-updates),
   unpack it, and run `sudo install -m 755 soloist /usr/local/bin/soloist` in that folder.
3. Get a [Soloist key](https://developer.spotify.com/dashboard/soloist), which needs Premium, and
   save it with `soloist setup-api-key`. Soloist stores it itself, not in `.env`.
4. Start the player and leave it running: `soloist --device-name Cassetta --ws 127.0.0.1:9090`
5. The first time, open Spotify on a phone or computer on the same network and pick "Cassetta" as
   the speaker. That is the login.

Spotify normally continues with similar songs. Cassetta pauses at the end of the card's song, album
or playlist instead. It has to be running for that, so it also pauses the music when it is stopped.

## Swappable parts

`src/cassetta/ports.py` describes the tag reader, music search, playback and speakers.
`config.py` picks which one runs, from the settings above.

To add Apple Music, write a `MusicCatalog` and a `Player`, and add them to `make_music` in `config.py`.

The sticker is never written to. A card is found by the sticker's built-in ID, and its song
is a row in `data/cassetta.db`.

## Cards

The card is 60 x 80 x 4 mm and prints face down. The sticker is sealed inside:

1. Add the card in the app by tapping the loose sticker, and check that it plays.
2. Open the print file in Bambu Studio with 0.2 mm layers and slice it. In the preview, drag the
   layer slider to 3.2 mm, right-click its handle and add a pause. Slice again.
3. When the printer pauses, lay the sticker flat in the round pocket, sticky side down.
4. Resume. The last layers close the pocket.

Sizes are in `CardSpec` in `src/cassetta/cardmaker.py`. The pocket fits a 25 mm round sticker.

## Set up the Raspberry Pi

Not tried on real hardware yet. Use 64-bit Raspberry Pi OS (Trixie).

1. Wire up the PN532 as shown under Hardware.
2. `sudo raspi-config nonint do_i2c 0`
3. `sudo apt install bluez pulseaudio-utils libspa-0.2-bluetooth`
4. Install [Soloist](https://developer.spotify.com/documentation/soloist/tutorials/getting-started),
   run `soloist setup-api-key`, start it, then pick "Cassetta" as the speaker in the Spotify app.
5. Copy this folder, with `web/dist` already built, to `~/cassetta` and run `uv sync --extra pi --no-dev`.
6. Copy `.env.example` to `.env` and fill it in. `settings.pi.json` has the other settings.
7. Copy `deploy/*.service` to `~/.config/systemd/user/`, then
   `systemctl --user enable --now soloist cassetta` and `sudo loginctl enable-linger $USER`.

Soloist versions stop working 90 days after they are built, so it needs regular updates.
Nothing here does that yet.

## Spotify's rules

This is a personal project for use at home. The web app is for parents, the cards and player are
for their children. Spotify's
[developer policy](https://developer.spotify.com/policy) says not to build products targeted to
children, so read it before sharing this or using it with an account you care about.

The app follows the [design guidelines](https://developer.spotify.com/documentation/design) by
showing titles and artwork unchanged, with Spotify's logo and a link back. The logo in
`web/src/assets` is Spotify's own file and trademark: don't alter it.
