import asyncio
import hashlib
import json
import logging
import os
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

from pydantic import BaseModel

from mailer import Address, Mail, MailError, deliver, require_mail
from router import RouterError


class Settings(BaseModel):
    enabled: bool
    recipient: Address | None = None


class Forwarder:
    def __init__(self, list_sms):
        self.list_sms = list_sms
        self.lock = asyncio.Lock()
        self.path = Path(os.getenv("DATA_DIR", "data")) / "forwarding.db"
        self.last_error = None

    @contextmanager
    def database(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.row_factory = sqlite3.Row
            yield db

    def initialize(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.database() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS settings (
                    id INTEGER PRIMARY KEY CHECK(id=1), enabled INTEGER NOT NULL, recipient TEXT);
                INSERT OR IGNORE INTO settings VALUES (1,0,NULL);
                CREATE TABLE IF NOT EXISTS seen (key TEXT PRIMARY KEY);
                CREATE TABLE IF NOT EXISTS pending (
                    key TEXT PRIMARY KEY, payload TEXT NOT NULL);
            """)

    def status(self):
        with self.database() as db:
            row = db.execute("SELECT enabled,recipient FROM settings WHERE id=1").fetchone()
            count = db.execute("SELECT COUNT(*) FROM pending").fetchone()[0]
        return {"enabled": bool(row["enabled"]), "recipient": row["recipient"],
                    "pending": count, "last_error": self.last_error}

    async def incoming(self):
        found = {}
        for store in (1, 0):
            messages = (await self.list_sms(0, 500, store))["messages"]
            for item in messages:
                if str(item["tag"]) not in ("0", "1"):
                    continue
                identity = [store, item["id"], item["number"], item["date"], item["content"]]
                key = hashlib.sha256(json.dumps(identity).encode()).hexdigest()
                found[key] = item
        return found

    async def configure(self, config: Settings):
        async with self.lock:
            old = self.status()
            recipient = config.recipient or old["recipient"]
            if config.enabled:
                require_mail()
                if not recipient:
                    raise MailError("Podaj adres odbiorcy forwardowania.")
            activating = config.enabled and not old["enabled"]
            baseline = await self.incoming() if activating else {}
            with self.database() as db:
                if activating:
                    db.execute("DELETE FROM seen")
                    db.executemany("INSERT INTO seen VALUES (?)", ((k,) for k in baseline))
                if not config.enabled:
                    db.execute("DELETE FROM pending")
                db.execute("UPDATE settings SET enabled=?, recipient=? WHERE id=1",
                           (config.enabled, recipient))
            self.last_error = None
            return self.status()

    async def poll(self):
        async with self.lock:
            state = self.status()
            if not state["enabled"]:
                return
            try:
                found = await self.incoming()
                self.last_error = None
            except RouterError as exc:
                # Messages already queued can still be delivered while the modem is offline.
                self.last_error = str(exc)
                found = {}
            with self.database() as db:
                for key, item in found.items():
                    new = db.execute("INSERT OR IGNORE INTO seen VALUES (?)", (key,)).rowcount
                    if new:
                        mail = Mail(to=state["recipient"], subject=f"SMS od {item['number']}",
                                    text=item["text"] or item["content"] or "(pusta wiadomość)")
                        db.execute("INSERT INTO pending VALUES (?,?)", (key, mail.model_dump_json()))
        # Release the lock between deliveries so the panel can stop forwarding.
        while True:
            async with self.lock:
                with self.database() as db:
                    row = db.execute("SELECT key,payload FROM pending ORDER BY rowid LIMIT 1").fetchone()
                if row is None:
                    return
                await deliver(Mail.model_validate_json(row["payload"]), "sms-" + row["key"])
                with self.database() as db:
                    db.execute("DELETE FROM pending WHERE key=?", (row["key"],))

    async def run(self):
        while True:
            try:
                await self.poll()
            except (MailError, RouterError, sqlite3.Error, ValueError, KeyError) as exc:
                self.last_error = str(exc) if isinstance(exc, (MailError, RouterError)) else "Błąd przetwarzania skrzynki."
                logging.getLogger(__name__).warning("%s", self.last_error)
            await asyncio.sleep(30)
