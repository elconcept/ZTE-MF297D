import os
import re
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

from fastapi import HTTPException
from pydantic import BaseModel, Field, field_validator


def default_phone():
    return normalize(os.getenv("SMS_DEFAULT_TO") or os.getenv("TEL_TOMEK") or "")


def normalize(number: str) -> str:
    digits = re.sub(r"[\s().-]", "", number)
    if re.fullmatch(r"[0-9]{9}", digits):
        return "+48" + digits
    return digits


class Contact(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    number: str = Field(default="", max_length=32)
    nickname: str = Field(default="", max_length=100)
    email: str = Field(default="", max_length=254, pattern=r"^(?:[^\s@<>;,]+@[^\s@<>;,]+\.[^\s@<>;,]+)?$")

    @field_validator("name", "number", "nickname", "email", mode="before")
    @classmethod
    def strip_value(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("number")
    @classmethod
    def validate_number(cls, value):
        value = normalize(value)
        if value and not re.fullmatch(r"\+?[0-9*#]{1,30}", value):
            raise ValueError("Nieprawidłowy numer telefonu.")
        return value


@contextmanager
def database():
    path = Path(os.getenv("DATA_DIR", "data"))
    path.mkdir(exist_ok=True, parents=True)
    with closing(sqlite3.connect(path / "contacts.db")) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("""CREATE TABLE IF NOT EXISTS contacts
                      (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, number TEXT)""")
        db.execute("CREATE TABLE IF NOT EXISTS initialized (id INTEGER PRIMARY KEY)")
        db.execute("BEGIN IMMEDIATE")
        columns = {row["name"] for row in db.execute("PRAGMA table_info(contacts)")}
        for column in ("nickname", "email"):
            if column not in columns:
                db.execute(f"ALTER TABLE contacts ADD COLUMN {column} TEXT NOT NULL DEFAULT ''")
        if db.execute("INSERT OR IGNORE INTO initialized VALUES (1)").rowcount:
            seeds = [
                ("Natalia Czaplińska", os.getenv("TEL_NATALIA")),
                ("Tomek Kaczmarczyk", os.getenv("TEL_TOMEK") or default_phone()),
                ("Tomek Kaczmarczyk Firmowy", os.getenv("TEL_TOMEK_FIRMOWY")),
            ]
            db.executemany("INSERT INTO contacts(name,number) VALUES (?,?)",
                           [(name, normalize(number or "")) for name, number in seeds])
        db.execute("CREATE TABLE IF NOT EXISTS migrations (name TEXT PRIMARY KEY)")
        if db.execute("INSERT OR IGNORE INTO migrations VALUES ('owner_email')").rowcount:
            db.execute("UPDATE contacts SET email=? WHERE id=2 AND number=? AND email=''",
                       (os.getenv("EMAIL_DEFAULT_TO", ""), default_phone()))
        yield db


def contacts_config():
    with database() as db:
        return [dict(row) for row in db.execute("SELECT * FROM contacts ORDER BY id")]


def save_contact(contact, contact_id=None):
    with database() as db:
        if contact.number and db.execute("SELECT 1 FROM contacts WHERE number=? AND id IS NOT ?",
                      (contact.number, contact_id)).fetchone():
            raise HTTPException(409, "Ten numer już jest w kontaktach.")
        if contact_id is None:
            contact_id = db.execute("INSERT INTO contacts(name,number,nickname,email) VALUES (?,?,?,?)",
                                    (contact.name, contact.number, contact.nickname, contact.email)).lastrowid
        elif not db.execute("UPDATE contacts SET name=?,number=?,nickname=?,email=? WHERE id=?",
                            (contact.name, contact.number, contact.nickname, contact.email, contact_id)).rowcount:
            raise HTTPException(404, "Kontakt nie istnieje.")
        return {"id": contact_id, **contact.model_dump()}


def remove_contact(contact_id):
    with database() as db:
        if not db.execute("DELETE FROM contacts WHERE id=?", (contact_id,)).rowcount:
            raise HTTPException(404, "Kontakt nie istnieje.")
        return {"id": contact_id}

def resolve(value, channel):
    query = str(value).strip().casefold()
    if not query:
        raise ValueError("Brak odbiorcy.")
    rows = contacts_config()
    full, partial = [], []
    for row in rows:
        fields = [str(row["id"]), row["name"], row["nickname"], row["number"], row["email"]]
        fields = [field.casefold() for field in fields if field]
        if query in fields or (row["number"] and normalize(query) == row["number"]):
            full.append(row)
        elif any(query in field for field in fields):
            partial.append(row)
    direct = normalize(query) if channel == "number" else str(value).strip()
    valid = (re.fullmatch(r"\+[1-9][0-9]{6,14}", direct) if channel == "number"
             else re.fullmatch(r"[^\s@<>;,]+@[^\s@<>;,]+\.[^\s@<>;,]+", direct))
    if not full and valid:
        return direct
    matches = full or partial
    if len(matches) > 1:
        raise ValueError("Kilka pasujących kontaktów. Podaj jednoznaczne ID.")
    if not matches or not matches[0][channel]:
        raise ValueError("Nie znaleziono adresu odbiorcy dla tego kanału.")
    return matches[0][channel]
