"""Lokal kunskapsbas (SQLite + fulltextsök) för ledtrådar och teorier."""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

DB_PATH = Path(__file__).with_name("mysterier.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS clues (
    id          INTEGER PRIMARY KEY,
    source      TEXT NOT NULL,          -- reddit / gtaforums / manuell / web
    url         TEXT UNIQUE,
    title       TEXT,
    body        TEXT,
    author      TEXT,
    score       INTEGER DEFAULT 0,
    created_utc REAL,
    added_utc   REAL NOT NULL
);
CREATE VIRTUAL TABLE IF NOT EXISTS clues_fts USING fts5(
    title, body, content='clues', content_rowid='id', tokenize='unicode61'
);
CREATE TRIGGER IF NOT EXISTS clues_ai AFTER INSERT ON clues BEGIN
    INSERT INTO clues_fts(rowid, title, body) VALUES (new.id, new.title, new.body);
END;
CREATE TRIGGER IF NOT EXISTS clues_ad AFTER DELETE ON clues BEGIN
    INSERT INTO clues_fts(clues_fts, rowid, title, body) VALUES ('delete', old.id, old.title, old.body);
END;
CREATE TRIGGER IF NOT EXISTS clues_au AFTER UPDATE ON clues BEGIN
    INSERT INTO clues_fts(clues_fts, rowid, title, body) VALUES ('delete', old.id, old.title, old.body);
    INSERT INTO clues_fts(rowid, title, body) VALUES (new.id, new.title, new.body);
END;

CREATE TABLE IF NOT EXISTS theories (
    id          INTEGER PRIMARY KEY,
    mystery     TEXT NOT NULL,
    theory      TEXT NOT NULL,
    evidence    TEXT,                   -- JSON-lista med ledtråds-id/URL:er
    next_steps  TEXT,                   -- JSON-lista
    confidence  TEXT,                   -- låg / medel / hög
    status      TEXT DEFAULT 'öppen',   -- öppen / löst / avfärdad
    updated_utc REAL NOT NULL
);
"""


def connect() -> sqlite3.Connection:
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con


def add_clue(source: str, title: str, body: str, url: str | None = None,
             author: str | None = None, score: int = 0,
             created_utc: float | None = None) -> int | None:
    """Lägg till en ledtråd. Returnerar id, eller None om URL:en redan finns."""
    with connect() as con:
        cur = con.execute(
            "INSERT OR IGNORE INTO clues(source,url,title,body,author,score,created_utc,added_utc)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (source, url, title, body, author, score, created_utc, time.time()),
        )
        return cur.lastrowid if cur.rowcount else None


def _fts_query(text: str) -> str:
    # Gör om fritext till en tolerant FTS5-fråga: varje ord som prefix, OR mellan.
    words = [w.strip('"\'*()') for w in text.split()]
    words = [w for w in words if w]
    return " OR ".join(f'"{w}"*' for w in words) or '""'


def search_clues(query: str, limit: int = 15) -> list[dict]:
    with connect() as con:
        rows = con.execute(
            "SELECT c.id, c.source, c.url, c.title, c.score, c.created_utc,"
            " snippet(clues_fts, 1, '[', ']', ' … ', 40) AS snippet"
            " FROM clues_fts JOIN clues c ON c.id = clues_fts.rowid"
            " WHERE clues_fts MATCH ? ORDER BY bm25(clues_fts) LIMIT ?",
            (_fts_query(query), limit),
        ).fetchall()
    return [dict(r) for r in rows]


def get_clue(clue_id: int, max_chars: int = 12000) -> dict | None:
    with connect() as con:
        row = con.execute("SELECT * FROM clues WHERE id=?", (clue_id,)).fetchone()
    if not row:
        return None
    d = dict(row)
    if d["body"] and len(d["body"]) > max_chars:
        d["body"] = d["body"][:max_chars] + f"\n…[avkortad, {len(row['body'])} tecken totalt]"
    return d


def recent_clues(limit: int = 30) -> list[dict]:
    with connect() as con:
        rows = con.execute(
            "SELECT id, source, url, title, score FROM clues ORDER BY added_utc DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]


def top_clues(limit: int = 200) -> list[dict]:
    """Ledtrådar sorterade på relevans (flest mysterieord / högst Reddit-poäng först)."""
    with connect() as con:
        rows = con.execute("SELECT id, source, url, title, score FROM clues ORDER BY score DESC LIMIT ?",
                           (limit,)).fetchall()
    return [dict(r) for r in rows]


def save_theory(mystery: str, theory: str, evidence: list, next_steps: list,
                confidence: str, status: str = "öppen", theory_id: int | None = None) -> int:
    with connect() as con:
        args = (mystery, theory, json.dumps(evidence, ensure_ascii=False),
                json.dumps(next_steps, ensure_ascii=False), confidence, status, time.time())
        if theory_id:
            con.execute(
                "UPDATE theories SET mystery=?, theory=?, evidence=?, next_steps=?, confidence=?,"
                " status=?, updated_utc=? WHERE id=?", (*args, theory_id))
            return theory_id
        cur = con.execute(
            "INSERT INTO theories(mystery,theory,evidence,next_steps,confidence,status,updated_utc)"
            " VALUES (?,?,?,?,?,?,?)", args)
        return cur.lastrowid


def list_theories(status: str | None = None) -> list[dict]:
    with connect() as con:
        if status:
            rows = con.execute("SELECT * FROM theories WHERE status=? ORDER BY updated_utc DESC",
                               (status,)).fetchall()
        else:
            rows = con.execute("SELECT * FROM theories ORDER BY updated_utc DESC").fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["evidence"] = json.loads(d["evidence"] or "[]")
        d["next_steps"] = json.loads(d["next_steps"] or "[]")
        out.append(d)
    return out


def stats() -> dict:
    with connect() as con:
        by_source = dict(con.execute("SELECT source, COUNT(*) FROM clues GROUP BY source").fetchall())
        n_theories = con.execute("SELECT COUNT(*) FROM theories").fetchone()[0]
    return {"ledtrådar": by_source, "teorier": n_theories}
