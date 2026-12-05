"""HTTP adapter for immediate SMSAPI sends over the local SIM."""

import os
import re
import secrets
import sqlite3
import time
import unicodedata
from contextlib import closing
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qsl

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse, PlainTextResponse

from addressbook import contacts_config, resolve
from router import RouterError

GSM = set(
    "@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞÆæßÉ !\"#¤%&'()*+,-./0123456789:;<=>?¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§¿abcdefghijklmnopqrstuvwxyzäöñüà"
)
EXT = set("^{}\\[~]|€\f")
FLAGS = {
    "test",
    "normalize",
    "nounicode",
    "details",
    "skip_foreign",
    "allow_duplicates",
    "check_idx",
}
PERSONAL = {f"param{i}" for i in range(1, 5)}
FIELDS = (
    FLAGS
    | PERSONAL
    | {
        "encoding",
        "to",
        "from",
        "message",
        "format",
        "idx",
        "max_parts",
        "date",
        "date_validate",
    }
)
CHARSETS = {
    "utf-8": "utf-8",
    "utf8": "utf-8",
    "windows-1250": "cp1250",
    "iso-8859-2": "iso8859-2",
}


def parameters(raw):
    # Percent escapes convey the original octets even for legacy character sets.
    pairs = parse_qsl(raw.decode("ascii"), keep_blank_values=True, encoding="latin1")
    charset = dict(pairs).get("encoding", "").lower()
    if charset and charset not in CHARSETS:
        raise ValueError("Unsupported encoding")
    result = {}
    for key, value in pairs:
        octets = value.encode("latin1")
        try:
            result[key] = octets.decode(CHARSETS.get(charset, "utf-8"))
        except UnicodeDecodeError:
            if charset:
                raise
            result[key] = octets.decode("cp1250")
    return result


def digits(raw):
    number = raw.strip()
    if re.fullmatch(r"[0-9]{9}", number):
        return "48" + number
    number = number.removeprefix("+").removeprefix("00")
    return number if re.fullmatch(r"[1-9][0-9]{6,14}", number) else None


def dimensions(message):
    gsm = all(c in GSM or c in EXT for c in message)
    widths = [
        1 + (c in EXT) if gsm else len(c.encode("utf-16-be")) // 2 for c in message
    ]
    length = sum(widths)
    if length <= (160 if gsm else 70):
        return gsm, length, 1
    limit = 153 if gsm else 67
    used, parts = 0, 1
    for width in widths:
        if used + width > limit:
            parts += 1
            used = 0
        used += width
    return gsm, length, parts


def record_idx(idx, check, test):
    path = Path(os.getenv("DATA_DIR", "data")) / "smsapi-idx.db"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS recent (idx TEXT PRIMARY KEY, ts INTEGER NOT NULL)"
        )
        now = int(time.time())
        db.execute("DELETE FROM recent WHERE ts <= ?", (now - 86400,))
        if (
            check
            and db.execute(
                "SELECT 1 FROM recent WHERE idx=?", (idx.lower(),)
            ).fetchone()
        ):
            return False
        if not test:
            # Reserve before modem I/O: a lost response must not trigger a duplicate.
            db.execute("INSERT OR REPLACE INTO recent VALUES (?,?)", (idx.lower(), now))
        return True


