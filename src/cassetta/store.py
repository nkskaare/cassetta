"""Cards and settings, in one SQLite file."""
from __future__ import annotations

import sqlite3
import threading
from dataclasses import asdict, dataclass, fields
from pathlib import Path


@dataclass(frozen=True)
class Card:
    tag: str
    name: str        # what the family calls the card; the title stays as the music service wrote it
    uri: str
    title: str
    subtitle: str
    artwork: str
    icon: str        # the SVG source
    primary: str
    secondary: str


COLUMNS = [f.name for f in fields(Card)]
QUOTED = [f'"{c}"' for c in COLUMNS]  # "primary" is a word SQL keeps for itself
ALL = ", ".join(QUOTED)


class Store:
    def __init__(self, path: Path | str):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._lock = threading.Lock()
        with self._lock, self._db:
            columns = ", ".join(f"{c} TEXT NOT NULL" + (" PRIMARY KEY" if c == '"tag"' else "") for c in QUOTED)
            self._db.execute(f"CREATE TABLE IF NOT EXISTS cards ({columns})")
            have = {row[1] for row in self._db.execute("PRAGMA table_info(cards)")}
            if "name" not in have:  # made before cards had their own name
                self._db.execute("ALTER TABLE cards ADD COLUMN name TEXT NOT NULL DEFAULT ''")
                self._db.execute("UPDATE cards SET name = title")
            self._db.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")

    def _run(self, sql: str, args=()) -> list[tuple]:
        with self._lock, self._db:
            return self._db.execute(sql, args).fetchall()

    def cards(self) -> list[Card]:
        return [Card(*row) for row in self._run(f"SELECT {ALL} FROM cards ORDER BY rowid")]

    def card(self, tag: str) -> Card | None:
        rows = self._run(f"SELECT {ALL} FROM cards WHERE tag = ?", (tag,))
        return Card(*rows[0]) if rows else None

    def save(self, card: Card) -> None:
        updates = ", ".join(f"{c} = excluded.{c}" for c in QUOTED[1:])
        self._run(f"INSERT INTO cards ({ALL}) VALUES ({', '.join(':' + c for c in COLUMNS)}) "
                  f"ON CONFLICT (tag) DO UPDATE SET {updates}", asdict(card))

    def delete(self, tag: str) -> None:
        self._run("DELETE FROM cards WHERE tag = ?", (tag,))

    def setting(self, key: str) -> str | None:
        rows = self._run("SELECT value FROM settings WHERE key = ?", (key,))
        return rows[0][0] if rows else None

    def set_setting(self, key: str, value: str) -> None:
        self._run("INSERT OR REPLACE INTO settings VALUES (?, ?)", (key, value))
