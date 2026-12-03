"""db.py — Banco SQLite do PhysicFlix (data/physicflix.db).

Modelo:
  titles       obra (filme ou série), com dados do TMDB
  seasons      temporadas de uma série (pôster/sinopse próprios)
  discs        mídia física detectada (rótulo + serial); pode apontar para
               uma obra, com temporada e número do disco (vários discos por obra)
  files        arquivos tocáveis: extraídos de um disco, criados no autorador
               ou encontrados nas pastas de filmes locais
  profiles     perfis locais (só nome + avatar)
  user_titles  por perfil: minha lista, para assistir, nota, assistido
  user_discs   por perfil: assistido / episódios assistidos / tocado em
  progress     por perfil: posição de reprodução de cada arquivo
"""

import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

from . import config

SCHEMA_VERSION = 1

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);

CREATE TABLE IF NOT EXISTS titles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL CHECK (kind IN ('movie','series')),
    title TEXT NOT NULL,
    original_title TEXT,
    year TEXT,
    synopsis TEXT,
    tmdb_id INTEGER,
    tmdb_rating REAL,
    poster_url TEXT,
    backdrop_url TEXT,
    genres TEXT,
    runtime INTEGER,
    created_at TEXT NOT NULL,
    UNIQUE (kind, tmdb_id)
);

CREATE TABLE IF NOT EXISTS seasons (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title_id INTEGER NOT NULL REFERENCES titles(id) ON DELETE CASCADE,
    season_number INTEGER NOT NULL,
    name TEXT,
    synopsis TEXT,
    poster_url TEXT,
    episode_count INTEGER,
    year TEXT,
    UNIQUE (title_id, season_number)
);

CREATE TABLE IF NOT EXISTS discs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    label TEXT NOT NULL,
    serial TEXT,
    disc_type TEXT NOT NULL DEFAULT 'dvd',
    guessed_title TEXT,
    title_id INTEGER REFERENCES titles(id) ON DELETE SET NULL,
    season_number INTEGER,
    disc_number INTEGER,
    episode_count INTEGER,
    first_episode INTEGER,
    note TEXT,
    drive TEXT,
    confirmed INTEGER NOT NULL DEFAULT 0,
    added_at TEXT NOT NULL,
    last_seen_at TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS discs_identity ON discs (label, IFNULL(serial, ''));

CREATE TABLE IF NOT EXISTS files (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    path TEXT NOT NULL UNIQUE,
    kind TEXT NOT NULL,
    source TEXT NOT NULL,
    disc_id INTEGER REFERENCES discs(id) ON DELETE CASCADE,
    title_id INTEGER REFERENCES titles(id) ON DELETE SET NULL,
    season_number INTEGER,
    episode INTEGER,
    name TEXT,
    duration_s INTEGER,
    size_bytes INTEGER,
    library_root TEXT,
    guessed_title TEXT,
    guessed_year TEXT,
    added_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS profiles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    avatar TEXT NOT NULL,
    created_at TEXT NOT NULL,
    last_used_at TEXT
);

CREATE TABLE IF NOT EXISTS user_titles (
    profile_id INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    title_id INTEGER NOT NULL REFERENCES titles(id) ON DELETE CASCADE,
    in_list INTEGER NOT NULL DEFAULT 0,
    to_watch INTEGER NOT NULL DEFAULT 0,
    rating REAL,
    watched INTEGER NOT NULL DEFAULT 0,
    watched_at TEXT,
    updated_at TEXT,
    PRIMARY KEY (profile_id, title_id)
);

CREATE TABLE IF NOT EXISTS user_discs (
    profile_id INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    disc_id INTEGER NOT NULL REFERENCES discs(id) ON DELETE CASCADE,
    watched INTEGER NOT NULL DEFAULT 0,
    watched_episodes TEXT NOT NULL DEFAULT '[]',
    last_played_at TEXT,
    PRIMARY KEY (profile_id, disc_id)
);

CREATE TABLE IF NOT EXISTS progress (
    profile_id INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    file_id INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
    position_s REAL NOT NULL DEFAULT 0,
    duration_s REAL,
    finished INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (profile_id, file_id)
);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect(path=None) -> sqlite3.Connection:
    path = path or config.DB_PATH
    os.makedirs(os.path.dirname(path), exist_ok=True)
    conn = sqlite3.connect(path, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


@contextmanager
def tx(path=None):
    """Conexão com commit automático no fim (rollback em erro)."""
    conn = connect(path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init(path=None):
    with tx(path) as c:
        c.executescript(SCHEMA)
        c.execute("INSERT OR IGNORE INTO meta (key, value) VALUES ('schema_version', ?)", (str(SCHEMA_VERSION),))


def meta_get(c, key, default=None):
    row = c.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return row[0] if row else default


def meta_set(c, key, value):
    c.execute("INSERT INTO meta (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
              (key, None if value is None else str(value)))


def rows(cur) -> list:
    return [dict(r) for r in cur.fetchall()]