def routes(router):
    api = APIRouter()

    @api.get("/contacts")
    async def contacts(
        request: Request,
        offset: int = Query(0, ge=0),
        limit: int = Query(100, ge=1),
        q: str = "",
        phone_number: str = "",
        first_name: str = "",
        last_name: str = "",
        sort: str = "",
    ):
        fields = {"first_name", "last_name", "phone_number", "id"}
        if set(request.query_params) - (
            fields
            | {
                "offset",
                "limit",
                "q",
                "orderBy",
                "sort",
                "email",
                "gender",
                "birthday_date",
                "group_id",
            }
        ):
            raise HTTPException(400, "Unsupported contact filter")
        order = sort or request.query_params.get("orderBy", "")
        if order and order.removeprefix("-") not in fields:
            raise HTTPException(400, "Unsupported sort field")
        if any(
            request.query_params.get(k)
            for k in ("gender", "birthday_date", "group_id")
        ):
            return {"size": 0, "collection": []}
        rows = []
        for contact in contacts_config():
            i = contact["id"]
            number = digits(re.sub(r"[\s().-]", "", contact["number"]))
            first, _, last = contact["name"].partition(" ")
            if not number or (phone_number and number != digits(phone_number)):
                continue
            email = request.query_params.get("email", "")
            if email and email.casefold() != contact["email"].casefold():
                continue
            if first_name.casefold() not in first.casefold():
                continue
            if last_name.casefold() not in last.casefold():
                continue
            if request.query_params.get("id", str(i)) != str(i):
                continue
            if q.casefold() in (" ".join((contact["name"], number, contact["email"], contact["nickname"]))).casefold():
                rows.append(
                    {
                        "id": str(i), "first_name": first, "last_name": last, "phone_number": number, "email": contact["email"]
                    }
                )
        if order:
            rows.sort(
                key=lambda row: row[order.removeprefix("-")].casefold(),
                reverse=order.startswith("-"),
            )
        return {"size": len(rows), "collection": rows[offset : offset + limit]}

    @api.get("/sms.do")
    @api.post("/sms.do")
    async def send(request: Request):
        raw = request.scope["query_string"]
        p = dict(request.query_params)

        def error(code, message, **extra):
            if p.get("format") == "json":
                return JSONResponse(dict(error=code, message=message, **extra))
            return PlainTextResponse(f"ERROR:{code}")

        try:
            kind = request.headers.get("content-type", "").split(";")[0]
            if kind == "multipart/form-data":
                p.update(dict(await request.form()))
            elif kind in ("", "application/x-www-form-urlencoded"):
                p = parameters(raw + b"&" + await request.body())
            else:
                return error(18, "Unsupported content type")
        except (UnicodeError, ValueError):
            return error(11, "Invalid encoding")
        if any(not isinstance(value, str) for value in p.values()):
            return error(18, "Invalid form field")
        if "group" in p and "to" in p:
            return error(13, "No correct phone numbers")
        if p.get("from", "") not in ("", "2way"):
            return error(14, "Invalid sender name")
        if any(k not in FIELDS for k in p):
            return error(110, "Service not available")
        if any(p.get(f, "0") not in ("0", "1") for f in FLAGS):
            return error(18, "Invalid parameter")
        if p.get("date"):
            try:
                date = p["date"]
                stamp = (
                    float(date)
                    if date.isdigit()
                    else datetime.fromisoformat(date).timestamp()
                )
                if stamp > time.time():
                    return error(110, "Scheduled sending unavailable")
            except (ValueError, OverflowError, OSError):
                if p.get("date_validate") == "1":
                    return error(54, "Invalid date")
        submitted = p.get("to", "").split(",")
        template = p.get("message", "")
        values = {k: p[k].split("|") for k in PERSONAL if k in p}
        if values and len(submitted) > 100:
            return error(19, "Too many recipients")
        if any(len(v) != len(submitted) for v in values.values()):
            return error(18, "Invalid number of parameters")
        if not re.fullmatch(r"(?:[1-9]|10)", p.get("max_parts", "10")):
            return error(12, "Invalid maximum number of parts")
        prepared = []
        for pos in range(len(submitted)):
            msg = re.sub(
                r"\[%([1-4])%\]",
                lambda m, pos=pos: (
                    values["param" + m[1]][pos] if "param" + m[1] in values else m[0]
                ),
                template,
            )
            if "[%" in msg and "%]" in msg:
                return error(110, "Message substitution unavailable")
            if p.get("normalize") == "1":
                msg = unicodedata.normalize(
                    "NFKD", msg.translate(str.maketrans("łŁ", "lL"))
                )
                msg = "".join(c for c in msg if not unicodedata.combining(c))
            gsm, length, parts = dimensions(msg)
            if not msg or parts > 10 or (not gsm and p.get("nounicode") == "1"):
                return error(11, "Invalid message")
            if parts > int(p.get("max_parts", 10)):
                return error(12, "Too many parts")
            prepared.append((msg, gsm, length, parts))
        indices = p["idx"].split("|") if p.get("idx") else [None] * len(submitted)
        if len(indices) != len(submitted) or any(
            i and not re.fullmatch(r"[a-zA-Z0-9]{1,255}", i) for i in indices
        ):
            return error(20, "Invalid idx")
        if p.get("check_idx") == "1" and not all(indices):
            return error(20, "Missing idx")
        seen, invalid, recipients = set(), [], []
        for raw_number, idx, content in zip(submitted, indices, prepared):
            number = digits(raw_number)
            if not number:
                try:
                    number = digits(resolve(raw_number, "number"))
                except ValueError:
                    pass
            if not number or (
                p.get("skip_foreign") == "1" and not number.startswith("48")
            ):
                invalid.append(
                    {
                        "number": number or raw_number,
                        "submitted_number": raw_number,
                        "message": "Invalid phone number",
                    }
                )
            elif number not in seen or p.get("allow_duplicates") == "1":
                recipients.append((raw_number, number, idx, content))
                seen.add(number)
        if not recipients:
            return error(13, "No correct phone numbers", invalid_numbers=invalid)
        results = []
        test = p.get("test") == "1"
        for original, number, idx, (msg, gsm, length, parts) in recipients:
            failure = None
            if idx and not record_idx(idx, p.get("check_idx") == "1", test):
                failure = 53
            elif not test:
                try:
                    async with router.session() as session:
                        await session.send(
                            "+" + number,
                            msg,
                            encoding="GSM7_default" if gsm else "UNICODE",
                        )
                except RouterError:
                    failure = 200
            if failure and len(recipients) == 1:
                return error(
                    failure,
                    "Non-unique idx" if failure == 53 else "SMS submission failed",
                )
            results.append(
                {
                    "id": str(secrets.randbelow(9 * 10**18) + 10**18)
                    if not failure
                    else None,
                    "points": 0,
                    "number": number,
                    "date_sent": int(time.time()),
                    "submitted_number": original,
                    "status": "FAILED" if failure else ("QUEUE" if test else "SENT"),
                    "error": failure,
                    "idx": idx,
                    "parts": parts,
                }
            )
        if p.get("format") == "json":
            body = {"count": len(results), "list": results}
            if p.get("details") == "1":
                body.update(invalid_numbers=invalid)
                if not values or len(results) == 1:
                    body.update(message=msg, length=length, parts=parts)
            return JSONResponse(body)
        lines = []
        for item in results:
            if item["error"]:
                lines.append(f"ERROR:{item['error']}")
            else:
                suffix = ":" + item["submitted_number"] if len(submitted) > 1 else ""
                lines.append(f"OK:{item['id']}:0{suffix}")
        return PlainTextResponse(";".join(lines))

    return api
