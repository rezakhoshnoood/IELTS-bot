import json
import sqlite3
from datetime import datetime, timedelta, timezone


class Store:
    def __init__(self, directory):
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.db = sqlite3.connect(directory / "bot.sqlite3", timeout=30)
        (directory / "bot.sqlite3").chmod(0o600)
        self.db.executescript("""
          CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS history (
            id INTEGER PRIMARY KEY, chat INTEGER, role TEXT, content TEXT, created TEXT);
          CREATE TABLE IF NOT EXISTS delivered (
            day TEXT, chat INTEGER, part INTEGER, PRIMARY KEY(day, chat, part));
        """)
        self.db.commit()
        self.prune()

    def get(self, key, default=None):
        row = self.db.execute("SELECT value FROM kv WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def set(self, key, value):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO kv VALUES (?,?)", (key, json.dumps(value)))

    def history(self, chat):
        rows = self.db.execute(
            "SELECT role,content FROM history WHERE chat=? ORDER BY id DESC LIMIT 12", (chat,)
        ).fetchall()
        return [{"role": r, "content": c} for r, c in reversed(rows)]

    def remember(self, chat, role, content):
        with self.db:
            self.db.execute("INSERT INTO history(chat,role,content,created) VALUES (?,?,?,?)",
                            (chat, role, content[:12000], datetime.now(timezone.utc).isoformat()))
            self.db.execute("DELETE FROM history WHERE chat=? AND id NOT IN "
                            "(SELECT id FROM history WHERE chat=? ORDER BY id DESC LIMIT 12)", (chat, chat))

    def clear(self, chat):
        with self.db:
            self.db.execute("DELETE FROM history WHERE chat=?", (chat,))

    def prune(self):
        cutoff = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
        with self.db:
            self.db.execute("DELETE FROM history WHERE created < ?", (cutoff,))

    def done(self, day, chat, part):
        return self.db.execute("SELECT 1 FROM delivered WHERE day=? AND chat=? AND part=?",
                               (day, chat, part)).fetchone() is not None

    def mark(self, day, chat, part):
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO delivered VALUES (?,?,?)", (day, chat, part))
