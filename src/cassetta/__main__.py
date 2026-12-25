import argparse
import logging
from pathlib import Path

import uvicorn

from .app import create_app
from .config import load_config, load_secrets


def main():
    parser = argparse.ArgumentParser(prog="cassetta", description="Play music with printed cards")
    parser.add_argument("--settings", type=Path, default=Path("settings.json"))
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    load_secrets(Path(".env"))
    config = load_config(args.settings)
    logging.info("Reader: %s. Music: %s. Speakers: %s.", config.reader, config.music, config.speakers)
    # Open event streams would otherwise hold up a restart.
    uvicorn.run(create_app(config), host=config.host, port=config.port, timeout_graceful_shutdown=2)


if __name__ == "__main__":
    main()
