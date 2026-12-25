import argparse
import logging
import os
import sys
from pathlib import Path

import uvicorn

from .app import create_app
from .config import load_config, load_secrets


def main():
    parser = argparse.ArgumentParser(prog="cassetta", description="Play music with printed cards")
    parser.add_argument("--settings", type=Path, default=Path("settings.json"))
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    environment = dict(os.environ)
    load_secrets(Path(".env"))
    config = load_config(args.settings)
    logging.info("Reader: %s. Music: %s. Speakers: %s.", config.reader, config.music, config.speakers)
    restarting = False

    def restart():
        nonlocal restarting
        restarting = server.should_exit = True

    app = create_app(config, settings=args.settings, restart=restart)
    # Open event streams would otherwise hold up a restart.
    server = uvicorn.Server(uvicorn.Config(app, host=config.host, port=config.port, timeout_graceful_shutdown=2))
    server.run()
    if restarting:
        # Start over in the same process, without the old secrets so .env is read again.
        os.execve(sys.executable, [sys.executable, "-m", "cassetta", *sys.argv[1:]], environment)
    if not server.started:
        sys.exit(3)  # the port was taken, for example


if __name__ == "__main__":
    main()
